"""规则 2：销售订单号与成品料号编码错位巡检（CODE_MISMATCH）。"""

from __future__ import annotations

import re
from typing import Any

from app.modules.mrp_audit.rules.base import (
    AuditContext,
    AuditFinding,
    AuditRule,
    make_fingerprint,
    registry,
)


def levenshtein_distance(a: str, b: str) -> int:
    """标准 Levenshtein 编辑距离。"""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def compute_char_diffs(a: str, b: str) -> list[dict[str, Any]]:
    """基于 Levenshtein DP 回溯给出精确字符差异位置（0-based 索引）。"""
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)

    diffs: list[dict[str, Any]] = []
    i, j = m, n
    while i > 0 or j > 0:
        if i > 0 and j > 0 and a[i - 1] == b[j - 1] and dp[i][j] == dp[i - 1][j - 1]:
            i -= 1
            j -= 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1:
            diffs.append(
                {
                    "op": "substitute",
                    "soIndex": i - 1,
                    "materialIndex": j - 1,
                    "soChar": a[i - 1],
                    "materialChar": b[j - 1],
                }
            )
            i -= 1
            j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            diffs.append(
                {
                    "op": "delete",
                    "soIndex": i - 1,
                    "materialIndex": None,
                    "soChar": a[i - 1],
                    "materialChar": "",
                }
            )
            i -= 1
        else:
            diffs.append(
                {
                    "op": "insert",
                    "soIndex": None,
                    "materialIndex": j - 1,
                    "soChar": "",
                    "materialChar": b[j - 1],
                }
            )
            j -= 1
    diffs.reverse()
    return diffs


class CodeMismatchRule(AuditRule):
    rule_code = "CODE_MISMATCH"
    enabled = True

    def evaluate(self, ctx: AuditContext) -> list[AuditFinding]:
        try:
            pattern = re.compile(ctx.project_code_regex)
        except re.error:
            pattern = re.compile(r"^(IM|IN)[A-Z]\d{4}")

        findings: list[AuditFinding] = []
        for line in ctx.dataset.sales_lines:
            so_code = (line.doc_no or "").strip()
            material_code = (line.material_code or "").strip()
            if not so_code or not material_code or so_code == material_code:
                continue
            is_project = bool(
                (line.project_code or "").strip()
                or (line.wbs_code or "").strip()
                or pattern.match(so_code)
                or pattern.match(material_code)
            )
            if not is_project:
                continue

            distance = levenshtein_distance(so_code, material_code)
            if distance == 0:
                continue
            severity = "CRITICAL" if 1 <= distance <= 2 else "WARNING"
            diffs = compute_char_diffs(so_code, material_code)
            detail: dict[str, Any] = {
                "so_code": so_code,
                "material_code": material_code,
                "edit_distance": distance,
                "char_diffs": diffs,
                "customer": line.customer,
                "creator": line.creator,
                "owner_name": line.owner_name,
                "department": line.department,
                "project_code": line.project_code,
                "wbs_code": line.wbs_code,
                "qty": line.qty,
                "plan_date": line.plan_date,
                "material_name": line.material_name,
                "severity_reason": (
                    "编辑距离 1~2，高度疑似手工录入错位"
                    if severity == "CRITICAL"
                    else f"编辑距离 {distance}，编码规范不一致，需业务确认"
                ),
            }
            findings.append(
                AuditFinding(
                    rule_code="CODE_MISMATCH",
                    severity=severity,
                    fingerprint=make_fingerprint(
                        "CODE_MISMATCH", line.doc_no, line.line_no, line.material_code
                    ),
                    doc_type="SALES_ORDER",
                    doc_no=so_code,
                    material_code=material_code,
                    material_name=line.material_name,
                    project_code=line.project_code or None,
                    owner_name=line.creator or line.owner_name or None,
                    title=(
                        f"订单号与商品编码错位：{so_code} ≠ {material_code}"
                        f"（编辑距离 {distance}）"
                    ),
                    detail_json=detail,
                    line_no=line.line_no,
                    qty=line.qty,
                    department=line.department,
                    customer=line.customer,
                )
            )
        return findings


if registry.get("CODE_MISMATCH") is None:
    registry.register(CodeMismatchRule())
