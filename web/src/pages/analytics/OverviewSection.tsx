import * as echarts from "echarts";
import {
  AlertCircle,
  BarChart3,
  Download,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  type AnalyticsDimItem,
  type AnalyticsOverviewParams,
  type AnalyticsTrendPoint,
  exportAnalyticsOverviewCsv,
  useAnalyticsOverviewQuery,
} from "../../api/analytics";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";
import { Skeleton } from "#components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "#components/ui/table";

function fmtWan(val: number): string {
  if (!Number.isFinite(val)) return "—";
  if (Math.abs(val) >= 100_000_000) {
    return `¥${(val / 100_000_000).toFixed(2)} 亿`;
  }
  if (Math.abs(val) >= 10_000) {
    return `¥${(val / 10_000).toFixed(2)} 万`;
  }
  return `¥${val.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}`;
}

function fmtPct(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return `${val.toFixed(2)}%`;
}

function MonthlyTrendChart({
  points,
}: {
  readonly points: readonly AnalyticsTrendPoint[];
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || points.length === 0) return;
    const instance = echarts.init(el);

    const labels = points.map((p) => p.period);
    const orderRev = points.map((p) =>
      Number((p.order_revenue_ex_tax / 10_000).toFixed(2)),
    );
    const realizedRev = points.map((p) =>
      Number((p.realized_revenue_ex_tax / 10_000).toFixed(2)),
    );
    const procurement = points.map((p) =>
      Number((p.procurement_spend / 10_000).toFixed(2)),
    );
    const t2Margin = points.map((p) => p.t2_margin_pct);

    instance.setOption({
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: {
        top: 0,
        textStyle: { fontSize: 11 },
        data: [
          "订单不含税收入(万)",
          "已确认收入(万)",
          "采购支出(万)",
          "T2 实际毛利率(%)",
        ],
      },
      grid: { left: 56, right: 56, top: 36, bottom: 28 },
      xAxis: { type: "category", data: labels, axisLabel: { fontSize: 11 } },
      yAxis: [
        { type: "value", name: "万元", axisLabel: { fontSize: 11 } },
        {
          type: "value",
          name: "毛利率%",
          axisLabel: { fontSize: 11, formatter: "{value}%" },
        },
      ],
      series: [
        {
          name: "订单不含税收入(万)",
          type: "bar",
          data: orderRev,
          itemStyle: { color: "#2563eb", borderRadius: [3, 3, 0, 0] },
        },
        {
          name: "已确认收入(万)",
          type: "bar",
          data: realizedRev,
          itemStyle: { color: "#10b981", borderRadius: [3, 3, 0, 0] },
        },
        {
          name: "采购支出(万)",
          type: "bar",
          data: procurement,
          itemStyle: { color: "#f59e0b", borderRadius: [3, 3, 0, 0] },
        },
        {
          name: "T2 实际毛利率(%)",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          data: t2Margin,
          itemStyle: { color: "#7c3aed" },
        },
      ],
    });

    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(el);
    return () => {
      observer.disconnect();
      instance.dispose();
    };
  }, [points]);

  if (points.length === 0) {
    return (
      <Empty className="py-10">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <BarChart3 />
          </EmptyMedia>
          <EmptyTitle>暂无月度趋势数据</EmptyTitle>
          <EmptyDescription>尝试放宽日期或部门筛选条件。</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }

  return <div ref={containerRef} className="h-[300px] w-full" />;
}

