import { useQuery } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface ComputeNodeStatusItem {
  readonly node_key: string;
  readonly node_role: string;
  readonly host_ip: string;
  readonly gpu_name: string;
  readonly gpu_util_pct: number;
  readonly vram_used_mb: number;
  readonly vram_total_mb: number;
  readonly vram_util_pct: number;
  readonly ram_used_gb: number;
  readonly ram_total_gb: number;
  readonly cpu_load_1m: number;
  readonly active_models: readonly string[];
  readonly reported_at: string;
  readonly is_online: boolean;
}

export interface ProviderTelemetryRow {
  readonly provider_key: string;
  readonly calls: number;
  readonly error_calls: number;
  readonly fallback_calls: number;
  readonly avg_latency_ms: number;
  readonly p95_ttft_ms: number;
  readonly avg_tps: number;
  readonly queue_rate_pct: number;
  readonly prompt_tokens: number;
  readonly completion_tokens: number;
  readonly estimated_cost_cny: number;
}

export interface ScalingSignalItem {
  readonly key: string;
  readonly label: string;
  readonly current_value: string;
  readonly threshold_label: string;
  readonly triggered: boolean;
  readonly severity: "ok" | "warning" | "critical";
  readonly recommendation: string;
}

export interface TelemetrySummaryResponse {
  readonly days: number;
  readonly generated_at: string;
  readonly total_calls: number;
  readonly live_calls: number;
  readonly fallback_calls: number;
  readonly error_calls: number;
  readonly p50_ttft_ms: number;
  readonly p95_ttft_ms: number;
  readonly avg_tps: number;
  readonly queue_rate_pct: number;
  readonly total_prompt_tokens: number;
  readonly total_completion_tokens: number;
  readonly period_cost_cny: number;
  readonly projected_monthly_cost_cny: number;
  readonly providers: readonly ProviderTelemetryRow[];
  readonly nodes: readonly ComputeNodeStatusItem[];
  readonly scaling_signals: readonly ScalingSignalItem[];
}

export async function fetchAiTelemetrySummary(
  days = 7,
): Promise<TelemetrySummaryResponse> {
  const res = await authFetch(`/api/ai-runtime/telemetry/summary?days=${days}`);
  if (!res.ok) {
    throw new Error(`加载算力与性能观测失败 (HTTP ${res.status})`);
  }
  return (await res.json()) as TelemetrySummaryResponse;
}

export function useAiTelemetrySummaryQuery(days = 7) {
  return useQuery({
    queryKey: ["ai-telemetry", "summary", days],
    queryFn: () => fetchAiTelemetrySummary(days),
    refetchInterval: 30_000,
    retry: 1,
  });
}
