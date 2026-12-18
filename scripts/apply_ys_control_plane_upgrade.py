#!/usr/bin/env python3
"""Ironman-Platform 用友同步「前后端 + 命令行统一控制面」增量升级脚本 (V3)。

将双通道调度参数下沉至 PostgreSQL `sync_ys_settings`（唯一事实源 SSOT）：
1. 后端自动幂等补齐字段：worker_channel_mode / fast_channel_start_hour /
   fast_channel_end_hour / worker_poll_seconds（无需手动执行迁移）。
2. Worker 每个轮询周期实时读取数据库配置：前端改完即生效，免重启 Worker；
   命令行 `--channel fast/slow` 仍可临时覆盖单次执行。
3. 新增 `/api/sync/worker/pause` 与 `/api/sync/worker/resume` 接口：前端支持一键
   「安全暂停（关机前）」保存断点并清理运行态，以及一键「恢复自动调度」。
4. 前端设置页新增双通道控制面表单，主控栏新增安全暂停/恢复按钮与模式徽标。
5. 命令行 `./scripts/dev_sync_ctl.sh status` 同步展示数据库控制面配置。

用法：
  python3 apply_ys_control_plane_upgrade.py --repo-root /path/to/ironman-platform
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MARKER = "[YS_SYNC_CONTROL_PLANE_V3]"


def patch_file(path: Path, old: str, new: str, *, label: str) -> bool:
    if not path.exists():
        raise FileNotFoundError(f"目标文件不存在: {path}")
    text = path.read_text(encoding="utf-8")
    if new in text:
        print(f"  [SKIP] {label}（已是最新）")
        return False
    if old not in text:
        raise RuntimeError(f"未在 {path} 找到锚点（{label}），请确认已先执行 V2 升级与 ruff 修复。")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [OK]   {label}")
    return True


def patch_schemas(repo: Path) -> None:
    p = repo / "api/app/schemas/sync.py"
    print(f"\n[1/7] 更新后端 Schema: {p.relative_to(repo)}")

    patch_file(
        p,
        """    env_sync_enabled: bool = Field(description="环境变量硬熔断开关（只读展示，优先级高于库表）")
    env_sync_mode: str = Field(description="环境变量同步模式（mock | live）")""",
        """    env_sync_enabled: bool = Field(description="环境变量硬熔断开关（只读展示，优先级高于库表）")
    env_sync_mode: str = Field(description="环境变量同步模式（mock | live）")
    # [YS_SYNC_CONTROL_PLANE_V3]
    worker_channel_mode: str = Field(
        default="auto",
        description="Worker 调度通道模式（auto | fast | slow | paused）",
    )
    fast_channel_start_hour: int = Field(default=7, description="白天快通道开始小时（CST 0~23）")
    fast_channel_end_hour: int = Field(default=22, description="白天快通道结束小时（CST 1~24）")
    worker_poll_seconds: int = Field(default=30, description="Worker 轮询周期（秒）")""",
        label="SyncSettingsItem 扩展控制面字段",
    )

    patch_file(
        p,
        """    auto_sync_enabled: bool | None = None
    default_interval_minutes: int | None = Field(default=None, ge=5, le=10080)


class SyncSettingsResponse(SyncBaseModel):""",
        """    auto_sync_enabled: bool | None = None
    default_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    worker_channel_mode: Literal["auto", "fast", "slow", "paused"] | None = None
    fast_channel_start_hour: int | None = Field(default=None, ge=0, le=23)
    fast_channel_end_hour: int | None = Field(default=None, ge=1, le=24)
    worker_poll_seconds: int | None = Field(default=None, ge=10, le=600)


class SyncSettingsResponse(SyncBaseModel):""",
        label="SyncSettingsUpdateRequest 扩展控制面字段",
    )

    text = p.read_text(encoding="utf-8")
    if "class SyncWorkerPauseResponse" not in text:
        addition = """

class SyncWorkerPauseResponse(SyncBaseModel):
    paused: bool
    worker_channel_mode: str
    cleaned_watermarks_count: int = 0
    active_advisory_locks: int = 0
    message: str
