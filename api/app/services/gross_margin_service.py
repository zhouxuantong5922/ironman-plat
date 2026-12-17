import csv
import io
import math
from collections import defaultdict
from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.gross_margin import (
    GmAttribution,
    GmCurrencyBreakdownItem,
    GmDimBucket,
    GmDrilldownData,
    GmDrilldownDocuments,
    GmFilterOptions,
    GmFxmCoverageCheck,
    GmGlReconciliationCheck,
    GmInventoryPostingCheck,
    GmMaterialOutDoc,
    GmMaterialVarianceItem,
    GmOrderRow,
    GmOverviewData,
    GmPurchaseOrderDoc,
    GmQualityChecks,
    GmRefreshStatus,
    GmScopeMetadata,
    GmSelectionSummaryData,
    GmSubcontractDoc,
    GmSummaryMetrics,
    GmTimeMatchingCheck,
)

EXPORT_MAX_ROWS = 50000


def _round2(val: float) -> float:
    return round(float(val), 2)


def _pct(profit: float, rev: float) -> float | None:
    if rev <= 0:
        return None
    return round((profit / rev) * 100.0, 2)


def _build_where_clause(
    *,
    basis: Literal["order", "realized"],
    date_from: str | None = None,
    date_to: str | None = None,
    sales_type: str | None = None,
    sales_dept: str | None = None,
    order_status: str | None = None,
    cost_basis: str | None = None,
    quality_filter: Literal["all", "rev_zero_cost", "cost_zero_rev", "missing_cost"] = "all",
    search: str | None = None,
    apply_quality_filter: bool = True,
) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if date_from:
        if basis == "realized":
            clauses.append("COALESCE(acct_period, SUBSTRING(order_date, 1, 7)) >= :period_from")
            params["period_from"] = date_from[:7]
        else:
            clauses.append("order_date >= :date_from")
            params["date_from"] = date_from

    if date_to:
        if basis == "realized":
            clauses.append("COALESCE(acct_period, SUBSTRING(order_date, 1, 7)) <= :period_to")
            params["period_to"] = date_to[:7]
        else:
            clauses.append("order_date <= :date_to")
            params["date_to"] = date_to

    if sales_type and sales_type != "all":
        clauses.append("sales_type = :sales_type")
        params["sales_type"] = sales_type

    if sales_dept and sales_dept != "all":
        if sales_dept == "未分配部门":
            clauses.append("(sales_dept IS NULL OR sales_dept = '')")
        else:
            clauses.append("sales_dept = :sales_dept")
            params["sales_dept"] = sales_dept

    if order_status and order_status != "all":
        clauses.append("order_status = :order_status")
        params["order_status"] = order_status

    if cost_basis and cost_basis != "all":
        clauses.append("cost_basis = :cost_basis")
        params["cost_basis"] = cost_basis

    if apply_quality_filter and quality_filter != "all":
        if quality_filter == "rev_zero_cost":
            clauses.append(
                "realized_excl_tax_amt > 0 "
                "AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) <= 0"
            )
        elif quality_filter == "cost_zero_rev":
            clauses.append(
                "realized_excl_tax_amt <= 0 "
                "AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) > 0"
            )
        elif quality_filter == "missing_cost":
            clauses.append("cost_basis = 'missing'")

    if search and search.strip():
        clauses.append(
            "("
            "order_no ILIKE :search_kw "
            "OR COALESCE(project_code, '') ILIKE :search_kw "
            "OR COALESCE(project_name, '') ILIKE :search_kw "
            "OR COALESCE(customer_name, '') ILIKE :search_kw "
            "OR COALESCE(sales_person, '') ILIKE :search_kw "
            "OR material_code ILIKE :search_kw "
            "OR COALESCE(material_name, '') ILIKE :search_kw"
            ")"
        )
        params["search_kw"] = f"%{search.strip()}%"

    return " AND ".join(clauses), params


def _metrics_from_agg_row(row: Any, labor_overhead_pct: float) -> GmSummaryMetrics:
    labor_rate = labor_overhead_pct / 100.0
    order_count = int(row["order_count"] or 0)
    line_count = int(row["line_count"] or 0)
    order_rev = float(row["order_rev"] or 0.0)
    realized_rev = float(row["realized_rev"] or 0.0)

    costed_order_rev = float(row["costed_order_rev"] or 0.0)
    costed_est_mat = float(row["costed_est_mat"] or 0.0)
    costed_dyn_mat = float(row["costed_dyn_mat"] or 0.0)
    costed_moq_risk = float(row["costed_moq_risk"] or 0.0)
    total_moq_risk = float(row["total_moq_risk"] or 0.0)
    act_direct_cost = float(row["act_direct_cost"] or 0.0)

    costed_labor = costed_order_rev * labor_rate
    t0_profit = costed_order_rev - (costed_est_mat + costed_labor)
    t1_book_profit = costed_order_rev - (costed_dyn_mat + costed_labor)
    t1_risk_profit = t1_book_profit - costed_moq_risk

    t2_labor = realized_rev * labor_rate
    t2_profit = realized_rev - (act_direct_cost + t2_labor)

    return GmSummaryMetrics(
        orderCount=order_count,
        lineCount=line_count,
        orderExclTaxAmt=_round2(order_rev),
        realizedExclTaxAmt=_round2(realized_rev),
        t0GmPct=_pct(t0_profit, costed_order_rev),
        t1BookGmPct=_pct(t1_book_profit, costed_order_rev),
        t1RiskGmPct=_pct(t1_risk_profit, costed_order_rev),
        t2ActualGmPct=_pct(t2_profit, realized_rev),
        t0ProfitAmt=_round2(t0_profit) if costed_order_rev > 0 else 0.0,
        t2ProfitAmt=_round2(t2_profit),
        moqIdleRiskCost=_round2(total_moq_risk),
    )


