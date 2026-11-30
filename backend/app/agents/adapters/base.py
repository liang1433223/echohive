from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable, Coroutine, Optional

from ...models import WorkerAdapterConfig, WorkerTask

LogCallback = Callable[[str], Coroutine[Any, Any, None]]
ProgressCallback = Callable[[str], Coroutine[Any, Any, None]]
UsageCallback = Callable[[int, int, int, float], Coroutine[Any, Any, None]]


class WorkerAdapter(ABC):
    name: str = "base"

    @abstractmethod
    async def run(
        self,
        task: WorkerTask,
        adapter_cfg: WorkerAdapterConfig,
        on_log: LogCallback,
        on_progress: ProgressCallback,
        cancel_event: asyncio.Event,
        on_usage: Optional[UsageCallback] = None,
    ) -> str:
        """Execute task and return final result text."""
        raise NotImplementedError
