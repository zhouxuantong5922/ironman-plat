"""通用数据同步表依赖注册表（Table Sync Registry）。

统一声明各同步单元的分类、上下游锚点、关联键、冻结条件与对账规则；
同步引擎、对账服务与前端监控页均从本注册表读取元数据，避免硬编码单一业务表。
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SyncCategory = Literal["anchor", "anchor_driven", "master_data", "ledger", "legacy"]
_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_]+$")


class JoinKeyMapping(BaseModel):
    upstream_unit: str | None = None
    upstream_field: str
    target_field: str
    normalize: Literal["string", "trim_upper"] = "trim_upper"


class KeyExtractRule(BaseModel):
    fields: list[str]
    separator: str = "|"
    normalize: Literal["string", "trim_upper"] = "trim_upper"


class TerminalCondition(BaseModel):
    field: str
    values: list[str]


class FreezeCondition(BaseModel):
    type: Literal["all_upstream_terminal"] = "all_upstream_terminal"
    upstream_unit: str
    join_fields: list[str] = Field(default_factory=lambda: ["productId", "productCode"])
    join_by_anchor_key: bool = True
    terminal_when: list[TerminalCondition] = Field(default_factory=list)
    require_all_related: bool = True


class ReconcileRule(BaseModel):
    enabled: bool = False
    categories: list[Literal["orphan", "deleted_remote", "duplicate"]] = Field(
        default_factory=lambda: ["orphan", "deleted_remote", "duplicate"]
    )
    orphan_rule: Literal["no_active_anchor"] = "no_active_anchor"
    duplicate_keep: Literal["latest_pubts", "latest_synced_at"] = "latest_pubts"
    remote_key_fields: list[str] = Field(default_factory=list)
    remote_check_batch_size: int = 50
    remote_check_page_size: int = 500
    default_action: Literal["soft_delete", "purge"] = "soft_delete"
    purge_days_default: int = 7
    allow_purge: bool = True


class DisplayMeta(BaseModel):
    group_label: str = ""
    dependency_hint: str = ""


class TableSyncMeta(BaseModel):
    unit_key: str
    title: str = ""
    domain_group: str = ""
    sync_category: SyncCategory = "master_data"
    upstream_anchor_table: str | None = None
    join_key_mapping: list[JoinKeyMapping] = Field(default_factory=list)
    anchor_filter_enabled: bool = False
    anchor_key_extract: KeyExtractRule | None = None
    business_key_extract: KeyExtractRule | None = None
    freeze_condition: FreezeCondition | None = None
    reconcile: ReconcileRule = Field(default_factory=ReconcileRule)
    display: DisplayMeta = Field(default_factory=DisplayMeta)


_ANCHOR_UNITS = {"sales_order", "scm_purchase_order"}
_ANCHOR_DRIVEN_UNITS = {
    "mfg_bom",
    "mfg_production_order",
    "mfg_subcontract_order",
    "mfg_plan_order",
    "mfg_sales_forecast",
    "mfg_inspect_order",
    "sales_delivery",
    "sales_out",
    "sales_invoice",
    "scm_apply",
    "scm_arrival",
    "scm_pur_in",
    "scm_material_out",
    "scm_product_in",
    "scm_pur_invoice",
}
_LEDGER_PREFIXES = ("fin_",)
_LEGACY_UNITS = {"sales_contracts", "purchase_orders", "cost_ledgers"}

_OVERRIDES: dict[str, TableSyncMeta] = {
    "sales_order": TableSyncMeta(
        unit_key="sales_order",
        title="销售订单",
        domain_group="sales",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["orderId", "orderDetailId"]),
        display=DisplayMeta(
            group_label="核心锚点表",
            dependency_hint="销售订单明细作为 BOM 等下游表的有效锚点",
        ),
    ),
    "scm_purchase_order": TableSyncMeta(
        unit_key="scm_purchase_order",
        title="采购订单",
        domain_group="scm",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["id", "purchaseOrders_id"]),
        display=DisplayMeta(
            group_label="核心锚点表",
            dependency_hint="采购订单明细作为到货/入库/发票等下游表的锚点",
        ),
    ),
    "mfg_bom": TableSyncMeta(
        unit_key="mfg_bom",
        title="物料清单 (BOM)",
        domain_group="mfg",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        join_key_mapping=[
            JoinKeyMapping(
                upstream_unit="sales_order",
                upstream_field="productId",
                target_field="productId",
            ),
            JoinKeyMapping(
                upstream_unit="sales_order",
                upstream_field="productCode",
                target_field="productCode",
            ),
        ],
        anchor_filter_enabled=True,
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(
            fields=["bomId", "versionCode", "bomComponent_productCode"]
        ),
        freeze_condition=FreezeCondition(
            type="all_upstream_terminal",
            upstream_unit="sales_order",
            join_fields=["productId", "productCode"],
            join_by_anchor_key=True,
            terminal_when=[TerminalCondition(field="statusCode", values=["ENDORDER"])],
            require_all_related=True,
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["orphan", "deleted_remote", "duplicate"],
            orphan_rule="no_active_anchor",
            duplicate_keep="latest_pubts",
            remote_key_fields=["bomId", "versionCode", "bomComponent_productCode"],
            remote_check_batch_size=50,
            remote_check_page_size=500,
            default_action="soft_delete",
            purge_days_default=7,
            allow_purge=True,
        ),
        display=DisplayMeta(
            group_label="锚点驱动表（依赖销售订单）",
            dependency_hint="sales_order.productId/productCode → mfg_bom.productId/productCode",
        ),
    ),
}


def _default_meta(unit_key: str) -> TableSyncMeta:
    if unit_key in _LEGACY_UNITS:
        category: SyncCategory = "legacy"
    elif unit_key in _ANCHOR_UNITS:
        category = "anchor"
    elif unit_key in _ANCHOR_DRIVEN_UNITS:
        category = "anchor_driven"
    elif unit_key.startswith(_LEDGER_PREFIXES):
        category = "ledger"
    else:
        category = "master_data"
    return TableSyncMeta(
        unit_key=unit_key,
        domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
        sync_category=category,
    )


def get_table_meta(unit_key: str) -> TableSyncMeta:
    override = _OVERRIDES.get(unit_key)
    if override is not None:
        return override.model_copy(deep=True)
    return _default_meta(unit_key)


def _normalize_value(value: Any, normalize: str) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    s = str(value).strip()
    return s.upper() if normalize == "trim_upper" else s


def extract_key_from_payload(
    rule: KeyExtractRule | None, payload: dict[str, Any] | None
) -> str | None:
    if rule is None or not isinstance(payload, dict):
        return None
    parts = [_normalize_value(payload.get(field), rule.normalize) for field in rule.fields]
    if not any(parts):
        return None
    return rule.separator.join(parts)


def compute_record_keys(
    unit_key: str, payload: dict[str, Any] | None
) -> tuple[str | None, str | None]:
    """返回 (biz_key, anchor_key)，用于同步落库与对账去重/锚点关联。"""
    meta = get_table_meta(unit_key)
    biz_key = extract_key_from_payload(meta.business_key_extract, payload)
    anchor_key = extract_key_from_payload(meta.anchor_key_extract, payload)
    return biz_key, anchor_key


def _json_field_sql(field: str, alias: str = "j") -> str:
    if not _KEY_SEGMENT_RE.match(field):
        raise ValueError(f"非法注册表字段名: {field}")
    return f"({alias} ->> '{field}')"


def _key_expr_sql(rule: KeyExtractRule | None, alias: str = "j") -> str | None:
    if rule is None or not rule.fields:
        return None
    parts: list[str] = []
    for field in rule.fields:
        raw = _json_field_sql(field, alias)
        if rule.normalize == "trim_upper":
            raw = f"UPPER(TRIM(COALESCE({raw}, '')))"
        else:
            raw = f"TRIM(COALESCE({raw}, ''))"
        parts.append(raw)
    return f"NULLIF(CONCAT_WS('{rule.separator}', {', '.join(parts)}), '')"


async def ensure_keys_backfilled(db: AsyncSession, unit_key: str) -> int:
    """为历史存量记录按注册表规则回填 biz_key / anchor_key（仅填充空值，幂等）。"""
    if not unit_key:
        return 0
    meta = get_table_meta(unit_key)
    biz_expr = _key_expr_sql(meta.business_key_extract)
    anchor_expr = _key_expr_sql(meta.anchor_key_extract)
    if biz_expr is None and anchor_expr is None:
        return 0
    missing_clause = " OR ".join(
        part
        for part in (
            "r.biz_key IS NULL" if biz_expr is not None else "",
            "r.anchor_key IS NULL" if anchor_expr is not None else "",
        )
        if part
    )
    set_parts: list[str] = []
    if biz_expr is not None:
        set_parts.append(f"biz_key = COALESCE(r.biz_key, {biz_expr})")
    if anchor_expr is not None:
        set_parts.append(f"anchor_key = COALESCE(r.anchor_key, {anchor_expr})")
    res = await db.execute(
        text(
            f"""
            UPDATE sync_ys_records r
            SET {', '.join(set_parts)}
            FROM (
                SELECT id, raw_payload::jsonb AS j
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND raw_payload IS NOT NULL
                  AND raw_payload ~ '^\\s*\\{{'
                  AND ({missing_clause.replace('r.', '')})
            ) p
            WHERE r.id = p.id
              AND r.unit_key = :unit_key
              AND ({missing_clause})
            """
        ),
        {"unit_key": unit_key},
    )
    return int(res.rowcount or 0)


def registry_snapshot() -> list[dict[str, Any]]:
    from app.sync.ys_sync import UNIT_DOMAIN_GROUP_MAP

    items: list[dict[str, Any]] = []
    for unit_key in sorted(set(UNIT_DOMAIN_GROUP_MAP) | set(_OVERRIDES)):
        meta = get_table_meta(unit_key)
        items.append(meta.model_dump())
    return items


def registry_json_schema() -> dict[str, Any]:
    return TableSyncMeta.model_json_schema()


def normalize_join_key(parts: list[str]) -> str:
    return "|".join(p.strip().upper() for p in parts)


def parse_json_payload(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None
