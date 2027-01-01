"""Ironman-Platform 用友 YonSuite 独立同步 Worker（V4 双时段治理调度）。

运行方式：
  uv run python -m app.sync.worker                      # 默认按数据库控制面实时调度（推荐）
  uv run python -m app.sync.worker --once --channel fast
  uv run python -m app.sync.worker --once --channel slow

双时段策略（CST，默认支持跨午夜区间）：
  - 夜间加速窗口（默认 18:00 -> 次日 08:00）：按 L0主数据 -> L1源头锚点 -> L2执行单 -> L3财务账
    拓扑顺序加速同步全部到期单元，并自动执行终态冻结（缓冲期由 freeze_grace_days 控制，默认 7 天）。
  - 白天慢速保鲜窗口（默认 08:00 -> 18:00）：仅以低 QPS 慢速保鲜 8 张核心活跃表，避免抢占白天资源。
"""

# [YS_SYNC_UPGRADE_V2] [YS_SYNC_CONTROL_PLANE_V3] [YS_SYNC_V4_GOVERNANCE]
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
from app.services.reconcile_service import (
    apply_freeze_rules,
    run_unit_nightly_auto_reconcile,
)
from app.services.sync_service import ensure_control_plane_columns
from app.sync.ys_sync import (
    DAYTIME_CORE_UNITS,
    LEGACY_SUMMARY_DOMAINS,
    YsMirrorSyncRunner,
    cleanup_sync_zombies,
    get_unit_inc_contract,
    graceful_shutdown_sync_tasks,
    redact_sensitive,
    utc_now_naive,
)

logger = logging.getLogger("ironman.sync.worker")

_STOP_EVENT = asyncio.Event()
_FAST_CONTINUATION_STREAK: dict[str, int] = {}
_MAX_FAST_CONTINUATION_STREAK = 5
_NIGHT_START_HOUR = int(os.getenv("YS_NIGHT_ACCEL_START_HOUR", "18"))
_NIGHT_END_HOUR = int(os.getenv("YS_NIGHT_ACCEL_END_HOUR", "8"))
_DAYTIME_CORE_SET = frozenset(DAYTIME_CORE_UNITS)


def _in_window(start_hour: int, end_hour: int, *, hour_cst: int | None = None) -> bool:
    """判断当前 CST 小时是否处于目标时间窗内（完整支持跨午夜，如 18 -> 8）。"""
    h = (utc_now_naive() + timedelta(hours=8)).hour if hour_cst is None else hour_cst
    if start_hour == end_hour:
        return True
    if start_hour < end_hour:
        return start_hour <= h < end_hour
    return h >= start_hour or h < end_hour


def _in_fast_window(start_hour: int, end_hour: int) -> bool:
    """兼容旧版调用名：判断当前是否处于夜间加速同步窗口。"""
    return _in_window(start_hour, end_hour)


