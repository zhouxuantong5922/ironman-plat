import { useQuery, useQueryClient } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type CapabilityLevel = "L1" | "L2" | "L3" | "L4";
export type ModelPolicy = "local_only" | "masked_cloud" | "auto";
export type PlanTriggerMode = "cron" | "event" | "manual";
export type AgentRunStatus =
  | "running"
  | "completed"
  | "failed"
  | "draft_pending_review"
  | "approved"
  | "approved_with_edit"
  | "rejected";
export type ReviewDecisionInput =
  | "approved"
  | "approved_with_edit"
  | "rejected";
export type ReviewFeedbackTag =
  | "threshold_too_sensitive"
  | "data_mismatch"
  | "missing_item"
  | "tone_format"
  | "hallucination"
  | "other";
export type DispatchStatus =
  | "not_required"
  | "pending"
  | "dispatched"
  | "failed"
  | "skipped_disabled";

export interface ToolCatalogOption {
  readonly name: string;
  readonly title: string;
  readonly description: string;
  readonly category: string;
  readonly data_zone: string;
}

export interface EmployeeQuality7dStats {
  readonly total_reviewed: number;
  readonly approved_count: number;
  readonly edited_count: number;
  readonly rejected_count: number;
  readonly approved_rate: number;
  readonly edited_rate: number;
  readonly rejected_rate: number;
  readonly top_reject_tags: readonly string[];
}

