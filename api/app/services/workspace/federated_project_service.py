"""按项目号 Project_ID 联邦只读聚合服务（毛利 + 应收 + BOM 门禁 + DMS 8 项齐套）。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.workspace import (
    FederatedAnomalyEntry,
    FederatedBomSection,
    FederatedDmsChecklistItem,
    FederatedDmsCompletenessSection,
    FederatedDmsDocRef,
    FederatedMarginSection,
    FederatedReceivablesSection,
    ProjectFederatedResponse,
)
from app.services import dms_service
from app.services.workspace.home_service import (
    RECEIVABLES_ROLES,
    SENSITIVE_COST_ROLES,
    _is_admin_user,
    _user_role_set,
)

logger = logging.getLogger(__name__)

# 严禁向任何聚合/AI/FDE 接口暴露下载链接的工程源图后缀
PROTECTED_SOURCE_EXTS: frozenset[str] = frozenset(
    {".dwg", ".dxf", ".sldprt", ".sldasm", ".slddrw", ".step", ".stp", ".iges", ".igs"}
)


def _is_protected_source_file(file_name: str, project_subdir: str) -> bool:
    ext = Path(file_name or "").suffix.lower()
    if ext in PROTECTED_SOURCE_EXTS:
        return True
    return "源图" in (project_subdir or "")


async def get_project_federated_view(
    db: AsyncSession,
    *,
    project_code: str,
    current_user: dict[str, Any],
) -> ProjectFederatedResponse:
    """按项目号联邦聚合毛利、应收、BOM 门禁/异常与 DMS 8 项齐套状态（严格只读与行/列级 RBAC）。"""
    pcode = project_code.strip()
    if not pcode or len(pcode) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="项目号不能为空且长度不得超过 64 字符",
        )

    role_set = _user_role_set(current_user)
    is_admin = _is_admin_user(current_user, role_set)
    can_view_cost = is_admin or bool(role_set & SENSITIVE_COST_ROLES)
    can_view_ar = is_admin or bool(role_set & RECEIVABLES_ROLES)

    # 只读查询 5 秒超时保护
    try:
        await db.execute(text("SET LOCAL statement_timeout = '5000'"))
    except Exception:
        logger.debug("设置 statement_timeout 跳过", exc_info=True)

    project_name = pcode
    customer_name: str | None = None
    business_line: str | None = None
    found_in_erp = False

    # 1. 销售与毛利宽表（cockpit_order_gross_margins + mrp_project_margins）
    margin_section = FederatedMarginSection(
        cost_masked=not can_view_cost,
        mask_reason=None if can_view_cost else "当前岗位角色无采购底价/毛利查看权限，成本与毛利字段已自动脱敏",
    )
    try:
        gm_row = (
            await db.execute(
                text(
                    """
                    SELECT
                        COUNT(*) AS line_cnt,
                        COUNT(DISTINCT order_no) AS order_cnt,
                        MAX(customer_name) AS customer_name,
                        MAX(order_date) AS latest_order_date,
                        COALESCE(SUM(order_excl_tax_amt::double precision), 0) AS order_excl_tax,
                        COALESCE(SUM(realized_excl_tax_amt::double precision), 0) AS realized_excl_tax,
                        COALESCE(SUM(dyn_mrp_mat_cost::double precision) FILTER (WHERE cost_basis <> 'missing'), 0) AS dyn_mat_cost,
                        COALESCE(SUM(order_excl_tax_amt::double precision) FILTER (WHERE cost_basis <> 'missing'), 0) AS costed_rev,
                        COALESCE(SUM(moq_idle_risk_cost::double precision), 0) AS idle_risk,
                        BOOL_OR(COALESCE(has_bom, false)) AS any_bom
                    FROM cockpit_order_gross_margins
                    WHERE UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)
                    """
                ),
                {"pc": pcode},
            )
        ).mappings().first()

        mrp_row = (
            await db.execute(
                text(
                    """
                    SELECT project_name, customer_name, latest_order_date,
                           revenue_ex_tax, stage1_mat_cost, stage2_obs_cost,
                           delivery_progress_pct, has_bom
                    FROM mrp_project_margins
                    WHERE UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)
                    ORDER BY is_archived ASC, latest_order_date DESC NULLS LAST
                    LIMIT 1
                    """
                ),
                {"pc": pcode},
            )
        ).mappings().first()

        line_cnt = int((gm_row or {}).get("line_cnt") or 0)
        order_cnt = int((gm_row or {}).get("order_cnt") or 0)
        if line_cnt > 0 or mrp_row is not None:
            found_in_erp = True

        if mrp_row:
            if mrp_row.get("project_name"):
                project_name = str(mrp_row["project_name"]).strip() or pcode
            if mrp_row.get("customer_name"):
                customer_name = str(mrp_row["customer_name"]).strip() or None
        if not customer_name and gm_row and gm_row.get("customer_name"):
            customer_name = str(gm_row["customer_name"]).strip() or None

        order_rev = float((gm_row or {}).get("order_excl_tax") or 0.0)
        realized_rev = float((gm_row or {}).get("realized_excl_tax") or 0.0)
        costed_rev = float((gm_row or {}).get("costed_rev") or 0.0)
        dyn_mat = float((gm_row or {}).get("dyn_mat_cost") or 0.0)
        idle_risk = float((gm_row or {}).get("idle_risk") or 0.0)

        if order_rev == 0.0 and mrp_row and mrp_row.get("revenue_ex_tax") is not None:
            order_rev = float(mrp_row["revenue_ex_tax"] or 0.0)
        if dyn_mat == 0.0 and mrp_row and mrp_row.get("stage1_mat_cost") is not None:
            dyn_mat = float(mrp_row["stage1_mat_cost"] or 0.0)
            costed_rev = order_rev
        if idle_risk == 0.0 and mrp_row and mrp_row.get("stage2_obs_cost") is not None:
            idle_risk = float(mrp_row["stage2_obs_cost"] or 0.0)

        gm_pct = (
            round(((costed_rev - dyn_mat) / costed_rev) * 100.0, 2)
            if costed_rev > 0
            else None
        )
        delivery_pct = (
            round(float(mrp_row["delivery_progress_pct"]), 1)
            if mrp_row and mrp_row.get("delivery_progress_pct") is not None
            else None
        )
        has_bom = (
            bool(mrp_row["has_bom"])
            if mrp_row and mrp_row.get("has_bom") is not None
            else (bool(gm_row["any_bom"]) if gm_row and line_cnt > 0 else None)
        )
        latest_date = (
            str(gm_row["latest_order_date"])
            if gm_row and gm_row.get("latest_order_date")
            else (str(mrp_row["latest_order_date"]) if mrp_row and mrp_row.get("latest_order_date") else None)
        )

        # 合同金额对营销/财务/高管/采购/管理员可见；成本与毛利仅对 sensitive_price_access 角色可见
        can_view_order_amt = can_view_cost or can_view_ar
        margin_section = FederatedMarginSection(
            order_count=order_cnt,
            line_count=line_cnt,
            order_excl_tax_amt=round(order_rev, 2) if (found_in_erp and can_view_order_amt) else None,
            realized_excl_tax_amt=round(realized_rev, 2) if (found_in_erp and can_view_order_amt) else None,
            dyn_mrp_mat_cost=round(dyn_mat, 2) if (found_in_erp and can_view_cost) else None,
            idle_risk_cost=round(idle_risk, 2) if (found_in_erp and can_view_cost) else None,
            gross_margin_pct=gm_pct if (found_in_erp and can_view_cost) else None,
            delivery_progress_pct=delivery_pct,
            has_bom=has_bom,
            latest_order_date=latest_date,
            cost_masked=not can_view_cost,
            mask_reason=None if can_view_cost else "当前岗位角色无采购底价/毛利查看权限，成本与毛利字段已自动脱敏",
        )
    except Exception:
        logger.warning("联邦聚合毛利宽表跳过 project_code=%s", pcode, exc_info=True)

    # 2. 应收与逾期（cockpit_ar_ledgers）
    ar_section = FederatedReceivablesSection(
        ar_masked=not can_view_ar,
        mask_reason=None if can_view_ar else "当前岗位角色无应收账龄底账查看权限，金额字段已自动脱敏",
    )
    try:
        ar_row = (
            await db.execute(
                text(
                    """
                    SELECT
                        COUNT(*) AS ledger_cnt,
                        COALESCE(SUM(unpaid_amt::double precision), 0) AS unpaid_total,
                        COUNT(*) FILTER (WHERE overdue_days > 0 AND unpaid_amt::double precision > 0) AS overdue_cnt,
                        COALESCE(SUM(unpaid_amt::double precision) FILTER (WHERE overdue_days > 0 AND unpaid_amt::double precision > 0), 0) AS overdue_amt,
                        COALESCE(MAX(overdue_days) FILTER (WHERE unpaid_amt::double precision > 0), 0) AS max_overdue_days,
                        COUNT(*) FILTER (WHERE is_disputed = true) AS disputed_cnt,
                        MAX(customer_name) AS customer_name
                    FROM cockpit_ar_ledgers
                    WHERE UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)
                    """
                ),
                {"pc": pcode},
            )
        ).mappings().first()
        ledger_cnt = int((ar_row or {}).get("ledger_cnt") or 0)
        if ledger_cnt > 0:
            found_in_erp = True
            if not customer_name and ar_row and ar_row.get("customer_name"):
                customer_name = str(ar_row["customer_name"]).strip() or None
        ar_section = FederatedReceivablesSection(
            ledger_count=ledger_cnt,
            unpaid_total_amt=round(float((ar_row or {}).get("unpaid_total") or 0.0), 2) if can_view_ar else None,
            overdue_count=int((ar_row or {}).get("overdue_cnt") or 0),
            overdue_unpaid_amt=round(float((ar_row or {}).get("overdue_amt") or 0.0), 2) if can_view_ar else None,
            max_overdue_days=int((ar_row or {}).get("max_overdue_days") or 0),
            disputed_count=int((ar_row or {}).get("disputed_cnt") or 0),
            ar_masked=not can_view_ar,
            mask_reason=None if can_view_ar else "当前岗位角色无应收账龄底账查看权限，金额字段已自动脱敏",
        )
    except Exception:
        logger.warning("联邦聚合应收台账跳过 project_code=%s", pcode, exc_info=True)

    # 3. BOM 门禁与业财异常（mrp_audit_issues + sync_ys_anomalies，各上限 50 条）
    anomaly_entries: list[FederatedAnomalyEntry] = []
    open_bom_issues = 0
    open_ys_anomalies = 0
    try:
        bom_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, rule_code, severity, title, doc_no, owner_name, ack_status
                    FROM mrp_audit_issues
                    WHERE UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)
                      AND ack_status = 'OPEN'
                    ORDER BY created_at DESC
                    LIMIT 50
                    """
                ),
                {"pc": pcode},
            )
        ).mappings().all()
        open_bom_issues = len(bom_rows)
        for r in bom_rows:
            anomaly_entries.append(
                FederatedAnomalyEntry(
                    id=str(r["id"]),
                    source="bom_audit",
                    rule_code=str(r["rule_code"]),
                    severity=str(r["severity"]).lower(),
                    title=str(r["title"]),
                    doc_code=str(r["doc_no"]) if r.get("doc_no") else None,
                    owner_name=str(r["owner_name"]) if r.get("owner_name") else None,
                    status=str(r["ack_status"]),
                )
            )
    except Exception:
        logger.warning("联邦聚合 mrp_audit_issues 跳过 project_code=%s", pcode, exc_info=True)

    try:
        ys_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, rule_code, severity, title, doc_code, owner_name, status
                    FROM sync_ys_anomalies
                    WHERE UPPER(TRIM(COALESCE(project_code, ''))) = UPPER(:pc)
                      AND status IN ('open', 'in_progress')
                    ORDER BY detected_at DESC
                    LIMIT 50
                    """
                ),
                {"pc": pcode},
            )
        ).mappings().all()
        open_ys_anomalies = len(ys_rows)
        for r in ys_rows:
            anomaly_entries.append(
                FederatedAnomalyEntry(
                    id=str(r["id"]),
                    source="ys_anomaly",
                    rule_code=str(r["rule_code"]),
                    severity=str(r["severity"]).lower(),
                    title=str(r["title"]),
                    doc_code=str(r["doc_code"]) if r.get("doc_code") else None,
                    owner_name=str(r["owner_name"]) if r.get("owner_name") else None,
                    status=str(r["status"]),
                )
            )
    except Exception:
        logger.warning("联邦聚合 sync_ys_anomalies 跳过 project_code=%s", pcode, exc_info=True)

    # 4. DMS 8 项齐套状态（严格剥离任何源图下载 URL，仅保留受控元数据）
    found_in_dms = False
    dms_section = FederatedDmsCompletenessSection()
    try:
        report = await dms_service.get_project_completeness_report(db, project_code=pcode)
        raw_items = list(report.get("items") or [])
        if project_name == pcode and report.get("project_name"):
            project_name = str(report["project_name"])
        if report.get("business_line"):
            business_line = str(report["business_line"])

        checklist_items: list[FederatedDmsChecklistItem] = []
        for it in raw_items:
            subdir = str(it.get("project_subdir") or "")
            safe_docs: list[FederatedDmsDocRef] = []
            for d in list(it.get("matched_docs") or []):
                fname = str(d.get("file_name") or "")
                found_in_dms = True
                # 严禁返回 synology_open_url 或工程源图下载路径
                safe_docs.append(
                    FederatedDmsDocRef(
                        id=str(d.get("id") or ""),
                        doc_code=str(d.get("doc_code") or ""),
                        title=str(d.get("title") or ""),
                        current_version=str(d.get("current_version") or ""),
                        file_name=fname,
                        is_protected_source=_is_protected_source_file(fname, subdir),
                    )
                )
            checklist_items.append(
                FederatedDmsChecklistItem(
                    rule_code=str(it.get("rule_code") or ""),
                    name=str(it.get("name") or ""),
                    project_subdir=subdir,
                    is_required=bool(it.get("is_required", True)),
                    satisfied=bool(it.get("satisfied", False)),
                    matched_count=int(it.get("matched_count") or 0),
                    min_count=int(it.get("min_count") or 1),
                    matched_docs=safe_docs,
                )
            )
        dms_section = FederatedDmsCompletenessSection(
            required_total=int(report.get("required_total") or 0),
            required_met=int(report.get("required_met") or 0),
            optional_total=int(report.get("optional_total") or 0),
            optional_met=int(report.get("optional_met") or 0),
            completion_rate=int(report.get("completion_rate") or 0),
            is_complete=bool(report.get("is_complete", False)),
            items=checklist_items,
            source_download_blocked=True,
        )
    except Exception:
        logger.warning("联邦聚合 DMS 8 项齐套跳过 project_code=%s", pcode, exc_info=True)

    return ProjectFederatedResponse(
        project_code=pcode,
        project_name=project_name,
        customer_name=customer_name,
        business_line=business_line,
        found_in_erp=found_in_erp,
        found_in_dms=found_in_dms,
        generated_at=datetime.now(UTC).isoformat(),
        margin=margin_section,
        receivables=ar_section,
        bom_and_anomalies=FederatedBomSection(
            open_bom_issues=open_bom_issues,
            open_ys_anomalies=open_ys_anomalies,
            items=anomaly_entries,
        ),
        dms_completeness=dms_section,
    )
