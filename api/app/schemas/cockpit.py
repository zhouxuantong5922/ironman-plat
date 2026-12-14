from pydantic import BaseModel, ConfigDict, Field


class CockpitSyncSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    effectiveMode: str = Field(description="当前同步运行模式 (mock | live)")
    syncEnabled: bool = Field(description="定时同步开关状态")
    contracts: int = Field(description="已同步销售订单/合同记录数")
    purchaseOrders: int = Field(description="已同步采购订单记录数")
    costLedgers: int = Field(description="已同步材料出库与费用成本核算条数")
    totalMirrorRecords: int = Field(description="YS 镜像台账累计总条数")


class CockpitGrossMarginSnapshot(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    orderCount: int = Field(description="毛利宽表覆盖订单数")
    lineCount: int = Field(description="毛利宽表订单明细行数")
    orderExclTaxAmt: float = Field(description="累计合同不含税总额 (CNY)")
    realizedExclTaxAmt: float = Field(description="累计已确认不含税收入 (CNY)")
    t0GmPct: float | None = Field(default=None, description="T0 接单预估综合毛利率 (%)")
    t2ActualGmPct: float | None = Field(default=None, description="T2 财务实际综合毛利率 (%)")
    missingCostCount: int = Field(description="待补成本基准行数")


class CockpitReceivablesSnapshot(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ledgerCount: int = Field(description="应收跟踪台账笔数")
    unpaidTotalAmt: float = Field(description="未核销应收余额合计 (CNY)")
    overdueUnpaidAmt: float = Field(description="逾期未回款金额合计 (CNY)")
    overdueCount: int = Field(description="逾期应收笔数")


class CockpitSummaryData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sync: CockpitSyncSummary
    grossMargin: CockpitGrossMarginSnapshot
    receivables: CockpitReceivablesSnapshot


class CockpitSummaryResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    data: CockpitSummaryData
