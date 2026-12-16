from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RolePerspectiveKey = Literal[
    "executive", "sales", "procurement", "engineering", "finance"
]
ProjectLifecycleStatus = Literal[
    "quoting", "in_progress", "delivered", "obsolete", "unassigned"
]
MrpSortBy = Literal[
    "latest_order_date",
    "revenue_ex_tax",
    "stage1_mat_cost",
    "stage2_obs_cost",
    "stage3_actual_mat_cost",
    "delivery_progress_pct",
]
SortOrder = Literal["asc", "desc"]


class MrpBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


# ==================== 1. Overview / Margins / Drilldown / Archive ====================


class FormulaTrace(MrpBaseModel):
    revenueWithTax: float
    revenueExTax: float
    stage1MaterialCost: float
    overheadCost: float
    stage2MaterialCost: float
    stage2ObsolescenceCost: float
    stage3ActualMaterialCost: float
    stage3SubcontractCost: float
    stage1Equation: str
    stage2BookEquation: str
    stage2RiskEquation: str
    stage3Equation: str


class ProjectMarginRow(MrpBaseModel):
    targetKey: str
    projectCode: str | None = None
    projectName: str | None = None
    inMasterProject: bool
    hasSalesOrder: bool
    hasBom: bool
    hasMaterialOut: bool
    isObsolete: bool
    isArchived: bool
    archiveNote: str | None = None
    bomLineCount: int
    salesOrderCodes: list[str]
    customerName: str
    projectStatus: str
    projectStatusLabel: str
    earliestOrderDate: str | None = None
    latestOrderDate: str | None = None
    deliveryProgressPct: float
    orderLineCount: int
    revenueWithTax: float
    revenueExTax: float
    stage1EstCost: float
    stage1MarginPct: float | None = None
    stage1Source: str
    stage2BookCost: float
    stage2BookMarginPct: float | None = None
    stage2ObsolescenceCost: float
    stage2RiskCost: float
    stage2RiskMarginPct: float | None = None
    stage3ActualMaterialCost: float
    stage3SubcontractCost: float
    stage3TotalCost: float
    stage3ActualMarginPct: float | None = None
    varianceVsStage1Pct: float | None = None
    belowRedline: bool
    warningTags: list[str]
    formulaTrace: FormulaTrace


class StatusSummaryItem(MrpBaseModel):
    status: str
    label: str
    count: int
    withoutBomCount: int
    revenueExTax: float
    avgStage1MarginPct: float | None = None
    avgStage2RiskMarginPct: float | None = None
    avgStage3ActualMarginPct: float | None = None
    belowRedlineCount: int


class TimeSeriesItem(MrpBaseModel):
    period: str
    count: int
    revenueExTax: float
    stage1Cost: float
    stage1MarginPct: float | None = None
    stage2RiskCost: float
    stage2RiskMarginPct: float | None = None
    stage3Cost: float
    stage3MarginPct: float | None = None
    obsolescenceRisk: float
    belowRedlineCount: int


class RecentRunSummary(MrpBaseModel):
    id: str
    runCode: str
    title: str
    demandScope: str
    targetCode: str | None = None
    shortageItemsCount: int
    totalPurchaseAmount: float
    totalObsolescenceCost: float
    stage1MarginPct: float | None = None
    stage2BookMarginPct: float | None = None
    stage2RiskMarginPct: float | None = None
    stage3ActualMarginPct: float | None = None
    createdAt: str


class MrpCacheMeta(MrpBaseModel):
    lastComputedAt: str | None = None
    refreshing: bool = False
    lastRefreshDurationMs: int = 0
    totalMasterProjects: int
    masterProjectsWithoutBom: int
    obsoleteProjectsCount: int
    archivedCount: int


class MrpOverviewKpis(MrpBaseModel):
    totalProjectsAndOrders: int
    belowRedlineCount: int
    totalRevenueExTax: float
    avgStage1MarginPct: float | None = None
    avgStage2RiskMarginPct: float | None = None
    avgStage3ActualMarginPct: float | None = None
    totalObsolescenceRisk: float
    bomCoverageParents: int
    activeReservationCount: int
    policyCount: int


class MrpOverviewData(MrpBaseModel):
    perspective: RolePerspectiveKey
    cacheMeta: MrpCacheMeta
    availableYears: list[str]
    kpis: MrpOverviewKpis
    marginRedlinePct: float
    laborOverheadPct: float
    timeBucket: Literal["month", "quarter", "year"]
    statusSummary: list[StatusSummaryItem]
    perspectiveCounts: dict[str, int]
    timeSeries: list[TimeSeriesItem]
    page: int
    pageSize: int
    totalPages: int
    totalMatched: int
    rows: list[ProjectMarginRow]
    recentRuns: list[RecentRunSummary]


class MrpOverviewResponse(MrpBaseModel):
    data: MrpOverviewData


class MrpDrilldownOrderItem(MrpBaseModel):
    docCode: str
    docDate: str | None = None
    partnerName: str | None = None
    materialCode: str | None = None
    materialName: str | None = None
    qty: float
    amount: float


