from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path
from typing import List, Optional

from ...models import WorkerAdapterConfig, WorkerTask
from .base import LogCallback, ProgressCallback, UsageCallback, WorkerAdapter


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


async def _iter_lines_unbounded(stream: asyncio.StreamReader):
    """Read newline-delimited bytes without asyncio StreamReader's 64 KiB limit."""
    buf = bytearray()
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            if buf:
                yield bytes(buf)
            break
        buf.extend(chunk)
        while True:
            idx = buf.find(b"\n")
            if idx == -1:
                break
            line = bytes(buf[: idx + 1])
            del buf[: idx + 1]
            yield line


async def _run_streaming_process(
    args: List[str],
    cwd: str,
    on_log: LogCallback,
    on_progress: ProgressCallback,
    cancel_event: asyncio.Event,
    parse_claude_stream_json: bool = False,
    on_usage: Optional[UsageCallback] = None,
) -> str:
    work_dir = cwd if (cwd and Path(cwd).is_dir()) else os.getcwd()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=work_dir,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
        limit=16 * 1024 * 1024,
    )

    output_lines: List[str] = []
    final_result_text = ""
    last_thinking_update = 0.0
    total_in = 0
    total_out = 0
    total_cost = 0.0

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
        async for raw_line in _iter_lines_unbounded(proc.stdout):
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                continue

            if parse_claude_stream_json and line.startswith("{"):
                try:
                    evt = json.loads(line)
                    etype = evt.get("type", "")

                    if etype == "system":
                        subtype = evt.get("subtype", "")
                        if subtype == "thinking_tokens":
                            est = int(evt.get("estimated_tokens") or 0)
                            now = time.monotonic()
                            if now - last_thinking_update >= 1.5:
                                last_thinking_update = now
                                await on_progress(f"深度思考中...（已思考约 {est} tokens）")
                            continue
                        if subtype == "init":
                            model_name = evt.get("model", "")
                            sid = str(evt.get("session_id", ""))[:8]
                            await on_log(f"[Claude 初始化] 模型: {model_name or 'default'} · 会话: {sid}")
                            await on_progress("Claude Code 已就绪，开始分析任务...")
                            continue
                        # Silently skip other noisy internal system/hook telemetry frames
                        continue

                    if etype == "assistant":
                        msg = evt.get("message", {})
                        usage = msg.get("usage") or {}
                        if usage:
                            in_t = int(usage.get("input_tokens") or 0) + int(usage.get("cache_read_input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
                            out_t = int(usage.get("output_tokens") or 0)
                            if in_t or out_t:
                                total_in = max(total_in, in_t)
                                total_out += out_t
                                if on_usage:
                                    await on_usage(total_in, total_out, total_in + total_out, total_cost)

                        for block in msg.get("content", []):
                            btype = block.get("type")
                            if btype == "text" and block.get("text"):
                                text_chunk = block["text"].strip()
                                output_lines.append(text_chunk)
                                await on_log(text_chunk)
                                await on_progress(text_chunk[:120])
                            elif btype == "tool_use":
                                tool_name = block.get("name", "tool")
                                tool_input = block.get("input") or {}
                                brief = ""
                                if isinstance(tool_input, dict):
                                    target = tool_input.get("file_path") or tool_input.get("path") or tool_input.get("command") or tool_input.get("pattern")
                                    if target:
                                        brief = f" → {str(target)[:80]}"
                                await on_log(f"[调用工具] {tool_name}{brief}")
                                await on_progress(f"正在调用工具: {tool_name}{brief}")
                        continue

                    if etype == "user":
                        # Summarize tool results concisely instead of dumping raw JSON
                        msg = evt.get("message", {})
                        for block in msg.get("content", []):
                            if isinstance(block, dict) and block.get("type") == "tool_result":
                                is_err = block.get("is_error")
                                if is_err:
                                    await on_log(f"[工具异常] {str(block.get('content', ''))[:160]}")
                        continue

                    if etype == "result":
                        res = evt.get("result", "")
                        if res:
                            final_result_text = str(res)
                        usage = evt.get("usage") or {}
                        if usage:
                            in_t = (
                                int(usage.get("input_tokens") or 0)
                                + int(usage.get("cache_read_input_tokens") or 0)
                                + int(usage.get("cache_creation_input_tokens") or 0)
                            )
                            out_t = int(usage.get("output_tokens") or 0)
                            total_in = in_t or total_in
                            total_out = out_t or total_out
                        total_cost = float(evt.get("total_cost_usd") or total_cost or 0.0)
                        if on_usage and (total_in or total_out):
                            await on_usage(total_in, total_out, total_in + total_out, total_cost)
                        await on_log(
                            f"[任务完成] Token 用量: 输入 {total_in} / 输出 {total_out} / 合计 {total_in + total_out}"
                        )
                        continue

                    # Ignore unhandled verbose stream-json event types (stream_event, rate_limit_event, etc.)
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
        on_usage: Optional[UsageCallback] = None,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "claude")
        extra = list(adapter_cfg.extra_args or [])
        if adapter_cfg.auto_approve:
            has_perm = any(
                a in ("--dangerously-skip-permissions", "--permission-mode")
                or a.startswith("--permission-mode=")
                for a in extra
            )
            if not has_perm:
                is_root = hasattr(os, "geteuid") and os.geteuid() == 0
                if not is_root:
                    extra.append("--dangerously-skip-permissions")
                else:
                    extra.extend(["--permission-mode", "acceptEdits"])
        use_stream_json = "--output-format" in extra and "stream-json" in extra
        args = [exe, "-p", task.instruction, *extra]
        await on_progress("正在启动 Claude Code 工作智能体...")
        await on_log(f"[启动] Claude Code (工作目录: {task.workspace or '默认'})")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
            parse_claude_stream_json=use_stream_json,
            on_usage=on_usage,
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
        on_usage: Optional[UsageCallback] = None,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "codex")
        extra = list(adapter_cfg.extra_args or ["exec"])
        if adapter_cfg.auto_approve:
            has_perm = any(
                a in ("--full-auto", "--dangerously-bypass-approvals-and-sandbox", "--ask-for-approval", "-a")
                for a in extra
            )
            if not has_perm:
                extra.append("--full-auto")
        args = [exe, *extra, task.instruction]
        await on_progress("正在启动 Codex CLI 工作智能体...")
        await on_log(f"[启动] Codex CLI (工作目录: {task.workspace or '默认'})")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
            on_usage=on_usage,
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
        on_usage: Optional[UsageCallback] = None,
    ) -> str:
        exe = _resolve_executable(adapter_cfg.command or "gemini")
        extra = list(adapter_cfg.extra_args or [])
        if adapter_cfg.auto_approve:
            has_perm = any(
                a in ("-y", "--yolo", "--approval-mode")
                or a.startswith("--approval-mode=")
                for a in extra
            )
            if not has_perm:
                extra.append("--yolo")
        args = [exe, "-p", task.instruction, *extra]
        await on_progress("正在启动 Gemini CLI 工作智能体...")
        await on_log(f"[启动] Gemini CLI (工作目录: {task.workspace or '默认'})")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
            on_usage=on_usage,
        )
