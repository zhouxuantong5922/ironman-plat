#!/usr/bin/env python3
"""YonSuite 34 接口增量过滤能力自动诊断脚本（只读、零写风险）。

适用项目：ironman-plat (api/app/sync/ys_sync.py)
核心用途：
1. 遍历 UNIT_API_CONFIG_MAP 全部 34 个 YonSuite 只读接口；
2. 严格遵守全局限流（默认 1.15s/请求，约 0.87 QPS）并关闭环境代理（trust_env=False，兼容 WSL2）；
3. 通过「无过滤基准 + 近 N 天过滤 + 2099 远期哨兵」三重校验，精准识别哪些接口真正支持
   simpleVOs(pubts) 增量过滤、哪些接口在静默忽略过滤条件并返回老数据；
4. 可选开启 --probe-alt-fields，对静默失效接口自动探测替代过滤字段（modifyTime / vouchdate / createTime / startTime）；
5. 输出终端汇总表 + Markdown 分级报告 + JSON 原始诊断结果。

用法示例：
    # 1. 离线预检（不发任何网络请求，确认 34 个接口清单与 .env 读取）
    python3 diagnose_ys_inc_filter.py --dry-run

    # 2. 全量实测（自动读取当前目录或上级目录 .env，默认 1.15s 间隔，约 90~120 秒完成）
    python3 diagnose_ys_inc_filter.py --env-file /path/to/ironman-plat/.env

    # 3. 仅测重点核心单据并自动探测替代过滤字段
    python3 diagnose_ys_inc_filter.py --units sales_order,scm_purchase_order,mfg_bom,fin_payment --probe-alt-fields
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:
    print("错误：缺少 httpx 依赖，请在 ironman-plat 的 api 目录下使用 `uv run python diagnose_ys_inc_filter.py` 或安装 `pip install httpx`。", file=sys.stderr)
    sys.exit(1)

FMT_DT = "%Y-%m-%d %H:%M:%S"
CST_TZ = timezone(timedelta(hours=8))
_TOKEN_RE = re.compile(r"(access_token=)[^&\s'\"\)]+", re.IGNORECASE)

# 与 ironman-plat/api/app/sync/ys_sync.py 完全对齐的 34 个业务单元
UNIT_DOMAIN_GROUP_MAP: dict[str, tuple[str, str]] = {
    "org_unit": ("org", "业务单元"),
    "org_dept": ("org", "部门档案"),
    "org_staff": ("org", "员工档案"),
    "org_role": ("org", "BIP 角色"),
    "master_project": ("master", "项目主档"),
    "master_material": ("master", "物料档案"),
    "master_customer": ("master", "客户档案"),
    "master_vendor": ("master", "供应商档案"),
    "master_warehouse": ("master", "仓库档案"),
    "sales_order": ("sales", "销售订单"),
    "sales_delivery": ("sales", "销售发货单"),
    "sales_out": ("sales", "销售出库单"),
    "sales_invoice": ("sales", "销售发票"),
    "scm_apply": ("scm", "请购单"),
    "scm_purchase_order": ("scm", "采购订单"),
    "scm_arrival": ("scm", "采购到货单"),
    "scm_pur_in": ("scm", "采购入库单"),
    "scm_material_out": ("scm", "材料出库单"),
    "scm_product_in": ("scm", "产品入库单"),
    "scm_current_stock": ("scm", "现存量"),
    "scm_pur_invoice": ("scm", "采购发票"),
    "mfg_bom": ("mfg", "BOM 清单"),
    "mfg_sales_forecast": ("mfg", "销售预测单"),
    "mfg_plan_order": ("mfg", "计划订单"),
    "mfg_production_order": ("mfg", "生产订单"),
    "mfg_subcontract_order": ("mfg", "委外订单"),
    "mfg_inspect_order": ("mfg", "质量检验单"),
    "fin_ar_event": ("fin", "应收事务"),
    "fin_collection": ("fin", "收款单"),
    "fin_ap_event": ("fin", "应付事务"),
    "fin_payment": ("fin", "付款单"),
    "fin_gl_voucher": ("fin", "总账凭证"),
    "fin_subject_balance": ("fin", "科目余额表"),
    "fin_inventory_cost": ("fin", "存货期间结存"),
}

UNIT_API_CONFIG_MAP: dict[str, dict[str, Any]] = {
    "org_unit": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/orgunit/querytree",
        "style": "empty",
    },
    "org_dept": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/admindept/tree",
        "style": "external_data",
    },
    "org_staff": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/staff/list",
        "style": "paged",
    },
    "org_role": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/role/getTenantRoles",
        "style": "tree_post",
        "extra_body": {"systemCode": "diwork"},
        "uses_tenant_id": True,
    },
    "master_project": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/basedoc/project/batchQueryDetail",
        "style": "paged",
    },
    "master_material": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/product/listproductbycondition",
        "style": "paged",
    },
    "master_customer": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/merchant/newlist",
        "style": "paged",
    },
    "master_vendor": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/vendor/queryByPage",
        "style": "page_pager",
    },
    "master_warehouse": {
        "path": "/iuap-api-gateway/yonbip/digitalModel/warehouse/batchQueryDetail",
        "style": "paged",
    },
    "sales_order": {
        "path": "/iuap-api-gateway/yonbip/sd/voucherorder/list",
        "style": "paged",
    },
    "sales_delivery": {
        "path": "/iuap-api-gateway/yonbip/sd/voucherdelivery/list",
        "style": "paged",
    },
    "sales_out": {
        "path": "/iuap-api-gateway/yonbip/scm/salesout/list",
        "style": "paged",
    },
    "sales_invoice": {
        "path": "/iuap-api-gateway/yonbip/sd/vouchersaleinvoice/list",
        "style": "paged",
    },
    "scm_apply": {
        "path": "/iuap-api-gateway/yonbip/scm/applyorder/list",
        "style": "paged",
    },
    "scm_purchase_order": {
        "path": "/iuap-api-gateway/yonbip/scm/purchaseorder/list",
        "style": "paged",
    },
    "scm_arrival": {
        "path": "/iuap-api-gateway/yonbip/scm/arrivalorder/list",
        "style": "paged",
    },
    "scm_pur_in": {
        "path": "/iuap-api-gateway/yonbip/scm/purinrecord/list",
        "style": "paged",
    },
    "scm_material_out": {
        "path": "/iuap-api-gateway/yonbip/scm/materialout/list",
        "style": "paged",
    },
    "scm_product_in": {
        "path": "/iuap-api-gateway/yonbip/scm/storeprorecord/list",
        "style": "paged",
    },
    "scm_current_stock": {
        "path": "/iuap-api-gateway/yonbip/scm/stock/QueryCurrentStocksByCondition",
        "style": "paged",
    },
    "scm_pur_invoice": {
        "path": "/iuap-api-gateway/yonbip/scm/purinvoice/list",
        "style": "paged",
    },
    "mfg_bom": {
        "path": "/iuap-api-gateway/yonbip/mfg/v1.0/bom/list",
        "style": "paged",
        "slice_backfill_by_month": True,
    },
    "mfg_sales_forecast": {
        "path": "/iuap-api-gateway/yonbip/MFC/api/salesForecast/list",
        "style": "paged",
    },
    "mfg_plan_order": {
        "path": "/iuap-api-gateway/yonbip/mfg/requirementsplanning/getPlanOrderList",
        "style": "data_paged",
        "default_org_id": "2346337077946220610",
    },
    "mfg_production_order": {
        "path": "/iuap-api-gateway/yonbip/mfg/productionorder/list",
        "style": "paged",
    },
    "mfg_subcontract_order": {
        "path": "/iuap-api-gateway/yonbip/mfg/subcontractorder/list",
        "style": "paged",
    },
    "mfg_inspect_order": {
        "path": "/iuap-api-gateway/yonbip/QMS_QIT/inspectorder/list",
        "style": "paged",
    },
    "fin_ar_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/arPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": True,
    },
    "fin_collection": {
        "path": "/iuap-api-gateway/yonbip/EFI/collection/list",
        "style": "paged",
    },
    "fin_ap_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/apPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": True,
    },
    "fin_payment": {
        "path": "/iuap-api-gateway/yonbip/EFI/payment/list",
        "style": "paged",
    },
    "fin_gl_voucher": {
        "path": "/iuap-api-gateway/yonbip/fi/ficloud/openapi/voucher/queryVouchers",
        "style": "voucher_pager",
        "accbook_code": "0001",
    },
    "fin_inventory_cost": {
        "path": "/iuap-api-gateway/yonbip/EFI/fieia/queryBalance",
        "style": "inventory_cost_upstream",
        "accentity": "2346337077946220610",
        "accbook": "2354504628299628544",
        "accpurpose": "2346330721421885729",
    },
    "fin_subject_balance": {
        "path": "/iuap-api-gateway/yonbip/fi/fipub/basedoc/querybd",
        "style": "paged",
    },
}


@dataclass
class ProbeResult:
    unit_key: str
    domain_group: str
    title: str
    style: str
    path: str
    tier: str  # A | B | C | D | ERROR | SKIP
    pubts_filter_effective: bool | None
    base_total: int | None = None
    recent_total: int | None = None
    future_sentinel_total: int | None = None
    sample_pubts: str = ""
    sample_date_fields: list[str] = field(default_factory=list)
    working_alt_filters: list[str] = field(default_factory=list)
    diagnosis: str = ""
    recommendation: str = ""
    error: str = ""
    elapsed_ms: int = 0


def redact(text: str | None) -> str:
    if not text:
        return ""
    return _TOKEN_RE.sub(r"\1***REDACTED***", str(text))


def load_dotenv_file(env_path: Path | None) -> Path | None:
    """轻量读取 .env 文件到 os.environ（不覆盖已存在的环境变量）。"""
    candidates: list[Path] = []
    if env_path is not None:
        candidates.append(env_path)
    else:
        cwd = Path.cwd()
        candidates.extend([cwd / ".env", cwd.parent / ".env", Path(__file__).resolve().parent / ".env"])
    for path in candidates:
        if path.is_file():
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
            return path
    return None


class RateLimiter:
    def __init__(self, min_interval: float) -> None:
        self.min_interval = max(0.2, float(min_interval))
        self._last_ts = 0.0

    async def wait(self) -> None:
        now = time.monotonic()
        if self._last_ts > 0:
            gap = now - self._last_ts
            if gap < self.min_interval:
                await asyncio.sleep(self.min_interval - gap)
        self._last_ts = time.monotonic()


def build_signature(app_key: str, app_secret: str, timestamp_ms: str) -> str:
    payload = f"appKey{app_key}timestamp{timestamp_ms}".encode("utf-8")
    digest = hmac.new(app_secret.encode("utf-8"), payload, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


async def fetch_access_token(
    client: httpx.AsyncClient,
    base_url: str,
    app_key: str,
    app_secret: str,
) -> str:
    ts = str(int(time.time() * 1000))
    sign = build_signature(app_key, app_secret, ts)
    url = f"{base_url.rstrip('/')}/iuap-api-auth/open-auth/selfAppAuth/getAccessToken"
    resp = await client.get(
        url,
        params={"appKey": app_key, "timestamp": ts, "signature": sign},
    )
    resp.raise_for_status()
    data = resp.json()
    token = (data.get("data") or {}).get("access_token")
    if not token:
        raise RuntimeError(f"获取 access_token 失败: {redact(json.dumps(data, ensure_ascii=False))}")
    return str(token)


async def post_with_retry(
    client: httpx.AsyncClient,
    limiter: RateLimiter,
    url: str,
    token: str,
    payload: dict[str, Any],
    max_retries: int = 3,
) -> dict[str, Any]:
    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        await limiter.wait()
        try:
            resp = await client.post(url, params={"access_token": token}, json=payload)
            retryable = resp.status_code == 429 or 500 <= resp.status_code < 600
            body: dict[str, Any] | None = None
            try:
                body = resp.json()
            except Exception:
                body = None
            if not retryable and isinstance(body, dict) and str(body.get("code") or "") == "310504":
                retryable = True
            if retryable and attempt < max_retries:
                backoff = min(2.0 * (2**attempt), 30.0)
                await asyncio.sleep(backoff)
                continue
            resp.raise_for_status()
            if not isinstance(body, dict):
                raise RuntimeError(f"非 JSON 响应 (HTTP {resp.status_code})")
            return body
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_err = exc
            if attempt < max_retries:
                await asyncio.sleep(min(2.0 * (2**attempt), 20.0))
                continue
            raise
    if last_err:
        raise last_err
    raise RuntimeError("请求重试耗尽")


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _flatten_tree(items: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def walk(arr: list[Any]) -> None:
        for node in arr:
            if not isinstance(node, dict):
                continue
            out.append(node)
            for child_key in ("children", "childList", "subList", "items"):
                sub = node.get(child_key)
                if isinstance(sub, list) and sub:
                    walk(sub)

    walk(items)
    return out


def extract_stats(body: dict[str, Any], style: str) -> tuple[int | None, list[dict[str, Any]], str]:
    """返回 (total_count, records, biz_error)。"""
    code = str(body.get("code") or "")
    if code and code not in ("200", "00000"):
        return None, [], f"[{code}] {redact(str(body.get('message') or 'unknown'))}"

    data = body.get("data")
    records: list[dict[str, Any]] = []
    total: int | None = None

    if isinstance(data, list):
        records = _flatten_tree(data) if style in ("empty", "external_data", "tree_post") else [
            x for x in data if isinstance(x, dict)
        ]
        total = len(records)
    elif isinstance(data, dict):
        for key in ("recordCount", "totalCount", "total"):
            val = _as_int(data.get(key))
            if val is not None:
                total = val
                break
        for key in ("recordList", "list", "rows", "content", "records", "details", "data"):
            cand = data.get(key)
            if isinstance(cand, list):
                records = (
                    _flatten_tree(cand)
                    if style in ("empty", "external_data", "tree_post")
                    else [x for x in cand if isinstance(x, dict)]
                )
                break
        if total is None and records:
            total = len(records)
    return total, records, ""


def detect_date_fields(records: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not records:
        return "", []
    first = records[0]
    if "header" in first and isinstance(first["header"], dict):
        first = first["header"]
    pubts_val = str(first.get("pubts") or "")[:32]
    date_keys: list[str] = []
    for k, v in first.items():
        kl = k.lower()
        if any(tok in kl for tok in ("pubts", "time", "date", "ts", "period")) and v not in (None, ""):
            date_keys.append(f"{k}={str(v)[:19]}")
    return pubts_val, date_keys[:6]


def build_base_payload(cfg: dict[str, Any], tenant_id: str, page_size: int) -> dict[str, Any]:
    style = str(cfg.get("style", "paged"))
    extra = dict(cfg.get("extra_body") or {})
    if cfg.get("uses_tenant_id") and tenant_id:
        extra["tenantId"] = tenant_id

    if style == "empty":
        return extra
    if style == "external_data":
        return {**extra, "externalData": {}}
    if style == "tree_post":
        return extra
    if style == "page_pager":
        return {**extra, "page": {"pageIndex": 1, "pageSize": page_size}}
    if style == "voucher_pager":
        return {
            **extra,
            "accbookCode": str(cfg.get("accbook_code") or "0001"),
            "pager": {"pageIndex": 1, "pageSize": page_size},
        }
    if style == "data_paged":
        now_d = datetime.now(CST_TZ).strftime("%Y-%m-%d")
        return {
            **extra,
            "data": {
                "orgId": str(cfg.get("default_org_id") or "2346337077946220610"),
                "startDate": "2024-01-01",
                "endDate": now_d,
                "pageIndex": 1,
                "pageSize": page_size,
            },
        }
    if style == "efi_paged":
        now_cst = datetime.now(CST_TZ).strftime("%Y-%m-%d 23:59:59")
        return {
            **extra,
            "pageIndex": 1,
            "pageSize": page_size,
            "pubts": f"2000-01-01 00:00:00~{now_cst}",
        }
    return {**extra, "pageIndex": 1, "pageSize": page_size}


def apply_filter(
    base_payload: dict[str, Any],
    style: str,
    cutoff_cst: str,
    now_cst: str,
) -> dict[str, Any]:
    p = json.loads(json.dumps(base_payload))
    if style in ("paged", "page_pager"):
        p["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cutoff_cst}]
    elif style == "efi_paged":
        p["pubts"] = f"{cutoff_cst}~{now_cst}"
    elif style == "data_paged":
        p["data"]["startDate"] = cutoff_cst[:10]
        p["data"]["endDate"] = now_cst[:10]
    return p


async def probe_alt_filters(
    client: httpx.AsyncClient,
    limiter: RateLimiter,
    url: str,
    token: str,
    base_payload: dict[str, Any],
    style: str,
    base_total: int,
    cutoff_cst: str,
    now_cst: str,
) -> list[str]:
    """对静默忽略 simpleVOs(pubts) 的接口，尝试探测替代过滤写法是否生效。"""
    if style not in ("paged", "page_pager") or base_total <= 0:
        return []
    candidates: list[tuple[str, dict[str, Any]]] = [
        ("simpleVOs.modifyTime", {"simpleVOs": [{"field": "modifyTime", "op": "egt", "value1": cutoff_cst}]}),
        ("simpleVOs.vouchdate", {"simpleVOs": [{"field": "vouchdate", "op": "egt", "value1": cutoff_cst[:10]}]}),
        ("simpleVOs.createTime", {"simpleVOs": [{"field": "createTime", "op": "egt", "value1": cutoff_cst}]}),
        ("top.pubts_range", {"pubts": f"{cutoff_cst}~{now_cst}"}),
        ("top.startTime_endTime", {"startTime": cutoff_cst, "endTime": now_cst}),
    ]
    working: list[str] = []
    for label, patch in candidates:
        p = json.loads(json.dumps(base_payload))
        p.update(patch)
        try:
            body = await post_with_retry(client, limiter, url, token, p, max_retries=1)
            tot, _, err = extract_stats(body, style)
            if not err and tot is not None and tot < base_total:
                working.append(f"{label}(->{tot})")
        except Exception:
            continue
    return working


async def diagnose_unit(
    client: httpx.AsyncClient,
    limiter: RateLimiter,
    base_url: str,
    token: str,
    tenant_id: str,
    unit_key: str,
    *,
    days: int,
    page_size: int,
    do_probe_alt: bool,
) -> ProbeResult:
    t0 = time.monotonic()
    domain_group, title = UNIT_DOMAIN_GROUP_MAP.get(unit_key, ("misc", unit_key))
    cfg = UNIT_API_CONFIG_MAP[unit_key]
    style = str(cfg.get("style", "paged"))
    path = str(cfg["path"])
    url = f"{base_url.rstrip('/')}{path}"

    if style == "inventory_cost_upstream":
        return ProbeResult(
            unit_key=unit_key,
            domain_group=domain_group,
            title=title,
            style=style,
            path=path,
            tier="D",
            pubts_filter_effective=False,
            diagnosis="依赖本地 scm_current_stock 批次联动查询，非独立分页接口（已跳过独立探测）",
            recommendation="保持 D 类：每日低峰按现存量快照联动刷新",
        )

    now_dt = datetime.now(CST_TZ)
    now_cst = now_dt.strftime(FMT_DT)
    cutoff_cst = (now_dt - timedelta(days=days)).strftime(FMT_DT)
    future_cst = "2099-01-01 00:00:00"
    future_end_cst = "2099-12-31 23:59:59"

    base_payload = build_base_payload(cfg, tenant_id, page_size)

    try:
        # 1) 无过滤基准查询
        base_body = await post_with_retry(client, limiter, url, token, base_payload)
        base_total, base_records, base_err = extract_stats(base_body, style)
        if base_err:
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="ERROR",
                pubts_filter_effective=None,
                error=base_err,
                diagnosis=f"基准查询返回业务错误：{base_err}",
                recommendation="检查应用授权、租户参数或网关路径是否变更",
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        sample_pubts, date_fields = detect_date_fields(base_records)

        # 树形 / 小表全量快照直接归入 D 类
        if style in ("empty", "external_data", "tree_post"):
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="D",
                pubts_filter_effective=False,
                base_total=base_total,
                sample_pubts=sample_pubts,
                sample_date_fields=date_fields,
                diagnosis=f"树形/无分页快照接口，共返回 {base_total} 条",
                recommendation="归入 D 类：每日低峰全量覆盖 1~2 次，不走增量游标",
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        # 总账凭证归入 C 类
        if style == "voucher_pager":
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="C",
                pubts_filter_effective=False,
                base_total=base_total,
                sample_pubts=sample_pubts,
                sample_date_fields=date_fields,
                diagnosis=f"voucher_pager 风格当前未传期间过滤，基准总量 {base_total} 条",
                recommendation="归入 C 类：改为按当前/上月会计期间（periodStart/periodEnd）增量拉取",
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        # 2) 近 N 天过滤探测
        recent_payload = apply_filter(base_payload, style, cutoff_cst, now_cst)
        recent_body = await post_with_retry(client, limiter, url, token, recent_payload)
        recent_total, _, recent_err = extract_stats(recent_body, style)
        if recent_err:
            # 带过滤条件直接报错，说明该接口不接受此过滤参数
            alts = (
                await probe_alt_filters(
                    client, limiter, url, token, base_payload, style, base_total or 0, cutoff_cst, now_cst
                )
                if do_probe_alt
                else []
            )
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="B",
                pubts_filter_effective=False,
                base_total=base_total,
                sample_pubts=sample_pubts,
                sample_date_fields=date_fields,
                working_alt_filters=alts,
                diagnosis=f"带 pubts 过滤参数被网关拒收：{recent_err}",
                recommendation=(
                    f"归入 B 类：改用已测通替代过滤 {', '.join(alts)}"
                    if alts
                    else "归入 B 类：移除 simpleVOs(pubts)，改为日期字段窗口或低峰全量"
                ),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        # 3) 判定是否真正生效；若 base_total == recent_total 且 > 0，补发 2099 远期哨兵确认
        future_total: int | None = None
        if base_total == 0:
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="D",
                pubts_filter_effective=None,
                base_total=0,
                recent_total=recent_total,
                diagnosis="远端当前总量为 0，无法验证过滤缩小效果",
                recommendation="暂归入 D 类，待业务产生数据后复测",
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        if base_total is not None and recent_total is not None and recent_total < base_total:
            tier = "A" if style in ("paged", "page_pager", "efi_paged") else "B"
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier=tier,
                pubts_filter_effective=(tier == "A"),
                base_total=base_total,
                recent_total=recent_total,
                sample_pubts=sample_pubts,
                sample_date_fields=date_fields,
                diagnosis=f"过滤明确生效：总量 {base_total} -> 近 {days} 天 {recent_total}",
                recommendation=(
                    "归入 A 类：纳入白天 P0/P1 快通道，按 MAX(pubts) 推进游标"
                    if tier == "A"
                    else "归入 B 类：按日期窗口拉取近 7 天活跃数据"
                ),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        # 数量相等或无法对比时，使用 2099 远期哨兵做最终裁决
        future_payload = apply_filter(base_payload, style, future_cst, future_end_cst)
        future_body = await post_with_retry(client, limiter, url, token, future_payload)
        future_total, future_records, future_err = extract_stats(future_body, style)

        if not future_err and (future_total == 0 or (future_total is None and len(future_records) == 0)):
            return ProbeResult(
                unit_key=unit_key,
                domain_group=domain_group,
                title=title,
                style=style,
                path=path,
                tier="A",
                pubts_filter_effective=True,
                base_total=base_total,
                recent_total=recent_total,
                future_sentinel_total=0,
                sample_pubts=sample_pubts,
                sample_date_fields=date_fields,
                diagnosis=f"2099 哨兵返回 0 条（过滤有效，只是当前 {base_total} 条均落在近 {days} 天内）",
                recommendation="归入 A 类：纳入白天快通道，按 MAX(pubts) 推进游标",
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

        # 2099 哨兵仍然返回非 0 数据 -> 100% 证实静默忽略过滤条件！
        alts = (
            await probe_alt_filters(
                client, limiter, url, token, base_payload, style, base_total or 0, cutoff_cst, now_cst
            )
            if do_probe_alt
            else []
        )
        return ProbeResult(
            unit_key=unit_key,
            domain_group=domain_group,
            title=title,
            style=style,
            path=path,
            tier="B",
            pubts_filter_effective=False,
            base_total=base_total,
            recent_total=recent_total,
            future_sentinel_total=future_total,
            sample_pubts=sample_pubts,
            sample_date_fields=date_fields,
            working_alt_filters=alts,
            diagnosis=(
                f"【静默失效】总量={base_total}，近{days}天={recent_total}，2099哨兵仍返回={future_total}！"
                "网关忽略了 simpleVOs(pubts)，导致增量一直在重拉老数据"
            ),
            recommendation=(
                f"归入 B 类：立即改用已测通替代过滤 {', '.join(alts)}"
                if alts
                else "归入 B 类：停止传 simpleVOs(pubts)，改用日期字段过滤 / 倒序排序 / 夜间低峰全量"
            ),
            elapsed_ms=int((time.monotonic() - t0) * 1000),
        )
    except Exception as exc:
        return ProbeResult(
            unit_key=unit_key,
            domain_group=domain_group,
            title=title,
            style=style,
            path=path,
            tier="ERROR",
            pubts_filter_effective=None,
            error=redact(str(exc)),
            diagnosis=f"请求异常：{redact(str(exc))}",
            recommendation="检查网络连通性、超时时间或网关权限",
            elapsed_ms=int((time.monotonic() - t0) * 1000),
        )


def render_markdown_report(results: list[ProbeResult], meta: dict[str, Any]) -> str:
    counts = {"A": 0, "B": 0, "C": 0, "D": 0, "ERROR": 0}
    for r in results:
        counts[r.tier] = counts.get(r.tier, 0) + 1

    lines = [
        "# YonSuite 34 接口增量过滤能力分级诊断报告",
        "",
        f"- **生成时间（北京时间）**：{meta['generated_at_cst']}",
        f"- **网关地址**：`{meta['base_url']}`",
        f"- **探测窗口**：近 `{meta['days']}` 天（+ `2099-01-01` 远期哨兵防误判）",
        f"- **限流间隔**：`{meta['interval']}s` / 请求（`trust_env=False`）",
        "",
        "## 一、分级统计总览",
        "",
        "| 分级 | 含义 | 接口数 | 建议同步策略 |",
        "| :--- | :--- | :---: | :--- |",
        f"| **A 类** | `pubts` 增量过滤真生效 | **{counts['A']}** | 白天 P0/P1 快通道（近 72h 热增量，按 `MAX(pubts)` 推水位） |",
        f"| **B 类** | `simpleVOs(pubts)` 静默失效或仅支持业务日期 | **{counts['B']}** | 严禁继续套用 `simpleVOs(pubts)`，改用替代过滤字段或滑动日期窗口 |",
        f"| **C 类** | 会计期间/特殊分页（如总账凭证） | **{counts['C']}** | 仅拉取当月及上月会计期间 |",
        f"| **D 类** | 树形/小表快照或上游联动快照 | **{counts['D']}** | 每日低峰全量覆盖 1~2 次 |",
        f"| **ERROR** | 权限/网络/网关异常 | **{counts['ERROR']}** | 先修复授权或参数再纳入调度 |",
        "",
        "## 二、全量接口明细",
        "",
        "| 分级 | 单元 Key | 名称 | 风格 | 基准总量 | 近窗口量 | 2099 哨兵 | 替代过滤 | 诊断结论 |",
        "| :---: | :--- | :--- | :--- | ---: | ---: | ---: | :--- | :--- |",
    ]
    for r in sorted(results, key=lambda x: (x.tier, x.domain_group, x.unit_key)):
        b = "-" if r.base_total is None else str(r.base_total)
        rc = "-" if r.recent_total is None else str(r.recent_total)
        ft = "-" if r.future_sentinel_total is None else str(r.future_sentinel_total)
        alt = ", ".join(r.working_alt_filters) if r.working_alt_filters else "-"
        diag = r.diagnosis.replace("|", "\\|")
        lines.append(
            f"| **{r.tier}** | `{r.unit_key}` | {r.title} | `{r.style}` | {b} | {rc} | {ft} | {alt} | {diag} |"
        )

    silent_list = [r for r in results if r.tier == "B"]
    if silent_list:
        lines.extend(["", "## 三、高危清单：静默失效 / 需改造接口（B 类）", ""])
        for r in silent_list:
            fields_str = ", ".join(r.sample_date_fields) if r.sample_date_fields else "未检出"
            lines.append(f"- **`{r.unit_key}`（{r.title}）**：{r.diagnosis}")
            lines.append(f"  - 样本时间字段：`{fields_str}`")
            lines.append(f"  - 改造建议：{r.recommendation}")

    return "\n".join(lines) + "\n"


def print_terminal_summary(results: list[ProbeResult]) -> None:
    header = f"{'Tier':<6} {'Unit Key':<24} {'Style':<15} {'Base':>8} {'Recent':>8} {'2099':>8}  Diagnosis"
    print("\n" + "=" * len(header))
    print(header)
    print("-" * len(header))
    for r in sorted(results, key=lambda x: (x.tier, x.domain_group, x.unit_key)):
        b = "-" if r.base_total is None else str(r.base_total)
        rc = "-" if r.recent_total is None else str(r.recent_total)
        ft = "-" if r.future_sentinel_total is None else str(r.future_sentinel_total)
        print(f"{r.tier:<6} {r.unit_key:<24} {r.style:<15} {b:>8} {rc:>8} {ft:>8}  {r.diagnosis}")
    print("=" * len(header))


async def async_main(args: argparse.Namespace) -> int:
    loaded_env = load_dotenv_file(Path(args.env_file) if args.env_file else None)
    base_url = args.base_url or os.getenv("YS_BASE_URL", "")
    app_key = args.app_key or os.getenv("YS_APP_KEY", "")
    app_secret = args.app_secret or os.getenv("YS_APP_SECRET", "")
    tenant_id = args.tenant_id or os.getenv("YS_TENANT_ID", "")

    if args.units:
        target_units = [u.strip() for u in args.units.split(",") if u.strip()]
        invalid = [u for u in target_units if u not in UNIT_API_CONFIG_MAP]
        if invalid:
            print(f"错误：未知单元 Key：{', '.join(invalid)}", file=sys.stderr)
            return 2
    else:
        target_units = list(UNIT_API_CONFIG_MAP.keys())

    print(f"[INFO] 配置文件：{loaded_env or '环境变量/命令行'}")
    print(f"[INFO] 待检测接口数：{len(target_units)} / 34，探测窗口：近 {args.days} 天，限流间隔：{args.interval}s")

    if args.dry_run:
        print("\n[DRY-RUN] 离线预检模式，以下为计划检测的接口清单（未发起任何外网请求）：")
        for idx, uk in enumerate(target_units, 1):
            cfg = UNIT_API_CONFIG_MAP[uk]
            grp, title = UNIT_DOMAIN_GROUP_MAP[uk]
            print(f"  {idx:02d}. [{grp:<6}] {uk:<24} ({title:<8}) style={cfg['style']:<23} {cfg['path']}")
        return 0

    if not (base_url and app_key and app_secret):
        print(
            "错误：缺少 YS_BASE_URL / YS_APP_KEY / YS_APP_SECRET，请通过 --env-file 或环境变量提供。",
            file=sys.stderr,
        )
        return 2

    limiter = RateLimiter(args.interval)
    results: list[ProbeResult] = []

    async with httpx.AsyncClient(timeout=args.timeout, trust_env=False) as client:
        print(f"[INFO] 正在向 {base_url} 获取只读 access_token ...")
        token = await fetch_access_token(client, base_url, app_key, app_secret)
        print("[INFO] Token 获取成功，开始逐个接口限速探测（只读查询）...\n")

        for idx, uk in enumerate(target_units, 1):
            print(f"  ({idx:02d}/{len(target_units):02d}) 探测 {uk} ...", end="", flush=True)
            res = await diagnose_unit(
                client,
                limiter,
                base_url,
                token,
                tenant_id,
                uk,
                days=args.days,
                page_size=args.page_size,
                do_probe_alt=args.probe_alt_fields,
            )
            results.append(res)
            print(f" [{res.tier}] base={res.base_total} recent={res.recent_total} ({res.elapsed_ms}ms)")

    print_terminal_summary(results)

    meta = {
        "generated_at_cst": datetime.now(CST_TZ).strftime(FMT_DT),
        "base_url": base_url,
        "days": args.days,
        "interval": args.interval,
        "total_units": len(results),
    }
    md_path = Path(args.output_md)
    json_path = Path(args.output_json)
    md_path.write_text(render_markdown_report(results, meta), encoding="utf-8")
    json_path.write_text(
        json.dumps({"meta": meta, "results": [asdict(r) for r in results]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[DONE] Markdown 报告已保存：{md_path.resolve()}")
    print(f"[DONE] JSON 原始结果已保存：{json_path.resolve()}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="YonSuite 34 接口 simpleVOs(pubts) 增量过滤能力自动诊断工具"
    )
    parser.add_argument("--env-file", default="", help="指定 ironman-plat 的 .env 文件路径")
    parser.add_argument("--base-url", default="", help="覆盖 YS_BASE_URL")
    parser.add_argument("--app-key", default="", help="覆盖 YS_APP_KEY")
    parser.add_argument("--app-secret", default="", help="覆盖 YS_APP_SECRET")
    parser.add_argument("--tenant-id", default="", help="覆盖 YS_TENANT_ID")
    parser.add_argument("--units", default="", help="逗号分隔仅探测指定单元，例如 sales_order,mfg_bom")
    parser.add_argument("--days", type=int, default=3, help="增量过滤探测回看天数（默认 3 天）")
    parser.add_argument("--page-size", type=int, default=5, help="单次探测拉取条数（默认 5 条，最小化开销）")
    parser.add_argument("--interval", type=float, default=1.15, help="请求最小间隔秒数（默认 1.15s，保护 1 QPS）")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP 超时秒数（默认 30s）")
    parser.add_argument(
        "--probe-alt-fields",
        action="store_true",
        help="对静默忽略 simpleVOs(pubts) 的接口，自动探测 modifyTime/vouchdate/createTime/startTime",
    )
    parser.add_argument("--output-md", default="ys_inc_filter_report.md", help="输出 Markdown 报告路径")
    parser.add_argument("--output-json", default="ys_inc_filter_report.json", help="输出 JSON 报告路径")
    parser.add_argument("--dry-run", action="store_true", help="离线预检模式，不发送外网请求")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(async_main(parse_args())))