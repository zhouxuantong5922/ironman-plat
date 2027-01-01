"""数字员工声明式步骤编排（Pydantic v2 判别联合）、结构化草稿强契约与白盒调试/一键矫正 Schema。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

RuleOperator = Literal["lt", "lte", "gt", "gte", "eq", "ne", "not_empty", "contains"]
DraftOutputSchemaKey = Literal[
    "generic_summary",
    "rectify_draft",
    "dunning_draft",
    "margin_alert_draft",
]
DebugSessionMode = Literal["full_debug", "replay_from_step", "single_step"]
DebugSessionStatus = Literal["completed", "failed", "blocked_guardrail"]


# ---------------------------------------------------------------------------
# 1. 5 类强类型原子步骤模型（Pydantic v2 Discriminated Union）
# ---------------------------------------------------------------------------


class RuleCondition(BaseModel):
    field: str = Field(..., min_length=1, max_length=128)
    op: RuleOperator
    value: Any = None


class ToolCallStepConfig(BaseModel):
    step_type: Literal["tool_call"] = "tool_call"
    step_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default="只读语义查数", min_length=1, max_length=128)
    tool_name: str = Field(..., min_length=1, max_length=64)
    args_template: dict[str, Any] = Field(default_factory=dict)
    timeout_sec: Annotated[int, Field(ge=1, le=30)] = 5
    enabled: bool = True


class RuleFilterStepConfig(BaseModel):
    step_type: Literal["rule_filter"] = "rule_filter"
    step_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default="确定性规则过滤", min_length=1, max_length=128)
    source_step_key: str = Field(..., min_length=1, max_length=64)
    items_path: str = Field(default="items", max_length=128)
    rules: list[RuleCondition] = Field(default_factory=list)
    max_items: Annotated[int, Field(ge=1, le=200)] = 50
    enabled: bool = True


class KbRetrieveStepConfig(BaseModel):
    step_type: Literal["kb_retrieve"] = "kb_retrieve"
    step_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default="受控规范库检索", min_length=1, max_length=128)
    query_template: str = Field(..., min_length=1, max_length=500)
    top_k: Annotated[int, Field(ge=1, le=20)] = 5
    only_controlled: bool = True
    enabled: bool = True


class LlmSynthesizeStepConfig(BaseModel):
    step_type: Literal["llm_synthesize"] = "llm_synthesize"
    step_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default="结构化归纳与草稿生成", min_length=1, max_length=128)
    prompt_instruction: str = Field(default="请依据上游只读数据输出简洁、准确的结构化结论，不得编造数据。", max_length=2000)
    output_schema_key: DraftOutputSchemaKey = "generic_summary"
    provider_key_override: str | None = Field(default=None, max_length=64)
    max_validation_retries: Annotated[int, Field(ge=0, le=2)] = 2
    enabled: bool = True


class GuardrailCheckStepConfig(BaseModel):
    step_type: Literal["guardrail_check"] = "guardrail_check"
    step_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default="合规门禁与防泄露检查", min_length=1, max_length=128)
    forbid_cad_links: bool = True
    forbid_secrets: bool = True
    forbid_sensitive_price_when_restricted: bool = True
    required_fields: list[str] = Field(default_factory=list)
    enabled: bool = True


PipelineStepConfig = Annotated[
    ToolCallStepConfig
    | RuleFilterStepConfig
    | KbRetrieveStepConfig
    | LlmSynthesizeStepConfig
    | GuardrailCheckStepConfig,
    Field(discriminator="step_type"),
]

# 模块级单例 TypeAdapter（避免热路径反复构建）
PIPELINE_STEPS_ADAPTER: TypeAdapter[list[PipelineStepConfig]] = TypeAdapter(list[PipelineStepConfig])


# ---------------------------------------------------------------------------
# 2. 4 类结构化草稿输出判别联合（供 llm_synthesize 使用 model_validate_json 校验）
# ---------------------------------------------------------------------------


class GenericSummaryOutput(BaseModel):
    output_schema_key: Literal["generic_summary"] = "generic_summary"
    summary: str = Field(..., min_length=1, max_length=1000)
    highlights: list[str] = Field(default_factory=list)
    requires_draft_review: bool = False


class RectifyDraftOutput(BaseModel):
    output_schema_key: Literal["rectify_draft"] = "rectify_draft"
    summary: str = Field(..., min_length=1, max_length=1000)
    target_department: str = Field(..., min_length=1, max_length=128)
    rectify_items: list[dict[str, Any]] = Field(default_factory=list)
    note: str = Field(default="", max_length=500)


class DunningDraftOutput(BaseModel):
    output_schema_key: Literal["dunning_draft"] = "dunning_draft"
    summary: str = Field(..., min_length=1, max_length=1000)
    total_drafts: Annotated[int, Field(ge=0)] = 0
    items: list[dict[str, Any]] = Field(default_factory=list)
    safety_rule: str = Field(default="人工审批确认前严禁自动对外发送", max_length=300)


class MarginAlertDraftOutput(BaseModel):
    output_schema_key: Literal["margin_alert_draft"] = "margin_alert_draft"
    summary: str = Field(..., min_length=1, max_length=1000)
    target_department: str = Field(default="采购部", min_length=1, max_length=128)
    min_margin_pct: float = 15.0
    alert_items: list[dict[str, Any]] = Field(default_factory=list)
    note: str = Field(default="采购底价仅限红区与授权角色可见", max_length=500)


StructuredDraftOutput = Annotated[
    GenericSummaryOutput
    | RectifyDraftOutput
    | DunningDraftOutput
    | MarginAlertDraftOutput,
    Field(discriminator="output_schema_key"),
]

DRAFT_OUTPUT_MODEL_MAP: dict[DraftOutputSchemaKey, type[BaseModel]] = {
    "generic_summary": GenericSummaryOutput,
    "rectify_draft": RectifyDraftOutput,
    "dunning_draft": DunningDraftOutput,
    "margin_alert_draft": MarginAlertDraftOutput,
}

DRAFT_OUTPUT_ADAPTER: TypeAdapter[StructuredDraftOutput] = TypeAdapter(StructuredDraftOutput)


# ---------------------------------------------------------------------------
# 3. 步骤保存、白盒调试、断点重放与一键矫正 API 契约
# ---------------------------------------------------------------------------


class PlanStepsUpdateRequest(BaseModel):
    steps: list[PipelineStepConfig] = Field(default_factory=list)
    change_note: str | None = Field(default=None, max_length=500)


class DefaultStepsResponse(BaseModel):
    employee_code: str
    steps: list[PipelineStepConfig]


class StepTraceItem(BaseModel):
    step_index: int
    step_key: str
    step_type: str
    title: str = ""
    status: str  # ok | skipped | mocked | cached | retried_fallback | blocked | failed
    input_snapshot: dict[str, Any] = Field(default_factory=dict)
    output_snapshot: Any = None
    rendered_prompt: str | None = None
    validation_errors: list[str] = Field(default_factory=list)
    retry_count: int = 0
    duration_ms: int = 0
    token_usage: dict[str, Any] = Field(default_factory=dict)
    mocked: bool = False
    replayed_cached: bool = False


class DebugRunRequest(BaseModel):
    plan_id: str | None = Field(default=None, max_length=64)
    mode: DebugSessionMode = "full_debug"
    single_step_index: int | None = Field(default=None, ge=0, le=50)
    steps_override: list[PipelineStepConfig] | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    params_override: dict[str, Any] = Field(default_factory=dict)
    mock_step_outputs: dict[str, Any] = Field(default_factory=dict)
    provider_override: str | None = Field(default=None, max_length=64)
    skill_override: str | None = None


class DebugReplayRequest(BaseModel):
    start_from_step_index: int = Field(..., ge=0, le=50)
    steps_override: list[PipelineStepConfig] | None = None
    params_override: dict[str, Any] = Field(default_factory=dict)
    mock_step_outputs: dict[str, Any] = Field(default_factory=dict)
    provider_override: str | None = Field(default=None, max_length=64)
    skill_override: str | None = None
    step_prompt_override: str | None = Field(default=None, max_length=2000)


class DebugSessionItem(BaseModel):
    id: str
    employee_code: str
    plan_id: str | None = None
    mode: DebugSessionMode
    replayed_from_session_id: str | None = None
    replayed_from_step_index: int | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    steps_config_json: list[dict[str, Any]] = Field(default_factory=list)
    step_traces_json: list[dict[str, Any]] = Field(default_factory=list)
    final_output_json: dict[str, Any] = Field(default_factory=dict)
    status: DebugSessionStatus
    duration_ms: int = 0
    triggered_by_user_id: str | None = None
    created_at: str


class DebugSessionListResponse(BaseModel):
    items: list[DebugSessionItem]


class AppendSkillCorrectionRequest(BaseModel):
    correction_rule: str = Field(..., min_length=2, max_length=600)
    change_note: str | None = Field(default=None, max_length=300)


class AppendSkillCorrectionResponse(BaseModel):
    employee_code: str
    active_revision_no: int
    skill_markdown: str


class PromoteToEvalCaseRequest(BaseModel):
    source_type: Literal["agent_run", "debug_session"]
    source_id: str = Field(..., min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=160)
    assertions_override: dict[str, Any] = Field(default_factory=dict)
