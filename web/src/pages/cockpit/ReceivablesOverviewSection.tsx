import * as echarts from "echarts";
import {
  AlertCircle,
  AlertTriangle,
  Building2,
  Clock,
  FileWarning,
  RefreshCw,
  ShieldCheck,
  Wallet,
} from "lucide-react";
import { useEffect, useRef } from "react";
import { fmtMoney } from "../../api/gross-margin";
import {
  type AgingBucketKey,
  type ReceivablesOverviewData,
} from "../../api/receivables";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Skeleton } from "#components/ui/skeleton";

function fmtWan(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  return `¥${(n / 10000).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} 万`;
}

export function ReceivablesOverviewSection({
  overview,
  isLoading,
  isError,
  error,
  onRetry,
  onFilterByAging,
  onFilterByRiskPool,
  onFilterByDept,
  onFilterByCustomer,
}: {
  readonly overview: ReceivablesOverviewData | undefined;
  readonly isLoading: boolean;
  readonly isError: boolean;
  readonly error: unknown;
  readonly onRetry: () => void;
  readonly onFilterByAging: (bucket: AgingBucketKey) => void;
  readonly onFilterByRiskPool: (pool: string) => void;
  readonly onFilterByDept: (dept: string) => void;
  readonly onFilterByCustomer: (customerName: string) => void;
}) {
  const chartRef = useRef<HTMLDivElement | null>(null);
  const onAgingRef = useRef(onFilterByAging);
  onAgingRef.current = onFilterByAging;

  const agingBuckets = overview?.aging_buckets ?? [];

  useEffect(() => {
    const el = chartRef.current;
    if (!el || agingBuckets.length === 0) return;

    const instance = echarts.init(el);
    const option: echarts.EChartsOption = {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
      },
      grid: { left: 56, right: 20, top: 24, bottom: 32 },
      xAxis: {
        type: "category",
        data: agingBuckets.map((b) => b.label),
        axisLabel: { fontSize: 11, interval: 0 },
      },
      yAxis: {
        type: "value",
        name: "未收金额 (万元)",
        nameTextStyle: { fontSize: 11 },
        axisLabel: { fontSize: 11 },
        splitLine: { lineStyle: { type: "dashed", opacity: 0.45 } },
      },
      series: [
        {
          name: "未收金额(万元)",
          type: "bar",
          barMaxWidth: 42,
          data: agingBuckets.map((b, idx) => ({
            value: Number((b.unpaid_amt / 10000).toFixed(2)),
            itemStyle: {
              color:
                idx === 0
                  ? "#10b981"
                  : idx === 1
                    ? "#3b82f6"
                    : idx === 2
                      ? "#f59e0b"
                      : idx === 3
                        ? "#f97316"
                        : "#ef4444",
              borderRadius: [6, 6, 0, 0],
            },
          })),
          label: {
            show: true,
            position: "top",
            fontSize: 11,
            formatter: (p) => {
              const b = agingBuckets[p.dataIndex];
              return b ? `${b.count}笔` : "";
            },
          },
        },
      ],
    };
    instance.setOption(option);

    const handleClick = (params: echarts.ECElementEvent) => {
      const target = agingBuckets[params.dataIndex];
      if (target) onAgingRef.current(target.bucket);
    };
    instance.on("click", handleClick);

    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(el);

    return () => {
      observer.disconnect();
      instance.off("click", handleClick);
      instance.dispose();
    };
  }, [agingBuckets]);

  if (isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle />
        <AlertTitle>应收账款概览数据加载失败</AlertTitle>
        <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
          <span>
            {error instanceof Error
              ? error.message
              : "无法获取 /api/cockpit/receivables/overview"}
          </span>
          <Button size="xs" variant="outline" onClick={onRetry}>
            <RefreshCw className="size-3" />
            重试
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  if (isLoading && !overview) {
    return (
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    );
  }

  const kpis = overview?.kpis;

  return (
    <div className="space-y-4">
      {/* 5 张核心 KPI 卡片 */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <Wallet className="size-3.5 text-primary" />
              应收未收总额
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold">{fmtWan(kpis?.unpaid_amt)}</div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              共 {(kpis?.total_count ?? 0).toLocaleString("zh-CN")} 笔台账
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <AlertTriangle className="size-3.5 text-destructive" />
              逾期应收总额
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-destructive">
              {fmtWan(kpis?.overdue_unpaid_amt)}
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              逾期 {kpis?.overdue_count ?? 0} 笔（overdue &gt; 0天）
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <ShieldCheck className="size-3.5 text-sky-600" />
              质保金应收额
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-sky-600">
              {fmtWan(kpis?.warranty_unpaid_amt)}
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              标记质保金 {kpis?.warranty_count ?? 0} 笔
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <FileWarning className="size-3.5 text-amber-600" />
              争议款应收额
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-amber-600">
              {fmtWan(kpis?.disputed_unpaid_amt)}
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              标记争议款 {kpis?.disputed_count ?? 0} 笔
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <Clock className="size-3.5 text-emerald-600" />
              合同 / 已回款额
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-xl font-bold text-emerald-600">
              {fmtWan(kpis?.received_amt)}
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              合同 {fmtWan(kpis?.contract_amt)} · 开票{" "}
              {fmtWan(kpis?.invoiced_amt)}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* 逾期账龄分档图 + Top 10 逾期客户排行 */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-sm">
              逾期账龄分档分布（点击柱形可联动筛选下方台账）
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            <div ref={chartRef} className="h-[220px] w-full" />
            <div className="grid grid-cols-5 gap-1.5 text-center text-[11px]">
              {agingBuckets.map((b) => (
                <button
                  key={b.bucket}
                  type="button"
                  onClick={() => onFilterByAging(b.bucket)}
                  className="rounded-lg border bg-muted/20 px-1.5 py-1.5 transition-colors hover:border-primary hover:bg-primary/5"
                >
                  <div className="truncate font-medium">{b.label}</div>
                  <div className="font-mono text-primary">
                    {fmtWan(b.unpaid_amt)}
                  </div>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-sm">
              Top 10 逾期未收客户排行（点击客户名可下钻台账）
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="max-h-[280px] overflow-auto rounded-lg border">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">客户名称</th>
                    <th className="px-2 py-1.5 text-right">逾期笔数</th>
                    <th className="px-2 py-1.5 text-right">最长逾期</th>
                    <th className="px-2.5 py-1.5 text-right">逾期未收额</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(overview?.top_overdue_customers ?? []).map((c) => (
                    <tr key={c.customer_name} className="hover:bg-muted/30">
                      <td className="max-w-[210px] truncate px-2.5 py-1.5">
                        <button
                          type="button"
                          className="truncate text-left font-medium text-primary hover:underline"
                          title={c.customer_name}
                          onClick={() => onFilterByCustomer(c.customer_name)}
                        >
                          {c.customer_name}
                        </button>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        {c.overdue_count}
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono text-amber-600">
                        {c.max_overdue_days} 天
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-semibold text-destructive">
                        {fmtMoney(c.overdue_unpaid_amt)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* 风险池与销售部门汇总 */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-sm">按风险池分组汇总</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-auto rounded-lg border">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">风险池</th>
                    <th className="px-2 py-1.5 text-right">笔数</th>
                    <th className="px-2.5 py-1.5 text-right">未收总额</th>
                    <th className="px-2.5 py-1.5 text-right">逾期未收额</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(overview?.by_risk_pool ?? []).map((p) => (
                    <tr key={p.key} className="hover:bg-muted/30">
                      <td className="px-2.5 py-1.5">
                        <button
                          type="button"
                          className="font-medium text-primary hover:underline"
                          onClick={() => onFilterByRiskPool(p.key)}
                        >
                          {p.label}
                        </button>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        {p.count}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {fmtMoney(p.unpaid_amt)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-destructive">
                        {fmtMoney(p.overdue_unpaid_amt)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="flex items-center gap-1.5 text-sm">
              <Building2 className="size-4 text-primary" />
              按销售部门分组汇总
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="max-h-[210px] overflow-auto rounded-lg border">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">销售部门</th>
                    <th className="px-2 py-1.5 text-right">笔数</th>
                    <th className="px-2.5 py-1.5 text-right">未收总额</th>
                    <th className="px-2.5 py-1.5 text-right">逾期未收额</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(overview?.by_sales_dept ?? []).map((d) => (
                    <tr key={d.key} className="hover:bg-muted/30">
                      <td className="px-2.5 py-1.5">
                        <button
                          type="button"
                          className="font-medium text-primary hover:underline"
                          onClick={() => onFilterByDept(d.key)}
                        >
                          {d.label}
                        </button>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">
                        {d.count}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {fmtMoney(d.unpaid_amt)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono text-destructive">
                        {fmtMoney(d.overdue_unpaid_amt)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
