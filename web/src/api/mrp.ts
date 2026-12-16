import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch, downloadWithAuth } from "../lib/auth-http";

export type RolePerspectiveKey =
  | "executive"
  | "sales"
  | "procurement"
  | "engineering"
  | "finance";

export type MrpSortBy =
  | "latest_order_date"
  | "revenue_ex_tax"
  | "stage1_mat_cost"
  | "stage2_obs_cost"
  | "stage3_actual_mat_cost"
  | "delivery_progress_pct";

export type SortOrder = "asc" | "desc";

export interface FormulaTrace {
  readonly revenueWithTax: number;
  readonly revenueExTax: number;
  readonly stage1MaterialCost: number;
  readonly overheadCost: number;
  readonly stage2MaterialCost: number;
  readonly stage2ObsolescenceCost: number;
  readonly stage3ActualMaterialCost: number;
  readonly stage3SubcontractCost: number;
  readonly stage1Equation: string;
  readonly stage2BookEquation: string;
  readonly stage2RiskEquation: string;
  readonly stage3Equation: string;
}

export interface ProjectMarginRow {
  readonly targetKey: string;
  readonly projectCode: string | null;
  readonly projectName: string | null;
  readonly inMasterProject: boolean;
  readonly hasSalesOrder: boolean;
  readonly hasBom: boolean;
  readonly hasMaterialOut: boolean;
  readonly isObsolete: boolean;
  readonly isArchived: boolean;
  readonly archiveNote: string | null;
  readonly bomLineCount: number;
  readonly salesOrderCodes: readonly string[];
  readonly customerName: string;
  readonly projectStatus: string;
  readonly projectStatusLabel: string;
  readonly earliestOrderDate: string | null;
  readonly latestOrderDate: string | null;
  readonly deliveryProgressPct: number;
  readonly orderLineCount: number;
  readonly revenueWithTax: number;
  readonly revenueExTax: number;
  readonly stage1EstCost: number;
  readonly stage1MarginPct: number | null;
  readonly stage1Source: string;
  readonly stage2BookCost: number;
  readonly stage2BookMarginPct: number | null;
  readonly stage2ObsolescenceCost: number;
  readonly stage2RiskCost: number;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3ActualMaterialCost: number;
  readonly stage3SubcontractCost: number;
  readonly stage3TotalCost: number;
  readonly stage3ActualMarginPct: number | null;
  readonly varianceVsStage1Pct: number | null;
  readonly belowRedline: boolean;
  readonly warningTags: readonly string[];
  readonly formulaTrace: FormulaTrace;
}

export interface StatusSummaryItem {
  readonly status: string;
  readonly label: string;
  readonly count: number;
  readonly withoutBomCount: number;
  readonly revenueExTax: number;
  readonly avgStage1MarginPct: number | null;
  readonly avgStage2RiskMarginPct: number | null;
  readonly avgStage3ActualMarginPct: number | null;
  readonly belowRedlineCount: number;
}

export interface TimeSeriesItem {
  readonly period: string;
  readonly count: number;
  readonly revenueExTax: number;
  readonly stage1Cost: number;
  readonly stage1MarginPct: number | null;
  readonly stage2RiskCost: number;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3Cost: number;
  readonly stage3MarginPct: number | null;
  readonly obsolescenceRisk: number;
  readonly belowRedlineCount: number;
}

export interface RecentRunSummary {
  readonly id: string;
  readonly runCode: string;
  readonly title: string;
  readonly demandScope: string;
  readonly targetCode: string | null;
  readonly shortageItemsCount: number;
  readonly totalPurchaseAmount: number;
  readonly totalObsolescenceCost: number;
  readonly stage1MarginPct: number | null;
  readonly stage2BookMarginPct: number | null;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3ActualMarginPct: number | null;
  readonly createdAt: string;
}

