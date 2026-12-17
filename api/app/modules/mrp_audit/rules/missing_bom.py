"""规则 1：无有效 BOM 巡检（MISSING_BOM）。"""

from __future__ import annotations

from typing import Any

from app.modules.mrp_audit.adapters.base import BomRecord, PlannedDemandLine, SalesOrderLine
from app.modules.mrp_audit.rules.base import (
    AuditContext,
    AuditFinding,
    AuditRule,
    make_fingerprint,
    registry,
)


def _version_sort_key(version: str) -> tuple[Any, ...]:
    parts: list[Any] = []
    for token in (version or "").replace("V", "").replace("v", "").split("."):
        token = token.strip()
        if token.isdigit():
            parts.append((0, int(token)))
        else:
            parts.append((1, token))
    return tuple(parts)


def _resolve_category(ctx: AuditContext, material_code: str, line_category: str) -> str:
    if line_category.strip():
        return line_category.strip()
    return ctx.dataset.material_categories.get(material_code.strip().upper(), "")


class MissingBomRule(AuditRule):
    rule_code = "MISSING_BOM"
    enabled = True

    def evaluate(self, ctx: AuditContext) -> list[AuditFinding]:
        active_by_parent: dict[str, list[BomRecord]] = {}
        for bom in ctx.dataset.boms:
            if bom.parent_code and bom.is_active(ctx.now):
                active_by_parent.setdefault(bom.parent_code.strip().upper(), []).append(bom)

        any_bom_parents = {
            code.strip().upper() for code in ctx.dataset.bom_parent_codes if code
        }
        any_bom_parents.update(b.parent_code.strip().upper() for b in ctx.dataset.boms)

        findings: list[AuditFinding] = []
        demands: list[SalesOrderLine | PlannedDemandLine] = [
            *ctx.dataset.sales_lines,
            *ctx.dataset.planned_demands,
        ]
        for line in demands:
            code = line.material_code.strip()
            if not code:
                continue
            code_upper = code.upper()
            category = _resolve_category(ctx, code, line.category)
            if code_upper in ctx.exempt_material_codes:
                continue
            if category and category.lower() in ctx.exempt_categories:
                continue

            active_boms = sorted(
                active_by_parent.get(code_upper, []),
                key=lambda b: (
                    _version_sort_key(b.version),
                    b.effective_date or ctx.now,
                    b.modified_at or ctx.now,
                ),
            )
            severity: str | None = None
            reason = ""
            detail_extra: dict[str, Any] = {}

            if active_boms:
                distinct_hashes = {b.content_hash() for b in active_boms}
                with_components = [b for b in active_boms if b.has_components]
                if not with_components:
                    severity = "CRITICAL"
                    reason = "有效已审 BOM 子件行数为 0"
                    detail_extra["bom_component_count"] = 0
                elif len(active_boms) > 1 and len(distinct_hashes) > 1:
                    severity = "WARNING"
                    reason = f"存在 {len(active_boms)} 个有效 BOM 版本且无默认版本"
                    detail_extra["bom_versions"] = [b.version for b in active_boms]
                else:
                    canonical = with_components[-1]
                    detail_extra["bom_version"] = canonical.version
                    detail_extra["bom_component_count"] = len(canonical.components)
                if severity is not None and "bom_version" not in detail_extra and active_boms:
                    detail_extra["bom_version"] = active_boms[-1].version

            if severity is None and not active_boms:
                if code_upper in any_bom_parents:
                    severity = "WARNING"
                    reason = "存在 BOM 但状态为未审核/停用或已过期"
                else:
                    severity = "CRITICAL"
                    reason = "未找到有效已审核 BOM"

            if severity is None:
                continue

            is_sales = isinstance(line, SalesOrderLine)
            source_label = "销售订单" if is_sales else "计划独立需求"
            plan_date = line.plan_date if is_sales else line.requirement_date
            customer = line.customer if is_sales else ""
            detail: dict[str, Any] = {
                "source_type": line.doc_type,
                "source_label": source_label,
                "doc_no": line.doc_no,
                "line_no": line.line_no,
                "material_code": code,
                "material_name": line.material_name,
                "qty": line.qty,
                "plan_date": plan_date,
                "project_code": line.project_code,
                "wbs_code": line.wbs_code,
                "owner_name": line.owner_name,
                "department": line.department,
                "creator": line.creator,
                "customer": customer,
                "category": category,
                "severity_reason": reason,
                **detail_extra,
            }
            fingerprint = make_fingerprint(
                "MISSING_BOM", line.doc_type, line.doc_no, line.line_no, code
            )
            findings.append(
                AuditFinding(
                    rule_code="MISSING_BOM",
                    severity=severity,
                    fingerprint=fingerprint,
                    doc_type=line.doc_type,
                    doc_no=line.doc_no,
                    material_code=code,
                    material_name=line.material_name,
                    project_code=line.project_code or None,
                    owner_name=line.owner_name or None,
                    title=f"无有效BOM：{line.doc_no} 第{line.line_no}行 {code} {line.material_name}".strip(),
                    detail_json=detail,
                    line_no=line.line_no,
                    qty=line.qty,
                    department=line.department,
                    customer=customer,
                )
            )
        return findings


if registry.get("MISSING_BOM") is None:
    registry.register(MissingBomRule())
