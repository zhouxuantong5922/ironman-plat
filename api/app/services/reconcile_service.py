"""按 Table Sync Registry 配置执行同步治理：锚点对账、冻结、软删隔离与物理清理。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from collections import defaultdict
from datetime import timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.sync.table_registry import (
    KeyExtractRule,
    TableSyncMeta,
    compute_record_keys,
    ensure_keys_backfilled,
    extract_key_from_payload,
    get_table_meta,
    parse_json_payload,
)
from app.sync.ys_sync import (
    UNIT_API_CONFIG_MAP,
    AsyncQpsLimiter,
    YonSuiteTokenManager,
    YsMirrorSyncRunner,
    get_unit_inc_contract,
    is_slice_capable_domain,
    redact_sensitive,
    request_with_retry,
    utc_now_naive,
)

logger = logging.getLogger(__name__)

_SAMPLE_LIMIT = 20
_ACTIVE_RECONCILE_TASKS: set[asyncio.Task[Any]] = set()
_REMOTE_KEY_CACHE: dict[str, tuple[float, set[str]]] = {}
_UNIVERSAL_REMOTE_CACHE: dict[str, tuple[float, set[str], set[str]]] = {}
_REMOTE_KEY_CACHE_TTL_SECONDS = 1800.0
# 三层分级对账阈值：平日夜间单表活跃行数超过该阈值时，对支持 pubts 的大表启用滑动时间窗对称差集核对（默认 180 天），周六晚执行全历史深扫
_WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD = 30000
# 易失性全量快照表（用友侧频繁整体重算/清零，允许平日全量远端差集收口且不受 >50% 切片保护误拦）
_VOLATILE_SNAPSHOT_UNITS = frozenset({"scm_current_stock", "mfg_plan_order"})
_WEEKDAY_WINDOW_BUFFER_DAYS = 2
# 夜间对账单表失败后最大自动重试次数与冷却分钟数
_NIGHTLY_RETRY_MAX_ATTEMPTS = 3
_NIGHTLY_RETRY_COOLDOWN_MINUTES = 15
_ACCESS_TOKEN_RE = re.compile(r"(access_token=)[^&\s'\"]+", re.IGNORECASE)
_RECONCILE_LOG_CONSTRAINT_READY = False


async def ensure_reconcile_log_action_constraint(db: AsyncSession) -> None:
    """幂等扩展 sync_ys_reconcile_logs.action 检查约束，兼容 v1.7.0 自动重试与部分失败动作（免新增迁移）。"""
    global _RECONCILE_LOG_CONSTRAINT_READY
    if _RECONCILE_LOG_CONSTRAINT_READY:
        return
    try:
        cdef = (
            await db.execute(
                text(
                    """
                    SELECT pg_get_constraintdef(oid)
                    FROM pg_constraint
                    WHERE conrelid = 'sync_ys_reconcile_logs'::regclass
                      AND conname = 'ck_sync_ys_reconcile_logs_action'
                    """
                )
            )
        ).scalar()
        if cdef and "auto_retry_pending" in str(cdef) and "auto_partial_failed" in str(cdef):
            _RECONCILE_LOG_CONSTRAINT_READY = True
            return
        await db.execute(
            text(
                "ALTER TABLE sync_ys_reconcile_logs "
                "DROP CONSTRAINT IF EXISTS ck_sync_ys_reconcile_logs_action"
            )
        )
        await db.execute(
            text(
                "ALTER TABLE sync_ys_reconcile_logs "
                "ADD CONSTRAINT ck_sync_ys_reconcile_logs_action "
                "CHECK (action IN ("
                "'preview', 'soft_delete', 'purge', "
                "'auto_clean_ok', 'auto_purge', 'manual_review_required', 'restore', "
                "'auto_retry_pending', 'auto_partial_failed'))"
            )
        )
        await db.commit()
        _RECONCILE_LOG_CONSTRAINT_READY = True
    except Exception:
        await db.rollback()
        logger.debug("跳过 sync_ys_reconcile_logs 约束自动扩展", exc_info=True)


async def _resolve_weekday_window_days(
    db: AsyncSession, override: int | None = None
) -> int:
    """解析平日夜间大表滑动对账窗口天数（优先级：调用显式参数 > sync_ys_settings > .env YS_WEEKDAY_RECONCILE_WINDOW_DAYS）。"""
    if override is not None:
        return max(15, min(730, int(override)))
    default_days = max(
        15,
        min(730, int(getattr(settings, "YS_WEEKDAY_RECONCILE_WINDOW_DAYS", 180) or 180)),
    )
    try:
        val = (
            await db.execute(
                text(
                    "SELECT weekday_reconcile_window_days FROM sync_ys_settings WHERE id = 'default' LIMIT 1"
                )
            )
        ).scalar()
        if val is not None:
            return max(15, min(730, int(val)))
    except Exception:  # noqa: BLE001
        return default_days
    return default_days


def _sanitize_error_text(raw: Any, max_len: int = 300) -> str:
    """脱敏错误文本中的 access_token，防止用友临时凭证泄露至日志或前端弹窗。"""
    cleaned = _ACCESS_TOKEN_RE.sub(r"\1***", str(raw or ""))
    return cleaned[:max_len]


def _is_weekly_global_reconcile_night(now_utc: Any) -> bool:
    """判断当前夜间周期（CST 18:00 - 次日 08:00）是否属于周六夜间全局深扫窗口（周六 18:00 ~ 周日 08:00）。"""
    now_cst = now_utc + timedelta(hours=8)
    if now_cst.hour >= 18:
        return now_cst.weekday() == 5  # Saturday 18:00-23:59
    if now_cst.hour < 8:
        return now_cst.weekday() == 6  # Sunday 00:00-07:59
    return False
_MAX_UNIVERSAL_REMOTE_PAGES = 2000
_WIDE_TABLE_UPSTREAM_UNITS = frozenset(
    {
        "sales_order",
        "sales_delivery",
        "sales_out",
        "sales_invoice",
        "scm_purchase_order",
        "scm_pur_in",
        "scm_material_out",
        "scm_product_in",
        "scm_pur_invoice",
        "mfg_bom",
        "mfg_production_order",
        "mfg_subcontract_order",
        "fin_ar_event",
        "fin_collection",
        "fin_gl_voucher",
        "master_project",
        "master_customer",
        "master_material",
        "scm_current_stock",
    }
)
_CATEGORY_RECONCILE_ORDER: dict[str, int] = {
    "master_data": 0,
    "anchor": 1,
    "anchor_driven": 2,
    "ledger": 3,
    "legacy": 9,
}


def _terminal_matcher(meta: TableSyncMeta):
    fc = meta.freeze_condition
    if fc is None:
        return None
    conditions = [
        (cond.field, {str(v).upper() for v in cond.values}) for cond in fc.terminal_when
    ]
    if not conditions:
        return None

    def is_terminal(payload: dict[str, Any] | None) -> bool:
        if not isinstance(payload, dict):
            return False
        for field, values in conditions:
            raw = payload.get(field)
            if raw is not None and str(raw).strip().upper() in values:
                return True
        return False

    return is_terminal


async def _load_anchor_context(
    db: AsyncSession, meta: TableSyncMeta
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "all_keys": set(),
        "terminal_keys": set(),
        "upstream_product_ids": set(),
        "upstream_rows": 0,
    }
    upstream = meta.upstream_anchor_table
    if not upstream:
        return result
    await ensure_keys_backfilled(db, upstream)
    rows = (
        await db.execute(
            text(
                """
                SELECT anchor_key, raw_payload
                FROM sync_ys_records
                WHERE unit_key = :upstream
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND anchor_key IS NOT NULL
                """
            ),
            {"upstream": upstream},
        )
    ).mappings().all()
    is_terminal = _terminal_matcher(meta)
    per_anchor: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        key = str(row["anchor_key"] or "")
        if not key:
            continue
        result["all_keys"].add(key)
        payload = parse_json_payload(row["raw_payload"])
        if payload is not None:
            pid = payload.get("productId")
            if pid is not None and not isinstance(pid, (dict, list)) and str(pid).strip():
                result["upstream_product_ids"].add(str(pid).strip())
        if is_terminal is not None:
            per_anchor[key].append(is_terminal(payload))
        result["upstream_rows"] += 1
    if is_terminal is not None:
        for key, flags in per_anchor.items():
            if flags and all(flags):
                result["terminal_keys"].add(key)
    return result


def _row_sample(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "row_uid": str(row["row_uid"]),
        "doc_id": row["doc_id"],
        "line_id": row["line_id"],
        "doc_code": row["doc_code"],
        "material_code": row["material_code"],
        "material_name": row["material_name"],
        "project_code": row["project_code"],
        "pubts": row["pubts"],
        "synced_at": str(row["synced_at"]) if row["synced_at"] is not None else None,
        "biz_key": row["biz_key"],
        "anchor_key": row["anchor_key"],
        "sync_status": row["sync_status"],
        "is_frozen": bool(row["is_frozen"]),
    }


async def _classify_unit_rows(
    db: AsyncSession,
    unit_key: str,
    *,
    remote_keys: set[str] | None,
    remote_row_uids: set[str] | None = None,
    checked_product_ids: set[str] | None = None,
    remote_min_pubts: str | None = None,
) -> dict[str, Any]:
    meta = get_table_meta(unit_key)
    if not meta.reconcile.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 未启用对账清理规则",
        )
    await ensure_keys_backfilled(db, unit_key)
    await db.commit()
    anchor_ctx = await _load_anchor_context(db, meta)
    anchor_keys: set[str] = anchor_ctx["all_keys"]
    terminal_keys: set[str] = anchor_ctx["terminal_keys"]
    has_freeze = meta.freeze_condition is not None

    # [YS_MIRROR_RECONCILE_V1_5_1] 包含已冻结活跃行进行孤单与历史重复去重（清理 mfg_bom 等存量冻结重复行）
    rows = (
        await db.execute(
            text(
                """
                SELECT id, row_uid, doc_id, line_id, doc_code, material_code, material_name,
                       project_code, qty, amount, pubts, synced_at, biz_key, anchor_key,
                       sync_status, is_frozen
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            ),
            {"unit_key": unit_key},
        )
    ).mappings().all()

    categories: dict[str, list[dict[str, Any]]] = {
        "orphan": [],
        "deleted_remote": [],
        "duplicate": [],
    }
    category_ids: dict[str, list[str]] = {
        "orphan": [],
        "deleted_remote": [],
        "duplicate": [],
    }
    would_freeze_ids: list[str] = []
    remaining: list[Any] = []

    check_orphan = (
        "orphan" in (meta.reconcile.categories or [])
        and meta.anchor_key_extract is not None
        and bool(meta.upstream_anchor_table)
        and len(anchor_keys) > 0
    )
    has_remote_check = (
        remote_keys is not None or remote_row_uids is not None
    ) and "deleted_remote" in (meta.reconcile.categories or [])

    require_cost_posted = unit_key in {"scm_material_out", "scm_pur_in", "sales_out"}
    remote_scope_candidates = 0
    for row in rows:
        anchor_key = str(row["anchor_key"] or "")
        if check_orphan and (not anchor_key or anchor_key not in anchor_keys):
            categories["orphan"].append(_row_sample(row))
            category_ids["orphan"].append(str(row["id"]))
            continue
        if has_remote_check:
            in_remote_scope = True
            if checked_product_ids is not None:
                pid = anchor_key.split("|", 1)[0].strip() if anchor_key else ""
                in_remote_scope = bool(pid and pid in checked_product_ids) and not bool(
                    row["is_frozen"]
                )
            elif remote_min_pubts is not None:
                norm_pubts = str(row["pubts"] or "").strip().replace("T", " ")[:19]
                in_remote_scope = (
                    not bool(row["is_frozen"])
                    and len(norm_pubts) >= 10
                    and norm_pubts >= remote_min_pubts
                )
            if in_remote_scope:
                remote_scope_candidates += 1
                row_uid_val = str(row["row_uid"] or "").strip()
                biz_key_val = str(row["biz_key"] or "").strip()
                matched_uid = bool(
                    remote_row_uids is not None and row_uid_val and row_uid_val in remote_row_uids
                )
                matched_biz = bool(
                    remote_keys is not None and biz_key_val and biz_key_val in remote_keys
                )
                if not (matched_uid or matched_biz):
                    categories["deleted_remote"].append(_row_sample(row))
                    category_ids["deleted_remote"].append(str(row["id"]))
                    continue
        remaining.append(row)

    # 历史重复：按业务唯一键（未配置提取规则时回退 row_uid）分组，严格保留最新 pubts/synced_at/id 的 1 行
    grouped: dict[str, list[Any]] = defaultdict(list)
    for row in remaining:
        biz_key = str(row["biz_key"] or "").strip()
        if not biz_key:
            row_uid = str(row["row_uid"] or "").strip()
            doc_id = str(row["doc_id"] or "").strip()
            line_id = str(row["line_id"] or "").strip()
            biz_key = row_uid or (f"{doc_id}:{line_id}" if doc_id else "")
        if not biz_key:
            continue
        grouped[biz_key].append(row)
    for group_rows in grouped.values():
        ordered = sorted(
            group_rows,
            key=lambda r: (
                str(r["pubts"] or ""),
                str(r["synced_at"] or ""),
                str(r["id"] or ""),
            ),
            reverse=True,
        )
        keeper = ordered[0]
        keeper_anchor = str(keeper["anchor_key"] or "")
        unposted_zero_cost = (
            require_cost_posted
            and float(keeper["qty"] or 0.0) > 0.0
            and abs(float(keeper["amount"] or 0.0)) < 1e-6
        )
        if (
            not bool(keeper["is_frozen"])
            and has_freeze
            and keeper_anchor
            and keeper_anchor in terminal_keys
            and not unposted_zero_cost
        ):
            would_freeze_ids.append(str(keeper["id"]))
        for dup in ordered[1:]:
            categories["duplicate"].append(_row_sample(dup))
            category_ids["duplicate"].append(str(dup["id"]))

    would_freeze_id_set = set(would_freeze_ids)
    return {
        "meta": meta,
        "total_candidates": len(rows),
        "remote_scope_candidates": (
            remote_scope_candidates
            if (checked_product_ids is not None or remote_min_pubts is not None)
            else len(rows)
        ),
        "would_freeze_ids": would_freeze_ids,
        "would_freeze_samples": [
            _row_sample(r) for r in rows if str(r["id"]) in would_freeze_id_set
        ][: _SAMPLE_LIMIT],
        "categories": categories,
        "category_ids": category_ids,
        "upstream_anchor_keys": len(anchor_keys),
        "terminal_anchor_keys": len(terminal_keys),
    }


