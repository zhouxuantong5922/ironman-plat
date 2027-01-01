"""个人工作台首页聚合服务（DMS 待审 + 异常工单 + 数字员工待确认草稿 + 今日晨报 + 预警条）。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.workspace import (
    WorkspaceAlertItem,
    WorkspaceAnomalyTodo,
    WorkspaceDmsApprovalTodo,
    WorkspaceDraftTodo,
    WorkspaceHomeCounts,
    WorkspaceHomeResponse,
    WorkspaceMorningBriefing,
)

logger = logging.getLogger(__name__)

SENSITIVE_COST_ROLES: frozenset[str] = frozenset({"admin", "it_admin", "exec", "purchase", "finance"})
RECEIVABLES_ROLES: frozenset[str] = frozenset({"admin", "it_admin", "exec", "sales", "finance"})

# 将系统业务角色映射到 sync_ys_anomalies.owner_role
ROLE_TO_ANOMALY_OWNER_ROLES: dict[str, tuple[str, ...]] = {
    "finance": ("finance",),
    "sales": ("sales",),
    "cs": ("sales",),
    "project": ("sales",),
    "purchase": ("buyer",),
    "warehouse": ("warehouse",),
    "eng_tech": ("engineering",),
    "rd_center": ("engineering",),
    "mfg": ("mfg",),
    "qa": ("mfg", "engineering"),
}

# 将业务角色映射到数字员工归属部门关键词（用于普通员工隔离过滤）
ROLE_TO_DEPT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "sales": ("营销",),
    "cs": ("营销",),
    "project": ("现场项目", "项目"),
    "eng_tech": ("工程技术",),
    "rd_center": ("工程技术", "研发"),
    "purchase": ("采购",),
    "warehouse": ("采购",),
    "mfg": ("质量", "制造", "生产"),
    "qa": ("质量",),
    "finance": ("财务",),
}


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _user_role_set(user: dict[str, Any]) -> set[str]:
    roles: set[str] = set()
    for raw in list(user.get("roles") or []) + list(user.get("effective_role_codes") or []):
        clean = str(raw or "").strip().lower()
        if clean:
            roles.add(clean)
    return roles


def _is_admin_user(user: dict[str, Any], role_set: set[str]) -> bool:
    return bool(user.get("is_admin")) or "admin" in role_set or "it_admin" in role_set


def _matches_user_dept(department: str, user: dict[str, Any], role_set: set[str]) -> bool:
    if _is_admin_user(user, role_set) or "exec" in role_set:
        return True
    dept_name = str(user.get("dept_name") or "").strip()
    dept_path = str(user.get("dept_path") or "").strip()
    if dept_name and (dept_name in department or department in dept_name):
        return True
    if dept_path and any(part and part in department for part in dept_path.split("/") if len(part) >= 2):
        return True
    for rk in role_set:
        for kw in ROLE_TO_DEPT_KEYWORDS.get(rk, ()):
            if kw in department:
                return True
    return False


def _extract_highlights(structured_output: Any) -> list[str]:
    if not isinstance(structured_output, dict):
        return []
    for key in ("highlights", "key_findings", "alerts", "findings"):
        val = structured_output.get(key)
        if isinstance(val, list):
            out = [str(item).strip() for item in val if str(item).strip()]
            if out:
                return out[:4]
    return []


async def get_workspace_home_summary(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    limit_per_tab: int = 20,
) -> WorkspaceHomeResponse:
    """按当前用户 JWT/OIDC 身份与行级 RBAC 聚合个人工作台首页数据（严格只读）。"""
    uid = str(current_user.get("id") or "")
    uname = str(current_user.get("name") or current_user.get("username") or "用户")
    dept_name = str(current_user.get("dept_name")) if current_user.get("dept_name") else None
    role_set = _user_role_set(current_user)
    is_admin = _is_admin_user(current_user, role_set)
    can_view_cost = is_admin or bool(role_set & SENSITIVE_COST_ROLES)
    can_view_ar = is_admin or bool(role_set & RECEIVABLES_ROLES)
    eff_limit = max(5, min(50, int(limit_per_tab)))

    # 1. 我的 DMS 待审批（严禁暴露任何源图下载路径）
    dms_todos: list[WorkspaceDmsApprovalTodo] = []
    dms_total = 0
    try:
        if is_admin:
            dms_where = "status IN ('pending_manager', 'pending_controller')"
            dms_params: dict[str, Any] = {"uid": uid, "lim": eff_limit}
        else:
            dms_where = (
                "((status = 'pending_manager' AND manager_id = :uid) "
                "OR (status = 'pending_controller' AND controller_id = :uid))"
            )
            dms_params = {"uid": uid, "lim": eff_limit}

        dms_total = int(
            (
                await db.execute(
                    text(f"SELECT COUNT(*) FROM dms_change_requests WHERE {dms_where}"),
                    dms_params,
                )
            ).scalar_one()
            or 0
        )
        dms_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT id, req_no, action_type, title, status,
                           project_code, project_name, applicant_name,
                           proposed_version, manager_id, controller_id, created_at
                    FROM dms_change_requests
                    WHERE {dms_where}
                    ORDER BY created_at DESC
                    LIMIT :lim
                    """
                ),
                dms_params,
            )
        ).mappings().all()
        for r in dms_rows:
            st = str(r["status"])
            assigned_to_me = (
                (st == "pending_manager" and str(r.get("manager_id") or "") == uid)
                or (st == "pending_controller" and str(r.get("controller_id") or "") == uid)
            )
            dms_todos.append(
                WorkspaceDmsApprovalTodo(
                    id=str(r["id"]),
                    req_no=str(r["req_no"]),
                    action_type=str(r["action_type"]),
                    title=str(r["title"]),
                    status=st,
                    stage_label="待部门主管审批" if st == "pending_manager" else "待文控核验上架",
                    project_code=str(r["project_code"]) if r.get("project_code") else None,
                    project_name=str(r["project_name"]) if r.get("project_name") else None,
                    applicant_name=str(r["applicant_name"]),
                    proposed_version=str(r["proposed_version"]),
                    assigned_to_me=assigned_to_me,
                    created_at=_iso(r.get("created_at")),
                    route_path="/assets/nas",
                )
            )
    except Exception:
        logger.warning("工作台聚合 DMS 待审单跳过（表可能未初始化）", exc_info=True)

    # 2. 我的异常工单（业财异常 sync_ys_anomalies + BOM 门禁 mrp_audit_issues）
    anomaly_todos: list[WorkspaceAnomalyTodo] = []
    ys_anom_total = 0
    bom_open_total = 0
    owner_roles: set[str] = set()
    for rk in role_set:
        owner_roles.update(ROLE_TO_ANOMALY_OWNER_ROLES.get(rk, ()))

    try:
        if is_admin:
            anom_where = "status IN ('open', 'in_progress')"
            anom_params: dict[str, Any] = {"lim": eff_limit}
        elif owner_roles:
            role_placeholders = ", ".join(f":or_{i}" for i in range(len(owner_roles)))
            anom_where = (
                "status IN ('open', 'in_progress') "
                f"AND (assignee_user_id = :uid OR owner_name = :uname OR owner_role IN ({role_placeholders}))"
            )
            anom_params = {"uid": uid, "uname": uname, "lim": eff_limit}
            for idx, orole in enumerate(sorted(owner_roles)):
                anom_params[f"or_{idx}"] = orole
        else:
            anom_where = (
                "status IN ('open', 'in_progress') "
                "AND (assignee_user_id = :uid OR owner_name = :uname)"
            )
            anom_params = {"uid": uid, "uname": uname, "lim": eff_limit}

        ys_anom_total = int(
            (
                await db.execute(
                    text(f"SELECT COUNT(*) FROM sync_ys_anomalies WHERE {anom_where}"),
                    anom_params,
                )
            ).scalar_one()
            or 0
        )
        anom_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT id, rule_code, severity, title, project_code, doc_code,
                           owner_role, owner_name, status, detected_at
                    FROM sync_ys_anomalies
                    WHERE {anom_where}
                    ORDER BY
                        CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END ASC,
                        detected_at DESC
                    LIMIT :lim
                    """
                ),
                anom_params,
            )
        ).mappings().all()
        for r in anom_rows:
            anomaly_todos.append(
                WorkspaceAnomalyTodo(
                    id=str(r["id"]),
                    source="ys_anomaly",
                    rule_code=str(r["rule_code"]),
                    severity=str(r["severity"]),
                    title=str(r["title"]),
                    project_code=str(r["project_code"]) if r.get("project_code") else None,
                    doc_code=str(r["doc_code"]) if r.get("doc_code") else None,
                    owner_role=str(r["owner_role"]) if r.get("owner_role") else None,
                    owner_name=str(r["owner_name"]) if r.get("owner_name") else None,
                    status=str(r["status"]),
                    detected_at=_iso(r.get("detected_at")) or None,
                    route_path="/platform/data-quality",
                )
            )
    except Exception:
        logger.warning("工作台聚合 sync_ys_anomalies 跳过", exc_info=True)

    # BOM 门禁问题（对工程/采购/制造/质量/管理员开放）
    can_see_bom = is_admin or bool(role_set & {"eng_tech", "rd_center", "purchase", "mfg", "qa", "project"})
    if can_see_bom:
        try:
            bom_open_total = int(
                (
                    await db.execute(
                        text("SELECT COUNT(*) FROM mrp_audit_issues WHERE ack_status = 'OPEN'")
                    )
                ).scalar_one()
                or 0
            )
            rem = max(0, eff_limit - len(anomaly_todos))
            if rem > 0:
                bom_rows = (
                    await db.execute(
                        text(
                            """
                            SELECT id, rule_code, severity, title, project_code, doc_no,
                                   owner_name, ack_status, created_at
                            FROM mrp_audit_issues
                            WHERE ack_status = 'OPEN'
                            ORDER BY
                                CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'P0' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END ASC,
                                created_at DESC
                            LIMIT :lim
                            """
                        ),
                        {"lim": min(rem, 10)},
                    )
                ).mappings().all()
                bom_route = "/engineering/bom-ecn" if ("eng_tech" in role_set or "rd_center" in role_set) else "/purchase/bom-gate"
                for r in bom_rows:
                    anomaly_todos.append(
                        WorkspaceAnomalyTodo(
                            id=str(r["id"]),
                            source="bom_audit",
                            rule_code=str(r["rule_code"]),
                            severity=str(r["severity"]).lower(),
                            title=str(r["title"]),
                            project_code=str(r["project_code"]) if r.get("project_code") else None,
                            doc_code=str(r["doc_no"]) if r.get("doc_no") else None,
                            owner_role="engineering",
                            owner_name=str(r["owner_name"]) if r.get("owner_name") else None,
                            status=str(r["ack_status"]),
                            detected_at=_iso(r.get("created_at")) or None,
                            route_path=bom_route,
                        )
                    )
        except Exception:
            logger.warning("工作台聚合 mrp_audit_issues 跳过", exc_info=True)

    # 3. 数字员工待确认草稿 (draft_pending_review) 与今日晨报 (最近 24h completed)
    pending_drafts: list[WorkspaceDraftTodo] = []
    morning_briefings: list[WorkspaceMorningBriefing] = []
    try:
        draft_rows = (
            await db.execute(
                text(
                    """
                    SELECT r.id, r.employee_code, e.name AS employee_name, e.department,
                           r.draft_action_type, r.output_summary, r.created_at
                    FROM ai_agent_runs r
                    JOIN ai_digital_employees e ON e.code = r.employee_code
                    WHERE r.status = 'draft_pending_review'
                    ORDER BY r.created_at DESC
                    LIMIT 60
                    """
                )
            )
        ).mappings().all()
        for r in draft_rows:
            dept = str(r["department"] or "")
            if not _matches_user_dept(dept, current_user, role_set):
                continue
            pending_drafts.append(
                WorkspaceDraftTodo(
                    run_id=str(r["id"]),
                    employee_code=str(r["employee_code"]),
                    employee_name=str(r["employee_name"]),
                    department=dept,
                    draft_action_type=str(r["draft_action_type"]) if r.get("draft_action_type") else None,
                    output_summary=str(r.get("output_summary") or "待确认数字员工执行草稿"),
                    created_at=_iso(r.get("created_at")),
                    route_path="/digital-employees",
                )
            )
            if len(pending_drafts) >= eff_limit:
                break

        since_24h = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=24)
        brief_rows = (
            await db.execute(
                text(
                    """
                    SELECT r.id, r.employee_code, e.name AS employee_name, e.department,
                           r.trigger_type, r.output_summary, r.structured_output, r.created_at
                    FROM ai_agent_runs r
                    JOIN ai_digital_employees e ON e.code = r.employee_code
                    WHERE r.status = 'completed'
                      AND r.created_at >= :since_dt
                    ORDER BY r.created_at DESC
                    LIMIT 20
                    """
                ),
                {"since_dt": since_24h},
            )
        ).mappings().all()
        for r in brief_rows:
            dept = str(r["department"] or "")
            if not _matches_user_dept(dept, current_user, role_set):
                continue
            morning_briefings.append(
                WorkspaceMorningBriefing(
                    run_id=str(r["id"]),
                    employee_code=str(r["employee_code"]),
                    employee_name=str(r["employee_name"]),
                    department=dept,
                    trigger_type=str(r["trigger_type"]),
                    output_summary=str(r.get("output_summary") or ""),
                    structured_highlights=_extract_highlights(r.get("structured_output")),
                    created_at=_iso(r.get("created_at")),
                    route_path="/digital-employees",
                )
            )
            if len(morning_briefings) >= 6:
                break
    except Exception:
        logger.warning("工作台聚合数字员工草稿与晨报跳过", exc_info=True)

    # 4. 关注的异常与预警条
    alerts: list[WorkspaceAlertItem] = []
    if dms_total > 0:
        alerts.append(
            WorkspaceAlertItem(
                key="dms_pending_approvals",
                severity="warning",
                title=f"DMS 受控文控待审批 {dms_total} 项",
                detail="包含待部门主管把关或文控专员上架核验的图纸与文档移交单。",
                count=dms_total,
                route_path="/assets/nas",
            )
        )
    if len(pending_drafts) > 0:
        alerts.append(
            WorkspaceAlertItem(
                key="ai_pending_drafts",
                severity="info",
                title=f"数字员工待确认草稿 {len(pending_drafts)} 项",
                detail="L2/L4 动作草稿等待人工复核确认后方可继续执行。",
                count=len(pending_drafts),
                route_path="/digital-employees",
            )
        )
    if ys_anom_total > 0:
        alerts.append(
            WorkspaceAlertItem(
                key="ys_anomalies_open",
                severity="high",
                title=f"关联业财单据异常 {ys_anom_total} 项待闭环",
                detail="系统巡检发现的用友单据缺项/记账/预算异常，请及时核实修复。",
                count=ys_anom_total,
                route_path="/platform/data-quality",
            )
        )
    if can_see_bom and bom_open_total > 0:
        alerts.append(
            WorkspaceAlertItem(
                key="bom_gate_open",
                severity="high",
                title=f"BOM 门禁防呆红灯 {bom_open_total} 项",
                detail="存在无 BOM 订单、物料编码错位或版本差异拦截项。",
                count=bom_open_total,
                route_path="/engineering/bom-ecn" if ("eng_tech" in role_set or "rd_center" in role_set) else "/purchase/bom-gate",
            )
        )
    if can_view_ar:
        try:
            ar_row = (
                await db.execute(
                    text(
                        """
                        SELECT
                            COUNT(*) FILTER (WHERE overdue_days > 0 AND unpaid_amt::double precision > 0) AS overdue_cnt,
                            COALESCE(SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0 AND unpaid_amt::double precision > 0), 0) AS overdue_amt
                        FROM cockpit_ar_ledgers
                        """
                    )
                )
            ).mappings().first()
            overdue_cnt = int((ar_row or {}).get("overdue_cnt") or 0)
            overdue_amt = float((ar_row or {}).get("overdue_amt") or 0.0)
            if overdue_cnt > 0:
                alerts.append(
                    WorkspaceAlertItem(
                        key="ar_overdue_alert",
                        severity="high",
                        title=f"逾期应收台账 {overdue_cnt} 笔（¥{overdue_amt:,.0f}）",
                        detail="建议进入应收催收台账按账龄跟进回款并生成催款草稿。",
                        count=overdue_cnt,
                        route_path="/sales/receivables",
                    )
                )
        except Exception:
            logger.debug("工作台聚合逾期应收预警跳过", exc_info=True)

    total_anomalies = ys_anom_total + (bom_open_total if can_see_bom else 0)
    counts = WorkspaceHomeCounts(
        dms_approvals=dms_total,
        anomalies=total_anomalies,
        pending_drafts=len(pending_drafts),
        total_todos=dms_total + total_anomalies + len(pending_drafts),
        morning_briefings=len(morning_briefings),
    )

    return WorkspaceHomeResponse(
        user_id=uid,
        user_name=uname,
        dept_name=dept_name,
        effective_roles=sorted(role_set),
        can_view_sensitive_cost=can_view_cost,
        can_view_receivables=can_view_ar,
        generated_at=datetime.now(UTC).isoformat(),
        counts=counts,
        alerts=alerts,
        dms_approvals=dms_todos,
        anomalies=anomaly_todos,
        pending_drafts=pending_drafts,
        morning_briefings=morning_briefings,
    )
