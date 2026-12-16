import csv
import io
import math
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.schemas.sync import (
    JoinExportPartRange,
    JoinExportPresetKey,
    JoinExportPresetMeta,
    JoinExportPreviewData,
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
from app.sync.ys_sync import (
    SYNC_CIRCUIT_BREAKER_DETAIL,
    resolve_unit_meta,
    utc_now_naive,
)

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

JOIN_EXPORT_PRESETS: dict[JoinExportPresetKey, JoinExportPresetMeta] = {
    "sales_order_bom": JoinExportPresetMeta(
        key="sales_order_bom",
        title="销售订单 × BOM 物料展开",
        left_unit="sales_order",
        right_units=["mfg_bom"],
        join_rule="sales_order.project_code / material_code ↔ mfg_bom.project_code / doc_code",
        description="将销售订单明细与最新 BOM 子件需求联表导出，供毛利测算与备料核对。",
        column_count=16,
        default_part_size=45000,
    ),
    "sales_order_project_cost": JoinExportPresetMeta(
        key="sales_order_project_cost",
        title="销售订单 × 实际领料/成本台账",
        left_unit="sales_order",
        right_units=["scm_material_out"],
        join_rule="sales_order.project_code ↔ scm_material_out.project_code",
        description="按项目维度关联销售订单与材料出库实发成本，供 T2 实际毛利复盘。",
        column_count=16,
        default_part_size=45000,
    ),
    "purchase_order_vendor_cost": JoinExportPresetMeta(
        key="purchase_order_vendor_cost",
        title="采购订单 × 存货成本基准",
        left_unit="scm_purchase_order",
        right_units=["fin_inventory_cost"],
        join_rule="scm_purchase_order.material_code ↔ fin_inventory_cost.material_code",
        description="关联采购订单明细与财务存货期间结存单价，支撑采购价差比对。",
        column_count=16,
        default_part_size=45000,
    ),
    "production_order_bom": JoinExportPresetMeta(
        key="production_order_bom",
        title="生产订单 × BOM 标准用料",
        left_unit="mfg_production_order",
        right_units=["mfg_bom"],
        join_rule="mfg_production_order.project_code / material_code ↔ mfg_bom.project_code / doc_code",
        description="关联生产工单与标准 BOM 子件清单，供制造齐套与领料差异分析。",
        column_count=16,
        default_part_size=45000,
    ),
}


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
                    (SELECT COUNT(*) FROM sync_ys_records) AS records_count,
                    (SELECT COUNT(*) FROM sync_ys_org_members) AS org_members_count,
                    (SELECT COUNT(*) FROM sync_ys_sales_contracts) AS contracts_count,
                    (SELECT COUNT(*) FROM sync_ys_purchase_orders) AS purchase_orders_count,
                    (SELECT COUNT(*) FROM sync_ys_cost_ledgers) AS cost_ledgers_count
                """
            )
        )
    ).mappings().one()

    creds_ok = bool(settings.YS_BASE_URL and settings.YS_APP_KEY and settings.YS_APP_SECRET)
    guard_msg = (
        "外部同步通道已开启"
        if settings.YS_SYNC_ENABLED
        else SYNC_CIRCUIT_BREAKER_DETAIL
    )
    return SyncStatusResponse(
        enabled=settings.YS_SYNC_ENABLED,
        mode=settings.YS_SYNC_MODE,
        qps_limit=settings.YS_SYNC_QPS_LIMIT,
        max_pages=settings.YS_SYNC_MAX_PAGES,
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
        ),
    )


async def list_watermarks(
    db: AsyncSession,
    *,
    domain: str | None = None,
    status_filter: str | None = None,
) -> list[SyncWatermarkItem]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if domain:
        clauses.append("domain = :domain")
        params["domain"] = domain
    if status_filter:
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter

    sql = f"""
        SELECT id, domain, domain_title, sync_mode, cursor, last_synced_at,
               status, record_count, last_error, created_at, updated_at
        FROM sync_ys_watermarks
        WHERE {' AND '.join(clauses)}
        ORDER BY domain ASC
    """
    rows = (await db.execute(text(sql), params)).mappings().all()
    return [
        SyncWatermarkItem(
            id=str(r["id"]),
            domain=str(r["domain"]),
            domain_title=str(r["domain_title"]),
            sync_mode=str(r["sync_mode"]),
            cursor=r["cursor"],
            last_synced_at=_iso(r["last_synced_at"]),
            status=str(r["status"]),
            record_count=int(r["record_count"] or 0),
            last_error=r["last_error"],
            created_at=_iso_req(r["created_at"]),
            updated_at=_iso_req(r["updated_at"]),
        )
        for r in rows
    ]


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
    ).mappings().all()
    return [_map_unit_config(r) for r in rows]


async def update_unit_config(
    db: AsyncSession,
    unit_key: str,
    payload: SyncUnitConfigUpdateRequest,
) -> SyncUnitConfigItem:
    existing = (
        await db.execute(
            text("SELECT * FROM sync_ys_unit_configs WHERE id = :id"),
            {"id": unit_key},
        )
    ).mappings().first()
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
        await db.execute(
            text("SELECT * FROM sync_ys_unit_configs WHERE id = :id"),
            {"id": unit_key},
        )
    ).mappings().one()
    return _map_unit_config(refreshed)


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
    )


async def get_sync_settings(db: AsyncSession) -> SyncSettingsItem:
    row = (
        await db.execute(
            text("SELECT * FROM sync_ys_settings ORDER BY id ASC LIMIT 1")
        )
    ).mappings().first()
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
    return _map_settings(row)


async def update_sync_settings(
    db: AsyncSession,
    payload: SyncSettingsUpdateRequest,
    *,
    operator_id: str | None = None,
) -> SyncSettingsItem:
    now = utc_now_naive()
    row = (
        await db.execute(
            text("SELECT id FROM sync_ys_settings WHERE id = 'default'")
        )
    ).mappings().first()

    if not row:
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_settings (
                    id, dev_open_api_enabled, sync_source, qps_limit, max_pages_per_run,
                    page_size, auto_notify_on_anomaly, updated_by, updated_at,
                    auto_sync_enabled, default_interval_minutes
                ) VALUES (
                    'default', :dev_open_api_enabled, :sync_source, :qps_limit,
                    :max_pages_per_run, :page_size, :auto_notify_on_anomaly, :updated_by,
                    :updated_at, :auto_sync_enabled, :default_interval_minutes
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
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if domain:
        clauses.append("domain = :domain")
        params["domain"] = domain
    if status_filter:
        clauses.append("status = :status_filter")
        params["status_filter"] = status_filter
    if mode:
        clauses.append("mode = :mode")
        params["mode"] = mode

    where_sql = " AND ".join(clauses)
    total = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM sync_ys_logs WHERE {where_sql}"), params))
        .scalar()
        or 0
    )
    offset = (page - 1) * page_size
    rows = (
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
    ).mappings().all()

    items = [
        SyncLogItem(
            id=str(r["id"]),
            batch_no=str(r["batch_no"]),
            domain=str(r["domain"]),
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
    project_code: str | None = None,
    search: str | None = None,
) -> tuple[list[SyncAnomalyItem], PageMeta]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if status_filter and status_filter != "all":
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
    if project_code:
        clauses.append("project_code = :project_code")
        params["project_code"] = project_code
    if search and search.strip():
        clauses.append(
            "(title ILIKE :kw OR detail ILIKE :kw OR COALESCE(doc_code, '') ILIKE :kw "
            "OR COALESCE(project_code, '') ILIKE :kw)"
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
        await db.execute(
            text(
                f"""
                SELECT * FROM sync_ys_anomalies
                WHERE {where_sql}
                ORDER BY detected_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()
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
        await db.execute(
            text(
                f"""
                SELECT * FROM sync_ys_backfill_jobs
                WHERE {' AND '.join(clauses)}
                ORDER BY started_at DESC, id DESC
                LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()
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
) -> tuple[list[SyncRecordItem], PageMeta]:
    """sync_ys_records 现有 62 万+ 行，强制分页与单页上限，默认不拉取 raw_payload 大字段。"""
    clauses = ["1=1"]
    params: dict[str, Any] = {}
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
        await db.execute(
            text(
                f"""
                SELECT id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                       doc_date, pubts, status, org_name, partner_name, project_code,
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
    ).mappings().all()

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
    ).mappings().all()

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
        await db.execute(
            text(
                """
                SELECT domain, domain_title, sync_mode, status, record_count, last_synced_at
                FROM sync_ys_watermarks
                ORDER BY domain ASC
                """
            )
        )
    ).mappings().all()

    cfg_rows = (
        await db.execute(
            text(
                """
                SELECT id, auto_sync_enabled, backfill_done, remote_total
                FROM sync_ys_unit_configs
                """
            )
        )
    ).mappings().all()
    cfg_map = {str(r["id"]): r for r in cfg_rows}

    anom_rows = (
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
    ).mappings().all()
    anom_map = {str(r["unit_key"]): r for r in anom_rows}

    nodes: list[SyncTopologyNode] = []
    seen_units: set[str] = set()
    domain_stats: dict[str, dict[str, int]] = {
        k: {"unit_count": 0, "local_rows": 0, "open_anomalies": 0}
        for k, _ in DOMAIN_LANES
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
                    int(cfg["remote_total"])
                    if cfg and cfg["remote_total"] is not None
                    else None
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
    valid_edges = [
        e for e in TOPOLOGY_EDGES if e.source in seen_units and e.target in seen_units
    ]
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


def _join_export_sql_parts(
    *,
    preset: JoinExportPresetKey,
    date_from: str | None,
    date_to: str | None,
    project_code: str | None,
    search: str | None,
    join_mode: str,
) -> tuple[str, str, dict[str, Any]]:
    meta = JOIN_EXPORT_PRESETS[preset]
    right_unit = meta.right_units[0]
    join_kw = "INNER JOIN" if join_mode == "inner" else "LEFT JOIN"

    if preset in ("sales_order_bom", "production_order_bom"):
        join_cond = (
            "(r.unit_key = :right_unit AND ("
            "(l.project_code IS NOT NULL AND l.project_code <> '' AND r.project_code = l.project_code) "
            "OR (l.material_code IS NOT NULL AND l.material_code <> '' AND r.doc_code = l.material_code)"
            "))"
        )
    elif preset == "sales_order_project_cost":
        join_cond = (
            "(r.unit_key = :right_unit AND l.project_code IS NOT NULL "
            "AND l.project_code <> '' AND r.project_code = l.project_code)"
        )
    else:
        join_cond = (
            "(r.unit_key = :right_unit AND l.material_code IS NOT NULL "
            "AND l.material_code <> '' AND r.material_code = l.material_code)"
        )

    where_clauses = ["l.unit_key = :left_unit"]
    params: dict[str, Any] = {
        "left_unit": meta.left_unit,
        "right_unit": right_unit,
    }
    if date_from:
        where_clauses.append("SUBSTRING(COALESCE(l.doc_date, ''), 1, 10) >= :date_from")
        params["date_from"] = date_from[:10]
    if date_to:
        where_clauses.append("SUBSTRING(COALESCE(l.doc_date, ''), 1, 10) <= :date_to")
        params["date_to"] = date_to[:10]
    if project_code and project_code.strip():
        where_clauses.append("l.project_code = :project_code")
        params["project_code"] = project_code.strip()
    if search and search.strip():
        where_clauses.append(
            "(l.doc_code ILIKE :kw OR COALESCE(l.partner_name, '') ILIKE :kw "
            "OR COALESCE(l.material_code, '') ILIKE :kw OR COALESCE(l.material_name, '') ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"

    from_sql = f"sync_ys_records l {join_kw} sync_ys_records r ON {join_cond}"
    where_sql = " AND ".join(where_clauses)
    return from_sql, where_sql, params


async def preview_join_export(
    db: AsyncSession,
    *,
    preset: JoinExportPresetKey,
    date_from: str | None = None,
    date_to: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
    join_mode: str = "left",
    part_size: int = 45000,
) -> JoinExportPreviewData:
    meta = JOIN_EXPORT_PRESETS[preset]
    from_sql, where_sql, params = _join_export_sql_parts(
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
        join_mode=join_mode,
    )

    # 先统计左表命中行数，再统计联表总展开行数
    left_count = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sync_ys_records l WHERE {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )

    stats_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_rows,
                    COUNT(DISTINCT CASE WHEN r.id IS NOT NULL THEN l.id END) AS matched_left
                FROM {from_sql}
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    total_rows = int(stats_row["total_rows"] or 0)
    matched_left = int(stats_row["matched_left"] or 0)
    unmatched_left = max(0, left_count - matched_left)
    total_parts = max(1, math.ceil(total_rows / part_size)) if total_rows > 0 else 0

    parts: list[JoinExportPartRange] = []
    for p in range(1, total_parts + 1):
        from_row = (p - 1) * part_size + 1
        to_row = min(total_rows, p * part_size)
        parts.append(
            JoinExportPartRange(
                part=p,
                from_row=from_row,
                to_row=to_row,
                row_count=max(0, to_row - from_row + 1),
            )
        )

    return JoinExportPreviewData(
        preset=preset,
        column_count=meta.column_count,
        left_count=left_count,
        matched_left_count=matched_left,
        unmatched_left_count=unmatched_left,
        total_rows=total_rows,
        part_size=part_size,
        total_pages=total_parts,
        total_parts=total_parts,
        parts=parts,
    )


async def stream_join_export_csv(
    db: AsyncSession,
    *,
    preset: JoinExportPresetKey,
    date_from: str | None = None,
    date_to: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
    join_mode: str = "left",
    part: int = 1,
    part_size: int = 45000,
) -> AsyncGenerator[bytes, None]:
    """分批流式输出 UTF-8 BOM 联表 CSV，避免大导出内存溢出（OOM）。"""
    from_sql, where_sql, params = _join_export_sql_parts(
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
        join_mode=join_mode,
    )

    header_buf = io.StringIO()
    header_buf.write("\ufeff")
    csv.writer(header_buf).writerow(
        [
            "主表单据号",
            "主表日期",
            "主表状态",
            "项目编码",
            "往来单位",
            "负责人",
            "主表物料编码",
            "主表物料名称",
            "主表数量",
            "主表金额",
            "关联表单据号",
            "关联表日期",
            "关联物料编码",
            "关联物料名称",
            "关联数量",
            "关联金额",
        ]
    )
    yield header_buf.getvalue().encode("utf-8")

    base_offset = (max(1, part) - 1) * part_size
    remaining = part_size
    batch_size = 500
    fetched = 0

    while remaining > 0:
        cur_limit = min(batch_size, remaining)
        cur_offset = base_offset + fetched
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT
                        l.doc_code AS l_doc_code,
                        l.doc_date AS l_doc_date,
                        l.status AS l_status,
                        l.project_code AS l_project_code,
                        l.partner_name AS l_partner_name,
                        l.owner_name AS l_owner_name,
                        l.material_code AS l_material_code,
                        l.material_name AS l_material_name,
                        l.qty AS l_qty,
                        l.amount AS l_amount,
                        r.doc_code AS r_doc_code,
                        r.doc_date AS r_doc_date,
                        r.material_code AS r_material_code,
                        r.material_name AS r_material_name,
                        r.qty AS r_qty,
                        r.amount AS r_amount
                    FROM {from_sql}
                    WHERE {where_sql}
                    ORDER BY l.doc_date DESC NULLS LAST, l.id ASC, r.id ASC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": cur_limit, "offset": cur_offset},
            )
        ).mappings().all()

        if not rows:
            break

        chunk_buf = io.StringIO()
        writer = csv.writer(chunk_buf)
        for row in rows:
            writer.writerow(
                [
                    row["l_doc_code"] or "",
                    (row["l_doc_date"] or "")[:10],
                    row["l_status"] or "",
                    row["l_project_code"] or "",
                    row["l_partner_name"] or "",
                    row["l_owner_name"] or "",
                    row["l_material_code"] or "",
                    row["l_material_name"] or "",
                    float(row["l_qty"] or 0.0),
                    float(row["l_amount"] or 0.0),
                    row["r_doc_code"] or "",
                    (row["r_doc_date"] or "")[:10],
                    row["r_material_code"] or "",
                    row["r_material_name"] or "",
                    "" if row["r_qty"] is None else float(row["r_qty"]),
                    "" if row["r_amount"] is None else float(row["r_amount"]),
                ]
            )
        yield chunk_buf.getvalue().encode("utf-8")

        got = len(rows)
        fetched += got
        remaining -= got
        if got < cur_limit:
            break