_AGG_SELECT_COLUMNS = """
    COUNT(DISTINCT order_no) AS order_count,
    COUNT(*) AS line_count,
    COALESCE(SUM(order_excl_tax_amt), 0) AS order_rev,
    COALESCE(SUM(realized_excl_tax_amt), 0) AS realized_rev,
    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN order_excl_tax_amt ELSE 0 END), 0) AS costed_order_rev,
    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN est_bom_mat_cost ELSE 0 END), 0) AS costed_est_mat,
    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN dyn_mrp_mat_cost ELSE 0 END), 0) AS costed_dyn_mat,
    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN moq_idle_risk_cost ELSE 0 END), 0) AS costed_moq_risk,
    COALESCE(SUM(moq_idle_risk_cost), 0) AS total_moq_risk,
    COALESCE(SUM(act_mat_cost + act_outsource_fee + act_project_direct_fee), 0) AS act_direct_cost
"""


def _format_order_row(r: Any, labor_overhead_pct: float) -> GmOrderRow:
    labor_rate = labor_overhead_pct / 100.0
    order_rev = float(r["order_excl_tax_amt"] or 0.0)
    realized_rev = float(r["realized_excl_tax_amt"] or 0.0)
    est_mat = float(r["est_bom_mat_cost"] or 0.0)
    dyn_mat = float(r["dyn_mrp_mat_cost"] or 0.0)
    moq_risk = float(r["moq_idle_risk_cost"] or 0.0)
    act_mat = float(r["act_mat_cost"] or 0.0)
    act_out = float(r["act_outsource_fee"] or 0.0)
    act_prj = float(r["act_project_direct_fee"] or 0.0)
    cost_basis = str(r["cost_basis"])

    t0_pct: float | None = None
    t1_risk_pct: float | None = None
    if cost_basis != "missing" and order_rev > 0:
        order_labor = order_rev * labor_rate
        t0_pct = _pct(order_rev - (est_mat + order_labor), order_rev)
        t1_risk_pct = _pct(order_rev - (dyn_mat + moq_risk + order_labor), order_rev)

    t2_pct: float | None = None
    if realized_rev > 0:
        t2_labor = realized_rev * labor_rate
        t2_pct = _pct(realized_rev - (act_mat + act_out + act_prj + t2_labor), realized_rev)

    deviation_pct: float | None = None
    if t2_pct is not None and t0_pct is not None:
        deviation_pct = round(t2_pct - t0_pct, 2)

    return GmOrderRow(
        id=str(r["id"]),
        orderNo=str(r["order_no"]),
        projectCode=r["project_code"],
        projectName=r["project_name"],
        salesType=str(r["sales_type"]),
        salesDept=r["sales_dept"],
        salesPerson=r["sales_person"],
        customerName=r["customer_name"],
        materialCode=str(r["material_code"]),
        materialName=r["material_name"],
        orderDate=str(r["order_date"]),
        acctPeriod=r["acct_period"],
        orderStatus=str(r["order_status"]),
        isClosedPeriod=bool(r["is_closed_period"]),
        hasBom=bool(r["has_bom"]),
        costBasis=cost_basis,
        orderQty=round(float(r["order_qty"] or 0.0), 4),
        deliveredQty=round(float(r["delivered_qty"] or 0.0), 4),
        origCurrency=str(r["orig_currency"] or "CNY"),
        exchangeRate=round(float(r["exchange_rate"] or 1.0), 4),
        orderExclTaxAmt=_round2(order_rev),
        realizedExclTaxAmt=_round2(realized_rev),
        estBomMatCost=_round2(est_mat),
        dynMrpMatCost=_round2(dyn_mat),
        moqIdleRiskCost=_round2(moq_risk),
        actMatCost=_round2(act_mat),
        actOutsourceFee=_round2(act_out),
        t0GmPct=t0_pct,
        t1RiskGmPct=t1_risk_pct,
        t2ActualGmPct=t2_pct,
        deviationPct=deviation_pct,
    )


async def get_refresh_status(db: AsyncSession) -> GmRefreshStatus:
    res = await db.execute(
        text(
            "SELECT COUNT(*) AS cnt, MAX(updated_at) AS last_updated "
            "FROM cockpit_order_gross_margins"
        )
    )
    row = res.mappings().one()
    total = int(row["cnt"] or 0)
    last_dt: datetime | None = row["last_updated"]
    return GmRefreshStatus(
        running=False,
        phase="宽表已就绪",
        processed=total,
        total=total,
        percent=100,
        lastRefreshedAt=last_dt.isoformat() if last_dt else None,
        durationMs=0,
    )


async def get_filter_options(db: AsyncSession) -> GmFilterOptions:
    sales_types_res = await db.execute(
        text(
            "SELECT DISTINCT sales_type FROM cockpit_order_gross_margins "
            "WHERE sales_type IS NOT NULL AND sales_type <> '' ORDER BY sales_type"
        )
    )
    sales_depts_res = await db.execute(
        text(
            "SELECT DISTINCT sales_dept FROM cockpit_order_gross_margins "
            "WHERE sales_dept IS NOT NULL AND sales_dept <> '' ORDER BY sales_dept"
        )
    )
    statuses_res = await db.execute(
        text(
            "SELECT DISTINCT order_status FROM cockpit_order_gross_margins "
            "WHERE order_status IS NOT NULL AND order_status <> '' ORDER BY order_status"
        )
    )
    years_res = await db.execute(
        text(
            "SELECT DISTINCT SUBSTRING(order_date, 1, 4) AS yr "
            "FROM cockpit_order_gross_margins "
            "WHERE LENGTH(order_date) >= 4 "
            "ORDER BY yr DESC"
        )
    )
    return GmFilterOptions(
        salesTypes=[str(r[0]) for r in sales_types_res.fetchall()],
        salesDepts=[str(r[0]) for r in sales_depts_res.fetchall()],
        orderStatuses=[str(r[0]) for r in statuses_res.fetchall()],
        availableYears=[str(r[0]) for r in years_res.fetchall() if r[0]],
    )


