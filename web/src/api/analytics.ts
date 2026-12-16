import { keepPreviousData, useQuery } from "@tanstack/react-query";

export type AnalyticsDomainKey =
  | "all"
  | "procurement"
  | "manufacturing"
  | "sales"
  | "finance";

export type SupplierSourceUnit =
  | "scm_purchase_order"
  | "mfg_subcontract_order"
  | "scm_purchase_in";

export type SupplierPriceMode = "tax_included" | "tax_excluded";

export type SupplierPriceSortBy =
  | "taxIncludedAmount"
  | "taxExcludedAmount"
  | "qty"
  | "latestPrice"
  | "avgPrice"
  | "variancePct"
  | "vendorCode"
  | "materialCode";

export type SortDir = "asc" | "desc";

export interface AnalyticsOverviewKpis {
  readonly order_count: number;
  readonly order_revenue_ex_tax: number;
  readonly realized_revenue_ex_tax: number;
  readonly avg_t0_margin_pct: number | null;
  readonly avg_t2_margin_pct: number | null;
  readonly procurement_spend: number;
  readonly unique_vendors: number;
  readonly ar_unpaid_total: number;
  readonly ar_overdue_total: number;
  readonly mrp_project_count: number;
  readonly mrp_obsolescence_risk: number;
}

export interface AnalyticsTrendPoint {
  readonly period: string;
  readonly order_revenue_ex_tax: number;
  readonly realized_revenue_ex_tax: number;
  readonly procurement_spend: number;
  readonly t2_margin_pct: number | null;
}

export interface AnalyticsDimItem {
  readonly key: string;
  readonly count: number;
  readonly amount: number;
  readonly secondary_amount: number;
  readonly margin_pct: number | null;
}

export interface AnalyticsOverviewData {
  readonly domain: AnalyticsDomainKey;
  readonly kpis: AnalyticsOverviewKpis;
  readonly monthly_trend: readonly AnalyticsTrendPoint[];
  readonly by_department: readonly AnalyticsDimItem[];
  readonly by_sales_type: readonly AnalyticsDimItem[];
  readonly top_customers: readonly AnalyticsDimItem[];
  readonly top_vendors: readonly AnalyticsDimItem[];
}

export interface AnalyticsFilterOptions {
  readonly sales_depts: readonly string[];
  readonly customers: readonly string[];
  readonly sales_types: readonly string[];
  readonly available_years: readonly string[];
  readonly domains: readonly string[];
}

export interface SupplierPriceRow {
  readonly vendorCode: string;
  readonly vendorName: string;
  readonly materialCode: string;
  readonly materialName: string;
  readonly currency: string;
  readonly qty: number;
  readonly taxExcludedAmount: number;
  readonly taxIncludedAmount: number;
  readonly minPrice: number;
  readonly maxPrice: number;
  readonly latestPrice: number;
  readonly avgPrice: number;
  readonly variancePct: number;
  readonly orderCount: number;
  readonly latestDocDate: string;
}

export interface SupplierPriceKpis {
  readonly totalGroups: number;
  readonly uniqueVendors: number;
  readonly uniqueMaterials: number;
  readonly totalQty: number;
  readonly totalTaxExcludedAmount: number;
  readonly totalTaxIncludedAmount: number;
  readonly highVarianceCount: number;
}

export interface SupplierPriceData {
  readonly sourceUnit: string;
  readonly priceMode: SupplierPriceMode;
  readonly currencies: readonly string[];
  readonly kpis: SupplierPriceKpis;
  readonly page: number;
  readonly pageSize: number;
  readonly total: number;
  readonly totalPages: number;
  readonly rows: readonly SupplierPriceRow[];
}

export interface SupplierPriceOrderItem {
  readonly docCode: string;
  readonly docDate: string;
  readonly projectCode: string | null;
  readonly qty: number;
  readonly taxRate: number;
  readonly currency: string;
  readonly unitPriceExTax: number;
  readonly unitPriceIncTax: number;
  readonly amountExTax: number;
  readonly amountIncTax: number;
}

export interface SupplierPeerVendorItem {
  readonly vendorCode: string;
  readonly vendorName: string;
  readonly currency: string;
  readonly qty: number;
  readonly minPrice: number;
  readonly maxPrice: number;
  readonly latestPrice: number;
  readonly avgPrice: number;
  readonly latestDocDate: string;
  readonly orderCount: number;
  readonly isCurrentVendor: boolean;
}

export interface SupplierPriceDrilldownData {
  readonly sourceUnit: string;
  readonly priceMode: SupplierPriceMode;
  readonly vendorCode: string;
  readonly materialCode: string;
  readonly materialName: string;
  readonly orders: readonly SupplierPriceOrderItem[];
  readonly peerVendors: readonly SupplierPeerVendorItem[];
}

export interface AnalyticsOverviewParams {
  domain?: AnalyticsDomainKey;
  date_from?: string;
  date_to?: string;
  sales_dept?: string;
  customer?: string;
}

export interface SupplierPriceParams {
  sourceUnit?: SupplierSourceUnit;
  priceMode?: SupplierPriceMode;
  dateFrom?: string;
  dateTo?: string;
  search?: string;
  onlyHighVariance?: boolean;
  sortBy?: SupplierPriceSortBy;
  sortDir?: SortDir;
  page?: number;
  pageSize?: number;
}

