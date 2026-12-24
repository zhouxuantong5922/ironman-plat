from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.gross_margin import (
    GmDrilldownResponse,
    GmFilterOptionsResponse,
    GmOverviewResponse,
    GmRefreshRequest,
    GmRefreshResponse,
    GmRefreshStatusResponse,
    GmSelectionSummaryRequest,
    GmSelectionSummaryResponse,
)
from app.services import gross_margin_service

router = APIRouter(prefix="/api/gross-margin", tags=["gross-margin"])


def _pick_str(val: str | None, request: Request, camel_key: str) -> str | None:
    if val is not None:
        return val
    return request.query_params.get(camel_key)


@router.get(
    "/overview",
    response_model=GmOverviewResponse,
    summary="订单毛利分析综合总览（KPI + 质检红绿灯 + 四维聚合 + 分页明细）",
)
async def read_gross_margin_overview(
    request: Request,
    basis: Literal["order", "realized"] = Query(
        default="order",
        description="统计口径：order(订单签约口径) | realized(财务关账口径)",
    ),
    date_from: str | None = Query(default=None, description="起始日期 (YYYY-MM-DD)"),
    date_to: str | None = Query(default=None, description="结束日期 (YYYY-MM-DD)"),
    sales_type: str | None = Query(default=None, description="销售类型筛选"),
    sales_dept: str | None = Query(default=None, description="销售部门筛选"),
    order_status: str | None = Query(default=None, description="订单状态筛选"),
    cost_basis: str | None = Query(
        default=None,
        description="成本基准筛选：bom | fxm_stock_fallback | order_cost_fallback | missing",
    ),
    quality_filter: Literal["all", "rev_zero_cost", "cost_zero_rev", "missing_cost"] = Query(
        default="all",
        description="数据质量校验钻取筛选",
    ),
    search: str | None = Query(
        default=None,
        max_length=120,
        description="按订单号/项目号/客户/业务员/物料模糊检索",
    ),
    time_granularity: Literal["month", "quarter", "year"] = Query(
        default="month",
        description="时间趋势聚合粒度",
    ),
    labor_overhead_pct: float | None = Query(
        default=None,
        ge=0.0,
        le=100.0,
        description="工费分摊比例 (%)，默认 8.0",
    ),
    page: int = Query(default=1, ge=1, description="页码（从 1 开始）"),
    page_size: int | None = Query(
        default=None,
        ge=1,
        le=200,
        description="每页条数（1~200，默认 50）",
    ),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmOverviewResponse:
    eff_page_size = page_size
    if eff_page_size is None:
        raw_ps = request.query_params.get("pageSize")
        eff_page_size = int(raw_ps) if (raw_ps and raw_ps.isdigit()) else 50
        if eff_page_size < 1 or eff_page_size > 200:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="page_size / pageSize must be between 1 and 200",
            )

    eff_labor_pct = labor_overhead_pct
    if eff_labor_pct is None:
        raw_lp = request.query_params.get("laborOverheadPct")
        try:
            eff_labor_pct = float(raw_lp) if raw_lp is not None else 8.0
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid laborOverheadPct",
            ) from exc
        if eff_labor_pct < 0.0 or eff_labor_pct > 100.0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="labor_overhead_pct must be between 0 and 100",
            )

    eff_qf = quality_filter
    if eff_qf == "all" and "qualityFilter" in request.query_params:
        cand = request.query_params["qualityFilter"]
        if cand in ("all", "rev_zero_cost", "cost_zero_rev", "missing_cost"):
            eff_qf = cand  # type: ignore[assignment]

    eff_tg = time_granularity
    if eff_tg == "month" and "timeGranularity" in request.query_params:
        cand_tg = request.query_params["timeGranularity"]
        if cand_tg in ("month", "quarter", "year"):
            eff_tg = cand_tg  # type: ignore[assignment]

    data = await gross_margin_service.get_overview(
        db,
        basis=basis,
        date_from=_pick_str(date_from, request, "dateFrom"),
        date_to=_pick_str(date_to, request, "dateTo"),
        sales_type=_pick_str(sales_type, request, "salesType"),
        sales_dept=_pick_str(sales_dept, request, "salesDept"),
        order_status=_pick_str(order_status, request, "orderStatus"),
        cost_basis=_pick_str(cost_basis, request, "costBasis"),
        quality_filter=eff_qf,
        search=search,
        time_granularity=eff_tg,
        labor_overhead_pct=eff_labor_pct,
        page=page,
        page_size=eff_page_size,
    )
    return GmOverviewResponse(data=data)