async def _query_dim_buckets(
    db: AsyncSession,
    *,
    key_expr: str,
    where_sql: str,
    params: dict[str, Any],
    labor_overhead_pct: float,
    order_by_sql: str = "order_rev DESC",
    limit: int | None = None,
    compute_qoq: bool = False,
) -> list[GmDimBucket]:
    limit_clause = f" LIMIT {int(limit)}" if limit else ""
    sql = f"""
        SELECT
            {key_expr} AS dim_key,
            {_AGG_SELECT_COLUMNS}
        FROM cockpit_order_gross_margins
        WHERE {where_sql}
        GROUP BY dim_key
        ORDER BY {order_by_sql}
        {limit_clause}
    """
    res = await db.execute(text(sql), params)
    buckets: list[GmDimBucket] = []
    prev_t2: float | None = None
    for row in res.mappings().all():
        metrics = _metrics_from_agg_row(row, labor_overhead_pct)
        qoq: float | None = None
        if compute_qoq:
            if prev_t2 is not None and metrics.t2ActualGmPct is not None:
                qoq = round(metrics.t2ActualGmPct - prev_t2, 2)
            if metrics.t2ActualGmPct is not None:
                prev_t2 = metrics.t2ActualGmPct
        buckets.append(
            GmDimBucket(
                key=str(row["dim_key"] or "未分类"),
                qoqDeltaPct=qoq,
                **metrics.model_dump(),
            )
        )
    return buckets


async def _build_quality_checks(
    db: AsyncSession,
    *,
    base_where_sql: str,
    base_params: dict[str, Any],
    matched_realized_rev: float,
) -> GmQualityChecks:
    # ① 收入成本时间配比校验 & ④ 无 BOM / FXM 备件覆盖率（基于不含 qualityFilter 的筛选范围）
    qc_sql = f"""
        SELECT
            COUNT(*) FILTER (
                WHERE realized_excl_tax_amt > 0
                  AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) <= 0
            ) AS rev_zero_cost_cnt,
            COUNT(*) FILTER (
                WHERE realized_excl_tax_amt <= 0
                  AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) > 0
            ) AS cost_zero_rev_cnt,
            COUNT(*) FILTER (WHERE NOT has_bom) AS fxm_total,
            COUNT(*) FILTER (WHERE NOT has_bom AND cost_basis <> 'missing') AS fxm_covered,
            COUNT(*) FILTER (WHERE cost_basis = 'missing') AS missing_cost_cnt
        FROM cockpit_order_gross_margins
        WHERE {base_where_sql}
    """
    qc_row = (await db.execute(text(qc_sql), base_params)).mappings().one()
    rev_zero_cost = int(qc_row["rev_zero_cost_cnt"] or 0)
    cost_zero_rev = int(qc_row["cost_zero_rev_cnt"] or 0)
    fxm_total = int(qc_row["fxm_total"] or 0)
    fxm_covered = int(qc_row["fxm_covered"] or 0)
    missing_cost = int(qc_row["missing_cost_cnt"] or 0)

    tm_status: Literal["ok", "warning"] = (
        "warning" if (rev_zero_cost > 0 or cost_zero_rev > 0) else "ok"
    )
    tm_summary = (
        f"已确认收入无成本 {rev_zero_cost} 行，已领料未确认收入 {cost_zero_rev} 行。"
        if tm_status == "warning"
        else "当前范围内收入与实际成本时间配比全部正常。"
    )

    fxm_pct = round((fxm_covered / fxm_total) * 100.0, 1) if fxm_total > 0 else 100.0
    fxm_status: Literal["ok", "warning"] = "warning" if missing_cost > 0 else "ok"
    fxm_summary = (
        f"无 BOM 行共 {fxm_total} 条，兜底覆盖 {fxm_covered} 条（{fxm_pct}%），待补成本 {missing_cost} 条。"
    )

    # ② 存货核算记账状态校验（检查 sync_ys_records 中实发 qty > 0 但 amount = 0 的材料出库单）
    unposted_cnt = 0
    sample_codes: list[str] = []
    try:
        inv_cnt_res = await db.execute(
            text(
                "SELECT COUNT(*) FROM sync_ys_records "
                "WHERE unit_key = 'scm_material_out' AND is_mock = false "
                "AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' "
                "AND COALESCE(qty, 0) > 0 AND COALESCE(amount, 0) = 0"
            )
        )
        unposted_cnt = int(inv_cnt_res.scalar() or 0)
        if unposted_cnt > 0:
            sample_res = await db.execute(
                text(
                    "SELECT DISTINCT doc_code FROM sync_ys_records "
                    "WHERE unit_key = 'scm_material_out' AND is_mock = false "
                    "AND COALESCE(status, '') <> 'DELETED' "
                    "AND COALESCE(sync_status, 'active') = 'active' "
                    "AND COALESCE(qty, 0) > 0 "
                    "AND COALESCE(amount, 0) = 0 AND doc_code IS NOT NULL "
                    "LIMIT 3"
                )
            )
            sample_codes = [str(r[0]) for r in sample_res.fetchall() if r[0]]
    except SQLAlchemyError:
        unposted_cnt = 0

    inv_status: Literal["ok", "warning"] = "warning" if unposted_cnt > 0 else "ok"
    sample_hint = f"（例：{', '.join(sample_codes)}）" if sample_codes else ""
    inv_summary = (
        f"检测到 {unposted_cnt} 条零金额材料出库单尚未完成存货核算记账{sample_hint}。"
        if unposted_cnt > 0
        else "材料出库单均已完成存货成本核算记账。"
    )

    # ③ 总账主营收入/成本勾稽（检查 sync_ys_records 中 fin_subject_balance 6001 / 6401）
    gl_rev = 0.0
    gl_cost = 0.0
    try:
        gl_res = await db.execute(
            text(
                "SELECT "
                "COALESCE(SUM(CASE WHEN doc_code = '6001' THEN amount ELSE 0 END), 0) AS rev_6001, "
                "COALESCE(SUM(CASE WHEN doc_code = '6401' THEN amount ELSE 0 END), 0) AS cost_6401 "
                "FROM sync_ys_records "
                "WHERE unit_key = 'fin_subject_balance' AND is_mock = false "
                "AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND doc_code IN ('6001', '6401')"
            )
        )
        gl_row = gl_res.mappings().one()
        gl_rev = float(gl_row["rev_6001"] or 0.0)
        gl_cost = float(gl_row["cost_6401"] or 0.0)
    except SQLAlchemyError:
        gl_rev = 0.0
        gl_cost = 0.0

    if gl_rev > 0 and matched_realized_rev > 0:
        diff_pct = round(abs(matched_realized_rev - gl_rev) / gl_rev * 100.0, 2)
        gl_status: Literal["ok", "warning", "info"] = "ok" if diff_pct <= 5.0 else "warning"
        gl_summary = (
            f"总账 6001 收入 ¥{gl_rev:,.2f} / 6401 成本 ¥{gl_cost:,.2f}，与业务宽表差异率 {diff_pct}%。"
        )
    else:
        diff_pct = None
        gl_status = "info"
        gl_summary = "总账科目余额表（6001/6401）待月结同步期初/本期发生额后自动核对。"

    return GmQualityChecks(
        timeMatching=GmTimeMatchingCheck(
            status=tm_status,
            revZeroCostCount=rev_zero_cost,
            costZeroRevCount=cost_zero_rev,
            summary=tm_summary,
        ),
        inventoryPosting=GmInventoryPostingCheck(
            status=inv_status,
            unpostedMatOutCount=unposted_cnt,
            sampleDocCodes=sample_codes,
            summary=inv_summary,
        ),
        glReconciliation=GmGlReconciliationCheck(
            status=gl_status,
            glMainRev=_round2(gl_rev),
            glMainCost=_round2(gl_cost),
            glRevDiffPct=diff_pct,
            summary=gl_summary,
        ),
        fxmCoverage=GmFxmCoverageCheck(
            status=fxm_status,
            fxmTotal=fxm_total,
            fxmCovered=fxm_covered,
            missingCostCount=missing_cost,
            fxmCoveragePct=fxm_pct,
            summary=fxm_summary,
        ),
    )


