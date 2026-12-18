"""Ironman-Platform 用友 YonSuite 独立同步 Worker（双通道调度 + 数据库统一控制面）。

运行方式：
  uv run python -m app.sync.worker                 # 默认按数据库控制面实时调度（推荐）
  uv run python -m app.sync.worker --once --channel fast
  uv run python -m app.sync.worker --once --channel slow

前端「单元配置与全局设置」修改的通道模式、快通道起止小时、轮询周期均实时生效，无需重启 Worker。
"""

# [YS_SYNC_UPGRADE_V2] [YS_SYNC_CONTROL_PLANE_V3]
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.services.sync_service import ensure_control_plane_columns
from app.sync.ys_sync import (
    YsMirrorSyncRunner,
    cleanup_sync_zombies,
    get_unit_inc_contract,
    graceful_shutdown_sync_tasks,
    redact_sensitive,
    utc_now_naive,
)

logger = logging.getLogger("ironman.sync.worker")

_STOP_EVENT = asyncio.Event()
_FAST_START_HOUR = int(os.getenv("YS_FAST_CHANNEL_START_HOUR", "7"))
_FAST_END_HOUR = int(os.getenv("YS_FAST_CHANNEL_END_HOUR", "22"))


def _in_fast_window(start_hour: int, end_hour: int) -> bool:
    now_cst = utc_now_naive() + timedelta(hours=8)
    return start_hour <= now_cst.hour < end_hour


async def _load_control_plane(db: Any) -> dict[str, Any]:
    await ensure_control_plane_columns(db)
    row = (
        (
            await db.execute(
                text(
                    """
                    SELECT worker_channel_mode, fast_channel_start_hour,
                           fast_channel_end_hour, worker_poll_seconds
                    FROM sync_ys_settings
                    WHERE id = 'default'
                    LIMIT 1
                    """
                )
            )
        )
        .mappings()
        .first()
    )
    if not row:
        return {
            "worker_channel_mode": "auto",
            "fast_channel_start_hour": _FAST_START_HOUR,
            "fast_channel_end_hour": _FAST_END_HOUR,
            "worker_poll_seconds": max(10, settings.YS_WORKER_POLL_SECONDS),
        }
    return {
        "worker_channel_mode": str(row.get("worker_channel_mode") or "auto"),
        "fast_channel_start_hour": int(
            _FAST_START_HOUR
            if row.get("fast_channel_start_hour") is None
            else row.get("fast_channel_start_hour")
        ),
        "fast_channel_end_hour": int(
            _FAST_END_HOUR
            if row.get("fast_channel_end_hour") is None
            else row.get("fast_channel_end_hour")
        ),
        "worker_poll_seconds": max(
            10,
            int(
                settings.YS_WORKER_POLL_SECONDS
                if row.get("worker_poll_seconds") is None
                else row.get("worker_poll_seconds")
            ),
        ),
    }