async def _fetch_remote_keys_for_anchors(
    unit_key: str,
    meta: TableSyncMeta,
    product_ids: list[str],
) -> set[str]:
    api_cfg = UNIT_API_CONFIG_MAP.get(unit_key)
    if not api_cfg:
        return set()
    if (settings.YS_SYNC_MODE or "mock").lower() != "live":
        return set()
    cache_key = hashlib.sha256(
        (unit_key + ":" + ",".join(sorted(product_ids))).encode()
    ).hexdigest()
    now_mono = time.monotonic()
    cached = _REMOTE_KEY_CACHE.get(cache_key)
    if cached is not None and now_mono - cached[0] < _REMOTE_KEY_CACHE_TTL_SECONDS:
        return cached[1]
    if not product_ids:
        return set()

    rule_fields = meta.reconcile.remote_key_fields or (
        meta.business_key_extract.fields if meta.business_key_extract else []
    )
    rule = KeyExtractRule(
        fields=rule_fields,
        separator=meta.business_key_extract.separator if meta.business_key_extract else "|",
        normalize=meta.business_key_extract.normalize if meta.business_key_extract else "trim_upper",
    )
    # 固定 1 req/s（1.1s 间隔 ≈ 54 次/分），严格低于用友单接口 60 次/分免费上限，消除夜间 429 限流
    qps = 1
    limiter = AsyncQpsLimiter(qps, db_global=True)
    token_manager = YonSuiteTokenManager()
    url = f"{settings.YS_BASE_URL.rstrip('/')}{api_cfg['path']}"
    batch_size = max(1, meta.reconcile.remote_check_batch_size)
    page_size = max(1, min(500, meta.reconcile.remote_check_page_size))
    remote_keys: set[str] = set()
    async with httpx.AsyncClient(timeout=settings.YS_TIMEOUT_SECONDS, trust_env=False) as client:
        token = await token_manager.get_token(client, mode="live")
        for i in range(0, len(product_ids), batch_size):
            batch = product_ids[i : i + batch_size]
            page = 1
            while True:
                payload = {
                    "pageIndex": page,
                    "pageSize": page_size,
                    "simpleVOs": [
                        {"field": "productId", "op": "in", "value1": batch},
                    ],
                }
                resp = await request_with_retry(
                    client,
                    "POST",
                    url,
                    limiter=limiter,
                    max_retries=3,
                    base_backoff=1.0,
                    retry_codes={"310504"},
                    params={"access_token": token},
                    json=payload,
                )
                body = resp.json()
                resp_code = str(body.get("code") or "")
                if resp_code and resp_code not in ("200", "00000"):
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=(
                            "远端 BOM 对账扫描失败: "
                            f"[{resp_code}] {redact_sensitive(str(body.get('message') or ''))[:200]}"
                        ),
                    )
                data_obj = body.get("data")
                raw_list: list[Any] = []
                page_count = 1
                if isinstance(data_obj, dict):
                    for key in ("recordList", "list", "rows", "content", "records"):
                        candidate = data_obj.get(key)
                        if isinstance(candidate, list):
                            raw_list = candidate
                            break
                    raw_count = data_obj.get("pageCount")
                    if raw_count is not None:
                        try:
                            page_count = max(1, int(raw_count))
                        except (TypeError, ValueError):
                            page_count = 1
                    elif data_obj.get("recordCount") is not None:
                        try:
                            page_count = max(
                                1,
                                (int(data_obj["recordCount"]) + page_size - 1) // page_size,
                            )
                        except (TypeError, ValueError):
                            page_count = 1
                elif isinstance(data_obj, list):
                    raw_list = data_obj
                for item in raw_list:
                    if isinstance(item, dict):
                        key = extract_key_from_payload(rule, item)
                        if key:
                            remote_keys.add(key)
                if not raw_list or page >= page_count or len(raw_list) < min(page_size, 500):
                    break
                page += 1
    _REMOTE_KEY_CACHE[cache_key] = (time.monotonic(), remote_keys)
    return remote_keys


async def _remote_check_product_ids(
    db: AsyncSession, unit_key: str, meta: TableSyncMeta, anchor_ctx: dict[str, Any]
) -> list[str]:
    """仅需要复核「活跃、未冻结、锚点有效」记录对应的产品，避免扫描全部历史 BOM。"""
    anchor_keys = list(anchor_ctx["all_keys"])
    if not anchor_keys:
        return []
    terminal_keys = list(anchor_ctx["terminal_keys"])
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT anchor_key
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND is_frozen = false
                  AND anchor_key = ANY(:anchor_keys)
                  AND NOT (anchor_key = ANY(:terminal_keys))
                """
            ),
            {
                "unit_key": unit_key,
                "anchor_keys": anchor_keys,
                "terminal_keys": terminal_keys,
            },
        )
    ).scalars().all()
    product_ids: set[str] = set()
    for key in rows:
        if not key:
            continue
        pid = str(key).split("|", 1)[0].strip()
        if pid:
            product_ids.add(pid)
    return sorted(product_ids)


async def _fetch_remote_keys_universal(
    db: AsyncSession,
    unit_key: str,
    meta: TableSyncMeta,
    *,
    progress_cb: Any = None,
    pubts_fetch_start: str | None = None,
    pubts_fetch_end_lt: str | None = None,
) -> tuple[str, set[str] | None, set[str] | None]:
    """[YS_MIRROR_RECONCILE_V1_5_1] 通用远端全量或滑动窗口主键差集扫描（含完整性闸门，防半截数据误删底账）。"""
    api_cfg = UNIT_API_CONFIG_MAP.get(unit_key)
    if not api_cfg:
        return "skipped_unsupported", None, None
    if (settings.YS_SYNC_MODE or "mock").lower() != "live":
        return "skipped_non_live", None, None
    api_style = str(api_cfg.get("style") or "")
    # 按期间查询或依赖上游推导的表禁止全表差集判删，保护 >24h 历史切片不丢失
    if (
        api_style in ("voucher_pager", "inventory_cost_upstream", "dedicated_audit_ods")
        or is_slice_capable_domain(unit_key)
    ):
        return "skipped_period_scoped", None, None

    cache_key = (
        f"{unit_key}::pubts>={pubts_fetch_start[:10]}" if pubts_fetch_start else unit_key
    )
    done_status = "completed_windowed" if pubts_fetch_start else "completed"
    now_mono = time.monotonic()
    cached = _UNIVERSAL_REMOTE_CACHE.get(cache_key)
    if cached is not None and (now_mono - cached[0]) < _REMOTE_KEY_CACHE_TTL_SECONDS:
        return done_status, cached[1], cached[2]

    # 固定 1 req/s（≈54 次/分 < 用友 60 次/分上限）+ page_size=200（请求量减半），彻底根治 429
    qps = 1
    runner = YsMirrorSyncRunner(qps_limit=qps)
    remote_uids: set[str] = set()
    remote_biz_keys: set[str] = set()
    page = 1
    page_size = 200
    completed_cleanly = False
    reported_total: int | None = None

    async with httpx.AsyncClient(timeout=settings.YS_TIMEOUT_SECONDS, trust_env=False) as client:
        while page <= _MAX_UNIVERSAL_REMOTE_PAGES:
            page_data = await runner.fetch_page(
                client,
                unit_key,
                page,
                page_size=page_size,
                pubts_start=pubts_fetch_start,
                pubts_end_lt=pubts_fetch_end_lt,
                db=db,
            )
            records = page_data.get("records") or []
            if reported_total is None and page_data.get("remote_total") is not None:
                reported_total = int(page_data["remote_total"])
            total_pages_est = page_data.get("page_count")
            for rec in records:
                uid = str(rec.get("row_uid") or "").strip()
                if uid:
                    remote_uids.add(uid)
                bk = rec.get("biz_key")
                if not bk and meta.business_key_extract is not None:
                    parsed = parse_json_payload(rec.get("raw_payload"))
                    bk, _ = compute_record_keys(unit_key, parsed)
                if bk:
                    remote_biz_keys.add(str(bk).strip())

            if progress_cb is not None and (page == 1 or page % 3 == 0):
                if total_pages_est and int(total_pages_est) > 0:
                    pct = min(85, 25 + int((page / max(1, int(total_pages_est))) * 60))
                    stage = f"远端主键扫描第 {page}/{total_pages_est} 页（已核对 {len(remote_uids)} 条）..."
                else:
                    pct = min(85, 25 + min(60, page))
                    stage = f"远端主键扫描第 {page} 页（已核对 {len(remote_uids)} 条）..."
                await progress_cb(pct, stage)

            if not bool(page_data.get("has_more")) or not records:
                completed_cleanly = True
                break
            page += 1

    # 完整性闸门：未翻完所有页、或远端标称有数据但本轮返回 0 条时，拒绝启用判删保护全量底账
    if not completed_cleanly:
        return "skipped_incomplete_scan", None, None
    if reported_total is not None and reported_total > 0 and len(remote_uids) == 0:
        return "skipped_empty_guard", None, None

    _UNIVERSAL_REMOTE_CACHE[cache_key] = (time.monotonic(), remote_biz_keys, remote_uids)
    return done_status, remote_biz_keys, remote_uids


async def _resolve_remote_verification(
    db: AsyncSession,
    unit_key: str,
    meta: TableSyncMeta,
    anchor_ctx: dict[str, Any],
    *,
    progress_cb: Any = None,
    pubts_fetch_start: str | None = None,
    pubts_fetch_end_lt: str | None = None,
) -> tuple[str, set[str] | None, set[str] | None, list[str]]:
    """统一路由远端已删单复核：BOM 走锚点产品批次查询，其余非按期表走通用全量或滑动时间窗主键差集扫描。"""
    if meta.anchor_key_extract is not None and meta.upstream_anchor_table:
        remote_product_ids = await _remote_check_product_ids(db, unit_key, meta, anchor_ctx)
        if (settings.YS_SYNC_MODE or "mock").lower() != "live":
            return "skipped_non_live", None, None, remote_product_ids
        if not remote_product_ids:
            return "skipped_no_anchor", None, None, remote_product_ids
        r_keys = await _fetch_remote_keys_for_anchors(unit_key, meta, remote_product_ids)
        return "completed", r_keys, None, remote_product_ids

    extra_kw: dict[str, Any] = {"progress_cb": progress_cb}
    if pubts_fetch_start is not None:
        extra_kw["pubts_fetch_start"] = pubts_fetch_start
        extra_kw["pubts_fetch_end_lt"] = pubts_fetch_end_lt
    status_code, r_biz, r_uids = await _fetch_remote_keys_universal(
        db, unit_key, meta, **extra_kw
    )
    return status_code, r_biz, r_uids, []


async def preview_reconcile(
    db: AsyncSession,
    unit_key: str,
    *,
    remote_verify: bool = True,
    progress_cb: Any = None,
) -> dict[str, Any]:
    meta = get_table_meta(unit_key)
    if not meta.reconcile.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 未启用对账清理规则",
        )
    await ensure_keys_backfilled(db, unit_key)
    await ensure_keys_backfilled(db, meta.upstream_anchor_table or "")
    await db.commit()
    anchor_ctx = await _load_anchor_context(db, meta)
    remote_status = "skipped"
    remote_keys: set[str] | None = None
    remote_row_uids: set[str] | None = None
    remote_product_ids: list[str] = []
    checked_pids: set[str] | None = None
    if remote_verify and meta.reconcile.enabled:
        (
            remote_status,
            remote_keys,
            remote_row_uids,
            remote_product_ids,
        ) = await _resolve_remote_verification(
            db, unit_key, meta, anchor_ctx, progress_cb=progress_cb
        )
        if (
            meta.anchor_key_extract is not None
            and meta.upstream_anchor_table
            and remote_status == "completed"
        ):
            checked_pids = set(remote_product_ids)

    classified = await _classify_unit_rows(
        db,
        unit_key,
        remote_keys=remote_keys,
        remote_row_uids=remote_row_uids,
        checked_product_ids=checked_pids,
    )
    categories_payload: dict[str, Any] = {}
    for cat in ("orphan", "deleted_remote", "duplicate"):
        samples = classified["categories"][cat]
        categories_payload[cat] = {
            "count": len(classified["category_ids"][cat]),
            "samples": samples[:_SAMPLE_LIMIT],
        }
    purge_days_default = max(0, int(meta.reconcile.purge_days_default or 7))
    purge_cutoff = utc_now_naive() - timedelta(days=purge_days_default)
    soft_pool = (
        (
            await db.execute(
                text(
                    """
                    SELECT
                        COUNT(*) AS soft_deleted_total,
                        COUNT(*) FILTER (
                            WHERE COALESCE(last_reconciled_at, synced_at) <= :cutoff
                        ) AS purgeable_now
                    FROM sync_ys_records
                    WHERE unit_key = :unit_key
                      AND is_mock = false
                      AND (
                        status = 'DELETED'
                        OR sync_status IN ('orphan', 'deleted_remote', 'duplicate')
                      )
                    """
                ),
                {"unit_key": unit_key, "cutoff": purge_cutoff},
            )
        )
        .mappings()
        .one()
    )
    soft_deleted_total = int(soft_pool["soft_deleted_total"] or 0)
    purgeable_now = int(soft_pool["purgeable_now"] or 0)
    eff_remote_cnt = (
        len(remote_row_uids)
        if remote_row_uids is not None
        else (len(remote_keys) if remote_keys is not None else None)
    )

    return {
        "unit_key": unit_key,
        "dry_run": True,
        "generated_at": utc_now_naive().isoformat(),
        "total_active_rows": classified["total_candidates"],
        "would_freeze_count": len(classified["would_freeze_ids"]),
        "would_freeze_samples": classified["would_freeze_samples"],
        "categories": categories_payload,
        "upstream_anchor_keys": classified["upstream_anchor_keys"],
        "terminal_anchor_keys": classified["terminal_anchor_keys"],
        "soft_deleted_total": soft_deleted_total,
        "purgeable_now": purgeable_now,
        "remote_check": {
            "status": remote_status,
            "remote_key_count": eff_remote_cnt,
            "anchor_product_count": len(remote_product_ids),
        },
        "message": (
            f"预演完成（未修改数据）：无锚点孤单 {categories_payload['orphan']['count']} 条，"
            f"远端已删单 {categories_payload['deleted_remote']['count']} 条，"
            f"历史重复 {categories_payload['duplicate']['count']} 条，"
            f"可冻结 {len(classified['would_freeze_ids'])} 条；"
            f"已软删隔离池 {soft_deleted_total} 条（满 {purge_days_default} 天可物理清理 {purgeable_now} 条）"
        ),
    }


async def _resolve_freeze_grace_days(
    db: AsyncSession, meta: TableSyncMeta, override: int | None
) -> int:
    if override is not None:
        return max(0, int(override))
    if meta.freeze_condition and meta.freeze_condition.grace_days is not None:
        return max(0, int(meta.freeze_condition.grace_days))
    try:
        val = (
            await db.execute(
                text("SELECT freeze_grace_days FROM sync_ys_settings WHERE id = 'default' LIMIT 1")
            )
        ).scalar()
        if val is not None:
            return max(0, int(val))
    except Exception:  # noqa: BLE001
        return 7
    return 7


async def apply_freeze_rules(
    db: AsyncSession,
    unit_key: str,
    *,
    commit: bool = True,
    grace_days: int | None = None,
) -> int:
    # [YS_SYNC_V4_FREEZE] 支持单据自终态冻结 (self_terminal) 与上游级联冻结，带可配置缓冲观察期
    meta = get_table_meta(unit_key)
    fc = meta.freeze_condition
    if fc is None:
        return 0
    eff_grace = await _resolve_freeze_grace_days(db, meta, grace_days)
    now = utc_now_naive()
    cutoff = now - timedelta(days=eff_grace)

    require_cost_posted = unit_key in {"scm_material_out", "scm_pur_in", "sales_out"}

    if fc.type == "self_terminal":
        is_terminal = _terminal_matcher(meta)
        if is_terminal is None:
            return 0
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, raw_payload, qty, amount, pubts, synced_at
                    FROM sync_ys_records
                    WHERE unit_key = :unit_key
                      AND is_mock = false
                      AND is_frozen = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND COALESCE(synced_at, :now) <= :cutoff
                    """
                ),
                {"unit_key": unit_key, "now": now, "cutoff": cutoff},
            )
        ).mappings().all()
        freeze_ids: list[str] = []
        for row in rows:
            if (
                require_cost_posted
                and float(row["qty"] or 0.0) > 0.0
                and abs(float(row["amount"] or 0.0)) < 1e-6
            ):
                continue
            payload = parse_json_payload(row["raw_payload"])
            if is_terminal(payload):
                freeze_ids.append(str(row["id"]))
        if not freeze_ids:
            if commit:
                await db.commit()
            return 0
        res = await db.execute(
            text(
                """
                UPDATE sync_ys_records
                SET is_frozen = true,
                    frozen_at = COALESCE(frozen_at, :now),
                    last_reconciled_at = :now
                WHERE unit_key = :unit_key
                  AND id = ANY(:ids)
                  AND is_frozen = false
                """
            ),
            {"now": now, "unit_key": unit_key, "ids": freeze_ids},
        )
        if commit:
            await db.commit()
        return int(res.rowcount or 0)

    await ensure_keys_backfilled(db, unit_key)
    await ensure_keys_backfilled(db, meta.upstream_anchor_table or "")
    anchor_ctx = await _load_anchor_context(db, meta)
    terminal_keys = list(anchor_ctx["terminal_keys"])
    if not terminal_keys:
        if commit:
            await db.commit()
        return 0
    cost_guard_sql = (
        "AND NOT (COALESCE(qty, 0) > 0 AND ABS(COALESCE(amount, 0)) < 0.000001)"
        if require_cost_posted
        else ""
    )
    res = await db.execute(
        text(
            f"""
            UPDATE sync_ys_records
            SET is_frozen = true,
                frozen_at = COALESCE(frozen_at, :now),
                last_reconciled_at = :now
            WHERE unit_key = :unit_key
              AND anchor_key = ANY(:anchors)
              AND is_frozen = false
              AND COALESCE(sync_status, 'active') = 'active'
              AND COALESCE(synced_at, :now) <= :cutoff
              {cost_guard_sql}
            """
        ),
        {"now": now, "unit_key": unit_key, "anchors": terminal_keys, "cutoff": cutoff},
    )
    if commit:
        await db.commit()
    return int(res.rowcount or 0)


