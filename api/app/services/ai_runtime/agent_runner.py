"""数字员工真实运行时引擎：配置 CRUD、多步只读工具循环、确定性巡检编排、多模型密级路由与草稿人工审批闭环。"""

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
    ToolCatalogOption,
)
from app.services.ai_runtime.tool_registry import (
    SEMANTIC_TOOLS,
    execute_semantic_tool,
    list_semantic_tools_for_user,
)
from app.services.ai_runtime.workflows import (
    DETERMINISTIC_WORKFLOW_CODES,
    WorkflowOutcome,
    run_de_eng_01_workflow,
    run_de_fin_01_workflow,
    run_de_mkt_01_workflow,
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
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


def _serialize_run(row: Any) -> AgentRunItem:
    dp = row.get("draft_payload")
    return AgentRunItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        employee_name=str(row.get("employee_name") or row["employee_code"]),
        department=str(row.get("department") or ""),
        trigger_type=str(row.get("trigger_type") or "manual"),
        triggered_by_user_id=str(row["triggered_by_user_id"]) if row.get("triggered_by_user_id") else None,
        input_payload=_parse_dict(row.get("input_payload")),
        status=row["status"],
        output_summary=str(row["output_summary"]) if row.get("output_summary") is not None else None,
        structured_output=_parse_dict(row.get("structured_output")),
        draft_action_type=str(row["draft_action_type"]) if row.get("draft_action_type") else None,
        draft_payload=_parse_dict(dp) if dp is not None else None,
        reviewed_by_user_id=str(row["reviewed_by_user_id"]) if row.get("reviewed_by_user_id") else None,
        reviewed_at=_iso(row.get("reviewed_at")) or None,
        token_usage=_parse_dict(row.get("token_usage")),
        error_message=str(row["error_message"]) if row.get("error_message") else None,
        duration_ms=int(row.get("duration_ms") or 0),
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


async def list_digital_employees(db: AsyncSession) -> DigitalEmployeeListResponse:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, code, name, department, report_to, current_level, target_level,
                       service_user_id, skill_markdown, allowed_tools, allowed_kbs,
                       model_policy, schedule_cron, is_enabled, max_steps, max_tokens,
                       related_route, metadata_json, created_at, updated_at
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
        items=[_serialize_employee(r, stats_map.get(str(r["code"]))) for r in rows],
        available_tools=tools_catalog,
    )


