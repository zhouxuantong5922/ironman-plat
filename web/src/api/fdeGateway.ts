import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type PatScope = "mcp:read" | "llm:proxy";
export type ProviderServiceType =
  | "llm_chat"
  | "embedding"
  | "rerank"
  | "knowledge_base"
  | "web_search";
export type ProviderProtocol =
  | "openai_compatible"
  | "anthropic"
  | "ollama"
  | "openai_embeddings"
  | "ollama_embed"
  | "rerank_http"
  | "weknora"
  | "searxng";
export type ProviderDataZone = "red_internal" | "green_public";
export type RedZoneOfflinePolicy = "strict_block" | "fallback_green_live";

export interface PatItem {
  readonly id: string;
  readonly user_id: string;
  readonly name: string;
  readonly token_prefix: string;
  readonly scopes: readonly string[];
  readonly expires_at: string | null;
  readonly revoked_at: string | null;
  readonly last_used_at: string | null;
  readonly last_used_ip: string | null;
  readonly is_active: boolean;
  readonly created_at: string;
}

export interface PatCreateResponse {
  readonly token: PatItem;
  readonly plaintext_token: string;
}

export interface LabToolItem {
  readonly id: string;
  readonly tool_key: string;
  readonly name: string;
  readonly description: string;
  readonly tool_type: "web" | "cli";
  readonly entry_url: string | null;
  readonly oidc_client_id: string | null;
  readonly allowed_departments: readonly string[];
  readonly config_template: Readonly<Record<string, unknown>>;
  readonly is_enabled: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface ToolSetupSnippetResponse {
  readonly tool_key: string;
  readonly tool_name: string;
  readonly tool_type: string;
  readonly base_url: string;
  readonly mcp_endpoint: string;
  readonly openai_base_url: string;
  readonly anthropic_base_url: string;
  readonly mcp_json: string;
  readonly env_snippet: string;
  readonly usage_notes: readonly string[];
}

export interface ProviderLastTestResult {
  readonly tested_at: string;
  readonly ok: boolean;
  readonly latency_ms: number;
  readonly ttft_ms: number;
  readonly message: string;
  readonly reply_preview: string;
  readonly supports_stream: boolean | null;
  readonly supports_tools: boolean | null;
  readonly embedding_dim: number | null;
  readonly kb_count: number | null;
  readonly detected_models: readonly string[];
}

export interface LlmProviderPreset {
  readonly preset_key: string;
  readonly label: string;
  readonly service_type: ProviderServiceType;
  readonly protocol: ProviderProtocol;
  readonly default_base_url: string;
  readonly suggested_models: readonly string[];
  readonly default_data_zone: ProviderDataZone;
  readonly default_max_concurrency: number;
  readonly default_timeout_sec: number;
  readonly default_extra_request_params: Readonly<Record<string, unknown>>;
  readonly default_input_price_per_1m: number;
  readonly default_output_price_per_1m: number;
  readonly description: string;
}

export interface LlmProviderItem {
  readonly provider_key: string;
  readonly display_name: string;
  readonly service_type: ProviderServiceType;
  readonly protocol: ProviderProtocol;
  readonly vendor_preset: string;
  readonly mode: "mock" | "live" | string;
  readonly base_url: string;
  readonly default_model: string;
  readonly available_models: readonly string[];
  readonly data_zone: ProviderDataZone;
  readonly is_default: boolean;
  readonly priority: number;
  readonly max_concurrency: number;
  readonly request_timeout_sec: number;
  readonly extra_request_params: Readonly<Record<string, unknown>>;
  readonly input_price_per_1m: number;
  readonly output_price_per_1m: number;
  readonly extra_headers: Readonly<Record<string, string>>;
  readonly enabled: boolean;
  readonly is_builtin: boolean;
  readonly api_key_configured: boolean;
  readonly api_key_masked: string;
  readonly last_test_result: ProviderLastTestResult | null;
  readonly updated_by: string;
  readonly updated_at: string | null;
}

export interface LlmProviderListResponse {
  readonly items: readonly LlmProviderItem[];
  readonly presets: readonly LlmProviderPreset[];
}

export interface LlmProviderTestResponse {
  readonly ok: boolean;
  readonly provider_key: string;
  readonly service_type: string;
  readonly protocol: string;
  readonly model: string;
  readonly latency_ms: number;
  readonly ttft_ms: number;
  readonly message: string;
  readonly reply_preview: string;
  readonly supports_stream: boolean | null;
  readonly supports_tools: boolean | null;
  readonly embedding_dim: number | null;
  readonly kb_count: number | null;
  readonly detected_models: readonly string[];
  readonly tested_at: string;
}

export interface RoutingPolicyResponse {
  readonly policy_key: string;
  readonly red_zone_offline_policy: RedZoneOfflinePolicy;
  readonly updated_by: string;
  readonly updated_at: string | null;
}

async function parseError(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore parse failure
  }
  return `${fallback} (HTTP ${res.status})`;
}

