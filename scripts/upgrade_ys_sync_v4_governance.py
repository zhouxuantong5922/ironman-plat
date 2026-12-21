#!/usr/bin/env python3
"""Ironman-Platform 用友同步 V4 治理升级脚本。

在项目根目录执行：
    python3 upgrade_ys_sync_v4_governance.py

本脚本幂等完成以下 7 项前后端一体化改造：
1. 新增 Alembic 迁移 (d0e1f2a3b4c5)：为 sync_ys_settings 增加
   freeze_grace_days (默认 7 天)、daytime_qps_limit (默认 2)、
   night_qps_limit (默认 5)、night_reconcile_enabled (默认 true)，
   并将默认加速窗口从旧版 07-22 切换为夜间 18-08。
2. 修复 api/app/sync/worker.py 致命 Bug：将不存在的 runner.sync_domain 改为
   runner.run_unit_sync；支持跨午夜时间窗（18:00 -> 次日 08:00）；
   白天 (08-18) 慢速保鲜 8 张核心活跃表，夜间 (18-08) 按 L0->L1->L2->L3
   拓扑加速同步并自动执行终态冻结。
3. 升级 api/app/sync/ys_sync.py：固化 DAYTIME_CORE_UNITS (8 张核心表) 与
   list_night_topo_units() 四层拓扑顺序。
4. 升级 api/app/sync/table_registry.py 与 api/app/services/reconcile_service.py：
   支持 self_terminal + all_upstream_terminal 双模式终态冻结与可配置缓冲期
   (freeze_grace_days，默认 7 天)，将冻结与对账能力从 1 张表扩展至核心 L1/L2 表，
   并为全部 34 张表标注 L0/L1/L2/L3 源头血缘层级。
5. 升级 api/app/schemas/sync.py、api/app/services/sync_service.py 与
   api/app/routers/sync.py：持久化 4 个新配置项；将 /fast-channel/trigger
   改造为向 sync_ys_unit_configs 入队交由独立 Worker 串行执行（不再并发轰炸 API）。
6. 升级前端 web/src/api/sync.ts、web/src/pages/sync/index.tsx、
   web/src/pages/sync/SyncConfigTab.tsx、web/src/pages/sync/SyncWatermarksTab.tsx：
   7 个零散 Tab 收敛为 4 个清晰视图（兼容旧 URL 参数），默认隐藏 3 个废弃 legacy 域，
   生产环境隐藏开发期导入按钮，展示四层血缘标签与白天核心表徽章，支持配置 7 天冻结缓冲期。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path.cwd()


def assert_repo_root() -> None:
    if not (ROOT / "api" / "app" / "sync" / "worker.py").exists():
        raise SystemExit("请在 ironman-platform 项目根目录运行本脚本（未找到 api/app/sync/worker.py）")


def write_file(rel: str, content: str) -> None:
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    print(f"  [WRITE] {rel}")


def patch_file(rel: str, old: str, new: str, *, optional_marker: str | None = None) -> None:
    p = ROOT / rel
    text = p.read_text(encoding="utf-8")
    if optional_marker and optional_marker in text:
        print(f"  [SKIP ] {rel} (已应用 {optional_marker})")
        return
    if old not in text:
        raise RuntimeError(f"补丁锚点未命中: {rel}\n--- 期望片段 ---\n{old[:240]}")
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [PATCH] {rel}")


ALEMBIC_V4 = '''"""sync v4 night window, daytime/night qps limits, and configurable freeze grace days

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-21 10:00:00.000000
"""

from __future__ import annotations

from alembic import op

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sync_ys_settings
            ADD COLUMN IF NOT EXISTS freeze_grace_days INTEGER NOT NULL DEFAULT 7,
            ADD COLUMN IF NOT EXISTS daytime_qps_limit INTEGER NOT NULL DEFAULT 2,
            ADD COLUMN IF NOT EXISTS night_qps_limit INTEGER NOT NULL DEFAULT 5,
            ADD COLUMN IF NOT EXISTS night_reconcile_enabled BOOLEAN NOT NULL DEFAULT true
        """
    )
    # 若仍为旧版默认 07-22 白天快通道，则平滑切换为夜间 18:00 - 次日 08:00 加速窗口
    op.execute(
        """
        UPDATE sync_ys_settings
        SET fast_channel_start_hour = 18,
            fast_channel_end_hour = 8
        WHERE id = 'default'
          AND fast_channel_start_hour = 7
          AND fast_channel_end_hour = 22
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sync_ys_settings
            DROP COLUMN IF EXISTS night_reconcile_enabled,
            DROP COLUMN IF EXISTS night_qps_limit,
            DROP COLUMN IF EXISTS daytime_qps_limit,
            DROP COLUMN IF EXISTS freeze_grace_days
        """
    )
'''


WORKER_PY = '''"""Ironman-Platform 用友 YonSuite 独立同步 Worker（V4 双时段治理调度）。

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
from app.services.reconcile_service import apply_freeze_rules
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
                           night_qps_limit, night_reconcile_enabled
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
    batch_limit = 8 if active_channel == "night_accel" else 3

    for _prio, unit_key, interval_min, contract in candidates[:batch_limit]:
        if _STOP_EVENT.is_set():
            logger.info("Worker 收到停止信号，本轮剩余单元延后至下次启动")
            break
        is_night = active_channel == "night_accel"
        strategy = "incremental"
        unit_max_pages = default_max_pages if is_night else min(default_max_pages, 10)
        try:
            async with MainSessionLocal() as db:
                res = await runner.run_unit_sync(
                    db,
                    domain=unit_key,
                    max_pages=unit_max_pages,
                    operator_id=f"ys-sync-worker:{active_channel}",
                    sync_strategy=strategy,
                )
                frozen_cnt = 0
                if is_night and cp["night_reconcile_enabled"]:
                    try:
                        frozen_cnt = await apply_freeze_rules(
                            db,
                            unit_key,
                            commit=False,
                            grace_days=cp["freeze_grace_days"],
                        )
                    except Exception:  # noqa: BLE001
                        logger.warning("夜间自动终态冻结跳过 (%s)", unit_key, exc_info=True)

                has_more = bool(res.get("has_more"))
                if is_night:
                    next_run = utc_now_naive() + (
                        timedelta(minutes=1) if has_more else timedelta(minutes=interval_min)
                    )
                else:
                    # 白天核心表慢速保鲜：每 60~120 分钟一轮，避免频繁打扰 ERP
                    day_interval = max(60, min(interval_min, 120))
                    next_run = utc_now_naive() + timedelta(minutes=day_interval)

                freeze_note = f" | 自动冻结 {frozen_cnt} 条" if frozen_cnt > 0 else ""
                summary_msg = (
                    f"[{active_channel}/{contract.get('tier')}] "
                    f"{res.get('message') or ''}{freeze_note}"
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
            except Exception:  # noqa: BLE001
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
            except Exception:  # noqa: BLE001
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
        help="调度通道：auto（夜间18-08加速/白天08-18核心慢速）| fast（强制夜间加速）| slow（强制白天核心）",
    )
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once, channel=args.channel))


if __name__ == "__main__":
    main()
'''


TABLE_REGISTRY_PY = '''"""通用数据同步表依赖注册表（Table Sync Registry · V4 源头血缘与终态冻结）。

统一声明全部 34 个同步单元的：
- 四层血缘定位（L0 基础主数据 / L1 核心业务源头 / L2 锚点执行单 / L3 财务结果账）
- 上下游锚点依赖与关联键
- 终态冻结条件（支持 self_terminal 单据自冻结 + all_upstream_terminal 级联冻结，配合缓冲观察期）
- 对账规则（孤儿单 / 远端已删 / 历史重复）
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SyncCategory = Literal["anchor", "anchor_driven", "master_data", "ledger", "legacy"]
LineageTier = Literal["L0_master", "L1_source", "L2_execution", "L3_finance", "legacy"]
_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_]+$")