export interface MrpOverviewData {
  readonly perspective: RolePerspectiveKey;
  readonly cacheMeta: {
    readonly lastComputedAt: string | null;
    readonly refreshing: boolean;
    readonly lastRefreshDurationMs: number;
    readonly totalMasterProjects: number;
    readonly masterProjectsWithoutBom: number;
    readonly obsoleteProjectsCount: number;
    readonly archivedCount: number;
  };
  readonly availableYears: readonly string[];
  readonly kpis: {
    readonly totalProjectsAndOrders: number;
    readonly belowRedlineCount: number;
    readonly totalRevenueExTax: number;
    readonly avgStage1MarginPct: number | null;
    readonly avgStage2RiskMarginPct: number | null;
    readonly avgStage3ActualMarginPct: number | null;
    readonly totalObsolescenceRisk: number;
    readonly bomCoverageParents: number;
    readonly activeReservationCount: number;
    readonly policyCount: number;
  };
  readonly marginRedlinePct: number;
  readonly laborOverheadPct: number;
  readonly timeBucket: "month" | "quarter" | "year";
  readonly statusSummary: readonly StatusSummaryItem[];
  readonly perspectiveCounts: Readonly<Record<string, number>>;
  readonly timeSeries: readonly TimeSeriesItem[];
  readonly page: number;
  readonly pageSize: number;
  readonly totalPages: number;
  readonly totalMatched: number;
  readonly rows: readonly ProjectMarginRow[];
  readonly recentRuns: readonly RecentRunSummary[];
}

export interface MrpOverviewParams {
  readonly perspective: RolePerspectiveKey;
  readonly status?: string;
  readonly include_archived?: boolean;
  readonly archived_only?: boolean;
  readonly has_bom?: boolean | null;
  readonly only_below_redline?: boolean;
  readonly year?: string;
  readonly search?: string;
  readonly time_bucket?: "month" | "quarter" | "year";
  readonly margin_redline_pct?: number;
  readonly labor_overhead_pct?: number;
  readonly sort_by: MrpSortBy;
  readonly sort_order: SortOrder;
  readonly page: number;
  readonly page_size: number;
}

export interface MrpDrilldownData {
  readonly project: ProjectMarginRow;
  readonly salesOrders: readonly {
    readonly docCode: string;
    readonly docDate: string | null;
    readonly partnerName: string | null;
    readonly materialCode: string | null;
    readonly materialName: string | null;
    readonly qty: number;
    readonly amount: number;
  }[];
  readonly bomLines: readonly {
    readonly materialCode: string;
    readonly materialName: string | null;
    readonly qty: number;
    readonly unitPrice: number;
    readonly estimatedCost: number;
  }[];
  readonly actualCosts: readonly {
    readonly unitKey: string;
    readonly docCode: string;
    readonly docDate: string | null;
    readonly partnerName: string | null;
    readonly materialCode: string | null;
    readonly materialName: string | null;
    readonly qty: number;
    readonly amount: number;
  }[];
}

export interface MrpCacheRefreshData {
  readonly dryRun: boolean;
  readonly scannedProjects: number;
  readonly upsertedRows: number;
  readonly durationMs: number;
  readonly computedAt: string;
}

export interface BomRelationRow {
  readonly id: string;
  readonly source: "ys_bom" | "engineering_snapshot";
  readonly projectCode: string | null;
  readonly parentCode: string;
  readonly parentName: string;
  readonly componentCode: string;
  readonly componentName: string;
  readonly unitQty: number;
  readonly scrapRate: number;
  readonly isVirtual: boolean;
  readonly versionOrStatus: string;
}

export interface BomRelationsMeta {
  readonly page: number;
  readonly pageSize: number;
  readonly total: number;
  readonly totalPages: number;
}

export interface BomSnapshotLine {
  readonly componentCode: string;
  readonly componentName: string;
  readonly unitQty: number;
  readonly scrapRate: number;
  readonly fixedLoss?: number;
  readonly isVirtual?: boolean;
  readonly advanceDays?: number;
  readonly unitPrice: number;
}

