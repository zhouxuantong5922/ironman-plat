import csv
import io
import json
import math
import time
from collections import defaultdict
from collections.abc import AsyncGenerator
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.mrp import (
    MrpCacheMeta,
    MrpCacheRefreshData,
    MrpDrilldownBomItem,
    MrpDrilldownCostDoc,
    MrpDrilldownData,
    MrpDrilldownOrderItem,
    MrpOverviewData,
    MrpOverviewKpis,
    MrpSortBy,
    RolePerspectiveKey,
    SortOrder,
    StatusSummaryItem,
    TimeSeriesItem,
)
from app.services.mrp.common import (
    PERSPECTIVE_DEFAULT_STATUS,
    PROJECT_STATUS_LABELS,
    calc_margin_pct,
    format_margin_row,
    iso_dt,
    map_run_summary,
    round2,
    utc_now_naive,
)

_SORT_COL_MAP: dict[MrpSortBy, str] = {
    "latest_order_date": "COALESCE(latest_order_date, '')",
    "revenue_ex_tax": "revenue_ex_tax",
    "stage1_mat_cost": "stage1_mat_cost",
    "stage2_obs_cost": "stage2_obs_cost",
    "stage3_actual_mat_cost": "stage3_actual_mat_cost",
    "delivery_progress_pct": "delivery_progress_pct",
}


def _build_margins_where(
    *,
    perspective: RolePerspectiveKey = "executive",
    project_status: str | None = None,
    include_archived: bool = False,
    archived_only: bool = False,
    has_bom: bool | None = None,
    only_below_redline: bool = False,
    year: str | None = None,
    search: str | None = None,
    margin_redline_pct: float = 18.0,
    labor_overhead_pct: float = 8.0,
) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    eff_status = project_status
    if not eff_status:
        eff_status = PERSPECTIVE_DEFAULT_STATUS.get(perspective, "all")
    if eff_status and eff_status != "all":
        clauses.append("project_status = :project_status")
        params["project_status"] = eff_status

    if archived_only:
        clauses.append("is_archived = true")
    elif not include_archived:
        clauses.append("is_archived = false")

    if has_bom is not None:
        clauses.append("has_bom = :has_bom")
        params["has_bom"] = has_bom

    if year and year != "all":
        clauses.append("SUBSTRING(COALESCE(latest_order_date, ''), 1, 4) = :year")
        params["year"] = year[:4]

    if only_below_redline:
        labor_rate = labor_overhead_pct / 100.0
        clauses.append(
            "revenue_ex_tax > 0 AND ("
            "((revenue_ex_tax - (stage1_mat_cost + revenue_ex_tax * :labor_rate)) / revenue_ex_tax * 100.0) < :redline "
            "OR ((revenue_ex_tax - (stage2_book_mat_cost + stage2_obs_cost + revenue_ex_tax * :labor_rate)) / revenue_ex_tax * 100.0) < :redline"
            ")"
        )
        params["labor_rate"] = labor_rate
        params["redline"] = margin_redline_pct

    if search and search.strip():
        clauses.append(
            "("
            "target_key ILIKE :kw "
            "OR COALESCE(project_code, '') ILIKE :kw "
            "OR COALESCE(project_name, '') ILIKE :kw "
            "OR COALESCE(customer_name, '') ILIKE :kw "
            "OR sales_order_codes_json ILIKE :kw"
            ")"
        )
        params["kw"] = f"%{search.strip()}%"

    return " AND ".join(clauses), params


