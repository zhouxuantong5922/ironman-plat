from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AnalyticsDomainKey = Literal["all", "procurement", "manufacturing", "sales", "finance"]
SupplierPriceSortBy = Literal[
    "taxIncludedAmount",
    "taxExcludedAmount",
    "qty",
    "latestPrice",
    "avgPrice",
    "variancePct",
    "vendorCode",
    "materialCode",
]
SortDir = Literal["asc", "desc"]


class AnalyticsBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AnalyticsOverviewKpis(AnalyticsBaseModel):
    order_count: int = Field(description="订单总数")
    order_revenue_ex_tax: float = Field(description="订单不含税总收入 (CNY)")
    realized_revenue_ex_tax: float = Field(description="已确认不含税收入 (CNY)")
    avg_t0_margin_pct: float | None = Field(default=None, description="T0 综合预估毛利率 (%)")
    avg_t2_margin_pct: float | None = Field(default=None, description="T2 综合实际毛利率 (%)")
    procurement_spend: float = Field(description="采购订单总金额 (CNY)")
    unique_vendors: int = Field(description="活跃供应商数")
    ar_unpaid_total: float = Field(description="应收未收总额 (CNY)")
    ar_overdue_total: float = Field(description="逾期应收总额 (CNY)")
    mrp_project_count: int = Field(description="在管 MRP 项目数")
    mrp_obsolescence_risk: float = Field(description="MRP MOQ 呆滞风险总额 (CNY)")


class AnalyticsTrendPoint(AnalyticsBaseModel):
    period: str
    order_revenue_ex_tax: float
    realized_revenue_ex_tax: float
    procurement_spend: float
    t2_margin_pct: float | None = None


class AnalyticsDimItem(AnalyticsBaseModel):
    key: str
    count: int
    amount: float
    secondary_amount: float = 0.0
    margin_pct: float | None = None


class AnalyticsOverviewData(AnalyticsBaseModel):
    domain: AnalyticsDomainKey
    kpis: AnalyticsOverviewKpis
    monthly_trend: list[AnalyticsTrendPoint]
    by_department: list[AnalyticsDimItem]
    by_sales_type: list[AnalyticsDimItem]
    top_customers: list[AnalyticsDimItem]
    top_vendors: list[AnalyticsDimItem]


class AnalyticsOverviewResponse(AnalyticsBaseModel):
    data: AnalyticsOverviewData


class AnalyticsFilterOptions(AnalyticsBaseModel):
    sales_depts: list[str]
    customers: list[str]
    sales_types: list[str]
    available_years: list[str]
    domains: list[str]


class AnalyticsFilterOptionsResponse(AnalyticsBaseModel):
    data: AnalyticsFilterOptions


# ==================== Supplier Price Analysis (legacy analytics/index.tsx) ====================


class SupplierPriceRow(AnalyticsBaseModel):
    vendorCode: str
    vendorName: str
    materialCode: str
    materialName: str
    currency: str
    qty: float
    taxExcludedAmount: float
    taxIncludedAmount: float
    minPrice: float
    maxPrice: float
    latestPrice: float
    avgPrice: float
    variancePct: float
    orderCount: int
    latestDocDate: str


class SupplierPriceKpis(AnalyticsBaseModel):
    totalGroups: int
    uniqueVendors: int
    uniqueMaterials: int
    totalQty: float
    totalTaxExcludedAmount: float
    totalTaxIncludedAmount: float
    highVarianceCount: int


class SupplierPriceData(AnalyticsBaseModel):
    sourceUnit: str
    priceMode: Literal["tax_included", "tax_excluded"]
    currencies: list[str]
    kpis: SupplierPriceKpis
    page: int
    pageSize: int
    total: int
    totalPages: int
    rows: list[SupplierPriceRow]


class SupplierPriceResponse(AnalyticsBaseModel):
    data: SupplierPriceData


class SupplierPriceOrderItem(AnalyticsBaseModel):
    docCode: str
    docDate: str
    projectCode: str | None = None
    qty: float
    taxRate: float
    currency: str
    unitPriceExTax: float
    unitPriceIncTax: float
    amountExTax: float
    amountIncTax: float


class SupplierPeerVendorItem(AnalyticsBaseModel):
    vendorCode: str
    vendorName: str
    currency: str
    qty: float
    minPrice: float
    maxPrice: float
    latestPrice: float
    avgPrice: float
    latestDocDate: str
    orderCount: int
    isCurrentVendor: bool


class SupplierPriceDrilldownData(AnalyticsBaseModel):
    sourceUnit: str
    priceMode: Literal["tax_included", "tax_excluded"]
    vendorCode: str
    materialCode: str
    materialName: str
    orders: list[SupplierPriceOrderItem]
    peerVendors: list[SupplierPeerVendorItem]


class SupplierPriceDrilldownResponse(AnalyticsBaseModel):
    data: SupplierPriceDrilldownData
