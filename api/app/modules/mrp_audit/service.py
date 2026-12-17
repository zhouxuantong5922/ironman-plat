"""MRP 数据门禁巡检编排服务：并发锁、快照 Diff、异常收敛、统计与导出。"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import math
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.database import main_engine
from app.modules.mrp_audit.adapters.base import SourceDataset
from app.modules.mrp_audit.adapters.ys_adapter import get_provider
from app.modules.mrp_audit.config import (
    get_cron_times,
    get_exempt_categories,
    get_exempt_material_codes,
    get_project_code_regex,
)
from app.modules.mrp_audit.notifier import EmailNotifier
from app.modules.mrp_audit.rules import AuditContext, AuditFinding, registry
from app.modules.mrp_audit.rules.bom_diff import (
    BomDiffEvent,
    compute_bom_diff,
    group_active_boms,
    select_canonical_bom,
)

logger = logging.getLogger("ironman.mrp_audit.service")
CST = ZoneInfo("Asia/Shanghai")
ADVISORY_LOCK_KEY = 74210011

_PROCESS_LOCK = asyncio.Lock()

RULE_LABELS = {
    "MISSING_BOM": "无有效BOM",
    "CODE_MISMATCH": "编码错位",
    "BOM_DIFF": "BOM变更Diff",
    "SUPPLY_DEMAND_GATE": "供需与僵尸单门禁",
}
SEVERITY_LABELS = {"CRITICAL": "高危", "WARNING": "警告", "INFO": "提示"}
ACK_LABELS = {
    "OPEN": "待处理",
    "ACKNOWLEDGED": "已确认",
    "IGNORED_WHITELIST": "白名单忽略",
    "RESOLVED": "已修复",
}
DOC_TYPE_LABELS = {
    "SALES_ORDER": "销售订单",
    "PLANNED_INDEPENDENT_DEMAND": "计划独立需求",
    "BOM": "生产BOM",
    "PURCHASE_REQUISITION": "请购单",
    "PURCHASE_ORDER": "采购订单",
    "PRODUCTION_ORDER": "生产订单",
    "SUBCONTRACT_ORDER": "委外订单",
}
SEVERITY_RANK = {"CRITICAL": 3, "WARNING": 2, "INFO": 1}


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:24]}"


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _decode_json(value: Any, fallback: Any) -> Any:
    if value is None:
        return fallback
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        if not value.strip():
            return fallback
        try:
            return json.loads(value)
        except ValueError:
            return fallback
    return fallback


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def is_audit_running() -> bool:
    return _PROCESS_LOCK.locked()


# ==================== BOM Snapshot & Diff ====================


async def _load_latest_snapshots(db: AsyncSession) -> dict[str, dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, parent_material_code, bom_version, ys_modified_at,
                       content_hash, components_json, captured_run_id, created_at
                FROM mrp_audit_bom_snapshots
                WHERE is_latest = true
                ORDER BY created_at DESC
                """
            )
        )
    ).mappings().all()
    result: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = str(r["parent_material_code"]).strip().upper()
        if key in result:
            continue
        item = dict(r)
        item["components_json"] = _decode_json(r["components_json"], [])
        result[key] = item
    return result


async def _sync_bom_snapshots(
    db: AsyncSession,
    dataset: SourceDataset,
    *,
    now: datetime,
    run_id: str,
) -> tuple[list[BomDiffEvent], dict[str, int]]:
    latest_map = await _load_latest_snapshots(db)
    active_grouped = group_active_boms(dataset.boms, now)
    events: list[BomDiffEvent] = []
    stats = {"baseline": 0, "changed": 0, "unchanged": 0, "active_parents": 0}

    for parent_key in sorted(active_grouped.keys()):
        canonical = select_canonical_bom(active_grouped[parent_key], now)
        if canonical is None:
            continue
        stats["active_parents"] += 1
        parent_code = canonical.parent_code.strip()
        parent_upper = parent_code.upper()
        content_hash = canonical.content_hash()
        storage_components = canonical.storage_components()
        prev = latest_map.get(parent_upper)

        if prev is None:
            await db.execute(
                text(
                    """
                    INSERT INTO mrp_audit_bom_snapshots (
                        id, parent_material_code, bom_version, ys_modified_at,
                        content_hash, components_json, is_latest, captured_run_id, created_at
                    ) VALUES (
                        :id, :parent, :version, :modified_at,
                        :hash, CAST(:components AS jsonb), true, :run_id, :now
                    )
                    """
                ),
                {
                    "id": _new_id("mrpsnap"),
                    "parent": parent_code,
                    "version": canonical.version,
                    "modified_at": canonical.modified_at,
                    "hash": content_hash,
                    "components": _json_dumps(storage_components),
                    "run_id": run_id,
                    "now": now,
                },
            )
            stats["baseline"] += 1
            continue

        if str(prev["content_hash"]) == content_hash:
            stats["unchanged"] += 1
            continue

        old_components = prev["components_json"] if isinstance(prev["components_json"], list) else []
        diff = compute_bom_diff(old_components, storage_components)
        if int((diff.get("counts") or {}).get("total") or 0) == 0:
            stats["unchanged"] += 1
            continue

        await db.execute(
            text(
                """
                UPDATE mrp_audit_bom_snapshots
                SET is_latest = false
                WHERE parent_material_code = :parent AND is_latest = true
                """
            ),
            {"parent": prev["parent_material_code"]},
        )
        await db.execute(
            text(
                """
                INSERT INTO mrp_audit_bom_snapshots (
                    id, parent_material_code, bom_version, ys_modified_at,
                    content_hash, components_json, is_latest, captured_run_id, created_at
                ) VALUES (
                    :id, :parent, :version, :modified_at,
                    :hash, CAST(:components AS jsonb), true, :run_id, :now
                )
                """
            ),
            {
                "id": _new_id("mrpsnap"),
                "parent": parent_code,
                "version": canonical.version,
                "modified_at": canonical.modified_at,
                "hash": content_hash,
                "components": _json_dumps(storage_components),
                "run_id": run_id,
                "now": now,
            },
        )
        events.append(
            BomDiffEvent(
                parent_code=parent_code,
                parent_name=canonical.parent_name,
                old_version=str(prev["bom_version"] or ""),
                new_version=canonical.version,
                old_hash=str(prev["content_hash"]),
                new_hash=content_hash,
                old_components=old_components,
                new_components=storage_components,
                old_modified_at=_iso(prev["ys_modified_at"]),
                new_modified_at=_iso(canonical.modified_at),
                diff=diff,
            )
        )
        stats["changed"] += 1
    return events, stats