async def get_overview(
    db: AsyncSession,
    *,
    perspective: RolePerspectiveKey = "executive",
    project_status: str | None = None,
    include_archived: bool = False,
    archived_only: bool = False,
    has_bom: bool | None = None,
    only_below_redline: bool = False,
    year: str | None = None,
    search: str | None = None,
    time_bucket: Literal["month", "quarter", "year"] = "month",
    margin_redline_pct: float = 18.0,
    labor_overhead_pct: float = 8.0,
    sort_by: MrpSortBy = "latest_order_date",
    sort_order: SortOrder = "desc",
    page: int = 1,
    page_size: int = 20,
) -> MrpOverviewData:
    where_sql, params = _build_margins_where(
        perspective=perspective,
        project_status=project_status,
        include_archived=include_archived,
        archived_only=archived_only,
        has_bom=has_bom,
        only_below_redline=only_below_redline,
        year=year,
        search=search,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
    )
    labor_rate = labor_overhead_pct / 100.0

    # 1. 缓存元信息与全库基础统计
    meta_row = (
        await db.execute(
            text(
                """
                SELECT
                    MAX(computed_at) AS last_computed_at,
                    COUNT(*) FILTER (WHERE in_master_project = true) AS total_master,
                    COUNT(*) FILTER (WHERE in_master_project = true AND has_bom = false) AS no_bom_master,
                    COUNT(*) FILTER (WHERE is_obsolete = true) AS obsolete_cnt,
                    COUNT(*) FILTER (WHERE is_archived = true) AS archived_cnt,
                    COUNT(*) FILTER (WHERE has_bom = true) AS bom_parents,
                    (SELECT COUNT(*) FROM mrp_soft_reservations WHERE status = 'active') AS active_res,
                    (SELECT COUNT(*) FROM mrp_material_policies) AS policy_cnt
                FROM mrp_project_margins
                """
            )
        )
    ).mappings().one()

    cache_meta = MrpCacheMeta(
        lastComputedAt=iso_dt(meta_row["last_computed_at"]),
        refreshing=False,
        lastRefreshDurationMs=0,
        totalMasterProjects=int(meta_row["total_master"] or 0),
        masterProjectsWithoutBom=int(meta_row["no_bom_master"] or 0),
        obsoleteProjectsCount=int(meta_row["obsolete_cnt"] or 0),
        archivedCount=int(meta_row["archived_cnt"] or 0),
    )

    years = [
        str(y)
        for y in (
            await db.execute(
                text(
                    "SELECT DISTINCT SUBSTRING(latest_order_date, 1, 4) AS yr "
                    "FROM mrp_project_margins "
                    "WHERE latest_order_date IS NOT NULL AND LENGTH(latest_order_date) >= 4 "
                    "ORDER BY yr DESC"
                )
            )
        ).scalars().all()
        if y
    ]

    # 2. 按状态汇总（用于状态标签与 5 大视角计数）
    status_rows = (
        await db.execute(
            text(
                """
                SELECT
                    project_status,
                    COUNT(*) AS cnt,
                    COUNT(*) FILTER (WHERE has_bom = false) AS without_bom_cnt,
                    COALESCE(SUM(revenue_ex_tax::double precision), 0) AS rev_ex_tax,
                    COALESCE(SUM(stage1_mat_cost::double precision), 0) AS s1_mat,
                    COALESCE(SUM(stage2_book_mat_cost::double precision + stage2_obs_cost::double precision), 0) AS s2_risk_mat,
                    COALESCE(SUM(CASE WHEN (stage3_actual_mat_cost + stage3_subcontract_cost) > 0 THEN revenue_ex_tax::double precision ELSE 0 END), 0) AS s3_rev,
                    COALESCE(SUM(CASE WHEN (stage3_actual_mat_cost + stage3_subcontract_cost) > 0 THEN (stage3_actual_mat_cost::double precision + stage3_subcontract_cost::double precision) ELSE 0 END), 0) AS s3_mat,
                    COUNT(*) FILTER (
                        WHERE revenue_ex_tax > 0 AND (
                            ((revenue_ex_tax - (stage1_mat_cost + revenue_ex_tax * :labor_rate)) / revenue_ex_tax * 100.0) < :redline
                            OR ((revenue_ex_tax - (stage2_book_mat_cost + stage2_obs_cost + revenue_ex_tax * :labor_rate)) / revenue_ex_tax * 100.0) < :redline
                        )
                    ) AS below_redline_cnt
                FROM mrp_project_margins
                WHERE is_archived = false
                GROUP BY project_status
                """
            ),
            {"labor_rate": labor_rate, "redline": margin_redline_pct},
        )
    ).mappings().all()

    status_map = {str(r["project_status"]): r for r in status_rows}
    status_summary: list[StatusSummaryItem] = []
    for st_key, st_label in PROJECT_STATUS_LABELS.items():
        sr = status_map.get(st_key)
        if not sr:
            status_summary.append(
                StatusSummaryItem(
                    status=st_key,
                    label=st_label,
                    count=0,
                    withoutBomCount=0,
                    revenueExTax=0.0,
                    belowRedlineCount=0,
                )
            )
            continue
        rev = float(sr["rev_ex_tax"] or 0.0)
        s3_rev = float(sr["s3_rev"] or 0.0)
        status_summary.append(
            StatusSummaryItem(
                status=st_key,
                label=st_label,
                count=int(sr["cnt"] or 0),
                withoutBomCount=int(sr["without_bom_cnt"] or 0),
                revenueExTax=round2(rev),
                avgStage1MarginPct=calc_margin_pct(rev, float(sr["s1_mat"] or 0.0) + rev * labor_rate),
                avgStage2RiskMarginPct=calc_margin_pct(
                    rev, float(sr["s2_risk_mat"] or 0.0) + rev * labor_rate
                ),
                avgStage3ActualMarginPct=calc_margin_pct(
                    s3_rev, float(sr["s3_mat"] or 0.0) + s3_rev * labor_rate
                ),
                belowRedlineCount=int(sr["below_redline_cnt"] or 0),
            )
        )

    total_unarchived = sum(item.count for item in status_summary)
    count_by_st = {item.status: item.count for item in status_summary}
    perspective_counts = {
        "executive": total_unarchived,
        "sales": count_by_st.get("quoting", 0),
        "procurement": count_by_st.get("in_progress", 0),
        "engineering": count_by_st.get("in_progress", 0),
        "finance": count_by_st.get("delivered", 0),
    }

    # 3. 当前筛选范围 KPI 汇总
    kpi_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS matched_cnt,
                    COALESCE(SUM(revenue_ex_tax::double precision), 0) AS total_rev,
                    COALESCE(SUM(stage1_mat_cost::double precision), 0) AS s1_mat,
                    COALESCE(SUM(stage2_book_mat_cost::double precision + stage2_obs_cost::double precision), 0) AS s2_risk_mat,
                    COALESCE(SUM(stage2_obs_cost::double precision), 0) AS total_obs,
                    COALESCE(SUM(CASE WHEN (stage3_actual_mat_cost + stage3_subcontract_cost) > 0 THEN revenue_ex_tax::double precision ELSE 0 END), 0) AS s3_rev,
                    COALESCE(SUM(CASE WHEN (stage3_actual_mat_cost + stage3_subcontract_cost) > 0 THEN (stage3_actual_mat_cost::double precision + stage3_subcontract_cost::double precision) ELSE 0 END), 0) AS s3_mat,
                    COUNT(*) FILTER (
                        WHERE revenue_ex_tax > 0 AND (
                            ((revenue_ex_tax - (stage1_mat_cost + revenue_ex_tax * :kpi_labor_rate)) / revenue_ex_tax * 100.0) < :kpi_redline
                            OR ((revenue_ex_tax - (stage2_book_mat_cost + stage2_obs_cost + revenue_ex_tax * :kpi_labor_rate)) / revenue_ex_tax * 100.0) < :kpi_redline
                        )
                    ) AS below_redline_cnt
                FROM mrp_project_margins
                WHERE {where_sql}
                """
            ),
            {**params, "kpi_labor_rate": labor_rate, "kpi_redline": margin_redline_pct},
        )
    ).mappings().one()

    total_matched = int(kpi_row["matched_cnt"] or 0)
    total_rev = float(kpi_row["total_rev"] or 0.0)
    s3_rev = float(kpi_row["s3_rev"] or 0.0)

    kpis = MrpOverviewKpis(
        totalProjectsAndOrders=total_matched,
        belowRedlineCount=int(kpi_row["below_redline_cnt"] or 0),
        totalRevenueExTax=round2(total_rev),
        avgStage1MarginPct=calc_margin_pct(
            total_rev, float(kpi_row["s1_mat"] or 0.0) + total_rev * labor_rate
        ),
        avgStage2RiskMarginPct=calc_margin_pct(
            total_rev, float(kpi_row["s2_risk_mat"] or 0.0) + total_rev * labor_rate
        ),
        avgStage3ActualMarginPct=calc_margin_pct(
            s3_rev, float(kpi_row["s3_mat"] or 0.0) + s3_rev * labor_rate
        ),
        totalObsolescenceRisk=round2(kpi_row["total_obs"]),
        bomCoverageParents=int(meta_row["bom_parents"] or 0),
        activeReservationCount=int(meta_row["active_res"] or 0),
        policyCount=int(meta_row["policy_cnt"] or 0),
    )

    # 4. 时间趋势聚合（按月/季/年）
    if time_bucket == "year":
        period_expr = "SUBSTRING(latest_order_date, 1, 4)"
    elif time_bucket == "quarter":
        period_expr = (
            "SUBSTRING(latest_order_date, 1, 4) || '-Q' || "
            "(((CAST(SUBSTRING(latest_order_date, 6, 2) AS INTEGER) - 1) / 3) + 1)::TEXT"
        )
    else:
        period_expr = "SUBSTRING(latest_order_date, 1, 7)"

    ts_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    {period_expr} AS period,
                    COUNT(*) AS cnt,
                    COALESCE(SUM(revenue_ex_tax::double precision), 0) AS rev,
                    COALESCE(SUM(stage1_mat_cost::double precision), 0) AS s1_mat,
                    COALESCE(SUM(stage2_book_mat_cost::double precision + stage2_obs_cost::double precision), 0) AS s2_risk_mat,
                    COALESCE(SUM(stage2_obs_cost::double precision), 0) AS obs,
                    COALESCE(SUM(stage3_actual_mat_cost::double precision + stage3_subcontract_cost::double precision), 0) AS s3_mat,
                    COUNT(*) FILTER (
                        WHERE revenue_ex_tax > 0 AND (
                            ((revenue_ex_tax - (stage1_mat_cost + revenue_ex_tax * :ts_labor_rate)) / revenue_ex_tax * 100.0) < :ts_redline
                        )
                    ) AS below_cnt
                FROM mrp_project_margins
                WHERE {where_sql} AND latest_order_date IS NOT NULL AND LENGTH(latest_order_date) >= 7
                GROUP BY period
                ORDER BY period ASC
                """
            ),
            {**params, "ts_labor_rate": labor_rate, "ts_redline": margin_redline_pct},
        )
    ).mappings().all()

    time_series: list[TimeSeriesItem] = []
    for tr in ts_rows:
        rev = float(tr["rev"] or 0.0)
        ovh = rev * labor_rate
        s1_c = float(tr["s1_mat"] or 0.0) + ovh
        s2_c = float(tr["s2_risk_mat"] or 0.0) + ovh
        s3_c = float(tr["s3_mat"] or 0.0) + ovh
        time_series.append(
            TimeSeriesItem(
                period=str(tr["period"]),
                count=int(tr["cnt"] or 0),
                revenueExTax=round2(rev),
                stage1Cost=round2(s1_c),
                stage1MarginPct=calc_margin_pct(rev, s1_c),
                stage2RiskCost=round2(s2_c),
                stage2RiskMarginPct=calc_margin_pct(rev, s2_c),
                stage3Cost=round2(s3_c),
                stage3MarginPct=calc_margin_pct(rev, s3_c) if float(tr["s3_mat"] or 0.0) > 0 else None,
                obsolescenceRisk=round2(tr["obs"]),
                belowRedlineCount=int(tr["below_cnt"] or 0),
            )
        )

    # 5. 分页明细列表
    sort_col = _SORT_COL_MAP[sort_by]
    sort_dir = "ASC" if sort_order == "asc" else "DESC"
    total_pages = max(1, math.ceil(total_matched / page_size)) if total_matched > 0 else 1
    safe_page = min(max(1, page), total_pages)
    offset = (safe_page - 1) * page_size

    page_rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM mrp_project_margins
                WHERE {where_sql}
                ORDER BY {sort_col} {sort_dir}, id ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    rows = [
        format_margin_row(
            r,
            margin_redline_pct=margin_redline_pct,
            labor_overhead_pct=labor_overhead_pct,
        )
        for r in page_rows
    ]

    # 6. 最近模拟运行记录
    recent_raw = (
        await db.execute(
            text("SELECT * FROM mrp_simulation_runs ORDER BY created_at DESC LIMIT 10")
        )
    ).mappings().all()

    return MrpOverviewData(
        perspective=perspective,
        cacheMeta=cache_meta,
        availableYears=years,
        kpis=kpis,
        marginRedlinePct=margin_redline_pct,
        laborOverheadPct=labor_overhead_pct,
        timeBucket=time_bucket,
        statusSummary=status_summary,
        perspectiveCounts=perspective_counts,
        timeSeries=time_series,
        page=safe_page,
        pageSize=page_size,
        totalPages=total_pages,
        totalMatched=total_matched,
        rows=rows,
        recentRuns=[map_run_summary(r) for r in recent_raw],
    )