async def run_worker_once(*, channel_override: str = "auto") -> dict[str, Any]:
    """执行单轮调度，每个周期实时读取 sync_ys_settings 控制面配置。"""
    if not settings.YS_SYNC_ENABLED:
        return {
            "skipped": True,
            "reason": "YS_SYNC_ENABLED=false",
            "processed_units": [],
            "poll_seconds": max(10, settings.YS_WORKER_POLL_SECONDS),
        }

    runner = YsMirrorSyncRunner()
    processed: list[dict[str, Any]] = []
    now = utc_now_naive()

    async with MainSessionLocal() as db:
        cp = await _load_control_plane(db)
        await cleanup_sync_zombies(
            db,
            force_all=False,
            stale_minutes=20,
            reason="Worker 巡检自动释放超时僵尸同步锁",
        )
        await db.execute(
            text(
                "UPDATE sync_ys_settings SET worker_heartbeat_at = :now WHERE id = 'default'"
            ),
            {"now": now},
        )
        await db.commit()

        db_mode = cp["worker_channel_mode"]
        if channel_override == "auto" and db_mode == "paused":
            return {
                "skipped": True,
                "reason": "paused_by_ui",
                "channel": "paused",
                "processed_units": [],
                "poll_seconds": cp["worker_poll_seconds"],
            }

        if channel_override in ("fast", "slow"):
            active_channel = channel_override
        elif db_mode in ("fast", "slow"):
            active_channel = db_mode
        else:
            active_channel = (
                "fast"
                if _in_fast_window(
                    cp["fast_channel_start_hour"], cp["fast_channel_end_hour"]
                )
                else "slow"
            )

        settings_row = (
            (
                await db.execute(
                    text(
                        """
                        SELECT auto_sync_enabled, max_pages_per_run
                        FROM sync_ys_settings
                        WHERE id = 'default'
                        LIMIT 1
                        """
                    )
                )
            )
            .mappings()
            .first()
        )
        global_auto = bool(settings_row["auto_sync_enabled"]) if settings_row else False
        default_max_pages = (
            int(settings_row["max_pages_per_run"])
            if settings_row and settings_row["max_pages_per_run"]
            else settings.YS_SYNC_MAX_PAGES
        )
        if not global_auto:
            return {
                "skipped": True,
                "reason": "sync_ys_settings.auto_sync_enabled=false",
                "channel": active_channel,
                "processed_units": [],
                "poll_seconds": cp["worker_poll_seconds"],
            }

        due_rows = (
            (
                await db.execute(
                    text(
                        """
                        SELECT id, interval_minutes
                        FROM sync_ys_unit_configs
                        WHERE auto_sync_enabled = true
                          AND (next_run_at IS NULL OR next_run_at <= :now)
                        ORDER BY COALESCE(next_run_at, TIMESTAMP '1970-01-01') ASC, id ASC
                        """
                    ),
                    {"now": now},
                )
            )
            .mappings()
            .all()
        )

    candidates: list[tuple[int, str, int, dict[str, Any]]] = []
    for row in due_rows:
        unit_key = str(row["id"])
        interval_min = max(5, int(row["interval_minutes"] or 60))
        contract = get_unit_inc_contract(unit_key)
        if active_channel == "fast" and contract.get("channel") != "fast":
            continue
        candidates.append((int(contract.get("priority", 50)), unit_key, interval_min, contract))

    candidates.sort(key=lambda item: (item[0], item[1]))
    batch_limit = 8 if active_channel == "fast" else 4

    for _prio, unit_key, interval_min, contract in candidates[:batch_limit]:
        if _STOP_EVENT.is_set():
            logger.info("Worker 收到停止信号，本轮剩余单元延后至下次启动")
            break
        strategy = "fast" if active_channel == "fast" else "incremental"
        unit_max_pages = min(default_max_pages, 10) if active_channel == "fast" else default_max_pages
        try:
            async with MainSessionLocal() as db:
                res = await runner.sync_domain(
                    db,
                    domain=unit_key,
                    max_pages=unit_max_pages,
                    operator_id=f"ys-sync-worker:{active_channel}",
                    sync_strategy=strategy,
                )
                has_more = bool(res.get("has_more"))
                eff_interval = min(interval_min, 15) if active_channel == "fast" else interval_min
                next_run = utc_now_naive() + (
                    timedelta(minutes=1)
                    if (has_more and active_channel != "fast")
                    else timedelta(minutes=eff_interval)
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
                        "msg": f"[{active_channel}/{contract.get('tier')}] {res.get('message') or ''}"[:500],
                        "unit_key": unit_key,
                    },
                )
                await db.commit()
                processed.append(res)
        except Exception as exc:  # noqa: BLE001
            err_msg = redact_sensitive(str(getattr(exc, "detail", None) or exc))[:500]
            logger.warning("Worker unit %s (%s) failed: %s", unit_key, active_channel, err_msg)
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
                            "msg": f"[{active_channel}] 自动同步失败（{retry_minutes} 分钟后重试）: {err_msg}"[:500],
                            "unit_key": unit_key,
                        },
                    )
                    await db.commit()
            except Exception:
                logger.exception("Failed to record worker error for unit %s", unit_key)
            processed.append({"domain": unit_key, "status": "failed", "message": err_msg})

    return {
        "skipped": False,
        "channel": active_channel,
        "processed_units": processed,
        "checked_at": utc_now_naive().isoformat(),
        "poll_seconds": cp["worker_poll_seconds"],
    }


def _install_signal_handlers() -> None:
    def _handle(signum: int, _frame: Any) -> None:
        logger.info("Worker caught signal %s, initiating graceful shutdown...", signum)
        _STOP_EVENT.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle)
        except (ValueError, OSError):
            logger.debug("当前环境跳过信号注册: %s", sig)


async def run_worker_loop(*, once: bool = False, channel: str = "auto") -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    _install_signal_handlers()
    poll_seconds = max(10, settings.YS_WORKER_POLL_SECONDS)
    logger.info(
        "Starting Ironman YonSuite sync worker (node_env=%s, enabled=%s, mode=%s, cli_channel=%s)",
        settings.NODE_ENV,
        settings.YS_SYNC_ENABLED,
        settings.YS_SYNC_MODE,
        channel,
    )
    try:
        while not _STOP_EVENT.is_set():
            try:
                result = await run_worker_once(channel_override=channel)
                poll_seconds = max(10, int(result.get("poll_seconds") or poll_seconds))
                if result.get("skipped"):
                    logger.info(
                        "Sync worker standby (%s); sleeping %ss",
                        result.get("reason", "standby"),
                        poll_seconds,
                    )
                else:
                    logger.info(
                        "Worker tick [%s] finished: %s units processed (next poll %ss)",
                        result.get("channel", channel),
                        len(result.get("processed_units", [])),
                        poll_seconds,
                    )
            except Exception:
                logger.exception("Worker tick encountered an unexpected error")
                if once:
                    raise
            if once or _STOP_EVENT.is_set():
                break
            try:
                await asyncio.wait_for(_STOP_EVENT.wait(), timeout=poll_seconds)
            except TimeoutError:
                pass
    finally:
        await graceful_shutdown_sync_tasks(wait_seconds=5.0)
        await main_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ironman YonSuite Sync Standalone Worker")
    parser.add_argument("--once", action="store_true", help="Run a single worker tick and exit")
    parser.add_argument(
        "--channel",
        choices=["auto", "fast", "slow"],
        default="auto",
        help="调度通道：auto（读取前端数据库配置）| fast（强制快通道）| slow（强制慢通道）",
    )
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once, channel=args.channel))


if __name__ == "__main__":
    main()
