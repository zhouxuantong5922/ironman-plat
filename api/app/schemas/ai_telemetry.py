"""远端算力节点遥测上报、软件性能/成本汇总与定量扩容决策灯 Pydantic v2 契约。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

NodeRole = Literal["ollama", "strata", "vllm", "other"]


class ComputeNodeHeartbeatRequest(BaseModel):
    node_key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    node_role: NodeRole = "ollama"
    host_ip: str = Field(default="", max_length=64)
    gpu_name: str = Field(default="", max_length=128)
    gpu_util_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    vram_used_mb: int = Field(default=0, ge=0)
    vram_total_mb: int = Field(default=0, ge=0)
    ram_used_gb: float = Field(default=0.0, ge=0.0)
    ram_total_gb: float = Field(default=0.0, ge=0.0)
    cpu_load_1m: float = Field(default=0.0, ge=0.0)
    active_models: list[str] = Field(default_factory=list)
    reported_at: str | None = None


class ComputeNodeHeartbeatResponse(BaseModel):
    ok: bool = True
    id: str
    node_key: str
    reported_at: str


class ComputeNodeStatusItem(BaseModel):
    node_key: str
    node_role: str
    host_ip: str
    gpu_name: str
    gpu_util_pct: float
    vram_used_mb: int
    vram_total_mb: int
    vram_util_pct: float
    ram_used_gb: float
    ram_total_gb: float
    cpu_load_1m: float
    active_models: list[str] = Field(default_factory=list)
    reported_at: str
    is_online: bool


class ProviderTelemetryRow(BaseModel):
    provider_key: str
    calls: int
    error_calls: int
    fallback_calls: int
    avg_latency_ms: int
    p95_ttft_ms: int
    avg_tps: float
    queue_rate_pct: float
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_cny: float


class ScalingSignalItem(BaseModel):
    key: str
    label: str
    current_value: str
    threshold_label: str
    triggered: bool
    severity: Literal["ok", "warning", "critical"]
    recommendation: str


class TelemetrySummaryResponse(BaseModel):
    days: int
    generated_at: str
    total_calls: int = 0
    live_calls: int = 0
    fallback_calls: int = 0
    error_calls: int = 0
    p50_ttft_ms: int = 0
    p95_ttft_ms: int = 0
    avg_tps: float = 0.0
    queue_rate_pct: float = 0.0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    period_cost_cny: float = 0.0
    projected_monthly_cost_cny: float = 0.0
    providers: list[ProviderTelemetryRow] = Field(default_factory=list)
    nodes: list[ComputeNodeStatusItem] = Field(default_factory=list)
    scaling_signals: list[ScalingSignalItem] = Field(default_factory=list)
