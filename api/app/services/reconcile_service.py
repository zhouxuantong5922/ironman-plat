"""按 Table Sync Registry 配置执行同步治理：锚点对账、冻结、软删隔离与物理清理。"""

from __future__ import annotations

import hashlib
import json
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
    ensure_keys_backfilled,
    extract_key_from_payload,
    get_table_meta,
    parse_json_payload,
)
from app.sync.ys_sync import (
    UNIT_API_CONFIG_MAP,
    AsyncQpsLimiter,
    YonSuiteTokenManager,
    redact_sensitive,
    request_with_retry,
    utc_now_naive,
)

_SAMPLE_LIMIT = 20
_REMOTE_KEY_CACHE: dict[str, tuple[float, set[str]]] = {}
_REMOTE_KEY_CACHE_TTL_SECONDS = 300.0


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

    rows = (
        await db.execute(
            text(
                """
                SELECT id, row_uid, doc_id, line_id, doc_code, material_code, material_name,
                       project_code, pubts, synced_at, biz_key, anchor_key, sync_status, is_frozen
                FROM sync_ys_records
                WHERE unit_key = :unit_key
                  AND is_mock = false
                  AND COALESCE(status, '') <> 'DELETED'
                  AND COALESCE(sync_status, 'active') = 'active'
                  AND is_frozen = false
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

    for row in rows:
        anchor_key = str(row["anchor_key"] or "")
        if has_freeze and anchor_key and anchor_key in terminal_keys:
            would_freeze_ids.append(str(row["id"]))
            continue
        if not anchor_key or anchor_key not in anchor_keys:
            categories["orphan"].append(_row_sample(row))
            category_ids["orphan"].append(str(row["id"]))
            continue
        if remote_keys is not None:
            biz_key = str(row["biz_key"] or "")
            if not biz_key or biz_key not in remote_keys:
                categories["deleted_remote"].append(_row_sample(row))
                category_ids["deleted_remote"].append(str(row["id"]))
                continue
        remaining.append(row)

    # 历史重复：按业务唯一键分组，保留最新 pubts/synced_at/id 的一行，其余标记 duplicate
    grouped: dict[str, list[Any]] = defaultdict(list)
    for row in remaining:
        biz_key = str(row["biz_key"] or "")
        if not biz_key:
            continue
        grouped[biz_key].append(row)
    for group_rows in grouped.values():
        if len(group_rows) <= 1:
            continue
        ordered = sorted(
            group_rows,
            key=lambda r: (
                str(r["pubts"] or ""),
                str(r["synced_at"] or ""),
                str(r["id"] or ""),
            ),
            reverse=True,
        )
        for dup in ordered[1:]:
            categories["duplicate"].append(_row_sample(dup))
            category_ids["duplicate"].append(str(dup["id"]))

    would_freeze_id_set = set(would_freeze_ids)
    return {
        "meta": meta,
        "total_candidates": len(rows),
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
    qps = max(1, int(settings.YS_SYNC_QPS_LIMIT or 1))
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


async def preview_reconcile(
    db: AsyncSession,
    unit_key: str,
    *,
    remote_verify: bool = True,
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
    remote_product_ids: list[str] = []
    if remote_verify and meta.reconcile.enabled:
        remote_product_ids = await _remote_check_product_ids(db, unit_key, meta, anchor_ctx)
        if (settings.YS_SYNC_MODE or "mock").lower() != "live":
            remote_status = "skipped_non_live"
        elif not remote_product_ids:
            remote_status = "skipped_no_anchor"
        else:
            remote_keys = await _fetch_remote_keys_for_anchors(
                unit_key, meta, remote_product_ids
            )
            remote_status = "completed"

    classified = await _classify_unit_rows(db, unit_key, remote_keys=remote_keys)
    categories_payload: dict[str, Any] = {}
    for cat in ("orphan", "deleted_remote", "duplicate"):
        samples = classified["categories"][cat]
        categories_payload[cat] = {
            "count": len(classified["category_ids"][cat]),
            "samples": samples[:_SAMPLE_LIMIT],
        }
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
        "remote_check": {
            "status": remote_status,
            "remote_key_count": len(remote_keys) if remote_keys is not None else None,
            "anchor_product_count": len(remote_product_ids),
        },
        "message": (
            f"预演完成（未修改数据）：无锚点孤单 {categories_payload['orphan']['count']} 条，"
            f"远端已删单 {categories_payload['deleted_remote']['count']} 条，"
            f"历史重复 {categories_payload['duplicate']['count']} 条，"
            f"可冻结 {len(classified['would_freeze_ids'])} 条"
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

    if fc.type == "self_terminal":
        is_terminal = _terminal_matcher(meta)
        if is_terminal is None:
            return 0
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, raw_payload, pubts, synced_at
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
    res = await db.execute(
        text(
            """
            UPDATE sync_ys_records
            SET is_frozen = true,
                frozen_at = COALESCE(frozen_at, :now),
                last_reconciled_at = :now
            WHERE unit_key = :unit_key
              AND anchor_key = ANY(:anchors)
              AND is_frozen = false
              AND COALESCE(sync_status, 'active') = 'active'
              AND COALESCE(synced_at, :now) <= :cutoff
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
    if remote_verify and "deleted_remote" in requested_categories:
        anchor_ctx = await _load_anchor_context(db, meta)
        remote_product_ids = await _remote_check_product_ids(db, unit_key, meta, anchor_ctx)
        if (settings.YS_SYNC_MODE or "mock").lower() != "live":
            remote_status = "skipped_non_live"
        elif not remote_product_ids:
            remote_status = "skipped_no_anchor"
        else:
            remote_keys = await _fetch_remote_keys_for_anchors(
                unit_key, meta, remote_product_ids
            )
            remote_status = "completed"

    classified = await _classify_unit_rows(db, unit_key, remote_keys=remote_keys)
    now = utc_now_naive()
    category_ids = classified["category_ids"]
    counts: dict[str, int] = {}
    affected_rows = 0
    sampled_rows: list[dict[str, Any]] = []

    if mode == "soft":
        for cat in requested_categories:
            cat_ids = category_ids.get(cat) or []
            if not cat_ids:
                counts[cat] = 0
                continue
            res = await db.execute(
                text(
                    """
                    UPDATE sync_ys_records
                    SET sync_status = :cat,
                        last_reconciled_at = :now
                    WHERE unit_key = :unit_key
                      AND id = ANY(:ids)
                      AND COALESCE(sync_status, 'active') = 'active'
                      AND is_frozen = false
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
                        sync_status = ANY(:statuses)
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
                "AND (sync_status IN ('orphan','deleted_remote','duplicate') "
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
                      AND sync_status = ANY(:statuses)
                      AND last_reconciled_at IS NOT NULL
                      AND last_reconciled_at <= :cutoff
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
                f"AND sync_status IN ('orphan','deleted_remote','duplicate') "
                f"AND last_reconciled_at <= NOW() - INTERVAL '{days} days'"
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
    message = (
        f"[reconcile] {unit_key} {action} 完成：冻结 {frozen_count} 条，"
        + "，".join(f"{k} {counts.get(k, 0)} 条" for k in requested_categories)
        + (f"，物理清理 {purged_rows} 条" if mode == "purge" else "")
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
            "remote_key_count": len(remote_keys) if remote_keys is not None else None,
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
