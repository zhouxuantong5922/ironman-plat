import { authFetch } from "../lib/auth-http";

export type AiScene = "kb_qa" | "biz_data" | "codex_analysis" | "general_chat";
export type AiProviderKey = "ollama" | "deepseek" | "qwen";

export interface AiProviderStatus {
  readonly provider_key: string;
  readonly display_name: string;
  readonly mode: "mock" | "live";
  readonly base_url: string;
  readonly default_model: string;
  readonly data_zone: string;
  readonly enabled: boolean;
  readonly api_key_configured: boolean;
  readonly api_key_masked?: string;
  readonly api_key_source?: "portal_db" | "env" | "unset";
  readonly online: boolean | null;
  readonly detected_models: readonly string[];
  readonly updated_by: string;
}

export interface BizDataTable {
  readonly key: string;
  readonly title: string;
  readonly route_path: string;
  readonly summary_kpis: readonly {
    readonly label: string;
    readonly value: string;
  }[];
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
}

export interface AiTraceStep {
  readonly stage: "firewall" | "data_source" | "model" | "audit";
  readonly label: string;
  readonly status: "ok" | "warn" | "error";
  readonly duration_ms: number;
  readonly detail: string;
}

export interface AiAttachmentPayload {
  readonly name: string;
  readonly content: string;
}

export interface ParsedFileResponse {
  readonly filename: string;
  readonly char_count: number;
  readonly preview: string;
  readonly text: string;
}

export interface KbSourceItem {
  readonly key: string;
  readonly label: string;
  readonly engine: string;
  readonly desc: string;
  readonly status: "live" | "fallback" | "planned";
}

export interface AiHubOverviewResponse {
  readonly providers: readonly AiProviderStatus[];
  readonly ollama_online: boolean;
  readonly ollama_models: readonly string[];
  readonly biz_tools: readonly {
    readonly key: string;
    readonly label: string;
    readonly route?: string;
  }[];
  readonly kb_sources?: readonly KbSourceItem[];
}

export interface AiProviderTestResponse {
  readonly ok: boolean;
  readonly provider_key: string;
  readonly model: string;
  readonly latency_ms: number;
  readonly message: string;
  readonly reply_preview: string;
}

export interface AiChatResponse {
  readonly reply: string;
  readonly scene: AiScene;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: "live" | "mock";
  readonly firewall_note: string | null;
  readonly tools_used: readonly string[];
  readonly citations: readonly { readonly doc: string; readonly summary: string }[];
  readonly tables: readonly BizDataTable[];
  readonly latency_ms: number;
  readonly timing_ms?: {
    readonly db_ms: number;
    readonly llm_ms: number;
    readonly total_ms: number;
  };
  readonly trace?: readonly AiTraceStep[];
  readonly session_id?: string | null;
  readonly session_title?: string | null;
}

export interface AiChatSessionItem {
  readonly id: string;
  readonly title: string;
  readonly scene: AiScene;
  readonly provider_key: AiProviderKey;
  readonly is_pinned: boolean;
  readonly message_count: number;
  readonly created_at: string | null;
  readonly updated_at: string | null;
}

export interface AiChatHistoryMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly content: string;
  readonly meta?: AiChatResponse | null;
  readonly created_at: string | null;
}

export interface AiChatSessionDetail {
  readonly session: AiChatSessionItem;
  readonly messages: readonly AiChatHistoryMessage[];
}

export interface AiAuditLogItem {
  readonly id: string;
  readonly user_name: string;
  readonly department_name: string;
  readonly scene: string;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: string;
  readonly tools_used: readonly string[];
  readonly prompt_preview: string;
  readonly latency_ms: number;
  readonly status: string;
  readonly created_at: string | null;
}

async function parseJson<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      (data as { detail?: string }).detail || `请求失败 (${res.status})`,
    );
  }
  return data as T;
}

export async function fetchAiHubOverviewApi(): Promise<AiHubOverviewResponse> {
  const res = await authFetch("/api/ai-hub/overview");
  return parseJson<AiHubOverviewResponse>(res);
}

export async function updateAiProviderApi(
  providerKey: string,
  payload: {
    mode?: "mock" | "live";
    base_url?: string;
    default_model?: string;
    api_key?: string;
    enabled?: boolean;
  },
): Promise<AiHubOverviewResponse> {
  const res = await authFetch(
    `/api/ai-hub/providers/${encodeURIComponent(providerKey)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiHubOverviewResponse>(res);
}

export async function testAiProviderApi(
  providerKey: string,
  payload: {
    base_url?: string;
    default_model?: string;
    api_key?: string;
  },
): Promise<AiProviderTestResponse> {
  const res = await authFetch(
    `/api/ai-hub/providers/${encodeURIComponent(providerKey)}/test`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiProviderTestResponse>(res);
}

export async function parseAiAttachmentApi(payload: {
  filename: string;
  content_base64: string;
}): Promise<ParsedFileResponse> {
  const res = await authFetch("/api/ai-hub/parse-file", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<ParsedFileResponse>(res);
}

export async function sendAiChatApi(payload: {
  question: string;
  scene: AiScene;
  provider_key: AiProviderKey;
  model_override?: string;
  allow_external_summary?: boolean;
  allow_web_search?: boolean;
  selected_tools?: string[];
  selected_kbs?: string[];
  session_id?: string | null;
  attachments?: AiAttachmentPayload[];
}): Promise<AiChatResponse> {
  const res = await authFetch("/api/ai-hub/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJson<AiChatResponse>(res);
}

export async function fetchAiSessionsApi(
  q?: string,
  limit = 50,
): Promise<AiChatSessionItem[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (q && q.trim()) params.set("q", q.trim());
  const res = await authFetch(`/api/ai-hub/sessions?${params.toString()}`);
  const data = await parseJson<{ items: AiChatSessionItem[] }>(res);
  return data.items;
}

export async function fetchAiSessionMessagesApi(
  sessionId: string,
): Promise<AiChatSessionDetail> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}/messages`,
  );
  return parseJson<AiChatSessionDetail>(res);
}

export async function updateAiSessionApi(
  sessionId: string,
  payload: { title?: string; is_pinned?: boolean },
): Promise<AiChatSessionItem> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return parseJson<AiChatSessionItem>(res);
}

export async function deleteAiSessionApi(sessionId: string): Promise<void> {
  const res = await authFetch(
    `/api/ai-hub/sessions/${encodeURIComponent(sessionId)}`,
    { method: "DELETE" },
  );
  await parseJson<{ ok: boolean }>(res);
}

export async function fetchAiAuditLogsApi(
  limit = 30,
): Promise<AiAuditLogItem[]> {
  const res = await authFetch(`/api/ai-hub/audit-logs?limit=${limit}`);
  const data = await parseJson<{ items: AiAuditLogItem[] }>(res);
  return data.items;
}
