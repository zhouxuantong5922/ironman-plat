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
    running_units: int = Field(default=0, description="后台同步中单元数")
    queued_units: int = Field(default=0, description="排队等待单元数")
    partial_units: int = Field(default=0, description="部分完成待续拉单元数")
    failed_units: int = Field(default=0, description="失败单元数")
    worker_heartbeat_at: str | None = Field(default=None, description="同步 Worker 最近心跳时间")
    worker_online: bool = Field(default=False, description="同步 Worker 是否在线")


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
    remote_total: int | None = None
    deleted_count: int = 0
    doc_count: int | None = None
    last_error: str | None = None
    created_at: str
    updated_at: str
    # 服务端统一差异口径与断点/调度/进度字段
    backfill_done: bool | None = None
    backfill_next_page: int | None = None
    auto_sync_enabled: bool | None = None
    interval_minutes: int | None = None
    next_run_at: str | None = None
    last_run_message: str | None = None
    live_supported: bool = True
    diff_state: str = "unknown"
    diff_rows: int | None = None
    sync_hint: str = ""
    recommended_mode: str = "none"
    current_slice_month: str | None = None
    slice_capable: bool = False
    slice_range_start: str | None = None
    slice_range_end: str | None = None
    sync_phase: str | None = None
    sync_started_at: str | None = None
    progress_pages: int | None = None
    progress_total_pages: int | None = None
    progress_rows: int | None = None
    eta_seconds: int | None = None
    # Table Sync Registry 元数据与治理统计
    sync_category: str = "master_data"
    upstream_anchor_table: str | None = None
    dependency_hint: str = ""
    reconcile_enabled: bool = False
    reconcile_purge_days_default: int = 7
    isolated_count: int = 0
    frozen_count: int = 0
    # [YS_SYNC_UPGRADE_V2] 实测接口增量分级与归属通道
    inc_tier: str = "A"
    inc_filter_mode: str = "pubts_simplevo"
    sync_channel: str = "fast"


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
    # [YS_SYNC_CONTROL_PLANE_V3]
    worker_channel_mode: str = Field(
        default="auto",
        description="Worker 调度通道模式（auto | fast | slow | paused）",
    )
    fast_channel_start_hour: int = Field(
        default=18, description="夜间加速同步开始小时（CST 0~23，支持跨午夜）"
    )
    fast_channel_end_hour: int = Field(
        default=8, description="夜间加速同步结束小时（CST 0~24，支持跨午夜）"
    )
    worker_poll_seconds: int = Field(default=30, description="Worker 轮询周期（秒）")
    # [YS_SYNC_V4_SETTINGS]
    freeze_grace_days: int = Field(
        default=7, description="单据进入终态后的冻结缓冲观察期（天，默认 7 天）"
    )
    daytime_qps_limit: int = Field(default=2, description="白天工作时段（08-18）慢速保鲜 QPS 上限")
    night_qps_limit: int = Field(default=5, description="夜间加速时段（18-08）同步 QPS 上限")
    night_reconcile_enabled: bool = Field(
        default=True, description="夜间加速时段自动执行活跃单据终态冻结与对账"
    )
    weekday_reconcile_window_days: int = Field(
        default=180,
        description="平日夜间对 >3 万行大表执行远端对称差集对账的滑动窗口天数（默认 180 天，周六晚全历史深扫）",
    )
    sync_time_scope_mode: str = Field(
        default="all",
        description="单据同步时间范围模式（all=全量历史 | since_year=指定年份及以后 | recent_months=滚动近N个月）",
    )
    sync_time_scope_value: int = Field(
        default=2026,
        description="时间范围参数（since_year 时为起始年份如 2026；recent_months 时为月数如 6/12）",
    )


class SyncSettingsUpdateRequest(SyncBaseModel):
    dev_open_api_enabled: bool | None = None
    sync_source: Literal["mock", "openapi"] | None = None
    qps_limit: int | None = Field(default=None, ge=1, le=10)
    max_pages_per_run: int | None = Field(default=None, ge=1, le=200)
    page_size: int | None = Field(default=None, ge=10, le=200)
    auto_notify_on_anomaly: bool | None = None
    auto_sync_enabled: bool | None = None
    default_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    worker_channel_mode: Literal["auto", "fast", "slow", "paused"] | None = None
    fast_channel_start_hour: int | None = Field(default=None, ge=0, le=23)
    fast_channel_end_hour: int | None = Field(default=None, ge=0, le=24)
    worker_poll_seconds: int | None = Field(default=None, ge=10, le=600)
    # [YS_SYNC_V4_SETTINGS_REQ]
    freeze_grace_days: int | None = Field(default=None, ge=0, le=90)
    daytime_qps_limit: int | None = Field(default=None, ge=1, le=10)
    night_qps_limit: int | None = Field(default=None, ge=1, le=10)
    night_reconcile_enabled: bool | None = None
    weekday_reconcile_window_days: int | None = Field(default=None, ge=15, le=730)
    sync_time_scope_mode: Literal["all", "since_year", "recent_months"] | None = None
    sync_time_scope_value: int | None = Field(default=None, ge=1, le=2100)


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
    domain_title: str = ""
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


