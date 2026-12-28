"""工程技术域 · 物料主数据与编码治理路由（Phase 1 完整实现 + Phase 2/3 预留接口）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.services import engineering_materials_service as svc

router = APIRouter(prefix="/api/engineering/materials", tags=["engineering-materials"])


class DedupCheckRequest(BaseModel):
    material_name: str = Field(..., min_length=1)
    model: str = ""
    spec: str = ""
    brand: str = ""
    l2_code: str = ""


class GovernanceUpdateRequest(BaseModel):
    sub_category_l3: str = ""
    custom_tags: list[str] = Field(default_factory=list)
    disable_reason: str = ""
    replacement_code: str = ""
    governance_note: str = ""


class MaterialRequestCreate(BaseModel):
    request_type: str = Field(default="new_code", pattern="^(new_code|reactivate)$")
    l2_code: str = ""
    material_name: str = Field(..., min_length=1)
    model: str = ""
    spec: str = ""
    brand: str = ""
    unit: str = ""
    target_material_code: str = ""
    justification: str = ""


class MaterialRequestReview(BaseModel):
    approve: bool
    assigned_code: str = ""
    review_note: str = ""


class CadBomBatchItem(BaseModel):
    material_name: str = ""
    model: str = ""
    spec: str = ""
    brand: str = ""
    l2_code: str = ""


class CadBomBatchMatchRequest(BaseModel):
    source_name: str = "CAD_BOM_UPLOAD"
    project_code: str = ""
    rows: list[CadBomBatchItem] = Field(default_factory=list)


# --- Phase 1：物料家底、分类树、检索、4 级查重、在线治理与体检 ---


@router.get("/overview", summary="物料治理总览 KPI")
async def get_materials_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.get_overview(db)


@router.get("/tree", summary="L1->L2->平台L3 分类树（含最大流水号与 MAX+1 建议编码）")
async def get_materials_tree(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return await svc.get_category_tree(db)


@router.get("/list", summary="多维跨列检索物料台账")
async def list_materials_endpoint(
    q: str = Query(default=""),
    l1_code: str = Query(default=""),
    l2_code: str = Query(default=""),
    l3_name: str = Query(default=""),
    role_type: str = Query(default=""),
    enabled: str = Query(default="all"),
    health_flag: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=200),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.list_materials(
        db,
        q=q,
        l1_code=l1_code,
        l2_code=l2_code,
        l3_name=l3_name,
        role_type=role_type,
        enabled=enabled,
        health_flag=health_flag,
        page=page,
        page_size=page_size,
    )


@router.post("/dedup-check", summary="新建/复启前 4 级防重检索 + MAX+1 建议取号")
async def dedup_check_endpoint(
    payload: DedupCheckRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.run_dedup_check(
        db,
        material_name=payload.material_name,
        model=payload.model,
        spec=payload.spec,
        brand=payload.brand,
        l2_code=payload.l2_code,
    )


@router.patch("/{material_code}/governance", summary="在线维护 L3 细类、标签、停用原因与替代码")
async def update_governance_endpoint(
    material_code: str,
    payload: GovernanceUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.upsert_governance(
        db,
        material_code=material_code,
        sub_category_l3=payload.sub_category_l3,
        custom_tags=payload.custom_tags,
        disable_reason=payload.disable_reason,
        replacement_code=payload.replacement_code,
        governance_note=payload.governance_note,
        updated_by=str(user.get("name") or user.get("sub") or "admin"),
    )


@router.get("/health-audit", summary="存量体检（疑似一料多号 / 错挂与测试料 / 66临时码 / 僵尸码）")
async def health_audit_endpoint(
    audit_type: str = Query(default="suspected_dup"),
    limit: int = Query(default=100, ge=1, le=300),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.get_health_audit(db, audit_type=audit_type, limit=limit)


@router.post("/refresh", summary="基于最新 PG16 镜像重建工程物料治理宽表与体检标签")
async def refresh_catalog_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.refresh_material_catalog(db)


# --- Phase 2 预留：新建/复启查重申请与同步核销闭环 ---


@router.get("/requests", summary="[Phase 2 预留] 查询建码/复启申请单列表")
async def list_requests_endpoint(
    status: str = Query(default=""),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return await svc.list_requests(db, status_filter=status)


@router.post("/requests", summary="[Phase 2 预留] 提交建码/复启申请单（强制附带查重快照）")
async def create_request_endpoint(
    payload: MaterialRequestCreate,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.create_request(
        db,
        request_type=payload.request_type,
        l2_code=payload.l2_code,
        material_name=payload.material_name,
        model=payload.model,
        spec=payload.spec,
        brand=payload.brand,
        unit=payload.unit,
        target_material_code=payload.target_material_code,
        justification=payload.justification,
        requester_id=str(user.get("name") or user.get("sub") or "user"),
    )


@router.patch("/requests/{request_id}/review", summary="[Phase 2 预留] 物料管理员审批申请单并分配编码")
async def review_request_endpoint(
    request_id: str,
    payload: MaterialRequestReview,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.review_request(
        db,
        request_id=request_id,
        approve=payload.approve,
        assigned_code=payload.assigned_code,
        review_note=payload.review_note,
        reviewer_id=str(user.get("name") or user.get("sub") or "admin"),
    )


@router.post("/requests/{request_id}/verify-synced", summary="[Phase 2 预留] 核验 YonSuite 建档同步生效")
async def verify_request_synced_endpoint(
    request_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.verify_request_synced(db, request_id=request_id)


# --- Phase 3 预留：CAD / 项目 BOM 批量自动配码接口 ---


@router.post("/cad-bom/batch-match", summary="[Phase 3 预留] CAD/BOM 批量 4 级查重配码")
async def cad_bom_batch_match_endpoint(
    payload: CadBomBatchMatchRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    return await svc.run_cad_bom_batch_match(
        db,
        source_name=payload.source_name,
        project_code=payload.project_code,
        rows=[r.model_dump() for r in payload.rows],
        created_by=str(user.get("name") or user.get("sub") or "user"),
    )


@router.get("/cad-bom/jobs/{job_id}", summary="[Phase 3 预留] 查询 CAD/BOM 批量配码结果")
async def get_cad_bom_job_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    job = await svc.get_cad_bom_batch_job(db, job_id=job_id)
    if not job:
        raise HTTPException(status_code=404, detail="未找到批量配码任务")
    return job
