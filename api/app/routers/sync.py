from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.sync import (
    JoinExportJobResponse,
    JoinExportPresetKey,
    JoinExportPresetsResponse,
    JoinExportPreviewRequest,
    JoinExportPreviewResponse,
    LocalSyncClearRequest,
    LocalSyncClearResponse,
    ProdImportConnRequest,
    ProdImportStartRequest,
    ProdImportStartResponse,
    ProdImportStatusResponse,
    ProdImportTestResponse,
    SyncAnomalyBatchUpdateRequest,
    SyncAnomalyBatchUpdateResponse,
    SyncAnomalyDispatchNoticeResponse,
    SyncAnomalyPageResponse,
    SyncAnomalyResolveResponse,
    SyncAnomalyScanResponse,
    SyncAnomalySummaryData,
    SyncAnomalySummaryResponse,
    SyncAnomalyUpdateRequest,
    SyncBackfillJobListResponse,
    SyncBackfillJobResponse,
    SyncBackfillStartRequest,
    SyncBatchReconcileJobCreateRequest,
    SyncConfirmBackfillResponse,
    SyncDeletedRecordsPurgePreviewRequest,
    SyncDeletedRecordsPurgePreviewResponse,
    SyncDeletedRecordsPurgeRequest,
    SyncDeletedRecordsPurgeResponse,
    SyncDeletedRecordsRestoreRequest,
    SyncDeletedRecordsRestoreResponse,
    SyncFastChannelTriggerResponse,
    SyncLogPageResponse,
    SyncOrgMemberPageResponse,
    SyncReconcileExecuteRequest,
    SyncReconcileExecuteResponse,
    SyncReconcileJobCreateRequest,
    SyncReconcileJobItem,
    SyncReconcileJobListResponse,
    SyncReconcileJobOptionalResponse,
    SyncReconcileJobResponse,
    SyncReconcileLogItem,
    SyncReconcileLogListResponse,
    SyncReconcilePreviewRequest,
    SyncReconcilePreviewResponse,
    SyncRecordPageResponse,
    SyncRegistryItem,
    SyncRegistryResponse,
    SyncSettingsResponse,
    SyncSettingsUpdateRequest,
    SyncStatusResponse,
    SyncStopResponse,
    SyncTopologyResponse,
    SyncTriggerRequest,
    SyncTriggerResponse,
    SyncUnitConfigListResponse,
    SyncUnitConfigResponse,
    SyncUnitConfigUpdateRequest,
    SyncWatermarkListResponse,
    SyncWorkerPauseResponse,
    SyncZombieCleanupResponse,
    WideTablesRefreshResponse,
)
from app.services import (
    anomaly_governance_service,
    join_export_service,
    prod_import_service,
    reconcile_service,
    sync_service,
)
from app.sync.ys_sync import (
    YsMirrorSyncRunner,
    assert_sync_enabled,
    cleanup_sync_zombies,
    graceful_shutdown_sync_tasks,
    launch_background_unit_sync,
    list_fast_channel_units,
    request_stop_domain,  # [YS_SYNC_UPGRADE_V2]
)

router = APIRouter(prefix="/api/sync", tags=["ys-sync"])


# ---------------------------------------------------------------------------
# 一、只读治理与配置查询接口（YS_SYNC_ENABLED=false 时仍可正常访问）
# ---------------------------------------------------------------------------


