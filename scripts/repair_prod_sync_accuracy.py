#!/usr/bin/env python3
"""生产库同步准确性一站式修复脚本（默认 --dry-run 只读预检，显式传入 --apply 才落库）。

覆盖 4 大实测数据问题：
1. 本地零 API 秒级修复（默认随 --apply 执行）：
   - 回填 scm_current_stock.qty（取 raw_payload.currentqty/availableqty）
   - 回填 mfg_plan_order.qty（取 raw_payload.suggestPlanQuantity/originQuantity/inputQty）
   - 修复 ods_ys.inv_current_stock_daily_snapshot 全部历史日期的 current_qty
   - 升级 mfg_bom 存量 3 段 biz_key 为 4 段（含 bomComponentId），彻底消除同物料多行误删
2. 远端实盘追平与对账（需显式加 --with-live-sync，且 YS_SYNC_MODE=live）：
   - 全量刷新并清理 scm_current_stock 与 mfg_plan_order 幽灵行
   - 重置 mfg_bom 断点并补拉缺失多行子件
   - 按月切片补采 fin_gl_voucher 缺失期间（默认 2026-02 ~ 2026-09）
   - 对轻微偏差表执行 1 QPS 安全对账（scm_pur_in / scm_apply / master_project 等）
   - 刷新驾驶舱宽表（订单毛利 / 应收账龄 / 项目毛利 / 工程物料目录 / 现存量日快照）

用法示例（在 api 目录下或宿主机容器内执行）：
  cd api && uv run python ../scripts/repair_prod_sync_accuracy.py --dry-run
  cd api && uv run python ../scripts/repair_prod_sync_accuracy.py --apply
  cd api && uv run python ../scripts/repair_prod_sync_accuracy.py --apply --with-live-sync --gl-from 2026-02 --gl-to 2026-09
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal
from app.services import reconcile_service
from app.sync.table_registry import ensure_keys_backfilled
from app.sync.ys_audit_sync import snapshot_current_stock_daily
from app.sync.ys_sync import YsMirrorSyncRunner

MINOR_DRIFT_UNITS = (
    "scm_pur_in",
    "scm_apply",
    "master_project",
    "scm_purchase_order",
    "fin_ar_event",
    "fin_ap_event",
    "scm_pur_invoice",
)


async def _inspect_before(db) -> dict[str, int]:
    stock_zero = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = 'scm_current_stock'
                      AND is_mock = false
                      AND COALESCE(qty, 0) = 0
                      AND raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{'
                      AND COALESCE(
                          NULLIF(raw_payload::jsonb ->> 'currentqty', '')::numeric,
                          NULLIF(raw_payload::jsonb ->> 'currentQty', '')::numeric,
                          NULLIF(raw_payload::jsonb ->> 'availableqty', '')::numeric,
                          0
                      ) <> 0
                    """
                )
            )
        ).scalar()
        or 0
    )
    plan_zero = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = 'mfg_plan_order'
                      AND is_mock = false
                      AND COALESCE(qty, 0) = 0
                      AND raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{'
                      AND COALESCE(
                          NULLIF(raw_payload::jsonb ->> 'suggestPlanQuantity', '')::numeric,
                          NULLIF(raw_payload::jsonb ->> 'originQuantity', '')::numeric,
                          NULLIF(raw_payload::jsonb ->> 'inputQty', '')::numeric,
                          0
                      ) <> 0
                    """
                )
            )
        ).scalar()
        or 0
    )
    snap_zero = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM ods_ys.inv_current_stock_daily_snapshot
                    WHERE COALESCE(current_qty, 0) = 0
                      AND COALESCE(
                          NULLIF(raw_payload ->> 'currentqty', '')::numeric,
                          NULLIF(raw_payload ->> 'currentQty', '')::numeric,
                          0
                      ) <> 0
                    """
                )
            )
        ).scalar()
        or 0
    )
    bom_legacy_keys = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = 'mfg_bom'
                      AND is_mock = false
                      AND (
                          biz_key IS NULL
                          OR (LENGTH(biz_key) - LENGTH(REPLACE(biz_key, '|', ''))) < 3
                      )
                    """
                )
            )
        ).scalar()
        or 0
    )
    return {
        "stock_zero_qty_rows": stock_zero,
        "plan_zero_qty_rows": plan_zero,
        "snapshot_zero_current_qty_rows": snap_zero,
        "bom_legacy_3part_biz_key_rows": bom_legacy_keys,
    }


async def _batched_update(db, sql_stmt: str, batch_limit: int = 5000, max_rounds: int = 80) -> int:
    total = 0
    stmt = text(sql_stmt)
    for _ in range(max_rounds):
        res = await db.execute(stmt, {"lim": batch_limit})
        cnt = int(res.rowcount or 0)
        total += cnt
        await db.commit()
        if cnt < batch_limit:
            break
    return total


async def _apply_local_repairs(db) -> dict[str, int]:
    stock_fixed = await _batched_update(
        db,
        """
        UPDATE sync_ys_records r
        SET qty = p.real_qty
        FROM (
            SELECT id,
                   COALESCE(
                       NULLIF(raw_payload::jsonb ->> 'currentqty', '')::numeric,
                       NULLIF(raw_payload::jsonb ->> 'currentQty', '')::numeric,
                       NULLIF(raw_payload::jsonb ->> 'availableqty', '')::numeric,
                       0
                   ) AS real_qty
            FROM sync_ys_records
            WHERE unit_key = 'scm_current_stock'
              AND is_mock = false
              AND COALESCE(qty, 0) = 0
              AND raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{'
              AND COALESCE(
                  NULLIF(raw_payload::jsonb ->> 'currentqty', '')::numeric,
                  NULLIF(raw_payload::jsonb ->> 'currentQty', '')::numeric,
                  NULLIF(raw_payload::jsonb ->> 'availableqty', '')::numeric,
                  0
              ) <> 0
            LIMIT :lim
        ) p
        WHERE r.id = p.id
        """,
    )
    plan_fixed = await _batched_update(
        db,
        """
        UPDATE sync_ys_records r
        SET qty = p.real_qty
        FROM (
            SELECT id,
                   COALESCE(
                       NULLIF(raw_payload::jsonb ->> 'suggestPlanQuantity', '')::numeric,
                       NULLIF(raw_payload::jsonb ->> 'originQuantity', '')::numeric,
                       NULLIF(raw_payload::jsonb ->> 'inputQty', '')::numeric,
                       0
                   ) AS real_qty
            FROM sync_ys_records
            WHERE unit_key = 'mfg_plan_order'
              AND is_mock = false
              AND COALESCE(qty, 0) = 0
              AND raw_payload IS NOT NULL AND raw_payload ~ '^\\s*\\{'
              AND COALESCE(
                  NULLIF(raw_payload::jsonb ->> 'suggestPlanQuantity', '')::numeric,
                  NULLIF(raw_payload::jsonb ->> 'originQuantity', '')::numeric,
                  NULLIF(raw_payload::jsonb ->> 'inputQty', '')::numeric,
                  0
              ) <> 0
            LIMIT :lim
        ) p
        WHERE r.id = p.id
        """,
    )
    snap_fixed = await _batched_update(
        db,
        """
        UPDATE ods_ys.inv_current_stock_daily_snapshot s
        SET current_qty = p.real_qty
        FROM (
            SELECT ctid,
                   COALESCE(
                       NULLIF(raw_payload ->> 'currentqty', '')::numeric,
                       NULLIF(raw_payload ->> 'currentQty', '')::numeric,
                       0
                   ) AS real_qty
            FROM ods_ys.inv_current_stock_daily_snapshot
            WHERE COALESCE(current_qty, 0) = 0
              AND COALESCE(
                  NULLIF(raw_payload ->> 'currentqty', '')::numeric,
                  NULLIF(raw_payload ->> 'currentQty', '')::numeric,
                  0
              ) <> 0
            LIMIT :lim
        ) p
        WHERE s.ctid = p.ctid
        """,
    )
    bom_upgraded = await ensure_keys_backfilled(db, "mfg_bom")
    return {
        "stock_qty_fixed": stock_fixed,
        "plan_qty_fixed": plan_fixed,
        "snapshot_current_qty_fixed": snap_fixed,
        "bom_biz_key_upgraded": bom_upgraded,
    }


async def _run_live_convergence(db, *, gl_from: str, gl_to: str, max_pages: int) -> None:
    if (settings.YS_SYNC_MODE or "mock").lower() != "live":
        print("WARN: YS_SYNC_MODE != live，跳过远端 API 追平与对账。")
        return

    runner = YsMirrorSyncRunner(qps_limit=1)

    print("==> [1/5] 全量刷新 scm_current_stock 并清理幽灵行...")
    await runner.sync_domain(
        db,
        "scm_current_stock",
        mode="live",
        sync_strategy="full",
        max_pages=max_pages,
        operator_id="repair_script",
    )
    await snapshot_current_stock_daily(db)

    print("==> [2/5] 对账清理 mfg_plan_order 历史堆积行...")
    await reconcile_service.run_unit_nightly_auto_reconcile(
        db, "mfg_plan_order", force_remote=True, is_weekly_global=True
    )

    print("==> [3/5] 补拉 mfg_bom（4 段 biz_key 防误删）...")
    await runner.sync_domain(
        db,
        "mfg_bom",
        mode="live",
        sync_strategy="full",
        max_pages=max_pages,
        operator_id="repair_script",
    )

    print(f"==> [4/5] 按月切片补采 fin_gl_voucher 缺失期间 ({gl_from} ~ {gl_to})...")
    for _round in range(40):
        res = await runner.sync_domain(
            db,
            "fin_gl_voucher",
            mode="live",
            sync_strategy="full",
            max_pages=max_pages,
            slice_start_month=gl_from,
            slice_end_month=gl_to,
            operator_id="repair_script",
        )
        if not res.get("has_more"):
            break

    print("==> [5/5] 对轻微偏差表执行 1 QPS 安全对账与宽表刷新...")
    for uk in MINOR_DRIFT_UNITS:
        await reconcile_service.run_unit_nightly_auto_reconcile(
            db, uk, force_remote=True, is_weekly_global=False
        )

    from app.services.wide_table_refresh_service import refresh_all_wide_tables

    await refresh_all_wide_tables(db)


async def main() -> None:
    parser = argparse.ArgumentParser(description="生产库同步数据准确性修复工具")
    parser.add_argument(
        "--dry-run", action="store_true", help="仅只读预检不写入（默认行为，显式传入亦可）"
    )
    parser.add_argument("--apply", action="store_true", help="执行写入修复（默认仅只读预检）")
    parser.add_argument(
        "--with-live-sync",
        action="store_true",
        help="在本地修复后，继续执行用友实盘追平、幽灵行清理、凭证补采与宽表刷新",
    )
    parser.add_argument("--gl-from", default="2026-02", help="总账凭证补采起始月 (YYYY-MM)")
    parser.add_argument("--gl-to", default="2026-09", help="总账凭证补采结束月 (YYYY-MM)")
    parser.add_argument("--max-pages", type=int, default=200, help="单轮最大翻页数")
    args = parser.parse_args()

    async with MainSessionLocal() as db:
        before = await _inspect_before(db)
        print("=== 修复前诊断统计 ===")
        for k, v in before.items():
            print(f"  {k}: {v}")

        if not args.apply:
            print("\n当前为 --dry-run 只读模式，未修改任何数据。确认后加 --apply 执行修复。")
            return

        applied = await _apply_local_repairs(db)
        print("\n=== 本地零 API 修复结果 ===")
        for k, v in applied.items():
            print(f"  {k}: {v}")

        if args.with_live_sync:
            await _run_live_convergence(
                db, gl_from=args.gl_from, gl_to=args.gl_to, max_pages=args.max_pages
            )

        after = await _inspect_before(db)
        print("\n=== 修复后诊断复核 ===")
        for k, v in after.items():
            print(f"  {k}: {v}")


if __name__ == "__main__":
    asyncio.run(main())
