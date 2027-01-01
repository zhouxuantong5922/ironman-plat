"""全局 AI 副驾驶后端服务：自动融合页面上下文（路由/项目号/物料号），统一调度只读语义工具层并写审计日志。"""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.workspace import (
    CopilotAskRequest,
    CopilotAskResponse,
    CopilotTableBlock,
)
from app.services.ai_runtime.ai_hub_adapter import (
    collect_ai_hub_tables_via_registry,
    extract_project_code,
    format_tool_result_as_table,
)
from app.services.ai_runtime.tool_registry import execute_semantic_tool
from app.services.fde_gateway.llm_proxy_service import _write_proxy_audit_log

logger = logging.getLogger(__name__)


def _infer_route_default_tools(pathname: str) -> list[str]:
    p = (pathname or "/").lower()
    if p.startswith("/sales/receivables"):
        return ["receivables", "sales_orders"]
    if p.startswith("/sales"):
        return ["sales_orders", "receivables"]
    if p.startswith("/purchase/gross-margin"):
        return ["purchase_margin", "mrp_kitting"]
    if p.startswith("/purchase/mrp"):
        return ["mrp_kitting", "bom_audit"]
    if p.startswith(("/purchase/bom-gate", "/engineering/bom")):
        return ["bom_audit", "mrp_kitting"]
    if p.startswith("/engineering/materials"):
        return ["material_mdm"]
    if p.startswith("/assets/nas"):
        return ["enterprise_kb"]
    if p.startswith("/finance"):
        return ["purchase_margin", "receivables"]
    return ["sales_orders", "mrp_kitting", "bom_audit"]


