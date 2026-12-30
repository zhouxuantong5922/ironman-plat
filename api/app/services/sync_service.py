import json
import logging
import math
import time
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.schemas.sync import (
    PageMeta,
    SyncAnomalyItem,
    SyncBackfillJobItem,
    SyncLogItem,
    SyncOrgMemberItem,
    SyncRecordItem,
    SyncSettingsItem,
    SyncSettingsUpdateRequest,
    SyncStatusResponse,
    SyncStatusSummary,
    SyncTopologyDomainSummary,
    SyncTopologyEdge,
    SyncTopologyNode,
    SyncTopologyResponse,
    SyncUnitConfigItem,
    SyncUnitConfigUpdateRequest,
    SyncWatermarkItem,
)
from app.sync.table_registry import get_table_meta, registry_snapshot
from app.sync.ys_sync import (
    SYNC_CIRCUIT_BREAKER_DETAIL,
    UNIT_API_CONFIG_MAP,
    compute_watermark_diff,
    get_unit_inc_contract,  # [YS_SYNC_UPGRADE_V2]
    is_background_sync_active,
    is_slice_capable_domain,
    parse_slice_range_extra,
    resolve_unit_meta,
    to_cst_str,
    update_extra_params,
    utc_now_naive,
)

logger = logging.getLogger(__name__)
_CONTROL_PLANE_DDL_READY = False

DOMAIN_LANES: list[tuple[str, str]] = [
    ("org", "L0 组织与权限底座"),
    ("master", "L1 核心基础主档"),
    ("sales", "L2 营销与销售交付"),
    ("scm", "L3 采购与库存闭环"),
    ("mfg", "L4 生产委外与质检"),
    ("fin", "L5 业财往来与总账成本"),
]

TOPOLOGY_EDGES: list[SyncTopologyEdge] = [
    SyncTopologyEdge(
        id="e-org-prj",
        source="org_unit",
        target="master_project",
        kind="explicit",
        label="组织隔离 (org_id)",
        join_fields="org_unit.id ↔ master_project.org",
    ),
    SyncTopologyEdge(
        id="e-prj-so",
        source="master_project",
        target="sales_order",
        kind="ambiguous",
        label="项目号（易漏填）",
        join_fields="master_project.code ↔ sales_order.project_code",
    ),
    SyncTopologyEdge(
        id="e-cust-so",
        source="master_customer",
        target="sales_order",
        kind="explicit",
        label="客户主档 (agentId)",
        join_fields="master_customer.id ↔ sales_order.agentId",
    ),
    SyncTopologyEdge(
        id="e-so-del",
        source="sales_order",
        target="sales_delivery",
        kind="explicit",
        label="推单发货 (sourceid)",
        join_fields="sales_order.id ↔ sales_delivery.sourceid",
    ),
    SyncTopologyEdge(
        id="e-del-out",
        source="sales_delivery",
        target="sales_out",
        kind="explicit",
        label="发货出库 (upcode)",
        join_fields="sales_delivery.code ↔ sales_out.upcode",
    ),
    SyncTopologyEdge(
        id="e-out-sinv",
        source="sales_out",
        target="sales_invoice",
        kind="explicit",
        label="出库开票 (upcode)",
        join_fields="sales_out.code ↔ sales_invoice.upcode",
    ),
    SyncTopologyEdge(
        id="e-so-bom",
        source="sales_order",
        target="mfg_bom",
        kind="explicit",
        label="按单 BOM 展开",
        join_fields="sales_order.material_code ↔ mfg_bom.doc_code",
    ),
    SyncTopologyEdge(
        id="e-bom-mfg",
        source="mfg_bom",
        target="mfg_production_order",
        kind="explicit",
        label="工单用料基准",
        join_fields="mfg_bom.project_code ↔ mfg_production_order.project_code",
    ),
    SyncTopologyEdge(
        id="e-apply-po",
        source="scm_apply",
        target="scm_purchase_order",
        kind="explicit",
        label="请购转采购 (upcode)",
        join_fields="scm_apply.doc_code ↔ scm_purchase_order.upcode",
    ),
    SyncTopologyEdge(
        id="e-po-purin",
        source="scm_purchase_order",
        target="scm_pur_in",
        kind="explicit",
        label="采购入库",
        join_fields="scm_purchase_order.doc_code ↔ scm_pur_in.doc_code",
    ),
    SyncTopologyEdge(
        id="e-purin-pinv",
        source="scm_pur_in",
        target="scm_pur_invoice",
        kind="explicit",
        label="入库结算开票",
        join_fields="scm_pur_in.doc_code ↔ scm_pur_invoice.upcode",
    ),
    SyncTopologyEdge(
        id="e-sinv-ar",
        source="sales_invoice",
        target="fin_ar_event",
        kind="explicit",
        label="开票立账应收",
        join_fields="sales_invoice.doc_code ↔ fin_ar_event.doc_code",
    ),
    SyncTopologyEdge(
        id="e-pinv-ap",
        source="scm_pur_invoice",
        target="fin_ap_event",
        kind="explicit",
        label="采票立账应付",
        join_fields="scm_pur_invoice.doc_code ↔ fin_ap_event.doc_code",
    ),
]

from app.services.join_export_service import (
    JOIN_EXPORT_PRESETS,
    preview_join_export,
    stream_join_export_csv,
)


def _iso(dt: Any) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat()
    return str(dt)


def _iso_req(dt: Any) -> str:
    return _iso(dt) or ""


def _page_meta(page: int, page_size: int, total: int) -> PageMeta:
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return PageMeta(
        page=page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
    )


