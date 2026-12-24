import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type AgingBucketKey =
  | "not_due"
  | "1_30"
  | "31_90"
  | "91_180"
  | "over_180";

export type ActionType = "remind" | "promise" | "dispute" | "note" | "escalate";
export type SortByField =
  | "unpaid_amt"
  | "overdue_days"
  | "due_date"
  | "remind_count";
export type SortOrder = "asc" | "desc";

export interface ReceivablesKpis {
  readonly total_count: number;
  readonly contract_amt: number;
  readonly invoiced_amt: number;
  readonly received_amt: number;
  readonly unpaid_amt: number;
  readonly overdue_count: number;
  readonly overdue_unpaid_amt: number;
  readonly warranty_count: number;
  readonly warranty_unpaid_amt: number;
  readonly disputed_count: number;
  readonly disputed_unpaid_amt: number;
}

export interface ReceivablesAgingBucket {
  readonly bucket: AgingBucketKey;
  readonly label: string;
  readonly count: number;
  readonly unpaid_amt: number;
}

export interface ReceivablesGroupBucket {
  readonly key: string;
  readonly label: string;
  readonly count: number;
  readonly unpaid_amt: number;
  readonly overdue_unpaid_amt: number;
}

export interface ReceivablesTopCustomer {
  readonly customer_code: string | null;
  readonly customer_name: string;
  readonly overdue_count: number;
  readonly max_overdue_days: number;
  readonly unpaid_amt: number;
  readonly overdue_unpaid_amt: number;
}

export interface ReceivablesOverviewData {
  readonly kpis: ReceivablesKpis;
  readonly aging_buckets: readonly ReceivablesAgingBucket[];
  readonly by_risk_pool: readonly ReceivablesGroupBucket[];
  readonly by_sales_dept: readonly ReceivablesGroupBucket[];
  readonly top_overdue_customers: readonly ReceivablesTopCustomer[];
}

export interface ReceivablesFilterOptions {
  readonly sales_depts: readonly string[];
  readonly sales_persons: readonly string[];
  readonly risk_pools: readonly string[];
  readonly stage_labels: readonly string[];
}

export interface ReceivablesPageMeta {
  readonly page: number;
  readonly page_size: number;
  readonly total: number;
  readonly total_pages: number;
}

export interface ReceivablesLedgerItem {
  readonly id: string;
  readonly ar_doc_code: string;
  readonly order_no: string | null;
  readonly invoice_no: string | null;
  readonly project_code: string | null;
  readonly project_name: string | null;
  readonly customer_code: string | null;
  readonly customer_name: string;
  readonly customer_contact: string | null;
  readonly customer_phone: string | null;
  readonly customer_email: string | null;
  readonly sales_dept: string | null;
  readonly sales_person: string | null;
  readonly assignee_user_id: string | null;
  readonly stage_label: string | null;
  readonly due_date: string;
  readonly overdue_days: number;
  readonly contract_amt: number;
  readonly invoiced_amt: number;
  readonly received_amt: number;
  readonly unpaid_amt: number;
  readonly risk_pool: string;
  readonly is_warranty: boolean;
  readonly is_disputed: boolean;
  readonly promised_date: string | null;
  readonly remind_count: number;
  readonly last_reminded_at: string | null;
  readonly updated_at: string;
}

export interface ReceivablesLedgerPageResponse {
  readonly data: readonly ReceivablesLedgerItem[];
  readonly meta: ReceivablesPageMeta;
}

export interface ReceivablesActionItem {
  readonly id: string;
  readonly ledger_id: string;
  readonly ar_doc_code: string;
  readonly action_type: string;
  readonly promised_date: string | null;
  readonly note: string | null;
  readonly operator_id: string | null;
  readonly operator_name: string | null;
  readonly created_at: string;
}

export interface ReceivablesLedgerDetailData {
  readonly ledger: ReceivablesLedgerItem;
  readonly actions: readonly ReceivablesActionItem[];
}

export interface ReceivablesChannelTemplate {
  readonly channel: "dingtalk" | "email" | "wechat";
  readonly title: string;
  readonly content: string;
}

export interface ReceivablesRemindTemplateData {
  readonly ledger_id: string;
  readonly ar_doc_code: string;
  readonly customer_name: string;
  readonly overdue_days: number;
  readonly unpaid_amt: number;
  readonly templates: readonly ReceivablesChannelTemplate[];
}

export interface ReceivablesActionCreateRequest {
  readonly action_type: ActionType;
  readonly promised_date?: string | null;
  readonly note?: string | null;
}

export interface ReceivablesActionCreateData {
  readonly action: ReceivablesActionItem;
  readonly ledger: ReceivablesLedgerItem;
}