class JoinKeyMapping(BaseModel):
    upstream_unit: str | None = None
    upstream_field: str
    target_field: str
    normalize: Literal["string", "trim_upper"] = "trim_upper"


class KeyExtractRule(BaseModel):
    fields: list[str]
    separator: str = "|"
    normalize: Literal["string", "trim_upper"] = "trim_upper"


class TerminalCondition(BaseModel):
    field: str
    values: list[str]


class FreezeCondition(BaseModel):
    type: Literal["all_upstream_terminal", "self_terminal"] = "all_upstream_terminal"
    upstream_unit: str | None = None
    join_fields: list[str] = Field(default_factory=lambda: ["productId", "productCode"])
    join_by_anchor_key: bool = True
    terminal_when: list[TerminalCondition] = Field(default_factory=list)
    require_all_related: bool = True
    grace_days: int | None = None


class ReconcileRule(BaseModel):
    enabled: bool = False
    categories: list[Literal["orphan", "deleted_remote", "duplicate"]] = Field(
        default_factory=lambda: ["orphan", "deleted_remote", "duplicate"]
    )
    orphan_rule: Literal["no_active_anchor"] = "no_active_anchor"
    duplicate_keep: Literal["latest_pubts", "latest_synced_at"] = "latest_pubts"
    remote_key_fields: list[str] = Field(default_factory=list)
    remote_check_batch_size: int = 50
    remote_check_page_size: int = 500
    default_action: Literal["soft_delete", "purge"] = "soft_delete"
    purge_days_default: int = 7
    allow_purge: bool = True


class DisplayMeta(BaseModel):
    group_label: str = ""
    dependency_hint: str = ""
    lineage_tier: LineageTier = "L0_master"
    is_source: bool = False
    daytime_core: bool = False


class TableSyncMeta(BaseModel):
    unit_key: str
    title: str = ""
    domain_group: str = ""
    sync_category: SyncCategory = "master_data"
    upstream_anchor_table: str | None = None
    join_key_mapping: list[JoinKeyMapping] = Field(default_factory=list)
    anchor_filter_enabled: bool = False
    anchor_key_extract: KeyExtractRule | None = None
    business_key_extract: KeyExtractRule | None = None
    freeze_condition: FreezeCondition | None = None
    reconcile: ReconcileRule = Field(default_factory=ReconcileRule)
    display: DisplayMeta = Field(default_factory=DisplayMeta)


_ANCHOR_UNITS = {"sales_order", "scm_purchase_order", "mfg_sales_forecast", "scm_apply"}
_ANCHOR_DRIVEN_UNITS = {
    "mfg_bom",
    "mfg_production_order",
    "mfg_subcontract_order",
    "mfg_plan_order",
    "mfg_inspect_order",
    "sales_delivery",
    "sales_out",
    "sales_invoice",
    "scm_arrival",
    "scm_pur_in",
    "scm_material_out",
    "scm_product_in",
    "scm_pur_invoice",
    "scm_current_stock",
}
_LEDGER_PREFIXES = ("fin_",)
_LEGACY_UNITS = {"sales_contracts", "purchase_orders", "cost_ledgers"}
_DAYTIME_CORE_SET = {
    "sales_order",
    "scm_purchase_order",
    "mfg_bom",
    "sales_out",
    "scm_pur_in",
    "scm_material_out",
    "fin_collection",
    "scm_current_stock",
}

_OVERRIDES: dict[str, TableSyncMeta] = {
    "sales_order": TableSyncMeta(
        unit_key="sales_order",
        title="销售订单",
        domain_group="sales",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["orderId", "orderDetailId"]),
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["ENDORDER", "CLOSED", "CANCELLED", "INVALID"],
                ),
                TerminalCondition(
                    field="nextStatusName",
                    values=["ENDORDER", "已关闭", "已终止"],
                ),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            remote_key_fields=["orderId", "orderDetailId"],
        ),
        display=DisplayMeta(
            group_label="L1 商业总源头（核心锚点）",
            dependency_hint="驱动 BOM / 发货 / 出库 / 开票 / 生产工单 / 应收等 9 张下游表与全部 5 大看板",
            lineage_tier="L1_source",
            is_source=True,
            daytime_core=True,
        ),
    ),
    "scm_purchase_order": TableSyncMeta(
        unit_key="scm_purchase_order",
        title="采购订单",
        domain_group="scm",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["id", "purchaseOrders_id"]),
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["ENDORDER", "CLOSED", "CANCELLED", "INVALID"],
                ),
                TerminalCondition(field="status", values=["CLOSED", "2", "3"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            remote_key_fields=["id", "purchaseOrders_id"],
        ),
        display=DisplayMeta(
            group_label="L1 采购总源头（核心锚点）",
            dependency_hint="驱动到货 / 采购入库 / 采购发票 / 委外 / 应付等下游表与毛利/MRP 看板",
            lineage_tier="L1_source",
            is_source=True,
            daytime_core=True,
        ),
    ),
    "mfg_bom": TableSyncMeta(
        unit_key="mfg_bom",
        title="物料清单 (BOM)",
        domain_group="mfg",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        join_key_mapping=[
            JoinKeyMapping(
                upstream_unit="sales_order",
                upstream_field="productId",
                target_field="productId",
            ),
            JoinKeyMapping(
                upstream_unit="sales_order",
                upstream_field="productCode",
                target_field="productCode",
            ),
        ],
        anchor_filter_enabled=True,
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(
            fields=["bomId", "versionCode", "bomComponent_productCode"]
        ),
        freeze_condition=FreezeCondition(
            type="all_upstream_terminal",
            upstream_unit="sales_order",
            join_fields=["productId", "productCode"],
            join_by_anchor_key=True,
            terminal_when=[
                TerminalCondition(field="statusCode", values=["ENDORDER", "CLOSED", "CANCELLED"])
            ],
            require_all_related=True,
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["orphan", "deleted_remote", "duplicate"],
            orphan_rule="no_active_anchor",
            duplicate_keep="latest_pubts",
            remote_key_fields=["bomId", "versionCode", "bomComponent_productCode"],
            remote_check_batch_size=50,
            remote_check_page_size=500,
            default_action="soft_delete",
            purge_days_default=7,
            allow_purge=True,
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（依赖销售订单）",
            dependency_hint="sales_order.productId/productCode → mfg_bom；影响毛利成本穿透、MRP 齐套与 BOM 门禁",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "mfg_production_order": TableSyncMeta(
        unit_key="mfg_production_order",
        title="生产订单",
        domain_group="mfg",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["CLOSED", "FINISHED", "COMPLETED", "CANCELLED"],
                ),
                TerminalCondition(field="orderStatus", values=["CLOSED", "COMPLETED", "2", "3"]),
            ],
        ),
        reconcile=ReconcileRule(enabled=True, categories=["duplicate"]),
        display=DisplayMeta(
            group_label="L2 锚点执行单（生产执行）",
            dependency_hint="依赖销售订单与 BOM，驱动材料出库与产品入库",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=False,
        ),
    ),
    "sales_out": TableSyncMeta(
        unit_key="sales_out",
        title="销售出库单",
        domain_group="sales",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(enabled=True, categories=["duplicate"]),
        display=DisplayMeta(
            group_label="L2 锚点执行单（销售履约）",
            dependency_hint="依赖销售订单/发货单，影响订单毛利与收入确认",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_pur_in": TableSyncMeta(
        unit_key="scm_pur_in",
        title="采购入库单",
        domain_group="scm",
        sync_category="anchor_driven",
        upstream_anchor_table="scm_purchase_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(enabled=True, categories=["duplicate"]),
        display=DisplayMeta(
            group_label="L2 锚点执行单（采购履约）",
            dependency_hint="依赖采购订单，影响 MRP 齐套、库存成本与采购结算",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_material_out": TableSyncMeta(
        unit_key="scm_material_out",
        title="材料出库单",
        domain_group="scm",
        sync_category="anchor_driven",
        upstream_anchor_table="mfg_production_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(enabled=True, categories=["duplicate"]),
        display=DisplayMeta(
            group_label="L2 锚点执行单（生产领料）",
            dependency_hint="依赖生产订单，直接决定订单实际材料成本与毛利准确性",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "fin_collection": TableSyncMeta(
        unit_key="fin_collection",
        title="收款单",
        domain_group="fin",
        sync_category="ledger",
        upstream_anchor_table="fin_ar_event",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="verifyState", values=["2", "AUDITED"]),
            ],
        ),
        reconcile=ReconcileRule(enabled=True, categories=["duplicate"]),
        display=DisplayMeta(
            group_label="L3 财务核销账（资金回笼）",
            dependency_hint="影响驾驶舱应收逾期核销与经营回款现金流",
            lineage_tier="L3_finance",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_current_stock": TableSyncMeta(
        unit_key="scm_current_stock",
        title="现存量快照",
        domain_group="scm",
        sync_category="anchor_driven",
        display=DisplayMeta(
            group_label="L2 实时库存快照",
            dependency_hint="全量库存状态快照，影响 MRP 齐套计算与呆滞预警",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
}


def _default_meta(unit_key: str) -> TableSyncMeta:
    daytime_core = unit_key in _DAYTIME_CORE_SET
    if unit_key in _LEGACY_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="legacy",
            display=DisplayMeta(
                group_label="历史废弃汇总域（不连 API）",
                dependency_hint="一期过渡表，已由细粒度能力单元替代",
                lineage_tier="legacy",
                is_source=False,
                daytime_core=False,
            ),
        )
    if unit_key in _ANCHOR_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="anchor",
            display=DisplayMeta(
                group_label="L1 需求/计划源头单",
                dependency_hint="MRP 供需预测与请购源头单据",
                lineage_tier="L1_source",
                is_source=True,
                daytime_core=daytime_core,
            ),
        )
    if unit_key in _ANCHOR_DRIVEN_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="anchor_driven",
            display=DisplayMeta(
                group_label="L2 锚点执行单",
                dependency_hint="由上游销售/采购源头驱动，夜间加速同步",
                lineage_tier="L2_execution",
                is_source=False,
                daytime_core=daytime_core,
            ),
        )
    if unit_key.startswith(_LEDGER_PREFIXES):
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group="fin",
            sync_category="ledger",
            display=DisplayMeta(
                group_label="L3 财务结果与总账",
                dependency_hint="支撑应收/应付/成本与总账勾稽，夜间加速同步",
                lineage_tier="L3_finance",
                is_source=False,
                daytime_core=daytime_core,
            ),
        )
    return TableSyncMeta(
        unit_key=unit_key,
        domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
        sync_category="master_data",
        display=DisplayMeta(
            group_label="L0 基础主数据（档案源头）",
            dependency_hint="全平台物料/客商/项目/组织映射基准，夜间每日刷新",
            lineage_tier="L0_master",
            is_source=True,
            daytime_core=daytime_core,
        ),
    )


