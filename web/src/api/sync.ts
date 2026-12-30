import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface SyncStatusSummary {
  readonly watermarks_count: number;
  readonly unit_configs_count: number;
  readonly anomalies_count: number;
  readonly open_anomalies_count: number;
  readonly backfill_jobs_count: number;
  readonly logs_count: number;
  readonly records_count: number;
  readonly org_members_count: number;
  readonly contracts_count: number;
  readonly purchase_orders_count: number;
  readonly cost_ledgers_count: number;
  readonly running_units?: number;
  readonly queued_units?: number;
  readonly partial_units?: number;
  readonly failed_units?: number;
  readonly worker_heartbeat_at?: string | null;
  readonly worker_online?: boolean;
}

export interface SyncStatusResponse {
  readonly enabled: boolean;
  readonly mode: string;
  readonly qps_limit: number;
  readonly max_pages: number;
  readonly node_env: string;
  readonly credentials_configured: boolean;
  readonly guard_message: string;
  readonly summary: SyncStatusSummary;
}

export interface SyncWatermarkItem {
  readonly id: string;
  readonly domain: string;
  readonly domain_title: string;
  readonly sync_mode: string;
  readonly cursor: string | null;
  readonly last_synced_at: string | null;
  readonly status: string;
  readonly record_count: number;
  readonly remote_total: number | null;
  readonly deleted_count?: number;
  readonly doc_count?: number | null;
  readonly last_error: string | null;
  readonly created_at: string;
  readonly updated_at: string;
  readonly backfill_done?: boolean | null;
  readonly backfill_next_page?: number | null;
  readonly auto_sync_enabled?: boolean | null;
  readonly interval_minutes?: number | null;
  readonly next_run_at?: string | null;
  readonly last_run_message?: string | null;
  readonly live_supported?: boolean;
  readonly diff_state?: string;
  readonly diff_rows?: number | null;
  readonly sync_hint?: string;
  readonly recommended_mode?: string;
  readonly current_slice_month?: string | null;
  readonly slice_capable?: boolean;
  readonly slice_range_start?: string | null;
  readonly slice_range_end?: string | null;
  readonly sync_phase?: string | null;
  readonly sync_started_at?: string | null;
  readonly progress_pages?: number | null;
  readonly progress_total_pages?: number | null;
  readonly progress_rows?: number | null;
  readonly eta_seconds?: number | null;
  readonly sync_category?: string;
  readonly upstream_anchor_table?: string | null;
  readonly dependency_hint?: string;
  readonly reconcile_enabled?: boolean;
  readonly reconcile_purge_days_default?: number;
  readonly isolated_count?: number;
  readonly frozen_count?: number;
  // [YS_SYNC_UPGRADE_V2]
  readonly inc_tier?: "A" | "B" | "C" | "D" | string;
  readonly inc_filter_mode?: string;
  readonly sync_channel?: "fast" | "night_slow" | "snapshot" | string;
}

export interface SyncWatermarkListResponse {
  readonly data: readonly SyncWatermarkItem[];
  readonly total: number;
}

export interface SyncUnitConfigItem {
  readonly id: string;
  readonly auto_sync_enabled: boolean;
  readonly interval_minutes: number;
  readonly backfill_next_page: number;
  readonly backfill_done: boolean;
  readonly backfill_started_at: string | null;
  readonly remote_total: number | null;
  readonly visible_columns: string | null;
  readonly extra_params: string | null;
  readonly last_run_message: string | null;
  readonly last_run_at: string | null;
  readonly next_run_at: string | null;
  readonly updated_at: string;
}

export interface SyncUnitConfigUpdateRequest {
  readonly auto_sync_enabled?: boolean;
  readonly interval_minutes?: number;
  readonly backfill_next_page?: number;
  readonly backfill_done?: boolean;
  readonly visible_columns?: string | null;
  readonly extra_params?: string | null;
}

export interface SyncSettingsItem {
  readonly id: string;
  readonly dev_open_api_enabled: boolean;
  readonly sync_source: "mock" | "openapi" | string;
  readonly qps_limit: number;
  readonly max_pages_per_run: number;
  readonly page_size: number;
  readonly auto_notify_on_anomaly: boolean;
  readonly auto_sync_enabled: boolean;
  readonly default_interval_minutes: number;
  readonly updated_by: string | null;
  readonly updated_at: string;
  readonly env_sync_enabled: boolean;
  readonly env_sync_mode: string;
  // [YS_SYNC_CONTROL_PLANE_V3] [YS_SYNC_V4_GOVERNANCE]
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused" | string;
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
  readonly freeze_grace_days?: number;
  readonly daytime_qps_limit?: number;
  readonly night_qps_limit?: number;
  readonly night_reconcile_enabled?: boolean;
  readonly weekday_reconcile_window_days?: number;
  readonly sync_time_scope_mode?: "all" | "since_year" | "recent_months" | string;
  readonly sync_time_scope_value?: number;
}

export interface SyncSettingsUpdateRequest {
  readonly dev_open_api_enabled?: boolean;
  readonly sync_source?: "mock" | "openapi";
  readonly qps_limit?: number;
  readonly max_pages_per_run?: number;
  readonly page_size?: number;
  readonly auto_notify_on_anomaly?: boolean;
  readonly auto_sync_enabled?: boolean;
  readonly default_interval_minutes?: number;
  readonly worker_channel_mode?: "auto" | "fast" | "slow" | "paused";
  readonly fast_channel_start_hour?: number;
  readonly fast_channel_end_hour?: number;
  readonly worker_poll_seconds?: number;
  readonly freeze_grace_days?: number;
  readonly daytime_qps_limit?: number;
  readonly night_qps_limit?: number;
  readonly night_reconcile_enabled?: boolean;
  readonly weekday_reconcile_window_days?: number;
  readonly sync_time_scope_mode?: "all" | "since_year" | "recent_months";
  readonly sync_time_scope_value?: number;
}

export interface PageMeta {
  readonly page: number;
  readonly page_size: number;
  readonly total: number;
  readonly total_pages: number;
}

export interface SyncLogItem {
  readonly id: string;
  readonly batch_no: string;
  readonly domain: string;
  readonly domain_title?: string;
  readonly mode: string;
  readonly idempotency_key: string;
  readonly record_count: number;
  readonly duration_ms: number;
  readonly status: string;
  readonly message: string | null;
  readonly operator_id: string | null;
  readonly created_at: string;
}

export interface SyncLogPageResponse {
  readonly data: readonly SyncLogItem[];
  readonly meta: PageMeta;
}

export interface SyncAnomalyItem {
  readonly id: string;
  readonly fingerprint: string;
  readonly rule_code: string;
  readonly severity: string;
  readonly domain_group: string;
  readonly unit_key: string;
  readonly unit_title: string;
  readonly doc_code: string | null;
  readonly project_code: string | null;
  readonly title: string;
  readonly detail: string;
  readonly upstream_impact: string;
  readonly downstream_impact: string;
  readonly owner_role: string;
  readonly owner_name: string | null;
  readonly assignee_user_id: string | null;
  readonly assignee_user_name: string | null;
  readonly notification_status: string;
  readonly notified_at: string | null;
  readonly status: string;
  readonly detected_at: string;
  readonly updated_at: string;
}

export interface SyncAnomalyPageResponse {
  readonly data: readonly SyncAnomalyItem[];
  readonly meta: PageMeta;
}

export interface SyncBackfillJobItem {
  readonly id: string;
  readonly status: string;
  readonly mode: string;
  readonly scope: string;
  readonly round: number;
  readonly pages_per_cycle: number;
  readonly current_unit_key: string | null;
  readonly current_unit_title: string | null;
  readonly total_fetched: number;
  readonly total_inserted: number;
  readonly total_updated: number;
  readonly total_skipped_rows: number;
  readonly message: string;
  readonly snapshot_json: string;
  readonly heartbeat_at: string;
  readonly started_at: string;
  readonly finished_at: string | null;
  readonly updated_at: string;
}

