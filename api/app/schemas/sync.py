from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SyncBaseModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class SyncStatusSummary(SyncBaseModel):
    watermarks_count: int = Field(description="水位线配置总数")
    unit_configs_count: int = Field(description="同步单元配置总数")
    anomalies_count: int = Field(description="异常台账总数")
    open_anomalies_count: int = Field(description="未解决异常数")
    backfill_jobs_count: int = Field(description="历史回补任务总数")
    logs_count: int = Field(description="同步流水日志总数")
    records_count: int = Field(description="标准化单据镜像总行数")
    org_members_count: int = Field(description="组织成员映射总数")
    contracts_count: int = Field(description="旧版销售合同镜像行数")
    purchase_orders_count: int = Field(description="旧版采购订单镜像行数")
    cost_ledgers_count: int = Field(description="旧版成本台账镜像行数")


class SyncStatusResponse(SyncBaseModel):
    enabled: bool = Field(description="环境变量级同步开关 YS_SYNC_ENABLED")
    mode: str = Field(description="当前同步模式 mock | live")
    qps_limit: int = Field(description="环境变量 QPS 限流上限")
    max_pages: int = Field(description="环境变量单次最大页数保护")
    node_env: str = Field(description="当前运行环境 NODE_ENV")
    credentials_configured: bool = Field(description="是否已配置 YS OpenAPI 凭证")
    guard_message: str = Field(description="当前熔断守卫状态说明")
    summary: SyncStatusSummary


class SyncWatermarkItem(SyncBaseModel):
    id: str
    domain: str
    domain_title: str
    sync_mode: str
    cursor: str | None = None
    last_synced_at: str | None = None
    status: str
    record_count: int
    last_error: str | None = None
    created_at: str
    updated_at: str


class SyncWatermarkListResponse(SyncBaseModel):
    data: list[SyncWatermarkItem]
    total: int


class SyncUnitConfigItem(SyncBaseModel):
    id: str
    auto_sync_enabled: bool
    interval_minutes: int
    backfill_next_page: int
    backfill_done: bool
    backfill_started_at: str | None = None
    remote_total: int | None = None
    visible_columns: str | None = None
    extra_params: str | None = None
    last_run_message: str | None = None
    last_run_at: str | None = None
    next_run_at: str | None = None
    updated_at: str


class SyncUnitConfigListResponse(SyncBaseModel):
    data: list[SyncUnitConfigItem]
    total: int


class SyncUnitConfigUpdateRequest(SyncBaseModel):
    auto_sync_enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    backfill_next_page: int | None = Field(default=None, ge=1, le=100000)
    backfill_done: bool | None = None
    visible_columns: str | None = None
    extra_params: str | None = None


class SyncUnitConfigResponse(SyncBaseModel):
    data: SyncUnitConfigItem


class SyncSettingsItem(SyncBaseModel):
    id: str
    dev_open_api_enabled: bool
    sync_source: str
    qps_limit: int
    max_pages_per_run: int
    page_size: int
    auto_notify_on_anomaly: bool
    auto_sync_enabled: bool
    default_interval_minutes: int
    updated_by: str | None = None
    updated_at: str
    env_sync_enabled: bool = Field(description="环境变量硬熔断开关（只读展示，优先级高于库表）")
    env_sync_mode: str = Field(description="环境变量同步模式（mock | live）")


class SyncSettingsUpdateRequest(SyncBaseModel):
    dev_open_api_enabled: bool | None = None
    sync_source: Literal["mock", "openapi"] | None = None
    qps_limit: int | None = Field(default=None, ge=1, le=10)
    max_pages_per_run: int | None = Field(default=None, ge=1, le=200)
    page_size: int | None = Field(default=None, ge=10, le=200)
    auto_notify_on_anomaly: bool | None = None
    auto_sync_enabled: bool | None = None
    default_interval_minutes: int | None = Field(default=None, ge=5, le=10080)


class SyncSettingsResponse(SyncBaseModel):
    data: SyncSettingsItem


