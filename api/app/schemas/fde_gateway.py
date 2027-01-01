"""FDE 扩展网关（PAT 令牌、单体工具注册表、统一多服务类型×多协议模型通道、路由策略与 MCP）Pydantic v2 契约。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# 1. 个人受控令牌 (PAT)
# ---------------------------------------------------------------------------

ALLOWED_PAT_SCOPES: tuple[str, ...] = ("mcp:read", "llm:proxy")


class PatCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128, description="令牌用途说明，如 Cursor-开发机")
    scopes: list[Literal["mcp:read", "llm:proxy"]] = Field(
        default_factory=lambda: ["mcp:read", "llm:proxy"],
        min_length=1,
    )
    expires_in_days: int = Field(default=90, ge=1, le=365)


class PatItem(BaseModel):
    id: str
    user_id: str
    name: str
    token_prefix: str
    scopes: list[str]
    expires_at: str | None = None
    revoked_at: str | None = None
    last_used_at: str | None = None
    last_used_ip: str | None = None
    is_active: bool
    created_at: str


class PatCreateResponse(BaseModel):
    token: PatItem
    plaintext_token: str = Field(description="明文令牌仅在创建时返回一次，请立即妥善保存")


class PatListResponse(BaseModel):
    items: list[PatItem]


# ---------------------------------------------------------------------------
# 2. FDE 单体注册表 (lab_tool_registry)
# ---------------------------------------------------------------------------


class LabToolCreateRequest(BaseModel):
    tool_key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    tool_type: Literal["web", "cli"] = "web"
    entry_url: str | None = Field(default=None, max_length=1000)
    oidc_client_id: str | None = Field(default=None, max_length=128)
    allowed_departments: list[str] = Field(default_factory=list)
    config_template: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class LabToolUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    tool_type: Literal["web", "cli"] | None = None
    entry_url: str | None = Field(default=None, max_length=1000)
    oidc_client_id: str | None = Field(default=None, max_length=128)
    allowed_departments: list[str] | None = None
    config_template: dict[str, Any] | None = None
    is_enabled: bool | None = None


class LabToolItem(BaseModel):
    id: str
    tool_key: str
    name: str
    description: str
    tool_type: Literal["web", "cli"]
    entry_url: str | None = None
    oidc_client_id: str | None = None
    allowed_departments: list[str] = Field(default_factory=list)
    config_template: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool
    created_at: str
    updated_at: str


class LabToolListResponse(BaseModel):
    items: list[LabToolItem]


class ToolSetupSnippetResponse(BaseModel):
    tool_key: str
    tool_name: str
    tool_type: str
    base_url: str
    mcp_endpoint: str
    openai_base_url: str
    anthropic_base_url: str
    mcp_json: str
    env_snippet: str
    usage_notes: list[str]


# ---------------------------------------------------------------------------
# 3. 统一多服务类型 × 多协议 × 多实例 AI 通道管理
# ---------------------------------------------------------------------------

ProviderServiceType = Literal[
    "llm_chat",
    "embedding",
    "rerank",
    "knowledge_base",
    "web_search",
]
ProviderProtocol = Literal[
    "openai_compatible",
    "anthropic",
    "ollama",
    "openai_embeddings",
    "ollama_embed",
    "rerank_http",
    "weknora",
    "searxng",
]
ProviderDataZone = Literal["red_internal", "green_public"]
RedZoneOfflinePolicy = Literal["strict_block", "fallback_green_live"]


class ProviderLastTestResult(BaseModel):
    tested_at: str
    ok: bool
    latency_ms: int = 0
    ttft_ms: int = 0
    message: str = ""
    reply_preview: str = ""
    supports_stream: bool | None = None
    supports_tools: bool | None = None
    embedding_dim: int | None = None
    kb_count: int | None = None
    detected_models: list[str] = Field(default_factory=list)


class LlmProviderPreset(BaseModel):
    preset_key: str
    label: str
    service_type: ProviderServiceType
    protocol: ProviderProtocol
    default_base_url: str
    suggested_models: list[str]
    default_data_zone: ProviderDataZone
    default_max_concurrency: int = 4
    default_timeout_sec: int = 90
    default_extra_request_params: dict[str, Any] = Field(default_factory=dict)
    default_input_price_per_1m: float = 0.0
    default_output_price_per_1m: float = 0.0
    description: str


class LlmProviderCreateRequest(BaseModel):
    provider_key: str = Field(..., min_length=2, max_length=32, pattern=r"^[a-z0-9][a-z0-9_-]{1,31}$")
    display_name: str = Field(..., min_length=1, max_length=80)
    service_type: ProviderServiceType = "llm_chat"
    protocol: ProviderProtocol = "openai_compatible"
    vendor_preset: str = Field(default="custom", max_length=40)
    mode: Literal["mock", "live"] = "live"
    base_url: str = Field(..., min_length=1, max_length=255)
    default_model: str = Field(default="", max_length=120)
    available_models: list[str] = Field(default_factory=list)
    api_key: str | None = Field(default=None, max_length=512)
    data_zone: ProviderDataZone = "green_public"
    is_default: bool = False
    priority: int = Field(default=50, ge=1, le=999)
    max_concurrency: int = Field(default=4, ge=1, le=128)
    request_timeout_sec: int = Field(default=90, ge=5, le=600)
    extra_request_params: dict[str, Any] = Field(default_factory=dict)
    input_price_per_1m: float = Field(default=0.0, ge=0.0)
    output_price_per_1m: float = Field(default=0.0, ge=0.0)
    extra_headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True


class LlmProviderUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    service_type: ProviderServiceType | None = None
    protocol: ProviderProtocol | None = None
    vendor_preset: str | None = Field(default=None, max_length=40)
    mode: Literal["mock", "live"] | None = None
    base_url: str | None = Field(default=None, min_length=1, max_length=255)
    default_model: str | None = Field(default=None, max_length=120)
    available_models: list[str] | None = None
    api_key: str | None = Field(default=None, max_length=512)
    data_zone: ProviderDataZone | None = None
    is_default: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=999)
    max_concurrency: int | None = Field(default=None, ge=1, le=128)
    request_timeout_sec: int | None = Field(default=None, ge=5, le=600)
    extra_request_params: dict[str, Any] | None = None
    input_price_per_1m: float | None = Field(default=None, ge=0.0)
    output_price_per_1m: float | None = Field(default=None, ge=0.0)
    extra_headers: dict[str, str] | None = None
    enabled: bool | None = None


class LlmProviderItem(BaseModel):
    provider_key: str
    display_name: str
    service_type: ProviderServiceType = "llm_chat"
    protocol: ProviderProtocol
    vendor_preset: str
    mode: str
    base_url: str
    default_model: str
    available_models: list[str]
    data_zone: ProviderDataZone
    is_default: bool = False
    priority: int
    max_concurrency: int = 4
    request_timeout_sec: int = 90
    extra_request_params: dict[str, Any] = Field(default_factory=dict)
    input_price_per_1m: float = 0.0
    output_price_per_1m: float = 0.0
    extra_headers: dict[str, str]
    enabled: bool
    is_builtin: bool
    api_key_configured: bool
    api_key_masked: str
    last_test_result: ProviderLastTestResult | None = None
    updated_by: str
    updated_at: str | None = None


class LlmProviderListResponse(BaseModel):
    items: list[LlmProviderItem]
    presets: list[LlmProviderPreset]


class LlmProviderTestRequest(BaseModel):
    base_url: str | None = Field(default=None, max_length=255)
    default_model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)
    protocol: ProviderProtocol | None = None
    service_type: ProviderServiceType | None = None


class LlmProviderTestResponse(BaseModel):
    ok: bool
    provider_key: str
    service_type: str = "llm_chat"
    protocol: str
    model: str
    latency_ms: int
    ttft_ms: int = 0
    message: str
    reply_preview: str = ""
    supports_stream: bool | None = None
    supports_tools: bool | None = None
    embedding_dim: int | None = None
    kb_count: int | None = None
    detected_models: list[str] = Field(default_factory=list)
    tested_at: str = ""


class RoutingPolicyResponse(BaseModel):
    policy_key: str = "default"
    red_zone_offline_policy: RedZoneOfflinePolicy = "strict_block"
    updated_by: str = "system"
    updated_at: str | None = None


class RoutingPolicyUpdateRequest(BaseModel):
    red_zone_offline_policy: RedZoneOfflinePolicy