async def execute_reconcile(
    db: AsyncSession,
    unit_key: str,
    *,
    mode: str = "soft",
    categories: list[str] | None = None,
    purge_days: int | None = None,
    ids: list[str] | None = None,
    remote_verify: bool = True,
    operator_id: str | None = None,
    progress_cb: Any = None,
    refresh_wide_tables: bool = True,
) -> dict[str, Any]:
    meta = get_table_meta(unit_key)
    if not meta.reconcile.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 未启用对账清理规则",
        )
    if mode == "purge" and not meta.reconcile.allow_purge:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 不允许物理清理",
        )
    allowed_categories = set(meta.reconcile.categories)
    requested_categories = (
        [c for c in categories if c in allowed_categories]
        if categories
        else list(meta.reconcile.categories)
    )

    # 先执行生命周期冻结（终态上游对应的记录冻结，后续对账跳过）
    frozen_count = await apply_freeze_rules(db, unit_key, commit=False)

    remote_status = "skipped"
    remote_keys: set[str] | None = None
    remote_row_uids: set[str] | None = None
    checked_pids: set[str] | None = None
    if remote_verify and "deleted_remote" in requested_categories:
        anchor_ctx = await _load_anchor_context(db, meta)
        (
            remote_status,
            remote_keys,
            remote_row_uids,
            remote_product_ids,
        ) = await _resolve_remote_verification(
            db, unit_key, meta, anchor_ctx, progress_cb=progress_cb
        )
        if (
            meta.anchor_key_extract is not None
            and meta.upstream_anchor_table
            and remote_status == "completed"
        ):
            checked_pids = set(remote_product_ids)

    classified = await _classify_unit_rows(
        db,
        unit_key,
        remote_keys=remote_keys,
        remote_row_uids=remote_row_uids,
        checked_product_ids=checked_pids,
    )
    now = utc_now_naive()
    category_ids = classified["category_ids"]
    counts: dict[str, int] = {}
    affected_rows = 0
    sampled_rows: list[dict[str, Any]] = []

    if mode == "soft":
        # 全量底账熔断护栏：若单表远端判删一次性超过活跃行 50% 且 >1000 条（未显式指定 ids），拒绝批量误删
        del_remote_ids = category_ids.get("deleted_remote") or []
        total_cand = max(1, int(classified["total_candidates"]))
        if (
            "deleted_remote" in requested_categories
            and not ids
            and len(del_remote_ids) > 1000
            and (len(del_remote_ids) / total_cand) > 0.50
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"全量底账保护熔断：{unit_key} 本次远端判删达 {len(del_remote_ids)} 条"
                    f"（占比 {len(del_remote_ids) / total_cand:.1%} > 50%），疑似接口返回局部切片，已拒绝自动整批软删。"
                ),
            )
        for cat in requested_categories:
            cat_ids = category_ids.get(cat) or []
            if ids:
                allowed_id_set = {str(i).strip() for i in ids if str(i).strip()}
                cat_ids = [cid for cid in cat_ids if cid in allowed_id_set]
            if not cat_ids:
                counts[cat] = 0
                continue
            res = await db.execute(
                text(
                    """
                    UPDATE sync_ys_records
                    SET sync_status = :cat,
                        is_frozen = false,
                        frozen_at = NULL,
                        last_reconciled_at = :now
                    WHERE unit_key = :unit_key
                      AND id = ANY(:ids)
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                ),
                {"cat": cat, "now": now, "unit_key": unit_key, "ids": cat_ids},
            )
            counts[cat] = int(res.rowcount or 0)
            affected_rows += counts[cat]
            sampled_rows.extend(classified["categories"][cat][:_SAMPLE_LIMIT])
            for sample in classified["categories"][cat][:_SAMPLE_LIMIT]:
                sample["sync_status"] = cat
    else:
        for cat in requested_categories:
            counts[cat] = len(category_ids.get(cat) or [])

    purged_rows = 0
    sql_summary = ""
    if mode == "purge":
        anomaly_statuses = ["orphan", "deleted_remote", "duplicate"]
        if ids:
            clean_ids = [str(i) for i in ids if str(i).strip()]
            classified_ids: list[str] = []
            for cat in requested_categories:
                classified_ids.extend(category_ids.get(cat) or [])
            res = await db.execute(
                text(
                    """
                    DELETE FROM sync_ys_records
                    WHERE unit_key = :unit_key
                      AND id = ANY(:ids)
                      AND (
                        status = 'DELETED'
                        OR sync_status = ANY(:statuses)
                        OR id = ANY(:classified_ids)
                      )
                    """
                ),
                {
                    "unit_key": unit_key,
                    "ids": clean_ids,
                    "statuses": anomaly_statuses,
                    "classified_ids": classified_ids,
                },
            )
            purged_rows = int(res.rowcount or 0)
            sql_summary = (
                f"DELETE FROM sync_ys_records WHERE unit_key='{unit_key}' "
                f"AND id = ANY({len(clean_ids)} ids) "
                "AND (status='DELETED' OR sync_status IN ('orphan','deleted_remote','duplicate') "
                "OR id IN 本次预演异常集合)"
            )
        else:
            days = meta.reconcile.purge_days_default if purge_days is None else max(0, purge_days)
            cutoff = now - timedelta(days=days)
            res = await db.execute(
                text(
                    """
                    DELETE FROM sync_ys_records
                    WHERE unit_key = :unit_key
                      AND is_mock = false
                      AND (status = 'DELETED' OR sync_status = ANY(:statuses))
                      AND COALESCE(last_reconciled_at, synced_at) <= :cutoff
                    """
                ),
                {
                    "unit_key": unit_key,
                    "statuses": anomaly_statuses,
                    "cutoff": cutoff,
                },
            )
            purged_rows = int(res.rowcount or 0)
            sql_summary = (
                f"DELETE FROM sync_ys_records WHERE unit_key='{unit_key}' "
                f"AND (status='DELETED' OR sync_status IN ('orphan','deleted_remote','duplicate')) "
                f"AND COALESCE(last_reconciled_at, synced_at) <= NOW() - INTERVAL '{days} days'"
            )
        affected_rows = purged_rows

    await db.execute(
        text(
            """
            UPDATE sync_ys_watermarks
            SET record_count = (
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = :unit_key AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                ),
                updated_at = :now
            WHERE domain = :unit_key
            """
        ),
        {"unit_key": unit_key, "now": now},
    )

    audit_id = f"rec-{uuid.uuid4().hex[:24]}"
    action = "soft_delete" if mode == "soft" else "purge"
    extra_purge_hint = ""
    if mode == "purge" and purged_rows == 0 and not ids:
        eff_days = meta.reconcile.purge_days_default if purge_days is None else max(0, purge_days)
        extra_purge_hint = (
            f"（当前无软删满 {eff_days} 天的记录；刚软删的记录将在满 {eff_days} 天后由每晚 20:00 后自动任务清理，"
            "如需立刻物理删除请勾选记录或将天数设为 0）"
        )
    message = (
        f"[reconcile] {unit_key} {action} 完成：冻结 {frozen_count} 条，"
        + "，".join(f"{k} {counts.get(k, 0)} 条" for k in requested_categories)
        + (f"，物理清理 {purged_rows} 条{extra_purge_hint}" if mode == "purge" else "")
    )
    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_logs (
                id, unit_key, action, category_counts, affected_rows, purged_rows,
                sampled_rows, sql_summary, operator_id, created_at
            ) VALUES (
                :id, :unit_key, :action, CAST(:category_counts AS jsonb),
                :affected_rows, :purged_rows, CAST(:sampled_rows AS jsonb),
                :sql_summary, :operator_id, :now
            )
            """
        ),
        {
            "id": audit_id,
            "unit_key": unit_key,
            "action": action,
            "category_counts": json.dumps(counts, ensure_ascii=False),
            "affected_rows": affected_rows,
            "purged_rows": purged_rows,
            "sampled_rows": json.dumps(sampled_rows[:60], ensure_ascii=False, default=str),
            "sql_summary": sql_summary or f"UPDATE sync_ys_records SET sync_status=<category> WHERE unit_key='{unit_key}'",
            "operator_id": operator_id,
            "now": now,
        },
    )
    await db.commit()
    from app.services.sync_service import invalidate_watermark_stats_cache

    invalidate_watermark_stats_cache()

    # [YS_MIRROR_RECONCILE_V1_5_1] 软删隔离生效后立即重算经营统计宽表，确保被软删数据 0 秒退出所有看板统计
    if (
        refresh_wide_tables
        and mode == "soft"
        and affected_rows > 0
        and unit_key in _WIDE_TABLE_UPSTREAM_UNITS
    ):
        try:
            from app.services.wide_table_refresh_service import refresh_all_wide_tables

            await refresh_all_wide_tables(db)
        except Exception:
            logger.warning("软删隔离后联动刷新宽表失败（不影响已隔离底账）", exc_info=True)

    eff_remote_cnt = (
        len(remote_row_uids)
        if remote_row_uids is not None
        else (len(remote_keys) if remote_keys is not None else None)
    )
    return {
        "unit_key": unit_key,
        "action": action,
        "dry_run": False,
        "frozen_count": frozen_count,
        "category_counts": counts,
        "affected_rows": affected_rows,
        "purged_rows": purged_rows,
        "would_freeze_count": len(classified["would_freeze_ids"]),
        "remote_check": {
            "status": remote_status,
            "remote_key_count": eff_remote_cnt,
        },
        "audit_id": audit_id,
        "message": message,
    }