async def get_sync_status(db: AsyncSession) -> SyncStatusResponse:
    row = (
        (
            await db.execute(
                text(
                    """
                SELECT
                    (SELECT COUNT(*) FROM sync_ys_watermarks) AS watermarks_count,
                    (SELECT COUNT(*) FROM sync_ys_unit_configs) AS unit_configs_count,
                    (SELECT COUNT(*) FROM sync_ys_anomalies) AS anomalies_count,
                    (SELECT COUNT(*) FROM sync_ys_anomalies WHERE status = 'open') AS open_anomalies_count,
                    (SELECT COUNT(*) FROM sync_ys_backfill_jobs) AS backfill_jobs_count,
                    (SELECT COUNT(*) FROM sync_ys_logs) AS logs_count,
                    (SELECT COALESCE(SUM(record_count), 0) FROM sync_ys_watermarks) AS records_count,
                    (SELECT COUNT(*) FROM sync_ys_org_members) AS org_members_count,
                    (SELECT COUNT(*) FROM sync_ys_sales_contracts) AS contracts_count,
                    (SELECT COUNT(*) FROM sync_ys_purchase_orders) AS purchase_orders_count,
                    (SELECT COUNT(*) FROM sync_ys_cost_ledgers) AS cost_ledgers_count,
                    (SELECT COUNT(*) FROM sync_ys_watermarks WHERE status = 'running') AS running_units,
                    (SELECT COUNT(*) FROM sync_ys_watermarks WHERE status = 'queued') AS queued_units,
                    (SELECT COUNT(*) FROM sync_ys_watermarks WHERE status = 'partial') AS partial_units,
                    (SELECT COUNT(*) FROM sync_ys_watermarks WHERE status = 'failed') AS failed_units
                """
                )
            )
        )
        .mappings()
        .one()
    )

    cfg_row = (
        (
            await db.execute(
                text(
                    "SELECT qps_limit, max_pages_per_run, worker_heartbeat_at FROM sync_ys_settings "
                    "ORDER BY CASE WHEN id = 'default' THEN 0 ELSE 1 END, updated_at DESC LIMIT 1"
                )
            )
        )
        .mappings()
        .first()
    )
    effective_qps = (
        min(
            int(cfg_row["qps_limit"]),
            max(1, int(settings.YS_SYNC_QPS_LIMIT or 1)),
        )
        if cfg_row and cfg_row["qps_limit"] is not None
        else max(1, int(settings.YS_SYNC_QPS_LIMIT or 1))
    )
    effective_max_pages = (
        int(cfg_row["max_pages_per_run"])
        if cfg_row and cfg_row["max_pages_per_run"] is not None
        else settings.YS_SYNC_MAX_PAGES
    )

    heartbeat_at = cfg_row["worker_heartbeat_at"] if cfg_row else None
    worker_online = False
    if heartbeat_at is not None:
        online_window = max(120, int(settings.YS_WORKER_POLL_SECONDS or 60) * 2 + 30)
        worker_online = (utc_now_naive() - heartbeat_at) <= timedelta(seconds=online_window)
    creds_ok = bool(settings.YS_BASE_URL and settings.YS_APP_KEY and settings.YS_APP_SECRET)
    guard_msg = "外部同步通道已开启" if settings.YS_SYNC_ENABLED else SYNC_CIRCUIT_BREAKER_DETAIL
    return SyncStatusResponse(
        enabled=settings.YS_SYNC_ENABLED,
        mode=settings.YS_SYNC_MODE,
        qps_limit=effective_qps,
        max_pages=effective_max_pages,
        node_env=settings.NODE_ENV,
        credentials_configured=creds_ok,
        guard_message=guard_msg,
        summary=SyncStatusSummary(
            watermarks_count=int(row["watermarks_count"] or 0),
            unit_configs_count=int(row["unit_configs_count"] or 0),
            anomalies_count=int(row["anomalies_count"] or 0),
            open_anomalies_count=int(row["open_anomalies_count"] or 0),
            backfill_jobs_count=int(row["backfill_jobs_count"] or 0),
            logs_count=int(row["logs_count"] or 0),
            records_count=int(row["records_count"] or 0),
            org_members_count=int(row["org_members_count"] or 0),
            contracts_count=int(row["contracts_count"] or 0),
            purchase_orders_count=int(row["purchase_orders_count"] or 0),
            cost_ledgers_count=int(row["cost_ledgers_count"] or 0),
            running_units=int(row["running_units"] or 0),
            queued_units=int(row["queued_units"] or 0),
            partial_units=int(row["partial_units"] or 0),
            failed_units=int(row["failed_units"] or 0),
            worker_heartbeat_at=_iso(heartbeat_at),
            worker_online=worker_online,
        ),
    )


# 缓存各单元软删除数与去重单据数（30s TTL），避免每 2.5s 轮询全表扫描 62 万行 sync_ys_records
_WM_STATS_CACHE: dict[str, tuple[int, int, int, int]] = {}
_WM_STATS_CACHE_AT: float = 0.0
_WM_STATS_TTL_SECONDS: float = 30.0


def invalidate_watermark_stats_cache() -> None:
    global _WM_STATS_CACHE_AT
    _WM_STATS_CACHE_AT = 0.0


async def _get_watermark_record_stats(
    db: AsyncSession,
) -> dict[str, tuple[int, int, int, int]]:
    global _WM_STATS_CACHE, _WM_STATS_CACHE_AT
    now_mono = time.monotonic()
    if _WM_STATS_CACHE and (now_mono - _WM_STATS_CACHE_AT) < _WM_STATS_TTL_SECONDS:
        return _WM_STATS_CACHE

    stats_rows = (
        (
            await db.execute(
                text(
                    """
                SELECT unit_key,
                       COUNT(*) FILTER (
                           WHERE is_mock = false AND (status = 'DELETED' OR sync_status <> 'active')
                       ) AS deleted_cnt,
                       COUNT(DISTINCT doc_id) FILTER (
                           WHERE is_mock = false AND COALESCE(status, '') <> 'DELETED'
                             AND sync_status = 'active'
                       ) AS doc_cnt,
                       COUNT(*) FILTER (
                           WHERE is_mock = false AND COALESCE(status, '') <> 'DELETED'
                             AND sync_status <> 'active'
                       ) AS isolated_cnt,
                       COUNT(*) FILTER (
                           WHERE is_mock = false AND COALESCE(status, '') <> 'DELETED'
                             AND sync_status = 'active' AND is_frozen = true
                       ) AS frozen_cnt
                FROM sync_ys_records
                GROUP BY unit_key
                """
                )
            )
        )
        .mappings()
        .all()
    )
    _WM_STATS_CACHE = {
        str(s["unit_key"]): (
            int(s["deleted_cnt"] or 0),
            int(s["doc_cnt"] or 0),
            int(s["isolated_cnt"] or 0),
            int(s["frozen_cnt"] or 0),
        )
        for s in stats_rows
    }
    _WM_STATS_CACHE_AT = now_mono
    return _WM_STATS_CACHE


