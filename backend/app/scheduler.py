from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Optional

from .memory.store import MemoryStore
from .models import CreateScheduleRequest, ScheduleItem, utc_now_iso

logger = logging.getLogger(__name__)

TriggerCallback = Callable[[ScheduleItem], Coroutine[Any, Any, None]]


class AutomationScheduler:
    """Lightweight persistent cron/interval scheduler for background worker & orchestrator tasks."""

    def __init__(self, memory_store: MemoryStore, on_trigger: TriggerCallback):
        self.memory_store = memory_store
        self.on_trigger = on_trigger
        self._task: Optional[asyncio.Task] = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="automation-scheduler")

    def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()

    def create(self, req: CreateScheduleRequest) -> ScheduleItem:
        item = ScheduleItem(
            id=f"sch-{uuid.uuid4().hex[:8]}",
            name=req.name.strip() or "定时任务",
            schedule_type=req.schedule_type,
            interval_minutes=max(1, int(req.interval_minutes or 60)),
            daily_time=req.daily_time.strip() or "09:00",
            action_type=req.action_type,
            adapter=req.adapter or "claude_code",
            workspace=req.workspace.strip(),
            prompt=req.prompt.strip(),
            enabled=req.enabled,
        )
        return self.memory_store.save_schedule(item)

    def toggle(self, schedule_id: str) -> Optional[ScheduleItem]:
        item = self.memory_store.get_schedule(schedule_id)
        if not item:
            return None
        item.enabled = not item.enabled
        return self.memory_store.save_schedule(item)

    async def run_now(self, schedule_id: str) -> Optional[ScheduleItem]:
        item = self.memory_store.get_schedule(schedule_id)
        if not item:
            return None
        item.last_run_at = utc_now_iso()
        self.memory_store.save_schedule(item)
        asyncio.create_task(self.on_trigger(item))
        return item

    async def _loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(20)
                await self._tick()
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("AutomationScheduler tick failed")

    async def _tick(self) -> None:
        now_utc = datetime.now(timezone.utc)
        now_local = datetime.now()
        local_hhmm = now_local.strftime("%H:%M")

        for item in self.memory_store.list_schedules():
            if not item.enabled:
                continue
            due = False
            if item.schedule_type == "daily":
                if local_hhmm == item.daily_time:
                    if not item.last_run_at:
                        due = True
                    else:
                        try:
                            last_dt = datetime.fromisoformat(item.last_run_at).astimezone()
                            if last_dt.date() < now_local.date():
                                due = True
                        except Exception:
                            due = True
            else:
                # interval
                if not item.last_run_at:
                    due = True
                else:
                    try:
                        last_dt = datetime.fromisoformat(item.last_run_at)
                        elapsed_min = (now_utc - last_dt).total_seconds() / 60.0
                        if elapsed_min >= max(1, item.interval_minutes):
                            due = True
                    except Exception:
                        due = True

            if due:
                logger.info("Triggering schedule %s (%s)", item.id, item.name)
                item.last_run_at = utc_now_iso()
                self.memory_store.save_schedule(item)
                asyncio.create_task(self.on_trigger(item))