function DimRankCard({
  title,
  description,
  items,
  amountLabel,
  secondaryLabel,
  showMargin,
}: {
  readonly title: string;
  readonly description: string;
  readonly items: readonly AnalyticsDimItem[];
  readonly amountLabel: string;
  readonly secondaryLabel?: string;
  readonly showMargin?: boolean;
}) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="text-sm">{title}</CardTitle>
        <CardDescription className="text-xs">{description}</CardDescription>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <div className="py-6 text-center text-xs text-muted-foreground">
            暂无排行数据
          </div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>名称</TableHead>
                  <TableHead className="text-right">笔数</TableHead>
                  <TableHead className="text-right">{amountLabel}</TableHead>
                  {secondaryLabel && (
                    <TableHead className="text-right">{secondaryLabel}</TableHead>
                  )}
                  {showMargin && (
                    <TableHead className="text-right">毛利率</TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.slice(0, 10).map((item) => (
                  <TableRow key={item.key}>
                    <TableCell className="max-w-[180px] truncate font-medium">
                      {item.key}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs">
                      {item.count.toLocaleString("zh-CN")}
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs">
                      {fmtWan(item.amount)}
                    </TableCell>
                    {secondaryLabel && (
                      <TableCell className="text-right font-mono text-xs text-muted-foreground">
                        {fmtWan(item.secondary_amount)}
                      </TableCell>
                    )}
                    {showMargin && (
                      <TableCell className="text-right font-mono text-xs">
                        {fmtPct(item.margin_pct)}
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function OverviewSection({
  params,
}: {
  readonly params: AnalyticsOverviewParams;
}) {
  const { data, isLoading, isError, error, isFetching, refetch } =
    useAnalyticsOverviewQuery(params);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const handleExport = async () => {
    setExporting(true);
    setExportError(null);
    try {
      await exportAnalyticsOverviewCsv(params);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  if (isLoading && !data) {
    return (
      <div className="flex flex-col gap-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, idx) => (
            <Skeleton key={idx} className="h-24 w-full rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-[320px] w-full rounded-xl" />
      </div>
    );
  }

  if (isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="size-4" />
        <AlertTitle>综合经营概览加载失败</AlertTitle>
        <AlertDescription className="flex items-center justify-between gap-2">
          <span>{error instanceof Error ? error.message : "未知错误"}</span>
          <Button size="xs" variant="outline" onClick={() => void refetch()}>
            重试
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  if (!data) return null;

  const { kpis } = data;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Badge variant="outline" data-size="sm">
            业务域：{data.domain}
          </Badge>
          <span>实时聚合订单毛利、采购支出、应收台账与 MRP 项目缓存</span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            <RefreshCw
              className={`size-3.5 ${isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
          <Button
            size="sm"
            variant="default"
            disabled={exporting}
            onClick={() => void handleExport()}
          >
            {exporting ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Download className="size-3.5" />
            )}
            导出经营汇总 CSV
          </Button>
        </div>
      </div>

      {exportError && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>导出失败</AlertTitle>
          <AlertDescription>{exportError}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader>
            <CardDescription>订单不含税总收入</CardDescription>
            <CardTitle className="font-mono text-xl">
              {fmtWan(kpis.order_revenue_ex_tax)}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
            <span>订单数 {kpis.order_count.toLocaleString("zh-CN")}</span>
            <span>已确认 {fmtWan(kpis.realized_revenue_ex_tax)}</span>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>综合毛利率 (T0 / T2)</CardDescription>
            <CardTitle className="font-mono text-xl">
              {fmtPct(kpis.avg_t2_margin_pct)}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
            <span>T0 预估 {fmtPct(kpis.avg_t0_margin_pct)}</span>
            <span>T2 实际 {fmtPct(kpis.avg_t2_margin_pct)}</span>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>采购支出总额</CardDescription>
            <CardTitle className="font-mono text-xl">
              {fmtWan(kpis.procurement_spend)}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
            <span>活跃供应商 {kpis.unique_vendors} 家</span>
            <span>MRP 项目 {kpis.mrp_project_count} 个</span>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardDescription>应收未收 / 逾期额</CardDescription>
            <CardTitle className="font-mono text-xl">
              {fmtWan(kpis.ar_unpaid_total)}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
            <span className="text-destructive">
              逾期 {fmtWan(kpis.ar_overdue_total)}
            </span>
            <span>MOQ 呆滞 {fmtWan(kpis.mrp_obsolescence_risk)}</span>
          </CardContent>
        </Card>
      </div>

      <Card size="sm">
        <CardHeader>
          <CardTitle className="text-sm">月度经营趋势</CardTitle>
          <CardDescription className="text-xs">
            按月对比订单收入、已确认收入、采购支出与 T2 实际毛利率
          </CardDescription>
        </CardHeader>
        <CardContent>
          <MonthlyTrendChart points={data.monthly_trend} />
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <DimRankCard
          title="部门营收与毛利分布"
          description="按销售部门汇总合同不含税收入、已确认收入及 T2 毛利率"
          items={data.by_department}
          amountLabel="订单收入"
          secondaryLabel="已确认"
          showMargin
        />
        <DimRankCard
          title="业务类型分布"
          description="按销售业务类型统计订单数与毛利率"
          items={data.by_sales_type}
          amountLabel="订单收入"
          secondaryLabel="已确认"
          showMargin
        />
        <DimRankCard
          title="Top 10 客户收入排行"
          description="按不含税合同收入倒序"
          items={data.top_customers}
          amountLabel="订单收入"
          showMargin
        />
        <DimRankCard
          title="Top 10 供应商采购排行"
          description="按采购订单含税总额倒序"
          items={data.top_vendors}
          amountLabel="采购总额"
        />
      </div>
    </div>
  );
}