# ==================== Rule Engine & Issue Persistence ====================


def _dedupe_findings(findings: list[AuditFinding]) -> list[AuditFinding]:
    best: dict[str, AuditFinding] = {}
    for f in findings:
        prev = best.get(f.fingerprint)
        if prev is None or SEVERITY_RANK.get(f.severity, 0) > SEVERITY_RANK.get(
            prev.severity, 0
        ):
            best[f.fingerprint] = f
    ordered = sorted(
        best.values(),
        key=lambda x: (
            -SEVERITY_RANK.get(x.severity, 0),
            x.rule_code,
            x.doc_no or "",
            x.material_code or "",
        ),
    )
    return ordered


async def _load_inherited_ack_statuses(
    db: AsyncSession, current_run_id: str
) -> dict[str, dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (i.fingerprint)
                       i.fingerprint, i.ack_status, i.ack_by, i.ack_note, i.ack_at
                FROM mrp_audit_issues i
                JOIN mrp_audit_runs r ON r.id = i.run_id
                WHERE i.run_id <> :run_id
                ORDER BY i.fingerprint, r.started_at DESC, i.created_at DESC
                """
            ),
            {"run_id": current_run_id},
        )
    ).mappings().all()
    inherited: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r["ack_status"] in ("ACKNOWLEDGED", "IGNORED_WHITELIST"):
            inherited[str(r["fingerprint"])] = dict(r)
    return inherited


async def _resolve_previous_open_issues(
    db: AsyncSession,
    *,
    current_run_id: str,
    current_fingerprints: set[str],
    now: datetime,
) -> int:
    prev_row = (
        await db.execute(
            text(
                """
                SELECT id FROM mrp_audit_runs
                WHERE id <> :run_id AND status IN ('SUCCESS', 'PARTIAL_FAILED')
                ORDER BY started_at DESC LIMIT 1
                """
            ),
            {"run_id": current_run_id},
        )
    ).mappings().first()
    if prev_row is None:
        return 0
    prev_id = str(prev_row["id"])
    rows = (
        await db.execute(
            text(
                """
                SELECT id, fingerprint FROM mrp_audit_issues
                WHERE run_id = :prev_id AND ack_status = 'OPEN'
                """
            ),
            {"prev_id": prev_id},
        )
    ).mappings().all()
    to_resolve = [str(r["id"]) for r in rows if str(r["fingerprint"]) not in current_fingerprints]
    if not to_resolve:
        return 0
    stmt = text(
        """
        UPDATE mrp_audit_issues
        SET ack_status = 'RESOLVED',
            ack_by = COALESCE(NULLIF(ack_by, ''), 'SYSTEM'),
            ack_note = COALESCE(NULLIF(ack_note, ''), '后续巡检未再检出，自动关闭'),
            ack_at = :now
        WHERE id IN :ids
        """
    ).bindparams(bindparam("ids", expanding=True))
    await db.execute(stmt, {"ids": to_resolve, "now": now})
    return len(to_resolve)


def _build_summary(
    issues: list[dict[str, Any]],
    *,
    snapshot_stats: dict[str, int],
    rule_errors: list[dict[str, str]],
    resolved_previous_count: int,
) -> dict[str, Any]:
    non_ignored = [i for i in issues if i["ack_status"] != "IGNORED_WHITELIST"]
    missing = [i for i in non_ignored if i["rule_code"] == "MISSING_BOM"]
    mismatch = [i for i in non_ignored if i["rule_code"] == "CODE_MISMATCH"]
    bom_diff = [i for i in non_ignored if i["rule_code"] == "BOM_DIFF"]

    dept_counter: Counter[str] = Counter()
    owner_counter: Counter[str] = Counter()
    source_counter: Counter[str] = Counter()
    for item in missing:
        detail = item.get("detail_json") or {}
        dept = str(detail.get("department") or "未分配部门")
        owner = str(detail.get("owner_name") or "未分配")
        source = str(detail.get("source_label") or item["doc_type"])
        dept_counter[dept] += 1
        owner_counter[owner] += 1
        source_counter[source] += 1

    return {
        "missing_bom": {
            "count": len(missing),
            "critical": sum(1 for i in missing if i["severity"] == "CRITICAL"),
            "warning": sum(1 for i in missing if i["severity"] == "WARNING"),
            "doc_count": len({str(i["doc_no"]) for i in missing if i["doc_no"]}),
            "total_qty": round(sum(float(i["qty"] or 0.0) for i in missing), 4),
            "by_department": dict(dept_counter.most_common()),
            "by_owner": dict(owner_counter.most_common()),
            "by_source": dict(source_counter),
        },
        "code_mismatch": {
            "count": len(mismatch),
            "critical": sum(1 for i in mismatch if i["severity"] == "CRITICAL"),
            "warning": sum(1 for i in mismatch if i["severity"] == "WARNING"),
        },
        "bom_diff": {
            "count": len(bom_diff),
            "critical": sum(1 for i in bom_diff if i["severity"] == "CRITICAL"),
            "info": sum(1 for i in bom_diff if i["severity"] == "INFO"),
            "baseline_count": snapshot_stats.get("baseline", 0),
            "changed_count": snapshot_stats.get("changed", 0),
            "unchanged_count": snapshot_stats.get("unchanged", 0),
            "active_parents": snapshot_stats.get("active_parents", 0),
        },
        "bom_snapshots": snapshot_stats,
        "totals": {
            "total": len(non_ignored),
            "open": sum(1 for i in non_ignored if i["ack_status"] == "OPEN"),
            "acknowledged": sum(1 for i in non_ignored if i["ack_status"] == "ACKNOWLEDGED"),
            "ignored_whitelist": sum(
                1 for i in issues if i["ack_status"] == "IGNORED_WHITELIST"
            ),
            "critical": sum(1 for i in non_ignored if i["severity"] == "CRITICAL"),
            "warning": sum(1 for i in non_ignored if i["severity"] == "WARNING"),
            "info": sum(1 for i in non_ignored if i["severity"] == "INFO"),
            "resolved_previous": resolved_previous_count,
        },
        "rule_errors": rule_errors,
    }


async def _evaluate_rules(ctx: AuditContext) -> tuple[list[AuditFinding], list[dict[str, str]]]:
    findings: list[AuditFinding] = []
    errors: list[dict[str, str]] = []
    for rule in registry.rules():
        try:
            findings.extend(rule.evaluate(ctx))
        except Exception as exc:
            logger.exception("mrp audit rule %s failed", rule.rule_code)
            errors.append({"rule_code": rule.rule_code, "error": str(exc)[:500]})
    return findings, errors


async def run_audit(
    db: AsyncSession,
    *,
    trigger_type: str = "MANUAL",
    provider: Any | None = None,
    actor: str | None = None,
) -> dict[str, Any]:
    """执行一次只读巡检（进程锁 + PostgreSQL Advisory Lock 防并发）。"""
    if _PROCESS_LOCK.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MRP 巡检任务正在运行中，请稍后重试",
        )
    await _PROCESS_LOCK.acquire()
    lock_conn = None
    db_locked = False
    run_id = _new_id("mrpRun")
    run_no = f"MRP-{datetime.now(CST).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    started_at = _now()
    try:
        lock_conn = await main_engine.connect()
        got_lock = (
            await lock_conn.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
            )
        ).scalar()
        await lock_conn.commit()
        if not got_lock:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="MRP 巡检任务正在其他进程运行中，请稍后重试",
            )
        db_locked = True

        await db.execute(
            text(
                """
                INSERT INTO mrp_audit_runs (
                    id, run_no, trigger_type, status, started_at, summary_json
                ) VALUES (
                    :id, :run_no, :trigger_type, 'RUNNING', :started_at, CAST(:summary AS jsonb)
                )
                """
            ),
            {
                "id": run_id,
                "run_no": run_no,
                "trigger_type": trigger_type,
                "started_at": started_at,
                "summary": _json_dumps({"actor": actor} if actor else {}),
            },
        )
        await db.commit()

        try:
            data_provider = provider or get_provider()
            dataset = await data_provider.load_dataset(db)
            now = _now()
            diff_events, snapshot_stats = await _sync_bom_snapshots(
                db, dataset, now=now, run_id=run_id
            )
            ctx = AuditContext(
                dataset=dataset,
                now=now,
                diff_events=diff_events,
                project_code_regex=get_project_code_regex(),
                exempt_material_codes=get_exempt_material_codes(),
                exempt_categories=get_exempt_categories(),
            )
            findings, rule_errors = await _evaluate_rules(ctx)
            findings = _dedupe_findings(findings)

            inherited = await _load_inherited_ack_statuses(db, run_id)
            current_fps = {f.fingerprint for f in findings}
            resolved_prev = await _resolve_previous_open_issues(
                db,
                current_run_id=run_id,
                current_fingerprints=current_fps,
                now=now,
            )

            persisted_issues: list[dict[str, Any]] = []
            for finding in findings:
                inherited_ack = inherited.get(finding.fingerprint)
                ack_status = "OPEN"
                ack_by = None
                ack_note = None
                ack_at = None
                if inherited_ack:
                    ack_status = str(inherited_ack["ack_status"])
                    ack_by = inherited_ack["ack_by"]
                    ack_note = inherited_ack["ack_note"]
                    ack_at = inherited_ack["ack_at"]
                issue_id = _new_id("mrpiss")
                await db.execute(
                    text(
                        """
                        INSERT INTO mrp_audit_issues (
                            id, run_id, rule_code, severity, fingerprint, doc_type,
                            doc_no, material_code, material_name, project_code, owner_name,
                            title, detail_json, ack_status, ack_by, ack_note, ack_at, created_at
                        ) VALUES (
                            :id, :run_id, :rule_code, :severity, :fingerprint, :doc_type,
                            :doc_no, :material_code, :material_name, :project_code, :owner_name,
                            :title, CAST(:detail AS jsonb), :ack_status, :ack_by, :ack_note,
                            :ack_at, :created_at
                        )
                        ON CONFLICT (run_id, fingerprint) DO UPDATE SET
                            severity = EXCLUDED.severity,
                            title = EXCLUDED.title,
                            detail_json = EXCLUDED.detail_json
                        """
                    ),
                    {
                        "id": issue_id,
                        "run_id": run_id,
                        "rule_code": finding.rule_code,
                        "severity": finding.severity,
                        "fingerprint": finding.fingerprint,
                        "doc_type": finding.doc_type,
                        "doc_no": finding.doc_no[:160] if finding.doc_no else None,
                        "material_code": (
                            finding.material_code[:128] if finding.material_code else None
                        ),
                        "material_name": (
                            finding.material_name[:255] if finding.material_name else None
                        ),
                        "project_code": (
                            finding.project_code[:128] if finding.project_code else None
                        ),
                        "owner_name": finding.owner_name[:100] if finding.owner_name else None,
                        "title": finding.title[:500],
                        "detail": _json_dumps(finding.detail_json),
                        "ack_status": ack_status,
                        "ack_by": ack_by,
                        "ack_note": ack_note,
                        "ack_at": ack_at,
                        "created_at": now,
                    },
                )
                persisted_issues.append(
                    {
                        "id": issue_id,
                        "run_id": run_id,
                        "rule_code": finding.rule_code,
                        "severity": finding.severity,
                        "fingerprint": finding.fingerprint,
                        "doc_type": finding.doc_type,
                        "doc_no": finding.doc_no,
                        "material_code": finding.material_code,
                        "material_name": finding.material_name,
                        "project_code": finding.project_code,
                        "owner_name": finding.owner_name,
                        "title": finding.title,
                        "detail_json": finding.detail_json,
                        "ack_status": ack_status,
                        "ack_by": ack_by,
                        "ack_note": ack_note,
                        "ack_at": ack_at,
                        "qty": finding.qty,
                        "created_at": now,
                    }
                )

            summary = _build_summary(
                persisted_issues,
                snapshot_stats=snapshot_stats,
                rule_errors=rule_errors,
                resolved_previous_count=resolved_prev,
            )
            final_status = "PARTIAL_FAILED" if rule_errors else "SUCCESS"
            finished_at = _now()
            error_message = (
                "; ".join(f"{e['rule_code']}: {e['error']}" for e in rule_errors) or None
            )
            await db.execute(
                text(
                    """
                    UPDATE mrp_audit_runs
                    SET status = :status,
                        finished_at = :finished_at,
                        summary_json = CAST(:summary AS jsonb),
                        error_message = :error_message
                    WHERE id = :id
                    """
                ),
                {
                    "status": final_status,
                    "finished_at": finished_at,
                    "summary": _json_dumps(summary),
                    "error_message": error_message,
                    "id": run_id,
                },
            )
            await db.commit()

            run_dict = {
                "id": run_id,
                "run_no": run_no,
                "trigger_type": trigger_type,
                "status": final_status,
                "started_at": started_at,
                "finished_at": finished_at,
                "summary_json": summary,
                "error_message": error_message,
            }
            try:
                await EmailNotifier().send(db, run_dict, persisted_issues)
                await db.commit()
            except Exception:
                logger.exception("mrp audit notification failed")
                await db.rollback()
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("mrp audit run failed")
            await db.rollback()
            finished_at = _now()
            await db.execute(
                text(
                    """
                    UPDATE mrp_audit_runs
                    SET status = 'FAILED', finished_at = :finished_at,
                        error_message = :error_message,
                        summary_json = CAST(:summary AS jsonb)
                    WHERE id = :id
                    """
                ),
                {
                    "finished_at": finished_at,
                    "error_message": str(exc)[:2000],
                    "summary": _json_dumps({"error": str(exc)[:500]}),
                    "id": run_id,
                },
            )
            await db.commit()
        return await get_run(db, run_id)
    finally:
        if db_locked and lock_conn is not None:
            try:
                await lock_conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": ADVISORY_LOCK_KEY}
                )
                await lock_conn.commit()
            except Exception:  # pragma: no cover
                logger.warning("release advisory lock failed", exc_info=True)
        if lock_conn is not None:
            await lock_conn.close()
        _PROCESS_LOCK.release()


# ==================== Query Mapping ====================


def _map_notify_log(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "runId": str(r["run_id"]),
        "channel": str(r["channel"]),
        "recipients": r["recipients"],
        "subject": r["subject"],
        "issueCount": int(r["issue_count"] or 0),
        "status": str(r["status"]),
        "errorMessage": r["error_message"],
        "sentAt": _iso(r["sent_at"]),
        "createdAt": _iso(r["created_at"]) or "",
    }


def _map_run(r: Any, notify_logs: list[dict[str, Any]]) -> dict[str, Any]:
    started = r["started_at"]
    finished = r["finished_at"]
    duration_ms: int | None = None
    if isinstance(started, datetime) and isinstance(finished, datetime):
        duration_ms = max(0, int((finished - started).total_seconds() * 1000))
    latest_notify = notify_logs[0]["status"] if notify_logs else None
    return {
        "id": str(r["id"]),
        "runNo": str(r["run_no"]),
        "triggerType": str(r["trigger_type"]),
        "status": str(r["status"]),
        "startedAt": _iso(started) or "",
        "finishedAt": _iso(finished),
        "durationMs": duration_ms,
        "summary": _decode_json(r["summary_json"], {}) or {},
        "errorMessage": r["error_message"],
        "notifyStatus": latest_notify,
        "notifyLogs": notify_logs,
    }


def _map_issue(r: Any) -> dict[str, Any]:
    detail = _decode_json(r["detail_json"], {}) or {}
    if not isinstance(detail, dict):
        detail = {}
    qty_raw = detail.get("qty")
    qty = float(qty_raw) if isinstance(qty_raw, (int, float)) else None
    line_no = detail.get("line_no")
    return {
        "id": str(r["id"]),
        "runId": str(r["run_id"]),
        "ruleCode": str(r["rule_code"]),
        "severity": str(r["severity"]),
        "fingerprint": str(r["fingerprint"]),
        "docType": str(r["doc_type"]),
        "docNo": r["doc_no"],
        "lineNo": str(line_no) if line_no is not None else None,
        "materialCode": r["material_code"],
        "materialName": r["material_name"],
        "projectCode": r["project_code"],
        "ownerName": r["owner_name"],
        "title": str(r["title"]),
        "detail": detail,
        "qty": qty,
        "ackStatus": str(r["ack_status"]),
        "ackBy": r["ack_by"],
        "ackNote": r["ack_note"],
        "ackAt": _iso(r["ack_at"]),
        "createdAt": _iso(r["created_at"]) or "",
    }


async def _load_notify_logs_map(
    db: AsyncSession, run_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    if not run_ids:
        return {}
    params: dict[str, Any] = {}
    placeholders: list[str] = []
    for idx, rid in enumerate(run_ids):
        key = f"rid{idx}"
        params[key] = rid
        placeholders.append(f":{key}")
    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM mrp_audit_notify_logs
                WHERE run_id IN ({', '.join(placeholders)})
                ORDER BY created_at DESC
                """
            ),
            params,
        )
    ).mappings().all()
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        grouped[str(r["run_id"])].append(_map_notify_log(r))
    return grouped


