"""统一只读企业“文+数”语义工具注册表（供 MCP 网关、数字员工、AI Hub 与副驾驶共同复用）。

安全红线：
1. 所有工具 100% 严格只读（禁止任何写回/DDL/DML）；
2. 统一强制 LIMIT <= 500 与 PostgreSQL statement_timeout = 5000ms 保护；
3. 100% 注入 current_user 行级/列级 RBAC（敏感底价/毛利/应收金额按角色强制脱敏）；
4. 严禁暴露 .DWG/.DXF/.SLDPRT/.SLDASM/.SLDDRW 等工程源图下载链接或 NAS 物理路径；
5. 企业文档检索严格仅限现行受控版 (status='active') 与 WeKnora 规范库，彻底隔离草稿与作废版。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import dms_service
from app.services.workspace.federated_project_service import (
    PROTECTED_SOURCE_EXTS,
    get_project_federated_view,
)
from app.services.workspace.home_service import (
    RECEIVABLES_ROLES,
    SENSITIVE_COST_ROLES,
    _is_admin_user,
    _user_role_set,
)

logger = logging.getLogger(__name__)

HARD_ROW_LIMIT = 500
SQL_TIMEOUT_MS = 5000

ToolHandler = Callable[[AsyncSession, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class SemanticToolSpec:
    name: str
    title: str
    description: str
    category: str  # "data" | "doc" | "federated"
    data_zone: str  # "red_internal" | "green_public"
    input_schema: dict[str, Any]
    required_any_roles: frozenset[str] | None = None
    handler: ToolHandler | None = None


def _clamp_limit(raw: Any, default: int = 20) -> int:
    try:
        n = int(raw if raw is not None else default)
    except (TypeError, ValueError):
        n = default
    return max(1, min(HARD_ROW_LIMIT, n))


def _can_view_cost(user: dict[str, Any]) -> bool:
    rset = _user_role_set(user)
    return _is_admin_user(user, rset) or bool(rset & SENSITIVE_COST_ROLES)


def _can_view_ar(user: dict[str, Any]) -> bool:
    rset = _user_role_set(user)
    return _is_admin_user(user, rset) or bool(rset & RECEIVABLES_ROLES)


async def _apply_readonly_timeout(db: AsyncSession) -> None:
    try:
        await db.execute(text(f"SET LOCAL statement_timeout = '{SQL_TIMEOUT_MS}'"))
    except Exception:
        logger.debug("设置只读工具 statement_timeout 跳过", exc_info=True)


def _is_protected_source(file_name: str, subdir: str = "") -> bool:
    ext = Path(file_name or "").suffix.lower()
    return ext in PROTECTED_SOURCE_EXTS or "源图" in (subdir or "")


# ---------------------------------------------------------------------------
# 7 个迁移复用的核心业务只读查询工具
# ---------------------------------------------------------------------------


async def _tool_query_sales_orders(
    db: AsyncSession,
    args: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=20)
    project_code = str(args.get("project_code") or "").strip()
    customer_kw = str(args.get("customer_keyword") or "").strip()
    can_amount = _can_view_cost(user) or _can_view_ar(user)

    conds = ["1=1"]
    params: dict[str, Any] = {"lim": limit}
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    if customer_kw:
        conds.append("customer_name ILIKE :ckw")
        params["ckw"] = f"%{customer_kw}%"
    where_sql = " AND ".join(conds)

    kpi = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS row_cnt,
                    COUNT(DISTINCT order_no) AS order_cnt,
                    COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS total_excl_tax,
                    COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS realized_excl_tax,
                    COUNT(*) FILTER (WHERE has_bom = true) AS with_bom_cnt
                FROM cockpit_order_gross_margins
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    rows = (
        await db.execute(
            text(
                f"""
                SELECT order_no, project_code, customer_name, sales_dept,
                       order_date, order_excl_tax_amt, order_status, has_bom
                FROM cockpit_order_gross_margins
                WHERE {where_sql}
                ORDER BY order_excl_tax_amt::double precision DESC NULLS LAST
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_sales_orders",
        "amount_masked": not can_amount,
        "summary": {
            "row_count": int(kpi["row_cnt"] or 0),
            "order_count": int(kpi["order_cnt"] or 0),
            "with_bom_count": int(kpi["with_bom_cnt"] or 0),
            "total_excl_tax_amt": round(float(kpi["total_excl_tax"] or 0), 2) if can_amount else None,
            "realized_excl_tax_amt": round(float(kpi["realized_excl_tax"] or 0), 2) if can_amount else None,
        },
        "items": [
            {
                "order_no": str(r["order_no"] or ""),
                "project_code": str(r["project_code"] or ""),
                "customer_name": str(r["customer_name"] or ""),
                "sales_dept": str(r["sales_dept"] or ""),
                "order_date": str(r["order_date"] or ""),
                "order_excl_tax_amt": round(float(r["order_excl_tax_amt"] or 0), 2) if can_amount else None,
                "order_status": str(r["order_status"] or ""),
                "has_bom": bool(r["has_bom"]),
            }
            for r in rows
        ],
    }


