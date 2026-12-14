import * as echarts from "echarts";
import { BarChart3 } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import type { GmDimBucket } from "../../api/gross-margin";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";

export function GrossMarginDualAxisChart({
  buckets,
  maxItems = 24,
  height = 300,
  onSelectKey,
}: {
  readonly buckets: readonly GmDimBucket[];
  readonly maxItems?: number;
  readonly height?: number;
  readonly onSelectKey?: (key: string) => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const onSelectRef = useRef(onSelectKey);
  onSelectRef.current = onSelectKey;

  const sliced = useMemo(
    () => buckets.slice(0, maxItems),
    [buckets, maxItems],
  );

  useEffect(() => {
    const el = containerRef.current;
    if (!el || sliced.length === 0) return;

    const instance = echarts.init(el);
    chartRef.current = instance;

    const handleClick = (params: echarts.ECElementEvent) => {
      if (params.name && onSelectRef.current) {
        onSelectRef.current(String(params.name));
      }
    };
    instance.on("click", handleClick);

    const observer = new ResizeObserver(() => {
      instance.resize();
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      instance.off("click", handleClick);
      instance.dispose();
      chartRef.current = null;
    };
  }, [sliced.length]);

  useEffect(() => {
    const instance = chartRef.current;
    if (!instance || sliced.length === 0) return;

    const labels = sliced.map((b) => b.key);
    const orderRevsWan = sliced.map((b) =>
      Number((b.orderExclTaxAmt / 10000).toFixed(2)),
    );
    const realizedRevsWan = sliced.map((b) =>
      Number((b.realizedExclTaxAmt / 10000).toFixed(2)),
    );
    const t0Series = sliced.map((b) => b.t0GmPct);
    const t1Series = sliced.map((b) => b.t1RiskGmPct);
    const t2Series = sliced.map((b) => b.t2ActualGmPct);

    const option: echarts.EChartsOption = {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
      },
      legend: {
        top: 0,
        textStyle: { fontSize: 11 },
        data: [
          "合同收入(万元)",
          "已确认收入(万元)",
          "T0 预估毛利率(%)",
          "T1 风险毛利率(%)",
          "T2 实际毛利率(%)",
        ],
      },
      grid: {
        left: 52,
        right: 52,
        top: 38,
        bottom: labels.length > 8 ? 52 : 30,
      },
      xAxis: {
        type: "category",
        data: labels,
        axisLabel: {
          fontSize: 11,
          interval: 0,
          rotate: labels.length > 8 ? 24 : 0,
          width: 96,
          overflow: "truncate",
        },
      },
      yAxis: [
        {
          type: "value",
          name: "收入 (万元)",
          nameTextStyle: { fontSize: 11 },
          axisLabel: { fontSize: 11 },
          splitLine: { lineStyle: { type: "dashed", opacity: 0.45 } },
        },
        {
          type: "value",
          name: "毛利率 (%)",
          nameTextStyle: { fontSize: 11 },
          axisLabel: { fontSize: 11, formatter: "{value}%" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "合同收入(万元)",
          type: "bar",
          yAxisIndex: 0,
          barMaxWidth: 26,
          itemStyle: { color: "#3b82f6", borderRadius: [4, 4, 0, 0] },
          data: orderRevsWan,
        },
        {
          name: "已确认收入(万元)",
          type: "bar",
          yAxisIndex: 0,
          barMaxWidth: 26,
          itemStyle: { color: "#93c5fd", borderRadius: [4, 4, 0, 0] },
          data: realizedRevsWan,
        },
        {
          name: "T0 预估毛利率(%)",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          symbolSize: 6,
          itemStyle: { color: "#6366f1" },
          lineStyle: { width: 2, type: "dashed" },
          data: t0Series,
        },
        {
          name: "T1 风险毛利率(%)",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          symbolSize: 6,
          itemStyle: { color: "#d97706" },
          lineStyle: { width: 2 },
          data: t1Series,
        },
        {
          name: "T2 实际毛利率(%)",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          symbolSize: 7,
          itemStyle: { color: "#059669" },
          lineStyle: { width: 2.5 },
          data: t2Series,
        },
      ],
    };

    instance.setOption(option, true);
  }, [sliced]);

  if (sliced.length === 0) {
    return (
      <Empty className="min-h-48 border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <BarChart3 />
          </EmptyMedia>
          <EmptyTitle>当前筛选条件下暂无可视化趋势数据</EmptyTitle>
          <EmptyDescription>
            请调整日期区间或清除筛选条件后重新查看图表。
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }

  return (
    <div
      ref={containerRef}
      style={{ height: `${height}px` }}
      className="w-full"
      aria-label="三阶段毛利率与收入双轴分析图"
    />
  );
}