// --- PAT ---

export async function fetchMyPats(): Promise<readonly PatItem[]> {
  const res = await authFetch("/api/fde/tokens");
  if (!res.ok) throw new Error(await parseError(res, "获取 PAT 列表失败"));
  const data = (await res.json()) as { items: PatItem[] };
  return data.items;
}

export async function createMyPat(payload: {
  name: string;
  scopes: PatScope[];
  expires_in_days: number;
}): Promise<PatCreateResponse> {
  const res = await authFetch("/api/fde/tokens", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res, "签发 PAT 失败"));
  return (await res.json()) as PatCreateResponse;
}

export async function revokeMyPat(tokenId: string): Promise<PatItem> {
  const res = await authFetch(`/api/fde/tokens/${encodeURIComponent(tokenId)}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(await parseError(res, "吊销 PAT 失败"));
  return (await res.json()) as PatItem;
}

export function useMyPatsQuery(enabled = true) {
  return useQuery({
    queryKey: ["fde", "pats"],
    queryFn: fetchMyPats,
    enabled,
  });
}

// --- Lab Tools ---

export async function fetchLabTools(includeDisabled = true): Promise<readonly LabToolItem[]> {
  const res = await authFetch(
    `/api/fde/tools?include_disabled=${includeDisabled ? "true" : "false"}`,
  );
  if (!res.ok) throw new Error(await parseError(res, "获取 FDE 单体列表失败"));
  const data = (await res.json()) as { items: LabToolItem[] };
  return data.items;
}

export async function createLabTool(payload: {
  tool_key: string;
  name: string;
  description: string;
  tool_type: "web" | "cli";
  entry_url?: string | null;
  oidc_client_id?: string | null;
  allowed_departments: string[];
}): Promise<LabToolItem> {
  const res = await authFetch("/api/fde/tools", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res, "登记 FDE 单体失败"));
  return (await res.json()) as LabToolItem;
}

export async function deleteLabTool(toolKey: string): Promise<void> {
  const res = await authFetch(`/api/fde/tools/${encodeURIComponent(toolKey)}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(await parseError(res, "删除 FDE 单体失败"));
}

export async function fetchToolSetupSnippet(
  toolKey: string,
): Promise<ToolSetupSnippetResponse> {
  const res = await authFetch(
    `/api/fde/tools/${encodeURIComponent(toolKey)}/setup-snippet`,
  );
  if (!res.ok) throw new Error(await parseError(res, "生成配置片段失败"));
  return (await res.json()) as ToolSetupSnippetResponse;
}

export function useLabToolsQuery() {
  return useQuery({
    queryKey: ["fde", "tools"],
    queryFn: () => fetchLabTools(true),
  });
}

// --- Unified AI Service Providers & Routing Policy ---

export async function fetchLlmProviders(
  serviceType?: ProviderServiceType,
): Promise<LlmProviderListResponse> {
  const qs = serviceType ? `?service_type=${encodeURIComponent(serviceType)}` : "";
  const res = await authFetch(`/api/fde/llm-providers${qs}`);
  if (!res.ok) throw new Error(await parseError(res, "获取 AI 服务通道失败"));
  return (await res.json()) as LlmProviderListResponse;
}

export async function createLlmProvider(payload: {
  provider_key: string;
  display_name: string;
  service_type: ProviderServiceType;
  protocol: ProviderProtocol;
  vendor_preset: string;
  mode: "mock" | "live";
  base_url: string;
  default_model: string;
  available_models: string[];
  api_key?: string;
  data_zone: ProviderDataZone;
  is_default?: boolean;
  priority: number;
  max_concurrency?: number;
  request_timeout_sec?: number;
  extra_request_params?: Record<string, unknown>;
  input_price_per_1m?: number;
  output_price_per_1m?: number;
  extra_headers?: Record<string, string>;
  enabled: boolean;
}): Promise<LlmProviderItem> {
  const res = await authFetch("/api/fde/llm-providers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res, "新增通道失败"));
  return (await res.json()) as LlmProviderItem;
}

export async function updateLlmProvider(
  providerKey: string,
  payload: Partial<{
    display_name: string;
    service_type: ProviderServiceType;
    protocol: ProviderProtocol;
    mode: "mock" | "live";
    base_url: string;
    default_model: string;
    available_models: string[];
    api_key: string;
    data_zone: ProviderDataZone;
    is_default: boolean;
    priority: number;
    max_concurrency: number;
    request_timeout_sec: number;
    extra_request_params: Record<string, unknown>;
    input_price_per_1m: number;
    output_price_per_1m: number;
    enabled: boolean;
  }>,
): Promise<LlmProviderItem> {
  const res = await authFetch(
    `/api/fde/llm-providers/${encodeURIComponent(providerKey)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseError(res, "更新通道失败"));
  return (await res.json()) as LlmProviderItem;
}

export async function setDefaultLlmProvider(
  providerKey: string,
): Promise<LlmProviderItem> {
  const res = await authFetch(
    `/api/fde/llm-providers/${encodeURIComponent(providerKey)}/set-default`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(await parseError(res, "设为默认通道失败"));
  return (await res.json()) as LlmProviderItem;
}

export async function deleteLlmProvider(providerKey: string): Promise<void> {
  const res = await authFetch(
    `/api/fde/llm-providers/${encodeURIComponent(providerKey)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseError(res, "删除通道失败"));
}

export async function testLlmProvider(
  providerKey: string,
  payload?: {
    base_url?: string;
    default_model?: string;
    api_key?: string;
    protocol?: ProviderProtocol;
    service_type?: ProviderServiceType;
  },
): Promise<LlmProviderTestResponse> {
  const res = await authFetch(
    `/api/fde/llm-providers/${encodeURIComponent(providerKey)}/test`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? {}),
    },
  );
  if (!res.ok) throw new Error(await parseError(res, "连通性测试请求失败"));
  return (await res.json()) as LlmProviderTestResponse;
}

export async function fetchRoutingPolicy(): Promise<RoutingPolicyResponse> {
  const res = await authFetch("/api/fde/routing-policy");
  if (!res.ok) throw new Error(await parseError(res, "读取全局路由策略失败"));
  return (await res.json()) as RoutingPolicyResponse;
}

export async function updateRoutingPolicy(
  redZoneOfflinePolicy: RedZoneOfflinePolicy,
): Promise<RoutingPolicyResponse> {
  const res = await authFetch("/api/fde/routing-policy", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ red_zone_offline_policy: redZoneOfflinePolicy }),
  });
  if (!res.ok) throw new Error(await parseError(res, "更新全局路由策略失败"));
  return (await res.json()) as RoutingPolicyResponse;
}

export function useLlmProvidersQuery(serviceType?: ProviderServiceType) {
  return useQuery({
    queryKey: ["fde", "llm-providers", serviceType ?? "all"],
    queryFn: () => fetchLlmProviders(serviceType),
  });
}

export function useRoutingPolicyQuery() {
  return useQuery({
    queryKey: ["fde", "routing-policy"],
    queryFn: fetchRoutingPolicy,
  });
}

export function useInvalidateFdeQueries() {
  const qc = useQueryClient();
  return {
    invalidatePats: () => qc.invalidateQueries({ queryKey: ["fde", "pats"] }),
    invalidateTools: () => qc.invalidateQueries({ queryKey: ["fde", "tools"] }),
    invalidateProviders: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: ["fde", "llm-providers"] }),
        qc.invalidateQueries({ queryKey: ["fde", "routing-policy"] }),
      ]),
  };
}

export function useRevokePatMutation() {
  const { invalidatePats } = useInvalidateFdeQueries();
  return useMutation({
    mutationFn: revokeMyPat,
    onSuccess: () => void invalidatePats(),
  });
}
