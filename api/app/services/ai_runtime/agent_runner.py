"""数字员工真实运行时引擎：配置 CRUD、多步只读工具循环、5 岗位确定性巡检编排、三态原子审批与受控钉钉派发。"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.digital_employees import (
    AgentRunItem,
    AgentRunListResponse,
    AgentRunReviewRequest,
    DigitalEmployeeItem,
    DigitalEmployeeListResponse,
    DigitalEmployeeRunRequest,
    DigitalEmployeeUpdateRequest,
    EmployeePlanItem,
    EmployeePlanRunRequest,
    EmployeeQuality7dStats,
    ToolCatalogOption,
)
from app.services.ai_runtime.action_dispatcher import dispatch_approved_run
from app.services.ai_runtime.plan_service import (
    compute_employee_quality_7d,
    get_employee_plan_row,
    serialize_plan_row,
)
from app.services.ai_runtime.tool_registry import (
    SEMANTIC_TOOLS,
    execute_semantic_tool,
    list_semantic_tools_for_user,
)
from app.services.ai_runtime.workflows import (
    DETERMINISTIC_WORKFLOW_CODES,
    WORKFLOW_KEY_TO_EMPLOYEE_CODE,
    WorkflowOutcome,
    run_de_eng_01_workflow,
    run_de_fin_01_workflow,
    run_de_mfg_01_workflow,
    run_de_mkt_01_workflow,
    run_de_pur_01_workflow,
)
from app.services.fde_gateway.llm_providers import load_all_llm_provider_records
from app.services.fde_gateway.llm_proxy_service import (
    _call_upstream_sync,
    _select_target_provider,
    _write_proxy_audit_log,
)
from app.services.workspace.home_service import (
    _is_admin_user,
    _matches_user_dept,
    _user_role_set,
)

logger = logging.getLogger(__name__)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _parse_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return [str(x) for x in v]
        except ValueError:
            pass
    return []


def _parse_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, dict):
                return v
        except ValueError:
            pass
    return {}


def _parse_list_dicts(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        except ValueError:
            pass
    return []


async def _resolve_nullable_user_id(db: AsyncSession, user_id: str | None) -> str | None:
    clean = str(user_id or "").strip()
    if not clean:
        return None
    exists = (
        await db.execute(text("SELECT id FROM sys_users WHERE id = :uid"), {"uid": clean})
    ).scalar_one_or_none()
    return str(exists) if exists else None


def _serialize_employee(
    row: Any,
    stats: dict[str, Any] | None = None,
    plans: list[EmployeePlanItem] | None = None,
    quality_7d: EmployeeQuality7dStats | None = None,
) -> DigitalEmployeeItem:
    st = stats or {}
    code = str(row["code"])
    return DigitalEmployeeItem(
        id=str(row["id"]),
        code=code,
        name=str(row["name"]),
        department=str(row["department"]),
        report_to=str(row.get("report_to") or ""),
        current_level=row["current_level"],
        target_level=row["target_level"],
        service_user_id=str(row["service_user_id"]) if row.get("service_user_id") else None,
        skill_markdown=str(row.get("skill_markdown") or ""),
        allowed_tools=_parse_list(row.get("allowed_tools")),
        allowed_kbs=_parse_list(row.get("allowed_kbs")),
        model_policy=row.get("model_policy") or "local_only",
        schedule_cron=str(row["schedule_cron"]) if row.get("schedule_cron") else None,
        is_enabled=bool(row.get("is_enabled", True)),
        max_steps=int(row.get("max_steps") or 6),
        max_tokens=int(row.get("max_tokens") or 4096),
        related_route=str(row["related_route"]) if row.get("related_route") else None,
        metadata_json=_parse_dict(row.get("metadata_json")),
        has_deterministic_workflow=code in DETERMINISTIC_WORKFLOW_CODES,
        pending_drafts_count=int(st.get("pending_drafts_count") or 0),
        total_runs_count=int(st.get("total_runs_count") or 0),
        last_run_status=str(st["last_run_status"]) if st.get("last_run_status") else None,
        last_run_at=_iso(st.get("last_run_at")) or None,
        plans=list(plans or []),
        quality_7d=quality_7d or EmployeeQuality7dStats(),
        active_revision_no=int(row.get("active_revision_no") or 1),
        few_shot_examples=[
            x for x in _parse_list_dicts(row.get("few_shot_examples"))
        ],
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


def _serialize_run(row: Any) -> AgentRunItem:
    dp = row.get("draft_payload")
    edp = row.get("edited_draft_payload")
    return AgentRunItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        employee_name=str(row.get("employee_name") or row["employee_code"]),
        department=str(row.get("department") or ""),
        plan_id=str(row["plan_id"]) if row.get("plan_id") else None,
        plan_name=str(row["plan_name"]) if row.get("plan_name") else None,
        trigger_type=str(row.get("trigger_type") or "manual"),
        triggered_by_user_id=str(row["triggered_by_user_id"]) if row.get("triggered_by_user_id") else None,
        input_payload=_parse_dict(row.get("input_payload")),
        status=row["status"],
        output_summary=str(row["output_summary"]) if row.get("output_summary") is not None else None,
        structured_output=_parse_dict(row.get("structured_output")),
        draft_action_type=str(row["draft_action_type"]) if row.get("draft_action_type") else None,
        draft_payload=_parse_dict(dp) if dp is not None else None,
        edited_draft_payload=_parse_dict(edp) if edp is not None else None,
        review_decision=str(row["review_decision"]) if row.get("review_decision") else None,
        review_feedback_tag=str(row["review_feedback_tag"]) if row.get("review_feedback_tag") else None,
        review_comment=str(row["review_comment"]) if row.get("review_comment") else None,
        reviewed_by_user_id=str(row["reviewed_by_user_id"]) if row.get("reviewed_by_user_id") else None,
        reviewed_at=_iso(row.get("reviewed_at")) or None,
        dispatch_status=row.get("dispatch_status") or "not_required",
        dispatched_at=_iso(row.get("dispatched_at")) or None,
        dispatch_receipt=_parse_dict(row.get("dispatch_receipt")),
        token_usage=_parse_dict(row.get("token_usage")),
        error_message=str(row["error_message"]) if row.get("error_message") else None,
        duration_ms=int(row.get("duration_ms") or 0),
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


async def _fetch_run_joined(db: AsyncSession, run_id: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text(
                """
                SELECT r.*, e.name AS employee_name, e.department, p.plan_name
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
                LEFT JOIN ai_employee_plans p ON p.id = r.plan_id
                WHERE r.id = :id
                """
            ),
            {"id": run_id},
        )
    ).mappings().one()
    return dict(row)


async def list_digital_employees(db: AsyncSession) -> DigitalEmployeeListResponse:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, code, name, department, report_to, current_level, target_level,
                       service_user_id, skill_markdown, allowed_tools, allowed_kbs,
                       model_policy, schedule_cron, is_enabled, max_steps, max_tokens,
                       related_route, metadata_json, active_revision_no, few_shot_examples,
                       created_at, updated_at
                FROM ai_digital_employees
                ORDER BY code ASC
                """
            )
        )
    ).mappings().all()

    stat_rows = (
        await db.execute(
            text(
                """
                SELECT
                    employee_code,
                    COUNT(*) AS total_runs_count,
                    COUNT(*) FILTER (WHERE status = 'draft_pending_review') AS pending_drafts_count,
                    (ARRAY_AGG(status ORDER BY created_at DESC))[1] AS last_run_status,
                    MAX(created_at) AS last_run_at
                FROM ai_agent_runs
                GROUP BY employee_code
                """
            )
        )
    ).mappings().all()
    stats_map = {str(r["employee_code"]): dict(r) for r in stat_rows}

    plan_rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_plans
                ORDER BY employee_code ASC,
                    CASE trigger_mode WHEN 'cron' THEN 0 WHEN 'event' THEN 1 ELSE 2 END,
                    schedule_cron ASC NULLS LAST,
                    created_at ASC
                """
            )
        )
    ).mappings().all()
    plans_map: dict[str, list[EmployeePlanItem]] = {}
    for pr in plan_rows:
        item = serialize_plan_row(pr)
        plans_map.setdefault(item.employee_code, []).append(item)

    quality_map = await compute_employee_quality_7d(db)

    tools_catalog = [
        ToolCatalogOption(
            name=t.name,
            title=t.title,
            description=t.description,
            category=t.category,
            data_zone=t.data_zone,
        )
        for t in SEMANTIC_TOOLS
    ]
    return DigitalEmployeeListResponse(
        items=[
            _serialize_employee(
                r,
                stats_map.get(str(r["code"])),
                plans_map.get(str(r["code"]), []),
                quality_map.get(str(r["code"])),
            )
            for r in rows
        ],
        available_tools=tools_catalog,
    )


async def update_digital_employee(
    db: AsyncSession,
    *,
    code: str,
    body: DigitalEmployeeUpdateRequest,
    operator_user_id: str | None = None,
) -> DigitalEmployeeItem:
    clean_code = code.strip().upper()
    row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    payload = body.model_dump(exclude_none=True)
    known_tools = {t.name for t in SEMANTIC_TOOLS}
    if "allowed_tools" in payload:
        unknown = [t for t in payload["allowed_tools"] if t not in known_tools]
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"包含未注册的只读语义工具：{', '.join(unknown)}",
            )

    sets = ["updated_at = :now"]
    params: dict[str, Any] = {"id": str(row["id"]), "now": _utc_now_naive()}
    for col in (
        "name",
        "department",
        "report_to",
        "current_level",
        "target_level",
        "skill_markdown",
        "model_policy",
        "schedule_cron",
        "is_enabled",
        "max_steps",
        "max_tokens",
    ):
        if col in payload:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]
    for jcol in ("allowed_tools", "allowed_kbs"):
        if jcol in payload:
            sets.append(f"{jcol} = CAST(:{jcol} AS jsonb)")
            params[jcol] = json.dumps(payload[jcol], ensure_ascii=False)

    await db.execute(
        text(f"UPDATE ai_digital_employees SET {', '.join(sets)} WHERE id = :id"),
        params,
    )
    from app.services.ai_runtime.tuning_service import snapshot_employee_revision

    await snapshot_employee_revision(
        db,
        employee_code=str(row["code"]),
        change_note=(body.change_note or "更新数字员工配置").strip(),
        operator_user_id=operator_user_id,
        commit=True,
    )
    updated = (
        await db.execute(text("SELECT * FROM ai_digital_employees WHERE id = :id"), {"id": str(row["id"])})
    ).mappings().one()
    plan_rows = (
        await db.execute(
            text("SELECT * FROM ai_employee_plans WHERE employee_code = :c ORDER BY created_at ASC"),
            {"c": str(updated["code"])},
        )
    ).mappings().all()
    quality_map = await compute_employee_quality_7d(db)
    return _serialize_employee(
        updated,
        plans=[serialize_plan_row(p) for p in plan_rows],
        quality_7d=quality_map.get(str(updated["code"])),
    )


async def _run_generic_tool_loop(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    current_user: dict[str, Any],
    req: DigitalEmployeeRunRequest,
) -> WorkflowOutcome:
    """多步只读工具调用循环（适用于自定义 prompt / 项目分析或通用按需岗位）。"""
    permitted = list_semantic_tools_for_user(
        current_user,
        allowed_names=employee.allowed_tools,
    )
    permitted_names = [t.name for t in permitted]
    if not permitted_names:
        return WorkflowOutcome(
            status="completed",
            output_summary=f"数字员工 {employee.code} 在当前登录用户权限下无可调用的只读工具。",
            structured_output={"employee_code": employee.code, "tools_executed": [], "highlights": []},
            tools_used=[],
        )

    planned_calls: list[tuple[str, dict[str, Any]]] = []
    if req.project_code and req.project_code.strip():
        pc = req.project_code.strip()
        if "get_project_federated" in permitted_names:
            planned_calls.append(("get_project_federated", {"project_code": pc}))
        elif "get_dms_project_completeness" in permitted_names:
            planned_calls.append(("get_dms_project_completeness", {"project_code": pc}))
    if req.prompt and req.prompt.strip():
        q = req.prompt.strip()
        if "search_enterprise_kb" in permitted_names:
            planned_calls.append(("search_enterprise_kb", {"query": q[:120], "project_code": req.project_code or ""}))
        if "query_material_mdm" in permitted_names and any(k in q for k in ("物料", "编码", "型号", "品牌", "库存", "阀", "泵", "柜")):
            planned_calls.append(("query_material_mdm", {"keyword": q[:60], "limit": 15}))

    if not planned_calls:
        for tname in permitted_names:
            if tname in ("get_project_federated", "get_dms_project_completeness", "search_enterprise_kb"):
                continue
            planned_calls.append((tname, {"limit": 10}))
            if len(planned_calls) >= min(2, employee.max_steps):
                break
        if not planned_calls and "search_enterprise_kb" in permitted_names:
            planned_calls.append(("search_enterprise_kb", {"query": employee.department[:20]}))

    planned_calls = planned_calls[: max(1, min(employee.max_steps, 5))]
    tool_results: dict[str, Any] = {}
    tools_used: list[str] = []
    for tname, targs in planned_calls:
        res = await execute_semantic_tool(
            db,
            tool_name=tname,
            arguments=targs,
            current_user=current_user,
            allowed_names=employee.allowed_tools,
        )
        tool_results[tname] = res
        tools_used.append(tname)

    highlights = [f"执行只读工具 {len(tools_used)} 个：{', '.join(tools_used)}"]
    if req.project_code:
        highlights.append(f"分析目标项目：{req.project_code.strip()}")

    summary = (
        f"【{employee.code} {employee.name}】已完成 {len(tools_used)} 步只读语义核查"
        f"（工具：{', '.join(tools_used)}）。"
    )
    if req.force_draft:
        return WorkflowOutcome(
            status="draft_pending_review",
            output_summary=summary + " 已生成待确认行动建议草稿。",
            structured_output={
                "employee_code": employee.code,
                "tools_executed": tools_used,
                "tool_results": tool_results,
                "highlights": highlights,
            },
            draft_action_type="generic_agent_draft",
            draft_payload={
                "employee_code": employee.code,
                "proposed_summary": summary,
                "tools_used": tools_used,
            },
            tools_used=tools_used,
        )

    return WorkflowOutcome(
        status="completed",
        output_summary=summary,
        structured_output={
            "employee_code": employee.code,
            "tools_executed": tools_used,
            "tool_results": tool_results,
            "highlights": highlights,
        },
        tools_used=tools_used,
    )


def _format_few_shot_reference(examples: list[dict[str, Any]], *, max_items: int = 3, max_chars: int = 1500) -> str:
    if not examples:
        return ""
    blocks: list[str] = []
    used = 0
    for idx, ex in enumerate(examples[:max_items], start=1):
        title = str(ex.get("title") or f"范例{idx}")[:80]
        summary = str(ex.get("approved_output_summary") or ex.get("approved_snippet") or "")[:360]
        if not summary:
            continue
        piece = f"范例{idx}（{title}）：{summary}"
        if used + len(piece) > max_chars:
            piece = piece[: max(0, max_chars - used)]
        if piece:
            blocks.append(piece)
            used += len(piece)
        if used >= max_chars:
            break
    if not blocks:
        return ""
    return "\n\n【本岗位历史人工定稿风格参考（严禁照抄旧数据，仅参考表述风格）】\n" + "\n".join(blocks)


async def _try_llm_polish_summary(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    base_summary: str,
    structured_output: dict[str, Any],
    override_provider_key: str | None = None,
    allow_green_fallback: bool = False,
) -> tuple[str, dict[str, Any], str, str]:
    """按 model_policy 路由模型（local_only 强制仅走 red_internal 内网通道）；无 live 可用通道时无损返回确定性摘要。"""
    records = await load_all_llm_provider_records(db)
    require_red = employee.model_policy == "local_only"
    try:
        rec, model_name, _rerouted = _select_target_provider(
            records,
            requested_model=(override_provider_key or "").strip(),
            require_red_zone=require_red,
            red_zone_offline_policy="fallback_green_live" if allow_green_fallback else "strict_block",
        )
    except HTTPException:
        return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "deterministic", "rule-engine"

    item = rec["item"]
    can_live = item.mode == "live" and (item.protocol == "ollama" or bool(rec.get("api_key")) or item.data_zone == "red_internal")
    if not can_live:
        return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name

    if item.protocol == "ollama":
        from app.services.ai_hub_service import probe_ollama_models

        online, _ = await probe_ollama_models(item.base_url)
        if not online:
            return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name

    few_shot_ref = _format_few_shot_reference(employee.few_shot_examples)
    try:
        prompt_json = json.dumps(structured_output, ensure_ascii=False)[:2200]
        res = await _call_upstream_sync(
            rec=rec,
            model_name=model_name,
            openai_messages=[
                {
                    "role": "system",
                    "content": f"{employee.skill_markdown}{few_shot_ref}\n请用不超过 180 字的中文输出简洁专业结论，不得编造数据。",
                },
                {
                    "role": "user",
                    "content": f"基线结论：{base_summary}\n结构化采集数据：{prompt_json}",
                },
            ],
            temperature=0.1,
            max_tokens=min(512, employee.max_tokens),
        )
        if str(res.get("content") or "").strip():
            return str(res["content"]).strip(), dict(res.get("usage") or {}), item.provider_key, model_name
    except Exception:
        logger.debug("数字员工 LLM 润色降级至确定性摘要 code=%s", employee.code, exc_info=True)

    return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name


async def execute_employee_in_memory(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    body: DigitalEmployeeRunRequest,
    current_user: dict[str, Any],
    override_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """纯内存执行数字员工逻辑（零写 ai_agent_runs、零调钉钉），供正式执行与影子/黄金评测共用。"""
    ov = override_config or {}
    effective_emp = employee
    if ov.get("skill_markdown") is not None or ov.get("model_policy") is not None:
        effective_emp = employee.model_copy(
            update={
                "skill_markdown": (
                    str(ov["skill_markdown"])
                    if ov.get("skill_markdown") is not None
                    else employee.skill_markdown
                ),
                "model_policy": ov.get("model_policy") or employee.model_policy,
            }
        )

    t0 = time.monotonic()
    wf_params = dict(body.params_override or {})

    # 若关联计划配置了非空 steps_json，委派给声明式步骤编排引擎；为空 [] 则 100% 回退既有 workflow_key
    if body.plan_id and not (body.prompt and body.prompt.strip()):
        plan_steps_raw = (
            await db.execute(
                text("SELECT steps_json FROM ai_employee_plans WHERE id = :pid"),
                {"pid": body.plan_id},
            )
        ).scalar_one_or_none()
        plan_steps = _parse_list_dicts(plan_steps_raw)
        if plan_steps:
            from app.services.ai_runtime.pipeline_engine import (
                execute_step_pipeline,
                validate_pipeline_steps,
            )

            validated_steps = validate_pipeline_steps(plan_steps)
            return await execute_step_pipeline(
                db,
                employee=effective_emp,
                steps=validated_steps,
                input_payload=body.model_dump(exclude_none=True),
                params=wf_params,
                current_user=current_user,
                provider_override=str(ov["provider_key"]) if ov.get("provider_key") else None,
                skill_override=str(ov["skill_markdown"]) if ov.get("skill_markdown") is not None else None,
            )

    effective_code = (
        WORKFLOW_KEY_TO_EMPLOYEE_CODE.get(str(body.workflow_key or "").strip(), effective_emp.code)
        if body.workflow_key and body.workflow_key != "generic_tool_loop"
        else effective_emp.code
    )
    use_deterministic = (
        body.workflow_key != "generic_tool_loop"
        and effective_code in DETERMINISTIC_WORKFLOW_CODES
        and not (body.prompt and body.prompt.strip())
    )
    if use_deterministic and effective_code == "DE-ENG-01":
        outcome = await run_de_eng_01_workflow(
            db,
            current_user=current_user,
            allowed_tools=effective_emp.allowed_tools,
            project_code=body.project_code,
            force_draft=body.force_draft,
            params=wf_params,
        )
    elif use_deterministic and effective_code == "DE-MKT-01":
        outcome = await run_de_mkt_01_workflow(
            db,
            current_user=current_user,
            allowed_tools=effective_emp.allowed_tools,
            project_code=body.project_code,
            min_overdue_days=body.min_overdue_days,
            force_draft=body.force_draft,
            params=wf_params,
        )
    elif use_deterministic and effective_code == "DE-FIN-01":
        outcome = await run_de_fin_01_workflow(
            db,
            current_user=current_user,
            allowed_tools=effective_emp.allowed_tools,
            params=wf_params,
        )
    elif use_deterministic and effective_code == "DE-PUR-01":
        outcome = await run_de_pur_01_workflow(
            db,
            current_user=current_user,
            allowed_tools=effective_emp.allowed_tools,
            project_code=body.project_code,
            force_draft=body.force_draft,
            params=wf_params,
        )
    elif use_deterministic and effective_code == "DE-MFG-01":
        outcome = await run_de_mfg_01_workflow(
            db,
            current_user=current_user,
            allowed_tools=effective_emp.allowed_tools,
            project_code=body.project_code,
            force_draft=body.force_draft,
            params=wf_params,
        )
    else:
        outcome = await _run_generic_tool_loop(
            db,
            employee=effective_emp,
            current_user=current_user,
            req=body,
        )

    allow_green_fb = ov.get("execution_mode_override") == "dev_cloud_fallback"
    final_summary, token_usage, used_provider, used_model = await _try_llm_polish_summary(
        db,
        employee=effective_emp,
        base_summary=outcome.output_summary,
        structured_output=outcome.structured_output,
        override_provider_key=str(ov["provider_key"]) if ov.get("provider_key") else None,
        allow_green_fallback=allow_green_fb,
    )
    duration_ms = max(1, int((time.monotonic() - t0) * 1000))
    structured = {
        **outcome.structured_output,
        "tools_used": outcome.tools_used or [],
        "model_policy": effective_emp.model_policy,
        "provider_key": used_provider,
        "model_name": used_model,
        "few_shot_injected_count": min(3, len(effective_emp.few_shot_examples)),
    }
    return {
        "status": outcome.status,
        "output_summary": final_summary,
        "structured_output": structured,
        "draft_action_type": outcome.draft_action_type,
        "draft_payload": outcome.draft_payload,
        "tool_trace": list(dict.fromkeys(outcome.tools_used or [])),
        "token_usage": token_usage,
        "provider_key": used_provider,
        "model_name": used_model,
        "duration_ms": duration_ms,
    }


async def run_digital_employee(
    db: AsyncSession,
    *,
    code: str,
    body: DigitalEmployeeRunRequest,
    current_user: dict[str, Any],
) -> AgentRunItem:
    """触发指定数字员工执行（支持关联 plan_id 与 params_override，落库 ai_agent_runs + sys_ai_audit_logs）。"""
    clean_code = code.strip().upper()
    row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    employee = _serialize_employee(row)
    if not employee.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"数字员工 {employee.code} 当前已停用，请先启用后再试跑",
        )

    run_id = f"run-{uuid.uuid4().hex[:16]}"
    now = _utc_now_naive()
    triggered_uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))
    input_payload = body.model_dump(exclude_none=True)

    await db.execute(
        text(
            """
            INSERT INTO ai_agent_runs (
                id, employee_code, plan_id, trigger_type, triggered_by_user_id,
                input_payload, status, dispatch_status, created_at, updated_at
            ) VALUES (
                :id, :employee_code, :plan_id, :trigger_type, :uid,
                CAST(:input_payload AS jsonb), 'running', 'not_required', :now, :now
            )
            """
        ),
        {
            "id": run_id,
            "employee_code": employee.code,
            "plan_id": body.plan_id,
            "trigger_type": body.trigger_type,
            "uid": triggered_uid,
            "input_payload": json.dumps(input_payload, ensure_ascii=False),
            "now": now,
        },
    )
    await db.commit()

    t0 = time.monotonic()
    try:
        exec_res = await execute_employee_in_memory(
            db,
            employee=employee,
            body=body,
            current_user=current_user,
        )
        final_summary = str(exec_res["output_summary"])
        token_usage = dict(exec_res["token_usage"])
        used_provider = str(exec_res["provider_key"])
        used_model = str(exec_res["model_name"])
        duration_ms = int(exec_res["duration_ms"])
        structured = dict(exec_res["structured_output"])
        outcome_status = str(exec_res["status"])
        draft_action_type = exec_res["draft_action_type"]
        draft_payload_val = exec_res["draft_payload"]
        initial_dispatch_status = "pending" if outcome_status == "draft_pending_review" else "not_required"

        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET status = :status,
                    output_summary = :summary,
                    structured_output = CAST(:structured AS jsonb),
                    draft_action_type = :draft_type,
                    draft_payload = CAST(:draft_payload AS jsonb),
                    dispatch_status = :dispatch_status,
                    token_usage = CAST(:token_usage AS jsonb),
                    duration_ms = :duration_ms,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {
                "id": run_id,
                "status": outcome_status,
                "summary": final_summary,
                "structured": json.dumps(structured, ensure_ascii=False),
                "draft_type": draft_action_type,
                "draft_payload": json.dumps(draft_payload_val, ensure_ascii=False)
                if draft_payload_val is not None
                else None,
                "dispatch_status": initial_dispatch_status,
                "token_usage": json.dumps(token_usage, ensure_ascii=False),
                "duration_ms": duration_ms,
                "now": _utc_now_naive(),
            },
        )
        await db.commit()

        await _write_proxy_audit_log(
            db,
            current_user=current_user,
            scene=f"de_{employee.code.lower().replace('-', '_')}",
            data_zone="red_internal" if employee.model_policy == "local_only" else "green_public",
            provider_key=used_provider,
            model_name=used_model,
            execution_mode="live" if token_usage.get("total_tokens", 0) > 0 else "deterministic",
            prompt_preview=json.dumps(input_payload, ensure_ascii=False),
            response_preview=final_summary,
            latency_ms=duration_ms,
            status_text=outcome_status,
            prompt_tokens=int(token_usage.get("prompt_tokens") or 0),
            completion_tokens=int(token_usage.get("completion_tokens") or 0),
        )
    except HTTPException as exc:
        await db.rollback()
        duration_ms = max(1, int((time.monotonic() - t0) * 1000))
        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET status = 'failed',
                    error_message = :err,
                    duration_ms = :duration_ms,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"id": run_id, "err": str(exc.detail), "duration_ms": duration_ms, "now": _utc_now_naive()},
        )
        await db.commit()
        raise
    except Exception as exc:
        await db.rollback()
        duration_ms = max(1, int((time.monotonic() - t0) * 1000))
        logger.exception("数字员工执行失败 code=%s", employee.code)
        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET status = 'failed',
                    error_message = :err,
                    duration_ms = :duration_ms,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"id": run_id, "err": str(exc), "duration_ms": duration_ms, "now": _utc_now_naive()},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"数字员工 {employee.code} 执行失败：{exc}",
        ) from exc

    return _serialize_run(await _fetch_run_joined(db, run_id))


async def run_employee_plan(
    db: AsyncSession,
    *,
    plan_id: str,
    body: EmployeePlanRunRequest,
    current_user: dict[str, Any],
) -> AgentRunItem:
    """按指定 1 对 N 计划的参数配置立即试跑，并刷新计划的 last_run_at 与 last_run_status。"""
    plan_row = await get_employee_plan_row(db, plan_id)
    merged_params = {
        **_parse_dict(plan_row.get("params_json")),
        **(body.params_override or {}),
    }
    req = DigitalEmployeeRunRequest(
        trigger_type="manual",
        plan_id=str(plan_row["id"]),
        workflow_key=str(plan_row["workflow_key"]),
        project_code=body.project_code or (str(merged_params.get("project_code") or "").strip() or None),
        prompt=body.prompt,
        min_overdue_days=int(merged_params.get("min_overdue_days") or 1),
        params_override=merged_params,
        force_draft=body.force_draft,
    )
    run_item = await run_digital_employee(
        db,
        code=str(plan_row["employee_code"]),
        body=req,
        current_user=current_user,
    )
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            UPDATE ai_employee_plans
            SET last_run_at = :now,
                last_run_status = :st,
                updated_at = :now
            WHERE id = :pid
            """
        ),
        {"pid": str(plan_row["id"]), "st": run_item.status, "now": now},
    )
    await db.commit()
    return run_item


