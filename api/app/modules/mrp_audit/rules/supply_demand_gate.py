"""规则 4（预留扩展位）：供需与僵尸单门禁骨架。

后续可在此挂载：
- 超期未关闭生产/采购僵尸单
- 未审批草稿请购单参与供应校验
- 供需缺口与安全库存门禁

当前仅保留 AuditRule 注册骨架，默认不启用，不产生异常记录。
"""

from __future__ import annotations

from app.modules.mrp_audit.rules.base import AuditContext, AuditFinding, AuditRule, registry


class SupplyDemandGateRule(AuditRule):
    rule_code = "SUPPLY_DEMAND_GATE"
    enabled = False

    def evaluate(self, ctx: AuditContext) -> list[AuditFinding]:
        # TODO(mrp-audit-rule4): 接入僵尸单与草稿请购供应门禁规则
        return []


if registry.get("SUPPLY_DEMAND_GATE") is None:
    registry.register(SupplyDemandGateRule())
