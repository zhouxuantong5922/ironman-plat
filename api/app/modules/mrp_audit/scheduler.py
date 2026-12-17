"""轻量每日定时巡检调度器（复用 FastAPI lifespan，无第三方调度依赖）。"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from app.core.config import settings
from app.db.database import MainSessionLocal
from app.modules.mrp_audit.config import get_cron_times

logger = logging.getLogger("ironman.mrp_audit.scheduler")
CST = ZoneInfo("Asia/Shanghai")


def compute_next_run(now_cst: datetime, times: list[str]) -> datetime:
    """计算下一次北京时间触发时刻。"""
    candidates: list[datetime] = []
    for day_offset in (0, 1):
        base = now_cst + timedelta(days=day_offset)
        for item in times:
            try:
                hh, mm = (int(x) for x in item.split(":", 1))
            except ValueError:
                continue
            candidate = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if candidate > now_cst:
                candidates.append(candidate)
    if not candidates:
        return now_cst + timedelta(days=1)
    return min(candidates)


async def run_scheduled_audit() -> None:
    from app.modules.mrp_audit.service import run_audit

    try:
        async with MainSessionLocal() as db:
            await run_audit(db, trigger_type="SCHEDULED", actor="scheduler")
            logger.info("scheduled mrp audit run finished")
    except HTTPException as exc:
        if exc.status_code == 409:
            logger.info("scheduled mrp audit skipped: another run is in progress")
        else:
            logger.warning("scheduled mrp audit rejected: %s", exc.detail)
    except Exception:
        logger.exception("scheduled mrp audit failed")


async def _scheduler_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        times = get_cron_times()
        now = datetime.now(CST)
        next_run = compute_next_run(now, times)
        wait_seconds = max(1.0, (next_run - now).total_seconds())
        logger.info("next scheduled mrp audit at %s", next_run.strftime("%Y-%m-%d %H:%M:%S"))
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=wait_seconds)
            break
        except TimeoutError:
            pass
        if stop_event.is_set():
            break
        await run_scheduled_audit()


def start_scheduler() -> tuple[asyncio.Task[None], asyncio.Event] | None:
    if not (settings.MRP_AUDIT_ENABLED and settings.MRP_AUDIT_SCHEDULER_ENABLED):
        return None
    stop_event = asyncio.Event()
    task = asyncio.create_task(_scheduler_loop(stop_event), name="mrp-audit-scheduler")
    return task, stop_event


async def stop_scheduler(handle: tuple[asyncio.Task[None], asyncio.Event] | None) -> None:
    if handle is None:
        return
    task, stop_event = handle
    stop_event.set()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    if not task.cancelled() and task.exception() is not None:
        logger.warning("mrp audit scheduler stopped with error: %s", task.exception())