class MrpDrilldownBomItem(MrpBaseModel):
    materialCode: str
    materialName: str | None = None
    qty: float
    unitPrice: float
    estimatedCost: float


class MrpDrilldownCostDoc(MrpBaseModel):
    unitKey: str
    docCode: str
    docDate: str | None = None
    partnerName: str | None = None
    materialCode: str | None = None
    materialName: str | None = None
    qty: float
    amount: float


class MrpDrilldownData(MrpBaseModel):
    project: ProjectMarginRow
    salesOrders: list[MrpDrilldownOrderItem]
    bomLines: list[MrpDrilldownBomItem]
    actualCosts: list[MrpDrilldownCostDoc]


class MrpDrilldownResponse(MrpBaseModel):
    data: MrpDrilldownData


class MrpCacheRefreshRequest(MrpBaseModel):
    dryRun: bool = Field(default=False, alias="dry_run")


class MrpCacheRefreshData(MrpBaseModel):
    dryRun: bool
    scannedProjects: int
    upsertedRows: int
    durationMs: int
    computedAt: str


class MrpCacheRefreshResponse(MrpBaseModel):
    data: MrpCacheRefreshData


class MrpArchiveRequest(MrpBaseModel):
    archived: bool = True
    archiveNote: str | None = Field(default=None, max_length=255, alias="archive_note")


class MrpArchiveBatchRequest(MrpBaseModel):
    targetKeys: list[str] = Field(..., min_length=1, max_length=200, alias="target_keys")
    archived: bool = True
    archiveNote: str | None = Field(default=None, max_length=255, alias="archive_note")


class MrpArchiveResponse(MrpBaseModel):
    data: dict[str, Any]


# ==================== 2. BOM Relations & Snapshots ====================


class BomRelationRow(MrpBaseModel):
    id: str
    source: Literal["ys_bom", "engineering_snapshot"]
    projectCode: str | None = None
    parentCode: str
    parentName: str
    componentCode: str
    componentName: str
    unitQty: float
    scrapRate: float
    isVirtual: bool
    versionOrStatus: str


class BomRelationsMeta(MrpBaseModel):
    page: int
    pageSize: int
    total: int
    totalPages: int


class BomRelationsResponse(MrpBaseModel):
    data: list[BomRelationRow]
    meta: BomRelationsMeta


class BomSnapshotLine(MrpBaseModel):
    componentCode: str
    componentName: str = ""
    unitQty: float = 0.0
    scrapRate: float = 0.0
    fixedLoss: float = 0.0
    isVirtual: bool = False
    advanceDays: int = 0
    unitPrice: float = 0.0


class BomSnapshotItem(MrpBaseModel):
    id: str
    snapshotCode: str
    projectCode: str | None = None
    salesOrderCode: str | None = None
    parentMaterialCode: str
    parentMaterialName: str | None = None
    versionLabel: str
    sourceType: str
    lineCount: int
    totalEstimatedCost: float
    notes: str | None = None
    createdBy: str | None = None
    createdAt: str
    lines: list[BomSnapshotLine] = Field(default_factory=list)


class BomSnapshotCreateRequest(MrpBaseModel):
    projectCode: str | None = Field(default=None, max_length=128, alias="project_code")
    salesOrderCode: str | None = Field(default=None, max_length=128, alias="sales_order_code")
    parentMaterialCode: str = Field(..., min_length=1, max_length=128, alias="parent_material_code")
    parentMaterialName: str | None = Field(default=None, max_length=255, alias="parent_material_name")
    versionLabel: str = Field(default="V1.0", max_length=64, alias="version_label")
    sourceType: str = Field(default="manual", max_length=32, alias="source_type")
    notes: str | None = None
    lines: list[BomSnapshotLine] = Field(default_factory=list)


class BomSnapshotListResponse(MrpBaseModel):
    data: list[BomSnapshotItem]
    total: int


class BomSnapshotResponse(MrpBaseModel):
    data: BomSnapshotItem


class BomDiffLineItem(MrpBaseModel):
    componentCode: str
    componentName: str
    changeType: Literal["added", "removed", "modified"]
    fromQty: float
    toQty: float
    fromCost: float
    toCost: float
    costDelta: float


class BomSnapshotDiffData(MrpBaseModel):
    baseSnapshotId: str
    compareTarget: str
    addedCount: int
    removedCount: int
    modifiedCount: int
    baseTotalCost: float
    compareTotalCost: float
    totalCostDelta: float
    diffs: list[BomDiffLineItem]


class BomSnapshotDiffResponse(MrpBaseModel):
    data: BomSnapshotDiffData


# ==================== 3. Material Policies ====================


class PolicyItem(MrpBaseModel):
    id: str
    materialCode: str
    materialName: str | None = None
    isDedicated: bool
    moq: float
    mpq: float
    safetyStock: float
    leadTimeDays: int
    defaultUnitPrice: float
    obsolescenceRate: float
    notes: str | None = None
    updatedBy: str | None = None
    createdAt: str
    updatedAt: str