export interface BomSnapshotItem {
  readonly id: string;
  readonly snapshotCode: string;
  readonly projectCode: string | null;
  readonly salesOrderCode: string | null;
  readonly parentMaterialCode: string;
  readonly parentMaterialName: string | null;
  readonly versionLabel: string;
  readonly sourceType: string;
  readonly lineCount: number;
  readonly totalEstimatedCost: number;
  readonly notes: string | null;
  readonly createdBy: string | null;
  readonly createdAt: string;
  readonly lines: readonly BomSnapshotLine[];
}

export interface BomSnapshotDiffData {
  readonly baseSnapshotId: string;
  readonly compareTarget: string;
  readonly addedCount: number;
  readonly removedCount: number;
  readonly modifiedCount: number;
  readonly baseTotalCost: number;
  readonly compareTotalCost: number;
  readonly totalCostDelta: number;
  readonly diffs: readonly {
    readonly componentCode: string;
    readonly componentName: string;
    readonly changeType: "added" | "removed" | "modified";
    readonly fromQty: number;
    readonly toQty: number;
    readonly fromCost: number;
    readonly toCost: number;
    readonly costDelta: number;
  }[];
}

export interface PolicyItem {
  readonly id: string;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly isDedicated: boolean;
  readonly moq: number;
  readonly mpq: number;
  readonly safetyStock: number;
  readonly leadTimeDays: number;
  readonly defaultUnitPrice: number;
  readonly obsolescenceRate: number;
  readonly notes: string | null;
  readonly updatedBy: string | null;
  readonly createdAt: string;
  readonly updatedAt: string;
}

export interface PolicyUpsertPayload {
  readonly materialCode: string;
  readonly materialName?: string | null;
  readonly isDedicated: boolean;
  readonly moq: number;
  readonly mpq: number;
  readonly safetyStock: number;
  readonly leadTimeDays: number;
  readonly defaultUnitPrice: number;
  readonly obsolescenceRate: number;
  readonly notes?: string | null;
}

export interface PolicyInferCandidate {
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly inferredUnitPrice: number;
  readonly inferredMoq: number;
  readonly inferredSafetyStock: number;
  readonly inferredDedicated: boolean;
  readonly poSampleCount: number;
  readonly outSampleCount: number;
}

export interface PolicyInferData {
  readonly dryRun: boolean;
  readonly candidateCount: number;
  readonly appliedCount: number;
  readonly candidates: readonly PolicyInferCandidate[];
}

export interface ReservationItem {
  readonly id: string;
  readonly reservationCode: string;
  readonly projectCode: string | null;
  readonly salesOrderCode: string | null;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly reservedQty: number;
  readonly priority: number;
  readonly status: string;
  readonly notes: string | null;
  readonly createdBy: string | null;
  readonly createdAt: string;
  readonly updatedAt: string;
}

export interface MrpSimulatePayload {
  readonly title?: string | null;
  readonly demandScope: "project" | "sales_order" | "forecast" | "all_open";
  readonly targetCode?: string | null;
  readonly marginRedlinePct: number;
  readonly laborOverheadPct: number;
  readonly freightAmount: number;
}

export interface PurchaseSuggestionRow {
  readonly materialCode: string;
  readonly materialName: string;
  readonly grossRequirement: number;
  readonly currentStock: number;
  readonly otherReservedQty: number;
  readonly effectiveAvailable: number;
  readonly netRequirement: number;
  readonly moq: number;
  readonly mpq: number;
  readonly suggestedPurchaseQty: number;
  readonly excessQty: number;
  readonly isDedicated: boolean;
  readonly purchaseUnitPrice: number;
  readonly purchaseCost: number;
  readonly obsolescenceRiskCost: number;
  readonly ysPlanOrderQty: number;
  readonly duplicateOrderRisk: boolean;
}

