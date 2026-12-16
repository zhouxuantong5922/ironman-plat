from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.fde import (
    FdeDevlogListResponse,
    FdeDevTaskCreateRequest,
    FdeDevTaskDispatchRequest,
    FdeDevTaskDispatchResponse,
    FdeDevTaskPageResponse,
    FdeDevTaskResponse,
    FdeDevTaskUpdateRequest,
    FdeTaskSortBy,
    SortOrder,
)
from app.services import fde_service

router = APIRouter(prefix="/api/fde", tags=["fde-dev-tasks"])


@router.get(
    "/dev-tasks",
    response_model=FdeDevTaskPageResponse,
    summary="分页查询数字员工研发任务列表 (fde_dev_tasks)",
)
async def list_dev_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
    target_domain: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=120),
    sort_by: FdeTaskSortBy = Query(default="updated_at"),
    sort_order: SortOrder = Query(default="desc"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> FdeDevTaskPageResponse:
    items, meta = await fde_service.list_dev_tasks(
        db,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        target_domain=target_domain,
        keyword=keyword,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return FdeDevTaskPageResponse(data=items, meta=meta)


@router.post(
    "/dev-tasks",
    response_model=FdeDevTaskResponse,
    summary="创建数字员工研发任务（自动生成编码与分支名）",
)
async def create_dev_task(
    payload: FdeDevTaskCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> FdeDevTaskResponse:
    item = await fde_service.create_dev_task(
        db,
        payload,
        operator_id=str(user.get("sub") or "system"),
    )
    return FdeDevTaskResponse(data=item)


@router.get(
    "/dev-tasks/{task_id}",
    response_model=FdeDevTaskResponse,
    summary="查询单个研发任务详情（不存在返回 404）",
)
async def get_dev_task(
    task_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> FdeDevTaskResponse:
    item = await fde_service.get_dev_task(db, task_id)
    return FdeDevTaskResponse(data=item)


@router.patch(
    "/dev-tasks/{task_id}",
    response_model=FdeDevTaskResponse,
    summary="更新研发任务信息、状态或执行报告",
)
async def update_dev_task(
    task_id: str,
    payload: FdeDevTaskUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> FdeDevTaskResponse:
    item = await fde_service.update_dev_task(db, task_id, payload)
    return FdeDevTaskResponse(data=item)


@router.delete(
    "/dev-tasks/{task_id}",
    summary="删除指定研发任务",
)
async def delete_dev_task(
    task_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    return {"data": await fde_service.delete_dev_task(db, task_id)}


@router.post(
    "/dev-tasks/{task_id}/dispatch",
    response_model=FdeDevTaskDispatchResponse,
    summary="派发研发任务（基于 mutation_receipts 实现 Idempotency-Key 幂等防重）",
)
async def dispatch_dev_task(
    task_id: str,
    payload: FdeDevTaskDispatchRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> FdeDevTaskDispatchResponse:
    data = await fde_service.dispatch_dev_task(
        db,
        task_id=task_id,
        payload=payload or FdeDevTaskDispatchRequest(),
        idempotency_key=idempotency_key,
    )
    return FdeDevTaskDispatchResponse(data=data)


@router.get(
    "/devlogs",
    response_model=FdeDevlogListResponse,
    summary="只读检索按日研发日志 (docs/devlogs/*.md)",
)
async def list_devlogs(
    q: str | None = Query(default=None, max_length=120),
    _user: dict = Depends(get_current_user),
) -> FdeDevlogListResponse:
    items = fde_service.list_devlogs(search=q)
    return FdeDevlogListResponse(data=items, total=len(items))