class SyncAnomalyScanResponse(SyncBaseModel):
    scanned_rules: int
    active_anomalies: int
    newly_created: int
    still_in_progress: int = 0
    auto_resolved: int
    duration_ms: int
    scanned_at: str
    message: str


class SyncAnomalySummaryKpis(SyncBaseModel):
    total_count: int
    open_count: int
    in_progress_count: int
    resolved_count: int
    active_count: int
    high_active_count: int
    notified_active_count: int
    resolution_rate_pct: float
    notify_coverage_pct: float
    last_updated_at: str | None = None


class SyncAnomalyRoleProgress(SyncBaseModel):
    owner_role: str
    role_label: str
    total: int
    open: int
    in_progress: int
    resolved: int
    notified: int = 0
    resolution_rate_pct: float


class SyncAnomalyRuleProgress(SyncBaseModel):
    rule_code: str
    rule_label: str
    severity: str
    owner_role: str
    repair_guide: str
    raw_export_supported: bool = False
    total: int
    open: int
    in_progress: int
    resolved: int
    resolution_rate_pct: float


class SyncAnomalyOwnerProgress(SyncBaseModel):
    owner_name: str
    owner_role: str
    role_label: str
    total: int
    open: int
    in_progress: int
    resolved: int
    resolution_rate_pct: float


class SyncAnomalySummaryData(SyncBaseModel):
    kpis: SyncAnomalySummaryKpis
    by_role: list[SyncAnomalyRoleProgress] = Field(default_factory=list)
    by_rule: list[SyncAnomalyRuleProgress] = Field(default_factory=list)
    by_owner: list[SyncAnomalyOwnerProgress] = Field(default_factory=list)
    mrp_gate: dict[str, Any] | None = None


class SyncAnomalySummaryResponse(SyncBaseModel):
    data: SyncAnomalySummaryData


class SyncAnomalyUpdateRequest(SyncBaseModel):
    status: Literal["open", "in_progress", "resolved"] | None = None
    owner_role: str | None = None
    assignee_user_name: str | None = None
    mark_notified: bool | None = None


class SyncAnomalyBatchUpdateRequest(SyncBaseModel):
    ids: list[str] | None = None
    owner_role: str | None = None
    rule_code: str | None = None
    owner_name: str | None = None
    status: Literal["open", "in_progress", "resolved"] | None = None
    assignee_user_name: str | None = None
    mark_notified: bool = False


class SyncAnomalyBatchUpdateResponse(SyncBaseModel):
    updated_count: int
    updated_at: str
    message: str


class SyncAnomalyDispatchNoticeResponse(SyncBaseModel):
    matched_count: int
    matched_ids: list[str] = Field(default_factory=list)
    notice_text: str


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
    sync_status: str = "active"
    is_frozen: bool = False
    frozen_at: str | None = None
    last_reconciled_at: str | None = None
    biz_key: str | None = None
    anchor_key: str | None = None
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


class SyncDeletedRecordsPurgeRequest(SyncBaseModel):
    ids: list[str] | None = Field(default=None, description="指定要彻底删除的已软删记录 ID 列表")
    unit_key: str | None = Field(default=None, description="按业务单元清空所有已软删记录")
    purge_all: bool = Field(default=False, description="是否清空全库所有已软删记录")


class SyncDeletedRecordsPurgeResponse(SyncBaseModel):
    deleted_count: int
    message: str


class SyncDeletedRecordsPurgePreviewRequest(SyncBaseModel):
    ids: list[str] | None = Field(default=None, description="指定待物理删除的记录 ID 列表")
    unit_key: str | None = Field(default=None, description="按业务单元统计待物理删除记录")
    purge_all: bool = Field(default=False, description="是否统计全库待物理删除记录")
    min_age_days: int | None = Field(
        default=None,
        ge=0,
        le=365,
        description="可选：仅统计软删已满 N 天的记录（对账弹窗按天数物理清理预览）",
    )


