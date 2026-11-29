from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import List

from ...models import WorkerAdapterConfig, WorkerTask
from .base import LogCallback, ProgressCallback, WorkerAdapter


def _resolve_executable(cmd: str) -> str:
    resolved = shutil.which(cmd)
    if resolved:
        return resolved
    # Check common Windows / macOS user locations for claude/codex/gemini
    home = Path.home()
    candidates = [
        home / ".local" / "bin" / f"{cmd}.exe",
        home / ".local" / "bin" / f"{cmd}.cmd",
        home / ".local" / "bin" / cmd,
        home / "AppData" / "Roaming" / "npm" / f"{cmd}.cmd",
        home / ".npm-global" / "bin" / cmd,
        Path("/opt/homebrew/bin") / cmd,
        Path("/usr/local/bin") / cmd,
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    return cmd


async def _run_streaming_process(
    args: List[str],
    cwd: str,
    on_log: LogCallback,
    on_progress: ProgressCallback,
    cancel_event: asyncio.Event,
    parse_claude_stream_json: bool = False,
) -> str:
    work_dir = cwd if (cwd and Path(cwd).is_dir()) else os.getcwd()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=work_dir,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )

    output_lines: List[str] = []
    final_result_text = ""

    async def watch_cancel():
        await cancel_event.wait()
        if proc.returncode is None:
            try:
                proc.terminate()
            except Exception:
                pass

    cancel_watcher = asyncio.create_task(watch_cancel())
    try:
        assert proc.stdout is not None
        while True:
            raw_line = await proc.stdout.readline()
            if not raw_line:
                break
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                continue

            if parse_claude_stream_json and line.startswith("{"):
                try:
                    evt = json.loads(line)
                    etype = evt.get("type", "")
                    if etype == "assistant":
                        msg = evt.get("message", {})
                        for block in msg.get("content", []):
                            if block.get("type") == "text" and block.get("text"):
                                text_chunk = block["text"].strip()
                                output_lines.append(text_chunk)
                                await on_log(text_chunk)
                                await on_progress(text_chunk[:120])
                            elif block.get("type") == "tool_use":
                                tool_name = block.get("name", "tool")
                                await on_log(f"[Claude Tool] {tool_name}")
                                await on_progress(f"正在调用工具: {tool_name}")
                    elif etype == "result":
                        res = evt.get("result", "")
                        if res:
                            final_result_text = str(res)
                            await on_log(f"[Result] {final_result_text[:300]}")
                    else:
                        await on_log(line[:300])
                    continue
                except json.JSONDecodeError:
                    pass

            output_lines.append(line)
            await on_log(line)
            if len(line) > 4:
                await on_progress(line[:120])

        rc = await proc.wait()
        if cancel_event.is_set():
            raise asyncio.CancelledError("Task was cancelled by user")

        if rc != 0 and not final_result_text:
            tail = "\n".join(output_lines[-15:])
            raise RuntimeError(f"进程退出码 {rc}\n{tail}")

        return final_result_text or "\n".join(output_lines[-40:]) or "任务已执行完成（无文本输出）。"
    finally:
        cancel_watcher.cancel()


class ClaudeCodeAdapter(WorkerAdapter):
    name = "claude_code"

    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "claude")
        extra = list(adapter_cfg.extra_args or [])
        use_stream_json = "--output-format" in extra and "stream-json" in extra
        args = [exe, "-p", task.instruction, *extra]
        await on_progress("正在启动 Claude Code 工作智能体...")
        await on_log(f"$ {' '.join(args[:4])} ... (cwd={task.workspace})")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
            parse_claude_stream_json=use_stream_json,
        )


class CodexCliAdapter(WorkerAdapter):
    name = "codex_cli"

    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "codex")
        extra = list(adapter_cfg.extra_args or ["exec"])
        args = [exe, *extra, task.instruction]
        await on_progress("正在启动 Codex CLI 工作智能体...")
        await on_log(f"$ {exe} {' '.join(extra)} <instruction>")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
        )


class GeminiCliAdapter(WorkerAdapter):
    name = "gemini_cli"

    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "gemini")
        extra = list(adapter_cfg.extra_args or [])
        args = [exe, "-p", task.instruction, *extra]
        await on_progress("正在启动 Gemini CLI 工作智能体...")
        await on_log(f"$ {exe} -p <instruction>")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
        )