async def list_reconcile_logs(
    db: AsyncSession, unit_key: str, *, limit: int = 20
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, unit_key, action, category_counts, affected_rows, purged_rows,
                       sampled_rows, sql_summary, operator_id, created_at
                FROM sync_ys_reconcile_logs
                WHERE unit_key = :unit_key
                ORDER BY created_at DESC
                LIMIT :limit
                """
            ),
            {"unit_key": unit_key, "limit": limit},
        )
    ).mappings().all()
    out: list[dict[str, Any]] = []
    for r in rows:
        counts = r["category_counts"]
        if isinstance(counts, str):
            try:
                counts = json.loads(counts)
            except ValueError:
                counts = {}
        out.append(
            {
                "id": str(r["id"]),
                "unit_key": str(r["unit_key"]),
                "action": str(r["action"]),
                "category_counts": counts or {},
                "affected_rows": int(r["affected_rows"] or 0),
                "purged_rows": int(r["purged_rows"] or 0),
                "sql_summary": r["sql_summary"],
                "operator_id": r["operator_id"],
                "created_at": str(r["created_at"]) if r["created_at"] is not None else None,
            }
        )
    return out


def _nightly_cycle_start_utc(now_utc: Any) -> Any | None:
    """计算夜间自动治理窗口（CST 18:00 - 次日 08:00）的起始 UTC 时间；非夜间窗口返回 None。"""
    now_cst = now_utc + timedelta(hours=8)
    if 8 <= now_cst.hour < 18:
        return None
    cycle_start_cst = (
        now_cst.replace(hour=18, minute=0, second=0, microsecond=0)
        if now_cst.hour >= 18
        else (now_cst - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    )
    return cycle_start_cst - timedelta(hours=8)


async def run_unit_nightly_auto_reconcile(
    db: AsyncSession,
    unit_key: str,
    *,
    grace_days: int | None = None,
    force_remote: bool = False,
    window_days: int | None = None,
) -> dict[str, Any]:
    """[YS_MIRROR_RECONCILE_V1_6_0] 夜间「同步一表 -> 紧接着自动 API 对账并物理清理一表」：
    1) 终态锚点记录自动冻结；
    2) 自动开启远端 API 主键差集复核（按期间查询表自动受切片禁删锁保护，接口异常自动降级本地对账）；
    3) 发现孤单 / 历史重复 / 远端已删立即软删隔离并当场物理 DELETE（purge_days=0），无需人工确认；
    4) 唯一安全熔断：仅当单表 deleted_remote >1000 条且占比 >50%（疑似半截窗口）时跳过 deleted_remote，
       但同表的 orphan / duplicate 与历史隔离池仍照常自动物理清理。
    """
    meta = get_table_meta(unit_key)
    await ensure_reconcile_log_action_constraint(db)
    frozen_count = await apply_freeze_rules(db, unit_key, commit=False, grace_days=grace_days)
    if not meta.reconcile.enabled:
        await db.commit()
        return {
            "skipped": True,
            "reason": "reconcile_disabled",
            "unit_key": unit_key,
            "frozen_count": frozen_count,
            "soft_deleted": 0,
            "purged": 0,
        }

    await ensure_keys_backfilled(db, unit_key)
    if meta.upstream_anchor_table:
        await ensure_keys_backfilled(db, meta.upstream_anchor_table)

    now_utc_check = utc_now_naive()
    is_weekly_global = _is_weekly_global_reconcile_night(now_utc_check)
    active_row_cnt = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = :unit_key AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                    """
                ),
                {"unit_key": unit_key},
            )
        ).scalar_one()
        or 0
    )
    remote_status = "skipped"
    remote_error_msg: str | None = None
    remote_keys: set[str] | None = None
    remote_row_uids: set[str] | None = None
    checked_pids: set[str] | None = None
    local_min_pubts: str | None = None
    applied_window_days: int | None = None
    allow_remote = force_remote or (settings.YS_SYNC_MODE or "mock").lower() == "live"
    is_anchor_batch = meta.anchor_key_extract is not None and bool(meta.upstream_anchor_table)
    is_volatile_snapshot = unit_key in _VOLATILE_SNAPSHOT_UNITS
    is_weekday_heavy = (
        not force_remote
        and not is_weekly_global
        and not is_anchor_batch
        and not is_volatile_snapshot
        and active_row_cnt > _WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD
    )
    pubts_fetch_start: str | None = None
    pubts_fetch_end_lt: str | None = None
    skip_heavy_on_weekday = False
    if is_weekday_heavy:
        api_cfg = UNIT_API_CONFIG_MAP.get(unit_key) or {}
        api_style = str(api_cfg.get("style") or "")
        fmode = str(get_unit_inc_contract(unit_key).get("filter_mode") or "")
        supports_pubts_window = (
            fmode in ("pubts_simplevo", "top_pubts_range")
            and api_style not in ("voucher_pager", "inventory_cost_upstream", "dedicated_audit_ods")
            and not is_slice_capable_domain(unit_key)
        )
        if supports_pubts_window:
            applied_window_days = await _resolve_weekday_window_days(db, window_days)
            now_cst = now_utc_check + timedelta(hours=8)
            local_min_pubts = (now_cst - timedelta(days=applied_window_days)).strftime(
                "%Y-%m-%d 00:00:00"
            )
            pubts_fetch_start = (
                now_cst - timedelta(days=applied_window_days + _WEEKDAY_WINDOW_BUFFER_DAYS)
            ).strftime("%Y-%m-%d 00:00:00")
            pubts_fetch_end_lt = (now_cst + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        elif (
            api_style in ("voucher_pager", "inventory_cost_upstream", "dedicated_audit_ods")
            or is_slice_capable_domain(unit_key)
        ):
            # 交由下游 _resolve_remote_verification 标记 skipped_period_scoped
            skip_heavy_on_weekday = False
        else:
            skip_heavy_on_weekday = True

    if skip_heavy_on_weekday:
        remote_status = "deferred_weekly_global"
    elif allow_remote and "deleted_remote" in (meta.reconcile.categories or []):
        try:
            anchor_ctx = await _load_anchor_context(db, meta)
            (
                remote_status,
                remote_keys,
                remote_row_uids,
                remote_product_ids,
            ) = await asyncio.wait_for(
                _resolve_remote_verification(
                    db,
                    unit_key,
                    meta,
                    anchor_ctx,
                    pubts_fetch_start=pubts_fetch_start,
                    pubts_fetch_end_lt=pubts_fetch_end_lt,
                ),
                timeout=300.0 if (is_weekly_global or is_volatile_snapshot) else 180.0,
            )
            if is_anchor_batch and remote_status == "completed":
                checked_pids = set(remote_product_ids)
        except Exception as remote_exc:  # noqa: BLE001
            remote_error_msg = _sanitize_error_text(remote_exc, max_len=200)
            logger.warning(
                "Nightly unit remote API verify failed for %s (%s), marked retry_pending",
                unit_key,
                remote_error_msg,
            )
            remote_status = "retry_pending"
            remote_keys = None
            remote_row_uids = None
            checked_pids = None
            local_min_pubts = None

    classified = await _classify_unit_rows(
        db,
        unit_key,
        remote_keys=remote_keys,
        remote_row_uids=remote_row_uids,
        checked_product_ids=checked_pids,
        remote_min_pubts=local_min_pubts,
    )
    now = utc_now_naive()
    category_ids = classified["category_ids"]
    total_cand = max(1, int(classified["total_candidates"]))
    del_remote_denom = max(1, int(classified.get("remote_scope_candidates") or total_cand))
    counts: dict[str, int] = {}
    soft_deleted = 0
    sampled_rows: list[dict[str, Any]] = []
    partial_window_tripped = False

    for cat in meta.reconcile.categories:
        cat_ids = category_ids.get(cat) or []
        if not cat_ids:
            counts[cat] = 0
            continue
        if (
            cat == "deleted_remote"
            and len(cat_ids) > 1000
            and (len(cat_ids) / del_remote_denom) > 0.50
            and not (
                is_volatile_snapshot
                and remote_status == "completed"
                and remote_row_uids is not None
                and len(remote_row_uids) > 0
            )
        ):
            partial_window_tripped = True
            counts[cat] = 0
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_reconcile_logs (
                        id, unit_key, action, category_counts, affected_rows, purged_rows,
                        sampled_rows, sql_summary, operator_id, created_at
                    ) VALUES (
                        :id, :unit_key, 'manual_review_required', CAST(:counts AS jsonb),
                        :affected, 0, '[]'::jsonb, :summary, 'auto_nightly', :now
                    )
                    """
                ),
                {
                    "id": f"rec-{uuid.uuid4().hex[:24]}",
                    "unit_key": unit_key,
                    "counts": json.dumps({"deleted_remote": len(cat_ids)}, ensure_ascii=False),
                    "affected": len(cat_ids),
                    "summary": (
                        f"全量底账切片保护：远端判删 {len(cat_ids)} 条（占比 {len(cat_ids) / del_remote_denom:.1%} > 50%），"
                        "疑似接口仅返回局部时间窗，已保护历史底账并跳过远端判删"
                    ),
                    "now": now,
                },
            )
            continue

        upd = await db.execute(
            text(
                """
                UPDATE sync_ys_records
                SET sync_status = :cat,
                    is_frozen = false,
                    frozen_at = NULL,
                    last_reconciled_at = :now
                WHERE unit_key = :unit_key
                  AND id = ANY(:ids)
                  AND COALESCE(sync_status, 'active') = 'active'
                """
            ),
            {"cat": cat, "now": now, "unit_key": unit_key, "ids": cat_ids},
        )
        cnt = int(upd.rowcount or 0)
        counts[cat] = cnt
        soft_deleted += cnt
        for sample in classified["categories"][cat][:_SAMPLE_LIMIT]:
            s_copy = dict(sample)
            s_copy["sync_status"] = cat
            sampled_rows.append(s_copy)

    # 夜间自动对账全部当场物理清理（purge_days=0，无需人工确认，源端保留底账）
    del_res = await db.execute(
        text(
            """
            DELETE FROM sync_ys_records
            WHERE unit_key = :unit_key
              AND is_mock = false
              AND (
                status = 'DELETED'
                OR sync_status IN ('orphan', 'deleted_remote', 'duplicate')
              )
            """
        ),
        {"unit_key": unit_key},
    )
    purged = int(del_res.rowcount or 0)

    await db.execute(
        text(
            """
            UPDATE sync_ys_watermarks
            SET record_count = (
                    SELECT COUNT(*) FROM sync_ys_records
                    WHERE unit_key = :unit_key AND is_mock = false
                      AND COALESCE(status, '') <> 'DELETED'
                      AND COALESCE(sync_status, 'active') = 'active'
                ),
                updated_at = :now
            WHERE domain = :unit_key
            """
        ),
        {"unit_key": unit_key, "now": now},
    )

    if remote_status == "retry_pending":
        log_action = "auto_retry_pending"
    elif purged > 0 or soft_deleted > 0:
        log_action = "auto_purge"
    else:
        log_action = "auto_clean_ok"
    tier_tag = "L3周六全局深扫" if is_weekly_global else "L2平日夜间分级"
    remote_desc = (
        f"{remote_status}(近{applied_window_days}天对称窗)"
        if applied_window_days and remote_status == "completed_windowed"
        else remote_status
    )
    summary_parts = [tier_tag, f"冻结 {frozen_count} 条", f"远端复核={remote_desc}"]
    if remote_error_msg:
        summary_parts.append(f"待重试原因：{remote_error_msg}")
    if soft_deleted > 0 or purged > 0:
        cat_desc = "，".join(f"{k}:{v}" for k, v in counts.items() if v > 0) or "历史隔离池"
        summary_parts.append(f"自动隔离 {soft_deleted} 条（{cat_desc}）并当场物理清理 {purged} 条")
    elif remote_status == "deferred_weekly_global":
        summary_parts.append(f"超大表({active_row_cnt}行,无pubts窗)平日仅做本地去重冻结，远端全扫留待周六晚")
    elif remote_status != "retry_pending":
        summary_parts.append("核对范围内全表一致无异常")

    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_logs (
                id, unit_key, action, category_counts, affected_rows, purged_rows,
                sampled_rows, sql_summary, operator_id, created_at
            ) VALUES (
                :id, :unit_key, :action, CAST(:counts AS jsonb),
                :affected, :purged, CAST(:samples AS jsonb),
                :summary, 'auto_nightly', :now
            )
            """
        ),
        {
            "id": f"rec-{uuid.uuid4().hex[:24]}",
            "unit_key": unit_key,
            "action": log_action,
            "counts": json.dumps(counts, ensure_ascii=False),
            "affected": soft_deleted,
            "purged": purged,
            "samples": json.dumps(sampled_rows[:60], ensure_ascii=False, default=str),
            "summary": f"夜间同步后自动 API 对账清理：{'；'.join(summary_parts)}",
            "now": now,
        },
    )
    await db.commit()

    from app.services.sync_service import invalidate_watermark_stats_cache

    invalidate_watermark_stats_cache()
    return {
        "skipped": False,
        "unit_key": unit_key,
        "frozen_count": frozen_count,
        "remote_status": remote_status,
        "window_days": applied_window_days,
        "category_counts": counts,
        "soft_deleted": soft_deleted,
        "purged": purged,
        "partial_window_tripped": partial_window_tripped,
    }


