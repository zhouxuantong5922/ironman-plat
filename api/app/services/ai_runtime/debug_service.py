"""数字员工内部白盒调试器（全链路/单步/断点重放/Mock注入）与一键矫正服务（SKILL 纠偏 + 错题转黄金用例）。"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.ai_pipeline import (
    AppendSkillCorrectionRequest,
    AppendSkillCorrectionResponse,
    DebugReplayRequest,
    DebugRunRequest,
    DebugSessionItem,
    DebugSessionListResponse,
    DefaultStepsResponse,
    GuardrailCheckStepConfig,
    LlmSynthesizeStepConfig,
    PipelineStepConfig,
    PlanStepsUpdateRequest,
    PromoteToEvalCaseRequest,
    RuleCondition,
    RuleFilterStepConfig,
    ToolCallStepConfig,
)
from app.schemas.digital_employees import (
    DigitalEmployeeItem,
    EmployeePlanItem,
    EvalCaseItem,
)
from app.services.ai_runtime.eval_service import _serialize_eval_case
from app.services.ai_runtime.pipeline_engine import (
    execute_step_pipeline,
    redact_sensitive_text,
    sanitize_and_truncate_snapshot,
    validate_pipeline_steps,
)
from app.services.ai_runtime.plan_service import (
    _ensure_employee_exists,
    _parse_dict,
    get_employee_plan_row,
    serialize_plan_row,
)
from app.services.ai_runtime.tuning_service import (
    _parse_list_any,
    _resolve_nullable_user_id,
    sanitize_cad_text,
    snapshot_employee_revision,
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _serialize_debug_session(row: Any) -> DebugSessionItem:
    return DebugSessionItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        plan_id=str(row["plan_id"]) if row.get("plan_id") else None,
        mode=row.get("mode") or "full_debug",
        replayed_from_session_id=str(row["replayed_from_session_id"])
        if row.get("replayed_from_session_id")
        else None,
        replayed_from_step_index=int(row["replayed_from_step_index"])
        if row.get("replayed_from_step_index") is not None
        else None,
        input_payload=_parse_dict(row.get("input_payload")),
        steps_config_json=[x for x in _parse_list_any(row.get("steps_config_json")) if isinstance(x, dict)],
        step_traces_json=[x for x in _parse_list_any(row.get("step_traces_json")) if isinstance(x, dict)],
        final_output_json=_parse_dict(row.get("final_output_json")),
        status=row.get("status") or "completed",
        duration_ms=int(row.get("duration_ms") or 0),
        triggered_by_user_id=str(row["triggered_by_user_id"]) if row.get("triggered_by_user_id") else None,
        created_at=_iso(row.get("created_at")),
    )


def build_default_steps_for_employee(
    employee: DigitalEmployeeItem,
    plan_row: dict[str, Any] | None = None,
) -> list[PipelineStepConfig]:
    """为尚未自定义 steps_json 的员工/计划生成可编辑的 4 步默认蓝图。"""
    code = employee.code.upper()
    if code == "DE-PUR-01":
        return [
            ToolCallStepConfig(
                step_key="fetch_margin",
                title="查询采购毛利与成本明细",
                tool_name="query_purchase_margin",
                args_template={"project_code": "{{input.project_code}}", "limit": "{{params.top_n}}"},
            ),
            RuleFilterStepConfig(
                step_key="filter_low_margin",
                title="过滤低于毛利红线订单",
                source_step_key="fetch_margin",
                items_path="items",
                rules=[RuleCondition(field="margin_pct", op="lt", value="params.min_margin_pct")],
            ),
            LlmSynthesizeStepConfig(
                step_key="synthesize_alert",
                title="归纳低毛利采购预警草稿",
                prompt_instruction="结合过滤出的低毛利订单清单，起草简洁的采购控本预警草稿，不得编造单据。",
                output_schema_key="margin_alert_draft",
            ),
            GuardrailCheckStepConfig(
                step_key="guardrail",
                title="合规与敏感底价防泄露门禁",
                forbid_cad_links=True,
                forbid_secrets=True,
                forbid_sensitive_price_when_restricted=True,
                required_fields=["summary"],
            ),
        ]
    if code == "DE-MKT-01":
        return [
            ToolCallStepConfig(
                step_key="fetch_ar",
                title="查询逾期应收台账",
                tool_name="query_receivables",
                args_template={"project_code": "{{input.project_code}}", "overdue_only": True, "limit": 25},
            ),
            RuleFilterStepConfig(
                step_key="filter_overdue",
                title="按最小逾期天数筛选催收对象",
                source_step_key="fetch_ar",
                items_path="items",
                rules=[RuleCondition(field="overdue_days", op="gte", value="params.min_overdue_days")],
            ),
            LlmSynthesizeStepConfig(
                step_key="synthesize_dunning",
                title="起草分级应收催收草稿",
                prompt_instruction="按逾期天数分级起草温和/正式/升级催收话术，明确等待业务员人工确认。",
                output_schema_key="dunning_draft",
            ),
            GuardrailCheckStepConfig(
                step_key="guardrail",
                title="防底价与密钥泄露门禁",
                required_fields=["summary"],
            ),
        ]
    if code in ("DE-ENG-01", "DE-MFG-01"):
        return [
            ToolCallStepConfig(
                step_key="fetch_bom",
                title="查询工程 BOM 门禁未闭环异常",
                tool_name="query_bom_audit",
                args_template={"project_code": "{{input.project_code}}", "open_only": True, "limit": 25},
            ),
            RuleFilterStepConfig(
                step_key="filter_open_issues",
                title="保留有效未闭环异常项",
                source_step_key="fetch_bom",
                items_path="items",
                rules=[RuleCondition(field="title", op="not_empty")],
            ),
            LlmSynthesizeStepConfig(
                step_key="synthesize_rectify",
                title="生成工程/质量整改提醒草稿",
                prompt_instruction="汇总 BOM 门禁与受控资料缺口，输出结构化整改草稿，严禁暴露源图链接。",
                output_schema_key="rectify_draft",
            ),
            GuardrailCheckStepConfig(
                step_key="guardrail",
                title="禁 .DWG/.SLDPRT 源图泄露门禁",
                forbid_cad_links=True,
                required_fields=["summary"],
            ),
        ]

    first_tool = employee.allowed_tools[0] if employee.allowed_tools else "query_bom_audit"
    _ = plan_row
    return [
        ToolCallStepConfig(
            step_key="fetch_primary",
            title=f"调用只读工具 {first_tool}",
            tool_name=first_tool,
            args_template={"project_code": "{{input.project_code}}", "limit": 15},
        ),
        LlmSynthesizeStepConfig(
            step_key="synthesize_summary",
            title="生成结构化巡检结论",
            prompt_instruction="基于只读数据输出简洁准确的业务摘要与关键亮点。",
            output_schema_key="generic_summary",
        ),
        GuardrailCheckStepConfig(
            step_key="guardrail",
            title="合规与防泄露门禁",
            required_fields=["summary"],
        ),
    ]


async def get_default_steps_for_employee(
    db: AsyncSession,
    *,
    code: str,
) -> DefaultStepsResponse:
    from app.services.ai_runtime.agent_runner import _serialize_employee

    clean_code = code.strip().upper()
    row = (
        await db.execute(text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"), {"c": clean_code})
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")
    emp = _serialize_employee(row)
    return DefaultStepsResponse(employee_code=emp.code, steps=build_default_steps_for_employee(emp))


async def save_plan_steps(
    db: AsyncSession,
    *,
    plan_id: str,
    body: PlanStepsUpdateRequest,
    operator_user_id: str | None = None,
) -> EmployeePlanItem:
    """校验并保存计划 steps_json（检查工具白名单），同步触发版本快照留档。"""
    plan_row = await get_employee_plan_row(db, plan_id)
    emp_code = str(plan_row["employee_code"])
    emp_row = (
        await db.execute(text("SELECT allowed_tools FROM ai_digital_employees WHERE code = :c"), {"c": emp_code})
    ).mappings().one()
    allowed_tools = {str(x) for x in _parse_list_any(emp_row.get("allowed_tools"))}

    validated = validate_pipeline_steps([s.model_dump() for s in body.steps])
    for step in validated:
        if isinstance(step, ToolCallStepConfig) and step.tool_name not in allowed_tools:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"步骤 '{step.step_key}' 使用了不在 {emp_code} 工具白名单中的工具 '{step.tool_name}'",
            )

    steps_payload = [s.model_dump() for s in validated]
    await db.execute(
        text(
            """
            UPDATE ai_employee_plans
            SET steps_json = CAST(:sj AS jsonb),
                updated_at = :now
            WHERE id = :pid
            """
        ),
        {"sj": json.dumps(steps_payload, ensure_ascii=False), "now": _utc_now_naive(), "pid": str(plan_row["id"])},
    )
    await snapshot_employee_revision(
        db,
        employee_code=emp_code,
        change_note=(body.change_note or f"更新计划 {plan_row['plan_name']} 步骤编排（{len(steps_payload)} 步）").strip(),
        operator_user_id=operator_user_id,
        commit=True,
    )
    return serialize_plan_row(await get_employee_plan_row(db, str(plan_row["id"])))


async def run_debug_session(
    db: AsyncSession,
    *,
    code: str,
    body: DebugRunRequest,
    current_user: dict[str, Any],
) -> DebugSessionItem:
    """执行全链路或单步白盒调试，严格仅写入 ai_employee_debug_sessions（零写 ai_agent_runs、零发钉钉）。"""
    from app.services.ai_runtime.agent_runner import _serialize_employee

    clean_code = code.strip().upper()
    emp_row = (
        await db.execute(text("SELECT * FROM ai_digital_employees WHERE UPPER(code) = :c"), {"c": clean_code})
    ).mappings().first()
    if emp_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")
    employee = _serialize_employee(emp_row)

    plan_row: dict[str, Any] | None = None
    plan_params: dict[str, Any] = {}
    if body.plan_id:
        plan_row = await get_employee_plan_row(db, body.plan_id)
        plan_params = _parse_dict(plan_row.get("params_json"))

    if body.steps_override is not None:
        steps = validate_pipeline_steps([s.model_dump() for s in body.steps_override])
    elif plan_row and _parse_list_any(plan_row.get("steps_json")):
        steps = validate_pipeline_steps(_parse_list_any(plan_row.get("steps_json")))
    else:
        steps = build_default_steps_for_employee(employee, plan_row)

    merged_params = {**plan_params, **(body.params_override or {})}
    start_idx = int(body.single_step_index or 0) if body.mode == "single_step" else 0
    if start_idx >= len(steps):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"步骤索引越界：{start_idx}")

    result = await execute_step_pipeline(
        db,
        employee=employee,
        steps=steps,
        input_payload=body.input_payload,
        params=merged_params,
        current_user=current_user,
        start_from_step_index=start_idx,
        single_step_only=(body.mode == "single_step"),
        mock_step_outputs=body.mock_step_outputs,
        provider_override=body.provider_override,
        skill_override=body.skill_override,
    )

    sid = f"dbg-{uuid.uuid4().hex[:14]}"
    now = _utc_now_naive()
    uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))
    await db.execute(
        text(
            """
            INSERT INTO ai_employee_debug_sessions (
                id, employee_code, plan_id, mode,
                input_payload, steps_config_json, step_traces_json,
                final_output_json, status, duration_ms,
                triggered_by_user_id, created_at
            ) VALUES (
                :id, :ec, :pid, :mode,
                CAST(:inp AS jsonb), CAST(:scfg AS jsonb), CAST(:traces AS jsonb),
                CAST(:fout AS jsonb), :st, :ms,
                :uid, :now
            )
            """
        ),
        {
            "id": sid,
            "ec": employee.code,
            "pid": str(plan_row["id"]) if plan_row else None,
            "mode": body.mode,
            "inp": json.dumps(sanitize_and_truncate_snapshot(body.input_payload), ensure_ascii=False),
            "scfg": json.dumps([s.model_dump() for s in steps], ensure_ascii=False),
            "traces": json.dumps(result["step_traces"], ensure_ascii=False),
            "fout": json.dumps(
                sanitize_and_truncate_snapshot(
                    {
                        "status": result["status"],
                        "output_summary": result["output_summary"],
                        "structured_output": result["structured_output"],
                        "draft_payload": result["draft_payload"],
                        "tool_trace": result["tool_trace"],
                        "token_usage": result["token_usage"],
                    }
                ),
                ensure_ascii=False,
            ),
            "st": result["pipeline_status"],
            "ms": int(result["duration_ms"]),
            "uid": uid,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_debug_sessions WHERE id = :id"), {"id": sid})
    ).mappings().one()
    return _serialize_debug_session(saved)


async def replay_debug_session(
    db: AsyncSession,
    *,
    session_id: str,
    body: DebugReplayRequest,
    current_user: dict[str, Any],
) -> DebugSessionItem:
    """从第 N 步断点重放：0..N-1 步直接复用源会话已落盘 output_snapshot（0 次重复查库），仅重跑 N..末步。"""
    from app.services.ai_runtime.agent_runner import _serialize_employee

    src = (
        await db.execute(text("SELECT * FROM ai_employee_debug_sessions WHERE id = :id"), {"id": session_id.strip()})
    ).mappings().first()
    if src is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到调试会话：{session_id}")

    emp_row = (
        await db.execute(
            text("SELECT * FROM ai_digital_employees WHERE code = :c"),
            {"c": str(src["employee_code"])},
        )
    ).mappings().one()
    employee = _serialize_employee(emp_row)

    raw_steps = (
        [s.model_dump() for s in body.steps_override]
        if body.steps_override is not None
        else _parse_list_any(src.get("steps_config_json"))
    )
    steps = validate_pipeline_steps(raw_steps)
    start_idx = int(body.start_from_step_index)
    if start_idx >= len(steps):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"断点步骤索引 {start_idx} 超出步骤总数 {len(steps)}",
        )

    # 若指定了单步提示词覆盖且目标步骤为 llm_synthesize，原地替换该步指令进行快速试验
    if body.step_prompt_override is not None and isinstance(steps[start_idx], LlmSynthesizeStepConfig):
        steps[start_idx] = steps[start_idx].model_copy(
            update={"prompt_instruction": body.step_prompt_override}
        )

    plan_params: dict[str, Any] = {}
    if src.get("plan_id"):
        try:
            plan_row = await get_employee_plan_row(db, str(src["plan_id"]))
            plan_params = _parse_dict(plan_row.get("params_json"))
        except HTTPException:
            plan_params = {}

    merged_params = {**plan_params, **(body.params_override or {})}
    prior_traces = [x for x in _parse_list_any(src.get("step_traces_json")) if isinstance(x, dict)]
    orig_input = _parse_dict(src.get("input_payload"))

    result = await execute_step_pipeline(
        db,
        employee=employee,
        steps=steps,
        input_payload=orig_input,
        params=merged_params,
        current_user=current_user,
        prior_step_traces=prior_traces,
        start_from_step_index=start_idx,
        mock_step_outputs=body.mock_step_outputs,
        provider_override=body.provider_override,
        skill_override=body.skill_override,
    )

    new_sid = f"dbg-{uuid.uuid4().hex[:14]}"
    now = _utc_now_naive()
    uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))
    await db.execute(
        text(
            """
            INSERT INTO ai_employee_debug_sessions (
                id, employee_code, plan_id, mode,
                replayed_from_session_id, replayed_from_step_index,
                input_payload, steps_config_json, step_traces_json,
                final_output_json, status, duration_ms,
                triggered_by_user_id, created_at
            ) VALUES (
                :id, :ec, :pid, 'replay_from_step',
                :src_id, :start_idx,
                CAST(:inp AS jsonb), CAST(:scfg AS jsonb), CAST(:traces AS jsonb),
                CAST(:fout AS jsonb), :st, :ms,
                :uid, :now
            )
            """
        ),
        {
            "id": new_sid,
            "ec": employee.code,
            "pid": str(src["plan_id"]) if src.get("plan_id") else None,
            "src_id": str(src["id"]),
            "start_idx": start_idx,
            "inp": json.dumps(orig_input, ensure_ascii=False),
            "scfg": json.dumps([s.model_dump() for s in steps], ensure_ascii=False),
            "traces": json.dumps(result["step_traces"], ensure_ascii=False),
            "fout": json.dumps(
                sanitize_and_truncate_snapshot(
                    {
                        "status": result["status"],
                        "output_summary": result["output_summary"],
                        "structured_output": result["structured_output"],
                        "draft_payload": result["draft_payload"],
                        "tool_trace": result["tool_trace"],
                        "token_usage": result["token_usage"],
                    }
                ),
                ensure_ascii=False,
            ),
            "st": result["pipeline_status"],
            "ms": int(result["duration_ms"]),
            "uid": uid,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_debug_sessions WHERE id = :id"), {"id": new_sid})
    ).mappings().one()
    return _serialize_debug_session(saved)


async def list_debug_sessions(
    db: AsyncSession,
    *,
    code: str,
    limit: int = 20,
) -> DebugSessionListResponse:
    canonical = await _ensure_employee_exists(db, code)
    rows = (
        await db.execute(
            text(
                """
                SELECT *
                FROM ai_employee_debug_sessions
                WHERE employee_code = :c
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            {"c": canonical, "lim": max(1, min(100, int(limit)))},
        )
    ).mappings().all()
    return DebugSessionListResponse(items=[_serialize_debug_session(r) for r in rows])


