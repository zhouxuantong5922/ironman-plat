#!/usr/bin/env python3
"""Phase 1 总账 tally=0 vs tally=1 独立实测探针（红线 3 必跑脚本）。

对已知已结账期间同时以 tally=0 与 tally=1 调用 querySubjectBalance（可选附带
allAuxiliaryBalanceQuery），核对：
1. 返回行数差异；
2. localdebit1~4 / localcredebit1~4（1=期初, 2=本期, 3=期末, 4=本年累计）借贷合计数；
3. quantitydebit1~8（期初/本期/本年累计/期末 借贷对）是否存在值；
4. 自动将原始返回与对比结果落盘至 samples/gl_tally_probe_<period>.json。

运行方式（在开发机 WSL ~/ironman-platform 目录执行）：
    cd api && uv run python ../scripts/probe_gl_tally.py --accbook <账簿编码> --period 2026-11
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.config import settings  # noqa: E402
from app.sync.ys_audit_catalog import (  # noqa: E402
    GL_LOCAL_BALANCE_MAPPING,
    GL_QUANTITY_BALANCE_MAPPING,
)
from app.sync.ys_gateway_client import YonSuiteClient  # noqa: E402


def _extract_rows(resp: dict[str, Any]) -> list[dict[str, Any]]:
    data = resp.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for k in ("recordList", "list", "rows", "data"):
            if isinstance(data.get(k), list):
                return [r for r in data[k] if isinstance(r, dict)]
    return []


def _to_dec(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    local_sums: dict[str, str] = {}
    for raw_key, semantic_name in GL_LOCAL_BALANCE_MAPPING.items():
        total = sum((_to_dec(r.get(raw_key)) for r in rows), Decimal("0"))
        local_sums[f"{raw_key} ({semantic_name})"] = f"{total:.2f}"
    qty_non_zero = {
        f"{raw_key} ({semantic_name})": sum(
            1 for r in rows if _to_dec(r.get(raw_key)) != Decimal("0")
        )
        for raw_key, semantic_name in GL_QUANTITY_BALANCE_MAPPING.items()
    }
    return {
        "row_count": len(rows),
        "sample_keys": sorted(rows[0].keys()) if rows else [],
        "local_balance_sums": local_sums,
        "quantity_non_zero_rows": qty_non_zero,
    }


async def main_async(args: argparse.Namespace) -> int:
    accbook = (args.accbook or settings.YS_AUDIT_DEFAULT_ACCBOOK_CODE or "").strip()
    if not accbook:
        print("错误：请通过 --accbook 或环境变量 YS_AUDIT_DEFAULT_ACCBOOK_CODE 指定账簿编码", file=sys.stderr)
        return 2

    period = args.period.strip()
    endpoint = (
        "/yonbip/fi/api/report/allAuxiliaryBalanceQuery"
        if args.auxiliary
        else "/yonbip/fi/ficloud/api/querySubjectBalance"
    )
    samples_dir = REPO_ROOT / (settings.YS_AUDIT_SAMPLES_DIR or "samples")
    samples_dir.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, Any] = {
        "endpoint": endpoint,
        "accbook": accbook,
        "period": period,
        "local_mapping_rule": GL_LOCAL_BALANCE_MAPPING,
        "quantity_mapping_rule": GL_QUANTITY_BALANCE_MAPPING,
        "runs": {},
    }

    async with YonSuiteClient() as client:
        for tally_val in (0, 1):
            payload = {
                "accbook": accbook,
                "period1": period,
                "period2": period,
                "tally": tally_val,
                "pageIndex": 1,
                "pageSize": args.page_size,
            }
            resp = await client.request_readonly("POST", endpoint, json_body=payload)
            rows = _extract_rows(resp)
            summary = _summarize_rows(rows)
            outputs["runs"][f"tally_{tally_val}"] = {
                "request": payload,
                "summary": summary,
                "sample_rows": rows[:5],
            }
            print(f"\n=== tally={tally_val} ({endpoint}) ===")
            print(f"  返回行数: {summary['row_count']}")
            for k, v in summary["local_balance_sums"].items():
                print(f"  {k:44s}: {v}")

    out_path = samples_dir / f"gl_tally_probe_{period}{'_aux' if args.auxiliary else ''}.json"
    out_path.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✅ 探针对比结果已落盘：{out_path.relative_to(REPO_ROOT)}")
    print("请核对 tally=0 与 tally=1 的本期/期末合计数差异后，再锁定 Phase 2 总账同步配置。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="总账科目余额 tally=0/1 实测探针")
    parser.add_argument("--accbook", help="账簿编码（默认读取 YS_AUDIT_DEFAULT_ACCBOOK_CODE）")
    parser.add_argument("--period", required=True, help="已知已结账会计期间，格式 YYYY-MM（如 2026-11）")
    parser.add_argument("--page-size", type=int, default=50, help="探针单页拉取条数（默认 50）")
    parser.add_argument("--auxiliary", action="store_true", help="改为探测 allAuxiliaryBalanceQuery")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
