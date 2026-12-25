"""Phase 3 IPO 审计自动勾稽校验引擎（5 项核心红线规则，结果幂等落盘至 ads_audit.reconciliation_alerts）。

用法（在开发机 WSL ~/ironman-platform/api 执行）：
    uv run python -m app.audit.run_reconciliation --period 2026-11 --tally 0
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import MainSessionLocal
from app.sync.ys_sync import utc_now_naive


@dataclass(slots=True)
class CheckResult:
    rule_code: str
    rule_name: str
    severity: str  # INFO | WARN | ERROR
    status: str  # RESOLVED | OPEN
    expected_amount: Decimal
    actual_amount: Decimal
    diff_amount: Decimal
    detail: dict[str, Any]


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal(0)
    return Decimal(str(val))


async def _upsert_alert(db: AsyncSession, period: str, r: CheckResult) -> None:
    alert_id = f"{period}::{r.rule_code}"
    await db.execute(
        text(
            """
            INSERT INTO ads_audit.reconciliation_alerts (
                alert_id, period, rule_code, rule_name, severity,
                expected_amount, actual_amount, diff_amount,
                detail_payload, status, detected_at
            ) VALUES (
                :alert_id, :period, :rule_code, :rule_name, :severity,
                :expected_amount, :actual_amount, :diff_amount,
                CAST(:detail_payload AS jsonb), :status, :detected_at
            )
            ON CONFLICT (alert_id) DO UPDATE SET
                rule_name       = EXCLUDED.rule_name,
                severity        = EXCLUDED.severity,
                expected_amount = EXCLUDED.expected_amount,
                actual_amount   = EXCLUDED.actual_amount,
                diff_amount     = EXCLUDED.diff_amount,
                detail_payload  = EXCLUDED.detail_payload,
                status          = EXCLUDED.status,
                detected_at     = EXCLUDED.detected_at
            """
        ),
        {
            "alert_id": alert_id,
            "period": period,
            "rule_code": r.rule_code,
            "rule_name": r.rule_name,
            "severity": r.severity,
            "expected_amount": r.expected_amount,
            "actual_amount": r.actual_amount,
            "diff_amount": r.diff_amount,
            "detail_payload": json.dumps(r.detail, ensure_ascii=False, default=str),
            "status": r.status,
            "detected_at": utc_now_naive(),
        },
    )


async def check_gl_trial_balance(db: AsyncSession, period: str, tally: int) -> CheckResult:
    """规则 1：总账末级科目试算平衡检查（期初/本期/期末借贷合计差额 <= 0.01）。"""
    row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS leaf_count,
                    COALESCE(SUM(opening_debit_local), 0)  AS open_dr,
                    COALESCE(SUM(opening_credit_local), 0) AS open_cr,
                    COALESCE(SUM(period_debit_local), 0)   AS per_dr,
                    COALESCE(SUM(period_credit_local), 0)  AS per_cr,
                    COALESCE(SUM(ending_debit_local), 0)   AS end_dr,
                    COALESCE(SUM(ending_credit_local), 0)  AS end_cr
                FROM dwd_ys.v_gl_subject_balance_clean
                WHERE period = :period AND tally = :tally AND is_leaf = true
                """
            ),
            {"period": period, "tally": tally},
        )
    ).mappings().one()

    leaf_count = int(row["leaf_count"] or 0)
    open_diff = _dec(row["open_dr"]) - _dec(row["open_cr"])
    per_diff = _dec(row["per_dr"]) - _dec(row["per_cr"])
    end_diff = _dec(row["end_dr"]) - _dec(row["end_cr"])
    max_abs = max(abs(open_diff), abs(per_diff), abs(end_diff))

    if leaf_count == 0:
        severity, status = "ERROR", "OPEN"
        note = "该期间无总账末级科目余额数据，请先执行 Phase 2 同步"
    elif max_abs > Decimal("0.01"):
        severity, status = "ERROR", "OPEN"
        note = "总账末级科目借贷试算不平衡，请排查未记账或外币折算差异"
    else:
        severity, status = "INFO", "RESOLVED"
        note = "总账末级科目期初/本期/期末借贷试算完全平衡"

    return CheckResult(
        rule_code="GL_TRIAL_BALANCE",
        rule_name="总账末级科目试算平衡",
        severity=severity,
        status=status,
        expected_amount=_dec(row["end_dr"]),
        actual_amount=_dec(row["end_cr"]),
        diff_amount=end_diff,
        detail={
            "tally": tally,
            "leaf_subject_count": leaf_count,
            "opening_diff": str(open_diff),
            "period_diff": str(per_diff),
            "ending_diff": str(end_diff),
            "note": note,
        },
    )