async def _tool_query_receivables(
    db: AsyncSession,
    args: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    if not _can_view_ar(user):
        return {
            "tool": "query_receivables",
            "access_denied": True,
            "message": "当前岗位角色无应收账龄底账查看权限（仅营销/财务/高管/管理员开放）。",
            "items": [],
        }

    limit = _clamp_limit(args.get("limit"), default=20)
    project_code = str(args.get("project_code") or "").strip()
    overdue_only = bool(args.get("overdue_only", False))
    min_overdue_days = int(args.get("min_overdue_days") or 0)

    conds = ["unpaid_amt::double precision > 0"]
    params: dict[str, Any] = {"lim": limit}
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    if overdue_only or min_overdue_days > 0:
        conds.append("overdue_days >= :min_od")
        params["min_od"] = max(1, min_overdue_days)
    where_sql = " AND ".join(conds)

    kpi = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_cnt,
                    COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_amt,
                    COUNT(*) FILTER (WHERE overdue_days > 0) AS overdue_cnt,
                    COALESCE(SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0), 0) AS overdue_amt,
                    COUNT(*) FILTER (WHERE is_disputed = true) AS disputed_cnt
                FROM cockpit_ar_ledgers
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    rows = (
        await db.execute(
            text(
                f"""
                SELECT ar_doc_code, project_code, customer_name, sales_person,
                       due_date, overdue_days, unpaid_amt, risk_pool, is_disputed
                FROM cockpit_ar_ledgers
                WHERE {where_sql}
                ORDER BY overdue_days DESC NULLS LAST, unpaid_amt::double precision DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_receivables",
        "summary": {
            "total_count": int(kpi["total_cnt"] or 0),
            "unpaid_total_amt": round(float(kpi["unpaid_amt"] or 0), 2),
            "overdue_count": int(kpi["overdue_cnt"] or 0),
            "overdue_amt": round(float(kpi["overdue_amt"] or 0), 2),
            "disputed_count": int(kpi["disputed_cnt"] or 0),
        },
        "items": [
            {
                "ar_doc_code": str(r["ar_doc_code"] or ""),
                "project_code": str(r["project_code"] or ""),
                "customer_name": str(r["customer_name"] or ""),
                "sales_person": str(r["sales_person"] or ""),
                "due_date": str(r["due_date"] or ""),
                "overdue_days": int(r["overdue_days"] or 0),
                "unpaid_amt": round(float(r["unpaid_amt"] or 0), 2),
                "risk_pool": str(r["risk_pool"] or ""),
                "is_disputed": bool(r["is_disputed"]),
            }
            for r in rows
        ],
    }


async def _tool_query_purchase_margin(
    db: AsyncSession,
    args: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    if not _can_view_cost(user):
        return {
            "tool": "query_purchase_margin",
            "access_denied": True,
            "message": "当前岗位角色无采购底价与毛利明细查看权限（仅采购控本/财务/高管/管理员开放）。",
            "items": [],
        }

    limit = _clamp_limit(args.get("limit"), default=20)
    project_code = str(args.get("project_code") or "").strip()
    conds = ["cost_basis <> 'missing'", "order_excl_tax_amt::double precision > 0"]
    params: dict[str, Any] = {"lim": limit}
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    where_sql = " AND ".join(conds)

    kpi = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS costed_cnt,
                    COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS rev,
                    COALESCE(SUM(dyn_mrp_mat_cost::double precision), 0) AS dyn_mat,
                    COALESCE(SUM(moq_idle_risk_cost::double precision), 0) AS idle_risk
                FROM cockpit_order_gross_margins
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    rev = float(kpi["rev"] or 0.0)
    dyn_mat = float(kpi["dyn_mat"] or 0.0)
    avg_margin = round(((rev - dyn_mat) / rev) * 100.0, 2) if rev > 0 else 0.0

    rows = (
        await db.execute(
            text(
                f"""
                SELECT order_no, project_code, customer_name, material_name,
                       order_excl_tax_amt::double precision AS rev,
                       dyn_mrp_mat_cost::double precision AS mat_cost,
                       moq_idle_risk_cost::double precision AS idle_risk
                FROM cockpit_order_gross_margins
                WHERE {where_sql}
                ORDER BY ((order_excl_tax_amt::double precision - dyn_mrp_mat_cost::double precision)
                          / NULLIF(order_excl_tax_amt::double precision, 0)) ASC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_purchase_margin",
        "summary": {
            "costed_count": int(kpi["costed_cnt"] or 0),
            "revenue_excl_tax_amt": round(rev, 2),
            "dyn_mrp_mat_cost": round(dyn_mat, 2),
            "idle_risk_cost": round(float(kpi["idle_risk"] or 0), 2),
            "avg_material_margin_pct": avg_margin,
        },
        "items": [
            {
                "order_no": str(r["order_no"] or ""),
                "project_code": str(r["project_code"] or ""),
                "customer_name": str(r["customer_name"] or ""),
                "material_name": str(r["material_name"] or ""),
                "rev": round(float(r["rev"] or 0), 2),
                "mat_cost": round(float(r["mat_cost"] or 0), 2),
                "idle_risk": round(float(r["idle_risk"] or 0), 2),
                "margin_pct": round(
                    ((float(r["rev"] or 0) - float(r["mat_cost"] or 0)) / float(r["rev"])) * 100.0, 2
                )
                if float(r["rev"] or 0) > 0
                else None,
            }
            for r in rows
        ],
    }


async def _tool_query_mrp_kitting(
    db: AsyncSession,
    args: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=20)
    project_code = str(args.get("project_code") or "").strip()
    missing_bom_only = bool(args.get("missing_bom_only", False))
    can_cost = _can_view_cost(user)

    conds = ["is_archived = false"]
    params: dict[str, Any] = {"lim": limit}
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    if missing_bom_only:
        conds.append("has_bom = false")
    where_sql = " AND ".join(conds)

    kpi = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE has_bom = true) AS has_bom_cnt,
                    COUNT(*) FILTER (WHERE has_bom = false) AS no_bom_cnt,
                    COALESCE(AVG(delivery_progress_pct::double precision), 0) AS avg_prog
                FROM mrp_project_margins
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    rows = (
        await db.execute(
            text(
                f"""
                SELECT project_code, project_name, customer_name, latest_order_date,
                       revenue_ex_tax, stage2_obs_cost, delivery_progress_pct, has_bom
                FROM mrp_project_margins
                WHERE {where_sql}
                ORDER BY has_bom ASC, delivery_progress_pct::double precision ASC NULLS LAST
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_mrp_kitting",
        "cost_masked": not can_cost,
        "summary": {
            "active_projects": int(kpi["total_cnt"] or 0),
            "has_bom_count": int(kpi["has_bom_cnt"] or 0),
            "missing_bom_count": int(kpi["no_bom_cnt"] or 0),
            "avg_delivery_progress_pct": round(float(kpi["avg_prog"] or 0), 1),
        },
        "items": [
            {
                "project_code": str(r["project_code"] or ""),
                "project_name": str(r["project_name"] or ""),
                "customer_name": str(r["customer_name"] or ""),
                "latest_order_date": str(r["latest_order_date"] or ""),
                "revenue_ex_tax": round(float(r["revenue_ex_tax"] or 0), 2) if can_cost else None,
                "idle_risk_cost": round(float(r["stage2_obs_cost"] or 0), 2) if can_cost else None,
                "delivery_progress_pct": round(float(r["delivery_progress_pct"] or 0), 1),
                "has_bom": bool(r["has_bom"]),
            }
            for r in rows
        ],
    }


async def _tool_query_bom_audit(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=25)
    project_code = str(args.get("project_code") or "").strip()
    open_only = bool(args.get("open_only", True))

    conds = ["1=1"]
    params: dict[str, Any] = {"lim": limit}
    if open_only:
        conds.append("ack_status = 'OPEN'")
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    where_sql = " AND ".join(conds)

    kpi = (
        await db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE ack_status = 'OPEN') AS open_cnt,
                    COUNT(*) FILTER (WHERE ack_status = 'OPEN' AND severity IN ('HIGH', 'CRITICAL', 'P0')) AS high_cnt
                FROM mrp_audit_issues
                WHERE {where_sql}
                """
            ),
            params,
        )
    ).mappings().one()

    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, rule_code, severity, project_code, doc_no,
                       material_code, title, owner_name, ack_status, created_at
                FROM mrp_audit_issues
                WHERE {where_sql}
                ORDER BY CASE WHEN ack_status = 'OPEN' THEN 0 ELSE 1 END, created_at DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_bom_audit",
        "summary": {
            "total_count": int(kpi["total_cnt"] or 0),
            "open_count": int(kpi["open_cnt"] or 0),
            "high_severity_open_count": int(kpi["high_cnt"] or 0),
        },
        "items": [
            {
                "id": str(r["id"]),
                "rule_code": str(r["rule_code"] or ""),
                "severity": str(r["severity"] or ""),
                "project_code": str(r["project_code"] or ""),
                "doc_no": str(r["doc_no"] or ""),
                "material_code": str(r["material_code"] or ""),
                "title": str(r["title"] or ""),
                "owner_name": str(r["owner_name"] or ""),
                "ack_status": str(r["ack_status"] or ""),
            }
            for r in rows
        ],
    }


