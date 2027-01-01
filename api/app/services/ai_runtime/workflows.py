"""首批 3 个确定性数字员工巡检流（日常 80% 高频确定性规则 + 只读语义工具，零写回 ERP）。

- DE-ENG-01：项目齐套与 BOM 异常巡检（发现缺项/红灯自动生成整改提醒草稿 draft_pending_review）
- DE-MKT-01：逾期应收催收草稿流（按账龄生成三档催收话术草稿，强制挂起待人工确认）
- DE-FIN-01：每日同步与业财异常晨报（生成结构化晨报，直接推送至个人工作台晨报卡）
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ai_runtime.tool_registry import execute_semantic_tool

logger = logging.getLogger(__name__)

DETERMINISTIC_WORKFLOW_CODES: frozenset[str] = frozenset({"DE-ENG-01", "DE-MKT-01", "DE-FIN-01"})


@dataclass
class WorkflowOutcome:
    status: str  # "completed" | "draft_pending_review"
    output_summary: str
    structured_output: dict[str, Any]
    draft_action_type: str | None = None
    draft_payload: dict[str, Any] | None = None
    tools_used: list[str] | None = None


async def run_de_eng_01_workflow(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    allowed_tools: list[str],
    project_code: str | None = None,
    force_draft: bool = False,
) -> WorkflowOutcome:
    """DE-ENG-01：项目 DMS 8 项齐套 + BOM 门禁异常确定性巡检。"""
    tools_used: list[str] = []
    bom_data = await execute_semantic_tool(
        db,
        tool_name="query_bom_audit",
        arguments={"project_code": project_code or "", "open_only": True, "limit": 30},
        current_user=current_user,
        allowed_names=allowed_tools,
    )
    tools_used.append("query_bom_audit")

    bom_summary = bom_data.get("summary") or {}
    open_bom_cnt = int(bom_summary.get("open_count") or 0)
    high_bom_cnt = int(bom_summary.get("high_severity_open_count") or 0)
    bom_items = list(bom_data.get("items") or [])

    # 确定待核验 DMS 齐套的目标项目列表（优先用户指定，其次取最近有受控文档或 BOM 异常的 Top 5 项目）
    target_projects: list[str] = []
    if project_code and project_code.strip():
        target_projects.append(project_code.strip())
    else:
        for bi in bom_items:
            pc = str(bi.get("project_code") or "").strip()
            if pc and pc not in target_projects:
                target_projects.append(pc)
            if len(target_projects) >= 3:
                break
        if len(target_projects) < 5:
            try:
                rows = (
                    await db.execute(
                        text(
                            """
                            SELECT DISTINCT project_code
                            FROM dms_documents
                            WHERE root_zone = 'PROJ_项目交付主库'
                              AND status = 'active'
                              AND project_code IS NOT NULL
                              AND project_code <> ''
                            ORDER BY project_code DESC
                            LIMIT 5
                            """
                        )
                    )
                ).scalars().all()
                for pc in rows:
                    clean = str(pc or "").strip()
                    if clean and clean not in target_projects:
                        target_projects.append(clean)
                    if len(target_projects) >= 5:
                        break
            except Exception:
                logger.debug("DE-ENG-01 读取 DMS 项目清单跳过", exc_info=True)

    completeness_reports: list[dict[str, Any]] = []
    incomplete_projects: list[dict[str, Any]] = []
    if "get_dms_project_completeness" in allowed_tools:
        for pc in target_projects:
            rep = await execute_semantic_tool(
                db,
                tool_name="get_dms_project_completeness",
                arguments={"project_code": pc},
                current_user=current_user,
                allowed_names=allowed_tools,
            )
            if "get_dms_project_completeness" not in tools_used:
                tools_used.append("get_dms_project_completeness")
            missing_req = [
                str(i["name"])
                for i in list(rep.get("items") or [])
                if i.get("is_required") and not i.get("satisfied")
            ]
            entry = {
                "project_code": rep.get("project_code"),
                "project_name": rep.get("project_name"),
                "completion_rate": rep.get("completion_rate", 0),
                "required_met": rep.get("required_met", 0),
                "required_total": rep.get("required_total", 0),
                "is_complete": bool(rep.get("is_complete", False)),
                "missing_required_items": missing_req,
            }
            completeness_reports.append(entry)
            if not entry["is_complete"]:
                incomplete_projects.append(entry)

    highlights = [
        f"BOM 门禁未闭环红灯 {open_bom_cnt} 项（高危 {high_bom_cnt} 项）",
        f"核验受控项目 {len(completeness_reports)} 个，其中齐套缺项 {len(incomplete_projects)} 个",
    ]
    if incomplete_projects:
        top = incomplete_projects[0]
        highlights.append(
            f"重点缺项项目 {top['project_code']}（达成率 {top['completion_rate']}%）：缺 {', '.join(top['missing_required_items'][:3])}"
        )

    need_draft = open_bom_cnt > 0 or len(incomplete_projects) > 0 or force_draft
    structured = {
        "workflow": "de_eng_01_bom_and_dms_completeness",
        "project_scope": project_code or "ALL_ACTIVE",
        "bom_open_count": open_bom_cnt,
        "bom_high_count": high_bom_cnt,
        "bom_sample_issues": bom_items[:10],
        "dms_projects_checked": len(completeness_reports),
        "dms_incomplete_count": len(incomplete_projects),
        "dms_reports": completeness_reports,
        "source_download_blocked": True,
        "highlights": highlights,
    }

    if need_draft:
        notice_targets = [
            {
                "project_code": p["project_code"],
                "project_name": p["project_name"],
                "missing_items": p["missing_required_items"],
                "suggested_action": "请项目负责人与设计工程师在群晖受控区补交缺项并走文控移交审批（严禁直接外发原图）",
            }
            for p in incomplete_projects[:8]
        ]
        if not notice_targets and force_draft:
            notice_targets.append(
                {
                    "project_code": project_code or "IM26-DEMO",
                    "project_name": "试跑示例项目",
                    "missing_items": ["正式发布图纸（PDF 交付版）", "出厂检验报告 / 合格证（FAT）"],
                    "suggested_action": "试跑演练草稿：确认后记录工程齐套催办回执（不修改 ERP 数据）",
                }
            )
        summary = (
            f"【工程巡检待确认草稿】检出 BOM 门禁未闭环 {open_bom_cnt} 项、DMS 受控资料缺项项目 {len(incomplete_projects)} 个，"
            "已起草工程整改与资料补交提醒草稿，请工程主管复核确认。"
        )
        return WorkflowOutcome(
            status="draft_pending_review",
            output_summary=summary,
            structured_output=structured,
            draft_action_type="engineering_rectify_notice",
            draft_payload={
                "channel": "dingtalk_work_notice_draft",
                "target_department": "工程技术中心",
                "bom_issue_count": open_bom_cnt,
                "incomplete_projects": notice_targets,
                "note": "经人工确认后仅留存平台整改任务回执，不直接写回用友 ERP。",
            },
            tools_used=tools_used,
        )

    summary = (
        f"【工程巡检晨报】本次核验 {len(completeness_reports)} 个项目 DMS 8 项齐套与 BOM 门禁，"
        "未发现新增高危红灯或必交资料缺项。"
    )
    return WorkflowOutcome(
        status="completed",
        output_summary=summary,
        structured_output=structured,
        tools_used=tools_used,
    )


def _build_collection_tier(overdue_days: int) -> tuple[str, str]:
    if overdue_days > 90:
        return "L3_升级督办", "尊敬的客户，贵司项目尾款已超期 90 天以上，请尽快核对结算节点并安排本周内回款，我司财务与主管将同步跟进。"
    if overdue_days > 30:
        return "L2_正式催款", "您好，核对到贵司对应项目应收账款已逾期超 30 天，烦请协助确认付款排期并反馈预计到账日期，感谢支持。"
    return "L1_温和提醒", "您好，温馨提醒贵司对应项目款项已过约定到期日，如已安排付款请告知水单，若需补充开票/验收资料我们立即配合。"


async def run_de_mkt_01_workflow(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    allowed_tools: list[str],
    project_code: str | None = None,
    min_overdue_days: int = 1,
    force_draft: bool = False,
) -> WorkflowOutcome:
    """DE-MKT-01：逾期应收账龄巡检与三档催收话术草稿生成（强制人工确认，绝不自动外发）。"""
    ar_data = await execute_semantic_tool(
        db,
        tool_name="query_receivables",
        arguments={
            "project_code": project_code or "",
            "overdue_only": True,
            "min_overdue_days": min_overdue_days,
            "limit": 25,
        },
        current_user=current_user,
        allowed_names=allowed_tools,
    )
    summary_stats = ar_data.get("summary") or {}
    items = list(ar_data.get("items") or [])
    overdue_cnt = int(summary_stats.get("overdue_count") or len(items))
    overdue_amt = float(summary_stats.get("overdue_amt") or 0.0)

    draft_messages: list[dict[str, Any]] = []
    for row in items[:10]:
        od = int(row.get("overdue_days") or 0)
        tier, template = _build_collection_tier(od)
        draft_messages.append(
            {
                "ar_doc_code": row.get("ar_doc_code"),
                "project_code": row.get("project_code"),
                "customer_name": row.get("customer_name"),
                "sales_person": row.get("sales_person"),
                "overdue_days": od,
                "unpaid_amt": row.get("unpaid_amt"),
                "tier": tier,
                "draft_message": template,
            }
        )

    if not draft_messages and force_draft:
        tier, template = _build_collection_tier(45)
        draft_messages.append(
            {
                "ar_doc_code": "AR-DEMO-001",
                "project_code": project_code or "IM26-DEMO",
                "customer_name": "示例储能总包客户（演练）",
                "sales_person": str(current_user.get("name") or "营销跟单员"),
                "overdue_days": 45,
                "unpaid_amt": 185000.0,
                "tier": tier,
                "draft_message": template,
            }
        )

    highlights = [
        f"扫描逾期未回款台账 {overdue_cnt} 笔，逾期金额 ¥{overdue_amt:,.2f}",
        f"已起草标准化分级催收话术草稿 {len(draft_messages)} 份（严格等待业务员/财务人工复核）",
    ]
    structured = {
        "workflow": "de_mkt_01_ar_collection_draft",
        "project_scope": project_code or "ALL_OVERDUE",
        "overdue_count": overdue_cnt,
        "overdue_amt": round(overdue_amt, 2),
        "draft_count": len(draft_messages),
        "highlights": highlights,
    }

    if draft_messages:
        return WorkflowOutcome(
            status="draft_pending_review",
            output_summary=(
                f"【应收催收待确认草稿】识别逾期应收 {overdue_cnt} 笔（¥{overdue_amt:,.2f}），"
                f"已按账龄分级生成 {len(draft_messages)} 份催收跟单草稿，请人工核对无争议后再确认发出。"
            ),
            structured_output=structured,
            draft_action_type="ar_collection_draft",
            draft_payload={
                "channel": "sales_collection_follow_up",
                "total_drafts": len(draft_messages),
                "items": draft_messages,
                "safety_rule": "人工审批通过前严禁自动发送给客户，亦不回写用友应收单据。",
            },
            tools_used=["query_receivables"],
        )

    return WorkflowOutcome(
        status="completed",
        output_summary="【应收巡检完成】当前筛选范围内无逾期未回款台账，无需生成催收草稿。",
        structured_output=structured,
        tools_used=["query_receivables"],
    )


async def run_de_fin_01_workflow(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    allowed_tools: list[str],
) -> WorkflowOutcome:
    """DE-FIN-01：每日同步健康度、跨部门业财异常、BOM 红灯与需求池晨报。"""
    tools_used: list[str] = []
    bom_data = await execute_semantic_tool(
        db,
        tool_name="query_bom_audit",
        arguments={"open_only": True, "limit": 20},
        current_user=current_user,
        allowed_names=allowed_tools,
    )
    tools_used.append("query_bom_audit")

    req_data = await execute_semantic_tool(
        db,
        tool_name="query_requirements",
        arguments={"limit": 10},
        current_user=current_user,
        allowed_names=allowed_tools,
    )
    tools_used.append("query_requirements")

    ar_overdue_cnt = 0
    ar_overdue_amt = 0.0
    if "query_receivables" in allowed_tools:
        try:
            ar_data = await execute_semantic_tool(
                db,
                tool_name="query_receivables",
                arguments={"overdue_only": True, "limit": 10},
                current_user=current_user,
                allowed_names=allowed_tools,
            )
            tools_used.append("query_receivables")
            if not ar_data.get("access_denied"):
                ar_sum = ar_data.get("summary") or {}
                ar_overdue_cnt = int(ar_sum.get("overdue_count") or 0)
                ar_overdue_amt = float(ar_sum.get("overdue_amt") or 0.0)
        except Exception:
            logger.debug("DE-FIN-01 跳过应收汇总（角色无权限）", exc_info=True)

    # 聚合业财异常分布与最近同步水位线（严格只读）
    anom_by_role: dict[str, int] = {}
    anom_open_total = 0
    latest_sync_at: str | None = None
    try:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT COALESCE(owner_role, 'unknown') AS owner_role, COUNT(*) AS cnt
                    FROM sync_ys_anomalies
                    WHERE status IN ('open', 'in_progress')
                    GROUP BY owner_role
                    ORDER BY cnt DESC
                    """
                )
            )
        ).mappings().all()
        for r in rows:
            cnt = int(r["cnt"] or 0)
            anom_by_role[str(r["owner_role"])] = cnt
            anom_open_total += cnt
    except Exception:
        logger.debug("DE-FIN-01 聚合 sync_ys_anomalies 跳过", exc_info=True)

    try:
        last_dt = (
            await db.execute(
                text("SELECT MAX(last_run_at) FROM sync_ys_unit_configs")
            )
        ).scalar_one_or_none()
        latest_sync_at = last_dt.isoformat() if last_dt else None
    except Exception:
        logger.debug("DE-FIN-01 读取同步水位线跳过", exc_info=True)

    bom_open = int((bom_data.get("summary") or {}).get("open_count") or 0)
    req_unread = int((req_data.get("summary") or {}).get("unread_count") or 0)
    req_total = int((req_data.get("summary") or {}).get("total_count") or 0)

    highlights = [
        f"跨部门未闭环业财异常 {anom_open_total} 项，BOM 门禁红灯 {bom_open} 项",
        f"逾期应收敞口 {ar_overdue_cnt} 笔（¥{ar_overdue_amt:,.2f}）",
        f"全员需求池累计 {req_total} 条，其中待阅办 {req_unread} 条",
        f"用友最近同步水位线：{latest_sync_at or '开发库只读/待同步'}",
    ]
    summary = (
        f"【每日业财与同步晨报】业财未闭环异常 {anom_open_total} 项、BOM 红灯 {bom_open} 项、"
        f"逾期应收 {ar_overdue_cnt} 笔（¥{ar_overdue_amt:,.2f}）、待阅办全员需求 {req_unread} 条。"
    )
    return WorkflowOutcome(
        status="completed",
        output_summary=summary,
        structured_output={
            "workflow": "de_fin_01_daily_finance_sync_briefing",
            "anomalies_open_total": anom_open_total,
            "anomalies_by_owner_role": anom_by_role,
            "bom_open_count": bom_open,
            "ar_overdue_count": ar_overdue_cnt,
            "ar_overdue_amt": round(ar_overdue_amt, 2),
            "requirements_total": req_total,
            "requirements_unread": req_unread,
            "latest_sync_at": latest_sync_at,
            "highlights": highlights,
        },
        tools_used=tools_used,
    )