export interface MrpRunDetailData {
  readonly run: RecentRunSummary & {
    readonly marginRedlinePct: number;
    readonly laborOverheadPct: number;
    readonly freightAmount: number;
    readonly totalDemandLines: number;
    readonly createdBy: string | null;
  };
  readonly summary: Record<string, unknown>;
  readonly marginBreakdown: {
    readonly stage1?: {
      readonly revenueExTax: number;
      readonly materialCost: number;
      readonly totalCost: number;
      readonly marginPct: number | null;
    };
    readonly stage2?: {
      readonly lockedStockCost: number;
      readonly netPurchaseCost: number;
      readonly obsolescenceRiskCost: number;
      readonly bookTotalCost: number;
      readonly bookMarginPct: number | null;
      readonly riskTotalCost: number;
      readonly riskMarginPct: number | null;
    };
    readonly stage3?: {
      readonly actualMaterialCost: number;
      readonly actualSubcontractCost: number;
      readonly totalCost: number;
      readonly marginPct: number | null;
    };
  };
  readonly purchaseSuggestions: readonly PurchaseSuggestionRow[];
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
      // ignore
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function appendOverviewParams(
  sp: URLSearchParams,
  params: Omit<MrpOverviewParams, "page" | "page_size" | "time_bucket">,
) {
  sp.set("perspective", params.perspective);
  if (params.status && params.status !== "all") sp.set("status", params.status);
  if (params.include_archived) sp.set("include_archived", "true");
  if (params.archived_only) sp.set("archived_only", "true");
  if (params.has_bom !== null && params.has_bom !== undefined) {
    sp.set("has_bom", String(params.has_bom));
  }
  if (params.only_below_redline) sp.set("only_below_redline", "true");
  if (params.year && params.year !== "all") sp.set("year", params.year);
  if (params.search?.trim()) sp.set("search", params.search.trim());
  if (params.margin_redline_pct !== undefined) {
    sp.set("margin_redline_pct", String(params.margin_redline_pct));
  }
  if (params.labor_overhead_pct !== undefined) {
    sp.set("labor_overhead_pct", String(params.labor_overhead_pct));
  }
  sp.set("sort_by", params.sort_by);
  sp.set("sort_order", params.sort_order);
}

// ==================== 3 Export URL Builders ====================

export function buildMrpMarginsExportUrl(
  params: Omit<MrpOverviewParams, "page" | "page_size" | "time_bucket">,
): string {
  const sp = new URLSearchParams();
  appendOverviewParams(sp, params);
  return `/api/mrp/margins/export?${sp.toString()}`;
}

export function buildMrpRunExportUrl(runId: string): string {
  return `/api/mrp/runs/${encodeURIComponent(runId)}/export`;
}

export function buildMrpMaterialSourcesExportUrl(
  runId: string,
  materialCode: string,
): string {
  return `/api/mrp/runs/${encodeURIComponent(runId)}/materials/${encodeURIComponent(materialCode)}/sources/export`;
}

export function triggerBrowserDownload(href: string): void {
  void downloadWithAuth(href, "mrp_export.csv");
}

// ==================== Fetchers (19 endpoints) ====================

export async function fetchMrpOverview(
  params: MrpOverviewParams,
  signal?: AbortSignal,
): Promise<MrpOverviewData> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.page_size),
    time_bucket: params.time_bucket ?? "month",
  });
  appendOverviewParams(sp, params);
  const res = await authFetch(`/api/mrp/overview?${sp.toString()}`, { signal });
  const body = await parseJsonOrThrow<{ data: MrpOverviewData }>(res);
  return body.data;
}

export async function fetchMrpDrilldown(
  targetKey: string,
  marginRedlinePct = 18,
  laborOverheadPct = 8,
  signal?: AbortSignal,
): Promise<MrpDrilldownData> {
  const sp = new URLSearchParams({
    target_key: targetKey,
    margin_redline_pct: String(marginRedlinePct),
    labor_overhead_pct: String(laborOverheadPct),
  });
  const res = await authFetch(`/api/mrp/drilldown?${sp.toString()}`, { signal });
  const body = await parseJsonOrThrow<{ data: MrpDrilldownData }>(res);
  return body.data;
}

