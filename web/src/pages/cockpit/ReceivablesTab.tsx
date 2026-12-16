import { useCallback, useState } from "react";
import {
  type ReceivablesLedgersFilterParams,
  useReceivablesFilterOptionsQuery,
  useReceivablesLedgersQuery,
  useReceivablesOverviewQuery,
} from "../../api/receivables";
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

  return (
    <div className="space-y-5">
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
        onOpenDetail={setSelectedLedgerId}
      />

      <ReceivablesDetailDrawer
        ledgerId={selectedLedgerId}
        onClose={() => setSelectedLedgerId(null)}
      />
    </div>
  );
}
