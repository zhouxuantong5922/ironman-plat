import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Boxes,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  Lock,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useCockpitSummaryQuery } from "../../api/cockpit";
import { fmtMoney, fmtPct } from "../../api/gross-margin";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "#components/ui/card";
import { Skeleton } from "#components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";
import { ReceivablesTab } from "./ReceivablesTab";

const COCKPIT_CAPABILITIES = [
  {
    name: "采购毛利与三阶段成本控制",
    status: "live" as const,
    to: "/purchase/gross-margin",
    actionLabel: "进入采购毛利控制",
    detail:
      "实时合流 YS 销售订单、BOM/存货兜底成本、动态采购（含 MOQ 呆滞）与实际领料委外台账，支持四层价差/量差归因。",
  },
  {
    name: "独立 MRP 算需与齐套看板",
    status: "live" as const,
    to: "/purchase/mrp",
    actionLabel: "进入独立 MRP 算需",
    detail:
      "与敏感毛利底价解耦：面向采购/仓储/车间核算物料净需求缺口、物料策略与软预留齐套。",
  },
  {
    name: "红灯预警与应收催收跟单",
    status: "live" as const,
    to: "/sales/receivables",
    actionLabel: "进入应收催收工作台",
    detail:
      "逾期未核销回款自动上浮风险卡，支持逾期账龄透视、质保/争议标记、多渠道催收话术草稿与人工确认留痕。",
  },
  {
    name: "千万级大单 90 天现金流推演",
    status: "planned" as const,
    to: "/finance/cashflow-90d",
    actionLabel: "查看规划定位（待建设）",
    detail:
      "规划结合销售回款里程碑、历史延迟天数与采购付款排期，滚动推演未来 30/60/90 天资金净额与红灯预警。",
  },
] as const;

function fmtWan(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  return `¥${(n / 10000).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} 万`;
}