async def get_overview(
    db: AsyncSession,
    *,
    basis: Literal["order", "realized"] = "order",
    date_from: str | None = None,
    date_to: str | None = None,
    sales_type: str | None = None,
    sales_dept: str | None = None,
    order_status: str | None = None,
    cost_basis: str | None = None,
    quality_filter: Literal["all", "rev_zero_cost", "cost_zero_rev", "missing_cost"] = "all",
    search: str | None = None,
    time_granularity: Literal["month", "quarter", "year"] = "month",
    labor_overhead_pct: float = 8.0,
    page: int = 1,
    page_size: int = 50,
) -> GmOverviewData:
    where_sql, params = _build_where_clause(
        basis=basis,
        date_from=date_from,
        date_to=date_to,
        sales_type=sales_type,
        sales_dept=sales_dept,
        order_status=order_status,
        cost_basis=cost_basis,
        quality_filter=quality_filter,
        search=search,
        apply_quality_filter=True,
    )
    base_where_sql, base_params = _build_where_clause(
        basis=basis,
        date_from=date_from,
        date_to=date_to,
        sales_type=sales_type,
        sales_dept=sales_dept,
        order_status=order_status,
        cost_basis=cost_basis,
        quality_filter="all",
        search=search,
        apply_quality_filter=False,
    )

    # 1. KPI 全量汇总（基于当前筛选条件）
    kpi_sql = f"""
        SELECT
            {_AGG_SELECT_COLUMNS},
            COUNT(*) FILTER (WHERE cost_basis <> 'missing') AS costed_cnt,
            COUNT(*) FILTER (WHERE cost_basis = 'missing') AS missing_cnt
        FROM cockpit_order_gross_margins
        WHERE {where_sql}
    """
    kpi_row = (await db.execute(text(kpi_sql), params)).mappings().one()
    kpis = _metrics_from_agg_row(kpi_row, labor_overhead_pct)
    matched_row_count = int(kpi_row["line_count"] or 0)
    costed_row_count = int(kpi_row["costed_cnt"] or 0)
    missing_row_count = int(kpi_row["missing_cnt"] or 0)

    # 2. 刷新状态 + 全表总行数 + 多币种折算分布
    refresh_status = await get_refresh_status(db)
    curr_sql = f"""
        SELECT
            COALESCE(NULLIF(orig_currency, ''), 'CNY') AS currency,
            COUNT(DISTINCT order_no) AS order_count,
            COUNT(*) AS line_count,
            COALESCE(SUM(order_excl_tax_amt), 0) AS cny_amt,
            COALESCE(MIN(exchange_rate), 1) AS min_rate,
            COALESCE(MAX(exchange_rate), 1) AS max_rate,
            COALESCE(AVG(exchange_rate), 1) AS avg_rate
        FROM cockpit_order_gross_margins
        WHERE {where_sql}
        GROUP BY currency
        ORDER BY cny_amt DESC
    """
    curr_rows = (await db.execute(text(curr_sql), params)).mappings().all()
    currency_breakdown = [
        GmCurrencyBreakdownItem(
            currency=str(c["currency"]),
            orderCount=int(c["order_count"] or 0),
            lineCount=int(c["line_count"] or 0),
            cnyExclTaxAmt=_round2(float(c["cny_amt"] or 0.0)),
            minRate=round(float(c["min_rate"] or 1.0), 4),
            maxRate=round(float(c["max_rate"] or 1.0), 4),
            avgRate=round(float(c["avg_rate"] or 1.0), 4),
        )
        for c in curr_rows
    ]
    scope_metadata = GmScopeMetadata(
        totalWideRowCount=refresh_status.total,
        matchedRowCount=matched_row_count,
        costedRowCount=costed_row_count,
        missingCostRowCount=missing_row_count,
        excludedStatuses=["开立"],
        currencyBreakdown=currency_breakdown,
    )

    # 3. 筛选项与四步质量红绿灯
    filter_options = await get_filter_options(db)
    quality_checks = await _build_quality_checks(
        db,
        base_where_sql=base_where_sql,
        base_params=base_params,
        matched_realized_rev=kpis.realizedExclTaxAmt,
    )

    # 4. 四大维度聚合透视矩阵
    base_date_col = (
        "COALESCE(NULLIF(acct_period, ''), SUBSTRING(order_date, 1, 7))"
        if basis == "realized"
        else "order_date"
    )
    if time_granularity == "year":
        time_expr = f"SUBSTRING({base_date_col}, 1, 4)"
    elif time_granularity == "quarter":
        time_expr = (
            f"SUBSTRING({base_date_col}, 1, 4) || '-Q' || "
            f"(((CAST(SUBSTRING({base_date_col}, 6, 2) AS INTEGER) - 1) / 3) + 1)::TEXT"
        )
    else:
        time_expr = f"SUBSTRING({base_date_col}, 1, 7)"

    time_series = await _query_dim_buckets(
        db,
        key_expr=time_expr,
        where_sql=where_sql,
        params=params,
        labor_overhead_pct=labor_overhead_pct,
        order_by_sql="dim_key ASC",
        compute_qoq=True,
    )
    by_sales_type = await _query_dim_buckets(
        db,
        key_expr="COALESCE(NULLIF(sales_type, ''), '未分类')",
        where_sql=where_sql,
        params=params,
        labor_overhead_pct=labor_overhead_pct,
    )
    by_department = await _query_dim_buckets(
        db,
        key_expr="COALESCE(NULLIF(sales_dept, ''), '未分配部门')",
        where_sql=where_sql,
        params=params,
        labor_overhead_pct=labor_overhead_pct,
    )
    by_sales_person = await _query_dim_buckets(
        db,
        key_expr="COALESCE(NULLIF(sales_person, ''), '未指定业务员')",
        where_sql=where_sql,
        params=params,
        labor_overhead_pct=labor_overhead_pct,
        limit=50,
    )
    by_customer = await _query_dim_buckets(
        db,
        key_expr="COALESCE(NULLIF(customer_name, ''), '未知客户')",
        where_sql=where_sql,
        params=params,
        labor_overhead_pct=labor_overhead_pct,
        limit=50,
    )

    # 5. 分页订单行明细
    total_pages = max(1, math.ceil(matched_row_count / page_size)) if matched_row_count > 0 else 1
    safe_page = min(max(1, page), total_pages)
    offset = (safe_page - 1) * page_size

    rows_sql = f"""
        SELECT
            id, order_no, project_code, project_name, sales_type, sales_dept, sales_person,
            customer_name, material_code, material_name, order_date, acct_period, order_status,
            is_closed_period, has_bom, cost_basis, order_qty, delivered_qty, orig_currency,
            exchange_rate, order_excl_tax_amt, realized_excl_tax_amt, est_bom_mat_cost,
            dyn_mrp_mat_cost, moq_idle_risk_cost, act_mat_cost, act_outsource_fee,
            act_project_direct_fee
        FROM cockpit_order_gross_margins
        WHERE {where_sql}
        ORDER BY order_date DESC, order_no DESC, id ASC
        LIMIT :limit OFFSET :offset
    """
    row_params = {**params, "limit": page_size, "offset": offset}
    raw_rows = (await db.execute(text(rows_sql), row_params)).mappings().all()
    rows = [_format_order_row(r, labor_overhead_pct) for r in raw_rows]

    return GmOverviewData(
        basis=basis,
        kpis=kpis,
        qualityChecks=quality_checks,
        refreshStatus=refresh_status,
        scopeMetadata=scope_metadata,
        filterOptions=filter_options,
        timeSeries=time_series,
        bySalesType=by_sales_type,
        byDepartment=by_department,
        bySalesPerson=by_sales_person,
        byCustomer=by_customer,
        page=safe_page,
        pageSize=page_size,
        total=matched_row_count,
        totalPages=total_pages,
        rows=rows,
    )