async def list_watermarks(
    db: AsyncSession,
    *,
    domain: str | None = None,
    status_filter: str | None = None,
) -> list[SyncWatermarkItem]:
    # 自动自愈僵尸 running / queued 状态：
    # 仅对“当前进程已无活跃后台任务”且超时的孤儿任务自动解锁，绝不误杀正常排队中的后台任务。
    stale_cutoff = utc_now_naive() - timedelta(minutes=5)
    in_flight_rows = (
        (
            await db.execute(
                text(
                    "SELECT domain, status, updated_at FROM sync_ys_watermarks "
                    "WHERE status IN ('running', 'queued')"
                )
            )
        )
        .mappings()
        .all()
    )
    stale_domains = [
        str(r["domain"])
        for r in in_flight_rows
        if not is_background_sync_active(str(r["domain"]))
        and r["updated_at"] is not None
        and r["updated_at"] < stale_cutoff
    ]
    if stale_domains:
        await db.execute(
            text(
                """
                UPDATE sync_ys_watermarks
                SET status = 'failed',
                    last_error = '同步因网络中断、电脑休眠或服务重启而中止，请重新触发同步',
                    sync_started_at = NULL,
                    sync_phase = NULL,
                    progress_pages = NULL,
                    progress_total_pages = NULL,
                    progress_rows = NULL,
                    eta_seconds = NULL,
                    updated_at = :now
                WHERE domain = ANY(:domains)
                """
            ),
            {"now": utc_now_naive(), "domains": stale_domains},
        )
        await db.commit()

    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if domain:
        clauses.append("w.domain = :domain")
        params["domain"] = domain
    if status_filter:
        clauses.append("w.status = :status_filter")
        params["status_filter"] = status_filter

    sql = f"""
        SELECT w.id, w.domain, w.domain_title, w.sync_mode, w.cursor, w.last_synced_at,
               w.status, w.record_count, uc.remote_total, w.last_error,
               w.created_at, w.updated_at,
               w.sync_started_at, w.sync_phase, w.progress_pages,
               w.progress_total_pages, w.progress_rows, w.eta_seconds,
               uc.backfill_done, uc.backfill_next_page, uc.backfill_started_at,
               uc.auto_sync_enabled, uc.interval_minutes, uc.next_run_at,
               uc.last_run_message, uc.extra_params
        FROM sync_ys_watermarks w
        LEFT JOIN sync_ys_unit_configs uc ON uc.id = w.domain
        WHERE {" AND ".join(clauses)}
        ORDER BY w.domain ASC
    """
    rows = (await db.execute(text(sql), params)).mappings().all()

    # 使用 30s TTL 缓存聚合结果，避免前端 2.5s 轮询时反复全表扫描 62 万行导致卡顿
    stats_map = await _get_watermark_record_stats(db)

    active_mode = (settings.YS_SYNC_MODE or "mock").lower()
    items: list[SyncWatermarkItem] = []
    for r in rows:
        domain_key = str(r["domain"])
        record_count = int(r["record_count"] or 0)
        remote_total = int(r["remote_total"]) if r["remote_total"] is not None else None
        deleted_cnt, doc_cnt, isolated_cnt, frozen_cnt = stats_map.get(
            domain_key, (0, 0, 0, 0)
        )
        api_style = str((UNIT_API_CONFIG_MAP.get(domain_key) or {}).get("style") or "")
        registry_meta = get_table_meta(domain_key)
        slice_capable = is_slice_capable_domain(domain_key)
        slice_range = parse_slice_range_extra(r["extra_params"])
        diff = compute_watermark_diff(
            domain=domain_key,
            mode=active_mode,
            record_count=record_count,
            remote_total=remote_total,
            doc_count=doc_cnt,
            backfill_done=bool(r["backfill_done"]) if r["backfill_done"] is not None else None,
            backfill_next_page=(
                int(r["backfill_next_page"]) if r["backfill_next_page"] is not None else None
            ),
            backfill_started_at=r["backfill_started_at"],
            api_style=api_style,
            status=str(r["status"]) if r["status"] is not None else None,
            last_error=r["last_error"],
            slice_capable=slice_capable,
            slice_range=slice_range,
            isolated_count=isolated_cnt,
            sync_category=registry_meta.sync_category,
        )
        items.append(
            SyncWatermarkItem(
                id=str(r["id"]),
                domain=domain_key,
                domain_title=str(r["domain_title"]),
                sync_mode=active_mode,
                cursor=r["cursor"],
                last_synced_at=_iso(r["last_synced_at"]),
                status=str(r["status"]),
                record_count=record_count,
                remote_total=remote_total,
                deleted_count=deleted_cnt,
                doc_count=doc_cnt,
                last_error=r["last_error"],
                created_at=_iso_req(r["created_at"]),
                updated_at=_iso_req(r["updated_at"]),
                backfill_done=(
                    bool(r["backfill_done"]) if r["backfill_done"] is not None else None
                ),
                backfill_next_page=(
                    int(r["backfill_next_page"]) if r["backfill_next_page"] is not None else None
                ),
                auto_sync_enabled=(
                    bool(r["auto_sync_enabled"]) if r["auto_sync_enabled"] is not None else None
                ),
                interval_minutes=(
                    int(r["interval_minutes"]) if r["interval_minutes"] is not None else None
                ),
                next_run_at=_iso(r["next_run_at"]),
                last_run_message=r["last_run_message"],
                live_supported=bool(diff["live_supported"]),
                diff_state=str(diff["diff_state"]),
                diff_rows=(int(diff["diff_rows"]) if diff["diff_rows"] is not None else None),
                sync_hint=str(diff["sync_hint"]),
                recommended_mode=str(diff["recommended_mode"]),
                current_slice_month=diff["current_slice_month"],
                slice_capable=bool(diff.get("slice_capable")),
                slice_range_start=diff.get("slice_range_start"),
                slice_range_end=diff.get("slice_range_end"),
                sync_phase=r["sync_phase"],
                sync_started_at=_iso(r["sync_started_at"]),
                progress_pages=(
                    int(r["progress_pages"]) if r["progress_pages"] is not None else None
                ),
                progress_total_pages=(
                    int(r["progress_total_pages"])
                    if r["progress_total_pages"] is not None
                    else None
                ),
                progress_rows=(int(r["progress_rows"]) if r["progress_rows"] is not None else None),
                eta_seconds=int(r["eta_seconds"]) if r["eta_seconds"] is not None else None,
                sync_category=registry_meta.sync_category,
                upstream_anchor_table=registry_meta.upstream_anchor_table,
                dependency_hint=registry_meta.display.dependency_hint,
                reconcile_enabled=registry_meta.reconcile.enabled,
                reconcile_purge_days_default=registry_meta.reconcile.purge_days_default,
                isolated_count=isolated_cnt,
                frozen_count=frozen_cnt,
                inc_tier=str(get_unit_inc_contract(domain_key).get("tier") or "D"),
                inc_filter_mode=str(get_unit_inc_contract(domain_key).get("filter_mode") or "full_only"),
                sync_channel=str(get_unit_inc_contract(domain_key).get("channel") or "night_slow"),
            )
        )
    return items


def _map_unit_config(r: Any) -> SyncUnitConfigItem:
    return SyncUnitConfigItem(
        id=str(r["id"]),
        auto_sync_enabled=bool(r["auto_sync_enabled"]),
        interval_minutes=int(r["interval_minutes"]),
        backfill_next_page=int(r["backfill_next_page"]),
        backfill_done=bool(r["backfill_done"]),
        backfill_started_at=r["backfill_started_at"],
        remote_total=int(r["remote_total"]) if r["remote_total"] is not None else None,
        visible_columns=r["visible_columns"],
        extra_params=r["extra_params"],
        last_run_message=r["last_run_message"],
        last_run_at=_iso(r["last_run_at"]),
        next_run_at=_iso(r["next_run_at"]),
        updated_at=_iso_req(r["updated_at"]),
    )


async def list_unit_configs(db: AsyncSession) -> list[SyncUnitConfigItem]:
    rows = (
        (
            await db.execute(
                text(
                    """
                SELECT id, auto_sync_enabled, interval_minutes, backfill_next_page,
                       backfill_done, backfill_started_at, remote_total, visible_columns,
                       extra_params, last_run_message, last_run_at, next_run_at, updated_at
                FROM sync_ys_unit_configs
                ORDER BY id ASC
                """
                )
            )
        )
        .mappings()
        .all()
    )
    return [_map_unit_config(r) for r in rows]