class PageMeta(SyncBaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int


class SyncLogItem(SyncBaseModel):
    id: str
    batch_no: str
    domain: str
    mode: str
    idempotency_key: str
    record_count: int
    duration_ms: int
    status: str
    message: str | None = None
    operator_id: str | None = None
    created_at: str


class SyncLogPageResponse(SyncBaseModel):
    data: list[SyncLogItem]
    meta: PageMeta


class SyncAnomalyItem(SyncBaseModel):
    id: str
    fingerprint: str
    rule_code: str
    severity: str
    domain_group: str
    unit_key: str
    unit_title: str
    doc_code: str | None = None
    project_code: str | None = None
    title: str
    detail: str
    upstream_impact: str
    downstream_impact: str
    owner_role: str
    owner_name: str | None = None
    assignee_user_id: str | None = None
    assignee_user_name: str | None = None
    notification_status: str
    notified_at: str | None = None
    status: str
    detected_at: str
    updated_at: str


class SyncAnomalyPageResponse(SyncBaseModel):
    data: list[SyncAnomalyItem]
    meta: PageMeta


class SyncAnomalyResolveResponse(SyncBaseModel):
    data: SyncAnomalyItem


class SyncBackfillJobItem(SyncBaseModel):
    id: str
    status: str
    mode: str
    scope: str
    round: int
    pages_per_cycle: int
    current_unit_key: str | None = None
    current_unit_title: str | None = None
    total_fetched: int
    total_inserted: int
    total_updated: int
    total_skipped_rows: int
    message: str
    snapshot_json: str
    heartbeat_at: str
    started_at: str
    finished_at: str | None = None
    updated_at: str


class SyncBackfillJobListResponse(SyncBaseModel):
    data: list[SyncBackfillJobItem]
    total: int


class SyncBackfillStartRequest(SyncBaseModel):
    unit_key: str = Field(..., min_length=1, max_length=64, description="要回补的同步单元编码")
    start_time: str | None = Field(default=None, description="回补起始日期/时间 (YYYY-MM-DD)")
    end_time: str | None = Field(default=None, description="回补截止日期/时间 (YYYY-MM-DD)")
    pages_per_cycle: int = Field(default=5, ge=1, le=50)
    mode: Literal["single_pass", "until_all_done"] = Field(default="single_pass")
    scope: str = Field(default="unit", max_length=32)


class SyncBackfillJobResponse(SyncBaseModel):
    data: SyncBackfillJobItem


class SyncRecordItem(SyncBaseModel):
    id: str
    domain_group: str
    unit_key: str
    row_uid: str
    doc_id: str | None = None
    line_id: str | None = None
    doc_code: str
    doc_date: str | None = None
    pubts: str | None = None
    status: str | None = None
    org_name: str | None = None
    partner_name: str | None = None
    project_code: str | None = None
    owner_name: str | None = None
    material_code: str | None = None
    material_name: str | None = None
    qty: float
    amount: float
    is_mock: bool
    raw_payload: str | None = None
    synced_at: str


class SyncRecordPageResponse(SyncBaseModel):
    data: list[SyncRecordItem]
    meta: PageMeta


class SyncOrgMemberItem(SyncBaseModel):
    id: str
    ys_member_key: str
    staff_code: str | None = None
    name: str
    dept_name: str | None = None
    org_name: str | None = None
    email: str | None = None
    mobile: str | None = None
    ys_role_names: str | None = None
    business_role: str
    nocobase_user_id: str | None = None
    nocobase_user_name: str | None = None
    notify_enabled: bool
    is_mock: bool
    synced_at: str


class SyncOrgMemberPageResponse(SyncBaseModel):
    data: list[SyncOrgMemberItem]
    meta: PageMeta


class SyncTopologyNode(SyncBaseModel):
    unit_key: str
    title: str
    domain_group: str
    local_rows: int
    remote_total: int | None = None
    status: str
    sync_mode: str
    auto_sync_enabled: bool
    backfill_done: bool
    open_anomalies: int
    open_sync_errors: int
    open_data_health_issues: int
    last_synced_at: str | None = None


class SyncTopologyEdge(SyncBaseModel):
    id: str
    source: str
    target: str
    kind: Literal["explicit", "ambiguous", "engineering"]
    label: str
    join_fields: str


class SyncTopologyDomainSummary(SyncBaseModel):
    key: str
    label: str
    unit_count: int
    local_rows: int
    open_anomalies: int


class SyncTopologyResponse(SyncBaseModel):
    data: dict[str, Any]
    domains: list[SyncTopologyDomainSummary]
    nodes: list[SyncTopologyNode]
    edges: list[SyncTopologyEdge]


JoinExportPresetKey = Literal[
    "sales_order_bom",
    "sales_order_project_cost",
    "purchase_order_vendor_cost",
    "production_order_bom",
]


class JoinExportPresetMeta(SyncBaseModel):
    key: JoinExportPresetKey
    title: str
    left_unit: str
    right_units: list[str]
    join_rule: str
    description: str
    column_count: int
    default_part_size: int


class JoinExportPresetsResponse(SyncBaseModel):
    data: list[JoinExportPresetMeta]


class JoinExportPreviewRequest(SyncBaseModel):
    preset: JoinExportPresetKey = "sales_order_bom"
    date_from: str | None = Field(default=None, alias="dateFrom")
    date_to: str | None = Field(default=None, alias="dateTo")
    project_code: str | None = Field(default=None, alias="projectCode")
    search: str | None = None
    join_mode: Literal["left", "inner"] = Field(default="left", alias="joinMode")
    part_size: int = Field(default=45000, ge=100, le=50000, alias="partSize")


class JoinExportPartRange(SyncBaseModel):
    part: int
    from_row: int
    to_row: int
    row_count: int


class JoinExportPreviewData(SyncBaseModel):
    preset: JoinExportPresetKey
    column_count: int
    left_count: int
    matched_left_count: int
    unmatched_left_count: int
    total_rows: int
    part_size: int
    total_pages: int
    total_parts: int
    parts: list[JoinExportPartRange]


class JoinExportPreviewResponse(SyncBaseModel):
    data: JoinExportPreviewData


class SyncTriggerRequest(SyncBaseModel):
    mode: Literal["incremental", "full", "range"] = "incremental"
    start_time: str | None = Field(default=None, alias="startTime")
    end_time: str | None = Field(default=None, alias="endTime")
    max_pages: int | None = Field(default=None, ge=1, le=50, alias="maxPages")


class SyncTriggerResponse(SyncBaseModel):
    domain: str
    mode: str
    sync_strategy: str
    synced_pages: int
    fetched_rows: int
    upserted_rows: int
    batch_no: str
    status: str
    message: str