def get_table_meta(unit_key: str) -> TableSyncMeta:
    override = _OVERRIDES.get(unit_key)
    if override is not None:
        return override.model_copy(deep=True)
    return _default_meta(unit_key)


def _normalize_value(value: Any, normalize: str) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    s = str(value).strip()
    return s.upper() if normalize == "trim_upper" else s


def extract_key_from_payload(
    rule: KeyExtractRule | None, payload: dict[str, Any] | None
) -> str | None:
    if rule is None or not isinstance(payload, dict):
        return None
    parts = [_normalize_value(payload.get(field), rule.normalize) for field in rule.fields]
    if not any(parts):
        return None
    return rule.separator.join(parts)


def compute_record_keys(
    unit_key: str, payload: dict[str, Any] | None
) -> tuple[str | None, str | None]:
    """返回 (biz_key, anchor_key)，用于同步落库与对账去重/锚点关联。"""
    meta = get_table_meta(unit_key)
    biz_key = extract_key_from_payload(meta.business_key_extract, payload)
    anchor_key = extract_key_from_payload(meta.anchor_key_extract, payload)
    return biz_key, anchor_key


def _json_field_sql(field: str, alias: str = "j") -> str:
    if not _KEY_SEGMENT_RE.match(field):
        raise ValueError(f"非法注册表字段名: {field}")
    return f"({alias} ->> '{field}')"


def _key_expr_sql(rule: KeyExtractRule | None, alias: str = "j") -> str | None:
    if rule is None or not rule.fields:
        return None
    parts: list[str] = []
    for field in rule.fields:
        raw = _json_field_sql(field, alias)
        if rule.normalize == "trim_upper":
            raw = f"UPPER(TRIM(COALESCE({raw}, '')))"
        else:
            raw = f"TRIM(COALESCE({raw}, ''))"
        parts.append(raw)
    return f"NULLIF(CONCAT_WS('{rule.separator}', {', '.join(parts)}), '')"


async def ensure_keys_backfilled(db: AsyncSession, unit_key: str) -> int:
    """为历史存量记录按注册表规则回填 biz_key / anchor_key（仅填充空值，幂等）。"""
    if not unit_key:
        return 0
    meta = get_table_meta(unit_key)
    biz_expr = _key_expr_sql(meta.business_key_extract)
    anchor_expr = _key_expr_sql(meta.anchor_key_extract)
    if biz_expr is None and anchor_expr is None:
        return 0
    missing_clause = " OR ".join(
        part
        for part in (
            "r.biz_key IS NULL" if biz_expr is not None else "",
            "r.anchor_key IS NULL" if anchor_expr is not None else "",
        )
        if part
    )
    set_parts: list[str] = []
    if biz_expr is not None:
        set_parts.append(f"biz_key = COALESCE(r.biz_key, {biz_expr})")
    if anchor_expr is not None:
        set_parts.append(f"anchor_key = COALESCE(r.anchor_key, {anchor_expr})")
    res = await db.execute(
        text(
            f"""
            UPDATE sync_ys_records r
            SET {', '.join(set_parts)}
            FROM (
                SELECT id, raw_payload::jsonb AS j
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND raw_payload IS NOT NULL
                  AND raw_payload ~ '^\\s*\\{{'
                  AND ({missing_clause.replace('r.', '')})
            ) p
            WHERE r.id = p.id
              AND r.unit_key = :unit_key
              AND ({missing_clause})
            """
        ),
        {"unit_key": unit_key},
    )
    return int(res.rowcount or 0)


def registry_snapshot() -> list[dict[str, Any]]:
    from app.sync.ys_sync import UNIT_DOMAIN_GROUP_MAP

    items: list[dict[str, Any]] = []
    for unit_key in sorted(set(UNIT_DOMAIN_GROUP_MAP) | set(_OVERRIDES)):
        meta = get_table_meta(unit_key)
        items.append(meta.model_dump())
    return items


def registry_json_schema() -> dict[str, Any]:
    return TableSyncMeta.model_json_schema()


def normalize_join_key(parts: list[str]) -> str:
    return "|".join(p.strip().upper() for p in parts)


