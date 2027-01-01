import { useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type CapabilityLevel = "L1" | "L2" | "L3" | "L4";
export type ModelPolicy = "local_only" | "masked_cloud" | "auto";
export type AgentRunStatus =
  | "running"
  | "completed"
  | "failed"
  | "draft_pending_review"
  | "approved"
  | "rejected";

export interface ToolCatalogOption {
  readonly name: string;
  readonly title: string;
  readonly description: string;
  readonly category: string;
  readonly data_zone: string;
}

export interface DigitalEmployeeItem {
  readonly id: string;
  readonly code: string;
  readonly name: string;
  readonly department: string;
  readonly report_to: string;
  readonly current_level: CapabilityLevel;
  readonly target_level: CapabilityLevel;
  readonly service_user_id: string | null;
  readonly skill_markdown: string;
  readonly allowed_tools: readonly string[];
  readonly allowed_kbs: readonly string[];
  readonly model_policy: ModelPolicy;
  readonly schedule_cron: string | null;
  readonly is_enabled: boolean;
  readonly max_steps: number;
  readonly max_tokens: number;
  readonly related_route: string | null;
  readonly metadata_json: Readonly<Record<string, unknown>>;
  readonly has_deterministic_workflow: boolean;
  readonly pending_drafts_count: number;
  readonly total_runs_count: number;
  readonly last_run_status: string | null;
  readonly last_run_at: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface DigitalEmployeeListResponse {
  readonly items: readonly DigitalEmployeeItem[];
  readonly available_tools: readonly ToolCatalogOption[];
}

export interface AgentRunItem {
  readonly id: string;
  readonly employee_code: string;
  readonly employee_name: string;
  readonly department: string;
  readonly trigger_type: string;
  readonly triggered_by_user_id: string | null;
  readonly input_payload: Readonly<Record<string, unknown>>;
  readonly status: AgentRunStatus;
  readonly output_summary: string | null;
  readonly structured_output: Readonly<Record<string, unknown>>;
  readonly draft_action_type: string | null;
  readonly draft_payload: Readonly<Record<string, unknown>> | null;
  readonly reviewed_by_user_id: string | null;
  readonly reviewed_at: string | null;
  readonly token_usage: Readonly<Record<string, unknown>>;
  readonly error_message: string | null;
  readonly duration_ms: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface AgentRunListResponse {
  readonly items: readonly AgentRunItem[];
  readonly total: number;
}

async function parseErr(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function fetchDigitalEmployees(): Promise<DigitalEmployeeListResponse> {
  const res = await authFetch("/api/digital-employees");
  if (!res.ok) throw new Error(await parseErr(res, "获取数字员工列表失败"));
  return (await res.json()) as DigitalEmployeeListResponse;
}

export async function updateDigitalEmployee(
  code: string,
  payload: Partial<{
    name: string;
    department: string;
    report_to: string;
    current_level: CapabilityLevel;
    target_level: CapabilityLevel;
    skill_markdown: string;
    allowed_tools: string[];
    allowed_kbs: string[];
    model_policy: ModelPolicy;
    schedule_cron: string | null;
    is_enabled: boolean;
    max_steps: number;
    max_tokens: number;
  }>,
): Promise<DigitalEmployeeItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "保存数字员工配置失败"));
  return (await res.json()) as DigitalEmployeeItem;
}

export async function runDigitalEmployee(
  code: string,
  payload: {
    project_code?: string;
    prompt?: string;
    min_overdue_days?: number;
    force_draft?: boolean;
  },
): Promise<AgentRunItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "数字员工试跑失败"));
  return (await res.json()) as AgentRunItem;
}

export async function fetchAgentRuns(params?: {
  employee_code?: string;
  status?: string;
  limit?: number;
}): Promise<AgentRunListResponse> {
  const sp = new URLSearchParams();
  if (params?.employee_code) sp.set("employee_code", params.employee_code);
  if (params?.status && params.status !== "all") sp.set("status", params.status);
  sp.set("limit", String(params?.limit ?? 60));
  const res = await authFetch(`/api/digital-employees/runs?${sp.toString()}`);
  if (!res.ok) throw new Error(await parseErr(res, "获取执行历史失败"));
  return (await res.json()) as AgentRunListResponse;
}

export async function reviewAgentRun(
  runId: string,
  payload: { decision: "approve" | "reject"; comment?: string },
): Promise<AgentRunItem> {
  const res = await authFetch(
    `/api/digital-employees/runs/${encodeURIComponent(runId)}/review`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "草稿审批失败"));
  return (await res.json()) as AgentRunItem;
}

export function useDigitalEmployeesQuery() {
  return useQuery({
    queryKey: ["digital-employees", "list"],
    queryFn: fetchDigitalEmployees,
  });
}

export function useAgentRunsQuery(params?: {
  employee_code?: string;
  status?: string;
  limit?: number;
}) {
  return useQuery({
    queryKey: ["digital-employees", "runs", params ?? {}],
    queryFn: () => fetchAgentRuns(params),
  });
}

export function useInvalidateDigitalEmployees() {
  const qc = useQueryClient();
  return async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["digital-employees"] }),
      qc.invalidateQueries({ queryKey: ["workspace", "home"] }),
    ]);
  };
}
