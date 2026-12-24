import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export type GmBasis = "order" | "realized";
export type GmTimeGranularity = "month" | "quarter" | "year";
export type GmQualityFilter =
  | "all"
  | "rev_zero_cost"
  | "cost_zero_rev"
  | "missing_cost";

export interface GmSummaryMetrics {
  readonly orderCount: number;
  readonly lineCount: number;
  readonly orderExclTaxAmt: number;
  readonly realizedExclTaxAmt: number;
  readonly t0GmPct: number | null;
  readonly t1BookGmPct: number | null;
  readonly t1RiskGmPct: number | null;
  readonly t2ActualGmPct: number | null;
  readonly t0ProfitAmt: number;
  readonly t2ProfitAmt: number;
  readonly moqIdleRiskCost: number;
}

export interface GmDimBucket extends GmSummaryMetrics {
  readonly key: string;
  readonly qoqDeltaPct?: number | null;
}

export interface GmOrderRow {
  readonly id: string;
  readonly orderNo: string;
  readonly projectCode: string | null;
  readonly projectName: string | null;
  readonly salesType: string;
  readonly salesDept: string | null;
  readonly salesPerson: string | null;
  readonly customerName: string | null;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly orderDate: string;
  readonly acctPeriod: string | null;
  readonly orderStatus: string;
  readonly isClosedPeriod: boolean;
  readonly hasBom: boolean;
  readonly costBasis: string;
  readonly orderQty: number;
  readonly deliveredQty: number;
  readonly origCurrency: string;
  readonly exchangeRate: number;
  readonly orderExclTaxAmt: number;
  readonly realizedExclTaxAmt: number;
  readonly estBomMatCost: number;
  readonly dynMrpMatCost: number;
  readonly moqIdleRiskCost: number;
  readonly actMatCost: number;
  readonly actOutsourceFee: number;
  readonly t0GmPct: number | null;
  readonly t1RiskGmPct: number | null;
  readonly t2ActualGmPct: number | null;
  readonly deviationPct: number | null;
}

export interface GmQualityChecks {
  readonly timeMatching: {
    readonly status: "ok" | "warning";
    readonly revZeroCostCount: number;
    readonly costZeroRevCount: number;
    readonly summary: string;
  };
  readonly inventoryPosting: {
    readonly status: "ok" | "warning";
    readonly unpostedMatOutCount: number;
    readonly sampleDocCodes: readonly string[];
    readonly summary: string;
  };
  readonly glReconciliation: {
    readonly status: "ok" | "warning" | "info";
    readonly glMainRev: number;
    readonly glMainCost: number;
    readonly glRevDiffPct: number | null;
    readonly summary: string;
  };
  readonly fxmCoverage: {
    readonly status: "ok" | "warning";
    readonly fxmTotal: number;
    readonly fxmCovered: number;
    readonly missingCostCount: number;
    readonly fxmCoveragePct: number;
    readonly summary: string;
  };
}

export interface GmRefreshStatus {
  readonly running: boolean;
  readonly phase: string;
  readonly processed: number;
  readonly total: number;
  readonly percent: number;
  readonly lastRefreshedAt: string | null;
  readonly durationMs: number;
}

export interface GmCurrencyBreakdownItem {
  readonly currency: string;
  readonly orderCount: number;
  readonly lineCount: number;
  readonly cnyExclTaxAmt: number;
  readonly minRate: number;
  readonly maxRate: number;
  readonly avgRate: number;
}

export interface GmScopeMetadata {
  readonly totalWideRowCount: number;
  readonly matchedRowCount: number;
  readonly costedRowCount: number;
  readonly missingCostRowCount: number;
  readonly excludedStatuses: readonly string[];
  readonly currencyBreakdown: readonly GmCurrencyBreakdownItem[];
}

export interface GmFilterOptions {
  readonly salesTypes: readonly string[];
  readonly salesDepts: readonly string[];
  readonly orderStatuses: readonly string[];
  readonly availableYears: readonly string[];
}

