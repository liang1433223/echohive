from __future__ import annotations

import asyncio
import sys

import httpx

from ...models import WorkerAdapterConfig, WorkerTask
from .base import LogCallback, ProgressCallback, WorkerAdapter
from .cli_adapters import _resolve_executable, _run_streaming_process


class CustomCliAdapter(WorkerAdapter):
    name = "custom_cli"

    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
    ) -> str:
        default_cmd = "powershell" if sys.platform == "win32" else "/bin/zsh"
        default_args = ["-NoProfile", "-Command"] if sys.platform == "win32" else ["-lc"]
        cmd = adapter_cfg.command or default_cmd
        if sys.platform != "win32" and cmd.lower() == "powershell":
            cmd = default_cmd
            extra = default_args
        else:
            extra = list(adapter_cfg.extra_args or default_args)
        exe = _resolve_executable(cmd)
        args = [exe, *extra, task.instruction]
        await on_progress("正在执行自定义命令行工作智能体...")
        await on_log(f"$ {exe} {' '.join(extra)} {task.instruction}")
        return await _run_streaming_process(
            args=args,
            cwd=task.workspace,
            on_log=on_log,
            on_progress=on_progress,
            cancel_event=cancel_event,
        )


class HttpAgentAdapter(WorkerAdapter):
    name = "http_agent"

    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
    ) -> str:
        endpoint = adapter_cfg.endpoint.strip()
        if not endpoint:
            raise ValueError("http_agent 未配置 endpoint")

        headers = {"Content-Type": "application/json"}
        if adapter_cfg.api_key:
            headers["Authorization"] = f"Bearer {adapter_cfg.api_key}"

        payload = {
            "model": adapter_cfg.model or "gpt-4o-mini",
            "messages": [
                {
                    "role": "system",
                    "content": "你是一个后台工作智能体，请认真完成上级主智能体委派的任务并输出清晰结果。",
                },
                {"role": "user", "content": task.instruction},
            ],
        }

        await on_progress(f"正在请求远程/本地 HTTP 智能体 ({adapter_cfg.model or 'default'})...")
        await on_log(f"POST {endpoint}")

        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
            if cancel_event.is_set():
                raise asyncio.CancelledError("Task was cancelled by user")
            resp.raise_for_status()
            data = resp.json()

        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        if not content:
            content = str(data)
        await on_log(content[:500])
        await on_progress("HTTP 工作智能体已返回结果")
        return content
