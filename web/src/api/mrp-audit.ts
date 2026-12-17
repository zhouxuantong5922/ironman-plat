import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch, downloadWithAuth } from "../lib/auth-http";

export type MrpAuditRuleCode =
  | "MISSING_BOM"
  | "CODE_MISMATCH"
  | "BOM_DIFF"
  | "SUPPLY_DEMAND_GATE";

export type MrpAuditSeverity = "CRITICAL" | "WARNING" | "INFO";

export type MrpAuditAckStatus =
  | "OPEN"
  | "ACKNOWLEDGED"
  | "IGNORED_WHITELIST"
  | "RESOLVED";

export interface MrpAuditNotifyLog {
  readonly id: string;
  readonly runId: string;
  readonly channel: string;
  readonly recipients: string | null;
  readonly subject: string | null;
  readonly issueCount: number;
  readonly status: string;
  readonly errorMessage: string | null;
  readonly sentAt: string | null;
  readonly createdAt: string;
}

export interface MrpAuditRun {
  readonly id: string;
  readonly runNo: string;
  readonly triggerType: string;
  readonly status: string;
  readonly startedAt: string;
  readonly finishedAt: string | null;
  readonly durationMs: number | null;
  readonly summary: Record<string, unknown>;
  readonly errorMessage: string | null;
  readonly notifyStatus: string | null;
  readonly notifyLogs: readonly MrpAuditNotifyLog[];
}

export interface MrpAuditIssue {
  readonly id: string;
  readonly runId: string;
  readonly ruleCode: MrpAuditRuleCode;
  readonly severity: MrpAuditSeverity;
  readonly fingerprint: string;
  readonly docType: string;
  readonly docNo: string | null;
  readonly lineNo: string | null;
  readonly materialCode: string | null;
  readonly materialName: string | null;
  readonly projectCode: string | null;
  readonly ownerName: string | null;
  readonly title: string;
  readonly detail: Record<string, unknown>;
  readonly qty: number | null;
  readonly ackStatus: MrpAuditAckStatus;
  readonly ackBy: string | null;
  readonly ackNote: string | null;
  readonly ackAt: string | null;
  readonly createdAt: string;
}

export interface PageMeta {
  readonly page: number;
  readonly pageSize: number;
  readonly total: number;
  readonly totalPages: number;
}

export interface MrpAuditIssuesResponse {
  readonly data: readonly MrpAuditIssue[];
  readonly meta: PageMeta;
}

export interface MrpAuditRunsResponse {
  readonly data: readonly MrpAuditRun[];
  readonly meta: PageMeta;
}

export interface MrpAuditKpis {
  readonly missingBomIssueCount: number;
  readonly missingBomDocCount: number;
  readonly missingBomQty: number;
  readonly missingBomCritical: number;
  readonly missingBomWarning: number;
  readonly codeMismatchCritical: number;
  readonly codeMismatchWarning: number;
  readonly codeMismatchTotal: number;
  readonly bomDiffCritical: number;
  readonly bomDiffInfo: number;
  readonly bomDiffTotal: number;
  readonly pendingTotal: number;
  readonly totalIssues: number;
  readonly acknowledgedCount: number;
  readonly ignoredWhitelistCount: number;
  readonly resolvedCount: number;
}

export interface MrpAuditTrendPoint {
  readonly date: string;
  readonly missingBom: number;
  readonly codeMismatch: number;
  readonly bomDiff: number;
  readonly critical: number;
  readonly total: number;
}

export interface MrpAuditOverview {
  readonly latestRun: MrpAuditRun | null;
  readonly kpis: MrpAuditKpis;
  readonly trend: readonly MrpAuditTrendPoint[];
  readonly scheduler: {
    readonly enabled: boolean;
    readonly cronTimes: readonly string[];
    readonly emailEnabled: boolean;
    readonly projectCodeRegex: string;
    readonly dataSource: string;
  };
}

export interface MrpAuditEmailPreview {
  readonly runId: string;
  readonly runNo: string;
  readonly subject: string;
  readonly html: string;
  readonly recipients: readonly string[];
  readonly recipientGroups: Record<string, readonly string[]>;
  readonly issueCount: number;
  readonly emailEnabled: boolean;
}