export interface GmOverviewData {
  readonly basis: GmBasis;
  readonly kpis: GmSummaryMetrics;
  readonly qualityChecks: GmQualityChecks;
  readonly refreshStatus: GmRefreshStatus;
  readonly scopeMetadata: GmScopeMetadata;
  readonly filterOptions: GmFilterOptions;
  readonly timeSeries: readonly GmDimBucket[];
  readonly bySalesType: readonly GmDimBucket[];
  readonly byDepartment: readonly GmDimBucket[];
  readonly bySalesPerson: readonly GmDimBucket[];
  readonly byCustomer: readonly GmDimBucket[];
  readonly page: number;
  readonly pageSize: number;
  readonly total: number;
  readonly totalPages: number;
  readonly rows: readonly GmOrderRow[];
}

export interface GmSelectionSummaryData extends GmSummaryMetrics {
  readonly selectedOrderCount: number;
}

export interface GmMaterialVarianceItem {
  readonly materialCode: string;
  readonly materialName: string;
  readonly stdQty: number;
  readonly actualQty: number;
  readonly stdUnitPrice: number;
  readonly actualUnitPrice: number;
  readonly priceVariance: number;
  readonly qtyVariance: number;
  readonly ownerDept: string;
  readonly poDocCode: string | null;
}

export interface GmDrilldownData {
  readonly orderNo: string;
  readonly summary: GmSummaryMetrics;
  readonly attribution: {
    readonly priceVarianceTotal: number;
    readonly qtyVarianceTotal: number;
    readonly materialVariances: readonly GmMaterialVarianceItem[];
  };
  readonly documents: {
    readonly purchaseOrders: readonly {
      readonly docCode: string;
      readonly docDate: string;
      readonly vendorName: string;
      readonly materialCode: string;
      readonly qty: number;
      readonly unitPriceExTax: number;
    }[];
    readonly materialOuts: readonly {
      readonly docCode: string;
      readonly docDate: string;
      readonly materialCode: string;
      readonly materialName: string;
      readonly qty: number;
      readonly amount: number;
    }[];
    readonly subcontracts: readonly {
      readonly docCode: string;
      readonly docDate: string;
      readonly vendorName: string;
      readonly materialCode: string;
      readonly amount: number;
    }[];
  };
}