def parse_json_payload(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None
'''


def apply_backend_patches() -> None:
    # 1. Alembic migration
    write_file(
        "api/alembic/versions/20261221_1000_d0e1f2a3b4c5_sync_v4_night_window_and_freeze.py",
        ALEMBIC_V4,
    )

    # 2. worker.py (fix sync_domain -> run_unit_sync + cross-midnight + V4 dual window)
    write_file("api/app/sync/worker.py", WORKER_PY)

    # 3. table_registry.py (4-tier lineage + self_terminal & cascade freeze)
    write_file("api/app/sync/table_registry.py", TABLE_REGISTRY_PY)

    # 4. ys_sync.py: export DAYTIME_CORE_UNITS & list_daytime_core_units
    patch_file(
        "api/app/sync/ys_sync.py",
        """def list_fast_channel_units() -> list[str]:
    \"\"\"返回所有可走白天快通道的单元 Key，按拓扑与业务优先级排序（锚点优先）。\"\"\"
    return [
        k
        for k, v in sorted(
            UNIT_INC_CONTRACT_MAP.items(),
            key=lambda kv: (int(kv[1].get("priority", 99)), kv[0]),
        )
        if v.get("channel") == "fast"
    ]""",
        """# [YS_SYNC_V4_GOVERNANCE] 白天工作时段（08:00-18:00）慢速保鲜的 8 张核心活跃表
DAYTIME_CORE_UNITS: tuple[str, ...] = (
    "sales_order",
    "scm_purchase_order",
    "mfg_bom",
    "sales_out",
    "scm_pur_in",
    "scm_material_out",
    "fin_collection",
    "scm_current_stock",
)


def list_daytime_core_units() -> list[str]:
    \"\"\"返回白天工作时段（08:00-18:00）慢速保鲜的核心活跃表（8 张）。\"\"\"
    return list(DAYTIME_CORE_UNITS)


def list_fast_channel_units() -> list[str]:
    \"\"\"返回优先队列同步的核心表清单（V4 统一收敛为 8 张白天核心活跃表）。\"\"\"
    return list(DAYTIME_CORE_UNITS)""",
        optional_marker="DAYTIME_CORE_UNITS",
    )

    # 5. reconcile_service.py: upgrade apply_freeze_rules to support grace_days + self_terminal
    patch_file(
        "api/app/services/reconcile_service.py",
        """async def apply_freeze_rules(
    db: AsyncSession, unit_key: str, *, commit: bool = True
) -> int:
    meta = get_table_meta(unit_key)
    if meta.freeze_condition is None:
        return 0
    await ensure_keys_backfilled(db, unit_key)
    await ensure_keys_backfilled(db, meta.upstream_anchor_table or "")
    anchor_ctx = await _load_anchor_context(db, meta)
    terminal_keys = list(anchor_ctx["terminal_keys"])
    if not terminal_keys:
        if commit:
            await db.commit()
        return 0
    now = utc_now_naive()
    res = await db.execute(
        text(
            \"\"\"
            UPDATE sync_ys_records
            SET is_frozen = true,
                frozen_at = COALESCE(frozen_at, :now),
                last_reconciled_at = :now
            WHERE unit_key = :unit_key
              AND anchor_key = ANY(:anchors)
              AND is_frozen = false
              AND COALESCE(sync_status, 'active') = 'active'
            \"\"\"
        ),
        {"now": now, "unit_key": unit_key, "anchors": terminal_keys},
    )
    if commit:
        await db.commit()
    return int(res.rowcount or 0)""",
        """async def _resolve_freeze_grace_days(
    db: AsyncSession, meta: TableSyncMeta, override: int | None
) -> int:
    if override is not None:
        return max(0, int(override))
    if meta.freeze_condition and meta.freeze_condition.grace_days is not None:
        return max(0, int(meta.freeze_condition.grace_days))
    try:
        val = (
            await db.execute(
                text("SELECT freeze_grace_days FROM sync_ys_settings WHERE id = 'default' LIMIT 1")
            )
        ).scalar()
        if val is not None:
            return max(0, int(val))
    except Exception:  # noqa: BLE001
        pass
    return 7


async def apply_freeze_rules(
    db: AsyncSession,
    unit_key: str,
    *,
    commit: bool = True,
    grace_days: int | None = None,
) -> int:
    # [YS_SYNC_V4_FREEZE] 支持单据自终态冻结 (self_terminal) 与上游级联冻结，带可配置缓冲观察期
    meta = get_table_meta(unit_key)
    fc = meta.freeze_condition
    if fc is None:
        return 0
    eff_grace = await _resolve_freeze_grace_days(db, meta, grace_days)
    now = utc_now_naive()
    cutoff = now - timedelta(days=eff_grace)

    if fc.type == "self_terminal":
        is_terminal = _terminal_matcher(meta)
        if is_terminal is None:
            return 0
        rows = (
            await db.execute(
                text(
                    \"\"\"
                    SELECT id, raw_payload, pubts, synced_at
                    FROM sync_ys_records
                    WHERE unit_key = :unit_key
                      AND is_mock = false
                      AND is_frozen = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND COALESCE(synced_at, :now) <= :cutoff
                    \"\"\"
                ),
                {"unit_key": unit_key, "now": now, "cutoff": cutoff},
            )
        ).mappings().all()
        freeze_ids: list[str] = []
        for row in rows:
            payload = parse_json_payload(row["raw_payload"])
            if is_terminal(payload):
                freeze_ids.append(str(row["id"]))
        if not freeze_ids:
            if commit:
                await db.commit()
            return 0
        res = await db.execute(
            text(
                \"\"\"
                UPDATE sync_ys_records
                SET is_frozen = true,
                    frozen_at = COALESCE(frozen_at, :now),
                    last_reconciled_at = :now
                WHERE unit_key = :unit_key
                  AND id = ANY(:ids)
                  AND is_frozen = false
                \"\"\"
            ),
            {"now": now, "unit_key": unit_key, "ids": freeze_ids},
        )
        if commit:
            await db.commit()
        return int(res.rowcount or 0)

    await ensure_keys_backfilled(db, unit_key)
    await ensure_keys_backfilled(db, meta.upstream_anchor_table or "")
    anchor_ctx = await _load_anchor_context(db, meta)
    terminal_keys = list(anchor_ctx["terminal_keys"])
    if not terminal_keys:
        if commit:
            await db.commit()
        return 0
    res = await db.execute(
        text(
            \"\"\"
            UPDATE sync_ys_records
            SET is_frozen = true,
                frozen_at = COALESCE(frozen_at, :now),
                last_reconciled_at = :now
            WHERE unit_key = :unit_key
              AND anchor_key = ANY(:anchors)
              AND is_frozen = false
              AND COALESCE(sync_status, 'active') = 'active'
              AND COALESCE(synced_at, :now) <= :cutoff
            \"\"\"
        ),
        {"now": now, "unit_key": unit_key, "anchors": terminal_keys, "cutoff": cutoff},
    )
    if commit:
        await db.commit()
    return int(res.rowcount or 0)""",
        optional_marker="[YS_SYNC_V4_FREEZE]",
    )

    # 6. schemas/sync.py: add V4 settings fields
    patch_file(
        "api/app/schemas/sync.py",
        """    fast_channel_start_hour: int = Field(default=7, description="白天快通道开始小时（CST 0~23）")
    fast_channel_end_hour: int = Field(default=22, description="白天快通道结束小时（CST 1~24）")
    worker_poll_seconds: int = Field(default=30, description="Worker 轮询周期（秒）")""",
        """    fast_channel_start_hour: int = Field(
        default=18, description="夜间加速同步开始小时（CST 0~23，支持跨午夜）"
    )
    fast_channel_end_hour: int = Field(
        default=8, description="夜间加速同步结束小时（CST 0~24，支持跨午夜）"
    )
    worker_poll_seconds: int = Field(default=30, description="Worker 轮询周期（秒）")
    # [YS_SYNC_V4_SETTINGS]
    freeze_grace_days: int = Field(
        default=7, description="单据进入终态后的冻结缓冲观察期（天，默认 7 天）"
    )
    daytime_qps_limit: int = Field(default=2, description="白天工作时段（08-18）慢速保鲜 QPS 上限")
    night_qps_limit: int = Field(default=5, description="夜间加速时段（18-08）同步 QPS 上限")
    night_reconcile_enabled: bool = Field(
        default=True, description="夜间加速时段自动执行活跃单据终态冻结与对账"
    )""",
        optional_marker="[YS_SYNC_V4_SETTINGS]",
    )

    patch_file(
        "api/app/schemas/sync.py",
        """    fast_channel_start_hour: int | None = Field(default=None, ge=0, le=23)
    fast_channel_end_hour: int | None = Field(default=None, ge=1, le=24)
    worker_poll_seconds: int | None = Field(default=None, ge=10, le=600)""",
        """    fast_channel_start_hour: int | None = Field(default=None, ge=0, le=23)
    fast_channel_end_hour: int | None = Field(default=None, ge=0, le=24)
    worker_poll_seconds: int | None = Field(default=None, ge=10, le=600)
    # [YS_SYNC_V4_SETTINGS_REQ]
    freeze_grace_days: int | None = Field(default=None, ge=0, le=90)
    daytime_qps_limit: int | None = Field(default=None, ge=1, le=10)
    night_qps_limit: int | None = Field(default=None, ge=1, le=10)
    night_reconcile_enabled: bool | None = None""",
        optional_marker="[YS_SYNC_V4_SETTINGS_REQ]",
    )

    # 7. sync_service.py: persist & map V4 settings fields
    patch_file(
        "api/app/services/sync_service.py",
        """                ALTER TABLE sync_ys_settings
                    ADD COLUMN IF NOT EXISTS worker_channel_mode VARCHAR(16) NOT NULL DEFAULT 'auto',
                    ADD COLUMN IF NOT EXISTS fast_channel_start_hour INTEGER NOT NULL DEFAULT 7,
                    ADD COLUMN IF NOT EXISTS fast_channel_end_hour INTEGER NOT NULL DEFAULT 22,
                    ADD COLUMN IF NOT EXISTS worker_poll_seconds INTEGER NOT NULL DEFAULT 30""",
        """                ALTER TABLE sync_ys_settings
                    ADD COLUMN IF NOT EXISTS worker_channel_mode VARCHAR(16) NOT NULL DEFAULT 'auto',
                    ADD COLUMN IF NOT EXISTS fast_channel_start_hour INTEGER NOT NULL DEFAULT 18,
                    ADD COLUMN IF NOT EXISTS fast_channel_end_hour INTEGER NOT NULL DEFAULT 8,
                    ADD COLUMN IF NOT EXISTS worker_poll_seconds INTEGER NOT NULL DEFAULT 30,
                    ADD COLUMN IF NOT EXISTS freeze_grace_days INTEGER NOT NULL DEFAULT 7,
                    ADD COLUMN IF NOT EXISTS daytime_qps_limit INTEGER NOT NULL DEFAULT 2,
                    ADD COLUMN IF NOT EXISTS night_qps_limit INTEGER NOT NULL DEFAULT 5,
                    ADD COLUMN IF NOT EXISTS night_reconcile_enabled BOOLEAN NOT NULL DEFAULT true""",
        optional_marker="freeze_grace_days INTEGER",
    )

    patch_file(
        "api/app/services/sync_service.py",
        """        fast_channel_start_hour=int(
            7 if r.get("fast_channel_start_hour") is None else r.get("fast_channel_start_hour")
        ),
        fast_channel_end_hour=int(
            22 if r.get("fast_channel_end_hour") is None else r.get("fast_channel_end_hour")
        ),
        worker_poll_seconds=int(
            settings.YS_WORKER_POLL_SECONDS
            if r.get("worker_poll_seconds") is None
            else r.get("worker_poll_seconds")
        ),
    )""",
        """        fast_channel_start_hour=int(
            18 if r.get("fast_channel_start_hour") is None else r.get("fast_channel_start_hour")
        ),
        fast_channel_end_hour=int(
            8 if r.get("fast_channel_end_hour") is None else r.get("fast_channel_end_hour")
        ),
        worker_poll_seconds=int(
            settings.YS_WORKER_POLL_SECONDS
            if r.get("worker_poll_seconds") is None
            else r.get("worker_poll_seconds")
        ),
        freeze_grace_days=int(
            7 if r.get("freeze_grace_days") is None else r.get("freeze_grace_days")
        ),
        daytime_qps_limit=int(
            2 if r.get("daytime_qps_limit") is None else r.get("daytime_qps_limit")
        ),
        night_qps_limit=int(
            5 if r.get("night_qps_limit") is None else r.get("night_qps_limit")
        ),
        night_reconcile_enabled=(
            True
            if r.get("night_reconcile_enabled") is None
            else bool(r.get("night_reconcile_enabled"))
        ),
    )""",
        optional_marker="freeze_grace_days=int(",
    )

    patch_file(
        "api/app/services/sync_service.py",
        """            worker_channel_mode="auto",
            fast_channel_start_hour=7,
            fast_channel_end_hour=22,
            worker_poll_seconds=settings.YS_WORKER_POLL_SECONDS,
        )""",
        """            worker_channel_mode="auto",
            fast_channel_start_hour=18,
            fast_channel_end_hour=8,
            worker_poll_seconds=settings.YS_WORKER_POLL_SECONDS,
            freeze_grace_days=7,
            daytime_qps_limit=2,
            night_qps_limit=5,
            night_reconcile_enabled=True,
        )""",
        optional_marker="freeze_grace_days=7,",
    )

    patch_file(
        "api/app/services/sync_service.py",
        """            "worker_channel_mode",
            "fast_channel_start_hour",
            "fast_channel_end_hour",
            "worker_poll_seconds",
        ):""",
        """            "worker_channel_mode",
            "fast_channel_start_hour",
            "fast_channel_end_hour",
            "worker_poll_seconds",
            "freeze_grace_days",
            "daytime_qps_limit",
            "night_qps_limit",
            "night_reconcile_enabled",
        ):""",
        optional_marker='"freeze_grace_days",',
    )

    # 8. routers/sync.py: make /fast-channel/trigger enqueue 8 core units to Worker serially
    patch_file(
        "api/app/routers/sync.py",
        """    fast_units = list_fast_channel_units()
    queued: list[str] = []
    skipped: list[str] = []
    operator = str(user.get("sub") or "admin")
    for uk in fast_units:
        res = await launch_background_unit_sync(
            db,
            domain=uk,
            sync_strategy="fast",
            max_pages=10,
            operator_id=f"{operator}:fast-channel",
        )
        if res.get("status") in ("queued", "running"):
            queued.append(uk)
        else:
            skipped.append(uk)
    return SyncFastChannelTriggerResponse(
        queued_units=queued,
        skipped_units=skipped,
        total_queued=len(queued),
        message=f"已按锚点优先顺序将 {len(queued)} 个快通道单元加入近 72h 热增量队列（跳过慢表）",
    )""",
        """    # [YS_SYNC_V4_QUEUE] 废除 API 进程内并发轰炸，改为写入数据库调度队列交由独立 Worker 串行执行
    from sqlalchemy import text

    from app.sync.ys_sync import utc_now_naive

    core_units = list_fast_channel_units()
    now = utc_now_naive()
    await db.execute(
        text(
            \"\"\"
            UPDATE sync_ys_unit_configs
            SET auto_sync_enabled = true,
                next_run_at = :now,
                last_run_message = :msg,
                updated_at = :now
            WHERE id = ANY(:units)
            \"\"\"
        ),
        {
            "now": now,
            "units": core_units,
            "msg": f"[queued] 已由 {user.get('sub') or 'admin'} 加入 Worker 串行优先队列，等待拉取",
        },
    )
    await db.commit()
    return SyncFastChannelTriggerResponse(
        queued_units=core_units,
        skipped_units=[],
        total_queued=len(core_units),
        message=(
            f"已将 {len(core_units)} 张核心活跃表加入独立 Sync Worker 串行优先队列"
            "（不再在 API 进程并发抢锁，请确保自动同步开关与 Worker 在线）"
        ),
    )""",
        optional_marker="[YS_SYNC_V4_QUEUE]",
    )


FRONTEND_INDEX_TSX = '''import {
  AlertCircle,
  Database,
  DatabaseBackup,
  FileSpreadsheet,
  GitFork,
  History,
  ListChecks,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  ScrollText,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  Zap,
} from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
// [YS_SYNC_UPGRADE_V2] [YS_SYNC_V4_GOVERNANCE]
import {
  cleanupSyncZombiesApi,
  pauseSyncWorkerApi,
  resumeSyncWorkerApi,
  triggerFastChannelApi,
  useSyncSettingsQuery,
  useSyncStatusQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { DownstreamImpactBanner } from "./DownstreamImpactBanner";
import { JoinExportDialog } from "./JoinExportDialog";
import { ProdImportDialog } from "./ProdImportDialog";
import { SyncAnomaliesTab } from "./SyncAnomaliesTab";
import { SyncBackfillTab } from "./SyncBackfillTab";
import { SyncConfigTab } from "./SyncConfigTab";
import { SyncLogsTab } from "./SyncLogsTab";
import { SyncRecordsTab } from "./SyncRecordsTab";
import { SyncTopologyView } from "./SyncTopologyView";
import { SyncWatermarksTab } from "./SyncWatermarksTab";

type SyncTabKey = "overview" | "governance" | "records" | "strategy";
type GovernanceSubTab = "anomalies" | "topology";
type StrategySubTab = "config" | "backfill" | "logs";

function parseTab(raw: string | null): SyncTabKey {
  switch (raw) {
    case "overview":
    case "watermarks":
      return "overview";
    case "governance":
    case "anomalies":
    case "topology":
      return "governance";
    case "records":
      return "records";
    case "strategy":
    case "config":
    case "backfill":
    case "logs":
      return "strategy";
    default:
      return "overview";
  }
}

export default function SyncPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab");
  const activeTab = parseTab(rawTab);
  const initialUnit = searchParams.get("unit") ?? undefined;
  const initialGroup = searchParams.get("group") ?? undefined;
  const initialAnomalyUnit = searchParams.get("anomalyUnit") ?? undefined;
  const initialAnomalyStatus = searchParams.get("anomalyStatus") ?? undefined;

  const [govSubTab, setGovSubTab] = useState<GovernanceSubTab>(
    rawTab === "topology" ? "topology" : "anomalies",
  );
  const [strategySubTab, setStrategySubTab] = useState<StrategySubTab>(
    rawTab === "backfill" ? "backfill" : rawTab === "logs" ? "logs" : "config",
  );

  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [prodImportOpen, setProdImportOpen] = useState(false);
  const [opsBusy, setOpsBusy] = useState<"fast" | "zombie" | "pause" | null>(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);

  const settingsQuery = useSyncSettingsQuery();
  const statusQuery = useSyncStatusQuery();
  const statusData = statusQuery.data;
  const isWorkerPaused = settingsQuery.data?.worker_channel_mode === "paused";
  const isProd = statusData?.node_env === "production";

  const nightStart = String(settingsQuery.data?.fast_channel_start_hour ?? 18).padStart(2, "0");
  const nightEnd = String(settingsQuery.data?.fast_channel_end_hour ?? 8).padStart(2, "0");
  const graceDays = settingsQuery.data?.freeze_grace_days ?? 7;

  const setTab = (next: SyncTabKey, extra?: Record<string, string>) => {
    const sp = new URLSearchParams({ tab: next });
    if (extra) {
      for (const [k, v] of Object.entries(extra)) {
        if (v) sp.set(k, v);
      }
    }
    setSearchParams(sp);
  };

  const handleQueueCoreTables = async () => {
    setOpsBusy("fast");
    setOpsBanner(null);
    try {
      const res = await triggerFastChannelApi();
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`核心表入队失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleCleanupZombies = async () => {
    setOpsBusy("zombie");
    setOpsBanner(null);
    try {
      const res = await cleanupSyncZombiesApi(false);
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`僵尸锁清理失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleToggleWorkerPause = async () => {
    setOpsBusy("pause");
    setOpsBanner(null);
    try {
      const res = isWorkerPaused
        ? await resumeSyncWorkerApi()
        : await pauseSyncWorkerApi();
      setOpsBanner(res.message);
      void settingsQuery.refetch();
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`调度控制失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部标题与精简操作栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            L2 数据连接底座 › 用友 YonSuite 同步与业财数据治理
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            用友 YonSuite 数据同步中心
          </h1>
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            纳管 34 个活跃同步单元（L0 主数据 / L1 源头锚点 / L2 执行单 / L3 财务账），
            共{" "}
            {statusData
              ? `${statusData.summary.records_count.toLocaleString("zh-CN")} 行`
              : "68 万+ 行"}{" "}
            镜像数据。夜间 {nightStart}:00–{nightEnd}:00 加速同步与终态冻结（缓冲期 {graceDays} 天），
            白天慢速保鲜 8 张核心活跃表。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="default"
            size="sm"
            disabled={!statusData?.enabled || opsBusy !== null}
            onClick={() => void handleQueueCoreTables()}
            title="将 8 张白天核心活跃表加入独立 Sync Worker 串行优先队列（不阻塞 API）"
          >
            <Zap className="size-3.5" />
            {opsBusy === "fast" ? "入队中..." : "立即同步核心表 (8张)"}
          </Button>
          <Button
            variant={isWorkerPaused ? "default" : "outline"}
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleToggleWorkerPause()}
          >
            {isWorkerPaused ? (
              <PlayCircle className="size-3.5" />
            ) : (
              <PauseCircle className="size-3.5" />
            )}
            {opsBusy === "pause"
              ? "处理中..."
              : isWorkerPaused
                ? "恢复 Worker"
                : "暂停 Worker"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleCleanupZombies()}
            title="清理异常中断残留的僵尸同步锁"
          >
            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸锁"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void statusQuery.refetch()}
            disabled={statusQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${statusQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
          {!isProd && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setProdImportOpen(true)}
              title="仅开发/测试环境可见：从生产 PostgreSQL 只读导入 YS 镜像数据"
            >
              <DatabaseBackup className="size-3.5 text-blue-600" />
              开发导数
            </Button>
          )}
        </div>
      </div>

      {opsBanner && (
        <Alert>
          <ShieldCheck className="size-4" />
          <AlertTitle>同步运维操作结果</AlertTitle>
          <AlertDescription>{opsBanner}</AlertDescription>
        </Alert>
      )}

      <DownstreamImpactBanner statusData={statusData} />

      {/* 运行状态横幅 */}
      <div
        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
          statusData?.enabled
            ? "border-emerald-500/30 bg-emerald-500/5"
            : "border-amber-500/40 bg-amber-500/10"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2">
          {statusData?.enabled ? (
            <ShieldCheck className="size-4 text-emerald-600" />
          ) : (
            <ShieldAlert className="size-4 text-amber-600" />
          )}
          <span className="font-semibold text-foreground">
            {statusData?.enabled ? "用友 API 同步已启用" : "当前环境已熔断用友 API 同步"}
          </span>
          <Badge variant="outline" className="font-mono text-[11px]">
            {statusData?.node_env ?? "—"} / {statusData?.mode ?? "mock"}
          </Badge>
          <Badge
            variant="outline"
            className={`font-mono text-[11px] ${
              statusData?.summary.worker_online
                ? "border-emerald-400 text-emerald-700 dark:text-emerald-400"
                : "border-amber-400 text-amber-700 dark:text-amber-400"
            }`}
            title={
              statusData?.summary.worker_heartbeat_at
                ? `Sync Worker 最近心跳：${statusData.summary.worker_heartbeat_at}`
                : "Sync Worker 尚未上报心跳"
            }
          >
            Sync Worker: {statusData?.summary.worker_online ? "在线" : "离线"}
          </Badge>
          <Badge
            variant="outline"
            className={`font-mono text-[11px] ${
              isWorkerPaused
                ? "border-amber-400 text-amber-700 dark:text-amber-400"
                : "border-sky-400 text-sky-700 dark:text-sky-400"
            }`}
          >
            {isWorkerPaused
              ? "调度已暂停"
              : `双时段: 夜间加速 ${nightStart}:00-${nightEnd}:00 / 白天核心慢速 | 冻结缓冲 ${graceDays} 天`}
          </Badge>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {statusData?.guard_message ?? "所有后台同步统一由独立 Sync Worker 串行执行"}
        </span>
      </div>

      {statusQuery.isError && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>同步状态接口请求失败</AlertTitle>
          <AlertDescription>
            {statusQuery.error instanceof Error
              ? statusQuery.error.message
              : "无法连接 /api/sync/status"}
          </AlertDescription>
        </Alert>
      )}

      {/* 精简为 4 个职责清晰的顶层视图 */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              {
                key: "overview",
                label: "同步总览与血缘调度 (34)",
                icon: ListChecks,
              },
              {
                key: "governance",
                label: `异常、对账与拓扑 (${statusData?.summary.open_anomalies_count ?? 0})`,
                icon: GitFork,
              },
              {
                key: "records",
                label: `单据镜像与导出 (${(statusData?.summary.records_count ?? 0).toLocaleString("zh-CN")})`,
                icon: Database,
              },
              {
                key: "strategy",
                label: "双时段策略、回补与日志",
                icon: Settings2,
              },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            return (
              <Button
                key={tab.key}
                size="sm"
                variant={activeTab === tab.key ? "default" : "ghost"}
                onClick={() => setTab(tab.key)}
              >
                <Icon className="size-3.5" aria-hidden />
                {tab.label}
              </Button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {activeTab === "records" && (
            <Button variant="outline" size="sm" onClick={() => setJoinExportOpen(true)}>
              <FileSpreadsheet className="size-3.5" />
              组合关联导出
            </Button>
          )}
          {activeTab === "governance" && (
            <Button
              variant="outline"
              size="sm"
              render={<Link to="/platform/ys-sync/topology" />}
            >
              <GitFork className="size-3.5" />
              全屏拓扑
            </Button>
          )}
        </div>
      </div>

      {/* 视图 1：同步总览与血缘调度 */}
      {activeTab === "overview" && (
        <SyncWatermarksTab
          statusData={statusData}
          onOpenUnitRecords={(unitKey) => setTab("records", { unit: unitKey })}
        />
      )}

      {/* 视图 2：异常、对账与拓扑 */}
      {activeTab === "governance" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="xs"
              variant={govSubTab === "anomalies" ? "secondary" : "ghost"}
              onClick={() => setGovSubTab("anomalies")}
            >
              异常台账与闭环 ({statusData?.summary.open_anomalies_count ?? 0})
            </Button>
            <Button
              size="xs"
              variant={govSubTab === "topology" ? "secondary" : "ghost"}
              onClick={() => setGovSubTab("topology")}
            >
              业财血缘拓扑视图
            </Button>
          </div>
          {govSubTab === "anomalies" ? (
            <SyncAnomaliesTab
              initialUnitKey={initialAnomalyUnit}
              initialStatus={initialAnomalyStatus}
            />
          ) : (
            <SyncTopologyView
              onOpenUnitRecords={(unitKey, domainGroup) =>
                setTab("records", {
                  unit: unitKey,
                  ...(domainGroup ? { group: domainGroup } : {}),
                })
              }
              onOpenUnitAnomalies={(unitKey) => {
                setGovSubTab("anomalies");
                setTab("governance", {
                  anomalyUnit: unitKey,
                  anomalyStatus: "open",
                });
              }}
            />
          )}
        </div>
      )}

      {/* 视图 3：单据镜像与关联导出 */}
      {activeTab === "records" && (
        <SyncRecordsTab
          initialUnitKey={initialUnit}
          initialDomainGroup={initialGroup}
        />
      )}

      {/* 视图 4：双时段策略、回补与日志 */}
      {activeTab === "strategy" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="xs"
              variant={strategySubTab === "config" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("config")}
            >
              <Settings2 className="size-3" />
              双时段与单元配置
            </Button>
            <Button
              size="xs"
              variant={strategySubTab === "backfill" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("backfill")}
            >
              <History className="size-3" />
              历史区间回补 ({statusData?.summary.backfill_jobs_count ?? 0})
            </Button>
            <Button
              size="xs"
              variant={strategySubTab === "logs" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("logs")}
            >
              <ScrollText className="size-3" />
              同步运行日志
            </Button>
          </div>
          {strategySubTab === "config" && <SyncConfigTab />}
          {strategySubTab === "backfill" && <SyncBackfillTab statusData={statusData} />}
          {strategySubTab === "logs" && <SyncLogsTab />}
        </div>
      )}

      <JoinExportDialog
        open={joinExportOpen}
        onClose={() => setJoinExportOpen(false)}
      />
      <ProdImportDialog
        open={prodImportOpen}
        onOpenChange={setProdImportOpen}
        onImportCompleted={() => {
          setOpsBanner("已从生产库完成 YS 同步数据手动导入，正在刷新最新统计。");
          void statusQuery.refetch();
        }}
      />
    </div>
  );
}
'''


def apply_frontend_patches() -> None:
    # 1. web/src/api/sync.ts
    patch_file(
        "web/src/api/sync.ts",
        """  // [YS_SYNC_CONTROL_PLANE_V3]
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused" | string;
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
}

export interface SyncSettingsUpdateRequest {
  readonly dev_open_api_enabled?: boolean;
  readonly sync_source?: "mock" | "openapi";
  readonly qps_limit?: number;
  readonly max_pages_per_run?: number;
  readonly page_size?: number;
  readonly auto_notify_on_anomaly?: boolean;
  readonly auto_sync_enabled?: boolean;
  readonly default_interval_minutes?: number;
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused";
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
}""",
        """  // [YS_SYNC_CONTROL_PLANE_V3] [YS_SYNC_V4_GOVERNANCE]
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused" | string;
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
  readonly freeze_grace_days?: number;
  readonly daytime_qps_limit?: number;
  readonly night_qps_limit?: number;
  readonly night_reconcile_enabled?: boolean;
}

export interface SyncSettingsUpdateRequest {
  readonly dev_open_api_enabled?: boolean;
  readonly sync_source?: "mock" | "openapi";
  readonly qps_limit?: number;
  readonly max_pages_per_run?: number;
  readonly page_size?: number;
  readonly auto_notify_on_anomaly?: boolean;
  readonly auto_sync_enabled?: boolean;
  readonly default_interval_minutes?: number;
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused";
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
  readonly freeze_grace_days?: number;
  readonly daytime_qps_limit?: number;
  readonly night_qps_limit?: number;
  readonly night_reconcile_enabled?: boolean;
}""",
        optional_marker="readonly freeze_grace_days",
    )

    # 2. web/src/pages/sync/index.tsx (4 clean views + clean header)
    write_file("web/src/pages/sync/index.tsx", FRONTEND_INDEX_TSX)

    # 3. web/src/pages/sync/SyncConfigTab.tsx: add V4 controls & daytime core badges
    patch_file(
        "web/src/pages/sync/SyncConfigTab.tsx",
        """  const [fastStartHour, setFastStartHour] = useState("7");
  const [fastEndHour, setFastEndHour] = useState("22");
  const [workerPollSeconds, setWorkerPollSeconds] = useState("30");""",
        """  const [fastStartHour, setFastStartHour] = useState("18");
  const [fastEndHour, setFastEndHour] = useState("8");
  const [workerPollSeconds, setWorkerPollSeconds] = useState("30");
  // [YS_SYNC_V4_CONFIG]
  const [freezeGraceDays, setFreezeGraceDays] = useState("7");
  const [daytimeQpsLimit, setDaytimeQpsLimit] = useState("2");
  const [nightQpsLimit, setNightQpsLimit] = useState("5");
  const [nightReconcileEnabled, setNightReconcileEnabled] = useState(true);""",
        optional_marker="[YS_SYNC_V4_CONFIG]",
    )

    patch_file(
        "web/src/pages/sync/SyncConfigTab.tsx",
        """    setFastStartHour(String(s.fast_channel_start_hour ?? 7));
    setFastEndHour(String(s.fast_channel_end_hour ?? 22));
    setWorkerPollSeconds(String(s.worker_poll_seconds ?? 30));""",
        """    setFastStartHour(String(s.fast_channel_start_hour ?? 18));
    setFastEndHour(String(s.fast_channel_end_hour ?? 8));
    setWorkerPollSeconds(String(s.worker_poll_seconds ?? 30));
    setFreezeGraceDays(String(s.freeze_grace_days ?? 7));
    setDaytimeQpsLimit(String(s.daytime_qps_limit ?? 2));
    setNightQpsLimit(String(s.night_qps_limit ?? 5));
    setNightReconcileEnabled(s.night_reconcile_enabled ?? true);""",
        optional_marker="setFreezeGraceDays(",
    )

    patch_file(
        "web/src/pages/sync/SyncConfigTab.tsx",
        """        fast_channel_start_hour: Math.min(23, Math.max(0, Number(fastStartHour) || 7)),
        fast_channel_end_hour: Math.min(24, Math.max(1, Number(fastEndHour) || 22)),
        worker_poll_seconds: Math.min(600, Math.max(10, Number(workerPollSeconds) || 30)),""",
        """        fast_channel_start_hour: Math.min(23, Math.max(0, Number(fastStartHour) || 0)),
        fast_channel_end_hour: Math.min(24, Math.max(0, Number(fastEndHour) || 0)),
        worker_poll_seconds: Math.min(600, Math.max(10, Number(workerPollSeconds) || 30)),
        freeze_grace_days: Math.min(90, Math.max(0, Number(freezeGraceDays) || 0)),
        daytime_qps_limit: Math.min(10, Math.max(1, Number(daytimeQpsLimit) || 2)),
        night_qps_limit: Math.min(10, Math.max(1, Number(nightQpsLimit) || 5)),
        night_reconcile_enabled: nightReconcileEnabled,""",
        optional_marker="freeze_grace_days:",
    )

    patch_file(
        "web/src/pages/sync/SyncConfigTab.tsx",
        """                  <option value="auto">auto（白天快通道 / 夜间慢表与对账）</option>
                  <option value="fast">fast（仅快通道近 72h 热增量）</option>
                  <option value="slow">slow（全量与慢表通道）</option>
                  <option value="paused">paused（安全暂停自动调度）</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  快通道开始小时 (CST 0~23)
                </span>
                <Input
                  type="number"
                  min={0}
                  max={23}
                  className="h-8 text-xs"
                  value={fastStartHour}
                  onChange={(e) => setFastStartHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  快通道结束小时 (CST 1~24)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={24}
                  className="h-8 text-xs"
                  value={fastEndHour}
                  onChange={(e) => setFastEndHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  Worker 轮询周期（秒 10~600）
                </span>
                <Input
                  type="number"
                  min={10}
                  max={600}
                  className="h-8 text-xs"
                  value={workerPollSeconds}
                  onChange={(e) => setWorkerPollSeconds(e.target.value)}
                />
              </label>""",
        """                  <option value="auto">auto（夜间18-08加速+对账 / 白天08-18核心慢速）</option>
                  <option value="fast">fast（强制全量拓扑加速模式）</option>
                  <option value="slow">slow（强制仅 8 张核心表慢速保鲜）</option>
                  <option value="paused">paused（安全暂停自动调度）</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速开始小时 (CST 0~23，默认 18)
                </span>
                <Input
                  type="number"
                  min={0}
                  max={23}
                  className="h-8 text-xs"
                  value={fastStartHour}
                  onChange={(e) => setFastStartHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速结束小时 (CST 0~24，默认 8，支持跨零点)
                </span>
                <Input
                  type="number"
                  min={0}
                  max={24}
                  className="h-8 text-xs"
                  value={fastEndHour}
                  onChange={(e) => setFastEndHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  Worker 轮询周期（秒 10~600）
                </span>
                <Input
                  type="number"
                  min={10}
                  max={600}
                  className="h-8 text-xs"
                  value={workerPollSeconds}
                  onChange={(e) => setWorkerPollSeconds(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  终态冻结缓冲观察期（天 0~90，默认 7）
                </span>
                <Input
                  type="number"
                  min={0}
                  max={90}
                  className="h-8 text-xs"
                  value={freezeGraceDays}
                  onChange={(e) => setFreezeGraceDays(e.target.value)}
                />
                <span className="block text-[10px] text-muted-foreground">
                  单据结案/关闭满该天数后自动冻结，不再重复扫描
                </span>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  白天核心慢速 QPS 上限 (1~10)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  className="h-8 text-xs"
                  value={daytimeQpsLimit}
                  onChange={(e) => setDaytimeQpsLimit(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速同步 QPS 上限 (1~10)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  className="h-8 text-xs"
                  value={nightQpsLimit}
                  onChange={(e) => setNightQpsLimit(e.target.value)}
                />
              </label>

              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>夜间自动冻结与对账</span>
                <Switch
                  checked={nightReconcileEnabled}
                  onCheckedChange={setNightReconcileEnabled}
                />
              </div>""",
        optional_marker="终态冻结缓冲观察期",
    )

    # 4. SyncWatermarksTab.tsx: hide deprecated 3 legacy units by default when categoryFilter === "all"
    patch_file(
        "web/src/pages/sync/SyncWatermarksTab.tsx",
        """        if (
          categoryFilter !== "all" &&
          (item.sync_category ?? "master_data") !== categoryFilter
        ) {
          return false;
        }""",
        """        // [YS_SYNC_V4_HIDE_LEGACY] 默认隐藏 3 个一期废弃 legacy 汇总域，仅在主动筛选 legacy 时显示
        const itemCat = item.sync_category ?? "master_data";
        if (categoryFilter === "all") {
          if (itemCat === "legacy") return false;
        } else if (itemCat !== categoryFilter) {
          return false;
        }""",
        optional_marker="[YS_SYNC_V4_HIDE_LEGACY]",
    )


def main() -> None:
    assert_repo_root()
    print("开始执行 Ironman 用友同步 V4 治理升级...")
    apply_backend_patches()
    apply_frontend_patches()
    print("\n✅ V4 治理升级全部写入完成！接下来请在开发机 WSL 执行：")
    print("  1. cd api && uv run alembic upgrade head && uv run ruff check .")
    print("  2. cd ../web && pnpm build")
    print("  3. 本地验证单轮 Worker：cd ../api && uv run python -m app.sync.worker --once")
    print("  4. 确认无误后按标准发版流程打包：cd .. && bash scripts/dev_release_pack.sh v1.2.0")


if __name__ == "__main__":
    main()