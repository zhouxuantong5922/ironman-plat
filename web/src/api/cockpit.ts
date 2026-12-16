import { useQuery } from "@tanstack/react-query";
import { authFetch } from "../lib/auth-http";

export interface CockpitSummaryData {
  readonly sync: {
    readonly effectiveMode: string;
    readonly syncEnabled: boolean;
    readonly contracts: number;
    readonly purchaseOrders: number;
    readonly costLedgers: number;
    readonly totalMirrorRecords: number;
  };
  readonly grossMargin: {
    readonly orderCount: number;
    readonly lineCount: number;
    readonly orderExclTaxAmt: number;
    readonly realizedExclTaxAmt: number;
    readonly t0GmPct: number | null;
    readonly t2ActualGmPct: number | null;
    readonly missingCostCount: number;
  };
  readonly receivables: {
    readonly ledgerCount: number;
    readonly unpaidTotalAmt: number;
    readonly overdueUnpaidAmt: number;
    readonly overdueCount: number;
  };
}

export async function fetchCockpitSummary(
  signal?: AbortSignal,
): Promise<CockpitSummaryData> {
  const res = await authFetch("/api/cockpit/summary", { signal });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  const body = (await res.json()) as { data: CockpitSummaryData };
  return body.data;
}

export function useCockpitSummaryQuery() {
  return useQuery({
    queryKey: ["cockpit", "summary"],
    queryFn: ({ signal }) => fetchCockpitSummary(signal),
    retry: 1,
  });
}