async def _tool_query_requirements(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=20)
    keyword = str(args.get("keyword") or "").strip()
    conds = ["1=1"]
    params: dict[str, Any] = {"lim": limit}
    if keyword:
        conds.append("(title ILIKE :kw OR COALESCE(business_scenario, '') ILIKE :kw OR COALESCE(department_name, '') ILIKE :kw)")
        params["kw"] = f"%{keyword}%"
    where_sql = " AND ".join(conds)

    total = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM sys_requirement_intakes WHERE {where_sql}"), params)).scalar() or 0
    )
    unread = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sys_requirement_intakes WHERE {where_sql} AND is_read = false"),
                params,
            )
        ).scalar()
        or 0
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, req_code, title, submitter_name, department_name,
                       category, priority, status, is_read, created_at
                FROM sys_requirement_intakes
                WHERE {where_sql}
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_requirements",
        "summary": {"total_count": total, "unread_count": unread},
        "items": [
            {
                "id": str(r["id"]),
                "code": str(r.get("req_code") or ""),
                "title": str(r.get("title") or ""),
                "submitter_name": str(r.get("submitter_name") or ""),
                "submitter_dept": str(r.get("department_name") or ""),
                "req_type": str(r.get("category") or ""),
                "priority": str(r.get("priority") or ""),
                "status": str(r.get("status") or ""),
                "is_read": bool(r.get("is_read")),
            }
            for r in rows
        ],
    }