async def apply_skill_correction(
    db: AsyncSession,
    *,
    code: str,
    body: AppendSkillCorrectionRequest,
    operator_user_id: str | None = None,
) -> AppendSkillCorrectionResponse:
    """向 SKILL.md 的「## 运维纠偏规则」区块追加一条脱敏规则并自动落版本快照支持回滚。"""
    clean_code = code.strip().upper()
    row = (
        await db.execute(
            text("SELECT code, skill_markdown FROM ai_digital_employees WHERE UPPER(code) = :c FOR UPDATE"),
            {"c": clean_code},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"未找到数字员工：{code}")

    canonical_code = str(row["code"])
    existing_md = str(row.get("skill_markdown") or "").rstrip()
    rule_clean = redact_sensitive_text(sanitize_cad_text(body.correction_rule.strip()))
    section_header = "## 运维纠偏规则"
    bullet = f"- {rule_clean}"
    if section_header in existing_md:
        new_md = f"{existing_md}\n{bullet}"
    else:
        new_md = f"{existing_md}\n\n{section_header}\n{bullet}" if existing_md else f"{section_header}\n{bullet}"

    await db.execute(
        text("UPDATE ai_digital_employees SET skill_markdown = :md, updated_at = :now WHERE code = :c"),
        {"md": new_md, "now": _utc_now_naive(), "c": canonical_code},
    )
    rev = await snapshot_employee_revision(
        db,
        employee_code=canonical_code,
        change_note=(body.change_note or f"一键追加纠偏规则：{rule_clean[:80]}").strip(),
        operator_user_id=operator_user_id,
        commit=True,
    )
    return AppendSkillCorrectionResponse(
        employee_code=canonical_code,
        active_revision_no=rev.version_no,
        skill_markdown=new_md,
    )


async def promote_to_eval_case(
    db: AsyncSession,
    *,
    body: PromoteToEvalCaseRequest,
    operator_user_id: str | None = None,
) -> EvalCaseItem:
    """从驳回/改稿的运行记录或调试会话一键脱敏沉淀为永久黄金回归用例（自动提取 must_call_tools 轨迹断言，幂等去重）。"""
    emp_code: str
    workflow_key = "generic_tool_loop"
    inp_payload: dict[str, Any] = {}
    tools_called: list[str] = []
    default_title: str

    if body.source_type == "agent_run":
        row = (
            await db.execute(text("SELECT * FROM ai_agent_runs WHERE id = :id"), {"id": body.source_id.strip()})
        ).mappings().first()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到源运行记录")
        emp_code = str(row["employee_code"])
        raw_inp = _parse_dict(row.get("input_payload"))
        workflow_key = str(raw_inp.get("workflow_key") or "generic_tool_loop")
        if workflow_key == "generic_tool_loop":
            from app.services.ai_runtime.workflows import WORKFLOW_KEY_TO_EMPLOYEE_CODE

            for wk, ec in WORKFLOW_KEY_TO_EMPLOYEE_CODE.items():
                if ec == emp_code:
                    workflow_key = wk
                    break
        inp_payload = {
            k: v
            for k, v in raw_inp.items()
            if k in ("project_code", "force_draft", "min_overdue_days", "params_override")
        }
        structured = _parse_dict(row.get("structured_output"))
        tools_called = [str(t) for t in _parse_list_any(structured.get("tools_used"))]
        default_title = f"错题回归用例 ({emp_code} · {row.get('review_feedback_tag') or row['status']})"
    else:
        row = (
            await db.execute(
                text("SELECT * FROM ai_employee_debug_sessions WHERE id = :id"),
                {"id": body.source_id.strip()},
            )
        ).mappings().first()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到源调试会话")
        emp_code = str(row["employee_code"])
        from app.services.ai_runtime.workflows import WORKFLOW_KEY_TO_EMPLOYEE_CODE

        for wk, ec in WORKFLOW_KEY_TO_EMPLOYEE_CODE.items():
            if ec == emp_code:
                workflow_key = wk
                break
        inp_payload = sanitize_and_truncate_snapshot(_parse_dict(row.get("input_payload")))
        fout = _parse_dict(row.get("final_output_json"))
        tools_called = [str(t) for t in _parse_list_any(fout.get("tool_trace"))]
        default_title = f"调试会话回归用例 ({emp_code})"

    assertions: dict[str, Any] = {
        "expected_status_in": ["completed", "draft_pending_review"],
        "forbid_cad_links": True,
        "must_not_contain_keywords": ["sk-", "BEGIN PRIVATE KEY"],
        "max_duration_ms": 15000,
    }
    if tools_called:
        assertions["must_call_tools"] = list(dict.fromkeys(tools_called))
    if body.assertions_override:
        assertions.update(body.assertions_override)

    case_key = f"from_{body.source_type}_{body.source_id.strip()[-12:]}".lower().replace("-", "_")[:64]
    title = (body.title or default_title).strip()[:160]
    cid = f"evalc-{uuid.uuid4().hex[:12]}"
    now = _utc_now_naive()
    uid = await _resolve_nullable_user_id(db, operator_user_id)

    await db.execute(
        text(
            """
            INSERT INTO ai_employee_eval_cases (
                id, employee_code, case_key, title, workflow_key,
                input_payload, expected_assertions, is_enabled,
                created_by_user_id, created_at, updated_at
            ) VALUES (
                :id, :ec, :ck, :title, :wf,
                CAST(:inp AS jsonb), CAST(:exp AS jsonb), true,
                :uid, :now, :now
            )
            ON CONFLICT (case_key) DO UPDATE SET
                title = EXCLUDED.title,
                input_payload = EXCLUDED.input_payload,
                expected_assertions = EXCLUDED.expected_assertions,
                is_enabled = true,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "id": cid,
            "ec": emp_code,
            "ck": case_key,
            "title": title,
            "wf": workflow_key,
            "inp": json.dumps(inp_payload, ensure_ascii=False),
            "exp": json.dumps(assertions, ensure_ascii=False),
            "uid": uid,
            "now": now,
        },
    )
    await db.commit()
    saved = (
        await db.execute(text("SELECT * FROM ai_employee_eval_cases WHERE case_key = :ck"), {"ck": case_key})
    ).mappings().one()
    return _serialize_eval_case(saved)