class SyncDeletedRecordsPurgePreviewUnitItem(SyncBaseModel):
    unit_key: str
    domain_title: str
    total_rows: int
    orphan_rows: int = 0
    deleted_remote_rows: int = 0
    duplicate_rows: int = 0
    status_deleted_rows: int = 0


class SyncDeletedRecordsPurgePreviewResponse(SyncBaseModel):
    total_rows: int
    units: list[SyncDeletedRecordsPurgePreviewUnitItem] = Field(default_factory=list)
    warning_message: str


class SyncDeletedRecordsRestoreRequest(SyncBaseModel):
    ids: list[str] | None = Field(default=None, description="指定要恢复为正常有效的记录 ID 列表")
    unit_key: str | None = Field(default=None, description="按业务单元恢复全部已软删记录")
    restore_all: bool = Field(default=False, description="是否恢复全库全部已软删记录")


class SyncDeletedRecordsRestoreResponse(SyncBaseModel):
    restored_count: int
    affected_units: list[str] = Field(default_factory=list)
    message: str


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


class JoinExportOrderReconcileSummary(SyncBaseModel):
    unique_order_count: int = Field(default=0, description="主表去重单据/订单总数")
    matched_order_count: int = Field(default=0, description="已成功匹配关联数据的去重订单数")
    missing_order_count: int = Field(default=0, description="缺失关联数据（如无BOM）的去重订单数")
    missing_sample_orders: list[dict[str, Any]] = Field(
        default_factory=list,
        description="前 20 条缺失关联（无BOM）的主表订单摘要预览",
    )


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
    reconciliation: JoinExportOrderReconcileSummary | None = None


class JoinExportPreviewResponse(SyncBaseModel):
    data: JoinExportPreviewData


class JoinExportGeneratedFile(SyncBaseModel):
    file_key: str = Field(description="文件标识，如 part1 / part2 / reconcile")
    kind: Literal["volume", "reconcile"] = "volume"
    part: int | None = None
    filename: str
    from_row: int = 0
    to_row: int = 0
    row_count: int = 0
    size_bytes: int = 0


class JoinExportJobData(SyncBaseModel):
    job_id: str
    preset: JoinExportPresetKey
    preset_title: str
    status: Literal["running", "completed", "failed"]
    progress_pct: int = Field(default=0, ge=0, le=100)
    stage_label: str
    part_size: int
    column_count: int = 0
    left_count: int = 0
    matched_left_count: int = 0
    unmatched_left_count: int = 0
    total_rows: int = 0
    completed_parts: int = 0
    total_parts: int = 0
    generated_rows: int = 0
    files: list[JoinExportGeneratedFile] = Field(default_factory=list)
    reconciliation: JoinExportOrderReconcileSummary | None = None
    error: str | None = None
    created_at: str
    finished_at: str | None = None


class JoinExportJobResponse(SyncBaseModel):
    data: JoinExportJobData


class SyncTriggerRequest(SyncBaseModel):
    mode: Literal["incremental", "full", "range", "diff", "fast"] = "incremental"
    start_time: str | None = Field(default=None, alias="startTime")
    end_time: str | None = Field(default=None, alias="endTime")
    max_pages: int | None = Field(default=None, ge=1, le=200, alias="maxPages")
    slice_start_month: str | None = Field(
        default=None,
        alias="sliceStartMonth",
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="按月切片补采起始月份 YYYY-MM（仅切片表生效）",
    )
    slice_end_month: str | None = Field(
        default=None,
        alias="sliceEndMonth",
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="按月切片补采截止月份 YYYY-MM（仅切片表生效）",
    )
    background: bool = Field(
        default=False,
        description="是否以异步后台任务立即返回（避免大表同步阻塞浏览器 HTTP 连接）",
    )


class SyncTriggerResponse(SyncBaseModel):
    domain: str
    mode: str
    sync_strategy: str
    synced_pages: int
    fetched_rows: int
    upserted_rows: int
    has_more: bool = False
    local_total: int = 0
    remote_total: int | None = None
    batch_no: str
    status: str
    message: str


class SyncStopResponse(SyncBaseModel):
    domain: str
    stopped: bool
    message: str


class SyncConfirmBackfillResponse(SyncBaseModel):
    domain: str
    backfill_done: bool
    local_total: int
    remote_total: int | None = None
    cursor: str | None = None
    message: str


