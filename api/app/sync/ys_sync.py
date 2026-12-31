import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
import zlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.sync.table_registry import (
    compute_record_keys,
    ensure_keys_backfilled,
    get_table_meta,
)

logger = logging.getLogger("ironman.sync.ys")

# 活跃后台同步任务注册表（按 domain 去重）与全局并发信号量（最多同时运行 4 个后台同步，大表不阻塞小表）
_ACTIVE_SYNC_TASKS: dict[str, asyncio.Task[Any]] = {}
_ACTIVE_CANCEL_EVENTS: dict[str, asyncio.Event] = {}
_BG_SYNC_SEMAPHORE = asyncio.Semaphore(4)
_BG_SYNC_MAX_RUNTIME_SECONDS = 1800.0
SLICE_MIN_MONTH = "2024-01"
SLICE_MARKER_PREFIX = "S|"
FULL_MARKER_PREFIX = "F|"
INC_MARKER_PREFIX = "inc|"
FMT_DT = "%Y-%m-%d %H:%M:%S"
_TOKEN_RE = re.compile(r"(access_token=)[^&\s'\"\)]+", re.IGNORECASE)


def redact_sensitive(text: str | None) -> str:
    """屏蔽日志/错误信息中的用友 access_token，避免凭证泄漏到同步日志表。"""
    if not text:
        return ""
    return _TOKEN_RE.sub(r"\1***", str(text))


def parse_slice_marker(raw: str | None) -> dict[str, Any] | None:
    """解析按月切片断点：新格式 S|startedAt|YYYY-MM|N，兼容旧格式 startedAt|YYYY-MM|N。"""
    if not raw:
        return None
    if raw.startswith(SLICE_MARKER_PREFIX):
        parts = raw.split("|")
        if (
            len(parts) == 4
            and re.match(r"^\d{4}-\d{2}-\d{2}", parts[1])
            and re.match(r"^\d{4}-\d{2}$", parts[2])
        ):
            return {
                "started_at": parts[1][:19],
                "month": parts[2],
                "empty_streak": int(parts[3]) if parts[3].isdigit() else 0,
                "legacy": False,
            }
        return None
    parts = raw.split("|")
    if (
        len(parts) >= 2
        and re.match(r"^\d{4}-\d{2}-\d{2}", parts[0])
        and re.match(r"^\d{4}-\d{2}$", parts[1])
    ):
        return {
            "started_at": parts[0][:19],
            "month": parts[1],
            "empty_streak": int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0,
            "legacy": True,
        }
    return None


def encode_slice_marker(started_at: str, month: str, empty_streak: int) -> str:
    return f"{SLICE_MARKER_PREFIX}{started_at[:19]}|{month}|{min(9, max(0, empty_streak))}"


def parse_full_marker(raw: str | None) -> datetime | None:
    """解析顺序全量回填起始时间（F|YYYY-MM-DD HH:MM:SS，兼容旧纯时间戳）。"""
    if not raw:
        return None
    candidate = raw
    if raw.startswith(FULL_MARKER_PREFIX):
        candidate = raw[len(FULL_MARKER_PREFIX) :]
    elif not re.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}", raw):
        return None
    try:
        return datetime.strptime(candidate[:19].replace("T", " "), FMT_DT)
    except ValueError:
        return None


def parse_reconcile_marker(raw: str | None) -> tuple[str, int] | None:
    """解析全量扫描完成但远端统计与本地仍未对齐的标记：R|YYYYMMDDHHMMSS|remote_total。"""
    if not raw or not raw.startswith("R|"):
        return None
    parts = raw.split("|")
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        return parts[1], int(parts[2])
    return None


def _prev_month_ym(ym: str) -> str:
    try:
        year, month = (int(p) for p in ym.split("-")[:2])
    except (ValueError, TypeError):
        year, month = 2026, 12
    month -= 1
    if month < 1:
        month = 12
        year -= 1
    return f"{year:04d}-{month:02d}"


def _next_month_start(ym: str) -> str:
    try:
        year, month = (int(p) for p in ym.split("-")[:2])
    except (ValueError, TypeError):
        year, month = 2026, 12
    month += 1
    if month > 12:
        month = 1
        year += 1
    return f"{year:04d}-{month:02d}-01 00:00:00"


def is_live_supported(domain: str) -> bool:
    return domain in UNIT_API_CONFIG_MAP and domain not in LEGACY_SUMMARY_DOMAINS


def compute_watermark_diff(
    *,
    domain: str,
    mode: str,
    record_count: int,
    remote_total: int | None,
    doc_count: int | None,
    backfill_done: bool | None,
    backfill_next_page: int | None,
    backfill_started_at: str | None,
    api_style: str = "",
    status: str | None = None,
    last_error: str | None = None,
    slice_capable: bool = False,
    slice_range: tuple[str, str] | None = None,
    isolated_count: int = 0,
    sync_category: str = "",
) -> dict[str, Any]:
    """生成服务端统一差异口径，供前端展示并决定同步动作，避免仅按本地/远端行数误判。"""
    supported = is_live_supported(domain)
    slice_meta = parse_slice_marker(backfill_started_at)
    slice_month = str(slice_meta["month"]) if slice_meta else None
    base = {
        "live_supported": supported,
        "current_slice_month": slice_month,
        "slice_capable": slice_capable,
        "slice_range_start": slice_range[0] if slice_range else None,
        "slice_range_end": slice_range[1] if slice_range else None,
        "diff_rows": None,
        "recommended_mode": "none",
    }
    if not supported:
        return {
            **base,
            "diff_state": "unsupported",
            "sync_hint": "未配置用友直连 API（或为遗留汇总域），仅保留本地镜像，不执行自动同步",
        }
    if mode == "mock":
        return {
            **base,
            "diff_state": "mock",
            "sync_hint": "当前为 mock 模拟模式，不校验远端差异",
        }
    if backfill_done is False:
        if slice_capable:
            if slice_month and slice_range:
                progress_desc = (
                    f"按月切片 {slice_range[0]}~{slice_range[1]}：当前月份 {slice_month}"
                )
            elif slice_month:
                progress_desc = f"按月切片：当前月份 {slice_month}"
            else:
                progress_desc = "需指定切片月份范围或确认首次同步完成（不再自动全量切片）"
        elif slice_month:
            progress_desc = f"按月切片续拉：当前月份 {slice_month}"
        else:
            next_page = max(1, int(backfill_next_page or 1))
            progress_desc = f"从第 {next_page} 页续拉（断点续传）"
        diff_rows = (remote_total - record_count) if remote_total is not None else None
        if status == "running":
            return {
                **base,
                "diff_state": "backfilling",
                "diff_rows": diff_rows,
                "sync_hint": f"正在后台回填（{progress_desc}）",
                "recommended_mode": "none",
            }
        if status == "queued":
            return {
                **base,
                "diff_state": "backfill_queued",
                "diff_rows": diff_rows,
                "sync_hint": f"已排队等待后台回填（{progress_desc}）",
                "recommended_mode": "none",
            }
        if status == "failed":
            err = (last_error or "上次回填中断").strip()[:120]
            return {
                **base,
                "diff_state": "backfill_pending",
                "diff_rows": diff_rows,
                "sync_hint": f"历史回填未完成（当前未运行，上次失败：{err}；{progress_desc}）",
                "recommended_mode": "diff",
            }
        return {
            **base,
            "diff_state": "backfill_pending",
            "diff_rows": diff_rows,
            "sync_hint": (
                f"历史回填未完成（当前未运行：{progress_desc}）"
                if slice_capable
                else f"历史回填未完成（当前未运行，待续拉：{progress_desc}）"
            ),
            "recommended_mode": "diff",
        }
    doc_expanded = (
        api_style == "voucher_pager"
        and remote_total is not None
        and doc_count is not None
        and doc_count >= remote_total
        and record_count >= remote_total
    )
    if remote_total is None:
        return {
            **base,
            "diff_state": "incremental_only",
            "sync_hint": "该接口不返回远端总行数，按水位增量同步（无法做行数差异对账）",
            "recommended_mode": "incremental",
        }
    reconcile_meta = parse_reconcile_marker(backfill_started_at)
    if (
        reconcile_meta is not None
        and record_count != remote_total
        and reconcile_meta[1] == remote_total
    ):
        delta = remote_total - record_count
        if delta > 0:
            hint = (
                f"已完整全量扫描，本地 {record_count} 行仍比远端统计少 {delta} 行"
                "（疑似远端重复计数/过滤口径差异），无需重复全扫"
            )
        else:
            hint = (
                f"已确认首次同步完成，本地 {record_count} 行比远端统计多 {abs(delta)} 行"
                "（疑似历史重复/远端删单口径），后续仅水位增量，无需重复全扫"
            )
        return {
            **base,
            "diff_state": "count_mismatch",
            "diff_rows": delta,
            "sync_hint": hint,
            "recommended_mode": "none",
        }
    if doc_expanded or record_count == remote_total:
        return {
            **base,
            "diff_state": "aligned",
            "diff_rows": 0,
            "sync_hint": "本地有效行数已与远端总量对齐",
        }
    # [YS_SYNC_V126_ANCHOR_DIFF] 锚点驱动表（如 BOM）主动软删隔离了无锚点孤单，
    # 若 有效行 + 已隔离行 >= 远端总量，说明业务口径已对齐，不再误报「缺行」
    if (
        record_count < remote_total
        and sync_category == "anchor_driven"
        and isolated_count > 0
        and (record_count + isolated_count) >= remote_total
    ):
        return {
            **base,
            "diff_state": "aligned",
            "diff_rows": 0,
            "sync_hint": (
                f"锚点驱动表已对齐：本地有效 {record_count} 行 + 已隔离孤单 {isolated_count} 行"
                f"（远端全库 {remote_total} 行，差额为已隔离无锚点历史行，无需重复全拉）"
            ),
        }
    if record_count < remote_total:
        missing = remote_total - record_count
        return {
            **base,
            "diff_state": "missing",
            "diff_rows": missing,
            "sync_hint": (
                f"本地少 {missing} 行：先执行水位增量；如需补历史请指定按月切片范围"
                "（不再自动全量切片）"
                if slice_capable
                else f"本地少 {missing} 行：先执行水位增量，仍缺则自动转断点全量补扫"
            ),
            "recommended_mode": "diff",
        }
    extra = record_count - remote_total
    return {
        **base,
        "diff_state": "extra",
        "diff_rows": remote_total - record_count,
        "sync_hint": (
            f"本地比远端多 {extra} 行（可能远端已删单或历史重复）；"
            "仅按水位增量同步，如需清理请手动全量对账"
        ),
        "recommended_mode": "incremental",
    }


def _flatten_tree_records(items: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def _walk(arr: list[Any]) -> None:
        for item in arr:
            if not isinstance(item, dict):
                continue
            children = item.get("children")
            out.append({k: v for k, v in item.items() if k != "children"})
            if isinstance(children, list) and children:
                _walk(children)

    _walk(items)
    return out


def _as_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def is_background_sync_active(domain: str) -> bool:
    task = _ACTIVE_SYNC_TASKS.get(domain)
    return task is not None and not task.done()


SYNC_CIRCUIT_BREAKER_DETAIL = "当前环境已熔断用友 API 同步，仅允许只读查询或从生产库回刷数据"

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
    "audit_gl_balance": ("audit", "总账科目余额 (审计专表)"),
    "audit_inv_posting": ("audit", "存货事项过账状态 (审计专表)"),
    "audit_fa_card": ("audit", "固定/无形资产卡片 (审计专表)"),
    "audit_fa_depreciation": ("audit", "固定资产折旧清单 (审计专表)"),
    "audit_ar_writeoff": ("audit", "应收核销事务 (审计专表)"),
    "audit_prj_register": ("audit", "项目登记单 (审计专表)"),
    "audit_stock_snapshot": ("audit", "现存量每日快照 (审计专表)"),
}


# 已实测验证的用友 YonSuite 只读查询网关路径与入参风格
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
        "slice_backfill_by_month": False,
    },
    "fin_collection": {
        "path": "/iuap-api-gateway/yonbip/EFI/collection/list",
        "style": "paged",
    },
    "fin_ap_event": {
        "path": "/iuap-api-gateway/yonbip/EFI/apPublicEvent/list",
        "style": "efi_paged",
        "slice_backfill_by_month": False,
    },
    "fin_payment": {
        "path": "/iuap-api-gateway/yonbip/EFI/payment/list",
        "style": "paged",
    },
    "fin_gl_voucher": {
        "path": "/iuap-api-gateway/yonbip/fi/ficloud/openapi/voucher/queryVouchers",
        "style": "voucher_pager",
        "accbook_code": "0001",
        "slice_backfill_by_month": True,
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
    "audit_gl_balance": {
        "path": "/iuap-api-gateway/yonbip/fi/ficloud/api/querySubjectBalance",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.gl_subject_balance",
    },
    "audit_inv_posting": {
        "path": "/iuap-api-gateway/yonbip/FCC/yonbip-fi-eia/eia/skills/fi/event/queryPostStatus",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.inv_event_posting_status",
    },
    "audit_fa_card": {
        "path": "/iuap-api-gateway/yonbip/EFI/famain/list",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.fa_card",
    },
    "audit_fa_depreciation": {
        "path": "/iuap-api-gateway/yonbip/EFI/depreciationRecord/list",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.fa_depreciation",
    },
    "audit_ar_writeoff": {
        "path": "/iuap-api-gateway/yonbip/EFI/arverifyevent/list",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.ar_writeoff_event",
    },
    "audit_prj_register": {
        "path": "/iuap-api-gateway/yonbip/pm/api/projectregistry/queryProjectRegistryByCondition",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.prj_register",
    },
    "audit_stock_snapshot": {
        "path": "local://sync_ys_records/scm_current_stock",
        "style": "dedicated_audit_ods",
        "ods_table": "ods_ys.inv_current_stock_daily_snapshot",
    },
}


# [YS_SYNC_UPGRADE_V2] 基于 34 接口实测诊断报告固化的增量过滤能力契约
# tier: A(simpleVOs pubts 真生效) | B(替代过滤/日期窗口/仅全量) | C(会计期间) | D(快照)
# filter_mode: pubts_simplevo | top_pubts_range | date_window | period_window | full_only | snapshot
# channel: fast(白天快通道) | night_slow(夜间慢通道) | snapshot(低峰快照)
UNIT_INC_CONTRACT_MAP: dict[str, dict[str, Any]] = {
    # ---- A 类 (19 个)：simpleVOs(pubts) 实测生效 ----
    "sales_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 10},
    "scm_purchase_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 11},
    "mfg_bom": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 20},
    "sales_delivery": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 21},
    "sales_out": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 22},
    "sales_invoice": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 23},
    "scm_apply": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 24},
    "scm_arrival": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 25},
    "scm_pur_in": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 26},
    "scm_material_out": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 27},
    "scm_product_in": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 28},
    "scm_pur_invoice": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 29},
    "mfg_production_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 30},
    "mfg_subcontract_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 31},
    "mfg_inspect_order": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 32},
    "mfg_sales_forecast": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 33},
    "fin_collection": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 34},
    "fin_payment": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 35},
    "org_staff": {"tier": "A", "filter_mode": "pubts_simplevo", "channel": "fast", "priority": 40},
    # ---- B 类 (10 个)：按实测结果细分 ----
    "master_project": {"tier": "B", "filter_mode": "top_pubts_range", "channel": "fast", "priority": 15},
    "master_warehouse": {"tier": "B", "filter_mode": "top_pubts_range", "channel": "fast", "priority": 41},
    "mfg_plan_order": {"tier": "B", "filter_mode": "date_window", "channel": "fast", "priority": 36},
    "scm_current_stock": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 60},
    "master_material": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 61},
    "master_vendor": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 62},
    "master_customer": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 63},
    "fin_subject_balance": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 64},
    "fin_ar_event": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 70},
    "fin_ap_event": {"tier": "B", "filter_mode": "full_only", "channel": "night_slow", "priority": 71},
    # ---- C 类 (1 个)：总账凭证按会计期间 ----
    "fin_gl_voucher": {"tier": "C", "filter_mode": "period_window", "channel": "fast", "priority": 38},
    # ---- D 类 (4 个)：低峰全量/联动快照 ----
    "org_unit": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 80},
    "org_dept": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 81},
    "org_role": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 82},
    "fin_inventory_cost": {"tier": "D", "filter_mode": "snapshot", "channel": "snapshot", "priority": 85},
}


def get_unit_inc_contract(domain: str) -> dict[str, Any]:
    """返回同步单元的实测增量过滤契约（tier / filter_mode / channel / priority）。"""
    return dict(
        UNIT_INC_CONTRACT_MAP.get(
            domain,
            {"tier": "D", "filter_mode": "full_only", "channel": "night_slow", "priority": 90},
        )
    )


# [YS_SYNC_V4_GOVERNANCE] 白天工作时段（08:00-18:00）慢速保鲜的 8 张核心活跃表
DAYTIME_CORE_UNITS: tuple[str, ...] = (
    # 销售与应收跟进闭环
    "sales_order",
    "sales_out",
    "sales_invoice",
    "fin_ar_event",
    "fin_collection",
    # 采购与库存履约闭环
    "scm_purchase_order",
    "scm_pur_in",
    "scm_material_out",
    "scm_product_in",
    "scm_current_stock",
    # 生产与工程 BOM 闭环
    "mfg_bom",
    "mfg_production_order",
    # 核心主数据保鲜（防日间新开单缺物料/项目/客户名称产生跨表假异常）
    "master_material",
    "master_project",
    "master_customer",
)


def list_daytime_core_units() -> list[str]:
    """返回白天工作时段（08:00-18:00）慢速成套保鲜的核心活跃表（15 张闭环表）。"""
    return list(DAYTIME_CORE_UNITS)