async def get_selection_summary(
    db: AsyncSession,
    *,
    order_nos: list[str],
    labor_overhead_pct: float = 8.0,
) -> GmSelectionSummaryData:
    unique_orders = list(dict.fromkeys(o.strip() for o in order_nos if o and o.strip()))
    if not unique_orders:
        return GmSelectionSummaryData(
            selectedOrderCount=0,
            orderCount=0,
            lineCount=0,
            orderExclTaxAmt=0.0,
            realizedExclTaxAmt=0.0,
            t0GmPct=None,
            t1BookGmPct=None,
            t1RiskGmPct=None,
            t2ActualGmPct=None,
            t0ProfitAmt=0.0,
            t2ProfitAmt=0.0,
            moqIdleRiskCost=0.0,
        )

    stmt = text(
        f"""
        SELECT {_AGG_SELECT_COLUMNS}
        FROM cockpit_order_gross_margins
        WHERE order_no IN :order_nos
        """
    ).bindparams(bindparam("order_nos", expanding=True))
    agg_row = (await db.execute(stmt, {"order_nos": unique_orders})).mappings().one()
    metrics = _metrics_from_agg_row(agg_row, labor_overhead_pct)
    return GmSelectionSummaryData(
        selectedOrderCount=len(unique_orders),
        **metrics.model_dump(),
    )