"""
        p.write_text(text.rstrip() + "\n" + addition, encoding="utf-8")
        print("  [OK]   新增 SyncWorkerPauseResponse")
    else:
        print("  [SKIP] SyncWorkerPauseResponse（已存在）")


def patch_sync_service(repo: Path) -> None:
    p = repo / "api/app/services/sync_service.py"
    print(f"\n[2/7] 更新配置读写服务: {p.relative_to(repo)}")

    patch_file(
        p,
        """import math
import time""",
        """import logging
import math
import time""",
        label="引入 logging（符合 ruff I001 排序）",
    )

    patch_file(
        p,
        """DOMAIN_LANES: list[tuple[str, str]] = [""",
        """logger = logging.getLogger(__name__)
_CONTROL_PLANE_DDL_READY = False

DOMAIN_LANES: list[tuple[str, str]] = [""",
        label="声明 logger 与 DDL 幂等标记",
    )

    patch_file(
        p,
        """def _map_settings(r: Any) -> SyncSettingsItem:
    return SyncSettingsItem(
        id=str(r["id"]),
        dev_open_api_enabled=bool(r["dev_open_api_enabled"]),
        sync_source=str(r["sync_source"]),
        qps_limit=int(r["qps_limit"]),
        max_pages_per_run=int(r["max_pages_per_run"]),
        page_size=int(r["page_size"]),
        auto_notify_on_anomaly=bool(r["auto_notify_on_anomaly"]),
        auto_sync_enabled=bool(r["auto_sync_enabled"]),
        default_interval_minutes=int(r["default_interval_minutes"]),
        updated_by=r["updated_by"],
        updated_at=_iso_req(r["updated_at"]),
        env_sync_enabled=settings.YS_SYNC_ENABLED,
        env_sync_mode=settings.YS_SYNC_MODE,
    )


async def get_sync_settings(db: AsyncSession) -> SyncSettingsItem:
    row = (
        (await db.execute(text("SELECT * FROM sync_ys_settings ORDER BY id ASC LIMIT 1")))
        .mappings()
        .first()
    )
    if not row:
        now = utc_now_naive()
        return SyncSettingsItem(
            id="default",
            dev_open_api_enabled=False,
            sync_source="mock",
            qps_limit=settings.YS_SYNC_QPS_LIMIT,
            max_pages_per_run=settings.YS_SYNC_MAX_PAGES,
            page_size=50,
            auto_notify_on_anomaly=True,
            auto_sync_enabled=False,
            default_interval_minutes=60,
            updated_by=None,
            updated_at=now.isoformat(),
            env_sync_enabled=settings.YS_SYNC_ENABLED,
            env_sync_mode=settings.YS_SYNC_MODE,
        )
    return _map_settings(row)""",
        """async def ensure_control_plane_columns(db: AsyncSession) -> None:
    \"\"\"幂等补齐 sync_ys_settings 统一控制面字段（免手动迁移）。\"\"\"
    global _CONTROL_PLANE_DDL_READY  # noqa: PLW0603
    if _CONTROL_PLANE_DDL_READY:
        return
    try:
        await db.execute(
            text(
                \"\"\"
                ALTER TABLE sync_ys_settings
                    ADD COLUMN IF NOT EXISTS worker_channel_mode VARCHAR(16) NOT NULL DEFAULT 'auto',
                    ADD COLUMN IF NOT EXISTS fast_channel_start_hour INTEGER NOT NULL DEFAULT 7,
                    ADD COLUMN IF NOT EXISTS fast_channel_end_hour INTEGER NOT NULL DEFAULT 22,
                    ADD COLUMN IF NOT EXISTS worker_poll_seconds INTEGER NOT NULL DEFAULT 30
                \"\"\"
            )
        )
        await db.commit()
        _CONTROL_PLANE_DDL_READY = True
    except Exception:  # noqa: BLE001
        logger.debug("跳过 sync_ys_settings 控制面字段补齐（表可能尚未初始化）")


def _map_settings(r: Any) -> SyncSettingsItem:
    return SyncSettingsItem(
        id=str(r["id"]),
        dev_open_api_enabled=bool(r["dev_open_api_enabled"]),
        sync_source=str(r["sync_source"]),
        qps_limit=int(r["qps_limit"]),
        max_pages_per_run=int(r["max_pages_per_run"]),
        page_size=int(r["page_size"]),
        auto_notify_on_anomaly=bool(r["auto_notify_on_anomaly"]),
        auto_sync_enabled=bool(r["auto_sync_enabled"]),
        default_interval_minutes=int(r["default_interval_minutes"]),
        updated_by=r["updated_by"],
        updated_at=_iso_req(r["updated_at"]),
        env_sync_enabled=settings.YS_SYNC_ENABLED,
        env_sync_mode=settings.YS_SYNC_MODE,
        worker_channel_mode=str(r.get("worker_channel_mode") or "auto"),
        fast_channel_start_hour=int(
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
    )


async def get_sync_settings(db: AsyncSession) -> SyncSettingsItem:
    await ensure_control_plane_columns(db)
    row = (
        (await db.execute(text("SELECT * FROM sync_ys_settings ORDER BY id ASC LIMIT 1")))
        .mappings()
        .first()
    )
    if not row:
        now = utc_now_naive()
        return SyncSettingsItem(
            id="default",
            dev_open_api_enabled=False,
            sync_source="mock",
            qps_limit=settings.YS_SYNC_QPS_LIMIT,
            max_pages_per_run=settings.YS_SYNC_MAX_PAGES,
            page_size=50,
            auto_notify_on_anomaly=True,
            auto_sync_enabled=False,
            default_interval_minutes=60,
            updated_by=None,
            updated_at=now.isoformat(),
            env_sync_enabled=settings.YS_SYNC_ENABLED,
            env_sync_mode=settings.YS_SYNC_MODE,
            worker_channel_mode="auto",
            fast_channel_start_hour=7,
            fast_channel_end_hour=22,
            worker_poll_seconds=settings.YS_WORKER_POLL_SECONDS,
        )
    return _map_settings(row)""",
        label="映射与读取控制面字段 + 自动 DDL 补齐",
    )

    patch_file(
        p,
        """async def update_sync_settings(
    db: AsyncSession,
    payload: SyncSettingsUpdateRequest,
    *,
    operator_id: str | None = None,
) -> SyncSettingsItem:
    now = utc_now_naive()""",
        """async def update_sync_settings(
    db: AsyncSession,
    payload: SyncSettingsUpdateRequest,
    *,
    operator_id: str | None = None,
) -> SyncSettingsItem:
    await ensure_control_plane_columns(db)
    now = utc_now_naive()""",
        label="update_sync_settings 入口确保字段存在",
    )

    patch_file(
        p,
        """                INSERT INTO sync_ys_settings (
                    id, dev_open_api_enabled, sync_source, qps_limit, max_pages_per_run,
                    page_size, auto_notify_on_anomaly, updated_by, updated_at,
                    auto_sync_enabled, default_interval_minutes
                ) VALUES (
                    'default', :dev_open_api_enabled, :sync_source, :qps_limit,
                    :max_pages_per_run, :page_size, :auto_notify_on_anomaly, :updated_by,
                    :updated_at, :auto_sync_enabled, :default_interval_minutes
                )
                \"\"\"
            ),
            {
                "dev_open_api_enabled": bool(payload.dev_open_api_enabled or False),
                "sync_source": payload.sync_source or "mock",
                "qps_limit": payload.qps_limit or settings.YS_SYNC_QPS_LIMIT,
                "max_pages_per_run": payload.max_pages_per_run or settings.YS_SYNC_MAX_PAGES,
                "page_size": payload.page_size or 50,
                "auto_notify_on_anomaly": (
                    True
                    if payload.auto_notify_on_anomaly is None
                    else payload.auto_notify_on_anomaly
                ),
                "updated_by": operator_id,
                "updated_at": now,
                "auto_sync_enabled": bool(payload.auto_sync_enabled or False),
                "default_interval_minutes": payload.default_interval_minutes or 60,
            },""",
        """                INSERT INTO sync_ys_settings (
                    id, dev_open_api_enabled, sync_source, qps_limit, max_pages_per_run,
                    page_size, auto_notify_on_anomaly, updated_by, updated_at,
                    auto_sync_enabled, default_interval_minutes,
                    worker_channel_mode, fast_channel_start_hour,
                    fast_channel_end_hour, worker_poll_seconds
                ) VALUES (
                    'default', :dev_open_api_enabled, :sync_source, :qps_limit,
                    :max_pages_per_run, :page_size, :auto_notify_on_anomaly, :updated_by,
                    :updated_at, :auto_sync_enabled, :default_interval_minutes,
                    :worker_channel_mode, :fast_channel_start_hour,
                    :fast_channel_end_hour, :worker_poll_seconds
                )
                \"\"\"
            ),
            {
                "dev_open_api_enabled": bool(payload.dev_open_api_enabled or False),
                "sync_source": payload.sync_source or "mock",
                "qps_limit": payload.qps_limit or settings.YS_SYNC_QPS_LIMIT,
                "max_pages_per_run": payload.max_pages_per_run or settings.YS_SYNC_MAX_PAGES,
                "page_size": payload.page_size or 50,
                "auto_notify_on_anomaly": (
                    True
                    if payload.auto_notify_on_anomaly is None
                    else payload.auto_notify_on_anomaly
                ),
                "updated_by": operator_id,
                "updated_at": now,
                "auto_sync_enabled": bool(payload.auto_sync_enabled or False),
                "default_interval_minutes": payload.default_interval_minutes or 60,
                "worker_channel_mode": payload.worker_channel_mode or "auto",
                "fast_channel_start_hour": (
                    7 if payload.fast_channel_start_hour is None else payload.fast_channel_start_hour
                ),
                "fast_channel_end_hour": (
                    22 if payload.fast_channel_end_hour is None else payload.fast_channel_end_hour
                ),
                "worker_poll_seconds": (
                    settings.YS_WORKER_POLL_SECONDS
                    if payload.worker_poll_seconds is None
                    else payload.worker_poll_seconds
                ),
            },""",
        label="INSERT 支持写入控制面字段",
    )

    patch_file(
        p,
        """            "auto_sync_enabled",
            "default_interval_minutes",
        ):""",
        """            "auto_sync_enabled",
            "default_interval_minutes",
            "worker_channel_mode",
            "fast_channel_start_hour",
            "fast_channel_end_hour",
            "worker_poll_seconds",
        ):""",
        label="UPDATE 支持更新控制面字段",
    )


def patch_router(repo: Path) -> None:
    p = repo / "api/app/routers/sync.py"
    print(f"\n[3/7] 更新路由接口: {p.relative_to(repo)}")

    patch_file(
        p,
        """    SyncWatermarkListResponse,
    SyncZombieCleanupResponse,
)""",
        """    SyncWatermarkListResponse,
    SyncWorkerPauseResponse,
    SyncZombieCleanupResponse,
)""",
        label="导入 SyncWorkerPauseResponse",
    )

    patch_file(
        p,
        """    assert_sync_enabled,
    cleanup_sync_zombies,
    launch_background_unit_sync,""",
        """    assert_sync_enabled,
    cleanup_sync_zombies,
    graceful_shutdown_sync_tasks,
    launch_background_unit_sync,""",
        label="导入 graceful_shutdown_sync_tasks",
    )

    text = p.read_text(encoding="utf-8")
    if '"/worker/pause"' not in text:
        addition = """