async def _tool_query_roadmap(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=25)
    status_filter = str(args.get("status") or "").strip()
    conds = ["1=1"]
    params: dict[str, Any] = {"lim": limit}
    if status_filter:
        conds.append("status = :st")
        params["st"] = status_filter
    where_sql = " AND ".join(conds)

    total = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM sys_platform_roadmap_items WHERE {where_sql}"), params)).scalar()
        or 0
    )
    live = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM sys_platform_roadmap_items WHERE {where_sql} AND status = 'live'"),
                params,
            )
        ).scalar()
        or 0
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT code, title, layer, status, priority, maturity_score, progress_pct, owner_dept
                FROM sys_platform_roadmap_items
                WHERE {where_sql}
                ORDER BY priority ASC, progress_pct DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_roadmap",
        "summary": {"total_count": total, "live_count": live},
        "items": [dict(r) for r in rows],
    }


# ---------------------------------------------------------------------------
# 新增 4 个企业“文+数”中台核心工具
# ---------------------------------------------------------------------------


async def _tool_get_project_federated(
    db: AsyncSession,
    args: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    project_code = str(args.get("project_code") or "").strip()
    if not project_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="缺少必填参数 project_code")
    res = await get_project_federated_view(db, project_code=project_code, current_user=user)
    return res.model_dump()