export interface EmployeePlanItem {
  readonly id: string;
  readonly employee_code: string;
  readonly plan_key: string;
  readonly plan_name: string;
  readonly workflow_key: string;
  readonly trigger_mode: PlanTriggerMode;
  readonly schedule_cron: string | null;
  readonly timezone: string;
  readonly skip_weekends: boolean;
  readonly params_json: Readonly<Record<string, unknown>>;
  readonly delivery_policy_json: Readonly<Record<string, unknown>>;
  readonly steps_json: readonly Readonly<Record<string, unknown>>[];
  readonly is_enabled: boolean;
  readonly last_run_at: string | null;
  readonly last_run_status: string | null;
  readonly consecutive_failures: number;
  readonly paused_reason: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface EmployeePlanListResponse {
  readonly items: readonly EmployeePlanItem[];
}

export interface RuntimeSwitchesResponse {
  readonly ai_scheduler_enabled: boolean;
  readonly ai_dingtalk_dispatch_enabled: boolean;
  readonly updated_by: string;
  readonly updated_at: string;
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
  readonly plans: readonly EmployeePlanItem[];
  readonly quality_7d: EmployeeQuality7dStats;
  readonly active_revision_no: number;
  readonly few_shot_examples: readonly Readonly<Record<string, unknown>>[];
  readonly created_at: string;
  readonly updated_at: string;
}

export interface EmployeeRevisionItem {
  readonly id: string;
  readonly employee_code: string;
  readonly version_no: number;
  readonly skill_markdown: string;
  readonly allowed_tools: readonly string[];
  readonly allowed_kbs: readonly string[];
  readonly model_policy: ModelPolicy;
  readonly default_provider_key: string | null;
  readonly few_shot_examples: readonly Readonly<Record<string, unknown>>[];
  readonly change_note: string;
  readonly created_by_user_id: string | null;
  readonly created_at: string;
}

export interface EmployeeRevisionListResponse {
  readonly active_revision_no: number;
  readonly items: readonly EmployeeRevisionItem[];
}

export interface PromoteFewShotResponse {
  readonly employee_code: string;
  readonly example: Readonly<Record<string, unknown>>;
  readonly total_examples: number;
  readonly active_revision_no: number;
  readonly idempotent_updated: boolean;
}

export interface TuningRecommendation {
  readonly level: "info" | "warn" | "action";
  readonly code: string;
  readonly title: string;
  readonly detail: string;
}

export interface EmployeeDiagnosticsResponse {
  readonly employee_code: string;
  readonly days: number;
  readonly total_runs: number;
  readonly total_reviewed: number;
  readonly approved_count: number;
  readonly edited_count: number;
  readonly rejected_count: number;
  readonly approved_rate: number;
  readonly edited_rate: number;
  readonly rejected_rate: number;
  readonly avg_duration_ms: number;
  readonly feedback_tag_counts: Readonly<Record<string, number>>;
  readonly recommendations: readonly TuningRecommendation[];
}

export interface EvalCaseItem {
  readonly id: string;
  readonly employee_code: string;
  readonly case_key: string;
  readonly title: string;
  readonly workflow_key: string;
  readonly input_payload: Readonly<Record<string, unknown>>;
  readonly expected_assertions: Readonly<Record<string, unknown>>;
  readonly is_enabled: boolean;
  readonly last_eval_passed: boolean | null;
  readonly last_eval_score: number | null;
  readonly last_eval_at: string | null;
  readonly created_by_user_id: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface EvalCaseListResponse {
  readonly items: readonly EvalCaseItem[];
}

export interface EvalRunItem {
  readonly id: string;
  readonly employee_code: string;
  readonly run_mode: "shadow_ab" | "golden_suite";
  readonly baseline_config_json: Readonly<Record<string, unknown>>;
  readonly candidate_config_json: Readonly<Record<string, unknown>>;
  readonly baseline_result_json: Readonly<Record<string, unknown>>;
  readonly candidate_result_json: Readonly<Record<string, unknown>>;
  readonly pass_rate_pct: number;
  readonly passed_count: number;
  readonly total_count: number;
  readonly triggered_by_user_id: string | null;
  readonly duration_ms: number;
  readonly created_at: string;
}

export interface EvalRunListResponse {
  readonly items: readonly EvalRunItem[];
}

export type PipelineStepType =
  | "tool_call"
  | "rule_filter"
  | "kb_retrieve"
  | "llm_synthesize"
  | "guardrail_check";

export interface PipelineStepItem {
  step_type: PipelineStepType;
  step_key: string;
  title: string;
  enabled: boolean;
  tool_name?: string;
  args_template?: Record<string, unknown>;
  timeout_sec?: number;
  source_step_key?: string;
  items_path?: string;
  rules?: Array<{ field: string; op: string; value?: unknown }>;
  max_items?: number;
  query_template?: string;
  top_k?: number;
  only_controlled?: boolean;
  prompt_instruction?: string;
  output_schema_key?: string;
  provider_key_override?: string | null;
  max_validation_retries?: number;
  forbid_cad_links?: boolean;
  forbid_secrets?: boolean;
  forbid_sensitive_price_when_restricted?: boolean;
  required_fields?: string[];
}

export interface StepTraceItem {
  readonly step_index: number;
  readonly step_key: string;
  readonly step_type: string;
  readonly title: string;
  readonly status: string;
  readonly input_snapshot: Readonly<Record<string, unknown>>;
  readonly output_snapshot: unknown;
  readonly rendered_prompt: string | null;
  readonly validation_errors: readonly string[];
  readonly retry_count: number;
  readonly duration_ms: number;
  readonly token_usage: Readonly<Record<string, unknown>>;
  readonly mocked: boolean;
  readonly replayed_cached: boolean;
}

export interface DebugSessionItem {
  readonly id: string;
  readonly employee_code: string;
  readonly plan_id: string | null;
  readonly mode: "full_debug" | "replay_from_step" | "single_step";
  readonly replayed_from_session_id: string | null;
  readonly replayed_from_step_index: number | null;
  readonly input_payload: Readonly<Record<string, unknown>>;
  readonly steps_config_json: readonly PipelineStepItem[];
  readonly step_traces_json: readonly StepTraceItem[];
  readonly final_output_json: Readonly<Record<string, unknown>>;
  readonly status: "completed" | "failed" | "blocked_guardrail";
  readonly duration_ms: number;
  readonly triggered_by_user_id: string | null;
  readonly created_at: string;
}

export interface DebugSessionListResponse {
  readonly items: readonly DebugSessionItem[];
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
  readonly plan_id: string | null;
  readonly plan_name: string | null;
  readonly trigger_type: string;
  readonly triggered_by_user_id: string | null;
  readonly input_payload: Readonly<Record<string, unknown>>;
  readonly status: AgentRunStatus;
  readonly output_summary: string | null;
  readonly structured_output: Readonly<Record<string, unknown>>;
  readonly draft_action_type: string | null;
  readonly draft_payload: Readonly<Record<string, unknown>> | null;
  readonly edited_draft_payload: Readonly<Record<string, unknown>> | null;
  readonly review_decision: string | null;
  readonly review_feedback_tag: string | null;
  readonly review_comment: string | null;
  readonly reviewed_by_user_id: string | null;
  readonly reviewed_at: string | null;
  readonly dispatch_status: DispatchStatus;
  readonly dispatched_at: string | null;
  readonly dispatch_receipt: Readonly<Record<string, unknown>>;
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

export async function fetchRuntimeSwitches(): Promise<RuntimeSwitchesResponse> {
  const res = await authFetch("/api/digital-employees/runtime-switches");
  if (!res.ok) throw new Error(await parseErr(res, "获取运行总开关失败"));
  return (await res.json()) as RuntimeSwitchesResponse;
}

export async function updateRuntimeSwitches(payload: {
  ai_scheduler_enabled?: boolean;
  ai_dingtalk_dispatch_enabled?: boolean;
}): Promise<RuntimeSwitchesResponse> {
  const res = await authFetch("/api/digital-employees/runtime-switches", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseErr(res, "更新运行总开关失败"));
  return (await res.json()) as RuntimeSwitchesResponse;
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
    change_note: string;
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
    params_override?: Record<string, unknown>;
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

export async function fetchEmployeePlans(
  code: string,
): Promise<EmployeePlanListResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/plans`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取岗位计划失败"));
  return (await res.json()) as EmployeePlanListResponse;
}

export async function createEmployeePlan(
  code: string,
  payload: {
    plan_key?: string;
    plan_name: string;
    workflow_key: string;
    trigger_mode: PlanTriggerMode;
    schedule_cron?: string | null;
    timezone?: string;
    skip_weekends?: boolean;
    params_json?: Record<string, unknown>;
    delivery_policy_json?: Record<string, unknown>;
    is_enabled?: boolean;
  },
): Promise<EmployeePlanItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/plans`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "新增岗位计划失败"));
  return (await res.json()) as EmployeePlanItem;
}

export async function updateEmployeePlan(
  planId: string,
  payload: Partial<{
    plan_name: string;
    workflow_key: string;
    trigger_mode: PlanTriggerMode;
    schedule_cron: string | null;
    timezone: string;
    skip_weekends: boolean;
    params_json: Record<string, unknown>;
    delivery_policy_json: Record<string, unknown>;
    is_enabled: boolean;
  }>,
): Promise<EmployeePlanItem> {
  const res = await authFetch(
    `/api/digital-employees/plans/${encodeURIComponent(planId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "更新岗位计划失败"));
  return (await res.json()) as EmployeePlanItem;
}

export async function deleteEmployeePlan(planId: string): Promise<void> {
  const res = await authFetch(
    `/api/digital-employees/plans/${encodeURIComponent(planId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseErr(res, "删除岗位计划失败"));
}

export async function runEmployeePlanApi(
  planId: string,
  payload?: {
    project_code?: string;
    prompt?: string;
    force_draft?: boolean;
    params_override?: Record<string, unknown>;
  },
): Promise<AgentRunItem> {
  const res = await authFetch(
    `/api/digital-employees/plans/${encodeURIComponent(planId)}/run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? {}),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "按计划试跑失败"));
  return (await res.json()) as AgentRunItem;
}

export async function resetPlanPauseApi(
  planId: string,
): Promise<EmployeePlanItem> {
  const res = await authFetch(
    `/api/digital-employees/plans/${encodeURIComponent(planId)}/reset-pause`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(await parseErr(res, "解除熔断失败"));
  return (await res.json()) as EmployeePlanItem;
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
  payload: {
    decision: ReviewDecisionInput;
    comment?: string;
    feedback_tag?: ReviewFeedbackTag;
    edited_draft_payload?: Record<string, unknown>;
  },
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

export async function fetchEmployeeRevisions(
  code: string,
): Promise<EmployeeRevisionListResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/revisions`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取版本快照历史失败"));
  return (await res.json()) as EmployeeRevisionListResponse;
}

export async function rollbackEmployeeRevisionApi(
  code: string,
  versionNo: number,
): Promise<DigitalEmployeeItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/revisions/${versionNo}/rollback`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(await parseErr(res, "版本回滚失败"));
  return (await res.json()) as DigitalEmployeeItem;
}

export async function promoteRunToFewShotApi(
  runId: string,
  title?: string,
): Promise<PromoteFewShotResponse> {
  const res = await authFetch(
    `/api/digital-employees/runs/${encodeURIComponent(runId)}/promote-few-shot`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title || undefined }),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "沉淀 Few-Shot 范例失败"));
  return (await res.json()) as PromoteFewShotResponse;
}

export async function deleteFewShotExampleApi(
  code: string,
  exampleId: string,
): Promise<void> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/few-shots/${encodeURIComponent(exampleId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseErr(res, "移除 Few-Shot 范例失败"));
}

export async function fetchEmployeeDiagnostics(
  code: string,
  days = 30,
): Promise<EmployeeDiagnosticsResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/diagnostics?days=${days}`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取岗位诊断失败"));
  return (await res.json()) as EmployeeDiagnosticsResponse;
}

export async function runShadowAbApi(
  code: string,
  payload: {
    plan_id?: string;
    workflow_key?: string;
    project_code?: string;
    prompt?: string;
    force_draft?: boolean;
    baseline_params_override?: Record<string, unknown>;
    candidate_skill_markdown?: string;
    candidate_params_override?: Record<string, unknown>;
    candidate_model_policy?: ModelPolicy;
    candidate_provider_key?: string;
  },
): Promise<EvalRunItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/shadow-ab`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "影子 A/B 试跑失败"));
  return (await res.json()) as EvalRunItem;
}

export async function fetchEvalCases(code: string): Promise<EvalCaseListResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/eval-cases`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取黄金评测用例失败"));
  return (await res.json()) as EvalCaseListResponse;
}

export async function createEvalCaseApi(
  code: string,
  payload: {
    title: string;
    workflow_key: string;
    input_payload: Record<string, unknown>;
    expected_assertions: Record<string, unknown>;
    is_enabled?: boolean;
  },
): Promise<EvalCaseItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/eval-cases`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "新增评测用例失败"));
  return (await res.json()) as EvalCaseItem;
}

export async function updateEvalCaseApi(
  caseId: string,
  payload: Partial<{
    title: string;
    workflow_key: string;
    input_payload: Record<string, unknown>;
    expected_assertions: Record<string, unknown>;
    is_enabled: boolean;
  }>,
): Promise<EvalCaseItem> {
  const res = await authFetch(
    `/api/digital-employees/eval-cases/${encodeURIComponent(caseId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "更新评测用例失败"));
  return (await res.json()) as EvalCaseItem;
}

export async function deleteEvalCaseApi(caseId: string): Promise<void> {
  const res = await authFetch(
    `/api/digital-employees/eval-cases/${encodeURIComponent(caseId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseErr(res, "删除评测用例失败"));
}

export async function runGoldenEvalSuiteApi(
  code: string,
  payload?: {
    candidate_skill_markdown?: string;
    candidate_params_override?: Record<string, unknown>;
    candidate_model_policy?: ModelPolicy;
    candidate_provider_key?: string;
  },
): Promise<EvalRunItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/eval-runs`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? {}),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "运行黄金回归评测失败"));
  return (await res.json()) as EvalRunItem;
}