async def update_unit_config(
    db: AsyncSession,
    unit_key: str,
    payload: SyncUnitConfigUpdateRequest,
) -> SyncUnitConfigItem:
    existing = (
        (
            await db.execute(
                text("SELECT * FROM sync_ys_unit_configs WHERE id = :id"),
                {"id": unit_key},
            )
        )
        .mappings()
        .first()
    )
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到同步单元配置: {unit_key}",
        )

    updates: list[str] = ["updated_at = :updated_at"]
    params: dict[str, Any] = {"id": unit_key, "updated_at": utc_now_naive()}
    for field_name in (
        "auto_sync_enabled",
        "interval_minutes",
        "backfill_next_page",
        "backfill_done",
        "visible_columns",
        "extra_params",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            updates.append(f"{field_name} = :{field_name}")
            params[field_name] = val

    await db.execute(
        text(f"UPDATE sync_ys_unit_configs SET {', '.join(updates)} WHERE id = :id"),
        params,
    )
    await db.commit()

    refreshed = (
        (
            await db.execute(
                text("SELECT * FROM sync_ys_unit_configs WHERE id = :id"),
                {"id": unit_key},
            )
        )
        .mappings()
        .one()
    )
    return _map_unit_config(refreshed)


async def ensure_control_plane_columns(db: AsyncSession) -> None:
    """幂等补齐 sync_ys_settings 统一控制面字段（免手动迁移）。"""
    global _CONTROL_PLANE_DDL_READY
    if _CONTROL_PLANE_DDL_READY:
        return
    try:
        await db.execute(
            text(
                """
                ALTER TABLE sync_ys_settings
                    ADD COLUMN IF NOT EXISTS worker_channel_mode VARCHAR(16) NOT NULL DEFAULT 'auto',
                    ADD COLUMN IF NOT EXISTS fast_channel_start_hour INTEGER NOT NULL DEFAULT 18,
                    ADD COLUMN IF NOT EXISTS fast_channel_end_hour INTEGER NOT NULL DEFAULT 8,
                    ADD COLUMN IF NOT EXISTS worker_poll_seconds INTEGER NOT NULL DEFAULT 30,
                    ADD COLUMN IF NOT EXISTS freeze_grace_days INTEGER NOT NULL DEFAULT 7,
                    ADD COLUMN IF NOT EXISTS daytime_qps_limit INTEGER NOT NULL DEFAULT 2,
                    ADD COLUMN IF NOT EXISTS night_qps_limit INTEGER NOT NULL DEFAULT 5,
                    ADD COLUMN IF NOT EXISTS night_reconcile_enabled BOOLEAN NOT NULL DEFAULT true,
                    ADD COLUMN IF NOT EXISTS weekday_reconcile_window_days INTEGER NOT NULL DEFAULT 180,
                    ADD COLUMN IF NOT EXISTS sync_time_scope_mode VARCHAR(24) NOT NULL DEFAULT 'all',
                    ADD COLUMN IF NOT EXISTS sync_time_scope_value INTEGER NOT NULL DEFAULT 2026
                """
            )
        )
        await db.commit()
        from app.services.reconcile_service import ensure_reconcile_log_action_constraint

        await ensure_reconcile_log_action_constraint(db)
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
        weekday_reconcile_window_days=int(
            settings.YS_WEEKDAY_RECONCILE_WINDOW_DAYS
            if r.get("weekday_reconcile_window_days") is None
            else r.get("weekday_reconcile_window_days")
        ),
        sync_time_scope_mode=str(r.get("sync_time_scope_mode") or "all"),
        sync_time_scope_value=int(
            2026 if r.get("sync_time_scope_value") is None else r.get("sync_time_scope_value")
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
            fast_channel_start_hour=18,
            fast_channel_end_hour=8,
            worker_poll_seconds=settings.YS_WORKER_POLL_SECONDS,
            freeze_grace_days=7,
            daytime_qps_limit=2,
            night_qps_limit=5,
            night_reconcile_enabled=True,
            weekday_reconcile_window_days=settings.YS_WEEKDAY_RECONCILE_WINDOW_DAYS,
        )
    return _map_settings(row)


async def update_sync_settings(
    db: AsyncSession,
    payload: SyncSettingsUpdateRequest,
    *,
    operator_id: str | None = None,
) -> SyncSettingsItem:
    await ensure_control_plane_columns(db)
    now = utc_now_naive()
    row = (
        (await db.execute(text("SELECT id FROM sync_ys_settings WHERE id = 'default'")))
        .mappings()
        .first()
    )

    if not row:
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_settings (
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
                """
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
            },
        )
    else:
        updates = ["updated_at = :updated_at", "updated_by = :updated_by"]
        params: dict[str, Any] = {"updated_at": now, "updated_by": operator_id}
        for field_name in (
            "dev_open_api_enabled",
            "sync_source",
            "qps_limit",
            "max_pages_per_run",
            "page_size",
            "auto_notify_on_anomaly",
            "auto_sync_enabled",
            "default_interval_minutes",
            "worker_channel_mode",
            "fast_channel_start_hour",
            "fast_channel_end_hour",
            "worker_poll_seconds",
            "freeze_grace_days",
            "daytime_qps_limit",
            "night_qps_limit",
            "night_reconcile_enabled",
            "weekday_reconcile_window_days",
            "sync_time_scope_mode",
            "sync_time_scope_value",
        ):
            val = getattr(payload, field_name)
            if val is not None:
                updates.append(f"{field_name} = :{field_name}")
                params[field_name] = val
        await db.execute(
            text(f"UPDATE sync_ys_settings SET {', '.join(updates)} WHERE id = 'default'"),
            params,
        )

    await db.commit()
    return await get_sync_settings(db)


async def list_sync_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    domain: str | None = None,
    status_filter: str | None = None,
    mode: str | None = None,
) -> tuple[list[SyncLogItem], PageMeta]:
    # [YS_SYNC_V125_LOG_TITLES] 关联水位中文名称，并支持按中文名称或英文编码模糊筛选
    from app.sync.table_registry import get_table_meta
    from app.sync.ys_sync import UNIT_DOMAIN_GROUP_MAP

    wm_title_rows = (
        await db.execute(text("SELECT domain, domain_title FROM sync_ys_watermarks"))
    ).mappings().all()
    title_map: dict[str, str] = {}
    for uk, (_, cn) in UNIT_DOMAIN_GROUP_MAP.items():
        meta_title = (get_table_meta(uk).title or "").strip()
        title_map[uk] = meta_title or cn or uk
    for wr in wm_title_rows:
        uk = str(wr["domain"])
        wt = str(wr["domain_title"] or "").strip()
        if wt and uk not in title_map:
            title_map[uk] = wt

    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if domain:
        kw = domain.strip().lower()
        matched_domains = [
            uk for uk, cn in title_map.items() if kw in uk.lower() or kw in cn.lower()
        ]
        if matched_domains:
            clauses.append("(domain = ANY(:matched_domains) OR LOWER(domain) LIKE :domain_like)")
            params["matched_domains"] = matched_domains
            params["domain_like"] = f"%{kw}%"
        else:
            clauses.append("LOWER(domain) LIKE :domain_like")
            params["domain_like"] = f"%{kw}%"
    if status_filter:
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if mode:
        clauses.append("mode = :mode")
        params["mode"] = mode

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(text(f"SELECT COUNT(*) FROM sync_ys_logs WHERE {where_sql}"), params)
        ).scalar()
        or 0
    )
    offset = (page - 1) * page_size
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT id, batch_no, domain, mode, idempotency_key, record_count,
                       duration_ms, status, message, operator_id, created_at
                FROM sync_ys_logs
                WHERE {where_sql}
                ORDER BY created_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
        )
        .mappings()
        .all()
    )

    items = [
        SyncLogItem(
            id=str(r["id"]),
            batch_no=str(r["batch_no"]),
            domain=str(r["domain"]),
            domain_title=title_map.get(str(r["domain"]), str(r["domain"])),
            mode=str(r["mode"]),
            idempotency_key=str(r["idempotency_key"]),
            record_count=int(r["record_count"] or 0),
            duration_ms=int(r["duration_ms"] or 0),
            status=str(r["status"]),
            message=r["message"],
            operator_id=r["operator_id"],
            created_at=_iso_req(r["created_at"]),
        )
        for r in rows
    ]
    return items, _page_meta(page, page_size, total)


def _map_anomaly(r: Any) -> SyncAnomalyItem:
    return SyncAnomalyItem(
        id=str(r["id"]),
        fingerprint=str(r["fingerprint"]),
        rule_code=str(r["rule_code"]),
        severity=str(r["severity"]),
        domain_group=str(r["domain_group"]),
        unit_key=str(r["unit_key"]),
        unit_title=str(r["unit_title"]),
        doc_code=r["doc_code"],
        project_code=r["project_code"],
        title=str(r["title"]),
        detail=str(r["detail"]),
        upstream_impact=str(r["upstream_impact"]),
        downstream_impact=str(r["downstream_impact"]),
        owner_role=str(r["owner_role"]),
        owner_name=r["owner_name"],
        assignee_user_id=r["assignee_user_id"],
        assignee_user_name=r["assignee_user_name"],
        notification_status=str(r["notification_status"]),
        notified_at=_iso(r["notified_at"]),
        status=str(r["status"]),
        detected_at=_iso_req(r["detected_at"]),
        updated_at=_iso_req(r["updated_at"]),
    )


async def list_anomalies(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    status_filter: str | None = None,
    severity: str | None = None,
    domain_group: str | None = None,
    unit_key: str | None = None,
    rule_code: str | None = None,
    owner_role: str | None = None,
    owner_name: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
) -> tuple[list[SyncAnomalyItem], PageMeta]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if status_filter and status_filter != "all":
        if status_filter == "unresolved":
            clauses.append("status <> 'resolved'")
        else:
            clauses.append("status = :status_filter")
            params["status_filter"] = status_filter
    if severity and severity != "all":
        clauses.append("severity = :severity")
        params["severity"] = severity
    if domain_group and domain_group != "all":
        clauses.append("domain_group = :domain_group")
        params["domain_group"] = domain_group
    if unit_key and unit_key != "all":
        clauses.append("unit_key = :unit_key")
        params["unit_key"] = unit_key
    if rule_code and rule_code != "all":
        clauses.append("rule_code = :rule_code")
        params["rule_code"] = rule_code
    if owner_role and owner_role != "all":
        clauses.append("owner_role = :owner_role")
        params["owner_role"] = owner_role
    if owner_name and owner_name.strip():
        if owner_name.strip() == "未指派责任人":
            clauses.append(
                "(COALESCE(TRIM(assignee_user_name), '') = '' AND COALESCE(TRIM(owner_name), '') = '')"
            )
        else:
            clauses.append(
                "(COALESCE(assignee_user_name, '') ILIKE :owner_kw OR COALESCE(owner_name, '') ILIKE :owner_kw)"
            )
            params["owner_kw"] = f"%{owner_name.strip()}%"
    if project_code:
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code
    if search and search.strip():
        clauses.append(
            "(title ILIKE :kw OR detail ILIKE :kw OR COALESCE(doc_code, '') ILIKE :kw "
            "OR COALESCE(project_code, '') ILIKE :kw OR COALESCE(owner_name, '') ILIKE :kw "
            "OR COALESCE(assignee_user_name, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_anomalies WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    offset = (page - 1) * page_size
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT * FROM sync_ys_anomalies
                WHERE {where_sql}
                ORDER BY
                    CASE status WHEN 'open' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END,
                    CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                    updated_at DESC,
                    id DESC
                LIMIT :limit OFFSET :offset
                """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    return [_map_anomaly(r) for r in rows], _page_meta(page, page_size, total)


async def resolve_anomaly(db: AsyncSession, anomaly_id: str) -> SyncAnomalyItem:
    now = utc_now_naive()
    res = await db.execute(
        text(
            """
            UPDATE sync_ys_anomalies
            SET status = 'resolved', updated_at = :now
            WHERE id = :id
            RETURNING *
            """
        ),
        {"id": anomaly_id, "now": now},
    )
    row = res.mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到异常记录: {anomaly_id}",
        )
    await db.commit()
    return _map_anomaly(row)


def map_backfill_job(r: Any) -> SyncBackfillJobItem:
    return SyncBackfillJobItem(
        id=str(r["id"]),
        status=str(r["status"]),
        mode=str(r["mode"]),
        scope=str(r["scope"]),
        round=int(r["round"] or 0),
        pages_per_cycle=int(r["pages_per_cycle"] or 0),
        current_unit_key=r["current_unit_key"],
        current_unit_title=r["current_unit_title"],
        total_fetched=int(r["total_fetched"] or 0),
        total_inserted=int(r["total_inserted"] or 0),
        total_updated=int(r["total_updated"] or 0),
        total_skipped_rows=int(r["total_skipped_rows"] or 0),
        message=str(r["message"]),
        snapshot_json=str(r["snapshot_json"]),
        heartbeat_at=_iso_req(r["heartbeat_at"]),
        started_at=_iso_req(r["started_at"]),
        finished_at=_iso(r["finished_at"]),
        updated_at=_iso_req(r["updated_at"]),
    )


async def list_backfill_jobs(
    db: AsyncSession,
    *,
    status_filter: str | None = None,
    limit: int = 50,
) -> list[SyncBackfillJobItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {"limit": limit}
    if status_filter and status_filter != "all":
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT * FROM sync_ys_backfill_jobs
                WHERE {" AND ".join(clauses)}
                ORDER BY started_at DESC, id DESC
                LIMIT :limit
                """
                ),
                params,
            )
        )
        .mappings()
        .all()
    )
    return [map_backfill_job(r) for r in rows]


async def list_sync_records(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    domain_group: str | None = None,
    unit_key: str | None = None,
    project_code: str | None = None,
    doc_code: str | None = None,
    search: str | None = None,
    include_raw_payload: bool = False,
    include_deleted: bool = False,
    include_inactive: bool = False,
) -> tuple[list[SyncRecordItem], PageMeta]:
    """sync_ys_records 现有 62 万+ 行，强制分页与单页上限，默认不拉取 raw_payload 大字段。"""
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if not include_deleted:
        clauses.append("COALESCE(status, '') <> 'DELETED'")
    if not include_inactive:
        clauses.append("COALESCE(sync_status, 'active') = 'active'")
    if domain_group and domain_group != "all":
        clauses.append("domain_group = :domain_group")
        params["domain_group"] = domain_group
    if unit_key and unit_key != "all":
        clauses.append("unit_key = :unit_key")
        params["unit_key"] = unit_key
    if project_code:
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code
    if doc_code:
        clauses.append("doc_code = :doc_code")
        params["doc_code"] = doc_code
    if search and search.strip():
        clauses.append(
            "(doc_code ILIKE :kw OR COALESCE(project_code, '') ILIKE :kw "
            "OR COALESCE(partner_name, '') ILIKE :kw OR COALESCE(material_code, '') ILIKE :kw "
            "OR COALESCE(material_name, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_records WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )

    raw_col = "raw_payload" if include_raw_payload else "NULL AS raw_payload"
    offset = (page - 1) * page_size
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                       doc_date, pubts, status, sync_status, is_frozen, frozen_at,
                       last_reconciled_at, biz_key, anchor_key,
                       org_name, partner_name, project_code,
                       owner_name, material_code, material_name, qty, amount, is_mock,
                       {raw_col}, synced_at
                FROM sync_ys_records
                WHERE {where_sql}
                ORDER BY pubts DESC NULLS LAST, id DESC
                LIMIT :limit OFFSET :offset
                """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
        )
        .mappings()
        .all()
    )

    items = [
        SyncRecordItem(
            id=str(r["id"]),
            domain_group=str(r["domain_group"]),
            unit_key=str(r["unit_key"]),
            row_uid=str(r["row_uid"]),
            doc_id=r["doc_id"],
            line_id=r["line_id"],
            doc_code=str(r["doc_code"]),
            doc_date=r["doc_date"],
            pubts=r["pubts"],
            status=r["status"],
            sync_status=str(r["sync_status"] or "active"),
            is_frozen=bool(r["is_frozen"]),
            frozen_at=_iso(r["frozen_at"]),
            last_reconciled_at=_iso(r["last_reconciled_at"]),
            biz_key=r["biz_key"],
            anchor_key=r["anchor_key"],
            org_name=r["org_name"],
            partner_name=r["partner_name"],
            project_code=r["project_code"],
            owner_name=r["owner_name"],
            material_code=r["material_code"],
            material_name=r["material_name"],
            qty=float(r["qty"] or 0.0),
            amount=float(r["amount"] or 0.0),
            is_mock=bool(r["is_mock"]),
            raw_payload=r["raw_payload"],
            synced_at=_iso_req(r["synced_at"]),
        )
        for r in rows
    ]
    return items, _page_meta(page, page_size, total)