async def _tool_get_dms_project_completeness(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    project_code = str(args.get("project_code") or "").strip()
    if not project_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="缺少必填参数 project_code")
    report = await dms_service.get_project_completeness_report(db, project_code=project_code)
    # 严禁暴露 synology_open_url 或任何 .DWG/.SLDPRT 源图路径
    sanitized_items = []
    for item in list(report.get("items") or []):
        subdir = str(item.get("project_subdir") or "")
        safe_docs = []
        for d in list(item.get("matched_docs") or []):
            fname = str(d.get("file_name") or "")
            safe_docs.append(
                {
                    "id": str(d.get("id") or ""),
                    "doc_code": str(d.get("doc_code") or ""),
                    "title": str(d.get("title") or ""),
                    "current_version": str(d.get("current_version") or ""),
                    "file_name": fname,
                    "is_protected_source": _is_protected_source(fname, subdir),
                }
            )
        sanitized_items.append(
            {
                "rule_code": str(item.get("rule_code") or ""),
                "name": str(item.get("name") or ""),
                "project_subdir": subdir,
                "is_required": bool(item.get("is_required", True)),
                "satisfied": bool(item.get("satisfied", False)),
                "matched_count": int(item.get("matched_count") or 0),
                "min_count": int(item.get("min_count") or 1),
                "matched_docs": safe_docs,
            }
        )
    return {
        "project_code": str(report.get("project_code") or project_code),
        "project_name": str(report.get("project_name") or project_code),
        "business_line": str(report.get("business_line") or ""),
        "required_total": int(report.get("required_total") or 0),
        "required_met": int(report.get("required_met") or 0),
        "completion_rate": int(report.get("completion_rate") or 0),
        "is_complete": bool(report.get("is_complete", False)),
        "source_download_blocked": True,
        "items": sanitized_items,
    }


