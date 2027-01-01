import { useQuery } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface WorkspaceAlertItem {
  readonly key: string;
  readonly severity: "info" | "warning" | "high" | "critical" | string;
  readonly title: string;
  readonly detail: string;
  readonly count: number;
  readonly route_path: string;
}

export interface WorkspaceDmsApprovalTodo {
  readonly id: string;
  readonly req_no: string;
  readonly action_type: string;
  readonly title: string;
  readonly status: string;
  readonly stage_label: string;
  readonly project_code: string | null;
  readonly project_name: string | null;
  readonly applicant_name: string;
  readonly proposed_version: string;
  readonly assigned_to_me: boolean;
  readonly created_at: string;
  readonly route_path: string;
}

export interface WorkspaceAnomalyTodo {
  readonly id: string;
  readonly source: "ys_anomaly" | "bom_audit" | string;
  readonly rule_code: string;
  readonly severity: string;
  readonly title: string;
  readonly project_code: string | null;
  readonly doc_code: string | null;
  readonly owner_role: string | null;
  readonly owner_name: string | null;
  readonly status: string;
  readonly detected_at: string | null;
  readonly route_path: string;
}

export interface WorkspaceDraftTodo {
  readonly run_id: string;
  readonly employee_code: string;
  readonly employee_name: string;
  readonly department: string;
  readonly draft_action_type: string | null;
  readonly output_summary: string;
  readonly created_at: string;
  readonly route_path: string;
}

export interface WorkspaceMorningBriefing {
  readonly run_id: string;
  readonly employee_code: string;
  readonly employee_name: string;
  readonly department: string;
  readonly trigger_type: string;
  readonly output_summary: string;
  readonly structured_highlights: readonly string[];
  readonly created_at: string;
  readonly route_path: string;
}

export interface WorkspaceHomeCounts {
  readonly dms_approvals: number;
  readonly anomalies: number;
  readonly pending_drafts: number;
  readonly total_todos: number;
  readonly morning_briefings: number;
}

export interface WorkspaceHomeResponse {
  readonly user_id: string;
  readonly user_name: string;
  readonly dept_name: string | null;
  readonly effective_roles: readonly string[];
  readonly can_view_sensitive_cost: boolean;
  readonly can_view_receivables: boolean;
  readonly generated_at: string;
  readonly counts: WorkspaceHomeCounts;
  readonly alerts: readonly WorkspaceAlertItem[];
  readonly dms_approvals: readonly WorkspaceDmsApprovalTodo[];
  readonly anomalies: readonly WorkspaceAnomalyTodo[];
  readonly pending_drafts: readonly WorkspaceDraftTodo[];
  readonly morning_briefings: readonly WorkspaceMorningBriefing[];
}

export interface FederatedMarginSection {
  readonly order_count: number;
  readonly line_count: number;
  readonly order_excl_tax_amt: number | null;
  readonly realized_excl_tax_amt: number | null;
  readonly dyn_mrp_mat_cost: number | null;
  readonly idle_risk_cost: number | null;
  readonly gross_margin_pct: number | null;
  readonly delivery_progress_pct: number | null;
  readonly has_bom: boolean | null;
  readonly latest_order_date: string | null;
  readonly cost_masked: boolean;
  readonly mask_reason: string | null;
}

export interface FederatedReceivablesSection {
  readonly ledger_count: number;
  readonly unpaid_total_amt: number | null;
  readonly overdue_count: number;
  readonly overdue_unpaid_amt: number | null;
  readonly max_overdue_days: number;
  readonly disputed_count: number;
  readonly ar_masked: boolean;
  readonly mask_reason: string | null;
}

export interface FederatedAnomalyEntry {
  readonly id: string;
  readonly source: string;
  readonly rule_code: string;
  readonly severity: string;
  readonly title: string;
  readonly doc_code: string | null;
  readonly owner_name: string | null;
  readonly status: string;
}

export interface FederatedBomSection {
  readonly open_bom_issues: number;
  readonly open_ys_anomalies: number;
  readonly items: readonly FederatedAnomalyEntry[];
}

