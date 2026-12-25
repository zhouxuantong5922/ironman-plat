#!/usr/bin/env python3
"""Phase 1 真实字段探针：拉取任意用友只读 API 的 1 页真实 JSON 样本并自动推断 PG16 字段类型。

严禁在未看到租户真实返回 JSON 前凭空假设 API 响应字段名。
运行方式（在开发机 WSL ~/ironman-platform 目录执行）：
    cd api && uv run python ../scripts/probe_endpoints.py --list
    cd api && uv run python ../scripts/probe_endpoints.py --key gl_subject_balance,inv_close_status
    cd api && uv run python ../scripts/probe_endpoints.py --path /yonbip/fi/fa/fixedasset/list --method POST --body '{"pageIndex":1,"pageSize":5}'
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# 允许直接从仓库根目录或 api/ 目录运行
REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.config import settings  # noqa: E402
from app.sync.ys_audit_catalog import AUDIT_ENDPOINT_CATALOG, CATALOG_BY_KEY  # noqa: E402
from app.sync.ys_gateway_client import YonSuiteClient, assert_readonly_path  # noqa: E402

_ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def infer_pg_type(values: list[Any]) -> str:
    non_null = [v for v in values if v is not None and v != ""]
    if not non_null:
        return "TEXT"
    if all(isinstance(v, bool) for v in non_null):
        return "BOOLEAN"
    if all(isinstance(v, int) and not isinstance(v, bool) for v in non_null):
        return "BIGINT"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
        return "NUMERIC(18,4)"
    if any(isinstance(v, (dict, list)) for v in non_null):
        return "JSONB"
    str_vals = [str(v).strip() for v in non_null]
    if all(_ISO_TS_RE.match(s) for s in str_vals):
        return "TIMESTAMP"
    if all(_ISO_DATE_RE.match(s) for s in str_vals):
        return "DATE"
    return "TEXT"


def extract_records(payload: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    data = payload.get("data")
    if isinstance(data, list):
        return "data", [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("recordList", "list", "rows", "items", "data", "result"):
            val = data.get(key)
            if isinstance(val, list):
                return f"data.{key}", [r for r in val if isinstance(r, dict)]
        return "data(object)", [data]
    return "unknown", []


def summarize_schema(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    col_values: dict[str, list[Any]] = {}
    for rec in records:
        for k, v in rec.items():
            col_values.setdefault(str(k), []).append(v)
    summary: dict[str, dict[str, Any]] = {}
    for k in sorted(col_values):
        vals = col_values[k]
        sample_val = next((v for v in vals if v is not None and v != ""), None)
        summary[k] = {
            "inferred_pg_type": infer_pg_type(vals),
            "non_null_count": sum(1 for v in vals if v is not None and v != ""),
            "sample": sample_val if not isinstance(sample_val, (dict, list)) else f"<{type(sample_val).__name__}>",
        }
    return summary


async def probe_one(
    client: YonSuiteClient,
    *,
    key: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
    params: dict[str, Any] | None,
    samples_dir: Path,
) -> dict[str, Any]:
    clean_path = assert_readonly_path(path)
    started = datetime.now().isoformat(timespec="seconds")
    try:
        resp = await client.request_readonly(
            method,
            clean_path,
            params=params,
            json_body=body if method.upper() == "POST" else None,
        )
        envelope, records = extract_records(resp)
        inferred = summarize_schema(records)
        out_file = samples_dir / f"{key}.json"
        out_file.write_text(
            json.dumps(
                {
                    "meta": {
                        "key": key,
                        "method": method.upper(),
                        "path": clean_path,
                        "probed_at": started,
                        "envelope": envelope,
                        "record_count": len(records),
                    },
                    "inferred_columns": inferred,
                    "raw_response": resp,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return {
            "key": key,
            "path": clean_path,
            "ok": True,
            "envelope": envelope,
            "record_count": len(records),
            "column_count": len(inferred),
            "sample_file": str(out_file.relative_to(REPO_ROOT)),
        }
    except Exception as exc:
        return {
            "key": key,
            "path": clean_path,
            "ok": False,
            "error": str(exc),
        }


def print_catalog() -> None:
    print(f"{'KEY':28s} {'LAYER':12s} {'EXIST':6s} {'METHOD':6s} {'PATH'}")
    print("-" * 105)
    for spec in AUDIT_ENDPOINT_CATALOG:
        exist = "YES" if spec.already_in_ironman else "NEW"
        print(f"{spec.key:28s} {spec.sync_layer:12s} {exist:6s} {spec.method:6s} {spec.path}")


async def main_async(args: argparse.Namespace) -> int:
    if args.list:
        print_catalog()
        return 0

    samples_dir = REPO_ROOT / (args.out_dir or settings.YS_AUDIT_SAMPLES_DIR or "samples")
    samples_dir.mkdir(parents=True, exist_ok=True)

    targets: list[tuple[str, str, str, dict[str, Any] | None, dict[str, Any] | None]] = []
    if args.path:
        body = json.loads(args.body) if args.body else {"pageIndex": 1, "pageSize": 5}
        params = json.loads(args.params) if args.params else None
        key = args.name or re.sub(r"[^a-zA-Z0-9_]+", "_", args.path.strip("/")).lower()[:48]
        targets.append((key, args.method, args.path, body, params))
    else:
        selected = list(AUDIT_ENDPOINT_CATALOG)
        if args.key:
            wanted = {k.strip() for k in args.key.split(",") if k.strip()}
            unknown = wanted - set(CATALOG_BY_KEY)
            if unknown:
                print(f"错误：未知目录 key: {sorted(unknown)}", file=sys.stderr)
                return 2
            selected = [CATALOG_BY_KEY[k] for k in wanted]
        elif args.group:
            wanted_groups = {g.strip() for g in args.group.split(",") if g.strip()}
            selected = [s for s in selected if s.module_group in wanted_groups]
        elif args.new_only:
            selected = [s for s in selected if not s.already_in_ironman]

        for spec in selected:
            targets.append((spec.key, spec.method, spec.path, dict(spec.default_payload), None))

    if not targets:
        print("没有匹配的探测目标，请使用 --list 查看可用目录。", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    async with YonSuiteClient() as client:
        for key, method, path, body, params in targets:
            res = await probe_one(
                client,
                key=key,
                method=method,
                path=path,
                body=body,
                params=params,
                samples_dir=samples_dir,
            )
            results.append(res)
            status_tag = "OK" if res["ok"] else "FAIL"
            detail = (
                f"rows={res['record_count']} cols={res['column_count']} -> {res['sample_file']}"
                if res["ok"]
                else res["error"]
            )
            print(f"[{status_tag}] {key:28s} {detail}")

    report_file = samples_dir / "_probe_report.json"
    report_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    ok_cnt = sum(1 for r in results if r["ok"])
    print(f"\n探测完成：{ok_cnt}/{len(results)} 成功，汇总已写入 {report_file.relative_to(REPO_ROOT)}")
    return 0 if ok_cnt == len(results) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="YonSuite 只读 API 真实字段探针")
    parser.add_argument("--list", action="store_true", help="列出预置目录及现有同步覆盖状态")
    parser.add_argument("--key", help="逗号分隔的目录 key（如 gl_subject_balance,inv_close_status）")
    parser.add_argument("--group", help="按模块分组探测（如 l3_gl,l3_fixed_asset,l2_project）")
    parser.add_argument("--new-only", action="store_true", help="仅探测尚未接入 ironman-plat 的新接口")
    parser.add_argument("--path", help="自定义任意 /yonbip/... 只读接口路径")
    parser.add_argument("--name", help="自定义落盘样本文件名（配合 --path 使用）")
    parser.add_argument("--method", default="POST", choices=["GET", "POST"], help="HTTP 方法")
    parser.add_argument("--body", help="POST JSON 请求体字符串")
    parser.add_argument("--params", help="URL Query 参数 JSON 字符串")
    parser.add_argument("--out-dir", help="样本落盘目录（默认 samples/）")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