class SyncRegistryItem(SyncBaseModel):
    unit_key: str
    title: str = ""
    domain_group: str = ""
    sync_category: str
    upstream_anchor_table: str | None = None
    join_key_mapping: list[dict[str, Any]] = Field(default_factory=list)
    anchor_filter_enabled: bool = False
    freeze_condition: dict[str, Any] | None = None
    reconcile: dict[str, Any] = Field(default_factory=dict)
    display: dict[str, Any] = Field(default_factory=dict)


class SyncRegistryResponse(SyncBaseModel):
    data: list[SyncRegistryItem]
    total: int


class SyncReconcilePreviewRequest(SyncBaseModel):
    remote_verify: bool = Field(default=True, description="是否调用远端接口复核远端已删单")


class SyncReconcileSample(SyncBaseModel):
    id: str
    row_uid: str
    doc_id: str | None = None
    line_id: str | None = None
    doc_code: str | None = None
    material_code: str | None = None
    material_name: str | None = None
    project_code: str | None = None
    pubts: str | None = None
    biz_key: str | None = None
    anchor_key: str | None = None
    sync_status: str | None = None
    is_frozen: bool = False


class SyncReconcileCategory(SyncBaseModel):
    count: int
    samples: list[dict[str, Any]] = Field(default_factory=list)


class SyncReconcilePreviewData(SyncBaseModel):
    unit_key: str
    dry_run: bool = True
    generated_at: str
    total_active_rows: int
    would_freeze_count: int = 0
    would_freeze_samples: list[dict[str, Any]] = Field(default_factory=list)
    categories: dict[str, SyncReconcileCategory]
    upstream_anchor_keys: int = 0
    terminal_anchor_keys: int = 0
    remote_check: dict[str, Any] = Field(default_factory=dict)
    message: str


class SyncReconcilePreviewResponse(SyncBaseModel):
    data: SyncReconcilePreviewData


class SyncReconcileExecuteRequest(SyncBaseModel):
    mode: Literal["soft", "purge"] = "soft"
    categories: list[Literal["orphan", "deleted_remote", "duplicate"]] | None = None
    purge_days: int | None = Field(default=None, ge=0, le=3650)
    ids: list[str] | None = None
    remote_verify: bool = True


class SyncReconcileExecuteResponse(SyncBaseModel):
    unit_key: str
    action: str
    dry_run: bool = False
    frozen_count: int = 0
    category_counts: dict[str, int] = Field(default_factory=dict)
    affected_rows: int = 0
    purged_rows: int = 0
    would_freeze_count: int = 0
    remote_check: dict[str, Any] = Field(default_factory=dict)
    audit_id: str
    message: str


class SyncReconcileLogItem(SyncBaseModel):
    id: str
    unit_key: str
    action: str
    category_counts: dict[str, Any] = Field(default_factory=dict)
    affected_rows: int = 0
    purged_rows: int = 0
    sql_summary: str | None = None
    operator_id: str | None = None
    created_at: str | None = None


class SyncReconcileLogListResponse(SyncBaseModel):
    data: list[SyncReconcileLogItem]
    total: int


class SyncFastChannelTriggerResponse(SyncBaseModel):
    queued_units: list[str] = Field(default_factory=list)
    skipped_units: list[str] = Field(default_factory=list)
    total_queued: int = 0
    message: str


class SyncZombieCleanupResponse(SyncBaseModel):
    cleaned_watermarks: list[str] = Field(default_factory=list)
    cleaned_watermarks_count: int = 0
    cleaned_backfill_jobs_count: int = 0
    rate_limit_reset: bool = False
    active_advisory_locks: int = 0
    checked_at: str
    message: str


class SyncWorkerPauseResponse(SyncBaseModel):
    paused: bool
    worker_channel_mode: str
    cleaned_watermarks_count: int = 0
    active_advisory_locks: int = 0
    message: str


# [PROD_YS_MANUAL_IMPORT_V1]
class ProdImportConnRequest(SyncBaseModel):
    host: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password: str | None = None


class ProdImportStartRequest(ProdImportConnRequest):
    tables: list[str] | None = None
    clear_all_before_import: bool = True
    auto_refresh_wide_tables: bool = True


class LocalSyncClearRequest(SyncBaseModel):
    include_wide_tables: bool = Field(
        default=True,
        description="是否同时清空本地三大经营分析宽表（毛利/应收/项目毛利），便于重算前洁净验证",
    )