async def get_project_drilldown(
    db: AsyncSession,
    *,
    target_key: str | None = None,
    project_code: str | None = None,
    margin_redline_pct: float = 18.0,
    labor_overhead_pct: float = 8.0,
) -> MrpDrilldownData:
    lookup = (target_key or project_code or "").strip()
    if not lookup:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="target_key 或 project_code 不能为空",
        )

    pm_row = (
        await db.execute(
            text(
                """
                SELECT * FROM mrp_project_margins
                WHERE target_key = :lookup OR project_code = :lookup
                ORDER BY CASE WHEN target_key = :lookup THEN 0 ELSE 1 END
                LIMIT 1
                """
            ),
            {"lookup": lookup},
        )
    ).mappings().first()
    if not pm_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到项目毛利缓存记录: {lookup}",
        )

    project = format_margin_row(
        pm_row,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
    )
    prj = project.projectCode or project.targetKey

    # 1. 关联销售订单
    so_rows = (
        await db.execute(
            text(
                """
                SELECT doc_code, doc_date, partner_name, material_code, material_name, qty, amount
                FROM sync_ys_records
                WHERE unit_key = 'sales_order'
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND (project_code = :prj OR doc_code = :prj)
                ORDER BY doc_date DESC NULLS LAST, id ASC
                LIMIT 100
                """
            ),
            {"prj": prj},
        )
    ).mappings().all()
    sales_orders = [
        MrpDrilldownOrderItem(
            docCode=str(r["doc_code"]),
            docDate=r["doc_date"],
            partnerName=r["partner_name"],
            materialCode=r["material_code"],
            materialName=r["material_name"],
            qty=round2(r["qty"]),
            amount=round2(r["amount"]),
        )
        for r in so_rows
    ]

    # 2. BOM 展开行（按最新单一 doc_id 去重）
    bom_rows = (
        await db.execute(
            text(
                """
                WITH latest_bom AS (
                    SELECT DISTINCT ON (COALESCE(NULLIF(project_code, ''), doc_code)) doc_id
                    FROM sync_ys_records
                    WHERE unit_key = 'mfg_bom'
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND (project_code = :prj OR doc_code = :prj)
                      AND doc_id IS NOT NULL
                    ORDER BY COALESCE(NULLIF(project_code, ''), doc_code), pubts DESC NULLS LAST
                )
                SELECT b.material_code, MAX(b.material_name) AS material_name, SUM(COALESCE(b.qty, 0)) AS qty
                FROM sync_ys_records b
                JOIN latest_bom lb ON b.doc_id = lb.doc_id
                WHERE b.unit_key = 'mfg_bom'
                  AND COALESCE(b.status, '') <> 'DELETED'
                  AND COALESCE(b.sync_status, 'active') = 'active'
                  AND b.material_code IS NOT NULL
                GROUP BY b.material_code
                ORDER BY qty DESC
                LIMIT 200
                """
            ),
            {"prj": prj},
        )
    ).mappings().all()

    mat_codes = [str(r["material_code"]) for r in bom_rows if r["material_code"]]
    price_map: dict[str, float] = {}
    if mat_codes:
        p_stmt = text(
            "SELECT material_code, default_unit_price FROM mrp_material_policies "
            "WHERE material_code IN :mats AND default_unit_price > 0"
        ).bindparams(bindparam("mats", expanding=True))
        for pr in (await db.execute(p_stmt, {"mats": mat_codes})).mappings().all():
            price_map[str(pr["material_code"])] = float(pr["default_unit_price"] or 0.0)

        inv_stmt = text(
            """
            SELECT material_code, SUM(COALESCE(amount, 0)) AS amt, SUM(COALESCE(qty, 0)) AS qty
            FROM sync_ys_records
            WHERE unit_key = 'fin_inventory_cost' AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND material_code IN :mats AND COALESCE(qty, 0) > 0
            GROUP BY material_code
            """
        ).bindparams(bindparam("mats", expanding=True))
        for ir in (await db.execute(inv_stmt, {"mats": mat_codes})).mappings().all():
            mc = str(ir["material_code"])
            if mc not in price_map and float(ir["qty"] or 0.0) > 0:
                price_map[mc] = float(ir["amt"] or 0.0) / float(ir["qty"])

    bom_lines = [
        MrpDrilldownBomItem(
            materialCode=str(r["material_code"]),
            materialName=r["material_name"],
            qty=round2(r["qty"]),
            unitPrice=round2(price_map.get(str(r["material_code"]), 0.0)),
            estimatedCost=round2(
                float(r["qty"] or 0.0) * price_map.get(str(r["material_code"]), 0.0)
            ),
        )
        for r in bom_rows
    ]

    # 3. 实际领料与委外成本单据
    cost_rows = (
        await db.execute(
            text(
                """
                SELECT unit_key, doc_code, doc_date, partner_name, material_code, material_name, qty, amount
                FROM sync_ys_records
                WHERE unit_key IN ('scm_material_out', 'mfg_subcontract_order')
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND project_code = :prj
                ORDER BY doc_date DESC NULLS LAST, id ASC
                LIMIT 150
                """
            ),
            {"prj": prj},
        )
    ).mappings().all()
    actual_costs = [
        MrpDrilldownCostDoc(
            unitKey=str(r["unit_key"]),
            docCode=str(r["doc_code"]),
            docDate=r["doc_date"],
            partnerName=r["partner_name"],
            materialCode=r["material_code"],
            materialName=r["material_name"],
            qty=round2(r["qty"]),
            amount=round2(r["amount"]),
        )
        for r in cost_rows
    ]

    return MrpDrilldownData(
        project=project,
        salesOrders=sales_orders,
        bomLines=bom_lines,
        actualCosts=actual_costs,
    )


