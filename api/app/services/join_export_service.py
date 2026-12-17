import asyncio
import csv
import io
import json
import logging
import math
import shutil
import time
import uuid
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import MainSessionLocal
from app.schemas.sync import (
    JoinExportGeneratedFile,
    JoinExportJobData,
    JoinExportOrderReconcileSummary,
    JoinExportPartRange,
    JoinExportPresetKey,
    JoinExportPresetMeta,
    JoinExportPreviewData,
)

logger = logging.getLogger("ironman.sync.join_export")

EXPORT_TMP_ROOT = Path("/tmp/ironman_join_exports")
MAX_KEEP_JOBS = 20
JOB_TTL_SECONDS = 7200.0

JOIN_EXPORT_PRESETS: dict[JoinExportPresetKey, JoinExportPresetMeta] = {
    "sales_order_bom": JoinExportPresetMeta(
        key="sales_order_bom",
        title="销售订单 × BOM 物料清单（71列完整版）",
        left_unit="sales_order",
        right_units=["mfg_bom", "scm_current_stock"],
        join_rule="成品物料编码 = BOM母件编码（未命中时按 项目编码 = BOM.wbsCode 兜底）",
        description=(
            "完整沿用原版 51 个 YonSuite 销售订单中文字段（含单据编号、自定义项与现存量可用量）"
            "+ 20 个 BOM 母子件字段，自动按 45,000 行/卷生成多卷 CSV 并输出订单×BOM关联核对报告。"
        ),
        column_count=71,
        default_part_size=45000,
    ),
    "sales_order_project_cost": JoinExportPresetMeta(
        key="sales_order_project_cost",
        title="销售订单 × 项目主档案 × 实际领料/委外汇总",
        left_unit="sales_order",
        right_units=["master_project", "scm_material_out", "mfg_subcontract_order"],
        join_rule="项目编码 = 项目档案编码 = 领料单/委外单项目编码",
        description="按销售订单明细串联项目立项档案、该项目累计实际领料成本与委外加工费，核对项目毛利底稿。",
        column_count=22,
        default_part_size=45000,
    ),
    "purchase_order_vendor_cost": JoinExportPresetMeta(
        key="purchase_order_vendor_cost",
        title="采购订单 × 供应商主档案 × 存货加权成本",
        left_unit="scm_purchase_order",
        right_units=["master_vendor", "fin_inventory_cost"],
        join_rule="供应商编码 = 供应商档案编码；物料编码 = 存货核算物料编码",
        description="串联采购订单明细、供应商主档信息与最新存货核算加权单价，核对采购价差与成本波动。",
        column_count=20,
        default_part_size=45000,
    ),
    "production_order_bom": JoinExportPresetMeta(
        key="production_order_bom",
        title="生产订单 × BOM 物料清单",
        left_unit="mfg_production_order",
        right_units=["mfg_bom"],
        join_rule="生产成品物料编码 = BOM母件编码（未命中时按项目 WBS-BOM 兜底）",
        description="按生产工单展开标准 BOM 子件单耗、损耗率与工单应领总需求量，支持车间领料核对。",
        column_count=28,
        default_part_size=45000,
    ),
}

PRESET_CN_FILE_PREFIX: dict[JoinExportPresetKey, str] = {
    "sales_order_bom": "销售订单与BOM聚合表",
    "sales_order_project_cost": "销售订单与项目实际成本汇总表",
    "purchase_order_vendor_cost": "采购订单与存货加权成本比对表",
    "production_order_bom": "生产订单与BOM标准用料表",
}

STATUS_MAP: dict[str, str] = {
    "ENDORDER": "已完成",
    "DELIVERGOODS": "待发货",
    "CONFIRMORDER": "待确认",
    "TAKEDELIVERY": "待收货",
    "PAYMONEY": "待付款",
    "OPPOSE": "已驳回",
    "CLOSE": "已关闭",
}

SO_HEADERS: tuple[str, ...] = (
    "累计预收款开票金额",
    "订单状态",
    "单据日期",
    "预开票",
    "销售类型",
    "累计收款金额",
    "累计发货金额",
    "累计出库金额",
    "项目编码",
    "项目名称",
    "创建人",
    "单据编号",
    "交易类型",
    "商品编码",
    "客户",
    "商品名称",
    "销售数量",
    "销售部门",
    "销售单位",
    "含税金额",
    "累计签收数量",
    "本币含税金额",
    "累计开票数量",
    "销售业务员",
    "累计已发货数量",
    "主计量",
    "数量",
    "含税成交价",
    "税率",
    "表体税额",
    "计划发货日期",
    "发货仓库",
    "已收款金额",
    "仓库需打印附件",
    "合同编号",
    "非项目项目名称",
    "是否特批",
    "是否安装",
    "目的地运输区域",
    "成本金额",
    "成本币种",
    "发运方式",
    "累计预收款开票税额",
    "发票类型",
    "始发地运输区域",
    "计划运输路线",
    "运输计划完成日期",
    "可用量",
    "即期外贸汇率",
    "客户物料编码",
    "MRP判断",
)

BOM_HEADERS: tuple[str, ...] = (
    "BOM匹配方式",
    "BOM版本号",
    "BOM母件编码",
    "BOM母件名称",
    "子件行号",
    "子件物料编码",
    "子件物料名称",
    "子件规格型号",
    "子件单位",
    "基本用量(分子)",
    "基础数量(分母)",
    "单位用量",
    "子件损耗率(%)",
    "固定损耗",
    "订单展开总需求量",
    "供应类型",
    "是否虚拟件",
    "提前期偏置(天)",
    "子件生效日期",
    "子件失效日期",
)


def _to_num(v: Any, fb: float = 0.0) -> float:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        f = float(v)
        return f if math.isfinite(f) else fb
    if isinstance(v, str):
        s = v.strip()
        if s:
            try:
                f = float(s)
                return f if math.isfinite(f) else fb
            except ValueError:
                return fb
    return fb


def _s_val(v: Any) -> str:
    if v is None or isinstance(v, (dict, list)):
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if not math.isfinite(v):
            return ""
        if v.is_integer():
            return str(int(v))
        return str(v)
    return str(v).strip()


def _b_cn(v: Any) -> str:
    if v is True or v in ("true", "True", 1, "1"):
        return "是"
    if v is False or v in ("false", "False", 0, "0"):
        return "否"
    return _s_val(v)


def _r2(n: float) -> float:
    return round(n, 2)


def _r4(n: float) -> float:
    return round(n, 4)