export interface ReceivablesFlagsUpdateRequest {
  readonly is_warranty?: boolean;
  readonly is_disputed?: boolean;
  readonly risk_pool?: string;
  readonly promised_date?: string | null;
  readonly assignee_user_id?: string | null;
  readonly note?: string | null;
}

export interface ReceivablesFlagsUpdateData {
  readonly ledger: ReceivablesLedgerItem;
  readonly action: ReceivablesActionItem | null;
}

export interface ReceivablesLedgersFilterParams {
  readonly keyword?: string;
  readonly sales_dept?: string;
  readonly sales_person?: string;
  readonly risk_pool?: string;
  readonly stage_label?: string;
  readonly is_warranty?: boolean | null;
  readonly is_disputed?: boolean | null;
  readonly aging_bucket?: AgingBucketKey | "all";
  readonly min_overdue_days?: number | null;
  readonly sort_by: SortByField;
  readonly sort_order: SortOrder;
}

export interface ReceivablesLedgersQueryParams
  extends ReceivablesLedgersFilterParams {
  readonly page: number;
  readonly page_size: number;
}

export const RISK_POOL_LABELS: Record<string, string> = {
  overdue_high: "高危逾期 (>90天)",
  overdue_mid: "中度逾期 (31-90天)",
  overdue_mild: "轻度逾期 (1-30天)",
  upcoming: "临期应收",
  unbilled: "未开票/待结算",
};

export const ACTION_TYPE_LABELS: Record<string, string> = {
  remind: "发起催收",
  promise: "承诺回款",
  dispute: "争议沟通",
  note: "跟进备忘",
  escalate: "升级督办",
};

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

function appendFilterParams(
  sp: URLSearchParams,
  params: ReceivablesLedgersFilterParams,
) {
  if (params.keyword?.trim()) sp.set("keyword", params.keyword.trim());
  if (params.sales_dept && params.sales_dept !== "all") {
    sp.set("sales_dept", params.sales_dept);
  }
  if (params.sales_person && params.sales_person !== "all") {
    sp.set("sales_person", params.sales_person);
  }
  if (params.risk_pool && params.risk_pool !== "all") {
    sp.set("risk_pool", params.risk_pool);
  }
  if (params.stage_label && params.stage_label !== "all") {
    sp.set("stage_label", params.stage_label);
  }
  if (params.is_warranty !== null && params.is_warranty !== undefined) {
    sp.set("is_warranty", String(params.is_warranty));
  }
  if (params.is_disputed !== null && params.is_disputed !== undefined) {
    sp.set("is_disputed", String(params.is_disputed));
  }
  if (params.aging_bucket && params.aging_bucket !== "all") {
    sp.set("aging_bucket", params.aging_bucket);
  }
  if (
    params.min_overdue_days !== null &&
    params.min_overdue_days !== undefined
  ) {
    sp.set("min_overdue_days", String(params.min_overdue_days));
  }
  sp.set("sort_by", params.sort_by);
  sp.set("sort_order", params.sort_order);
}

export function buildReceivablesExportUrl(
  params: ReceivablesLedgersFilterParams,
): string {
  const sp = new URLSearchParams();
  appendFilterParams(sp, params);
  return `/api/cockpit/receivables/export?${sp.toString()}`;
}

export async function fetchReceivablesOverview(
  signal?: AbortSignal,
): Promise<ReceivablesOverviewData> {
  const res = await authFetch("/api/cockpit/receivables/overview", { signal });
  const body = await parseJsonOrThrow<{ data: ReceivablesOverviewData }>(res);
  return body.data;
}

export async function fetchReceivablesFilterOptions(
  signal?: AbortSignal,
): Promise<ReceivablesFilterOptions> {
  const res = await authFetch("/api/cockpit/receivables/filter-options", {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: ReceivablesFilterOptions }>(res);
  return body.data;
}

export async function fetchReceivablesLedgers(
  params: ReceivablesLedgersQueryParams,
  signal?: AbortSignal,
): Promise<ReceivablesLedgerPageResponse> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(Math.min(100, Math.max(1, params.page_size))),
  });
  appendFilterParams(sp, params);
  const res = await authFetch(`/api/cockpit/receivables/ledgers?${sp.toString()}`, {
    signal,
  });
  return parseJsonOrThrow<ReceivablesLedgerPageResponse>(res);
}

export async function fetchReceivablesLedgerDetail(
  ledgerId: string,
  signal?: AbortSignal,
): Promise<ReceivablesLedgerDetailData> {
  const res = await authFetch(
    `/api/cockpit/receivables/ledgers/${encodeURIComponent(ledgerId)}`,
    { signal },
  );
  const body = await parseJsonOrThrow<{ data: ReceivablesLedgerDetailData }>(
    res,
  );
  return body.data;
}