async def check_inv_posting_completeness(db: AsyncSession, period: str) -> CheckResult:
    """规则 2：存货事项分录过账与关账完整性检查。"""
    row = (
        await db.execute(
            text(
                """
                SELECT
                    total_count, success_count, no_generated_count,
                    un_generated_count, in_generation_count, fail_count,
                    part_success_count, pass_status
                FROM ods_ys.inv_event_posting_status
                WHERE period = :period
                LIMIT 1
                """
            ),
            {"period": period},
        )
    ).mappings().first()

    if not row:
        return CheckResult(
            rule_code="INV_POSTING_COMPLETENESS",
            rule_name="存货事项分录过账完整性",
            severity="WARN",
            status="OPEN",
            expected_amount=Decimal(0),
            actual_amount=Decimal(0),
            diff_amount=Decimal(0),
            detail={"note": "未同步到该期间存货事项过账状态"},
        )

    total = Decimal(int(row["total_count"] or 0))
    success = Decimal(int(row["success_count"] or 0))
    fail = int(row["fail_count"] or 0)
    un_gen = int(row["un_generated_count"] or 0)
    no_gen = int(row["no_generated_count"] or 0)
    in_gen = int(row["in_generation_count"] or 0)
    pending = Decimal(fail + un_gen + no_gen + in_gen)

    if fail > 0 or un_gen > 0:
        severity, status = "ERROR", "OPEN"
        note = f"存在过账失败({fail})或未生成凭证({un_gen})事项，将导致存货账与总账差异"
    elif no_gen > 0 or in_gen > 0:
        severity, status = "WARN", "OPEN"
        note = f"存在无需生成({no_gen})/生成中({in_gen})事项，建议财务核对口径"
    else:
        severity, status = "INFO", "RESOLVED"
        note = "存货事项全部过账成功"

    return CheckResult(
        rule_code="INV_POSTING_COMPLETENESS",
        rule_name="存货事项分录过账完整性",
        severity=severity,
        status=status,
        expected_amount=total,
        actual_amount=success,
        diff_amount=pending,
        detail={
            "total_count": int(total),
            "success_count": int(success),
            "no_generated_count": no_gen,
            "un_generated_count": un_gen,
            "in_generation_count": in_gen,
            "fail_count": fail,
            "pass_status": row["pass_status"],
            "note": note,
        },
    )