def list_fast_channel_units() -> list[str]:
    """返回优先队列同步的核心表清单（15 张业务闭环核心活跃表）。"""
    return list(DAYTIME_CORE_UNITS)

# 一期遗留汇总镜像域（数据已由 sync_ys_records 对应能力单元承载，不直连 OpenAPI）
LEGACY_SUMMARY_DOMAINS: dict[str, str] = {
    "sales_contracts": "已由 sales_order 等能力单元承载",
    "purchase_orders": "已由 scm_purchase_order 等能力单元承载",
    "cost_ledgers": "已由 fin_inventory_cost / scm_material_out 承载",
}

# 下游单元首次同步依赖的上游单元（上游完成并确认首同步后，下游无需反复全量/按月切片）
UNIT_UPSTREAM_DEPS: dict[str, tuple[str, ...]] = {
    "mfg_bom": ("sales_order",),
    "sales_delivery": ("sales_order",),
    "sales_out": ("sales_delivery", "sales_order"),
    "sales_invoice": ("sales_out", "sales_order"),
    "scm_arrival": ("scm_purchase_order",),
    "scm_pur_in": ("scm_purchase_order",),
    "scm_material_out": ("mfg_production_order", "scm_purchase_order"),
    "scm_product_in": ("mfg_production_order",),
    "mfg_production_order": ("sales_order", "mfg_bom"),
    "mfg_subcontract_order": ("scm_purchase_order",),
    "fin_ar_event": ("sales_invoice",),
    "fin_collection": ("fin_ar_event",),
    "fin_ap_event": ("scm_pur_invoice", "scm_purchase_order"),
    "fin_payment": ("fin_ap_event",),
}

_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def normalize_slice_range(start_month: str | None, end_month: str | None) -> tuple[str, str] | None:
    start = (start_month or "").strip()[:7]
    end = (end_month or "").strip()[:7]
    if not start and not end:
        return None
    if start and not _MONTH_RE.match(start):
        start = ""
    if end and not _MONTH_RE.match(end):
        end = ""
    if not start and not end:
        return None
    if not start:
        start = end
    if not end:
        end = start
    if start > end:
        start, end = end, start
    return start, end


def parse_slice_range_extra(raw: str | None) -> tuple[str, str] | None:
    if not raw:
        return None
    try:
        obj = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    meta = obj.get("slice_range")
    if not isinstance(meta, dict):
        return None
    return normalize_slice_range(
        str(meta.get("start") or ""),
        str(meta.get("end") or ""),
    )


def update_extra_params(
    raw: str | None,
    *,
    slice_range: tuple[str, str] | None = None,
    clear_slice_range: bool = False,
) -> str | None:
    try:
        obj = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        obj = {}
    if not isinstance(obj, dict):
        obj = {}
    if clear_slice_range:
        obj.pop("slice_range", None)
    if slice_range is not None:
        obj["slice_range"] = {"start": slice_range[0], "end": slice_range[1]}
    return json.dumps(obj, ensure_ascii=False) if obj else None


def is_slice_capable_domain(domain: str) -> bool:
    cfg = UNIT_API_CONFIG_MAP.get(domain) or {}
    return bool(cfg.get("slice_backfill_by_month")) and str(cfg.get("style") or "") in (
        "paged",
        "efi_paged",
        "voucher_pager",
    )


def _later_cursor(existing: str | None, candidate: str) -> str:
    if existing and existing >= candidate:
        return existing
    return candidate


async def _upstream_completed(db: AsyncSession, domain: str) -> bool:
    deps = UNIT_UPSTREAM_DEPS.get(domain)
    if not deps:
        return True
    rows = (
        (
            await db.execute(
                text("SELECT id, backfill_done FROM sync_ys_unit_configs WHERE id = ANY(:deps)"),
                {"deps": list(deps)},
            )
        )
        .mappings()
        .all()
    )
    done_map = {str(r["id"]): bool(r["backfill_done"]) for r in rows}
    return all(done_map.get(dep, False) for dep in deps)


def utc_now_naive() -> datetime:
    """PG timestamp(3) without time zone 统一写入 UTC 无时区时间戳。"""
    return datetime.now(UTC).replace(tzinfo=None)


def assert_sync_enabled() -> None:
    """环境级硬熔断守卫：优先级高于数据库 sync_ys_settings 任何配置。"""
    if not settings.YS_SYNC_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=SYNC_CIRCUIT_BREAKER_DETAIL,
        )


def resolve_unit_meta(domain: str) -> tuple[str, str]:
    if domain in UNIT_DOMAIN_GROUP_MAP:
        return UNIT_DOMAIN_GROUP_MAP[domain]
    prefix = domain.split("_", 1)[0] if "_" in domain else "misc"
    return (prefix, domain)


