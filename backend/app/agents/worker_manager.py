from __future__ import annotations

import asyncio
import logging
import os
import uuid
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

from ..config import ConfigManager
from ..models import (
    PipelineStepSpec,
    TaskArtifact,
    TaskPipeline,
    WorkerAdapterConfig,
    WorkerStatus,
    WorkerTask,
    utc_now_iso,
)
from .adapters.base import WorkerAdapter
from .adapters.cli_adapters import ClaudeCodeAdapter, CodexCliAdapter, GeminiCliAdapter
from .adapters.custom_adapters import CustomCliAdapter, HttpAgentAdapter

logger = logging.getLogger(__name__)

HIGH_RISK_PATTERNS = [
    ("rm -rf", "包含强制递归删除命令 rm -rf"),
    ("remove-item", "包含文件删除命令 Remove-Item"),
    ("del /f", "包含强制删除命令 del /f"),
    ("drop table", "包含数据库删表操作 DROP TABLE"),
    ("git push --force", "包含强制覆盖远程分支 git push --force"),
    ("git reset --hard", "包含丢弃本地改动的 git reset --hard"),
    ("删除文件", "指令涉及删除文件"),
    ("清空目录", "指令涉及清空目录"),
    ("格式化", "指令涉及格式化操作"),
]


def detect_high_risk_reason(instruction: str) -> str:
    low = instruction.lower()
    for pat, reason in HIGH_RISK_PATTERNS:
        if pat in low:
            return reason
    return ""

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "dist-electron",
    "build",
    "release",
}


def _classify_artifact_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".html", ".htm", ".svg"}:
        return "html"
    if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"}:
        return "image"
    if ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".cpp", ".c", ".css", ".json", ".yaml", ".yml", ".sh", ".ps1"}:
        return "code"
    if ext in {".md", ".txt", ".pdf", ".docx", ".xlsx", ".csv"}:
        return "document"
    return "other"


def _snapshot_workspace(workspace: str, max_files: int = 4000) -> Dict[str, Tuple[float, int]]:
    snap: Dict[str, Tuple[float, int]] = {}
    if not workspace:
        return snap
    root = Path(workspace)
    if not root.is_dir():
        return snap
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            if count >= max_files:
                return snap
            fpath = Path(dirpath) / fname
            try:
                st = fpath.stat()
                snap[str(fpath.resolve())] = (st.st_mtime, st.st_size)
                count += 1
            except OSError:
                continue
    return snap


def _diff_workspace_artifacts(
    task: WorkerTask,
    before: Dict[str, Tuple[float, int]],
    after: Dict[str, Tuple[float, int]],
) -> List[TaskArtifact]:
    root = Path(task.workspace).resolve() if task.workspace and Path(task.workspace).is_dir() else None
    found: List[TaskArtifact] = []
    for abs_path, (mtime, size) in after.items():
        prev = before.get(abs_path)
        if prev is None:
            action = "created"
        elif mtime > prev[0] + 0.01 or size != prev[1]:
            action = "modified"
        else:
            continue
        p = Path(abs_path)
        try:
            rel = str(p.relative_to(root)) if root else p.name
        except ValueError:
            rel = p.name
        found.append(
            TaskArtifact(
                id=f"art-{uuid.uuid4().hex[:10]}",
                task_id=task.id,
                task_title=task.title,
                adapter=task.adapter,
                name=p.name,
                path=abs_path,
                rel_path=rel,
                kind=_classify_artifact_kind(p),
                action=action,
                size_bytes=size,
            )
        )
    # Show newly created files first, then modified
    found.sort(key=lambda a: (a.action != "created", a.name.lower()))
    return found[:50]

EventCallback = Callable[[str, Dict[str, Any]], Coroutine[Any, Any, None]]
TaskFinishedCallback = Callable[[WorkerTask], Coroutine[Any, Any, None]]


