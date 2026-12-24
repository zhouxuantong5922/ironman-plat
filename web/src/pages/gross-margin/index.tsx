import {
  AlertCircle,
  Building2,
  Calculator,
  Calendar,
  CheckCircle2,
  Download,
  Layers,
  RefreshCw,
  Users,
} from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { downloadWithAuth } from "../../lib/auth-http";
import {
  buildGrossMarginExportUrl,
  type GmBasis,
  type GmQualityFilter,
  type GmTimeGranularity,
  useGrossMarginOverviewQuery,
  useGrossMarginSelectionQuery,
  useRefreshGrossMarginMutation,
} from "../../api/gross-margin";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { DimensionMatrixTable } from "./DimensionMatrixTable";
import { GrossMarginDualAxisChart } from "./GrossMarginCharts";
import { GrossMarginFilterBar } from "./GrossMarginFilterBar";
import { GrossMarginKpiCards } from "./GrossMarginKpiCards";
import { OrderAttributionDialog } from "./OrderAttributionDialog";
import { OrdersTableSection } from "./OrdersTableSection";
import { QualityChecksSection } from "./QualityChecksSection";

type ActiveView = "orders" | "time" | "salesType" | "org";

export default function GrossMarginPage() {
  const currentYear = useMemo(() => new Date().getFullYear(), []);

  const [activeView, setActiveView] = useState<ActiveView>("orders");
  const [drillReturnView, setDrillReturnView] = useState<
    "time" | "salesType" | "org" | null
  >(null);
  const [drillBreadcrumb, setDrillBreadcrumb] = useState<string | null>(null);

  const [basis, setBasis] = useState<GmBasis>("order");
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);
  const [salesType, setSalesType] = useState("all");
  const [salesDept, setSalesDept] = useState("all");
  const [orderStatus, setOrderStatus] = useState("all");
  const [costBasis, setCostBasis] = useState("all");
  const [qualityFilter, setQualityFilter] = useState<GmQualityFilter>("all");
  const [search, setSearch] = useState("");
  const [timeGranularity, setTimeGranularity] =
    useState<GmTimeGranularity>("month");
  const [laborPct, setLaborPct] = useState("8");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);

  const [selectedOrderNos, setSelectedOrderNos] = useState<readonly string[]>(
    [],
  );
  const [drillOrderNo, setDrillOrderNo] = useState<string | null>(null);
  const [refreshFeedback, setRefreshFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const refreshWideMutation = useRefreshGrossMarginMutation();

  const numericLaborPct = useMemo(() => {
    const parsed = Number(laborPct);
    if (!Number.isFinite(parsed) || parsed < 0) return 8;
    return Math.min(100, parsed);
  }, [laborPct]);

  const queryParams = useMemo(
    () => ({
      basis,
      dateFrom,
      dateTo,
      salesType,
      salesDept,
      orderStatus,
      costBasis,
      qualityFilter,
      search,
      timeGranularity,
      laborOverheadPct: numericLaborPct,
      page,
      pageSize,
    }),
    [
      basis,
      dateFrom,
      dateTo,
      salesType,
      salesDept,
      orderStatus,
      costBasis,
      qualityFilter,
      search,
      timeGranularity,
      numericLaborPct,
      page,
      pageSize,
    ],
  );

  const overviewQuery = useGrossMarginOverviewQuery(queryParams);
  const selectionQuery = useGrossMarginSelectionQuery(
    selectedOrderNos,
    numericLaborPct,
    basis,
  );

  const data = overviewQuery.data;
  const exportUrl = useMemo(
    () =>
      buildGrossMarginExportUrl({
        basis,
        dateFrom,
        dateTo,
        salesType,
        salesDept,
        orderStatus,
        costBasis,
        qualityFilter,
        search,
        laborOverheadPct: numericLaborPct,
      }),
    [
      basis,
      dateFrom,
      dateTo,
      salesType,
      salesDept,
      orderStatus,
      costBasis,
      qualityFilter,
      search,
      numericLaborPct,
    ],
  );

  const handleToggleOrder = useCallback((orderNo: string) => {
    setSelectedOrderNos((prev) =>
      prev.includes(orderNo)
        ? prev.filter((item) => item !== orderNo)
        : [...prev, orderNo],
    );
  }, []);

  const handleToggleCurrentPageOrders = useCallback(
    (pageOrderNos: readonly string[]) => {
      setSelectedOrderNos((prev) => {
        const allIncluded =
          pageOrderNos.length > 0 &&
          pageOrderNos.every((no) => prev.includes(no));
        if (allIncluded) {
          return prev.filter((no) => !pageOrderNos.includes(no));
        }
        return Array.from(new Set([...prev, ...pageOrderNos]));
      });
    },
    [],
  );

  const handleResetAll = useCallback(() => {
    setBasis("order");
    setDateFrom(`${currentYear}-01-01`);
    setDateTo(`${currentYear}-12-31`);
    setSalesType("all");
    setSalesDept("all");
    setOrderStatus("all");
    setCostBasis("all");
    setQualityFilter("all");
    setSearch("");
    setLaborPct("8");
    setDrillBreadcrumb(null);
    setDrillReturnView(null);
    setPage(1);
  }, [currentYear]);

  const handleClearSlice = useCallback(() => {
    setQualityFilter("all");
    setSalesType("all");
    setSalesDept("all");
    setSearch("");
    setDrillBreadcrumb(null);
    if (drillReturnView) {
      setActiveView(drillReturnView);
      setDrillReturnView(null);
    }
    setPage(1);
  }, [drillReturnView]);

  const drillToSalesType = useCallback((key: string) => {
    setSalesType(key);
    setDrillReturnView("salesType");
    setDrillBreadcrumb(`业务类型 › ${key}`);
    setActiveView("orders");
    setPage(1);
  }, []);

  const drillToDepartment = useCallback((key: string) => {
    setSalesDept(key);
    setDrillReturnView("org");
    setDrillBreadcrumb(`销售部门 › ${key}`);
    setActiveView("orders");
    setPage(1);
  }, []);

  const drillToKeyword = useCallback((label: string, key: string) => {
    setSearch(key);
    setDrillReturnView("org");
    setDrillBreadcrumb(`${label} › ${key}`);
    setActiveView("orders");
    setPage(1);
  }, []);

  const handleRefreshWideTable = useCallback(async () => {
    setRefreshFeedback(null);
    try {
      const res = await refreshWideMutation.mutateAsync(numericLaborPct);
      setRefreshFeedback({
        type: "success",
        text: `订单毛利宽表已重算完成：扫描销售明细 ${res.scannedSalesLines.toLocaleString("zh-CN")} 行，生成有效宽表 ${res.upsertedRows.toLocaleString("zh-CN")} 行（耗时 ${res.durationMs}ms）。`,
      });
    } catch (err) {
      setRefreshFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "重算毛利宽表失败",
      });
    }
  }, [numericLaborPct, refreshWideMutation]);

  return (
    <div className="flex flex-col gap-4">
      {/* 页面标题与操作区 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            经营可视化驾驶舱 › YonSuite 全链路三阶段毛利率分析
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            全链路订单毛利分析中心
          </h1>
          <p className="max-w-4xl text-xs leading-relaxed text-muted-foreground">
            基于订单行级毛利宽表，覆盖「T0 接单预估 → T1 采购动态(含 MOQ 呆滞) → T2
            财务关账实际」三阶段双口径，支持四步交叉验证质量红绿灯、4
            大分析维度可视化透视、自由勾选订单加权核算与「采购价差 vs
            材料量差」四层归因下钻。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="default"
            size="sm"
            disabled={refreshWideMutation.isPending}
            onClick={() => void handleRefreshWideTable()}
            title="从最新 YS 镜像表重算订单行级毛利宽表（单版本 BOM + 本位币收入 + WIP 成本配比隔离）"
          >
            <Calculator
              className={`size-3.5 ${refreshWideMutation.isPending ? "animate-spin" : ""}`}
              aria-hidden
            />
            {refreshWideMutation.isPending ? "重算宽表中…" : "重算毛利宽表"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={overviewQuery.isFetching}
            onClick={() => void overviewQuery.refetch()}
          >
            <RefreshCw
              className={`size-3.5 ${overviewQuery.isFetching ? "animate-spin" : ""}`}
              aria-hidden
            />
            刷新查询
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={!data || data.total === 0}
            onClick={() => {
              void downloadWithAuth(exportUrl, "gross_margin_orders.csv");
            }}
          >
            <Download className="size-3.5" aria-hidden />
            导出全量 CSV ({data?.total ?? 0} 行)
          </Button>
        </div>
      </div>

      {refreshFeedback && (
        <Alert
          variant={refreshFeedback.type === "error" ? "destructive" : "default"}
        >
          {refreshFeedback.type === "error" ? (
            <AlertCircle />
          ) : (
            <CheckCircle2 />
          )}
          <AlertTitle>
            {refreshFeedback.type === "error" ? "毛利宽表重算失败" : "毛利宽表重算完成"}
          </AlertTitle>
          <AlertDescription>{refreshFeedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 宽表就绪状态条 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-muted/30 px-3.5 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-2 text-muted-foreground">
          <RefreshCw
            className={`size-3.5 text-primary ${
              overviewQuery.isFetching ? "animate-spin" : ""
            }`}
            aria-hidden
          />
          {overviewQuery.isLoading ? (
            <span className="font-medium text-primary">
              正在加载当前统计范围全量汇总与订单明细…
            </span>
          ) : (
            <span>
              <strong className="text-foreground">
                宽表只读引擎已就绪（库内全量{" "}
                {(data?.scopeMetadata.totalWideRowCount ?? 0).toLocaleString(
                  "zh-CN",
                )}{" "}
                条订单行）
              </strong>
              ｜ 最近汇聚时间：
              {data?.refreshStatus.lastRefreshedAt
                ? new Date(data.refreshStatus.lastRefreshedAt).toLocaleString(
                    "zh-CN",
                  )
                : "已加载本地宽表"}
            </span>
          )}
        </div>
        <span className="text-[11px] text-muted-foreground">
          已自动剔除状态：
          {(data?.scopeMetadata.excludedStatuses ?? ["开立"]).join(" / ")}
        </span>
      </div>

      {/* 接口报错态兜底 */}
      {overviewQuery.isError && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>订单毛利分析接口请求失败</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {overviewQuery.error instanceof Error
                ? overviewQuery.error.message
                : "无法连接后端 /api/gross-margin/overview，请检查 FastAPI 服务状态。"}
            </span>
            <Button
              size="xs"
              variant="outline"
              onClick={() => void overviewQuery.refetch()}
            >
              <RefreshCw className="size-3" />
              重新加载
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {/* 四步交叉验证质量红绿灯 */}
      <QualityChecksSection
        qualityChecks={data?.qualityChecks}
        isLoading={overviewQuery.isLoading}
        qualityFilter={qualityFilter}
        onSelectQualityFilter={(next, breadcrumb) => {
          setQualityFilter(next);
          setActiveView("orders");
          setDrillBreadcrumb(breadcrumb);
          setPage(1);
        }}
      />

      {/* 口径切换与全局筛选栏 */}
      <GrossMarginFilterBar
        currentYear={currentYear}
        basis={basis}
        dateFrom={dateFrom}
        dateTo={dateTo}
        salesType={salesType}
        salesDept={salesDept}
        orderStatus={orderStatus}
        costBasis={costBasis}
        search={search}
        laborPct={laborPct}
        qualityFilter={qualityFilter}
        drillBreadcrumb={drillBreadcrumb}
        filterOptions={data?.filterOptions}
        scopeMetadata={data?.scopeMetadata}
        kpis={data?.kpis}
        onBasisChange={(next) => {
          setBasis(next);
          setPage(1);
        }}
        onDateRangeChange={(from, to) => {
          setDateFrom(from);
          setDateTo(to);
          setPage(1);
        }}
        onSalesTypeChange={(val) => {
          setSalesType(val);
          setPage(1);
        }}
        onSalesDeptChange={(val) => {
          setSalesDept(val);
          setPage(1);
        }}
        onOrderStatusChange={(val) => {
          setOrderStatus(val);
          setPage(1);
        }}
        onCostBasisChange={(val) => {
          setCostBasis(val);
          setPage(1);
        }}
        onSearchChange={(val) => {
          setSearch(val);
          setPage(1);
        }}
        onLaborPctChange={setLaborPct}
        onClearSlice={handleClearSlice}
        onResetAll={handleResetAll}
      />

      {/* 4 张核心 KPI 卡片 */}
      <GrossMarginKpiCards
        kpis={data?.kpis}
        isLoading={overviewQuery.isLoading}
      />

      {/* 4 大分析视角切换栏 */}
      <div className="flex flex-wrap gap-1.5 border-b pb-2">
        {(
          [
            {
              key: "orders",
              label: `① 订单明细与自由勾选分析 (${data?.total ?? 0})`,
              icon: Layers,
            },
            {
              key: "time",
              label: "② 时间趋势视角 (年/季/月)",
              icon: Calendar,
            },
            {
              key: "salesType",
              label: "③ 业务类型视角 (EPC/储能/FXM)",
              icon: Building2,
            },
            {
              key: "org",
              label: "④ 组织与客户视角 (部门/业务员/客户)",
              icon: Users,
            },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          return (
            <Button
              key={tab.key}
              size="sm"
              variant={activeView === tab.key ? "default" : "ghost"}
              onClick={() => setActiveView(tab.key)}
            >
              <Icon className="size-3.5" aria-hidden />
              {tab.label}
            </Button>
          );
        })}
      </div>

      {/* 视角 1：订单明细 + 自由勾选实时加权毛利 */}
      {activeView === "orders" && (
        <OrdersTableSection
          rows={data?.rows ?? []}
          isLoading={overviewQuery.isLoading}
          isFetching={overviewQuery.isFetching}
          page={data?.page ?? page}
          pageSize={data?.pageSize ?? pageSize}
          total={data?.total ?? 0}
          totalPages={data?.totalPages ?? 1}
          selectedOrderNos={selectedOrderNos}
          selectionSummary={selectionQuery.data}
          selectionLoading={selectionQuery.isFetching}
          selectionError={selectionQuery.isError}
          onToggleOrder={handleToggleOrder}
          onToggleCurrentPageOrders={handleToggleCurrentPageOrders}
          onClearSelection={() => setSelectedOrderNos([])}
          onPageChange={setPage}
          onPageSizeChange={(nextSize) => {
            setPageSize(nextSize);
            setPage(1);
          }}
          onDrillOrder={setDrillOrderNo}
          onResetFilters={handleResetAll}
        />
      )}

      {/* 视角 2：时间趋势（ECharts 5 双轴图 + 环比矩阵） */}
      {activeView === "time" && (
        <Card size="sm">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-sm">
              时间趋势收入与三阶段毛利率（ECharts 双轴趋势 + 环比矩阵）
            </CardTitle>
            <div className="flex gap-1">
              {(
                [
                  { key: "month", label: "按月" },
                  { key: "quarter", label: "按季" },
                  { key: "year", label: "按年" },
                ] as const
              ).map((g) => (
                <Button
                  key={g.key}
                  size="xs"
                  variant={timeGranularity === g.key ? "default" : "outline"}
                  onClick={() => setTimeGranularity(g.key)}
                >
                  {g.label}
                </Button>
              ))}
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <GrossMarginDualAxisChart
              buckets={data?.timeSeries ?? []}
              height={310}
            />
            <DimensionMatrixTable rows={data?.timeSeries ?? []} showQoq />
          </CardContent>
        </Card>
      )}

      {/* 视角 3：业务类型（ECharts 5 对比图 + 可下钻矩阵） */}
      {activeView === "salesType" && (
        <Card size="sm">
          <CardHeader>
            <CardTitle className="text-sm">
              按销售类型毛利率对比（点击图表柱形或维度名称可下钻至订单明细）
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <GrossMarginDualAxisChart
              buckets={data?.bySalesType ?? []}
              height={280}
              onSelectKey={drillToSalesType}
            />
            <DimensionMatrixTable
              rows={data?.bySalesType ?? []}
              onSelectKey={drillToSalesType}
            />
          </CardContent>
        </Card>
      )}

      {/* 视角 4：组织与客户（部门 ECharts + 部门/业务员/客户 Top 50 排行） */}
      {activeView === "org" && (
        <div className="space-y-4">
          <Card size="sm">
            <CardHeader>
              <CardTitle className="text-sm">
                按销售部门盈利排行（点击可下钻至部门订单明细）
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <GrossMarginDualAxisChart
                buckets={data?.byDepartment ?? []}
                maxItems={15}
                height={270}
                onSelectKey={drillToDepartment}
              />
              <DimensionMatrixTable
                rows={data?.byDepartment ?? []}
                onSelectKey={drillToDepartment}
              />
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle className="text-sm">按销售业务员盈利排行</CardTitle>
            </CardHeader>
            <CardContent>
              <DimensionMatrixTable
                rows={data?.bySalesPerson ?? []}
                onSelectKey={(k) => drillToKeyword("业务员", k)}
              />
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle className="text-sm">
                按客户盈利排行（Top 50）
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DimensionMatrixTable
                rows={data?.byCustomer ?? []}
                onSelectKey={(k) => drillToKeyword("客户", k)}
              />
            </CardContent>
          </Card>
        </div>
      )}

      <OrderAttributionDialog
        orderNo={drillOrderNo}
        laborOverheadPct={numericLaborPct}
        onClose={() => setDrillOrderNo(null)}
      />
    </div>
  );
}
