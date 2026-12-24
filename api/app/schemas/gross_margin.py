from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CamelBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class GmSummaryMetrics(CamelBaseModel):
    orderCount: int = Field(description="去重订单数")
    lineCount: int = Field(description="订单明细行数")
    orderExclTaxAmt: float = Field(description="订单签约口径不含税总收入 (CNY)")
    realizedExclTaxAmt: float = Field(description="财务关账口径已确认不含税总收入 (CNY)")
    t0GmPct: float | None = Field(default=None, description="T0 接单预估毛利率 (%)")
    t1BookGmPct: float | None = Field(default=None, description="T1 采购动态账面毛利率 (%)")
    t1RiskGmPct: float | None = Field(default=None, description="T1 采购动态含呆滞风险毛利率 (%)")
    t2ActualGmPct: float | None = Field(default=None, description="T2 财务关账实际毛利率 (%)")
    t0ProfitAmt: float = Field(description="T0 预估毛利额 (CNY)")
    t2ProfitAmt: float = Field(description="T2 实际毛利额 (CNY)")
    moqIdleRiskCost: float = Field(description="专用件 MOQ 呆滞风险成本 (CNY)")


class GmDimBucket(GmSummaryMetrics):
    key: str = Field(description="聚合维度键值")
    qoqDeltaPct: float | None = Field(default=None, description="环比变化百分点 (%)")


class GmOrderRow(CamelBaseModel):
    id: str
    orderNo: str
    projectCode: str | None = None
    projectName: str | None = None
    salesType: str
    salesDept: str | None = None
    salesPerson: str | None = None
    customerName: str | None = None
    materialCode: str
    materialName: str | None = None
    orderDate: str
    acctPeriod: str | None = None
    orderStatus: str
    isClosedPeriod: bool
    hasBom: bool
    costBasis: str
    orderQty: float
    deliveredQty: float
    origCurrency: str = "CNY"
    exchangeRate: float = 1.0
    orderExclTaxAmt: float
    realizedExclTaxAmt: float
    estBomMatCost: float
    dynMrpMatCost: float
    moqIdleRiskCost: float
    actMatCost: float
    actOutsourceFee: float
    t0GmPct: float | None = None
    t1RiskGmPct: float | None = None
    t2ActualGmPct: float | None = None
    deviationPct: float | None = None


class GmTimeMatchingCheck(CamelBaseModel):
    status: Literal["ok", "warning"]
    revZeroCostCount: int = 0
    costZeroRevCount: int = 0
    summary: str


class GmInventoryPostingCheck(CamelBaseModel):
    status: Literal["ok", "warning"]
    unpostedMatOutCount: int = 0
    sampleDocCodes: list[str] = Field(default_factory=list)
    summary: str


class GmGlReconciliationCheck(CamelBaseModel):
    status: Literal["ok", "warning", "info"]
    glMainRev: float = 0.0
    glMainCost: float = 0.0
    glRevDiffPct: float | None = None
    summary: str


class GmFxmCoverageCheck(CamelBaseModel):
    status: Literal["ok", "warning"]
    fxmTotal: int = 0
    fxmCovered: int = 0
    missingCostCount: int = 0
    fxmCoveragePct: float = 100.0
    summary: str


class GmQualityChecks(CamelBaseModel):
    timeMatching: GmTimeMatchingCheck
    inventoryPosting: GmInventoryPostingCheck
    glReconciliation: GmGlReconciliationCheck
    fxmCoverage: GmFxmCoverageCheck


class GmRefreshStatus(CamelBaseModel):
    running: bool = False
    phase: str = "ready"
    processed: int = 0
    total: int = 0
    percent: int = 100
    lastRefreshedAt: str | None = None
    durationMs: int = 0


class GmRefreshStatusResponse(CamelBaseModel):
    data: GmRefreshStatus


class GmRefreshRequest(CamelBaseModel):
    laborOverheadPct: float = Field(
        default=8.0,
        ge=0.0,
        le=100.0,
        alias="laborOverheadPct",
        description="工费分摊比例 (%)，默认 8.0",
    )


