from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.analytics import (
    AnalyticsDomainKey,
    AnalyticsFilterOptionsResponse,
    AnalyticsOverviewResponse,
    SortDir,
    SupplierPriceDrilldownResponse,
    SupplierPriceResponse,
    SupplierPriceSortBy,
)
from app.services import analytics_service

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="综合经营分析总览（跨毛利/采购/应收/MRP 实时聚合与月度趋势）",
)
async def read_analytics_overview(
    domain: AnalyticsDomainKey = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    sales_dept: str | None = Query(default=None),
    customer: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> AnalyticsOverviewResponse:
    data = await analytics_service.get_analytics_overview(
        db,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
        sales_dept=sales_dept,
        customer=customer,
    )
    return AnalyticsOverviewResponse(data=data)


@router.get(
    "/filter-options",
    response_model=AnalyticsFilterOptionsResponse,
    summary="获取综合经营分析动态筛选项",
)
async def read_analytics_filter_options(
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> AnalyticsFilterOptionsResponse:
    data = await analytics_service.get_analytics_filter_options(db)
    return AnalyticsFilterOptionsResponse(data=data)


@router.get(
    "/export",
    summary="流式导出综合经营分析汇总 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_analytics_overview_csv(
    domain: AnalyticsDomainKey = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    sales_dept: str | None = Query(default=None),
    customer: str | None = Query(default=None, max_length=120),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"analytics_overview_{domain}_{date.today().isoformat()}.csv"
    gen = analytics_service.stream_overview_csv(
        db,
        domain=domain,
        date_from=date_from,
        date_to=date_to,
        sales_dept=sales_dept,
        customer=customer,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/supplier-prices",
    response_model=SupplierPriceResponse,
    summary="供应商采购价格分析（支持采购/委外/入库、含税/无税切换、分页与排序白名单）",
)
async def read_supplier_prices(
    source_unit: str = Query(default="scm_purchase_order", alias="sourceUnit"),
    price_mode: Literal["tax_included", "tax_excluded"] = Query(
        default="tax_included", alias="priceMode"
    ),
    date_from: str | None = Query(default=None, alias="dateFrom"),
    date_to: str | None = Query(default=None, alias="dateTo"),
    search: str | None = Query(default=None, max_length=120),
    only_high_variance: bool = Query(default=False, alias="onlyHighVariance"),
    sort_by: SupplierPriceSortBy = Query(default="taxIncludedAmount", alias="sortBy"),
    sort_dir: SortDir = Query(default="desc", alias="sortDir"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100, alias="pageSize"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SupplierPriceResponse:
    data = await analytics_service.query_supplier_prices(
        db,
        source_unit=source_unit,
        price_mode=price_mode,
        date_from=date_from,
        date_to=date_to,
        search=search,
        only_high_variance=only_high_variance,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return SupplierPriceResponse(data=data)


@router.get(
    "/supplier-prices/drilldown",
    response_model=SupplierPriceDrilldownResponse,
    summary="供应商采购价格钻取（历史单据明细 + 同物料多供应商比价）",
)
async def read_supplier_price_drilldown(
    vendor_code: str = Query(..., alias="vendorCode"),
    material_code: str = Query(..., alias="materialCode"),
    source_unit: str = Query(default="scm_purchase_order", alias="sourceUnit"),
    price_mode: Literal["tax_included", "tax_excluded"] = Query(
        default="tax_included", alias="priceMode"
    ),
    date_from: str | None = Query(default=None, alias="dateFrom"),
    date_to: str | None = Query(default=None, alias="dateTo"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> SupplierPriceDrilldownResponse:
    data = await analytics_service.get_supplier_price_drilldown(
        db,
        source_unit=source_unit,
        price_mode=price_mode,
        vendor_code=vendor_code,
        material_code=material_code,
        date_from=date_from,
        date_to=date_to,
    )
    return SupplierPriceDrilldownResponse(data=data)


@router.get(
    "/supplier-prices/export",
    summary="流式导出供应商采购价格分析 UTF-8 BOM CSV",
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_supplier_prices_csv(
    source_unit: str = Query(default="scm_purchase_order", alias="sourceUnit"),
    price_mode: Literal["tax_included", "tax_excluded"] = Query(
        default="tax_included", alias="priceMode"
    ),
    date_from: str | None = Query(default=None, alias="dateFrom"),
    date_to: str | None = Query(default=None, alias="dateTo"),
    search: str | None = Query(default=None, max_length=120),
    only_high_variance: bool = Query(default=False, alias="onlyHighVariance"),
    sort_by: SupplierPriceSortBy = Query(default="taxIncludedAmount", alias="sortBy"),
    sort_dir: SortDir = Query(default="desc", alias="sortDir"),
    db: AsyncSession = Depends(get_main_db),
    _user: dict = Depends(get_current_user),
) -> StreamingResponse:
    filename = f"supplier_prices_{source_unit}_{date.today().isoformat()}.csv"
    gen = analytics_service.stream_supplier_prices_csv(
        db,
        source_unit=source_unit,
        price_mode=price_mode,
        date_from=date_from,
        date_to=date_to,
        search=search,
        only_high_variance=only_high_variance,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