async def run_nightly_auto_reconcile(
    db: AsyncSession,
    *,
    purge_days: int = 0,
    max_auto_soft_delete_ratio: float = 0.50,
    max_auto_soft_delete_rows: int = 1000000,
    window_days: int | None = None,
) -> dict[str, Any]:
    """夜间（CST 18:00-08:00）全库收尾兜底对账：
    对本夜尚未通过「同步一表 -> 对账一表」执行过的启用表按拓扑序补齐 API 对账与当场物理清理（purge_days=0），
    并写入 '_nightly_summary' 完成哨兵供次日晨报展示。
    """
    _ = (purge_days, max_auto_soft_delete_ratio, max_auto_soft_delete_rows)
    await ensure_reconcile_log_action_constraint(db)
    now_utc = utc_now_naive()
    cycle_start_utc = _nightly_cycle_start_utc(now_utc)
    if cycle_start_utc is None:
        return {"skipped": True, "reason": "outside_nightly_reconcile_window"}

    log_rows = (
        await db.execute(
            text(
                """
                SELECT unit_key, action, created_at
                FROM sync_ys_reconcile_logs
                WHERE operator_id = 'auto_nightly'
                  AND created_at >= :cycle_start
                ORDER BY created_at ASC
                """
            ),
            {"cycle_start": cycle_start_utc},
        )
    ).mappings().all()

    # 仅将真正成功的动作记为已完成；auto_retry_pending 会进入夜间自动重试闭环
    succeeded_keys: set[str] = set()
    retry_attempts: dict[str, int] = defaultdict(int)
    last_retry_at: dict[str, Any] = {}
    summary_done_ok = False
    for lr in log_rows:
        luk = str(lr["unit_key"])
        lact = str(lr["action"] or "")
        if luk == "_nightly_summary":
            if lact in ("auto_clean_ok", "auto_partial_failed"):
                summary_done_ok = True
            continue
        if lact in ("auto_clean_ok", "auto_purge", "manual_review_required"):
            succeeded_keys.add(luk)
        elif lact == "auto_retry_pending":
            retry_attempts[luk] += 1
            last_retry_at[luk] = lr["created_at"]

    if summary_done_ok:
        return {"skipped": True, "reason": "already_ran_tonight"}

    metas = sorted(
        [get_table_meta(k) for k in UNIT_API_CONFIG_MAP if get_table_meta(k).reconcile.enabled],
        key=lambda m: (_CATEGORY_RECONCILE_ORDER.get(m.sync_category, 5), m.unit_key),
    )
    total_soft = 0
    total_purged = 0
    manual_review_units: list[str] = []
    still_pending_units: list[str] = []
    exhausted_failed_units: list[str] = []
    cooldown_delta = timedelta(minutes=_NIGHTLY_RETRY_COOLDOWN_MINUTES)

    for meta in metas:
        uk = meta.unit_key
        if uk in succeeded_keys:
            continue
        attempts = retry_attempts.get(uk, 0)
        if attempts >= _NIGHTLY_RETRY_MAX_ATTEMPTS:
            exhausted_failed_units.append(f"{meta.title}({uk})")
            continue
        prev_ts = last_retry_at.get(uk)
        if prev_ts is not None and (utc_now_naive() - prev_ts) < cooldown_delta:
            still_pending_units.append(uk)
            continue
        try:
            res = await run_unit_nightly_auto_reconcile(db, uk, window_days=window_days)
            total_soft += int(res.get("soft_deleted") or 0)
            total_purged += int(res.get("purged") or 0)
            if res.get("partial_window_tripped"):
                manual_review_units.append(f"{meta.title}({uk})")
            if res.get("remote_status") == "retry_pending":
                if attempts + 1 >= _NIGHTLY_RETRY_MAX_ATTEMPTS:
                    exhausted_failed_units.append(f"{meta.title}({uk})")
                else:
                    still_pending_units.append(uk)
            else:
                succeeded_keys.add(uk)
            await asyncio.sleep(1.0)
        except Exception as sweep_exc:  # noqa: BLE001
            err_clean = _sanitize_error_text(sweep_exc, max_len=200)
            logger.warning("Nightly sweep auto-reconcile failed for unit=%s: %s", uk, err_clean)
            await db.rollback()
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_reconcile_logs (
                        id, unit_key, action, category_counts, affected_rows, purged_rows,
                        sampled_rows, sql_summary, operator_id, created_at
                    ) VALUES (
                        :id, :unit_key, 'auto_retry_pending', '{}'::jsonb,
                        0, 0, '[]'::jsonb, :summary, 'auto_nightly', :now
                    )
                    """
                ),
                {
                    "id": f"rec-{uuid.uuid4().hex[:24]}",
                    "unit_key": uk,
                    "summary": f"夜间自动对账异常待重试（第 {attempts + 1}/{_NIGHTLY_RETRY_MAX_ATTEMPTS} 次）：{err_clean}",
                    "now": utc_now_naive(),
                },
            )
            await db.commit()
            if attempts + 1 >= _NIGHTLY_RETRY_MAX_ATTEMPTS:
                exhausted_failed_units.append(f"{meta.title}({uk})")
            else:
                still_pending_units.append(uk)

    # 若仍有待冷却重试的表，本轮不写入最终收口哨兵，留待下一轮 Worker 自动重试
    if still_pending_units:
        logger.info(
            "Nightly reconcile leaving %d units pending retry after cooldown: %s",
            len(still_pending_units),
            still_pending_units[:8],
        )
        return {
            "skipped": False,
            "total_soft_deleted": total_soft,
            "total_purged": total_purged,
            "pending_retry_units": still_pending_units,
            "exhausted_failed_units": exhausted_failed_units,
            "manual_review_units": manual_review_units,
        }

    # 全部成功或已耗尽重试，写入今夜收口哨兵（若有耗尽重试表则明确标记 auto_partial_failed 供晨报高亮）
    agg = (
        (
            await db.execute(
                text(
                    """
                    SELECT
                        COALESCE(SUM(affected_rows), 0) AS soft_sum,
                        COALESCE(SUM(purged_rows), 0) AS purged_sum,
                        COUNT(DISTINCT unit_key) FILTER (
                            WHERE unit_key <> '_nightly_summary'
                              AND action IN ('auto_clean_ok', 'auto_purge', 'manual_review_required')
                        ) AS unit_cnt
                    FROM sync_ys_reconcile_logs
                    WHERE operator_id = 'auto_nightly'
                      AND created_at >= :cycle_start
                    """
                ),
                {"cycle_start": cycle_start_utc},
            )
        )
        .mappings()
        .one()
    )
    night_units = int(agg["unit_cnt"] or 0)
    night_soft = int(agg["soft_sum"] or 0)
    night_purged = int(agg["purged_sum"] or 0)
    is_weekly = _is_weekly_global_reconcile_night(now_utc)
    mode_label = "L3周六全局深扫" if is_weekly else "L2平日夜间分级"
    final_action = "auto_partial_failed" if exhausted_failed_units else "auto_clean_ok"
    fail_note = (
        f"；以下 {len(exhausted_failed_units)} 张表重试 {_NIGHTLY_RETRY_MAX_ATTEMPTS} 次仍失败："
        + "、".join(exhausted_failed_units[:10])
        if exhausted_failed_units
        else "（全部表已达标收口）"
    )
    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_logs (
                id, unit_key, action, category_counts, affected_rows, purged_rows,
                sampled_rows, sql_summary, operator_id, created_at
            ) VALUES (
                :id, '_nightly_summary', :action, '{}'::jsonb,
                0, 0, '[]'::jsonb, :summary, 'auto_nightly', :now
            )
            """
        ),
        {
            "id": f"rec-{uuid.uuid4().hex[:24]}",
            "action": final_action,
            "summary": (
                f"[{mode_label}] 夜间 18:00-08:00 自动对账收口：达标 {night_units} 张表，"
                f"自动隔离 {night_soft} 条、当场物理清理 {night_purged} 条{fail_note}"
            ),
            "now": utc_now_naive(),
        },
    )
    await db.commit()

    return {
        "skipped": False,
        "total_soft_deleted": total_soft,
        "total_purged": total_purged,
        "night_total_soft_deleted": night_soft,
        "night_total_purged": night_purged,
        "exhausted_failed_units": exhausted_failed_units,
        "manual_review_units": manual_review_units,
    }