async def check_fa_card_vs_gl(db: AsyncSession, period: str, tally: int) -> CheckResult:
    """规则 3：固定资产卡片台账原值/累计折旧 vs 总账 1601/1602 勾稽。"""
    row = (
        await db.execute(
            text(
                """
                SELECT
                    card_count, card_original_total, gl_1601_original, original_value_diff,
                    card_accum_dep_total, gl_1602_accum_dep, accum_dep_diff,
                    fa_period_depreciation, gl_1602_period_dep, period_dep_diff
                FROM ads_audit.v_fixed_asset_depreciation
                WHERE period = :period AND tally = :tally
                LIMIT 1
                """
            ),
            {"period": period, "tally": tally},
        )
    ).mappings().first()

    if not row:
        return CheckResult(
            rule_code="FA_CARD_VS_GL",
            rule_name="固定资产卡片 vs 总账 1601/1602",
            severity="WARN",
            status="OPEN",
            expected_amount=Decimal(0),
            actual_amount=Decimal(0),
            diff_amount=Decimal(0),
            detail={"note": "缺少总账 1601/1602 或固定资产卡片数据"},
        )

    orig_diff = _dec(row["original_value_diff"])
    dep_diff = _dec(row["accum_dep_diff"])
    if abs(orig_diff) > Decimal("1.00") or abs(dep_diff) > Decimal("1.00"):
        severity, status = "WARN", "OPEN"
        note = "固定资产卡片合计与总账 1601/1602 存在差异（需排查当期增减变动或跨期卡片）"
    else:
        severity, status = "INFO", "RESOLVED"
        note = "固定资产卡片原值与累计折旧和总账 1601/1602 一致"

    return CheckResult(
        rule_code="FA_CARD_VS_GL",
        rule_name="固定资产卡片 vs 总账 1601/1602",
        severity=severity,
        status=status,
        expected_amount=_dec(row["gl_1601_original"]),
        actual_amount=_dec(row["card_original_total"]),
        diff_amount=orig_diff,
        detail={
            "card_count": int(row["card_count"] or 0),
            "card_original_total": str(_dec(row["card_original_total"])),
            "gl_1601_original": str(_dec(row["gl_1601_original"])),
            "original_value_diff": str(orig_diff),
            "card_accum_dep_total": str(_dec(row["card_accum_dep_total"])),
            "gl_1602_accum_dep": str(_dec(row["gl_1602_accum_dep"])),
            "accum_dep_diff": str(dep_diff),
            "fa_period_depreciation": str(_dec(row["fa_period_depreciation"])),
            "gl_1602_period_dep": str(_dec(row["gl_1602_period_dep"])),
            "period_dep_diff": str(_dec(row["period_dep_diff"])),
            "note": note,
        },
    )


async def check_ar_vs_gl(db: AsyncSession, period: str, tally: int) -> CheckResult:
    """规则 4：应收账款总账 1122 余额 vs 业务应收核销汇总检查。"""
    gl_val = (
        await db.execute(
            text(
                """
                SELECT COALESCE(SUM(ending_net_debit_local), 0) AS gl_1122
                FROM dwd_ys.v_gl_subject_balance_clean
                WHERE period = :period AND tally = :tally AND is_leaf = true
                  AND accsubject_code LIKE '1122%'
                """
            ),
            {"period": period, "tally": tally},
        )
    ).scalar_one()

    ar_row = (
        await db.execute(
            text(
                """
                SELECT
                    COALESCE(SUM(ar_open_est), 0) AS ar_open_est,
                    COALESCE(SUM(ar_writeoff_total), 0) AS ar_writeoff_total,
                    COUNT(*) FILTER (WHERE ar_open_est > 0) AS open_customer_count
                FROM ads_audit.v_ar_ap_aging_collection
                """
            )
        )
    ).mappings().one()

    gl_1122 = _dec(gl_val)
    ar_open = _dec(ar_row["ar_open_est"])
    diff = ar_open - gl_1122
    # 因业务镜像尚未录入 L0 期初余额，若差额较大记 WARN 提醒核对期初与核销口径
    if abs(diff) > Decimal("1.00"):
        severity, status = "WARN", "OPEN"
        note = "业务应收净额与总账 1122 存在差异（需核对 L0 应收期初及跨期收款核销）"
    else:
        severity, status = "INFO", "RESOLVED"
        note = "应收明细净额与总账 1122 余额一致"

    return CheckResult(
        rule_code="AR_WRITEOFF_VS_GL",
        rule_name="应收明细/核销 vs 总账 1122",
        severity=severity,
        status=status,
        expected_amount=gl_1122,
        actual_amount=ar_open,
        diff_amount=diff,
        detail={
            "gl_1122_ending": str(gl_1122),
            "biz_ar_open_est": str(ar_open),
            "ar_writeoff_total": str(_dec(ar_row["ar_writeoff_total"])),
            "open_customer_count": int(ar_row["open_customer_count"] or 0),
            "note": note,
        },
    )