def _safe_json(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _as_obj(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _is_real_project_code(code: str) -> bool:
    return bool(code) and code.upper() not in ("FXM", "NONE", "NULL", "-", "无", "非项目")


@dataclass(slots=True)
class ParsedBomEdge:
    version_code: str
    parent_code: str
    parent_name: str
    line_no: str
    comp_code: str
    comp_name: str
    comp_model: str
    comp_unit: str
    num_qty: float
    den_qty: float
    unit_qty: float
    scrap_pct: float
    fixed_loss: float
    supply_type: str
    is_virtual: str
    advance_days: str
    eff_date: str
    exp_date: str


# 进程内 BOM 解析索引缓存（按 mfg_bom 有效总行数 + 最新同步时间自动失效，二次导出 <0.8s）
_BOM_CACHE_SIGNATURE: tuple[int, str] | None = None
_BOM_CACHE_BY_PARENT: dict[str, list[ParsedBomEdge]] = {}
_BOM_CACHE_BY_WBS: dict[str, list[ParsedBomEdge]] = {}
_BOM_CACHE_LOCK = asyncio.Lock()


def _parse_single_bom_edge(b: Any) -> tuple[str, str, ParsedBomEdge]:
    raw = _safe_json(b["raw_payload"])
    parent_code = _s_val(raw.get("productCode") or b["doc_code"])
    wbs_code = _s_val(raw.get("wbsCode") or b["project_code"])
    num_qty = _to_num(
        raw.get("BomComponent_numeratorQuantity")
        if raw.get("BomComponent_numeratorQuantity") is not None
        else raw.get("numeratorQuantity")
        if raw.get("numeratorQuantity") is not None
        else raw.get("BomComponent_quantity")
        if raw.get("BomComponent_quantity") is not None
        else b["qty"],
        0.0,
    )
    den_qty = (
        _to_num(
            raw.get("BomComponent_denominatorQuantity")
            if raw.get("BomComponent_denominatorQuantity") is not None
            else raw.get("denominatorQuantity"),
            1.0,
        )
        or 1.0
    )
    unit_qty = num_qty / den_qty if den_qty > 0 else num_qty
    scrap_pct = _to_num(
        raw.get("BomComponent_scrap")
        if raw.get("BomComponent_scrap") is not None
        else raw.get("bomComponent_costScrap")
        if raw.get("bomComponent_costScrap") is not None
        else raw.get("scrap"),
        0.0,
    )
    fixed_loss = _to_num(raw.get("bomComponent_mustLossQuantity"), 0.0)
    edge = ParsedBomEdge(
        version_code=_s_val(raw.get("versionCode") or raw.get("bomVersion")),
        parent_code=parent_code,
        parent_name=_s_val(raw.get("productName") or raw.get("wbsName")),
        line_no=_s_val(
            raw.get("bomComponent_lineNo")
            if raw.get("bomComponent_lineNo") is not None
            else raw.get("rowno")
        ),
        comp_code=_s_val(raw.get("bomComponent_productCode") or b["material_code"]),
        comp_name=_s_val(raw.get("bomComponent_productName") or b["material_name"]),
        comp_model=_s_val(raw.get("BomComponent_model") or raw.get("BomComponent_modelDescription")),
        comp_unit=_s_val(
            raw.get("BomComponent_bomUnitName")
            or raw.get("bomComponent_stockUnitName")
            or raw.get("bomUnitName")
        ),
        num_qty=_r4(num_qty),
        den_qty=_r4(den_qty),
        unit_qty=_r4(unit_qty),
        scrap_pct=_r4(scrap_pct),
        fixed_loss=_r4(fixed_loss),
        supply_type=_s_val(raw.get("BomComponent_supplyType")),
        is_virtual=_b_cn(raw.get("bomComponent_isVirtual")),
        advance_days=_s_val(raw.get("BomComponent_advanceDays")),
        eff_date=_s_val(raw.get("BomComponent_effectiveDate") or raw.get("effectiveDate"))[:10],
        exp_date=_s_val(raw.get("BomComponent_expiryDate") or raw.get("expiryDate"))[:10],
    )
    return parent_code, wbs_code, edge


async def _load_bom_index(
    db: AsyncSession,
    *,
    target_mats: set[str] | None = None,
    target_prjs: set[str] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> tuple[dict[str, list[ParsedBomEdge]], dict[str, list[ParsedBomEdge]]]:
    global _BOM_CACHE_SIGNATURE, _BOM_CACHE_BY_PARENT, _BOM_CACHE_BY_WBS

    sig_row = (
        await db.execute(
            text(
                """
                SELECT COUNT(*) AS cnt, COALESCE(MAX(synced_at)::text, '') AS max_ts
                FROM sync_ys_records
                WHERE unit_key = 'mfg_bom' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                """
            )
        )
    ).mappings().one()
    sig = (int(sig_row["cnt"] or 0), str(sig_row["max_ts"] or ""))

    if _BOM_CACHE_SIGNATURE == sig and (_BOM_CACHE_BY_PARENT or sig[0] == 0):
        if on_progress:
            on_progress(45, f"已命中 BOM 内存索引缓存（{sig[0]:,} 条母子件关系）")
        return _BOM_CACHE_BY_PARENT, _BOM_CACHE_BY_WBS

    # 若传入了主表实际出现的成品物料/项目集合（且数量 <= 500 项，如按月/按项目/按关键词导出），
    # 直接走索引定向加载匹配 BOM，耗时从 15s 降至 0.1~1.2s
    if (
        target_mats is not None
        and target_prjs is not None
        and (len(target_mats) + len(target_prjs)) <= 500
    ):
        lookup_codes = list(target_mats | target_prjs)
        if not lookup_codes:
            return {}, {}
        if on_progress:
            on_progress(25, f"正在按索引精准匹配 {len(lookup_codes)} 项物料/项目 BOM 明细…")
        rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_code, project_code, material_code, material_name, qty, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'mfg_bom'
                      AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                      AND (doc_code = ANY(:codes) OR project_code = ANY(:prjs))
                    """
                ),
                {"codes": lookup_codes, "prjs": list(target_prjs)},
            )
        ).mappings().all()
        by_parent: dict[str, list[ParsedBomEdge]] = {}
        by_wbs: dict[str, list[ParsedBomEdge]] = {}
        for r in rows:
            p_code, w_code, edge = _parse_single_bom_edge(r)
            if p_code:
                by_parent.setdefault(p_code, []).append(edge)
            if _is_real_project_code(w_code):
                by_wbs.setdefault(w_code, []).append(edge)
        return by_parent, by_wbs

    # 全量分批流式构建并缓存 BOM 索引，每 8,000 行上报进度并让出事件循环，保持服务丝滑响应
    async with _BOM_CACHE_LOCK:
        if _BOM_CACHE_SIGNATURE == sig and (_BOM_CACHE_BY_PARENT or sig[0] == 0):
            return _BOM_CACHE_BY_PARENT, _BOM_CACHE_BY_WBS

        total_bom = max(1, sig[0])
        if on_progress:
            on_progress(12, f"正在流式加载并构建 BOM 母子件索引（共 {sig[0]:,} 行）…")

        by_parent = {}
        by_wbs = {}
        processed = 0
        stmt = text(
            """
            SELECT doc_code, project_code, material_code, material_name, qty, raw_payload
            FROM sync_ys_records
            WHERE unit_key = 'mfg_bom'
              AND is_mock = false
              AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
            """
        ).execution_options(yield_per=8000)
        stream = await db.stream(stmt)
        async for chunk in stream.mappings().partitions(8000):
            for r in chunk:
                p_code, w_code, edge = _parse_single_bom_edge(r)
                if p_code:
                    by_parent.setdefault(p_code, []).append(edge)
                if _is_real_project_code(w_code):
                    by_wbs.setdefault(w_code, []).append(edge)
            processed += len(chunk)
            if on_progress:
                pct = min(48, 12 + int((processed / total_bom) * 36))
                on_progress(pct, f"正在构建 BOM 母子件索引：{processed:,} / {sig[0]:,} 行…")
            await asyncio.sleep(0)

        _BOM_CACHE_BY_PARENT = by_parent
        _BOM_CACHE_BY_WBS = by_wbs
        _BOM_CACHE_SIGNATURE = sig
        return _BOM_CACHE_BY_PARENT, _BOM_CACHE_BY_WBS


async def _fetch_filtered_left_rows(
    db: AsyncSession,
    *,
    unit_key: str,
    date_from: str | None,
    date_to: str | None,
    project_code: str | None,
    search: str | None,
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, doc_code, doc_date, org_name, partner_name, project_code,
                       owner_name, material_code, material_name, qty, amount, status, raw_payload
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                ORDER BY doc_date DESC NULLS LAST, id ASC
                """
            ),
            {"unit_key": unit_key},
        )
    ).mappings().all()

    from_s = (date_from or "").strip()[:10]
    to_s = (date_to or "").strip()[:10]
    prj_q = (project_code or "").strip().lower()
    kw_q = (search or "").strip().lower()

    matched: list[dict[str, Any]] = []
    for r in rows:
        raw = _safe_json(r["raw_payload"])
        doc_date = _s_val(
            raw.get("vouchdate")
            or raw.get("docDate")
            or r["doc_date"]
            or raw.get("auditTime")
            or raw.get("createTime")
        )[:10]
        if from_s and (not doc_date or doc_date < from_s):
            continue
        if to_s and (not doc_date or doc_date > to_s):
            continue

        doc_code = _s_val(raw.get("code") or r["doc_code"])
        prj_code = _s_val(
            raw.get("projectId_code")
            or raw.get("purchaseOrders_project_code")
            or raw.get("OrderProduct_projectCode")
            or raw.get("wbsCode")
            or raw.get("OrderProduct_wbsCode")
            or r["project_code"]
        )
        mat_code = _s_val(
            raw.get("productCode")
            or raw.get("skuCode")
            or raw.get("product_cCode")
            or raw.get("OrderProduct_productCode")
            or r["material_code"]
        )
        mat_name = _s_val(
            raw.get("productName")
            or raw.get("skuName")
            or raw.get("product_cName")
            or raw.get("OrderProduct_productName")
            or r["material_name"]
        )
        partner = _s_val(
            raw.get("agentId_name")
            or raw.get("vendor_name")
            or raw.get("invoiceVendor_name")
            or r["partner_name"]
        )

        if prj_q and prj_q not in prj_code.lower():
            continue
        if kw_q:
            hay = f"{doc_code} {prj_code} {partner} {mat_code} {mat_name}".lower()
            if kw_q not in hay:
                continue

        matched.append(
            {
                "row": r,
                "raw": raw,
                "doc_code": doc_code,
                "doc_date": doc_date,
                "prj_code": prj_code,
                "mat_code": mat_code,
                "mat_name": mat_name,
                "partner": partner,
            }
        )
    return matched