export interface MrpAuditIssueFilters {
  readonly run_id?: string;
  readonly rule_code?: string;
  readonly severity?: string;
  readonly ack_status?: string;
  readonly doc_type?: string;
  readonly keyword?: string;
  readonly page?: number;
  readonly page_size?: number;
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `请求失败 (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

function buildQuery(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    sp.set(key, String(value));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export async function fetchMrpAuditOverview(
  signal?: AbortSignal,
): Promise<MrpAuditOverview> {
  const res = await authFetch("/api/v1/mrp-audit/overview", { signal });
  return parseJsonOrThrow<MrpAuditOverview>(res);
}

export async function fetchMrpAuditRuns(
  params: { page: number; page_size: number },
  signal?: AbortSignal,
): Promise<MrpAuditRunsResponse> {
  const qs = buildQuery({ page: params.page, page_size: params.page_size });
  const res = await authFetch(`/api/v1/mrp-audit/runs${qs}`, { signal });
  return parseJsonOrThrow<MrpAuditRunsResponse>(res);
}

export async function fetchMrpAuditIssues(
  params: MrpAuditIssueFilters,
  signal?: AbortSignal,
): Promise<MrpAuditIssuesResponse> {
  const qs = buildQuery({
    run_id: params.run_id,
    rule_code: params.rule_code,
    severity: params.severity,
    ack_status: params.ack_status,
    doc_type: params.doc_type,
    keyword: params.keyword,
    page: params.page ?? 1,
    page_size: params.page_size ?? 20,
  });
  const res = await authFetch(`/api/v1/mrp-audit/issues${qs}`, { signal });
  return parseJsonOrThrow<MrpAuditIssuesResponse>(res);
}

export async function triggerMrpAuditApi(): Promise<MrpAuditRun> {
  const res = await authFetch("/api/v1/mrp-audit/runs/trigger", {
    method: "POST",
  });
  const body = await parseJsonOrThrow<{ data: MrpAuditRun }>(res);
  return body.data;
}

export async function ackMrpAuditIssueApi(
  issueId: string,
  payload: { ackStatus: "ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN"; ackNote?: string | null },
): Promise<MrpAuditIssue> {
  const res = await authFetch(
    `/api/v1/mrp-audit/issues/${encodeURIComponent(issueId)}/ack`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: MrpAuditIssue }>(res);
  return body.data;
}

export async function fetchMrpAuditEmailPreview(
  runId: string,
  signal?: AbortSignal,
): Promise<MrpAuditEmailPreview> {
  const res = await authFetch(
    `/api/v1/mrp-audit/runs/${encodeURIComponent(runId)}/email-preview`,
    { signal },
  );
  return parseJsonOrThrow<MrpAuditEmailPreview>(res);
}

export function buildMrpAuditIssuesExportUrl(
  filters: MrpAuditIssueFilters,
): string {
  return `/api/v1/mrp-audit/issues/export${buildQuery({
    run_id: filters.run_id,
    rule_code: filters.rule_code,
    severity: filters.severity,
    ack_status: filters.ack_status,
    doc_type: filters.doc_type,
    keyword: filters.keyword,
  })}`;
}

export async function downloadMrpAuditIssuesCsv(
  filters: MrpAuditIssueFilters,
): Promise<void> {
  const url = buildMrpAuditIssuesExportUrl(filters);
  await downloadWithAuth(url, "mrp_audit_issues.csv");
}

// ==================== TanStack Query Hooks ====================

export function useMrpAuditOverviewQuery() {
  return useQuery({
    queryKey: ["mrp-audit", "overview"],
    queryFn: ({ signal }) => fetchMrpAuditOverview(signal),
    retry: 1,
  });
}

export function useMrpAuditRunsQuery(page: number, pageSize: number) {
  return useQuery({
    queryKey: ["mrp-audit", "runs", page, pageSize],
    queryFn: ({ signal }) => fetchMrpAuditRuns({ page, page_size: pageSize }, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useMrpAuditIssuesQuery(
  params: MrpAuditIssueFilters,
  enabled = true,
) {
  return useQuery({
    queryKey: ["mrp-audit", "issues", params],
    queryFn: ({ signal }) => fetchMrpAuditIssues(params, signal),
    placeholderData: keepPreviousData,
    enabled,
    retry: 1,
  });
}

export function useMrpAuditEmailPreviewQuery(runId: string | null) {
  return useQuery({
    queryKey: ["mrp-audit", "email-preview", runId],
    queryFn: ({ signal }) => fetchMrpAuditEmailPreview(runId!, signal),
    enabled: Boolean(runId),
    retry: 1,
  });
}

export function useInvalidateMrpAudit() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["mrp-audit"] });
  };
}

export function useTriggerMrpAuditMutation() {
  const invalidate = useInvalidateMrpAudit();
  return useMutation({
    mutationFn: triggerMrpAuditApi,
    onSuccess: invalidate,
  });
}

export function useAckMrpAuditIssueMutation() {
  const invalidate = useInvalidateMrpAudit();
  return useMutation({
    mutationFn: ({
      issueId,
      ackStatus,
      ackNote,
    }: {
      issueId: string;
      ackStatus: "ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN";
      ackNote?: string | null;
    }) => ackMrpAuditIssueApi(issueId, { ackStatus, ackNote }),
    onSuccess: invalidate,
  });
}

/** 将 UTC ISO 时间格式化为北京时间。 */
export function fmtAuditDateTime(val: string | null | undefined): string {
  if (!val) return "—";
  const trimmed = val.trim();
  // 后端 timestamptz ISO 带时区；无时区字符串按 UTC 处理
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
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function fmtAuditDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

export const ACK_STATUS_LABELS: Record<string, string> = {
  OPEN: "待处理",
  ACKNOWLEDGED: "已确认",
  IGNORED_WHITELIST: "白名单忽略",
  RESOLVED: "已修复",
};

export const RULE_LABELS: Record<string, string> = {
  MISSING_BOM: "无有效BOM",
  CODE_MISMATCH: "编码错位",
  BOM_DIFF: "BOM变更Diff",
  SUPPLY_DEMAND_GATE: "供需与僵尸单门禁",
};

export const DOC_TYPE_LABELS: Record<string, string> = {
  SALES_ORDER: "销售订单",
  PLANNED_INDEPENDENT_DEMAND: "计划独立需求",
  BOM: "生产BOM",
  PURCHASE_REQUISITION: "请购单",
  PURCHASE_ORDER: "采购订单",
  PRODUCTION_ORDER: "生产订单",
  SUBCONTRACT_ORDER: "委外订单",
};