async def get_order_drilldown(
    db: AsyncSession,
    *,
    order_no: str,
    labor_overhead_pct: float = 8.0,
) -> GmDrilldownData:
    clean_order_no = order_no.strip()
    lines_res = await db.execute(
        text(
            """
            SELECT
                id, order_no, project_code, material_code, material_name,
                order_qty, delivered_qty, cost_basis,
                order_excl_tax_amt, realized_excl_tax_amt,
                est_bom_mat_cost, dyn_mrp_mat_cost, moq_idle_risk_cost,
                act_mat_cost, act_outsource_fee, act_project_direct_fee
            FROM cockpit_order_gross_margins
            WHERE order_no = :order_no
            ORDER BY id ASC
            """
        ),
        {"order_no": clean_order_no},
    )
    order_lines = lines_res.mappings().all()
    if not order_lines:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到订单 {clean_order_no} 的毛利宽表记录",
        )

    summary_stmt = text(
        f"""
        SELECT {_AGG_SELECT_COLUMNS}
        FROM cockpit_order_gross_margins
        WHERE order_no = :order_no
        """
    )
    summary_row = (await db.execute(summary_stmt, {"order_no": clean_order_no})).mappings().one()
    summary = _metrics_from_agg_row(summary_row, labor_overhead_pct)

    project_codes = sorted(
        {
            str(r["project_code"]).strip()
            for r in order_lines
            if r["project_code"] and str(r["project_code"]).strip() not in ("", "FXM")
        }
    )
    parent_materials = sorted(
        {
            str(r["material_code"]).strip()
            for r in order_lines
            if r["material_code"] and str(r["material_code"]).strip()
        }
    )

    purchase_orders: list[GmPurchaseOrderDoc] = []
    material_outs: list[GmMaterialOutDoc] = []
    subcontracts: list[GmSubcontractDoc] = []

    po_by_mat: dict[str, tuple[float, float, str]] = {}  # mat -> (qty_sum, amt_sum, latest_doc)
    out_by_mat: dict[str, tuple[float, float, str]] = {}  # mat -> (qty_sum, amt_sum, name)

    if project_codes:
        po_stmt = text(
            """
            SELECT doc_code, doc_date, partner_name, material_code, qty, amount
            FROM sync_ys_records
            WHERE unit_key = 'scm_purchase_order' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND project_code IN :projects
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 100
            """
        ).bindparams(bindparam("projects", expanding=True))
        for r in (await db.execute(po_stmt, {"projects": project_codes})).mappings().all():
            qty = float(r["qty"] or 0.0)
            amt = float(r["amount"] or 0.0)
            unit_price = round(amt / qty, 4) if qty > 0 else 0.0
            mat_code = str(r["material_code"] or "")
            doc_code = str(r["doc_code"] or "")
            purchase_orders.append(
                GmPurchaseOrderDoc(
                    docCode=doc_code,
                    docDate=str(r["doc_date"] or "")[:10],
                    vendorName=str(r["partner_name"] or "—"),
                    materialCode=mat_code,
                    qty=round(qty, 4),
                    unitPriceExTax=_round2(unit_price),
                )
            )
            if mat_code and qty > 0:
                prev_q, prev_a, prev_doc = po_by_mat.get(mat_code, (0.0, 0.0, doc_code))
                po_by_mat[mat_code] = (prev_q + qty, prev_a + amt, prev_doc or doc_code)

        out_stmt = text(
            """
            SELECT doc_code, doc_date, material_code, material_name, qty, amount
            FROM sync_ys_records
            WHERE unit_key = 'scm_material_out' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND project_code IN :projects
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 150
            """
        ).bindparams(bindparam("projects", expanding=True))
        for r in (await db.execute(out_stmt, {"projects": project_codes})).mappings().all():
            qty = float(r["qty"] or 0.0)
            amt = float(r["amount"] or 0.0)
            mat_code = str(r["material_code"] or "")
            mat_name = str(r["material_name"] or mat_code)
            material_outs.append(
                GmMaterialOutDoc(
                    docCode=str(r["doc_code"] or ""),
                    docDate=str(r["doc_date"] or "")[:10],
                    materialCode=mat_code,
                    materialName=mat_name,
                    qty=round(qty, 4),
                    amount=_round2(amt),
                )
            )
            if mat_code:
                prev_q, prev_a, prev_n = out_by_mat.get(mat_code, (0.0, 0.0, mat_name))
                out_by_mat[mat_code] = (prev_q + qty, prev_a + amt, prev_n or mat_name)

        sub_stmt = text(
            """
            SELECT doc_code, doc_date, partner_name, material_code, amount
            FROM sync_ys_records
            WHERE unit_key = 'mfg_subcontract_order' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND project_code IN :projects
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 50
            """
        ).bindparams(bindparam("projects", expanding=True))
        for r in (await db.execute(sub_stmt, {"projects": project_codes})).mappings().all():
            subcontracts.append(
                GmSubcontractDoc(
                    docCode=str(r["doc_code"] or ""),
                    docDate=str(r["doc_date"] or "")[:10],
                    vendorName=str(r["partner_name"] or "—"),
                    materialCode=str(r["material_code"] or "—"),
                    amount=_round2(float(r["amount"] or 0.0)),
                )
            )
    elif parent_materials:
        # FXM 非项目订单：穿透同物料近期采购参考单据
        po_stmt = text(
            """
            SELECT doc_code, doc_date, partner_name, material_code, qty, amount
            FROM sync_ys_records
            WHERE unit_key = 'scm_purchase_order' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND material_code IN :mats
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 30
            """
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(po_stmt, {"mats": parent_materials})).mappings().all():
            qty = float(r["qty"] or 0.0)
            amt = float(r["amount"] or 0.0)
            unit_price = round(amt / qty, 4) if qty > 0 else 0.0
            mat_code = str(r["material_code"] or "")
            doc_code = str(r["doc_code"] or "")
            purchase_orders.append(
                GmPurchaseOrderDoc(
                    docCode=doc_code,
                    docDate=str(r["doc_date"] or "")[:10],
                    vendorName=str(r["partner_name"] or "—"),
                    materialCode=mat_code,
                    qty=round(qty, 4),
                    unitPriceExTax=_round2(unit_price),
                )
            )
            if mat_code and qty > 0:
                prev_q, prev_a, prev_doc = po_by_mat.get(mat_code, (0.0, 0.0, doc_code))
                po_by_mat[mat_code] = (prev_q + qty, prev_a + amt, prev_doc or doc_code)

    # BOM 标准用量（按最新单一 doc_id 去重防多版本翻倍）
    bom_keys = sorted(set(project_codes) | set(parent_materials))
    bom_by_mat: dict[str, tuple[float, str]] = {}
    if bom_keys:
        bom_stmt = text(
            """
            WITH latest_bom AS (
                SELECT DISTINCT ON (COALESCE(NULLIF(project_code, ''), doc_code))
                    doc_id
                FROM sync_ys_records
                WHERE unit_key = 'mfg_bom'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                  AND (project_code IN :bkeys OR doc_code IN :bkeys)
                  AND doc_id IS NOT NULL
                ORDER BY COALESCE(NULLIF(project_code, ''), doc_code), pubts DESC NULLS LAST
            )
            SELECT b.material_code, MAX(b.material_name) AS material_name, SUM(COALESCE(b.qty, 0)) AS std_qty
            FROM sync_ys_records b
            JOIN latest_bom lb ON b.doc_id = lb.doc_id
            WHERE b.unit_key = 'mfg_bom' AND b.is_mock = false
              AND COALESCE(b.status, '') <> 'DELETED' AND COALESCE(b.sync_status, 'active') = 'active' AND b.material_code IS NOT NULL
            GROUP BY b.material_code
            LIMIT 200
            """
        ).bindparams(bindparam("bkeys", expanding=True))
        for r in (await db.execute(bom_stmt, {"bkeys": bom_keys})).mappings().all():
            mc = str(r["material_code"])
            bom_by_mat[mc] = (float(r["std_qty"] or 0.0), str(r["material_name"] or mc))

    all_mat_codes = sorted(set(bom_by_mat.keys()) | set(out_by_mat.keys()) | set(parent_materials))
    inv_price_by_mat: dict[str, float] = {}
    if all_mat_codes:
        inv_stmt = text(
            """
            SELECT material_code, SUM(COALESCE(amount, 0)) AS amt, SUM(COALESCE(qty, 0)) AS qty
            FROM sync_ys_records
            WHERE unit_key = 'fin_inventory_cost'
              AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
              AND material_code IN :mats
              AND COALESCE(qty, 0) > 0
            GROUP BY material_code
            """
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(inv_stmt, {"mats": all_mat_codes})).mappings().all():
            q = float(r["qty"] or 0.0)
            if q > 0:
                inv_price_by_mat[str(r["material_code"])] = float(r["amt"] or 0.0) / q

    variances: list[GmMaterialVarianceItem] = []
    if bom_by_mat or out_by_mat:
        union_mats = sorted(set(bom_by_mat.keys()) | set(out_by_mat.keys()))
        for mc in union_mats:
            std_qty, bom_name = bom_by_mat.get(mc, (0.0, ""))
            act_qty, act_amt, out_name = out_by_mat.get(mc, (0.0, 0.0, ""))
            po_qty, po_amt, po_doc = po_by_mat.get(mc, (0.0, 0.0, ""))

            act_unit_price = (
                (act_amt / act_qty)
                if act_qty > 0
                else ((po_amt / po_qty) if po_qty > 0 else inv_price_by_mat.get(mc, 0.0))
            )
            std_unit_price = inv_price_by_mat.get(
                mc, (po_amt / po_qty) if po_qty > 0 else act_unit_price
            )

            price_var = (act_unit_price - std_unit_price) * std_qty
            qty_var = (act_qty - std_qty) * std_unit_price

            if abs(price_var) > abs(qty_var) and abs(price_var) >= 0.01:
                owner = "采购部（采购单价偏差）"
            elif abs(qty_var) >= 0.01:
                owner = "工程/生产部（领料用量偏差）"
            else:
                owner = "正常范围内"

            variances.append(
                GmMaterialVarianceItem(
                    materialCode=mc,
                    materialName=out_name or bom_name or mc,
                    stdQty=round(std_qty, 4),
                    actualQty=round(act_qty, 4),
                    stdUnitPrice=_round2(std_unit_price),
                    actualUnitPrice=_round2(act_unit_price),
                    priceVariance=_round2(price_var),
                    qtyVariance=_round2(qty_var),
                    ownerDept=owner,
                    poDocCode=po_doc or None,
                )
            )
    else:
        # FXM 直接备件销售行归因兜底（按宽表行级预估 vs 实际拆解）
        agg_line: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"name": "", "ord_qty": 0.0, "del_qty": 0.0, "est_cost": 0.0, "act_cost": 0.0}
        )
        for line in order_lines:
            mc = str(line["material_code"])
            d = agg_line[mc]
            d["name"] = str(line["material_name"] or mc)
            d["ord_qty"] += float(line["order_qty"] or 0.0)
            d["del_qty"] += float(line["delivered_qty"] or line["order_qty"] or 0.0)
            d["est_cost"] += float(line["est_bom_mat_cost"] or 0.0)
            d["act_cost"] += float(line["act_mat_cost"] or 0.0)

        for mc, d in agg_line.items():
            std_q = float(d["ord_qty"])
            act_q = float(d["del_qty"])
            std_p = (d["est_cost"] / std_q) if std_q > 0 else 0.0
            act_p = (d["act_cost"] / act_q) if act_q > 0 else std_p
            po_doc = po_by_mat.get(mc, (0.0, 0.0, ""))[2]
            price_var = (act_p - std_p) * std_q
            qty_var = (act_q - std_q) * std_p
            owner = (
                "采购/存货（成本单价偏差）"
                if abs(price_var) >= abs(qty_var) and abs(price_var) >= 0.01
                else ("履约交付（发运数量差）" if abs(qty_var) >= 0.01 else "正常范围内")
            )
            variances.append(
                GmMaterialVarianceItem(
                    materialCode=mc,
                    materialName=d["name"],
                    stdQty=round(std_q, 4),
                    actualQty=round(act_q, 4),
                    stdUnitPrice=_round2(std_p),
                    actualUnitPrice=_round2(act_p),
                    priceVariance=_round2(price_var),
                    qtyVariance=_round2(qty_var),
                    ownerDept=owner,
                    poDocCode=po_doc or None,
                )
            )

    variances.sort(key=lambda v: abs(v.priceVariance) + abs(v.qtyVariance), reverse=True)
    price_var_total = _round2(sum(v.priceVariance for v in variances))
    qty_var_total = _round2(sum(v.qtyVariance for v in variances))

    return GmDrilldownData(
        orderNo=clean_order_no,
        summary=summary,
        attribution=GmAttribution(
            priceVarianceTotal=price_var_total,
            qtyVarianceTotal=qty_var_total,
            materialVariances=variances[:100],
        ),
        documents=GmDrilldownDocuments(
            purchaseOrders=purchase_orders,
            materialOuts=material_outs,
            subcontracts=subcontracts,
        ),
    )