export interface SupplierPriceDrilldownParams {
  vendorCode: string;
  materialCode: string;
  sourceUnit?: SupplierSourceUnit;
  priceMode?: SupplierPriceMode;
  dateFrom?: string;
  dateTo?: string;
}

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

async function triggerCsvDownload(url: string, fallbackName: string): Promise<void> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`导出失败 (${response.status})`);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1] ?? fallbackName;
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}

function buildOverviewSearch(params: AnalyticsOverviewParams): string {
  const sp = new URLSearchParams();
  if (params.domain) sp.set("domain", params.domain);
  if (params.date_from) sp.set("date_from", params.date_from);
  if (params.date_to) sp.set("date_to", params.date_to);
  if (params.sales_dept) sp.set("sales_dept", params.sales_dept);
  if (params.customer?.trim()) sp.set("customer", params.customer.trim());
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

function buildSupplierPriceSearch(params: SupplierPriceParams): string {
  const sp = new URLSearchParams();
  if (params.sourceUnit) sp.set("sourceUnit", params.sourceUnit);
  if (params.priceMode) sp.set("priceMode", params.priceMode);
  if (params.dateFrom) sp.set("dateFrom", params.dateFrom);
  if (params.dateTo) sp.set("dateTo", params.dateTo);
  if (params.search?.trim()) sp.set("search", params.search.trim());
  if (params.onlyHighVariance) sp.set("onlyHighVariance", "true");
  if (params.sortBy) sp.set("sortBy", params.sortBy);
  if (params.sortDir) sp.set("sortDir", params.sortDir);
  if (params.page !== undefined) sp.set("page", String(params.page));
  if (params.pageSize !== undefined) sp.set("pageSize", String(params.pageSize));
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export async function fetchAnalyticsOverview(
  params: AnalyticsOverviewParams,
): Promise<AnalyticsOverviewData> {
  const res = await fetchJson<{ data: AnalyticsOverviewData }>(
    `/api/analytics/overview${buildOverviewSearch(params)}`,
  );
  return res.data;
}

export async function fetchAnalyticsFilterOptions(): Promise<AnalyticsFilterOptions> {
  const res = await fetchJson<{ data: AnalyticsFilterOptions }>(
    "/api/analytics/filter-options",
  );
  return res.data;
}

export async function exportAnalyticsOverviewCsv(
  params: AnalyticsOverviewParams,
): Promise<void> {
  const url = `/api/analytics/export${buildOverviewSearch(params)}`;
  await triggerCsvDownload(url, `analytics_overview_${params.domain ?? "all"}.csv`);
}

export async function fetchSupplierPrices(
  params: SupplierPriceParams,
): Promise<SupplierPriceData> {
  const res = await fetchJson<{ data: SupplierPriceData }>(
    `/api/analytics/supplier-prices${buildSupplierPriceSearch(params)}`,
  );
  return res.data;
}

export async function fetchSupplierPriceDrilldown(
  params: SupplierPriceDrilldownParams,
): Promise<SupplierPriceDrilldownData> {
  const sp = new URLSearchParams();
  sp.set("vendorCode", params.vendorCode);
  sp.set("materialCode", params.materialCode);
  if (params.sourceUnit) sp.set("sourceUnit", params.sourceUnit);
  if (params.priceMode) sp.set("priceMode", params.priceMode);
  if (params.dateFrom) sp.set("dateFrom", params.dateFrom);
  if (params.dateTo) sp.set("dateTo", params.dateTo);
  const res = await fetchJson<{ data: SupplierPriceDrilldownData }>(
    `/api/analytics/supplier-prices/drilldown?${sp.toString()}`,
  );
  return res.data;
}

export async function exportSupplierPricesCsv(
  params: Omit<SupplierPriceParams, "page" | "pageSize">,
): Promise<void> {
  const url = `/api/analytics/supplier-prices/export${buildSupplierPriceSearch(params)}`;
  await triggerCsvDownload(
    url,
    `supplier_prices_${params.sourceUnit ?? "scm_purchase_order"}.csv`,
  );
}

export function useAnalyticsOverviewQuery(params: AnalyticsOverviewParams) {
  return useQuery({
    queryKey: ["analytics", "overview", params],
    queryFn: () => fetchAnalyticsOverview(params),
    placeholderData: keepPreviousData,
  });
}

export function useAnalyticsFilterOptionsQuery() {
  return useQuery({
    queryKey: ["analytics", "filter-options"],
    queryFn: fetchAnalyticsFilterOptions,
    staleTime: 5 * 60 * 1000,
  });
}

export function useSupplierPricesQuery(params: SupplierPriceParams) {
  return useQuery({
    queryKey: ["analytics", "supplier-prices", params],
    queryFn: () => fetchSupplierPrices(params),
    placeholderData: keepPreviousData,
  });
}

export function useSupplierPriceDrilldownQuery(
  params: SupplierPriceDrilldownParams | null,
) {
  return useQuery({
    queryKey: ["analytics", "supplier-prices-drilldown", params],
    queryFn: () => fetchSupplierPriceDrilldown(params!),
    enabled: Boolean(params?.vendorCode && params?.materialCode),
  });
}
