from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any, Callable, Coroutine, Dict, List, Optional

from ..config import ConfigManager
from ..models import WorkerAdapterConfig, WorkerStatus, WorkerTask, utc_now_iso
from .adapters.base import WorkerAdapter
from .adapters.cli_adapters import ClaudeCodeAdapter, CodexCliAdapter, GeminiCliAdapter
from .adapters.custom_adapters import CustomCliAdapter, HttpAgentAdapter

logger = logging.getLogger(__name__)

EventCallback = Callable[[str, Dict[str, Any]], Coroutine[Any, Any, None]]
TaskFinishedCallback = Callable[[WorkerTask], Coroutine[Any, Any, None]]


class WorkerManager:
    """Manages non-blocking background worker agents (Claude Code, Codex, Gemini, Custom)."""

    def __init__(
        self,
        config_manager: ConfigManager,
        on_event: EventCallback,
        on_task_finished: Optional[TaskFinishedCallback] = None,
    ):
        self.config_manager = config_manager
        self.on_event = on_event
        self.on_task_finished = on_task_finished
        self._tasks: Dict[str, WorkerTask] = {}
        self._runners: Dict[str, asyncio.Task] = {}
        self._cancel_events: Dict[str, asyncio.Event] = {}
        self._semaphore = asyncio.Semaphore(max(1, config_manager.get().workers.max_concurrent))
        self._adapters: Dict[str, WorkerAdapter] = {
            "claude_code": ClaudeCodeAdapter(),
            "codex_cli": CodexCliAdapter(),
            "gemini_cli": GeminiCliAdapter(),
            "custom_cli": CustomCliAdapter(),
            "http_agent": HttpAgentAdapter(),
        }

    def list_tasks(self) -> List[WorkerTask]:
        return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    def get_task(self, task_id: str) -> Optional[WorkerTask]:
        return self._tasks.get(task_id)

    def active_count(self) -> int:
        return sum(1 for t in self._tasks.values() if t.status in (WorkerStatus.QUEUED, WorkerStatus.RUNNING))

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
    ) -> WorkerTask:
        cfg = self.config_manager.get()
        chosen_adapter = (adapter or cfg.workers.default_adapter or "claude_code").strip()
        if chosen_adapter not in self._adapters:
            raise ValueError(f"不支持的工作智能体适配器: {chosen_adapter}")

        chosen_workspace = (workspace or cfg.workers.default_workspace or "").strip()
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        task = WorkerTask(
            id=task_id,
            title=title.strip() or instruction.strip()[:30],
            instruction=instruction.strip(),
            adapter=chosen_adapter,
            workspace=chosen_workspace,
            status=WorkerStatus.QUEUED,
            progress_summary="已入队，等待工作智能体接手...",
        )
        self._tasks[task_id] = task
        cancel_event = asyncio.Event()
        self._cancel_events[task_id] = cancel_event

        await self.on_event("worker_created", task.model_dump())

        runner = asyncio.create_task(self._execute_task(task, cancel_event), name=f"worker-{task_id}")
        self._runners[task_id] = runner
        return task

    async def cancel_task(self, task_id: str) -> Optional[WorkerTask]:
        task = self._tasks.get(task_id)
        if not task:
            return None
        if task.status not in (WorkerStatus.QUEUED, WorkerStatus.RUNNING):
            return task

        ev = self._cancel_events.get(task_id)
        if ev:
            ev.set()
        task.status = WorkerStatus.CANCELLED
        task.finished_at = utc_now_iso()
        task.progress_summary = "已被用户取消"
        await self.on_event("worker_updated", task.model_dump())
        return task

    async def _execute_task(self, task: WorkerTask, cancel_event: asyncio.Event) -> None:
        cfg = self.config_manager.get()
        adapter_impl = self._adapters[task.adapter]
        adapter_cfg = cfg.workers.adapters.get(task.adapter, WorkerAdapterConfig())

        async with self._semaphore:
            if cancel_event.is_set():
                return

            task.status = WorkerStatus.RUNNING
            task.started_at = utc_now_iso()
            task.progress_summary = f"{task.adapter} 正在执行中..."
            await self.on_event("worker_updated", task.model_dump())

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
                task.finished_at = utc_now_iso()
                await self.on_event("worker_updated", task.model_dump())
                if self.on_task_finished:
                    try:
                        await self.on_task_finished(task)
                    except Exception:
                        logger.exception("on_task_finished callback error")