export async function refreshMrpCacheApi(
  dryRun = false,
): Promise<MrpCacheRefreshData> {
  const res = await authFetch("/api/mrp/cache/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dryRun }),
  });
  const body = await parseJsonOrThrow<{ data: MrpCacheRefreshData }>(res);
  return body.data;
}

export async function archiveMrpProjectApi(
  targetKey: string,
  archived: boolean,
  archiveNote?: string,
): Promise<Record<string, unknown>> {
  const res = await authFetch(
    `/api/mrp/projects/${encodeURIComponent(targetKey)}/archive`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        archived,
        archiveNote: archiveNote?.trim() || null,
      }),
    },
  );
  const body = await parseJsonOrThrow<{ data: Record<string, unknown> }>(res);
  return body.data;
}

export async function archiveMrpProjectsBatchApi(
  targetKeys: readonly string[],
  archived: boolean,
  archiveNote?: string,
): Promise<Record<string, unknown>> {
  const res = await authFetch("/api/mrp/projects/archive-batch", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      targetKeys,
      archived,
      archiveNote: archiveNote?.trim() || null,
    }),
  });
  const body = await parseJsonOrThrow<{ data: Record<string, unknown> }>(res);
  return body.data;
}

export async function fetchBomRelations(
  params: {
    page: number;
    page_size: number;
    project_code?: string;
    parent_code?: string;
    component_code?: string;
    search?: string;
  },
  signal?: AbortSignal,
): Promise<{ data: readonly BomRelationRow[]; meta: BomRelationsMeta }> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(Math.min(100, params.page_size)),
  });
  if (params.project_code?.trim()) {
    sp.set("project_code", params.project_code.trim());
  }
  if (params.parent_code?.trim()) {
    sp.set("parent_code", params.parent_code.trim());
  }
  if (params.component_code?.trim()) {
    sp.set("component_code", params.component_code.trim());
  }
  if (params.search?.trim()) sp.set("search", params.search.trim());
  const res = await authFetch(`/api/mrp/bom-relations?${sp.toString()}`, {
    signal,
  });
  return parseJsonOrThrow<{
    data: readonly BomRelationRow[];
    meta: BomRelationsMeta;
  }>(res);
}

export async function fetchBomSnapshots(
  signal?: AbortSignal,
): Promise<readonly BomSnapshotItem[]> {
  const res = await authFetch("/api/mrp/bom-snapshots", { signal });
  const body = await parseJsonOrThrow<{ data: BomSnapshotItem[] }>(res);
  return body.data;
}

export async function createBomSnapshotApi(payload: {
  projectCode?: string | null;
  parentMaterialCode: string;
  parentMaterialName?: string | null;
  versionLabel: string;
  notes?: string | null;
  lines?: readonly BomSnapshotLine[];
}): Promise<BomSnapshotItem> {
  const res = await authFetch("/api/mrp/bom-snapshots", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: BomSnapshotItem }>(res);
  return body.data;
}

