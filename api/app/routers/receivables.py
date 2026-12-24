from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.receivables import (
    AgingBucketKey,
    ReceivablesActionCreateRequest,
    ReceivablesActionCreateResponse,
    ReceivablesFilterOptionsResponse,
    ReceivablesFlagsUpdateRequest,
    ReceivablesFlagsUpdateResponse,
    ReceivablesLedgerDetailResponse,
    ReceivablesLedgerPageResponse,
    ReceivablesOverviewResponse,
    ReceivablesRefreshResponse,
    ReceivablesRemindTemplateResponse,
    SortByField,
    SortOrder,
)
from app.services import receivables_service

router = APIRouter(prefix="/api/cockpit/receivables", tags=["cockpit-receivables"])


@router.get(
    "/overview",
    response_model=ReceivablesOverviewResponse,
    summary="应收账款催收总览（核心 KPI + 逾期账龄分档 + 风险池/部门分组 + Top10 逾期客户）",
)
async def read_receivables_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesOverviewResponse:
    data = await receivables_service.get_receivables_overview(db)
    return ReceivablesOverviewResponse(data=data)


@router.post(
    "/refresh",
    response_model=ReceivablesRefreshResponse,
    summary="手动触发应收账款催收台账重算（应收事项孙表去重+红字冲抵+保留催收跟进标记）",
)
async def refresh_receivables_endpoint(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesRefreshResponse:
    data = await receivables_service.refresh_receivables_ledgers(db)
    return ReceivablesRefreshResponse(data=data)


@router.get(
    "/filter-options",
    response_model=ReceivablesFilterOptionsResponse,
    summary="获取应收台账动态去重筛选项",
)
async def read_receivables_filter_options(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesFilterOptionsResponse:
    data = await receivables_service.get_filter_options(db)
    return ReceivablesFilterOptionsResponse(data=data)


@router.get(
    "/ledgers",
    response_model=ReceivablesLedgerPageResponse,
    summary="分页查询应收账款催收台账（支持多维筛选与白名单排序）",
)
async def list_receivables_ledgers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=120),
    sales_dept: str | None = Query(default=None),
    sales_person: str | None = Query(default=None),
    risk_pool: str | None = Query(default=None),
    stage_label: str | None = Query(default=None),
    is_warranty: bool | None = Query(default=None),
    is_disputed: bool | None = Query(default=None),
    aging_bucket: AgingBucketKey | None = Query(default=None),
    min_overdue_days: int | None = Query(default=None),
    sort_by: SortByField = Query(default="unpaid_amt"),
    sort_order: SortOrder = Query(default="desc"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesLedgerPageResponse:
    items, meta = await receivables_service.list_ledgers(
        db,
        page=page,
        page_size=page_size,
        keyword=keyword,
        sales_dept=sales_dept,
        sales_person=sales_person,
        risk_pool=risk_pool,
        stage_label=stage_label,
        is_warranty=is_warranty,
        is_disputed=is_disputed,
        aging_bucket=aging_bucket,
        min_overdue_days=min_overdue_days,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return ReceivablesLedgerPageResponse(data=items, meta=meta)


@router.get(
    "/export",
    summary="按筛选条件流式导出应收催收台账 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_receivables_csv(
    keyword: str | None = Query(default=None, max_length=120),
    sales_dept: str | None = Query(default=None),
    sales_person: str | None = Query(default=None),
    risk_pool: str | None = Query(default=None),
    stage_label: str | None = Query(default=None),
    is_warranty: bool | None = Query(default=None),
    is_disputed: bool | None = Query(default=None),
    aging_bucket: AgingBucketKey | None = Query(default=None),
    min_overdue_days: int | None = Query(default=None),
    sort_by: SortByField = Query(default="unpaid_amt"),
    sort_order: SortOrder = Query(default="desc"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"cockpit_receivables_{date.today().isoformat()}.csv"
    generator = receivables_service.stream_ledgers_csv(
        db,
        keyword=keyword,
        sales_dept=sales_dept,
        sales_person=sales_person,
        risk_pool=risk_pool,
        stage_label=stage_label,
        is_warranty=is_warranty,
        is_disputed=is_disputed,
        aging_bucket=aging_bucket,
        min_overdue_days=min_overdue_days,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return StreamingResponse(
        generator,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/ledgers/{ledger_id}",
    response_model=ReceivablesLedgerDetailResponse,
    summary="查询单笔应收台账详情与催收跟进历史",
)
async def read_receivables_ledger_detail(
    ledger_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesLedgerDetailResponse:
    data = await receivables_service.get_ledger_detail(db, ledger_id)
    return ReceivablesLedgerDetailResponse(data=data)


@router.get(
    "/ledgers/{ledger_id}/remind-template",
    response_model=ReceivablesRemindTemplateResponse,
    summary="生成分渠道（钉钉 / 邮件 / 微信）标准化催收话术预览",
)
async def read_receivables_remind_template(
    ledger_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> ReceivablesRemindTemplateResponse:
    data = await receivables_service.build_remind_templates(db, ledger_id)
    return ReceivablesRemindTemplateResponse(data=data)


@router.post(
    "/ledgers/{ledger_id}/actions",
    response_model=ReceivablesActionCreateResponse,
    summary="记录催收跟进动作并同步更新台账催收次数与承诺回款日",
)
async def create_receivables_action(
    ledger_id: str,
    payload: ReceivablesActionCreateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> ReceivablesActionCreateResponse:
    data = await receivables_service.create_ledger_action(
        db,
        ledger_id=ledger_id,
        payload=payload,
        operator_id=str(user.get("sub") or ""),
        operator_name=str(user.get("name") or user.get("sub") or ""),
    )
    return ReceivablesActionCreateResponse(data=data)


@router.patch(
    "/ledgers/{ledger_id}/flags",
    response_model=ReceivablesFlagsUpdateResponse,
    summary="更新应收台账状态标记（质保金/争议款/风险池/承诺日/负责人）",
)
async def update_receivables_flags(
    ledger_id: str,
    payload: ReceivablesFlagsUpdateRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> ReceivablesFlagsUpdateResponse:
    data = await receivables_service.update_ledger_flags(
        db,
        ledger_id=ledger_id,
        payload=payload,
        operator_id=str(user.get("sub") or ""),
        operator_name=str(user.get("name") or user.get("sub") or ""),
    )
    return ReceivablesFlagsUpdateResponse(data=data)