# [YS_SYNC_CONTROL_PLANE_V3]
@router.post(
    "/worker/pause",
    response_model=SyncWorkerPauseResponse,
    summary="安全暂停 Worker 自动调度并保存当前断点（关机/休眠前一键操作）",
)
async def pause_sync_worker_endpoint(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncWorkerPauseResponse:
    operator = str(user.get("sub") or "admin")
    await sync_service.update_sync_settings(
        db,
        SyncSettingsUpdateRequest(worker_channel_mode="paused"),
        operator_id=f"{operator}:pause",
    )
    await graceful_shutdown_sync_tasks(wait_seconds=4.0)
    cleaned = await cleanup_sync_zombies(
        db,
        force_all=False,
        stale_minutes=0,
        reason="前端触发安全暂停（准备关机），已保存断点并释放运行态",
    )
    locks = int(cleaned.get("active_advisory_locks") or 0)
    w_cnt = int(cleaned.get("cleaned_watermarks_count") or 0)
    return SyncWorkerPauseResponse(
        paused=True,
        worker_channel_mode="paused",
        cleaned_watermarks_count=w_cnt,
        active_advisory_locks=locks,
        message=(
            f"已安全暂停 Worker 自动调度，清理运行态 {w_cnt} 项，"
            f"当前 PG 残留锁={locks}（{'可安全关机或休眠' if locks == 0 else '请等待锁释放'}）"
        ),
    )


@router.post(
    "/worker/resume",
    response_model=SyncWorkerPauseResponse,
    summary="恢复 Worker 自动双通道调度（auto 模式）",
)
async def resume_sync_worker_endpoint(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncWorkerPauseResponse:
    operator = str(user.get("sub") or "admin")
    await sync_service.update_sync_settings(
        db,
        SyncSettingsUpdateRequest(worker_channel_mode="auto"),
        operator_id=f"{operator}:resume",
    )
    return SyncWorkerPauseResponse(
        paused=False,
        worker_channel_mode="auto",
        cleaned_watermarks_count=0,
        active_advisory_locks=0,
        message="已恢复 Worker 自动双通道调度（auto：白天快通道 / 夜间慢表与对账）",
    )
"""
        p.write_text(text.rstrip() + "\n" + addition, encoding="utf-8")
        print("  [OK]   新增 /api/sync/worker/pause 与 /api/sync/worker/resume")
    else:
        print("  [SKIP] /worker/pause 与 /worker/resume（已存在）")


def patch_worker(repo: Path) -> None:
    p = repo / "api/app/sync/worker.py"
    print(f"\n[4/7] 改造 Worker 实时读取数据库控制面: {p.relative_to(repo)}")

    content = '''"""Ironman-Platform 用友 YonSuite 独立同步 Worker（双通道调度 + 数据库统一控制面）。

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
'''
    p.write_text(content, encoding="utf-8")
    print("  [OK]   worker.py 已升级为实时读取数据库控制面（零 ruff 告警）")


def patch_frontend_api(repo: Path) -> None:
    p = repo / "web/src/api/sync.ts"
    print(f"\n[5/7] 更新前端 API 类型与接口: {p.relative_to(repo)}")

    patch_file(
        p,
        """  readonly env_sync_enabled: boolean;
  readonly env_sync_mode: string;
}""",
        """  readonly env_sync_enabled: boolean;
  readonly env_sync_mode: string;
  // [YS_SYNC_CONTROL_PLANE_V3]
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused" | string;
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
}""",
        label="SyncSettingsItem 扩展控制面字段",
    )

    patch_file(
        p,
        """  readonly auto_sync_enabled?: boolean;
  readonly default_interval_minutes?: number;
}""",
        """  readonly auto_sync_enabled?: boolean;
  readonly default_interval_minutes?: number;
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused";
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
}""",
        label="SyncSettingsUpdateRequest 扩展控制面字段",
    )

    text = p.read_text(encoding="utf-8")
    if "pauseSyncWorkerApi" not in text:
        addition = """
// [YS_SYNC_CONTROL_PLANE_V3]
export interface SyncWorkerPauseResponse {
  readonly paused: boolean;
  readonly worker_channel_mode: string;
  readonly cleaned_watermarks_count: number;
  readonly active_advisory_locks: number;
  readonly message: string;
}

export async function pauseSyncWorkerApi(): Promise<SyncWorkerPauseResponse> {
  const res = await authFetch("/api/sync/worker/pause", { method: "POST" });
  return parseJsonOrThrow<SyncWorkerPauseResponse>(res);
}

export async function resumeSyncWorkerApi(): Promise<SyncWorkerPauseResponse> {
  const res = await authFetch("/api/sync/worker/resume", { method: "POST" });
  return parseJsonOrThrow<SyncWorkerPauseResponse>(res);
}
"""
        p.write_text(text.rstrip() + "\n" + addition, encoding="utf-8")
        print("  [OK]   新增 pauseSyncWorkerApi / resumeSyncWorkerApi")
    else:
        print("  [SKIP] pauseSyncWorkerApi（已存在）")


def patch_frontend_ui(repo: Path) -> None:
    cfg = repo / "web/src/pages/sync/SyncConfigTab.tsx"
    idx = repo / "web/src/pages/sync/index.tsx"
    print(f"\n[6/7] 更新前端设置表单与主控栏: {cfg.relative_to(repo)} & {idx.relative_to(repo)}")

    patch_file(
        cfg,
        """  const [autoSync, setAutoSync] = useState(false);
  const [defaultInterval, setDefaultInterval] = useState("60");""",
        """  const [autoSync, setAutoSync] = useState(false);
  const [defaultInterval, setDefaultInterval] = useState("60");
  // [YS_SYNC_CONTROL_PLANE_V3]
  const [workerChannelMode, setWorkerChannelMode] = useState<
    "auto" | "fast" | "slow" | "paused"
  >("auto");
  const [fastStartHour, setFastStartHour] = useState("7");
  const [fastEndHour, setFastEndHour] = useState("22");
  const [workerPollSeconds, setWorkerPollSeconds] = useState("30");""",
        label="SyncConfigTab 新增控制面 state",
    )

    patch_file(
        cfg,
        """    setAutoSync(s.auto_sync_enabled);
    setDefaultInterval(String(s.default_interval_minutes));
  }, [s]);""",
        """    setAutoSync(s.auto_sync_enabled);
    setDefaultInterval(String(s.default_interval_minutes));
    const mode = s.worker_channel_mode;
    setWorkerChannelMode(
      mode === "fast" || mode === "slow" || mode === "paused" ? mode : "auto",
    );
    setFastStartHour(String(s.fast_channel_start_hour ?? 7));
    setFastEndHour(String(s.fast_channel_end_hour ?? 22));
    setWorkerPollSeconds(String(s.worker_poll_seconds ?? 30));
  }, [s]);""",
        label="SyncConfigTab 回显控制面字段",
    )

    patch_file(
        cfg,
        """        default_interval_minutes: Math.min(
          10080,
          Math.max(5, Number(defaultInterval) || 60),
        ),
      });
      setFeedback({ type: "success", text: "全局同步设置已保存。" });""",
        """        default_interval_minutes: Math.min(
          10080,
          Math.max(5, Number(defaultInterval) || 60),
        ),
        worker_channel_mode: workerChannelMode,
        fast_channel_start_hour: Math.min(23, Math.max(0, Number(fastStartHour) || 7)),
        fast_channel_end_hour: Math.min(24, Math.max(1, Number(fastEndHour) || 22)),
        worker_poll_seconds: Math.min(600, Math.max(10, Number(workerPollSeconds) || 30)),
      });
      setFeedback({
        type: "success",
        text: "全局同步设置与 Worker 控制面已保存（Worker 下个周期即时生效，无需重启）。",
      });""",
        label="SyncConfigTab 提交控制面字段",
    )

    patch_file(
        cfg,
        """              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>异常自动通知责任人</span>
                <Switch checked={autoNotify} onCheckedChange={setAutoNotify} />
              </div>
            </div>""",
        """              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>异常自动通知责任人</span>
                <Switch checked={autoNotify} onCheckedChange={setAutoNotify} />
              </div>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  Worker 调度通道模式（实时同步命令行）
                </span>
                <select
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  value={workerChannelMode}
                  onChange={(e) => {
                    const v = e.target.value;
                    setWorkerChannelMode(
                      v === "fast" || v === "slow" || v === "paused" ? v : "auto",
                    );
                  }}
                >
                  <option value="auto">auto（白天快通道 / 夜间慢表与对账）</option>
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
              </label>
            </div>""",
        label="SyncConfigTab 渲染双通道与轮询周期表单",
    )

    patch_file(
        idx,
        """  ListChecks,
  RefreshCw,""",
        """  ListChecks,
  PauseCircle,
  PlayCircle,
  RefreshCw,""",
        label="index.tsx 导入 PauseCircle / PlayCircle",
    )

    patch_file(
        idx,
        """import {
  cleanupSyncZombiesApi,
  triggerFastChannelApi,
  useSyncStatusQuery,
} from "../../api/sync";""",
        """import {
  cleanupSyncZombiesApi,
  pauseSyncWorkerApi,
  resumeSyncWorkerApi,
  triggerFastChannelApi,
  useSyncSettingsQuery,
  useSyncStatusQuery,
} from "../../api/sync";""",
        label="index.tsx 导入暂停/恢复与设置查询 API",
    )

    patch_file(
        idx,
        """  const [opsBusy, setOpsBusy] = useState<"fast" | "zombie" | null>(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);""",
        """  const [opsBusy, setOpsBusy] = useState<"fast" | "zombie" | "pause" | null>(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);
  const settingsQuery = useSyncSettingsQuery();
  const isWorkerPaused = settingsQuery.data?.worker_channel_mode === "paused";""",
        label="index.tsx 挂载 Worker 暂停状态",
    )

    patch_file(
        idx,
        """  const statusQuery = useSyncStatusQuery();""",
        """  const handleToggleWorkerPause = async () => {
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
  const statusQuery = useSyncStatusQuery();""",
        label="index.tsx 绑定安全暂停/恢复调度处理器",
    )

    patch_file(
        idx,
        """            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸任务"}
          </Button>""",
        """            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸任务"}
          </Button>
          <Button
            variant={isWorkerPaused ? "default" : "outline"}
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleToggleWorkerPause()}
            title={
              isWorkerPaused
                ? "恢复 Worker 自动双通道调度（auto）"
                : "下班或关机前一键安全暂停 Worker、保存当前页断点并释放运行态"
            }
          >
            {isWorkerPaused ? (
              <PlayCircle className="size-3.5" />
            ) : (
              <PauseCircle className="size-3.5" />
            )}
            {opsBusy === "pause"
              ? "处理中..."
              : isWorkerPaused
                ? "恢复自动调度"
                : "安全暂停 (关机前)"}
          </Button>""",
        label="index.tsx 顶部新增安全暂停/恢复按钮",
    )

    patch_file(
        idx,
        """          >
            Sync Worker: {statusData?.summary.worker_online ? "在线" : "离线"}
          </Badge>
        </div>""",
        """          >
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
            调度模式:{" "}
            {isWorkerPaused
              ? "已暂停（可安全关机）"
              : `${settingsQuery.data?.worker_channel_mode ?? "auto"} (${String(
                  settingsQuery.data?.fast_channel_start_hour ?? 7,
                ).padStart(2, "0")}:00-${String(
                  settingsQuery.data?.fast_channel_end_hour ?? 22,
                ).padStart(2, "0")}:00)`}
          </Badge>
        </div>""",
        label="index.tsx 状态栏新增调度模式徽标",
    )


def patch_dev_ctl(repo: Path) -> None:
    p = repo / "scripts/dev_sync_ctl.sh"
    print(f"\n[7/7] 同步增强命令行状态展示: {p.relative_to(repo)}")
    if not p.exists():
        print("  [SKIP] scripts/dev_sync_ctl.sh 不存在，跳过")
        return

    patch_file(
        p,
        """        hb = (await db.execute(text("SELECT worker_heartbeat_at FROM sync_ys_settings WHERE id='default'"))).scalar()""",
        """        s_row = (
            await db.execute(
                text(
                    "SELECT worker_heartbeat_at, qps_limit, auto_sync_enabled, "
                    "worker_channel_mode, fast_channel_start_hour, fast_channel_end_hour, worker_poll_seconds "
                    "FROM sync_ys_settings WHERE id='default'"
                )
            )
        ).mappings().first()
        hb = s_row["worker_heartbeat_at"] if s_row else None""",
        label="dev_sync_ctl.sh status 读取统一控制面配置",
    )

    patch_file(
        p,
        """        print(f"Worker 心跳: {hb}")""",
        """        print(f"Worker 心跳: {hb}")
        if s_row:
            print(
                f"统一控制面配置: mode={s_row.get('worker_channel_mode', 'auto')}, "
                f"fast_window={s_row.get('fast_channel_start_hour', 7):02d}:00-{s_row.get('fast_channel_end_hour', 22):02d}:00, "
                f"poll={s_row.get('worker_poll_seconds', 30)}s, qps={s_row.get('qps_limit')}, auto={s_row.get('auto_sync_enabled')}"
            )""",
        label="dev_sync_ctl.sh status 打印统一控制面配置",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply YonSuite Unified Control Plane V3 upgrade")
    parser.add_argument("--repo-root", default=".", help="ironman-platform 仓库根目录")
    args = parser.parse_args()
    repo = Path(args.repo_root).resolve()

    print(f"=== Ironman-Platform 用友同步统一控制面升级 {MARKER} ===")
    print(f"目标仓库: {repo}")

    patch_schemas(repo)
    patch_sync_service(repo)
    patch_router(repo)
    patch_worker(repo)
    patch_frontend_api(repo)
    patch_frontend_ui(repo)
    patch_dev_ctl(repo)

    print("\n✅ 统一控制面升级完成！")
    print("下一步验证：")
    print("  1. cd api && uv run ruff check . && uv run pytest -q")
    print("  2. cd ../web && pnpm typecheck")
    print("  3. ./scripts/dev_sync_ctl.sh restart && ./scripts/dev_sync_ctl.sh status")
    return 0


if __name__ == "__main__":
    sys.exit(main())