export interface FederatedDmsDocRef {
  readonly id: string;
  readonly doc_code: string;
  readonly title: string;
  readonly current_version: string;
  readonly file_name: string;
  readonly is_protected_source: boolean;
}

export interface FederatedDmsChecklistItem {
  readonly rule_code: string;
  readonly name: string;
  readonly project_subdir: string;
  readonly is_required: boolean;
  readonly satisfied: boolean;
  readonly matched_count: number;
  readonly min_count: number;
  readonly matched_docs: readonly FederatedDmsDocRef[];
}

export interface FederatedDmsCompletenessSection {
  readonly required_total: number;
  readonly required_met: number;
  readonly optional_total: number;
  readonly optional_met: number;
  readonly completion_rate: number;
  readonly is_complete: boolean;
  readonly items: readonly FederatedDmsChecklistItem[];
  readonly source_download_blocked: boolean;
}

export interface ProjectFederatedResponse {
  readonly project_code: string;
  readonly project_name: string;
  readonly customer_name: string | null;
  readonly business_line: string | null;
  readonly found_in_erp: boolean;
  readonly found_in_dms: boolean;
  readonly generated_at: string;
  readonly margin: FederatedMarginSection;
  readonly receivables: FederatedReceivablesSection;
  readonly bom_and_anomalies: FederatedBomSection;
  readonly dms_completeness: FederatedDmsCompletenessSection;
}

export async function fetchWorkspaceHome(
  limit = 20,
  signal?: AbortSignal,
): Promise<WorkspaceHomeResponse> {
  const res = await authFetch(`/api/workspace/home?limit=${limit}`, { signal });
  if (!res.ok) {
    throw new Error(`工作台首页数据加载失败 (HTTP ${res.status})`);
  }
  return (await res.json()) as WorkspaceHomeResponse;
}

export async function fetchProjectFederated(
  projectCode: string,
  signal?: AbortSignal,
): Promise<ProjectFederatedResponse> {
  const encoded = encodeURIComponent(projectCode.trim());
  const res = await authFetch(`/api/workspace/projects/${encoded}/federated`, {
    signal,
  });
  if (!res.ok) {
    throw new Error(`项目联邦视图查询失败 (HTTP ${res.status})`);
  }
  return (await res.json()) as ProjectFederatedResponse;
}

export function useWorkspaceHomeQuery(limit = 20) {
  return useQuery({
    queryKey: ["workspace", "home", limit],
    queryFn: ({ signal }) => fetchWorkspaceHome(limit, signal),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useProjectFederatedQuery(projectCode: string | null) {
  const clean = projectCode?.trim() || "";
  return useQuery({
    queryKey: ["workspace", "project-federated", clean],
    queryFn: ({ signal }) => fetchProjectFederated(clean, signal),
    enabled: clean.length > 0,
    staleTime: 30_000,
    retry: 1,
  });
}

export type CopilotActionType =
  | "ask"
  | "project_federated"
  | "margin_attribution"
  | "dms_completeness"
  | "bom_check"
  | "material_lookup";

export interface CopilotTableBlock {
  readonly key: string;
  readonly title: string;
  readonly route_path: string;
  readonly summary_kpis: readonly { readonly label: string; readonly value: string }[];
  readonly columns: readonly string[];
  readonly rows: readonly (readonly string[])[];
}

export interface CopilotAskRequest {
  readonly question?: string;
  readonly action?: CopilotActionType;
  readonly pathname: string;
  readonly domain_title?: string;
  readonly project_code?: string;
  readonly material_code?: string;
}

export interface CopilotAskResponse {
  readonly answer: string;
  readonly action: string;
  readonly resolved_project_code: string | null;
  readonly tools_used: readonly string[];
  readonly tables: readonly CopilotTableBlock[];
  readonly suggested_links: readonly { readonly label: string; readonly route: string }[];
  readonly latency_ms: number;
}

export async function askGlobalCopilot(
  payload: CopilotAskRequest,
): Promise<CopilotAskResponse> {
  const res = await authFetch("/api/workspace/copilot/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`AI 副驾驶调用失败 (HTTP ${res.status})`);
  }
  return (await res.json()) as CopilotAskResponse;
}