export async function fetchEvalRuns(
  code: string,
  limit = 15,
): Promise<EvalRunListResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/eval-runs?limit=${limit}`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取评测记录失败"));
  return (await res.json()) as EvalRunListResponse;
}

export async function fetchDefaultStepsApi(
  code: string,
): Promise<{ employee_code: string; steps: PipelineStepItem[] }> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/default-steps`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取默认步骤蓝图失败"));
  return (await res.json()) as { employee_code: string; steps: PipelineStepItem[] };
}

export async function savePlanStepsApi(
  planId: string,
  steps: PipelineStepItem[],
  changeNote?: string,
): Promise<EmployeePlanItem> {
  const res = await authFetch(
    `/api/digital-employees/plans/${encodeURIComponent(planId)}/steps`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ steps, change_note: changeNote || undefined }),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "保存步骤编排失败"));
  return (await res.json()) as EmployeePlanItem;
}

export async function runDebugSessionApi(
  code: string,
  payload: {
    plan_id?: string;
    mode?: "full_debug" | "single_step";
    single_step_index?: number;
    steps_override?: PipelineStepItem[];
    input_payload?: Record<string, unknown>;
    params_override?: Record<string, unknown>;
    mock_step_outputs?: Record<string, unknown>;
    provider_override?: string;
    skill_override?: string;
  },
): Promise<DebugSessionItem> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/debug-run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "白盒调试运行失败"));
  return (await res.json()) as DebugSessionItem;
}