export interface SyncBackfillStartRequest {
  readonly unit_key: string;
  readonly start_time?: string | null;
  readonly end_time?: string | null;
  readonly pages_per_cycle?: number;
  readonly mode?: "single_pass" | "until_all_done";
  readonly scope?: string;
}

export interface SyncRecordItem {
  readonly id: string;
  readonly domain_group: string;
  readonly unit_key: string;
  readonly row_uid: string;
  readonly doc_id: string | null;
  readonly line_id: string | null;
  readonly doc_code: string;
  readonly doc_date: string | null;
  readonly pubts: string | null;
  readonly status: string | null;
  readonly sync_status?: string;
  readonly is_frozen?: boolean;
  readonly frozen_at?: string | null;
  readonly last_reconciled_at?: string | null;
  readonly biz_key?: string | null;
  readonly anchor_key?: string | null;
  readonly org_name: string | null;
  readonly partner_name: string | null;
  readonly project_code: string | null;
  readonly owner_name: string | null;
  readonly material_code: string | null;
  readonly material_name: string | null;
  readonly qty: number;
  readonly amount: number;
  readonly is_mock: boolean;
  readonly raw_payload: string | null;
  readonly synced_at: string;
}

export interface SyncRecordPageResponse {
  readonly data: readonly SyncRecordItem[];
  readonly meta: PageMeta;
}

export interface SyncTopologyNode {
  readonly unit_key: string;
  readonly title: string;
  readonly domain_group: string;
  readonly local_rows: number;
  readonly remote_total: number | null;
  readonly status: string;
  readonly sync_mode: string;
  readonly auto_sync_enabled: boolean;
  readonly backfill_done: boolean;
  readonly open_anomalies: number;
  readonly open_sync_errors: number;
  readonly open_data_health_issues: number;
  readonly last_synced_at: string | null;
}

export interface SyncTopologyEdge {
  readonly id: string;
  readonly source: string;
  readonly target: string;
  readonly kind: "explicit" | "ambiguous" | "engineering";
  readonly label: string;
  readonly join_fields: string;
}

export interface SyncTopologyDomainSummary {
  readonly key: string;
  readonly label: string;
  readonly unit_count: number;
  readonly local_rows: number;
  readonly open_anomalies: number;
}

export interface SyncTopologyResponse {
  readonly data: {
    readonly total_nodes: number;
    readonly total_edges: number;
    readonly total_local_rows: number;
  };
  readonly domains: readonly SyncTopologyDomainSummary[];
  readonly nodes: readonly SyncTopologyNode[];
  readonly edges: readonly SyncTopologyEdge[];
}

export type JoinExportPresetKey =
  | "sales_order_bom"
  | "sales_order_project_cost"
  | "purchase_order_vendor_cost"
  | "production_order_bom";

export interface JoinExportPresetMeta {
  readonly key: JoinExportPresetKey;
  readonly title: string;
  readonly left_unit: string;
  readonly right_units: readonly string[];
  readonly join_rule: string;
  readonly description: string;
  readonly column_count: number;
  readonly default_part_size: number;
}

export interface JoinExportPreviewRequest {
  readonly preset: JoinExportPresetKey;
  readonly dateFrom?: string;
  readonly dateTo?: string;
  readonly projectCode?: string;
  readonly search?: string;
  readonly joinMode?: "left" | "inner";
  readonly partSize?: number;
}

export interface JoinExportPartRange {
  readonly part: number;
  readonly from_row: number;
  readonly to_row: number;
  readonly row_count: number;
}

export interface JoinExportOrderReconcileSummary {
  readonly unique_order_count: number;
  readonly matched_order_count: number;
  readonly missing_order_count: number;
  readonly missing_sample_orders: readonly {
    readonly doc_code?: string;
    readonly doc_date?: string;
    readonly status?: string;
    readonly partner_name?: string;
    readonly project_code?: string;
    readonly project_name?: string;
    readonly dept_name?: string;
    readonly owner_name?: string;
    readonly material_code?: string;
    readonly material_name?: string;
    readonly amount?: number;
  }[];
}

export interface JoinExportPreviewData {
  readonly preset: JoinExportPresetKey;
  readonly column_count: number;
  readonly left_count: number;
  readonly matched_left_count: number;
  readonly unmatched_left_count: number;
  readonly total_rows: number;
  readonly part_size: number;
  readonly total_pages: number;
  readonly total_parts: number;
  readonly parts: readonly JoinExportPartRange[];
  readonly reconciliation?: JoinExportOrderReconcileSummary | null;
}

export interface JoinExportGeneratedFile {
  readonly file_key: string;
  readonly kind: "volume" | "reconcile";
  readonly part: number | null;
  readonly filename: string;
  readonly from_row: number;
  readonly to_row: number;
  readonly row_count: number;
  readonly size_bytes: number;
}

export interface JoinExportJobData {
  readonly job_id: string;
  readonly preset: JoinExportPresetKey;
  readonly preset_title: string;
  readonly status: "running" | "completed" | "failed";
  readonly progress_pct: number;
  readonly stage_label: string;
  readonly part_size: number;
  readonly column_count: number;
  readonly left_count: number;
  readonly matched_left_count: number;
  readonly unmatched_left_count: number;
  readonly total_rows: number;
  readonly completed_parts: number;
  readonly total_parts: number;
  readonly generated_rows: number;
  readonly files: readonly JoinExportGeneratedFile[];
  readonly reconciliation?: JoinExportOrderReconcileSummary | null;
  readonly error?: string | null;
  readonly created_at: string;
  readonly finished_at?: string | null;
}

export interface SyncTriggerRequest {
  readonly mode?: "incremental" | "full" | "range" | "diff";
  readonly startTime?: string;
  readonly endTime?: string;
  readonly maxPages?: number;
  readonly max_pages?: number;
  readonly sliceStartMonth?: string;
  readonly sliceEndMonth?: string;
  readonly background?: boolean;
}

export interface SyncConfirmBackfillResponse {
  readonly domain: string;
  readonly backfill_done: boolean;
  readonly local_total: number;
  readonly remote_total: number | null;
  readonly cursor: string | null;
  readonly message: string;
}

export interface SyncStopResponse {
  readonly domain: string;
  readonly stopped: boolean;
  readonly message: string;
}