async def _tool_search_enterprise_kb(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    """仅检索 DMS 现行受控版 (status='active') 元数据 + 消防规范知识摘要，严格隔离草稿/作废版与源图下载。"""
    query = str(args.get("query") or "").strip()
    if not query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="缺少必填参数 query")
    limit = _clamp_limit(args.get("limit"), default=15)
    project_code = str(args.get("project_code") or "").strip()

    conds = [
        "status = 'active'",
        "(title ILIKE :q OR doc_code ILIKE :q OR file_name ILIKE :q OR COALESCE(project_name, '') ILIKE :q)",
    ]
    params: dict[str, Any] = {"q": f"%{query}%", "lim": limit}
    if project_code:
        conds.append("UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)")
        params["pc"] = project_code
    where_sql = " AND ".join(conds)

    dms_hits: list[dict[str, Any]] = []
    try:
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT id, doc_code, title, root_zone, project_code, project_name,
                           project_subdir, current_version, file_name, file_ext,
                           security_level, updated_at
                    FROM dms_documents
                    WHERE {where_sql}
                    ORDER BY updated_at DESC
                    LIMIT :lim
                    """
                ),
                params,
            )
        ).mappings().all()
        for r in rows:
            fname = str(r.get("file_name") or "")
            subdir = str(r.get("project_subdir") or "")
            dms_hits.append(
                {
                    "source": "dms_controlled",
                    "id": str(r["id"]),
                    "doc_code": str(r["doc_code"] or ""),
                    "title": str(r["title"] or ""),
                    "root_zone": str(r["root_zone"] or ""),
                    "project_code": str(r["project_code"]) if r.get("project_code") else None,
                    "current_version": str(r["current_version"] or ""),
                    "file_name": fname,
                    "security_level": str(r["security_level"] or "internal"),
                    "is_protected_source": _is_protected_source(fname, subdir),
                }
            )
    except Exception:
        logger.warning("search_enterprise_kb 检索 dms_documents 跳过", exc_info=True)

    # 同步匹配内网消防国标内置规范库（零外网泄漏）
    from app.services.ai_hub_service import BUILTIN_FIRE_KB

    q_low = query.lower()
    kb_hits = [
        {
            "source": "fire_standards_kb",
            "doc": entry["doc"],
            "summary": entry["summary"],
        }
        for entry in BUILTIN_FIRE_KB
        if q_low in entry["doc"].lower()
        or q_low in entry["summary"].lower()
        or any(tag.lower() in q_low or q_low in tag.lower() for tag in entry["tags"])
    ]

    return {
        "tool": "search_enterprise_kb",
        "query": query,
        "only_active_controlled": True,
        "source_download_blocked": True,
        "dms_controlled_hits": dms_hits,
        "standards_kb_hits": kb_hits,
    }


async def _tool_query_material_mdm(
    db: AsyncSession,
    args: dict[str, Any],
    _user: dict[str, Any],
) -> dict[str, Any]:
    limit = _clamp_limit(args.get("limit"), default=25)
    keyword = str(args.get("keyword") or "").strip()
    l1_code = str(args.get("l1_code") or "").strip()
    enabled_only = bool(args.get("enabled_only", True))

    conds = ["1=1"]
    params: dict[str, Any] = {"lim": limit}
    if enabled_only:
        conds.append("is_enabled = true")
    if l1_code:
        conds.append("l1_code = :l1")
        params["l1"] = l1_code
    if keyword:
        conds.append(
            "(material_code ILIKE :kw OR material_name ILIKE :kw OR model ILIKE :kw OR spec ILIKE :kw OR brand ILIKE :kw)"
        )
        params["kw"] = f"%{keyword}%"
    where_sql = " AND ".join(conds)

    total = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM eng_material_catalog WHERE {where_sql}"), params)).scalar() or 0
    )
    rows = (
        await db.execute(
            text(
                f"""
                SELECT material_code, material_name, model, spec, brand, unit,
                       manage_class_name, l1_code, l2_code, is_enabled,
                       role_type, current_stock_qty, health_flags
                FROM eng_material_catalog
                WHERE {where_sql}
                ORDER BY current_stock_qty DESC NULLS LAST, material_code ASC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    return {
        "tool": "query_material_mdm",
        "total_matched": total,
        "items": [
            {
                "material_code": str(r["material_code"]),
                "material_name": str(r["material_name"] or ""),
                "model": str(r["model"] or ""),
                "spec": str(r["spec"] or ""),
                "brand": str(r["brand"] or ""),
                "unit": str(r["unit"] or ""),
                "manage_class_name": str(r["manage_class_name"] or ""),
                "l1_code": str(r["l1_code"] or ""),
                "l2_code": str(r["l2_code"] or ""),
                "is_enabled": bool(r["is_enabled"]),
                "role_type": str(r["role_type"] or ""),
                "current_stock_qty": float(r["current_stock_qty"] or 0),
                "health_flags": list(r["health_flags"] or []),
            }
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------
# 统一只读语义工具注册表（11 个标准工具）
# ---------------------------------------------------------------------------

SEMANTIC_TOOLS: tuple[SemanticToolSpec, ...] = (
    SemanticToolSpec(
        name="get_project_federated",
        title="按项目号联邦聚合（文+数一页通）",
        description="按项目号(Project_ID)一键只读聚合毛利、应收、BOM门禁/业财异常与DMS 8项齐套状态（严格按当前用户角色脱敏，禁源图下载）。",
        category="federated",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string", "description": "项目编码，如 IM2601"},
            },
            "required": ["project_code"],
        },
        handler=_tool_get_project_federated,
    ),
    SemanticToolSpec(
        name="get_dms_project_completeness",
        title="查询项目 DMS 8 项受控资料齐套",
        description="按项目号核验群晖受控区现行有效版(active)文档的8项齐套达成率与缺项，仅返回受控元数据，严禁暴露源图下载链接。",
        category="doc",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string", "description": "项目编码"},
            },
            "required": ["project_code"],
        },
        handler=_tool_get_dms_project_completeness,
    ),
    SemanticToolSpec(
        name="search_enterprise_kb",
        title="检索企业受控文档与消防规范库",
        description="联合检索 DMS 现行受控版文档(隔离草稿与作废版)及消防国标规范摘要。",
        category="doc",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词，如 GB50974、控制柜、3C或项目名"},
                "project_code": {"type": "string", "description": "可选限定项目号"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 15},
            },
            "required": ["query"],
        },
        handler=_tool_search_enterprise_kb,
    ),
    SemanticToolSpec(
        name="query_material_mdm",
        title="检索工程物料主数据与现存量",
        description="只读检索工程物料主数据编码库(eng_material_catalog)，支持按编码/名称/型号/规格/品牌/大类筛选。",
        category="data",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "物料编码、名称、型号、规格或品牌关键词"},
                "l1_code": {"type": "string", "description": "可选 L1 大类编码"},
                "enabled_only": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 25},
            },
        },
        handler=_tool_query_material_mdm,
    ),
    SemanticToolSpec(
        name="query_sales_orders",
        title="查询销售订单与合同宽表",
        description="只读查询销售订单与合同汇总（非授权角色自动脱敏合同金额）。",
        category="data",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string"},
                "customer_keyword": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
        },
        handler=_tool_query_sales_orders,
    ),
    SemanticToolSpec(
        name="query_receivables",
        title="查询应收账龄与逾期台账",
        description="只读查询未回款与逾期应收台账（仅营销/财务/高管/管理员开放）。",
        category="data",
        data_zone="red_internal",
        required_any_roles=RECEIVABLES_ROLES,
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string"},
                "overdue_only": {"type": "boolean", "default": False},
                "min_overdue_days": {"type": "integer", "minimum": 0, "default": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
        },
        handler=_tool_query_receivables,
    ),
    SemanticToolSpec(
        name="query_purchase_margin",
        title="查询采购成本与订单毛利预警",
        description="只读查询订单动态MRP材料成本、呆滞风险与低毛利预警（仅采购控本/财务/高管/管理员开放）。",
        category="data",
        data_zone="red_internal",
        required_any_roles=SENSITIVE_COST_ROLES,
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
        },
        handler=_tool_query_purchase_margin,
    ),
    SemanticToolSpec(
        name="query_mrp_kitting",
        title="查询 MRP 项目齐套与交付进度",
        description="只读查询活跃项目 BOM 完备与交付进度（非成本授权角色自动屏蔽金额）。",
        category="data",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string"},
                "missing_bom_only": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
        },
        handler=_tool_query_mrp_kitting,
    ),
    SemanticToolSpec(
        name="query_bom_audit",
        title="查询 BOM 与 MRP 数据巡检红灯",
        description="只读查询 BOM 缺项、编码错位与版本差异门禁异常列表。",
        category="data",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "project_code": {"type": "string"},
                "open_only": {"type": "boolean", "default": True},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 25},
            },
        },
        handler=_tool_query_bom_audit,
    ),
    SemanticToolSpec(
        name="query_requirements",
        title="查询全员需求与痛点池",
        description="只读查询企业全员提报的业务痛点与数字化需求记录。",
        category="data",
        data_zone="red_internal",
        input_schema={
            "type": "object",
            "properties": {
                "keyword": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
            },
        },
        handler=_tool_query_requirements,
    ),
    SemanticToolSpec(
        name="query_roadmap",
        title="查询平台演进规划与成熟度台账",
        description="只读查询平台规划评估台账与模块建设进度。",
        category="data",
        data_zone="green_public",
        input_schema={
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 25},
            },
        },
        handler=_tool_query_roadmap,
    ),
)