async def list_deleted_sync_records(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    unit_key: str | None = None,
    search: str | None = None,
) -> tuple[list[SyncRecordItem], PageMeta]:
    """分页查询已软删除与隔离池（status='DELETED' OR sync_status<>'active'）记录。"""
    # [YS_MIRROR_RECONCILE_V1_4_0] 与 _get_watermark_record_stats 的 deleted_cnt 口径 100% 统一
    clauses = [
        "(status = 'DELETED' OR COALESCE(sync_status, 'active') <> 'active')",
        "is_mock = false",
    ]
    params: dict[str, Any] = {}
    if unit_key and unit_key != "all":
        clauses.append("unit_key = :unit_key")
        params["unit_key"] = unit_key
    if search and search.strip():
        clauses.append(
            "(doc_code ILIKE :q OR COALESCE(project_code, '') ILIKE :q "
            "OR COALESCE(partner_name, '') ILIKE :q OR COALESCE(material_name, '') ILIKE :q)"
        )
        params["q"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_records WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    offset = (page - 1) * page_size
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code, doc_date,
                       pubts, status, sync_status, org_name, partner_name, project_code, owner_name,
                       material_code, material_name, qty, amount, is_mock,
                       COALESCE(last_reconciled_at, synced_at) AS synced_at
                FROM sync_ys_records
                WHERE {where_sql}
                ORDER BY synced_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
        )
        .mappings()
        .all()
    )

    items = [
        SyncRecordItem(
            id=str(r["id"]),
            domain_group=str(r["domain_group"]),
            unit_key=str(r["unit_key"]),
            row_uid=str(r["row_uid"]),
            doc_id=r["doc_id"],
            line_id=r["line_id"],
            doc_code=str(r["doc_code"]),
            doc_date=r["doc_date"],
            pubts=r["pubts"],
            status=r["status"],
            sync_status=str(r["sync_status"] or "active"),
            org_name=r["org_name"],
            partner_name=r["partner_name"],
            project_code=r["project_code"],
            owner_name=r["owner_name"],
            material_code=r["material_code"],
            material_name=r["material_name"],
            qty=float(r["qty"]) if r["qty"] is not None else None,
            amount=float(r["amount"]) if r["amount"] is not None else None,
            is_mock=bool(r["is_mock"]),
            synced_at=_iso_req(r["synced_at"]),
            raw_payload=None,
        )
        for r in rows
    ]
    return items, _page_meta(page, page_size, total)