async def run_hourly_daytime_reconcile(
    db: AsyncSession,
    *,
    core_units: list[str] | tuple[str, ...],
    interval_minutes: int = 60,
    refresh_wide_tables: bool = True,
) -> dict[str, Any]:
    """L1 日间小时级轻量自动校核（CST 08:00-18:00 每小时执行一次）：
    严格不调用远端用友 OpenAPI（0 消耗白天 QPS、0 触发 429），仅针对当日核心活跃表执行
    本地无锚点孤单/历史重复行清理与隔离池物理删除，保障白天新增数据每小时自动自愈。
    """
    now_utc = utc_now_naive()
    now_cst = now_utc + timedelta(hours=8)
    if not (8 <= now_cst.hour < 18):
        return {"skipped": True, "reason": "outside_daytime_window"}

    cutoff = now_utc - timedelta(minutes=max(15, int(interval_minutes)))
    recent_hourly = (
        await db.execute(
            text(
                """
                SELECT id FROM sync_ys_reconcile_logs
                WHERE unit_key = '_hourly_summary'
                  AND operator_id = 'auto_hourly'
                  AND created_at >= :cutoff
                LIMIT 1
                """
            ),
            {"cutoff": cutoff},
        )
    ).first()
    if recent_hourly is not None:
        return {"skipped": True, "reason": "hourly_interval_not_elapsed"}

    total_soft = 0
    total_purged = 0
    checked_units = 0
    for uk in core_units:
        if uk not in UNIT_API_CONFIG_MAP:
            continue
        meta = get_table_meta(uk)
        if not meta.reconcile.enabled:
            continue
        try:
            res_soft = await execute_reconcile(
                db,
                uk,
                mode="soft",
                remote_verify=False,
                operator_id="auto_hourly",
                refresh_wide_tables=False,
            )
            res_purge = await execute_reconcile(
                db,
                uk,
                mode="purge",
                purge_days=0,
                remote_verify=False,
                operator_id="auto_hourly",
                refresh_wide_tables=False,
            )
            checked_units += 1
            total_soft += int(res_soft.get("affected_rows") or 0)
            total_purged += int(res_purge.get("purged_rows") or 0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Hourly L1 reconcile skipped for %s: %s", uk, _sanitize_error_text(exc))
            await db.rollback()

    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_logs (
                id, unit_key, action, category_counts, affected_rows, purged_rows,
                sampled_rows, sql_summary, operator_id, created_at
            ) VALUES (
                :id, '_hourly_summary', :action, '{}'::jsonb,
                :soft, :purged, '[]'::jsonb, :summary, 'auto_hourly', :now
            )
            """
        ),
        {
            "id": f"rec-{uuid.uuid4().hex[:24]}",
            "action": "auto_purge" if (total_soft > 0 or total_purged > 0) else "auto_clean_ok",
            "soft": total_soft,
            "purged": total_purged,
            "summary": (
                f"[L1日间小时级轻量校核] 已零API核验 {checked_units} 张核心活跃表，"
                f"隔离 {total_soft} 条、物理清理 {total_purged} 条"
            ),
            "now": utc_now_naive(),
        },
    )
    await db.commit()
    if total_soft > 0 or total_purged > 0:
        from app.services.sync_service import invalidate_watermark_stats_cache

        invalidate_watermark_stats_cache()
        if refresh_wide_tables:
            try:
                from app.services.wide_table_refresh_service import refresh_all_wide_tables

                await refresh_all_wide_tables(db)
            except Exception:
                logger.warning("L1 日间小时校核后联动刷新宽表失败", exc_info=True)
    return {
        "skipped": False,
        "checked_units": checked_units,
        "total_soft_deleted": total_soft,
        "total_purged": total_purged,
    }


async def get_overnight_sync_report(db: AsyncSession) -> dict[str, Any]:
    """汇总昨夜（CST 18:00-08:00）同步战报、8h/16h/24h 数据新鲜度分层与夜间自动清理结果。"""
    # table_registry via UNIT_API_CONFIG_MAP

    now_utc = utc_now_naive()
    now_cst = now_utc + timedelta(hours=8)
    if now_cst.hour >= 18:
        win_start_cst = now_cst.replace(hour=18, minute=0, second=0, microsecond=0)
        win_end_cst = now_cst
        window_label = f"今晚 {win_start_cst.strftime('%m-%d 18:00')} 至今"
    else:
        win_start_cst = (now_cst - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
        win_end_cst = now_cst.replace(hour=8, minute=0, second=0, microsecond=0)
        win_end_cst = min(win_end_cst, now_cst)
        window_label = f"昨夜 {win_start_cst.strftime('%m-%d 18:00')} ~ {win_end_cst.strftime('%m-%d %H:%M')}"

    win_start_utc = win_start_cst - timedelta(hours=8)
    win_end_utc = win_end_cst - timedelta(hours=8)

    from app.sync.ys_sync import UNIT_DOMAIN_GROUP_MAP

    active_metas = [get_table_meta(k) for k in UNIT_API_CONFIG_MAP if get_table_meta(k).sync_category != "legacy"]
    active_keys = {m.unit_key for m in active_metas}

    wm_rows = (
        await db.execute(
            text(
                """
                SELECT domain, domain_title, status, record_count, last_synced_at, last_error
                FROM sync_ys_watermarks
                """
            )
        )
    ).mappings().all()
    wm_map = {str(r["domain"]): r for r in wm_rows}
    title_map: dict[str, str] = {}
    for m in active_metas:
        uk = m.unit_key
        wm_title = str((wm_map.get(uk) or {}).get("domain_title") or "").strip()
        fallback_title = str((UNIT_DOMAIN_GROUP_MAP.get(uk) or ("", ""))[1] or "").strip()
        title_map[uk] = (m.title or "").strip() or wm_title or fallback_title or uk

    # 1. 新鲜度分层（≤8h / 8-16h / 16-24h / >24h）
    fresh_8h = 0
    fresh_16h = 0
    fresh_24h = 0
    stale_over_24h: list[dict[str, Any]] = []
    failed_units: list[dict[str, Any]] = []

    for uk in sorted(active_keys):
        wm = wm_map.get(uk)
        title = title_map.get(uk, uk)
        last_at = wm["last_synced_at"] if wm else None
        st = str(wm["status"] or "never") if wm else "never"
        if st == "failed":
            failed_units.append(
                {
                    "unit_key": uk,
                    "title": title,
                    "error": str(wm["last_error"] or "")[:160] if wm else "",
                }
            )
        if last_at is None:
            stale_over_24h.append(
                {
                    "unit_key": uk,
                    "title": title,
                    "hours_ago": None,
                    "status": st,
                    "last_synced_at": None,
                }
            )
            continue
        age_hours = max(0.0, (now_utc - last_at).total_seconds() / 3600.0)
        if age_hours <= 8.0:
            fresh_8h += 1
        elif age_hours <= 16.0:
            fresh_16h += 1
        elif age_hours <= 24.0:
            fresh_24h += 1
        else:
            stale_over_24h.append(
                {
                    "unit_key": uk,
                    "title": title,
                    "hours_ago": round(age_hours, 1),
                    "status": st,
                    "last_synced_at": last_at.isoformat(),
                }
            )

    within_24h = fresh_8h + fresh_16h + fresh_24h
    total_active = len(active_keys)
    freshness_24h_pct = round((within_24h / total_active) * 100.0, 1) if total_active else 0.0

    # 2. 昨夜同步流水汇总（sync_ys_logs）
    log_rows = (
        await db.execute(
            text(
                """
                SELECT domain, status, COALESCE(SUM(record_count), 0) AS rows_sum, COUNT(*) AS runs
                FROM sync_ys_logs
                WHERE created_at >= :win_start
                  AND created_at <= :win_end
                GROUP BY domain, status
                """
            ),
            {"win_start": win_start_utc, "win_end": win_end_utc},
        )
    ).mappings().all()

    overnight_synced_keys: set[str] = set()
    overnight_failed_keys: set[str] = set()
    overnight_rows_written = 0
    overnight_runs = 0
    for r in log_rows:
        dom = str(r["domain"] or "")
        if dom not in active_keys:
            continue
        overnight_runs += int(r["runs"] or 0)
        st = str(r["status"] or "")
        if st in ("succeeded", "partial"):
            overnight_synced_keys.add(dom)
            overnight_rows_written += int(r["rows_sum"] or 0)
        elif st == "failed":
            overnight_failed_keys.add(dom)

    overnight_missed = [
        {"unit_key": uk, "title": title_map[uk]}
        for uk in sorted(active_keys - overnight_synced_keys)
    ]

    # 3. 最近 24 小时对账与自动清理结果 + 当前软删隔离池
    rec_rows = (
        await db.execute(
            text(
                """
                SELECT unit_key, action, affected_rows, purged_rows, sql_summary, operator_id, created_at
                FROM sync_ys_reconcile_logs
                WHERE created_at >= :since_24h
                ORDER BY created_at DESC
                """
            ),
            {"since_24h": now_utc - timedelta(hours=24)},
        )
    ).mappings().all()

    auto_soft_24h = 0
    auto_purge_24h = 0
    manual_review_alerts: list[str] = []
    nightly_reconcile_ran = False
    last_nightly_at: str | None = None
    last_nightly_summary: str | None = None
    for r in rec_rows:
        uk_val = str(r["unit_key"] or "")
        is_virtual_summary = uk_val.startswith("_")
        act = str(r["action"] or "")
        if str(r["operator_id"] or "") == "auto_nightly":
            nightly_reconcile_ran = True
            if last_nightly_at is None and r["created_at"] is not None:
                last_nightly_at = r["created_at"].isoformat()
                last_nightly_summary = str(r["sql_summary"] or "")[:160]
        if act == "auto_partial_failed":
            manual_review_alerts.append(
                str(r["sql_summary"] or "夜间部分表自动对账重试耗尽，需人工复核")[:200]
            )
            continue
        if is_virtual_summary:
            # 跳过 _hourly_summary / _nightly_summary 汇总行，防止与单表日志重复累加 24h 行数
            continue
        if act == "soft_delete":
            auto_soft_24h += int(r["affected_rows"] or 0)
        elif act in ("purge", "auto_purge", "auto_retry_pending"):
            auto_purge_24h += int(r["purged_rows"] or 0)
            if act in ("auto_purge", "auto_retry_pending"):
                auto_soft_24h += int(r["affected_rows"] or 0)
        elif act == "manual_review_required":
            manual_review_alerts.append(f"{title_map.get(uk_val, uk_val)}：{r['sql_summary']}")

    if last_nightly_at is None:
        latest_nightly = (
            await db.execute(
                text(
                    """
                    SELECT created_at, sql_summary
                    FROM sync_ys_reconcile_logs
                    WHERE operator_id = 'auto_nightly'
                    ORDER BY created_at DESC
                    LIMIT 1
                    """
                )
            )
        ).mappings().first()
        if latest_nightly and latest_nightly["created_at"] is not None:
            last_nightly_at = latest_nightly["created_at"].isoformat()
            last_nightly_summary = str(latest_nightly["sql_summary"] or "")[:160]

    pool_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS soft_pool_total,
                    COUNT(*) FILTER (
                        WHERE COALESCE(last_reconciled_at, synced_at) <= :cutoff_7d
                    ) AS purgeable_7d
                FROM sync_ys_records
                WHERE is_mock = false
                  AND (
                    status = 'DELETED'
                    OR sync_status IN ('orphan', 'deleted_remote', 'duplicate')
                  )
                """
            ),
            {"cutoff_7d": now_utc - timedelta(days=7)},
        )
    ).mappings().one()

    manual_reasons: list[str] = []
    if failed_units:
        manual_reasons.append(f"{len(failed_units)} 张表同步失败")
    if stale_over_24h:
        manual_reasons.append(f"{len(stale_over_24h)} 张表超过 24h 未更新")
    if manual_review_alerts:
        manual_reasons.append(f"{len(manual_review_alerts)} 张表触发对账安全熔断需人工复核")

    return {
        "generated_at": now_utc.isoformat(),
        "window_label": window_label,
        "total_active_units": total_active,
        "overnight": {
            "synced_units_count": len(overnight_synced_keys),
            "failed_units_count": len(overnight_failed_keys),
            "missed_units_count": len(overnight_missed),
            "rows_written": overnight_rows_written,
            "total_runs": overnight_runs,
            "missed_units": overnight_missed,
        },
        "freshness": {
            "within_8h": fresh_8h,
            "h8_to_16h": fresh_16h,
            "h16_to_24h": fresh_24h,
            "within_24h": within_24h,
            "over_24h_count": len(stale_over_24h),
            "freshness_24h_pct": freshness_24h_pct,
            "stale_over_24h": stale_over_24h,
            "failed_units": failed_units,
        },
        "reconcile_24h": {
            "nightly_reconcile_ran": nightly_reconcile_ran,
            "last_nightly_at": last_nightly_at,
            "last_nightly_summary": last_nightly_summary,
            "auto_purge_grace_days": 0,
            "soft_deleted_rows": auto_soft_24h,
            "purged_rows": auto_purge_24h,
            "soft_pool_total": int(pool_row["soft_pool_total"] or 0),
            "purgeable_7d": int(pool_row["purgeable_7d"] or 0),
            "manual_review_alerts": manual_review_alerts,
        },
        "needs_manual_action": len(manual_reasons) > 0,
        "manual_action_summary": (
            "；".join(manual_reasons)
            if manual_reasons
            else "全量 34 张活表 24h 内新鲜且夜间自动治理无异常，无需手动操作"
        ),
    }


# [YS_MIRROR_RECONCILE_V1_4_0] 异步对账任务引擎（避免大表预演/清理阻塞 HTTP 请求）
def _serialize_reconcile_job(row: Any) -> dict[str, Any]:
    payload = row["result_payload"]
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = None
    return {
        "id": str(row["id"]),
        "unit_key": str(row["unit_key"]),
        "job_type": str(row["job_type"]),
        "status": str(row["status"]),
        "remote_verify": bool(row["remote_verify"]),
        "purge_days": int(row["purge_days"]) if row["purge_days"] is not None else None,
        "operator_id": row["operator_id"],
        "progress_pct": int(row["progress_pct"] or 0),
        "progress_stage": row["progress_stage"],
        "result_payload": payload if isinstance(payload, dict) else None,
        "error_message": row["error_message"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "started_at": row["started_at"].isoformat() if row["started_at"] else None,
        "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
    }


async def _update_reconcile_job_progress(
    db: AsyncSession,
    job_id: str,
    *,
    status_val: str | None = None,
    progress_pct: int | None = None,
    progress_stage: str | None = None,
    result_payload: dict[str, Any] | None = None,
    error_message: str | None = None,
    started_at: Any = None,
    finished_at: Any = None,
) -> None:
    sets: list[str] = []
    params: dict[str, Any] = {"id": job_id}
    if status_val is not None:
        sets.append("status = :status")
        params["status"] = status_val
    if progress_pct is not None:
        sets.append("progress_pct = :progress_pct")
        params["progress_pct"] = max(0, min(100, int(progress_pct)))
    if progress_stage is not None:
        sets.append("progress_stage = :progress_stage")
        params["progress_stage"] = progress_stage[:128]
    if result_payload is not None:
        sets.append("result_payload = CAST(:result_payload AS jsonb)")
        params["result_payload"] = json.dumps(result_payload, ensure_ascii=False, default=str)
    if error_message is not None:
        sets.append("error_message = :error_message")
        params["error_message"] = error_message[:2000]
    if started_at is not None:
        sets.append("started_at = :started_at")
        params["started_at"] = started_at
    if finished_at is not None:
        sets.append("finished_at = :finished_at")
        params["finished_at"] = finished_at
    if not sets:
        return
    await db.execute(
        text(f"UPDATE sync_ys_reconcile_jobs SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    await db.commit()


async def _run_reconcile_job_bg(
    job_id: str,
    *,
    unit_key: str,
    job_type: str,
    remote_verify: bool,
    categories: list[str] | None,
    purge_days: int | None,
    ids: list[str] | None,
    operator_id: str | None,
) -> None:
    from app.db.database import MainSessionLocal
    from app.services.sync_service import invalidate_watermark_stats_cache

    async with MainSessionLocal() as db:
        try:
            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="running",
                progress_pct=15,
                progress_stage="正在回填业务键并加载锚点上下文...",
                started_at=utc_now_naive(),
            )
            async def _job_progress_cb(pct: int, stage_msg: str) -> None:
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=pct,
                    progress_stage=stage_msg,
                )

            if job_type == "preview":
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=25,
                    progress_stage=(
                        "正在调用远端 API 复核并分类本地镜像..."
                        if remote_verify
                        else "正在扫描本地镜像异常（孤单/重复/隔离池）..."
                    ),
                )
                result = await preview_reconcile(
                    db,
                    unit_key,
                    remote_verify=remote_verify,
                    progress_cb=_job_progress_cb,
                )
            else:
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=30,
                    progress_stage=(
                        "正在执行安全软删隔离并联动刷新统计宽表..."
                        if job_type == "soft"
                        else "正在执行手动物理清理并写入审计日志..."
                    ),
                )
                result = await execute_reconcile(
                    db,
                    unit_key,
                    mode=job_type,
                    categories=categories,
                    purge_days=purge_days,
                    ids=ids,
                    remote_verify=remote_verify,
                    operator_id=operator_id,
                    progress_cb=_job_progress_cb,
                )
                invalidate_watermark_stats_cache()
            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="succeeded",
                progress_pct=100,
                progress_stage="执行完成",
                result_payload=result,
                finished_at=utc_now_naive(),
            )
        except Exception as exc:
            logger.warning("Async reconcile job %s failed", job_id, exc_info=True)
            await db.rollback()
            err_msg = getattr(exc, "detail", None) or str(exc) or "异步对账任务执行失败"
            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="failed",
                progress_pct=100,
                progress_stage="执行失败",
                error_message=str(err_msg),
                finished_at=utc_now_naive(),
            )