async def stream_margins_csv(
    db: AsyncSession,
    *,
    perspective: RolePerspectiveKey = "executive",
    project_status: str | None = None,
    include_archived: bool = False,
    archived_only: bool = False,
    has_bom: bool | None = None,
    only_below_redline: bool = False,
    year: str | None = None,
    search: str | None = None,
    margin_redline_pct: float = 18.0,
    labor_overhead_pct: float = 8.0,
    sort_by: MrpSortBy = "latest_order_date",
    sort_order: SortOrder = "desc",
) -> AsyncGenerator[bytes, None]:
    where_sql, params = _build_margins_where(
        perspective=perspective,
        project_status=project_status,
        include_archived=include_archived,
        archived_only=archived_only,
        has_bom=has_bom,
        only_below_redline=only_below_redline,
        year=year,
        search=search,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
    )
    sort_col = _SORT_COL_MAP[sort_by]
    sort_dir = "ASC" if sort_order == "asc" else "DESC"

    hbuf = io.StringIO()
    hbuf.write("\ufeff")
    csv.writer(hbuf).writerow(
        [
            "项目标识",
            "项目编码",
            "项目名称",
            "客户名称",
            "生命周期状态",
            "归档状态",
            "最新订单日",
            "不含税收入(CNY)",
            "阶段1预估成本(CNY)",
            "阶段1毛利率(%)",
            "阶段2风险成本(CNY)",
            "阶段2风险毛利率(%)",
            "MOQ呆滞风险(CNY)",
            "阶段3实际成本(CNY)",
            "阶段3实际毛利率(%)",
            "偏差(%)",
        ]
    )
    yield hbuf.getvalue().encode("utf-8")

    batch_size = 500
    offset = 0
    while True:
        raw_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT * FROM mrp_project_margins
                    WHERE {where_sql}
                    ORDER BY {sort_col} {sort_dir}, id ASC
                    LIMIT :limit OFFSET :offset
                    """
                ),
                {**params, "limit": batch_size, "offset": offset},
            )
        ).mappings().all()
        if not raw_rows:
            break

        buf = io.StringIO()
        writer = csv.writer(buf)
        for raw in raw_rows:
            r = format_margin_row(
                raw,
                margin_redline_pct=margin_redline_pct,
                labor_overhead_pct=labor_overhead_pct,
            )
            writer.writerow(
                [
                    r.targetKey,
                    r.projectCode or "",
                    r.projectName or "",
                    r.customerName,
                    r.projectStatusLabel,
                    "已归档" if r.isArchived else "在管",
                    r.latestOrderDate or "",
                    r.revenueExTax,
                    r.stage1EstCost,
                    "" if r.stage1MarginPct is None else r.stage1MarginPct,
                    r.stage2RiskCost,
                    "" if r.stage2RiskMarginPct is None else r.stage2RiskMarginPct,
                    r.stage2ObsolescenceCost,
                    r.stage3TotalCost,
                    "" if r.stage3ActualMarginPct is None else r.stage3ActualMarginPct,
                    "" if r.varianceVsStage1Pct is None else r.varianceVsStage1Pct,
                ]
            )
        yield buf.getvalue().encode("utf-8")
        if len(raw_rows) < batch_size:
            break
        offset += batch_size


async def refresh_margins_cache(
    db: AsyncSession,
    *,
    dry_run: bool = False,
) -> MrpCacheRefreshData:
    """从 sync_ys_records 聚合销售/单版本BOM/实际领料委外重算 mrp_project_margins（严格剔除 mock 与草稿单）。"""
    started = time.monotonic()
    now = utc_now_naive()

    def _jobj(raw_val: Any) -> dict[str, Any]:
        if isinstance(raw_val, dict):
            return raw_val
        if not raw_val:
            return {}
        try:
            obj = json.loads(str(raw_val))
            return obj if isinstance(obj, dict) else {}
        except (TypeError, ValueError):
            return {}

    def _fnum(val: Any, default: float = 0.0) -> float:
        if val is None or isinstance(val, (bool, dict, list)):
            return default
        try:
            v = float(val)
            return v if math.isfinite(v) else default
        except (TypeError, ValueError):
            return default

    # 1. 项目主档字典
    mp_rows = (
        await db.execute(
            text(
                """
                SELECT doc_code, project_code, material_name, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'master_project'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all()
    master_prj_name: dict[str, str] = {}
    for mp in mp_rows:
        raw = _jobj(mp["raw_payload"])
        code = str(mp["project_code"] or raw.get("code") or mp["doc_code"] or "").strip()
        if not code:
            continue
        nm = raw.get("name")
        if isinstance(nm, dict):
            nm = nm.get("zh_CN") or nm.get("zh") or ""
        name_str = str(nm or mp["material_name"] or code).strip()
        master_prj_name[code] = name_str or code

    # 2. 物料单价与现存量（用于 Stage1 单版本 BOM 成本 & Stage2 账面/呆滞风险成本）
    policy_rows = (
        await db.execute(
            text(
                "SELECT material_code, default_unit_price, is_dedicated, moq, mpq, obsolescence_rate "
                "FROM mrp_material_policies"
            )
        )
    ).mappings().all()
    policy_by_mat = {
        str(r["material_code"]).strip(): dict(r) for r in policy_rows if r["material_code"]
    }

    avail_by_mat: dict[str, float] = defaultdict(float)
    for st in (
        await db.execute(
            text(
                """
                SELECT material_code, qty, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'scm_current_stock' AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all():
        raw = _jobj(st["raw_payload"])
        mc = str(st["material_code"] or raw.get("product_code") or "").strip()
        if mc:
            aq = _fnum(raw.get("availableqty") or raw.get("currentqty"), float(st["qty"] or 0.0))
            if aq > 0:
                avail_by_mat[mc] += aq

    inv_price_by_mat: dict[str, float] = {}
    inv_agg: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    for ic in (
        await db.execute(
            text(
                """
                SELECT material_code, qty, amount, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'fin_inventory_cost' AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all():
        raw = _jobj(ic["raw_payload"])
        mc = str(ic["material_code"] or raw.get("productCode") or "").strip()
        if not mc:
            continue
        q = _fnum(raw.get("num"), float(ic["qty"] or 0.0))
        m = _fnum(raw.get("money"), float(ic["amount"] or 0.0))
        p = _fnum(raw.get("price"), (m / q) if (q > 0 and m > 0) else 0.0)
        acc = inv_agg[mc]
        if m > 0 and q > 0:
            acc[0] += m
            acc[1] += q
        if p > 0:
            acc[2] = p
    for mc, (m_sum, q_sum, last_p) in inv_agg.items():
        avg_p = (m_sum / q_sum) if (q_sum > 0 and m_sum > 0) else last_p
        if avg_p > 0:
            inv_price_by_mat[mc] = avg_p

    po_price_by_mat: dict[str, tuple[float, str]] = {}
    for po in (
        await db.execute(
            text(
                """
                SELECT material_code, doc_date, qty, amount, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'scm_purchase_order' AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all():
        mc = str(po["material_code"] or "").strip()
        if not mc:
            continue
        raw = _jobj(po["raw_payload"])
        tax_r = _fnum(raw.get("purchaseOrders_taxRate") or raw.get("taxRate"), 13.0)
        p = _fnum(raw.get("purchaseOrders_natUnitPrice") or raw.get("natUnitPrice"), 0.0)
        if p <= 0:
            nat_tp = _fnum(
                raw.get("purchaseOrders_natTaxUnitPrice") or raw.get("natTaxUnitPrice"), 0.0
            )
            if nat_tp > 0:
                p = nat_tp / (1.0 + tax_r / 100.0)
        if p <= 0:
            q_po = _fnum(raw.get("purchaseOrders_qty") or raw.get("qty"), float(po["qty"] or 0.0))
            nat_m = _fnum(raw.get("purchaseOrders_natMoney") or raw.get("natMoney"), 0.0)
            if nat_m <= 0 and float(po["amount"] or 0.0) > 0:
                nat_m = float(po["amount"]) / (1.0 + tax_r / 100.0)
            if q_po > 0 and nat_m > 0:
                p = nat_m / q_po
        if p > 0:
            dk = str(po["doc_date"] or "")[:10]
            prev = po_price_by_mat.get(mc)
            if prev is None or dk >= prev[1]:
                po_price_by_mat[mc] = (p, dk)

    def _unit_prices(mc: str) -> tuple[float, float]:
        sp = inv_price_by_mat.get(mc, 0.0)
        pp = po_price_by_mat.get(mc, (0.0, ""))[0]
        pol = policy_by_mat.get(mc)
        dp = float(pol["default_unit_price"] or 0.0) if pol else 0.0
        stock_p = sp if sp > 0 else (pp if pp > 0 else dp)
        buy_p = pp if pp > 0 else (dp if dp > 0 else sp)
        return stock_p, buy_p

    # 3. 最新单版本 BOM 索引（母件 + WBS）
    parent_vers: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]] = {}
    wbs_vers: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]] = {}
    bom_counts: dict[str, int] = defaultdict(int)
    for b in (
        await db.execute(
            text(
                """
                SELECT doc_code, project_code, material_code, qty, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'mfg_bom' AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all():
        raw = _jobj(b["raw_payload"])
        p_code = str(raw.get("productCode") or b["doc_code"] or "").strip()
        w_code = str(raw.get("wbsCode") or b["project_code"] or "").strip()
        c_code = str(raw.get("bomComponent_productCode") or b["material_code"] or "").strip()
        if w_code:
            bom_counts[w_code] += 1
        if not c_code or c_code == p_code:
            continue
        bom_id = str(
            raw.get("bomId") or raw.get("BomComponent_bomId") or raw.get("versionCode") or "default"
        ).strip()
        sk = f"{raw.get('pubts') or raw.get('modifyTime') or ''}|{raw.get('versionCode') or ''}|{bom_id}"
        nq = _fnum(
            raw.get("BomComponent_numeratorQuantity")
            or raw.get("numeratorQuantity")
            or raw.get("BomComponent_quantity"),
            float(b["qty"] or 1.0),
        )
        dq = max(
            0.0001,
            _fnum(
                raw.get("BomComponent_denominatorQuantity") or raw.get("denominatorQuantity"),
                1.0,
            ),
        )
        sr_raw = _fnum(raw.get("BomComponent_scrap") or raw.get("scrap"), 0.0)
        sr = (sr_raw / 100.0) if sr_raw > 1.0 else max(0.0, sr_raw)
        fl = max(0.0, _fnum(raw.get("bomComponent_mustLossQuantity"), 0.0))
        edge = (c_code, (nq / dq) if (nq / dq) > 0 else 1.0, sr, fl)
        if p_code:
            bv = parent_vers.setdefault(p_code, {})
            if bom_id not in bv:
                bv[bom_id] = (sk, [edge])
            else:
                psk, el = bv[bom_id]
                el.append(edge)
                if sk > psk:
                    bv[bom_id] = (sk, el)
        if w_code:
            wv = wbs_vers.setdefault(w_code, {})
            if bom_id not in wv:
                wv[bom_id] = (sk, [edge])
            else:
                psk, el = wv[bom_id]
                el.append(edge)
                if sk > psk:
                    wv[bom_id] = (sk, el)

    bom_by_parent = {
        k: max(v.values(), key=lambda x: x[0])[1] for k, v in parent_vers.items() if v
    }
    bom_by_wbs = {k: max(v.values(), key=lambda x: x[0])[1] for k, v in wbs_vers.items() if v}

    # 4. 实际领料与委外成本
    cost_map: dict[str, dict[str, float]] = defaultdict(lambda: {"mat": 0.0, "sub": 0.0})
    for r in (
        await db.execute(
            text(
                """
                SELECT project_code AS prj, unit_key, COALESCE(SUM(amount::double precision), 0) AS amt
                FROM sync_ys_records
                WHERE unit_key IN ('scm_material_out', 'mfg_subcontract_order')
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND project_code IS NOT NULL AND project_code <> ''
                GROUP BY project_code, unit_key
                """
            )
        )
    ).mappings().all():
        prj_k = str(r["prj"]).strip()
        if str(r["unit_key"]) == "scm_material_out":
            cost_map[prj_k]["mat"] = float(r["amt"] or 0.0)
        else:
            cost_map[prj_k]["sub"] = float(r["amt"] or 0.0)

    # 5. 按项目聚合有效销售订单（剔除 mock 与开立草稿单，按真实人民币含税/不含税聚合）
    so_rows = (
        await db.execute(
            text(
                """
                SELECT doc_code, doc_date, status, partner_name, project_code,
                       material_code, qty, amount, raw_payload
                FROM sync_ys_records
                WHERE unit_key = 'sales_order'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().all()

    prj_groups: dict[str, dict[str, Any]] = {}
    for so in so_rows:
        raw = _jobj(so["raw_payload"])
        st_raw = str(
            raw.get("nextStatusName")
            or raw.get("nextStatus")
            or raw.get("statusCode")
            or so["status"]
            or ""
        ).strip()
        if st_raw in ("开立", "DRAFT", "OPPOSE", "SUBMIT"):
            continue
        doc_code = str(raw.get("code") or so["doc_code"] or "").strip()
        if not doc_code:
            continue
        odp = _jobj(raw.get("orderDetailPrices"))
        op = _jobj(raw.get("orderPrices"))
        odc = _jobj(raw.get("orderDefineCharacter"))
        prj = str(
            so["project_code"]
            or raw.get("projectId_code")
            or raw.get("orderDefineCharacter__TR20")
            or odc.get("TR20")
            or ""
        ).strip()
        tk = prj if (prj and prj != "FXM") else doc_code
        tax_r = _fnum(raw.get("taxRate"), 13.0)
        exch_r = (
            _fnum(raw.get("orderDefineCharacter__TR65"), 0.0)
            or _fnum(odc.get("TR65"), 0.0)
            or _fnum(op.get("exchRate"), 1.0)
            or 1.0
        )
        nat_sum = _fnum(odp.get("natSum") or raw.get("natSum"), 0.0)
        nat_money = _fnum(odp.get("natMoney") or raw.get("natMoney"), 0.0)
        if nat_sum <= 0:
            ori_sum = _fnum(raw.get("oriSum"), float(so["amount"] or 0.0))
            nat_sum = ori_sum * exch_r if ori_sum > 0 else 0.0
        if nat_money <= 0 and nat_sum > 0:
            nat_money = nat_sum / (1.0 + tax_r / 100.0)

        ord_q = max(0.0, _fnum(raw.get("qty"), float(so["qty"] or 0.0)))
        del_q = max(
            0.0,
            _fnum(raw.get("totalOutStockQuantity"), 0.0),
            _fnum(raw.get("sendQty"), 0.0),
        )
        mat_code = str(raw.get("productCode") or raw.get("skuCode") or so["material_code"] or "").strip()
        d_str = str(raw.get("vouchdate") or so["doc_date"] or "")[:10]
        prj_name_hint = str(
            raw.get("orderDefineCharacter__TR21")
            or odc.get("TR21")
            or raw.get("projectId_name")
            or ""
        ).strip()

        g = prj_groups.get(tk)
        if g is None:
            g = {
                "target_key": tk,
                "project_code": prj if prj else None,
                "project_name": master_prj_name.get(prj) or prj_name_hint or prj or doc_code,
                "customer_name": str(raw.get("agentId_name") or so["partner_name"] or "").strip() or None,
                "so_codes": set(),
                "earliest": d_str or None,
                "latest": d_str or None,
                "line_cnt": 0,
                "rev_tax": 0.0,
                "rev_ex": 0.0,
                "ord_qty_sum": 0.0,
                "del_qty_sum": 0.0,
                "mat_demands": defaultdict(float),
                "has_bom_match": False,
                "fallback_cost": 0.0,
            }
            prj_groups[tk] = g
        g["so_codes"].add(doc_code)
        g["line_cnt"] += 1
        g["rev_tax"] += nat_sum
        g["rev_ex"] += nat_money
        g["ord_qty_sum"] += ord_q
        g["del_qty_sum"] += min(ord_q, del_q) if ord_q > 0 else del_q
        if d_str:
            if not g["earliest"] or d_str < g["earliest"]:
                g["earliest"] = d_str
            if not g["latest"] or d_str > g["latest"]:
                g["latest"] = d_str

        edges = bom_by_parent.get(mat_code) or (bom_by_wbs.get(prj) if (prj and prj != "FXM") else None)
        if edges:
            g["has_bom_match"] = True
            for c_code, uq, sr, fl in edges:
                g["mat_demands"][c_code] += ord_q * uq * (1.0 + sr) + fl
        else:
            sp, _ = _unit_prices(mat_code)
            if sp > 0 and ord_q > 0:
                g["fallback_cost"] += ord_q * sp

    upserted = 0
    if not dry_run:
        # 跨进程/跨容器（多 Uvicorn Worker + Sync Worker）事务级互斥锁
        await db.execute(text("SELECT pg_advisory_xact_lock(91827303)"))
        active_keys: list[str] = []
        for tk, g in prj_groups.items():
            prj = g["project_code"]
            is_real_prj = bool(prj and prj != "FXM")
            in_mp = bool(is_real_prj and prj in master_prj_name)
            bom_cnt = bom_counts.get(prj, 0) if is_real_prj else 0

            s1_cost = float(g["fallback_cost"])
            s2_book = float(g["fallback_cost"])
            s2_obs = 0.0
            for c_code, gross_q in g["mat_demands"].items():
                sp, bp = _unit_prices(c_code)
                s1_cost += gross_q * sp
                lock_q = min(gross_q, avail_by_mat.get(c_code, 0.0))
                buy_q = max(0.0, gross_q - lock_q)
                s2_book += lock_q * sp + buy_q * bp
                pol = policy_by_mat.get(c_code)
                if pol and bool(pol.get("is_dedicated")) and buy_q > 0:
                    moq_v = max(1.0, float(pol.get("moq") or 1.0))
                    mpq_v = max(1.0, float(pol.get("mpq") or 1.0))
                    sug_q = max(moq_v, math.ceil(buy_q / mpq_v) * mpq_v)
                    s2_obs += max(0.0, sug_q - buy_q) * bp * float(pol.get("obsolescence_rate") or 1.0)

            s1_source = (
                "bom"
                if g["has_bom_match"]
                else ("stock_fallback" if s1_cost > 0 else "missing")
            )
            deliv_pct = (
                round(min(100.0, (g["del_qty_sum"] / g["ord_qty_sum"]) * 100.0), 1)
                if g["ord_qty_sum"] > 0
                else 0.0
            )
            # 严禁将公共 FXM 非项目领料池重复累加到每张独立 FXM 销售单上导致实际成本虚增百倍
            if is_real_prj:
                act_mat = round(cost_map.get(prj, {}).get("mat", 0.0), 2)
                act_sub = round(cost_map.get(prj, {}).get("sub", 0.0), 2)
            else:
                act_mat = round(s1_cost * (deliv_pct / 100.0), 2) if deliv_pct > 0 else 0.0
                act_sub = 0.0
            so_codes = sorted(g["so_codes"])[:50]
            tk_clean = tk[:160]
            active_keys.append(tk_clean)

            await db.execute(
                text(
                    """
                    INSERT INTO mrp_project_margins (
                        id, target_key, project_code, project_name,
                        in_master_project, has_sales_order, has_bom, has_material_out,
                        is_obsolete, is_archived, project_status, customer_name,
                        sales_order_codes_json, earliest_order_date, latest_order_date,
                        delivery_progress_pct, order_line_count, bom_line_count,
                        revenue_with_tax, revenue_ex_tax,
                        stage1_mat_cost, stage1_source, stage2_book_mat_cost, stage2_obs_cost,
                        stage3_actual_mat_cost, stage3_subcontract_cost, computed_at
                    ) VALUES (
                        :id, :target_key, :project_code, :project_name,
                        :in_mp, true, :has_bom, :has_mat_out,
                        false, false, :project_status, :customer_name,
                        :so_codes_json, :earliest, :latest,
                        :deliv_pct, :line_cnt, :bom_cnt,
                        :rev_tax, :rev_ex,
                        :s1_mat, :s1_source, :s2_mat, :s2_obs,
                        :act_mat, :act_sub, :now
                    )
                    ON CONFLICT (target_key) DO UPDATE SET
                        project_code = EXCLUDED.project_code,
                        project_name = EXCLUDED.project_name,
                        in_master_project = EXCLUDED.in_master_project,
                        has_sales_order = true,
                        has_bom = EXCLUDED.has_bom,
                        has_material_out = EXCLUDED.has_material_out,
                        project_status = EXCLUDED.project_status,
                        customer_name = EXCLUDED.customer_name,
                        sales_order_codes_json = EXCLUDED.sales_order_codes_json,
                        earliest_order_date = EXCLUDED.earliest_order_date,
                        latest_order_date = EXCLUDED.latest_order_date,
                        delivery_progress_pct = EXCLUDED.delivery_progress_pct,
                        order_line_count = EXCLUDED.order_line_count,
                        bom_line_count = EXCLUDED.bom_line_count,
                        revenue_with_tax = EXCLUDED.revenue_with_tax,
                        revenue_ex_tax = EXCLUDED.revenue_ex_tax,
                        stage1_mat_cost = EXCLUDED.stage1_mat_cost,
                        stage1_source = EXCLUDED.stage1_source,
                        stage2_book_mat_cost = EXCLUDED.stage2_book_mat_cost,
                        stage2_obs_cost = EXCLUDED.stage2_obs_cost,
                        stage3_actual_mat_cost = EXCLUDED.stage3_actual_mat_cost,
                        stage3_subcontract_cost = EXCLUDED.stage3_subcontract_cost,
                        computed_at = EXCLUDED.computed_at
                    """
                ),
                {
                    "id": tk_clean,
                    "target_key": tk_clean,
                    "project_code": prj[:64] if prj else None,
                    "project_name": str(g["project_name"] or tk_clean)[:200],
                    "in_mp": in_mp,
                    "has_bom": bool(g["has_bom_match"] or bom_cnt > 0),
                    "has_mat_out": act_mat > 0,
                    "project_status": "completed" if deliv_pct >= 99.0 else ("in_progress" if prj else "unassigned"),
                    "customer_name": str(g["customer_name"])[:200] if g["customer_name"] else None,
                    "so_codes_json": json.dumps(so_codes, ensure_ascii=False),
                    "earliest": g["earliest"],
                    "latest": g["latest"],
                    "deliv_pct": deliv_pct,
                    "line_cnt": int(g["line_cnt"]),
                    "bom_cnt": bom_cnt,
                    "rev_tax": round(g["rev_tax"], 2),
                    "rev_ex": round(g["rev_ex"], 2),
                    "s1_mat": round(s1_cost, 2),
                    "s1_source": s1_source,
                    "s2_mat": round(s2_book, 2),
                    "s2_obs": round(s2_obs, 2),
                    "act_mat": act_mat,
                    "act_sub": act_sub,
                    "now": now,
                },
            )
            upserted += 1

        if active_keys:
            await db.execute(
                text(
                    "DELETE FROM mrp_project_margins "
                    "WHERE is_archived = false AND NOT (target_key = ANY(:keys))"
                ),
                {"keys": active_keys},
            )
        await db.commit()

    return MrpCacheRefreshData(
        dryRun=dry_run,
        scannedProjects=len(prj_groups),
        upsertedRows=upserted,
        durationMs=max(1, int((time.monotonic() - started) * 1000)),
        computedAt=now.isoformat(),
    )


async def archive_project(
    db: AsyncSession,
    *,
    target_key: str,
    archived: bool,
    archive_note: str | None = None,
) -> dict[str, Any]:
    now = utc_now_naive()
    res = await db.execute(
        text(
            """
            UPDATE mrp_project_margins
            SET is_archived = :archived,
                archived_at = :archived_at,
                archive_note = :archive_note
            WHERE target_key = :target_key
            RETURNING target_key, is_archived, archived_at, archive_note
            """
        ),
        {
            "target_key": target_key,
            "archived": archived,
            "archived_at": now if archived else None,
            "archive_note": archive_note if archived else None,
        },
    )
    row = res.mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到项目毛利记录: {target_key}",
        )
    await db.commit()
    return {
        "targetKey": str(row["target_key"]),
        "isArchived": bool(row["is_archived"]),
        "archivedAt": iso_dt(row["archived_at"]),
        "archiveNote": row["archive_note"],
    }


async def archive_projects_batch(
    db: AsyncSession,
    *,
    target_keys: list[str],
    archived: bool,
    archive_note: str | None = None,
) -> dict[str, Any]:
    clean_keys = list(dict.fromkeys(k.strip() for k in target_keys if k and k.strip()))
    if not clean_keys:
        return {"updatedCount": 0, "targetKeys": [], "isArchived": archived}

    now = utc_now_naive()
    stmt = text(
        """
        UPDATE mrp_project_margins
        SET is_archived = :archived,
            archived_at = :archived_at,
            archive_note = :archive_note
        WHERE target_key IN :keys
        RETURNING target_key
        """
    ).bindparams(bindparam("keys", expanding=True))
    updated_rows = (
        await db.execute(
            stmt,
            {
                "keys": clean_keys,
                "archived": archived,
                "archived_at": now if archived else None,
                "archive_note": archive_note if archived else None,
            },
        )
    ).scalars().all()
    await db.commit()
    return {
        "updatedCount": len(updated_rows),
        "targetKeys": [str(k) for k in updated_rows],
        "isArchived": archived,
    }
