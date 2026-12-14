import { CheckCircle2, FileSearch, RotateCcw } from "lucide-react";
import {
  fmtMoney,
  fmtPct,
  type GmOrderRow,
  type GmSelectionSummaryData,
} from "../../api/gross-margin";
import { Button } from "#components/ui/button";
import { Card, CardContent } from "#components/ui/card";
import { Checkbox } from "#components/ui/checkbox";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";
import { Skeleton } from "#components/ui/skeleton";
import { Spinner } from "#components/ui/spinner";
import { StatusToneBadge } from "./StatusToneBadge";

export function OrdersTableSection({
  rows,
  isLoading,
  isFetching,
  page,
  pageSize,
  total,
  totalPages,
  selectedOrderNos,
  selectionSummary,
  selectionLoading,
  selectionError,
  onToggleOrder,
  onToggleCurrentPageOrders,
  onClearSelection,
  onPageChange,
  onPageSizeChange,
  onDrillOrder,
  onResetFilters,
}: {
  readonly rows: readonly GmOrderRow[];
  readonly isLoading: boolean;
  readonly isFetching: boolean;
  readonly page: number;
  readonly pageSize: number;
  readonly total: number;
  readonly totalPages: number;
  readonly selectedOrderNos: readonly string[];
  readonly selectionSummary: GmSelectionSummaryData | undefined;
  readonly selectionLoading: boolean;
  readonly selectionError: boolean;
  readonly onToggleOrder: (orderNo: string) => void;
  readonly onToggleCurrentPageOrders: (pageOrderNos: readonly string[]) => void;
  readonly onClearSelection: () => void;
  readonly onPageChange: (nextPage: number) => void;
  readonly onPageSizeChange: (nextSize: number) => void;
  readonly onDrillOrder: (orderNo: string) => void;
  readonly onResetFilters: () => void;
}) {
  const uniquePageOrderNos = Array.from(new Set(rows.map((r) => r.orderNo)));
  const allPageChecked =
    uniquePageOrderNos.length > 0 &&
    uniquePageOrderNos.every((no) => selectedOrderNos.includes(no));

  return (
    <div className="space-y-3">
      {selectedOrderNos.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-primary/40 bg-primary/5 px-3.5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="flex items-center gap-1.5 font-semibold text-primary">
              <CheckCircle2 className="size-4" aria-hidden />
              已自由勾选 {selectedOrderNos.length} 张订单
            </span>
            {selectionLoading ? (
              <span className="flex items-center gap-1.5 text-muted-foreground">
                <Spinner className="size-3.5" />
                正在实时计算加权毛利率…
              </span>
            ) : selectionError ? (
              <span className="text-destructive">
                加权汇总计算失败，请稍后重试
              </span>
            ) : selectionSummary ? (
              <>
                <span>
                  覆盖 <strong>{selectionSummary.lineCount}</strong> 条明细行
                </span>
                <span>
                  合计不含税收入{" "}
                  <strong>{fmtMoney(selectionSummary.orderExclTaxAmt)}</strong>
                </span>
                <span>
                  T0 加权毛利{" "}
                  <strong className="text-primary">
                    {fmtPct(selectionSummary.t0GmPct)}
                  </strong>
                </span>
                <span>
                  T1 风险毛利{" "}
                  <strong>{fmtPct(selectionSummary.t1RiskGmPct)}</strong>
                </span>
                <span>
                  T2 实际毛利{" "}
                  <strong className="text-emerald-600">
                    {fmtPct(selectionSummary.t2ActualGmPct)}
                  </strong>
                </span>
              </>
            ) : null}
          </div>
          <Button size="xs" variant="ghost" onClick={onClearSelection}>
            清空勾选
          </Button>
        </div>
      )}

      <Card size="sm">
        <CardContent className="space-y-3">
          {isLoading && rows.length === 0 ? (
            <div className="space-y-2 py-2">
              {Array.from({ length: 8 }).map((_, idx) => (
                <Skeleton key={idx} className="h-9 w-full" />
              ))}
            </div>
          ) : rows.length === 0 ? (
            <Empty className="min-h-60 border">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <FileSearch />
                </EmptyMedia>
                <EmptyTitle>未匹配到符合筛选条件的订单明细</EmptyTitle>
                <EmptyDescription>
                  当前日期范围、销售类型、质检切面或搜索关键词下没有记录。
                </EmptyDescription>
              </EmptyHeader>
              <EmptyContent>
                <Button size="sm" variant="outline" onClick={onResetFilters}>
                  <RotateCcw className="size-3.5" aria-hidden />
                  重置筛选条件
                </Button>
              </EmptyContent>
            </Empty>
          ) : (
            <div
              className={`max-h-[68vh] overflow-auto rounded-lg border transition-opacity ${
                isFetching ? "opacity-75" : "opacity-100"
              }`}
            >
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="w-8 px-2 py-2 text-center">
                      <Checkbox
                        checked={allPageChecked}
                        onCheckedChange={() =>
                          onToggleCurrentPageOrders(uniquePageOrderNos)
                        }
                        aria-label="全选本页订单"
                      />
                    </th>
                    <th className="whitespace-nowrap px-2 py-2">订单号</th>
                    <th className="whitespace-nowrap px-1.5 py-2">日期</th>
                    <th className="whitespace-nowrap px-1.5 py-2">状态</th>
                    <th className="whitespace-nowrap px-2 py-2">项目 / 类型</th>
                    <th className="whitespace-nowrap px-2 py-2">客户 / 部门</th>
                    <th className="whitespace-nowrap px-2 py-2">成品 / 商品</th>
                    <th className="whitespace-nowrap px-1.5 py-2">成本基准</th>
                    <th className="whitespace-nowrap px-2 py-2 text-right">
                      不含税收入
                    </th>
                    <th className="whitespace-nowrap px-1.5 py-2 text-right">
                      T0预估
                    </th>
                    <th className="whitespace-nowrap px-1.5 py-2 text-right">
                      T1风险
                    </th>
                    <th className="whitespace-nowrap px-1.5 py-2 text-right">
                      T2实际
                    </th>
                    <th className="whitespace-nowrap px-1.5 py-2 text-right">
                      偏差
                    </th>
                    <th className="sticky right-0 z-20 whitespace-nowrap bg-muted px-2 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]">
                      穿透
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((r) => {
                    const checked = selectedOrderNos.includes(r.orderNo);
                    return (
                      <tr
                        key={r.id}
                        className={
                          checked ? "bg-primary/5" : "hover:bg-muted/30"
                        }
                      >
                        <td className="px-2 py-1.5 text-center">
                          <Checkbox
                            checked={checked}
                            onCheckedChange={() => onToggleOrder(r.orderNo)}
                            aria-label={`选择订单 ${r.orderNo}`}
                          />
                        </td>
                        <td
                          className="whitespace-nowrap px-2 py-1.5 font-mono text-[11px] font-medium"
                          title={r.orderNo}
                        >
                          {r.orderNo}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5 font-mono text-[11px] text-muted-foreground">
                          {r.orderDate}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5">
                          <StatusToneBadge
                            tone={
                              r.orderStatus === "已完成"
                                ? "success"
                                : r.orderStatus === "待发货"
                                  ? "info"
                                  : "neutral"
                            }
                          >
                            {r.orderStatus}
                          </StatusToneBadge>
                        </td>
                        <td
                          className="max-w-[140px] truncate px-2 py-1.5 xl:max-w-[180px]"
                          title={`${r.projectCode || "未挂项目"} · ${r.salesType}`}
                        >
                          <div className="truncate font-medium">
                            {r.projectCode || "未挂项目"}
                          </div>
                          <div className="truncate text-[11px] text-muted-foreground">
                            {r.salesType}
                          </div>
                        </td>
                        <td
                          className="max-w-[160px] truncate px-2 py-1.5 xl:max-w-[220px]"
                          title={`${r.customerName || "—"}（${r.salesDept || "—"} · ${r.salesPerson || "—"}）`}
                        >
                          <div className="truncate">
                            {r.customerName || "—"}
                          </div>
                          <div className="truncate text-[11px] text-muted-foreground">
                            {r.salesDept || "—"} · {r.salesPerson || "—"}
                          </div>
                        </td>
                        <td
                          className="max-w-[160px] truncate px-2 py-1.5 xl:max-w-[220px]"
                          title={`${r.materialCode} ${r.materialName || ""}`}
                        >
                          <div className="truncate font-mono text-[11px]">
                            {r.materialCode}
                          </div>
                          <div className="truncate text-[11px] text-muted-foreground">
                            {r.materialName || "—"}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5">
                          {r.costBasis === "bom" ? (
                            <StatusToneBadge tone="success">
                              BOM展开
                            </StatusToneBadge>
                          ) : r.costBasis === "fxm_stock_fallback" ? (
                            <StatusToneBadge tone="info">
                              FXM兜底
                            </StatusToneBadge>
                          ) : r.costBasis === "order_cost_fallback" ? (
                            <StatusToneBadge tone="neutral">
                              订单价
                            </StatusToneBadge>
                          ) : (
                            <StatusToneBadge tone="warning">
                              缺成本
                            </StatusToneBadge>
                          )}
                        </td>
                        <td
                          className="whitespace-nowrap px-2 py-1.5 text-right font-mono font-medium"
                          title={
                            r.origCurrency && r.origCurrency !== "CNY"
                              ? `原币 ${r.origCurrency}，按订单当时即期汇率 ${r.exchangeRate} 折算为人民币 CNY 不含税金额`
                              : "人民币 CNY 不含税金额"
                          }
                        >
                          <div>{fmtMoney(r.orderExclTaxAmt)}</div>
                          {r.origCurrency && r.origCurrency !== "CNY" && (
                            <div className="text-[10px] font-normal text-amber-700">
                              {r.origCurrency}@{r.exchangeRate}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5 text-right font-mono">
                          {r.costBasis === "missing" ? (
                            <span className="text-amber-600">待补</span>
                          ) : (
                            fmtPct(r.t0GmPct)
                          )}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5 text-right font-mono">
                          {r.costBasis === "missing" ? (
                            <span className="text-amber-600">待补</span>
                          ) : (
                            fmtPct(r.t1RiskGmPct)
                          )}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5 text-right font-mono font-semibold">
                          {fmtPct(r.t2ActualGmPct)}
                        </td>
                        <td className="whitespace-nowrap px-1.5 py-1.5 text-right font-mono">
                          {r.deviationPct === null ? (
                            "—"
                          ) : (
                            <span
                              className={
                                r.deviationPct <= -3
                                  ? "font-semibold text-destructive"
                                  : "text-emerald-600"
                              }
                            >
                              {r.deviationPct > 0 ? "+" : ""}
                              {r.deviationPct}%
                            </span>
                          )}
                        </td>
                        <td
                          className={`sticky right-0 whitespace-nowrap px-1.5 py-1.5 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)] ${
                            checked ? "bg-primary/5" : "bg-card"
                          }`}
                        >
                          <Button
                            size="xs"
                            variant="ghost"
                            title="查看采购价差 / 材料量差四层归因"
                            onClick={() => onDrillOrder(r.orderNo)}
                          >
                            归因
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* 分页控制 */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
            <div>
              共 <strong className="text-foreground">{total}</strong> 条订单行，第{" "}
              <strong className="text-foreground">
                {page} / {totalPages}
              </strong>{" "}
              页
            </div>
            <div className="flex items-center gap-2">
              <select
                className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                value={pageSize}
                onChange={(e) => onPageSizeChange(Number(e.target.value) || 50)}
                aria-label="每页行数"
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
                disabled={page >= totalPages}
                onClick={() => onPageChange(Math.min(totalPages, page + 1))}
              >
                下一页
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