async def _load_control_plane(db: Any) -> dict[str, Any]:
    await ensure_control_plane_columns(db)
    row = (
        (
            await db.execute(
                text(
                    """
                    SELECT worker_channel_mode, fast_channel_start_hour,
                           fast_channel_end_hour, worker_poll_seconds,
                           freeze_grace_days, daytime_qps_limit,
                           night_qps_limit, night_reconcile_enabled,
                           weekday_reconcile_window_days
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
            "fast_channel_start_hour": _NIGHT_START_HOUR,
            "fast_channel_end_hour": _NIGHT_END_HOUR,
            "worker_poll_seconds": max(10, settings.YS_WORKER_POLL_SECONDS),
            "freeze_grace_days": 7,
            "daytime_qps_limit": 2,
            "night_qps_limit": 5,
            "night_reconcile_enabled": True,
            "weekday_reconcile_window_days": settings.YS_WEEKDAY_RECONCILE_WINDOW_DAYS,
        }
    return {
        "worker_channel_mode": str(row.get("worker_channel_mode") or "auto"),
        "fast_channel_start_hour": int(
            _NIGHT_START_HOUR
            if row.get("fast_channel_start_hour") is None
            else row.get("fast_channel_start_hour")
        ),
        "fast_channel_end_hour": int(
            _NIGHT_END_HOUR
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
        "freeze_grace_days": max(
            0,
            int(7 if row.get("freeze_grace_days") is None else row.get("freeze_grace_days")),
        ),
        "daytime_qps_limit": max(
            1,
            int(2 if row.get("daytime_qps_limit") is None else row.get("daytime_qps_limit")),
        ),
        "night_qps_limit": max(
            1,
            int(5 if row.get("night_qps_limit") is None else row.get("night_qps_limit")),
        ),
        "night_reconcile_enabled": (
            True
            if row.get("night_reconcile_enabled") is None
            else bool(row.get("night_reconcile_enabled"))
        ),
        "weekday_reconcile_window_days": max(
            15,
            min(
                730,
                int(
                    settings.YS_WEEKDAY_RECONCILE_WINDOW_DAYS
                    if row.get("weekday_reconcile_window_days") is None
                    else row.get("weekday_reconcile_window_days")
                ),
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

        # 语义映射：
        # - night_accel (对应 cli/db 的 fast): 夜间 18:00-08:00 全量拓扑加速 + 自动终态冻结
        # - day_core    (对应 cli/db 的 slow): 白天 08:00-18:00 仅慢速保鲜 8 张核心活跃表
        if channel_override in ("fast", "slow"):
            active_channel = "night_accel" if channel_override == "fast" else "day_core"
        elif db_mode in ("fast", "slow"):
            active_channel = "night_accel" if db_mode == "fast" else "day_core"
        else:
            active_channel = (
                "night_accel"
                if _in_window(cp["fast_channel_start_hour"], cp["fast_channel_end_hour"])
                else "day_core"
            )

        effective_qps = cp["night_qps_limit"] if active_channel == "night_accel" else cp["daytime_qps_limit"]
        runner = YsMirrorSyncRunner(qps_limit=effective_qps)

        if active_channel == "night_accel":
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_unit_configs
                    SET auto_sync_enabled = true,
                        interval_minutes = GREATEST(interval_minutes, 720),
                        next_run_at = COALESCE(next_run_at, :now),
                        updated_at = :now
                    WHERE id IN ('org_dept', 'org_unit', 'org_role')
                      AND auto_sync_enabled = false
                    """
                ),
                {"now": now},
            )
            await db.commit()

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
        if unit_key in LEGACY_SUMMARY_DOMAINS:
            continue
        interval_min = max(5, int(row["interval_minutes"] or 60))
        contract = get_unit_inc_contract(unit_key)
        # 白天工作时段：仅同步 8 张核心活跃表（慢速低扰保鲜）
        if active_channel == "day_core" and unit_key not in _DAYTIME_CORE_SET:
            continue
        candidates.append((int(contract.get("priority", 50)), unit_key, interval_min, contract))

    candidates.sort(key=lambda item: (item[0], item[1]))
    batch_limit = 8 if active_channel == "night_accel" else 5
    unit_reconcile_touched = 0

    for _prio, unit_key, interval_min, contract in candidates[:batch_limit]:
        if _STOP_EVENT.is_set():
            logger.info("Worker 收到停止信号，本轮剩余单元延后至下次启动")
            break
        is_night = active_channel == "night_accel"
        strategy = "incremental"
        unit_max_pages = max(default_max_pages, 60) if is_night else min(default_max_pages, 10)
        try:
            async with MainSessionLocal() as db:
                res = await runner.run_unit_sync(
                    db,
                    domain=unit_key,
                    max_pages=unit_max_pages,
                    operator_id=f"ys-sync-worker:{active_channel}",
                    sync_strategy=strategy,
                )
                has_more = bool(res.get("has_more"))
                frozen_cnt = 0
                reconcile_note = ""
                if is_night and cp["night_reconcile_enabled"]:
                    if not has_more:
                        # [YS_MIRROR_RECONCILE_V1_6_0] 夜间严格按「同步一表 -> 紧接着自动 API 对账并物理清理一表」顺序执行
                        try:
                            rec_unit = await run_unit_nightly_auto_reconcile(
                                db,
                                unit_key,
                                grace_days=cp["freeze_grace_days"],
                                window_days=cp["weekday_reconcile_window_days"],
                            )
                            if not rec_unit.get("skipped"):
                                frozen_cnt = int(rec_unit.get("frozen_count") or 0)
                                u_soft = int(rec_unit.get("soft_deleted") or 0)
                                u_purged = int(rec_unit.get("purged") or 0)
                                unit_reconcile_touched += u_soft + u_purged
                                if u_soft > 0 or u_purged > 0:
                                    reconcile_note = f" | 自动对账清理 {u_purged or u_soft} 条"
                        except Exception:
                            logger.warning("夜间单表同步后自动对账跳过 (%s)", unit_key, exc_info=True)
                    else:
                        try:
                            frozen_cnt = await apply_freeze_rules(
                                db,
                                unit_key,
                                commit=False,
                                grace_days=cp["freeze_grace_days"],
                            )
                        except Exception:
                            logger.warning("夜间自动终态冻结跳过 (%s)", unit_key, exc_info=True)

                if has_more:
                    streak = _FAST_CONTINUATION_STREAK.get(unit_key, 0) + 1
                    _FAST_CONTINUATION_STREAK[unit_key] = streak
                else:
                    streak = 0
                    _FAST_CONTINUATION_STREAK.pop(unit_key, None)

                if is_night:
                    if has_more and streak <= _MAX_FAST_CONTINUATION_STREAK:
                        next_run = utc_now_naive() + timedelta(minutes=1)
                    else:
                        if has_more and streak > _MAX_FAST_CONTINUATION_STREAK:
                            _FAST_CONTINUATION_STREAK.pop(unit_key, None)
                            backoff_min = max(interval_min, 120)
                            logger.info(
                                "Unit %s reached max fast continuation streak (%s), backing off %sm",
                                unit_key,
                                _MAX_FAST_CONTINUATION_STREAK,
                                backoff_min,
                            )
                            next_run = utc_now_naive() + timedelta(minutes=backoff_min)
                        else:
                            next_run = utc_now_naive() + timedelta(minutes=interval_min)
                else:
                    # 白天核心表慢速保鲜：每 60~120 分钟一轮，避免频繁打扰 ERP
                    day_interval = max(60, min(interval_min, 120))
                    next_run = utc_now_naive() + timedelta(minutes=day_interval)

                freeze_note = f" | 自动冻结 {frozen_cnt} 条" if frozen_cnt > 0 else ""
                summary_msg = (
                    f"[{active_channel}/{contract.get('tier')}] "
                    f"{res.get('message') or ''}{freeze_note}{reconcile_note}"
                )[:500]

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
                        "msg": summary_msg,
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
                            "msg": (
                                f"[{active_channel}] 自动同步失败"
                                f"（{retry_minutes} 分钟后重试）: {err_msg}"
                            )[:500],
                            "unit_key": unit_key,
                        },
                    )
                    await db.commit()
            except Exception:
                logger.exception("Failed to record worker error for unit %s", unit_key)
            processed.append({"domain": unit_key, "status": "failed", "message": err_msg})

    nightly_soft_deleted = 0
    has_more_due_units = len(candidates) > batch_limit
    now_cst_hour = (utc_now_naive() + timedelta(hours=8)).hour
    if active_channel == "night_accel" and not _STOP_EVENT.is_set():
        # 严格优先按「同步一表 -> 对账一表」推进待同步队列；待队列排空（或凌晨 04:00 兜底点）再补扫未触发同步的表
        if cp["night_reconcile_enabled"] and (not has_more_due_units or 4 <= now_cst_hour < 8):
            try:
                from app.services.reconcile_service import run_nightly_auto_reconcile

                async with MainSessionLocal() as db:
                    rec_res = await run_nightly_auto_reconcile(
                        db,
                        purge_days=0,
                        window_days=cp["weekday_reconcile_window_days"],
                    )
                    if not rec_res.get("skipped"):
                        nightly_soft_deleted = int(rec_res.get("total_soft_deleted") or 0) + int(
                            rec_res.get("total_purged") or 0
                        )
                        logger.info(
                            "Nightly sweep auto-reconcile done: soft=%s purged=%s",
                            rec_res.get("total_soft_deleted", 0),
                            rec_res.get("total_purged", 0),
                        )
            except Exception:
                logger.exception("Nightly auto-reconcile encountered an error")

        if processed or unit_reconcile_touched > 0 or nightly_soft_deleted > 0:
            try:
                from app.services.wide_table_refresh_service import refresh_all_wide_tables

                async with MainSessionLocal() as db:
                    wt_res = await refresh_all_wide_tables(db)
                    logger.info("Nightly wide-tables refresh done: %s", wt_res.get("message"))
            except Exception:
                logger.exception("Nightly wide-tables refresh encountered an error")

        try:
            from app.sync.ys_audit_sync import run_nightly_audit_sync

            async with MainSessionLocal() as db:
                audit_res = await run_nightly_audit_sync(db, qps_limit=1.0)
                if not audit_res.get("audit_sync_skipped"):
                    logger.info(
                        "Nightly audit sync done: snapshot=%s counts=%s pruned=%s",
                        audit_res.get("snapshot_rows", 0),
                        audit_res.get("counts", {}),
                        audit_res.get("pruned", {}),
                    )
        except Exception:
            logger.exception("Nightly audit sync encountered an error")
    elif active_channel == "day_core" and not _STOP_EVENT.is_set():
        # [YS_MIRROR_RECONCILE_V1_7_0] L1 日间每小时零API轻量校核（覆盖 15 张闭环核心活跃表，0 撞 429）
        hourly_touched = 0
        try:
            from app.services.reconcile_service import run_hourly_daytime_reconcile

            async with MainSessionLocal() as db:
                hourly_res = await run_hourly_daytime_reconcile(
                    db,
                    core_units=tuple(DAYTIME_CORE_UNITS),
                    interval_minutes=60,
                    refresh_wide_tables=False,
                )
                if not hourly_res.get("skipped"):
                    hourly_touched = int(hourly_res.get("total_soft_deleted") or 0) + int(
                        hourly_res.get("total_purged") or 0
                    )
                    logger.info(
                        "Daytime L1 hourly reconcile done: units=%s soft=%s purged=%s",
                        hourly_res.get("checked_units", 0),
                        hourly_res.get("total_soft_deleted", 0),
                        hourly_res.get("total_purged", 0),
                    )
        except Exception:
            logger.exception("Daytime L1 hourly reconcile encountered an error")

        daytime_synced_ok = any(p.get("status") != "failed" for p in processed)
        if daytime_synced_ok or hourly_touched > 0:
            try:
                from app.services.wide_table_refresh_service import refresh_all_wide_tables

                async with MainSessionLocal() as db:
                    wt_res = await refresh_all_wide_tables(db)
                    logger.info("Daytime wide-tables refresh done: %s", wt_res.get("message"))
            except Exception:
                logger.exception("Daytime wide-tables refresh encountered an error")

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
            # 独立挂载数字员工后台错峰调度（与用友同步解耦，YS_SYNC_ENABLED=false 时仍可受独立总开关控制）
            try:
                from app.services.ai_runtime.scheduler_service import run_due_employee_plans

                async with MainSessionLocal() as ai_db:
                    ai_res = await run_due_employee_plans(ai_db)
                    if ai_res.get("triggered") or ai_res.get("failed"):
                        logger.info("AI employee scheduler tick: triggered=%d failed=%d", len(ai_res.get("triggered", [])), len(ai_res.get("failed", [])))
            except Exception:
                logger.exception("AI employee scheduler tick failed (isolated from YS sync)")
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
        help="调度通道：auto（夜间18-08加速/白天08-18核心慢速）| fast（强制夜间加速）| slow（强制白天核心）",
    )
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once, channel=args.channel))


if __name__ == "__main__":
    main()
