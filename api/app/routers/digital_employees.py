"""数字员工真实控制台路由：档案维护、1对N独立计划、运行开关、三态审批闭环与调优评测台（版本回滚/Few-Shot/Shadow A-B/黄金评测）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.ai_pipeline import (
    AppendSkillCorrectionRequest,
    AppendSkillCorrectionResponse,
    DebugReplayRequest,
    DebugRunRequest,
    DebugSessionItem,
    DebugSessionListResponse,
    DefaultStepsResponse,
    PlanStepsUpdateRequest,
    PromoteToEvalCaseRequest,
)
from app.schemas.digital_employees import (
    AgentRunItem,
    AgentRunListResponse,
    AgentRunReviewRequest,
    DigitalEmployeeItem,
    DigitalEmployeeListResponse,
    DigitalEmployeeRunRequest,
    DigitalEmployeeUpdateRequest,
    EmployeeDiagnosticsResponse,
    EmployeePlanCreateRequest,
    EmployeePlanItem,
    EmployeePlanListResponse,
    EmployeePlanRunRequest,
    EmployeePlanUpdateRequest,
    EmployeeRevisionListResponse,
    EvalCaseCreateRequest,
    EvalCaseItem,
    EvalCaseListResponse,
    EvalCaseUpdateRequest,
    EvalRunItem,
    EvalRunListResponse,
    GoldenEvalSuiteRunRequest,
    PromoteFewShotRequest,
    PromoteFewShotResponse,
    RuntimeSwitchesResponse,
    RuntimeSwitchesUpdateRequest,
    ShadowAbRequest,
)
from app.services.ai_runtime import (
    apply_skill_correction,
    create_employee_plan,
    create_eval_case,
    delete_employee_plan,
    delete_eval_case,
    delete_few_shot_example,
    get_default_steps_for_employee,
    get_employee_tuning_diagnostics,
    get_runtime_switches,
    list_agent_runs,
    list_debug_sessions,
    list_digital_employees,
    list_employee_plans,
    list_employee_revisions,
    list_eval_cases,
    list_eval_runs,
    promote_run_to_few_shot,
    promote_to_eval_case,
    replay_debug_session,
    reset_plan_pause,
    review_agent_run,
    rollback_employee_revision,
    run_debug_session,
    run_digital_employee,
    run_employee_plan,
    run_golden_eval_suite,
    run_shadow_ab,
    save_plan_steps,
    update_digital_employee,
    update_employee_plan,
    update_eval_case,
    update_runtime_switches,
)

router = APIRouter(prefix="/api/digital-employees", tags=["digital-employees"])

_admin_guard = require_roles("admin", "it_admin")


@router.get("", response_model=DigitalEmployeeListResponse, summary="获取数字员工档案、1对N计划与7天质量统计")
async def get_digital_employees(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DigitalEmployeeListResponse:
    return await list_digital_employees(db)


# 固定静态前缀路由必须置于 /{code} 参数路由之前，避免路径匹配冲突
@router.get(
    "/runtime-switches",
    response_model=RuntimeSwitchesResponse,
    summary="查询数字员工定时调度与钉钉派发全局总开关",
)
async def get_digital_employee_runtime_switches(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> RuntimeSwitchesResponse:
    return await get_runtime_switches(db)


@router.put(
    "/runtime-switches",
    response_model=RuntimeSwitchesResponse,
    summary="更新数字员工定时调度与钉钉派发全局总开关（管理员）",
)
async def put_digital_employee_runtime_switches(
    body: RuntimeSwitchesUpdateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> RuntimeSwitchesResponse:
    actor = str(admin.get("name") or admin.get("username") or "admin")
    return await update_runtime_switches(db, body=body, updated_by=actor)


@router.get("/runs", response_model=AgentRunListResponse, summary="查询数字员工执行历史与待确认草稿队列")
async def get_digital_employee_runs(
    employee_code: str | None = Query(default=None, max_length=32),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> AgentRunListResponse:
    return await list_agent_runs(
        db,
        current_user=current_user,
        employee_code=employee_code,
        status_filter=status_filter,
        limit=limit,
    )


@router.post("/runs/{run_id}/review", response_model=AgentRunItem, summary="人工三态审批数字员工草稿并按开关受控派发")
async def post_review_agent_run(
    run_id: str,
    body: AgentRunReviewRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> AgentRunItem:
    return await review_agent_run(
        db,
        run_id=run_id,
        body=body,
        current_user=current_user,
    )


@router.post(
    "/runs/{run_id}/promote-few-shot",
    response_model=PromoteFewShotResponse,
    summary="从已批准运行记录幂等沉淀 Few-Shot 范例（管理员）",
)
async def post_promote_run_few_shot(
    run_id: str,
    body: PromoteFewShotRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> PromoteFewShotResponse:
    return await promote_run_to_few_shot(
        db,
        run_id=run_id,
        body=body,
        operator_user=admin,
    )


@router.put("/plans/{plan_id}", response_model=EmployeePlanItem, summary="更新数字员工独立计划与阈值配置（管理员）")
async def put_employee_plan(
    plan_id: str,
    body: EmployeePlanUpdateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeePlanItem:
    return await update_employee_plan(db, plan_id=plan_id, body=body)


@router.delete("/plans/{plan_id}", summary="删除数字员工独立计划（管理员）")
async def delete_employee_plan_route(
    plan_id: str,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    return await delete_employee_plan(db, plan_id=plan_id)


@router.post("/plans/{plan_id}/run", response_model=AgentRunItem, summary="按指定计划参数立即试跑")
async def post_run_employee_plan(
    plan_id: str,
    body: EmployeePlanRunRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> AgentRunItem:
    return await run_employee_plan(
        db,
        plan_id=plan_id,
        body=body,
        current_user=current_user,
    )


@router.post("/plans/{plan_id}/reset-pause", response_model=EmployeePlanItem, summary="解除连续失败熔断并重新启用计划（管理员）")
async def post_reset_plan_pause(
    plan_id: str,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeePlanItem:
    return await reset_plan_pause(db, plan_id=plan_id)


@router.put("/plans/{plan_id}/steps", response_model=EmployeePlanItem, summary="校验并保存计划声明式步骤编排（管理员）")
async def put_plan_steps_route(
    plan_id: str,
    body: PlanStepsUpdateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeePlanItem:
    return await save_plan_steps(
        db,
        plan_id=plan_id,
        body=body,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.post(
    "/debug-sessions/{session_id}/replay",
    response_model=DebugSessionItem,
    summary="从第 N 步断点重放调试会话（零重查前序工具、零写业务草稿，管理员）",
)
async def post_replay_debug_session_route(
    session_id: str,
    body: DebugReplayRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DebugSessionItem:
    return await replay_debug_session(
        db,
        session_id=session_id,
        body=body,
        current_user=admin,
    )


@router.post(
    "/eval-cases/from-source",
    response_model=EvalCaseItem,
    summary="从驳回/改稿运行记录或调试会话一键转为永久黄金回归用例（含工具轨迹断言，管理员）",
)
async def post_promote_to_eval_case_route(
    body: PromoteToEvalCaseRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EvalCaseItem:
    return await promote_to_eval_case(
        db,
        body=body,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.put("/eval-cases/{case_id}", response_model=EvalCaseItem, summary="更新岗位黄金评测用例（管理员）")
async def put_eval_case_route(
    case_id: str,
    body: EvalCaseUpdateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EvalCaseItem:
    return await update_eval_case(db, case_id=case_id, body=body)


@router.delete("/eval-cases/{case_id}", summary="删除岗位黄金评测用例（管理员）")
async def delete_eval_case_route(
    case_id: str,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    return await delete_eval_case(db, case_id=case_id)


# --- 按数字员工 code 的参数化路由 ---
@router.get("/{code}/plans", response_model=EmployeePlanListResponse, summary="获取指定数字员工的 1 对 N 计划列表")
async def get_employee_plans_route(
    code: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeePlanListResponse:
    return await list_employee_plans(db, employee_code=code)


@router.post("/{code}/plans", response_model=EmployeePlanItem, summary="为指定数字员工新增独立计划（管理员）")
async def post_employee_plan_route(
    code: str,
    body: EmployeePlanCreateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeePlanItem:
    return await create_employee_plan(db, employee_code=code, body=body)


@router.get("/{code}/revisions", response_model=EmployeeRevisionListResponse, summary="获取数字员工配置版本快照历史")
async def get_employee_revisions_route(
    code: str,
    limit: int = Query(default=30, ge=1, le=100),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeeRevisionListResponse:
    return await list_employee_revisions(db, code=code, limit=limit)


@router.post(
    "/{code}/revisions/{version_no}/rollback",
    response_model=DigitalEmployeeItem,
    summary="回滚数字员工配置至指定历史版本并生成审计快照（管理员）",
)
async def post_rollback_employee_revision(
    code: str,
    version_no: int,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DigitalEmployeeItem:
    return await rollback_employee_revision(
        db,
        code=code,
        version_no=version_no,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.delete("/{code}/few-shots/{example_id}", summary="移除数字员工的指定 Few-Shot 范例（管理员）")
async def delete_employee_few_shot_route(
    code: str,
    example_id: str,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    return await delete_few_shot_example(
        db,
        code=code,
        example_id=example_id,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.get("/{code}/diagnostics", response_model=EmployeeDiagnosticsResponse, summary="获取数字员工 30 天审批质量诊断与调优建议")
async def get_employee_diagnostics_route(
    code: str,
    days: int = Query(default=30, ge=1, le=180),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> EmployeeDiagnosticsResponse:
    return await get_employee_tuning_diagnostics(db, code=code, days=days)


@router.post("/{code}/shadow-ab", response_model=EvalRunItem, summary="执行影子 A/B 对比试跑（纯内存隔离、零写业务草稿、严守红区路由）")
async def post_shadow_ab_route(
    code: str,
    body: ShadowAbRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EvalRunItem:
    return await run_shadow_ab(db, code=code, body=body, current_user=admin)


@router.get("/{code}/eval-cases", response_model=EvalCaseListResponse, summary="获取数字员工岗位黄金回归评测用例")
async def get_eval_cases_route(
    code: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> EvalCaseListResponse:
    return await list_eval_cases(db, code=code)


@router.post("/{code}/eval-cases", response_model=EvalCaseItem, summary="新增数字员工岗位黄金评测用例（管理员）")
async def post_eval_case_route(
    code: str,
    body: EvalCaseCreateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EvalCaseItem:
    return await create_eval_case(
        db,
        code=code,
        body=body,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.post("/{code}/eval-runs", response_model=EvalRunItem, summary="一键运行数字员工岗位黄金回归评测套件（管理员）")
async def post_run_eval_suite_route(
    code: str,
    body: GoldenEvalSuiteRunRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> EvalRunItem:
    return await run_golden_eval_suite(db, code=code, body=body, current_user=admin)


@router.get("/{code}/eval-runs", response_model=EvalRunListResponse, summary="查询数字员工影子 A/B 与黄金评测历史")
async def get_eval_runs_route(
    code: str,
    limit: int = Query(default=20, ge=1, le=100),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> EvalRunListResponse:
    return await list_eval_runs(db, code=code, limit=limit)


@router.get("/{code}/default-steps", response_model=DefaultStepsResponse, summary="获取数字员工默认可编辑步骤蓝图")
async def get_default_steps_route(
    code: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DefaultStepsResponse:
    return await get_default_steps_for_employee(db, code=code)


@router.post("/{code}/debug-run", response_model=DebugSessionItem, summary="执行内部白盒全链路/单步调试（支持 Mock 注入，管理员）")
async def post_debug_run_route(
    code: str,
    body: DebugRunRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DebugSessionItem:
    return await run_debug_session(db, code=code, body=body, current_user=admin)


@router.get("/{code}/debug-sessions", response_model=DebugSessionListResponse, summary="查询数字员工最近内部白盒调试会话列表（管理员）")
async def get_debug_sessions_route(
    code: str,
    limit: int = Query(default=20, ge=1, le=100),
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DebugSessionListResponse:
    return await list_debug_sessions(db, code=code, limit=limit)


@router.post(
    "/{code}/corrections/append-skill",
    response_model=AppendSkillCorrectionResponse,
    summary="一键追加纠偏规则到 SKILL.md 并自动生成版本快照（管理员）",
)
async def post_append_skill_correction_route(
    code: str,
    body: AppendSkillCorrectionRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> AppendSkillCorrectionResponse:
    return await apply_skill_correction(
        db,
        code=code,
        body=body,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.put("/{code}", response_model=DigitalEmployeeItem, summary="更新数字员工 SKILL.md、工具白名单与密级策略并自动生成版本快照（管理员）")
async def put_digital_employee(
    code: str,
    body: DigitalEmployeeUpdateRequest,
    admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DigitalEmployeeItem:
    return await update_digital_employee(
        db,
        code=code,
        body=body,
        operator_user_id=str(admin.get("id") or "") or None,
    )


@router.post("/{code}/run", response_model=AgentRunItem, summary="手动触发数字员工试跑（巡检流或自定义任务）")
async def post_run_digital_employee(
    code: str,
    body: DigitalEmployeeRunRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> AgentRunItem:
    return await run_digital_employee(
        db,
        code=code,
        body=body,
        current_user=current_user,
    )
