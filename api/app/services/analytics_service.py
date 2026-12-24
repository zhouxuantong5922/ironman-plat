import csv
import io
import math
from collections.abc import AsyncGenerator
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.analytics import (
    AnalyticsDimItem,
    AnalyticsDomainKey,
    AnalyticsFilterOptions,
    AnalyticsOverviewData,
    AnalyticsOverviewKpis,
    AnalyticsTrendPoint,
    SortDir,
    SupplierPeerVendorItem,
    SupplierPriceData,
    SupplierPriceDrilldownData,
    SupplierPriceKpis,
    SupplierPriceOrderItem,
    SupplierPriceRow,
    SupplierPriceSortBy,
)

_SOURCE_UNIT_MAP: dict[str, str] = {
    "scm_purchase_order": "scm_purchase_order",
    "mfg_subcontract_order": "mfg_subcontract_order",
    "scm_purchase_in": "scm_pur_in",
    "scm_pur_in": "scm_pur_in",
}

_SUPPLIER_SORT_MAP: dict[SupplierPriceSortBy, str] = {
    "taxIncludedAmount": "tax_included_amt",
    "taxExcludedAmount": "tax_excluded_amt",
    "qty": "total_qty",
    "latestPrice": "latest_price",
    "avgPrice": "avg_price",
    "variancePct": "variance_pct",
    "vendorCode": "vendor_name",
    "materialCode": "material_code",
}


def _round2(val: Any) -> float:
    return round(float(val or 0.0), 2)


def _round4(val: Any) -> float:
    return round(float(val or 0.0), 4)


def _pct(profit: float, rev: float) -> float | None:
    if rev <= 0:
        return None
    return round((profit / rev) * 100.0, 2)


def _build_gm_where(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    sales_dept: str | None = None,
    customer: str | None = None,
) -> tuple[str, dict[str, Any]]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    if date_from:
        clauses.append("order_date >= :date_from")
        params["date_from"] = date_from[:10]
    if date_to:
        clauses.append("order_date <= :date_to")
        params["date_to"] = date_to[:10]
    if sales_dept and sales_dept != "all":
        clauses.append("sales_dept = :sales_dept")
        params["sales_dept"] = sales_dept
    if customer and customer.strip():
        clauses.append("COALESCE(customer_name, '') ILIKE :customer_kw")
        params["customer_kw"] = f"%{customer.strip()}%"
    return " AND ".join(clauses), params


