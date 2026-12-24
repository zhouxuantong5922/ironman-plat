import { AlertCircle, CheckCircle2 } from "lucide-react";
import { useCallback, useState } from "react";
import {
  type ReceivablesLedgersFilterParams,
  useReceivablesFilterOptionsQuery,
  useReceivablesLedgersQuery,
  useReceivablesOverviewQuery,
  useRefreshReceivablesMutation,
} from "../../api/receivables";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { ReceivablesDetailDrawer } from "./ReceivablesDetailDrawer";
import { ReceivablesLedgersSection } from "./ReceivablesLedgersSection";
import { ReceivablesOverviewSection } from "./ReceivablesOverviewSection";

const DEFAULT_FILTERS: ReceivablesLedgersFilterParams = {
  keyword: "",
  sales_dept: "all",
  sales_person: "all",
  risk_pool: "all",
  stage_label: "all",
  is_warranty: null,
  is_disputed: null,
  aging_bucket: "all",
  min_overdue_days: null,
  sort_by: "unpaid_amt",
  sort_order: "desc",
};

export function ReceivablesTab() {
  const [filters, setFilters] =
    useState<ReceivablesLedgersFilterParams>(DEFAULT_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [selectedLedgerId, setSelectedLedgerId] = useState<string | null>(null);
  const [refreshMsg, setRefreshMsg] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const refreshMutation = useRefreshReceivablesMutation();

  const overviewQuery = useReceivablesOverviewQuery();
  const filterOptionsQuery = useReceivablesFilterOptionsQuery();
  const ledgersQuery = useReceivablesLedgersQuery({
    ...filters,
    page,
    page_size: pageSize,
  });

  const handleUpdateFilters = useCallback(
    (patch: Partial<ReceivablesLedgersFilterParams>) => {
      setFilters((prev) => ({ ...prev, ...patch }));
      setPage(1);
    },
    [],
  );

  const handleResetFilters = useCallback(() => {
    setFilters(DEFAULT_FILTERS);
    setPage(1);
  }, []);

  const handleRefreshLedgers = useCallback(async () => {
    setRefreshMsg(null);
    try {
      const res = await refreshMutation.mutateAsync();
      setRefreshMsg({
        type: "success",
        text: `应收催收台账已重算完成：扫描应收分录 ${res.scanned_ar_lines.toLocaleString("zh-CN")} 行（孙表去重后 ${res.deduped_ar_items.toLocaleString("zh-CN")} 项），生成有效台账 ${res.upserted_rows.toLocaleString("zh-CN")} 笔，净应收未收 ¥${res.total_unpaid_amt.toLocaleString("zh-CN", { minimumFractionDigits: 2 })}（耗时 ${res.duration_ms}ms）。`,
      });
    } catch (err) {
      setRefreshMsg({
        type: "error",
        text: err instanceof Error ? err.message : "重算应收台账失败",
      });
    }
  }, [refreshMutation]);

  return (
    <div className="space-y-5">
      {refreshMsg && (
        <Alert
          variant={refreshMsg.type === "error" ? "destructive" : "default"}
        >
          {refreshMsg.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {refreshMsg.type === "error" ? "应收台账重算失败" : "应收台账重算完成"}
          </AlertTitle>
          <AlertDescription>{refreshMsg.text}</AlertDescription>
        </Alert>
      )}

      <ReceivablesOverviewSection
        overview={overviewQuery.data}
        isLoading={overviewQuery.isLoading}
        isError={overviewQuery.isError}
        error={overviewQuery.error}
        onRetry={() => void overviewQuery.refetch()}
        onFilterByAging={(bucket) =>
          handleUpdateFilters({ aging_bucket: bucket })
        }
        onFilterByRiskPool={(risk_pool) => handleUpdateFilters({ risk_pool })}
        onFilterByDept={(sales_dept) => handleUpdateFilters({ sales_dept })}
        onFilterByCustomer={(customerName) =>
          handleUpdateFilters({ keyword: customerName })
        }
      />

      <ReceivablesLedgersSection
        filters={filters}
        filterOptions={filterOptionsQuery.data}
        rows={ledgersQuery.data?.data ?? []}
        meta={ledgersQuery.data?.meta}
        page={page}
        pageSize={pageSize}
        isLoading={ledgersQuery.isLoading}
        isFetching={ledgersQuery.isFetching}
        isError={ledgersQuery.isError}
        error={ledgersQuery.error}
        onUpdateFilters={handleUpdateFilters}
        onResetFilters={handleResetFilters}
        onPageChange={setPage}
        onPageSizeChange={(nextSize) => {
          setPageSize(nextSize);
          setPage(1);
        }}
        onRefetch={() => void ledgersQuery.refetch()}
        onRebuild={() => void handleRefreshLedgers()}
        isRebuilding={refreshMutation.isPending}
        onOpenDetail={setSelectedLedgerId}
      />

      <ReceivablesDetailDrawer
        ledgerId={selectedLedgerId}
        onClose={() => setSelectedLedgerId(null)}
      />
    </div>
  );
}