class LocalSyncClearResponse(SyncBaseModel):
    cleared: bool
    target_summary: str
    cleared_tables: list[str] = Field(default_factory=list)
    message: str


class WideTablesRefreshResponse(SyncBaseModel):
    ok: bool = True
    gross_margin_rows: int = 0
    receivables_rows: int = 0
    mrp_project_rows: int = 0
    duration_ms: int = 0
    refreshed_at: str
    message: str


class ProdImportTableMeta(SyncBaseModel):
    table_name: str
    label: str
    default_selected: bool = True


class ProdImportJobInfo(SyncBaseModel):
    status: str = "idle"
    current_table: str | None = None
    completed_tables: int = 0
    total_tables: int = 0
    total_rows: int = 0
    per_table_counts: dict[str, int] = Field(default_factory=dict)
    skipped_tables: list[str] = Field(default_factory=list)
    wide_tables_refresh: dict[str, Any] | None = None
    started_at: str | None = None
    finished_at: str | None = None
    elapsed_seconds: float = 0.0
    error_message: str | None = None
    last_triggered_by: str | None = None
    source_summary: str | None = None


class ProdImportStatusResponse(SyncBaseModel):
    allowed: bool
    block_reason: str | None = None
    password_configured: bool = False
    default_host: str
    default_port: int
    default_database: str
    default_username: str
    target_summary: str
    available_tables: list[ProdImportTableMeta] = Field(default_factory=list)
    job: ProdImportJobInfo


class ProdImportTestTableRow(SyncBaseModel):
    table_name: str
    label: str
    exists: bool
    row_count: int = 0


class ProdImportTestResponse(SyncBaseModel):
    ok: bool
    source_summary: str
    server_version: str = ""
    total_rows: int = 0
    tables: list[ProdImportTestTableRow] = Field(default_factory=list)
    message: str


class ProdImportStartResponse(SyncBaseModel):
    started: bool
    selected_tables: list[str] = Field(default_factory=list)
    source_summary: str | None = None
    message: str


# [YS_MIRROR_RECONCILE_V1_4_0] 异步对账任务 Schema
class SyncReconcileJobCreateRequest(SyncBaseModel):
    job_type: Literal["preview", "soft", "purge"] = "preview"
    remote_verify: bool = False
    categories: list[Literal["orphan", "deleted_remote", "duplicate"]] | None = None
    purge_days: int | None = Field(default=None, ge=0, le=365)
    ids: list[str] | None = None


class SyncBatchReconcileJobCreateRequest(SyncBaseModel):
    scope: Literal["diff_only", "all", "selected"] = Field(
        default="diff_only",
        description="批量对账范围：diff_only(仅差异/待清理表，白天推荐) | all(全库34业务表) | selected(指定unit_keys)",
    )
    unit_keys: list[str] | None = Field(default=None, description="当 scope=selected 或指定子集执行时的表编码列表")
    job_type: Literal["preview", "soft", "purge"] = Field(
        default="preview",
        description="preview(批量预演) | soft(批量软删隔离) | purge(一键软删并立即物理清理)",
    )
    remote_verify: bool = Field(
        default=True,
        description="是否调用远端 OpenAPI 复核远端已删单（按期凭证表自动受切片禁删护栏保护）",
    )
    purge_days: int = Field(default=0, ge=0, le=365, description="物理清理保留天数，默认 0 即刻物理清理")
    force_new: bool = Field(
        default=False,
        description="是否忽略正在运行中的同类型批量任务并强制新建；默认 False 自动复用在跑任务避免重复扫描",
    )
    resume_from_job_id: str | None = Field(
        default=None,
        description="断点续扫源任务 ID：传入后将自动继承该任务中已成功扫描的表，仅续扫剩余表或失败表",
    )


class SyncReconcileJobItem(SyncBaseModel):
    id: str
    unit_key: str
    job_type: Literal["preview", "soft", "purge"]
    status: Literal["queued", "running", "succeeded", "failed"]
    remote_verify: bool = False
    purge_days: int | None = None
    operator_id: str | None = None
    progress_pct: int = 0
    progress_stage: str | None = None
    result_payload: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class SyncReconcileJobResponse(SyncBaseModel):
    data: SyncReconcileJobItem


class SyncReconcileJobOptionalResponse(SyncBaseModel):
    data: SyncReconcileJobItem | None = None


class SyncReconcileJobListResponse(SyncBaseModel):
    data: list[SyncReconcileJobItem]
    total: int