async def preview_purge_deleted_sync_records(
    db: AsyncSession,
    *,
    ids: list[str] | None = None,
    unit_key: str | None = None,
    purge_all: bool = False,
    min_age_days: int | None = None,
) -> dict[str, Any]:
    """物理删除前按表精确统计待删行数（仅限已软删/隔离池记录，绝不触碰有效数据）。"""
    clauses = [
        "(r.status = 'DELETED' OR COALESCE(r.sync_status, 'active') <> 'active')",
        "r.is_mock = false",
    ]
    params: dict[str, Any] = {}
    if ids:
        clean_ids = [str(i).strip() for i in ids if str(i).strip()]
        if not clean_ids:
            return {
                "total_rows": 0,
                "units": [],
                "warning_message": "本地为镜像库，物理清理后不可恢复，但源端 YonSuite 保留完整底账。",
            }
        clauses.append("r.id = ANY(:ids)")
        params["ids"] = clean_ids
    elif unit_key and unit_key != "all":
        clauses.append("r.unit_key = :unit_key")
        params["unit_key"] = unit_key
    elif not purge_all:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请指定要预览物理删除的记录 IDs、业务单元 unit_key 或 purge_all=true",
        )

    if min_age_days is not None and min_age_days > 0:
        params["cutoff"] = utc_now_naive() - timedelta(days=int(min_age_days))
        clauses.append("COALESCE(r.last_reconciled_at, r.synced_at) <= :cutoff")

    where_sql = " AND ".join(clauses)
    rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    r.unit_key,
                    COALESCE(MAX(w.domain_title), r.unit_key) AS domain_title,
                    COUNT(*) AS total_rows,
                    COUNT(*) FILTER (WHERE r.sync_status = 'orphan') AS orphan_rows,
                    COUNT(*) FILTER (WHERE r.sync_status = 'deleted_remote') AS deleted_remote_rows,
                    COUNT(*) FILTER (WHERE r.sync_status = 'duplicate') AS duplicate_rows,
                    COUNT(*) FILTER (
                        WHERE r.status = 'DELETED' AND COALESCE(r.sync_status, 'active') = 'active'
                    ) AS status_deleted_rows
                FROM sync_ys_records r
                LEFT JOIN sync_ys_watermarks w ON w.domain = r.unit_key
                WHERE {where_sql}
                GROUP BY r.unit_key
                ORDER BY COUNT(*) DESC, r.unit_key ASC
                """
            ),
            params,
        )
    ).mappings().all()

    units = [
        {
            "unit_key": str(row["unit_key"]),
            "domain_title": str(row["domain_title"] or row["unit_key"]),
            "total_rows": int(row["total_rows"] or 0),
            "orphan_rows": int(row["orphan_rows"] or 0),
            "deleted_remote_rows": int(row["deleted_remote_rows"] or 0),
            "duplicate_rows": int(row["duplicate_rows"] or 0),
            "status_deleted_rows": int(row["status_deleted_rows"] or 0),
        }
        for row in rows
    ]
    total_rows = sum(u["total_rows"] for u in units)
    return {
        "total_rows": total_rows,
        "units": units,
        "warning_message": "本地为镜像库，物理清理后不可恢复，但源端 YonSuite 保留完整底账。",
    }


async def restore_deleted_sync_records(
    db: AsyncSession,
    *,
    ids: list[str] | None = None,
    unit_key: str | None = None,
    restore_all: bool = False,
    operator_id: str | None = None,
) -> dict[str, Any]:
    """将误软删/已隔离的本地镜像记录原地恢复为 active，并联动刷新水位与统计宽表。"""
    soft_cond = "(status = 'DELETED' OR COALESCE(sync_status, 'active') <> 'active') AND is_mock = false"
    params: dict[str, Any] = {}
    if ids:
        clean_ids = [str(i).strip() for i in ids if str(i).strip()]
        if not clean_ids:
            return {"restored_count": 0, "affected_units": [], "message": "未选择待恢复记录。"}
        scope_cond = f"{soft_cond} AND id = ANY(:ids)"
        params["ids"] = clean_ids
    elif unit_key and unit_key != "all":
        scope_cond = f"{soft_cond} AND unit_key = :unit_key"
        params["unit_key"] = unit_key
    elif restore_all:
        scope_cond = soft_cond
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请指定要恢复的记录 IDs、业务单元 unit_key 或 restore_all=true",
        )

    res = await db.execute(
        text(
            f"""
            UPDATE sync_ys_records
            SET status = CASE WHEN status = 'DELETED' THEN NULL ELSE status END,
                sync_status = 'active',
                last_reconciled_at = NULL
            WHERE {scope_cond}
            RETURNING unit_key
            """
        ),
        params,
    )
    returned_units = [str(r[0]) for r in res.fetchall()]
    restored_count = len(returned_units)
    affected_units = sorted(set(returned_units))
    now = utc_now_naive()

    unit_counts: dict[str, int] = {}
    for uk in returned_units:
        unit_counts[uk] = unit_counts.get(uk, 0) + 1

    for uk in affected_units:
        await db.execute(
            text(
                """
                UPDATE sync_ys_watermarks
                SET record_count = (
                        SELECT COUNT(*) FROM sync_ys_records
                        WHERE unit_key = :uk AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                    ),
                    updated_at = :now
                WHERE domain = :uk
                """
            ),
            {"uk": uk, "now": now},
        )
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_reconcile_logs (
                    id, unit_key, action, category_counts, affected_rows, purged_rows,
                    sampled_rows, sql_summary, operator_id, created_at
                ) VALUES (
                    :id, :uk, 'restore', CAST(:counts AS jsonb), :cnt, 0,
                    '[]'::jsonb, :summary, :op, :now
                )
                """
            ),
            {
                "id": f"rec-{uuid.uuid4().hex[:24]}",
                "uk": uk,
                "counts": json.dumps({"restored": unit_counts[uk]}, ensure_ascii=False),
                "cnt": unit_counts[uk],
                "summary": f"管理员手动将 {unit_counts[uk]} 条软删隔离记录原地恢复为 active",
                "op": operator_id,
                "now": now,
            },
        )

    await db.commit()
    invalidate_watermark_stats_cache()

    if restored_count > 0:
        try:
            from app.services.reconcile_service import _WIDE_TABLE_UPSTREAM_UNITS
            from app.services.wide_table_refresh_service import refresh_all_wide_tables

            if set(affected_units) & _WIDE_TABLE_UPSTREAM_UNITS:
                await refresh_all_wide_tables(db)
        except Exception:
            logger.warning("恢复软删记录后刷新宽表失败（不影响已恢复底账）", exc_info=True)

    return {
        "restored_count": restored_count,
        "affected_units": affected_units,
        "message": f"已将 {restored_count} 条软删记录恢复为正常有效状态（涉及 {len(affected_units)} 张表）。",
    }


