"""独立用友 YonSuite 同步 Worker 入口（供 Docker Compose 独立容器运行，不挂载到 FastAPI lifespan）。"""

import argparse
import asyncio
import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.sync.ys_sync import SYNC_CIRCUIT_BREAKER_DETAIL, YsMirrorSyncRunner, utc_now_naive

logger = logging.getLogger("ironman.sync.worker")


async def run_worker_once() -> dict[str, Any]:
    """执行单轮到期同步单元扫描；受 YS_SYNC_ENABLED 环境变量硬熔断保护。"""
    if not settings.YS_SYNC_ENABLED:
        logger.warning("Worker skipped: %s", SYNC_CIRCUIT_BREAKER_DETAIL)
        return {
            "skipped": True,
            "reason": SYNC_CIRCUIT_BREAKER_DETAIL,
            "processed_units": [],
        }

    now = utc_now_naive()
    processed: list[dict[str, Any]] = []
    runner = YsMirrorSyncRunner()

    async with MainSessionLocal() as db:
        due_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, interval_minutes
                    FROM sync_ys_unit_configs
                    WHERE auto_sync_enabled = true
                      AND (next_run_at IS NULL OR next_run_at <= :now)
                    ORDER BY COALESCE(last_run_at, TIMESTAMP '1970-01-01') ASC
                    LIMIT 10
                    """
                ),
                {"now": now},
            )
        ).mappings().all()

        for row in due_rows:
            unit_key = str(row["id"])
            interval_min = max(5, int(row["interval_minutes"] or 60))
            res = await runner.run_unit_sync(
                db,
                domain=unit_key,
                sync_strategy="incremental",
                operator_id="ys-sync-worker",
            )
            next_run = utc_now_naive() + timedelta(minutes=interval_min)
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_unit_configs
                    SET last_run_at = :now,
                        next_run_at = :next_run,
                        last_run_message = :msg,
                        updated_at = :now
                    WHERE id = :unit_key
                    """
                ),
                {
                    "now": utc_now_naive(),
                    "next_run": next_run,
                    "msg": res["message"],
                    "unit_key": unit_key,
                },
            )
            await db.commit()
            processed.append(res)

    return {
        "skipped": False,
        "mode": runner.mode,
        "processed_units": processed,
    }


async def run_worker_loop(*, once: bool = False) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    poll_seconds = max(10, settings.YS_WORKER_POLL_SECONDS)
    logger.info(
        "Starting Ironman YonSuite sync worker (node_env=%s, enabled=%s, mode=%s, poll=%ss, once=%s)",
        settings.NODE_ENV,
        settings.YS_SYNC_ENABLED,
        settings.YS_SYNC_MODE,
        poll_seconds,
        once,
    )
    try:
        while True:
            try:
                result = await run_worker_once()
                if result.get("skipped"):
                    logger.info(
                        "Sync worker in safe standby (YS_SYNC_ENABLED=false); sleeping %ss",
                        poll_seconds,
                    )
                else:
                    logger.info("Worker tick finished: %s", result)
            except Exception:
                logger.exception("Worker tick encountered an unexpected error")
                if once:
                    raise
            if once:
                break
            await asyncio.sleep(poll_seconds)
    finally:
        await main_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ironman YonSuite Sync Standalone Worker")
    parser.add_argument("--once", action="store_true", help="Run a single worker tick and exit")
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once))


if __name__ == "__main__":
    main()