export default function CockpitPage({
  defaultTab = "overview",
}: {
  readonly defaultTab?: "overview" | "receivables";
}) {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const activeTab =
    searchParams.get("tab") === "receivables" ? "receivables" : defaultTab;

  const { data, isLoading, isError, error, isFetching, refetch } =
    useCockpitSummaryQuery();

  const sync = data?.sync;
  const gm = data?.grossMargin;
  const ar = data?.receivables;

  const handleTabChange = (next: string) => {
    if (next === "receivables") {
      void navigate("/sales/receivables");
    } else {
      void navigate("/sales/orders");
    }
  };

  return (
    <div className="flex flex-col gap-6">
      {/* 顶部标题、安全分级标签与核心快捷动作 */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="text-xs font-medium text-muted-foreground">
            L4 经营驾驶舱 · 董事长 / 团队分角色视窗
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight">
              经营可视化驾驶舱
            </h1>
            <Badge
              variant="outline"
              className="border-destructive/30 bg-destructive/10 text-destructive"
            >
              <ShieldAlert className="size-3" />
              安全等级：红级（核心经营财税数据）
            </Badge>
            <Badge variant="secondary" className="font-mono">
              <Database className="size-3" />
              表前缀：cockpit_*
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            聚合用友 YonSuite 镜像数据（销售订单 / 采购订单 / 材料出库 / 财务往来）计算全链路三阶段毛利、应收回款风险池及动态经营预警。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            <RefreshCw
              className={`size-3.5 ${isFetching ? "animate-spin" : ""}`}
              aria-hidden
            />
            刷新指标
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void navigate("/platform/ys-sync")}
          >
            <Database className="size-3.5" aria-hidden />
            进入 YS 数据同步底座
          </Button>
          <Button size="sm" onClick={() => void navigate("/purchase/gross-margin")}>
            <TrendingUp className="size-3.5" aria-hidden />
            进入采购毛利控制
          </Button>
        </div>
      </div>

      {/* 顶部视图 Tabs：经营概览 / 应收催收 */}
      <Tabs value={activeTab} onValueChange={handleTabChange}>
        <TabsList>
          <TabsTrigger value="overview">经营概览</TabsTrigger>
          <TabsTrigger value="receivables">
            应收催收
            {ar && ar.overdueCount > 0 && (
              <Badge
                variant="destructive"
                className="ml-1 h-4 px-1.5 text-[10px]"
              >
                {ar.overdueCount}
              </Badge>
            )}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-4 space-y-6">
          {/* 接口异常告警兜底 */}
          {isError && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>驾驶舱汇总指标加载失败</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {error instanceof Error
                ? error.message
                : "无法连接 /api/cockpit/summary，请确认后端服务状态。"}
            </span>
            <Button size="xs" variant="outline" onClick={() => void refetch()}>
              <RefreshCw className="size-3" />
              重试
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* 第一排：核心经营财税实时全景卡片 */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {isLoading && !data ? (
          Array.from({ length: 4 }).map((_, idx) => (
            <Card key={idx} size="sm">
              <CardHeader>
                <Skeleton className="h-4 w-32" />
              </CardHeader>
              <CardContent className="space-y-2">
                <Skeleton className="h-7 w-36" />
                <Skeleton className="h-3.5 w-44" />
              </CardContent>
            </Card>
          ))
        ) : (
          <>
            <Card size="sm">
              <CardHeader>
                <CardDescription className="flex items-center gap-1.5 text-xs">
                  <Wallet className="size-3.5 text-primary" />
                  宽表累计合同收入（不含税）
                </CardDescription>
                <CardTitle className="text-xl font-bold">
                  {fmtWan(gm?.orderExclTaxAmt)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                已确认收入 {fmtWan(gm?.realizedExclTaxAmt)} · 覆盖{" "}
                {(gm?.orderCount ?? 0).toLocaleString("zh-CN")} 单 /{" "}
                {(gm?.lineCount ?? 0).toLocaleString("zh-CN")} 行
              </CardContent>
            </Card>

            <Card size="sm">
              <CardHeader>
                <CardDescription className="flex items-center gap-1.5 text-xs">
                  <TrendingUp className="size-3.5 text-emerald-600" />
                  综合毛利率（T0 预估 → T2 实际）
                </CardDescription>
                <CardTitle className="text-xl font-bold">
                  <span className="text-primary">{fmtPct(gm?.t0GmPct)}</span>
                  <span className="mx-1.5 text-sm font-normal text-muted-foreground">
                    →
                  </span>
                  <span className="text-emerald-600">
                    {fmtPct(gm?.t2ActualGmPct)}
                  </span>
                </CardTitle>
              </CardHeader>
              <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
                <span>待补成本基准 {gm?.missingCostCount ?? 0} 行</span>
                <Link
                  to="/purchase/gross-margin"
                  className="font-medium text-primary hover:underline"
                >
                  下钻明细 →
                </Link>
              </CardContent>
            </Card>

            <Card size="sm">
              <CardHeader>
                <CardDescription className="flex items-center gap-1.5 text-xs">
                  <AlertTriangle className="size-3.5 text-amber-600" />
                  未核销应收与逾期风险池
                </CardDescription>
                <CardTitle className="text-xl font-bold text-amber-600">
                  {fmtWan(ar?.overdueUnpaidAmt)}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
                <span>
                  逾期 {ar?.overdueCount ?? 0} 笔 ｜ 未收总额{" "}
                  {fmtMoney(ar?.unpaidTotalAmt)}
                </span>
                <button
                  type="button"
                  onClick={() => handleTabChange("receivables")}
                  className="font-medium text-primary hover:underline"
                >
                  去催收 →
                </button>
              </CardContent>
            </Card>

            <Card size="sm">
              <CardHeader>
                <CardDescription className="flex items-center gap-1.5 text-xs">
                  <FileSpreadsheet className="size-3.5 text-primary" />
                  YS 业财镜像台账总量
                </CardDescription>
                <CardTitle className="text-xl font-bold">
                  {(sync?.totalMirrorRecords ?? 0).toLocaleString("zh-CN")} 条
                </CardTitle>
              </CardHeader>
              <CardContent className="flex items-center justify-between text-xs text-muted-foreground">
                <span>只读隔离查询 · 零手工导表</span>
                <Link
                  to="/platform/ys-sync"
                  className="font-medium text-primary hover:underline"
                >
                  同步中心 →
                </Link>
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {/* 第二排：对齐原页面的 4 张 YS 数据同步底座指标卡 */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-foreground">
            底层 YonSuite 同步台账规模
          </h2>
          <span className="text-xs text-muted-foreground">
            数据源：<code>sync_ys_records</code> 只读统计
          </span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card size="sm">
            <CardHeader className="pb-1">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                已同步销售订单 / 合同
              </CardTitle>
            </CardHeader>
            <CardContent className="text-2xl font-semibold">
              {isLoading && !sync ? (
                <Skeleton className="h-7 w-24" />
              ) : (
                `${(sync?.contracts ?? 0).toLocaleString("zh-CN")} 笔`
              )}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader className="pb-1">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                已同步采购订单
              </CardTitle>
            </CardHeader>
            <CardContent className="text-2xl font-semibold">
              {isLoading && !sync ? (
                <Skeleton className="h-7 w-24" />
              ) : (
                `${(sync?.purchaseOrders ?? 0).toLocaleString("zh-CN")} 单`
              )}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader className="pb-1">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                领料与费用工时核算条数
              </CardTitle>
            </CardHeader>
            <CardContent className="text-2xl font-semibold">
              {isLoading && !sync ? (
                <Skeleton className="h-7 w-28" />
              ) : (
                `${(sync?.costLedgers ?? 0).toLocaleString("zh-CN")} 条`
              )}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader className="pb-1">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                底层同步模式
              </CardTitle>
            </CardHeader>
            <CardContent className="flex items-center gap-2 text-2xl font-semibold uppercase">
              {isLoading && !sync ? (
                <Skeleton className="h-7 w-20" />
              ) : (
                <>
                  <span>{sync?.effectiveMode ?? "mock"}</span>
                  <Badge variant="outline" className="text-[11px] font-normal">
                    {sync?.syncEnabled ? "定时开启" : "按需触发"}
                  </Badge>
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {/* 第三排：核心专题看板与规划能力导航矩阵（全部采用 react-router Link 指向新架构路由） */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-foreground">
            驾驶舱专题能力与分域入口
          </h2>
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Lock className="size-3.5" />
            所有分析查询均保持只读隔离
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {COCKPIT_CAPABILITIES.map((item) => (
            <Card key={item.name} size="sm">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  {item.status === "live" ? (
                    <TrendingUp className="size-4 text-primary" />
                  ) : (
                    <Boxes className="size-4 text-muted-foreground" />
                  )}
                  {item.name}
                </CardTitle>
                <CardAction>
                  {item.status === "live" ? (
                    <Badge variant="default">
                      <CheckCircle2 className="size-3" />
                      已上线
                    </Badge>
                  ) : (
                    <Badge variant="secondary">演进规划</Badge>
                  )}
                </CardAction>
              </CardHeader>
              <CardContent className="flex-1 text-xs leading-relaxed text-muted-foreground">
                {item.detail}
              </CardContent>
              <CardFooter className="justify-between">
                <span className="font-mono text-[11px] text-muted-foreground">
                  路由：{item.to}
                </span>
                <Button
                  variant={item.status === "live" ? "default" : "ghost"}
                  size="xs"
                  render={<Link to={item.to} />}
                >
                  {item.actionLabel}
                  <ArrowRight className="size-3" />
                </Button>
              </CardFooter>
            </Card>
          ))}
        </div>
      </div>
        </TabsContent>

        <TabsContent value="receivables" className="mt-4">
          <ReceivablesTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}