async def export_gross_margin_csv(
    db: AsyncSession,
    *,
    basis: Literal["order", "realized"] = "order",
    date_from: str | None = None,
    date_to: str | None = None,
    sales_type: str | None = None,
    sales_dept: str | None = None,
    order_status: str | None = None,
    cost_basis: str | None = None,
    quality_filter: Literal["all", "rev_zero_cost", "cost_zero_rev", "missing_cost"] = "all",
    search: str | None = None,
    labor_overhead_pct: float = 8.0,
) -> str:
    where_sql, params = _build_where_clause(
        basis=basis,
        date_from=date_from,
        date_to=date_to,
        sales_type=sales_type,
        sales_dept=sales_dept,
        order_status=order_status,
        cost_basis=cost_basis,
        quality_filter=quality_filter,
        search=search,
        apply_quality_filter=True,
    )
    sql = f"""
        SELECT
            id, order_no, project_code, project_name, sales_type, sales_dept, sales_person,
            customer_name, material_code, material_name, order_date, acct_period, order_status,
            is_closed_period, has_bom, cost_basis, order_qty, delivered_qty, orig_currency,
            exchange_rate, order_excl_tax_amt, realized_excl_tax_amt, est_bom_mat_cost,
            dyn_mrp_mat_cost, moq_idle_risk_cost, act_mat_cost, act_outsource_fee,
            act_project_direct_fee
        FROM cockpit_order_gross_margins
        WHERE {where_sql}
        ORDER BY order_date DESC, order_no DESC, id ASC
        LIMIT :max_rows
    """
    raw_rows = (
        await db.execute(text(sql), {**params, "max_rows": EXPORT_MAX_ROWS})
    ).mappings().all()

    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM for Excel compatibility
    writer = csv.writer(buf)
    writer.writerow(
        [
            "订单号",
            "订单日期",
            "会计期间",
            "订单状态",
            "项目编码",
            "项目名称",
            "销售类型",
            "销售部门",
            "业务员",
            "客户名称",
            "物料编码",
            "物料名称",
            "成本基准",
            "原币种",
            "折算汇率",
            "订单数量",
            "已交付数量",
            "订单不含税收入(CNY)",
            "已确认不含税收入(CNY)",
            "T0预估材料成本(CNY)",
            "T1动态采购成本(CNY)",
            "MOQ呆滞风险成本(CNY)",
            "T2实际材料成本(CNY)",
            "实际委外费(CNY)",
            "T0预估毛利率(%)",
            "T1风险毛利率(%)",
            "T2实际毛利率(%)",
            "T2-T0偏差(%)",
        ]
    )
    for raw in raw_rows:
        row = _format_order_row(raw, labor_overhead_pct)
        writer.writerow(
            [
                row.orderNo,
                row.orderDate,
                row.acctPeriod or "",
                row.orderStatus,
                row.projectCode or "",
                row.projectName or "",
                row.salesType,
                row.salesDept or "",
                row.salesPerson or "",
                row.customerName or "",
                row.materialCode,
                row.materialName or "",
                row.costBasis,
                row.origCurrency,
                row.exchangeRate,
                row.orderQty,
                row.deliveredQty,
                row.orderExclTaxAmt,
                row.realizedExclTaxAmt,
                row.estBomMatCost,
                row.dynMrpMatCost,
                row.moqIdleRiskCost,
                row.actMatCost,
                row.actOutsourceFee,
                "" if row.t0GmPct is None else row.t0GmPct,
                "" if row.t1RiskGmPct is None else row.t1RiskGmPct,
                "" if row.t2ActualGmPct is None else row.t2ActualGmPct,
                "" if row.deviationPct is None else row.deviationPct,
            ]
        )
    return buf.getvalue()