def _first_non_empty(item: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        val = item.get(k)
        if val is None or isinstance(val, (dict, list)):
            continue
        # 用友部分接口将行号返回为浮点数（10.0），统一归一为整数字符串，与 NocoBase 存量行键（::10）保持一致，
        # 避免同一明细行被写成 ::10 与 ::10.0 两行导致“本地多于远端”。
        if isinstance(val, float) and val.is_integer():
            val = int(val)
        s = str(val).strip()
        if s:
            return s
    return ""


def to_cst_str(dt_utc: datetime) -> str:
    """UTC naive 时间转换为用友 pubts 使用的北京时间字符串。"""
    return (dt_utc + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")


def _opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, (bool, dict, list)):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _pick_first_float(obj: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        v = _opt_float(obj.get(k))
        if v is not None:
            return v
    return None


def _normalize_doc_date_val(raw_val: Any) -> str | None:
    if raw_val is None or isinstance(raw_val, (bool, dict, list)):
        return None
    s = str(raw_val).strip()
    if not s:
        return None
    if s.isdigit() and len(s) == 13:
        try:
            ms = int(s)
            dt_cst = datetime.fromtimestamp(ms / 1000.0, tz=UTC).replace(tzinfo=None) + timedelta(
                hours=8
            )
            return dt_cst.strftime("%Y-%m-%d %H:%M:%S")
        except (OSError, OverflowError, ValueError):
            pass
    return s[:32]


def _extract_normalized_fields(
    domain: str, style: str, item: dict[str, Any]
) -> tuple[str | None, str | None, float, float]:
    """按各业务单元真实 JSON 路径提取本位币金额 (CNY)、明细数量、单据日期与项目号。"""
    # 1. 单据日期
    if style == "voucher_pager" or domain == "fin_gl_voucher":
        head = item.get("head") if isinstance(item.get("head"), dict) else {}
        raw_dt = (
            head.get("businessDate")
            or head.get("maketime")
            or head.get("auditTime")
            or head.get("periodUnion")
            or item.get("vouchdate")
        )
    elif domain in ("fin_collection", "fin_payment"):
        raw_dt = (
            item.get("billDate")
            or item.get("vouchdate")
            or item.get("auditTime")
            or item.get("createTime")
        )
    elif domain in ("fin_ar_event", "fin_ap_event"):
        raw_dt = (
            item.get("accDate")
            or item.get("srcBillDate")
            or item.get("vouchdate")
            or item.get("createTime")
        )
    else:
        raw_dt = (
            item.get("vouchdate")
            or item.get("docDate")
            or item.get("billDate")
            or item.get("accDate")
            or item.get("auditTime")
            or item.get("createTime")
        )
    doc_date_val = _normalize_doc_date_val(raw_dt)

    # 2. 项目号（含销售/发票表体自定义项 TR20 与采购发票明细项目号）
    odc = item.get("orderDefineCharacter") if isinstance(item.get("orderDefineCharacter"), dict) else {}
    inv_det = item.get("saleInvoiceDetails") if isinstance(item.get("saleInvoiceDetails"), dict) else {}
    sidc = (
        item.get("saleInvoiceDefineCharacter")
        if isinstance(item.get("saleInvoiceDefineCharacter"), dict)
        else {}
    )
    prj_candidates = (
        item.get("project_code"),
        item.get("projectCode"),
        item.get("projectId_code"),
        item.get("purchaseOrders_project_code"),
        item.get("purInvoices_project_code"),
        item.get("saleInvoiceDetails_projectCode"),
        inv_det.get("projectCode"),
        item.get("bodyItem_project_code"),
        item.get("OrderProduct_projectCode"),
        item.get("orderDefineCharacter__TR20"),
        odc.get("TR20"),
        item.get("saleInvoiceDefineCharacter__TR20"),
        sidc.get("TR20"),
        item.get("wbsCode"),
        item.get("OrderProduct_wbsCode"),
    )
    project_val: str | None = None
    for cand in prj_candidates:
        if cand is not None and not isinstance(cand, (dict, list)):
            cs = str(cand).strip()
            if cs:
                project_val = cs[:128]
                break

    # 3. 数量 (qty)
    if domain == "scm_purchase_order":
        qty_opt = _pick_first_float(
            item, ("purchaseOrders_qty", "purchaseOrders_subQty", "qty", "subQty")
        )
    elif domain == "sales_invoice":
        qty_opt = _opt_float(inv_det.get("qty"))
        if qty_opt is None:
            qty_opt = _pick_first_float(item, ("saleInvoiceDetails_qty", "qty", "subQty"))
    elif domain == "scm_pur_invoice":
        qty_opt = _pick_first_float(item, ("purInvoices_qty", "purInvoices_subQty", "qty", "subQty"))
    elif domain == "mfg_subcontract_order":
        qty_opt = _pick_first_float(
            item,
            (
                "OrderProduct_subcontractQuantityPU",
                "OrderProduct_subcontractQuantityMU",
                "OrderProduct_quantity",
                "qty",
            ),
        )
    elif domain == "scm_current_stock":
        qty_opt = _pick_first_float(
            item,
            ("currentqty", "currentQty", "availableqty", "availableQty", "qty", "subQty"),
        )
    elif domain == "mfg_plan_order":
        qty_opt = _pick_first_float(
            item,
            ("suggestPlanQuantity", "originQuantity", "inputQty", "qty", "subQty"),
        )
    else:
        qty_opt = _pick_first_float(
            item, ("qty", "subQty", "BomComponent_quantity", "OrderProduct_quantity")
        )
    qty_val = qty_opt if qty_opt is not None else 0.0

    # 4. 本位币金额 (CNY amount) —— 严禁在明细行金额为 0 时穿透回退整单表头 payMoney
    amt_opt: float | None = None
    if style == "voucher_pager" or domain == "fin_gl_voucher":
        line = item.get("line") if isinstance(item.get("line"), dict) else {}
        debit = abs(_pick_first_float(line, ("debit_org", "debitOrg", "debit_vr")) or 0.0)
        credit = abs(_pick_first_float(line, ("credit_org", "creditOrg", "credit_vr")) or 0.0)
        amt_opt = max(debit, credit)
    elif domain == "scm_purchase_order":
        amt_opt = _pick_first_float(
            item, ("purchaseOrders_natSum", "purchaseOrders_natMoney", "natSum", "natMoney")
        )
        if amt_opt is None:
            ori = _opt_float(item.get("oriSum"))
            rate = _opt_float(item.get("exchRate")) or 1.0
            if ori is not None:
                amt_opt = ori * (rate if rate > 0 else 1.0)
    elif domain == "sales_order":
        odp = item.get("orderDetailPrices") if isinstance(item.get("orderDetailPrices"), dict) else {}
        op = item.get("orderPrices") if isinstance(item.get("orderPrices"), dict) else {}
        amt_opt = _pick_first_float(odp, ("natSum", "natMoney"))
        if amt_opt is None:
            amt_opt = _pick_first_float(item, ("natSum", "natMoney"))
        if amt_opt is None:
            ori = _pick_first_float(item, ("oriSum", "oriMoney"))
            rate = (
                _opt_float(item.get("orderDefineCharacter__TR65"))
                or _opt_float(odc.get("TR65"))
                or _opt_float(op.get("exchRate"))
                or 1.0
            )
            if ori is not None:
                amt_opt = ori * (rate if rate > 0 else 1.0)
    elif domain == "sales_invoice":
        amt_opt = _pick_first_float(inv_det, ("natSum", "natMoney"))
        if amt_opt is None:
            amt_opt = _pick_first_float(
                item,
                ("saleInvoiceDetails_natSum", "natSum", "natMoney", "natAccReceiveMoney", "oriSum"),
            )
    elif domain == "scm_pur_invoice":
        amt_opt = _pick_first_float(
            item, ("purInvoices_natSum", "purInvoices_natMoney", "natSum", "natMoney", "oriSum")
        )
    elif domain == "mfg_subcontract_order":
        amt_opt = _pick_first_float(
            item,
            (
                "orderSubcontractProduct_natSum",
                "orderSubcontractProduct_natTaxIncludedAmount",
                "orderSubcontractProduct_natMoney",
                "netMoneyFC",
                "natSum",
                "natMoney",
            ),
        )
    elif domain in ("fin_collection", "fin_payment"):
        amt_opt = _pick_first_float(
            item,
            (
                "bodyItemLocalTaxIncludedAmount",
                "bodyItem_localTaxIncludedAmount",
                "localTotalAmount",
                "natSum",
                "oriSum",
            ),
        )
    elif domain in ("fin_ar_event", "fin_ap_event"):
        amt_opt = _pick_first_float(
            item,
            (
                "bodyItem_grandsonItem_accAmount",
                "bodyItem_accAmount",
                "accAmount",
                "natSum",
                "oriSum",
            ),
        )
    else:
        amt_opt = _pick_first_float(
            item, ("natSum", "natMoney", "oriSum", "listOriSum", "amount")
        )

    return doc_date_val, project_val, qty_val, (amt_opt if amt_opt is not None else 0.0)


def _build_unit_row_identity(
    domain: str, item: dict[str, Any], fallback_id: str
) -> tuple[str, str, str]:
    """严格对齐原 NocoBase ys-catalog 各业务单元的主单键与明细行键规则，消除重复插行与多行折叠。"""
    if domain == "mfg_bom":
        doc_id = _first_non_empty(item, ("id", "bomId", "BomComponent_bomId")) or fallback_id
        line_id = _first_non_empty(item, ("BomComponent_id", "bomComponentId", "lineno"))
    elif domain in ("mfg_production_order", "mfg_subcontract_order"):
        doc_id = _first_non_empty(item, ("id", "OrderProduct_orderId")) or fallback_id
        line_id = _first_non_empty(item, ("orderProduct_id", "uniquekey", "lineno"))
    elif domain == "mfg_sales_forecast":
        doc_id = _first_non_empty(item, ("id",)) or fallback_id
        line_id = _first_non_empty(item, ("salesForecastDetailId", "lineno"))
    elif domain == "sales_delivery":
        doc_id = _first_non_empty(item, ("deliveryId", "id")) or fallback_id
        line_id = _first_non_empty(item, ("orderDetailIdKey", "deliveryDetailId", "lineno"))
    elif domain == "sales_order":
        doc_id = _first_non_empty(item, ("orderId", "id")) or fallback_id
        line_id = _first_non_empty(item, ("idKey", "orderDetailIdKey", "orderDetailId", "lineno"))
    elif domain == "scm_pur_in":
        doc_id = _first_non_empty(item, ("id", "mainid")) or fallback_id
        line_id = _first_non_empty(
            item, ("purInRecordsDefineCharacter__id", "purInRecords_id", "lineno")
        )
    elif domain == "scm_purchase_order":
        doc_id = _first_non_empty(item, ("id", "mainid")) or fallback_id
        line_id = _first_non_empty(item, ("purchaseOrders_id", "lineno"))
    elif domain == "scm_material_out":
        doc_id = _first_non_empty(item, ("id", "mainid")) or fallback_id
        line_id = _first_non_empty(
            item, ("materialOutsDefineCharacter__id", "materialOuts_id", "lineno")
        )
    elif domain in (
        "sales_invoice",
        "sales_out",
        "scm_apply",
        "scm_arrival",
        "scm_product_in",
        "scm_pur_invoice",
    ):
        doc_id = _first_non_empty(item, ("id", "mainid")) or fallback_id
        line_id = _first_non_empty(item, ("lineno", "upLineno", "firstlineno", "rowno"))
    elif domain in ("fin_ap_event", "fin_ar_event"):
        # 对齐 NocoBase：主单 id + 孙表分录 id（同一事务单多条分录各占一行）
        doc_id = _first_non_empty(item, ("id", "headerId")) or fallback_id
        line_id = _first_non_empty(item, ("bodyItem_grandsonItem_id", "bodyItem_id", "bodyItemId"))
    elif domain in ("fin_payment", "fin_collection"):
        # 对齐 NocoBase：主单 id + 表体 bodyItem_id（远端 recordCount 按表体行计数）
        doc_id = _first_non_empty(item, ("id", "headerId")) or fallback_id
        line_id = _first_non_empty(item, ("bodyItem_id", "bodyItemId"))
    elif domain == "fin_gl_voucher":
        head = item.get("head") or item.get("header") or {}
        line = item.get("line") or {}
        if not isinstance(head, dict):
            head = {}
        if not isinstance(line, dict):
            line = {}
        doc_id = (
            _first_non_empty(head, ("id",))
            or _first_non_empty(item, ("id", "voucherId"))
            or fallback_id
        )
        line_id = _first_non_empty(line, ("id",)) or _first_non_empty(
            item, ("detailId", "entryId", "recordId", "rowno")
        )
    else:
        doc_id = _first_non_empty(item, ("id", "orgid", "roleCode")) or fallback_id
        line_id = ""

    row_uid = f"{doc_id}::{line_id}" if line_id else f"{doc_id}::L1"
    return row_uid, doc_id, line_id


async def _reserve_global_rate_slot(min_interval: float) -> float:
    """跨进程/多任务全局原子时间槽：返回需要等待的秒数，确保所有同步任务合计不超 QPS。"""
    try:
        async with MainSessionLocal() as session:
            row = (
                (
                    await session.execute(
                        text(
                            """
                        INSERT INTO sync_ys_rate_limit (id, next_allowed_at, updated_at)
                        VALUES (
                            'global',
                            (clock_timestamp() AT TIME ZONE 'UTC')
                                + make_interval(secs => :interval),
                            (clock_timestamp() AT TIME ZONE 'UTC')
                        )
                        ON CONFLICT (id) DO UPDATE SET
                            next_allowed_at = GREATEST(
                                sync_ys_rate_limit.next_allowed_at,
                                (clock_timestamp() AT TIME ZONE 'UTC')
                            ) + make_interval(secs => :interval),
                            updated_at = (clock_timestamp() AT TIME ZONE 'UTC')
                        RETURNING EXTRACT(EPOCH FROM (
                            next_allowed_at
                            - make_interval(secs => :interval)
                            - (clock_timestamp() AT TIME ZONE 'UTC')
                        )) AS wait_sec
                        """
                        ),
                        {"interval": float(min_interval)},
                    )
                )
                .mappings()
                .one()
            )
            await session.commit()
            return max(0.0, float(row["wait_sec"] or 0.0))
    except Exception:
        logger.warning("全局限流槽位读写失败，降级为本地串行间隔保护", exc_info=True)
        return float(min_interval)


async def _penalize_global_rate_slot(penalty_seconds: float) -> None:
    """429 / 310504 等限流信号触发全局冷却，避免多任务轮番撞限流。"""
    try:
        async with MainSessionLocal() as session:
            await session.execute(
                text(
                    """
                    UPDATE sync_ys_rate_limit
                    SET next_allowed_at = GREATEST(
                            next_allowed_at,
                            (clock_timestamp() AT TIME ZONE 'UTC')
                                + make_interval(secs => :penalty)
                        ),
                        updated_at = (clock_timestamp() AT TIME ZONE 'UTC')
                    WHERE id = 'global'
                    """
                ),
                {"penalty": float(max(0.0, penalty_seconds))},
            )
            await session.commit()
    except Exception:
        logger.warning("全局限流冷却写入失败", exc_info=True)


class AsyncQpsLimiter:
    """异步 QPS 限流器（支持进程内串行与 PG 全局时间槽两种模式）。"""

    def __init__(
        self,
        qps_limit: int,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        db_global: bool = False,
    ) -> None:
        self.qps_limit = max(1, int(qps_limit))
        # 当配置为 1 req/s（对应单接口免费标准 60 次/分钟）时，采用 1.1s 间隔（≈54 次/分钟），
        # 预留 10% 安全余量保障白天业务系统正常调用不触发用友 429 限流惩罚。
        self._min_interval = 1.1 if self.qps_limit == 1 else (1.0 / self.qps_limit)
        self._semaphore = asyncio.Semaphore(self.qps_limit)
        self._lock = asyncio.Lock()
        self._last_acquire = 0.0
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._db_global = db_global
        self.sleep_calls: list[float] = []

    async def acquire(self) -> None:
        if self._db_global:
            wait_sec = await _reserve_global_rate_slot(self._min_interval)
            if wait_sec > 0:
                self.sleep_calls.append(wait_sec)
                await self._sleep(wait_sec)
            return
        async with self._lock:
            now = self._clock()
            if self._last_acquire > 0:
                elapsed = now - self._last_acquire
                if elapsed < self._min_interval:
                    wait_sec = self._min_interval - elapsed
                    self.sleep_calls.append(wait_sec)
                    await self._sleep(wait_sec)
                    now = self._clock()
            self._last_acquire = now

    async def penalize_global(self, delay_seconds: float) -> bool:
        if not self._db_global:
            return False
        await _penalize_global_rate_slot(delay_seconds)
        return True

    async def run(self, coro_factory: Callable[[], Awaitable[Any]]) -> Any:
        async with self._semaphore:
            await self.acquire()
            return await coro_factory()


class YonSuiteTokenManager:
    """YonSuite OpenAPI Token 缓存与到期前自动续期。"""

    def __init__(
        self,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        refresh_margin_seconds: float = 120.0,
    ) -> None:
        self._token: str | None = None
        self._expires_at: float = 0.0
        self._lock = asyncio.Lock()
        self._clock = clock_fn
        self._margin = refresh_margin_seconds

    def _build_signature(self, app_key: str, app_secret: str, timestamp_ms: str) -> str:
        payload = f"appKey{app_key}timestamp{timestamp_ms}".encode()
        digest = hmac.new(app_secret.encode("utf-8"), payload, hashlib.sha256).digest()
        return base64.b64encode(digest).decode("utf-8")

    async def get_token(self, client: httpx.AsyncClient, *, mode: str) -> str:
        if mode == "mock":
            return "mock-yonsuite-access-token"

        now = self._clock()
        if self._token and now < (self._expires_at - self._margin):
            return self._token

        async with self._lock:
            now = self._clock()
            if self._token and now < (self._expires_at - self._margin):
                return self._token

            if not (settings.YS_BASE_URL and settings.YS_APP_KEY and settings.YS_APP_SECRET):
                raise RuntimeError(
                    "Live 模式缺少用友凭证配置（YS_BASE_URL / YS_APP_KEY / YS_APP_SECRET）"
                )

            ts = str(int(time.time() * 1000))
            sign = self._build_signature(settings.YS_APP_KEY, settings.YS_APP_SECRET, ts)
            url = f"{settings.YS_BASE_URL.rstrip('/')}/iuap-api-auth/open-auth/selfAppAuth/getAccessToken"
            resp = await client.get(
                url,
                params={
                    "appKey": settings.YS_APP_KEY,
                    "timestamp": ts,
                    "signature": sign,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            token_data = data.get("data") or {}
            token = token_data.get("access_token")
            if not token:
                raise RuntimeError(f"用友 Token 获取失败: {data.get('message', 'unknown error')}")
            expire_sec = float(token_data.get("expire", 7200))
            self._token = str(token)
            self._expires_at = self._clock() + expire_sec
            return self._token


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    limiter: AsyncQpsLimiter | None = None,
    max_retries: int = 3,
    base_backoff: float = 0.5,
    retry_codes: set[str] | None = None,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    **kwargs: Any,
) -> httpx.Response:
    """带 QPS 限流与 HTTP 429/5xx/310504/网络异常指数退避重试的只读请求封装。"""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            if limiter is not None:
                resp: httpx.Response = await limiter.run(
                    lambda: client.request(method, url, **kwargs)
                )
            else:
                resp = await client.request(method, url, **kwargs)

            retryable = resp.status_code == 429 or 500 <= resp.status_code < 600
            if not retryable and retry_codes:
                try:
                    body_json = resp.json()
                except Exception:  # noqa: BLE001
                    body_json = None
                if isinstance(body_json, dict) and str(body_json.get("code") or "") in retry_codes:
                    retryable = True

            if retryable and attempt < max_retries:
                retry_after = resp.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.replace(".", "", 1).isdigit()
                    else base_backoff * (2**attempt)
                )
                delay = min(delay, 60.0)
                penalized = False
                if limiter is not None:
                    penalize = getattr(limiter, "penalize_global", None)
                    if penalize is not None:
                        penalized = bool(await penalize(delay))
                if not penalized:
                    await sleep_fn(delay)
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_exc = exc
            if attempt < max_retries:
                await sleep_fn(base_backoff * (2**attempt))
                continue
            raise
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Unexpected retry exit")


class YsMirrorSyncRunner:
    """用友 YonSuite 同步引擎（支持 mock/live 双模式、Token 续期、QPS 限流、429/5xx 退避重试与幂等 Upsert）。"""

    def __init__(
        self,
        *,
        mode: str | None = None,
        qps_limit: int | None = None,
        max_pages: int | None = None,
        token_manager: YonSuiteTokenManager | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.mode = (mode or settings.YS_SYNC_MODE or "mock").lower()
        self.qps_limit = max(1, int(qps_limit or settings.YS_SYNC_QPS_LIMIT or 2))
        self.max_pages = max(1, int(max_pages or settings.YS_SYNC_MAX_PAGES or 3))
        self.limiter = AsyncQpsLimiter(self.qps_limit, sleep_fn=sleep_fn)
        self.token_manager = token_manager or YonSuiteTokenManager()
        self._sleep = sleep_fn

    async def fetch_page(
        self,
        client: httpx.AsyncClient | None,
        domain: str,
        page: int,
        *,
        page_size: int = 50,
        cursor: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        pubts_start: str | None = None,
        pubts_end_lt: str | None = None,
        db: AsyncSession | None = None,
    ) -> dict[str, Any]:
        if self.mode == "mock":
            # Mock 模式严禁发起任何外网请求
            now_str = utc_now_naive().strftime("%Y-%m-%d %H:%M:%S")
            doc_date = (start_time or pubts_start or now_str)[:10]
            records = [
                {
                    "row_uid": f"mock::{domain}::p{page}::1",
                    "doc_id": f"mock-doc-{domain}-{page}-1",
                    "line_id": f"mock-line-{domain}-{page}-1",
                    "doc_code": f"MOCK-{domain.upper()}-P{page:02d}-001",
                    "doc_date": doc_date,
                    "pubts": now_str,
                    "status": "MOCK_SYNCED",
                    "org_name": "模拟主组织",
                    "partner_name": "模拟往来单位",
                    "project_code": f"MOCK-PRJ-{page:02d}",
                    "owner_name": "mock-runner",
                    "material_code": f"MOCK-MAT-{page:02d}",
                    "material_name": f"模拟物料-{domain}",
                    "qty": 1.0,
                    "amount": 100.0,
                    "biz_key": None,
                    "anchor_key": None,
                    "raw_payload": json.dumps(
                        {
                            "mock": True,
                            "domain": domain,
                            "page": page,
                            "cursor": cursor,
                            "startTime": start_time,
                            "endTime": end_time,
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
            return {
                "page": page,
                "records": records,
                "has_more": False,
                "cursor": now_str,
                "remote_total": None,
                "page_count": 1,
                "remote_page_size": page_size,
                "mode": "mock",
            }

        if client is None:
            raise RuntimeError("Live 模式必须提供有效的 httpx.AsyncClient")
        token = await self.token_manager.get_token(client, mode=self.mode)
        base = settings.YS_BASE_URL.rstrip("/")
        api_cfg = UNIT_API_CONFIG_MAP.get(domain)
        if api_cfg is None:
            raise RuntimeError(
                f"同步单元 {domain} 尚未配置用友 OpenAPI 路径映射，暂不支持直接 live 拉取"
            )

        url = f"{base}{api_cfg['path']}"
        style = str(api_cfg.get("style", "paged"))
        extra_body = api_cfg.get("extra_body")
        base_payload: dict[str, Any] = dict(extra_body) if isinstance(extra_body, dict) else {}
        if api_cfg.get("uses_tenant_id") and settings.YS_TENANT_ID:
            base_payload["tenantId"] = settings.YS_TENANT_ID

        stock_rows: list[Any] = []
        if style == "empty":
            payload: dict[str, Any] = {**base_payload}
        elif style == "external_data":
            payload = {**base_payload, "externalData": {}}
        elif style == "tree_post":
            payload = {**base_payload}
        elif style == "data_paged":
            now_date = (utc_now_naive() + timedelta(hours=8)).strftime("%Y-%m-%d")
            start_date = (
                start_time[:10]
                if start_time
                else (cursor[:10] if cursor and len(cursor) >= 10 else "2025-01-01")
            )
            inner: dict[str, Any] = {
                "orgId": str(api_cfg.get("default_org_id") or "2346337077946220610"),
                "startDate": start_date,
                "endDate": (end_time[:10] if end_time else now_date),
                "pageIndex": page,
                "pageSize": page_size,
            }
            payload = {**base_payload, "data": inner}
        elif style == "voucher_pager":
            payload = {
                **base_payload,
                "accbookCode": str(api_cfg.get("accbook_code") or "0001"),
                "pager": {"pageIndex": page, "pageSize": page_size},
            }
            if pubts_start and len(pubts_start) >= 7:
                # 按月切片补采模式：精准锁定单月会计期间（支持补采 2026-02 ~ 2026-09 等历史断档凭证）
                payload["periodStart"] = pubts_start[:7]
                payload["periodEnd"] = pubts_start[:7]
            elif cursor or start_time or end_time:
                now_cst = utc_now_naive() + timedelta(hours=8)
                cur_period = now_cst.strftime("%Y-%m")
                # 增量默认回看前 2 个会计期间（覆盖跨月结账补录凭证）；显式区间则严格遵循起止月份
                two_months_ago = _prev_month_ym(_prev_month_ym(cur_period))
                payload["periodStart"] = (
                    start_time[:7] if start_time and len(start_time) >= 7 else two_months_ago
                )
                payload["periodEnd"] = (
                    end_time[:7] if end_time and len(end_time) >= 7 else cur_period
                )
        elif style == "efi_paged":
            now_cst = utc_now_naive() + timedelta(hours=8)
            if pubts_start and pubts_end_lt:
                try:
                    end_exclusive = datetime.strptime(pubts_end_lt[:19], FMT_DT)
                    range_end = (end_exclusive - timedelta(seconds=1)).strftime(FMT_DT)
                except ValueError:
                    range_end = pubts_end_lt
                range_start = pubts_start
            else:
                # 增量时以水位下界起拉；全量时覆盖全部历史（不再只拉最近 30 天导致永远追不平）
                range_start = start_time or cursor or "2000-01-01 00:00:00"
                range_end = end_time or now_cst.strftime("%Y-%m-%d 23:59:59")
            payload = {
                **base_payload,
                "pageIndex": page,
                "pageSize": page_size,
                "pubts": f"{range_start}~{range_end}",
            }
        elif style == "inventory_cost_upstream":
            if db is None:
                raise RuntimeError("fin_inventory_cost 需结合上游 scm_current_stock 批次查询")
            offset = (page - 1) * page_size
            stock_rows = (
                (
                    await db.execute(
                        text(
                            """
                        SELECT raw_payload FROM sync_ys_records
                        WHERE unit_key = 'scm_current_stock'
                          AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                        ORDER BY id ASC
                        LIMIT :lim OFFSET :off
                        """
                        ),
                        {"lim": page_size, "off": offset},
                    )
                )
                .scalars()
                .all()
            )
            if not stock_rows:
                return {
                    "page": page,
                    "records": [],
                    "has_more": False,
                    "cursor": cursor,
                    "remote_total": None,
                    "page_count": None,
                    "remote_page_size": page_size,
                    "mode": "live",
                }
            accentity = str(api_cfg.get("accentity") or "2346337077946220610")
            accbook = str(api_cfg.get("accbook") or "2354504628299628544")
            accpurpose = str(api_cfg.get("accpurpose") or "2346330721421885729")
            batch_params: list[dict[str, Any]] = []
            for raw in stock_rows:
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except ValueError:
                    continue
                mat_id = obj.get("product") or obj.get("materialId")
                if not mat_id:
                    continue
                entry: dict[str, Any] = {
                    "accBook": accbook,
                    "accpurpose": accpurpose,
                    "stockOrg": str(obj.get("org") or accentity),
                    "materialId": str(mat_id),
                }
                if obj.get("warehouse"):
                    entry["warehouse"] = str(obj["warehouse"])
                if obj.get("batchno"):
                    entry["batchNo"] = str(obj["batchno"])
                batch_params.append(entry)
            if not batch_params:
                return {
                    "page": page,
                    "records": [],
                    "has_more": len(stock_rows) >= page_size,
                    "cursor": cursor,
                    "remote_total": None,
                    "page_count": None,
                    "remote_page_size": page_size,
                    "mode": "live",
                }
            payload = {
                "dataType": 0,
                "accentity": accentity,
                "date": (
                    end_time[:10]
                    if end_time
                    else (utc_now_naive() + timedelta(hours=8)).strftime("%Y-%m-%d")
                ),
                "params": batch_params,
            }
        elif style == "page_pager":
            contract = get_unit_inc_contract(domain)
            fmode = str(contract.get("filter_mode") or "full_only")
            payload = {
                **base_payload,
                "page": {"pageIndex": page, "pageSize": page_size},
            }
            if fmode == "pubts_simplevo":
                if pubts_start and pubts_end_lt:
                    payload["simpleVOs"] = [
                        {"field": "pubts", "op": "egt", "value1": pubts_start},
                        {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                    ]
                elif cursor and len(cursor) >= 10:
                    payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            elif fmode == "top_pubts_range":
                now_cst_str = (utc_now_naive() + timedelta(hours=8)).strftime(FMT_DT)
                if pubts_start and pubts_end_lt:
                    payload["pubts"] = f"{pubts_start}~{pubts_end_lt}"
                elif cursor and len(cursor) >= 10:
                    payload["pubts"] = f"{cursor}~{now_cst_str}"
            if start_time and fmode != "full_only":
                payload["startTime"] = start_time
            if end_time and fmode != "full_only":
                payload["endTime"] = end_time
        else:
            contract = get_unit_inc_contract(domain)
            fmode = str(contract.get("filter_mode") or "pubts_simplevo")
            payload = {
                **base_payload,
                "pageIndex": page,
                "pageSize": page_size,
            }
            if fmode == "pubts_simplevo":
                if pubts_start and pubts_end_lt:
                    payload["simpleVOs"] = [
                        {"field": "pubts", "op": "egt", "value1": pubts_start},
                        {"field": "pubts", "op": "lt", "value1": pubts_end_lt},
                    ]
                elif cursor and len(cursor) >= 10:
                    payload["simpleVOs"] = [{"field": "pubts", "op": "egt", "value1": cursor}]
            elif fmode == "top_pubts_range":
                now_cst_str = (utc_now_naive() + timedelta(hours=8)).strftime(FMT_DT)
                if pubts_start and pubts_end_lt:
                    payload["pubts"] = f"{pubts_start}~{pubts_end_lt}"
                elif cursor and len(cursor) >= 10:
                    payload["pubts"] = f"{cursor}~{now_cst_str}"
            # full_only（如 scm_current_stock / master_material 等）严禁附带 simpleVOs(pubts)
            if start_time and fmode != "full_only":
                payload["startTime"] = start_time
            if end_time and fmode != "full_only":
                payload["endTime"] = end_time

        resp = await request_with_retry(
            client,
            "POST",
            url,
            limiter=self.limiter,
            max_retries=4,
            base_backoff=1.0,
            retry_codes={"310504"},
            sleep_fn=self._sleep,
            params={"access_token": token},
            json=payload,
        )
        body = resp.json()
        resp_code = str(body.get("code") or "")
        data_obj = body.get("data")
        if resp_code and resp_code not in ("200", "00000"):
            err_text = redact_sensitive(body.get("message") or "") or "unknown error"
            # [YS_SYNC_V126_INV_COST_ISOLATION] 存货期间结存遇到个别物料「数量为0，金额不为0」等 999 业务错时，
            # 自动二分拆批隔离问题物料并记录告警，其余正常物料继续落库，避免整表永久卡死。
            if (
                style == "inventory_cost_upstream"
                and isinstance(payload.get("params"), list)
                and len(payload["params"]) > 0
                and (resp_code == "999" or "数量为0" in err_text or "金额不为0" in err_text)
            ):
                isolated_outer: list[Any] = []
                bad_entries: list[str] = []

                async def _fetch_inv_cost_chunk(items: list[dict[str, Any]]) -> list[Any]:
                    chunk_payload = {**payload, "params": items}
                    chunk_resp = await request_with_retry(
                        client,
                        "POST",
                        url,
                        limiter=self.limiter,
                        max_retries=4,
                        base_backoff=1.0,
                        retry_codes={"310504"},
                        sleep_fn=self._sleep,
                        params={"access_token": token},
                        json=chunk_payload,
                    )
                    chunk_body = chunk_resp.json()
                    chunk_code = str(chunk_body.get("code") or "")
                    if not chunk_code or chunk_code in ("200", "00000"):
                        c_data = chunk_body.get("data")
                        if isinstance(c_data, dict):
                            return list(c_data.get("dataList") or [])
                        return []
                    chunk_msg = redact_sensitive(chunk_body.get("message") or "") or "unknown error"
                    if len(items) > 1:
                        mid = len(items) // 2
                        left = await _fetch_inv_cost_chunk(items[:mid])
                        right = await _fetch_inv_cost_chunk(items[mid:])
                        return left + right
                    bad_item = items[0]
                    bad_desc = (
                        f"materialId={bad_item.get('materialId')}, "
                        f"warehouse={bad_item.get('warehouse', '-')}, "
                        f"batchNo={bad_item.get('batchNo', '-')}"
                    )
                    bad_entries.append(f"{bad_desc} [{chunk_code}: {chunk_msg}]")
                    logger.warning(
                        "fin_inventory_cost 已隔离用友异常存货结存记录（请财务在用友存货核算核查调账）: %s -> [%s] %s",
                        bad_desc,
                        chunk_code,
                        chunk_msg,
                    )
                    return []

                all_items = payload["params"]
                if len(all_items) == 1:
                    only = all_items[0]
                    only_desc = (
                        f"materialId={only.get('materialId')}, "
                        f"warehouse={only.get('warehouse', '-')}, "
                        f"batchNo={only.get('batchNo', '-')}"
                    )
                    bad_entries.append(f"{only_desc} [{resp_code}: {err_text}]")
                    logger.warning(
                        "fin_inventory_cost 已隔离用友异常存货结存记录（请财务在用友存货核算核查调账）: %s -> [%s] %s",
                        only_desc,
                        resp_code,
                        err_text,
                    )
                else:
                    mid = len(all_items) // 2
                    isolated_outer.extend(await _fetch_inv_cost_chunk(all_items[:mid]))
                    isolated_outer.extend(await _fetch_inv_cost_chunk(all_items[mid:]))

                logger.warning(
                    "fin_inventory_cost 第 %s 页二分隔离完成：正常返回 %s 组，隔离异常物料 %s 条 (%s)",
                    page,
                    len(isolated_outer),
                    len(bad_entries),
                    "; ".join(bad_entries[:5]),
                )
                data_obj = {"dataList": isolated_outer}
            else:
                raise RuntimeError(f"用友接口返回业务错误 [{resp_code}]: {err_text}")
        remote_total: int | None = None
        remote_page_size = 0
        page_count: int | None = None
        fetched_item_count = 0

        if style == "inventory_cost_upstream":
            raw_list: list[Any] = []
            if isinstance(data_obj, dict):
                outer_list = data_obj.get("dataList") or []
                for grp in outer_list:
                    if not isinstance(grp, dict):
                        continue
                    inner_items = grp.get("dataList") or []
                    if inner_items:
                        for sub in inner_items:
                            if isinstance(sub, dict):
                                merged = {**grp, **sub}
                                merged.pop("dataList", None)
                                raw_list.append(merged)
                    else:
                        raw_list.append(grp)
            fetched_item_count = len(raw_list)
        elif isinstance(data_obj, list):
            raw_list = (
                _flatten_tree_records(data_obj)
                if style in ("empty", "external_data", "tree_post")
                else data_obj
            )
            fetched_item_count = len(raw_list)
        elif isinstance(data_obj, dict):
            raw_list = []
            if style == "voucher_pager":
                candidate = (
                    data_obj.get("recordList") or data_obj.get("list") or data_obj.get("data")
                )
                if isinstance(candidate, list):
                    raw_list = candidate
            else:
                for key in ("recordList", "list", "rows", "content", "records", "details"):
                    candidate = data_obj.get(key)
                    if isinstance(candidate, list):
                        raw_list = candidate
                        break
                if not raw_list and isinstance(data_obj.get("data"), list):
                    raw_list = data_obj["data"]
                if raw_list and style in ("empty", "external_data", "tree_post"):
                    raw_list = _flatten_tree_records(raw_list)
            fetched_item_count = len(raw_list)

            raw_total = (
                data_obj.get("recordCount")
                if data_obj.get("recordCount") is not None
                else data_obj.get("totalCount")
                if data_obj.get("totalCount") is not None
                else data_obj.get("total")
            )
            remote_page_size = _as_int(data_obj.get("pageSize")) or 0
            raw_page_count = _as_int(data_obj.get("pageCount"))
            is_filtered = bool(cursor or start_time or end_time or pubts_start or pubts_end_lt)
            total_int = _as_int(raw_total)
            if raw_page_count is not None and raw_page_count > 0:
                page_count = raw_page_count
            elif total_int is not None and total_int > 0:
                ps = remote_page_size or page_size
                if ps > 0:
                    page_count = max(1, (total_int + ps - 1) // ps)
            remote_total = total_int if (total_int is not None and not is_filtered) else None
        else:
            raw_list = []
            fetched_item_count = 0

        # 总账凭证：按分录展开为独立行（与 NocoBase head/line 存量结构一致）
        if style == "voucher_pager":
            expanded: list[dict[str, Any]] = []
            for v in raw_list:
                if not isinstance(v, dict):
                    continue
                head = v.get("header") or v.get("head") or {}
                body_items = v.get("body") or []
                lines = (
                    [b for b in body_items if isinstance(b, dict)]
                    if isinstance(body_items, list)
                    else []
                )
                for ln in lines or [{}]:
                    expanded.append({"head": head, "line": ln})
            raw_list = expanded

        normalized: list[dict[str, Any]] = []
        now_str = utc_now_naive().strftime("%Y-%m-%d %H:%M:%S")
        for idx, item in enumerate(raw_list):
            if not isinstance(item, dict):
                continue
            if style == "inventory_cost_upstream":
                mat_id = str(item.get("materialId") or item.get("productCode") or "").strip()
                wh_id = str(item.get("warehouse") or item.get("warehouseCode") or "").strip()
                batch_code = str(item.get("batchCode") or item.get("batchNo") or "").strip()
                doc_id = batch_code or (
                    f"{mat_id}-{wh_id}" if (mat_id or wh_id) else f"{domain}-{page}-{idx}"
                )
                line_id = wh_id or "L1"
                row_uid = (
                    f"{mat_id}::{wh_id}::{batch_code}" if batch_code else f"{doc_id}::{line_id}"
                )
                doc_code = batch_code or str(item.get("productCode") or doc_id)
                qty_val = float(item.get("num") or item.get("qty") or 0.0)
                amt_val = float(item.get("money") or item.get("amount") or 0.0)
                inv_biz_key, inv_anchor_key = compute_record_keys(domain, item)
                normalized.append(
                    {
                        "row_uid": row_uid,
                        "doc_id": doc_id,
                        "line_id": line_id,
                        "doc_code": doc_code,
                        "biz_key": inv_biz_key,
                        "anchor_key": inv_anchor_key,
                        "doc_date": str(item.get("date") or now_str[:10])[:32],
                        "pubts": now_str,
                        "status": "SYNCED",
                        "org_name": None,
                        "partner_name": None,
                        "project_code": None,
                        "owner_name": None,
                        "material_code": str(item.get("productCode") or mat_id)[:128] or None,
                        "material_name": str(item.get("productName") or "")[:255] or None,
                        "qty": qty_val,
                        "amount": amt_val,
                        "raw_payload": json.dumps(item, ensure_ascii=False),
                    }
                )
                continue

            row_uid, doc_id, line_id = _build_unit_row_identity(
                domain, item, f"{domain}-{page}-{idx}"
            )
            if style == "voucher_pager":
                head = item.get("head") or {}
                doc_code_val = str(
                    head.get("displaybillcode")
                    or head.get("code")
                    or head.get("billcode")
                    or doc_id
                )
            elif domain == "org_role":
                doc_code_val = str(
                    item.get("roleCode") or item.get("code") or item.get("userCode") or doc_id
                )
            elif domain == "mfg_bom":
                doc_code_val = str(
                    item.get("productCode") or item.get("code") or item.get("wbsCode") or doc_id
                )
            else:
                doc_code_val = str(item.get("code") or doc_id)
            material_name_raw = (
                (
                    item.get("roleName")
                    or item.get("userName")
                    or item.get("product_cName")
                    or item.get("materialName")
                    or ""
                )
                if domain == "org_role"
                else (
                    item.get("product_cName")
                    or item.get("productName")
                    or item.get("skuName")
                    or item.get("bomComponent_productName")
                    or item.get("OrderProduct_productName")
                    or item.get("materialName")
                    or ""
                )
            )
            rec_biz_key, rec_anchor_key = compute_record_keys(domain, item)
            doc_date_val, project_val, qty_val, amt_val = _extract_normalized_fields(
                domain, style, item
            )
            head_obj = item.get("head") if (style == "voucher_pager" and isinstance(item.get("head"), dict)) else {}
            pubts_raw = item.get("pubts") or head_obj.get("ts") or head_obj.get("maketime") or now_str
            normalized.append(
                {
                    "row_uid": row_uid,
                    "doc_id": doc_id,
                    "line_id": line_id,
                    "doc_code": doc_code_val,
                    "biz_key": rec_biz_key,
                    "anchor_key": rec_anchor_key,
                    "doc_date": doc_date_val,
                    "pubts": str(pubts_raw)[:32],
                    "status": str(
                        item.get("status")
                        or item.get("verifystate")
                        or head_obj.get("voucherStatus")
                        or ""
                    )[:64]
                    or None,
                    "org_name": str(
                        item.get("org_name")
                        or item.get("orgName")
                        or (head_obj.get("accbook") or {}).get("name", "")
                        if isinstance(head_obj.get("accbook"), dict)
                        else (item.get("org_name") or item.get("orgName") or "")
                    )[:200]
                    or None,
                    "partner_name": str(
                        item.get("agentId_name")
                        or item.get("customerName")
                        or item.get("vendor_name")
                        or item.get("invoiceVendor_name")
                        or item.get("subcontractVendorName")
                        or item.get("partnerName")
                        or ""
                    )[:200]
                    or None,
                    "project_code": project_val,
                    "owner_name": str(
                        item.get("corpContact_name")
                        or item.get("corpContactUserName")
                        or item.get("ownerName")
                        or item.get("creator")
                        or (head_obj.get("maker") or {}).get("name", "")
                        if isinstance(head_obj.get("maker"), dict)
                        else (
                            item.get("corpContact_name")
                            or item.get("corpContactUserName")
                            or item.get("ownerName")
                            or item.get("creator")
                            or ""
                        )
                    )[:100]
                    or None,
                    "material_code": str(
                        item.get("product_cCode")
                        or item.get("productCode")
                        or item.get("skuCode")
                        or item.get("bomComponent_productCode")
                        or item.get("OrderProduct_productCode")
                        or item.get("OrderProduct_materialCode")
                        or item.get("materialCode")
                        or ""
                    )[:128]
                    or None,
                    "material_name": str(material_name_raw)[:255] or None,
                    "qty": qty_val,
                    "amount": amt_val,
                    "raw_payload": json.dumps(item, ensure_ascii=False),
                }
            )
        next_cursor = normalized[-1]["pubts"] if normalized else (cursor or now_str)
        if style in ("empty", "external_data", "tree_post"):
            has_more = False
        elif style == "inventory_cost_upstream":
            has_more = len(stock_rows) >= page_size
        elif page_count is not None:
            has_more = page < page_count and len(normalized) > 0
        else:
            effective_ps = remote_page_size or page_size
            has_more = fetched_item_count >= effective_ps and len(normalized) > 0
        return {
            "page": page,
            "records": normalized,
            "has_more": has_more,
            "cursor": next_cursor,
            "remote_total": remote_total,
            "page_count": page_count,
            "remote_page_size": remote_page_size,
            "mode": "live",
        }

    async def probe_remote_total(self, client: httpx.AsyncClient | None, domain: str) -> int | None:
        """以 pageSize=1 的不带过滤请求获取远端真实总行数（单次请求，失败时返回 None 不影响同步）。"""
        if self.mode != "live" or client is None:
            return None
        api_cfg = UNIT_API_CONFIG_MAP.get(domain) or {}
        style = str(api_cfg.get("style", "paged"))
        if style not in ("paged", "efi_paged", "page_pager"):
            return None
        try:
            token = await self.token_manager.get_token(client, mode=self.mode)
            url = f"{settings.YS_BASE_URL.rstrip('/')}{api_cfg['path']}"
            extra_body = api_cfg.get("extra_body")
            payload: dict[str, Any] = dict(extra_body) if isinstance(extra_body, dict) else {}
            if api_cfg.get("uses_tenant_id") and settings.YS_TENANT_ID:
                payload["tenantId"] = settings.YS_TENANT_ID
            if style == "page_pager":
                payload["page"] = {"pageIndex": 1, "pageSize": 1}
            else:
                payload["pageIndex"] = 1
                payload["pageSize"] = 1
            if style == "efi_paged":
                now_cst = utc_now_naive() + timedelta(hours=8)
                payload["pubts"] = f"2000-01-01 00:00:00~{now_cst.strftime('%Y-%m-%d 23:59:59')}"
            resp = await request_with_retry(
                client,
                "POST",
                url,
                limiter=self.limiter,
                max_retries=3,
                base_backoff=1.0,
                retry_codes={"310504"},
                sleep_fn=self._sleep,
                params={"access_token": token},
                json=payload,
            )
            data_obj = resp.json().get("data")
            if not isinstance(data_obj, dict):
                return None
            for key in ("recordCount", "totalCount", "total"):
                val = _as_int(data_obj.get(key))
                if val is not None:
                    return val
        except Exception as exc:  # noqa: BLE001  探测失败不得中断已完成的增量落库
            logger.warning(
                "probe remote total failed for %s: %s",
                domain,
                redact_sensitive(str(exc)),
            )
        return None

    async def run_unit_sync(
        self,
        db: AsyncSession,
        *,
        domain: str,
        sync_strategy: str = "incremental",
        start_time: str | None = None,
        end_time: str | None = None,
        max_pages: int | None = None,
        operator_id: str | None = None,
        should_stop: Callable[[], bool] | None = None,
        slice_start_month: str | None = None,
        slice_end_month: str | None = None,
    ) -> dict[str, Any]:
        """执行单域同步：跨进程域级互斥锁 + 断点续拉 + 差异驱动策略。"""
        assert_sync_enabled()
        if self.mode != "live":
            return await self._run_unit_sync_core(
                db,
                domain=domain,
                sync_strategy=sync_strategy,
                start_time=start_time,
                end_time=end_time,
                max_pages=max_pages,
                operator_id=operator_id,
                should_stop=should_stop,
                slice_start_month=slice_start_month,
                slice_end_month=slice_end_month,
            )

        k1 = zlib.crc32(f"ys-sync:{domain}".encode()) & 0x7FFFFFFF
        k2 = 0x5953
        # 必须使用显式 Connection 持有会话级 advisory lock：
        # Session.commit() 会把连接归还连接池，随后 unlock 可能落到另一条连接上导致锁永久泄漏。
        async with main_engine.connect() as lock_conn:
            acquired = bool(
                (
                    await lock_conn.execute(
                        text("SELECT pg_try_advisory_lock(:k1, :k2)"),
                        {"k1": k1, "k2": k2},
                    )
                ).scalar()
            )
            await lock_conn.commit()
            if not acquired:
                current_now = utc_now_naive()
                skip_batch_no = (
                    f"YS-{current_now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
                )
                return {
                    "domain": domain,
                    "mode": self.mode,
                    "sync_strategy": sync_strategy,
                    "synced_pages": 0,
                    "fetched_rows": 0,
                    "upserted_rows": 0,
                    "has_more": True,
                    "local_total": 0,
                    "remote_total": None,
                    "batch_no": skip_batch_no,
                    "status": "running",
                    "message": f"[{self.mode}] {domain} 正在由其他任务同步中，已跳过重复触发",
                }
            try:
                return await self._run_unit_sync_core(
                    db,
                    domain=domain,
                    sync_strategy=sync_strategy,
                    start_time=start_time,
                    end_time=end_time,
                    max_pages=max_pages,
                    operator_id=operator_id,
                    should_stop=should_stop,
                    slice_start_month=slice_start_month,
                    slice_end_month=slice_end_month,
                )
            finally:
                try:
                    await lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:k1, :k2)"),
                        {"k1": k1, "k2": k2},
                    )
                    await lock_conn.commit()
                except Exception:
                    logger.warning("释放域级同步锁失败: %s", domain, exc_info=True)

    async def _run_unit_sync_core(
        self,
        db: AsyncSession,
        *,
        domain: str,
        sync_strategy: str = "incremental",
        start_time: str | None = None,
        end_time: str | None = None,
        max_pages: int | None = None,
        operator_id: str | None = None,
        should_stop: Callable[[], bool] | None = None,
        slice_start_month: str | None = None,
        slice_end_month: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        now = utc_now_naive()
        domain_group, domain_title = resolve_unit_meta(domain)
        mode = self.mode
        is_live = mode == "live"
        batch_no = f"YS-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

        # [YS_SYNC_V150_UNIFIED_AUDIT] 7 张审计域独立结构化专表走统一控制面分发
        unit_api_cfg = UNIT_API_CONFIG_MAP.get(domain) or {}
        if unit_api_cfg.get("style") == "dedicated_audit_ods":
            from app.sync.ys_audit_sync import sync_single_audit_unit

            return await sync_single_audit_unit(
                db,
                unit_key=domain,
                mode=mode,
                sync_strategy=sync_strategy,
                batch_no=batch_no,
                operator_id=operator_id,
            )

        # 未配置直连 API 或一期遗留汇总域：安全跳过（绝不抛错阻断 worker/批量任务）
        if is_live and (domain in LEGACY_SUMMARY_DOMAINS or domain not in UNIT_API_CONFIG_MAP):
            local_total = int(
                (
                    await db.execute(
                        text(
                            "SELECT COUNT(*) FROM sync_ys_records "
                            "WHERE unit_key = :domain AND is_mock = false "
                            "AND COALESCE(status, '') <> 'DELETED' "
                            "AND COALESCE(sync_status, 'active') = 'active'"
                        ),
                        {"domain": domain},
                    )
                ).scalar()
                or 0
            )
            reason = LEGACY_SUMMARY_DOMAINS.get(domain, "未配置用友 OpenAPI 路径映射")
            return {
                "domain": domain,
                "mode": mode,
                "sync_strategy": sync_strategy,
                "synced_pages": 0,
                "fetched_rows": 0,
                "upserted_rows": 0,
                "has_more": False,
                "local_total": local_total,
                "remote_total": None,
                "batch_no": batch_no,
                "status": "succeeded",
                "message": f"[{mode}] {domain} 跳过同步：{reason}",
            }

        # 读取数据库全局同步设置；有效 QPS 取环境变量与库表配置的较小值，强制全局限速优先
        # [YS_SYNC_V126_TIME_SCOPE] 同步读取全局时间维度窗口（主数据/快照自动豁免，单据与财务流水生效）
        db_cfg = (
            (
                await db.execute(
                    text(
                        "SELECT * FROM sync_ys_settings "
                        "ORDER BY CASE WHEN id = 'default' THEN 0 ELSE 1 END, updated_at DESC LIMIT 1"
                    )
                )
            )
            .mappings()
            .first()
        )
        scope_floor_str: str | None = None
        scope_floor_ym: str | None = None
        if db_cfg and not (
            domain.startswith(("org_", "master_")) or domain in ("scm_current_stock", "fin_inventory_cost")
        ):
            scope_mode = str(db_cfg.get("sync_time_scope_mode") or "all").strip().lower()
            scope_val = int(db_cfg.get("sync_time_scope_value") or 0)
            now_cst_scope = now + timedelta(hours=8)
            if scope_mode == "since_year" and 2000 <= scope_val <= 2100:
                scope_floor_str = f"{scope_val:04d}-01-01 00:00:00"
                scope_floor_ym = f"{scope_val:04d}-01"
            elif scope_mode == "recent_months" and 1 <= scope_val <= 120:
                total_m = now_cst_scope.year * 12 + (now_cst_scope.month - 1) - scope_val
                fy, fm = divmod(total_m, 12)
                fm += 1
                scope_floor_str = f"{fy:04d}-{fm:02d}-01 00:00:00"
                scope_floor_ym = f"{fy:04d}-{fm:02d}"
        # 仅当调用方显式传入 start_time 且早于时间范围下界时才裁剪，绝不伪造 start_time 劫持增量模式为 range 重扫！
        if scope_floor_str and start_time and start_time < scope_floor_str:
            start_time = scope_floor_str
        if scope_floor_ym and slice_start_month and slice_start_month < scope_floor_ym:
            slice_start_month = scope_floor_ym
        env_qps = max(1, int(settings.YS_SYNC_QPS_LIMIT or 1))
        if db_cfg:
            db_qps = max(1, min(10, int(db_cfg["qps_limit"] or env_qps)))
            effective_qps = max(1, min(db_qps, env_qps))
            db_max_pages = max(1, int(db_cfg["max_pages_per_run"] or self.max_pages))
            db_page_size = int(db_cfg["page_size"] or 50)
        else:
            effective_qps = max(1, min(self.qps_limit, env_qps))
            db_max_pages = max(1, min(self.max_pages, settings.YS_SYNC_MAX_PAGES))
            db_page_size = 100 if is_live else 50
        if effective_qps != self.qps_limit or getattr(self.limiter, "_db_global", False) != is_live:
            self.qps_limit = effective_qps
            self.limiter = AsyncQpsLimiter(effective_qps, sleep_fn=self._sleep, db_global=is_live)

        page_limit = (
            min(max(1, int(max_pages)), 200)
            if max_pages is not None
            else min(max(1, db_max_pages), 200)
        )
        effective_page_size = max(10, min(200, db_page_size)) if is_live else 50

        wm_res = await db.execute(
            text("SELECT cursor, record_count FROM sync_ys_watermarks WHERE domain = :domain"),
            {"domain": domain},
        )
        wm_row = wm_res.mappings().first()
        current_cursor: str | None = wm_row["cursor"] if wm_row else None

        uc_res = await db.execute(
            text(
                "SELECT backfill_next_page, backfill_done, remote_total, backfill_started_at, "
                "extra_params, auto_sync_enabled, interval_minutes "
                "FROM sync_ys_unit_configs WHERE id = :domain"
            ),
            {"domain": domain},
        )
        uc_row = uc_res.mappings().first()
        known_remote_total: int | None = (
            int(uc_row["remote_total"])
            if (uc_row is not None and uc_row["remote_total"] is not None)
            else None
        )
        api_cfg = UNIT_API_CONFIG_MAP.get(domain) or {}
        api_style = str(api_cfg.get("style") or "")
        is_slice_capable = is_slice_capable_domain(domain)
        uc_exists = uc_row is not None
        backfill_done = bool(uc_row["backfill_done"]) if uc_row is not None else (not is_live)
        auto_sync_enabled = (
            bool(uc_row["auto_sync_enabled"]) if uc_row is not None else False
        )
        interval_minutes = (
            max(5, int(uc_row["interval_minutes"] or 60)) if uc_row is not None else 60
        )
        backfill_next_page = (
            max(1, int(uc_row["backfill_next_page"] or 1)) if uc_row is not None else 1
        )
        bf_marker = str(uc_row["backfill_started_at"] or "") if uc_row is not None else ""
        extra_params_raw = str(uc_row["extra_params"] or "") if uc_row is not None else ""
        stored_slice_range = parse_slice_range_extra(extra_params_raw)
        explicit_slice_range = normalize_slice_range(slice_start_month, slice_end_month)
        run_start_cst = to_cst_str(now)

        count_sql = (
            "SELECT COUNT(*) FROM sync_ys_records "
            "WHERE unit_key = :domain AND is_mock = false AND COALESCE(status, '') <> 'DELETED' "
            "AND COALESCE(sync_status, 'active') = 'active'"
            if is_live
            else "SELECT COUNT(*) FROM sync_ys_records "
            "WHERE unit_key = :domain AND COALESCE(status, '') <> 'DELETED' "
            "AND COALESCE(sync_status, 'active') = 'active'"
        )
        baseline_local_rows = int(
            (await db.execute(text(count_sql), {"domain": domain})).scalar() or 0
        )
        local_count = baseline_local_rows

        # 首次同步自动确认：上游均已完成且本地有效行数已覆盖远端总量时，标记完成并转入水位增量，
        # 避免已覆盖的数据反复参与全量/按月切片。
        auto_confirm_note = ""
        if (
            is_live
            and uc_exists
            and not backfill_done
            and baseline_local_rows > 0
            and known_remote_total is not None
            and baseline_local_rows >= known_remote_total
            and (is_slice_capable or backfill_next_page <= 1)
            and await _upstream_completed(db, domain)
        ):
            marker_confirm = (
                f"R|{now.strftime('%Y%m%d%H%M%S')}|{known_remote_total}"
                if baseline_local_rows != known_remote_total
                else None
            )
            cleaned_extra = update_extra_params(extra_params_raw, clear_slice_range=True)
            confirm_msg = (
                f"首次同步自动确认完成：本地 {baseline_local_rows} / "
                f"远端 {known_remote_total}，后续仅按水位增量，不再参与全量/按月切片"
            )
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_unit_configs
                    SET backfill_done = true,
                        backfill_next_page = 1,
                        backfill_started_at = :marker,
                        extra_params = :extra,
                        last_run_message = :msg,
                        last_run_at = :now,
                        updated_at = :now
                    WHERE id = :domain
                    """
                ),
                {
                    "marker": marker_confirm,
                    "extra": cleaned_extra,
                    "msg": confirm_msg,
                    "now": now,
                    "domain": domain,
                },
            )
            await db.commit()
            backfill_done = True
            backfill_next_page = 1
            bf_marker = marker_confirm or ""
            extra_params_raw = cleaned_extra or ""
            stored_slice_range = None
            current_cursor = _later_cursor(current_cursor, run_start_cst)
            auto_confirm_note = (
                "首次同步已自动确认完成（上游已完成且本地覆盖达标），后续仅水位增量；"
            )

        phase = "incremental"
        explicit_range = bool(start_time or end_time)
        start_page = 1
        incremental_cursor: str | None = None
        fast_incremental = False
        is_backfill_phase = False
        slice_state: dict[str, Any] | None = None
        full_start: datetime | None = None
        full_only_scan_start: datetime | None = None
        reconcile_soft_delete = False
        diff_escalate = False
        skip_reason: str | None = None
        slice_supplement = False
        slice_range_start: str | None = None
        slice_range_end: str | None = None

        def _init_non_slice_backfill(reset: bool) -> None:
            nonlocal phase, start_page, full_start, is_backfill_phase, reconcile_soft_delete
            phase = "backfill"
            is_backfill_phase = True
            if reset:
                start_page = 1
                full_start = now
                reconcile_soft_delete = True
            else:
                start_page = backfill_next_page
                fm = parse_full_marker(bf_marker)
                if fm is not None:
                    full_start = fm
                    reconcile_soft_delete = True
                elif start_page == 1:
                    full_start = now
                    reconcile_soft_delete = True
                else:
                    full_start = None
                    reconcile_soft_delete = False

        def _init_slice_backfill(
            reset: bool,
            range_override: tuple[str | None, str | None] | None = None,
            supplement: bool = False,
        ) -> None:
            nonlocal phase, slice_state, start_page, is_backfill_phase
            nonlocal slice_supplement, slice_range_start, slice_range_end
            phase = "slice_backfill"
            is_backfill_phase = True
            slice_supplement = supplement
            parsed = None if reset else parse_slice_marker(bf_marker)
            requested = (
                normalize_slice_range(*range_override)
                if range_override is not None
                else explicit_slice_range
            )
            if requested is None and parsed is not None and not reset:
                requested = stored_slice_range or (parsed["month"], parsed["month"])
            if requested is None:
                current_cst = to_cst_str(now)
                current_month = current_cst[:7]
                requested = stored_slice_range or (current_month, current_month)
            range_start_m, range_end_m = requested
            if (
                parsed is not None
                and not reset
                and not range_override
                and range_start_m <= str(parsed["month"]) <= range_end_m
            ):
                start_month_val = str(parsed["month"])
                started_at = str(parsed["started_at"])
                streak = int(parsed["empty_streak"])
                page_in_month = 1 if parsed["legacy"] else max(1, backfill_next_page)
            else:
                started_at = (
                    str(parsed["started_at"])
                    if (parsed is not None and not reset and range_override is None)
                    else to_cst_str(now)
                )
                start_month_val = range_end_m
                streak = 0
                page_in_month = 1
            slice_state = {
                "started_at": started_at,
                "month": start_month_val,
                "empty_streak": streak,
                "page": page_in_month,
                "range_start": range_start_m,
                "range_end": range_end_m,
            }
            slice_range_start = range_start_m
            slice_range_end = range_end_m
            start_page = int(page_in_month)

        def _setup_incremental(escalate: bool = False) -> None:
            nonlocal phase, fast_incremental, incremental_cursor, start_page, diff_escalate, full_only_scan_start
            phase = "incremental"
            diff_escalate = escalate
            is_full_only_inc = str(get_unit_inc_contract(domain).get("filter_mode") or "") == "full_only"
            if api_style in ("paged", "efi_paged", "page_pager", "voucher_pager"):
                fast_incremental = True
                inc_lower: str | None = None
                inc_page = 1
                resumed = False
                resumed_scan_start: datetime | None = None
                if bf_marker.startswith(INC_MARKER_PREFIX):
                    parts = bf_marker.split("|")
                    if len(parts) >= 3 and parts[2].isdigit() and parts[1]:
                        inc_lower = parts[1]
                        inc_page = max(1, int(parts[2]))
                        resumed = True
                        if len(parts) >= 4 and parts[3]:
                            try:
                                resumed_scan_start = datetime.strptime(parts[3][:19], FMT_DT)
                            except ValueError:
                                resumed_scan_start = None
                if resumed and inc_lower and current_cursor:
                    try:
                        low_dt = datetime.strptime(inc_lower[:19], FMT_DT)
                        cur_dt = datetime.strptime(current_cursor[:19], FMT_DT)
                        if low_dt < cur_dt - timedelta(days=1):
                            resumed = False
                    except ValueError:
                        pass
                if resumed and inc_lower:
                    incremental_cursor = inc_lower
                    start_page = inc_page
                    if is_full_only_inc:
                        full_only_scan_start = resumed_scan_start
                else:
                    base_dt: datetime | None = None
                    if current_cursor:
                        try:
                            base_dt = datetime.strptime(current_cursor[:19], FMT_DT)
                        except ValueError:
                            base_dt = None
                    if base_dt is None:
                        base_dt = now + timedelta(hours=8) - timedelta(days=3)
                    incremental_cursor = (base_dt - timedelta(days=1)).strftime(FMT_DT)
                    start_page = 1
                    if is_full_only_inc:
                        full_only_scan_start = now
            else:
                if current_cursor:
                    try:
                        cur_dt = datetime.strptime(current_cursor[:19], FMT_DT)
                        incremental_cursor = (cur_dt - timedelta(minutes=5)).strftime(FMT_DT)
                    except ValueError:
                        incremental_cursor = None
                start_page = 1
            if scope_floor_str and (not incremental_cursor or incremental_cursor < scope_floor_str):
                incremental_cursor = scope_floor_str

        if not is_live:
            if explicit_range:
                phase = "range"
            elif sync_strategy == "full":
                phase = "backfill"
            else:
                phase = "incremental"
        elif explicit_range:
            phase = "range"
        elif is_slice_capable and stored_slice_range is not None and explicit_slice_range is None:
            # 继续中断的显式切片月份范围；补采场景保持 backfill_done 不变
            _init_slice_backfill(
                reset=False,
                range_override=stored_slice_range,
                supplement=backfill_done,
            )
        elif sync_strategy == "full":
            if is_slice_capable:
                if explicit_slice_range is not None:
                    _init_slice_backfill(
                        reset=True,
                        range_override=explicit_slice_range,
                        supplement=backfill_done,
                    )
                elif backfill_done:
                    # 首次同步已确认完成：后续仅按水位增量，不再自动全量按月切片
                    _setup_incremental(escalate=False)
                else:
                    slice_meta = parse_slice_marker(bf_marker)
                    resumed_range = stored_slice_range or (
                        (slice_meta["month"], slice_meta["month"]) if slice_meta else None
                    )
                    if resumed_range is not None:
                        _init_slice_backfill(
                            reset=False, range_override=resumed_range, supplement=False
                        )
                    else:
                        skip_reason = (
                            "按月切片需先指定切片月份范围（sliceStartMonth/sliceEndMonth）"
                            "或确认首次同步完成，不再自动全量切片"
                        )
            elif backfill_done:
                _init_non_slice_backfill(reset=True)
            else:
                _init_non_slice_backfill(reset=False)
        elif sync_strategy == "fast":
            contract = get_unit_inc_contract(domain)
            if contract.get("channel") != "fast":
                skip_reason = (
                    f"归属 {contract.get('tier')} 类（{contract.get('channel')}），"
                    "白天快通道自动跳过，留待夜间低峰执行"
                )
            else:
                _setup_incremental(escalate=False)
                phase = "fast_incremental"
                # 快通道只保近 72 小时热增量，并与现有水位回溯 15 分钟取更近者，绝不被历史回填阻塞
                recent_72h = (now + timedelta(hours=8) - timedelta(hours=72)).strftime(FMT_DT)
                if not incremental_cursor or incremental_cursor < recent_72h:
                    incremental_cursor = recent_72h
                start_page = 1
                page_limit = min(page_limit, 10)
        elif sync_strategy == "incremental":
            if not backfill_done:
                if is_slice_capable:
                    slice_meta = parse_slice_marker(bf_marker)
                    if explicit_slice_range is not None:
                        _init_slice_backfill(
                            reset=True, range_override=explicit_slice_range, supplement=False
                        )
                    elif stored_slice_range is not None:
                        _init_slice_backfill(
                            reset=False, range_override=stored_slice_range, supplement=False
                        )
                    elif slice_meta is not None:
                        _init_slice_backfill(
                            reset=False,
                            range_override=(slice_meta["month"], slice_meta["month"]),
                            supplement=False,
                        )
                    else:
                        # 不再自动全量按月切片：先按水位增量，等待确认首同步或显式切片范围
                        _setup_incremental(escalate=False)
                else:
                    _init_non_slice_backfill(reset=False)
            elif domain == "fin_inventory_cost":
                if "night_accel" in str(operator_id or ""):
                    _init_non_slice_backfill(reset=(backfill_next_page <= 1))
                else:
                    skip_reason = (
                        "上游现存量联动快照域白天跳过，留待夜间加速通道自动刷新或手动触发 full"
                    )
            else:
                _setup_incremental(escalate=False)
        else:  # diff 或未知模式按差异驱动策略处理
            if explicit_slice_range is not None and is_slice_capable:
                _init_slice_backfill(
                    reset=True,
                    range_override=explicit_slice_range,
                    supplement=backfill_done,
                )
            elif not backfill_done:
                if is_slice_capable:
                    slice_meta = parse_slice_marker(bf_marker)
                    if stored_slice_range is not None:
                        _init_slice_backfill(
                            reset=False, range_override=stored_slice_range, supplement=False
                        )
                    elif slice_meta is not None:
                        _init_slice_backfill(
                            reset=False,
                            range_override=(slice_meta["month"], slice_meta["month"]),
                            supplement=False,
                        )
                    else:
                        _setup_incremental(escalate=False)
                else:
                    _init_non_slice_backfill(reset=False)
            elif domain == "fin_inventory_cost":
                skip_reason = (
                    "上游现存量联动快照域已完成回填，diff 模式跳过；如需刷新请手动触发 full"
                )
            elif (
                api_style == "voucher_pager"
                or known_remote_total is None
                or local_count == known_remote_total
            ):
                _setup_incremental()
            elif local_count < known_remote_total:
                _setup_incremental(escalate=not is_slice_capable)
            else:
                # 本地多/历史重复：只做水位增量，不再自动全量切片/全表对账（需手动 full 才清理）
                _setup_incremental()

        if skip_reason:
            # [YS_SYNC_V125_SKIP_LOG] 跳过时恢复水位状态（避免后台触发卡在 queued）并写入明确流水日志
            skip_now = utc_now_naive()
            skip_msg = f"[{mode}] {domain_title}（{domain}）跳过执行：{skip_reason}"
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_watermarks
                    SET status = CASE WHEN status IN ('queued', 'running') THEN 'succeeded' ELSE status END,
                        sync_started_at = NULL,
                        sync_phase = NULL,
                        progress_pages = NULL,
                        progress_total_pages = NULL,
                        progress_rows = NULL,
                        eta_seconds = NULL,
                        updated_at = :now
                    WHERE domain = :domain
                    """
                ),
                {"now": skip_now, "domain": domain},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_logs (
                        id, batch_no, domain, mode, idempotency_key,
                        record_count, duration_ms, status, message, operator_id, created_at
                    ) VALUES (
                        :id, :batch_no, :domain, :mode, :idempotency_key,
                        0, :duration_ms, 'succeeded', :message, :operator_id, :created_at
                    )
                    """
                ),
                {
                    "id": f"log-{uuid.uuid4().hex[:24]}",
                    "batch_no": batch_no,
                    "domain": domain,
                    "mode": mode,
                    "idempotency_key": f"{domain}:{sync_strategy}:{batch_no}",
                    "duration_ms": max(1, int((time.monotonic() - started) * 1000)),
                    "message": skip_msg,
                    "operator_id": operator_id,
                    "created_at": skip_now,
                },
            )
            await db.commit()
            return {
                "domain": domain,
                "mode": mode,
                "sync_strategy": sync_strategy,
                "synced_pages": 0,
                "fetched_rows": 0,
                "upserted_rows": 0,
                "has_more": False,
                "local_total": local_count,
                "remote_total": known_remote_total,
                "batch_no": batch_no,
                "status": "succeeded",
                "message": skip_msg,
            }

        synced_pages = 0
        fetched_rows = 0
        upserted_rows = 0
        soft_deleted_rows = 0
        completed_all_pages = False
        last_page_processed = start_page - 1
        latest_cursor = current_cursor
        max_fetched_pubts: str | None = None
        latest_remote_total: int | None = None
        needs_full_rescan = False
        last_pp: int | None = None
        last_ptp: int | None = None
        last_pr: int | None = 0
        last_eta: int | None = None
        slice_state_final: dict[str, Any] | None = None
        skipped_anchor_rows = 0
        skipped_frozen_rows = 0

        # 初始化/续传断点状态
        if is_live and uc_exists:
            if phase == "backfill":
                marker_save = (
                    f"{FULL_MARKER_PREFIX}{full_start.strftime(FMT_DT)}"
                    if full_start is not None
                    else None
                )
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET backfill_next_page = :np,
                            backfill_done = false,
                            backfill_started_at = :marker,
                            updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {"np": start_page, "marker": marker_save, "now": now, "domain": domain},
                )
            elif phase == "slice_backfill" and slice_state is not None:
                marker_save = encode_slice_marker(
                    str(slice_state["started_at"]),
                    str(slice_state["month"]),
                    int(slice_state["empty_streak"]),
                )
                slice_extra = update_extra_params(
                    extra_params_raw,
                    slice_range=(
                        str(slice_range_start or slice_state["range_start"]),
                        str(slice_range_end or slice_state["range_end"]),
                    ),
                )
                extra_params_raw = slice_extra or ""
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET backfill_next_page = :np,
                            backfill_done = :done_flag,
                            backfill_started_at = :marker,
                            extra_params = :extra,
                            updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {
                        "np": int(slice_state["page"]),
                        "done_flag": bool(backfill_done) if slice_supplement else False,
                        "marker": marker_save,
                        "extra": slice_extra,
                        "now": now,
                        "domain": domain,
                    },
                )
            elif phase == "incremental" and fast_incremental and incremental_cursor:
                marker_inc = f"{INC_MARKER_PREFIX}{incremental_cursor}|{start_page}"
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET backfill_started_at = :marker, updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {"marker": marker_inc, "now": now, "domain": domain},
                )

        # 开始拉取前立即标记水位状态为 running（后台同步中），让前端轮询实时感知进度
        await db.execute(
            text(
                """
                UPDATE sync_ys_watermarks
                SET sync_mode = :mode,
                    status = 'running',
                    last_error = NULL,
                    sync_started_at = :started_at,
                    sync_phase = :phase,
                    progress_pages = NULL,
                    progress_total_pages = NULL,
                    progress_rows = 0,
                    eta_seconds = NULL,
                    updated_at = :now
                WHERE domain = :domain
                """
            ),
            {
                "mode": mode,
                "started_at": now,
                "phase": phase,
                "now": now,
                "domain": domain,
            },
        )
        await db.commit()

        upsert_stmt = text(
            """
            INSERT INTO sync_ys_records (
                id, domain_group, unit_key, row_uid, doc_id, line_id,
                doc_code, doc_date, pubts, status, org_name, partner_name,
                project_code, owner_name, material_code, material_name,
                qty, amount, is_mock, raw_payload, synced_at,
                sync_status, biz_key, anchor_key
            ) VALUES (
                :id, :domain_group, :unit_key, :row_uid, :doc_id, :line_id,
                :doc_code, :doc_date, :pubts, :status, :org_name, :partner_name,
                :project_code, :owner_name, :material_code, :material_name,
                :qty, :amount, :is_mock, :raw_payload, :synced_at,
                'active', :biz_key, :anchor_key
            )
            ON CONFLICT (unit_key, row_uid) DO UPDATE SET
                sync_status = 'active',
                biz_key = COALESCE(EXCLUDED.biz_key, sync_ys_records.biz_key),
                anchor_key = COALESCE(EXCLUDED.anchor_key, sync_ys_records.anchor_key),
                doc_code = EXCLUDED.doc_code,
                doc_date = EXCLUDED.doc_date,
                pubts = EXCLUDED.pubts,
                status = EXCLUDED.status,
                org_name = EXCLUDED.org_name,
                partner_name = EXCLUDED.partner_name,
                project_code = EXCLUDED.project_code,
                owner_name = EXCLUDED.owner_name,
                material_code = EXCLUDED.material_code,
                material_name = EXCLUDED.material_name,
                qty = EXCLUDED.qty,
                amount = EXCLUDED.amount,
                is_mock = EXCLUDED.is_mock,
                raw_payload = EXCLUDED.raw_payload,
                synced_at = EXCLUDED.synced_at,
                is_frozen = false,
                frozen_at = NULL,
                last_reconciled_at = NULL
            """
        )

        record_meta = get_table_meta(domain)
        anchor_filter_enabled = bool(
            is_live and record_meta.anchor_filter_enabled and record_meta.upstream_anchor_table
        )
        anchor_keys_set: set[str] = set()
        if anchor_filter_enabled and record_meta.upstream_anchor_table:
            await ensure_keys_backfilled(db, record_meta.upstream_anchor_table)
            await db.commit()
            anchor_rows = (
                await db.execute(
                    text(
                        """
                        SELECT DISTINCT anchor_key
                        FROM sync_ys_records
                        WHERE unit_key = :upstream
                          AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                          AND anchor_key IS NOT NULL
                        """
                    ),
                    {"upstream": record_meta.upstream_anchor_table},
                )
            ).scalars().all()
            anchor_keys_set = {str(k) for k in anchor_rows if k}

        async def _apply_records(records: list[dict[str, Any]]) -> tuple[int, int]:
            nonlocal skipped_anchor_rows, skipped_frozen_rows
            if anchor_filter_enabled:
                filtered_records: list[dict[str, Any]] = []
                for rec in records:
                    ak = rec.get("anchor_key")
                    if ak and ak in anchor_keys_set:
                        filtered_records.append(rec)
                    else:
                        skipped_anchor_rows += 1
                records = filtered_records
            deduped_batch: dict[str, dict[str, Any]] = {}
            for rec in records:
                biz_key = rec.get("biz_key")
                anchor_key = rec.get("anchor_key")
                if biz_key is None or anchor_key is None:
                    try:
                        parsed_raw = json.loads(rec.get("raw_payload") or "{}")
                    except (TypeError, ValueError):
                        parsed_raw = None
                    fallback_biz, fallback_anchor = compute_record_keys(domain, parsed_raw)
                    biz_key = biz_key if biz_key is not None else fallback_biz
                    anchor_key = anchor_key if anchor_key is not None else fallback_anchor
                deduped_batch[rec["row_uid"]] = {
                    "id": f"ysr-{uuid.uuid4().hex[:24]}",
                    "domain_group": domain_group,
                    "unit_key": domain,
                    "row_uid": rec["row_uid"],
                    "doc_id": rec.get("doc_id"),
                    "line_id": rec.get("line_id"),
                    "doc_code": rec["doc_code"],
                    "doc_date": rec.get("doc_date"),
                    "pubts": rec.get("pubts"),
                    "status": rec.get("status"),
                    "org_name": rec.get("org_name"),
                    "partner_name": rec.get("partner_name"),
                    "project_code": rec.get("project_code"),
                    "owner_name": rec.get("owner_name"),
                    "material_code": rec.get("material_code"),
                    "material_name": rec.get("material_name"),
                    "qty": rec.get("qty", 0.0),
                    "amount": rec.get("amount", 0.0),
                    "is_mock": mode == "mock",
                    "raw_payload": rec.get("raw_payload"),
                    "synced_at": now,
                    "biz_key": biz_key,
                    "anchor_key": anchor_key,
                }
            if not deduped_batch:
                return 0, 0
            uids = list(deduped_batch.keys())
            existing_rows = (
                await db.execute(
                    text(
                        "SELECT row_uid, is_frozen, COALESCE(amount, 0) AS amount, "
                        "COALESCE(status, '') AS status, "
                        "COALESCE(sync_status, 'active') AS sync_status "
                        "FROM sync_ys_records "
                        "WHERE unit_key = :domain AND row_uid = ANY(:uids)"
                    ),
                    {"domain": domain, "uids": uids},
                )
            ).mappings().all()
            # [YS_MIRROR_RECONCILE_V1_4_0] 远端增量/全量同步命中已冻结行时自动解冻并覆盖，确保镜像与用友一致
            existing_live = {
                str(r["row_uid"])
                for r in existing_rows
                if r["status"] != "DELETED" and r["sync_status"] == "active"
            }
            if not deduped_batch:
                return 0, 0
            active_uids = list(deduped_batch.keys())
            new_live = sum(1 for uid in active_uids if uid not in existing_live)
            batch_params = list(deduped_batch.values())
            await db.execute(upsert_stmt, batch_params)
            return new_live, len(batch_params)

        async def _update_running_watermark(
            *,
            now_dt: datetime,
            phase_now: str,
            started_at: datetime,
            record_count: int,
            pp: int | None,
            ptp: int | None,
            pr: int | None,
            eta: int | None,
        ) -> None:
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_watermarks
                    SET sync_mode = :mode,
                        last_synced_at = :now,
                        status = 'running',
                        record_count = :record_count,
                        sync_started_at = :started_at,
                        sync_phase = :phase,
                        progress_pages = :pp,
                        progress_total_pages = :ptp,
                        progress_rows = :pr,
                        eta_seconds = :eta,
                        updated_at = :now
                    WHERE domain = :domain
                    """
                ),
                {
                    "mode": mode,
                    "now": now_dt,
                    "record_count": record_count,
                    "started_at": started_at,
                    "phase": phase_now,
                    "pp": pp,
                    "ptp": ptp,
                    "pr": pr,
                    "eta": eta,
                    "domain": domain,
                },
            )

        client_cm = (
            None
            if mode == "mock"
            else httpx.AsyncClient(timeout=settings.YS_TIMEOUT_SECONDS, trust_env=False)
        )
        client = await client_cm.__aenter__() if client_cm is not None else None

        try:
            if is_live and phase == "slice_backfill" and slice_state is not None:
                month = str(slice_state["month"])
                streak = int(slice_state["empty_streak"])
                slice_page = max(1, int(slice_state["page"]))
                slice_started = str(slice_state["started_at"])
                slice_range_begin = str(
                    slice_state.get("range_start") or slice_range_start or SLICE_MIN_MONTH
                )
                slice_reached_end = False
                while synced_pages < page_limit:
                    if should_stop is not None and should_stop():
                        break
                    pubts_start = f"{month}-01 00:00:00"
                    pubts_end_lt = _next_month_start(month)
                    page_data = await self.fetch_page(
                        client,
                        domain,
                        slice_page,
                        page_size=effective_page_size,
                        pubts_start=pubts_start,
                        pubts_end_lt=pubts_end_lt,
                        db=db,
                    )
                    synced_pages += 1
                    last_page_processed = slice_page
                    records: list[dict[str, Any]] = page_data.get("records") or []
                    fetched_rows += len(records)
                    new_live, batch_len = await _apply_records(records)
                    if batch_len:
                        local_count += new_live
                        upserted_rows += batch_len
                    page_now = utc_now_naive()
                    has_more_page = bool(page_data.get("has_more"))
                    remote_ps = int(page_data.get("remote_page_size") or 0)
                    expected_ps = (
                        min(effective_page_size, remote_ps)
                        if remote_ps > 0
                        else effective_page_size
                    )
                    slice_finished = (
                        ((not has_more_page) or not records)
                        if api_style == "voucher_pager"
                        else ((not has_more_page) or (len(records) < expected_ps) or not records)
                    )
                    if slice_finished:
                        if not records and slice_page == 1:
                            streak += 1
                        else:
                            streak = 0
                        prev_m = _prev_month_ym(month)
                        if prev_m < slice_range_begin:
                            slice_reached_end = True
                        else:
                            month = prev_m
                            slice_page = 1
                    else:
                        slice_page += 1
                    last_pp = synced_pages
                    last_ptp = None
                    last_pr = fetched_rows
                    last_eta = None
                    await _update_running_watermark(
                        now_dt=page_now,
                        phase_now="slice_backfill",
                        started_at=now,
                        record_count=local_count,
                        pp=last_pp,
                        ptp=None,
                        pr=last_pr,
                        eta=None,
                    )
                    if uc_exists:
                        marker_save = (
                            None
                            if slice_reached_end
                            else encode_slice_marker(slice_started, month, streak)
                        )
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET backfill_next_page = :np,
                                    backfill_done = :done_flag,
                                    backfill_started_at = :marker,
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {
                                "np": 1 if slice_reached_end else slice_page,
                                "done_flag": bool(backfill_done) if slice_supplement else False,
                                "marker": marker_save,
                                "now": page_now,
                                "domain": domain,
                            },
                        )
                    await db.commit()
                    if slice_reached_end:
                        break
                completed_all_pages = slice_reached_end
                slice_state_final = {
                    "month": month,
                    "empty_streak": streak,
                    "page": slice_page,
                    "started_at": slice_started,
                    "range_start": slice_range_begin,
                    "range_end": str(slice_state.get("range_end") or slice_range_end or month),
                    "reached_end": slice_reached_end,
                }
                if slice_reached_end and not slice_supplement:
                    latest_cursor = _later_cursor(current_cursor, slice_started or run_start_cst)
            else:
                page = start_page
                while synced_pages < page_limit:
                    if should_stop is not None and should_stop():
                        break
                    page_data = await self.fetch_page(
                        client,
                        domain,
                        page,
                        page_size=effective_page_size,
                        cursor=incremental_cursor,
                        start_time=start_time,
                        end_time=end_time,
                        db=db,
                    )
                    synced_pages += 1
                    last_page_processed = page
                    records = page_data.get("records") or []
                    fetched_rows += len(records)
                    for rec in records:
                        p_val = str(rec.get("pubts") or "").strip()[:19]
                        if (
                            len(p_val) >= 19
                            and p_val <= run_start_cst
                            and (max_fetched_pubts is None or p_val > max_fetched_pubts)
                        ):
                            max_fetched_pubts = p_val
                    if page_data.get("remote_total") is not None:
                        latest_remote_total = int(page_data["remote_total"])
                    new_live, batch_len = await _apply_records(records)
                    if batch_len:
                        local_count += new_live
                        upserted_rows += batch_len
                    page_now = utc_now_naive()
                    has_more_page = bool(page_data.get("has_more"))
                    is_done_now = not has_more_page
                    elapsed_sec = max(0.001, time.monotonic() - started)
                    progress_pages_val: int | None
                    progress_total_val: int | None
                    if phase == "backfill":
                        eff_remote_now = (
                            latest_remote_total
                            if latest_remote_total is not None
                            else known_remote_total
                        )
                        total_est = None
                        if eff_remote_now and eff_remote_now > 0 and effective_page_size > 0:
                            total_est = max(
                                1,
                                (eff_remote_now + effective_page_size - 1) // effective_page_size,
                            )
                        progress_pages_val = last_page_processed
                        progress_total_val = total_est
                        if total_est and synced_pages > 0 and total_est > last_page_processed:
                            last_eta = int(
                                elapsed_sec / synced_pages * (total_est - last_page_processed)
                            )
                        else:
                            last_eta = None
                    else:
                        pc = page_data.get("page_count")
                        progress_pages_val = page
                        progress_total_val = int(pc) if pc else None
                        if progress_total_val and synced_pages > 0 and progress_total_val > page:
                            last_eta = int(elapsed_sec / synced_pages * (progress_total_val - page))
                        else:
                            last_eta = None
                    last_pp = progress_pages_val
                    last_ptp = progress_total_val
                    last_pr = fetched_rows
                    await _update_running_watermark(
                        now_dt=page_now,
                        phase_now=phase,
                        started_at=now,
                        record_count=local_count,
                        pp=progress_pages_val,
                        ptp=progress_total_val,
                        pr=fetched_rows,
                        eta=last_eta,
                    )
                    if is_live and phase == "backfill" and uc_exists:
                        marker_save = None
                        if not is_done_now and full_start is not None:
                            marker_save = f"{FULL_MARKER_PREFIX}{full_start.strftime(FMT_DT)}"
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET backfill_next_page = :np,
                                    backfill_done = :done,
                                    backfill_started_at = :marker,
                                    remote_total = COALESCE(:rt, remote_total),
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {
                                "np": 1 if is_done_now else page + 1,
                                "done": is_done_now,
                                "marker": marker_save,
                                "rt": latest_remote_total,
                                "now": page_now,
                                "domain": domain,
                            },
                        )
                    elif is_live and fast_incremental and uc_exists:
                        if is_done_now:
                            marker_inc = None
                        elif full_only_scan_start is not None:
                            marker_inc = (
                                f"{INC_MARKER_PREFIX}{incremental_cursor}|{page + 1}|"
                                f"{full_only_scan_start.strftime(FMT_DT)}"
                            )
                        else:
                            marker_inc = f"{INC_MARKER_PREFIX}{incremental_cursor}|{page + 1}"
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET backfill_started_at = :marker,
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {"marker": marker_inc, "now": page_now, "domain": domain},
                        )
                    elif (
                        is_live
                        and latest_remote_total is not None
                        and uc_exists
                        and phase in ("incremental", "range")
                    ):
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET remote_total = :rt,
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {"rt": latest_remote_total, "now": page_now, "domain": domain},
                        )
                    await db.commit()
                    if is_done_now:
                        completed_all_pages = True
                        break
                    page += 1

            if not is_live and completed_all_pages and latest_cursor is None:
                latest_cursor = run_start_cst

            # ---- 收尾：远端探测、补扫升级、软删对账、游标推进 ----
            if is_live and fast_incremental and completed_all_pages:
                probed_total = await self.probe_remote_total(client, domain)
                if probed_total is not None:
                    latest_remote_total = probed_total
                # 现存量等 full_only 实时快照在从第 1 页完整翻完末页后，零额外 API 清理远端已清零幽灵行
                if (
                    domain == "scm_current_stock"
                    and full_only_scan_start is not None
                    and upserted_rows > 0
                ):
                    cutoff = full_only_scan_start - timedelta(seconds=2)
                    touched_rows = int(
                        (
                            await db.execute(
                                text(
                                    """
                                    SELECT COUNT(*)
                                    FROM sync_ys_records
                                    WHERE unit_key = :domain
                                      AND is_mock = false
                                      AND synced_at >= :cutoff
                                    """
                                ),
                                {"domain": domain, "cutoff": cutoff},
                            )
                        ).scalar()
                        or 0
                    )
                    if touched_rows > 0 and (
                        not latest_remote_total
                        or touched_rows >= int(latest_remote_total * 0.90)
                    ):
                        del_res = await db.execute(
                            text(
                                """
                                DELETE FROM sync_ys_records
                                WHERE unit_key = :domain
                                  AND is_mock = false
                                  AND is_frozen = false
                                  AND synced_at < :cutoff
                                """
                            ),
                            {"domain": domain, "cutoff": cutoff},
                        )
                        soft_deleted_rows = int(del_res.rowcount or 0)
                local_after = int(
                    (await db.execute(text(count_sql), {"domain": domain})).scalar() or 0
                )
                local_count = local_after
                # [YS_SYNC_UPGRADE_V2] 严禁因 local_after < probed_total 自动重置 backfill_done=false 触发全量重扫；
                # 差异交由夜间对账处理，白天始终推进至本轮实际最大 pubts（无新行时温和推进至 run_start_cst）。
                advance_target = max_fetched_pubts or run_start_cst
                latest_cursor = _later_cursor(current_cursor, advance_target)
                await db.commit()
            elif is_live and phase == "slice_backfill" and completed_all_pages:
                probed_total = await self.probe_remote_total(client, domain)
                if probed_total is not None:
                    latest_remote_total = probed_total
                local_now = int(
                    (await db.execute(text(count_sql), {"domain": domain})).scalar() or 0
                )
                local_count = local_now
                eff_remote = (
                    latest_remote_total if latest_remote_total is not None else known_remote_total
                )
                next_done = bool(
                    slice_supplement or (eff_remote is not None and local_now >= eff_remote)
                )
                cleaned_extra = update_extra_params(extra_params_raw, clear_slice_range=True)
                extra_params_raw = cleaned_extra or ""
                stored_slice_range = None
                if uc_exists:
                    await db.execute(
                        text(
                            """
                            UPDATE sync_ys_unit_configs
                            SET backfill_done = :done,
                                backfill_next_page = 1,
                                backfill_started_at = NULL,
                                extra_params = :extra,
                                remote_total = COALESCE(:rt, remote_total),
                                updated_at = :now
                            WHERE id = :domain
                            """
                        ),
                        {
                            "done": next_done,
                            "extra": cleaned_extra,
                            "rt": latest_remote_total,
                            "now": utc_now_naive(),
                            "domain": domain,
                        },
                    )
                    await db.commit()
                if slice_supplement:
                    latest_cursor = current_cursor
                elif next_done and slice_state_final is not None:
                    latest_cursor = _later_cursor(
                        current_cursor,
                        str(slice_state_final.get("started_at") or run_start_cst),
                    )
            elif is_live and phase == "backfill":
                if completed_all_pages:
                    if full_start is not None:
                        latest_cursor = to_cst_str(full_start)
                    elif not latest_cursor:
                        latest_cursor = run_start_cst
                    # [YS_MIRROR_GUARD_V1_5_1] 硬锁全量底账安全：按月切片/按期凭证/时间窗裁剪/拉取不完整时，严禁触发全表软删
                    allow_full_soft_delete = (
                        reconcile_soft_delete
                        and full_start is not None
                        and upserted_rows > 0
                        and not is_slice_capable
                        and not explicit_range
                        and scope_floor_str is None
                        and api_style
                        not in ("voucher_pager", "inventory_cost_upstream", "dedicated_audit_ods")
                    )
                    if allow_full_soft_delete and full_start is not None:
                        cutoff = full_start - timedelta(seconds=2)
                        if not anchor_filter_enabled and latest_remote_total and latest_remote_total > 0:
                            touched_rows = int(
                                (
                                    await db.execute(
                                        text(
                                            """
                                            SELECT COUNT(*)
                                            FROM sync_ys_records
                                            WHERE unit_key = :domain
                                              AND is_mock = false
                                              AND synced_at >= :cutoff
                                            """
                                        ),
                                        {"domain": domain, "cutoff": cutoff},
                                    )
                                ).scalar()
                                or 0
                            )
                            if touched_rows < int(latest_remote_total * 0.90):
                                allow_full_soft_delete = False
                    if allow_full_soft_delete and full_start is not None:
                        cutoff = full_start - timedelta(seconds=2)
                        del_res = await db.execute(
                            text(
                                """
                                UPDATE sync_ys_records
                                SET status = 'DELETED',
                                    sync_status = 'deleted_remote',
                                    last_reconciled_at = :now
                                WHERE unit_key = :domain
                                  AND is_mock = false
                                  AND is_frozen = false
                                  AND synced_at < :cutoff
                                  AND COALESCE(status, '') <> 'DELETED'
                                """
                            ),
                            {"domain": domain, "cutoff": cutoff, "now": utc_now_naive()},
                        )
                        soft_deleted_rows = int(del_res.rowcount or 0)
                if uc_exists:
                    if completed_all_pages:
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET backfill_done = true,
                                    backfill_next_page = 1,
                                    backfill_started_at = NULL,
                                    remote_total = COALESCE(:rt, remote_total),
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {
                                "rt": latest_remote_total,
                                "now": utc_now_naive(),
                                "domain": domain,
                            },
                        )
                    else:
                        marker_keep = (
                            f"{FULL_MARKER_PREFIX}{full_start.strftime(FMT_DT)}"
                            if full_start is not None
                            else None
                        )
                        next_page_save = (
                            last_page_processed + 1
                            if last_page_processed >= start_page
                            else start_page
                        )
                        await db.execute(
                            text(
                                """
                                UPDATE sync_ys_unit_configs
                                SET backfill_done = false,
                                    backfill_next_page = :np,
                                    backfill_started_at = :marker,
                                    remote_total = COALESCE(:rt, remote_total),
                                    last_run_at = :now,
                                    updated_at = :now
                                WHERE id = :domain
                                """
                            ),
                            {
                                "np": next_page_save,
                                "marker": marker_keep,
                                "rt": latest_remote_total,
                                "now": utc_now_naive(),
                                "domain": domain,
                            },
                        )
                    await db.commit()
            elif is_live and phase in ("incremental", "fast_incremental") and completed_all_pages:
                advance_target = max_fetched_pubts or run_start_cst
                latest_cursor = _later_cursor(current_cursor, advance_target)
                # 单页全快照接口（无增量删除推送的组织/主档/树接口）完整拉取后自动软删本轮未命中的幽灵行
                if api_style in ("empty", "external_data", "tree_post") and upserted_rows > 0:
                    snap_cutoff = now - timedelta(seconds=2)
                    del_snap = await db.execute(
                        text(
                            """
                            UPDATE sync_ys_records
                            SET status = 'DELETED',
                                sync_status = 'deleted_remote',
                                last_reconciled_at = :now
                            WHERE unit_key = :domain
                              AND is_mock = false
                              AND is_frozen = false
                              AND synced_at < :cutoff
                              AND COALESCE(status, '') <> 'DELETED'
                            """
                        ),
                        {"domain": domain, "cutoff": snap_cutoff, "now": utc_now_naive()},
                    )
                    soft_deleted_rows += int(del_snap.rowcount or 0)

            total_unit_rows = int(
                (await db.execute(text(count_sql), {"domain": domain})).scalar() or 0
            )
            if (
                is_live
                and domain == "fin_inventory_cost"
                and completed_all_pages
                and total_unit_rows > 0
            ):
                latest_remote_total = total_unit_rows
                if uc_exists:
                    await db.execute(
                        text(
                            """
                            UPDATE sync_ys_unit_configs
                            SET remote_total = :rt,
                                backfill_done = true,
                                backfill_next_page = 1,
                                backfill_started_at = NULL,
                                updated_at = :now
                            WHERE id = :domain
                            """
                        ),
                        {"rt": total_unit_rows, "now": utc_now_naive(), "domain": domain},
                    )

            final_remote = (
                latest_remote_total if latest_remote_total is not None else known_remote_total
            )
            if (
                is_live
                and uc_exists
                and phase in ("backfill", "slice_backfill")
                and completed_all_pages
                and not needs_full_rescan
            ):
                if final_remote is not None and total_unit_rows != final_remote:
                    marker_done_val = f"R|{utc_now_naive().strftime('%Y%m%d%H%M%S')}|{final_remote}"
                else:
                    marker_done_val = None
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET backfill_started_at = :marker,
                            updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {"marker": marker_done_val, "now": utc_now_naive(), "domain": domain},
                )
            still_has_more = (not completed_all_pages) or needs_full_rescan
            final_wm_status = "partial" if still_has_more else "succeeded"
            finish_now = utc_now_naive()

            if is_live and uc_exists and phase in ("incremental", "range"):
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET remote_total = COALESCE(:rt, remote_total),
                            last_run_at = :now,
                            updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {"rt": latest_remote_total, "now": finish_now, "domain": domain},
                )

            keep_progress = still_has_more
            wm_phase: str | None = None
            if keep_progress:
                wm_phase = (
                    "backfill_pending" if (phase == "incremental" and needs_full_rescan) else phase
                )

            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_watermarks (
                        id, domain, domain_title, sync_mode, cursor, last_synced_at,
                        status, record_count, last_error, created_at, updated_at,
                        sync_started_at, sync_phase, progress_pages, progress_total_pages,
                        progress_rows, eta_seconds
                    ) VALUES (
                        :id, :domain, :domain_title, :sync_mode, :cursor, :last_synced_at,
                        :status, :record_count, NULL, :created_at, :updated_at,
                        :sync_started_at, :sync_phase, :progress_pages, :progress_total_pages,
                        :progress_rows, :eta_seconds
                    )
                    ON CONFLICT (domain) DO UPDATE SET
                        sync_mode = EXCLUDED.sync_mode,
                        cursor = COALESCE(EXCLUDED.cursor, sync_ys_watermarks.cursor),
                        last_synced_at = EXCLUDED.last_synced_at,
                        status = EXCLUDED.status,
                        record_count = EXCLUDED.record_count,
                        last_error = NULL,
                        updated_at = EXCLUDED.updated_at,
                        sync_started_at = EXCLUDED.sync_started_at,
                        sync_phase = EXCLUDED.sync_phase,
                        progress_pages = EXCLUDED.progress_pages,
                        progress_total_pages = EXCLUDED.progress_total_pages,
                        progress_rows = EXCLUDED.progress_rows,
                        eta_seconds = EXCLUDED.eta_seconds
                    """
                ),
                {
                    "id": f"wm-{domain}"[:64],
                    "domain": domain,
                    "domain_title": domain_title,
                    "sync_mode": mode,
                    "cursor": latest_cursor,
                    "last_synced_at": finish_now,
                    "status": final_wm_status,
                    "record_count": total_unit_rows,
                    "created_at": now,
                    "updated_at": finish_now,
                    "sync_started_at": now if keep_progress else None,
                    "sync_phase": wm_phase,
                    "progress_pages": last_pp if keep_progress else None,
                    "progress_total_pages": last_ptp if keep_progress else None,
                    "progress_rows": last_pr if keep_progress else None,
                    "eta_seconds": last_eta if keep_progress else None,
                },
            )
            await db.commit()

            duration_ms = max(1, int((time.monotonic() - started) * 1000))
            elapsed_sec = duration_ms / 1000.0
            idem_key = f"{domain}:{sync_strategy}:{batch_no}"
            net_added = max(0, total_unit_rows - baseline_local_rows)
            soft_del_suffix = (
                f"，软删远端已删单/重复行 {soft_deleted_rows} 条" if soft_deleted_rows > 0 else ""
            )
            page_range_str = (
                f"第 {start_page}~{last_page_processed} 页（共 {synced_pages} 页）"
                if synced_pages > 0
                else "0 页"
            )
            rem_str = f" / 远端 {final_remote}" if final_remote is not None else ""
            if needs_full_rescan and final_remote is not None:
                more_str = (
                    f"（最近变更已追平，但仍缺 {final_remote - total_unit_rows} 行历史数据，"
                    "下一轮自动转断点回填）"
                )
            elif still_has_more:
                eta_str = f"，预计剩余 {last_eta} 秒" if last_eta is not None else ""
                more_str = f"（未完成，断点已保存{eta_str}，后台/下次自动续拉）"
            elif final_remote is not None and total_unit_rows < final_remote:
                more_str = f"（本轮已结束，仍差 {final_remote - total_unit_rows} 行）"
            else:
                more_str = "（已追平）"
            if phase == "slice_backfill" and slice_state_final is not None:
                month_label = slice_state_final["month"]
                range_label = (
                    f"{slice_state_final.get('range_start')}~{slice_state_final.get('range_end')}"
                    if slice_state_final.get("range_start")
                    else month_label
                )
                strategy_str = f"按月切片 {range_label}（当前 {month_label}）"
            elif fast_incremental:
                strategy_str = f"增量 pubts≥{incremental_cursor}"
            elif phase == "backfill":
                strategy_str = "全量回填断点续拉" if start_page > 1 else "全量回填"
            else:
                strategy_str = sync_strategy
            skip_suffix = ""
            if skipped_anchor_rows:
                skip_suffix += f"，跳过无有效锚点 {skipped_anchor_rows} 条"
            if skipped_frozen_rows:
                skip_suffix += f"，跳过已冻结 {skipped_frozen_rows} 条"
            msg = (
                f"{auto_confirm_note}[{mode}] {domain} ({strategy_str}) {page_range_str}："
                f"拉取 {fetched_rows} 条，净新增 {net_added} 条，"
                f"本地 {total_unit_rows}{rem_str} {more_str}{soft_del_suffix}{skip_suffix}，"
                f"耗时 {elapsed_sec:.1f}s"
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_logs (
                        id, batch_no, domain, mode, idempotency_key,
                        record_count, duration_ms, status, message, operator_id, created_at
                    ) VALUES (
                        :id, :batch_no, :domain, :mode, :idempotency_key,
                        :record_count, :duration_ms, :status, :message, :operator_id, :created_at
                    )
                    """
                ),
                {
                    "id": f"log-{uuid.uuid4().hex[:24]}",
                    "batch_no": batch_no,
                    "domain": domain,
                    "mode": mode,
                    "idempotency_key": idem_key,
                    "record_count": upserted_rows,
                    "duration_ms": duration_ms,
                    "status": "succeeded",
                    "message": msg,
                    "operator_id": operator_id,
                    "created_at": finish_now,
                },
            )
            await db.commit()

            if is_live and uc_exists:
                if record_meta.freeze_condition is not None:
                    try:
                        from app.services.reconcile_service import apply_freeze_rules

                        await apply_freeze_rules(db, domain)
                    except Exception:
                        logger.warning("刷新冻结规则失败: %s", domain, exc_info=True)
                next_run_dt = (
                    finish_now + timedelta(minutes=interval_minutes)
                    if auto_sync_enabled
                    else None
                )
                await db.execute(
                    text(
                        """
                        UPDATE sync_ys_unit_configs
                        SET last_run_at = :now,
                            next_run_at = :next_run,
                            updated_at = :now
                        WHERE id = :domain
                        """
                    ),
                    {"now": finish_now, "next_run": next_run_dt, "domain": domain},
                )
                await db.commit()

            return {
                "domain": domain,
                "mode": mode,
                "sync_strategy": sync_strategy,
                "synced_pages": synced_pages,
                "fetched_rows": fetched_rows,
                "upserted_rows": upserted_rows,
                "has_more": still_has_more,
                "local_total": total_unit_rows,
                "remote_total": final_remote,
                "batch_no": batch_no,
                "status": "succeeded",
                "message": msg,
            }
        except BaseException as exc:
            await db.rollback()
            is_cancel = isinstance(exc, asyncio.CancelledError)
            err_msg = (
                "同步任务被取消（已保留已落库页进度，可重新触发）"
                if is_cancel
                else redact_sensitive(str(exc))[:500]
            )
            duration_ms = max(1, int((time.monotonic() - started) * 1000))
            await db.execute(
                text(
                    """
                    UPDATE sync_ys_watermarks
                    SET sync_mode = :mode,
                        status = 'failed',
                        last_error = :err,
                        sync_started_at = NULL,
                        sync_phase = NULL,
                        progress_pages = NULL,
                        progress_total_pages = NULL,
                        progress_rows = NULL,
                        eta_seconds = NULL,
                        updated_at = :now
                    WHERE domain = :domain
                    """
                ),
                {"mode": mode, "err": err_msg, "now": utc_now_naive(), "domain": domain},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_logs (
                        id, batch_no, domain, mode, idempotency_key,
                        record_count, duration_ms, status, message, operator_id, created_at
                    ) VALUES (
                        :id, :batch_no, :domain, :mode, :idempotency_key,
                        :record_count, :duration_ms, 'failed', :message, :operator_id, :created_at
                    )
                    """
                ),
                {
                    "id": f"log-{uuid.uuid4().hex[:24]}",
                    "batch_no": batch_no,
                    "domain": domain,
                    "mode": mode,
                    "idempotency_key": f"{domain}:{sync_strategy}:{batch_no}",
                    "record_count": upserted_rows,
                    "duration_ms": duration_ms,
                    "message": f"[{mode}] {domain} 同步中断: {err_msg}",
                    "operator_id": operator_id,
                    "created_at": utc_now_naive(),
                },
            )
            await db.commit()
            if is_cancel:
                raise
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"{domain} 同步失败: {err_msg}",
            ) from exc
        finally:
            if client_cm is not None:
                await client_cm.__aexit__(None, None, None)

    async def start_and_run_backfill_job(
        self,
        db: AsyncSession,
        *,
        unit_key: str,
        start_time: str | None = None,
        end_time: str | None = None,
        pages_per_cycle: int = 5,
        mode: str = "single_pass",
        scope: str = "unit",
        operator_id: str | None = None,
    ) -> dict[str, Any]:
        """创建并执行历史区间回补任务（受 YS_SYNC_ENABLED 环境变量硬熔断保护）。"""
        assert_sync_enabled()

        now = utc_now_naive()
        _, unit_title = resolve_unit_meta(unit_key)
        job_id = f"bf-{uuid.uuid4().hex[:20]}"
        snapshot = {
            "unit_key": unit_key,
            "start_time": start_time,
            "end_time": end_time,
            "mode": self.mode,
        }

        await db.execute(
            text(
                """
                INSERT INTO sync_ys_backfill_jobs (
                    id, status, mode, scope, round, pages_per_cycle,
                    current_unit_key, current_unit_title,
                    total_fetched, total_inserted, total_updated, total_skipped_rows,
                    message, snapshot_json, heartbeat_at, started_at, finished_at, updated_at
                ) VALUES (
                    :id, 'running', :mode, :scope, 1, :pages_per_cycle,
                    :unit_key, :unit_title,
                    0, 0, 0, 0,
                    :message, :snapshot_json, :now, :now, NULL, :now
                )
                """
            ),
            {
                "id": job_id,
                "mode": mode,
                "scope": scope,
                "pages_per_cycle": pages_per_cycle,
                "unit_key": unit_key,
                "unit_title": unit_title,
                "message": f"正在回补 {unit_title} ({unit_key})...",
                "snapshot_json": json.dumps(snapshot, ensure_ascii=False),
                "now": now,
            },
        )
        await db.commit()

        result = await self.run_unit_sync(
            db,
            domain=unit_key,
            sync_strategy="range" if (start_time or end_time) else "full",
            start_time=start_time,
            end_time=end_time,
            max_pages=pages_per_cycle,
            operator_id=operator_id,
        )

        finished_at = utc_now_naive()
        done_msg = result["message"]
        snapshot["result"] = result
        await db.execute(
            text(
                """
                UPDATE sync_ys_backfill_jobs
                SET status = 'completed',
                    total_fetched = :fetched,
                    total_inserted = :upserted,
                    message = :message,
                    snapshot_json = :snapshot_json,
                    heartbeat_at = :finished_at,
                    finished_at = :finished_at,
                    updated_at = :finished_at
                WHERE id = :id
                """
            ),
            {
                "id": job_id,
                "fetched": result["fetched_rows"],
                "upserted": result["upserted_rows"],
                "message": done_msg,
                "snapshot_json": json.dumps(snapshot, ensure_ascii=False),
                "finished_at": finished_at,
            },
        )

        # 若存在对应 unit_config，同步刷新其最近运行信息
        await db.execute(
            text(
                """
                UPDATE sync_ys_unit_configs
                SET backfill_next_page = backfill_next_page + :pages,
                    last_run_message = :msg,
                    last_run_at = :finished_at,
                    next_run_at = :next_run_at,
                    updated_at = :finished_at
                WHERE id = :unit_key
                """
            ),
            {
                "pages": result["synced_pages"],
                "msg": done_msg,
                "finished_at": finished_at,
                "next_run_at": finished_at + timedelta(minutes=60),
                "unit_key": unit_key,
            },
        )
        await db.commit()

        job_row = (
            (
                await db.execute(
                    text("SELECT * FROM sync_ys_backfill_jobs WHERE id = :id"),
                    {"id": job_id},
                )
            )
            .mappings()
            .one()
        )
        return dict(job_row)


def request_stop_domain(domain: str) -> bool:
    """请求停止当前进程内的后台同步任务（在下一页前安全退出并保留断点）。"""
    event = _ACTIVE_CANCEL_EVENTS.get(domain)
    if event is None or event.is_set():
        return False
    event.set()
    return True


async def launch_background_unit_sync(
    db: AsyncSession,
    *,
    domain: str,
    sync_strategy: str = "incremental",
    start_time: str | None = None,
    end_time: str | None = None,
    max_pages: int | None = None,
    operator_id: str | None = None,
    slice_start_month: str | None = None,
    slice_end_month: str | None = None,
) -> dict[str, Any]:
    """立即返回并在独立后台任务中按周期连续执行同步直至追平/断点保存/停止。"""
    assert_sync_enabled()
    now = utc_now_naive()
    mode = (settings.YS_SYNC_MODE or "mock").lower()
    batch_no = f"YS-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    existing_task = _ACTIVE_SYNC_TASKS.get(domain)
    if existing_task is not None and not existing_task.done():
        return {
            "domain": domain,
            "mode": mode,
            "sync_strategy": sync_strategy,
            "synced_pages": 0,
            "fetched_rows": 0,
            "upserted_rows": 0,
            "batch_no": batch_no,
            "status": "running",
            "message": f"[{mode}] {domain} 已在后台同步中，请观察行数与进度实时更新",
        }

    # 立即置为 queued（排队等待），拿到并发信号量进入 run_unit_sync 后再置为 running
    await db.execute(
        text(
            """
            UPDATE sync_ys_watermarks
            SET sync_mode = :mode,
                status = 'queued',
                last_error = NULL,
                sync_started_at = NULL,
                sync_phase = NULL,
                progress_pages = NULL,
                progress_total_pages = NULL,
                progress_rows = NULL,
                eta_seconds = NULL,
                updated_at = :now
            WHERE domain = :domain
            """
        ),
        {"mode": mode, "now": now, "domain": domain},
    )
    await db.commit()

    cancel_event = asyncio.Event()
    _ACTIVE_CANCEL_EVENTS[domain] = cancel_event

    async def _worker() -> None:
        runner = YsMirrorSyncRunner()
        deadline = time.monotonic() + _BG_SYNC_MAX_RUNTIME_SECONDS
        try:
            async with _BG_SYNC_SEMAPHORE:
                while not cancel_event.is_set():
                    async with MainSessionLocal() as bg_db:
                        result = await runner.run_unit_sync(
                            bg_db,
                            domain=domain,
                            sync_strategy=sync_strategy,
                            start_time=start_time,
                            end_time=end_time,
                            max_pages=max_pages,
                            operator_id=operator_id,
                            should_stop=cancel_event.is_set,
                            slice_start_month=slice_start_month,
                            slice_end_month=slice_end_month,
                        )
                    if cancel_event.is_set():
                        break
                    if result.get("status") == "running":
                        # 另一进程/任务正持有域级锁：排队等待其结束，避免水位停留在 queued
                        if time.monotonic() >= deadline:
                            break
                        await asyncio.sleep(2.0)
                        continue
                    if not result.get("has_more"):
                        break
                    if time.monotonic() >= deadline:
                        logger.info(
                            "Background sync %s reached runtime budget, checkpoint kept for next run",
                            domain,
                        )
                        break
                    # 周期间隙保持 running 状态，避免前端轮询误判任务已结束
                    try:
                        async with MainSessionLocal() as gap_db:
                            await gap_db.execute(
                                text(
                                    "UPDATE sync_ys_watermarks "
                                    "SET status = 'running', updated_at = :now "
                                    "WHERE domain = :domain AND status = 'partial'"
                                ),
                                {"now": utc_now_naive(), "domain": domain},
                            )
                            await gap_db.commit()
                    except Exception:
                        logger.warning("保留后台同步 running 状态失败: %s", domain, exc_info=True)
                    await asyncio.sleep(1.0)
        except HTTPException as exc:
            logger.warning(
                "Background sync HTTP error for %s: %s", domain, redact_sensitive(exc.detail)
            )
        except Exception:
            logger.exception("Background sync unexpected error for %s", domain)
        finally:
            _ACTIVE_SYNC_TASKS.pop(domain, None)
            _ACTIVE_CANCEL_EVENTS.pop(domain, None)

    task = asyncio.create_task(_worker(), name=f"ys-sync-{domain}")
    _ACTIVE_SYNC_TASKS[domain] = task

    return {
        "domain": domain,
        "mode": mode,
        "sync_strategy": sync_strategy,
        "synced_pages": 0,
        "fetched_rows": 0,
        "upserted_rows": 0,
        "batch_no": batch_no,
        "status": "queued",
        "message": (
            f"[{mode}] {domain} 已加入后台同步队列，按差异/断点自动续拉，"
            "页面每 2.5 秒自动刷新进度与预计剩余时间"
        ),
    }


# [YS_SYNC_UPGRADE_V2] 僵尸任务与残留锁治理（适配非 24 小时开发环境及生产自愈）
async def cleanup_sync_zombies(
    db: AsyncSession,
    *,
    force_all: bool = False,
    stale_minutes: int = 3,
    reason: str = "检测到残留僵尸任务，已自动重置并保留断点",
) -> dict[str, Any]:
    """清理卡死的 running/queued 水位线、回补任务及过期全局限流冷却，并检测 PG advisory lock。"""
    now = utc_now_naive()
    cutoff = now - timedelta(minutes=max(1, int(stale_minutes)))

    wm_rows = (
        await db.execute(
            text(
                "SELECT domain, status, updated_at FROM sync_ys_watermarks "
                "WHERE status IN ('running', 'queued')"
            )
        )
    ).mappings().all()

    stale_domains: list[str] = []
    for r in wm_rows:
        dom = str(r["domain"])
        if not force_all and is_background_sync_active(dom):
            continue
        if force_all or r["updated_at"] is None or r["updated_at"] < cutoff:
            stale_domains.append(dom)

    if stale_domains:
        await db.execute(
            text(
                """
                UPDATE sync_ys_watermarks
                SET status = 'partial',
                    last_error = :reason,
                    sync_started_at = NULL,
                    sync_phase = NULL,
                    progress_pages = NULL,
                    progress_total_pages = NULL,
                    progress_rows = NULL,
                    eta_seconds = NULL,
                    updated_at = :now
                WHERE domain = ANY(:domains)
                """
            ),
            {"reason": reason, "now": now, "domains": stale_domains},
        )

    bf_res = await db.execute(
        text(
            """
            UPDATE sync_ys_backfill_jobs
            SET status = 'failed',
                message = :reason,
                finished_at = :now,
                updated_at = :now
            WHERE status IN ('running', 'queued')
              AND (:force_all OR heartbeat_at IS NULL OR heartbeat_at < :cutoff)
            """
        ),
        {"reason": reason, "now": now, "force_all": force_all, "cutoff": cutoff},
    )
    cleaned_backfill_jobs = int(bf_res.rowcount or 0)

    # 重置异常偏远的全局限流冷却（例如关机/休眠或长惩罚遗留），避免重启后长时间空等
    rate_reset = False
    try:
        rl_res = await db.execute(
            text(
                """
                UPDATE sync_ys_rate_limit
                SET next_allowed_at = (clock_timestamp() AT TIME ZONE 'UTC'),
                    updated_at = (clock_timestamp() AT TIME ZONE 'UTC')
                WHERE id = 'global'
                  AND next_allowed_at > (clock_timestamp() AT TIME ZONE 'UTC') + interval '5 seconds'
                """
            )
        )
        rate_reset = bool((rl_res.rowcount or 0) > 0)
    except Exception:  # noqa: BLE001
        logger.debug("跳过 sync_ys_rate_limit 重置（表可能尚未初始化）")

    advisory_locks_count = 0
    try:
        advisory_locks_count = int(
            (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM pg_locks "
                        "WHERE locktype = 'advisory' AND granted = true"
                    )
                )
            ).scalar()
            or 0
        )
    except Exception:  # noqa: BLE001
        advisory_locks_count = 0

    await db.commit()
    return {
        "cleaned_watermarks": stale_domains,
        "cleaned_watermarks_count": len(stale_domains),
        "cleaned_backfill_jobs_count": cleaned_backfill_jobs,
        "rate_limit_reset": rate_reset,
        "active_advisory_locks": advisory_locks_count,
        "checked_at": now.isoformat() + "Z",
        "message": (
            f"已清理 {len(stale_domains)} 个僵尸水位线、{cleaned_backfill_jobs} 个卡死回补任务"
            + ("，并重置限流冷却" if rate_reset else "")
            + (f"；当前 PG 残留 advisory lock={advisory_locks_count}" if advisory_locks_count else "")
        ),
    }


async def graceful_shutdown_sync_tasks(wait_seconds: float = 8.0) -> None:
    """服务关闭前向所有本进程同步任务发停止信号，等待安全退出并清理残留状态。"""
    active_domains = list(_ACTIVE_CANCEL_EVENTS.keys())
    for dom in active_domains:
        request_stop_domain(dom)
    tasks = [t for t in _ACTIVE_SYNC_TASKS.values() if not t.done()]
    if tasks:
        try:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=wait_seconds)
        except TimeoutError:
            for t in tasks:
                t.cancel()
    try:
        async with MainSessionLocal() as db:
            await cleanup_sync_zombies(
                db,
                force_all=True,
                stale_minutes=0,
                reason="服务正常停止，已保存断点并清理运行态",
            )
    except Exception:
        logger.warning("关闭前清理同步状态失败", exc_info=True)