async def get_analytics_overview(
    db: AsyncSession,
    *,
    domain: AnalyticsDomainKey = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    sales_dept: str | None = None,
    customer: str | None = None,
) -> AnalyticsOverviewData:
    gm_where, gm_params = _build_gm_where(
        date_from=date_from,
        date_to=date_to,
        sales_dept=sales_dept,
        customer=customer,
    )
    labor_rate = 0.08

    # 1. 销售与毛利 KPI（在制品成本配比隔离）
    gm_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(DISTINCT order_no) AS order_cnt,
                    COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS order_rev,
                    COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS realized_rev,
                    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN order_excl_tax_amt::double precision ELSE 0 END), 0) AS costed_rev,
                    COALESCE(SUM(CASE WHEN cost_basis <> 'missing' THEN est_bom_mat_cost::double precision ELSE 0 END), 0) AS est_mat,
                    COALESCE(
                        SUM(
                            CASE
                                WHEN realized_excl_tax_amt > 0
                                     AND (act_mat_cost + act_outsource_fee + act_project_direct_fee) > 0
                                THEN realized_excl_tax_amt::double precision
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
                                THEN (act_mat_cost::double precision + act_outsource_fee::double precision + act_project_direct_fee::double precision)
                                     * LEAST(
                                         1.0,
                                         GREATEST(
                                             0.0,
                                             CASE
                                                 WHEN order_excl_tax_amt > 0
                                                 THEN realized_excl_tax_amt::double precision / order_excl_tax_amt::double precision
                                                 ELSE 1.0
                                             END
                                         )
                                     )
                                ELSE 0
                            END
                        ),
                        0
                    ) AS act_cost
                FROM cockpit_order_gross_margins
                WHERE {gm_where}
                """
            ),
            gm_params,
        )
    ).mappings().one()

    order_rev = float(gm_row["order_rev"] or 0.0)
    realized_rev = float(gm_row["realized_rev"] or 0.0)
    costed_rev = float(gm_row["costed_rev"] or 0.0)
    t2_matched_rev = float(gm_row["t2_matched_rev"] or 0.0)
    t0_pct = _pct(costed_rev - (float(gm_row["est_mat"] or 0.0) + costed_rev * labor_rate), costed_rev)
    t2_pct = _pct(
        t2_matched_rev - (float(gm_row["act_cost"] or 0.0) + t2_matched_rev * labor_rate),
        t2_matched_rev,
    )

    # 2. 采购支出 KPI
    po_clauses = [
        "unit_key = 'scm_purchase_order'",
        "is_mock = false",
        "COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'",
    ]
    po_params: dict[str, Any] = {}
    if date_from:
        po_clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) >= :date_from")
        po_params["date_from"] = date_from[:10]
    if date_to:
        po_clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) <= :date_to")
        po_params["date_to"] = date_to[:10]
    po_where = " AND ".join(po_clauses)

    po_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COALESCE(SUM(amount::double precision), 0) AS spend,
                    COUNT(DISTINCT NULLIF(partner_name, '')) AS vendors
                FROM sync_ys_records
                WHERE {po_where}
                """
            ),
            po_params,
        )
    ).mappings().one()

    # 3. 应收与 MRP 风险 KPI
    ar_row = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid,
                    COALESCE(SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0), 0) AS overdue
                FROM cockpit_ar_ledgers
                """
            )
        )
    ).mappings().one()

    mrp_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE is_archived = false) AS prj_cnt,
                    COALESCE(SUM(stage2_obs_cost::double precision) FILTER (WHERE is_archived = false), 0) AS obs
                FROM mrp_project_margins
                """
            )
        )
    ).mappings().one()

    kpis = AnalyticsOverviewKpis(
        order_count=int(gm_row["order_cnt"] or 0),
        order_revenue_ex_tax=_round2(order_rev),
        realized_revenue_ex_tax=_round2(realized_rev),
        avg_t0_margin_pct=t0_pct,
        avg_t2_margin_pct=t2_pct,
        procurement_spend=_round2(po_row["spend"]),
        unique_vendors=int(po_row["vendors"] or 0),
        ar_unpaid_total=_round2(ar_row["unpaid"]),
        ar_overdue_total=_round2(ar_row["overdue"]),
        mrp_project_count=int(mrp_row["prj_cnt"] or 0),
        mrp_obsolescence_risk=_round2(mrp_row["obs"]),
    )

    # 4. 月度趋势（合并收入与采购支出）
    gm_monthly = {
        str(r["period"]): r
        for r in (
            await db.execute(
                text(
                    f"""
                    SELECT
                        SUBSTRING(order_date, 1, 7) AS period,
                        COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS order_rev,
                        COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS realized_rev,
                        COALESCE(SUM(act_mat_cost::double precision + act_outsource_fee::double precision + act_project_direct_fee::double precision), 0) AS act_cost
                    FROM cockpit_order_gross_margins
                    WHERE {gm_where} AND LENGTH(order_date) >= 7
                    GROUP BY period
                    ORDER BY period ASC
                    """
                ),
                gm_params,
            )
        ).mappings().all()
    }
    po_monthly = {
        str(r["period"]): float(r["spend"] or 0.0)
        for r in (
            await db.execute(
                text(
                    f"""
                    SELECT
                        SUBSTRING(doc_date, 1, 7) AS period,
                        COALESCE(SUM(amount::double precision), 0) AS spend
                    FROM sync_ys_records
                    WHERE {po_where} AND doc_date IS NOT NULL AND LENGTH(doc_date) >= 7
                    GROUP BY period
                    """
                ),
                po_params,
            )
        ).mappings().all()
    }
    periods = sorted(set(gm_monthly.keys()) | set(po_monthly.keys()))[-18:]
    monthly_trend: list[AnalyticsTrendPoint] = []
    for p in periods:
        gr = gm_monthly.get(p)
        o_rev = float(gr["order_rev"] or 0.0) if gr else 0.0
        r_rev = float(gr["realized_rev"] or 0.0) if gr else 0.0
        a_cost = float(gr["act_cost"] or 0.0) if gr else 0.0
        monthly_trend.append(
            AnalyticsTrendPoint(
                period=p,
                order_revenue_ex_tax=_round2(o_rev),
                realized_revenue_ex_tax=_round2(r_rev),
                procurement_spend=_round2(po_monthly.get(p, 0.0)),
                t2_margin_pct=_pct(r_rev - (a_cost + r_rev * labor_rate), r_rev),
            )
        )

    # 5. 部门、业务类型、Top 客户、Top 供应商排行
    async def _gm_dim(expr: str, limit: int = 12) -> list[AnalyticsDimItem]:
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT
                        {expr} AS dim_key,
                        COUNT(DISTINCT order_no) AS cnt,
                        COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS amt,
                        COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS r_amt,
                        COALESCE(SUM(act_mat_cost::double precision + act_outsource_fee::double precision + act_project_direct_fee::double precision), 0) AS act_cost
                    FROM cockpit_order_gross_margins
                    WHERE {gm_where}
                    GROUP BY dim_key
                    ORDER BY amt DESC
                    LIMIT :lim
                    """
                ),
                {**gm_params, "lim": limit},
            )
        ).mappings().all()
        items: list[AnalyticsDimItem] = []
        for r in rows:
            r_amt = float(r["r_amt"] or 0.0)
            a_cost = float(r["act_cost"] or 0.0)
            items.append(
                AnalyticsDimItem(
                    key=str(r["dim_key"]),
                    count=int(r["cnt"] or 0),
                    amount=_round2(r["amt"]),
                    secondary_amount=_round2(r_amt),
                    margin_pct=_pct(r_amt - (a_cost + r_amt * labor_rate), r_amt),
                )
            )
        return items

    by_department = await _gm_dim("COALESCE(NULLIF(sales_dept, ''), '未分配部门')", 15)
    by_sales_type = await _gm_dim("COALESCE(NULLIF(sales_type, ''), '未分类')", 10)
    top_customers = await _gm_dim("COALESCE(NULLIF(customer_name, ''), '未知客户')", 10)

    vendor_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    COALESCE(NULLIF(partner_name, ''), '未知供应商') AS v_key,
                    COUNT(DISTINCT doc_code) AS cnt,
                    COALESCE(SUM(amount::double precision), 0) AS amt,
                    COALESCE(SUM(qty::double precision), 0) AS qty
                FROM sync_ys_records
                WHERE {po_where}
                GROUP BY v_key
                ORDER BY amt DESC
                LIMIT 10
                """
            ),
            po_params,
        )
    ).mappings().all()
    top_vendors = [
        AnalyticsDimItem(
            key=str(r["v_key"]),
            count=int(r["cnt"] or 0),
            amount=_round2(r["amt"]),
            secondary_amount=_round2(r["qty"]),
        )
        for r in vendor_rows
    ]

    return AnalyticsOverviewData(
        domain=domain,
        kpis=kpis,
        monthly_trend=monthly_trend,
        by_department=by_department,
        by_sales_type=by_sales_type,
        top_customers=top_customers,
        top_vendors=top_vendors,
    )