async def get_run(db: AsyncSession, run_id: str) -> dict[str, Any]:
    row = (
        await db.execute(text("SELECT * FROM mrp_audit_runs WHERE id = :id"), {"id": run_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检批次不存在")
    logs_map = await _load_notify_logs_map(db, [run_id])
    return _map_run(row, logs_map.get(run_id, []))


async def list_runs(
    db: AsyncSession, *, page: int = 1, page_size: int = 20
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    total = int(
        (await db.execute(text("SELECT COUNT(*) FROM mrp_audit_runs"))).scalar() or 0
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    rows = (
        await db.execute(
            text(
                """
                SELECT * FROM mrp_audit_runs
                ORDER BY started_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"limit": page_size, "offset": offset},
        )
    ).mappings().all()
    run_ids = [str(r["id"]) for r in rows]
    logs_map = await _load_notify_logs_map(db, run_ids)
    items = [_map_run(r, logs_map.get(str(r["id"]), [])) for r in rows]
    meta = {
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
    }
    return items, meta


def _issue_filters(
    *,
    run_id: str | None,
    rule_code: str | None,
    severity: str | None,
    ack_status: str | None,
    doc_type: str | None,
    keyword: str | None,
) -> tuple[str, dict[str, Any]]:
    clauses: list[str] = ["1=1"]
    params: dict[str, Any] = {}
    if run_id:
        clauses.append("run_id = :run_id")
        params["run_id"] = run_id
    if rule_code:
        clauses.append("rule_code = :rule_code")
        params["rule_code"] = rule_code
    if severity:
        clauses.append("severity = :severity")
        params["severity"] = severity
    if ack_status:
        clauses.append("ack_status = :ack_status")
        params["ack_status"] = ack_status
    if doc_type:
        clauses.append("doc_type = :doc_type")
        params["doc_type"] = doc_type
    if keyword and keyword.strip():
        clauses.append(
            "(COALESCE(doc_no, '') ILIKE :kw OR COALESCE(material_code, '') ILIKE :kw "
            "OR COALESCE(project_code, '') ILIKE :kw OR COALESCE(title, '') ILIKE :kw)"
        )
        params["kw"] = f"%{keyword.strip()}%"
    return " AND ".join(clauses), params


async def list_issues(
    db: AsyncSession,
    *,
    run_id: str | None = None,
    rule_code: str | None = None,
    severity: str | None = None,
    ack_status: str | None = None,
    doc_type: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    where_sql, params = _issue_filters(
        run_id=run_id,
        rule_code=rule_code,
        severity=severity,
        ack_status=ack_status,
        doc_type=doc_type,
        keyword=keyword,
    )
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM mrp_audit_issues WHERE {where_sql}"), params
            )
        ).scalar()
        or 0
    )
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM mrp_audit_issues
                WHERE {where_sql}
                ORDER BY
                    CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END,
                    created_at DESC, id DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {**params, "limit": page_size, "offset": offset},
        )
    ).mappings().all()
    meta = {
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
    }
    return [_map_issue(r) for r in rows], meta


async def ack_issue(
    db: AsyncSession,
    issue_id: str,
    *,
    ack_status: str,
    ack_note: str | None,
    user: dict[str, Any],
) -> dict[str, Any]:
    row = (
        await db.execute(
            text("SELECT * FROM mrp_audit_issues WHERE id = :id"), {"id": issue_id}
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="异常记录不存在")
    ack_by = str(user.get("name") or user.get("sub") or "unknown")
    now = _now()
    ack_at = now if ack_status != "OPEN" else None
    clean_note = (ack_note or "").strip() or None
    if ack_status == "OPEN" and clean_note is None:
        clean_note = row["ack_note"]
    await db.execute(
        text(
            """
            UPDATE mrp_audit_issues
            SET ack_status = :ack_status, ack_by = :ack_by,
                ack_note = :ack_note, ack_at = :ack_at
            WHERE id = :id
            """
        ),
        {
            "ack_status": ack_status,
            "ack_by": ack_by,
            "ack_note": clean_note,
            "ack_at": ack_at,
            "id": issue_id,
        },
    )
    # 确认/白名单处置按 fingerprint 传播到同指纹其它待处理批次记录，
    # 确保后续批次继承处置状态且不重复标红告警。
    if ack_status in ("ACKNOWLEDGED", "IGNORED_WHITELIST"):
        await db.execute(
            text(
                """
                UPDATE mrp_audit_issues
                SET ack_status = :ack_status, ack_by = :ack_by,
                    ack_note = :ack_note, ack_at = :ack_at
                WHERE fingerprint = :fingerprint AND id <> :id
                  AND ack_status IN ('OPEN', 'ACKNOWLEDGED', 'IGNORED_WHITELIST')
                """
            ),
            {
                "ack_status": ack_status,
                "ack_by": ack_by,
                "ack_note": clean_note,
                "ack_at": ack_at,
                "fingerprint": row["fingerprint"],
                "id": issue_id,
            },
        )
    await db.commit()
    updated = (
        await db.execute(
            text("SELECT * FROM mrp_audit_issues WHERE id = :id"), {"id": issue_id}
        )
    ).mappings().first()
    return _map_issue(updated)


async def get_overview(db: AsyncSession) -> dict[str, Any]:
    latest_row = (
        await db.execute(
            text("SELECT * FROM mrp_audit_runs ORDER BY started_at DESC, id DESC LIMIT 1")
        )
    ).mappings().first()
    latest_run: dict[str, Any] | None = None
    kpis: dict[str, Any] = {
        "missingBomIssueCount": 0,
        "missingBomDocCount": 0,
        "missingBomQty": 0.0,
        "missingBomCritical": 0,
        "missingBomWarning": 0,
        "codeMismatchCritical": 0,
        "codeMismatchWarning": 0,
        "codeMismatchTotal": 0,
        "bomDiffCritical": 0,
        "bomDiffInfo": 0,
        "bomDiffTotal": 0,
        "pendingTotal": 0,
        "totalIssues": 0,
        "acknowledgedCount": 0,
        "ignoredWhitelistCount": 0,
        "resolvedCount": 0,
    }
    if latest_row is not None:
        run_id = str(latest_row["id"])
        logs_map = await _load_notify_logs_map(db, [run_id])
        latest_run = _map_run(latest_row, logs_map.get(run_id, []))
        rows = (
            await db.execute(
                text(
                    """
                    SELECT rule_code, severity, ack_status, doc_no,
                           COALESCE((detail_json->>'qty')::numeric, 0) AS qty
                    FROM mrp_audit_issues WHERE run_id = :run_id
                    """
                ),
                {"run_id": run_id},
            )
        ).mappings().all()
        missing_docs: set[str] = set()
        missing_qty = 0.0
        for r in rows:
            rule_code = str(r["rule_code"])
            severity = str(r["severity"])
            ack_status = str(r["ack_status"])
            kpis["totalIssues"] += 1
            if ack_status == "OPEN":
                kpis["pendingTotal"] += 1
            elif ack_status == "ACKNOWLEDGED":
                kpis["acknowledgedCount"] += 1
            elif ack_status == "IGNORED_WHITELIST":
                kpis["ignoredWhitelistCount"] += 1
            elif ack_status == "RESOLVED":
                kpis["resolvedCount"] += 1
            if ack_status == "IGNORED_WHITELIST":
                continue
            if rule_code == "MISSING_BOM":
                kpis["missingBomIssueCount"] += 1
                if r["doc_no"]:
                    missing_docs.add(str(r["doc_no"]))
                missing_qty += float(r["qty"] or 0.0)
                if severity == "CRITICAL":
                    kpis["missingBomCritical"] += 1
                elif severity == "WARNING":
                    kpis["missingBomWarning"] += 1
            elif rule_code == "CODE_MISMATCH":
                kpis["codeMismatchTotal"] += 1
                if severity == "CRITICAL":
                    kpis["codeMismatchCritical"] += 1
                elif severity == "WARNING":
                    kpis["codeMismatchWarning"] += 1
            elif rule_code == "BOM_DIFF":
                kpis["bomDiffTotal"] += 1
                if severity == "CRITICAL":
                    kpis["bomDiffCritical"] += 1
                elif severity == "INFO":
                    kpis["bomDiffInfo"] += 1
        kpis["missingBomDocCount"] = len(missing_docs)
        kpis["missingBomQty"] = round(missing_qty, 4)

    # 最近 14 天异常趋势（每个自然日取最新一批成功巡检）
    today_cst = datetime.now(CST).date()
    start_date = today_cst - timedelta(days=13)
    since = datetime.combine(start_date, datetime.min.time(), tzinfo=CST).astimezone(UTC)
    trend_rows = (
        await db.execute(
            text(
                """
                SELECT r.id AS run_id, r.started_at, i.rule_code, i.severity, i.ack_status
                FROM mrp_audit_runs r
                LEFT JOIN mrp_audit_issues i ON i.run_id = r.id
                WHERE r.started_at >= :since AND r.status IN ('SUCCESS', 'PARTIAL_FAILED')
                ORDER BY r.started_at ASC
                """
            ),
            {"since": since},
        )
    ).mappings().all()
    daily_latest_run: dict[str, str] = {}
    for r in trend_rows:
        started = r["started_at"]
        if isinstance(started, datetime):
            day = (started if started.tzinfo else started.replace(tzinfo=UTC)).astimezone(CST).date()
        else:
            day = today_cst
        day_key = day.isoformat()
        if day_key >= start_date.isoformat():
            daily_latest_run[day_key] = str(r["run_id"])

    trend_points: list[dict[str, Any]] = []
    for offset in range(14):
        day = start_date + timedelta(days=offset)
        day_key = day.isoformat()
        point = {
            "date": day_key,
            "missingBom": 0,
            "codeMismatch": 0,
            "bomDiff": 0,
            "critical": 0,
            "total": 0,
        }
        target_run = daily_latest_run.get(day_key)
        if target_run:
            for r in trend_rows:
                if str(r["run_id"]) != target_run:
                    continue
                rule_code = r["rule_code"]
                if not rule_code:
                    continue
                if str(r["ack_status"]) == "IGNORED_WHITELIST":
                    continue
                point["total"] += 1
                if str(r["severity"]) == "CRITICAL":
                    point["critical"] += 1
                if rule_code == "MISSING_BOM":
                    point["missingBom"] += 1
                elif rule_code == "CODE_MISMATCH":
                    point["codeMismatch"] += 1
                elif rule_code == "BOM_DIFF":
                    point["bomDiff"] += 1
        trend_points.append(point)

    return {
        "latestRun": latest_run,
        "kpis": kpis,
        "trend": trend_points,
        "scheduler": {
            "enabled": bool(settings.MRP_AUDIT_ENABLED and settings.MRP_AUDIT_SCHEDULER_ENABLED),
            "cronTimes": get_cron_times(),
            "emailEnabled": bool(settings.MRP_AUDIT_EMAIL_ENABLED),
            "projectCodeRegex": get_project_code_regex(),
            "dataSource": (settings.MRP_AUDIT_DATA_SOURCE or "mirror").lower(),
        },
    }


async def stream_issues_csv(
    db: AsyncSession,
    *,
    run_id: str | None = None,
    rule_code: str | None = None,
    severity: str | None = None,
    ack_status: str | None = None,
    doc_type: str | None = None,
    keyword: str | None = None,
):
    where_sql, params = _issue_filters(
        run_id=run_id,
        rule_code=rule_code,
        severity=severity,
        ack_status=ack_status,
        doc_type=doc_type,
        keyword=keyword,
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT * FROM mrp_audit_issues
                WHERE {where_sql}
                ORDER BY
                    CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END,
                    created_at DESC, id DESC
                LIMIT 50000
                """
            ),
            params,
        )
    ).mappings().all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "规则",
            "等级",
            "处置状态",
            "来源类型",
            "单据号",
            "行号",
            "物料/商品编码",
            "物料/商品名称",
            "项目号",
            "负责人/业务员",
            "数量",
            "计划/需求日期",
            "判定原因/变更摘要",
            "标题",
            "处置备注",
            "处置人",
            "判定时间",
        ]
    )
    yield "﻿"
    for r in rows:
        item = _map_issue(r)
        detail = item["detail"] or {}
        reason = detail.get("severity_reason") or ""
        if item["ruleCode"] == "BOM_DIFF" and not reason:
            counts = detail.get("counts") or {}
            reason = (
                f"新增 {counts.get('added', 0)} / 删除 {counts.get('removed', 0)} / "
                f"用量 {counts.get('dosage_changed', 0)} / 属性 {counts.get('attr_changed', 0)}"
            )
        created = item["createdAt"]
        try:
            created_dt = datetime.fromisoformat(created)
            created_text = created_dt.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            created_text = created
        writer.writerow(
            [
                RULE_LABELS.get(item["ruleCode"], item["ruleCode"]),
                SEVERITY_LABELS.get(item["severity"], item["severity"]),
                ACK_LABELS.get(item["ackStatus"], item["ackStatus"]),
                DOC_TYPE_LABELS.get(item["docType"], item["docType"]),
                item["docNo"] or "",
                item["lineNo"] or "",
                item["materialCode"] or "",
                item["materialName"] or "",
                item["projectCode"] or "",
                item["ownerName"] or "",
                detail.get("qty", ""),
                detail.get("plan_date") or detail.get("requirement_date") or "",
                reason,
                item["title"],
                item["ackNote"] or "",
                item["ackBy"] or "",
                created_text,
            ]
        )
        if buffer.tell() > 64 * 1024:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
    if buffer.tell() > 0:
        yield buffer.getvalue()


async def get_email_preview(db: AsyncSession, run_id: str) -> dict[str, Any]:
    row = (
        await db.execute(text("SELECT * FROM mrp_audit_runs WHERE id = :id"), {"id": run_id})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="巡检批次不存在")
    issue_rows = (
        await db.execute(
            text("SELECT * FROM mrp_audit_issues WHERE run_id = :run_id ORDER BY rule_code"),
            {"run_id": run_id},
        )
    ).mappings().all()
    run_dict = {
        "id": str(row["id"]),
        "run_no": str(row["run_no"]),
        "trigger_type": str(row["trigger_type"]),
        "status": str(row["status"]),
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "summary_json": _decode_json(row["summary_json"], {}) or {},
        "error_message": row["error_message"],
    }
    issue_dicts = []
    for r in issue_rows:
        detail = _decode_json(r["detail_json"], {}) or {}
        issue_dicts.append(
            {
                "id": str(r["id"]),
                "run_id": str(r["run_id"]),
                "rule_code": str(r["rule_code"]),
                "severity": str(r["severity"]),
                "doc_type": str(r["doc_type"]),
                "doc_no": r["doc_no"],
                "material_code": r["material_code"],
                "material_name": r["material_name"],
                "project_code": r["project_code"],
                "owner_name": r["owner_name"],
                "title": str(r["title"]),
                "detail_json": detail if isinstance(detail, dict) else {},
                "ack_status": str(r["ack_status"]),
            }
        )
    return EmailNotifier().build_preview(run_dict, issue_dicts)
