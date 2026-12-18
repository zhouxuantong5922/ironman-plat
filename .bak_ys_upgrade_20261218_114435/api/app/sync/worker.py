"""独立用友 YonSuite 同步 Worker 入口（供 Docker Compose 独立容器运行，不挂载到 FastAPI lifespan）。"""

import argparse
import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.sync.ys_sync import (
    SYNC_CIRCUIT_BREAKER_DETAIL,
    YsMirrorSyncRunner,
    redact_sensitive,
    utc_now_naive,
)

logger = logging.getLogger("ironman.sync.worker")

# 单轮 Worker 最多占用的连续运行秒数，超出后剩余到期单元留给下一轮，避免饿死/阻塞服务
_WORKER_TICK_BUDGET_SECONDS = 240.0


async def run_worker_once() -> dict[str, Any]:
    """执行单轮到期同步单元扫描；单域异常隔离、失败退避，未完成回填自动续拉。"""
    if not settings.YS_SYNC_ENABLED:
        logger.warning("Worker skipped: %s", SYNC_CIRCUIT_BREAKER_DETAIL)
        return {
            "skipped": True,
            "reason": SYNC_CIRCUIT_BREAKER_DETAIL,
            "processed_units": [],
        }

    started = time.monotonic()
    now = utc_now_naive()
    processed: list[dict[str, Any]] = []
    runner = YsMirrorSyncRunner()

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                "UPDATE sync_ys_settings SET worker_heartbeat_at = :now WHERE id = 'default'"
            ),
            {"now": now},
        )
        await db.commit()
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
        if time.monotonic() - started >= _WORKER_TICK_BUDGET_SECONDS and processed:
            break
        unit_key = str(row["id"])
        interval_min = max(5, int(row["interval_minutes"] or 60))
        try:
            async with MainSessionLocal() as db:
                res = await runner.run_unit_sync(
                    db,
                    domain=unit_key,
                    sync_strategy="incremental",
                    operator_id="ys-sync-worker",
                )
                has_more = bool(res.get("has_more"))
                # 未完成（断点续拉/待补扫）时 1 分钟后继续，避免长时间等待完整调度间隔
                next_run = utc_now_naive() + (
                    timedelta(minutes=1) if has_more else timedelta(minutes=interval_min)
                )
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
                        "msg": str(res.get("message") or "")[:500],
                        "unit_key": unit_key,
                    },
                )
                await db.commit()
                processed.append(res)
        except Exception as exc:  # noqa: BLE001  单域异常必须隔离，不得中断整轮自动同步
            err_msg = redact_sensitive(str(getattr(exc, "detail", None) or exc))[:500]
            logger.warning("Worker unit %s failed: %s", unit_key, err_msg)
            retry_minutes = max(5, min(interval_min, 15))
            try:
                async with MainSessionLocal() as db:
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
                            "next_run": utc_now_naive() + timedelta(minutes=retry_minutes),
                            "msg": f"自动同步失败（{retry_minutes} 分钟后重试）: {err_msg}",
                            "unit_key": unit_key,
                        },
                    )
                    await db.commit()
            except Exception:
                logger.exception("Worker failed to persist retry schedule for %s", unit_key)
            processed.append(
                {
                    "domain": unit_key,
                    "status": "failed",
                    "has_more": False,
                    "message": err_msg,
                }
            )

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
                    logger.info(
                        "Worker tick finished: %s units processed",
                        len(result.get("processed_units", [])),
                    )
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
