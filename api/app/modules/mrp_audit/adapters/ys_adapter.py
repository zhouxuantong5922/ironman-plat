"""YonSuite 只读数据适配：镜像库读取、Live 只读分页查询与 Mock Fixture。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, ClassVar

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.mrp_audit.adapters.base import SourceDataset
from app.modules.mrp_audit.adapters.parsing import (
    build_boms,
    build_downstream_docs,
    build_planned_demands,
    build_sales_lines,
    compact_apply_raw,
    compact_bom_raw,
    compact_forecast_raw,
    compact_material_raw,
    compact_production_order_raw,
    compact_purchase_order_raw,
    compact_sales_order_raw,
    compact_subcontract_order_raw,
)
from app.sync.ys_sync import (
    AsyncQpsLimiter,
    YonSuiteTokenManager,
    YsMirrorSyncRunner,
)

logger = logging.getLogger("ironman.mrp_audit.adapter")

_NON_DELETED = "COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'"


async def _load_sales_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'sales_order' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        COALESCE(j->>'orderId', j->>'id') AS doc_id,
        COALESCE(j->>'idKey', j->>'orderDetailId', j->>'lineno') AS line_id,
        j->>'code' AS doc_no,
        COALESCE(j->>'lineno', j->>'firstlineno') AS line_no,
        COALESCE(j->>'pubts', j->>'pubuts') AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        j->>'statusCode' AS status_code,
        COALESCE(j->>'closedRowCount', j->>'closedCount') AS closed_row_count,
        COALESCE(j->>'linecloseDate', j->>'linecloseTime') AS line_close_date,
        COALESCE(j->>'productCode', j->>'realProductCode') AS product_code,
        j->>'productName' AS product_name,
        COALESCE(j->>'qty', j->>'subQty') AS qty,
        COALESCE(j->>'sendDate', j->>'consignTime') AS send_date,
        COALESCE(
            j->>'projectId_code', j->>'projectCode', j->>'wbsCode',
            j->>'orderDefineCharacter__TR20', j->'orderDefineCharacter'->>'TR20'
        ) AS project_code,
        COALESCE(j->>'wbsCode', j->>'wbs') AS wbs_code,
        j->>'wbsName' AS wbs_name,
        COALESCE(j->>'corpContactUserName', j->>'creator') AS owner_name,
        j->>'creator' AS creator,
        j->>'saleDepartmentId_name' AS department,
        COALESCE(j->>'agentId_name', j->>'receiverCustId_name') AS customer
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_forecast_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'mfg_sales_forecast' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        j->>'id' AS doc_id,
        COALESCE(j->>'salesForecastDetailId', j->>'salesForecastDetailLineNo') AS line_id,
        j->>'code' AS doc_no,
        j->>'salesForecastDetailLineNo' AS line_no,
        COALESCE(j->>'pubts', j->>'detailpubts') AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        j->>'transTypeName' AS trans_type_name,
        j->>'salesForecastDetailProductCode' AS product_code,
        j->>'salesForecastDetailMaterialName' AS product_name,
        COALESCE(
            j->>'salesForecastDetailRequirementNumber', j->>'assistUnitCount'
        ) AS qty,
        COALESCE(
            j->>'salesForecastDetailRequirementDate', j->>'salesForecastDetailEffectiveDate'
        ) AS requirement_date,
        COALESCE(
            j->>'project_code', j->>'projectId_code', j->>'projectCode', j->>'wbsCode'
        ) AS project_code,
        COALESCE(j->>'wbsCode', j->>'wbs') AS wbs_code,
        COALESCE(j->>'userDefineCharacterH__TR001', j->>'creator') AS owner_name,
        j->>'creator' AS creator,
        COALESCE(j->>'orgName', j->>'org_name') AS department,
        COALESCE(j->>'linecloseTime', j->>'linecloseDate') AS line_close_date,
        COALESCE(j->>'closeTime', j->>'closeDate') AS close_date
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_bom_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'mfg_bom' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        COALESCE(j->>'bomId', j->>'BomComponent_bomId', j->>'id') AS bom_id,
        j->>'productCode' AS parent_code,
        j->>'productName' AS parent_name,
        COALESCE(j->>'versionCode', j->>'version') AS version,
        j->>'pubts' AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        COALESCE(j->>'useTypeName', j->>'useType') AS use_type,
        COALESCE(j->>'effectiveDate', j->>'BomComponent_effectiveDate') AS effective_date,
        COALESCE(j->>'expiryDate', j->>'BomComponent_expiryDate') AS expiry_date,
        COALESCE(j->>'modifyTime', j->>'pubts', j->>'auditTime', j->>'operatorTime')
            AS modified_at,
        j->>'auditTime' AS audit_time,
        COALESCE(j->>'bomComponent_productCode', j->>'BomComponent_productCode')
            AS component_code,
        COALESCE(j->>'bomComponent_productName', j->>'BomComponent_productName')
            AS component_name,
        COALESCE(
            j->>'BomComponent_quantity', j->>'bomComponent_quantity'
        ) AS component_dosage,
        COALESCE(
            j->>'BomComponent_numeratorQuantity', j->>'bomComponent_numeratorQuantity'
        ) AS component_num,
        COALESCE(
            j->>'BomComponent_denominatorQuantity', j->>'bomComponent_denominatorQuantity'
        ) AS component_den,
        COALESCE(j->>'BomComponent_scrap', j->>'bomComponent_scrap') AS component_scrap,
        COALESCE(j->>'bomComponent_isVirtual', j->>'BomComponent_isVirtual')
            AS component_virtual,
        COALESCE(j->>'bomComponent_lineNo', j->>'rowno', j->>'lineno')
            AS component_line_no,
        COALESCE(j->>'wbsCode', j->>'wbs') AS wbs_code
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
      AND (
        COALESCE(j->>'effectiveDate', j->>'BomComponent_effectiveDate') IS NULL
        OR COALESCE(j->>'effectiveDate', j->>'BomComponent_effectiveDate') = ''
        OR COALESCE(j->>'effectiveDate', j->>'BomComponent_effectiveDate')
           <= to_char(now() AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS')
      )
      AND (
        COALESCE(j->>'expiryDate', j->>'BomComponent_expiryDate') IS NULL
        OR COALESCE(j->>'expiryDate', j->>'BomComponent_expiryDate') = ''
        OR COALESCE(j->>'expiryDate', j->>'BomComponent_expiryDate')
           >= to_char(now() AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI:SS')
      )
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_bom_parent_codes(db: AsyncSession) -> set[str]:
    sql = f"""
    SELECT DISTINCT doc_code
    FROM sync_ys_records
    WHERE unit_key = 'mfg_bom' AND is_mock = false AND {_NON_DELETED}
      AND doc_code IS NOT NULL AND doc_code <> ''
    """
    try:
        rows = (await db.execute(text(sql))).scalars().all()
    except Exception:  # pragma: no cover
        logger.warning("load bom parent codes failed", exc_info=True)
        return set()
    return {str(c).strip().upper() for c in rows if c}


async def _load_apply_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'scm_apply' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        COALESCE(j->>'id', j->>'apporders_id') AS doc_id,
        COALESCE(j->>'applyorders_rowno', j->>'lineno') AS line_id,
        j->>'code' AS doc_no,
        COALESCE(j->>'applyorders_rowno', j->>'lineno') AS line_no,
        COALESCE(j->>'pubts', j->>'applyOrders_pubts') AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        j->>'applyOrders_execStatus' AS exec_status,
        j->>'applyorders_lineCloseStatus' AS line_close_status,
        COALESCE(j->>'project_code', j->>'wbsCode', j->>'wbs') AS project_code,
        COALESCE(j->>'wbsCode', j->>'wbs') AS wbs_code,
        COALESCE(j->>'applyorders_product_cCode', j->>'applyOrders_product_cCode')
            AS material_code,
        COALESCE(j->>'applyorders_product_cName', j->>'applyOrders_product_cName')
            AS material_name,
        COALESCE(j->>'applyorders_qty', j->>'applyorders_subQty') AS qty,
        COALESCE(j->>'applyorders_requirementDate', j->>'applyorders_adviseOrderDate')
            AS requirement_date,
        COALESCE(j->>'creator', j->>'operator_name') AS owner_name,
        j->>'creator' AS creator,
        COALESCE(j->>'applyDept_name', j->>'org_name') AS department
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
      AND COALESCE(j->>'applyOrders_execStatus', '2') IN ('0', '1', '2')
      AND COALESCE(j->>'applyorders_lineCloseStatus', '0') = '0'
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_po_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'scm_purchase_order' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        j->>'id' AS doc_id,
        COALESCE(j->>'purchaseOrders_id', j->>'lineno') AS line_id,
        j->>'code' AS doc_no,
        j->>'lineno' AS line_no,
        j->>'pubts' AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        j->>'rowClose' AS row_close,
        j->>'listpaymentClose' AS list_payment_close,
        COALESCE(
            j->>'purchaseOrders_project_code', j->>'project_code', j->>'wbsCode', j->>'wbs'
        ) AS project_code,
        COALESCE(j->>'wbsCode', j->>'wbs') AS wbs_code,
        j->>'product_cCode' AS material_code,
        j->>'product_cName' AS material_name,
        COALESCE(j->>'qty', j->>'purchaseOrders_subQty') AS qty,
        COALESCE(j->>'recieveDate', j->>'vouchdate') AS date,
        COALESCE(j->>'operator_name', j->>'creator') AS owner_name,
        j->>'creator' AS creator,
        j->>'vendor_name' AS partner_name
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
      AND COALESCE(j->>'rowClose', 'false') NOT IN ('true', '1')
      AND COALESCE(j->>'listpaymentClose', 'false') NOT IN ('true', '1')
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_production_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'mfg_production_order' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        j->>'id' AS doc_id,
        COALESCE(j->>'orderProduct_id', j->>'uniquekey', j->>'OrderProduct_lineNo')
            AS line_id,
        j->>'code' AS doc_no,
        j->>'OrderProduct_lineNo' AS line_no,
        j->>'pubts' AS pubts,
        j->>'status' AS status,
        j->>'verifystate' AS verifystate,
        j->>'OrderProduct_lineClose' AS line_close,
        COALESCE(j->>'OrderProduct_projectCode', j->>'OrderProduct_wbsCode',
            j->>'project_code') AS project_code,
        COALESCE(j->>'OrderProduct_wbsCode', j->>'OrderProduct_wbs') AS wbs_code,
        j->>'OrderProduct_productCode' AS material_code,
        j->>'OrderProduct_productName' AS material_name,
        j->>'OrderProduct_quantity' AS qty,
        COALESCE(
            j->>'OrderProduct_startDate', j->>'OrderProduct_finishDate', j->>'vouchdate'
        ) AS date,
        COALESCE(j->>'creator', j->>'modifier') AS owner_name,
        j->>'creator' AS creator,
        COALESCE(j->>'departmentName', j->>'orgName') AS department
    FROM src
    WHERE j->>'verifystate' = '2' AND j->>'status' = '1'
      AND COALESCE(j->>'OrderProduct_lineClose', '0') IN ('0', '', 'false')
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_subcontract_rows(db: AsyncSession) -> list[dict[str, Any]]:
    sql = f"""
    WITH src AS MATERIALIZED (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'mfg_subcontract_order' AND is_mock = false AND {_NON_DELETED}
    )
    SELECT
        j->>'id' AS doc_id,
        COALESCE(j->>'orderProduct_id', j->>'OrderProduct_lineNo') AS line_id,
        j->>'code' AS doc_no,
        COALESCE(j->>'orderProduct_lineNo', j->>'OrderProduct_lineNo') AS line_no,
        COALESCE(j->>'pubts', j->>'orderProductPubts') AS pubts,
        j->>'status' AS status,
        COALESCE(j->>'verifystate', j->>'verificationStatus') AS verifystate,
        j->>'OrderProduct_lineClose' AS line_close,
        COALESCE(j->>'project_code', j->>'OrderProduct_projectCode') AS project_code,
        COALESCE(j->>'wbsCode', j->>'project_code') AS wbs_code,
        COALESCE(j->>'OrderProduct_materialCode', j->>'OrderProduct_productCode')
            AS material_code,
        j->>'OrderProduct_materialName' AS material_name,
        COALESCE(
            j->>'OrderProduct_subcontractQuantityPU', j->>'OrderProduct_subcontractQuantityMU'
        ) AS qty,
        COALESCE(j->>'OrderProduct_deliveryDate', j->>'vouchdate') AS date,
        j->>'creator' AS owner_name,
        j->>'creator' AS creator,
        j->>'subcontractVendorName' AS partner_name
    FROM src
    WHERE COALESCE(j->>'verifystate', j->>'verificationStatus') = '2'
      AND j->>'status' = '1'
      AND COALESCE(j->>'OrderProduct_lineClose', '0') IN ('0', '', 'false')
    """
    rows = await db.execute(text(sql))
    return [dict(r) for r in rows.mappings().all()]


async def _load_material_categories(db: AsyncSession) -> dict[str, str]:
    sql = f"""
    SELECT
        raw_payload::jsonb->>'code' AS code,
        COALESCE(raw_payload::jsonb->>'manageClassName', raw_payload::jsonb->>'manageClassCode', raw_payload::jsonb->>'productFamily')
            AS category
    FROM (
        SELECT raw_payload::jsonb AS j
        FROM sync_ys_records
        WHERE unit_key = 'master_material' AND is_mock = false AND {_NON_DELETED}
        LIMIT 50000
    ) t
    WHERE COALESCE(raw_payload::jsonb->>'manageClassName', raw_payload::jsonb->>'manageClassCode', raw_payload::jsonb->>'productFamily') <> ''
    """
    try:
        rows = (await db.execute(text(sql))).mappings().all()
    except Exception:  # pragma: no cover - 分类仅用于白名单判断，失败不阻断巡检
        logger.warning("load material categories failed", exc_info=True)
        return {}
    return {
        str(r["code"]).strip().upper(): str(r["category"]).strip()
        for r in rows
        if r["code"] and r["category"]
    }


class YonSuiteMirrorAdapter:
    """只读消费主库 sync_ys_records 镜像（禁止任何外部写请求）。"""

    async def load_dataset(self, db: AsyncSession) -> SourceDataset:
        sales_rows = await _load_sales_rows(db)
        forecast_rows = await _load_forecast_rows(db)
        bom_rows = await _load_bom_rows(db)
        apply_rows = await _load_apply_rows(db)
        po_rows = await _load_po_rows(db)
        production_rows = await _load_production_rows(db)
        subcontract_rows = await _load_subcontract_rows(db)
        material_categories = await _load_material_categories(db)
        bom_parent_codes = await _load_bom_parent_codes(db)

        return SourceDataset(
            sales_lines=build_sales_lines(sales_rows),
            planned_demands=build_planned_demands(forecast_rows),
            boms=build_boms(bom_rows),
            downstream_docs=build_downstream_docs(
                apply_rows, po_rows, production_rows, subcontract_rows
            ),
            material_categories=material_categories,
            bom_parent_codes=bom_parent_codes,
            source="mirror",
        )


class YonSuiteFixtureAdapter:
    """本地 Mock Fixture 数据源（单元测试与本地联调）。"""

    fixture_path = Path(__file__).resolve().parent.parent / "fixtures" / "mock_yonsuite_dataset.json"

    def __init__(self, fixture_data: dict[str, Any] | None = None) -> None:
        self._fixture_data = fixture_data

    def _load_json(self) -> dict[str, Any]:
        if self._fixture_data is not None:
            return self._fixture_data
        return json.loads(self.fixture_path.read_text(encoding="utf-8"))

    @staticmethod
    def dataset_from_raw(raw: dict[str, Any]) -> SourceDataset:
        sales_rows = [compact_sales_order_raw(o) for o in raw.get("sales_order", [])]
        forecast_rows = [compact_forecast_raw(o) for o in raw.get("mfg_sales_forecast", [])]
        bom_rows = [compact_bom_raw(o) for o in raw.get("mfg_bom", [])]
        apply_rows = [compact_apply_raw(o) for o in raw.get("scm_apply", [])]
        po_rows = [compact_purchase_order_raw(o) for o in raw.get("scm_purchase_order", [])]
        production_rows = [
            compact_production_order_raw(o) for o in raw.get("mfg_production_order", [])
        ]
        subcontract_rows = [
            compact_subcontract_order_raw(o) for o in raw.get("mfg_subcontract_order", [])
        ]
        material_categories: dict[str, str] = {}
        for item in raw.get("master_material", []):
            compact = compact_material_raw(item)
            if compact["code"] and compact["category"]:
                material_categories[compact["code"].upper()] = compact["category"]
        for code, cat in (raw.get("material_categories") or {}).items():
            material_categories[str(code).upper()] = str(cat)
        boms = build_boms(bom_rows)
        bom_parent_codes = {b.parent_code.upper() for b in boms}
        for o in raw.get("mfg_bom", []):
            code = str(o.get("productCode") or o.get("code") or "").strip().upper()
            if code:
                bom_parent_codes.add(code)
        return SourceDataset(
            sales_lines=build_sales_lines(sales_rows),
            planned_demands=build_planned_demands(forecast_rows),
            boms=boms,
            downstream_docs=build_downstream_docs(
                apply_rows, po_rows, production_rows, subcontract_rows
            ),
            material_categories=material_categories,
            bom_parent_codes=bom_parent_codes,
            source="fixtures",
        )

    async def load_dataset(self, db: AsyncSession) -> SourceDataset:
        return self.dataset_from_raw(self._load_json())


class LiveYonSuiteReadOnlyAdapter:
    """只读实时拉取：复用现有 Token 刷新、QPS 限流、重试与分页熔断。"""

    UNIT_MAP: ClassVar[dict[str, str]] = {
        "sales_order": "sales_order",
        "mfg_sales_forecast": "mfg_sales_forecast",
        "mfg_bom": "mfg_bom",
        "scm_apply": "scm_apply",
        "scm_purchase_order": "scm_purchase_order",
        "mfg_production_order": "mfg_production_order",
        "mfg_subcontract_order": "mfg_subcontract_order",
    }

    def __init__(
        self,
        *,
        runner: YsMirrorSyncRunner | None = None,
        max_pages: int | None = None,
        page_size: int = 100,
        token_manager: YonSuiteTokenManager | None = None,
        limiter: AsyncQpsLimiter | None = None,
    ) -> None:
        self.max_pages = max(
            1, min(int(max_pages or settings.YS_SYNC_MAX_PAGES or 50), int(settings.YS_SYNC_MAX_PAGES or 50) or 50)
        )
        self.page_size = max(10, min(int(page_size), 200))
        self.runner = runner or YsMirrorSyncRunner(max_pages=self.max_pages)
        if token_manager is not None:
            self.runner.token_manager = token_manager
        if limiter is not None:
            self.runner.limiter = limiter

    async def fetch_readonly(self, unit_key: str, *, max_pages: int | None = None) -> list[dict[str, Any]]:
        """仅调用列表查询接口（POST 只读分页查询），受 QPS 与分页上限双重保护。"""
        if self.runner.mode != "live":
            raise RuntimeError("只读实时拉取仅在 YS_SYNC_MODE=live 时启用")
        if not settings.YS_SYNC_ENABLED:
            raise RuntimeError("YS_SYNC_ENABLED=false 已熔断外部用友 API 调用")
        mapped = self.UNIT_MAP.get(unit_key)
        if not mapped:
            raise RuntimeError(f"未配置只读端点映射: {unit_key}")
        page_limit = max(1, min(int(max_pages or self.max_pages), self.max_pages))
        raw_records: list[dict[str, Any]] = []
        async with httpx.AsyncClient(
            timeout=settings.YS_TIMEOUT_SECONDS, trust_env=False
        ) as client:
            for page in range(1, page_limit + 1):
                page_data = await self.runner.fetch_page(
                    client, mapped, page, page_size=self.page_size
                )
                for rec in page_data.get("records") or []:
                    payload = rec.get("raw_payload")
                    if payload:
                        try:
                            raw_records.append(json.loads(payload))
                        except ValueError:
                            continue
                if not page_data.get("has_more"):
                    break
        return raw_records

    async def load_dataset(self, db: AsyncSession) -> SourceDataset:
        raw: dict[str, Any] = {}
        for unit_key in self.UNIT_MAP:
            raw[unit_key] = await self.fetch_readonly(unit_key)
        return YonSuiteFixtureAdapter.dataset_from_raw(raw)


def get_provider(data_source: str | None = None) -> Any:
    source = (data_source or settings.MRP_AUDIT_DATA_SOURCE or "mirror").strip().lower()
    if source == "fixtures":
        return YonSuiteFixtureAdapter()
    if source == "live":
        return LiveYonSuiteReadOnlyAdapter()
    return YonSuiteMirrorAdapter()
