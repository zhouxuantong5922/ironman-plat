"""MRP 巡检配置层：YonSuite 只读端点映射、白名单与通知分组。"""

from __future__ import annotations

from typing import Any

from app.core.config import settings

# 只读端点映射集中维护，便于租户 API 路径差异时统一调整。
# 所有路径均来自仓库 api/app/sync/ys_sync.py 中已对接的只读查询接口，严禁写回接口。
MRP_AUDIT_ENDPOINTS: dict[str, dict[str, Any]] = {
    "sales_order": {
        "path": "/iuap-api-gateway/yonbip/sd/voucherorder/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "sales_order",
    },
    "mfg_bom": {
        "path": "/iuap-api-gateway/yonbip/mfg/v1.0/bom/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "mfg_bom",
    },
    "planned_independent_demand": {
        # TODO(verify-tenant-api): 当前租户的「计划独立需求」由销售预测单接口承载
        # （raw_payload.transTypeName == "计划独立需求"）。若后续租户启用独立 MRP 需求接口，
        # 仅需在此替换路径与字段映射，规则与前端无需改动。
        "path": "/iuap-api-gateway/yonbip/MFC/api/salesForecast/list",
        "style": "paged",
        "verified": False,
        "unit_key": "mfg_sales_forecast",
        "filter": {"transTypeName": "计划独立需求"},
        "fixture_key": "mfg_sales_forecast",
    },
    "scm_apply": {
        "path": "/iuap-api-gateway/yonbip/scm/applyorder/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "scm_apply",
    },
    "scm_purchase_order": {
        "path": "/iuap-api-gateway/yonbip/scm/purchaseorder/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "scm_purchase_order",
    },
    "mfg_production_order": {
        "path": "/iuap-api-gateway/yonbip/mfg/productionorder/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "mfg_production_order",
    },
    "mfg_subcontract_order": {
        "path": "/iuap-api-gateway/yonbip/mfg/subcontractorder/list",
        "style": "paged",
        "verified": True,
        "fixture_key": "mfg_subcontract_order",
    },
}

RULE_GROUP_RECIPIENTS: dict[str, tuple[str, ...]] = {
    # 规则 -> 需要抄送的收件人分组
    "MISSING_BOM": ("engineering", "planning"),
    "CODE_MISMATCH": ("engineering", "planning"),
    "BOM_DIFF_CRITICAL": ("engineering", "planning", "purchasing"),
    "BOM_DIFF_INFO": ("engineering",),
}


def split_csv(raw: str) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def get_exempt_material_codes() -> set[str]:
    return {code.upper() for code in split_csv(settings.MRP_AUDIT_EXEMPT_MATERIAL_CODES)}


def get_exempt_categories() -> set[str]:
    return {c.lower() for c in split_csv(settings.MRP_AUDIT_EXEMPT_CATEGORIES)}


def get_project_code_regex() -> str:
    return settings.MRP_AUDIT_PROJECT_CODE_REGEX.strip() or r"^(IM|IN)[A-Z]\d{4}"


def get_cron_times() -> list[str]:
    times = split_csv(settings.MRP_AUDIT_CRON_TIMES)
    valid: list[str] = []
    for item in times:
        parts = item.split(":")
        if len(parts) != 2:
            continue
        try:
            hh, mm = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            valid.append(f"{hh:02d}:{mm:02d}")
    return valid or ["08:00", "21:30"]


def get_recipient_groups() -> dict[str, list[str]]:
    return {
        "engineering": split_csv(settings.MRP_AUDIT_RECIPIENTS_ENGINEERING),
        "planning": split_csv(settings.MRP_AUDIT_RECIPIENTS_PLANNING),
        "purchasing": split_csv(settings.MRP_AUDIT_RECIPIENTS_PURCHASING),
    }