async def list_agent_runs(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    employee_code: str | None = None,
    status_filter: str | None = None,
    limit: int = 50,
) -> AgentRunListResponse:
    conds = ["1=1"]
    params: dict[str, Any] = {"lim": max(1, min(200, int(limit)))}
    if employee_code and employee_code.strip():
        conds.append("UPPER(r.employee_code) = UPPER(:ec)")
        params["ec"] = employee_code.strip()
    if status_filter and status_filter.strip() and status_filter.strip().lower() != "all":
        conds.append("r.status = :st")
        params["st"] = status_filter.strip()
    where_sql = " AND ".join(conds)

    rows = (
        await db.execute(
            text(
                f"""
                SELECT r.*, e.name AS employee_name, e.department, p.plan_name
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
                LEFT JOIN ai_employee_plans p ON p.id = r.plan_id
                WHERE {where_sql}
                ORDER BY r.created_at DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()

    rset = _user_role_set(current_user)
    is_admin = _is_admin_user(current_user, rset)
    items: list[AgentRunItem] = []
    for r in rows:
        if not is_admin and not _matches_user_dept(str(r.get("department") or ""), current_user, rset):
            continue
        items.append(_serialize_run(r))

    return AgentRunListResponse(items=items, total=len(items))


def _normalize_review_decision(raw: str) -> str:
    if raw in ("approve", "approved"):
        return "approved"
    if raw == "approved_with_edit":
        return "approved_with_edit"
    if raw in ("reject", "rejected"):
        return "rejected"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"不支持的审批决策：{raw}",
    )


async def review_agent_run(
    db: AsyncSession,
    *,
    run_id: str,
    body: AgentRunReviewRequest,
    current_user: dict[str, Any],
) -> AgentRunItem:
    """人工三态原子审批（approved / approved_with_edit / rejected）+ 审批后受控钉钉派发闭环。

    采用 WHERE id = :id AND status = 'draft_pending_review' RETURNING id 原子条件更新并先行提交，
    杜绝前端双击或并发审批重复触发 send_dingtalk_work_card()。
    """
    row = (
        await db.execute(
            text(
                """
                SELECT r.*, e.name AS employee_name, e.department, p.plan_name
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
                LEFT JOIN ai_employee_plans p ON p.id = r.plan_id
                WHERE r.id = :id
                """
            ),
            {"id": run_id},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到指定的数字员工运行记录")

    rset = _user_role_set(current_user)
    if not _is_admin_user(current_user, rset) and not _matches_user_dept(
        str(row.get("department") or ""), current_user, rset
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权审批跨部门数字员工草稿")

    if str(row["status"]) != "draft_pending_review":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"当前记录状态为 '{row['status']}'，仅 'draft_pending_review' 状态支持人工审批",
        )

    normalized_decision = _normalize_review_decision(body.decision)
    if normalized_decision == "approved_with_edit" and body.edited_draft_payload is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="选择「修改后批准 (approved_with_edit)」时必须提交 edited_draft_payload 终稿内容",
        )

    now = _utc_now_naive()
    reviewer_uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))
    reviewer_name = str(current_user.get("name") or current_user.get("username") or "审核人")
    comment_clean = (body.comment or "").strip() or None
    feedback_tag = body.feedback_tag
    next_dispatch_status = "not_required" if normalized_decision == "rejected" else "pending"

    # approved_with_edit 严格保留原始 draft_payload 不变（供 Phase A3 生成 Diff/Few-Shot），仅写入 edited_draft_payload；
    # approved/rejected 保留 Phase 3 向后兼容的 review_receipt 回执字段
    existing_draft = _parse_dict(row.get("draft_payload"))
    if normalized_decision == "approved_with_edit":
        updated_draft_payload = existing_draft if row.get("draft_payload") is not None else None
    else:
        updated_draft_payload = {
            **existing_draft,
            "review_receipt": {
                "decision": body.decision,
                "normalized_decision": normalized_decision,
                "reviewer_name": reviewer_name,
                "comment": comment_clean or "",
                "feedback_tag": feedback_tag,
                "reviewed_at": now.isoformat(),
            },
        }

    updated_id = (
        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET status = :st,
                    draft_payload = CAST(:dp AS jsonb),
                    review_decision = :decision,
                    review_feedback_tag = :ftag,
                    review_comment = :rcmt,
                    edited_draft_payload = CAST(:edp AS jsonb),
                    dispatch_status = :dstatus,
                    reviewed_by_user_id = :ruid,
                    reviewed_at = :now,
                    updated_at = :now
                WHERE id = :id
                  AND status = 'draft_pending_review'
                RETURNING id
                """
            ),
            {
                "id": run_id,
                "st": normalized_decision,
                "dp": json.dumps(updated_draft_payload, ensure_ascii=False)
                if updated_draft_payload is not None
                else None,
                "decision": normalized_decision,
                "ftag": feedback_tag,
                "rcmt": comment_clean,
                "edp": json.dumps(body.edited_draft_payload, ensure_ascii=False)
                if body.edited_draft_payload is not None
                else None,
                "dstatus": next_dispatch_status,
                "ruid": reviewer_uid,
                "now": now,
            },
        )
    ).scalar_one_or_none()
    await db.commit()

    if updated_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该草稿已被其他审批请求处理，请刷新后查看最新状态",
        )

    if normalized_decision in ("approved", "approved_with_edit"):
        final_draft = (
            dict(body.edited_draft_payload)
            if normalized_decision == "approved_with_edit" and body.edited_draft_payload is not None
            else _parse_dict(row.get("draft_payload"))
        )
        if final_draft or row.get("draft_action_type"):
            await dispatch_approved_run(
                db,
                run_row=dict(row),
                final_draft=final_draft,
                reviewer=current_user,
            )

    return _serialize_run(await _fetch_run_joined(db, run_id))