async def create_reconcile_job(
    db: AsyncSession,
    unit_key: str,
    *,
    job_type: str = "preview",
    remote_verify: bool = False,
    categories: list[str] | None = None,
    purge_days: int | None = None,
    ids: list[str] | None = None,
    operator_id: str | None = None,
) -> dict[str, Any]:
    meta = get_table_meta(unit_key)
    if not meta.reconcile.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 未启用对账清理规则",
        )
    if job_type not in ("preview", "soft", "purge"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的对账任务类型: {job_type}",
        )
    if job_type == "purge" and not meta.reconcile.allow_purge:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"同步单元 {unit_key} 不允许物理清理",
        )
    job_id = f"rjob-{uuid.uuid4().hex[:24]}"
    now = utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_jobs (
                id, unit_key, job_type, status, remote_verify, purge_days,
                operator_id, progress_pct, progress_stage, created_at
            ) VALUES (
                :id, :unit_key, :job_type, 'queued', :remote_verify, :purge_days,
                :operator_id, 5, '已提交后台队列，等待启动...', :now
            )
            """
        ),
        {
            "id": job_id,
            "unit_key": unit_key,
            "job_type": job_type,
            "remote_verify": bool(remote_verify),
            "purge_days": purge_days,
            "operator_id": operator_id,
            "now": now,
        },
    )
    await db.commit()

    task = asyncio.create_task(
        _run_reconcile_job_bg(
            job_id,
            unit_key=unit_key,
            job_type=job_type,
            remote_verify=bool(remote_verify),
            categories=categories,
            purge_days=purge_days,
            ids=ids,
            operator_id=operator_id,
        )
    )
    _ACTIVE_RECONCILE_TASKS.add(task)
    task.add_done_callback(_ACTIVE_RECONCILE_TASKS.discard)

    row = (
        await db.execute(
            text("SELECT * FROM sync_ys_reconcile_jobs WHERE id = :id"),
            {"id": job_id},
        )
    ).mappings().one()
    return _serialize_reconcile_job(row)


async def get_reconcile_job(db: AsyncSession, job_id: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text("SELECT * FROM sync_ys_reconcile_jobs WHERE id = :id"),
            {"id": job_id},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到对账任务: {job_id}",
        )
    return _serialize_reconcile_job(row)


async def list_reconcile_jobs(
    db: AsyncSession,
    unit_key: str,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM sync_ys_reconcile_jobs
                WHERE unit_key = :unit_key
                ORDER BY created_at DESC
                LIMIT :limit
                """
            ),
            {"unit_key": unit_key, "limit": max(1, min(50, limit))},
        )
    ).mappings().all()
    return [_serialize_reconcile_job(r) for r in rows]


# [YS_MIRROR_RECONCILE_V1_6_0] 白天差异一键批量对账清理工作台（避免逐表 34 次手工点击）
async def _resolve_batch_target_units(
    db: AsyncSession,
    *,
    scope: str,
    unit_keys: list[str] | None,
) -> list[TableSyncMeta]:
    enabled_metas = {
        k: get_table_meta(k)
        for k in UNIT_API_CONFIG_MAP
        if get_table_meta(k).reconcile.enabled
    }
    if scope == "selected":
        wanted = [k for k in (unit_keys or []) if k in enabled_metas]
        target_metas = [enabled_metas[k] for k in dict.fromkeys(wanted)]
    elif scope == "all":
        target_metas = list(enabled_metas.values())
    else:
        # scope == "diff_only"（白天默认）：仅挑选存在本地/远端行数差异、历史重复键或软删隔离待清的表
        wm_diff_keys = set(
            (
                await db.execute(
                    text(
                        """
                        SELECT w.domain
                        FROM sync_ys_watermarks w
                        LEFT JOIN sync_ys_unit_configs uc ON uc.id = w.domain
                        WHERE uc.remote_total IS NOT NULL
                          AND uc.remote_total <> w.record_count
                        """
                    )
                )
            )
            .scalars()
            .all()
        )
        soft_pool_keys = set(
            (
                await db.execute(
                    text(
                        """
                        SELECT DISTINCT unit_key
                        FROM sync_ys_records
                        WHERE is_mock = false
                          AND (
                            status = 'DELETED'
                            OR sync_status IN ('orphan', 'deleted_remote', 'duplicate')
                          )
                        """
                    )
                )
            )
            .scalars()
            .all()
        )
        dup_keys = set(
            (
                await db.execute(
                    text(
                        """
                        SELECT unit_key
                        FROM (
                            SELECT unit_key, biz_key
                            FROM sync_ys_records
                            WHERE is_mock = false
                              AND COALESCE(status, '') <> 'DELETED'
                              AND COALESCE(sync_status, 'active') = 'active'
                              AND biz_key IS NOT NULL
                              AND biz_key <> ''
                            GROUP BY unit_key, biz_key
                            HAVING COUNT(*) > 1
                        ) d
                        GROUP BY unit_key
                        """
                    )
                )
            )
            .scalars()
            .all()
        )
        cand_keys = (wm_diff_keys | soft_pool_keys | dup_keys) & set(enabled_metas)
        target_metas = [enabled_metas[k] for k in cand_keys]

    return sorted(
        target_metas,
        key=lambda m: (_CATEGORY_RECONCILE_ORDER.get(m.sync_category, 5), m.unit_key),
    )


async def _run_batch_reconcile_job_bg(
    job_id: str,
    *,
    scope: str,
    target_units: list[str],
    job_type: str,
    remote_verify: bool,
    purge_days: int,
    operator_id: str | None,
    seed_units: list[dict[str, Any]] | None = None,
) -> None:
    from app.db.database import MainSessionLocal
    from app.services.sync_service import invalidate_watermark_stats_cache
    from app.services.wide_table_refresh_service import refresh_all_wide_tables

    async with MainSessionLocal() as db:
        try:
            total = len(target_units)
            if total == 0:
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    status_val="succeeded",
                    progress_pct=100,
                    progress_stage="当前无可对账差异表，全库口径一致",
                    result_payload={
                        "batch": True,
                        "scope": scope,
                        "job_type": job_type,
                        "remote_verify": remote_verify,
                        "total_units": 0,
                        "anomaly_units_count": 0,
                        "totals": {
                            "orphan": 0,
                            "deleted_remote": 0,
                            "duplicate": 0,
                            "total_anomalies": 0,
                            "soft_deleted_total": 0,
                            "would_freeze_count": 0,
                            "affected_rows": 0,
                            "purged_rows": 0,
                        },
                        "units": [],
                        "message": "当前范围内所有表均无差异或待清理记录，无需操作。",
                    },
                    started_at=utc_now_naive(),
                    finished_at=utc_now_naive(),
                )
                return

            unit_items: list[dict[str, Any]] = []
            tot_orphan = 0
            tot_del_remote = 0
            tot_dup = 0
            tot_soft_pool = 0
            tot_would_freeze = 0
            tot_affected = 0
            tot_purged = 0
            anomaly_units_count = 0
            any_mutated = False
            seeded_keys: set[str] = set()
            for su in seed_units or []:
                suk = str(su.get("unit_key") or "").strip()
                if not suk or su.get("error"):
                    continue
                seeded_keys.add(suk)
                unit_items.append(dict(su))
                c_o = int(su.get("orphan_count") or 0)
                c_r = int(su.get("deleted_remote_count") or 0)
                c_d = int(su.get("duplicate_count") or 0)
                c_p = int(su.get("soft_deleted_total") or 0)
                c_f = int(su.get("would_freeze_count") or 0)
                c_a = int(su.get("affected_rows") or 0)
                c_g = int(su.get("purged_rows") or 0)
                tot_orphan += c_o
                tot_del_remote += c_r
                tot_dup += c_d
                tot_soft_pool += c_p
                tot_would_freeze += c_f
                tot_affected += c_a
                tot_purged += c_g
                if (c_o + c_r + c_d) > 0 or c_p > 0 or c_a > 0 or c_g > 0:
                    anomaly_units_count += 1

            def _build_batch_payload(*, is_partial: bool, message: str) -> dict[str, Any]:
                tot_anomalies_now = tot_orphan + tot_del_remote + tot_dup
                return {
                    "batch": True,
                    "partial": is_partial,
                    "scope": scope,
                    "job_type": job_type,
                    "remote_verify": remote_verify,
                    "target_units": list(target_units),
                    "total_units": total,
                    "completed_units": len(unit_items),
                    "anomaly_units_count": anomaly_units_count,
                    "totals": {
                        "orphan": tot_orphan,
                        "deleted_remote": tot_del_remote,
                        "duplicate": tot_dup,
                        "total_anomalies": tot_anomalies_now,
                        "soft_deleted_total": tot_soft_pool,
                        "would_freeze_count": tot_would_freeze,
                        "affected_rows": tot_affected,
                        "purged_rows": tot_purged,
                    },
                    "units": list(unit_items),
                    "message": message,
                }

            remaining_units = [uk for uk in target_units if uk not in seeded_keys]
            init_pct = 8 + int((len(unit_items) / max(1, total)) * 84)
            init_stage = (
                f"断点续扫：已跳过 {len(unit_items)} 张已完成表，准备继续扫描剩余 {len(remaining_units)} 张表..."
                if unit_items
                else f"准备按拓扑序批量处理 {total} 张业务表..."
            )
            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="running",
                progress_pct=init_pct,
                progress_stage=init_stage,
                result_payload=_build_batch_payload(is_partial=True, message=init_stage),
                started_at=utc_now_naive(),
            )

            per_unit_timeout_sec = 180.0
            for uk in remaining_units:
                idx = len(unit_items) + 1
                meta = get_table_meta(uk)
                title = (meta.title or "").strip() or uk
                base_pct = 8 + int(((idx - 1) / max(1, total)) * 84)
                done_pct = 8 + int((idx / max(1, total)) * 84)
                action_verb = (
                    "预演扫描"
                    if job_type == "preview"
                    else ("软删隔离" if job_type == "soft" else "软删并物理清理")
                )
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=base_pct,
                    progress_stage=f"[{idx}/{total}] 正在{action_verb}：{title} ({uk})...",
                )
                try:
                    if job_type == "preview":
                        prev = await asyncio.wait_for(
                            preview_reconcile(db, uk, remote_verify=remote_verify),
                            timeout=per_unit_timeout_sec,
                        )
                        c_orphan = int(prev["categories"]["orphan"]["count"] or 0)
                        c_remote = int(prev["categories"]["deleted_remote"]["count"] or 0)
                        c_dup = int(prev["categories"]["duplicate"]["count"] or 0)
                        c_total = c_orphan + c_remote + c_dup
                        c_pool = int(prev.get("soft_deleted_total") or 0)
                        c_freeze = int(prev.get("would_freeze_count") or 0)
                        tot_orphan += c_orphan
                        tot_del_remote += c_remote
                        tot_dup += c_dup
                        tot_soft_pool += c_pool
                        tot_would_freeze += c_freeze
                        if c_total > 0 or c_pool > 0:
                            anomaly_units_count += 1
                        unit_items.append(
                            {
                                "unit_key": uk,
                                "title": title,
                                "sync_category": meta.sync_category,
                                "active_rows": int(prev.get("total_active_rows") or 0),
                                "orphan_count": c_orphan,
                                "deleted_remote_count": c_remote,
                                "duplicate_count": c_dup,
                                "total_anomalies": c_total,
                                "soft_deleted_total": c_pool,
                                "would_freeze_count": c_freeze,
                                "affected_rows": 0,
                                "purged_rows": 0,
                                "remote_status": str(
                                    (prev.get("remote_check") or {}).get("status") or "skipped"
                                ),
                                "error": None,
                            }
                        )
                    elif job_type == "soft":
                        res_soft = await asyncio.wait_for(
                            execute_reconcile(
                                db,
                                uk,
                                mode="soft",
                                remote_verify=remote_verify,
                                operator_id=operator_id,
                                refresh_wide_tables=False,
                            ),
                            timeout=per_unit_timeout_sec,
                        )
                        cc = res_soft.get("category_counts") or {}
                        c_orphan = int(cc.get("orphan") or 0)
                        c_remote = int(cc.get("deleted_remote") or 0)
                        c_dup = int(cc.get("duplicate") or 0)
                        aff = int(res_soft.get("affected_rows") or 0)
                        tot_orphan += c_orphan
                        tot_del_remote += c_remote
                        tot_dup += c_dup
                        tot_affected += aff
                        if aff > 0:
                            anomaly_units_count += 1
                            any_mutated = True
                        unit_items.append(
                            {
                                "unit_key": uk,
                                "title": title,
                                "sync_category": meta.sync_category,
                                "active_rows": 0,
                                "orphan_count": c_orphan,
                                "deleted_remote_count": c_remote,
                                "duplicate_count": c_dup,
                                "total_anomalies": c_orphan + c_remote + c_dup,
                                "soft_deleted_total": aff,
                                "would_freeze_count": int(res_soft.get("frozen_count") or 0),
                                "affected_rows": aff,
                                "purged_rows": 0,
                                "remote_status": str(
                                    (res_soft.get("remote_check") or {}).get("status") or "skipped"
                                ),
                                "error": None,
                            }
                        )
                    else:
                        # job_type == "purge": 一键先软删隔离新异常、再立即按 purge_days(默认 0) 物理清理
                        res_soft = await asyncio.wait_for(
                            execute_reconcile(
                                db,
                                uk,
                                mode="soft",
                                remote_verify=remote_verify,
                                operator_id=operator_id,
                                refresh_wide_tables=False,
                            ),
                            timeout=per_unit_timeout_sec,
                        )
                        res_purge = await asyncio.wait_for(
                            execute_reconcile(
                                db,
                                uk,
                                mode="purge",
                                purge_days=max(0, purge_days),
                                remote_verify=False,
                                operator_id=operator_id,
                                refresh_wide_tables=False,
                            ),
                            timeout=per_unit_timeout_sec,
                        )
                        cc = res_soft.get("category_counts") or {}
                        c_orphan = int(cc.get("orphan") or 0)
                        c_remote = int(cc.get("deleted_remote") or 0)
                        c_dup = int(cc.get("duplicate") or 0)
                        aff = int(res_soft.get("affected_rows") or 0)
                        prg = int(res_purge.get("purged_rows") or 0)
                        tot_orphan += c_orphan
                        tot_del_remote += c_remote
                        tot_dup += c_dup
                        tot_affected += aff
                        tot_purged += prg
                        if aff > 0 or prg > 0:
                            anomaly_units_count += 1
                            any_mutated = True
                        unit_items.append(
                            {
                                "unit_key": uk,
                                "title": title,
                                "sync_category": meta.sync_category,
                                "active_rows": 0,
                                "orphan_count": c_orphan,
                                "deleted_remote_count": c_remote,
                                "duplicate_count": c_dup,
                                "total_anomalies": c_orphan + c_remote + c_dup,
                                "soft_deleted_total": 0,
                                "would_freeze_count": int(res_soft.get("frozen_count") or 0),
                                "affected_rows": aff,
                                "purged_rows": prg,
                                "remote_status": str(
                                    (res_soft.get("remote_check") or {}).get("status") or "skipped"
                                ),
                                "error": None,
                            }
                        )
                except TimeoutError:
                    await db.rollback()
                    err_text = f"单表{action_verb}超时（>{int(per_unit_timeout_sec)}s），已跳过并继续其余表"
                    logger.warning("Batch reconcile unit %s timed out", uk)
                    unit_items.append(
                        {
                            "unit_key": uk,
                            "title": title,
                            "sync_category": meta.sync_category,
                            "active_rows": 0,
                            "orphan_count": 0,
                            "deleted_remote_count": 0,
                            "duplicate_count": 0,
                            "total_anomalies": 0,
                            "soft_deleted_total": 0,
                            "would_freeze_count": 0,
                            "affected_rows": 0,
                            "purged_rows": 0,
                            "remote_status": "error",
                            "error": err_text,
                        }
                    )
                except Exception as unit_exc:
                    await db.rollback()
                    err_text = _sanitize_error_text(getattr(unit_exc, "detail", None) or unit_exc)
                    logger.warning(
                        "Batch reconcile unit %s failed: %s", uk, err_text, exc_info=True
                    )
                    unit_items.append(
                        {
                            "unit_key": uk,
                            "title": title,
                            "sync_category": meta.sync_category,
                            "active_rows": 0,
                            "orphan_count": 0,
                            "deleted_remote_count": 0,
                            "duplicate_count": 0,
                            "total_anomalies": 0,
                            "soft_deleted_total": 0,
                            "would_freeze_count": 0,
                            "affected_rows": 0,
                            "purged_rows": 0,
                            "remote_status": "error",
                            "error": err_text,
                        }
                    )
                # 每完成 1 张表立即落盘中间结果，断网、重启或异常中断后可直接从断点续扫剩余表
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=done_pct,
                    progress_stage=f"[{idx}/{total}] 已完成：{title} ({uk})",
                    result_payload=_build_batch_payload(
                        is_partial=True,
                        message=f"正在后台批量{action_verb}：已完成 {idx}/{total} 张表...",
                    ),
                )
                if remote_verify and idx < total:
                    await asyncio.sleep(1.0)

            if any_mutated:
                await _update_reconcile_job_progress(
                    db,
                    job_id,
                    progress_pct=95,
                    progress_stage="正在统一刷新 4 张经营与物料统计宽表...",
                )
                try:
                    await refresh_all_wide_tables(db)
                except Exception:
                    logger.warning("批量对账后联动刷新统计宽表失败", exc_info=True)
                invalidate_watermark_stats_cache()

            tot_anomalies = tot_orphan + tot_del_remote + tot_dup
            if job_type == "preview":
                msg = (
                    f"批量预演完成：共扫描 {total} 张表，其中 {anomaly_units_count} 张表检出待处理项"
                    f"（新增异常 {tot_anomalies} 条 + 已在隔离池 {tot_soft_pool} 条）。"
                )
            elif job_type == "soft":
                msg = (
                    f"批量软删隔离完成：共处理 {total} 张表，新增软删隔离 {tot_affected} 条，"
                    "已 0 秒退出所有业务看板与统计宽表。"
                )
            else:
                msg = (
                    f"批量对账物理清理完成：共处理 {total} 张表，本次软删隔离 {tot_affected} 条、"
                    f"彻底物理删除 {tot_purged} 条，统计宽表与水位计数已全部对齐。"
                )

            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="succeeded",
                progress_pct=100,
                progress_stage="批量执行完成",
                result_payload={
                    "batch": True,
                    "partial": False,
                    "scope": scope,
                    "job_type": job_type,
                    "remote_verify": remote_verify,
                    "target_units": list(target_units),
                    "completed_units": len(unit_items),
                    "total_units": total,
                    "anomaly_units_count": anomaly_units_count,
                    "totals": {
                        "orphan": tot_orphan,
                        "deleted_remote": tot_del_remote,
                        "duplicate": tot_dup,
                        "total_anomalies": tot_anomalies,
                        "soft_deleted_total": tot_soft_pool,
                        "would_freeze_count": tot_would_freeze,
                        "affected_rows": tot_affected,
                        "purged_rows": tot_purged,
                    },
                    "units": unit_items,
                    "message": msg,
                },
                finished_at=utc_now_naive(),
            )
        except Exception as exc:
            logger.warning("Async batch reconcile job %s failed", job_id, exc_info=True)
            await db.rollback()
            err_msg = _sanitize_error_text(
                getattr(exc, "detail", None) or exc or "批量异步对账任务执行失败",
                max_len=2000,
            )
            await _update_reconcile_job_progress(
                db,
                job_id,
                status_val="failed",
                progress_pct=100,
                progress_stage="执行失败",
                error_message=err_msg,
                finished_at=utc_now_naive(),
            )