async def check_bom_and_stock_snapshot(db: AsyncSession) -> CheckResult:
    """规则 5：BOM 锚点防膨胀健康度与现存量日快照时效检查。"""
    bom_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS active_bom_rows,
                    COUNT(*) FILTER (WHERE NULLIF(BTRIM(anchor_key), '') IS NULL) AS bom_no_anchor_rows
                FROM public.sync_ys_records
                WHERE unit_key = 'mfg_bom'
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().one()

    snap_row = (
        await db.execute(
            text(
                """
                SELECT
                    MAX(snapshot_date) AS latest_snapshot_date,
                    COUNT(*) FILTER (
                        WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ods_ys.inv_current_stock_daily_snapshot)
                    ) AS latest_rows
                FROM ods_ys.inv_current_stock_daily_snapshot
                """
            )
        )
    ).mappings().one()

    active_bom = int(bom_row["active_bom_rows"] or 0)
    no_anchor = int(bom_row["bom_no_anchor_rows"] or 0)
    latest_dt = snap_row["latest_snapshot_date"]
    latest_rows = int(snap_row["latest_rows"] or 0)

    if latest_dt is None or latest_rows == 0:
        severity, status = "ERROR", "OPEN"
        note = "缺少现存量日快照，请立即执行 --layer stock_snapshot"
    elif no_anchor > 0:
        severity, status = "WARN", "OPEN"
        note = f"存在 {no_anchor} 条无锚点 BOM 活跃行，建议运行 scripts/reconcile_bom.py --mode preview"
    else:
        severity, status = "INFO", "RESOLVED"
        note = f"BOM 锚点健康且现存量日快照正常（最新快照 {latest_dt}，{latest_rows} 行）"

    return CheckResult(
        rule_code="BOM_ANCHOR_HYGIENE",
        rule_name="BOM 锚点防膨胀与现存量日快照",
        severity=severity,
        status=status,
        expected_amount=Decimal(active_bom),
        actual_amount=Decimal(active_bom - no_anchor),
        diff_amount=Decimal(no_anchor),
        detail={
            "active_bom_rows": active_bom,
            "bom_no_anchor_rows": no_anchor,
            "latest_snapshot_date": str(latest_dt) if latest_dt else None,
            "latest_snapshot_rows": latest_rows,
            "note": note,
        },
    )


async def run_all_checks(period: str, *, tally: int = 0) -> list[CheckResult]:
    async with MainSessionLocal() as db:
        results = [
            await check_gl_trial_balance(db, period, tally),
            await check_inv_posting_completeness(db, period),
            await check_fa_card_vs_gl(db, period, tally),
            await check_ar_vs_gl(db, period, tally),
            await check_bom_and_stock_snapshot(db),
        ]
        for r in results:
            await _upsert_alert(db, period, r)
        await db.commit()
        return results


def main() -> int:
    parser = argparse.ArgumentParser(description="YonSuite IPO 审计自动勾稽校验引擎 (Phase 3)")
    parser.add_argument("--period", required=True, help="会计期间 YYYY-MM（例如 2026-11）")
    parser.add_argument("--tally", type=int, default=0, choices=[0, 1], help="0=仅已记账(FINAL), 1=含未记账(PROVISIONAL)")
    parser.add_argument("--fail-on-error", action="store_true", help="存在 ERROR 级异常时返回非零退出码")
    args = parser.parse_args()

    results = asyncio.run(run_all_checks(args.period, tally=args.tally))
    print(f"=== IPO 审计自动勾稽报告 (period={args.period}, tally={args.tally}) ===")
    has_error = False
    for r in results:
        if r.severity == "ERROR":
            has_error = True
        print(
            f"[{r.severity:5s}] {r.rule_code:26s} | expected={r.expected_amount:,.2f} "
            f"| actual={r.actual_amount:,.2f} | diff={r.diff_amount:,.2f} | {r.detail.get('note', '')}"
        )
    print("✅ 勾稽结果已幂等写入 ads_audit.reconciliation_alerts")
    return 2 if (args.fail_on_error and has_error) else 0


if __name__ == "__main__":
    raise SystemExit(main())