class PolicyUpsertRequest(MrpBaseModel):
    materialCode: str = Field(..., min_length=1, max_length=128, alias="material_code")
    materialName: str | None = Field(default=None, max_length=255, alias="material_name")
    isDedicated: bool = Field(default=False, alias="is_dedicated")
    moq: float = Field(default=1.0, ge=0.0)
    mpq: float = Field(default=1.0, ge=0.0)
    safetyStock: float = Field(default=0.0, ge=0.0, alias="safety_stock")
    leadTimeDays: int = Field(default=7, ge=0, le=365, alias="lead_time_days")
    defaultUnitPrice: float = Field(default=0.0, ge=0.0, alias="default_unit_price")
    obsolescenceRate: float = Field(default=1.0, ge=0.0, le=1.0, alias="obsolescence_rate")
    notes: str | None = None


class PolicyUpdateRequest(MrpBaseModel):
    materialName: str | None = Field(default=None, max_length=255, alias="material_name")
    isDedicated: bool | None = Field(default=None, alias="is_dedicated")
    moq: float | None = Field(default=None, ge=0.0)
    mpq: float | None = Field(default=None, ge=0.0)
    safetyStock: float | None = Field(default=None, ge=0.0, alias="safety_stock")
    leadTimeDays: int | None = Field(default=None, ge=0, le=365, alias="lead_time_days")
    defaultUnitPrice: float | None = Field(default=None, ge=0.0, alias="default_unit_price")
    obsolescenceRate: float | None = Field(default=None, ge=0.0, le=1.0, alias="obsolescence_rate")
    notes: str | None = None


class PolicyListResponse(MrpBaseModel):
    data: list[PolicyItem]
    meta: BomRelationsMeta


class PolicyResponse(MrpBaseModel):
    data: PolicyItem


class PolicyInferRequest(MrpBaseModel):
    dryRun: bool = Field(default=True, alias="dry_run")
    limit: int = Field(default=30, ge=1, le=200)


class PolicyInferCandidate(MrpBaseModel):
    materialCode: str
    materialName: str | None = None
    inferredUnitPrice: float
    inferredMoq: float
    inferredSafetyStock: float
    inferredDedicated: bool
    poSampleCount: int
    outSampleCount: int


class PolicyInferData(MrpBaseModel):
    dryRun: bool
    candidateCount: int
    appliedCount: int
    candidates: list[PolicyInferCandidate]


class PolicyInferResponse(MrpBaseModel):
    data: PolicyInferData


# ==================== 4. Soft Reservations ====================


class ReservationItem(MrpBaseModel):
    id: str
    reservationCode: str
    projectCode: str | None = None
    salesOrderCode: str | None = None
    materialCode: str
    materialName: str | None = None
    reservedQty: float
    priority: int
    status: str
    notes: str | None = None
    createdBy: str | None = None
    createdAt: str
    updatedAt: str


class ReservationCreateRequest(MrpBaseModel):
    projectCode: str | None = Field(default=None, max_length=128, alias="project_code")
    salesOrderCode: str | None = Field(default=None, max_length=128, alias="sales_order_code")
    materialCode: str = Field(..., min_length=1, max_length=128, alias="material_code")
    materialName: str | None = Field(default=None, max_length=255, alias="material_name")
    reservedQty: float = Field(..., gt=0.0, alias="reserved_qty")
    priority: int = Field(default=100, ge=1, le=9999)
    notes: str | None = None


class ReservationUpdateRequest(MrpBaseModel):
    reservedQty: float | None = Field(default=None, gt=0.0, alias="reserved_qty")
    priority: int | None = Field(default=None, ge=1, le=9999)
    status: Literal["active", "released", "consumed"] | None = None
    notes: str | None = None


class ReservationListResponse(MrpBaseModel):
    data: list[ReservationItem]
    total: int


class ReservationResponse(MrpBaseModel):
    data: ReservationItem


# ==================== 5. Simulation Runs ====================


class MrpSimulateRequest(MrpBaseModel):
    title: str | None = Field(default=None, max_length=255)
    demandScope: Literal["project", "sales_order", "forecast", "all_open"] = Field(
        default="project",
        alias="demand_scope",
    )
    targetCode: str | None = Field(default=None, max_length=128, alias="target_code")
    marginRedlinePct: float = Field(default=18.0, ge=0.0, le=100.0, alias="margin_redline_pct")
    laborOverheadPct: float = Field(default=8.0, ge=0.0, le=100.0, alias="labor_overhead_pct")
    freightAmount: float = Field(default=0.0, ge=0.0, alias="freight_amount")


class MrpRunListResponse(MrpBaseModel):
    data: list[RecentRunSummary]
    total: int


class MrpRunDetailHeader(RecentRunSummary):
    marginRedlinePct: float
    laborOverheadPct: float
    freightAmount: float
    totalDemandLines: int
    createdBy: str | None = None


class MrpRunDetailData(MrpBaseModel):
    run: MrpRunDetailHeader
    summary: dict[str, Any]
    marginBreakdown: dict[str, Any]
    purchaseSuggestions: list[dict[str, Any]]


class MrpRunDetailResponse(MrpBaseModel):
    data: MrpRunDetailData
