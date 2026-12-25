#!/usr/bin/env python3
"""Phase 2 四层调度同步 CLI（支持按层、按期间独立运行或全量执行）。

用法（在开发机 WSL ~/ironman-platform/api 执行）：
    uv run python ../scripts/run_audit_sync.py --layer l3_gl --period 2026-11 --tally 0
    uv run python ../scripts/run_audit_sync.py --layer stock_snapshot
    uv run python ../scripts/run_audit_sync.py --layer all --period 2026-11
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.db.database import MainSessionLocal
from app.sync.ys_audit_sync import (
    snapshot_current_stock_daily,
    sync_ar_writeoff,
    sync_fa_cards,
    sync_fa_depreciation,
    sync_gl_subject_balance,
    sync_inv_event_posting_status,
    sync_prj_register,
)
from app.sync.ys_gateway_client import YonSuiteClient


async def main_async(args: argparse.Namespace) -> int:
    layer = args.layer
    period = args.period
    async with MainSessionLocal() as db, YonSuiteClient(qps_limit=args.qps) as client:
        if layer in ("l3_gl", "all"):
            n0 = await sync_gl_subject_balance(db, client, period=period, tally=args.tally)
            print(f"[OK] ods_ys.gl_subject_balance (period={period}, tally={args.tally}): {n0} rows")
        if layer in ("l3_inv_post", "all"):
            n1 = await sync_inv_event_posting_status(db, client, period=period)
            print(f"[OK] ods_ys.inv_event_posting_status (period={period}): {n1} rows")
        if layer in ("l3_fa", "all"):
            n2 = await sync_fa_cards(db, client)
            n3 = await sync_fa_depreciation(db, client)
            print(f"[OK] ods_ys.fa_card: {n2} rows | ods_ys.fa_depreciation: {n3} rows")
        if layer in ("l3_ar", "all"):
            n4 = await sync_ar_writeoff(db, client)
            print(f"[OK] ods_ys.ar_writeoff_event: {n4} rows")
        if layer in ("l2_prj", "all"):
            n5 = await sync_prj_register(db, client)
            print(f"[OK] ods_ys.prj_register: {n5} rows")
        if layer in ("stock_snapshot", "all"):
            snap_dt = date.fromisoformat(args.snapshot_date) if args.snapshot_date else date.today()
            n6 = await snapshot_current_stock_daily(db, snapshot_date=snap_dt)
            print(f"[OK] ods_ys.inv_current_stock_daily_snapshot ({snap_dt}): {n6} rows")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="YonSuite IPO 审计镜像 Phase 2 同步 CLI")
    parser.add_argument(
        "--layer",
        default="all",
        choices=["all", "l3_gl", "l3_inv_post", "l3_fa", "l3_ar", "l2_prj", "stock_snapshot"],
    )
    parser.add_argument("--period", default="2026-11", help="会计期间 YYYY-MM")
    parser.add_argument("--tally", type=int, default=0, choices=[0, 1], help="0=仅已记账(FINAL), 1=含未记账(PROVISIONAL)")
    parser.add_argument("--snapshot-date", help="现存量快照日期 YYYY-MM-DD（默认今日）")
    parser.add_argument("--qps", type=float, default=1.2, help="用友网关限速 QPS（默认 1.2）")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
