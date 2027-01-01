"""/ai-hub 底层只读查数统一适配层：全部切换至 ai_runtime/tool_registry.py（含 RBAC 脱敏、5s 超时与源图禁下载）。"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ai_runtime.tool_registry import execute_semantic_tool

logger = logging.getLogger(__name__)

PROJECT_CODE_RE = re.compile(r"\b(IM[A-Z0-9_-]{2,20}|IN[A-Z0-9_-]{2,20})\b", re.IGNORECASE)

# 兼容既有 /ai-hub 的 7 个工具键 + 新增 4 个中台语义工具键
AI_HUB_KEY_TO_TOOL: dict[str, tuple[str, str, str]] = {
    "sales_orders": ("query_sales_orders", "销售订单", "/sales/orders"),
    "receivables": ("query_receivables", "应收逾期", "/sales/receivables"),
    "purchase_margin": ("query_purchase_margin", "采购毛利", "/purchase/gross-margin"),
    "mrp_kitting": ("query_mrp_kitting", "MRP 齐套", "/purchase/mrp"),
    "bom_audit": ("query_bom_audit", "BOM 巡检", "/purchase/bom-gate"),
    "requirements": ("query_requirements", "全员需求", "/requirements"),
    "roadmap": ("query_roadmap", "规划进展", "/roadmap"),
    "project_federated": ("get_project_federated", "项目文数一页通", "/"),
    "dms_completeness": ("get_dms_project_completeness", "DMS 8项齐套", "/assets/nas"),
    "enterprise_kb": ("search_enterprise_kb", "受控文档与规范", "/assets/nas"),
    "material_mdm": ("query_material_mdm", "工程物料主数据", "/engineering/materials"),
}


def _fmt_num(val: Any) -> str:
    if val is None:
        return "已脱敏"
    try:
        return f"{float(val):,.2f}"
    except (TypeError, ValueError):
        return "-"


def extract_project_code(text_value: str) -> str | None:
    m = PROJECT_CODE_RE.search(text_value or "")
    return m.group(1).upper() if m else None


def select_ai_hub_tool_keys(
    question: str,
    requested_tools: list[str] | None = None,
) -> list[str]:
    valid = set(AI_HUB_KEY_TO_TOOL.keys())
    if requested_tools:
        picked = [k for k in requested_tools if k in valid]
        if picked:
            return picked[:6]

    q = (question or "").lower()
    pcode = extract_project_code(question)
    picked: list[str] = []
    if pcode:
        picked.append("project_federated")
    if any(k in q for k in ("齐套", "图纸", "文档", "8项", "受控", "dms")):
        if pcode:
            picked.append("dms_completeness")
        else:
            picked.append("enterprise_kb")
    if any(k in q for k in ("物料", "编码", "查重", "型号", "品牌", "mdm")):
        picked.append("material_mdm")
    if any(k in q for k in ("销售", "订单", "合同", "客户", "回款")):
        picked.append("sales_orders")
    if any(k in q for k in ("应收", "逾期", "账龄", "催收", "未回款", "质保")):
        picked.append("receivables")
    if any(k in q for k in ("毛利", "采购", "成本", "亏损", "低毛利", "呆滞")):
        picked.append("purchase_margin")
    if any(k in q for k in ("mrp", "项目", "交付", "缺bom", "缺料")):
        picked.append("mrp_kitting")
    if any(k in q for k in ("bom", "巡检", "防呆", "红灯", "异常", "门禁")):
        picked.append("bom_audit")
    if any(k in q for k in ("需求", "痛点", "反馈")):
        picked.append("requirements")
    if any(k in q for k in ("规划", "蓝图", "并行", "依赖", "进展")):
        picked.append("roadmap")

    dedup: list[str] = []
    for k in picked:
        if k not in dedup:
            dedup.append(k)
    if not dedup:
        dedup = ["sales_orders", "receivables", "purchase_margin", "mrp_kitting", "bom_audit"]
    return dedup[:5]


def format_tool_result_as_table(key: str, data: dict[str, Any]) -> dict[str, Any]:
    """将 tool_registry.py 的强类型 JSON 转为 /ai-hub 前端兼容的 KPI + 明细表卡片结构。"""
    _, label, route_path = AI_HUB_KEY_TO_TOOL.get(key, (key, key, "/"))

    if data.get("access_denied"):
        return {
            "key": key,
            "title": f"{label}（权限受控）",
            "route_path": route_path,
            "summary_kpis": [{"label": "访问状态", "value": "按角色已脱敏拦截"}],
            "columns": ["提示说明"],
            "rows": [[str(data.get("message") or "当前岗位无权限查看该敏感明细")]],
        }

    if key == "sales_orders":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "销售订单 Top 10（统一语义层只读查询）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "订单行总数", "value": f"{int(s.get('row_count') or 0):,}"},
                {"label": "订单数", "value": f"{int(s.get('order_count') or 0):,}"},
                {"label": "未税合同额", "value": "已脱敏" if data.get("amount_masked") else f"¥{_fmt_num(s.get('total_excl_tax_amt'))}"},
                {"label": "已实现未税收入", "value": "已脱敏" if data.get("amount_masked") else f"¥{_fmt_num(s.get('realized_excl_tax_amt'))}"},
            ],
            "columns": ["订单号", "项目号", "客户名称", "部门", "下单日期", "未税金额(¥)", "状态", "BOM"],
            "rows": [
                [
                    str(r.get("order_no") or "-"),
                    str(r.get("project_code") or "-"),
                    str(r.get("customer_name") or "-"),
                    str(r.get("sales_dept") or "-"),
                    str(r.get("order_date") or "-"),
                    _fmt_num(r.get("order_excl_tax_amt")),
                    str(r.get("order_status") or "-"),
                    "有" if r.get("has_bom") else "缺",
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "receivables":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "应收逾期重点台账 Top 10（统一语义层只读查询）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "未回款笔数", "value": f"{int(s.get('total_count') or 0):,}"},
                {"label": "未回款总额", "value": f"¥{_fmt_num(s.get('unpaid_total_amt'))}"},
                {"label": "逾期笔数", "value": f"{int(s.get('overdue_count') or 0):,}"},
                {"label": "逾期未回款", "value": f"¥{_fmt_num(s.get('overdue_amt'))}"},
            ],
            "columns": ["应收单号", "项目号", "客户名称", "跟单人", "到期日", "逾期天数", "未回款(¥)", "风险池"],
            "rows": [
                [
                    str(r.get("ar_doc_code") or "-"),
                    str(r.get("project_code") or "-"),
                    str(r.get("customer_name") or "-"),
                    str(r.get("sales_person") or "-"),
                    str(r.get("due_date") or "-"),
                    f"{int(r.get('overdue_days') or 0)} 天",
                    _fmt_num(r.get("unpaid_amt")),
                    str(r.get("risk_pool") or "-"),
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "purchase_margin":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "采购成本与低毛利预警订单 Top 10（统一语义层只读查询）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "已核算成本订单", "value": f"{int(s.get('costed_count') or 0):,}"},
                {"label": "核算未税额", "value": f"¥{_fmt_num(s.get('revenue_excl_tax_amt'))}"},
                {"label": "动态 MRP 材料成本", "value": f"¥{_fmt_num(s.get('dyn_mrp_mat_cost'))}"},
                {"label": "综合材料毛利率", "value": f"{float(s.get('avg_material_margin_pct') or 0):.1f}%"},
            ],
            "columns": ["订单号", "项目号", "客户", "物料名称", "未税额(¥)", "MRP材料成本(¥)", "呆滞风险(¥)", "材料毛利率"],
            "rows": [
                [
                    str(r.get("order_no") or "-"),
                    str(r.get("project_code") or "-"),
                    str(r.get("customer_name") or "-"),
                    str(r.get("material_name") or "-")[:24],
                    _fmt_num(r.get("rev")),
                    _fmt_num(r.get("mat_cost")),
                    _fmt_num(r.get("idle_risk")),
                    f"{float(r['margin_pct']):.1f}%" if r.get("margin_pct") is not None else "-",
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "mrp_kitting":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "MRP 项目齐套与缺 BOM 关注列表（统一语义层）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "活跃项目", "value": f"{int(s.get('active_projects') or 0):,}"},
                {"label": "有 BOM", "value": f"{int(s.get('has_bom_count') or 0):,}"},
                {"label": "缺 BOM", "value": f"{int(s.get('missing_bom_count') or 0):,}"},
                {"label": "平均交付进度", "value": f"{float(s.get('avg_delivery_progress_pct') or 0):.1f}%"},
            ],
            "columns": ["项目号", "项目名称", "客户", "最新单期", "未税额(¥)", "交付进度", "BOM"],
            "rows": [
                [
                    str(r.get("project_code") or "-"),
                    str(r.get("project_name") or "-")[:22],
                    str(r.get("customer_name") or "-")[:18],
                    str(r.get("latest_order_date") or "-"),
                    _fmt_num(r.get("revenue_ex_tax")),
                    f"{float(r.get('delivery_progress_pct') or 0):.0f}%",
                    "齐备" if r.get("has_bom") else "缺失",
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "bom_audit":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "BOM 与 MRP 数据巡检红灯（统一语义层）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "总问题数", "value": f"{int(s.get('total_count') or 0):,}"},
                {"label": "未闭环", "value": f"{int(s.get('open_count') or 0):,}"},
                {"label": "高危红灯", "value": f"{int(s.get('high_severity_open_count') or 0):,}"},
            ],
            "columns": ["规则", "级别", "项目号", "单号", "料号", "问题描述", "状态"],
            "rows": [
                [
                    str(r.get("rule_code") or "-"),
                    str(r.get("severity") or "-"),
                    str(r.get("project_code") or "-"),
                    str(r.get("doc_no") or "-"),
                    str(r.get("material_code") or "-"),
                    str(r.get("title") or "-")[:28],
                    str(r.get("ack_status") or "-"),
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "requirements":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "全员需求与痛点收集池（统一语义层）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "需求总数", "value": f"{int(s.get('total_count') or 0):,}"},
                {"label": "待阅办", "value": f"{int(s.get('unread_count') or 0):,}"},
            ],
            "columns": ["编号", "标题", "提报人", "部门", "分类", "优先级", "状态"],
            "rows": [
                [
                    str(r.get("code") or "-"),
                    str(r.get("title") or "-")[:28],
                    str(r.get("submitter_name") or "-"),
                    str(r.get("submitter_dept") or "-"),
                    str(r.get("req_type") or "-"),
                    str(r.get("priority") or "-"),
                    str(r.get("status") or "-"),
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "roadmap":
        s = data.get("summary") or {}
        return {
            "key": key,
            "title": "平台演进规划台账（统一语义层）",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "总规划项", "value": f"{int(s.get('total_count') or 0):,}"},
                {"label": "已投产", "value": f"{int(s.get('live_count') or 0):,}"},
            ],
            "columns": ["编号", "能力名称", "层级", "状态", "优先级", "进度", "责任部门"],
            "rows": [
                [
                    str(r.get("code") or "-"),
                    str(r.get("title") or "-")[:26],
                    str(r.get("layer") or "-"),
                    str(r.get("status") or "-"),
                    str(r.get("priority") or "-"),
                    f"{int(r.get('progress_pct') or 0)}%",
                    str(r.get("owner_dept") or "-"),
                ]
                for r in list(data.get("items") or [])[:12]
            ],
        }

    if key == "project_federated":
        m = data.get("margin") or {}
        ar = data.get("receivables") or {}
        bom = data.get("bom_and_anomalies") or {}
        dms = data.get("dms_completeness") or {}
        return {
            "key": key,
            "title": f"项目 {data.get('project_code', '')} 文+数联邦一页通",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "订单数", "value": f"{int(m.get('order_count') or 0)} 单"},
                {
                    "label": "材料毛利率",
                    "value": "已脱敏" if m.get("cost_masked") else (f"{m['gross_margin_pct']}%" if m.get("gross_margin_pct") is not None else "-"),
                },
                {"label": "逾期应收", "value": f"{int(ar.get('overdue_count') or 0)} 笔"},
                {"label": "DMS 齐套率", "value": f"{int(dms.get('completion_rate') or 0)}% ({dms.get('required_met', 0)}/{dms.get('required_total', 0)})"},
            ],
            "columns": ["齐套检查项", "必交", "状态", "已归档受控文档"],
            "rows": [
                [
                    str(it.get("name") or "-"),
                    "必交" if it.get("is_required") else "建议",
                    "已齐套" if it.get("satisfied") else "缺失",
                    ", ".join(str(d.get("doc_code") or d.get("title") or "") for d in list(it.get("matched_docs") or [])[:3]) or "-",
                ]
                for it in list(dms.get("items") or [])
            ]
            or [["BOM红灯/业财异常", "-", f"BOM {bom.get('open_bom_issues', 0)} / 业财 {bom.get('open_ys_anomalies', 0)}", "-"]],
        }

    if key == "dms_completeness":
        return {
            "key": key,
            "title": f"项目 {data.get('project_code', '')} DMS 8 项受控资料齐套",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "必交达成", "value": f"{data.get('required_met', 0)}/{data.get('required_total', 0)}"},
                {"label": "齐套率", "value": f"{int(data.get('completion_rate') or 0)}%"},
                {"label": "源图保护", "value": "禁直链下载"},
            ],
            "columns": ["检查项", "目录分区", "必交", "已归档", "状态"],
            "rows": [
                [
                    str(it.get("name") or "-"),
                    str(it.get("project_subdir") or "-"),
                    "必交" if it.get("is_required") else "建议",
                    str(it.get("matched_count") or 0),
                    "已齐套" if it.get("satisfied") else "缺失",
                ]
                for it in list(data.get("items") or [])
            ],
        }

    if key == "material_mdm":
        return {
            "key": key,
            "title": "工程物料主数据与现存量检索",
            "route_path": route_path,
            "summary_kpis": [
                {"label": "命中物料数", "value": f"{int(data.get('total_matched') or 0):,}"},
            ],
            "columns": ["物料编码", "物料名称", "型号规格", "品牌", "大类", "现存量"],
            "rows": [
                [
                    str(r.get("material_code") or "-"),
                    str(r.get("material_name") or "-")[:24],
                    f"{r.get('model') or ''} {r.get('spec') or ''}".strip()[:24] or "-",
                    str(r.get("brand") or "-"),
                    str(r.get("manage_class_name") or "-")[:16],
                    f"{float(r.get('current_stock_qty') or 0):,.2f} {r.get('unit') or ''}".strip(),
                ]
                for r in list(data.get("items") or [])[:15]
            ],
        }

    # enterprise_kb
    dms_hits = list(data.get("dms_controlled_hits") or [])
    std_hits = list(data.get("standards_kb_hits") or [])
    return {
        "key": key,
        "title": "企业受控文档与消防规范检索（仅现行受控版）",
        "route_path": route_path,
        "summary_kpis": [
            {"label": "受控文档命中", "value": str(len(dms_hits))},
            {"label": "规范摘要命中", "value": str(len(std_hits))},
        ],
        "columns": ["来源", "编码/标准", "标题/摘要", "版本/密级"],
        "rows": [
            [
                "DMS受控",
                str(d.get("doc_code") or "-"),
                str(d.get("title") or "-")[:32],
                f"{d.get('current_version') or '-'} / {'源图受控' if d.get('is_protected_source') else d.get('security_level', 'internal')}",
            ]
            for d in dms_hits[:10]
        ]
        + [
            ["国标库", str(s.get("doc") or "-")[:24], str(s.get("summary") or "-")[:48], "标准规范"]
            for s in std_hits[:6]
        ],
    }


async def collect_ai_hub_tables_via_registry(
    db: AsyncSession,
    *,
    question: str,
    requested_tools: list[str] | None,
    current_user: dict[str, Any],
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """统一通过 ai_runtime/tool_registry.py 为 /ai-hub 收集业务数据表与追踪节点。"""
    selected = select_ai_hub_tool_keys(question, requested_tools)
    pcode = extract_project_code(question)
    used: list[str] = []
    tables: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []

    for key in selected:
        spec_info = AI_HUB_KEY_TO_TOOL.get(key)
        if not spec_info:
            continue
        tool_name, label, _route = spec_info
        t_q = time.monotonic()

        args: dict[str, Any] = {"limit": 12}
        if pcode and key in (
            "project_federated",
            "dms_completeness",
            "sales_orders",
            "receivables",
            "purchase_margin",
            "mrp_kitting",
            "bom_audit",
            "enterprise_kb",
        ):
            args["project_code"] = pcode
        if key == "enterprise_kb":
            args["query"] = (question or "")[:80]
        elif key == "material_mdm":
            args["keyword"] = (question or "")[:60]

        # 需项目号的工具若未提取到项目号则自动跳过
        if key in ("project_federated", "dms_completeness") and not pcode:
            continue

        try:
            async with db.begin_nested():
                raw_data = await execute_semantic_tool(
                    db,
                    tool_name=tool_name,
                    arguments=args,
                    current_user=current_user,
                )
            tbl = format_tool_result_as_table(key, raw_data)
            dur = int((time.monotonic() - t_q) * 1000)
            used.append(key)
            tables.append(tbl)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"统一语义工具 · {label}",
                    "status": "ok",
                    "duration_ms": dur,
                    "detail": f"经 tool_registry({tool_name}) 只读查询完成，返回 {len(tbl['rows'])} 行",
                }
            )
        except HTTPException as exc:
            dur = int((time.monotonic() - t_q) * 1000)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"统一语义工具 · {label}",
                    "status": "denied" if exc.status_code == 403 else "error",
                    "duration_ms": dur,
                    "detail": str(exc.detail),
                }
            )
        except Exception as exc:  # noqa: BLE001
            dur = int((time.monotonic() - t_q) * 1000)
            err_msg = str(exc).splitlines()[0][:180]
            logger.warning("统一语义工具 %s (%s) 查询跳过: %s", key, tool_name, err_msg)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"统一语义工具 · {label}",
                    "status": "error",
                    "duration_ms": dur,
                    "detail": f"查表失败（已通过 SAVEPOINT 隔离跳过）：{err_msg}",
                }
            )
    return used, tables, traces