async def get_analytics_filter_options(db: AsyncSession) -> AnalyticsFilterOptions:
    depts = (
        await db.execute(
            text(
                "SELECT DISTINCT sales_dept FROM cockpit_order_gross_margins "
                "WHERE sales_dept IS NOT NULL AND sales_dept <> '' ORDER BY sales_dept ASC"
            )
        )
    ).scalars().all()
    types = (
        await db.execute(
            text(
                "SELECT DISTINCT sales_type FROM cockpit_order_gross_margins "
                "WHERE sales_type IS NOT NULL AND sales_type <> '' ORDER BY sales_type ASC"
            )
        )
    ).scalars().all()
    customers = (
        await db.execute(
            text(
                "SELECT customer_name FROM cockpit_order_gross_margins "
                "WHERE customer_name IS NOT NULL AND customer_name <> '' "
                "GROUP BY customer_name ORDER BY SUM(order_excl_tax_amt) DESC LIMIT 50"
            )
        )
    ).scalars().all()
    years = (
        await db.execute(
            text(
                "SELECT DISTINCT SUBSTRING(order_date, 1, 4) AS yr "
                "FROM cockpit_order_gross_margins WHERE LENGTH(order_date) >= 4 ORDER BY yr DESC"
            )
        )
    ).scalars().all()
    return AnalyticsFilterOptions(
        sales_depts=[str(x) for x in depts],
        customers=[str(x) for x in customers],
        sales_types=[str(x) for x in types],
        available_years=[str(x) for x in years if x],
        domains=["all", "procurement", "manufacturing", "sales", "finance"],
    )


