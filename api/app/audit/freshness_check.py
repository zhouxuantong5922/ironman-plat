"""全量数据新鲜度 <24h SLA 巡检模块（覆盖历史 34 张业务表 + 新增 7 张审计 ODS 表）。

用法（在开发机 WSL ~/ironman-platform/api 执行）：
    uv run python -m app.audit.freshness_check --max-hours 24
    uv run python -m app.audit.freshness_check --max-hours 24 --fail-on-stale
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import MainSessionLocal
from app.sync.ys_sync import LEGACY_SUMMARY_DOMAINS, utc_now_naive

ODS_AUDIT_TABLES: tuple[tuple[str, str], ...] = (
    ("ods_ys.gl_subject_balance", "总账科目余额"),
    ("ods_ys.inv_event_posting_status", "存货事项过账状态"),
    ("ods_ys.fa_card", "固定资产/无形资产卡片"),
    ("ods_ys.fa_depreciation", "固定资产折旧清单"),
    ("ods_ys.ar_writeoff_event", "应收核销事务"),
    ("ods_ys.prj_register", "项目登记单"),
    ("ods_ys.inv_current_stock_daily_snapshot", "现存量每日快照"),
)


@dataclass(slots=True)
class FreshnessItem:
    group: str  # legacy_34 | ods_audit
    name: str
    label: str
    row_count: int
    last_synced_at: datetime | None
    age_hours: float | None
    status: str  # OK | STALE | EMPTY


def _calc_age_hours(now_utc: datetime, ts: datetime | None) -> float | None:
    if ts is None:
        return None
    delta = now_utc - ts
    return round(max(0.0, delta.total_seconds() / 3600.0), 2)


async def collect_freshness(
    db: AsyncSession,
    *,
    max_hours: float = 24.0,
) -> list[FreshnessItem]:
    now_utc = utc_now_naive()
    items: list[FreshnessItem] = []

    # 1. 历史 34 张非 legacy 同步单元（以 sync_ys_unit_configs + sync_ys_records 为准）
    cfg_rows = (
        await db.execute(
            text(
                """
                SELECT id, last_run_at, auto_sync_enabled
                FROM sync_ys_unit_configs
                ORDER BY id
                """
            )
        )
    ).mappings().all()

    rec_rows = (
        await db.execute(
            text(
                """
                SELECT
                    unit_key,
                    COUNT(*) FILTER (
                        WHERE is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                    ) AS active_rows,
                    MAX(synced_at) FILTER (WHERE is_mock = false) AS max_synced_at
                FROM public.sync_ys_records
                GROUP BY unit_key
                """
            )
        )
    ).mappings().all()
    rec_map = {str(r["unit_key"]): r for r in rec_rows}

    legacy_set = set(LEGACY_SUMMARY_DOMAINS)
    for cfg in cfg_rows:
        uk = str(cfg["id"])
        if uk in legacy_set:
            continue
        rec = rec_map.get(uk)
        row_cnt = int(rec["active_rows"] or 0) if rec else 0
        max_ts = rec["max_synced_at"] if rec else None
        last_run = cfg["last_run_at"]
        effective_ts = max(
            [t for t in (max_ts, last_run) if t is not None],
            default=None,
        )
        age = _calc_age_hours(now_utc, effective_ts)
        if effective_ts is None:
            st = "EMPTY"
        elif age is not None and age > max_hours:
            st = "STALE"
        else:
            st = "OK"
        items.append(
            FreshnessItem(
                group="legacy_34",
                name=uk,
                label=uk,
                row_count=row_cnt,
                last_synced_at=effective_ts,
                age_hours=age,
                status=st,
            )
        )

    # 2. 新增 7 张审计域 ODS 表
    for tbl, label in ODS_AUDIT_TABLES:
        row = (
            await db.execute(
                text(f"SELECT COUNT(*) AS cnt, MAX(synced_at) AS max_ts FROM {tbl}")
            )
        ).mappings().one()
        row_cnt = int(row["cnt"] or 0)
        max_ts = row["max_ts"]
        age = _calc_age_hours(now_utc, max_ts)
        if row_cnt == 0 or max_ts is None:
            st = "EMPTY"
        elif age is not None and age > max_hours:
            st = "STALE"
        else:
            st = "OK"
        items.append(
            FreshnessItem(
                group="ods_audit",
                name=tbl,
                label=label,
                row_count=row_cnt,
                last_synced_at=max_ts,
                age_hours=age,
                status=st,
            )
        )

    return items


async def record_freshness_alert(
    db: AsyncSession,
    items: list[FreshnessItem],
    *,
    max_hours: float = 24.0,
) -> dict[str, Any]:
    now_cst = utc_now_naive() + timedelta(hours=8)
    period = now_cst.strftime("%Y-%m")
    total = len(items)
    ok_cnt = sum(1 for x in items if x.status == "OK")
    stale_items = [x for x in items if x.status != "OK"]
    stale_cnt = len(stale_items)

    severity = "INFO" if stale_cnt == 0 else "WARN"
    status = "RESOLVED" if stale_cnt == 0 else "OPEN"
    detail = {
        "max_hours": max_hours,
        "checked_at_cst": now_cst.strftime("%Y-%m-%d %H:%M:%S"),
        "total_tables": total,
        "ok_count": ok_cnt,
        "stale_or_empty_count": stale_cnt,
        "stale_list": [
            {
                "group": x.group,
                "name": x.name,
                "row_count": x.row_count,
                "age_hours": x.age_hours,
                "status": x.status,
            }
            for x in stale_items
        ],
    }

    await db.execute(
        text(
            """
            INSERT INTO ads_audit.reconciliation_alerts (
                alert_id, period, rule_code, rule_name, severity,
                expected_amount, actual_amount, diff_amount,
                detail_payload, status, detected_at
            ) VALUES (
                :alert_id, :period, 'FRESHNESS_24H_SLA', '全量镜像 <24h 新鲜度巡检', :severity,
                :expected_amount, :actual_amount, :diff_amount,
                CAST(:detail_payload AS jsonb), :status, :detected_at
            )
            ON CONFLICT (alert_id) DO UPDATE SET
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
            "alert_id": f"{period}::FRESHNESS_24H_SLA",
            "period": period,
            "severity": severity,
            "expected_amount": Decimal(total),
            "actual_amount": Decimal(ok_cnt),
            "diff_amount": Decimal(stale_cnt),
            "detail_payload": json.dumps(detail, ensure_ascii=False, default=str),
            "status": status,
            "detected_at": utc_now_naive(),
        },
    )
    await db.commit()
    return detail