export interface SyncTriggerResponse {
  readonly domain: string;
  readonly mode: string;
  readonly sync_strategy: string;
  readonly synced_pages: number;
  readonly fetched_rows: number;
  readonly upserted_rows: number;
  readonly has_more?: boolean;
  readonly local_total?: number;
  readonly remote_total?: number | null;
  readonly batch_no: string;
  readonly status: string;
  readonly message: string;
}

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errJson = (await response.json()) as { detail?: unknown };
      if (typeof errJson?.detail === "string") {
        detail = errJson.detail;
      } else if (errJson?.detail) {
        detail = JSON.stringify(errJson.detail);
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function fmtDateTime(val: string | null | undefined): string {
  if (!val) return "—";
  const trimmed = val.trim();
  // PostgreSQL timestamp without time zone 存储为 UTC 无时区字符串，补齐 Z 后按北京时间 (CST, UTC+8) 渲染
  const normalized = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(
    trimmed,
  )
    ? `${trimmed.replace(" ", "T")}Z`
    : trimmed;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return val;
  return d.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}

// --- Query fetchers ---

export async function fetchSyncStatus(
  signal?: AbortSignal,
): Promise<SyncStatusResponse> {
  const res = await authFetch("/api/sync/status", { signal });
  return parseJsonOrThrow<SyncStatusResponse>(res);
}

export async function fetchWatermarks(
  params?: { domain?: string; status?: string },
  signal?: AbortSignal,
): Promise<SyncWatermarkListResponse> {
  const sp = new URLSearchParams();
  if (params?.domain) sp.set("domain", params.domain);
  if (params?.status && params.status !== "all") sp.set("status", params.status);
  const qs = sp.toString();
  const res = await authFetch(`/api/sync/watermarks${qs ? `?${qs}` : ""}`, {
    signal,
  });
  return parseJsonOrThrow<SyncWatermarkListResponse>(res);
}

export async function fetchUnitConfigs(
  signal?: AbortSignal,
): Promise<readonly SyncUnitConfigItem[]> {
  const res = await authFetch("/api/sync/unit-configs", { signal });
  const body = await parseJsonOrThrow<{ data: SyncUnitConfigItem[] }>(res);
  return body.data;
}

export async function updateUnitConfigApi(
  unitKey: string,
  payload: SyncUnitConfigUpdateRequest,
): Promise<SyncUnitConfigItem> {
  const res = await authFetch(
    `/api/sync/unit-configs/${encodeURIComponent(unitKey)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: SyncUnitConfigItem }>(res);
  return body.data;
}

export async function fetchSyncSettings(
  signal?: AbortSignal,
): Promise<SyncSettingsItem> {
  const res = await authFetch("/api/sync/settings", { signal });
  const body = await parseJsonOrThrow<{ data: SyncSettingsItem }>(res);
  return body.data;
}

export async function updateSyncSettingsApi(
  payload: SyncSettingsUpdateRequest,
): Promise<SyncSettingsItem> {
  const res = await authFetch("/api/sync/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: SyncSettingsItem }>(res);
  return body.data;
}

export interface SyncLogsQueryParams {
  readonly page: number;
  readonly page_size: number;
  readonly domain?: string;
  readonly status?: string;
  readonly mode?: string;
}

export async function fetchSyncLogs(
  params: SyncLogsQueryParams,
  signal?: AbortSignal,
): Promise<SyncLogPageResponse> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.page_size),
  });
  if (params.domain && params.domain !== "all") sp.set("domain", params.domain);
  if (params.status && params.status !== "all") sp.set("status", params.status);
  if (params.mode && params.mode !== "all") sp.set("mode", params.mode);
  const res = await authFetch(`/api/sync/logs?${sp.toString()}`, { signal });
  return parseJsonOrThrow<SyncLogPageResponse>(res);
}

export interface SyncAnomaliesQueryParams {
  readonly page: number;
  readonly page_size: number;
  readonly status?: string;
  readonly severity?: string;
  readonly domain_group?: string;
  readonly unit_key?: string;
  readonly rule_code?: string;
  readonly owner_role?: string;
  readonly owner_name?: string;
  readonly project_code?: string;
  readonly search?: string;
}

export interface SyncAnomalySummaryKpis {
  readonly total_count: number;
  readonly open_count: number;
  readonly in_progress_count: number;
  readonly resolved_count: number;
  readonly active_count: number;
  readonly high_active_count: number;
  readonly notified_active_count: number;
  readonly resolution_rate_pct: number;
  readonly notify_coverage_pct: number;
  readonly last_updated_at: string | null;
}

export interface SyncAnomalyRoleProgress {
  readonly owner_role: string;
  readonly role_label: string;
  readonly total: number;
  readonly open: number;
  readonly in_progress: number;
  readonly resolved: number;
  readonly notified: number;
  readonly resolution_rate_pct: number;
}

export interface SyncAnomalyRuleProgress {
  readonly rule_code: string;
  readonly rule_label: string;
  readonly severity: string;
  readonly owner_role: string;
  readonly repair_guide: string;
  readonly raw_export_supported: boolean;
  readonly total: number;
  readonly open: number;
  readonly in_progress: number;
  readonly resolved: number;
  readonly resolution_rate_pct: number;
}

export interface SyncAnomalyOwnerProgress {
  readonly owner_name: string;
  readonly owner_role: string;
  readonly role_label: string;
  readonly total: number;
  readonly open: number;
  readonly in_progress: number;
  readonly resolved: number;
  readonly resolution_rate_pct: number;
}

export interface SyncAnomalyMrpGateSnapshot {
  readonly run_id: string;
  readonly run_no: string;
  readonly finished_at: string | null;
  readonly total_issues: number;
  readonly critical_count: number;
  readonly missing_bom_count: number;
  readonly code_mismatch_count: number;
  readonly by_department: Readonly<Record<string, number>>;
  readonly by_owner: Readonly<Record<string, number>>;
}

export interface SyncAnomalySummaryData {
  readonly kpis: SyncAnomalySummaryKpis;
  readonly by_role: readonly SyncAnomalyRoleProgress[];
  readonly by_rule: readonly SyncAnomalyRuleProgress[];
  readonly by_owner: readonly SyncAnomalyOwnerProgress[];
  readonly mrp_gate: SyncAnomalyMrpGateSnapshot | null;
}

export interface SyncAnomalyScanResponse {
  readonly scanned_rules: number;
  readonly active_anomalies: number;
  readonly newly_created: number;
  readonly still_in_progress: number;
  readonly auto_resolved: number;
  readonly duration_ms: number;
  readonly scanned_at: string;
  readonly message: string;
}

export interface SyncAnomalyUpdatePayload {
  readonly status?: "open" | "in_progress" | "resolved";
  readonly owner_role?: string;
  readonly assignee_user_name?: string;
  readonly mark_notified?: boolean;
}

export interface SyncAnomalyBatchUpdatePayload {
  readonly ids?: readonly string[];
  readonly owner_role?: string;
  readonly rule_code?: string;
  readonly owner_name?: string;
  readonly status?: "open" | "in_progress" | "resolved";
  readonly assignee_user_name?: string;
  readonly mark_notified?: boolean;
}

export interface SyncAnomalyBatchUpdateResponse {
  readonly updated_count: number;
  readonly updated_at: string;
  readonly message: string;
}

export interface SyncAnomalyDispatchNoticeResponse {
  readonly matched_count: number;
  readonly matched_ids: readonly string[];
  readonly notice_text: string;
}

export async function fetchSyncAnomalies(
  params: SyncAnomaliesQueryParams,
  signal?: AbortSignal,
): Promise<SyncAnomalyPageResponse> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.page_size),
  });
  if (params.status && params.status !== "all") sp.set("status", params.status);
  if (params.severity && params.severity !== "all") {
    sp.set("severity", params.severity);
  }
  if (params.domain_group && params.domain_group !== "all") {
    sp.set("domain_group", params.domain_group);
  }
  if (params.unit_key && params.unit_key !== "all") {
    sp.set("unit_key", params.unit_key);
  }
  if (params.rule_code && params.rule_code !== "all") {
    sp.set("rule_code", params.rule_code);
  }
  if (params.owner_role && params.owner_role !== "all") {
    sp.set("owner_role", params.owner_role);
  }
  if (params.owner_name?.trim()) {
    sp.set("owner_name", params.owner_name.trim());
  }
  if (params.project_code?.trim()) {
    sp.set("project_code", params.project_code.trim());
  }
  if (params.search?.trim()) sp.set("search", params.search.trim());
  const res = await authFetch(`/api/sync/anomalies?${sp.toString()}`, { signal });
  return parseJsonOrThrow<SyncAnomalyPageResponse>(res);
}

export async function fetchAnomaliesSummaryApi(
  signal?: AbortSignal,
): Promise<SyncAnomalySummaryData> {
  const res = await authFetch("/api/sync/anomalies/summary", { signal });
  const body = await parseJsonOrThrow<{ data: SyncAnomalySummaryData }>(res);
  return body.data;
}

export async function scanAnomaliesApi(): Promise<SyncAnomalyScanResponse> {
  const res = await authFetch("/api/sync/anomalies/scan", { method: "POST" });
  return parseJsonOrThrow<SyncAnomalyScanResponse>(res);
}

export async function updateAnomalyApi(
  anomalyId: string,
  payload: SyncAnomalyUpdatePayload,
): Promise<SyncAnomalyItem> {
  const res = await authFetch(
    `/api/sync/anomalies/${encodeURIComponent(anomalyId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: SyncAnomalyItem }>(res);
  return body.data;
}

export async function batchUpdateAnomaliesApi(
  payload: SyncAnomalyBatchUpdatePayload,
): Promise<SyncAnomalyBatchUpdateResponse> {
  const res = await authFetch("/api/sync/anomalies/batch-update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SyncAnomalyBatchUpdateResponse>(res);
}

export async function fetchAnomalyDispatchNoticeApi(params?: {
  owner_role?: string;
  owner_name?: string;
  rule_code?: string;
}): Promise<SyncAnomalyDispatchNoticeResponse> {
  const sp = new URLSearchParams();
  if (params?.owner_role && params.owner_role !== "all") {
    sp.set("owner_role", params.owner_role);
  }
  if (params?.owner_name?.trim()) {
    sp.set("owner_name", params.owner_name.trim());
  }
  if (params?.rule_code && params.rule_code !== "all") {
    sp.set("rule_code", params.rule_code);
  }
  const qs = sp.toString();
  const res = await authFetch(
    `/api/sync/anomalies/dispatch-notice${qs ? `?${qs}` : ""}`,
  );
  return parseJsonOrThrow<SyncAnomalyDispatchNoticeResponse>(res);
}

export function buildAnomaliesExportUrl(params: {
  status?: string;
  severity?: string;
  owner_role?: string;
  rule_code?: string;
  owner_name?: string;
  unit_key?: string;
  search?: string;
}): string {
  const sp = new URLSearchParams();
  if (params.status && params.status !== "all") sp.set("status", params.status);
  if (params.severity && params.severity !== "all") {
    sp.set("severity", params.severity);
  }
  if (params.owner_role && params.owner_role !== "all") {
    sp.set("owner_role", params.owner_role);
  }
  if (params.rule_code && params.rule_code !== "all") {
    sp.set("rule_code", params.rule_code);
  }
  if (params.owner_name?.trim()) {
    sp.set("owner_name", params.owner_name.trim());
  }
  if (params.unit_key?.trim() && params.unit_key !== "all") {
    sp.set("unit_key", params.unit_key.trim());
  }
  if (params.search?.trim()) sp.set("search", params.search.trim());
  const qs = sp.toString();
  return `/api/sync/anomalies/export${qs ? `?${qs}` : ""}`;
}

export function buildAnomalyRawDocsExportUrl(params?: {
  rule_code?: string;
  owner_name?: string;
  unit_key?: string;
}): string {
  const sp = new URLSearchParams();
  sp.set(
    "rule_code",
    params?.rule_code && params.rule_code !== "all" ? params.rule_code : "all",
  );
  if (params?.owner_name?.trim()) {
    sp.set("owner_name", params.owner_name.trim());
  }
  if (params?.unit_key?.trim() && params.unit_key !== "all") {
    sp.set("unit_key", params.unit_key.trim());
  }
  return `/api/sync/anomalies/export-raw-docs?${sp.toString()}`;
}

export async function resolveAnomalyApi(
  anomalyId: string,
): Promise<SyncAnomalyItem> {
  const res = await authFetch(
    `/api/sync/anomalies/${encodeURIComponent(anomalyId)}/resolve`,
    { method: "PATCH" },
  );
  const body = await parseJsonOrThrow<{ data: SyncAnomalyItem }>(res);
  return body.data;
}

export async function fetchBackfillJobs(
  params?: { status?: string; limit?: number },
  signal?: AbortSignal,
): Promise<readonly SyncBackfillJobItem[]> {
  const sp = new URLSearchParams();
  if (params?.status && params.status !== "all") sp.set("status", params.status);
  if (params?.limit) sp.set("limit", String(params.limit));
  const qs = sp.toString();
  const res = await authFetch(`/api/sync/backfill-jobs${qs ? `?${qs}` : ""}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: SyncBackfillJobItem[] }>(res);
  return body.data;
}

export async function startBackfillJobApi(
  payload: SyncBackfillStartRequest,
): Promise<SyncBackfillJobItem> {
  const res = await authFetch("/api/sync/backfill-jobs/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: SyncBackfillJobItem }>(res);
  return body.data;
}

export async function retryBackfillJobApi(
  jobId: string,
): Promise<SyncBackfillJobItem> {
  const res = await authFetch(
    `/api/sync/backfill-jobs/${encodeURIComponent(jobId)}/retry`,
    { method: "POST" },
  );
  const body = await parseJsonOrThrow<{ data: SyncBackfillJobItem }>(res);
  return body.data;
}

export interface SyncRecordsQueryParams {
  readonly page: number;
  readonly page_size: number;
  readonly domain_group?: string;
  readonly unit_key?: string;
  readonly project_code?: string;
  readonly doc_code?: string;
  readonly search?: string;
  readonly include_raw_payload?: boolean;
}

export async function fetchSyncRecords(
  params: SyncRecordsQueryParams,
  signal?: AbortSignal,
): Promise<SyncRecordPageResponse> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(Math.min(100, Math.max(1, params.page_size))),
  });
  if (params.domain_group && params.domain_group !== "all") {
    sp.set("domain_group", params.domain_group);
  }
  if (params.unit_key && params.unit_key !== "all") {
    sp.set("unit_key", params.unit_key);
  }
  if (params.project_code?.trim()) {
    sp.set("project_code", params.project_code.trim());
  }
  if (params.doc_code?.trim()) sp.set("doc_code", params.doc_code.trim());
  if (params.search?.trim()) sp.set("search", params.search.trim());
  if (params.include_raw_payload) sp.set("include_raw_payload", "true");
  const res = await authFetch(`/api/sync/records?${sp.toString()}`, { signal });
  return parseJsonOrThrow<SyncRecordPageResponse>(res);
}

export async function fetchSyncTopology(
  signal?: AbortSignal,
): Promise<SyncTopologyResponse> {
  const res = await authFetch("/api/sync/topology", { signal });
  return parseJsonOrThrow<SyncTopologyResponse>(res);
}

export async function fetchJoinExportPresets(
  signal?: AbortSignal,
): Promise<readonly JoinExportPresetMeta[]> {
  const res = await authFetch("/api/sync/join-export/presets", { signal });
  const body = await parseJsonOrThrow<{ data: JoinExportPresetMeta[] }>(res);
  return body.data;
}

export async function previewJoinExportApi(
  payload: JoinExportPreviewRequest,
): Promise<JoinExportPreviewData> {
  const res = await authFetch("/api/sync/join-export/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: JoinExportPreviewData }>(res);
  return body.data;
}

export function buildJoinExportDownloadUrl(params: {
  preset: JoinExportPresetKey;
  dateFrom?: string;
  dateTo?: string;
  projectCode?: string;
  search?: string;
  joinMode?: "left" | "inner";
  part: number;
  partSize: number;
}): string {
  const sp = new URLSearchParams({
    preset: params.preset,
    joinMode: params.joinMode ?? "left",
    part: String(params.part),
    partSize: String(params.partSize),
  });
  if (params.dateFrom) sp.set("dateFrom", params.dateFrom);
  if (params.dateTo) sp.set("dateTo", params.dateTo);
  if (params.projectCode?.trim()) {
    sp.set("projectCode", params.projectCode.trim());
  }
  if (params.search?.trim()) sp.set("search", params.search.trim());
  return `/api/sync/join-export/download?${sp.toString()}`;
}

export async function startJoinExportJobApi(
  payload: JoinExportPreviewRequest,
): Promise<JoinExportJobData> {
  const res = await authFetch("/api/sync/join-export/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: JoinExportJobData }>(res);
  return body.data;
}

export async function fetchJoinExportJobApi(
  jobId: string,
  signal?: AbortSignal,
): Promise<JoinExportJobData> {
  const res = await authFetch(
    `/api/sync/join-export/jobs/${encodeURIComponent(jobId)}`,
    { signal },
  );
  const body = await parseJsonOrThrow<{ data: JoinExportJobData }>(res);
  return body.data;
}

export function buildJoinExportJobFileUrl(
  jobId: string,
  fileKey: string,
): string {
  return `/api/sync/join-export/jobs/${encodeURIComponent(jobId)}/files/${encodeURIComponent(fileKey)}`;
}

export async function triggerSyncDomainApi(
  domain: string,
  payload?: SyncTriggerRequest,
  signal?: AbortSignal,
): Promise<SyncTriggerResponse> {
  const res = await authFetch(`/api/sync/trigger/${encodeURIComponent(domain)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload ?? { mode: "incremental" }),
    signal,
  });
  return parseJsonOrThrow<SyncTriggerResponse>(res);
}

// --- TanStack Query hooks ---

export async function stopUnitSyncApi(
  unitKey: string,
  signal?: AbortSignal,
): Promise<SyncStopResponse> {
  const res = await authFetch(`/api/sync/units/${encodeURIComponent(unitKey)}/stop`, {
    method: "POST",
    signal,
  });
  return parseJsonOrThrow<SyncStopResponse>(res);
}

export async function confirmUnitBackfillApi(
  unitKey: string,
  signal?: AbortSignal,
): Promise<SyncConfirmBackfillResponse> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/confirm-backfill`,
    { method: "POST", signal },
  );
  return parseJsonOrThrow<SyncConfirmBackfillResponse>(res);
}

// --- TanStack Query hooks ---

export function useSyncStatusQuery() {
  return useQuery({
    queryKey: ["sync", "status"],
    queryFn: ({ signal }) => fetchSyncStatus(signal),
    retry: 1,
    // 总览统计改为水位线行数汇总，5s 轮询开销极低，保证同步过程中的统计展示实时完整
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
  });
}

export function useWatermarksQuery(
  params?: {
    domain?: string;
    status?: string;
  },
  options?: {
    polling?: boolean;
  },
) {
  return useQuery({
    queryKey: ["sync", "watermarks", params],
    queryFn: ({ signal }) => fetchWatermarks(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
    refetchInterval: (query) => {
      if (options?.polling) return 2500;
      const list = query.state.data?.data ?? [];
      if (
        list.some(
          (item) => item.status === "running" || item.status === "queued",
        )
      ) {
        return 2500;
      }
      return false;
    },
  });
}

export function useUnitConfigsQuery() {
  return useQuery({
    queryKey: ["sync", "unit-configs"],
    queryFn: ({ signal }) => fetchUnitConfigs(signal),
    retry: 1,
  });
}

export function useSyncSettingsQuery() {
  return useQuery({
    queryKey: ["sync", "settings"],
    queryFn: ({ signal }) => fetchSyncSettings(signal),
    retry: 1,
  });
}

export function useSyncLogsQuery(params: SyncLogsQueryParams) {
  return useQuery({
    queryKey: ["sync", "logs", params],
    queryFn: ({ signal }) => fetchSyncLogs(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useSyncAnomaliesQuery(params: SyncAnomaliesQueryParams) {
  return useQuery({
    queryKey: ["sync", "anomalies", params],
    queryFn: ({ signal }) => fetchSyncAnomalies(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useAnomalySummaryQuery() {
  return useQuery({
    queryKey: ["sync", "anomalies", "summary"],
    queryFn: ({ signal }) => fetchAnomaliesSummaryApi(signal),
    retry: 1,
  });
}

export function useScanAnomaliesMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => scanAnomaliesApi(),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "anomalies"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
      void qc.invalidateQueries({ queryKey: ["sync", "topology"] });
    },
  });
}

export function useUpdateAnomalyMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: SyncAnomalyUpdatePayload;
    }) => updateAnomalyApi(id, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "anomalies"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
    },
  });
}

export function useBatchUpdateAnomaliesMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: SyncAnomalyBatchUpdatePayload) =>
      batchUpdateAnomaliesApi(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "anomalies"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
    },
  });
}

export function useBackfillJobsQuery(params?: {
  status?: string;
  limit?: number;
}) {
  return useQuery({
    queryKey: ["sync", "backfill-jobs", params],
    queryFn: ({ signal }) => fetchBackfillJobs(params, signal),
    retry: 1,
  });
}

export function useSyncRecordsQuery(params: SyncRecordsQueryParams) {
  return useQuery({
    queryKey: ["sync", "records", params],
    queryFn: ({ signal }) => fetchSyncRecords(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useSyncTopologyQuery() {
  return useQuery({
    queryKey: ["sync", "topology"],
    queryFn: ({ signal }) => fetchSyncTopology(signal),
    retry: 1,
  });
}

export function useJoinExportPresetsQuery(enabled = true) {
  return useQuery({
    queryKey: ["sync", "join-export", "presets"],
    queryFn: ({ signal }) => fetchJoinExportPresets(signal),
    enabled,
    retry: 1,
  });
}

export function useTriggerSyncMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      domain,
      payload,
      signal,
    }: {
      domain: string;
      payload?: SyncTriggerRequest;
      signal?: AbortSignal;
    }) => triggerSyncDomainApi(domain, payload, signal),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync"] });
    },
  });
}

export function useStopUnitSyncMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (domain: string) => stopUnitSyncApi(domain),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync"] });
    },
  });
}

export function useConfirmUnitBackfillMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (domain: string) => confirmUnitBackfillApi(domain),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync"] });
    },
  });
}

export function useUpdateUnitConfigMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      unitKey,
      payload,
    }: {
      unitKey: string;
      payload: SyncUnitConfigUpdateRequest;
    }) => updateUnitConfigApi(unitKey, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "unit-configs"] });
      void qc.invalidateQueries({ queryKey: ["sync", "topology"] });
    },
  });
}

export function useUpdateSyncSettingsMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: SyncSettingsUpdateRequest) =>
      updateSyncSettingsApi(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "settings"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
    },
  });
}

export function useResolveAnomalyMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (anomalyId: string) => resolveAnomalyApi(anomalyId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "anomalies"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
      void qc.invalidateQueries({ queryKey: ["sync", "topology"] });
    },
  });
}

export function useStartBackfillMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: SyncBackfillStartRequest) =>
      startBackfillJobApi(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "backfill-jobs"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
      void qc.invalidateQueries({ queryKey: ["sync", "watermarks"] });
    },
  });
}

export async function fetchDeletedSyncRecords(
  params: {
    page: number;
    page_size: number;
    unit_key?: string;
    search?: string;
  },
  signal?: AbortSignal,
): Promise<SyncRecordPageResponse> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.page_size),
  });
  if (params.unit_key && params.unit_key !== "all") {
    sp.set("unit_key", params.unit_key);
  }
  if (params.search?.trim()) sp.set("search", params.search.trim());
  const res = await authFetch(`/api/sync/deleted-records?${sp.toString()}`, {
    signal,
  });
  return parseJsonOrThrow<SyncRecordPageResponse>(res);
}

export interface SyncDeletedRecordsPurgePreviewUnitItem {
  readonly unit_key: string;
  readonly domain_title: string;
  readonly total_rows: number;
  readonly orphan_rows: number;
  readonly deleted_remote_rows: number;
  readonly duplicate_rows: number;
  readonly status_deleted_rows: number;
}

export interface SyncDeletedRecordsPurgePreviewResponse {
  readonly total_rows: number;
  readonly units: readonly SyncDeletedRecordsPurgePreviewUnitItem[];
  readonly warning_message: string;
}

export async function previewPurgeDeletedSyncRecordsApi(payload: {
  ids?: string[];
  unit_key?: string;
  purge_all?: boolean;
  min_age_days?: number;
}): Promise<SyncDeletedRecordsPurgePreviewResponse> {
  const res = await authFetch("/api/sync/deleted-records/purge-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SyncDeletedRecordsPurgePreviewResponse>(res);
}

export async function restoreDeletedSyncRecordsApi(payload: {
  ids?: string[];
  unit_key?: string;
  restore_all?: boolean;
}): Promise<{
  restored_count: number;
  affected_units: string[];
  message: string;
}> {
  const res = await authFetch("/api/sync/deleted-records/restore", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<{
    restored_count: number;
    affected_units: string[];
    message: string;
  }>(res);
}

export async function purgeDeletedSyncRecordsApi(payload: {
  ids?: string[];
  unit_key?: string;
  purge_all?: boolean;
}): Promise<{ deleted_count: number; message: string }> {
  const res = await authFetch("/api/sync/deleted-records/purge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<{ deleted_count: number; message: string }>(res);
}

export function useDeletedSyncRecordsQuery(
  params: {
    page: number;
    page_size: number;
    unit_key?: string;
    search?: string;
  },
  enabled: boolean,
) {
  return useQuery({
    queryKey: ["sync", "deleted-records", params],
    queryFn: ({ signal }) => fetchDeletedSyncRecords(params, signal),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function usePurgeDeletedRecordsMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      ids?: string[];
      unit_key?: string;
      purge_all?: boolean;
    }) => purgeDeletedSyncRecordsApi(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync"] });
    },
  });
}

export function useRestoreDeletedRecordsMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      ids?: string[];
      unit_key?: string;
      restore_all?: boolean;
    }) => restoreDeletedSyncRecordsApi(payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync"] });
      void qc.invalidateQueries({ queryKey: ["cockpit"] });
      void qc.invalidateQueries({ queryKey: ["gross-margin"] });
      void qc.invalidateQueries({ queryKey: ["receivables"] });
      void qc.invalidateQueries({ queryKey: ["mrp"] });
    },
  });
}

export function useRetryBackfillMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => retryBackfillJobApi(jobId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["sync", "backfill-jobs"] });
      void qc.invalidateQueries({ queryKey: ["sync", "status"] });
    },
  });
}


export interface SyncRegistryItem {
  readonly unit_key: string;
  readonly title: string;
  readonly domain_group: string;
  readonly sync_category: string;
  readonly upstream_anchor_table: string | null;
  readonly join_key_mapping: readonly Record<string, unknown>[];
  readonly anchor_filter_enabled: boolean;
  readonly freeze_condition: Record<string, unknown> | null;
  readonly reconcile: Record<string, unknown>;
  readonly display: { readonly group_label?: string; readonly dependency_hint?: string };
}

export interface SyncRegistryResponse {
  readonly data: readonly SyncRegistryItem[];
  readonly total: number;
}

export interface SyncReconcilePreviewRequest {
  readonly remote_verify?: boolean;
}

export interface SyncReconcileCategoryData {
  readonly count: number;
  readonly samples: readonly Record<string, unknown>[];
}

export interface SyncReconcilePreviewData {
  readonly unit_key: string;
  readonly dry_run: boolean;
  readonly generated_at: string;
  readonly total_active_rows: number;
  readonly would_freeze_count: number;
  readonly soft_deleted_total?: number;
  readonly purgeable_now?: number;
  readonly would_freeze_samples: readonly Record<string, unknown>[];
  readonly categories: Record<string, SyncReconcileCategoryData>;
  readonly upstream_anchor_keys: number;
  readonly terminal_anchor_keys: number;
  readonly remote_check: Record<string, unknown>;
  readonly message: string;
}

export interface SyncReconcilePreviewResponse {
  readonly data: SyncReconcilePreviewData;
}

export interface SyncReconcileExecuteRequest {
  readonly mode: "soft" | "purge";
  readonly categories?: readonly ("orphan" | "deleted_remote" | "duplicate")[];
  readonly purge_days?: number;
  readonly ids?: readonly string[];
  readonly remote_verify?: boolean;
}

export interface SyncReconcileExecuteResponse {
  readonly unit_key: string;
  readonly action: string;
  readonly dry_run: boolean;
  readonly frozen_count: number;
  readonly category_counts: Record<string, number>;
  readonly affected_rows: number;
  readonly purged_rows: number;
  readonly would_freeze_count: number;
  readonly remote_check: Record<string, unknown>;
  readonly audit_id: string;
  readonly message: string;
}

export interface SyncReconcileLogItem {
  readonly id: string;
  readonly unit_key: string;
  readonly action: string;
  readonly category_counts: Record<string, number>;
  readonly affected_rows: number;
  readonly purged_rows: number;
  readonly sql_summary: string | null;
  readonly operator_id: string | null;
  readonly created_at: string | null;
}

export interface SyncReconcileLogListResponse {
  readonly data: readonly SyncReconcileLogItem[];
  readonly total: number;
}

export async function fetchSyncRegistry(
  signal?: AbortSignal,
): Promise<SyncRegistryResponse> {
  const res = await authFetch("/api/sync/registry", { signal });
  return parseJsonOrThrow<SyncRegistryResponse>(res);
}

export async function previewUnitReconcileApi(
  unitKey: string,
  payload?: SyncReconcilePreviewRequest,
  signal?: AbortSignal,
): Promise<SyncReconcilePreviewData> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/reconcile/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload ?? { remote_verify: true }),
      signal,
    },
  );
  const body = await parseJsonOrThrow<SyncReconcilePreviewResponse>(res);
  return body.data;
}

export async function executeUnitReconcileApi(
  unitKey: string,
  payload: SyncReconcileExecuteRequest,
  signal?: AbortSignal,
): Promise<SyncReconcileExecuteResponse> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/reconcile/execute`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return parseJsonOrThrow<SyncReconcileExecuteResponse>(res);
}

export async function fetchUnitReconcileLogsApi(
  unitKey: string,
  limit = 20,
  signal?: AbortSignal,
): Promise<SyncReconcileLogListResponse> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/reconcile/logs?limit=${limit}`,
    { signal },
  );
  return parseJsonOrThrow<SyncReconcileLogListResponse>(res);
}

// [YS_SYNC_UPGRADE_V2]
export interface SyncFastChannelTriggerResponse {
  readonly queued_units: readonly string[];
  readonly skipped_units: readonly string[];
  readonly total_queued: number;
  readonly message: string;
}

export interface SyncZombieCleanupResponse {
  readonly cleaned_watermarks: readonly string[];
  readonly cleaned_watermarks_count: number;
  readonly cleaned_backfill_jobs_count: number;
  readonly rate_limit_reset: boolean;
  readonly active_advisory_locks: number;
  readonly checked_at: string;
  readonly message: string;
}

export async function triggerFastChannelApi(): Promise<SyncFastChannelTriggerResponse> {
  const res = await authFetch("/api/sync/fast-channel/trigger", { method: "POST" });
  return parseJsonOrThrow<SyncFastChannelTriggerResponse>(res);
}

export async function cleanupSyncZombiesApi(
  forceAll = false,
): Promise<SyncZombieCleanupResponse> {
  const res = await authFetch(
    `/api/sync/zombies/cleanup?force_all=${forceAll ? "true" : "false"}`,
    { method: "POST" },
  );
  return parseJsonOrThrow<SyncZombieCleanupResponse>(res);
}

// [YS_SYNC_CONTROL_PLANE_V3]
export interface SyncWorkerPauseResponse {
  readonly paused: boolean;
  readonly worker_channel_mode: string;
  readonly cleaned_watermarks_count: number;
  readonly active_advisory_locks: number;
  readonly message: string;
}

export async function pauseSyncWorkerApi(): Promise<SyncWorkerPauseResponse> {
  const res = await authFetch("/api/sync/worker/pause", { method: "POST" });
  return parseJsonOrThrow<SyncWorkerPauseResponse>(res);
}

export async function resumeSyncWorkerApi(): Promise<SyncWorkerPauseResponse> {
  const res = await authFetch("/api/sync/worker/resume", { method: "POST" });
  return parseJsonOrThrow<SyncWorkerPauseResponse>(res);
}


// [PROD_YS_MANUAL_IMPORT_V1]
export interface ProdImportConnPayload {
  readonly host?: string;
  readonly port?: number;
  readonly database?: string;
  readonly username?: string;
  readonly password?: string;
}

export interface ProdImportStartPayload extends ProdImportConnPayload {
  readonly tables?: readonly string[];
  readonly clear_all_before_import?: boolean;
  readonly auto_refresh_wide_tables?: boolean;
}

export interface LocalSyncClearResponse {
  readonly cleared: boolean;
  readonly target_summary: string;
  readonly cleared_tables: readonly string[];
  readonly message: string;
}

export interface WideTablesRefreshResponse {
  readonly ok: boolean;
  readonly gross_margin_rows: number;
  readonly receivables_rows: number;
  readonly mrp_project_rows: number;
  readonly duration_ms: number;
  readonly refreshed_at: string;
  readonly message: string;
}

export interface ProdImportTableMeta {
  readonly table_name: string;
  readonly label: string;
  readonly default_selected: boolean;
}

export interface ProdImportJobInfo {
  readonly status: "idle" | "running" | "succeeded" | "failed";
  readonly current_table: string | null;
  readonly completed_tables: number;
  readonly total_tables: number;
  readonly total_rows: number;
  readonly per_table_counts: Readonly<Record<string, number>>;
  readonly skipped_tables: readonly string[];
  readonly wide_tables_refresh?: WideTablesRefreshResponse | null;
  readonly started_at: string | null;
  readonly finished_at: string | null;
  readonly elapsed_seconds: number;
  readonly error_message: string | null;
  readonly last_triggered_by: string | null;
  readonly source_summary: string | null;
}

export interface ProdImportStatusResponse {
  readonly allowed: boolean;
  readonly block_reason: string | null;
  readonly password_configured: boolean;
  readonly default_host: string;
  readonly default_port: number;
  readonly default_database: string;
  readonly default_username: string;
  readonly target_summary: string;
  readonly available_tables: readonly ProdImportTableMeta[];
  readonly job: ProdImportJobInfo;
}

export interface ProdImportTestTableRow {
  readonly table_name: string;
  readonly label: string;
  readonly exists: boolean;
  readonly row_count: number;
}

export interface ProdImportTestResponse {
  readonly ok: boolean;
  readonly source_summary: string;
  readonly server_version: string;
  readonly total_rows: number;
  readonly tables: readonly ProdImportTestTableRow[];
  readonly message: string;
}

export interface ProdImportStartResponse {
  readonly started: boolean;
  readonly selected_tables: readonly string[];
  readonly source_summary: string | null;
  readonly message: string;
}

export async function fetchProdImportStatusApi(): Promise<ProdImportStatusResponse> {
  const res = await authFetch("/api/sync/prod-import/status");
  return parseJsonOrThrow<ProdImportStatusResponse>(res);
}

export async function testProdImportConnectionApi(
  payload: ProdImportConnPayload,
): Promise<ProdImportTestResponse> {
  const res = await authFetch("/api/sync/prod-import/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProdImportTestResponse>(res);
}

export async function startProdImportApi(
  payload: ProdImportStartPayload,
): Promise<ProdImportStartResponse> {
  const res = await authFetch("/api/sync/prod-import/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProdImportStartResponse>(res);
}

export async function clearLocalSyncDataApi(
  includeWideTables = true,
): Promise<LocalSyncClearResponse> {
  const res = await authFetch("/api/sync/prod-import/clear-local", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ include_wide_tables: includeWideTables }),
  });
  return parseJsonOrThrow<LocalSyncClearResponse>(res);
}

export async function refreshAllWideTablesApi(): Promise<WideTablesRefreshResponse> {
  const res = await authFetch("/api/sync/wide-tables/refresh", {
    method: "POST",
  });
  return parseJsonOrThrow<WideTablesRefreshResponse>(res);
}


export interface SyncOvernightReportResponse {
  readonly generated_at: string;
  readonly window_label: string;
  readonly total_active_units: number;
  readonly overnight: {
    readonly synced_units_count: number;
    readonly failed_units_count: number;
    readonly missed_units_count: number;
    readonly rows_written: number;
    readonly total_runs: number;
    readonly missed_units: readonly { readonly unit_key: string; readonly title: string }[];
  };
  readonly freshness: {
    readonly within_8h: number;
    readonly h8_to_16h: number;
    readonly h16_to_24h: number;
    readonly within_24h: number;
    readonly over_24h_count: number;
    readonly freshness_24h_pct: number;
    readonly stale_over_24h: readonly {
      readonly unit_key: string;
      readonly title: string;
      readonly hours_ago: number | null;
      readonly status: string;
      readonly last_synced_at: string | null;
    }[];
    readonly failed_units: readonly {
      readonly unit_key: string;
      readonly title: string;
      readonly error: string;
    }[];
  };
  readonly reconcile_24h: {
    readonly nightly_reconcile_ran: boolean;
    readonly last_nightly_at?: string | null;
    readonly last_nightly_summary?: string | null;
    readonly auto_purge_grace_days?: number;
    readonly soft_deleted_rows: number;
    readonly purged_rows: number;
    readonly soft_pool_total: number;
    readonly purgeable_7d: number;
    readonly manual_review_alerts: readonly string[];
  };
  readonly needs_manual_action: boolean;
  readonly manual_action_summary: string;
}

export async function fetchOvernightReportApi(): Promise<SyncOvernightReportResponse> {
  const res = await authFetch("/api/sync/overnight-report");
  return parseJsonOrThrow<SyncOvernightReportResponse>(res);
}

export function useOvernightReportQuery() {
  return useQuery({
    queryKey: ["sync", "overnight-report"],
    queryFn: fetchOvernightReportApi,
    refetchInterval: 30_000,
  });
}


// [YS_MIRROR_RECONCILE_V1_4_0] 异步对账任务 API
export interface SyncReconcileJobCreateRequest {
  readonly job_type: "preview" | "soft" | "purge";
  readonly remote_verify?: boolean;
  readonly categories?: readonly ("orphan" | "deleted_remote" | "duplicate")[];
  readonly purge_days?: number;
  readonly ids?: readonly string[];
}

export interface SyncReconcileJobItem {
  readonly id: string;
  readonly unit_key: string;
  readonly job_type: "preview" | "soft" | "purge";
  readonly status: "queued" | "running" | "succeeded" | "failed";
  readonly remote_verify: boolean;
  readonly purge_days?: number | null;
  readonly operator_id?: string | null;
  readonly progress_pct: number;
  readonly progress_stage?: string | null;
  readonly result_payload?: Record<string, unknown> | null;
  readonly error_message?: string | null;
  readonly created_at?: string | null;
  readonly started_at?: string | null;
  readonly finished_at?: string | null;
}

export async function createUnitReconcileJobApi(
  unitKey: string,
  payload: SyncReconcileJobCreateRequest,
): Promise<SyncReconcileJobItem> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/reconcile/jobs`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem }>(res);
  return body.data;
}

