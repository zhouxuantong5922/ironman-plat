"""规则 3：已关联在制单据的 BOM 变更 Diff 巡检（BOM_DIFF）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.modules.mrp_audit.adapters.base import BomRecord, DownstreamDoc
from app.modules.mrp_audit.rules.base import (
    AuditContext,
    AuditFinding,
    AuditRule,
    make_fingerprint,
    registry,
)

DOC_TYPE_LABELS = {
    "PURCHASE_REQUISITION": "请购单",
    "PURCHASE_ORDER": "采购订单",
    "PRODUCTION_ORDER": "生产订单",
    "SUBCONTRACT_ORDER": "委外订单",
}


@dataclass(slots=True)
class BomDiffEvent:
    parent_code: str
    parent_name: str
    old_version: str
    new_version: str
    old_hash: str
    new_hash: str
    old_components: list[dict[str, Any]]
    new_components: list[dict[str, Any]]
    old_modified_at: str | None = None
    new_modified_at: str | None = None
    diff: dict[str, Any] = field(default_factory=dict)


def _version_sort_key(version: str) -> tuple[Any, ...]:
    parts: list[Any] = []
    for token in (version or "").replace("V", "").replace("v", "").split("."):
        token = token.strip()
        if token.isdigit():
            parts.append((0, int(token)))
        else:
            parts.append((1, token))
    return tuple(parts)


def group_active_boms(
    boms: list[BomRecord], now: datetime
) -> dict[str, list[BomRecord]]:
    grouped: dict[str, list[BomRecord]] = {}
    for bom in boms:
        if bom.parent_code and bom.is_active(now):
            grouped.setdefault(bom.parent_code.strip(), []).append(bom)
    return grouped


def select_canonical_bom(candidates: list[BomRecord], now: datetime) -> BomRecord | None:
    usable = [b for b in candidates if b.is_active(now)]
    if not usable:
        return None
    return max(
        usable,
        key=lambda b: (
            _version_sort_key(b.version),
            b.effective_date or now,
            b.modified_at or now,
        ),
    )


def compute_bom_diff(
    old_components: list[dict[str, Any]], new_components: list[dict[str, Any]]
) -> dict[str, Any]:
    """子件级结构化 Diff：ADDED / REMOVED / DOSAGE_CHANGED / ATTR_CHANGED。"""
    old_map: dict[str, dict[str, Any]] = {}
    for comp in old_components:
        code = str(comp.get("child_code") or "").strip()
        if code and code not in old_map:
            old_map[code] = comp
    new_map: dict[str, dict[str, Any]] = {}
    for comp in new_components:
        code = str(comp.get("child_code") or "").strip()
        if code and code not in new_map:
            new_map[code] = comp

    items: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    dosage_changed: list[dict[str, Any]] = []
    attr_changed: list[dict[str, Any]] = []

    for code in sorted(set(old_map) | set(new_map)):
        old = old_map.get(code)
        new = new_map.get(code)
        if old is None and new is not None:
            item = {
                "change_type": "ADDED",
                "child_code": code,
                "child_name": str(new.get("child_name") or ""),
                "old_dosage": None,
                "new_dosage": round(float(new.get("dosage") or 0.0), 6),
                "old_scrap_rate": None,
                "new_scrap_rate": round(float(new.get("scrap_rate") or 0.0), 6),
                "old_is_virtual": None,
                "new_is_virtual": bool(new.get("is_virtual")),
            }
            items.append(item)
            added.append(item)
            continue
        if new is None and old is not None:
            item = {
                "change_type": "REMOVED",
                "child_code": code,
                "child_name": str(old.get("child_name") or ""),
                "old_dosage": round(float(old.get("dosage") or 0.0), 6),
                "new_dosage": None,
                "old_scrap_rate": round(float(old.get("scrap_rate") or 0.0), 6),
                "new_scrap_rate": None,
                "old_is_virtual": bool(old.get("is_virtual")),
                "new_is_virtual": None,
            }
            items.append(item)
            removed.append(item)
            continue
        if old is None or new is None:
            continue

        old_dosage = round(float(old.get("dosage") or 0.0), 6)
        new_dosage = round(float(new.get("dosage") or 0.0), 6)
        old_scrap = round(float(old.get("scrap_rate") or 0.0), 6)
        new_scrap = round(float(new.get("scrap_rate") or 0.0), 6)
        old_virtual = bool(old.get("is_virtual"))
        new_virtual = bool(new.get("is_virtual"))
        child_name = str(new.get("child_name") or old.get("child_name") or "")
        if abs(old_dosage - new_dosage) > 1e-6:
            item = {
                "change_type": "DOSAGE_CHANGED",
                "child_code": code,
                "child_name": child_name,
                "old_dosage": old_dosage,
                "new_dosage": new_dosage,
                "old_scrap_rate": old_scrap,
                "new_scrap_rate": new_scrap,
                "old_is_virtual": old_virtual,
                "new_is_virtual": new_virtual,
            }
            items.append(item)
            dosage_changed.append(item)
        if abs(old_scrap - new_scrap) > 1e-6 or old_virtual != new_virtual:
            item = {
                "change_type": "ATTR_CHANGED",
                "child_code": code,
                "child_name": child_name,
                "old_dosage": old_dosage,
                "new_dosage": new_dosage,
                "old_scrap_rate": old_scrap,
                "new_scrap_rate": new_scrap,
                "old_is_virtual": old_virtual,
                "new_is_virtual": new_virtual,
            }
            items.append(item)
            attr_changed.append(item)

    return {
        "items": items,
        "added": added,
        "removed": removed,
        "dosage_changed": dosage_changed,
        "attr_changed": attr_changed,
        "counts": {
            "added": len(added),
            "removed": len(removed),
            "dosage_changed": len(dosage_changed),
            "attr_changed": len(attr_changed),
            "total": len(items),
        },
    }


def _match_downstream(
    doc: DownstreamDoc, parent_code: str, changed_child_codes: set[str]
) -> str | None:
    parent = parent_code.strip().upper()
    material = (doc.material_code or "").strip().upper()
    project = (doc.project_code or "").strip().upper()
    wbs = (doc.wbs_code or "").strip().upper()
    if material == parent:
        return "母件编码匹配"
    if project == parent or wbs == parent:
        return "项目号匹配"
    if material in changed_child_codes and (not project or project == parent):
        return "变更子件匹配"
    return None


class BomDiffRule(AuditRule):
    rule_code = "BOM_DIFF"
    enabled = True

    def evaluate(self, ctx: AuditContext) -> list[AuditFinding]:
        findings: list[AuditFinding] = []
        for event in ctx.diff_events:
            if not isinstance(event, BomDiffEvent):
                continue
            diff = event.diff or compute_bom_diff(event.old_components, event.new_components)
            counts = diff.get("counts") or {}
            if int(counts.get("total") or 0) == 0:
                continue
            changed_child_codes = {
                str(item.get("child_code") or "").strip().upper()
                for item in diff.get("items") or []
                if item.get("child_code")
            }

            affected: list[dict[str, Any]] = []
            seen_docs: set[tuple[str, str, str, str]] = set()
            for doc in ctx.dataset.downstream_docs:
                reason = _match_downstream(doc, event.parent_code, changed_child_codes)
                if not reason:
                    continue
                key = (doc.doc_type, doc.doc_no, doc.line_no, doc.material_code)
                if key in seen_docs:
                    continue
                seen_docs.add(key)
                entry = doc.to_dict()
                entry["doc_type_label"] = DOC_TYPE_LABELS.get(doc.doc_type, doc.doc_type)
                entry["match_reason"] = reason
                affected.append(entry)

            severity = "CRITICAL" if affected else "INFO"
            severity_reason = (
                f"已命中 {len(affected)} 条未关闭下游在制单据，必须立即通知计划与采购"
                if affected
                else "无下游未关闭在制单据，属正常设计阶段变更留痕"
            )
            detail: dict[str, Any] = {
                "parent_code": event.parent_code,
                "parent_name": event.parent_name,
                "old_version": event.old_version,
                "new_version": event.new_version,
                "old_hash": event.old_hash,
                "new_hash": event.new_hash,
                "old_modified_at": event.old_modified_at,
                "new_modified_at": event.new_modified_at,
                "counts": counts,
                "diffs": diff.get("items") or [],
                "downstream_docs": affected,
                "severity_reason": severity_reason,
            }
            if severity == "CRITICAL":
                title = (
                    f"BOM变更命中在制单据：{event.parent_code}"
                    f"（v{event.old_version}→v{event.new_version}，影响 {len(affected)} 条下游单据）"
                )
            else:
                title = (
                    f"BOM变更留痕：{event.parent_code}"
                    f"（v{event.old_version}→v{event.new_version}，无下游在制单据）"
                )
            findings.append(
                AuditFinding(
                    rule_code="BOM_DIFF",
                    severity=severity,
                    fingerprint=make_fingerprint(
                        "BOM_DIFF", event.parent_code, event.old_hash, event.new_hash
                    ),
                    doc_type="BOM",
                    doc_no=event.parent_code,
                    material_code=event.parent_code,
                    material_name=event.parent_name,
                    project_code=event.parent_code,
                    owner_name=None,
                    title=title,
                    detail_json=detail,
                )
            )
        return findings


if registry.get("BOM_DIFF") is None:
    registry.register(BomDiffRule())
