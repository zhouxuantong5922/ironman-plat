from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AgingBucketKey = Literal["not_due", "1_30", "31_90", "91_180", "over_180"]
ActionType = Literal["remind", "promise", "dispute", "note", "escalate"]
SortByField = Literal["unpaid_amt", "overdue_days", "due_date", "remind_count"]
SortOrder = Literal["asc", "desc"]


class ReceivablesBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ReceivablesKpis(ReceivablesBaseModel):
    total_count: int = Field(description="应收台账总笔数")
    contract_amt: float = Field(description="合同总额 (CNY)")
    invoiced_amt: float = Field(description="已开票总额 (CNY)")
    received_amt: float = Field(description="已回款总额 (CNY)")
    unpaid_amt: float = Field(description="应收未收总额 (CNY)")
    overdue_count: int = Field(description="逾期笔数 (overdue_days > 0)")
    overdue_unpaid_amt: float = Field(description="逾期应收未收总额 (CNY)")
    warranty_count: int = Field(description="质保金笔数 (is_warranty = true)")
    warranty_unpaid_amt: float = Field(description="质保金应收额 (CNY)")
    disputed_count: int = Field(description="争议款笔数 (is_disputed = true)")
    disputed_unpaid_amt: float = Field(description="争议款应收额 (CNY)")


class ReceivablesAgingBucket(ReceivablesBaseModel):
    bucket: AgingBucketKey
    label: str
    count: int
    unpaid_amt: float


class ReceivablesGroupBucket(ReceivablesBaseModel):
    key: str
    label: str
    count: int
    unpaid_amt: float
    overdue_unpaid_amt: float


class ReceivablesTopCustomer(ReceivablesBaseModel):
    customer_code: str | None = None
    customer_name: str
    overdue_count: int
    max_overdue_days: int
    unpaid_amt: float
    overdue_unpaid_amt: float


class ReceivablesOverviewData(ReceivablesBaseModel):
    kpis: ReceivablesKpis
    aging_buckets: list[ReceivablesAgingBucket]
    by_risk_pool: list[ReceivablesGroupBucket]
    by_sales_dept: list[ReceivablesGroupBucket]
    top_overdue_customers: list[ReceivablesTopCustomer]


class ReceivablesOverviewResponse(ReceivablesBaseModel):
    data: ReceivablesOverviewData


class ReceivablesFilterOptions(ReceivablesBaseModel):
    sales_depts: list[str]
    sales_persons: list[str]
    risk_pools: list[str]
    stage_labels: list[str]


class ReceivablesFilterOptionsResponse(ReceivablesBaseModel):
    data: ReceivablesFilterOptions


class ReceivablesPageMeta(ReceivablesBaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class ReceivablesLedgerItem(ReceivablesBaseModel):
    id: str
    ar_doc_code: str
    order_no: str | None = None
    invoice_no: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    customer_code: str | None = None
    customer_name: str
    customer_contact: str | None = None
    customer_phone: str | None = None
    customer_email: str | None = None
    sales_dept: str | None = None
    sales_person: str | None = None
    assignee_user_id: str | None = None
    stage_label: str | None = None
    due_date: str
    overdue_days: int
    contract_amt: float
    invoiced_amt: float
    received_amt: float
    unpaid_amt: float
    risk_pool: str
    is_warranty: bool
    is_disputed: bool
    promised_date: str | None = None
    remind_count: int
    last_reminded_at: str | None = None
    updated_at: str


class ReceivablesLedgerPageResponse(ReceivablesBaseModel):
    data: list[ReceivablesLedgerItem]
    meta: ReceivablesPageMeta


class ReceivablesActionItem(ReceivablesBaseModel):
    id: str
    ledger_id: str
    ar_doc_code: str
    action_type: str
    promised_date: str | None = None
    note: str | None = None
    operator_id: str | None = None
    operator_name: str | None = None
    created_at: str


class ReceivablesLedgerDetailData(ReceivablesBaseModel):
    ledger: ReceivablesLedgerItem
    actions: list[ReceivablesActionItem]


class ReceivablesLedgerDetailResponse(ReceivablesBaseModel):
    data: ReceivablesLedgerDetailData


class ReceivablesChannelTemplate(ReceivablesBaseModel):
    channel: Literal["dingtalk", "email", "wechat"]
    title: str
    content: str


class ReceivablesRemindTemplateData(ReceivablesBaseModel):
    ledger_id: str
    ar_doc_code: str
    customer_name: str
    overdue_days: int
    unpaid_amt: float
    templates: list[ReceivablesChannelTemplate]


class ReceivablesRemindTemplateResponse(ReceivablesBaseModel):
    data: ReceivablesRemindTemplateData


class ReceivablesActionCreateRequest(ReceivablesBaseModel):
    action_type: ActionType = Field(description="跟进动作类型")
    promised_date: str | None = Field(
        default=None,
        max_length=16,
        description="客户承诺回款日期 (YYYY-MM-DD)",
    )
    note: str | None = Field(default=None, max_length=2000, description="催收跟进备注")


class ReceivablesActionCreateData(ReceivablesBaseModel):
    action: ReceivablesActionItem
    ledger: ReceivablesLedgerItem


class ReceivablesActionCreateResponse(ReceivablesBaseModel):
    data: ReceivablesActionCreateData


class ReceivablesFlagsUpdateRequest(ReceivablesBaseModel):
    is_warranty: bool | None = None
    is_disputed: bool | None = None
    risk_pool: str | None = Field(default=None, min_length=1, max_length=32)
    promised_date: str | None = Field(default=None, max_length=16)
    assignee_user_id: str | None = Field(default=None, max_length=64)
    note: str | None = Field(
        default=None,
        max_length=2000,
        description="可选变更备注，传入时自动写入一条 cockpit_ar_actions 留痕",
    )


class ReceivablesFlagsUpdateData(ReceivablesBaseModel):
    ledger: ReceivablesLedgerItem
    action: ReceivablesActionItem | None = None


class ReceivablesFlagsUpdateResponse(ReceivablesBaseModel):
    data: ReceivablesFlagsUpdateData


class ReceivablesRefreshData(ReceivablesBaseModel):
    source: str = "ys_mirror"
    scanned_ar_lines: int = 0
    deduped_ar_items: int = 0
    upserted_rows: int = 0
    removed_rows: int = 0
    total_unpaid_amt: float = 0.0
    abnormal_due_count: int = 0
    duration_ms: int = 0
    refreshed_at: str


class ReceivablesRefreshResponse(ReceivablesBaseModel):
    data: ReceivablesRefreshData