async def get_latest_batch_reconcile_job(
    db: AsyncSession,
    *,
    max_age_minutes: int = 60,
) -> dict[str, Any] | None:
    """获取最近一次可续接/可断点续扫/可复用的批量对账任务：
    1. 优先返回 30 分钟内仍处于 queued / running 的 _batch 任务（前端直接续接进度，不重复起新任务）；
    2. 否则返回 max_age_minutes 分钟内最近一条已结束的 preview 任务（succeeded 可 0 秒复用，failed 且含已扫断点可直接断点续扫）。
    """
    now = utc_now_naive()
    active_cutoff = now - timedelta(minutes=30)
    active_row = (
        await db.execute(
            text(
                """
                SELECT *
                FROM sync_ys_reconcile_jobs
                WHERE unit_key = '_batch'
                  AND status IN ('queued', 'running')
                  AND created_at >= :active_cutoff
                ORDER BY created_at DESC
                LIMIT 1
                """
            ),
            {"active_cutoff": active_cutoff},
        )
    ).mappings().first()
    if active_row is not None:
        return _serialize_reconcile_job(active_row)

    cache_cutoff = now - timedelta(minutes=max(5, min(1440, int(max_age_minutes))))
    recent_row = (
        await db.execute(
            text(
                """
                SELECT *
                FROM sync_ys_reconcile_jobs
                WHERE unit_key = '_batch'
                  AND job_type = 'preview'
                  AND status IN ('succeeded', 'failed')
                  AND result_payload IS NOT NULL
                  AND COALESCE(finished_at, created_at) >= :cache_cutoff
                ORDER BY COALESCE(finished_at, created_at) DESC
                LIMIT 1
                """
            ),
            {"cache_cutoff": cache_cutoff},
        )
    ).mappings().first()
    if recent_row is not None:
        return _serialize_reconcile_job(recent_row)
    return None


async def create_batch_reconcile_job(
    db: AsyncSession,
    *,
    scope: str = "diff_only",
    unit_keys: list[str] | None = None,
    job_type: str = "preview",
    remote_verify: bool = True,
    purge_days: int = 0,
    force_new: bool = False,
    resume_from_job_id: str | None = None,
    operator_id: str | None = None,
) -> dict[str, Any]:
    if scope not in ("diff_only", "all", "selected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的批量对账范围: {scope}",
        )
    if job_type not in ("preview", "soft", "purge"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的批量对账类型: {job_type}",
        )
    if scope == "selected" and not unit_keys and not resume_from_job_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="选择『按勾选表对账』时请至少勾选 1 张业务表",
        )

    # 单飞防重：默认若已有 30 分钟内在跑的同类型批量任务，直接复用避免重复压垮连接池与 QPS
    if not force_new and not resume_from_job_id:
        active_cutoff = utc_now_naive() - timedelta(minutes=30)
        existing_running = (
            await db.execute(
                text(
                    """
                    SELECT *
                    FROM sync_ys_reconcile_jobs
                    WHERE unit_key = '_batch'
                      AND job_type = :job_type
                      AND status IN ('queued', 'running')
                      AND created_at >= :active_cutoff
                    ORDER BY created_at DESC
                    LIMIT 1
                    """
                ),
                {"job_type": job_type, "active_cutoff": active_cutoff},
            )
        ).mappings().first()
        if existing_running is not None:
            return _serialize_reconcile_job(existing_running)

    seed_units: list[dict[str, Any]] = []
    target_keys: list[str] = []
    if resume_from_job_id:
        prev_row = (
            await db.execute(
                text("SELECT * FROM sync_ys_reconcile_jobs WHERE id = :id"),
                {"id": resume_from_job_id},
            )
        ).mappings().first()
        if prev_row is not None:
            prev_payload = prev_row.get("result_payload") or {}
            if isinstance(prev_payload, dict):
                prev_scope = prev_payload.get("scope")
                if prev_scope in ("diff_only", "all", "selected"):
                    scope = str(prev_scope)
                prev_targets = prev_payload.get("target_units")
                if isinstance(prev_targets, list) and prev_targets:
                    target_keys = [str(k) for k in prev_targets if str(k) in UNIT_API_CONFIG_MAP]
                prev_units = prev_payload.get("units")
                if isinstance(prev_units, list):
                    for u in prev_units:
                        if isinstance(u, dict) and u.get("unit_key") and not u.get("error"):
                            seed_units.append(u)

    if not target_keys:
        target_metas = await _resolve_batch_target_units(
            db, scope=scope, unit_keys=unit_keys
        )
        target_keys = [m.unit_key for m in target_metas]

    done_seed_cnt = len({str(u.get('unit_key')) for u in seed_units if u.get('unit_key') in target_keys})
    remain_cnt = max(0, len(target_keys) - done_seed_cnt)
    job_id = f"rjob-{uuid.uuid4().hex[:24]}"
    now = utc_now_naive()
    queue_stage = (
        f"断点续扫入队：已继承 {done_seed_cnt} 张已完成表，仅扫描剩余 {remain_cnt} 张表..."
        if done_seed_cnt > 0
        else f"已提交批量对账队列（共 {len(target_keys)} 张表）..."
    )
    await db.execute(
        text(
            """
            INSERT INTO sync_ys_reconcile_jobs (
                id, unit_key, job_type, status, remote_verify, purge_days,
                operator_id, progress_pct, progress_stage, created_at
            ) VALUES (
                :id, '_batch', :job_type, 'queued', :remote_verify, :purge_days,
                :operator_id, 5, :stage, :now
            )
            """
        ),
        {
            "id": job_id,
            "job_type": job_type,
            "remote_verify": bool(remote_verify),
            "purge_days": max(0, int(purge_days)),
            "operator_id": operator_id,
            "stage": queue_stage,
            "now": now,
        },
    )
    await db.commit()

    task = asyncio.create_task(
        _run_batch_reconcile_job_bg(
            job_id,
            scope=scope,
            target_units=target_keys,
            job_type=job_type,
            remote_verify=bool(remote_verify),
            purge_days=max(0, int(purge_days)),
            operator_id=operator_id,
            seed_units=seed_units,
        )
    )
    _ACTIVE_RECONCILE_TASKS.add(task)
    task.add_done_callback(_ACTIVE_RECONCILE_TASKS.discard)

    row = (
        await db.execute(
            text("SELECT * FROM sync_ys_reconcile_jobs WHERE id = :id"),
            {"id": job_id},
        )
    ).mappings().one()
    return _serialize_reconcile_job(row)
