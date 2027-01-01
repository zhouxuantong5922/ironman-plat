"""数字员工运行时（档案配置、试跑触发、执行历史与草稿人工审批闭环）Pydantic v2 契约。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CapabilityLevel = Literal["L1", "L2", "L3", "L4"]
ModelPolicy = Literal["local_only", "masked_cloud", "auto"]
RunTriggerType = Literal["manual", "schedule", "event", "copilot"]
RunStatus = Literal[
    "running",
    "completed",
    "failed",
    "draft_pending_review",
    "approved",
    "rejected",
]


class ToolCatalogOption(BaseModel):
    name: str
    title: str
    description: str
    category: str
    data_zone: str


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


class DigitalEmployeeRunRequest(BaseModel):
    trigger_type: RunTriggerType = "manual"
    project_code: str | None = Field(default=None, max_length=64)
    prompt: str | None = Field(default=None, max_length=4000)
    min_overdue_days: int = Field(default=1, ge=1, le=3650)
    force_draft: bool = Field(
        default=False,
        description="试跑演示开关：即使当前库中无异常/逾期记录，也生成一条示例待确认草稿以验收审批闭环",
    )


class AgentRunItem(BaseModel):
    id: str
    employee_code: str
    employee_name: str
    department: str
    trigger_type: str
    triggered_by_user_id: str | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    status: RunStatus
    output_summary: str | None = None
    structured_output: dict[str, Any] = Field(default_factory=dict)
    draft_action_type: str | None = None
    draft_payload: dict[str, Any] | None = None
    reviewed_by_user_id: str | None = None
    reviewed_at: str | None = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    duration_ms: int = 0
    created_at: str
    updated_at: str


class AgentRunListResponse(BaseModel):
    items: list[AgentRunItem]
    total: int


class AgentRunReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=1000)