async def stream_overview_csv(
    db: AsyncSession,
    *,
    domain: AnalyticsDomainKey = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    sales_dept: str | None = None,
    customer: str | None = None,
) -> AsyncGenerator[bytes, None]:
    ov = await get_analytics_overview(
        db,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
        sales_dept=sales_dept,
        customer=customer,
    )
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow(["维度分类", "维度名称", "单据数", "核心金额(CNY)", "辅助金额/数量", "T2毛利率(%)"])
    for item in ov.by_department:
        w.writerow(["销售部门", item.key, item.count, item.amount, item.secondary_amount, item.margin_pct or ""])
    for item in ov.by_sales_type:
        w.writerow(["销售类型", item.key, item.count, item.amount, item.secondary_amount, item.margin_pct or ""])
    for item in ov.top_customers:
        w.writerow(["Top客户", item.key, item.count, item.amount, item.secondary_amount, item.margin_pct or ""])
    for item in ov.top_vendors:
        w.writerow(["Top供应商", item.key, item.count, item.amount, item.secondary_amount, ""])
    yield buf.getvalue().encode("utf-8")


# ==================== Supplier Price Analysis ====================


def _build_supplier_price_base_where(
    *,
    source_unit: str,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
) -> tuple[str, dict[str, Any]]:
    unit_key = _SOURCE_UNIT_MAP.get(source_unit, "scm_purchase_order")
    clauses = [
        "unit_key = :unit_key",
        "is_mock = false",
        "COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'",
        "material_code IS NOT NULL AND material_code <> ''",
        "COALESCE(qty, 0) > 0",
    ]
    params: dict[str, Any] = {"unit_key": unit_key}
    if date_from:
        clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) >= :date_from")
        params["date_from"] = date_from[:10]
    if date_to:
        clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) <= :date_to")
        params["date_to"] = date_to[:10]
    if search and search.strip():
        clauses.append(
            "(COALESCE(partner_name, '') ILIKE :kw OR material_code ILIKE :kw "
            "OR COALESCE(material_name, '') ILIKE :kw OR doc_code ILIKE :kw)"
        )
        params["kw"] = f"%{search.strip()}%"
    return " AND ".join(clauses), params


