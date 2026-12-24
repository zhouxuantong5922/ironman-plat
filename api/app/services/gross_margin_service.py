import asyncio
import csv
import io
import json
import math
import time
from collections import defaultdict
from datetime import UTC, datetime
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
    GmRefreshResult,
    GmRefreshStatus,
    GmScopeMetadata,
    GmSelectionSummaryData,
    GmSubcontractDoc,
    GmSummaryMetrics,
    GmTimeMatchingCheck,
)

EXPORT_MAX_ROWS = 50000
_GM_REFRESH_LOCK = asyncio.Lock()
_FX_FALLBACK: dict[str, float] = {
    "CNY": 1.0,
    "RMB": 1.0,
    "USD": 7.2,
    "EUR": 7.8,
    "GBP": 9.1,
    "AUD": 4.7,
    "HKD": 0.92,
    "JPY": 0.048,
    "SGD": 5.4,
}
_STATUS_LABEL: dict[str, str] = {
    "CONFIRMORDER": "已审核",
    "DELIVERY_PART": "部分发货",
    "DELIVERED": "已发货",
    "ENDORDER": "已关闭",
    "CLOSED": "已关闭",
    "FINISH": "已完成",
}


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
    t2_matched_rev = float(row["t2_matched_rev"] or 0.0)
    t2_matched_direct_cost = float(row["t2_matched_direct_cost"] or 0.0)

    costed_labor = costed_order_rev * labor_rate
    t0_profit = costed_order_rev - (costed_est_mat + costed_labor)
    t1_book_profit = costed_order_rev - (costed_dyn_mat + costed_labor)
    t1_risk_profit = t1_book_profit - costed_moq_risk

    # 配比原则：T2 仅对「已确认收入且已归集成本」的配比部分计算实际毛利，未发货在制品(WIP)成本单独隔离不冲减当期毛利
    t2_labor = t2_matched_rev * labor_rate
    t2_profit = t2_matched_rev - (t2_matched_direct_cost + t2_labor)

    return GmSummaryMetrics(
        orderCount=order_count,
        lineCount=line_count,
        orderExclTaxAmt=_round2(order_rev),
        realizedExclTaxAmt=_round2(realized_rev),
        t0GmPct=_pct(t0_profit, costed_order_rev),
        t1BookGmPct=_pct(t1_book_profit, costed_order_rev),
        t1RiskGmPct=_pct(t1_risk_profit, costed_order_rev),
        t2ActualGmPct=_pct(t2_profit, t2_matched_rev),
        t0ProfitAmt=_round2(t0_profit) if costed_order_rev > 0 else 0.0,
        t2ProfitAmt=_round2(t2_profit) if t2_matched_rev > 0 else 0.0,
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
    COALESCE(
        SUM(
            CASE
                WHEN realized_excl_tax_amt > 0
                     AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) > 0
                THEN realized_excl_tax_amt
                ELSE 0
            END
        ),
        0
    ) AS t2_matched_rev,
    COALESCE(
        SUM(
            CASE
                WHEN realized_excl_tax_amt > 0
                     AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) > 0
                THEN (act_mat_cost + act_outsource_fee + act_project_direct_fee)
                     * LEAST(
                         1.0,
                         GREATEST(
                             0.0,
                             CASE
                                 WHEN order_excl_tax_amt > 0
                                 THEN realized_excl_tax_amt / order_excl_tax_amt
                                 ELSE 1.0
                             END
                         )
                     )
                ELSE 0
            END
        ),
        0
    ) AS t2_matched_direct_cost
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
    raw_act_direct = act_mat + act_out + act_prj
    if realized_rev > 0 and raw_act_direct > 0:
        match_ratio = (
            min(1.0, max(0.0, realized_rev / order_rev)) if order_rev > 0 else 1.0
        )
        matched_cost = raw_act_direct * match_ratio
        t2_labor = realized_rev * labor_rate
        t2_pct = _pct(realized_rev - (matched_cost + t2_labor), realized_rev)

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

    # ③ 总账主营收入/成本勾稽（优先 fin_subject_balance，若无发生额则自动穿透 fin_gl_voucher 同会计期间 6001/6401 分录）
    gl_rev = 0.0
    gl_cost = 0.0
    gl_source_label = "科目余额表"
    compare_rev = matched_realized_rev
    try:
        gl_res = await db.execute(
            text(
                "SELECT "
                "COALESCE(SUM(CASE WHEN doc_code = '6001' THEN amount ELSE 0 END), 0) AS rev_6001, "
                "COALESCE(SUM(CASE WHEN doc_code = '6401' THEN amount ELSE 0 END), 0) AS cost_6401 "
                "FROM sync_ys_records "
                "WHERE unit_key = 'fin_subject_balance' AND is_mock = false "
                "AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' "
                "AND doc_code IN ('6001', '6401')"
            )
        )
        gl_row = gl_res.mappings().one()
        gl_rev = float(gl_row["rev_6001"] or 0.0)
        gl_cost = float(gl_row["cost_6401"] or 0.0)
        if gl_rev <= 0 and gl_cost <= 0:
            gl_p_from = str(
                base_params.get("period_from") or str(base_params.get("date_from") or "")[:7]
            ).strip()
            gl_p_to = str(
                base_params.get("period_to") or str(base_params.get("date_to") or "")[:7]
            ).strip()
            v_clauses = [
                "unit_key = 'fin_gl_voucher'",
                "is_mock = false",
                "COALESCE(status, '') <> 'DELETED'",
                "COALESCE(sync_status, 'active') = 'active'",
                "LENGTH(COALESCE(doc_date, '')) >= 7",
            ]
            v_params: dict[str, Any] = {}
            if len(gl_p_from) == 7:
                v_clauses.append("SUBSTRING(doc_date, 1, 7) >= :gl_p_from")
                v_params["gl_p_from"] = gl_p_from
            if len(gl_p_to) == 7:
                v_clauses.append("SUBSTRING(doc_date, 1, 7) <= :gl_p_to")
                v_params["gl_p_to"] = gl_p_to
            v_res = await db.execute(
                text(
                    f"""
                    WITH v_lines AS (
                        SELECT
                            SUBSTRING(doc_date, 1, 7) AS ym,
                            COALESCE(raw_payload::jsonb->'line'->'accsubject'->>'code', '') AS subj_code,
                            COALESCE(raw_payload::jsonb->'line'->>'description', '') AS summary,
                            COALESCE(NULLIF(raw_payload::jsonb->'line'->>'debit_org', '')::double precision, 0) AS debit_amt,
                            COALESCE(NULLIF(raw_payload::jsonb->'line'->>'credit_org', '')::double precision, 0) AS credit_amt
                        FROM sync_ys_records
                        WHERE {' AND '.join(v_clauses)}
                    )
                    SELECT
                        ARRAY_AGG(DISTINCT ym) FILTER (WHERE subj_code LIKE '6001%') AS active_yms,
                        COALESCE(
                            SUM(
                                CASE
                                    WHEN subj_code LIKE '6001%'
                                         AND summary NOT LIKE '%损益%'
                                         AND summary NOT LIKE '%本年利润%'
                                    THEN (CASE WHEN credit_amt <> 0 THEN credit_amt ELSE -debit_amt END)
                                    ELSE 0
                                END
                            ),
                            0
                        ) AS rev_6001,
                        COALESCE(
                            SUM(
                                CASE
                                    WHEN subj_code LIKE '6401%'
                                         AND summary NOT LIKE '%损益%'
                                         AND summary NOT LIKE '%本年利润%'
                                    THEN (CASE WHEN debit_amt <> 0 THEN debit_amt ELSE -credit_amt END)
                                    ELSE 0
                                END
                            ),
                            0
                        ) AS cost_6401
                    FROM v_lines
                    """
                ),
                v_params,
            )
            v_row = v_res.mappings().one()
            gl_rev = max(0.0, float(v_row["rev_6001"] or 0.0))
            gl_cost = max(0.0, float(v_row["cost_6401"] or 0.0))
            active_yms = sorted([str(x) for x in (v_row["active_yms"] or []) if x])
            if active_yms:
                ym_desc = (
                    active_yms[0]
                    if len(active_yms) == 1
                    else f"{active_yms[0]}..{active_yms[-1]}共{len(active_yms)}期"
                )
                gl_source_label = f"总账凭证({ym_desc})"
                same_period_res = await db.execute(
                    text(
                        f"""
                        SELECT COALESCE(SUM(realized_excl_tax_amt), 0) AS period_rev
                        FROM cockpit_order_gross_margins
                        WHERE ({base_where_sql})
                          AND COALESCE(acct_period, SUBSTRING(order_date, 1, 7)) = ANY(:active_yms)
                        """
                    ),
                    {**base_params, "active_yms": active_yms},
                )
                compare_rev = float(same_period_res.scalar() or 0.0)
            else:
                gl_source_label = "总账凭证分录"
    except SQLAlchemyError:
        gl_rev = 0.0
        gl_cost = 0.0

    if gl_rev > 0 and compare_rev > 0:
        diff_pct = round(abs(compare_rev - gl_rev) / gl_rev * 100.0, 2)
        gl_gm_pct = round(((gl_rev - gl_cost) / gl_rev) * 100.0, 2) if gl_rev > 0 else 0.0
        gl_status: Literal["ok", "warning", "info"] = "ok" if diff_pct <= 8.0 else "warning"
        gl_summary = (
            f"{gl_source_label} 6001 收入 ¥{gl_rev:,.2f} / 6401 成本 ¥{gl_cost:,.2f}"
            f"（总账毛利率 {gl_gm_pct}%），同期间宽表确认收入 ¥{compare_rev:,.2f}（差异率 {diff_pct}%）。"
        )
    else:
        diff_pct = None
        gl_status = "info"
        gl_summary = "当前筛选区间内暂无已记账总账 6001/6401 凭证或已确认收入可供核对。"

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
            SELECT doc_code, doc_date, partner_name, material_code, qty, amount, raw_payload
            FROM sync_ys_records
            WHERE unit_key = 'scm_purchase_order' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND project_code IN :projects
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 100
            """
        ).bindparams(bindparam("projects", expanding=True))
        for r in (await db.execute(po_stmt, {"projects": project_codes})).mappings().all():
            qty = float(r["qty"] or 0.0)
            amt_ex = _extract_po_extax_cny(r["raw_payload"], float(r["amount"] or 0.0))
            unit_price = round(amt_ex / qty, 4) if qty > 0 else 0.0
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
                po_by_mat[mat_code] = (prev_q + qty, prev_a + amt_ex, prev_doc or doc_code)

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
            SELECT doc_code, doc_date, partner_name, material_code, qty, amount, raw_payload
            FROM sync_ys_records
            WHERE unit_key = 'scm_purchase_order' AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active' AND material_code IN :mats
            ORDER BY doc_date DESC NULLS LAST, id DESC
            LIMIT 30
            """
        ).bindparams(bindparam("mats", expanding=True))
        for r in (await db.execute(po_stmt, {"mats": parent_materials})).mappings().all():
            qty = float(r["qty"] or 0.0)
            amt_ex = _extract_po_extax_cny(r["raw_payload"], float(r["amount"] or 0.0))
            unit_price = round(amt_ex / qty, 4) if qty > 0 else 0.0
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
                po_by_mat[mat_code] = (prev_q + qty, prev_a + amt_ex, prev_doc or doc_code)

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