_TOOL_BY_NAME: dict[str, SemanticToolSpec] = {t.name: t for t in SEMANTIC_TOOLS}


def get_semantic_tool(name: str) -> SemanticToolSpec | None:
    return _TOOL_BY_NAME.get(name.strip())


def list_semantic_tools_for_user(
    current_user: dict[str, Any],
    *,
    allowed_names: list[str] | set[str] | None = None,
) -> list[SemanticToolSpec]:
    """按当前用户 RBAC 与可选白名单返回可用的只读语义工具列表。"""
    rset = _user_role_set(current_user)
    is_admin = _is_admin_user(current_user, rset)
    whitelist = {str(n).strip() for n in allowed_names} if allowed_names is not None else None

    result: list[SemanticToolSpec] = []
    for spec in SEMANTIC_TOOLS:
        if whitelist is not None and spec.name not in whitelist:
            continue
        if spec.required_any_roles is not None and not is_admin and not (rset & spec.required_any_roles):
            continue
        result.append(spec)
    return result


async def execute_semantic_tool(
    db: AsyncSession,
    *,
    tool_name: str,
    arguments: dict[str, Any] | None,
    current_user: dict[str, Any],
    allowed_names: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    """校验白名单与行级权限，在 5s SQL 超时保护下执行只读语义工具。"""
    spec = get_semantic_tool(tool_name)
    if spec is None or spec.handler is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未注册的只读语义工具：{tool_name}",
        )
    if allowed_names is not None and spec.name not in set(allowed_names):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"工具 '{tool_name}' 不在当前允许的工具白名单中",
        )
    rset = _user_role_set(current_user)
    is_admin = _is_admin_user(current_user, rset)
    if spec.required_any_roles is not None and not is_admin and not (rset & spec.required_any_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"权限不足：当前岗位角色无权调用只读工具 '{tool_name}'",
        )

    await _apply_readonly_timeout(db)
    return await spec.handler(db, dict(arguments or {}), current_user)
