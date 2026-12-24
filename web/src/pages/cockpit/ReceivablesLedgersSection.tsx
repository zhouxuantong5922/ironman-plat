import {
  AlertCircle,
  Calculator,
  Download,
  FileSearch,
  MessageSquareText,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { fmtMoney } from "../../api/gross-margin";
import { downloadWithAuth } from "../../lib/auth-http";
import {
  type AgingBucketKey,
  buildReceivablesExportUrl,
  type ReceivablesFilterOptions,
  type ReceivablesLedgerItem,
  type ReceivablesLedgersFilterParams,
  type ReceivablesPageMeta,
  RISK_POOL_LABELS,
  type SortByField,
  type SortOrder,
} from "../../api/receivables";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function ReceivablesLedgersSection({
  filters,
  filterOptions,
  rows,
  meta,
  page,
  pageSize,
  isLoading,
  isFetching,
  isError,
  error,
  onUpdateFilters,
  onResetFilters,
  onPageChange,
  onPageSizeChange,
  onRefetch,
  onRebuild,
  isRebuilding = false,
  onOpenDetail,
}: {
  readonly filters: ReceivablesLedgersFilterParams;
  readonly filterOptions: ReceivablesFilterOptions | undefined;
  readonly rows: readonly ReceivablesLedgerItem[];
  readonly meta: ReceivablesPageMeta | undefined;
  readonly page: number;
  readonly pageSize: number;
  readonly isLoading: boolean;
  readonly isFetching: boolean;
  readonly isError: boolean;
  readonly error: unknown;
  readonly onUpdateFilters: (
    patch: Partial<ReceivablesLedgersFilterParams>,
  ) => void;
  readonly onResetFilters: () => void;
  readonly onPageChange: (nextPage: number) => void;
  readonly onPageSizeChange: (nextSize: number) => void;
  readonly onRefetch: () => void;
  readonly onRebuild?: () => void;
  readonly isRebuilding?: boolean;
  readonly onOpenDetail: (ledgerId: string) => void;
}) {
  const handleExport = () => {
    const href = buildReceivablesExportUrl(filters);
    void downloadWithAuth(href, "cockpit_receivables.csv");
  };

  return (
    <Card size="sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="text-sm">
          应收账款催收台账明细（匹配{" "}
          {(meta?.total ?? 0).toLocaleString("zh-CN")} 笔）
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          {onRebuild && (
            <Button
              size="sm"
              variant="default"
              onClick={onRebuild}
              disabled={isRebuilding}
              title="从最新 YS 应收事项/发票/收款单重算催收台账（孙表去重 + 红字冲抵 + 保留催收跟进记录）"
            >
              <Calculator
                className={`size-3.5 ${isRebuilding ? "animate-spin" : ""}`}
              />
              {isRebuilding ? "重算台账中…" : "重算应收台账"}
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            onClick={onRefetch}
            disabled={isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={(meta?.total ?? 0) === 0}
            onClick={handleExport}
          >
            <Download className="size-3.5" />
            导出 CSV ({meta?.total ?? 0} 笔)
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* 多维筛选条 */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Input
            className="h-8 w-52 text-xs"
            placeholder="搜客户 / 项目 / 订单 / 应收单 / 发票…"
            value={filters.keyword ?? ""}
            onChange={(e) => onUpdateFilters({ keyword: e.target.value })}
          />

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={filters.sales_dept ?? "all"}
            onChange={(e) => onUpdateFilters({ sales_dept: e.target.value })}
            aria-label="销售部门筛选"
          >
            <option value="all">全部部门</option>
            {(filterOptions?.sales_depts ?? []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={filters.sales_person ?? "all"}
            onChange={(e) => onUpdateFilters({ sales_person: e.target.value })}
            aria-label="业务员筛选"
          >
            <option value="all">全部业务员</option>
            {(filterOptions?.sales_persons ?? []).map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={filters.risk_pool ?? "all"}
            onChange={(e) => onUpdateFilters({ risk_pool: e.target.value })}
            aria-label="风险池筛选"
          >
            <option value="all">全部风险池</option>
            {(filterOptions?.risk_pools ?? []).map((rp) => (
              <option key={rp} value={rp}>
                {RISK_POOL_LABELS[rp] ?? rp}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={filters.stage_label ?? "all"}
            onChange={(e) => onUpdateFilters({ stage_label: e.target.value })}
            aria-label="账期阶段筛选"
          >
            <option value="all">全部账期阶段</option>
            {(filterOptions?.stage_labels ?? []).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={filters.aging_bucket ?? "all"}
            onChange={(e) =>
              onUpdateFilters({
                aging_bucket: e.target.value as AgingBucketKey | "all",
              })
            }
            aria-label="逾期账龄分档"
          >
            <option value="all">全部账龄</option>
            <option value="not_due">未逾期 (≤0天)</option>
            <option value="1_30">逾期 1-30 天</option>
            <option value="31_90">逾期 31-90 天</option>
            <option value="91_180">逾期 91-180 天</option>
            <option value="over_180">逾期 180 天以上</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={
              filters.is_warranty === true
                ? "true"
                : filters.is_warranty === false
                  ? "false"
                  : "all"
            }
            onChange={(e) =>
              onUpdateFilters({
                is_warranty:
                  e.target.value === "all" ? null : e.target.value === "true",
              })
            }
            aria-label="质保金筛选"
          >
            <option value="all">质保金：全部</option>
            <option value="true">仅看质保金</option>
            <option value="false">不含质保金</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={
              filters.is_disputed === true
                ? "true"
                : filters.is_disputed === false
                  ? "false"
                  : "all"
            }
            onChange={(e) =>
              onUpdateFilters({
                is_disputed:
                  e.target.value === "all" ? null : e.target.value === "true",
              })
            }
            aria-label="争议款筛选"
          >
            <option value="all">争议款：全部</option>
            <option value="true">仅看争议款</option>
            <option value="false">不含争议款</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={`${filters.sort_by}:${filters.sort_order}`}
            onChange={(e) => {
              const [sb, so] = e.target.value.split(":") as [
                SortByField,
                SortOrder,
              ];
              onUpdateFilters({ sort_by: sb, sort_order: so });
            }}
            aria-label="排序方式"
          >
            <option value="unpaid_amt:desc">按未收金额 ↓</option>
            <option value="overdue_days:desc">按逾期天数 ↓</option>
            <option value="due_date:asc">按到期日 ↑</option>
            <option value="remind_count:desc">按催收次数 ↓</option>
          </select>

          <Button size="sm" variant="ghost" onClick={onResetFilters}>
            <RotateCcw className="size-3.5" />
            重置
          </Button>
        </div>

        {/* 表格区域 */}
        {isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>应收台账列表加载失败</AlertTitle>
            <AlertDescription>
              {error instanceof Error ? error.message : "请求异常"}
            </AlertDescription>
          </Alert>
        ) : isLoading && rows.length === 0 ? (
          <div className="space-y-2">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        ) : rows.length === 0 ? (
          <Empty className="min-h-52 border">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <FileSearch />
              </EmptyMedia>
              <EmptyTitle>未匹配到符合筛选条件的应收台账</EmptyTitle>
              <EmptyDescription>
                请尝试清空关键词或重置账龄/风险池筛选项。
              </EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button size="sm" variant="outline" onClick={onResetFilters}>
                <RotateCcw className="size-3.5" />
                重置筛选
              </Button>
            </EmptyContent>
          </Empty>
        ) : (
          <div
            className={`max-h-[62vh] overflow-auto rounded-lg border transition-opacity ${
              isFetching ? "opacity-75" : "opacity-100"
            }`}
          >
            <table className="w-full min-w-[1080px] text-left text-xs">
              <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">应收单号 / 订单</th>
                  <th className="px-2.5 py-2">客户与项目</th>
                  <th className="px-2 py-2">部门 / 业务员</th>
                  <th className="px-2 py-2">风险池与标记</th>
                  <th className="px-2 py-2">到期日 / 逾期</th>
                  <th className="px-2.5 py-2 text-right">应收未收额</th>
                  <th className="px-2 py-2">承诺回款日</th>
                  <th className="px-2 py-2 text-right">催收次数</th>
                  <th className="sticky right-0 z-20 bg-muted px-2.5 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]">
                    操作
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((r) => (
                  <tr
                    key={r.id}
                    className="cursor-pointer hover:bg-muted/30"
                    onClick={() => onOpenDetail(r.id)}
                  >
                    <td className="whitespace-nowrap px-2.5 py-2">
                      <div className="font-mono font-medium">
                        {r.ar_doc_code}
                      </div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        {r.order_no || r.invoice_no || "—"}
                      </div>
                    </td>
                    <td className="max-w-[230px] px-2.5 py-2">
                      <div
                        className="truncate font-medium"
                        title={r.customer_name}
                      >
                        {r.customer_name}
                      </div>
                      <div
                        className="truncate text-[11px] text-muted-foreground"
                        title={r.project_name ?? ""}
                      >
                        {r.project_name || r.project_code || "未挂项目"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2">
                      <div>{r.sales_dept || "未分配"}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {r.sales_person || "—"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2">
                      <div className="flex flex-wrap items-center gap-1">
                        <StatusToneBadge
                          tone={
                            r.risk_pool === "overdue_high"
                              ? "danger"
                              : r.risk_pool === "overdue_mid" ||
                                  r.risk_pool === "overdue_mild"
                                ? "warning"
                                : "neutral"
                          }
                        >
                          {RISK_POOL_LABELS[r.risk_pool] ?? r.risk_pool}
                        </StatusToneBadge>
                        {r.is_warranty && (
                          <StatusToneBadge tone="info">质保金</StatusToneBadge>
                        )}
                        {r.is_disputed && (
                          <StatusToneBadge tone="danger">争议款</StatusToneBadge>
                        )}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 font-mono">
                      <div>{r.due_date}</div>
                      <div
                        className={`text-[11px] ${
                          r.overdue_days > 90
                            ? "font-semibold text-destructive"
                            : r.overdue_days > 0
                              ? "text-amber-600"
                              : "text-emerald-600"
                        }`}
                      >
                        {r.overdue_days > 0
                          ? `逾期 ${r.overdue_days} 天`
                          : "未逾期"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono font-semibold">
                      <div>{fmtMoney(r.unpaid_amt)}</div>
                      <div className="text-[10px] font-normal text-muted-foreground">
                        已收 {fmtMoney(r.received_amt)}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 font-mono text-muted-foreground">
                      {r.promised_date || "—"}
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 text-right font-mono">
                      {r.remind_count} 次
                    </td>
                    <td
                      className="sticky right-0 whitespace-nowrap bg-card px-2.5 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <Button
                        size="xs"
                        variant="outline"
                        onClick={() => onOpenDetail(r.id)}
                      >
                        <MessageSquareText className="size-3" />
                        催收跟进
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* 分页控制 */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
          <span>
            共 <strong>{meta?.total ?? 0}</strong> 笔，第{" "}
            <strong>{meta?.page ?? page}</strong> /{" "}
            <strong>{meta?.total_pages ?? 1}</strong> 页
          </span>
          <div className="flex items-center gap-2">
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={pageSize}
              onChange={(e) =>
                onPageSizeChange(Math.min(100, Number(e.target.value) || 20))
              }
            >
              <option value={20}>20 条/页</option>
              <option value={50}>50 条/页</option>
              <option value={100}>100 条/页</option>
            </select>
            <Button
              size="sm"
              variant="outline"
              disabled={page <= 1}
              onClick={() => onPageChange(Math.max(1, page - 1))}
            >
              上一页
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={page >= (meta?.total_pages ?? 1)}
              onClick={() =>
                onPageChange(Math.min(meta?.total_pages ?? 1, page + 1))
              }
            >
              下一页
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
