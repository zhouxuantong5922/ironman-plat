import { Calendar, RotateCcw } from "lucide-react";
import {
  fmtMoney,
  type GmBasis,
  type GmFilterOptions,
  type GmQualityFilter,
  type GmScopeMetadata,
  type GmSummaryMetrics,
} from "../../api/gross-margin";
import { Button } from "#components/ui/button";
import { Card, CardContent } from "#components/ui/card";
import { Input } from "#components/ui/input";

export function GrossMarginFilterBar({
  currentYear,
  basis,
  dateFrom,
  dateTo,
  salesType,
  salesDept,
  orderStatus,
  costBasis,
  search,
  laborPct,
  qualityFilter,
  drillBreadcrumb,
  filterOptions,
  scopeMetadata,
  kpis,
  onBasisChange,
  onDateRangeChange,
  onSalesTypeChange,
  onSalesDeptChange,
  onOrderStatusChange,
  onCostBasisChange,
  onSearchChange,
  onLaborPctChange,
  onClearSlice,
  onResetAll,
}: {
  readonly currentYear: number;
  readonly basis: GmBasis;
  readonly dateFrom: string;
  readonly dateTo: string;
  readonly salesType: string;
  readonly salesDept: string;
  readonly orderStatus: string;
  readonly costBasis: string;
  readonly search: string;
  readonly laborPct: string;
  readonly qualityFilter: GmQualityFilter;
  readonly drillBreadcrumb: string | null;
  readonly filterOptions: GmFilterOptions | undefined;
  readonly scopeMetadata: GmScopeMetadata | undefined;
  readonly kpis: GmSummaryMetrics | undefined;
  readonly onBasisChange: (next: GmBasis) => void;
  readonly onDateRangeChange: (from: string, to: string) => void;
  readonly onSalesTypeChange: (val: string) => void;
  readonly onSalesDeptChange: (val: string) => void;
  readonly onOrderStatusChange: (val: string) => void;
  readonly onCostBasisChange: (val: string) => void;
  readonly onSearchChange: (val: string) => void;
  readonly onLaborPctChange: (val: string) => void;
  readonly onClearSlice: () => void;
  readonly onResetAll: () => void;
}) {
  return (
    <div className="space-y-3">
      <Card size="sm">
        <CardContent className="space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-muted-foreground">统计口径：</span>
            <Button
              size="sm"
              variant={basis === "order" ? "default" : "outline"}
              onClick={() => onBasisChange("order")}
            >
              订单签约口径（按订单日期）
            </Button>
            <Button
              size="sm"
              variant={basis === "realized" ? "default" : "outline"}
              onClick={() => onBasisChange("realized")}
            >
              财务关账口径（按会计期间）
            </Button>
            <span className="mx-1 text-muted-foreground">｜</span>
            <Button
              size="sm"
              variant={
                dateFrom === `${currentYear}-01-01` &&
                dateTo === `${currentYear}-12-31`
                  ? "default"
                  : "outline"
              }
              onClick={() =>
                onDateRangeChange(
                  `${currentYear}-01-01`,
                  `${currentYear}-12-31`,
                )
              }
            >
              当年（{currentYear}年）
            </Button>
            <Button
              size="sm"
              variant={
                dateFrom === `${currentYear - 1}-01-01` &&
                dateTo === `${currentYear - 1}-12-31`
                  ? "default"
                  : "outline"
              }
              onClick={() =>
                onDateRangeChange(
                  `${currentYear - 1}-01-01`,
                  `${currentYear - 1}-12-31`,
                )
              }
            >
              上一年度（{currentYear - 1}年）
            </Button>
            <Button
              size="sm"
              variant={!dateFrom && !dateTo ? "default" : "outline"}
              onClick={() => onDateRangeChange("", "")}
            >
              历年全部
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={dateFrom}
              onChange={(e) => onDateRangeChange(e.target.value, dateTo)}
              aria-label="起始日期"
            />
            <span className="text-muted-foreground">~</span>
            <Input
              type="date"
              className="h-8 w-36 text-xs"
              value={dateTo}
              onChange={(e) => onDateRangeChange(dateFrom, e.target.value)}
              aria-label="结束日期"
            />

            <select
              className="h-8 rounded-lg border border-input bg-background px-2.5 text-xs outline-none focus-visible:border-ring"
              value={salesType}
              onChange={(e) => onSalesTypeChange(e.target.value)}
              aria-label="销售类型筛选"
            >
              <option value="all">全部销售类型</option>
              {(filterOptions?.salesTypes ?? []).map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>

            <select
              className="h-8 rounded-lg border border-input bg-background px-2.5 text-xs outline-none focus-visible:border-ring"
              value={salesDept}
              onChange={(e) => onSalesDeptChange(e.target.value)}
              aria-label="销售部门筛选"
            >
              <option value="all">全部销售部门</option>
              {(filterOptions?.salesDepts ?? []).map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>

            <select
              className="h-8 rounded-lg border border-input bg-background px-2.5 text-xs outline-none focus-visible:border-ring"
              value={orderStatus}
              onChange={(e) => onOrderStatusChange(e.target.value)}
              aria-label="订单状态筛选"
            >
              <option value="all">全部订单状态</option>
              {(filterOptions?.orderStatuses ?? []).map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>

            <select
              className="h-8 rounded-lg border border-input bg-background px-2.5 text-xs outline-none focus-visible:border-ring"
              value={costBasis}
              onChange={(e) => onCostBasisChange(e.target.value)}
              aria-label="成本基准筛选"
            >
              <option value="all">全部成本基准</option>
              <option value="bom">BOM 展开</option>
              <option value="fxm_stock_fallback">FXM 存货/采购价兜底</option>
              <option value="missing">缺成本基准(待补)</option>
            </select>

            <Input
              className="h-8 w-52 text-xs"
              placeholder="搜订单号 / 项目号 / 客户 / 物料…"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
            />

            <label className="flex items-center gap-1 text-muted-foreground">
              工费分摊%
              <Input
                type="number"
                min={0}
                max={100}
                step={0.5}
                className="h-8 w-16 text-xs"
                value={laborPct}
                onChange={(e) => onLaborPctChange(e.target.value)}
              />
            </label>

            <Button
              size="sm"
              variant="ghost"
              onClick={onResetAll}
              title="重置全部筛选条件"
            >
              <RotateCcw className="size-3.5" aria-hidden />
              重置
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* 时间范围、全量统计口径与多币种折算汇率透明提示条 */}
      <div className="space-y-1.5 rounded-xl border border-primary/25 bg-primary/5 px-3.5 py-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Calendar className="size-3.5 text-primary" aria-hidden />
            <span>
              <strong className="text-foreground">当前全量统计范围：</strong>
              {dateFrom || "最早"} ~ {dateTo || "至今"}（
              {basis === "realized" ? "财务关账口径" : "订单签约口径"}）
            </span>
            <span className="text-muted-foreground">｜</span>
            <span>
              全量汇总：
              <strong className="text-primary">
                {(kpis?.orderCount ?? 0).toLocaleString("zh-CN")} 张订单
              </strong>{" "}
              /{" "}
              <strong className="text-foreground">
                {(kpis?.lineCount ?? 0).toLocaleString("zh-CN")} 条明细行
              </strong>
              （有成本基准 {scopeMetadata?.costedRowCount ?? 0} 行 · 缺成本待补{" "}
              {scopeMetadata?.missingCostRowCount ?? 0}{" "}
              行；顶部 KPI、图表与透视矩阵均基于全量匹配范围）
            </span>
          </div>

          {(drillBreadcrumb || qualityFilter !== "all") && (
            <Button size="xs" variant="secondary" onClick={onClearSlice}>
              ← 返回原透视视图 / 清除切面
              {drillBreadcrumb ? `（${drillBreadcrumb}）` : ""}
            </Button>
          )}
        </div>

        {(scopeMetadata?.currencyBreakdown.length ?? 0) > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-primary/15 pt-1.5 text-[11px] text-muted-foreground">
            <strong className="text-foreground">币种与折算汇率说明：</strong>
            <span>
              所有金额均按各订单当时即期汇率折算为人民币 CNY 不含税口径；
            </span>
            {(scopeMetadata?.currencyBreakdown ?? []).map((cb) => (
              <span
                key={cb.currency}
                className="rounded bg-background px-1.5 py-0.5 text-foreground ring-1 ring-border"
              >
                {cb.currency}：{cb.orderCount} 单（{fmtMoney(cb.cnyExclTaxAmt)}
                {cb.currency !== "CNY"
                  ? ` · 当时汇率 ${
                      cb.minRate === cb.maxRate
                        ? cb.avgRate
                        : `${cb.minRate}~${cb.maxRate}，均 ${cb.avgRate}`
                    }`
                  : ""}
                ）
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