@router.get(
    "/status",
    response_model=SyncStatusResponse,
    summary="查询用友同步开关状态与 11 张核心台账统计摘要",
)
async def get_sync_status(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncStatusResponse:
    return await sync_service.get_sync_status(db)


@router.get(
    "/watermarks",
    response_model=SyncWatermarkListResponse,
    summary="查询同步水位线列表 (sync_ys_watermarks)",
)
async def list_watermarks(
    domain: str | None = Query(default=None, description="按业务域过滤"),
    status_filter: str | None = Query(default=None, alias="status", description="按同步状态过滤"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncWatermarkListResponse:
    items = await sync_service.list_watermarks(db, domain=domain, status_filter=status_filter)
    return SyncWatermarkListResponse(data=items, total=len(items))


@router.get(
    "/unit-configs",
    response_model=SyncUnitConfigListResponse,
    summary="查询同步单元配置列表 (sync_ys_unit_configs)",
)
async def list_unit_configs(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncUnitConfigListResponse:
    items = await sync_service.list_unit_configs(db)
    return SyncUnitConfigListResponse(data=items, total=len(items))


@router.patch(
    "/unit-configs/{unit_key}",
    response_model=SyncUnitConfigResponse,
    summary="更新单个同步单元本地治理配置 (sync_ys_unit_configs)",
)
async def update_unit_config(
    unit_key: str,
    payload: SyncUnitConfigUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncUnitConfigResponse:
    item = await sync_service.update_unit_config(db, unit_key, payload)
    return SyncUnitConfigResponse(data=item)


@router.get(
    "/settings",
    response_model=SyncSettingsResponse,
    summary="查询全局同步设置 (sync_ys_settings)",
)
async def get_sync_settings(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncSettingsResponse:
    item = await sync_service.get_sync_settings(db)
    return SyncSettingsResponse(data=item)


@router.put(
    "/settings",
    response_model=SyncSettingsResponse,
    summary="更新全局同步设置 (sync_ys_settings)",
)
async def update_sync_settings(
    payload: SyncSettingsUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncSettingsResponse:
    item = await sync_service.update_sync_settings(
        db,
        payload,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncSettingsResponse(data=item)


@router.get(
    "/logs",
    response_model=SyncLogPageResponse,
    summary="分页查询同步流水日志 (sync_ys_logs)",
)
async def list_sync_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    domain: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    mode: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncLogPageResponse:
    items, meta = await sync_service.list_sync_logs(
        db,
        page=page,
        page_size=page_size,
        domain=domain,
        status_filter=status_filter,
        mode=mode,
    )
    return SyncLogPageResponse(data=items, meta=meta)


@router.get(
    "/anomalies",
    response_model=SyncAnomalyPageResponse,
    summary="分页查询业财校验异常记录 (sync_ys_anomalies)",
)
async def list_anomalies(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    domain_group: str | None = Query(default=None),
    unit_key: str | None = Query(default=None),
    rule_code: str | None = Query(default=None),
    owner_role: str | None = Query(default=None),
    owner_name: str | None = Query(default=None),
    project_code: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyPageResponse:
    items, meta = await sync_service.list_anomalies(
        db,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        severity=severity,
        domain_group=domain_group,
        unit_key=unit_key,
        rule_code=rule_code,
        owner_role=owner_role,
        owner_name=owner_name,
        project_code=project_code,
        search=search,
    )
    return SyncAnomalyPageResponse(data=items, meta=meta)


@router.get(
    "/anomalies/summary",
    response_model=SyncAnomalySummaryResponse,
    summary="查询业财异常修复进展总览（总体闭环率 + 部门排行 + 规则分布 + 责任人待办 + MRP门禁联动）",
)
async def get_anomalies_summary(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalySummaryResponse:
    data = await anomaly_governance_service.get_anomaly_dashboard_summary(db)
    return SyncAnomalySummaryResponse(data=SyncAnomalySummaryData(**data))


@router.post(
    "/anomalies/scan",
    response_model=SyncAnomalyScanResponse,
    summary="一键扫描全库 8 类业财数据异常并自动核销源头已修复项",
)
async def scan_anomalies_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyScanResponse:
    res = await anomaly_governance_service.scan_and_sync_anomalies(db)
    return SyncAnomalyScanResponse(**res)


@router.get(
    "/anomalies/dispatch-notice",
    response_model=SyncAnomalyDispatchNoticeResponse,
    summary="生成可直接复制发送钉钉/企微/邮件的分部门与分责任人整改通知单",
)
async def get_anomalies_dispatch_notice(
    owner_role: str | None = Query(default=None),
    owner_name: str | None = Query(default=None),
    rule_code: str | None = Query(default=None),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyDispatchNoticeResponse:
    data = await anomaly_governance_service.generate_dispatch_notice(
        db,
        owner_role=owner_role,
        owner_name=owner_name,
        rule_code=rule_code,
    )
    return SyncAnomalyDispatchNoticeResponse(**data)


@router.get(
    "/anomalies/export",
    summary="按筛选条件流式导出业财异常整改管理台账 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_anomalies_ledger_csv(
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    owner_role: str | None = Query(default=None),
    rule_code: str | None = Query(default=None),
    owner_name: str | None = Query(default=None),
    unit_key: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"erp_anomaly_governance_{date.today().isoformat()}.csv"
    gen = anomaly_governance_service.stream_anomalies_ledger_csv(
        db,
        status_filter=status_filter,
        severity=severity,
        owner_role=owner_role,
        rule_code=rule_code,
        owner_name=owner_name,
        unit_key=unit_key,
        search=search,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/anomalies/export-raw-docs",
    summary="穿透导出底层全量待修复 ERP 原始单据明细 UTF-8 BOM CSV（直发经办人在用友逐单修改）",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_raw_problem_docs_csv(
    rule_code: str = Query(default="all", description="规则编码或 all"),
    owner_name: str | None = Query(default=None, description="按经办人筛选"),
    unit_key: str | None = Query(default=None, description="按用友单据模块筛选"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    suffix = rule_code if rule_code != "all" else "all_rules"
    filename = f"erp_repair_raw_docs_{suffix}_{date.today().isoformat()}.csv"
    gen = anomaly_governance_service.stream_raw_problem_docs_csv(
        db,
        rule_code=rule_code,
        owner_name=owner_name,
        unit_key=unit_key,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/anomalies/batch-update",
    response_model=SyncAnomalyBatchUpdateResponse,
    summary="批量更新异常整改状态、指派责任人或标记已派单通知",
)
async def batch_update_anomalies_endpoint(
    payload: SyncAnomalyBatchUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyBatchUpdateResponse:
    res = await anomaly_governance_service.batch_update_anomalies(
        db,
        ids=payload.ids,
        owner_role=payload.owner_role,
        rule_code=payload.rule_code,
        owner_name=payload.owner_name,
        next_status=payload.status,
        assignee_user_name=payload.assignee_user_name,
        mark_notified=payload.mark_notified,
    )
    return SyncAnomalyBatchUpdateResponse(**res)


@router.patch(
    "/anomalies/{anomaly_id}",
    response_model=SyncAnomalyResolveResponse,
    summary="更新单条异常整改状态（待修复/整改中/已闭环）、指派责任人或标记已派单",
)
async def update_anomaly_endpoint(
    anomaly_id: str,
    payload: SyncAnomalyUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyResolveResponse:
    item = await anomaly_governance_service.update_single_anomaly(
        db,
        anomaly_id,
        next_status=payload.status,
        owner_role=payload.owner_role,
        assignee_user_name=payload.assignee_user_name,
        mark_notified=payload.mark_notified,
    )
    return SyncAnomalyResolveResponse(data=item)


@router.patch(
    "/anomalies/{anomaly_id}/resolve",
    response_model=SyncAnomalyResolveResponse,
    summary="标记单条异常为已解决 (sync_ys_anomalies)",
)
async def resolve_anomaly(
    anomaly_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncAnomalyResolveResponse:
    item = await sync_service.resolve_anomaly(db, anomaly_id)
    return SyncAnomalyResolveResponse(data=item)


@router.get(
    "/backfill-jobs",
    response_model=SyncBackfillJobListResponse,
    summary="查询历史回补任务列表 (sync_ys_backfill_jobs)",
)
async def list_backfill_jobs(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncBackfillJobListResponse:
    items = await sync_service.list_backfill_jobs(db, status_filter=status_filter, limit=limit)
    return SyncBackfillJobListResponse(data=items, total=len(items))


@router.get(
    "/records",
    response_model=SyncRecordPageResponse,
    summary="分页查询标准化单据镜像 (sync_ys_records，强制单页上限 100)",
)
async def list_sync_records(
    page: int = Query(default=1, ge=1, description="页码（从 1 开始）"),
    page_size: int = Query(
        default=20,
        ge=1,
        le=100,
        description="每页条数（强制上限 100，禁止大表无限制扫描）",
    ),
    domain_group: str | None = Query(default=None),
    unit_key: str | None = Query(default=None),
    project_code: str | None = Query(default=None),
    doc_code: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    include_raw_payload: bool = Query(default=False, description="是否返回原始 JSON 载荷"),
    include_inactive: bool = Query(
        default=False, description="是否包含已隔离（orphan/deleted_remote/duplicate）记录"
    ),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncRecordPageResponse:
    items, meta = await sync_service.list_sync_records(
        db,
        page=page,
        page_size=page_size,
        domain_group=domain_group,
        unit_key=unit_key,
        project_code=project_code,
        doc_code=doc_code,
        search=search,
        include_raw_payload=include_raw_payload,
        include_inactive=include_inactive,
    )
    return SyncRecordPageResponse(data=items, meta=meta)


@router.get(
    "/deleted-records",
    response_model=SyncRecordPageResponse,
    summary="分页查询已软删除（status=DELETED）的本地镜像记录",
)
async def list_deleted_records(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    unit_key: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncRecordPageResponse:
    items, meta = await sync_service.list_deleted_sync_records(
        db,
        page=page,
        page_size=page_size,
        unit_key=unit_key,
        search=search,
    )
    return SyncRecordPageResponse(data=items, meta=meta)


@router.post(
    "/deleted-records/purge-preview",
    response_model=SyncDeletedRecordsPurgePreviewResponse,
    summary="物理彻底删除前按表精确统计待删行数（二次确认防呆弹窗同源数据）",
)
async def preview_purge_deleted_records(
    payload: SyncDeletedRecordsPurgePreviewRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncDeletedRecordsPurgePreviewResponse:
    data = await sync_service.preview_purge_deleted_sync_records(
        db,
        ids=payload.ids,
        unit_key=payload.unit_key,
        purge_all=payload.purge_all,
        min_age_days=payload.min_age_days,
    )
    return SyncDeletedRecordsPurgePreviewResponse(**data)


@router.post(
    "/deleted-records/restore",
    response_model=SyncDeletedRecordsRestoreResponse,
    summary="将误软删/已隔离的本地镜像记录原地恢复为正常有效状态（联动刷新水位与宽表）",
)
async def restore_deleted_records(
    payload: SyncDeletedRecordsRestoreRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncDeletedRecordsRestoreResponse:
    data = await sync_service.restore_deleted_sync_records(
        db,
        ids=payload.ids,
        unit_key=payload.unit_key,
        restore_all=payload.restore_all,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncDeletedRecordsRestoreResponse(**data)


@router.post(
    "/deleted-records/purge",
    response_model=SyncDeletedRecordsPurgeResponse,
    summary="物理彻底删除本地已软删记录（仅限管理员，严禁触碰正常有效数据）",
)
async def purge_deleted_records(
    payload: SyncDeletedRecordsPurgeRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncDeletedRecordsPurgeResponse:
    deleted = await sync_service.purge_deleted_sync_records(
        db,
        ids=payload.ids,
        unit_key=payload.unit_key,
        purge_all=payload.purge_all,
    )
    return SyncDeletedRecordsPurgeResponse(
        deleted_count=deleted,
        message=f"已彻底清理 {deleted} 条本地软删记录。",
    )


@router.get(
    "/org-members",
    response_model=SyncOrgMemberPageResponse,
    summary="分页查询组织成员与角色映射 (sync_ys_org_members)",
)
async def list_org_members(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    business_role: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncOrgMemberPageResponse:
    items, meta = await sync_service.list_org_members(
        db,
        page=page,
        page_size=page_size,
        business_role=business_role,
        search=search,
    )
    return SyncOrgMemberPageResponse(data=items, meta=meta)


@router.get(
    "/registry",
    response_model=SyncRegistryResponse,
    summary="查询表依赖注册表（sync_category/上下游锚点/关联键/冻结与对账规则）",
)
async def get_sync_registry(
    _user: dict = Depends(get_current_user),
) -> SyncRegistryResponse:
    items = [SyncRegistryItem(**item) for item in sync_service.list_registry()]
    return SyncRegistryResponse(data=items, total=len(items))


@router.get(
    "/topology",
    response_model=SyncTopologyResponse,
    summary="获取同步拓扑视图聚合数据（6 大泳道 + 单元节点 + 上下游关联边）",
)
async def get_topology_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncTopologyResponse:
    return await sync_service.get_topology_overview(db)


@router.get(
    "/join-export/presets",
    response_model=JoinExportPresetsResponse,
    summary="获取联表组合导出预设清单",
)
async def get_join_export_presets(
    _user: dict = Depends(get_current_user),
) -> JoinExportPresetsResponse:
    return JoinExportPresetsResponse(data=list(sync_service.JOIN_EXPORT_PRESETS.values()))


@router.post(
    "/join-export/preview",
    response_model=JoinExportPreviewResponse,
    summary="预估联表组合导出命中行数与分卷计划（只读）",
)
async def preview_join_export(
    payload: JoinExportPreviewRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> JoinExportPreviewResponse:
    data = await sync_service.preview_join_export(
        db,
        preset=payload.preset,
        date_from=payload.date_from,
        date_to=payload.date_to,
        project_code=payload.project_code,
        search=payload.search,
        join_mode=payload.join_mode,
        part_size=payload.part_size,
    )
    return JoinExportPreviewResponse(data=data)


@router.get(
    "/join-export/download",
    summary="流式下载联表组合 UTF-8 BOM CSV（StreamingResponse 防 OOM）",
    responses={200: {"content": {"text/csv": {}}}},
)
async def download_join_export_csv(
    preset: JoinExportPresetKey = Query(default="sales_order_bom"),
    date_from: str | None = Query(default=None, alias="dateFrom"),
    date_to: str | None = Query(default=None, alias="dateTo"),
    project_code: str | None = Query(default=None, alias="projectCode"),
    search: str | None = Query(default=None, max_length=120),
    join_mode: Literal["left", "inner"] = Query(default="left", alias="joinMode"),
    part: int = Query(default=1, ge=1, le=100),
    part_size: int = Query(default=45000, ge=100, le=50000, alias="partSize"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"ys_join_{preset}_part{part}_{date.today().isoformat()}.csv"
    generator = sync_service.stream_join_export_csv(
        db,
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        project_code=project_code,
        search=search,
        join_mode=join_mode,
        part=part,
        part_size=part_size,
    )
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/join-export/jobs",
    response_model=JoinExportJobResponse,
    summary="启动多卷关联导出文件生成任务（自动按 45,000 行切分生成多个 CSV + 关联核对报告）",
)
async def create_join_export_job(
    payload: JoinExportPreviewRequest,
    _user: dict = Depends(get_current_user),
) -> JoinExportJobResponse:
    job = await join_export_service.start_join_export_job(
        preset=payload.preset,
        date_from=payload.date_from,
        date_to=payload.date_to,
        project_code=payload.project_code,
        search=payload.search,
        join_mode=payload.join_mode,
        part_size=payload.part_size,
    )
    return JoinExportJobResponse(data=job)


@router.get(
    "/join-export/jobs/{job_id}",
    response_model=JoinExportJobResponse,
    summary="查询多卷关联导出任务实时生成进度与已产生文件列表",
)
async def get_join_export_job_status(
    job_id: str,
    _user: dict = Depends(get_current_user),
) -> JoinExportJobResponse:
    job = join_export_service.get_join_export_job(job_id)
    return JoinExportJobResponse(data=job)


@router.get(
    "/join-export/jobs/{job_id}/files/{file_key}",
    summary="下载已生成的多卷关联导出 CSV 或关联差异核对文件",
    responses={200: {"content": {"text/csv": {}}}},
)
async def download_join_export_job_file(
    job_id: str,
    file_key: str,
    _user: dict = Depends(get_current_user),
) -> FileResponse:
    disk_path, dl_filename = join_export_service.resolve_join_export_job_file(job_id, file_key)
    ascii_fallback = f"ys_join_{file_key}.csv"
    encoded_utf8 = quote(dl_filename)
    return FileResponse(
        path=disk_path,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_utf8}"
            )
        },
    )


# ---------------------------------------------------------------------------
# 二、触发外部用友 API 拉取与回补接口（严格执行 YS_SYNC_ENABLED 硬熔断守卫）
# ---------------------------------------------------------------------------


@router.post(
    "/trigger/{domain}",
    response_model=SyncTriggerResponse,
    summary="触发单个业务域同步（受 YS_SYNC_ENABLED 环境变量硬熔断保护）",
)
async def trigger_sync(
    domain: str,
    payload: SyncTriggerRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncTriggerResponse:
    assert_sync_enabled()
    req = payload or SyncTriggerRequest()
    if req.background:
        result = await launch_background_unit_sync(
            db,
            domain=domain,
            sync_strategy=req.mode,
            start_time=req.start_time,
            end_time=req.end_time,
            max_pages=req.max_pages,
            operator_id=str(user.get("sub") or "unknown"),
            slice_start_month=req.slice_start_month,
            slice_end_month=req.slice_end_month,
        )
        return SyncTriggerResponse(**result)
    runner = YsMirrorSyncRunner()
    result = await runner.run_unit_sync(
        db,
        domain=domain,
        sync_strategy=req.mode,
        start_time=req.start_time,
        end_time=req.end_time,
        max_pages=req.max_pages,
        operator_id=str(user.get("sub") or "unknown"),
        slice_start_month=req.slice_start_month,
        slice_end_month=req.slice_end_month,
    )
    return SyncTriggerResponse(**result)


@router.post(
    "/units/{unit_key}/trigger",
    response_model=SyncTriggerResponse,
    summary="触发单个能力单元同步（受 YS_SYNC_ENABLED 环境变量硬熔断保护）",
)
async def trigger_unit_sync(
    unit_key: str,
    payload: SyncTriggerRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncTriggerResponse:
    assert_sync_enabled()
    req = payload or SyncTriggerRequest()
    if req.background:
        result = await launch_background_unit_sync(
            db,
            domain=unit_key,
            sync_strategy=req.mode,
            start_time=req.start_time,
            end_time=req.end_time,
            max_pages=req.max_pages,
            operator_id=str(user.get("sub") or "unknown"),
            slice_start_month=req.slice_start_month,
            slice_end_month=req.slice_end_month,
        )
        return SyncTriggerResponse(**result)
    runner = YsMirrorSyncRunner()
    result = await runner.run_unit_sync(
        db,
        domain=unit_key,
        sync_strategy=req.mode,
        start_time=req.start_time,
        end_time=req.end_time,
        max_pages=req.max_pages,
        operator_id=str(user.get("sub") or "unknown"),
        slice_start_month=req.slice_start_month,
        slice_end_month=req.slice_end_month,
    )
    return SyncTriggerResponse(**result)


@router.post(
    "/units/{unit_key}/stop",
    response_model=SyncStopResponse,
    summary="请求停止当前进程内正在执行的后台同步任务（保留断点）",
)
async def stop_unit_sync(
    unit_key: str,
    _user: dict = Depends(require_roles("admin")),
) -> SyncStopResponse:
    stopped = request_stop_domain(unit_key)
    return SyncStopResponse(
        domain=unit_key,
        stopped=stopped,
        message=(
            f"{unit_key} 已发送停止信号，当前页完成后退出并保留断点"
            if stopped
            else f"{unit_key} 当前无本进程内运行中的后台任务"
        ),
    )


@router.post(
    "/units/{unit_key}/confirm-backfill",
    response_model=SyncConfirmBackfillResponse,
    summary="确认单元首次同步完成（后续仅水位增量，不再参与全量/按月切片）",
)
async def confirm_unit_backfill(
    unit_key: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncConfirmBackfillResponse:
    result = await sync_service.confirm_unit_backfill(
        db,
        unit_key,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncConfirmBackfillResponse(**result)


@router.post(
    "/units/{unit_key}/reconcile/preview",
    response_model=SyncReconcilePreviewResponse,
    summary="对账清理阶段一：Dry-Run 预演扫描（无锚点/远端已删/历史重复统计与抽样，不修改数据）",
)
async def preview_unit_reconcile(
    unit_key: str,
    payload: SyncReconcilePreviewRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncReconcilePreviewResponse:
    req = payload or SyncReconcilePreviewRequest()
    data = await reconcile_service.preview_reconcile(
        db, unit_key, remote_verify=req.remote_verify
    )
    return SyncReconcilePreviewResponse(data=data)


@router.post(
    "/units/{unit_key}/reconcile/execute",
    response_model=SyncReconcileExecuteResponse,
    summary="对账清理阶段二：确认执行（软删隔离默认 / 可选物理清理，写审计日志）",
)
async def execute_unit_reconcile(
    unit_key: str,
    payload: SyncReconcileExecuteRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncReconcileExecuteResponse:
    result = await reconcile_service.execute_reconcile(
        db,
        unit_key,
        mode=payload.mode,
        categories=list(payload.categories) if payload.categories else None,
        purge_days=payload.purge_days,
        ids=payload.ids,
        remote_verify=payload.remote_verify,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncReconcileExecuteResponse(**result)


@router.get(
    "/units/{unit_key}/reconcile/logs",
    response_model=SyncReconcileLogListResponse,
    summary="查询单元对账清理审计日志",
)
async def list_unit_reconcile_logs(
    unit_key: str,
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncReconcileLogListResponse:
    items = await reconcile_service.list_reconcile_logs(db, unit_key, limit=limit)
    return SyncReconcileLogListResponse(
        data=[SyncReconcileLogItem(**item) for item in items],
        total=len(items),
    )


@router.post(
    "/units/{unit_key}/reconcile/jobs",
    response_model=SyncReconcileJobResponse,
    summary="[YS_MIRROR_RECONCILE_V1_4_0] 创建异步对账任务（预演 / 安全软删 / 手动物理清理）",
)
async def create_unit_reconcile_job(
    unit_key: str,
    payload: SyncReconcileJobCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncReconcileJobResponse:
    item = await reconcile_service.create_reconcile_job(
        db,
        unit_key,
        job_type=payload.job_type,
        remote_verify=payload.remote_verify,
        categories=list(payload.categories) if payload.categories else None,
        purge_days=payload.purge_days,
        ids=payload.ids,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncReconcileJobResponse(data=SyncReconcileJobItem(**item))


@router.get(
    "/reconcile/batch-jobs/latest",
    response_model=SyncReconcileJobOptionalResponse,
    summary="[YS_MIRROR_RECONCILE_V1_6_1] 获取最近一条运行中、中断断点或近期已完成的批量对账任务",
)
async def get_latest_batch_reconcile_job_endpoint(
    max_age_minutes: int = Query(default=60, ge=5, le=1440, alias="maxAgeMinutes"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncReconcileJobOptionalResponse:
    item = await reconcile_service.get_latest_batch_reconcile_job(
        db,
        max_age_minutes=max_age_minutes,
    )
    return SyncReconcileJobOptionalResponse(
        data=SyncReconcileJobItem(**item) if item is not None else None
    )


@router.post(
    "/reconcile/batch-jobs",
    response_model=SyncReconcileJobResponse,
    summary="[YS_MIRROR_RECONCILE_V1_6_0] 创建批量异步对账清理任务（白天差异表快速对账 / 全库一键对账清理 / 断点续扫）",
)
async def create_batch_reconcile_job_endpoint(
    payload: SyncBatchReconcileJobCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncReconcileJobResponse:
    item = await reconcile_service.create_batch_reconcile_job(
        db,
        scope=payload.scope,
        unit_keys=payload.unit_keys,
        job_type=payload.job_type,
        remote_verify=payload.remote_verify,
        purge_days=payload.purge_days,
        force_new=payload.force_new,
        resume_from_job_id=payload.resume_from_job_id,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncReconcileJobResponse(data=SyncReconcileJobItem(**item))


@router.get(
    "/reconcile/jobs/{job_id}",
    response_model=SyncReconcileJobResponse,
    summary="查询异步对账任务进度与结果",
)
async def get_unit_reconcile_job(
    job_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncReconcileJobResponse:
    item = await reconcile_service.get_reconcile_job(db, job_id)
    return SyncReconcileJobResponse(data=SyncReconcileJobItem(**item))


@router.get(
    "/units/{unit_key}/reconcile/jobs",
    response_model=SyncReconcileJobListResponse,
    summary="查询单元近期异步对账任务列表",
)
async def list_unit_reconcile_jobs(
    unit_key: str,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SyncReconcileJobListResponse:
    items = await reconcile_service.list_reconcile_jobs(db, unit_key, limit=limit)
    return SyncReconcileJobListResponse(
        data=[SyncReconcileJobItem(**item) for item in items],
        total=len(items),
    )


@router.post(
    "/backfill-jobs/start",
    response_model=SyncBackfillJobResponse,
    summary="创建并执行历史区间回补任务（受 YS_SYNC_ENABLED 环境变量硬熔断保护）",
)
async def start_backfill_job(
    payload: SyncBackfillStartRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncBackfillJobResponse:
    assert_sync_enabled()
    runner = YsMirrorSyncRunner()
    job_dict = await runner.start_and_run_backfill_job(
        db,
        unit_key=payload.unit_key,
        start_time=payload.start_time,
        end_time=payload.end_time,
        pages_per_cycle=payload.pages_per_cycle,
        mode=payload.mode,
        scope=payload.scope,
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncBackfillJobResponse(data=sync_service.map_backfill_job(job_dict))


@router.post(
    "/backfill-jobs/{job_id}/retry",
    response_model=SyncBackfillJobResponse,
    summary="重试历史回补任务（受 YS_SYNC_ENABLED 环境变量硬熔断保护）",
)
async def retry_backfill_job(
    job_id: str,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncBackfillJobResponse:
    assert_sync_enabled()
    existing = (
        (
            await db.execute(
                text("SELECT * FROM sync_ys_backfill_jobs WHERE id = :id"),
                {"id": job_id},
            )
        )
        .mappings()
        .first()
    )
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到回补任务: {job_id}",
        )
    unit_key = str(existing["current_unit_key"] or "sales_order")
    runner = YsMirrorSyncRunner()
    job_dict = await runner.start_and_run_backfill_job(
        db,
        unit_key=unit_key,
        pages_per_cycle=int(existing["pages_per_cycle"] or 5),
        mode=str(existing["mode"] or "single_pass"),
        scope=str(existing["scope"] or "unit"),
        operator_id=str(user.get("sub") or "unknown"),
    )
    return SyncBackfillJobResponse(data=sync_service.map_backfill_job(job_dict))


@router.post(
    "/fast-channel/trigger",
    response_model=SyncFastChannelTriggerResponse,
    summary="一键按拓扑顺序触发白天快通道热增量（仅近 72h 变更，跳过慢表）",
)
async def trigger_fast_channel_sync(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncFastChannelTriggerResponse:
    assert_sync_enabled()
    # [YS_SYNC_V4_QUEUE] 废除 API 进程内并发轰炸，改为写入数据库调度队列交由独立 Worker 串行执行
    from sqlalchemy import text

    from app.sync.ys_sync import utc_now_naive

    core_units = list_fast_channel_units()
    now = utc_now_naive()
    await db.execute(
        text(
            """
            UPDATE sync_ys_unit_configs
            SET auto_sync_enabled = true,
                next_run_at = :now,
                last_run_message = :msg,
                updated_at = :now
            WHERE id = ANY(:units)
            """
        ),
        {
            "now": now,
            "units": core_units,
            "msg": f"[queued] 已由 {user.get('sub') or 'admin'} 加入 Worker 串行优先队列，等待拉取",
        },
    )
    await db.commit()
    return SyncFastChannelTriggerResponse(
        queued_units=core_units,
        skipped_units=[],
        total_queued=len(core_units),
        message=(
            f"已将 {len(core_units)} 张核心活跃表加入独立 Sync Worker 串行优先队列"
            "（不再在 API 进程并发抢锁，请确保自动同步开关与 Worker 在线）"
        ),
    )


@router.post(
    "/zombies/cleanup",
    response_model=SyncZombieCleanupResponse,
    summary="一键检测并清理僵尸同步任务（running/queued 水位线、卡死回补与过期限流冷却）",
)
async def cleanup_zombies_endpoint(
    force_all: bool = False,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> SyncZombieCleanupResponse:
    result = await cleanup_sync_zombies(
        db,
        force_all=force_all,
        stale_minutes=2,
        reason="管理员手动执行僵尸任务清理，已释放运行态并保留断点",
    )
    return SyncZombieCleanupResponse(**result)


# [YS_SYNC_CONTROL_PLANE_V3]
@router.post(
    "/worker/pause",
    response_model=SyncWorkerPauseResponse,
    summary="安全暂停 Worker 自动调度并保存当前断点（关机/休眠前一键操作）",
)
async def pause_sync_worker_endpoint(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncWorkerPauseResponse:
    operator = str(user.get("sub") or "admin")
    await sync_service.update_sync_settings(
        db,
        SyncSettingsUpdateRequest(worker_channel_mode="paused"),
        operator_id=f"{operator}:pause",
    )
    await graceful_shutdown_sync_tasks(wait_seconds=4.0)
    cleaned = await cleanup_sync_zombies(
        db,
        force_all=False,
        stale_minutes=0,
        reason="前端触发安全暂停（准备关机），已保存断点并释放运行态",
    )
    locks = int(cleaned.get("active_advisory_locks") or 0)
    w_cnt = int(cleaned.get("cleaned_watermarks_count") or 0)
    return SyncWorkerPauseResponse(
        paused=True,
        worker_channel_mode="paused",
        cleaned_watermarks_count=w_cnt,
        active_advisory_locks=locks,
        message=(
            f"已安全暂停 Worker 自动调度，清理运行态 {w_cnt} 项，"
            f"当前 PG 残留锁={locks}（{'可安全关机或休眠' if locks == 0 else '请等待锁释放'}）"
        ),
    )


@router.post(
    "/worker/resume",
    response_model=SyncWorkerPauseResponse,
    summary="恢复 Worker 自动双通道调度（auto 模式）",
)
async def resume_sync_worker_endpoint(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(require_roles("admin")),
) -> SyncWorkerPauseResponse:
    operator = str(user.get("sub") or "admin")
    await sync_service.update_sync_settings(
        db,
        SyncSettingsUpdateRequest(worker_channel_mode="auto"),
        operator_id=f"{operator}:resume",
    )
    return SyncWorkerPauseResponse(
        paused=False,
        worker_channel_mode="auto",
        cleaned_watermarks_count=0,
        active_advisory_locks=0,
        message="已恢复 Worker 自动双通道调度（auto：白天快通道 / 夜间慢表与对账）",
    )


# [PROD_YS_MANUAL_IMPORT_V1]
@router.get(
    "/prod-import/status",
    response_model=ProdImportStatusResponse,
    summary="查询手动从生产库导入 YS 同步数据的配置状态与当前进度",
)
async def get_prod_import_status_endpoint(
    _user: dict = Depends(get_current_user),
) -> ProdImportStatusResponse:
    return ProdImportStatusResponse(**prod_import_service.get_prod_import_status())


@router.post(
    "/prod-import/test",
    response_model=ProdImportTestResponse,
    summary="测试连接生产源库（只读）并统计 YS 同步表行数",
)
async def test_prod_import_connection_endpoint(
    payload: ProdImportConnRequest,
    _user: dict = Depends(require_roles("admin")),
) -> ProdImportTestResponse:
    data = await prod_import_service.test_prod_connection(
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=payload.password,
    )
    return ProdImportTestResponse(**data)


@router.post(
    "/prod-import/start",
    response_model=ProdImportStartResponse,
    summary="手动触发从生产源库导入 YS 同步表到本地（仅开发/测试环境可用）",
)
async def start_prod_import_endpoint(
    payload: ProdImportStartRequest,
    user: dict = Depends(require_roles("admin")),
) -> ProdImportStartResponse:
    operator = str(user.get("sub") or "admin")
    data = await prod_import_service.start_prod_import(
        tables=payload.tables,
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=payload.password,
        clear_all_before_import=payload.clear_all_before_import,
        auto_refresh_wide_tables=payload.auto_refresh_wide_tables,
        operator=operator,
    )
    return ProdImportStartResponse(**data)


@router.post(
    "/prod-import/clear-local",
    response_model=LocalSyncClearResponse,
    summary="手动清空本地 127.0.0.1 开发/测试库全部 YS 同步表与经营分析宽表（生产硬锁拒绝）",
)
async def clear_local_sync_data_endpoint(
    payload: LocalSyncClearRequest | None = None,
    user: dict = Depends(require_roles("admin")),
) -> LocalSyncClearResponse:
    operator = str(user.get("sub") or "admin")
    inc_wide = payload.include_wide_tables if payload is not None else True
    data = await prod_import_service.clear_local_sync_data(
        include_wide_tables=inc_wide,
        operator=operator,
    )
    return LocalSyncClearResponse(**data)


@router.post(
    "/wide-tables/refresh",
    response_model=WideTablesRefreshResponse,
    summary="手动一键重算三大经营分析宽表（订单毛利 + 应收催收台账 + MRP 项目毛利）",
)
async def refresh_all_wide_tables_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(require_roles("admin")),
) -> WideTablesRefreshResponse:
    from app.services.wide_table_refresh_service import refresh_all_wide_tables

    data = await refresh_all_wide_tables(db)
    return WideTablesRefreshResponse(**data)


@router.get(
    "/overnight-report",
    summary="昨夜同步战报、8/16/24h 数据新鲜度体检与夜间自动清理晨报",
)
async def get_overnight_report_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    from app.services.reconcile_service import get_overnight_sync_report

    return await get_overnight_sync_report(db)


_AUDIT_MIRROR_RUNNING = False


async def _run_audit_mirror_bg() -> None:
    global _AUDIT_MIRROR_RUNNING
    try:
        from app.db.database import MainSessionLocal
        from app.sync.ys_audit_sync import run_nightly_audit_sync

        async with MainSessionLocal() as db:
            await run_nightly_audit_sync(db, force=True, qps_limit=1.0)
    finally:
        _AUDIT_MIRROR_RUNNING = False


@router.get(
    "/audit-mirror",
    summary="新增 7 张审计域镜像表状态、全量 41 项 <24h 新鲜度汇总与自动勾稽告警",
)
async def get_audit_mirror_status_endpoint(
    max_hours: float = Query(default=24.0, ge=1.0, le=168.0),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    from app.audit.freshness_check import collect_freshness

    items = await collect_freshness(db, max_hours=max_hours)
    legacy_items = [x for x in items if x.group == "legacy_34"]
    ods_items = [x for x in items if x.group == "ods_audit"]

    alert_rows = (
        await db.execute(
            text(
                """
                SELECT
                    alert_id, period, rule_code, rule_name, severity, status,
                    expected_amount, actual_amount, diff_amount,
                    detail_payload, detected_at
                FROM ads_audit.reconciliation_alerts
                ORDER BY period DESC, detected_at DESC
                LIMIT 30
                """
            )
        )
    ).mappings().all()

    return {
        "running": _AUDIT_MIRROR_RUNNING,
        "summary": {
            "max_hours": max_hours,
            "total_tables": len(items),
            "ok_count": sum(1 for x in items if x.status == "OK"),
            "stale_count": sum(1 for x in items if x.status != "OK"),
            "legacy_34_total": len(legacy_items),
            "legacy_34_ok": sum(1 for x in legacy_items if x.status == "OK"),
            "ods_audit_total": len(ods_items),
            "ods_audit_ok": sum(1 for x in ods_items if x.status == "OK"),
            "ods_total_rows": sum(x.row_count for x in ods_items),
        },
        "ods_tables": [
            {
                "name": x.name,
                "label": x.label,
                "row_count": x.row_count,
                "last_synced_at": x.last_synced_at.isoformat() if x.last_synced_at else None,
                "age_hours": x.age_hours,
                "status": x.status,
            }
            for x in ods_items
        ],
        "alerts": [
            {
                "alert_id": r["alert_id"],
                "period": r["period"],
                "rule_code": r["rule_code"],
                "rule_name": r["rule_name"],
                "severity": r["severity"],
                "status": r["status"],
                "expected_amount": float(r["expected_amount"]) if r["expected_amount"] is not None else None,
                "actual_amount": float(r["actual_amount"]) if r["actual_amount"] is not None else None,
                "diff_amount": float(r["diff_amount"]) if r["diff_amount"] is not None else None,
                "note": (r["detail_payload"] or {}).get("note") if isinstance(r["detail_payload"], dict) else None,
                "detected_at": r["detected_at"].isoformat() if r["detected_at"] else None,
            }
            for r in alert_rows
        ],
    }


@router.post(
    "/audit-mirror/run",
    summary="后台异步触发新增审计域全量同步、远端删清与自动勾稽",
)
async def trigger_audit_mirror_sync_endpoint(
    _user: dict = Depends(require_roles("admin")),
) -> dict:
    import asyncio

    global _AUDIT_MIRROR_RUNNING
    if _AUDIT_MIRROR_RUNNING:
        return {
            "started": False,
            "running": True,
            "message": "审计域同步与勾稽任务已在后台运行中，请稍候刷新查看最新结果。",
        }
    _AUDIT_MIRROR_RUNNING = True
    asyncio.create_task(_run_audit_mirror_bg(), name="audit-mirror-manual-sync")
    return {
        "started": True,
        "running": True,
        "message": "已启动后台审计域同步（含现存量快照、远端已删脏数据清理、自动勾稽与 24h 新鲜度巡检），预计 1~3 分钟完成。",
    }


@router.get(
    "/capability-catalog",
    summary="查询已实施模块数据收集程度与全部已开通 YonSuite API 能力对接台账",
)
async def get_capability_catalog_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> dict:
    from app.services.sync_capability_catalog import get_capability_catalog

    return await get_capability_catalog(db)