@dataclass
class JoinedBuildSummary:
    headers: list[str]
    left_count: int
    matched_left_count: int
    unmatched_left_count: int
    total_rows: int
    reconciliation: JoinExportOrderReconcileSummary
    missing_order_rows: list[dict[str, Any]]


async def _prepare_and_iter_joined_rows(
    db: AsyncSession,
    *,
    preset: JoinExportPresetKey,
    date_from: str | None,
    date_to: str | None,
    project_code: str | None,
    search: str | None,
    join_mode: str,
    emit_rows: bool,
    on_progress: Callable[[int, str], None] | None = None,
) -> tuple[JoinedBuildSummary, list[list[Any]]]:
    """沿用原版 ys-join-export.ts 全部 4 套关联逻辑，计算统计并按需生成导出行。"""
    meta = JOIN_EXPORT_PRESETS[preset]
    if on_progress:
        on_progress(5, f"正在读取并筛选【{meta.title}】主表数据…")

    left_items = await _fetch_filtered_left_rows(
        db,
        unit_key=meta.left_unit,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
    )

    is_inner = join_mode == "inner"
    matched_left = 0
    unmatched_left = 0
    total_rows = 0
    out_rows: list[list[Any]] = []

    all_order_info: dict[str, dict[str, Any]] = {}
    matched_order_codes: set[str] = set()

    if preset == "sales_order_bom":
        headers = [*SO_HEADERS, *BOM_HEADERS]
        target_mats = {it["mat_code"] for it in left_items if it["mat_code"]}
        target_prjs = {
            it["prj_code"] for it in left_items if _is_real_project_code(it["prj_code"])
        }
        bom_by_parent, bom_by_wbs = await _load_bom_index(
            db,
            target_mats=target_mats,
            target_prjs=target_prjs,
            on_progress=on_progress,
        )

        avail_by_mat: dict[str, float] = {}
        if emit_rows and left_items:
            stock_rows = (
                await db.execute(
                    text(
                        """
                        SELECT material_code, raw_payload
                        FROM sync_ys_records
                        WHERE unit_key = 'scm_current_stock'
                          AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                        """
                    )
                )
            ).mappings().all()
            for st in stock_rows:
                sr = _safe_json(st["raw_payload"])
                mc = _s_val(st["material_code"] or sr.get("product_code") or sr.get("productCode"))
                if not mc:
                    continue
                aq = _to_num(
                    sr.get("availableqty")
                    if sr.get("availableqty") is not None
                    else sr.get("currentqty"),
                    0.0,
                )
                avail_by_mat[mc] = _r4(avail_by_mat.get(mc, 0.0) + aq)

        for it in left_items:
            so = it["row"]
            raw = it["raw"]
            order_no = it["doc_code"]
            mat_code = it["mat_code"]
            prj_code = it["prj_code"]
            prj_name = _s_val(raw.get("projectId_name") or raw.get("wbsName"))
            raw_status = _s_val(
                raw.get("nextStatusName")
                or raw.get("nextStatus")
                or raw.get("statusCode")
                or so["status"]
            )
            status_cn = STATUS_MAP.get(raw_status, raw_status)
            ori_sum = _to_num(
                raw.get("oriSum") if raw.get("oriSum") is not None else so["amount"], 0.0
            )
            owner_name = _s_val(raw.get("corpContactUserName") or so["owner_name"])
            dept_name = _s_val(raw.get("saleDepartmentId_name"))

            if order_no and order_no not in all_order_info:
                all_order_info[order_no] = {
                    "doc_code": order_no,
                    "doc_date": it["doc_date"],
                    "status": status_cn,
                    "partner_name": it["partner"],
                    "project_code": prj_code,
                    "project_name": prj_name,
                    "dept_name": dept_name,
                    "owner_name": owner_name,
                    "material_code": mat_code,
                    "material_name": it["mat_name"],
                    "amount": _r2(ori_sum),
                }

            boms = bom_by_parent.get(mat_code) if mat_code else None
            match_mode = "成品BOM匹配"
            if not boms and _is_real_project_code(prj_code):
                boms = bom_by_wbs.get(prj_code)
                match_mode = "项目WBS-BOM匹配"

            if not boms:
                unmatched_left += 1
                if is_inner:
                    continue
            else:
                matched_left += 1
                if order_no:
                    matched_order_codes.add(order_no)

            if not emit_rows:
                total_rows += len(boms) if boms else 1
                continue

            odc = _as_obj(raw.get("orderDefineCharacter"))
            oddc = _as_obj(raw.get("orderDetailDefineCharacter"))
            odp = _as_obj(raw.get("orderDetailPrices"))
            op = _as_obj(raw.get("orderPrices"))

            def get_odc(k: str, _raw: dict[str, Any] = raw, _odc: dict[str, Any] = odc) -> Any:
                v = _raw.get(f"orderDefineCharacter__{k}")
                return v if v is not None else _odc.get(k)

            def get_oddc(k: str, _raw: dict[str, Any] = raw, _oddc: dict[str, Any] = oddc) -> Any:
                v = _raw.get(f"orderDetailDefineCharacter__{k}")
                return v if v is not None else _oddc.get(k)

            qty = _to_num(raw.get("qty") if raw.get("qty") is not None else so["qty"], 0.0)
            sub_qty = _to_num(raw.get("subQty"), qty)
            nat_sum = _to_num(
                odp.get("natSum")
                if odp.get("natSum") is not None
                else op.get("payMoneyDomestic"),
                ori_sum,
            )
            ori_tax_up = _to_num(
                raw.get("oriTaxUnitPrice"), _r4(ori_sum / qty) if qty > 0 else 0.0
            )
            ori_tax = _to_num(
                odp.get("oriTax") if odp.get("oriTax") is not None else odp.get("natTax"), 0.0
            )

            so_cols: list[Any] = [
                _r2(_to_num(raw.get("advRecInvMoney"), 0.0)),
                status_cn,
                it["doc_date"],
                _b_cn(raw.get("isAdvRecInv")),
                _s_val(get_odc("TR05_name") or raw.get("bizFlow_name")),
                _r2(_to_num(raw.get("collectMoney"), 0.0)),
                _r2(
                    _to_num(
                        op.get("sendSumMoney")
                        if op.get("sendSumMoney") is not None
                        else raw.get("sendPayMoney"),
                        0.0,
                    )
                ),
                _r2(
                    _to_num(
                        op.get("outBoundSumMoney")
                        if op.get("outBoundSumMoney") is not None
                        else raw.get("totalOutStockOriTaxMoney"),
                        0.0,
                    )
                ),
                prj_code,
                prj_name,
                _s_val(raw.get("creator")),
                order_no,
                _s_val(raw.get("transactionTypeId_name")),
                mat_code,
                it["partner"],
                it["mat_name"],
                _r4(sub_qty),
                dept_name,
                _s_val(raw.get("productAuxUnitName") or raw.get("qtyName")),
                _r2(ori_sum),
                _r4(_to_num(raw.get("takeQuantity"), 0.0)),
                _r2(nat_sum),
                _r4(_to_num(raw.get("invoiceQty"), 0.0)),
                owner_name,
                _r4(_to_num(raw.get("sendQty"), 0.0)),
                _s_val(raw.get("productUnitName")),
                _r4(qty),
                _r4(ori_tax_up),
                _to_num(raw.get("taxRate"), 13.0),
                _r2(ori_tax),
                _s_val(raw.get("consignTime") or raw.get("sendDate"))[:10],
                _s_val(
                    raw.get("stockId_name")
                    or raw.get("warehouseName")
                    or raw.get("stockOrgId_name")
                ),
                _r2(
                    _to_num(
                        raw.get("collectMoney")
                        if raw.get("collectMoney") is not None
                        else raw.get("totalMoney"),
                        0.0,
                    )
                ),
                _b_cn(get_odc("TR48")),
                _s_val(get_odc("TR20")),
                _s_val(get_odc("TR21")),
                _b_cn(get_odc("TR22")),
                _b_cn(get_odc("TR32")),
                _s_val(
                    raw.get("destRegionName")
                    or raw.get("destinationAreaName")
                    or raw.get("receiveRegionName")
                ),
                _r2(
                    _to_num(
                        raw.get("costAmt")
                        if raw.get("costAmt") is not None
                        else raw.get("saleCost"),
                        0.0,
                    )
                ),
                _s_val(raw.get("costCurrencyName") or op.get("domesticName") or "人民币"),
                _s_val(
                    raw.get("shippingChoiceId_name")
                    or raw.get("transportTypeName")
                    or raw.get("deliveryModeName")
                ),
                _r2(_to_num(raw.get("advRecInvTaxMoney"), 0.0)),
                _s_val(raw.get("bdInvoiceTypeName")),
                _s_val(
                    raw.get("origRegionName")
                    or raw.get("originAreaName")
                    or raw.get("startRegionName")
                ),
                _s_val(raw.get("planTransRouteName") or raw.get("transRouteName")),
                _s_val(raw.get("transPlanFinishDate") or raw.get("planArrivalDate"))[:10],
                avail_by_mat.get(mat_code, 0.0),
                _s_val(get_odc("TR65") if get_odc("TR65") is not None else op.get("exchRate")),
                _s_val(get_oddc("TR18")),
                _s_val(get_oddc("TR52")),
            ]

            if not boms:
                out_rows.append([*so_cols, "无BOM", *([""] * (len(BOM_HEADERS) - 1))])
                total_rows += 1
            else:
                for b in boms:
                    total_req = _r4(
                        qty * b.unit_qty * (1.0 + b.scrap_pct / 100.0) + b.fixed_loss
                    )
                    out_rows.append(
                        [
                            *so_cols,
                            match_mode,
                            b.version_code,
                            b.parent_code,
                            b.parent_name,
                            b.line_no,
                            b.comp_code,
                            b.comp_name,
                            b.comp_model,
                            b.comp_unit,
                            b.num_qty,
                            b.den_qty,
                            b.unit_qty,
                            b.scrap_pct,
                            b.fixed_loss,
                            total_req,
                            b.supply_type,
                            b.is_virtual,
                            b.advance_days,
                            b.eff_date,
                            b.exp_date,
                        ]
                    )
                    total_rows += 1

    elif preset == "sales_order_project_cost":
        headers = [
            "单据编号",
            "单据日期",
            "订单状态",
            "客户名称",
            "销售业务员",
            "项目编码",
            "项目档案名称",
            "项目档案命中",
            "项目所属组织",
            "商品编码",
            "商品名称",
            "订购数量",
            "已发数量",
            "含税金额",
            "无税金额",
            "税率(%)",
            "项目累计领料笔数",
            "项目累计实际领料成本",
            "项目累计委外加工费",
            "项目实际材料+委外合计",
            "订单参考成本",
            "销售组织",
        ]
        if on_progress:
            on_progress(25, "正在加载项目档案、材料出库与委外成本台账…")
        prj_rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_code, project_code, org_name, partner_name, material_name, status, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'master_project' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        mat_out_rows = (
            await db.execute(
                text(
                    """
                    SELECT project_code, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'scm_material_out' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        sub_rows = (
            await db.execute(
                text(
                    """
                    SELECT project_code, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'mfg_subcontract_order' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()

        prj_map: dict[str, dict[str, str]] = {}
        for p in prj_rows:
            r = _safe_json(p["raw_payload"])
            code = _s_val(p["project_code"] or p["doc_code"] or r.get("code"))
            if code:
                prj_map[code] = {
                    "name": _s_val(
                        r.get("name") or p["material_name"] or p["partner_name"] or code
                    ),
                    "org": _s_val(p["org_name"] or r.get("orgName")),
                }

        mat_cost_by_prj: dict[str, list[float]] = {}
        for m in mat_out_rows:
            r = _safe_json(m["raw_payload"])
            pc = _s_val(m["project_code"] or r.get("wbsCode") or r.get("project_code"))
            if not _is_real_project_code(pc):
                continue
            amt = _to_num(
                r.get("natMoney") if r.get("natMoney") is not None else m["amount"], 0.0
            )
            acc = mat_cost_by_prj.setdefault(pc, [0.0, 0.0])
            acc[0] += amt
            acc[1] += 1.0

        sub_cost_by_prj: dict[str, float] = {}
        for s in sub_rows:
            r = _safe_json(s["raw_payload"])
            pc = _s_val(s["project_code"] or r.get("OrderProduct_projectCode") or r.get("wbsCode"))
            if not _is_real_project_code(pc):
                continue
            amt = _to_num(
                r.get("netMoneyFC") if r.get("netMoneyFC") is not None else s["amount"], 0.0
            )
            sub_cost_by_prj[pc] = sub_cost_by_prj.get(pc, 0.0) + amt

        for it in left_items:
            so = it["row"]
            raw = it["raw"]
            order_no = it["doc_code"]
            pc = it["prj_code"]
            prj = prj_map.get(pc) if _is_real_project_code(pc) else None
            mat_stat = mat_cost_by_prj.get(pc) if _is_real_project_code(pc) else None
            sub_cost = sub_cost_by_prj.get(pc, 0.0) if _is_real_project_code(pc) else 0.0
            is_hit = bool(prj or mat_stat or sub_cost > 0)
            ori_sum = _to_num(
                raw.get("oriSum") if raw.get("oriSum") is not None else so["amount"], 0.0
            )
            raw_st = _s_val(raw.get("nextStatusName") or raw.get("nextStatus") or so["status"])

            if order_no and order_no not in all_order_info:
                all_order_info[order_no] = {
                    "doc_code": order_no,
                    "doc_date": it["doc_date"],
                    "status": STATUS_MAP.get(raw_st, raw_st),
                    "partner_name": it["partner"],
                    "project_code": pc,
                    "project_name": prj["name"] if prj else "",
                    "dept_name": _s_val(raw.get("saleDepartmentId_name")),
                    "owner_name": _s_val(raw.get("corpContactUserName") or so["owner_name"]),
                    "material_code": it["mat_code"],
                    "material_name": it["mat_name"],
                    "amount": _r2(ori_sum),
                }

            if is_hit:
                matched_left += 1
                if order_no:
                    matched_order_codes.add(order_no)
            else:
                unmatched_left += 1
                if is_inner:
                    continue

            total_rows += 1
            if not emit_rows:
                continue

            tax_rate = _to_num(raw.get("taxRate"), 13.0)
            ex_tax = _r2(ori_sum / (1.0 + tax_rate / 100.0)) if ori_sum > 0 else 0.0
            mat_cost = _r2(mat_stat[0]) if mat_stat else 0.0
            mat_cnt = int(mat_stat[1]) if mat_stat else 0
            out_rows.append(
                [
                    order_no,
                    it["doc_date"],
                    STATUS_MAP.get(raw_st, raw_st),
                    it["partner"],
                    _s_val(raw.get("corpContactUserName") or so["owner_name"]),
                    pc,
                    prj["name"] if prj else "",
                    "已命中项目档案" if prj else "未命中档案",
                    prj["org"] if prj else "",
                    it["mat_code"],
                    it["mat_name"],
                    _r4(_to_num(raw.get("qty") if raw.get("qty") is not None else so["qty"], 0.0)),
                    _r4(_to_num(raw.get("sendQty"), 0.0)),
                    _r2(ori_sum),
                    ex_tax,
                    tax_rate,
                    mat_cnt,
                    mat_cost,
                    _r2(sub_cost),
                    _r2(mat_cost + sub_cost),
                    _r2(_to_num(raw.get("costAmt"), 0.0)),
                    _s_val(so["org_name"]),
                ]
            )

    elif preset == "purchase_order_vendor_cost":
        headers = [
            "采购订单号",
            "单据日期",
            "项目编码",
            "供应商编码",
            "供应商名称",
            "供应商档案命中",
            "物料编码",
            "物料名称",
            "币种",
            "计价数量",
            "税率(%)",
            "采购无税单价",
            "采购含税单价",
            "采购无税金额",
            "采购含税金额",
            "存货核算加权单价",
            "存货核算日期",
            "采购无税价-存货加权价差",
            "单据状态",
            "采购组织",
        ]
        if on_progress:
            on_progress(25, "正在加载供应商档案与存货核算期间结存单价…")
        vendor_rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_code, partner_name, status, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'master_vendor' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()
        inv_rows = (
            await db.execute(
                text(
                    """
                    SELECT doc_date, material_code, qty, amount, raw_payload
                    FROM sync_ys_records
                    WHERE unit_key = 'fin_inventory_cost' AND is_mock = false AND COALESCE(status, '') <> 'DELETED' AND COALESCE(sync_status, 'active') = 'active'
                    """
                )
            )
        ).mappings().all()

        vendor_by_code: dict[str, str] = {}
        for v in vendor_rows:
            r = _safe_json(v["raw_payload"])
            code = _s_val(r.get("code") or v["doc_code"])
            if code:
                vendor_by_code[code] = _s_val(r.get("name") or v["partner_name"])

        inv_price_by_mat: dict[str, tuple[float, str]] = {}
        for ic in inv_rows:
            r = _safe_json(ic["raw_payload"])
            mc = _s_val(ic["material_code"] or r.get("productCode"))
            if not mc:
                continue
            p = _to_num(r.get("price"), 0.0)
            if p <= 0 and _to_num(ic["qty"], 0.0) > 0:
                p = _to_num(ic["amount"], 0.0) / _to_num(ic["qty"], 1.0)
            if p <= 0:
                continue
            d = _s_val(ic["doc_date"])[:10]
            prev = inv_price_by_mat.get(mc)
            if prev is None or d >= prev[1]:
                inv_price_by_mat[mc] = (_r4(p), d)

        for it in left_items:
            po = it["row"]
            raw = it["raw"]
            order_no = it["doc_code"]
            v_code = _s_val(raw.get("vendor_code") or raw.get("vendorCode") or raw.get("vendor"))
            mat_code = it["mat_code"]
            v_name = vendor_by_code.get(v_code) if v_code else None
            inv_info = inv_price_by_mat.get(mat_code) if mat_code else None
            is_hit = bool(v_name is not None or inv_info is not None)

            if order_no and order_no not in all_order_info:
                all_order_info[order_no] = {
                    "doc_code": order_no,
                    "doc_date": it["doc_date"],
                    "status": _s_val(po["status"]),
                    "partner_name": it["partner"] or (v_name or ""),
                    "project_code": it["prj_code"],
                    "project_name": "",
                    "dept_name": "",
                    "owner_name": _s_val(po["owner_name"]),
                    "material_code": mat_code,
                    "material_name": it["mat_name"],
                    "amount": _r2(_to_num(po["amount"], 0.0)),
                }

            if is_hit:
                matched_left += 1
                if order_no:
                    matched_order_codes.add(order_no)
            else:
                unmatched_left += 1
                if is_inner:
                    continue

            total_rows += 1
            if not emit_rows:
                continue

            qty = _to_num(
                raw.get("priceQty")
                if raw.get("priceQty") is not None
                else raw.get("qty")
                if raw.get("qty") is not None
                else po["qty"],
                0.0,
            )
            tax_rate = _to_num(raw.get("taxRate"), 13.0)
            up_ex = _to_num(
                raw.get("natUnitPrice")
                if raw.get("natUnitPrice") is not None
                else raw.get("oriUnitPrice"),
                0.0,
            )
            up_inc = _to_num(
                raw.get("natTaxUnitPrice")
                if raw.get("natTaxUnitPrice") is not None
                else raw.get("oriTaxUnitPrice"),
                0.0,
            )
            if up_ex <= 0 and up_inc > 0:
                up_ex = up_inc / (1.0 + tax_rate / 100.0)
            if up_inc <= 0 and up_ex > 0:
                up_inc = up_ex * (1.0 + tax_rate / 100.0)

            out_rows.append(
                [
                    order_no,
                    it["doc_date"],
                    it["prj_code"],
                    v_code,
                    it["partner"] or (v_name or ""),
                    "已命中" if v_name is not None else "未命中",
                    mat_code,
                    it["mat_name"],
                    _s_val(raw.get("natCurrency_code") or raw.get("currency_code") or "CNY"),
                    _r4(qty),
                    tax_rate,
                    _r4(up_ex),
                    _r4(up_inc),
                    _r2(qty * up_ex),
                    _r2(qty * up_inc),
                    inv_info[0] if inv_info else "",
                    inv_info[1] if inv_info else "",
                    _r4(up_ex - inv_info[0]) if inv_info else "",
                    _s_val(po["status"]),
                    _s_val(po["org_name"]),
                ]
            )

    else:
        # production_order_bom (28 列)
        headers = [
            "生产订单号",
            "单据日期",
            "项目编码",
            "成品物料编码",
            "成品物料名称",
            "计划生产数量",
            "单据状态",
            "生产组织",
            *BOM_HEADERS,
        ]
        target_mats = {it["mat_code"] for it in left_items if it["mat_code"]}
        target_prjs = {
            it["prj_code"] for it in left_items if _is_real_project_code(it["prj_code"])
        }
        bom_by_parent, bom_by_wbs = await _load_bom_index(
            db,
            target_mats=target_mats,
            target_prjs=target_prjs,
            on_progress=on_progress,
        )
        for it in left_items:
            mo = it["row"]
            raw = it["raw"]
            order_no = it["doc_code"]
            mat_code = it["mat_code"]
            prj_code = it["prj_code"]
            qty = _to_num(
                raw.get("OrderProduct_quantity")
                if raw.get("OrderProduct_quantity") is not None
                else mo["qty"],
                0.0,
            )

            if order_no and order_no not in all_order_info:
                all_order_info[order_no] = {
                    "doc_code": order_no,
                    "doc_date": it["doc_date"],
                    "status": _s_val(mo["status"]),
                    "partner_name": it["partner"],
                    "project_code": prj_code,
                    "project_name": "",
                    "dept_name": _s_val(raw.get("departmentName")),
                    "owner_name": _s_val(mo["owner_name"]),
                    "material_code": mat_code,
                    "material_name": it["mat_name"],
                    "amount": 0.0,
                }

            boms = bom_by_parent.get(mat_code) if mat_code else None
            match_mode = "成品BOM匹配"
            if not boms and _is_real_project_code(prj_code):
                boms = bom_by_wbs.get(prj_code)
                match_mode = "项目WBS-BOM匹配"

            if not boms:
                unmatched_left += 1
                if is_inner:
                    continue
            else:
                matched_left += 1
                if order_no:
                    matched_order_codes.add(order_no)

            if not emit_rows:
                total_rows += len(boms) if boms else 1
                continue

            mo_cols: list[Any] = [
                order_no,
                it["doc_date"],
                prj_code,
                mat_code,
                it["mat_name"],
                _r4(qty),
                _s_val(mo["status"]),
                _s_val(mo["org_name"]),
            ]
            if not boms:
                out_rows.append([*mo_cols, "无BOM", *([""] * (len(BOM_HEADERS) - 1))])
                total_rows += 1
            else:
                for b in boms:
                    total_req = _r4(
                        qty * b.unit_qty * (1.0 + b.scrap_pct / 100.0) + b.fixed_loss
                    )
                    out_rows.append(
                        [
                            *mo_cols,
                            match_mode,
                            b.version_code,
                            b.parent_code,
                            b.parent_name,
                            b.line_no,
                            b.comp_code,
                            b.comp_name,
                            b.comp_model,
                            b.comp_unit,
                            b.num_qty,
                            b.den_qty,
                            b.unit_qty,
                            b.scrap_pct,
                            b.fixed_loss,
                            total_req,
                            b.supply_type,
                            b.is_virtual,
                            b.advance_days,
                            b.eff_date,
                            b.exp_date,
                        ]
                    )
                    total_rows += 1

    missing_order_rows = [
        info for code, info in all_order_info.items() if code not in matched_order_codes
    ]
    reconcile = JoinExportOrderReconcileSummary(
        unique_order_count=len(all_order_info),
        matched_order_count=len(matched_order_codes),
        missing_order_count=len(missing_order_rows),
        missing_sample_orders=missing_order_rows[:20],
    )
    summary = JoinedBuildSummary(
        headers=headers,
        left_count=len(left_items),
        matched_left_count=matched_left,
        unmatched_left_count=unmatched_left,
        total_rows=total_rows,
        reconciliation=reconcile,
        missing_order_rows=missing_order_rows,
    )
    return summary, out_rows


async def preview_join_export(
    db: AsyncSession,
    *,
    preset: JoinExportPresetKey,
    date_from: str | None = None,
    date_to: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
    join_mode: str = "left",
    part_size: int = 45000,
) -> JoinExportPreviewData:
    eff_part_size = max(100, min(50000, int(part_size or 45000)))
    summary, _ = await _prepare_and_iter_joined_rows(
        db,
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
        join_mode=join_mode,
        emit_rows=False,
    )
    total_rows = summary.total_rows
    total_parts = max(1, math.ceil(total_rows / eff_part_size)) if total_rows > 0 else 0
    parts = [
        JoinExportPartRange(
            part=p,
            from_row=(p - 1) * eff_part_size + 1,
            to_row=min(total_rows, p * eff_part_size),
            row_count=max(0, min(total_rows, p * eff_part_size) - ((p - 1) * eff_part_size)),
        )
        for p in range(1, total_parts + 1)
    ]
    return JoinExportPreviewData(
        preset=preset,
        column_count=len(summary.headers),
        left_count=summary.left_count,
        matched_left_count=summary.matched_left_count,
        unmatched_left_count=summary.unmatched_left_count,
        total_rows=total_rows,
        part_size=eff_part_size,
        total_pages=total_parts,
        total_parts=total_parts,
        parts=parts,
        reconciliation=summary.reconciliation,
    )


async def stream_join_export_csv(
    db: AsyncSession,
    *,
    preset: JoinExportPresetKey,
    date_from: str | None = None,
    date_to: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
    join_mode: str = "left",
    part: int = 1,
    part_size: int = 45000,
) -> AsyncGenerator[bytes, None]:
    """按指定卷号流式输出 UTF-8 BOM 完整联表 CSV（保持 /join-export/download 向后兼容）。"""
    eff_part_size = max(100, min(50000, int(part_size or 45000)))
    summary, all_rows = await _prepare_and_iter_joined_rows(
        db,
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
        join_mode=join_mode,
        emit_rows=True,
    )

    header_buf = io.StringIO()
    header_buf.write("\ufeff")
    csv.writer(header_buf).writerow(summary.headers)
    yield header_buf.getvalue().encode("utf-8")

    start_idx = (max(1, part) - 1) * eff_part_size
    end_idx = start_idx + eff_part_size
    slice_rows = all_rows[start_idx:end_idx]

    chunk_size = 2000
    for idx in range(0, len(slice_rows), chunk_size):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerows(slice_rows[idx : idx + chunk_size])
        yield buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# 多卷文件异步生成任务管理器（点击“开始”后自动按 45,000 行生成多卷 CSV + 关联差异核对报告）
# ---------------------------------------------------------------------------


@dataclass
class _ExportJobRecord:
    data: JoinExportJobData
    job_dir: Path
    file_paths: dict[str, tuple[Path, str]]
    created_mono: float


_EXPORT_JOBS: dict[str, _ExportJobRecord] = {}
_EXPORT_JOB_TASKS: dict[str, asyncio.Task[None]] = {}


def _cleanup_old_export_jobs() -> None:
    now_mono = time.monotonic()
    expired = [
        jid
        for jid, rec in _EXPORT_JOBS.items()
        if (now_mono - rec.created_mono) > JOB_TTL_SECONDS
        and rec.data.status in ("completed", "failed")
    ]
    for jid in expired:
        rec = _EXPORT_JOBS.pop(jid, None)
        _EXPORT_JOB_TASKS.pop(jid, None)
        if rec and rec.job_dir.exists():
            shutil.rmtree(rec.job_dir, ignore_errors=True)

    if len(_EXPORT_JOBS) > MAX_KEEP_JOBS:
        finished = sorted(
            (
                (jid, rec)
                for jid, rec in _EXPORT_JOBS.items()
                if rec.data.status in ("completed", "failed")
            ),
            key=lambda x: x[1].created_mono,
        )
        for jid, rec in finished[: max(0, len(_EXPORT_JOBS) - MAX_KEEP_JOBS)]:
            _EXPORT_JOBS.pop(jid, None)
            _EXPORT_JOB_TASKS.pop(jid, None)
            if rec.job_dir.exists():
                shutil.rmtree(rec.job_dir, ignore_errors=True)


def _write_csv_file_sync(path: Path, headers: list[str], rows: list[list[Any]]) -> int:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
    return path.stat().st_size


def _write_reconcile_csv_sync(
    path: Path,
    preset_title: str,
    reconcile: JoinExportOrderReconcileSummary,
    missing_rows: list[dict[str, Any]],
) -> int:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "单据编号",
                "单据日期",
                "订单状态",
                "客户/往来单位",
                "项目编码",
                "项目名称",
                "销售部门",
                "业务员/负责人",
                "商品/物料编码",
                "商品/物料名称",
                "含税金额",
                "差异类型",
                "核对汇总快照",
            ]
        )
        summary_note = (
            f"{preset_title}｜去重主单总数={reconcile.unique_order_count}，"
            f"已成功匹配={reconcile.matched_order_count}，"
            f"缺失关联单数={reconcile.missing_order_count}"
        )
        if not missing_rows:
            writer.writerow(
                ["—", "", "", "", "", "", "", "", "", "", 0, "全部订单均已成功匹配关联数据", summary_note]
            )
        else:
            for idx, r in enumerate(missing_rows):
                writer.writerow(
                    [
                        r.get("doc_code", ""),
                        r.get("doc_date", ""),
                        r.get("status", ""),
                        r.get("partner_name", ""),
                        r.get("project_code", ""),
                        r.get("project_name", ""),
                        r.get("dept_name", ""),
                        r.get("owner_name", ""),
                        r.get("material_code", ""),
                        r.get("material_name", ""),
                        r.get("amount", 0.0),
                        "缺失BOM/关联聚合数据（需核查补录）",
                        summary_note if idx == 0 else "",
                    ]
                )
    return path.stat().st_size


async def start_join_export_job(
    *,
    preset: JoinExportPresetKey,
    date_from: str | None = None,
    date_to: str | None = None,
    project_code: str | None = None,
    search: str | None = None,
    join_mode: str = "left",
    part_size: int = 45000,
) -> JoinExportJobData:
    _cleanup_old_export_jobs()
    meta = JOIN_EXPORT_PRESETS[preset]
    eff_part_size = max(100, min(50000, int(part_size or 45000)))
    job_id = f"jexp-{uuid.uuid4().hex[:16]}"
    job_dir = EXPORT_TMP_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(UTC).replace(tzinfo=None).isoformat()

    job_data = JoinExportJobData(
        job_id=job_id,
        preset=preset,
        preset_title=meta.title,
        status="running",
        progress_pct=3,
        stage_label="任务已启动，正在读取主表与关联镜像数据…",
        part_size=eff_part_size,
        column_count=meta.column_count,
        created_at=now_iso,
    )
    rec = _ExportJobRecord(
        data=job_data,
        job_dir=job_dir,
        file_paths={},
        created_mono=time.monotonic(),
    )
    _EXPORT_JOBS[job_id] = rec

    year_prefix = (date_from or "")[:4]
    date_tag = f"{year_prefix}年" if (year_prefix.isdigit() and (date_to or "")[:4] == year_prefix) else f"{date.today().isoformat()}_"
    cn_prefix = PRESET_CN_FILE_PREFIX[preset]

    async def _runner() -> None:
        try:
            def _on_prog(pct: int, label: str) -> None:
                rec.data.progress_pct = max(rec.data.progress_pct, min(95, pct))
                rec.data.stage_label = label

            async with MainSessionLocal() as bg_db:
                summary, all_rows = await _prepare_and_iter_joined_rows(
                    bg_db,
                    preset=preset,
                    date_from=date_from,
                    date_to=date_to,
                    project_code=project_code,
                    search=search,
                    join_mode=join_mode,
                    emit_rows=True,
                    on_progress=_on_prog,
                )

            total_rows = summary.total_rows
            total_parts = max(1, math.ceil(total_rows / eff_part_size)) if total_rows > 0 else 0
            rec.data.column_count = len(summary.headers)
            rec.data.left_count = summary.left_count
            rec.data.matched_left_count = summary.matched_left_count
            rec.data.unmatched_left_count = summary.unmatched_left_count
            rec.data.total_rows = total_rows
            rec.data.total_parts = total_parts
            rec.data.reconciliation = summary.reconciliation

            generated_files: list[JoinExportGeneratedFile] = []
            for p in range(1, total_parts + 1):
                from_idx = (p - 1) * eff_part_size
                to_idx = min(total_rows, p * eff_part_size)
                part_rows = all_rows[from_idx:to_idx]
                rec.data.stage_label = (
                    f"正在写入第 {p} / {total_parts} 卷 CSV 文件"
                    f"（第 {from_idx + 1:,}~{to_idx:,} 行）…"
                )
                rec.data.progress_pct = min(96, 52 + int((p - 1) / max(1, total_parts) * 42))
                await asyncio.sleep(0)

                file_key = f"part{p}"
                dl_filename = f"{date_tag}{cn_prefix}_第{p}卷.csv"
                disk_path = job_dir / f"part_{p:02d}.csv"
                size_bytes = await asyncio.to_thread(
                    _write_csv_file_sync, disk_path, summary.headers, part_rows
                )
                rec.file_paths[file_key] = (disk_path, dl_filename)
                generated_files.append(
                    JoinExportGeneratedFile(
                        file_key=file_key,
                        kind="volume",
                        part=p,
                        filename=dl_filename,
                        from_row=from_idx + 1,
                        to_row=to_idx,
                        row_count=len(part_rows),
                        size_bytes=size_bytes,
                    )
                )
                rec.data.files = list(generated_files)
                rec.data.completed_parts = p
                rec.data.generated_rows = to_idx

            # 同步输出《关联差异核对与缺失BOM/关联主单明细.csv》（直接承接用户离线核对脚本能力）
            if summary.reconciliation.unique_order_count > 0:
                rec.data.stage_label = "正在生成订单×BOM关联差异核对明细文件…"
                rec_filename = f"{date_tag}{cn_prefix}_关联差异核对明细.csv"
                rec_disk_path = job_dir / "reconcile_diff.csv"
                rec_bytes = await asyncio.to_thread(
                    _write_reconcile_csv_sync,
                    rec_disk_path,
                    meta.title,
                    summary.reconciliation,
                    summary.missing_order_rows,
                )
                rec.file_paths["reconcile"] = (rec_disk_path, rec_filename)
                generated_files.append(
                    JoinExportGeneratedFile(
                        file_key="reconcile",
                        kind="reconcile",
                        part=None,
                        filename=rec_filename,
                        from_row=1 if summary.missing_order_rows else 0,
                        to_row=len(summary.missing_order_rows),
                        row_count=len(summary.missing_order_rows),
                        size_bytes=rec_bytes,
                    )
                )
                rec.data.files = list(generated_files)

            rec.data.progress_pct = 100
            rec.data.status = "completed"
            rec.data.finished_at = datetime.now(UTC).replace(tzinfo=None).isoformat()
            if total_rows == 0:
                rec.data.stage_label = "当前筛选条件下命中 0 行，未产生分卷文件。"
            else:
                rec.data.stage_label = (
                    f"全部生成完成：共 {total_parts} 个分卷 CSV（合计 {total_rows:,} 行，每卷 ≤{eff_part_size:,} 行），"
                    "请点击下方文件列表直接下载。"
                )
        except Exception as exc:
            logger.exception("Join export job %s failed", job_id)
            rec.data.status = "failed"
            rec.data.error = str(exc)[:400]
            rec.data.stage_label = f"生成失败：{rec.data.error}"
            rec.data.finished_at = datetime.now(UTC).replace(tzinfo=None).isoformat()
        finally:
            _EXPORT_JOB_TASKS.pop(job_id, None)

    task = asyncio.create_task(_runner(), name=f"join-export-{job_id}")
    _EXPORT_JOB_TASKS[job_id] = task
    return rec.data


def get_join_export_job(job_id: str) -> JoinExportJobData:
    rec = _EXPORT_JOBS.get(job_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到导出任务或临时文件已过期清理: {job_id}",
        )
    return rec.data


def resolve_join_export_job_file(job_id: str, file_key: str) -> tuple[Path, str]:
    rec = _EXPORT_JOBS.get(job_id)
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到导出任务或临时文件已过期清理: {job_id}",
        )
    entry = rec.file_paths.get(file_key)
    if entry is None or not entry[0].exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"分卷文件尚未生成完成或不存在: {file_key}",
        )
    return entry