export async function fetchReconcileJobApi(
  jobId: string,
): Promise<SyncReconcileJobItem> {
  const res = await authFetch(
    `/api/sync/reconcile/jobs/${encodeURIComponent(jobId)}`,
  );
  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem }>(res);
  return body.data;
}

export async function listUnitReconcileJobsApi(
  unitKey: string,
  limit = 10,
): Promise<readonly SyncReconcileJobItem[]> {
  const res = await authFetch(
    `/api/sync/units/${encodeURIComponent(unitKey)}/reconcile/jobs?limit=${limit}`,
  );
  const body = await parseJsonOrThrow<{ data: readonly SyncReconcileJobItem[] }>(res);
  return body.data;
}

export type SyncBatchReconcileScope = "diff_only" | "all" | "selected";

export interface SyncBatchReconcileJobCreateRequest {
  readonly scope?: SyncBatchReconcileScope;
  readonly unit_keys?: readonly string[];
  readonly job_type?: "preview" | "soft" | "purge";
  readonly remote_verify?: boolean;
  readonly purge_days?: number;
  readonly force_new?: boolean;
  readonly resume_from_job_id?: string;
}

export interface SyncBatchReconcileUnitResult {
  readonly unit_key: string;
  readonly title: string;
  readonly sync_category: string;
  readonly active_rows: number;
  readonly orphan_count: number;
  readonly deleted_remote_count: number;
  readonly duplicate_count: number;
  readonly total_anomalies: number;
  readonly soft_deleted_total: number;
  readonly would_freeze_count: number;
  readonly affected_rows: number;
  readonly purged_rows: number;
  readonly remote_status: string;
  readonly error?: string | null;
}

