import json
from datetime import UTC, datetime
from typing import Any

from app.schemas.mrp import FormulaTrace, ProjectMarginRow, RecentRunSummary

PROJECT_STATUS_LABELS: dict[str, str] = {
    "quoting": "报价/待排产",
    "in_progress": "在制/履约中",
    "delivered": "已完工/已交付",
    "obsolete": "已作废/停滞",
    "unassigned": "未挂项目",
}

PERSPECTIVE_DEFAULT_STATUS: dict[str, str] = {
    "executive": "all",
    "sales": "quoting",
    "procurement": "in_progress",
    "engineering": "in_progress",
    "finance": "delivered",
}


def utc_now_naive() -> datetime:
    """PG timestamp(3) without time zone 统一写入无时区 UTC datetime。"""
    return datetime.now(UTC).replace(tzinfo=None)


def iso_dt(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def round2(val: Any) -> float:
    return round(float(val or 0.0), 2)


def calc_margin_pct(revenue_ex_tax: float, total_cost: float) -> float | None:
    if revenue_ex_tax <= 0:
        return None
    return round(((revenue_ex_tax - total_cost) / revenue_ex_tax) * 100.0, 2)


def parse_json_safe(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def format_margin_row(
    r: Any,
    *,
    margin_redline_pct: float = 18.0,
    labor_overhead_pct: float = 8.0,
) -> ProjectMarginRow:
    rev_with_tax = round2(r["revenue_with_tax"])
    rev_ex_tax = round2(r["revenue_ex_tax"])
    overhead = round2(rev_ex_tax * (labor_overhead_pct / 100.0))

    s1_mat = round2(r["stage1_mat_cost"])
    s1_est_cost = round2(s1_mat + overhead)
    s1_margin = calc_margin_pct(rev_ex_tax, s1_est_cost)

    s2_mat = round2(r["stage2_book_mat_cost"])
    s2_obs = round2(r["stage2_obs_cost"])
    s2_book_cost = round2(s2_mat + overhead)
    s2_risk_cost = round2(s2_mat + s2_obs + overhead)
    s2_book_margin = calc_margin_pct(rev_ex_tax, s2_book_cost)
    s2_risk_margin = calc_margin_pct(rev_ex_tax, s2_risk_cost)

    s3_mat = round2(r["stage3_actual_mat_cost"])
    s3_sub = round2(r["stage3_subcontract_cost"])
    has_actual_cost = (s3_mat + s3_sub) > 0 or bool(r["has_material_out"])
    s3_total_cost = round2(s3_mat + s3_sub + overhead) if has_actual_cost else 0.0
    s3_margin = calc_margin_pct(rev_ex_tax, s3_total_cost) if has_actual_cost else None

    variance_vs_s1: float | None = None
    if s3_margin is not None and s1_margin is not None:
        variance_vs_s1 = round(s3_margin - s1_margin, 2)

    effective_margins = [m for m in (s1_margin, s2_risk_margin, s3_margin) if m is not None]
    below_redline = any(m < margin_redline_pct for m in effective_margins)

    warnings: list[str] = []
    if below_redline:
        warnings.append(f"低于红线({margin_redline_pct}%)")
    if not bool(r["has_bom"]):
        warnings.append("无BOM")
    if s2_obs > 0:
        warnings.append("含MOQ呆滞风险")
    if variance_vs_s1 is not None and variance_vs_s1 <= -5.0:
        warnings.append("实绩较预估下滑≥5%")
    if str(r["project_status"]) == "unassigned":
        warnings.append("未挂项目号")

    so_codes_raw = parse_json_safe(r["sales_order_codes_json"], [])
    so_codes = [str(x) for x in so_codes_raw] if isinstance(so_codes_raw, list) else []
    proj_status = str(r["project_status"])

    trace = FormulaTrace(
        revenueWithTax=rev_with_tax,
        revenueExTax=rev_ex_tax,
        stage1MaterialCost=s1_mat,
        overheadCost=overhead,
        stage2MaterialCost=s2_mat,
        stage2ObsolescenceCost=s2_obs,
        stage3ActualMaterialCost=s3_mat,
        stage3SubcontractCost=s3_sub,
        stage1Equation=f"({rev_ex_tax:.2f} - ({s1_mat:.2f} + {overhead:.2f})) / {rev_ex_tax:.2f}",
        stage2BookEquation=(
            f"({rev_ex_tax:.2f} - ({s2_mat:.2f} + {overhead:.2f})) / {rev_ex_tax:.2f}"
        ),
        stage2RiskEquation=(
            f"({rev_ex_tax:.2f} - ({s2_mat:.2f} + {s2_obs:.2f} + {overhead:.2f})) / {rev_ex_tax:.2f}"
        ),
        stage3Equation=(
            f"({rev_ex_tax:.2f} - ({s3_mat:.2f} + {s3_sub:.2f} + {overhead:.2f})) / {rev_ex_tax:.2f}"
        ),
    )

    return ProjectMarginRow(
        targetKey=str(r["target_key"]),
        projectCode=r["project_code"],
        projectName=r["project_name"],
        inMasterProject=bool(r["in_master_project"]),
        hasSalesOrder=bool(r["has_sales_order"]),
        hasBom=bool(r["has_bom"]),
        hasMaterialOut=bool(r["has_material_out"]),
        isObsolete=bool(r["is_obsolete"]),
        isArchived=bool(r["is_archived"]),
        archiveNote=r["archive_note"],
        bomLineCount=int(r["bom_line_count"] or 0),
        salesOrderCodes=so_codes,
        customerName=str(r["customer_name"] or "—"),
        projectStatus=proj_status,
        projectStatusLabel=PROJECT_STATUS_LABELS.get(proj_status, proj_status),
        earliestOrderDate=r["earliest_order_date"],
        latestOrderDate=r["latest_order_date"],
        deliveryProgressPct=round2(r["delivery_progress_pct"]),
        orderLineCount=int(r["order_line_count"] or 0),
        revenueWithTax=rev_with_tax,
        revenueExTax=rev_ex_tax,
        stage1EstCost=s1_est_cost,
        stage1MarginPct=s1_margin,
        stage1Source=str(r["stage1_source"]),
        stage2BookCost=s2_book_cost,
        stage2BookMarginPct=s2_book_margin,
        stage2ObsolescenceCost=s2_obs,
        stage2RiskCost=s2_risk_cost,
        stage2RiskMarginPct=s2_risk_margin,
        stage3ActualMaterialCost=s3_mat,
        stage3SubcontractCost=s3_sub,
        stage3TotalCost=s3_total_cost,
        stage3ActualMarginPct=s3_margin,
        varianceVsStage1Pct=variance_vs_s1,
        belowRedline=below_redline,
        warningTags=warnings,
        formulaTrace=trace,
    )


def map_run_summary(r: Any) -> RecentRunSummary:
    return RecentRunSummary(
        id=str(r["id"]),
        runCode=str(r["run_code"]),
        title=str(r["title"]),
        demandScope=str(r["demand_scope"]),
        targetCode=r["target_code"],
        shortageItemsCount=int(r["shortage_items_count"] or 0),
        totalPurchaseAmount=round2(r["total_purchase_amount"]),
        totalObsolescenceCost=round2(r["total_obsolescence_cost"]),
        stage1MarginPct=round2(r["stage1_margin_pct"]) if r["stage1_margin_pct"] is not None else None,
        stage2BookMarginPct=(
            round2(r["stage2_book_margin_pct"]) if r["stage2_book_margin_pct"] is not None else None
        ),
        stage2RiskMarginPct=(
            round2(r["stage2_risk_margin_pct"]) if r["stage2_risk_margin_pct"] is not None else None
        ),
        stage3ActualMarginPct=(
            round2(r["stage3_actual_margin_pct"])
            if r["stage3_actual_margin_pct"] is not None
            else None
        ),
        createdAt=iso_dt(r["created_at"]) or "",
    )
