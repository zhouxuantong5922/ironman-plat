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
    """从 sync_ys_records 聚合销售/BOM/实际领料委外重算 mrp_project_margins（支持 dry_run 预览）。"""
    started = time.monotonic()
    now = utc_now_naive()

    # 按项目聚合销售订单
    so_agg = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(NULLIF(project_code, ''), doc_code) AS target_key,
                    MAX(NULLIF(project_code, '')) AS project_code,
                    MAX(partner_name) AS customer_name,
                    ARRAY_AGG(DISTINCT doc_code) AS so_codes,
                    MIN(SUBSTRING(COALESCE(doc_date, ''), 1, 10)) AS earliest_date,
                    MAX(SUBSTRING(COALESCE(doc_date, ''), 1, 10)) AS latest_date,
                    COUNT(*) AS line_cnt,
                    COALESCE(SUM(amount::double precision), 0) AS rev_with_tax
                FROM sync_ys_records
                WHERE unit_key = 'sales_order'
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                GROUP BY target_key
                """
            )
        )
    ).mappings().all()

    bom_counts = {
        str(r["prj"]): int(r["cnt"] or 0)
        for r in (
            await db.execute(
                text(
                    "SELECT project_code AS prj, COUNT(*) AS cnt FROM sync_ys_records "
                    "WHERE unit_key = 'mfg_bom' AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND project_code IS NOT NULL AND project_code <> '' "
                    "GROUP BY project_code"
                )
            )
        ).mappings().all()
    }

    cost_map: dict[str, dict[str, float]] = defaultdict(lambda: {"mat": 0.0, "sub": 0.0})
    for r in (
        await db.execute(
            text(
                """
                SELECT project_code AS prj, unit_key, COALESCE(SUM(amount::double precision), 0) AS amt
                FROM sync_ys_records
                WHERE unit_key IN ('scm_material_out', 'mfg_subcontract_order')
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND project_code IS NOT NULL AND project_code <> ''
                GROUP BY project_code, unit_key
                """
            )
        )
    ).mappings().all():
        prj = str(r["prj"])
        if str(r["unit_key"]) == "scm_material_out":
            cost_map[prj]["mat"] = float(r["amt"] or 0.0)
        else:
            cost_map[prj]["sub"] = float(r["amt"] or 0.0)

    upserted = 0
    if not dry_run:
        for row in so_agg:
            tk = str(row["target_key"])
            prj = row["project_code"]
            rev_tax = float(row["rev_with_tax"] or 0.0)
            rev_ex = rev_tax / 1.13
            bom_cnt = bom_counts.get(prj or tk, 0)
            act_mat = cost_map.get(prj or tk, {}).get("mat", 0.0)
            act_sub = cost_map.get(prj or tk, {}).get("sub", 0.0)
            so_codes = [str(c) for c in (row["so_codes"] or []) if c][:50]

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
                        false, true, :has_bom, :has_mat_out,
                        false, false, :project_status, :customer_name,
                        :so_codes_json, :earliest, :latest,
                        0, :line_cnt, :bom_cnt,
                        :rev_tax, :rev_ex,
                        :s1_mat, :s1_source, :s2_mat, 0,
                        :act_mat, :act_sub, :now
                    )
                    ON CONFLICT (target_key) DO UPDATE SET
                        has_sales_order = true,
                        has_bom = EXCLUDED.has_bom,
                        has_material_out = EXCLUDED.has_material_out,
                        order_line_count = EXCLUDED.order_line_count,
                        bom_line_count = EXCLUDED.bom_line_count,
                        revenue_with_tax = EXCLUDED.revenue_with_tax,
                        revenue_ex_tax = EXCLUDED.revenue_ex_tax,
                        stage3_actual_mat_cost = EXCLUDED.stage3_actual_mat_cost,
                        stage3_subcontract_cost = EXCLUDED.stage3_subcontract_cost,
                        computed_at = EXCLUDED.computed_at
                    """
                ),
                {
                    "id": tk[:160],
                    "target_key": tk[:160],
                    "project_code": prj,
                    "project_name": prj,
                    "has_bom": bom_cnt > 0,
                    "has_mat_out": act_mat > 0,
                    "project_status": "in_progress" if prj else "unassigned",
                    "customer_name": row["customer_name"],
                    "so_codes_json": json.dumps(so_codes, ensure_ascii=False),
                    "earliest": row["earliest_date"] or None,
                    "latest": row["latest_date"] or None,
                    "line_cnt": int(row["line_cnt"] or 0),
                    "bom_cnt": bom_cnt,
                    "rev_tax": rev_tax,
                    "rev_ex": rev_ex,
                    "s1_mat": act_mat,
                    "s1_source": "bom" if bom_cnt > 0 else "order_cost",
                    "s2_mat": act_mat,
                    "act_mat": act_mat,
                    "act_sub": act_sub,
                    "now": now,
                },
            )
            upserted += 1
        await db.commit()

    return MrpCacheRefreshData(
        dryRun=dry_run,
        scannedProjects=len(so_agg),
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