async def query_supplier_prices(
    db: AsyncSession,
    *,
    source_unit: str = "scm_purchase_order",
    price_mode: Literal["tax_included", "tax_excluded"] = "tax_included",
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    only_high_variance: bool = False,
    sort_by: SupplierPriceSortBy = "taxIncludedAmount",
    sort_dir: SortDir = "desc",
    page: int = 1,
    page_size: int = 50,
) -> SupplierPriceData:
    where_sql, params = _build_supplier_price_base_where(
        source_unit=source_unit,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )
    tax_div = 1.13 if price_mode == "tax_excluded" else 1.0
    hv_clause = "WHERE variance_pct >= 10.0" if only_high_variance else ""
    sort_col = _SUPPLIER_SORT_MAP[sort_by]
    sort_order = "ASC" if sort_dir == "asc" else "DESC"

    base_cte = f"""
        WITH raw_lines AS (
            SELECT
                COALESCE(NULLIF(partner_name, ''), '未知供应商') AS vendor_name,
                material_code,
                COALESCE(NULLIF(material_name, ''), material_code) AS material_name,
                doc_code,
                SUBSTRING(COALESCE(doc_date, ''), 1, 10) AS doc_date,
                qty::double precision AS qty,
                amount::double precision AS amt_inc,
                (amount::double precision / 1.13) AS amt_ex,
                (amount::double precision / NULLIF(qty::double precision, 0) / :tax_div) AS unit_price
            FROM sync_ys_records
            WHERE {where_sql}
        ),
        grouped AS (
            SELECT
                vendor_name,
                material_code,
                MAX(material_name) AS material_name,
                SUM(qty) AS total_qty,
                SUM(amt_ex) AS tax_excluded_amt,
                SUM(amt_inc) AS tax_included_amt,
                MIN(unit_price) AS min_price,
                MAX(unit_price) AS max_price,
                (SUM(amt_inc) / NULLIF(SUM(qty), 0) / :tax_div) AS avg_price,
                (ARRAY_AGG(unit_price ORDER BY doc_date DESC, doc_code DESC))[1] AS latest_price,
                CASE
                    WHEN MIN(unit_price) > 0
                    THEN ((MAX(unit_price) - MIN(unit_price)) / MIN(unit_price) * 100.0)
                    ELSE 0
                END AS variance_pct,
                COUNT(DISTINCT doc_code) AS order_cnt,
                MAX(doc_date) AS latest_doc_date
            FROM raw_lines
            GROUP BY vendor_name, material_code
        ),
        filtered AS (
            SELECT * FROM grouped {hv_clause}
        )
    """

    kpi_row = (
        await db.execute(
            text(
                f"""
                {base_cte}
                SELECT
                    COUNT(*) AS total_groups,
                    COUNT(DISTINCT vendor_name) AS unique_vendors,
                    COUNT(DISTINCT material_code) AS unique_materials,
                    COALESCE(SUM(total_qty), 0) AS total_qty,
                    COALESCE(SUM(tax_excluded_amt), 0) AS total_ex,
                    COALESCE(SUM(tax_included_amt), 0) AS total_inc,
                    COUNT(*) FILTER (WHERE variance_pct >= 10.0) AS high_var_cnt
                FROM filtered
                """
            ),
            {**params, "tax_div": tax_div},
        )
    ).mappings().one()

    total = int(kpi_row["total_groups"] or 0)
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    safe_page = min(max(1, page), total_pages)
    offset = (safe_page - 1) * page_size

    rows_raw = (
        await db.execute(
            text(
                f"""
                {base_cte}
                SELECT * FROM filtered
                ORDER BY {sort_col} {sort_order}, vendor_name ASC, material_code ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "tax_div": tax_div, "limit": page_size, "offset": offset},
        )
    ).mappings().all()

    rows = [
        SupplierPriceRow(
            vendorCode=str(r["vendor_name"]),
            vendorName=str(r["vendor_name"]),
            materialCode=str(r["material_code"]),
            materialName=str(r["material_name"]),
            currency="CNY",
            qty=_round4(r["total_qty"]),
            taxExcludedAmount=_round2(r["tax_excluded_amt"]),
            taxIncludedAmount=_round2(r["tax_included_amt"]),
            minPrice=_round4(r["min_price"]),
            maxPrice=_round4(r["max_price"]),
            latestPrice=_round4(r["latest_price"]),
            avgPrice=_round4(r["avg_price"]),
            variancePct=_round2(r["variance_pct"]),
            orderCount=int(r["order_cnt"] or 0),
            latestDocDate=str(r["latest_doc_date"] or ""),
        )
        for r in rows_raw
    ]

    return SupplierPriceData(
        sourceUnit=source_unit,
        priceMode=price_mode,
        currencies=["CNY"],
        kpis=SupplierPriceKpis(
            totalGroups=total,
            uniqueVendors=int(kpi_row["unique_vendors"] or 0),
            uniqueMaterials=int(kpi_row["unique_materials"] or 0),
            totalQty=_round4(kpi_row["total_qty"]),
            totalTaxExcludedAmount=_round2(kpi_row["total_ex"]),
            totalTaxIncludedAmount=_round2(kpi_row["total_inc"]),
            highVarianceCount=int(kpi_row["high_var_cnt"] or 0),
        ),
        page=safe_page,
        pageSize=page_size,
        total=total,
        totalPages=total_pages,
        rows=rows,
    )


async def get_supplier_price_drilldown(
    db: AsyncSession,
    *,
    source_unit: str = "scm_purchase_order",
    price_mode: Literal["tax_included", "tax_excluded"] = "tax_included",
    vendor_code: str,
    material_code: str,
    date_from: str | None = None,
    date_to: str | None = None,
) -> SupplierPriceDrilldownData:
    unit_key = _SOURCE_UNIT_MAP.get(source_unit, "scm_purchase_order")
    tax_div = 1.13 if price_mode == "tax_excluded" else 1.0

    clauses = [
        "unit_key = :unit_key",
        "is_mock = false",
        "COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'",
        "material_code = :mat",
        "COALESCE(qty, 0) > 0",
    ]
    params: dict[str, Any] = {"unit_key": unit_key, "mat": material_code}
    if date_from:
        clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) >= :date_from")
        params["date_from"] = date_from[:10]
    if date_to:
        clauses.append("SUBSTRING(COALESCE(doc_date, ''), 1, 10) <= :date_to")
        params["date_to"] = date_to[:10]
    where_sql = " AND ".join(clauses)

    ord_rows = (
        await db.execute(
            text(
                f"""
                SELECT doc_code, doc_date, project_code, material_name, qty, amount
                FROM sync_ys_records
                WHERE {where_sql} AND COALESCE(NULLIF(partner_name, ''), '未知供应商') = :vendor
                ORDER BY doc_date DESC NULLS LAST, id DESC
                LIMIT 100
                """
            ),
            {**params, "vendor": vendor_code},
        )
    ).mappings().all()

    orders: list[SupplierPriceOrderItem] = []
    mat_name = material_code
    for r in ord_rows:
        if r["material_name"]:
            mat_name = str(r["material_name"])
        qty = float(r["qty"] or 0.0)
        amt_inc = float(r["amount"] or 0.0)
        amt_ex = amt_inc / 1.13
        up_inc = amt_inc / qty if qty > 0 else 0.0
        up_ex = amt_ex / qty if qty > 0 else 0.0
        orders.append(
            SupplierPriceOrderItem(
                docCode=str(r["doc_code"]),
                docDate=str(r["doc_date"] or "")[:10],
                projectCode=r["project_code"],
                qty=_round4(qty),
                taxRate=13.0,
                currency="CNY",
                unitPriceExTax=_round4(up_ex),
                unitPriceIncTax=_round4(up_inc),
                amountExTax=_round2(amt_ex),
                amountIncTax=_round2(amt_inc),
            )
        )

    peer_rows = (
        await db.execute(
            text(
                f"""
                SELECT
                    COALESCE(NULLIF(partner_name, ''), '未知供应商') AS vendor_name,
                    SUM(qty::double precision) AS total_qty,
                    MIN(amount::double precision / NULLIF(qty::double precision, 0) / :tax_div) AS min_p,
                    MAX(amount::double precision / NULLIF(qty::double precision, 0) / :tax_div) AS max_p,
                    (SUM(amount::double precision) / NULLIF(SUM(qty::double precision), 0) / :tax_div) AS avg_p,
                    (ARRAY_AGG(amount::double precision / NULLIF(qty::double precision, 0) / :tax_div ORDER BY doc_date DESC, doc_code DESC))[1] AS latest_p,
                    MAX(SUBSTRING(COALESCE(doc_date, ''), 1, 10)) AS latest_dt,
                    COUNT(DISTINCT doc_code) AS ord_cnt
                FROM sync_ys_records
                WHERE {where_sql}
                GROUP BY vendor_name
                ORDER BY avg_p ASC
                LIMIT 30
                """
            ),
            {**params, "tax_div": tax_div},
        )
    ).mappings().all()

    peers = [
        SupplierPeerVendorItem(
            vendorCode=str(r["vendor_name"]),
            vendorName=str(r["vendor_name"]),
            currency="CNY",
            qty=_round4(r["total_qty"]),
            minPrice=_round4(r["min_p"]),
            maxPrice=_round4(r["max_p"]),
            latestPrice=_round4(r["latest_p"]),
            avgPrice=_round4(r["avg_p"]),
            latestDocDate=str(r["latest_dt"] or ""),
            orderCount=int(r["ord_cnt"] or 0),
            isCurrentVendor=str(r["vendor_name"]) == vendor_code,
        )
        for r in peer_rows
    ]

    return SupplierPriceDrilldownData(
        sourceUnit=source_unit,
        priceMode=price_mode,
        vendorCode=vendor_code,
        materialCode=material_code,
        materialName=mat_name,
        orders=orders,
        peerVendors=peers,
    )


async def stream_supplier_prices_csv(
    db: AsyncSession,
    *,
    source_unit: str = "scm_purchase_order",
    price_mode: Literal["tax_included", "tax_excluded"] = "tax_included",
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
    only_high_variance: bool = False,
    sort_by: SupplierPriceSortBy = "taxIncludedAmount",
    sort_dir: SortDir = "desc",
) -> AsyncGenerator[bytes, None]:
    hbuf = io.StringIO()
    hbuf.write("\ufeff")
    csv.writer(hbuf).writerow(
        [
            "供应商",
            "物料编码",
            "物料名称",
            "币种",
            "总采购量",
            "不含税总额",
            "含税总额",
            "最低单价",
            "最高单价",
            "最新单价",
            "加权均价",
            "价格波动率(%)",
            "订单次数",
            "最近单据日",
        ]
    )
    yield hbuf.getvalue().encode("utf-8")

    # 分页流式导出（单批 200 条，避免 OOM）
    page = 1
    while page <= 50:
        batch = await query_supplier_prices(
            db,
            source_unit=source_unit,
            price_mode=price_mode,
            date_from=date_from,
            date_to=date_to,
            search=search,
            only_high_variance=only_high_variance,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=200,
        )
        if not batch.rows:
            break
        buf = io.StringIO()
        writer = csv.writer(buf)
        for r in batch.rows:
            writer.writerow(
                [
                    r.vendorName,
                    r.materialCode,
                    r.materialName,
                    r.currency,
                    r.qty,
                    r.taxExcludedAmount,
                    r.taxIncludedAmount,
                    r.minPrice,
                    r.maxPrice,
                    r.latestPrice,
                    r.avgPrice,
                    r.variancePct,
                    r.orderCount,
                    r.latestDocDate,
                ]
            )
        yield buf.getvalue().encode("utf-8")
        if page >= batch.totalPages:
            break
        page += 1