def _safe_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _num_val(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, (bool, dict, list)):
        return default
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _str_val(val: Any) -> str:
    if val is None or isinstance(val, (dict, list)):
        return ""
    return str(val).strip()


def _extract_po_extax_cny(raw_payload: Any, fallback_amt_inc: float) -> float:
    raw = _safe_json_obj(raw_payload)
    tax_rate = _num_val(raw.get("purchaseOrders_taxRate") or raw.get("taxRate"), 13.0)
    nat_ex = _num_val(raw.get("purchaseOrders_natMoney") or raw.get("natMoney"), 0.0)
    if nat_ex > 0:
        return nat_ex
    nat_inc = _num_val(raw.get("purchaseOrders_natSum") or raw.get("natSum"), 0.0)
    if nat_inc > 0:
        return nat_inc / (1.0 + tax_rate / 100.0)
    if fallback_amt_inc > 0:
        return fallback_amt_inc / (1.0 + tax_rate / 100.0)
    return 0.0


async def refresh_gross_margin_wide_table(
    db: AsyncSession,
    *,
    labor_overhead_pct: float = 8.0,
) -> GmRefreshResult:
    """从 sync_ys_records 全量重算 cockpit_order_gross_margins（本位币不含税收入+最新单版本BOM+配比会计期间）。"""
    started = time.monotonic()
    now_utc = datetime.now(UTC).replace(tzinfo=None)
    if _GM_REFRESH_LOCK.locked():
        return GmRefreshResult(
            skipped=True,
            scannedSalesLines=0,
            upsertedRows=0,
            removedRows=0,
            durationMs=0,
            refreshedAt=now_utc.isoformat(),
        )

    async with _GM_REFRESH_LOCK:
        # 跨进程/跨容器（多 Uvicorn Worker + Sync Worker）事务级互斥锁，commit/rollback 自动释放绝不残留死锁
        await db.execute(text("SELECT pg_advisory_xact_lock(91827301)"))
        labor_rate = max(0.0, min(100.0, float(labor_overhead_pct))) / 100.0
        old_cnt = int(
            (await db.execute(text("SELECT COUNT(*) FROM cockpit_order_gross_margins"))).scalar()
            or 0
        )

        # 1. 加载物料策略、库存可用量、存货加权单价、采购最新本币不含税单价
        policy_rows = (
            await db.execute(
                text(
                    "SELECT material_code, default_unit_price, is_dedicated, moq, mpq, obsolescence_rate "
                    "FROM mrp_material_policies"
                )
            )
        ).mappings().all()
        policy_by_mat = {str(r["material_code"]).strip(): dict(r) for r in policy_rows if r["material_code"]}

        stock_rows = (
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
        ).mappings().all()
        avail_by_mat: dict[str, float] = defaultdict(float)
        for st in stock_rows:
            raw = _safe_json_obj(st["raw_payload"])
            mc = _str_val(st["material_code"] or raw.get("product_code"))
            if not mc:
                continue
            aq = _num_val(raw.get("availableqty") or raw.get("currentqty"), float(st["qty"] or 0.0))
            if aq > 0:
                avail_by_mat[mc] += aq

        inv_rows = (
            await db.execute(
                text(
                    """
                    SELECT material_code, doc_date, qty, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'fin_inventory_cost' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        stock_price_by_mat: dict[str, tuple[float, str]] = {}
        for ic in inv_rows:
            raw = _safe_json_obj(ic["raw_payload"])
            mc = _str_val(ic["material_code"] or raw.get("productCode"))
            if not mc:
                continue
            q = _num_val(raw.get("num"), float(ic["qty"] or 0.0))
            m = _num_val(raw.get("money"), float(ic["amount"] or 0.0))
            p = _num_val(raw.get("price"), (m / q) if (q > 0 and m > 0) else 0.0)
            if p <= 0:
                continue
            d = _str_val(ic["doc_date"])[:10]
            prev = stock_price_by_mat.get(mc)
            if prev is None or d >= prev[1]:
                stock_price_by_mat[mc] = (p, d)

        po_rows = (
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
        ).mappings().all()
        po_price_by_mat: dict[str, tuple[float, str]] = {}
        for po in po_rows:
            mc = _str_val(po["material_code"])
            if not mc:
                continue
            raw = _safe_json_obj(po["raw_payload"])
            tax_rate = _num_val(raw.get("purchaseOrders_taxRate") or raw.get("taxRate"), 13.0)
            curr = _str_val(
                raw.get("currency_code") or raw.get("natCurrency_code") or "CNY"
            ).upper()
            p = _num_val(
                raw.get("purchaseOrders_natUnitPrice") or raw.get("natUnitPrice"), 0.0
            )
            if p <= 0:
                nat_tp = _num_val(
                    raw.get("purchaseOrders_natTaxUnitPrice") or raw.get("natTaxUnitPrice"), 0.0
                )
                if nat_tp > 0:
                    p = nat_tp / (1.0 + tax_rate / 100.0)
            if p <= 0:
                qty_po = _num_val(
                    raw.get("purchaseOrders_qty") or raw.get("qty"), float(po["qty"] or 0.0)
                )
                amt_ex = _extract_po_extax_cny(raw, float(po["amount"] or 0.0))
                if qty_po > 0 and amt_ex > 0:
                    p = amt_ex / qty_po
            if p <= 0:
                ori_p = _num_val(raw.get("oriUnitPrice"), 0.0)
                if ori_p <= 0:
                    ori_tp = _num_val(raw.get("oriTaxUnitPrice"), 0.0)
                    if ori_tp > 0:
                        ori_p = ori_tp / (1.0 + tax_rate / 100.0)
                if ori_p > 0:
                    ex_r = _num_val(raw.get("exchRate"), 0.0)
                    rate = (
                        1.0
                        if curr in ("CNY", "RMB")
                        else (ex_r if ex_r > 1.05 else _FX_FALLBACK.get(curr, 1.0))
                    )
                    p = ori_p * rate
            if p <= 0:
                continue
            d = _str_val(po["doc_date"])[:10]
            prev = po_price_by_mat.get(mc)
            if prev is None or d >= prev[1]:
                po_price_by_mat[mc] = (p, d)

        def _get_unit_price(mat_code: str) -> tuple[float, float]:
            sp = stock_price_by_mat.get(mat_code, (0.0, ""))[0]
            pp = po_price_by_mat.get(mat_code, (0.0, ""))[0]
            pol = policy_by_mat.get(mat_code)
            def_p = float(pol["default_unit_price"] or 0.0) if pol else 0.0
            std_p = sp if sp > 0 else (pp if pp > 0 else def_p)
            buy_p = pp if pp > 0 else (sp if sp > 0 else def_p)
            return std_p, buy_p

        # 2. 构建最新单一版本 BOM 树（按母件与按项目 WBS 双索引，杜绝多版本叠加翻倍）
        bom_rows = (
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
        ).mappings().all()
        parent_vers: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]] = {}
        wbs_vers: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]] = {}

        def _add_bom_edge(
            outer: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]],
            key: str,
            bom_id: str,
            sort_key: str,
            edge: tuple[str, float, float, float],
        ) -> None:
            by_ver = outer.setdefault(key, {})
            if bom_id not in by_ver:
                by_ver[bom_id] = (sort_key, [edge])
            else:
                prev_sk, edges_list = by_ver[bom_id]
                edges_list.append(edge)
                if sort_key > prev_sk:
                    by_ver[bom_id] = (sort_key, edges_list)

        for b in bom_rows:
            raw = _safe_json_obj(b["raw_payload"])
            parent_code = _str_val(raw.get("productCode") or b["doc_code"])
            wbs_code = _str_val(raw.get("wbsCode") or b["project_code"])
            comp_code = _str_val(raw.get("bomComponent_productCode") or b["material_code"])
            if not comp_code:
                continue
            bom_id = _str_val(
                raw.get("bomId") or raw.get("BomComponent_bomId") or raw.get("versionCode") or "default"
            )
            sort_key = (
                f"{_str_val(raw.get('pubts') or raw.get('modifyTime') or raw.get('effectiveDate'))}"
                f"|{_str_val(raw.get('versionCode'))}|{bom_id}"
            )
            num_q = _num_val(
                raw.get("BomComponent_numeratorQuantity")
                or raw.get("numeratorQuantity")
                or raw.get("BomComponent_quantity"),
                float(b["qty"] or 0.0),
            )
            den_q = _num_val(
                raw.get("BomComponent_denominatorQuantity") or raw.get("denominatorQuantity"),
                1.0,
            ) or 1.0
            unit_q = (num_q / den_q) if den_q > 0 else num_q
            scrap_raw = _num_val(raw.get("BomComponent_scrap") or raw.get("scrap"), 0.0)
            scrap_r = (scrap_raw / 100.0) if scrap_raw > 1.0 else max(0.0, scrap_raw)
            fixed_loss = max(0.0, _num_val(raw.get("bomComponent_mustLossQuantity"), 0.0))
            edge_item = (comp_code, unit_q, scrap_r, fixed_loss)
            if parent_code:
                _add_bom_edge(parent_vers, parent_code, bom_id, sort_key, edge_item)
            if wbs_code:
                _add_bom_edge(wbs_vers, wbs_code, bom_id, sort_key, edge_item)

        def _pick_latest(
            outer: dict[str, dict[str, tuple[str, list[tuple[str, float, float, float]]]]]
        ) -> dict[str, list[tuple[str, float, float, float]]]:
            picked: dict[str, list[tuple[str, float, float, float]]] = {}
            for k, by_ver in outer.items():
                best_sk = ""
                best_edges: list[tuple[str, float, float, float]] | None = None
                for sk, ed in by_ver.values():
                    if best_edges is None or sk > best_sk:
                        best_sk = sk
                        best_edges = ed
                if best_edges:
                    picked[k] = best_edges
            return picked

        bom_by_parent = _pick_latest(parent_vers)
        bom_by_wbs = _pick_latest(wbs_vers)

        # 3. 归集项目级实际领料、委外加工费，以及销售发票/出库单真实收入确认会计期间
        act_mat_by_prj: dict[str, float] = defaultdict(float)
        latest_mat_ym_by_prj: dict[str, str] = {}
        mat_out_rows = (
            await db.execute(
                text(
                    """
                    SELECT project_code, doc_date, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_material_out' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND project_code IS NOT NULL AND project_code <> ''
                    """
                )
            )
        ).mappings().all()
        for m in mat_out_rows:
            pc = _str_val(m["project_code"])
            if not pc:
                continue
            raw = _safe_json_obj(m["raw_payload"])
            amt = _num_val(raw.get("natMoney"), float(m["amount"] or 0.0))
            act_mat_by_prj[pc] += amt
            ym = _str_val(m["doc_date"])[:7]
            if len(ym) == 7 and ym > latest_mat_ym_by_prj.get(pc, ""):
                latest_mat_ym_by_prj[pc] = ym

        act_sub_by_prj: dict[str, float] = defaultdict(float)
        sub_rows = (
            await db.execute(
                text(
                    """
                    SELECT project_code, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'mfg_subcontract_order' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND project_code IS NOT NULL AND project_code <> ''
                    """
                )
            )
        ).mappings().all()
        for s in sub_rows:
            pc = _str_val(s["project_code"])
            if not pc:
                continue
            raw = _safe_json_obj(s["raw_payload"])
            tax_r = _num_val(raw.get("orderSubcontractProduct_taxRate") or raw.get("taxRate"), 13.0)
            amt_ex = _num_val(
                raw.get("orderSubcontractProduct_natMoney") or raw.get("netMoneyFC"), 0.0
            )
            if amt_ex <= 0 and float(s["amount"] or 0.0) > 0:
                amt_ex = float(s["amount"]) / (1.0 + tax_r / 100.0)
            act_sub_by_prj[pc] += amt_ex

        # 销售发票与销售出库单：定位真实收入确认会计期间 (YYYY-MM)，杜绝跨年老单被错打当前月份
        inv_period_by_order: dict[str, str] = {}
        inv_rows_for_period = (
            await db.execute(
                text(
                    """
                    SELECT doc_date, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key IN ('sales_invoice', 'sales_out') AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        for ir in inv_rows_for_period:
            ym = _str_val(ir["doc_date"])[:7]
            if len(ym) != 7:
                continue
            raw = _safe_json_obj(ir["raw_payload"])
            det = _safe_json_obj(raw.get("saleInvoiceDetails"))
            ord_no = _str_val(
                raw.get("orderNo")
                or det.get("orderNo")
                or raw.get("saleInvoiceDetails_orderNo")
                or raw.get("firstupcode")
                or raw.get("upcode")
            )
            if ord_no and ym > inv_period_by_order.get(ord_no, ""):
                inv_period_by_order[ord_no] = ym

        # 4. 读取有效销售订单（剔除开立/草稿），计算人民币不含税收入与三阶段毛利
        sales_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, doc_code, doc_date, status, org_name, partner_name, project_code,
                           owner_name, material_code, material_name, qty, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'sales_order' AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()

        parsed_orders: list[dict[str, Any]] = []
        rev_sum_by_prj: dict[str, float] = defaultdict(float)

        for so in sales_rows:
            raw = _safe_json_obj(so["raw_payload"])
            st_raw = _str_val(
                raw.get("nextStatusName")
                or raw.get("nextStatus")
                or raw.get("statusCode")
                or so["status"]
            )
            if st_raw in ("开立", "DRAFT", "OPPOSE", "SUBMIT"):
                continue
            order_no = _str_val(raw.get("code") or so["doc_code"])
            if not order_no:
                continue
            odp = _safe_json_obj(raw.get("orderDetailPrices"))
            op = _safe_json_obj(raw.get("orderPrices"))
            odc = _safe_json_obj(raw.get("orderDefineCharacter"))
            tax_rate = _num_val(raw.get("taxRate"), 13.0)
            exch_rate = (
                _num_val(raw.get("orderDefineCharacter__TR65"), 0.0)
                or _num_val(odc.get("TR65"), 0.0)
                or _num_val(op.get("exchRate"), 1.0)
                or 1.0
            )
            # 严格按明细行本币不含税金额提取，严禁回退整单表头 payMoneyDomestic 导致多行订单收入膨胀
            ex_tax_cny = _num_val(odp.get("natMoney") or raw.get("natMoney"), 0.0)
            if ex_tax_cny <= 0:
                nat_sum = _num_val(odp.get("natSum") or raw.get("natSum"), 0.0)
                if nat_sum > 0:
                    ex_tax_cny = nat_sum / (1.0 + tax_rate / 100.0)
                else:
                    ori_money = _num_val(odp.get("oriMoney") or raw.get("oriMoney"), 0.0)
                    if ori_money > 0:
                        ex_tax_cny = ori_money * exch_rate
                    else:
                        ori_sum = _num_val(raw.get("oriSum"), float(so["amount"] or 0.0))
                        ex_tax_cny = (
                            (ori_sum * exch_rate) / (1.0 + tax_rate / 100.0)
                            if ori_sum > 0
                            else 0.0
                        )

            prj_code = (
                _str_val(
                    so["project_code"]
                    or raw.get("projectId_code")
                    or raw.get("orderDefineCharacter__TR20")
                    or odc.get("TR20")
                    or raw.get("wbsCode")
                )
                or None
            )
            order_ex_round = _round2(ex_tax_cny)
            if prj_code and prj_code != "FXM":
                rev_sum_by_prj[prj_code] += order_ex_round
            parsed_orders.append(
                {
                    "so": so,
                    "raw": raw,
                    "odc": odc,
                    "op": op,
                    "order_no": order_no,
                    "order_line_id": str(so["id"]),
                    "project_code": prj_code,
                    "order_excl_tax_amt": order_ex_round,
                    "exch_rate": round(exch_rate, 4),
                    "st_raw": st_raw,
                }
            )

        gm_records: list[dict[str, Any]] = []
        for item in parsed_orders:
            so = item["so"]
            raw = item["raw"]
            odc = item["odc"]
            op = item["op"]
            order_no = item["order_no"]
            order_line_id = item["order_line_id"]
            prj_code = item["project_code"]
            order_rev = float(item["order_excl_tax_amt"])

            sales_type = _str_val(
                raw.get("orderDefineCharacter__TR05_name")
                or odc.get("TR05_name")
                or raw.get("bizFlow_name")
            ) or ("非项目销售" if prj_code == "FXM" else "项目类销售")
            sales_dept = _str_val(raw.get("saleDepartmentId_name") or so["org_name"] if "org_name" in so else raw.get("saleDepartmentId_name")) or None
            sales_person = _str_val(
                raw.get("corpContact_name") or raw.get("corpContactUserName") or so["owner_name"]
            ) or None
            customer_code = _str_val(raw.get("receiverCustId_code") or raw.get("agentId_code")) or None
            customer_name = _str_val(
                raw.get("agentId_name") or raw.get("invoiceAgentId_name") or so["partner_name"]
            ) or None
            project_name = _str_val(
                raw.get("orderDefineCharacter__TR21")
                or odc.get("TR21")
                or raw.get("projectId_name")
                or raw.get("wbsName")
            ) or None
            mat_code = _str_val(raw.get("productCode") or raw.get("skuCode") or so["material_code"]) or "UNKNOWN"
            mat_name = _str_val(raw.get("productName") or raw.get("skuName") or so["material_name"]) or None
            order_date = _str_val(raw.get("vouchdate") or so["doc_date"])[:10] or "2026-01-01"
            order_status = _STATUS_LABEL.get(item["st_raw"], item["st_raw"] or "已审核")
            order_qty = round(_num_val(raw.get("qty"), float(so["qty"] or 0.0)), 4)
            delivered_qty = round(
                max(
                    _num_val(raw.get("totalOutStockQuantity"), 0.0),
                    _num_val(raw.get("sendQty"), 0.0),
                    _num_val(raw.get("totalSignQuantity"), 0.0),
                ),
                4,
            )
            delivery_ratio = (
                min(1.0, max(0.0, delivered_qty / order_qty)) if order_qty > 0 else 0.0
            )
            realized_rev = _round2(order_rev * delivery_ratio)
            orig_curr = _str_val(op.get("originalCode") or raw.get("currency_code")) or "CNY"

            edges = bom_by_parent.get(mat_code)
            if not edges and prj_code and prj_code != "FXM":
                edges = bom_by_wbs.get(prj_code)
            has_bom = bool(edges)
            est_bom_cost = 0.0
            dyn_mrp_cost = 0.0
            moq_risk_cost = 0.0
            cost_basis = "missing"

            if has_bom and edges:
                cost_basis = "bom"
                for comp_code, unit_q, scrap_r, fixed_loss in edges:
                    gross = order_qty * unit_q * (1.0 + scrap_r) + fixed_loss
                    std_p, buy_p = _get_unit_price(comp_code)
                    est_bom_cost += gross * std_p
                    avail = avail_by_mat.get(comp_code, 0.0)
                    lock_q = min(gross, avail)
                    buy_q = max(0.0, gross - lock_q)
                    dyn_mrp_cost += lock_q * std_p + buy_q * buy_p
                    pol = policy_by_mat.get(comp_code)
                    if pol and bool(pol.get("is_dedicated")) and buy_q > 0:
                        moq_v = max(1.0, float(pol.get("moq") or 1.0))
                        mpq_v = max(1.0, float(pol.get("mpq") or 1.0))
                        sug_q = max(moq_v, math.ceil(buy_q / mpq_v) * mpq_v)
                        excess_q = max(0.0, sug_q - buy_q)
                        obs_rate = float(pol.get("obsolescence_rate") or 1.0)
                        moq_risk_cost += excess_q * buy_p * obs_rate
            else:
                std_p, buy_p = _get_unit_price(mat_code)
                if std_p > 0 or buy_p > 0:
                    cost_basis = "fxm_stock_fallback"
                    est_bom_cost = order_qty * std_p
                    dyn_mrp_cost = order_qty * buy_p
                else:
                    ord_cost = _num_val(raw.get("costAmt"), 0.0)
                    if ord_cost > 0:
                        cost_basis = "order_cost_fallback"
                        est_bom_cost = ord_cost
                        dyn_mrp_cost = ord_cost

            act_mat_cost = 0.0
            act_outsource_fee = 0.0
            if prj_code and prj_code != "FXM":
                prj_rev_total = rev_sum_by_prj.get(prj_code, 0.0)
                share = (order_rev / prj_rev_total) if prj_rev_total > 0 else 0.0
                act_mat_cost = _round2(act_mat_by_prj.get(prj_code, 0.0) * share)
                act_outsource_fee = _round2(act_sub_by_prj.get(prj_code, 0.0) * share)
            elif cost_basis == "fxm_stock_fallback" and delivery_ratio > 0:
                act_mat_cost = _round2(est_bom_cost * delivery_ratio)

            has_actual = (act_mat_cost > 0) or (act_outsource_fee > 0)
            act_labor_mfg = (
                _round2(realized_rev * labor_rate) if (has_actual and realized_rev > 0) else 0.0
            )
            # 会计期间仅赋予已发货/已确认收入订单行（优先取真实发票/出库期间），未发货订单保持 NULL
            if realized_rev > 0:
                acct_period = (
                    inv_period_by_order.get(order_no)
                    or (prj_code and latest_mat_ym_by_prj.get(prj_code))
                    or order_date[:7]
                )
            else:
                acct_period = None
            is_closed = (delivery_ratio >= 0.95) and has_actual

            gm_records.append(
                {
                    "id": f"{order_no}::{order_line_id}"[:160],
                    "order_no": order_no[:64],
                    "order_line_id": order_line_id[:96],
                    "project_code": prj_code[:64] if prj_code else None,
                    "project_name": project_name[:200] if project_name else None,
                    "sales_type": sales_type[:64],
                    "sales_dept": sales_dept[:120] if sales_dept else None,
                    "sales_person": sales_person[:64] if sales_person else None,
                    "customer_code": customer_code[:64] if customer_code else None,
                    "customer_name": customer_name[:200] if customer_name else None,
                    "material_code": mat_code[:64],
                    "material_name": mat_name[:255] if mat_name else None,
                    "order_date": order_date[:16],
                    "acct_period": acct_period[:16] if acct_period else None,
                    "order_status": order_status[:32],
                    "is_closed_period": is_closed,
                    "has_bom": has_bom,
                    "cost_basis": cost_basis[:32],
                    "order_qty": order_qty,
                    "delivered_qty": delivered_qty,
                    "orig_currency": orig_curr[:16],
                    "exchange_rate": item["exch_rate"],
                    "order_excl_tax_amt": order_rev,
                    "realized_excl_tax_amt": realized_rev,
                    "est_bom_mat_cost": _round2(est_bom_cost),
                    "dyn_mrp_mat_cost": _round2(dyn_mrp_cost),
                    "moq_idle_risk_cost": _round2(moq_risk_cost),
                    "act_mat_cost": act_mat_cost,
                    "act_labor_mfg_cost": act_labor_mfg,
                    "act_outsource_fee": act_outsource_fee,
                    "act_project_direct_fee": 0.0,
                    "updated_at": now_utc,
                }
            )

        await db.execute(text("TRUNCATE TABLE cockpit_order_gross_margins"))
        insert_stmt = text(
            """
            INSERT INTO cockpit_order_gross_margins (
                id, order_no, order_line_id, project_code, project_name,
                sales_type, sales_dept, sales_person, customer_code, customer_name,
                material_code, material_name, order_date, acct_period, order_status,
                is_closed_period, has_bom, cost_basis, order_qty, delivered_qty,
                orig_currency, exchange_rate, order_excl_tax_amt, realized_excl_tax_amt,
                est_bom_mat_cost, dyn_mrp_mat_cost, moq_idle_risk_cost,
                act_mat_cost, act_labor_mfg_cost, act_outsource_fee,
                act_project_direct_fee, updated_at
            ) VALUES (
                :id, :order_no, :order_line_id, :project_code, :project_name,
                :sales_type, :sales_dept, :sales_person, :customer_code, :customer_name,
                :material_code, :material_name, :order_date, :acct_period, :order_status,
                :is_closed_period, :has_bom, :cost_basis, :order_qty, :delivered_qty,
                :orig_currency, :exchange_rate, :order_excl_tax_amt, :realized_excl_tax_amt,
                :est_bom_mat_cost, :dyn_mrp_mat_cost, :moq_idle_risk_cost,
                :act_mat_cost, :act_labor_mfg_cost, :act_outsource_fee,
                :act_project_direct_fee, :updated_at
            )
            """
        )
        chunk_size = 500
        for i in range(0, len(gm_records), chunk_size):
            await db.execute(insert_stmt, gm_records[i : i + chunk_size])
        await db.commit()

        removed = max(0, old_cnt - len(gm_records))
        return GmRefreshResult(
            skipped=False,
            scannedSalesLines=len(sales_rows),
            upsertedRows=len(gm_records),
            removedRows=removed,
            durationMs=max(1, int((time.monotonic() - started) * 1000)),
            refreshedAt=now_utc.isoformat(),
        )
