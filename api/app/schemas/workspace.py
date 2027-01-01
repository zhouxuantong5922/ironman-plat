"""企业统一工作台（个人首页聚合 + 项目“文+数”联邦一页通）Pydantic v2 契约。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class WorkspaceAlertItem(BaseModel):
    key: str
    severity: str = Field(description="info | warning | high | critical")
    title: str
    detail: str
    count: int = 0
    route_path: str


class WorkspaceDmsApprovalTodo(BaseModel):
    id: str
    req_no: str
    action_type: str
    title: str
    status: str
    stage_label: str
    project_code: str | None = None
    project_name: str | None = None
    applicant_name: str
    proposed_version: str
    assigned_to_me: bool = False
    created_at: str
    route_path: str = "/assets/nas"


class WorkspaceAnomalyTodo(BaseModel):
    id: str
    source: str = Field(description="ys_anomaly | bom_audit")
    rule_code: str
    severity: str
    title: str
    project_code: str | None = None
    doc_code: str | None = None
    owner_role: str | None = None
    owner_name: str | None = None
    status: str
    detected_at: str | None = None
    route_path: str


class WorkspaceDraftTodo(BaseModel):
    run_id: str
    employee_code: str
    employee_name: str
    department: str
    draft_action_type: str | None = None
    output_summary: str
    created_at: str
    route_path: str = "/digital-employees"


class WorkspaceMorningBriefing(BaseModel):
    run_id: str
    employee_code: str
    employee_name: str
    department: str
    trigger_type: str
    output_summary: str
    structured_highlights: list[str] = Field(default_factory=list)
    created_at: str
    route_path: str = "/digital-employees"


class WorkspaceHomeCounts(BaseModel):
    dms_approvals: int = 0
    anomalies: int = 0
    pending_drafts: int = 0
    total_todos: int = 0
    morning_briefings: int = 0


class WorkspaceHomeResponse(BaseModel):
    user_id: str
    user_name: str
    dept_name: str | None = None
    effective_roles: list[str] = Field(default_factory=list)
    can_view_sensitive_cost: bool = False
    can_view_receivables: bool = False
    generated_at: str
    counts: WorkspaceHomeCounts
    alerts: list[WorkspaceAlertItem] = Field(default_factory=list)
    dms_approvals: list[WorkspaceDmsApprovalTodo] = Field(default_factory=list)
    anomalies: list[WorkspaceAnomalyTodo] = Field(default_factory=list)
    pending_drafts: list[WorkspaceDraftTodo] = Field(default_factory=list)
    morning_briefings: list[WorkspaceMorningBriefing] = Field(default_factory=list)


class FederatedMarginSection(BaseModel):
    order_count: int = 0
    line_count: int = 0
    order_excl_tax_amt: float | None = None
    realized_excl_tax_amt: float | None = None
    dyn_mrp_mat_cost: float | None = None
    idle_risk_cost: float | None = None
    gross_margin_pct: float | None = None
    delivery_progress_pct: float | None = None
    has_bom: bool | None = None
    latest_order_date: str | None = None
    cost_masked: bool = False
    mask_reason: str | None = None


class FederatedReceivablesSection(BaseModel):
    ledger_count: int = 0
    unpaid_total_amt: float | None = None
    overdue_count: int = 0
    overdue_unpaid_amt: float | None = None
    max_overdue_days: int = 0
    disputed_count: int = 0
    ar_masked: bool = False
    mask_reason: str | None = None


class FederatedAnomalyEntry(BaseModel):
    id: str
    source: str
    rule_code: str
    severity: str
    title: str
    doc_code: str | None = None
    owner_name: str | None = None
    status: str


class FederatedBomSection(BaseModel):
    open_bom_issues: int = 0
    open_ys_anomalies: int = 0
    items: list[FederatedAnomalyEntry] = Field(default_factory=list)


class FederatedDmsDocRef(BaseModel):
    id: str
    doc_code: str
    title: str
    current_version: str
    file_name: str
    is_protected_source: bool = False


class FederatedDmsChecklistItem(BaseModel):
    rule_code: str
    name: str
    project_subdir: str
    is_required: bool
    satisfied: bool
    matched_count: int
    min_count: int
    matched_docs: list[FederatedDmsDocRef] = Field(default_factory=list)


class FederatedDmsCompletenessSection(BaseModel):
    required_total: int = 0
    required_met: int = 0
    optional_total: int = 0
    optional_met: int = 0
    completion_rate: int = 0
    is_complete: bool = False
    items: list[FederatedDmsChecklistItem] = Field(default_factory=list)
    source_download_blocked: bool = True


class ProjectFederatedResponse(BaseModel):
    project_code: str
    project_name: str
    customer_name: str | None = None
    business_line: str | None = None
    found_in_erp: bool = False
    found_in_dms: bool = False
    generated_at: str
    margin: FederatedMarginSection
    receivables: FederatedReceivablesSection
    bom_and_anomalies: FederatedBomSection
    dms_completeness: FederatedDmsCompletenessSection
    extra: dict[str, Any] = Field(default_factory=dict)


class CopilotTableBlock(BaseModel):
    key: str
    title: str
    route_path: str
    summary_kpis: list[dict[str, str]] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class CopilotAskRequest(BaseModel):
    question: str = Field(default="", max_length=2000)
    action: str = Field(
        default="ask",
        pattern="^(ask|project_federated|margin_attribution|dms_completeness|bom_check|material_lookup)$",
    )
    pathname: str = Field(default="/", max_length=256)
    domain_title: str | None = Field(default=None, max_length=128)
    project_code: str | None = Field(default=None, max_length=64)
    material_code: str | None = Field(default=None, max_length=128)


class CopilotAskResponse(BaseModel):
    answer: str
    action: str
    resolved_project_code: str | None = None
    tools_used: list[str] = Field(default_factory=list)
    tables: list[CopilotTableBlock] = Field(default_factory=list)
    suggested_links: list[dict[str, str]] = Field(default_factory=list)
    latency_ms: int = 0