export async function fetchReceivablesRemindTemplate(
  ledgerId: string,
  signal?: AbortSignal,
): Promise<ReceivablesRemindTemplateData> {
  const res = await authFetch(
    `/api/cockpit/receivables/ledgers/${encodeURIComponent(ledgerId)}/remind-template`,
    { signal },
  );
  const body = await parseJsonOrThrow<{ data: ReceivablesRemindTemplateData }>(
    res,
  );
  return body.data;
}

export async function createReceivablesActionApi(
  ledgerId: string,
  payload: ReceivablesActionCreateRequest,
): Promise<ReceivablesActionCreateData> {
  const res = await authFetch(
    `/api/cockpit/receivables/ledgers/${encodeURIComponent(ledgerId)}/actions`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: ReceivablesActionCreateData }>(
    res,
  );
  return body.data;
}

export async function updateReceivablesFlagsApi(
  ledgerId: string,
  payload: ReceivablesFlagsUpdateRequest,
): Promise<ReceivablesFlagsUpdateData> {
  const res = await authFetch(
    `/api/cockpit/receivables/ledgers/${encodeURIComponent(ledgerId)}/flags`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: ReceivablesFlagsUpdateData }>(
    res,
  );
  return body.data;
}

export interface ReceivablesRefreshData {
  readonly source: string;
  readonly scanned_ar_lines: number;
  readonly deduped_ar_items: number;
  readonly upserted_rows: number;
  readonly removed_rows: number;
  readonly total_unpaid_amt: number;
  readonly abnormal_due_count: number;
  readonly duration_ms: number;
  readonly refreshed_at: string;
}

export async function refreshReceivablesLedgersApi(): Promise<ReceivablesRefreshData> {
  const res = await authFetch("/api/cockpit/receivables/refresh", {
    method: "POST",
  });
  const body = await parseJsonOrThrow<{ data: ReceivablesRefreshData }>(res);
  return body.data;
}

export function useRefreshReceivablesMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => refreshReceivablesLedgersApi(),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["cockpit", "receivables"] });
      void qc.invalidateQueries({ queryKey: ["cockpit", "summary"] });
    },
  });
}

// --- TanStack Query Hooks ---

export function useReceivablesOverviewQuery() {
  return useQuery({
    queryKey: ["cockpit", "receivables", "overview"],
    queryFn: ({ signal }) => fetchReceivablesOverview(signal),
    retry: 1,
  });
}

export function useReceivablesFilterOptionsQuery() {
  return useQuery({
    queryKey: ["cockpit", "receivables", "filter-options"],
    queryFn: ({ signal }) => fetchReceivablesFilterOptions(signal),
    retry: 1,
  });
}

export function useReceivablesLedgersQuery(
  params: ReceivablesLedgersQueryParams,
) {
  return useQuery({
    queryKey: ["cockpit", "receivables", "ledgers", params],
    queryFn: ({ signal }) => fetchReceivablesLedgers(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useReceivablesLedgerDetailQuery(ledgerId: string | null) {
  return useQuery({
    queryKey: ["cockpit", "receivables", "detail", ledgerId],
    queryFn: ({ signal }) => fetchReceivablesLedgerDetail(ledgerId!, signal),
    enabled: Boolean(ledgerId),
    retry: 1,
  });
}

export function useReceivablesRemindTemplateQuery(ledgerId: string | null) {
  return useQuery({
    queryKey: ["cockpit", "receivables", "remind-template", ledgerId],
    queryFn: ({ signal }) => fetchReceivablesRemindTemplate(ledgerId!, signal),
    enabled: Boolean(ledgerId),
    retry: 1,
  });
}

export function useCreateReceivablesActionMutation(ledgerId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ReceivablesActionCreateRequest) =>
      createReceivablesActionApi(ledgerId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "detail", ledgerId],
      });
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "ledgers"],
      });
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "overview"],
      });
      void qc.invalidateQueries({ queryKey: ["cockpit", "summary"] });
    },
  });
}

export function useUpdateReceivablesFlagsMutation(ledgerId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: ReceivablesFlagsUpdateRequest) =>
      updateReceivablesFlagsApi(ledgerId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "detail", ledgerId],
      });
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "remind-template", ledgerId],
      });
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "ledgers"],
      });
      void qc.invalidateQueries({
        queryKey: ["cockpit", "receivables", "overview"],
      });
      void qc.invalidateQueries({ queryKey: ["cockpit", "summary"] });
    },
  });
}
