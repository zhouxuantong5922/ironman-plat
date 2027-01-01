"""数字员工运行时（档案配置、1对N独立计划、运行总开关、试跑触发、执行历史与草稿三态审批闭环）Pydantic v2 契约。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CapabilityLevel = Literal["L1", "L2", "L3", "L4"]
ModelPolicy = Literal["local_only", "masked_cloud", "auto"]
RunTriggerType = Literal["manual", "schedule", "event", "copilot"]
PlanTriggerMode = Literal["cron", "event", "manual"]
RunStatus = Literal[
    "running",
    "completed",
    "failed",
    "draft_pending_review",
    "approved",
    "approved_with_edit",
    "rejected",
]
ReviewDecisionInput = Literal[
    "approve",
    "reject",
    "approved",
    "approved_with_edit",
    "rejected",
]
ReviewFeedbackTag = Literal[
    "threshold_too_sensitive",
    "data_mismatch",
    "missing_item",
    "tone_format",
    "hallucination",
    "other",
]
DispatchStatus = Literal[
    "not_required",
    "pending",
    "dispatched",
    "failed",
    "skipped_disabled",
]


class ToolCatalogOption(BaseModel):
    name: str
    title: str
    description: str
    category: str
    data_zone: str


class EmployeeQuality7dStats(BaseModel):
    total_reviewed: int = 0
    approved_count: int = 0
    edited_count: int = 0
    rejected_count: int = 0
    approved_rate: float = 0.0
    edited_rate: float = 0.0
    rejected_rate: float = 0.0
    top_reject_tags: list[str] = Field(default_factory=list)


class EmployeePlanItem(BaseModel):
    id: str
    employee_code: str
    plan_key: str
    plan_name: str
    workflow_key: str
    trigger_mode: PlanTriggerMode = "cron"
    schedule_cron: str | None = None
    timezone: str = "Asia/Shanghai"
    skip_weekends: bool = True
    params_json: dict[str, Any] = Field(default_factory=dict)
    delivery_policy_json: dict[str, Any] = Field(default_factory=dict)
    steps_json: list[dict[str, Any]] = Field(default_factory=list)
    is_enabled: bool = True
    last_run_at: str | None = None
    last_run_status: str | None = None
    consecutive_failures: int = 0
    paused_reason: str | None = None
    created_at: str
    updated_at: str


class EmployeePlanListResponse(BaseModel):
    items: list[EmployeePlanItem]


class EmployeePlanCreateRequest(BaseModel):
    plan_key: str | None = Field(default=None, max_length=64)
    plan_name: str = Field(..., min_length=1, max_length=128)
    workflow_key: str = Field(..., min_length=1, max_length=64)
    trigger_mode: PlanTriggerMode = "cron"
    schedule_cron: str | None = Field(default=None, max_length=64)
    timezone: str = Field(default="Asia/Shanghai", max_length=32)
    skip_weekends: bool = True
    params_json: dict[str, Any] = Field(default_factory=dict)
    delivery_policy_json: dict[str, Any] = Field(default_factory=dict)
    steps_json: list[dict[str, Any]] = Field(default_factory=list)
    is_enabled: bool = True


class EmployeePlanUpdateRequest(BaseModel):
    plan_name: str | None = Field(default=None, min_length=1, max_length=128)
    workflow_key: str | None = Field(default=None, min_length=1, max_length=64)
    trigger_mode: PlanTriggerMode | None = None
    schedule_cron: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=32)
    skip_weekends: bool | None = None
    params_json: dict[str, Any] | None = None
    delivery_policy_json: dict[str, Any] | None = None
    is_enabled: bool | None = None


class EmployeePlanRunRequest(BaseModel):
    project_code: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=4000)
    force_draft: bool = False
    params_override: dict[str, Any] | None = None


class RuntimeSwitchesResponse(BaseModel):
    ai_scheduler_enabled: bool = False
    ai_dingtalk_dispatch_enabled: bool = False
    updated_by: str = "system"
    updated_at: str = ""


class RuntimeSwitchesUpdateRequest(BaseModel):
    ai_scheduler_enabled: bool | None = None
    ai_dingtalk_dispatch_enabled: bool | None = None


class DigitalEmployeeItem(BaseModel):
    id: str
    code: str
    name: str
    department: str
    report_to: str
    current_level: CapabilityLevel
    target_level: CapabilityLevel
    service_user_id: str | None = None
    skill_markdown: str
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_kbs: list[str] = Field(default_factory=list)
    model_policy: ModelPolicy = "local_only"
    schedule_cron: str | None = None
    is_enabled: bool = True
    max_steps: int = 6
    max_tokens: int = 4096
    related_route: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    has_deterministic_workflow: bool = False
    pending_drafts_count: int = 0
    total_runs_count: int = 0
    last_run_status: str | None = None
    last_run_at: str | None = None
    plans: list[EmployeePlanItem] = Field(default_factory=list)
    quality_7d: EmployeeQuality7dStats = Field(default_factory=EmployeeQuality7dStats)
    active_revision_no: int = 1
    few_shot_examples: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    updated_at: str


class DigitalEmployeeListResponse(BaseModel):
    items: list[DigitalEmployeeItem]
    available_tools: list[ToolCatalogOption]


class DigitalEmployeeUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    department: str | None = Field(default=None, min_length=1, max_length=128)
    report_to: str | None = Field(default=None, max_length=128)
    current_level: CapabilityLevel | None = None
    target_level: CapabilityLevel | None = None
    skill_markdown: str | None = None
    allowed_tools: list[str] | None = None
    allowed_kbs: list[str] | None = None
    model_policy: ModelPolicy | None = None
    schedule_cron: str | None = Field(default=None, max_length=64)
    is_enabled: bool | None = None
    max_steps: int | None = Field(default=None, ge=1, le=30)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    change_note: str | None = Field(default=None, max_length=500)


class DigitalEmployeeRunRequest(BaseModel):
    trigger_type: RunTriggerType = "manual"
    plan_id: str | None = Field(default=None, max_length=64)
    workflow_key: str | None = Field(default=None, max_length=64)
    project_code: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=4000)
    min_overdue_days: int = Field(default=1, ge=1, le=3650)
    params_override: dict[str, Any] = Field(default_factory=dict)
    force_draft: bool = Field(
        default=False,
        description="试跑演示开关：即使当前库中无异常/逾期记录，也生成一条示例待确认草稿以验收审批闭环",
    )


class AgentRunItem(BaseModel):
    id: str
    employee_code: str
    employee_name: str
    department: str
    plan_id: str | None = None
    plan_name: str | None = None
    trigger_type: str
    triggered_by_user_id: str | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    status: RunStatus
    output_summary: str | None = None
    structured_output: dict[str, Any] = Field(default_factory=dict)
    draft_action_type: str | None = None
    draft_payload: dict[str, Any] | None = None
    edited_draft_payload: dict[str, Any] | None = None
    review_decision: str | None = None
    review_feedback_tag: str | None = None
    review_comment: str | None = None
    reviewed_by_user_id: str | None = None
    reviewed_at: str | None = None
    dispatch_status: DispatchStatus = "not_required"
    dispatched_at: str | None = None
    dispatch_receipt: dict[str, Any] = Field(default_factory=dict)
    token_usage: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    duration_ms: int = 0
    created_at: str
    updated_at: str


class AgentRunListResponse(BaseModel):
    items: list[AgentRunItem]
    total: int


class AgentRunReviewRequest(BaseModel):
    decision: ReviewDecisionInput
    comment: str | None = Field(default=None, max_length=1000)
    feedback_tag: ReviewFeedbackTag | None = None
    edited_draft_payload: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Phase A3：版本管理、Few-Shot 范例沉淀、诊断、影子 A/B 与黄金回归评测契约
# ---------------------------------------------------------------------------


class EmployeeRevisionItem(BaseModel):
    id: str
    employee_code: str
    version_no: int
    skill_markdown: str
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_kbs: list[str] = Field(default_factory=list)
    model_policy: ModelPolicy = "local_only"
    default_provider_key: str | None = None
    few_shot_examples: list[dict[str, Any]] = Field(default_factory=list)
    plan_steps_snapshot: dict[str, Any] = Field(default_factory=dict)
    change_note: str = ""
    created_by_user_id: str | None = None
    created_at: str


class EmployeeRevisionListResponse(BaseModel):
    active_revision_no: int
    items: list[EmployeeRevisionItem]


class PromoteFewShotRequest(BaseModel):
    title: str | None = Field(default=None, max_length=160)


class PromoteFewShotResponse(BaseModel):
    employee_code: str
    example: dict[str, Any]
    total_examples: int
    active_revision_no: int
    idempotent_updated: bool = False


class TuningRecommendation(BaseModel):
    level: Literal["info", "warn", "action"]
    code: str
    title: str
    detail: str


class EmployeeDiagnosticsResponse(BaseModel):
    employee_code: str
    days: int
    total_runs: int = 0
    total_reviewed: int = 0
    approved_count: int = 0
    edited_count: int = 0
    rejected_count: int = 0
    approved_rate: float = 0.0
    edited_rate: float = 0.0
    rejected_rate: float = 0.0
    avg_duration_ms: int = 0
    feedback_tag_counts: dict[str, int] = Field(default_factory=dict)
    recommendations: list[TuningRecommendation] = Field(default_factory=list)


class ShadowAbRequest(BaseModel):
    plan_id: str | None = Field(default=None, max_length=64)
    workflow_key: str | None = Field(default=None, max_length=64)
    project_code: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=4000)
    force_draft: bool = True
    baseline_params_override: dict[str, Any] = Field(default_factory=dict)
    candidate_skill_markdown: str | None = None
    candidate_params_override: dict[str, Any] = Field(default_factory=dict)
    candidate_model_policy: ModelPolicy | None = None
    candidate_provider_key: str | None = Field(default=None, max_length=64)


class EvalCaseItem(BaseModel):
    id: str
    employee_code: str
    case_key: str
    title: str
    workflow_key: str
    input_payload: dict[str, Any] = Field(default_factory=dict)
    expected_assertions: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True
    last_eval_passed: bool | None = None
    last_eval_score: float | None = None
    last_eval_at: str | None = None
    created_by_user_id: str | None = None
    created_at: str
    updated_at: str


class EvalCaseListResponse(BaseModel):
    items: list[EvalCaseItem]


class EvalCaseCreateRequest(BaseModel):
    case_key: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    workflow_key: str = Field(..., min_length=1, max_length=64)
    input_payload: dict[str, Any] = Field(default_factory=dict)
    expected_assertions: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class EvalCaseUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    workflow_key: str | None = Field(default=None, min_length=1, max_length=64)
    input_payload: dict[str, Any] | None = None
    expected_assertions: dict[str, Any] | None = None
    is_enabled: bool | None = None


class GoldenEvalSuiteRunRequest(BaseModel):
    candidate_skill_markdown: str | None = None
    candidate_params_override: dict[str, Any] = Field(default_factory=dict)
    candidate_model_policy: ModelPolicy | None = None
    candidate_provider_key: str | None = Field(default=None, max_length=64)


class EvalRunItem(BaseModel):
    id: str
    employee_code: str
    run_mode: Literal["shadow_ab", "golden_suite"]
    baseline_config_json: dict[str, Any] = Field(default_factory=dict)
    candidate_config_json: dict[str, Any] = Field(default_factory=dict)
    baseline_result_json: dict[str, Any] = Field(default_factory=dict)
    candidate_result_json: dict[str, Any] = Field(default_factory=dict)
    pass_rate_pct: float = 0.0
    passed_count: int = 0
    total_count: int = 0
    triggered_by_user_id: str | None = None
    duration_ms: int = 0
    created_at: str


class EvalRunListResponse(BaseModel):
    items: list[EvalRunItem]