export async function replayDebugSessionApi(
  sessionId: string,
  payload: {
    start_from_step_index: number;
    params_override?: Record<string, unknown>;
    mock_step_outputs?: Record<string, unknown>;
    provider_override?: string;
    skill_override?: string;
    step_prompt_override?: string;
  },
): Promise<DebugSessionItem> {
  const res = await authFetch(
    `/api/digital-employees/debug-sessions/${encodeURIComponent(sessionId)}/replay`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "断点重放失败"));
  return (await res.json()) as DebugSessionItem;
}

export async function fetchDebugSessionsApi(
  code: string,
  limit = 15,
): Promise<DebugSessionListResponse> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/debug-sessions?limit=${limit}`,
  );
  if (!res.ok) throw new Error(await parseErr(res, "获取调试会话历史失败"));
  return (await res.json()) as DebugSessionListResponse;
}

export async function appendSkillCorrectionApi(
  code: string,
  correctionRule: string,
  changeNote?: string,
): Promise<{ employee_code: string; active_revision_no: number; skill_markdown: string }> {
  const res = await authFetch(
    `/api/digital-employees/${encodeURIComponent(code)}/corrections/append-skill`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        correction_rule: correctionRule,
        change_note: changeNote || undefined,
      }),
    },
  );
  if (!res.ok) throw new Error(await parseErr(res, "追加纠偏规则失败"));
  return (await res.json()) as {
    employee_code: string;
    active_revision_no: number;
    skill_markdown: string;
  };
}

export async function promoteToEvalCaseApi(payload: {
  source_type: "agent_run" | "debug_session";
  source_id: string;
  title?: string;
  assertions_override?: Record<string, unknown>;
}): Promise<EvalCaseItem> {
  const res = await authFetch("/api/digital-employees/eval-cases/from-source", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseErr(res, "转为黄金回归用例失败"));
  return (await res.json()) as EvalCaseItem;
}

export function useDigitalEmployeesQuery() {
  return useQuery({
    queryKey: ["digital-employees", "list"],
    queryFn: fetchDigitalEmployees,
  });
}

export function useRuntimeSwitchesQuery() {
  return useQuery({
    queryKey: ["digital-employees", "runtime-switches"],
    queryFn: fetchRuntimeSwitches,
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
