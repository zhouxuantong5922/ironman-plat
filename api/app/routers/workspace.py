"""企业统一工作区路由：个人首页聚合 + 按项目号联邦一页通。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.workspace import (
    CopilotAskRequest,
    CopilotAskResponse,
    ProjectFederatedResponse,
    WorkspaceHomeResponse,
)
from app.services.workspace import get_project_federated_view, get_workspace_home_summary
from app.services.workspace.copilot_service import ask_global_copilot

router = APIRouter(prefix="/api/workspace", tags=["workspace"])


@router.get("/home", response_model=WorkspaceHomeResponse)
async def workspace_home(
    limit: int = Query(default=20, ge=5, le=50, description="每个待办分栏最大返回条数"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> WorkspaceHomeResponse:
    """聚合当前用户的 DMS 待审单、异常工单、数字员工待确认草稿、今日晨报与关注预警。"""
    return await get_workspace_home_summary(
        db,
        current_user=current_user,
        limit_per_tab=limit,
    )


@router.get("/projects/{project_code}/federated", response_model=ProjectFederatedResponse)
async def workspace_project_federated(
    project_code: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> ProjectFederatedResponse:
    """按项目号联邦只读聚合毛利、应收、BOM 门禁/异常与 DMS 8 项齐套（严格 RBAC 脱敏且屏蔽源图下载）。"""
    return await get_project_federated_view(
        db,
        project_code=project_code,
        current_user=current_user,
    )


@router.post("/copilot/ask", response_model=CopilotAskResponse)
async def workspace_copilot_ask(
    body: CopilotAskRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> CopilotAskResponse:
    """全局右侧 AI 副驾驶问答与快捷动作（自动融合页面上下文，严格走统一只读语义工具与 RBAC）。"""
    return await ask_global_copilot(
        db,
        body=body,
        current_user=current_user,
    )