async def ask_global_copilot(
    db: AsyncSession,
    *,
    body: CopilotAskRequest,
    current_user: dict[str, Any],
) -> CopilotAskResponse:
    """执行全局侧滑 AI 副驾驶问答/快捷动作，100% 复用统一只读工具注册表与行级 RBAC。"""
    t0 = time.monotonic()
    pcode = (body.project_code or "").strip().upper() or extract_project_code(body.question)
    mat_code = (body.material_code or "").strip()
    action = body.action
    tables: list[CopilotTableBlock] = []
    tools_used: list[str] = []
    answer_lines: list[str] = []
    links: list[dict[str, str]] = [
        {"label": "打开完整 AI 工作台", "route": "/ai-hub"},
        {"label": "前往数字员工中心", "route": "/digital-employees"},
    ]

    if action == "project_federated":
        if not pcode:
            return CopilotAskResponse(
                answer="请先在顶部上下文输入项目号（如 `IM2601`），或在问题中包含项目号，即可一键聚合毛利、应收、BOM 门禁与 DMS 8 项齐套。",
                action=action,
                suggested_links=links,
                latency_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
        raw = await execute_semantic_tool(
            db,
            tool_name="get_project_federated",
            arguments={"project_code": pcode},
            current_user=current_user,
        )
        tools_used.append("get_project_federated")
        tbl = format_tool_result_as_table("project_federated", raw)
        tables.append(CopilotTableBlock(**tbl))
        dms = raw.get("dms_completeness") or {}
        bom = raw.get("bom_and_anomalies") or {}
        margin = raw.get("margin") or {}
        answer_lines.append(
            f"项目 **{pcode}（{raw.get('project_name') or pcode}）** 联邦聚合完成："
            f"DMS 必交齐套 {dms.get('required_met', 0)}/{dms.get('required_total', 0)}（{dms.get('completion_rate', 0)}%），"
            f"BOM 红灯 {bom.get('open_bom_issues', 0)} 项，业财异常 {bom.get('open_ys_anomalies', 0)} 项。"
        )
        if margin.get("cost_masked"):
            answer_lines.append("注：按当前岗位权限，采购底价与毛利明细已自动脱敏；工程源图已屏蔽下载链接。")
        links.insert(0, {"label": "前往文控中心补交齐套", "route": "/assets/nas"})

    elif action == "dms_completeness":
        if not pcode:
            return CopilotAskResponse(
                answer="请先填写或选中目标项目号（如 `IM2601`），我将立即核验该项目现行受控版 8 项资料齐套缺口。",
                action=action,
                suggested_links=[{"label": "打开群晖受控文控中心", "route": "/assets/nas"}, *links],
                latency_ms=max(1, int((time.monotonic() - t0) * 1000)),
            )
        raw = await execute_semantic_tool(
            db,
            tool_name="get_dms_project_completeness",
            arguments={"project_code": pcode},
            current_user=current_user,
        )
        tools_used.append("get_dms_project_completeness")
        tbl = format_tool_result_as_table("dms_completeness", raw)
        tables.append(CopilotTableBlock(**tbl))
        missing = [
            str(i["name"])
            for i in list(raw.get("items") or [])
            if i.get("is_required") and not i.get("satisfied")
        ]
        answer_lines.append(
            f"项目 **{pcode}** DMS 8 项齐套达成率 **{raw.get('completion_rate', 0)}%** "
            f"（必交 {raw.get('required_met', 0)}/{raw.get('required_total', 0)}）。"
        )
        if missing:
            answer_lines.append(f"当前必交缺口：{'、'.join(missing)}。")
        else:
            answer_lines.append("所有必交受控资料均已齐套归档。")
        links.insert(0, {"label": "前往受控文控中心", "route": "/assets/nas"})

    elif action == "margin_attribution":
        try:
            raw = await execute_semantic_tool(
                db,
                tool_name="query_purchase_margin",
                arguments={"project_code": pcode or "", "limit": 10},
                current_user=current_user,
            )
            tools_used.append("query_purchase_margin")
            tbl = format_tool_result_as_table("purchase_margin", raw)
            tables.append(CopilotTableBlock(**tbl))
            if raw.get("access_denied"):
                answer_lines.append(str(raw.get("message") or "当前岗位无毛利底价查看权限，已按 RBAC 自动拦截。"))
            else:
                s = raw.get("summary") or {}
                scope_txt = f"项目 **{pcode}** " if pcode else "全局已核算订单"
                answer_lines.append(
                    f"{scope_txt}毛利归因：已核算 {s.get('costed_count', 0)} 笔，"
                    f"综合材料毛利率 **{s.get('avg_material_margin_pct', 0)}%**，"
                    f"MOQ 呆滞风险 ¥{float(s.get('idle_risk_cost') or 0):,.2f}。"
                )
            links.insert(0, {"label": "打开采购毛利控本看板", "route": "/purchase/gross-margin"})
        except HTTPException as exc:
            answer_lines.append(f"权限受控：{exc.detail}")

    elif action == "bom_check":
        raw = await execute_semantic_tool(
            db,
            tool_name="query_bom_audit",
            arguments={"project_code": pcode or "", "open_only": True, "limit": 12},
            current_user=current_user,
        )
        tools_used.append("query_bom_audit")
        tbl = format_tool_result_as_table("bom_audit", raw)
        tables.append(CopilotTableBlock(**tbl))
        s = raw.get("summary") or {}
        answer_lines.append(
            f"{'项目 ' + pcode + ' ' if pcode else ''}BOM 门禁核查：未闭环问题 **{s.get('open_count', 0)}** 项"
            f"（高危红灯 {s.get('high_severity_open_count', 0)} 项）。"
        )
        links.insert(0, {"label": "前往 BOM 门禁治理", "route": "/purchase/bom-gate"})

    elif action == "material_lookup":
        kw = mat_code or body.question.strip() or pcode or ""
        raw = await execute_semantic_tool(
            db,
            tool_name="query_material_mdm",
            arguments={"keyword": kw, "limit": 15},
            current_user=current_user,
        )
        tools_used.append("query_material_mdm")
        tbl = format_tool_result_as_table("material_mdm", raw)
        tables.append(CopilotTableBlock(**tbl))
        answer_lines.append(
            f"工程物料主数据检索完成（关键词：`{kw or '全部'}`），共命中 **{raw.get('total_matched', 0)}** 条启用物料。"
        )
        links.insert(0, {"label": "打开物料主数据治理", "route": "/engineering/materials"})

    else:
        # 通用自由提问：融合页面上下文自动选择只读语义工具
        q_effective = body.question.strip()
        if pcode and pcode not in q_effective.upper():
            q_effective = f"{q_effective} {pcode}".strip()
        if mat_code and mat_code not in q_effective:
            q_effective = f"{q_effective} 物料 {mat_code}".strip()
        requested = None
        if not body.question.strip():
            requested = _infer_route_default_tools(body.pathname)
        used_keys, raw_tables, traces = await collect_ai_hub_tables_via_registry(
            db,
            question=q_effective or (body.domain_title or "经营概览"),
            requested_tools=requested,
            current_user=current_user,
        )
        tools_used.extend(used_keys)
        tables.extend(CopilotTableBlock(**t) for t in raw_tables)
        denied_notes = [tr["detail"] for tr in traces if tr.get("status") == "denied"]
        if tables:
            answer_lines.append(
                f"已结合当前页面上下文（{body.domain_title or body.pathname}"
                f"{' · 项目 ' + pcode if pcode else ''}）通过统一只读语义层检索 {len(tables)} 组实时数据。"
            )
        elif denied_notes:
            answer_lines.append(f"部分数据受岗位权限限制未展示：{'; '.join(denied_notes[:2])}")
        else:
            answer_lines.append(
                "未匹配到对应业务明细，建议输入具体项目号（如 IM2601）、物料关键词或使用上方快捷动作一键查询。"
            )

    answer = "\n".join(answer_lines)
    latency_ms = max(1, int((time.monotonic() - t0) * 1000))
    await _write_proxy_audit_log(
        db,
        current_user=current_user,
        scene="global_copilot",
        data_zone="red_internal",
        provider_key="tool_registry",
        model_name=action,
        execution_mode="live",
        prompt_preview=f"[{body.pathname}] pc={pcode or '-'} q={body.question}",
        response_preview=answer,
        latency_ms=latency_ms,
    )

    return CopilotAskResponse(
        answer=answer,
        action=action,
        resolved_project_code=pcode,
        tools_used=tools_used,
        tables=tables,
        suggested_links=links[:4],
        latency_ms=latency_ms,
    )