export async function fetchBomSnapshotDiff(
  baseSnapshotId: string,
  targetSnapshotId?: string | null,
  signal?: AbortSignal,
): Promise<BomSnapshotDiffData> {
  const sp = new URLSearchParams({ base_snapshot_id: baseSnapshotId });
  if (targetSnapshotId) sp.set("target_snapshot_id", targetSnapshotId);
  const res = await authFetch(`/api/mrp/bom-snapshots/diff?${sp.toString()}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: BomSnapshotDiffData }>(res);
  return body.data;
}

export async function fetchMrpPolicies(
  params: {
    page: number;
    page_size: number;
    search?: string;
    is_dedicated?: boolean | null;
  },
  signal?: AbortSignal,
): Promise<{ data: readonly PolicyItem[]; meta: BomRelationsMeta }> {
  const sp = new URLSearchParams({
    page: String(params.page),
    page_size: String(params.page_size),
  });
  if (params.search?.trim()) sp.set("search", params.search.trim());
  if (params.is_dedicated !== null && params.is_dedicated !== undefined) {
    sp.set("is_dedicated", String(params.is_dedicated));
  }
  const res = await authFetch(`/api/mrp/policies?${sp.toString()}`, { signal });
  return parseJsonOrThrow<{
    data: readonly PolicyItem[];
    meta: BomRelationsMeta;
  }>(res);
}

export async function upsertMrpPolicyApi(
  payload: PolicyUpsertPayload,
): Promise<PolicyItem> {
  const res = await authFetch("/api/mrp/policies", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: PolicyItem }>(res);
  return body.data;
}

export async function updateMrpPolicyApi(
  policyId: string,
  payload: Partial<PolicyUpsertPayload>,
): Promise<PolicyItem> {
  const res = await authFetch(`/api/mrp/policies/${encodeURIComponent(policyId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: PolicyItem }>(res);
  return body.data;
}

export async function deleteMrpPolicyApi(policyId: string): Promise<void> {
  const res = await authFetch(`/api/mrp/policies/${encodeURIComponent(policyId)}`, {
    method: "DELETE",
  });
  await parseJsonOrThrow(res);
}

export async function inferMrpPoliciesApi(
  dryRun: boolean,
  limit = 30,
): Promise<PolicyInferData> {
  const res = await authFetch("/api/mrp/policies/infer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dryRun, limit }),
  });
  const body = await parseJsonOrThrow<{ data: PolicyInferData }>(res);
  return body.data;
}

export async function fetchMrpReservations(
  params?: { status?: string; project_code?: string; material_code?: string },
  signal?: AbortSignal,
): Promise<readonly ReservationItem[]> {
  const sp = new URLSearchParams();
  if (params?.status && params.status !== "all") sp.set("status", params.status);
  if (params?.project_code?.trim()) {
    sp.set("project_code", params.project_code.trim());
  }
  if (params?.material_code?.trim()) {
    sp.set("material_code", params.material_code.trim());
  }
  const qs = sp.toString();
  const res = await authFetch(`/api/mrp/reservations${qs ? `?${qs}` : ""}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: ReservationItem[] }>(res);
  return body.data;
}

export async function createMrpReservationApi(payload: {
  projectCode?: string | null;
  salesOrderCode?: string | null;
  materialCode: string;
  materialName?: string | null;
  reservedQty: number;
  priority: number;
  notes?: string | null;
}): Promise<ReservationItem> {
  const res = await authFetch("/api/mrp/reservations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: ReservationItem }>(res);
  return body.data;
}

export async function updateMrpReservationApi(
  reservationId: string,
  payload: {
    reservedQty?: number;
    priority?: number;
    status?: "active" | "released" | "consumed";
    notes?: string | null;
  },
): Promise<ReservationItem> {
  const res = await authFetch(
    `/api/mrp/reservations/${encodeURIComponent(reservationId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  const body = await parseJsonOrThrow<{ data: ReservationItem }>(res);
  return body.data;
}

export async function deleteMrpReservationApi(
  reservationId: string,
): Promise<void> {
  const res = await authFetch(
    `/api/mrp/reservations/${encodeURIComponent(reservationId)}`,
    { method: "DELETE" },
  );
  await parseJsonOrThrow(res);
}

export async function runMrpSimulationApi(
  payload: MrpSimulatePayload,
): Promise<MrpRunDetailData> {
  const res = await authFetch("/api/mrp/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonOrThrow<{ data: MrpRunDetailData }>(res);
  return body.data;
}

export async function fetchMrpRuns(
  limit = 30,
  signal?: AbortSignal,
): Promise<readonly RecentRunSummary[]> {
  const res = await authFetch(`/api/mrp/runs?limit=${limit}`, { signal });
  const body = await parseJsonOrThrow<{ data: RecentRunSummary[] }>(res);
  return body.data;
}

export async function fetchMrpRunDetail(
  runId: string,
  signal?: AbortSignal,
): Promise<MrpRunDetailData> {
  const res = await authFetch(`/api/mrp/runs/${encodeURIComponent(runId)}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: MrpRunDetailData }>(res);
  return body.data;
}

// ==================== TanStack Query Hooks ====================

export function useMrpOverviewQuery(params: MrpOverviewParams) {
  return useQuery({
    queryKey: ["mrp", "overview", params],
    queryFn: ({ signal }) => fetchMrpOverview(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useMrpDrilldownQuery(
  targetKey: string | null,
  marginRedlinePct: number,
  laborOverheadPct: number,
) {
  return useQuery({
    queryKey: ["mrp", "drilldown", targetKey, marginRedlinePct, laborOverheadPct],
    queryFn: ({ signal }) =>
      fetchMrpDrilldown(targetKey!, marginRedlinePct, laborOverheadPct, signal),
    enabled: Boolean(targetKey),
    retry: 1,
  });
}

export function useBomRelationsQuery(params: {
  page: number;
  page_size: number;
  project_code?: string;
  parent_code?: string;
  component_code?: string;
  search?: string;
}) {
  return useQuery({
    queryKey: ["mrp", "bom-relations", params],
    queryFn: ({ signal }) => fetchBomRelations(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useBomSnapshotsQuery() {
  return useQuery({
    queryKey: ["mrp", "bom-snapshots"],
    queryFn: ({ signal }) => fetchBomSnapshots(signal),
    retry: 1,
  });
}

export function useBomSnapshotDiffQuery(
  baseSnapshotId: string | null,
  targetSnapshotId?: string | null,
) {
  return useQuery({
    queryKey: ["mrp", "bom-diff", baseSnapshotId, targetSnapshotId ?? "current"],
    queryFn: ({ signal }) =>
      fetchBomSnapshotDiff(baseSnapshotId!, targetSnapshotId, signal),
    enabled: Boolean(baseSnapshotId),
    retry: 1,
  });
}

export function useMrpPoliciesQuery(params: {
  page: number;
  page_size: number;
  search?: string;
  is_dedicated?: boolean | null;
}) {
  return useQuery({
    queryKey: ["mrp", "policies", params],
    queryFn: ({ signal }) => fetchMrpPolicies(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useMrpReservationsQuery(params?: {
  status?: string;
  project_code?: string;
  material_code?: string;
}) {
  return useQuery({
    queryKey: ["mrp", "reservations", params],
    queryFn: ({ signal }) => fetchMrpReservations(params, signal),
    retry: 1,
  });
}

export function useMrpRunsQuery(limit = 30) {
  return useQuery({
    queryKey: ["mrp", "runs", limit],
    queryFn: ({ signal }) => fetchMrpRuns(limit, signal),
    retry: 1,
  });
}

export function useMrpRunDetailQuery(runId: string | null) {
  return useQuery({
    queryKey: ["mrp", "run-detail", runId],
    queryFn: ({ signal }) => fetchMrpRunDetail(runId!, signal),
    enabled: Boolean(runId),
    retry: 1,
  });
}

export function useInvalidateMrp() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["mrp"] });
  };
}

export function useRefreshMrpCacheMutation() {
  const invalidate = useInvalidateMrp();
  return useMutation({
    mutationFn: (dryRun: boolean) => refreshMrpCacheApi(dryRun),
    onSuccess: invalidate,
  });
}

export function useArchiveProjectMutation() {
  const invalidate = useInvalidateMrp();
  return useMutation({
    mutationFn: ({
      targetKey,
      archived,
      archiveNote,
    }: {
      targetKey: string;
      archived: boolean;
      archiveNote?: string;
    }) => archiveMrpProjectApi(targetKey, archived, archiveNote),
    onSuccess: invalidate,
  });
}

export function useArchiveBatchMutation() {
  const invalidate = useInvalidateMrp();
  return useMutation({
    mutationFn: ({
      targetKeys,
      archived,
      archiveNote,
    }: {
      targetKeys: readonly string[];
      archived: boolean;
      archiveNote?: string;
    }) => archiveMrpProjectsBatchApi(targetKeys, archived, archiveNote),
    onSuccess: invalidate,
  });
}
