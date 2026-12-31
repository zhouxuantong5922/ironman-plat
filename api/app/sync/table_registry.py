"""通用数据同步表依赖注册表（Table Sync Registry · V4 源头血缘与终态冻结）。

统一声明全部 41 个同步单元（34 业务镜像 + 7 审计专表）的：
- 四层血缘定位（L0 基础主数据 / L1 核心业务源头 / L2 锚点执行单 / L3 财务结果账）
- 上下游锚点依赖与关联键
- 终态冻结条件（支持 self_terminal 单据自冻结 + all_upstream_terminal 级联冻结，配合缓冲观察期）
- 对账规则（孤儿单 / 远端已删 / 历史重复）
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SyncCategory = Literal["anchor", "anchor_driven", "master_data", "ledger", "legacy"]
LineageTier = Literal["L0_master", "L1_source", "L2_execution", "L3_finance", "legacy"]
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
    type: Literal["all_upstream_terminal", "self_terminal"] = "all_upstream_terminal"
    upstream_unit: str | None = None
    join_fields: list[str] = Field(default_factory=lambda: ["productId", "productCode"])
    join_by_anchor_key: bool = True
    terminal_when: list[TerminalCondition] = Field(default_factory=list)
    require_all_related: bool = True
    grace_days: int | None = None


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
    lineage_tier: LineageTier = "L0_master"
    is_source: bool = False
    daytime_core: bool = False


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


_ANCHOR_UNITS = {"sales_order", "scm_purchase_order", "mfg_sales_forecast", "scm_apply"}
_ANCHOR_DRIVEN_UNITS = {
    "mfg_bom",
    "mfg_production_order",
    "mfg_subcontract_order",
    "mfg_plan_order",
    "mfg_inspect_order",
    "sales_delivery",
    "sales_out",
    "sales_invoice",
    "scm_arrival",
    "scm_pur_in",
    "scm_material_out",
    "scm_product_in",
    "scm_pur_invoice",
    "scm_current_stock",
}
_LEDGER_PREFIXES = ("fin_",)
_LEGACY_UNITS = {"sales_contracts", "purchase_orders", "cost_ledgers"}
_DAYTIME_CORE_SET = {
    "sales_order",
    "sales_out",
    "sales_invoice",
    "fin_ar_event",
    "fin_collection",
    "scm_purchase_order",
    "scm_pur_in",
    "scm_material_out",
    "scm_product_in",
    "scm_current_stock",
    "mfg_bom",
    "mfg_production_order",
    "master_material",
    "master_project",
    "master_customer",
}

_OVERRIDES: dict[str, TableSyncMeta] = {
    "sales_order": TableSyncMeta(
        unit_key="sales_order",
        title="销售订单",
        domain_group="sales",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["orderId", "orderDetailId"]),
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["ENDORDER", "CLOSED", "CANCELLED", "INVALID"],
                ),
                TerminalCondition(
                    field="nextStatusName",
                    values=["ENDORDER", "已关闭", "已终止"],
                ),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            remote_key_fields=["orderId", "orderDetailId"],
        ),
        display=DisplayMeta(
            group_label="L1 商业总源头（核心锚点）",
            dependency_hint="驱动 BOM / 发货 / 出库 / 开票 / 生产工单 / 应收等 9 张下游表与全部 5 大看板",
            lineage_tier="L1_source",
            is_source=True,
            daytime_core=True,
        ),
    ),
    "scm_purchase_order": TableSyncMeta(
        unit_key="scm_purchase_order",
        title="采购订单",
        domain_group="scm",
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["id", "purchaseOrders_id"]),
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["ENDORDER", "CLOSED", "CANCELLED", "INVALID"],
                ),
                TerminalCondition(field="status", values=["CLOSED", "2", "3"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            remote_key_fields=["id", "purchaseOrders_id"],
        ),
        display=DisplayMeta(
            group_label="L1 采购总源头（核心锚点）",
            dependency_hint="驱动到货 / 采购入库 / 采购发票 / 委外 / 应付等下游表与毛利/MRP 看板",
            lineage_tier="L1_source",
            is_source=True,
            daytime_core=True,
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
            fields=["bomId", "versionCode", "bomComponent_productCode", "bomComponentId"]
        ),
        freeze_condition=FreezeCondition(
            type="all_upstream_terminal",
            upstream_unit="sales_order",
            join_fields=["productId", "productCode"],
            join_by_anchor_key=True,
            terminal_when=[
                TerminalCondition(field="statusCode", values=["ENDORDER", "CLOSED", "CANCELLED"])
            ],
            require_all_related=True,
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["orphan", "deleted_remote", "duplicate"],
            orphan_rule="no_active_anchor",
            duplicate_keep="latest_pubts",
            remote_key_fields=[
                "bomId",
                "versionCode",
                "bomComponent_productCode",
                "bomComponentId",
            ],
            remote_check_batch_size=50,
            remote_check_page_size=500,
            default_action="soft_delete",
            purge_days_default=7,
            allow_purge=True,
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（依赖销售订单）",
            dependency_hint="sales_order.productId/productCode → mfg_bom；影响毛利成本穿透、MRP 齐套与 BOM 门禁",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "mfg_production_order": TableSyncMeta(
        unit_key="mfg_production_order",
        title="生产订单",
        domain_group="mfg",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(
                    field="statusCode",
                    values=["CLOSED", "FINISHED", "COMPLETED", "CANCELLED"],
                ),
                TerminalCondition(field="orderStatus", values=["CLOSED", "COMPLETED", "2", "3"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（生产执行）",
            dependency_hint="依赖销售订单与 BOM，驱动材料出库与产品入库",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "sales_out": TableSyncMeta(
        unit_key="sales_out",
        title="销售出库单",
        domain_group="sales",
        sync_category="anchor_driven",
        upstream_anchor_table="sales_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（销售履约）",
            dependency_hint="依赖销售订单/发货单，影响订单毛利与收入确认",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_pur_in": TableSyncMeta(
        unit_key="scm_pur_in",
        title="采购入库单",
        domain_group="scm",
        sync_category="anchor_driven",
        upstream_anchor_table="scm_purchase_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（采购履约）",
            dependency_hint="依赖采购订单，影响 MRP 齐套、库存成本与采购结算",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_material_out": TableSyncMeta(
        unit_key="scm_material_out",
        title="材料出库单",
        domain_group="scm",
        sync_category="anchor_driven",
        upstream_anchor_table="mfg_production_order",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="statusCode", values=["CLOSED", "ENDORDER", "CANCELLED"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
        ),
        display=DisplayMeta(
            group_label="L2 锚点执行单（生产领料）",
            dependency_hint="依赖生产订单，直接决定订单实际材料成本与毛利准确性",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "fin_collection": TableSyncMeta(
        unit_key="fin_collection",
        title="收款单",
        domain_group="fin",
        sync_category="ledger",
        upstream_anchor_table="fin_ar_event",
        freeze_condition=FreezeCondition(
            type="self_terminal",
            terminal_when=[
                TerminalCondition(field="status", values=["1", "CLOSED", "AUDITED", "POSTED"]),
                TerminalCondition(field="verifyState", values=["2", "AUDITED"]),
            ],
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
        ),
        display=DisplayMeta(
            group_label="L3 财务核销账（资金回笼）",
            dependency_hint="影响驾驶舱应收逾期核销与经营回款现金流",
            lineage_tier="L3_finance",
            is_source=False,
            daytime_core=True,
        ),
    ),
    "scm_current_stock": TableSyncMeta(
        unit_key="scm_current_stock",
        title="现存量快照",
        domain_group="scm",
        sync_category="anchor_driven",
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            purge_days_default=7,
            allow_purge=True,
        ),
        display=DisplayMeta(
            group_label="L2 实时库存快照",
            dependency_hint="全量库存状态快照，影响 MRP 齐套计算与呆滞预警",
            lineage_tier="L2_execution",
            is_source=False,
            daytime_core=True,
        ),
    ),
}


def _default_meta(unit_key: str) -> TableSyncMeta:
    daytime_core = unit_key in _DAYTIME_CORE_SET
    if unit_key in _LEGACY_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="legacy",
            display=DisplayMeta(
                group_label="历史废弃汇总域（不连 API）",
                dependency_hint="一期过渡表，已由细粒度能力单元替代",
                lineage_tier="legacy",
                is_source=False,
                daytime_core=False,
            ),
        )
    # [YS_MIRROR_RECONCILE_V1_4_0] 全部非 legacy 同步单元默认启用对账清理规则（覆盖全量 34 张表）
    default_reconcile = ReconcileRule(
        enabled=True,
        categories=["duplicate", "deleted_remote"],
        duplicate_keep="latest_pubts",
        purge_days_default=7,
        allow_purge=True,
    )
    if unit_key in _ANCHOR_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="anchor",
            reconcile=default_reconcile.model_copy(deep=True),
            display=DisplayMeta(
                group_label="L1 需求/计划源头单",
                dependency_hint="MRP 供需预测与请购源头单据",
                lineage_tier="L1_source",
                is_source=True,
                daytime_core=daytime_core,
            ),
        )
    if unit_key in _ANCHOR_DRIVEN_UNITS:
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
            sync_category="anchor_driven",
            reconcile=default_reconcile.model_copy(deep=True),
            display=DisplayMeta(
                group_label="L2 锚点执行单",
                dependency_hint="由上游销售/采购源头驱动，夜间加速同步",
                lineage_tier="L2_execution",
                is_source=False,
                daytime_core=daytime_core,
            ),
        )
    if unit_key.startswith("audit_"):
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group="audit",
            sync_category="ledger",
            reconcile=ReconcileRule(enabled=False),
            display=DisplayMeta(
                group_label="L3 审计域专表 (ods_ys)",
                dependency_hint="IPO 审计独立结构化专表，自动同步并原生剔除远端已删记录",
                lineage_tier="L3_finance",
                is_source=False,
                daytime_core=False,
            ),
        )
    if unit_key.startswith(_LEDGER_PREFIXES):
        return TableSyncMeta(
            unit_key=unit_key,
            domain_group="fin",
            sync_category="ledger",
            reconcile=default_reconcile.model_copy(deep=True),
            display=DisplayMeta(
                group_label="L3 财务结果与总账",
                dependency_hint="支撑应收/应付/成本与总账勾稽，夜间加速同步",
                lineage_tier="L3_finance",
                is_source=False,
                daytime_core=daytime_core,
            ),
        )
    return TableSyncMeta(
        unit_key=unit_key,
        domain_group=unit_key.split("_", 1)[0] if "_" in unit_key else "misc",
        sync_category="master_data",
        reconcile=default_reconcile.model_copy(deep=True),
        display=DisplayMeta(
            group_label="L0 基础主数据（档案源头）",
            dependency_hint="全平台物料/客商/项目/组织映射基准，夜间每日刷新",
            lineage_tier="L0_master",
            is_source=True,
            daytime_core=daytime_core,
        ),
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
    missing_parts: list[str] = []
    set_parts: list[str] = []
    if biz_expr is not None and meta.business_key_extract is not None:
        sep = meta.business_key_extract.separator.replace("'", "''")
        expected_seps = max(0, len(meta.business_key_extract.fields) - 1)
        if expected_seps > 0:
            stale_biz = (
                f"(r.biz_key IS NULL OR "
                f"(LENGTH(r.biz_key) - LENGTH(REPLACE(r.biz_key, '{sep}', ''))) < {expected_seps})"
            )
            missing_parts.append(stale_biz)
            set_parts.append(f"biz_key = CASE WHEN {stale_biz} THEN {biz_expr} ELSE r.biz_key END")
        else:
            missing_parts.append("r.biz_key IS NULL")
            set_parts.append(f"biz_key = COALESCE(r.biz_key, {biz_expr})")
    if anchor_expr is not None:
        missing_parts.append("r.anchor_key IS NULL")
        set_parts.append(f"anchor_key = COALESCE(r.anchor_key, {anchor_expr})")
    missing_clause = " OR ".join(missing_parts)
    # [YS_SYNC_V126_BATCHED_BACKFILL] 先极速检测是否有待回填行，再按 5000 行分批更新，
    # 避免采购订单等 4 万+ 行大表单条 UPDATE 锁表超时导致前端 Failed to fetch
    plain_missing = missing_clause.replace("r.", "")
    has_missing = (
        await db.execute(
            text(
                f"""
                SELECT 1 FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND raw_payload IS NOT NULL
                  AND raw_payload ~ '^\\s*\\{{'
                  AND ({plain_missing})
                LIMIT 1
                """
            ),
            {"unit_key": unit_key},
        )
    ).scalar()
    if not has_missing:
        return 0

    total_updated = 0
    batch_sql = text(
        f"""
        UPDATE sync_ys_records r
        SET {', '.join(set_parts)}
        FROM (
            SELECT id, raw_payload::jsonb AS j
            FROM sync_ys_records
            WHERE unit_key = :unit_key
              AND raw_payload IS NOT NULL
              AND raw_payload ~ '^\\s*\\{{'
              AND ({plain_missing})
            LIMIT 5000
        ) p
        WHERE r.id = p.id
          AND r.unit_key = :unit_key
          AND ({missing_clause})
        """
    )
    for _ in range(40):
        res = await db.execute(batch_sql, {"unit_key": unit_key})
        cnt = int(res.rowcount or 0)
        total_updated += cnt
        await db.commit()
        if cnt < 5000:
            break
    return total_updated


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