class WorkerManager:
    """Manages non-blocking background worker agents (Claude Code, Codex, Gemini, Custom)."""

    def __init__(
        self,
        config_manager: ConfigManager,
        on_event: EventCallback,
        on_task_finished: Optional[TaskFinishedCallback] = None,
        memory_store: Optional[Any] = None,
    ):
        self.config_manager = config_manager
        self.on_event = on_event
        self.on_task_finished = on_task_finished
        self.memory_store = memory_store
        self._tasks: Dict[str, WorkerTask] = {}
        self._pipelines: Dict[str, TaskPipeline] = {}
        self._runners: Dict[str, asyncio.Task] = {}
        self._cancel_events: Dict[str, asyncio.Event] = {}
        self._approval_events: Dict[str, asyncio.Event] = {}
        self._approval_decisions: Dict[str, bool] = {}
        self._semaphore = asyncio.Semaphore(max(1, config_manager.get().workers.max_concurrent))
        self._adapters: Dict[str, WorkerAdapter] = {
            "claude_code": ClaudeCodeAdapter(),
            "codex_cli": CodexCliAdapter(),
            "gemini_cli": GeminiCliAdapter(),
            "custom_cli": CustomCliAdapter(),
            "http_agent": HttpAgentAdapter(),
        }
        self._restore_persisted_tasks()

    def _restore_persisted_tasks(self) -> None:
        if not self.memory_store:
            return
        try:
            for t in self.memory_store.list_saved_tasks(limit=100):
                if t.status in (WorkerStatus.QUEUED, WorkerStatus.RUNNING):
                    t.status = WorkerStatus.CANCELLED
                    t.progress_summary = "应用关闭时任务已中断"
                    t.finished_at = t.finished_at or utc_now_iso()
                    self.memory_store.save_task(t)
                self._tasks[t.id] = t
        except Exception:
            logger.exception("Failed to restore persisted worker tasks")

    def _persist(self, task: WorkerTask) -> None:
        if self.memory_store:
            try:
                self.memory_store.save_task(task)
            except Exception:
                logger.warning("Failed to persist task %s", task.id)

    def delete_task(self, task_id: str) -> bool:
        existed = task_id in self._tasks
        self._tasks.pop(task_id, None)
        if self.memory_store:
            existed = self.memory_store.delete_saved_task(task_id) or existed
        return existed

    def list_tasks(self) -> List[WorkerTask]:
        return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    def list_pipelines(self) -> List[TaskPipeline]:
        return sorted(self._pipelines.values(), key=lambda p: p.created_at, reverse=True)

    def get_task(self, task_id: str) -> Optional[WorkerTask]:
        return self._tasks.get(task_id)

    def active_count(self) -> int:
        return sum(
            1
            for t in self._tasks.values()
            if t.status in (WorkerStatus.QUEUED, WorkerStatus.WAITING_APPROVAL, WorkerStatus.RUNNING)
        )

    def get_status_summary(self, limit: int = 8) -> str:
        tasks = self.list_tasks()[:limit]
        if not tasks:
            return "当前没有任何后台工作智能体任务。"
        lines: List[str] = []
        for t in tasks:
            lines.append(
                f"- [{t.id}] ({t.adapter}) 状态={t.status.value} | 标题={t.title} | 进度={t.progress_summary}"
            )
        return "\n".join(lines)

    async def dispatch_task(
        self,
        title: str,
        instruction: str,
        adapter: Optional[str] = None,
        workspace: Optional[str] = None,
        parent_task_id: Optional[str] = None,
        pipeline_id: Optional[str] = None,
        skip_approval: bool = False,
    ) -> WorkerTask:
        cfg = self.config_manager.get()
        chosen_adapter = (adapter or cfg.workers.default_adapter or "claude_code").strip()
        if chosen_adapter not in self._adapters:
            raise ValueError(f"不支持的工作智能体适配器: {chosen_adapter}")

        chosen_workspace = (workspace or cfg.workers.default_workspace or "").strip()
        task_id = f"task-{uuid.uuid4().hex[:8]}"

        risk_reason = ""
        if cfg.workers.require_high_risk_approval and not skip_approval:
            risk_reason = detect_high_risk_reason(instruction)

        task = WorkerTask(
            id=task_id,
            title=title.strip() or instruction.strip()[:30],
            instruction=instruction.strip(),
            adapter=chosen_adapter,
            workspace=chosen_workspace,
            status=WorkerStatus.WAITING_APPROVAL if risk_reason else WorkerStatus.QUEUED,
            progress_summary=(
                f"等待人工审批（{risk_reason}）" if risk_reason else "已入队，等待工作智能体接手..."
            ),
            parent_task_id=parent_task_id,
            pipeline_id=pipeline_id,
            approval_reason=risk_reason,
        )
        self._tasks[task_id] = task
        self._persist(task)
        cancel_event = asyncio.Event()
        self._cancel_events[task_id] = cancel_event

        if risk_reason:
            self._approval_events[task_id] = asyncio.Event()

        await self.on_event("worker_created", task.model_dump())
        if risk_reason:
            await self.on_event(
                "worker_approval_needed",
                {"task_id": task.id, "title": task.title, "reason": risk_reason, "adapter": task.adapter},
            )

        runner = asyncio.create_task(self._execute_task(task, cancel_event), name=f"worker-{task_id}")
        self._runners[task_id] = runner
        return task

    async def approve_task(self, task_id: str) -> Optional[WorkerTask]:
        task = self._tasks.get(task_id)
        if not task or task.status != WorkerStatus.WAITING_APPROVAL:
            return task
        self._approval_decisions[task_id] = True
        ev = self._approval_events.get(task_id)
        if ev:
            ev.set()
        task.status = WorkerStatus.QUEUED
        task.progress_summary = "人工已批准，即将开始执行..."
        self._persist(task)
        await self.on_event("worker_updated", task.model_dump())
        return task

    async def reject_task(self, task_id: str) -> Optional[WorkerTask]:
        task = self._tasks.get(task_id)
        if not task or task.status != WorkerStatus.WAITING_APPROVAL:
            return task
        self._approval_decisions[task_id] = False
        ev = self._approval_events.get(task_id)
        if ev:
            ev.set()
        task.status = WorkerStatus.CANCELLED
        task.finished_at = utc_now_iso()
        task.progress_summary = "人工审批已拒绝，任务未执行"
        self._persist(task)
        await self.on_event("worker_updated", task.model_dump())
        return task

    async def followup_task(self, parent_task_id: str, instruction: str) -> WorkerTask:
        parent = self._tasks.get(parent_task_id)
        if not parent:
            raise ValueError(f"未找到父任务: {parent_task_id}")
        art_list = ", ".join(a.path for a in parent.artifacts[:8]) if parent.artifacts else "无"
        enriched = (
            f"【基于任务 {parent.id}（{parent.title}）的追加修改指令】\n"
            f"原任务指令：{parent.instruction}\n"
            f"原任务结果摘要：{parent.result[:800] or '(无)'}\n"
            f"原任务产物路径：{art_list}\n\n"
            f"本次追加要求：\n{instruction.strip()}"
        )
        return await self.dispatch_task(
            title=f"追加: {parent.title[:18]}",
            instruction=enriched,
            adapter=parent.adapter,
            workspace=parent.workspace,
            parent_task_id=parent.id,
        )

    async def dispatch_pipeline(
        self,
        name: str,
        steps: List[PipelineStepSpec],
        workspace: Optional[str] = None,
    ) -> TaskPipeline:
        if not steps:
            raise ValueError("流水线至少需要 1 个步骤")
        pid = f"pipe-{uuid.uuid4().hex[:8]}"
        pipe = TaskPipeline(
            id=pid,
            name=name.strip() or "多智能体接力流水线",
            status="running",
            current_step_index=0,
            total_steps=len(steps),
            steps=steps,
        )
        self._pipelines[pid] = pipe
        await self.on_event("pipeline_updated", pipe.model_dump())
        asyncio.create_task(self._run_pipeline(pipe, workspace), name=f"pipeline-{pid}")
        return pipe

    async def _run_pipeline(self, pipe: TaskPipeline, workspace: Optional[str]) -> None:
        prev_context = ""
        try:
            for idx, step in enumerate(pipe.steps):
                pipe.current_step_index = idx
                await self.on_event("pipeline_updated", pipe.model_dump())

                full_instruction = step.instruction
                if prev_context:
                    full_instruction = f"{prev_context}\n\n【当前步骤（第 {idx + 1}/{len(pipe.steps)} 步）指令】\n{step.instruction}"

                task = await self.dispatch_task(
                    title=f"[{pipe.name} {idx + 1}/{len(pipe.steps)}] {step.title}",
                    instruction=full_instruction,
                    adapter=step.adapter,
                    workspace=step.workspace or workspace,
                    pipeline_id=pipe.id,
                )
                pipe.task_ids.append(task.id)
                await self.on_event("pipeline_updated", pipe.model_dump())

                runner = self._runners.get(task.id)
                if runner:
                    await runner

                done = self._tasks.get(task.id)
                if not done or done.status != WorkerStatus.COMPLETED:
                    pipe.status = "cancelled" if (done and done.status == WorkerStatus.CANCELLED) else "failed"
                    pipe.finished_at = utc_now_iso()
                    await self.on_event("pipeline_updated", pipe.model_dump())
                    return

                arts = ", ".join(f"{a.name} ({a.path})" for a in done.artifacts[:8]) or "无"
                prev_context = (
                    f"【上一步骤「{step.title}」({done.adapter}) 已完成】\n"
                    f"输出摘要：{done.result[:1500]}\n"
                    f"产出文件：{arts}"
                )

            pipe.status = "completed"
            pipe.finished_at = utc_now_iso()
            await self.on_event("pipeline_updated", pipe.model_dump())
        except Exception:
            logger.exception("Pipeline %s failed", pipe.id)
            pipe.status = "failed"
            pipe.finished_at = utc_now_iso()
            await self.on_event("pipeline_updated", pipe.model_dump())

    async def cancel_task(self, task_id: str) -> Optional[WorkerTask]:
        task = self._tasks.get(task_id)
        if not task:
            return None
        if task.status not in (WorkerStatus.QUEUED, WorkerStatus.WAITING_APPROVAL, WorkerStatus.RUNNING):
            return task

        ev = self._cancel_events.get(task_id)
        if ev:
            ev.set()
        ap_ev = self._approval_events.get(task_id)
        if ap_ev:
            self._approval_decisions[task_id] = False
            ap_ev.set()
        task.status = WorkerStatus.CANCELLED
        task.finished_at = utc_now_iso()
        task.progress_summary = "已被用户取消"
        self._persist(task)
        await self.on_event("worker_updated", task.model_dump())
        return task

    async def _execute_task(self, task: WorkerTask, cancel_event: asyncio.Event) -> None:
        cfg = self.config_manager.get()
        adapter_impl = self._adapters[task.adapter]
        adapter_cfg = cfg.workers.adapters.get(task.adapter, WorkerAdapterConfig())

        if task.status == WorkerStatus.WAITING_APPROVAL:
            ap_ev = self._approval_events.get(task.id)
            if ap_ev:
                await ap_ev.wait()
            if cancel_event.is_set() or not self._approval_decisions.get(task.id, False):
                return

        async with self._semaphore:
            if cancel_event.is_set():
                return

            task.status = WorkerStatus.RUNNING
            task.started_at = utc_now_iso()
            task.progress_summary = f"{task.adapter} 正在执行中..."
            await self.on_event("worker_updated", task.model_dump())

            before_snap = await asyncio.to_thread(_snapshot_workspace, task.workspace)

            async def on_log(line: str) -> None:
                task.logs.append(line)
                if len(task.logs) > 400:
                    task.logs = task.logs[-400:]
                await self.on_event("worker_log", {"task_id": task.id, "line": line})

            async def on_progress(summary: str) -> None:
                task.progress_summary = summary
                await self.on_event("worker_updated", task.model_dump())

            async def on_usage(in_t: int, out_t: int, tot_t: int, cost_usd: float) -> None:
                task.input_tokens = in_t
                task.output_tokens = out_t
                task.total_tokens = tot_t
                task.cost_usd = cost_usd
                await self.on_event("worker_updated", task.model_dump())

            try:
                result = await adapter_impl.run(
                    task=task,
                    adapter_cfg=adapter_cfg,
                    on_log=on_log,
                    on_progress=on_progress,
                    cancel_event=cancel_event,
                    on_usage=on_usage,
                )
                if cancel_event.is_set():
                    task.status = WorkerStatus.CANCELLED
                    task.progress_summary = "已被用户取消"
                else:
                    task.status = WorkerStatus.COMPLETED
                    task.result = result
                    task.progress_summary = "任务已完成"
            except asyncio.CancelledError:
                task.status = WorkerStatus.CANCELLED
                task.progress_summary = "已被用户取消"
            except Exception as exc:
                logger.exception("Worker task %s failed", task.id)
                task.status = WorkerStatus.FAILED
                task.error = str(exc)
                task.progress_summary = f"执行失败: {str(exc)[:100]}"
            finally:
                try:
                    after_snap = await asyncio.to_thread(_snapshot_workspace, task.workspace)
                    task.artifacts = _diff_workspace_artifacts(task, before_snap, after_snap)
                except Exception:
                    logger.warning("Failed to diff workspace artifacts for task %s", task.id)
                task.finished_at = utc_now_iso()
                self._persist(task)
                await self.on_event("worker_updated", task.model_dump())
                if self.on_task_finished:
                    try:
                        await self.on_task_finished(task)
                    except Exception:
                        logger.exception("on_task_finished callback error")