async def purge_deleted_sync_records(
    db: AsyncSession,
    *,
    ids: list[str] | None = None,
    unit_key: str | None = None,
    purge_all: bool = False,
) -> int:
    """物理彻底删除本地已软删与隔离池记录，绝不触碰有效在库数据。"""
    # [YS_MIRROR_RECONCILE_V1_4_0] 与抽屉列表和角标口径保持一致
    soft_cond = "(status = 'DELETED' OR COALESCE(sync_status, 'active') <> 'active')"
    if ids:
        clean_ids = [str(i).strip() for i in ids if str(i).strip()]
        if not clean_ids:
            return 0
        res = await db.execute(
            text(f"DELETE FROM sync_ys_records WHERE {soft_cond} AND id = ANY(:ids)"),
            {"ids": clean_ids},
        )
    elif unit_key:
        res = await db.execute(
            text(f"DELETE FROM sync_ys_records WHERE {soft_cond} AND unit_key = :unit_key"),
            {"unit_key": unit_key},
        )
    elif purge_all:
        res = await db.execute(text(f"DELETE FROM sync_ys_records WHERE {soft_cond}"))
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请指定要彻底删除的记录 IDs、业务单元 unit_key 或 purge_all=true",
        )

    await db.commit()
    invalidate_watermark_stats_cache()
    return int(res.rowcount or 0)


