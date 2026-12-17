"""规则包：导入即完成内置规则注册。"""

from app.modules.mrp_audit.rules import (  # noqa: F401
    bom_diff,
    code_mismatch,
    missing_bom,
    supply_demand_gate,
)
from app.modules.mrp_audit.rules.base import (
    AuditContext,
    AuditFinding,
    AuditRule,
    RuleRegistry,
    make_fingerprint,
    registry,
)

__all__ = [
    "AuditContext",
    "AuditFinding",
    "AuditRule",
    "RuleRegistry",
    "make_fingerprint",
    "registry",
]