async def update_digital_employee(
    db: AsyncSession,
    *,
    code: str,
    body: DigitalEmployeeUpdateRequest,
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
    await db.commit()
    updated = (
        await db.execute(text("SELECT * FROM ai_digital_employees WHERE id = :id"), {"id": str(row["id"])})
    ).mappings().one()
    return _serialize_employee(updated)


async def _run_generic_tool_loop(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    current_user: dict[str, Any],
    req: DigitalEmployeeRunRequest,
) -> WorkflowOutcome:
    """多步只读工具调用循环（适用于自定义 prompt / 项目分析或其他 5 名数字员工）。"""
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

    # 根据输入参数确定要执行的只读步骤（受 max_steps 上限保护）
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
        # 按该数字员工白名单顺序执行最多 2 个核心只读检查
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


async def _try_llm_polish_summary(
    db: AsyncSession,
    *,
    employee: DigitalEmployeeItem,
    base_summary: str,
    structured_output: dict[str, Any],
) -> tuple[str, dict[str, Any], str, str]:
    """按 model_policy 路由模型（local_only 强制仅走 red_internal 内网通道）；无 live 可用通道时无损返回确定性摘要。"""
    records = await load_all_llm_provider_records(db)
    require_red = employee.model_policy == "local_only"
    try:
        rec, model_name, _rerouted = _select_target_provider(
            records,
            requested_model="",
            require_red_zone=require_red,
        )
    except HTTPException:
        return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "deterministic", "rule-engine"

    item = rec["item"]
    # 仅当目标通道明确处于 live 且有 key（或内网通道）时尝试润色；失败即静默降级至确定性结论，不阻断巡检
    can_live = item.mode == "live" and (item.protocol == "ollama" or bool(rec.get("api_key")) or item.data_zone == "red_internal")
    if not can_live:
        return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name

    # 注意：本地开发机若未启动 Ollama，跳过长阻塞避免试跑超时；仅在明确配置外部/内网可达通道时执行短超时润色
    if item.protocol == "ollama":
        from app.services.ai_hub_service import probe_ollama_models

        online, _ = await probe_ollama_models(item.base_url)
        if not online:
            return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name

    try:
        prompt_json = json.dumps(structured_output, ensure_ascii=False)[:2200]
        polished, usage = await _call_upstream_sync(
            rec=rec,
            model_name=model_name,
            openai_messages=[
                {
                    "role": "system",
                    "content": f"{employee.skill_markdown}\n请用不超过 180 字的中文输出简洁专业结论，不得编造数据。",
                },
                {
                    "role": "user",
                    "content": f"基线结论：{base_summary}\n结构化采集数据：{prompt_json}",
                },
            ],
            temperature=0.1,
            max_tokens=min(512, employee.max_tokens),
        )
        if polished.strip():
            return polished.strip(), usage, item.provider_key, model_name
    except Exception:
        logger.debug("数字员工 LLM 润色降级至确定性摘要 code=%s", employee.code, exc_info=True)

    return base_summary, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, item.provider_key, model_name


async def run_digital_employee(
    db: AsyncSession,
    *,
    code: str,
    body: DigitalEmployeeRunRequest,
    current_user: dict[str, Any],
) -> AgentRunItem:
    """触发指定数字员工执行（落库 ai_agent_runs + sys_ai_audit_logs）。"""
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
                id, employee_code, trigger_type, triggered_by_user_id,
                input_payload, status, created_at, updated_at
            ) VALUES (
                :id, :employee_code, :trigger_type, :uid,
                CAST(:input_payload AS jsonb), 'running', :now, :now
            )
            """
        ),
        {
            "id": run_id,
            "employee_code": employee.code,
            "trigger_type": body.trigger_type,
            "uid": triggered_uid,
            "input_payload": json.dumps(input_payload, ensure_ascii=False),
            "now": now,
        },
    )
    await db.commit()

    t0 = time.monotonic()
    try:
        # 优先走首批 3 岗位的确定性巡检流（除非用户显式给出自由 prompt）
        use_deterministic = employee.code in DETERMINISTIC_WORKFLOW_CODES and not (body.prompt and body.prompt.strip())
        if use_deterministic and employee.code == "DE-ENG-01":
            outcome = await run_de_eng_01_workflow(
                db,
                current_user=current_user,
                allowed_tools=employee.allowed_tools,
                project_code=body.project_code,
                force_draft=body.force_draft,
            )
        elif use_deterministic and employee.code == "DE-MKT-01":
            outcome = await run_de_mkt_01_workflow(
                db,
                current_user=current_user,
                allowed_tools=employee.allowed_tools,
                project_code=body.project_code,
                min_overdue_days=body.min_overdue_days,
                force_draft=body.force_draft,
            )
        elif use_deterministic and employee.code == "DE-FIN-01":
            outcome = await run_de_fin_01_workflow(
                db,
                current_user=current_user,
                allowed_tools=employee.allowed_tools,
            )
        else:
            outcome = await _run_generic_tool_loop(
                db,
                employee=employee,
                current_user=current_user,
                req=body,
            )

        final_summary, token_usage, used_provider, used_model = await _try_llm_polish_summary(
            db,
            employee=employee,
            base_summary=outcome.output_summary,
            structured_output=outcome.structured_output,
        )
        duration_ms = max(1, int((time.monotonic() - t0) * 1000))
        structured = {
            **outcome.structured_output,
            "tools_used": outcome.tools_used or [],
            "model_policy": employee.model_policy,
            "provider_key": used_provider,
            "model_name": used_model,
        }

        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET status = :status,
                    output_summary = :summary,
                    structured_output = CAST(:structured AS jsonb),
                    draft_action_type = :draft_type,
                    draft_payload = CAST(:draft_payload AS jsonb),
                    token_usage = CAST(:token_usage AS jsonb),
                    duration_ms = :duration_ms,
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {
                "id": run_id,
                "status": outcome.status,
                "summary": final_summary,
                "structured": json.dumps(structured, ensure_ascii=False),
                "draft_type": outcome.draft_action_type,
                "draft_payload": json.dumps(outcome.draft_payload, ensure_ascii=False)
                if outcome.draft_payload is not None
                else None,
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
            status_text=outcome.status,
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

    saved = (
        await db.execute(
            text(
                """
                SELECT r.*, e.name AS employee_name, e.department
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
                WHERE r.id = :id
                """
            ),
            {"id": run_id},
        )
    ).mappings().one()
    return _serialize_run(saved)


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
                SELECT r.*, e.name AS employee_name, e.department
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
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


async def review_agent_run(
    db: AsyncSession,
    *,
    run_id: str,
    body: AgentRunReviewRequest,
    current_user: dict[str, Any],
) -> AgentRunItem:
    """人工一键批准/驳回数字员工待确认草稿（L2/L3/L4 严格人工把关闭环）。"""
    row = (
        await db.execute(
            text(
                """
                SELECT r.*, e.name AS employee_name, e.department
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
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

    new_status = "approved" if body.decision == "approve" else "rejected"
    now = _utc_now_naive()
    reviewer_uid = await _resolve_nullable_user_id(db, str(current_user.get("id") or ""))
    reviewer_name = str(current_user.get("name") or current_user.get("username") or "审核人")

    draft_payload = _parse_dict(row.get("draft_payload"))
    draft_payload["review_receipt"] = {
        "decision": body.decision,
        "reviewer_name": reviewer_name,
        "comment": (body.comment or "").strip(),
        "reviewed_at": now.isoformat(),
        "execution_note": (
            "已人工确认并归档执行回执（严格遵守用友只读与外发人工把关规范）"
            if body.decision == "approve"
            else "已人工驳回该草稿，未执行任何下游动作"
        ),
    }

    await db.execute(
        text(
            """
            UPDATE ai_agent_runs
            SET status = :st,
                draft_payload = CAST(:dp AS jsonb),
                reviewed_by_user_id = :ruid,
                reviewed_at = :now,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": run_id,
            "st": new_status,
            "dp": json.dumps(draft_payload, ensure_ascii=False),
            "ruid": reviewer_uid,
            "now": now,
        },
    )
    await db.commit()

    updated = (
        await db.execute(
            text(
                """
                SELECT r.*, e.name AS employee_name, e.department
                FROM ai_agent_runs r
                JOIN ai_digital_employees e ON e.code = r.employee_code
                WHERE r.id = :id
                """
            ),
            {"id": run_id},
        )
    ).mappings().one()
    return _serialize_run(updated)
