from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import settings
from app.db.database import get_main_db
from app.schemas.cockpit import (
    CockpitGrossMarginSnapshot,
    CockpitReceivablesSnapshot,
    CockpitSummaryData,
    CockpitSummaryResponse,
    CockpitSyncSummary,
)

router = APIRouter(prefix="/api/cockpit", tags=["cockpit"])


def _pct(profit: float, rev: float) -> float | None:
    if rev <= 0:
        return None
    return round((profit / rev) * 100.0, 2)


@router.get(
    "/summary",
    response_model=CockpitSummaryResponse,
    summary="经营驾驶舱入口轻量汇总指标（同步底座 + 毛利全景 + 应收预警只读快照）",
)
async def read_cockpit_summary(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> CockpitSummaryResponse:
    # 1. YS 同步底座核心单据统计（只读）
    sync_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE unit_key = 'sales_order') AS sales_cnt,
                    COUNT(*) FILTER (WHERE unit_key = 'scm_purchase_order') AS po_cnt,
                    COUNT(*) FILTER (WHERE unit_key = 'scm_material_out') AS mat_out_cnt,
                    COUNT(*) AS total_cnt
                FROM sync_ys_records
                WHERE is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().one()

    legacy_contracts = int(
        (await db.execute(text("SELECT COUNT(*) FROM sync_ys_sales_contracts"))).scalar() or 0
    )
    legacy_pos = int(
        (await db.execute(text("SELECT COUNT(*) FROM sync_ys_purchase_orders"))).scalar() or 0
    )
    legacy_costs = int(
        (await db.execute(text("SELECT COUNT(*) FROM sync_ys_cost_ledgers"))).scalar() or 0
    )

    contracts_cnt = int(sync_row["sales_cnt"] or 0) or legacy_contracts
    po_cnt = int(sync_row["po_cnt"] or 0) or legacy_pos
    cost_cnt = int(sync_row["mat_out_cnt"] or 0) + legacy_costs
    total_mirror = int(sync_row["total_cnt"] or 0)

    # 2. 毛利宽表核心经营快照（只读，默认 8% 工费分摊，在制品成本配比隔离）
    gm_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(DISTINCT order_no) AS order_count,
                    COUNT(*) AS line_count,
                    COALESCE(SUM(order_excl_tax_amt), 0) AS order_rev,
                    COALESCE(SUM(realized_excl_tax_amt), 0) AS realized_rev,
                    COALESCE(
                        SUM(CASE WHEN cost_basis <> 'missing' THEN order_excl_tax_amt ELSE 0 END),
                        0
                    ) AS costed_order_rev,
                    COALESCE(
                        SUM(CASE WHEN cost_basis <> 'missing' THEN est_bom_mat_cost ELSE 0 END),
                        0
                    ) AS costed_est_mat,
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
                    ) AS t2_matched_direct_cost,
                    COUNT(*) FILTER (WHERE cost_basis = 'missing') AS missing_cnt
                FROM cockpit_order_gross_margins
                """
            )
        )
    ).mappings().one()

    labor_rate = 0.08
    order_rev = float(gm_row["order_rev"] or 0.0)
    realized_rev = float(gm_row["realized_rev"] or 0.0)
    costed_order_rev = float(gm_row["costed_order_rev"] or 0.0)
    costed_est_mat = float(gm_row["costed_est_mat"] or 0.0)
    t2_matched_rev = float(gm_row["t2_matched_rev"] or 0.0)
    t2_matched_direct_cost = float(gm_row["t2_matched_direct_cost"] or 0.0)

    t0_profit = costed_order_rev - (costed_est_mat + costed_order_rev * labor_rate)
    t2_profit = t2_matched_rev - (t2_matched_direct_cost + t2_matched_rev * labor_rate)

    # 3. 应收账款风险池快照（只读，动态按当前日期计算实时逾期天数）
    dyn_overdue = (
        "CASE WHEN due_date ~ '^\\d{4}-\\d{2}-\\d{2}' "
        "THEN (CURRENT_DATE - CAST(SUBSTRING(due_date, 1, 10) AS date)) "
        "ELSE COALESCE(overdue_days, 0) END"
    )
    ar_row = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS ledger_cnt,
                    COALESCE(SUM(unpaid_amt), 0) AS unpaid_total,
                    COALESCE(
                        SUM(CASE WHEN ({dyn_overdue}) > 0 THEN unpaid_amt ELSE 0 END),
                        0
                    ) AS overdue_unpaid,
                    COUNT(*) FILTER (
                        WHERE ({dyn_overdue}) > 0 AND COALESCE(unpaid_amt, 0) > 0
                    ) AS overdue_cnt
                FROM cockpit_ar_ledgers
                """
            )
        )
    ).mappings().one()

    return CockpitSummaryResponse(
        data=CockpitSummaryData(
            sync=CockpitSyncSummary(
                effectiveMode=settings.YS_SYNC_MODE,
                syncEnabled=settings.YS_SYNC_ENABLED,
                contracts=contracts_cnt,
                purchaseOrders=po_cnt,
                costLedgers=cost_cnt,
                totalMirrorRecords=total_mirror,
            ),
            grossMargin=CockpitGrossMarginSnapshot(
                orderCount=int(gm_row["order_count"] or 0),
                lineCount=int(gm_row["line_count"] or 0),
                orderExclTaxAmt=round(order_rev, 2),
                realizedExclTaxAmt=round(realized_rev, 2),
                t0GmPct=_pct(t0_profit, costed_order_rev),
                t2ActualGmPct=_pct(t2_profit, t2_matched_rev),
                missingCostCount=int(gm_row["missing_cnt"] or 0),
            ),
            receivables=CockpitReceivablesSnapshot(
                ledgerCount=int(ar_row["ledger_cnt"] or 0),
                unpaidTotalAmt=round(float(ar_row["unpaid_total"] or 0.0), 2),
                overdueUnpaidAmt=round(float(ar_row["overdue_unpaid"] or 0.0), 2),
                overdueCount=int(ar_row["overdue_cnt"] or 0),
            ),
        )
    )