export interface SyncBatchReconcileResultPayload {
  readonly batch: boolean;
  readonly partial?: boolean;
  readonly completed_units?: number;
  readonly target_units?: readonly string[];
  readonly scope: SyncBatchReconcileScope;
  readonly job_type: "preview" | "soft" | "purge";
  readonly remote_verify: boolean;
  readonly total_units: number;
  readonly anomaly_units_count: number;
  readonly totals: {
    readonly orphan: number;
    readonly deleted_remote: number;
    readonly duplicate: number;
    readonly total_anomalies: number;
    readonly soft_deleted_total: number;
    readonly would_freeze_count: number;
    readonly affected_rows: number;
    readonly purged_rows: number;
  };
  readonly units: readonly SyncBatchReconcileUnitResult[];
  readonly message: string;
}

export async function fetchLatestBatchReconcileJobApi(
  maxAgeMinutes = 60,
): Promise<SyncReconcileJobItem | null> {
  const res = await authFetch(
    `/api/sync/reconcile/batch-jobs/latest?maxAgeMinutes=${maxAgeMinutes}`,
  );
  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem | null }>(res);
  return body.data;
}

export async function createBatchReconcileJobApi(
  payload: SyncBatchReconcileJobCreateRequest,
): Promise<SyncReconcileJobItem> {
  const res = await authFetch("/api/sync/reconcile/batch-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem }>(res);
  return body.data;
}


export interface AuditMirrorOdsItem {
  readonly name: string;
  readonly label: string;
  readonly row_count: number;
  readonly last_synced_at: string | null;
  readonly age_hours: number | null;
  readonly status: "OK" | "STALE" | "EMPTY";
}

export interface AuditMirrorAlertItem {
  readonly alert_id: string;
  readonly period: string;
  readonly rule_code: string;
  readonly rule_name: string;
  readonly severity: "INFO" | "WARN" | "ERROR";
  readonly status: "OPEN" | "ACK" | "RESOLVED";
  readonly expected_amount: number | null;
  readonly actual_amount: number | null;
  readonly diff_amount: number | null;
  readonly note: string | null;
  readonly detected_at: string | null;
}

export interface AuditMirrorStatusResponse {
  readonly running: boolean;
  readonly summary: {
    readonly max_hours: number;
    readonly total_tables: number;
    readonly ok_count: number;
    readonly stale_count: number;
    readonly legacy_34_total: number;
    readonly legacy_34_ok: number;
    readonly ods_audit_total: number;
    readonly ods_audit_ok: number;
    readonly ods_total_rows: number;
  };
  readonly ods_tables: readonly AuditMirrorOdsItem[];
  readonly alerts: readonly AuditMirrorAlertItem[];
}

export async function fetchAuditMirrorStatusApi(): Promise<AuditMirrorStatusResponse> {
  const res = await authFetch("/api/sync/audit-mirror");
  return parseJsonOrThrow<AuditMirrorStatusResponse>(res);
}

export function useAuditMirrorStatusQuery() {
  return useQuery({
    queryKey: ["sync", "audit-mirror"],
    queryFn: fetchAuditMirrorStatusApi,
    refetchInterval: 15_000,
  });
}

export async function triggerAuditMirrorSyncApi(): Promise<{
  readonly started: boolean;
  readonly running: boolean;
  readonly message: string;
}> {
  const res = await authFetch("/api/sync/audit-mirror/run", {
    method: "POST",
  });
  return parseJsonOrThrow(res);
}


export interface CapabilityModuleUnitItem {
  readonly unit_key: string;
  readonly title: string;
  readonly record_count: number;
  readonly status: string;
  readonly last_synced_at: string | null;
  readonly is_fresh_24h: boolean;
}

export interface CapabilityModuleItem {
  readonly module_id: string;
  readonly module_group: string;
  readonly module_name: string;
  readonly is_word_module: boolean;
  readonly coverage_level: "full" | "partial" | "derived" | "not_started";
  readonly coverage_pct: number;
  readonly unit_count: number;
  readonly fresh_unit_count: number;
  readonly total_rows: number;
  readonly last_synced_at: string | null;
  readonly capability_summary: string;
  readonly gap_note: string;
  readonly units: readonly CapabilityModuleUnitItem[];
}

export interface CapabilityApiItem {
  readonly seq: number;
  readonly api_code: string;
  readonly api_name: string;
  readonly module_group: string;
  readonly module_name: string;
  readonly method: string;
  readonly path: string;
  readonly capability: string;
  readonly access_mode: string;
  readonly integration_status:
    | "connected_standard"
    | "connected_audit_ods"
    | "opened_pending";
  readonly unit_key: string | null;
  readonly storage_table: string;
  readonly source_batch: string;
  readonly record_count: number;
  readonly watermark_status: string;
  readonly last_synced_at: string | null;
  readonly is_fresh_24h: boolean;
}

export interface CapabilityCatalogResponse {
  readonly summary: {
    readonly implemented_groups: number;
    readonly implemented_modules: number;
    readonly full_modules: number;
    readonly partial_modules: number;
    readonly derived_modules: number;
    readonly not_started_modules: number;
    readonly avg_module_coverage_pct: number;
    readonly total_opened_apis: number;
    readonly connected_apis: number;
    readonly pending_apis: number;
    readonly apilist_excel_total: number;
    readonly apilist_excel_connected: number;
    readonly total_mirrored_rows: number;
  };
  readonly modules: readonly CapabilityModuleItem[];
  readonly apis: readonly CapabilityApiItem[];
}

export async function fetchCapabilityCatalogApi(): Promise<CapabilityCatalogResponse> {
  const res = await authFetch("/api/sync/capability-catalog");
  return parseJsonOrThrow<CapabilityCatalogResponse>(res);
}

export function useCapabilityCatalogQuery() {
  return useQuery({
    queryKey: ["sync", "capability-catalog"],
    queryFn: fetchCapabilityCatalogApi,
    refetchInterval: 30_000,
  });
}
