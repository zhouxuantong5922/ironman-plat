"""巡检规则基类、上下文、Finding 与注册表。"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.modules.mrp_audit.adapters.base import SourceDataset


def make_fingerprint(rule_code: str, *parts: str) -> str:
    """规则 + 业务主键 + 关键内容哈希，用于跨批次幂等追踪。"""
    raw = "|".join([rule_code, *(str(p or "").strip() for p in parts)])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class AuditFinding:
    rule_code: str
    severity: str  # CRITICAL | WARNING | INFO
    fingerprint: str
    doc_type: str
    doc_no: str
    material_code: str
    material_name: str
    project_code: str | None
    owner_name: str | None
    title: str
    detail_json: dict[str, Any]
    line_no: str = ""
    qty: float = 0.0
    department: str = ""
    customer: str = ""


@dataclass(slots=True)
class AuditContext:
    dataset: SourceDataset
    now: datetime
    diff_events: list[Any] = field(default_factory=list)
    project_code_regex: str = r"^(IM|IN)[A-Z]\d{4}"
    exempt_material_codes: set[str] = field(default_factory=set)
    exempt_categories: set[str] = field(default_factory=set)


class AuditRule(ABC):
    """巡检规则协议：新增规则仅需继承并注册到 RuleRegistry。"""

    rule_code: str = ""
    enabled: bool = True

    @abstractmethod
    def evaluate(self, ctx: AuditContext) -> list[AuditFinding]:
        """执行只读规则评估，返回标准化异常明细。"""


class RuleRegistry:
    """规则注册表（支持预留扩展位无痛挂载）。"""

    def __init__(self) -> None:
        self._rules: dict[str, AuditRule] = {}

    def register(self, rule: AuditRule) -> AuditRule:
        self._rules[rule.rule_code] = rule
        return rule

    def unregister(self, rule_code: str) -> None:
        self._rules.pop(rule_code, None)

    def get(self, rule_code: str) -> AuditRule | None:
        return self._rules.get(rule_code)

    def rules(self, *, include_disabled: bool = False) -> list[AuditRule]:
        items = list(self._rules.values())
        if include_disabled:
            return items
        return [r for r in items if r.enabled]

    def all_rule_codes(self) -> list[str]:
        return list(self._rules.keys())


registry = RuleRegistry()
