"""数字员工真实控制台路由：档案与配置维护、试跑触发、执行历史、草稿人工审批闭环。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.digital_employees import (
    AgentRunItem,
    AgentRunListResponse,
    AgentRunReviewRequest,
    DigitalEmployeeItem,
    DigitalEmployeeListResponse,
    DigitalEmployeeRunRequest,
    DigitalEmployeeUpdateRequest,
)
from app.services.ai_runtime import (
    list_agent_runs,
    list_digital_employees,
    review_agent_run,
    run_digital_employee,
    update_digital_employee,
)

router = APIRouter(prefix="/api/digital-employees", tags=["digital-employees"])

_admin_guard = require_roles("admin", "it_admin")


@router.get("", response_model=DigitalEmployeeListResponse, summary="获取数字员工档案列表与可用只读工具目录")
async def get_digital_employees(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DigitalEmployeeListResponse:
    return await list_digital_employees(db)


@router.put("/{code}", response_model=DigitalEmployeeItem, summary="更新数字员工 SKILL.md、工具白名单与密级策略（管理员）")
async def put_digital_employee(
    code: str,
    body: DigitalEmployeeUpdateRequest,
    _admin: dict[str, Any] = Depends(_admin_guard),
    db: AsyncSession = Depends(get_main_db),
) -> DigitalEmployeeItem:
    return await update_digital_employee(db, code=code, body=body)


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


@router.post("/runs/{run_id}/review", response_model=AgentRunItem, summary="人工一键确认或驳回数字员工草稿")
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
