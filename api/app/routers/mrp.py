from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.mrp import (
    BomRelationsResponse,
    BomSnapshotCreateRequest,
    BomSnapshotDiffResponse,
    BomSnapshotListResponse,
    BomSnapshotResponse,
    MrpArchiveBatchRequest,
    MrpArchiveRequest,
    MrpArchiveResponse,
    MrpCacheRefreshRequest,
    MrpCacheRefreshResponse,
    MrpDrilldownResponse,
    MrpOverviewResponse,
    MrpRunDetailResponse,
    MrpRunListResponse,
    MrpSimulateRequest,
    MrpSortBy,
    PolicyInferRequest,
    PolicyInferResponse,
    PolicyListResponse,
    PolicyResponse,
    PolicyUpdateRequest,
    PolicyUpsertRequest,
    ReservationCreateRequest,
    ReservationListResponse,
    ReservationResponse,
    ReservationUpdateRequest,
    RolePerspectiveKey,
    SortOrder,
)
from app.services.mrp import bom, margins, policies, simulation

router = APIRouter(prefix="/api/mrp", tags=["mrp"])


# ==================== 1. Overview / Drilldown / Margins Export / Cache / Archive ====================


@router.get(
    "/overview",
    response_model=MrpOverviewResponse,
    summary="MRP 与项目三阶段毛利总览（支持视角切换、筛选、排序与分页）",
)
async def read_mrp_overview(
    perspective: RolePerspectiveKey = Query(default="executive"),
    project_status: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    archived_only: bool = Query(default=False),
    has_bom: bool | None = Query(default=None),
    only_below_redline: bool = Query(default=False),
    year: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    time_bucket: Literal["month", "quarter", "year"] = Query(default="month"),
    margin_redline_pct: float = Query(default=18.0, ge=0.0, le=100.0),
    labor_overhead_pct: float = Query(default=8.0, ge=0.0, le=100.0),
    sort_by: MrpSortBy = Query(default="latest_order_date"),
    sort_order: SortOrder = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpOverviewResponse:
    data = await margins.get_overview(
        db,
        perspective=perspective,
        project_status=project_status,
        include_archived=include_archived,
        archived_only=archived_only,
        has_bom=has_bom,
        only_below_redline=only_below_redline,
        year=year,
        search=search,
        time_bucket=time_bucket,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return MrpOverviewResponse(data=data)


@router.get(
    "/drilldown",
    response_model=MrpDrilldownResponse,
    summary="单项目三阶段毛利钻取（销售订单 + BOM 展开 + 实际领料/委外成本）",
)
async def read_mrp_drilldown(
    target_key: str | None = Query(default=None),
    project_code: str | None = Query(default=None),
    margin_redline_pct: float = Query(default=18.0, ge=0.0, le=100.0),
    labor_overhead_pct: float = Query(default=8.0, ge=0.0, le=100.0),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpDrilldownResponse:
    data = await margins.get_project_drilldown(
        db,
        target_key=target_key,
        project_code=project_code,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
    )
    return MrpDrilldownResponse(data=data)


@router.get(
    "/margins/export",
    summary="按筛选条件流式导出项目毛利 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_mrp_margins_csv(
    perspective: RolePerspectiveKey = Query(default="executive"),
    project_status: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    archived_only: bool = Query(default=False),
    has_bom: bool | None = Query(default=None),
    only_below_redline: bool = Query(default=False),
    year: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    margin_redline_pct: float = Query(default=18.0, ge=0.0, le=100.0),
    labor_overhead_pct: float = Query(default=8.0, ge=0.0, le=100.0),
    sort_by: MrpSortBy = Query(default="latest_order_date"),
    sort_order: SortOrder = Query(default="desc"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"mrp_project_margins_{date.today().isoformat()}.csv"
    gen = margins.stream_margins_csv(
        db,
        perspective=perspective,
        project_status=project_status,
        include_archived=include_archived,
        archived_only=archived_only,
        has_bom=has_bom,
        only_below_redline=only_below_redline,
        year=year,
        search=search,
        margin_redline_pct=margin_redline_pct,
        labor_overhead_pct=labor_overhead_pct,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/cache/refresh",
    response_model=MrpCacheRefreshResponse,
    summary="重算刷新 mrp_project_margins 项目毛利缓存（支持 dry_run）",
)
async def refresh_mrp_cache(
    payload: MrpCacheRefreshRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> MrpCacheRefreshResponse:
    req = payload or MrpCacheRefreshRequest()
    data = await margins.refresh_margins_cache(db, dry_run=req.dryRun)
    return MrpCacheRefreshResponse(data=data)


@router.post(
    "/projects/archive-batch",
    response_model=MrpArchiveResponse,
    summary="批量归档或取消归档项目毛利记录",
)
async def archive_projects_batch(
    payload: MrpArchiveBatchRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpArchiveResponse:
    data = await margins.archive_projects_batch(
        db,
        target_keys=payload.targetKeys,
        archived=payload.archived,
        archive_note=payload.archiveNote,
    )
    return MrpArchiveResponse(data=data)


@router.post(
    "/projects/{target_key}/archive",
    response_model=MrpArchiveResponse,
    summary="单个项目归档或取消归档",
)
async def archive_single_project(
    target_key: str,
    payload: MrpArchiveRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpArchiveResponse:
    data = await margins.archive_project(
        db,
        target_key=target_key,
        archived=payload.archived,
        archive_note=payload.archiveNote,
    )
    return MrpArchiveResponse(data=data)


# ==================== 2. BOM Relations & Snapshots ====================


@router.get(
    "/bom-relations",
    response_model=BomRelationsResponse,
    summary="分页查询母子件 BOM 关系（强制单页上限 100）",
)
async def list_bom_relations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    project_code: str | None = Query(default=None),
    parent_code: str | None = Query(default=None),
    component_code: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> BomRelationsResponse:
    items, meta = await bom.list_bom_relations(
        db,
        page=page,
        page_size=page_size,
        project_code=project_code,
        parent_code=parent_code,
        component_code=component_code,
        search=search,
    )
    return BomRelationsResponse(data=items, meta=meta)


@router.get(
    "/bom-snapshots",
    response_model=BomSnapshotListResponse,
    summary="查询 BOM 版本快照列表",
)
async def list_bom_snapshots(
    project_code: str | None = Query(default=None),
    parent_material_code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> BomSnapshotListResponse:
    items = await bom.list_bom_snapshots(
        db,
        project_code=project_code,
        parent_material_code=parent_material_code,
    )
    return BomSnapshotListResponse(data=items, total=len(items))


@router.post(
    "/bom-snapshots",
    response_model=BomSnapshotResponse,
    summary="创建新的 BOM 版本快照",
)
async def create_bom_snapshot(
    payload: BomSnapshotCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> BomSnapshotResponse:
    item = await bom.create_bom_snapshot(
        db,
        payload,
        operator_id=str(user.get("sub") or ""),
    )
    return BomSnapshotResponse(data=item)


@router.get(
    "/bom-snapshots/diff",
    response_model=BomSnapshotDiffResponse,
    summary="对比两个 BOM 快照（或与当前最新 YS BOM）的增删改与成本差异",
)
async def diff_bom_snapshots(
    base_snapshot_id: str = Query(..., description="基准快照 ID"),
    target_snapshot_id: str | None = Query(
        default=None,
        description="对比目标快照 ID（留空时与当前最新 YS BOM 对比）",
    ),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> BomSnapshotDiffResponse:
    data = await bom.diff_bom_snapshots(
        db,
        base_snapshot_id=base_snapshot_id,
        target_snapshot_id=target_snapshot_id,
    )
    return BomSnapshotDiffResponse(data=data)


# ==================== 3. Material Policies ====================


@router.get(
    "/policies",
    response_model=PolicyListResponse,
    summary="分页查询物料采购策略 (mrp_material_policies)",
)
async def list_policies(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    search: str | None = Query(default=None, max_length=120),
    is_dedicated: bool | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> PolicyListResponse:
    items, meta = await policies.list_policies(
        db,
        page=page,
        page_size=page_size,
        search=search,
        is_dedicated=is_dedicated,
    )
    return PolicyListResponse(data=items, meta=meta)


@router.post(
    "/policies",
    response_model=PolicyResponse,
    summary="新增或按 material_code 幂等更新物料策略",
)
async def upsert_policy(
    payload: PolicyUpsertRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> PolicyResponse:
    item = await policies.upsert_policy(
        db,
        payload,
        operator_id=str(user.get("sub") or ""),
    )
    return PolicyResponse(data=item)


@router.post(
    "/policies/infer",
    response_model=PolicyInferResponse,
    summary="基于历史采购与出库记录推断推荐物料策略（支持 dry_run 预览）",
)
async def infer_policies(
    payload: PolicyInferRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> PolicyInferResponse:
    req = payload or PolicyInferRequest()
    data = await policies.infer_policies(
        db,
        dry_run=req.dryRun,
        limit=req.limit,
        operator_id=str(user.get("sub") or ""),
    )
    return PolicyInferResponse(data=data)


@router.put(
    "/policies/{policy_id}",
    response_model=PolicyResponse,
    summary="更新指定物料采购策略",
)
@router.patch(
    "/policies/{policy_id}",
    response_model=PolicyResponse,
    summary="局部更新指定物料采购策略",
)
async def update_policy(
    policy_id: str,
    payload: PolicyUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> PolicyResponse:
    item = await policies.update_policy(
        db,
        policy_id,
        payload,
        operator_id=str(user.get("sub") or ""),
    )
    return PolicyResponse(data=item)


@router.delete(
    "/policies/{policy_id}",
    summary="删除指定物料采购策略",
)
async def delete_policy(
    policy_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    return {"data": await policies.delete_policy(db, policy_id)}


# ==================== 4. Soft Reservations ====================


@router.get(
    "/reservations",
    response_model=ReservationListResponse,
    summary="查询物料软预留列表 (mrp_soft_reservations)",
)
async def list_reservations(
    status_filter: str | None = Query(default=None, alias="status"),
    project_code: str | None = Query(default=None),
    material_code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReservationListResponse:
    items = await policies.list_reservations(
        db,
        status_filter=status_filter,
        project_code=project_code,
        material_code=material_code,
    )
    return ReservationListResponse(data=items, total=len(items))


@router.post(
    "/reservations",
    response_model=ReservationResponse,
    summary="创建物料软预留记录",
)
async def create_reservation(
    payload: ReservationCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> ReservationResponse:
    item = await policies.create_reservation(
        db,
        payload,
        operator_id=str(user.get("sub") or ""),
    )
    return ReservationResponse(data=item)


@router.patch(
    "/reservations/{reservation_id}",
    response_model=ReservationResponse,
    summary="更新物料软预留数量、优先级或状态",
)
async def update_reservation(
    reservation_id: str,
    payload: ReservationUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReservationResponse:
    item = await policies.update_reservation(db, reservation_id, payload)
    return ReservationResponse(data=item)


@router.delete(
    "/reservations/{reservation_id}",
    summary="释放并删除指定物料软预留",
)
async def delete_reservation(
    reservation_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    return {"data": await policies.delete_reservation(db, reservation_id)}


# ==================== 5. Simulation Runs & Exports ====================


@router.post(
    "/simulate",
    response_model=MrpRunDetailResponse,
    summary="执行 MRP 净需求与三阶段毛利模拟并持久化结果",
)
async def run_simulation(
    payload: MrpSimulateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> MrpRunDetailResponse:
    data = await simulation.run_mrp_simulation(
        db,
        payload,
        operator_id=str(user.get("sub") or ""),
    )
    return MrpRunDetailResponse(data=data)


@router.get(
    "/runs",
    response_model=MrpRunListResponse,
    summary="查询历史 MRP 模拟运行列表",
)
async def list_simulation_runs(
    limit: int = Query(default=30, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpRunListResponse:
    items = await simulation.list_simulation_runs(db, limit=limit)
    return MrpRunListResponse(data=items, total=len(items))


@router.get(
    "/runs/{run_id}",
    response_model=MrpRunDetailResponse,
    summary="查询单次 MRP 模拟运行详情（不存在返回 404）",
)
async def get_simulation_run_detail(
    run_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> MrpRunDetailResponse:
    data = await simulation.get_simulation_run_detail(db, run_id)
    return MrpRunDetailResponse(data=data)


@router.get(
    "/runs/{run_id}/export",
    summary="流式导出单次模拟的采购建议与毛利分析 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_simulation_run_csv(
    run_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    # 先校验 run 存在，确保不存在时返回 404 而非 200 空流
    detail = await simulation.get_simulation_run_detail(db, run_id)
    filename = f"mrp_run_{detail.run.runCode}.csv"
    gen = simulation.stream_run_export_csv(db, run_id)
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/runs/{run_id}/materials/{material_code}/sources/export",
    summary="流式导出指定物料的需求来源追溯明细 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_run_material_sources_csv(
    run_id: str,
    material_code: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    gen = simulation.stream_material_sources_csv(db, run_id, material_code)
    # 触发首块以提前校验 404
    first_chunk = await anext(gen)

    async def chained():
        yield first_chunk
        async for chunk in gen:
            yield chunk

    filename = f"mrp_sources_{run_id[:8]}_{material_code}.csv"
    return StreamingResponse(
        chained(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