async def list_org_members(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    business_role: str | None = None,
    search: str | None = None,
) -> tuple[list[SyncOrgMemberItem], PageMeta]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if business_role and business_role != "all":
        clauses.append("business_role = :business_role")
        params["business_role"] = business_role
    if search and search.strip():
        clauses.append(
            "(name ILIKE :kw OR COALESCE(dept_name, '') ILIKE :kw "
            "OR COALESCE(staff_code, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    where_sql = " AND ".join(clauses)
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_org_members WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    offset = (page - 1) * page_size
    rows = (
        (
            await db.execute(
                text(
                    f"""
                SELECT * FROM sync_ys_org_members
                WHERE {where_sql}
                ORDER BY name ASC, id ASC
                LIMIT :limit OFFSET :offset
                """
                ),
                {**params, "limit": page_size, "offset": offset},
            )
        )
        .mappings()
        .all()
    )

    items = [
        SyncOrgMemberItem(
            id=str(r["id"]),
            ys_member_key=str(r["ys_member_key"]),
            staff_code=r["staff_code"],
            name=str(r["name"]),
            dept_name=r["dept_name"],
            org_name=r["org_name"],
            email=r["email"],
            mobile=r["mobile"],
            ys_role_names=r["ys_role_names"],
            business_role=str(r["business_role"]),
            nocobase_user_id=r["nocobase_user_id"],
            nocobase_user_name=r["nocobase_user_name"],
            notify_enabled=bool(r["notify_enabled"]),
            is_mock=bool(r["is_mock"]),
            synced_at=_iso_req(r["synced_at"]),
        )
        for r in rows
    ]
    return items, _page_meta(page, page_size, total)


async def get_topology_overview(db: AsyncSession) -> SyncTopologyResponse:
    wm_rows = (
        (
            await db.execute(
                text(
                    """
                SELECT domain, domain_title, sync_mode, status, record_count, last_synced_at
                FROM sync_ys_watermarks
                ORDER BY domain ASC
                """
                )
            )
        )
        .mappings()
        .all()
    )

    cfg_rows = (
        (
            await db.execute(
                text(
                    """
                SELECT id, auto_sync_enabled, backfill_done, remote_total
                FROM sync_ys_unit_configs
                """
                )
            )
        )
        .mappings()
        .all()
    )
    cfg_map = {str(r["id"]): r for r in cfg_rows}

    anom_rows = (
        (
            await db.execute(
                text(
                    """
                SELECT
                    unit_key,
                    COUNT(*) FILTER (WHERE status = 'open') AS open_total,
                    COUNT(*) FILTER (
                        WHERE status = 'open' AND rule_code = 'auth_or_api_error'
                    ) AS sync_errs,
                    COUNT(*) FILTER (
                        WHERE status = 'open' AND rule_code <> 'auth_or_api_error'
                    ) AS health_issues
                FROM sync_ys_anomalies
                GROUP BY unit_key
                """
                )
            )
        )
        .mappings()
        .all()
    )
    anom_map = {str(r["unit_key"]): r for r in anom_rows}

    nodes: list[SyncTopologyNode] = []
    seen_units: set[str] = set()
    domain_stats: dict[str, dict[str, int]] = {
        k: {"unit_count": 0, "local_rows": 0, "open_anomalies": 0} for k, _ in DOMAIN_LANES
    }

    for wm in wm_rows:
        uk = str(wm["domain"])
        if uk in ("cost_ledgers", "purchase_orders", "sales_contracts"):
            continue
        seen_units.add(uk)
        dg, default_title = resolve_unit_meta(uk)
        cfg = cfg_map.get(uk)
        anom = anom_map.get(uk)
        local_rows = int(wm["record_count"] or 0)
        open_total = int(anom["open_total"] or 0) if anom else 0
        sync_errs = int(anom["sync_errs"] or 0) if anom else 0
        health_issues = int(anom["health_issues"] or 0) if anom else 0

        nodes.append(
            SyncTopologyNode(
                unit_key=uk,
                title=str(wm["domain_title"] or default_title),
                domain_group=dg,
                local_rows=local_rows,
                remote_total=(
                    int(cfg["remote_total"]) if cfg and cfg["remote_total"] is not None else None
                ),
                status=str(wm["status"]),
                sync_mode=str(wm["sync_mode"]),
                auto_sync_enabled=bool(cfg["auto_sync_enabled"]) if cfg else False,
                backfill_done=bool(cfg["backfill_done"]) if cfg else False,
                open_anomalies=open_total,
                open_sync_errors=sync_errs,
                open_data_health_issues=health_issues,
                last_synced_at=_iso(wm["last_synced_at"]),
            )
        )
        if dg in domain_stats:
            domain_stats[dg]["unit_count"] += 1
            domain_stats[dg]["local_rows"] += local_rows
            domain_stats[dg]["open_anomalies"] += open_total

    domains = [
        SyncTopologyDomainSummary(
            key=k,
            label=label,
            unit_count=domain_stats[k]["unit_count"],
            local_rows=domain_stats[k]["local_rows"],
            open_anomalies=domain_stats[k]["open_anomalies"],
        )
        for k, label in DOMAIN_LANES
    ]
    valid_edges = [e for e in TOPOLOGY_EDGES if e.source in seen_units and e.target in seen_units]
    return SyncTopologyResponse(
        data={
            "total_nodes": len(nodes),
            "total_edges": len(valid_edges),
            "total_local_rows": sum(n.local_rows for n in nodes),
        },
        domains=domains,
        nodes=nodes,
        edges=valid_edges,
    )


__all__ = [
    "JOIN_EXPORT_PRESETS",
    "preview_join_export",
    "stream_join_export_csv",
]


async def confirm_unit_backfill(
    db: AsyncSession,
    unit_key: str,
    *,
    operator_id: str | None = None,
) -> dict[str, Any]:
    """管理员确认单元首次同步完成：后续仅按水位增量，不再参与全量/按月切片。"""
    uc = (
        (
            await db.execute(
                text(
                    "SELECT id, backfill_done, remote_total, extra_params, "
                    "auto_sync_enabled, interval_minutes "
                    "FROM sync_ys_unit_configs WHERE id = :id"
                ),
                {"id": unit_key},
            )
        )
        .mappings()
        .first()
    )
    if not uc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到同步单元配置: {unit_key}",
        )
    now = utc_now_naive()
    local_total = int(
        (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM sync_ys_records "
                    "WHERE unit_key = :domain AND is_mock = false "
                    "AND COALESCE(status, '') <> 'DELETED' "
                    "AND COALESCE(sync_status, 'active') = 'active'"
                ),
                {"domain": unit_key},
            )
        ).scalar()
        or 0
    )
    remote_total = int(uc["remote_total"]) if uc["remote_total"] is not None else None
    marker = (
        f"R|{now.strftime('%Y%m%d%H%M%S')}|{remote_total}"
        if (remote_total is not None and local_total != remote_total)
        else None
    )
    cursor = to_cst_str(now)
    interval_minutes = max(5, int(uc["interval_minutes"] or 60))
    next_run_dt = (
        now + timedelta(minutes=interval_minutes)
        if bool(uc["auto_sync_enabled"])
        else None
    )
    cleaned_extra = update_extra_params(
        str(uc["extra_params"] or "") or None, clear_slice_range=True
    )
    msg = (
        f"[{(settings.YS_SYNC_MODE or 'mock').lower()}] {unit_key} 首次同步完成已人工确认："
        f"后续仅按水位增量，不再参与全量/按月切片"
        f"（本地 {local_total} / 远端 {remote_total if remote_total is not None else '未知'}）"
    )
    await db.execute(
        text(
            """
            UPDATE sync_ys_unit_configs
            SET backfill_done = true,
                backfill_next_page = 1,
                backfill_started_at = :marker,
                extra_params = :extra,
                last_run_message = :msg,
                last_run_at = :now,
                next_run_at = :next_run,
                updated_at = :now
            WHERE id = :domain
            """
        ),
        {
            "marker": marker,
            "extra": cleaned_extra,
            "msg": msg,
            "now": now,
            "next_run": next_run_dt,
            "domain": unit_key,
        },
    )
    await db.execute(
        text(
            """
            UPDATE sync_ys_watermarks
            SET cursor = :cursor,
                status = 'succeeded',
                last_error = NULL,
                record_count = :record_count,
                sync_started_at = NULL,
                sync_phase = NULL,
                progress_pages = NULL,
                progress_total_pages = NULL,
                progress_rows = NULL,
                eta_seconds = NULL,
                updated_at = :now
            WHERE domain = :domain
            """
        ),
        {
            "cursor": cursor,
            "record_count": local_total,
            "now": now,
            "domain": unit_key,
        },
    )
    await db.execute(
        text(
            """
            INSERT INTO sync_ys_logs (
                id, batch_no, domain, mode, idempotency_key,
                record_count, duration_ms, status, message, operator_id, created_at
            ) VALUES (
                :id, :batch_no, :domain, :mode, :idempotency_key,
                :record_count, :duration_ms, 'succeeded', :message, :operator_id, :created_at
            )
            """
        ),
        {
            "id": f"log-{uuid.uuid4().hex[:24]}",
            "batch_no": f"CONFIRM-{now.strftime('%Y%m%d%H%M%S')}-{unit_key[:12]}",
            "domain": unit_key,
            "mode": (settings.YS_SYNC_MODE or "mock").lower(),
            "idempotency_key": f"{unit_key}:confirm:{now.strftime('%Y%m%d%H%M%S%f')}",
            "record_count": local_total,
            "duration_ms": 1,
            "message": msg,
            "operator_id": operator_id,
            "created_at": now,
        },
    )
    await db.commit()
    return {
        "domain": unit_key,
        "backfill_done": True,
        "local_total": local_total,
        "remote_total": remote_total,
        "cursor": cursor,
        "message": msg,
    }


def list_registry() -> list[dict[str, Any]]:
    return registry_snapshot()
