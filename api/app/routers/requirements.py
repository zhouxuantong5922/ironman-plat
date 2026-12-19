from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.requirements import (
    RequirementCreateRequest,
    RequirementImageUploadRequest,
    RequirementImageUploadResponse,
    RequirementListResponse,
    RequirementMetaResponse,
    RequirementReadToggleRequest,
    RequirementSingleResponse,
    RequirementTriageRequest,
)
from app.services import requirement_service

router = APIRouter(prefix="/api/requirements", tags=["requirements"])


@router.get("/meta", response_model=RequirementMetaResponse, summary="获取需求收集枚举、部门与当前用户权限")
async def get_requirements_meta(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementMetaResponse:
    return await requirement_service.get_requirement_meta(db, user)


@router.post(
    "/upload-image",
    response_model=RequirementImageUploadResponse,
    summary="上传需求痛点截图/现场照片（支持粘贴/拖拽/选图）",
)
async def upload_requirement_image_endpoint(
    payload: RequirementImageUploadRequest,
    _user: dict = Depends(get_current_user),
) -> RequirementImageUploadResponse:
    return requirement_service.save_requirement_image(payload)


@router.get("/uploads/{filename}", summary="读取已上传的需求图片附件")
async def get_requirement_image_endpoint(
    filename: str,
) -> FileResponse:
    target = requirement_service.resolve_requirement_image_path(filename)
    return FileResponse(path=target)


@router.get("", response_model=RequirementListResponse, summary="分页查询全员需求（支持按人/部门/类型/已读/完成/能力归属筛选）")
async def list_requirements_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=5, le=100),
    department_name: str | None = Query(default=None),
    category: str | None = Query(default=None),
    submitter: str | None = Query(default=None),
    is_read: bool | None = Query(default=None),
    is_completed: bool | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    delivery_channel: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> RequirementListResponse:
    items, total, summary = await requirement_service.list_requirements(
        db,
        page=page,
        page_size=page_size,
        department_name=department_name,
        category=category,
        submitter=submitter,
        is_read=is_read,
        is_completed=is_completed,
        status_filter=status_filter,
        delivery_channel=delivery_channel,
        search=search,
    )
    return RequirementListResponse(
        data=items,
        total=total,
        page=page,
        page_size=page_size,
        summary=summary,
    )


@router.post("", response_model=RequirementSingleResponse, summary="全员提交新需求/业务痛点")
async def create_requirement_endpoint(
    payload: RequirementCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    item = await requirement_service.create_requirement(db, payload, user)
    return RequirementSingleResponse(data=item)


@router.post("/{req_id}/read", response_model=RequirementSingleResponse, summary="标记需求已读/未读")
async def mark_requirement_read_endpoint(
    req_id: str,
    payload: RequirementReadToggleRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    if not requirement_service.can_user_triage(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员或数字化部可标记阅办状态")
    op = str(user.get("name") or user.get("username") or "admin")
    item = await requirement_service.mark_requirement_read(
        db,
        req_id,
        is_read=payload.is_read,
        operator_name=op,
    )
    return RequirementSingleResponse(data=item)


@router.patch("/{req_id}/triage", response_model=RequirementSingleResponse, summary="加工需求、指定落地能力位置与完成闭环")
async def triage_requirement_endpoint(
    req_id: str,
    payload: RequirementTriageRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RequirementSingleResponse:
    if not requirement_service.can_user_triage(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员或数字化部可加工与维护需求状态")
    op = str(user.get("name") or user.get("username") or "admin")
    item = await requirement_service.triage_requirement(db, req_id, payload, op)
    return RequirementSingleResponse(data=item)


@router.delete("/{req_id}", summary="删除需求（管理员或待受理原提交人）")
async def delete_requirement_endpoint(
    req_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, bool]:
    await requirement_service.delete_requirement(db, req_id, user)
    return {"deleted": True}