@router.get(
    "/filter-options",
    response_model=GmFilterOptionsResponse,
    summary="获取订单毛利分析下拉筛选项",
)
async def read_gross_margin_filter_options(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmFilterOptionsResponse:
    options = await gross_margin_service.get_filter_options(db)
    return GmFilterOptionsResponse(data=options)


@router.get(
    "/status",
    response_model=GmRefreshStatusResponse,
    summary="查询订单毛利宽表就绪状态与最新汇聚时间",
)
async def read_gross_margin_status(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmRefreshStatusResponse:
    st = await gross_margin_service.get_refresh_status(db)
    return GmRefreshStatusResponse(data=st)


@router.post(
    "/refresh",
    response_model=GmRefreshResponse,
    summary="手动触发订单毛利宽表全量重算（单版本BOM+本位币收入+在制品成本配比隔离）",
)
async def refresh_gross_margin_endpoint(
    payload: GmRefreshRequest | None = None,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmRefreshResponse:
    eff_pct = payload.laborOverheadPct if payload is not None else 8.0
    res = await gross_margin_service.refresh_gross_margin_wide_table(
        db, labor_overhead_pct=eff_pct
    )
    return GmRefreshResponse(data=res)


@router.post(
    "/selection-summary",
    response_model=GmSelectionSummaryResponse,
    summary="自由勾选多张订单实时计算加权毛利率（只读聚合）",
)
async def compute_selection_summary(
    payload: GmSelectionSummaryRequest,
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmSelectionSummaryResponse:
    summary = await gross_margin_service.get_selection_summary(
        db,
        order_nos=payload.orderNos,
        labor_overhead_pct=payload.laborOverheadPct,
    )
    return GmSelectionSummaryResponse(data=summary)


@router.get(
    "/drilldown",
    response_model=GmDrilldownResponse,
    summary="单张订单四层毛利归因下钻（采购价差 vs 材料量差 + 单据穿透）",
)
async def read_order_drilldown(
    request: Request,
    order_no: str | None = Query(default=None, description="销售订单号"),
    labor_overhead_pct: float | None = Query(
        default=None,
        ge=0.0,
        le=100.0,
        description="工费分摊比例 (%)，默认 8.0",
    ),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> GmDrilldownResponse:
    eff_order_no = _pick_str(order_no, request, "orderNo")
    if not eff_order_no or not eff_order_no.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="order_no (or orderNo) is required",
        )

    eff_labor_pct = labor_overhead_pct
    if eff_labor_pct is None:
        raw_lp = request.query_params.get("laborOverheadPct")
        eff_labor_pct = float(raw_lp) if raw_lp is not None else 8.0

    data = await gross_margin_service.get_order_drilldown(
        db,
        order_no=eff_order_no,
        labor_overhead_pct=eff_labor_pct,
    )
    return GmDrilldownResponse(data=data)


@router.get(
    "/export",
    summary="按当前筛选条件流式导出 UTF-8 BOM CSV（只读）",
    responses={
        200: {
            "content": {"text/csv": {}},
            "description": "UTF-8 BOM CSV 文件流",
        }
    },
)
async def export_gross_margin_csv(
    request: Request,
    basis: Literal["order", "realized"] = Query(default="order"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    sales_type: str | None = Query(default=None),
    sales_dept: str | None = Query(default=None),
    order_status: str | None = Query(default=None),
    cost_basis: str | None = Query(default=None),
    quality_filter: Literal["all", "rev_zero_cost", "cost_zero_rev", "missing_cost"] = Query(
        default="all"
    ),
    search: str | None = Query(default=None, max_length=120),
    labor_overhead_pct: float | None = Query(default=None, ge=0.0, le=100.0),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> Response:
    eff_labor_pct = labor_overhead_pct
    if eff_labor_pct is None:
        raw_lp = request.query_params.get("laborOverheadPct")
        eff_labor_pct = float(raw_lp) if raw_lp is not None else 8.0

    eff_qf = quality_filter
    if eff_qf == "all" and "qualityFilter" in request.query_params:
        cand = request.query_params["qualityFilter"]
        if cand in ("all", "rev_zero_cost", "cost_zero_rev", "missing_cost"):
            eff_qf = cand  # type: ignore[assignment]

    csv_text = await gross_margin_service.export_gross_margin_csv(
        db,
        basis=basis,
        date_from=_pick_str(date_from, request, "dateFrom"),
        date_to=_pick_str(date_to, request, "dateTo"),
        sales_type=_pick_str(sales_type, request, "salesType"),
        sales_dept=_pick_str(sales_dept, request, "salesDept"),
        order_status=_pick_str(order_status, request, "orderStatus"),
        cost_basis=_pick_str(cost_basis, request, "costBasis"),
        quality_filter=eff_qf,
        search=search,
        labor_overhead_pct=eff_labor_pct,
    )
    filename = f"gross_margin_{basis}_{date.today().isoformat()}.csv"
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
