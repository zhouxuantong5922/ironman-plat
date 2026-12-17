"""YonSuite 原始报文 -> 巡检标准化对象的字段映射与解析。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.mrp_audit.adapters.base import (
    BomComponent,
    BomRecord,
    DownstreamDoc,
    PlannedDemandLine,
    SalesOrderLine,
)

CST = ZoneInfo("Asia/Shanghai")


def sval(value: Any) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def first_val(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        val = data.get(key)
        if val is None or isinstance(val, (dict, list)):
            continue
        if sval(val):
            return val
    return None


def dict_val(data: dict[str, Any], dict_key: str, inner_key: str) -> Any:
    nested = data.get(dict_key)
    if isinstance(nested, dict):
        return nested.get(inner_key)
    return None


def to_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text_v = sval(value).lower()
    return text_v in ("1", "true", "yes", "y", "是")


def parse_dt(value: Any) -> datetime | None:
    """将 YonSuite 北京时间字符串解析为带时区 UTC datetime。"""
    text_v = sval(value)
    if not text_v:
        return None
    cleaned = text_v.replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(cleaned, fmt).replace(tzinfo=CST)
            return dt.astimezone(UTC)
        except ValueError:
            continue
    return None


def now_utc() -> datetime:
    return datetime.now(UTC)


# ==================== Raw payload -> compact row ====================


def compact_sales_order_raw(o: dict[str, Any]) -> dict[str, Any]:
    project = first_val(o, "projectId_code", "projectCode")
    if project is None:
        project = first_val(o, "wbsCode", "orderDefineCharacter__TR20")
    if project is None:
        project = dict_val(o, "orderDefineCharacter", "TR20")
    return {
        "doc_id": first_val(o, "orderId", "id"),
        "line_id": first_val(o, "idKey", "orderDetailIdKey", "orderDetailId", "lineno"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "lineno", "firstlineno"),
        "pubts": first_val(o, "pubts", "pubuts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "status_code": first_val(o, "statusCode"),
        "closed_row_count": first_val(o, "closedRowCount", "closedCount"),
        "line_close_date": first_val(o, "linecloseDate", "linecloseTime"),
        "product_code": first_val(o, "productCode", "realProductCode"),
        "product_name": first_val(o, "productName"),
        "qty": first_val(o, "qty", "subQty"),
        "send_date": first_val(o, "sendDate", "consignTime"),
        "project_code": project,
        "wbs_code": first_val(o, "wbsCode", "wbs"),
        "wbs_name": first_val(o, "wbsName"),
        "owner_name": first_val(o, "corpContactUserName", "creator"),
        "creator": first_val(o, "creator"),
        "department": first_val(o, "saleDepartmentId_name", "dept_name"),
        "customer": first_val(o, "agentId_name", "receiverCustId_name"),
        "category": first_val(o, "materialClassClassName", "productClass"),
    }


def compact_forecast_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": first_val(o, "id"),
        "line_id": first_val(o, "salesForecastDetailId", "salesForecastDetailLineNo"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "salesForecastDetailLineNo"),
        "pubts": first_val(o, "pubts", "detailpubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "trans_type_name": first_val(o, "transTypeName"),
        "product_code": first_val(o, "salesForecastDetailProductCode"),
        "product_name": first_val(o, "salesForecastDetailMaterialName"),
        "qty": first_val(o, "salesForecastDetailRequirementNumber", "assistUnitCount"),
        "requirement_date": first_val(
            o, "salesForecastDetailRequirementDate", "salesForecastDetailEffectiveDate"
        ),
        "project_code": first_val(
            o, "project_code", "projectId_code", "projectCode", "wbsCode"
        ),
        "wbs_code": first_val(o, "wbsCode", "wbs"),
        "owner_name": first_val(o, "userDefineCharacterH__TR001", "creator"),
        "creator": first_val(o, "creator"),
        "department": first_val(o, "orgName", "org_name"),
        "line_close_date": first_val(o, "linecloseTime", "linecloseDate"),
        "close_date": first_val(o, "closeTime", "closeDate"),
        "category": first_val(o, "materialClassClassName", "productClass"),
    }


def compact_bom_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "bom_id": first_val(o, "bomId", "BomComponent_bomId", "id"),
        "doc_id": first_val(o, "id", "bomId"),
        "parent_code": first_val(o, "productCode", "code"),
        "parent_name": first_val(o, "productName"),
        "version": first_val(o, "versionCode", "version"),
        "pubts": first_val(o, "pubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "use_type": first_val(o, "useTypeName", "useType"),
        "effective_date": first_val(o, "effectiveDate", "BomComponent_effectiveDate"),
        "expiry_date": first_val(o, "expiryDate", "BomComponent_expiryDate"),
        "modified_at": first_val(o, "modifyTime", "pubts", "auditTime", "operatorTime"),
        "audit_time": first_val(o, "auditTime"),
        "component_code": first_val(
            o, "bomComponent_productCode", "BomComponent_productCode"
        ),
        "component_name": first_val(
            o, "bomComponent_productName", "BomComponent_productName"
        ),
        "component_dosage": first_val(
            o, "BomComponent_quantity", "bomComponent_quantity", "bomComponent_quantity"
        ),
        "component_num": first_val(
            o, "BomComponent_numeratorQuantity", "bomComponent_numeratorQuantity"
        ),
        "component_den": first_val(
            o, "BomComponent_denominatorQuantity", "bomComponent_denominatorQuantity"
        ),
        "component_scrap": first_val(o, "BomComponent_scrap", "bomComponent_scrap"),
        "component_virtual": first_val(o, "bomComponent_isVirtual", "BomComponent_isVirtual"),
        "component_line_no": first_val(o, "bomComponent_lineNo", "rowno", "lineno"),
        "wbs_code": first_val(o, "wbsCode", "wbs"),
    }


def compact_apply_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": first_val(o, "id", "apporders_id"),
        "line_id": first_val(o, "applyorders_rowno", "lineno"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "applyorders_rowno", "lineno"),
        "pubts": first_val(o, "pubts", "applyOrders_pubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "exec_status": first_val(o, "applyOrders_execStatus"),
        "line_close_status": first_val(o, "applyorders_lineCloseStatus"),
        "project_code": first_val(o, "project_code", "wbsCode", "wbs"),
        "wbs_code": first_val(o, "wbsCode", "wbs"),
        "material_code": first_val(
            o, "applyorders_product_cCode", "applyOrders_product_cCode"
        ),
        "material_name": first_val(
            o, "applyorders_product_cName", "applyOrders_product_cName"
        ),
        "qty": first_val(o, "applyorders_qty", "applyorders_subQty"),
        "requirement_date": first_val(
            o, "applyorders_requirementDate", "applyorders_adviseOrderDate"
        ),
        "owner_name": first_val(o, "creator", "operator_name"),
        "creator": first_val(o, "creator"),
        "department": first_val(o, "applyDept_name", "org_name"),
    }


def compact_purchase_order_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": first_val(o, "id"),
        "line_id": first_val(o, "purchaseOrders_id", "lineno"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "lineno"),
        "pubts": first_val(o, "pubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "row_close": first_val(o, "rowClose"),
        "list_payment_close": first_val(o, "listpaymentClose"),
        "project_code": first_val(
            o, "purchaseOrders_project_code", "project_code", "wbsCode", "wbs"
        ),
        "wbs_code": first_val(o, "wbsCode", "wbs"),
        "material_code": first_val(o, "product_cCode"),
        "material_name": first_val(o, "product_cName"),
        "qty": first_val(o, "qty", "purchaseOrders_subQty"),
        "date": first_val(o, "recieveDate", "vouchdate"),
        "owner_name": first_val(o, "operator_name", "creator"),
        "creator": first_val(o, "creator"),
        "partner_name": first_val(o, "vendor_name"),
    }


def compact_production_order_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": first_val(o, "id"),
        "line_id": first_val(o, "orderProduct_id", "uniquekey", "OrderProduct_lineNo"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "OrderProduct_lineNo"),
        "pubts": first_val(o, "pubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate"),
        "line_close": first_val(o, "OrderProduct_lineClose"),
        "project_code": first_val(
            o, "OrderProduct_projectCode", "OrderProduct_wbsCode", "project_code"
        ),
        "wbs_code": first_val(o, "OrderProduct_wbsCode", "OrderProduct_wbs"),
        "material_code": first_val(o, "OrderProduct_productCode"),
        "material_name": first_val(o, "OrderProduct_productName"),
        "qty": first_val(o, "OrderProduct_quantity"),
        "date": first_val(
            o, "OrderProduct_startDate", "OrderProduct_finishDate", "vouchdate"
        ),
        "owner_name": first_val(o, "creator", "modifier"),
        "creator": first_val(o, "creator"),
        "department": first_val(o, "departmentName", "orgName"),
    }


def compact_subcontract_order_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "doc_id": first_val(o, "id"),
        "line_id": first_val(o, "orderProduct_id", "OrderProduct_lineNo"),
        "doc_no": first_val(o, "code"),
        "line_no": first_val(o, "orderProduct_lineNo", "OrderProduct_lineNo"),
        "pubts": first_val(o, "pubts", "orderProductPubts"),
        "status": first_val(o, "status"),
        "verifystate": first_val(o, "verifystate", "verificationStatus"),
        "line_close": first_val(o, "OrderProduct_lineClose"),
        "project_code": first_val(o, "project_code", "OrderProduct_projectCode"),
        "wbs_code": first_val(o, "wbsCode", "project_code"),
        "material_code": first_val(
            o, "OrderProduct_materialCode", "OrderProduct_productCode"
        ),
        "material_name": first_val(o, "OrderProduct_materialName"),
        "qty": first_val(
            o, "OrderProduct_subcontractQuantityPU", "OrderProduct_subcontractQuantityMU"
        ),
        "date": first_val(o, "OrderProduct_deliveryDate", "vouchdate"),
        "owner_name": first_val(o, "creator"),
        "creator": first_val(o, "creator"),
        "partner_name": first_val(o, "subcontractVendorName"),
    }


def compact_material_raw(o: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": first_val(o, "code"),
        "name": first_val(o, "name"),
        "category": first_val(o, "manageClassName", "manageClassCode", "productFamily"),
    }


# ==================== Compact rows -> normalized dataclasses ====================


def build_sales_lines(rows: list[dict[str, Any]]) -> list[SalesOrderLine]:
    lines: list[SalesOrderLine] = []
    for r in rows:
        if sval(r.get("verifystate")) != "2":
            continue
        if sval(r.get("status")) != "1":
            continue
        if sval(r.get("line_close_date")):
            continue
        if to_float(r.get("closed_row_count")) > 0:
            continue
        material_code = sval(r.get("product_code"))
        doc_no = sval(r.get("doc_no"))
        if not doc_no or not material_code:
            continue
        lines.append(
            SalesOrderLine(
                doc_no=doc_no,
                line_no=sval(r.get("line_no")) or "1",
                material_code=material_code,
                material_name=sval(r.get("product_name")),
                qty=to_float(r.get("qty")),
                plan_date=sval(r.get("send_date")),
                project_code=sval(r.get("project_code")),
                owner_name=sval(r.get("owner_name")) or sval(r.get("creator")),
                department=sval(r.get("department")),
                customer=sval(r.get("customer")),
                creator=sval(r.get("creator")),
                wbs_code=sval(r.get("wbs_code")),
                category=sval(r.get("category")),
                doc_type="SALES_ORDER",
            )
        )
    return lines


def build_planned_demands(rows: list[dict[str, Any]]) -> list[PlannedDemandLine]:
    lines: list[PlannedDemandLine] = []
    for r in rows:
        if sval(r.get("verifystate")) != "2":
            continue
        if sval(r.get("status")) != "1":
            continue
        if sval(r.get("line_close_date")) or sval(r.get("close_date")):
            continue
        trans_type = sval(r.get("trans_type_name"))
        if trans_type and "计划独立需求" not in trans_type:
            continue
        material_code = sval(r.get("product_code"))
        doc_no = sval(r.get("doc_no"))
        if not doc_no or not material_code:
            continue
        lines.append(
            PlannedDemandLine(
                doc_no=doc_no,
                line_no=sval(r.get("line_no")) or "1",
                material_code=material_code,
                material_name=sval(r.get("product_name")),
                qty=to_float(r.get("qty")),
                requirement_date=sval(r.get("requirement_date")),
                project_code=sval(r.get("project_code")),
                owner_name=sval(r.get("owner_name")) or sval(r.get("creator")),
                department=sval(r.get("department")),
                creator=sval(r.get("creator")),
                wbs_code=sval(r.get("wbs_code")),
                category=sval(r.get("category")),
                doc_type="PLANNED_INDEPENDENT_DEMAND",
            )
        )
    return lines


def build_boms(rows: list[dict[str, Any]]) -> list[BomRecord]:
    grouped: dict[str, dict[str, Any]] = {}
    for r in rows:
        parent_code = sval(r.get("parent_code"))
        if not parent_code:
            continue
        version = sval(r.get("version")) or "V1"
        bom_id = sval(r.get("bom_id")) or f"{parent_code}::{version}"
        entry = grouped.get(bom_id)
        if entry is None:
            entry = {
                "bom_id": bom_id,
                "parent_code": parent_code,
                "parent_name": sval(r.get("parent_name")),
                "version": version,
                "status": sval(r.get("status")),
                "verifystate": sval(r.get("verifystate")),
                "use_type": sval(r.get("use_type")),
                "effective_date": parse_dt(r.get("effective_date")),
                "expiry_date": parse_dt(r.get("expiry_date")),
                "modified_at": parse_dt(r.get("modified_at"))
                or parse_dt(r.get("pubts"))
                or parse_dt(r.get("audit_time")),
                "components": [],
                "seen_components": set(),
            }
            grouped[bom_id] = entry

        child_code = sval(r.get("component_code"))
        if child_code:
            dosage = r.get("component_dosage")
            if dosage is None or sval(dosage) == "":
                num = to_float(r.get("component_num"))
                den = to_float(r.get("component_den"), 1.0)
                dosage_val = (num / den) if den else num
            else:
                dosage_val = to_float(dosage)
            line_no = to_float(r.get("component_line_no"))
            comp_key = (child_code, round(dosage_val, 6), line_no)
            if comp_key not in entry["seen_components"]:
                entry["seen_components"].add(comp_key)
                entry["components"].append(
                    BomComponent(
                        child_code=child_code,
                        child_name=sval(r.get("component_name")),
                        dosage=dosage_val,
                        scrap_rate=to_float(r.get("component_scrap")),
                        is_virtual=to_bool(r.get("component_virtual")),
                        line_no=line_no,
                    )
                )

    boms: list[BomRecord] = []
    for entry in grouped.values():
        entry.pop("seen_components", None)
        boms.append(BomRecord(**entry))
    return boms


def build_downstream_docs(
    apply_rows: list[dict[str, Any]],
    po_rows: list[dict[str, Any]],
    production_rows: list[dict[str, Any]],
    subcontract_rows: list[dict[str, Any]],
) -> list[DownstreamDoc]:
    docs: list[DownstreamDoc] = []

    for r in apply_rows:
        if sval(r.get("verifystate")) != "2" or sval(r.get("status")) != "1":
            continue
        if sval(r.get("exec_status")) not in ("", "0", "1", "2"):
            continue
        if sval(r.get("line_close_status")) not in ("", "0"):
            continue
        doc_no = sval(r.get("doc_no"))
        if not doc_no:
            continue
        docs.append(
            DownstreamDoc(
                doc_type="PURCHASE_REQUISITION",
                doc_no=doc_no,
                line_no=sval(r.get("line_no")),
                material_code=sval(r.get("material_code")),
                material_name=sval(r.get("material_name")),
                project_code=sval(r.get("project_code")),
                qty=to_float(r.get("qty")),
                status="已审核·未关闭",
                date=sval(r.get("requirement_date")),
                owner_name=sval(r.get("owner_name")),
                wbs_code=sval(r.get("wbs_code")),
            )
        )

    for r in po_rows:
        if sval(r.get("verifystate")) != "2" or sval(r.get("status")) != "1":
            continue
        if to_bool(r.get("row_close")) or to_bool(r.get("list_payment_close")):
            continue
        doc_no = sval(r.get("doc_no"))
        if not doc_no:
            continue
        docs.append(
            DownstreamDoc(
                doc_type="PURCHASE_ORDER",
                doc_no=doc_no,
                line_no=sval(r.get("line_no")),
                material_code=sval(r.get("material_code")),
                material_name=sval(r.get("material_name")),
                project_code=sval(r.get("project_code")),
                qty=to_float(r.get("qty")),
                status="已审核·未关闭",
                date=sval(r.get("date")),
                owner_name=sval(r.get("owner_name")),
                wbs_code=sval(r.get("wbs_code")),
            )
        )

    for r in production_rows:
        if sval(r.get("verifystate")) != "2" or sval(r.get("status")) != "1":
            continue
        if to_bool(r.get("line_close")):
            continue
        doc_no = sval(r.get("doc_no"))
        if not doc_no:
            continue
        docs.append(
            DownstreamDoc(
                doc_type="PRODUCTION_ORDER",
                doc_no=doc_no,
                line_no=sval(r.get("line_no")),
                material_code=sval(r.get("material_code")),
                material_name=sval(r.get("material_name")),
                project_code=sval(r.get("project_code")),
                qty=to_float(r.get("qty")),
                status="已审核·未关闭",
                date=sval(r.get("date")),
                owner_name=sval(r.get("owner_name")),
                wbs_code=sval(r.get("wbs_code")),
            )
        )

    for r in subcontract_rows:
        if sval(r.get("verifystate")) != "2" or sval(r.get("status")) != "1":
            continue
        if to_bool(r.get("line_close")):
            continue
        doc_no = sval(r.get("doc_no"))
        if not doc_no:
            continue
        docs.append(
            DownstreamDoc(
                doc_type="SUBCONTRACT_ORDER",
                doc_no=doc_no,
                line_no=sval(r.get("line_no")),
                material_code=sval(r.get("material_code")),
                material_name=sval(r.get("material_name")),
                project_code=sval(r.get("project_code")),
                qty=to_float(r.get("qty")),
                status="已审核·未关闭",
                date=sval(r.get("date")),
                owner_name=sval(r.get("owner_name")),
                wbs_code=sval(r.get("wbs_code")),
            )
        )
    return docs
