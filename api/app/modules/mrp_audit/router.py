from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import settings
from app.db.database import get_main_db
from app.modules.mrp_audit import service
from app.modules.mrp_audit.schemas import (
    EmailPreviewResponse,
    IssueAckRequest,
    IssueListResponse,
    IssueResponse,
    OverviewResponse,
    RunListResponse,
    RunResponse,
)

router = APIRouter(prefix="/api/v1/mrp-audit", tags=["mrp-audit"])

RuleFilter = Literal["MISSING_BOM", "CODE_MISMATCH", "BOM_DIFF", "SUPPLY_DEMAND_GATE"]
SeverityFilter = Literal["CRITICAL", "WARNING", "INFO"]
AckStatusFilter = Literal["OPEN", "ACKNOWLEDGED", "IGNORED_WHITELIST", "RESOLVED"]


@router.get(
    "/overview",
    response_model=OverviewResponse,
    summary="最新巡检批次 KPI、最近 14 天异常趋势与定时策略",
)
async def read_overview(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> OverviewResponse:
    data = await service.get_overview(db)
    return OverviewResponse(**data)


@router.get(
    "/runs",
    response_model=RunListResponse,
    summary="历史巡检批次分页列表（含通知日志状态）",
)
async def list_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> RunListResponse:
    items, meta = await service.list_runs(db, page=page, page_size=page_size)
    return RunListResponse(data=items, meta=meta)


@router.post(
    "/runs/trigger",
    response_model=RunResponse,
    summary="手动触发一次只读巡检（并发时返回 409）",
)
async def trigger_run(
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> RunResponse:
    if not settings.MRP_AUDIT_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MRP 巡检已通过 MRP_AUDIT_ENABLED=false 禁用",
        )
    data = await service.run_audit(
        db,
        trigger_type="MANUAL",
        actor=str(user.get("name") or user.get("sub") or "manual"),
    )
    return RunResponse(data=data)


@router.get(
    "/issues/export",
    summary="按筛选条件导出异常明细 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_issues(
    run_id: str | None = Query(default=None),
    rule_code: RuleFilter | None = Query(default=None),
    severity: SeverityFilter | None = Query(default=None),
    ack_status: AckStatusFilter | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"mrp_audit_issues_{date.today().isoformat()}.csv"
    gen = service.stream_issues_csv(
        db,
        run_id=run_id,
        rule_code=rule_code,
        severity=severity,
        ack_status=ack_status,
        doc_type=doc_type,
        keyword=keyword,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/issues",
    response_model=IssueListResponse,
    summary="异常明细分页查询（支持批次/规则/等级/处置状态/关键字筛选）",
)
async def list_issues(
    run_id: str | None = Query(default=None),
    rule_code: RuleFilter | None = Query(default=None),
    severity: SeverityFilter | None = Query(default=None),
    ack_status: AckStatusFilter | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> IssueListResponse:
    items, meta = await service.list_issues(
        db,
        run_id=run_id,
        rule_code=rule_code,
        severity=severity,
        ack_status=ack_status,
        doc_type=doc_type,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )
    return IssueListResponse(data=items, meta=meta)


@router.patch(
    "/issues/{issue_id}/ack",
    response_model=IssueResponse,
    summary="更新异常处置状态（确认/白名单忽略/重新打开）及备注",
)
async def ack_issue(
    issue_id: str,
    payload: IssueAckRequest,
    db: AsyncSession = Depends(get_main_db),
    user: dict = Depends(get_current_user),
) -> IssueResponse:
    data = await service.ack_issue(
        db,
        issue_id,
        ack_status=payload.ackStatus,
        ack_note=payload.ackNote,
        user=user,
    )
    return IssueResponse(data=data)


@router.get(
    "/runs/{run_id}/email-preview",
    response_model=EmailPreviewResponse,
    summary="预览指定批次将生成的 HTML 告警邮件",
)
async def email_preview(
    run_id: str,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> EmailPreviewResponse:
    data = await service.get_email_preview(db, run_id)
    return EmailPreviewResponse(**data)