async def run_freshness_check(*, max_hours: float = 24.0) -> tuple[list[FreshnessItem], dict[str, Any]]:
    async with MainSessionLocal() as db:
        items = await collect_freshness(db, max_hours=max_hours)
        summary = await record_freshness_alert(db, items, max_hours=max_hours)
        return items, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="全量镜像（历史 34 表 + 新增审计域）<24h 新鲜度巡检")
    parser.add_argument("--max-hours", type=float, default=24.0, help="新鲜度阈值（小时，默认 24）")
    parser.add_argument("--fail-on-stale", action="store_true", help="存在超期或空表时返回退出码 2")
    args = parser.parse_args()

    items, summary = asyncio.run(run_freshness_check(max_hours=args.max_hours))
    print(
        f"=== 全量镜像 <{args.max_hours:.0f}h 新鲜度巡检 "
        f"(OK={summary['ok_count']}/{summary['total_tables']}, "
        f"STALE/EMPTY={summary['stale_or_empty_count']}) ==="
    )
    for grp, title in (
        ("legacy_34", "历史 34 表 (public.sync_ys_records)"),
        ("ods_audit", "新增审计域 (ods_ys.*)"),
    ):
        print(f"\n[{title}]")
        for x in items:
            if x.group != grp:
                continue
            age_str = f"{x.age_hours:6.2f}h" if x.age_hours is not None else "   N/A "
            print(f"  [{x.status:5s}] {x.name:40s} | rows={x.row_count:8d} | age={age_str}")

    print("\n✅ 巡检汇总已写入 ads_audit.reconciliation_alerts (FRESHNESS_24H_SLA)")
    if args.fail_on_stale and summary["stale_or_empty_count"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