class GmRefreshResult(CamelBaseModel):
    skipped: bool = False
    scannedSalesLines: int = 0
    upsertedRows: int = 0
    removedRows: int = 0
    durationMs: int = 0
    refreshedAt: str


class GmRefreshResponse(CamelBaseModel):
    data: GmRefreshResult


class GmCurrencyBreakdownItem(CamelBaseModel):
    currency: str
    orderCount: int
    lineCount: int
    cnyExclTaxAmt: float
    minRate: float
    maxRate: float
    avgRate: float


class GmScopeMetadata(CamelBaseModel):
    totalWideRowCount: int
    matchedRowCount: int
    costedRowCount: int
    missingCostRowCount: int
    excludedStatuses: list[str] = Field(default_factory=lambda: ["开立"])
    currencyBreakdown: list[GmCurrencyBreakdownItem] = Field(default_factory=list)


class GmFilterOptions(CamelBaseModel):
    salesTypes: list[str] = Field(default_factory=list)
    salesDepts: list[str] = Field(default_factory=list)
    orderStatuses: list[str] = Field(default_factory=list)
    availableYears: list[str] = Field(default_factory=list)


class GmFilterOptionsResponse(CamelBaseModel):
    data: GmFilterOptions


class GmOverviewData(CamelBaseModel):
    basis: Literal["order", "realized"]
    kpis: GmSummaryMetrics
    qualityChecks: GmQualityChecks
    refreshStatus: GmRefreshStatus
    scopeMetadata: GmScopeMetadata
    filterOptions: GmFilterOptions
    timeSeries: list[GmDimBucket]
    bySalesType: list[GmDimBucket]
    byDepartment: list[GmDimBucket]
    bySalesPerson: list[GmDimBucket]
    byCustomer: list[GmDimBucket]
    page: int
    pageSize: int
    total: int
    totalPages: int
    rows: list[GmOrderRow]


class GmOverviewResponse(CamelBaseModel):
    data: GmOverviewData


class GmSelectionSummaryRequest(CamelBaseModel):
    orderNos: list[str] = Field(
        ...,
        min_length=1,
        max_length=500,
        alias="orderNos",
        description="勾选的订单号列表",
    )
    laborOverheadPct: float = Field(
        default=8.0,
        ge=0.0,
        le=100.0,
        alias="laborOverheadPct",
        description="工费分摊比例 (%)",
    )
    basis: Literal["order", "realized"] = Field(
        default="order",
        description="统计口径：order(订单签约) | realized(财务关账)",
    )


class GmSelectionSummaryData(GmSummaryMetrics):
    selectedOrderCount: int = Field(description="请求勾选的去重订单数")


class GmSelectionSummaryResponse(CamelBaseModel):
    data: GmSelectionSummaryData


class GmMaterialVarianceItem(CamelBaseModel):
    materialCode: str
    materialName: str
    stdQty: float
    actualQty: float
    stdUnitPrice: float
    actualUnitPrice: float
    priceVariance: float
    qtyVariance: float
    ownerDept: str
    poDocCode: str | None = None


class GmAttribution(CamelBaseModel):
    priceVarianceTotal: float
    qtyVarianceTotal: float
    materialVariances: list[GmMaterialVarianceItem]


class GmPurchaseOrderDoc(CamelBaseModel):
    docCode: str
    docDate: str
    vendorName: str
    materialCode: str
    qty: float
    unitPriceExTax: float


class GmMaterialOutDoc(CamelBaseModel):
    docCode: str
    docDate: str
    materialCode: str
    materialName: str
    qty: float
    amount: float


class GmSubcontractDoc(CamelBaseModel):
    docCode: str
    docDate: str
    vendorName: str
    materialCode: str
    amount: float


class GmDrilldownDocuments(CamelBaseModel):
    purchaseOrders: list[GmPurchaseOrderDoc] = Field(default_factory=list)
    materialOuts: list[GmMaterialOutDoc] = Field(default_factory=list)
    subcontracts: list[GmSubcontractDoc] = Field(default_factory=list)


class GmDrilldownData(CamelBaseModel):
    orderNo: str
    summary: GmSummaryMetrics
    attribution: GmAttribution
    documents: GmDrilldownDocuments


class GmDrilldownResponse(CamelBaseModel):
    data: GmDrilldownData