export interface GmOverviewParams {
  readonly basis: GmBasis;
  readonly dateFrom: string;
  readonly dateTo: string;
  readonly salesType: string;
  readonly salesDept: string;
  readonly orderStatus: string;
  readonly costBasis: string;
  readonly qualityFilter: GmQualityFilter;
  readonly search: string;
  readonly timeGranularity: GmTimeGranularity;
  readonly laborOverheadPct: number;
  readonly page: number;
  readonly pageSize: number;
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
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function appendFilterSearchParams(
  sp: URLSearchParams,
  params: Omit<GmOverviewParams, "page" | "pageSize" | "timeGranularity">,
) {
  sp.set("basis", params.basis);
  sp.set("labor_overhead_pct", String(params.laborOverheadPct));
  if (params.dateFrom) sp.set("date_from", params.dateFrom);
  if (params.dateTo) sp.set("date_to", params.dateTo);
  if (params.salesType !== "all") sp.set("sales_type", params.salesType);
  if (params.salesDept !== "all") sp.set("sales_dept", params.salesDept);
  if (params.orderStatus !== "all") sp.set("order_status", params.orderStatus);
  if (params.costBasis !== "all") sp.set("cost_basis", params.costBasis);
  if (params.qualityFilter !== "all") {
    sp.set("quality_filter", params.qualityFilter);
  }
  if (params.search.trim()) sp.set("search", params.search.trim());
}

export function buildGrossMarginExportUrl(
  params: Omit<GmOverviewParams, "page" | "pageSize" | "timeGranularity">,
): string {
  const sp = new URLSearchParams();
  appendFilterSearchParams(sp, params);
  return `/api/gross-margin/export?${sp.toString()}`;
}

export async function fetchGrossMarginOverview(
  params: GmOverviewParams,
  signal?: AbortSignal,
): Promise<GmOverviewData> {
  const sp = new URLSearchParams();
  appendFilterSearchParams(sp, params);
  sp.set("time_granularity", params.timeGranularity);
  sp.set("page", String(params.page));
  sp.set("page_size", String(params.pageSize));

  const res = await authFetch(`/api/gross-margin/overview?${sp.toString()}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: GmOverviewData }>(res);
  return body.data;
}

export async function fetchGrossMarginSelectionSummary(
  orderNos: readonly string[],
  laborOverheadPct: number,
  basis: GmBasis,
  signal?: AbortSignal,
): Promise<GmSelectionSummaryData> {
  const res = await authFetch("/api/gross-margin/selection-summary", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      orderNos,
      laborOverheadPct,
      basis,
    }),
    signal,
  });
  const body = await parseJsonOrThrow<{ data: GmSelectionSummaryData }>(res);
  return body.data;
}

export async function fetchGrossMarginDrilldown(
  orderNo: string,
  laborOverheadPct: number,
  signal?: AbortSignal,
): Promise<GmDrilldownData> {
  const sp = new URLSearchParams({
    order_no: orderNo,
    labor_overhead_pct: String(laborOverheadPct),
  });
  const res = await authFetch(`/api/gross-margin/drilldown?${sp.toString()}`, {
    signal,
  });
  const body = await parseJsonOrThrow<{ data: GmDrilldownData }>(res);
  return body.data;
}

export interface GmRefreshResult {
  readonly skipped: boolean;
  readonly scannedSalesLines: number;
  readonly upsertedRows: number;
  readonly removedRows: number;
  readonly durationMs: number;
  readonly refreshedAt: string;
}

export async function refreshGrossMarginWideTableApi(
  laborOverheadPct = 8,
): Promise<GmRefreshResult> {
  const res = await authFetch("/api/gross-margin/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ laborOverheadPct }),
  });
  const body = await parseJsonOrThrow<{ data: GmRefreshResult }>(res);
  return body.data;
}

export function useRefreshGrossMarginMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (laborOverheadPct?: number) =>
      refreshGrossMarginWideTableApi(laborOverheadPct ?? 8),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["gross-margin"] });
      void qc.invalidateQueries({ queryKey: ["cockpit"] });
    },
  });
}

export function useGrossMarginOverviewQuery(params: GmOverviewParams) {
  return useQuery({
    queryKey: ["gross-margin", "overview", params],
    queryFn: ({ signal }) => fetchGrossMarginOverview(params, signal),
    placeholderData: keepPreviousData,
    retry: 1,
  });
}

export function useGrossMarginSelectionQuery(
  orderNos: readonly string[],
  laborOverheadPct: number,
  basis: GmBasis,
) {
  return useQuery({
    queryKey: [
      "gross-margin",
      "selection-summary",
      orderNos,
      laborOverheadPct,
      basis,
    ],
    queryFn: ({ signal }) =>
      fetchGrossMarginSelectionSummary(
        orderNos,
        laborOverheadPct,
        basis,
        signal,
      ),
    enabled: orderNos.length > 0,
    retry: 1,
  });
}

export function useGrossMarginDrilldownQuery(
  orderNo: string | null,
  laborOverheadPct: number,
) {
  return useQuery({
    queryKey: ["gross-margin", "drilldown", orderNo, laborOverheadPct],
    queryFn: ({ signal }) =>
      fetchGrossMarginDrilldown(orderNo!, laborOverheadPct, signal),
    enabled: Boolean(orderNo),
    retry: 1,
  });
}

export function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  return `¥${n.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  return `${n.toFixed(2)}%`;
}
