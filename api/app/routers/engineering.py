from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.engineering import (
    EngineeringGroupMappingItem,
    EngineeringGroupMappingUpdateRequest,
    EngineeringPermissionProfile,
    IntakeCreateRequest,
    IntakeItem,
    IntakeListResponse,
    IntakeReviewRequest,
    IntakeUpdateRequest,
    SelectionLockRequest,
    SelectionRunRequest,
    SelectionSnapshotItem,
    SelectionSnapshotListResponse,
    StandardRuleItem,
    StandardRuleListResponse,
    StandardRuleUpsertRequest,
)
from app.services import engineering_service

router = APIRouter(prefix="/api/engineering", tags=["engineering"])


@router.get(
    "/me/permissions",
    response_model=EngineeringPermissionProfile,
    summary="查询当前用户的钉钉工程分组权限矩阵与业务赛道范围",
)
async def get_my_engineering_permissions(
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> EngineeringPermissionProfile:
    return await engineering_service.resolve_engineering_permissions(db, user)


@router.get(
    "/rbac-mappings",
    response_model=list[EngineeringGroupMappingItem],
    summary="查询钉钉工程分组默认 RBAC 映射列表",
)
async def list_rbac_mappings(
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> list[EngineeringGroupMappingItem]:
    return await engineering_service.list_rbac_group_mappings(db)


@router.put(
    "/rbac-mappings/{mapping_id}",
    response_model=EngineeringGroupMappingItem,
    summary="手工覆盖钉钉工程分组 RBAC 赛道与菜单权限",
)
async def update_rbac_mapping(
    mapping_id: str,
    body: EngineeringGroupMappingUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
) -> EngineeringGroupMappingItem:
    return await engineering_service.update_rbac_group_mapping(
        db,
        mapping_id,
        default_track=body.default_track,
        menu_permissions=body.menu_permissions,
        is_active=body.is_active,
        actor=str(user.get("name") or user.get("username") or "admin"),
    )


@router.get(
    "/intakes",
    response_model=IntakeListResponse,
    summary="查询商机技术评审与立项单列表（自动按钉钉分组赛道隔离）",
)
async def list_intakes(
    business_track: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> IntakeListResponse:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    items = await engineering_service.list_intakes(
        db, profile=profile, business_track=business_track, status_filter=status_filter
    )
    return IntakeListResponse(items=items, total=len(items))


@router.post(
    "/intakes",
    response_model=IntakeItem,
    summary="新建商机技术评审与立项单（含五大类必填项前置缺项拦截）",
)
async def create_intake(
    body: IntakeCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> IntakeItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.create_intake(db, body, profile=profile)


@router.get(
    "/intakes/{intake_id}",
    response_model=IntakeItem,
    summary="获取单条商机技术评审与立项单详情",
)
async def get_intake(
    intake_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> IntakeItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.get_intake_by_id(db, intake_id, profile=profile)


@router.put(
    "/intakes/{intake_id}",
    response_model=IntakeItem,
    summary="更新立项单并重新执行五大类必填项校验",
)
async def update_intake(
    intake_id: str,
    body: IntakeUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> IntakeItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.update_intake(db, intake_id, body, profile=profile)


@router.post(
    "/intakes/{intake_id}/review",
    response_model=IntakeItem,
    summary="立项单状态流转（提交评审 / 审批通过 / 退回补料）",
)
async def review_intake(
    intake_id: str,
    body: IntakeReviewRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> IntakeItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.review_intake(
        db,
        intake_id,
        action=body.action,
        review_note=body.review_note,
        profile=profile,
    )


@router.post(
    "/intakes/{intake_id}/select",
    response_model=SelectionSnapshotItem,
    summary="一键执行确定性工程计算 + 0/1 门禁 + 100 分五维选型并生成快照",
)
async def run_selection(
    intake_id: str,
    body: SelectionRunRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> SelectionSnapshotItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.run_selection_for_intake(
        db,
        intake_id,
        weight_override=body.weight_override if body else None,
        profile=profile,
    )


@router.get(
    "/snapshots",
    response_model=SelectionSnapshotListResponse,
    summary="查询技术方案选型快照列表",
)
async def list_snapshots(
    intake_id: str | None = Query(default=None),
    business_track: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> SelectionSnapshotListResponse:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    items = await engineering_service.list_snapshots(
        db, profile=profile, intake_id=intake_id, business_track=business_track
    )
    return SelectionSnapshotListResponse(items=items, total=len(items))


@router.get(
    "/snapshots/{snapshot_id}",
    response_model=SelectionSnapshotItem,
    summary="获取单条选型快照详情（含计算书、门禁、打分矩阵、BOM 与 ITP/SOP 预览）",
)
async def get_snapshot(
    snapshot_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> SelectionSnapshotItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.get_snapshot_by_id(db, snapshot_id, profile=profile)


@router.post(
    "/snapshots/{snapshot_id}/lock",
    response_model=SelectionSnapshotItem,
    summary="HITL 人工确认并锁定 Top1/Top2 选型快照，自动重装 BOM 与积木式 ITP/SOP",
)
async def lock_snapshot(
    snapshot_id: str,
    body: SelectionLockRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> SelectionSnapshotItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.lock_snapshot_selection(
        db,
        snapshot_id,
        selected_brand_code=body.selected_brand_code,
        profile=profile,
    )


@router.get(
    "/rules",
    response_model=StandardRuleListResponse,
    summary="查询 L2 专有标准规则、五维权重与积木式 ITP/SOP 库",
)
async def list_rules(
    rule_type: str | None = Query(default=None),
    business_track: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict[str, Any] = Depends(get_current_user),
) -> StandardRuleListResponse:
    items = await engineering_service.list_standard_rules(
        db, rule_type=rule_type, business_track=business_track
    )
    return StandardRuleListResponse(items=items, total=len(items))


@router.post(
    "/rules",
    response_model=StandardRuleItem,
    summary="新增或更新 L2 专有规则（仅规范组/产品组/管理员可编辑）",
)
async def upsert_rule(
    body: StandardRuleUpsertRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> StandardRuleItem:
    profile = await engineering_service.resolve_engineering_permissions(db, user)
    return await engineering_service.upsert_standard_rule(db, body, profile=profile)


@router.post(
    "/seed-defaults",
    summary="幂等初始化工程技术域默认 L2 规则与钉钉分组 RBAC 映射",
)
async def trigger_seed_defaults(
    db: AsyncSession = Depends(get_main_db),
    user: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
) -> dict[str, int]:
    return await engineering_service.seed_engineering_defaults(
        db, actor=str(user.get("name") or user.get("username") or "admin")
    )
