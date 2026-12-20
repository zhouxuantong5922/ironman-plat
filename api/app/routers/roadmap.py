"""平台规划评估与演进控制台 API 路由。"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.services import roadmap_service

router = APIRouter(prefix="/api/roadmap", tags=["roadmap"])

LayerType = Literal["L1_INFRA", "L2_DATA", "L3_AI", "L4_APP", "L5_PORTAL"]
CategoryType = Literal["build", "external", "integrate"]
TrackType = Literal["system", "ai_parallel"]
StatusType = Literal["live", "in_progress", "planned", "blocked", "paused"]
PriorityType = Literal["P0", "P1", "P2"]


class RoadmapItemCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    title: str = Field(..., min_length=2, max_length=160)
    layer: LayerType = "L4_APP"
    category: CategoryType = "build"
    track: TrackType = "system"
    status: StatusType = "planned"
    priority: PriorityType = "P1"
    maturity_score: int = Field(default=0, ge=0, le=5)
    progress_pct: int = Field(default=0, ge=0, le=100)
    can_parallel: bool = False
    depends_on: list[str] = Field(default_factory=list)
    owner_dept: str = "数字化部 / IT"
    leadership_support_need: str = ""
    route_path: str | None = None
    notes: str = ""


class RoadmapItemUpdateRequest(BaseModel):
    title: str | None = None
    layer: LayerType | None = None
    category: CategoryType | None = None
    track: TrackType | None = None
    status: StatusType | None = None
    priority: PriorityType | None = None
    maturity_score: int | None = Field(default=None, ge=0, le=5)
    progress_pct: int | None = Field(default=None, ge=0, le=100)
    can_parallel: bool | None = None
    depends_on: list[str] | None = None
    owner_dept: str | None = None
    leadership_support_need: str | None = None
    route_path: str | None = None
    notes: str | None = None


@router.get("/items", summary="获取全量平台规划评估台账与并行/依赖统计")
async def get_roadmap_items(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
):
    return await roadmap_service.list_roadmap_items(db)


@router.post("/items", summary="新增规划能力项")
async def create_roadmap_item(
    payload: RoadmapItemCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
):
    operator = str(user.get("display_name") or user.get("sub") or "admin")
    return await roadmap_service.create_roadmap_item(db, payload.model_dump(), operator)


@router.patch("/items/{item_id}", summary="编辑更新规划能力项状态、成熟度、依赖或备注")
async def update_roadmap_item(
    item_id: str,
    payload: RoadmapItemUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
):
    operator = str(user.get("display_name") or user.get("sub") or "admin")
    return await roadmap_service.update_roadmap_item(
        db,
        item_id,
        payload.model_dump(exclude_unset=True),
        operator,
    )


@router.delete("/items/{item_id}", summary="删除规划能力项")
async def delete_roadmap_item(
    item_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
):
    return await roadmap_service.delete_roadmap_item(db, item_id)
