import { useApiClient, useToaster } from '@nocobase/app-client';
import {
  AlertTriangleIcon,
  Building2Icon,
  CalendarIcon,
  CheckCircle2Icon,
  DownloadIcon,
  ExternalLinkIcon,
  LayersIcon,
  RefreshCwIcon,
  ShieldCheckIcon,
  TrendingUpIcon,
  UsersIcon,
} from 'lucide-react';
import {
  type ReactElement,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react';
import { Outlet, useNavigate } from 'react-router';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
import { PendingButton } from '#components/pending-button';
import { RouteChildPage } from '#components/route-child-page';
import { StatusBadge } from '#components/status-badge';
import { Button } from '#components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '#components/ui/card';
import { Checkbox } from '#components/ui/checkbox';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '#components/ui/dialog';
import { Input } from '#components/ui/input';
import { useListData } from '#hooks/use-list-data';

interface GmSummaryMetrics {
  readonly orderCount: number;
  readonly lineCount: number;
  readonly orderExclTaxAmt: number;
  readonly realizedExclTaxAmt: number;
  readonly t0GmPct: number | null;
  readonly t1BookGmPct: number | null;
  readonly t1RiskGmPct: number | null;
  readonly t2ActualGmPct: number | null;
  readonly t0ProfitAmt: number;
  readonly t2ProfitAmt: number;
  readonly moqIdleRiskCost: number;
}

interface GmDimBucket extends GmSummaryMetrics {
  readonly key: string;
  readonly qoqDeltaPct?: number | null;
}

interface GmOrderRow {
  readonly id: string;
  readonly orderNo: string;
  readonly projectCode: string | null;
  readonly projectName: string | null;
  readonly salesType: string;
  readonly salesDept: string | null;
  readonly salesPerson: string | null;
  readonly customerName: string | null;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly orderDate: string;
  readonly acctPeriod: string | null;
  readonly orderStatus: string;
  readonly isClosedPeriod: boolean;
  readonly hasBom: boolean;
  readonly costBasis: string;
  readonly orderQty: number;
  readonly deliveredQty: number;
  readonly origCurrency?: string;
  readonly exchangeRate?: number;
  readonly orderExclTaxAmt: number;
  readonly realizedExclTaxAmt: number;
  readonly estBomMatCost: number;
  readonly dynMrpMatCost: number;
  readonly moqIdleRiskCost: number;
  readonly actMatCost: number;
  readonly actOutsourceFee: number;
  readonly t0GmPct: number | null;
  readonly t1RiskGmPct: number | null;
  readonly t2ActualGmPct: number | null;
  readonly deviationPct: number | null;
}

interface GmOverviewResponse {
  readonly data: {
    readonly basis: 'order' | 'realized';
    readonly kpis: GmSummaryMetrics;
    readonly qualityChecks: {
      readonly timeMatching: {
        readonly status: 'ok' | 'warning';
        readonly revZeroCostCount?: number;
        readonly costZeroRevCount?: number;
        readonly summary: string;
      };
      readonly inventoryPosting: {
        readonly status: 'ok' | 'warning';
        readonly unpostedMatOutCount?: number;
        readonly sampleDocCodes?: readonly string[];
        readonly summary: string;
      };
      readonly glReconciliation: {
        readonly status: 'ok' | 'warning' | 'info';
        readonly glMainRev?: number;
        readonly glMainCost?: number;
        readonly glRevDiffPct?: number | null;
        readonly summary: string;
      };
      readonly fxmCoverage: {
        readonly status: 'ok' | 'warning';
        readonly fxmTotal?: number;
        readonly fxmCovered?: number;
        readonly missingCostCount?: number;
        readonly fxmCoveragePct?: number;
        readonly summary: string;
      };
    };
    readonly refreshStatus?: {
      readonly running: boolean;
      readonly phase: string;
      readonly processed: number;
      readonly total: number;
      readonly percent: number;
      readonly lastRefreshedAt: string | null;
      readonly durationMs: number;
    };
    readonly scopeMetadata?: {
      readonly totalWideRowCount: number;
      readonly matchedRowCount: number;
      readonly costedRowCount: number;
      readonly missingCostRowCount: number;
      readonly excludedStatuses: readonly string[];
      readonly currencyBreakdown: readonly {
        readonly currency: string;
        readonly orderCount: number;
        readonly lineCount: number;
        readonly cnyExclTaxAmt: number;
        readonly minRate: number;
        readonly maxRate: number;
        readonly avgRate: number;
      }[];
    };
    readonly filterOptions: {
      readonly salesTypes: readonly string[];
      readonly salesDepts: readonly string[];
      readonly orderStatuses?: readonly string[];
      readonly availableYears: readonly string[];
    };
    readonly timeSeries: readonly GmDimBucket[];
    readonly bySalesType: readonly GmDimBucket[];
    readonly byDepartment: readonly GmDimBucket[];
    readonly bySalesPerson: readonly GmDimBucket[];
    readonly byCustomer: readonly GmDimBucket[];
    readonly page: number;
    readonly pageSize: number;
    readonly total: number;
    readonly totalPages: number;
    readonly rows: readonly GmOrderRow[];
  };
}

interface GmDrilldownResponse {
  readonly data: {
    readonly orderNo: string;
    readonly summary: GmSummaryMetrics;
    readonly attribution: {
      readonly priceVarianceTotal: number;
      readonly qtyVarianceTotal: number;
      readonly materialVariances: readonly {
        readonly materialCode: string;
        readonly materialName: string;
        readonly stdQty: number;
        readonly actualQty: number;
        readonly stdUnitPrice: number;
        readonly actualUnitPrice: number;
        readonly priceVariance: number;
        readonly qtyVariance: number;
        readonly ownerDept: string;
        readonly poDocCode: string | null;
      }[];
    };
    readonly documents: {
      readonly purchaseOrders: readonly {
        readonly docCode: string;
        readonly docDate: string;
        readonly vendorName: string;
        readonly materialCode: string;
        readonly qty: number;
        readonly unitPriceExTax: number;
      }[];
      readonly materialOuts: readonly {
        readonly docCode: string;
        readonly docDate: string;
        readonly materialCode: string;
        readonly materialName: string;
        readonly qty: number;
        readonly amount: number;
      }[];
      readonly subcontracts: readonly {
        readonly docCode: string;
        readonly docDate: string;
        readonly vendorName: string;
        readonly materialCode: string;
        readonly amount: number;
      }[];
    };
  };
}

function getCurrentYearNumber(): number {
  return new Date().getFullYear();
}

function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  return `¥${n.toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  return `${n.toFixed(2)}%`;
}

export default function GrossMarginAnalysisPage(): ReactElement {
  const api = useApiClient();
  const toaster = useToaster();
  const navigate = useNavigate();
  const currentYear = useMemo(() => getCurrentYearNumber(), []);

  const [activeView, setActiveView] = useState<
    'orders' | 'time' | 'salesType' | 'org'
  >('orders');
  const [drillReturnView, setDrillReturnView] = useState<
    'time' | 'salesType' | 'org' | null
  >(null);
  const [drillBreadcrumb, setDrillBreadcrumb] = useState<string | null>(null);
  const [qualityFilter, setQualityFilter] = useState<
    'all' | 'rev_zero_cost' | 'cost_zero_rev' | 'missing_cost'
  >('all');
  const [liveStatus, setLiveStatus] = useState<{
    readonly running: boolean;
    readonly phase: string;
    readonly processed: number;
    readonly total: number;
    readonly percent: number;
    readonly lastRefreshedAt: string | null;
  } | null>(null);
  const [basis, setBasis] = useState<'order' | 'realized'>('order');
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);
  const [salesType, setSalesType] = useState('all');
  const [salesDept, setSalesDept] = useState('all');
  const [orderStatus, setOrderStatus] = useState('all');
  const [costBasis, setCostBasis] = useState('all');
  const [search, setSearch] = useState('');
  const [timeGranularity, setTimeGranularity] = useState<
    'month' | 'quarter' | 'year'
  >('month');
  const [laborPct, setLaborPct] = useState('8');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [refreshing, setRefreshing] = useState(false);

  // 自由勾选多张订单实时计算加权毛利率
  const [selectedOrderNos, setSelectedOrderNos] = useState<readonly string[]>(
    [],
  );
  const [selectionSummary, setSelectionSummary] = useState<
    (GmSummaryMetrics & { readonly selectedOrderCount: number }) | null
  >(null);
  const [selectionLoading, setSelectionLoading] = useState(false);

  // 四层归因钻取弹窗
  const [drillOrderNo, setDrillOrderNo] = useState<string | null>(null);

  const queryPath = useMemo(() => {
    const params = new URLSearchParams({
      basis,
      timeGranularity,
      laborOverheadPct: laborPct || '8',
      page: String(page),
      pageSize: String(pageSize),
    });
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (salesType !== 'all') params.set('salesType', salesType);
    if (salesDept !== 'all') params.set('salesDept', salesDept);
    if (orderStatus !== 'all') params.set('orderStatus', orderStatus);
    if (qualityFilter !== 'all') params.set('qualityFilter', qualityFilter);
    if (costBasis !== 'all') params.set('costBasis', costBasis);
    if (search.trim()) params.set('search', search.trim());
    return `/gross-margin/overview?${params.toString()}`;
  }, [
    basis,
    timeGranularity,
    laborPct,
    page,
    pageSize,
    dateFrom,
    dateTo,
    salesType,
    salesDept,
    orderStatus,
    qualityFilter,
    costBasis,
    search,
  ]);

  const exportUrl = useMemo(() => {
    const params = new URLSearchParams({
      basis,
      laborOverheadPct: laborPct || '8',
    });
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (salesType !== 'all') params.set('salesType', salesType);
    if (salesDept !== 'all') params.set('salesDept', salesDept);
    if (orderStatus !== 'all') params.set('orderStatus', orderStatus);
    if (qualityFilter !== 'all') params.set('qualityFilter', qualityFilter);
    if (costBasis !== 'all') params.set('costBasis', costBasis);
    if (search.trim()) params.set('search', search.trim());
    return `/api/gross-margin/export?${params.toString()}`;
  }, [
    basis,
    laborPct,
    dateFrom,
    dateTo,
    salesType,
    salesDept,
    orderStatus,
    qualityFilter,
    costBasis,
    search,
  ]);

  const overviewQuery = useListData<GmOverviewResponse>(queryPath, {
    keepPreviousData: true,
  });
  const data = overviewQuery.data?.data;
  const kpis = data?.kpis;
  const qc = data?.qualityChecks;
  const scopeMeta = data?.scopeMetadata;
  const rows = data?.rows ?? [];
  const effectiveStatus = liveStatus ?? data?.refreshStatus ?? null;

  // 汇聚运行中自动轮询进度条，实时展示当前阶段与已处理行数
  useEffect(() => {
    if (!refreshing && !effectiveStatus?.running) return;
    const timer = setInterval(() => {
      void api
        .request<{
          readonly data: {
            readonly running: boolean;
            readonly phase: string;
            readonly processed: number;
            readonly total: number;
            readonly percent: number;
            readonly lastRefreshedAt: string | null;
          };
        }>({ method: 'GET', path: '/gross-margin/status' })
        .then((res) => setLiveStatus(res.data))
        .catch(() => {
          // ignore poll errors
        });
    }, 1200);
    return () => clearInterval(timer);
  }, [api, effectiveStatus?.running, refreshing]);

  const handleRefreshWideTable = useCallback(async () => {
    setRefreshing(true);
    try {
      const resp = await api.request<{
        readonly data: {
          readonly rowCount: number;
          readonly durationMs: number;
        };
      }>({ method: 'POST', path: '/gross-margin/refresh' });
      overviewQuery.reload();
      toaster.show({
        type: 'success',
        title: `毛利分析宽表已刷新（共 ${resp.data.rowCount} 条订单行，耗时 ${resp.data.durationMs}ms）`,
      });
    } catch (err) {
      toaster.show({
        type: 'error',
        title: err instanceof Error ? err.message : '宽表刷新失败',
      });
    } finally {
      setRefreshing(false);
    }
  }, [api, overviewQuery, toaster]);

  const recomputeSelection = useCallback(
    async (nextOrderNos: readonly string[]) => {
      setSelectedOrderNos(nextOrderNos);
      if (nextOrderNos.length === 0) {
        setSelectionSummary(null);
        return;
      }
      setSelectionLoading(true);
      try {
        const resp = await api.request<{
          readonly data: GmSummaryMetrics & {
            readonly selectedOrderCount: number;
          };
        }>({
          method: 'POST',
          path: '/gross-margin/selection-summary',
          json: {
            orderNos: nextOrderNos,
            laborOverheadPct: Number(laborPct) || 8,
          },
        });
        setSelectionSummary(resp.data);
      } catch {
        // non-fatal
      } finally {
        setSelectionLoading(false);
      }
    },
    [api, laborPct],
  );

  const toggleOrderSelection = useCallback(
    (orderNo: string) => {
      const exists = selectedOrderNos.includes(orderNo);
      const next = exists
        ? selectedOrderNos.filter((o) => o !== orderNo)
        : [...selectedOrderNos, orderNo];
      void recomputeSelection(next);
    },
    [recomputeSelection, selectedOrderNos],
  );

  return (
    <>
      <RouteChildPage>
        <PageContainer className='space-y-3 p-3 sm:space-y-3 sm:p-4 md:px-4 md:py-4'>
          <PageHeader
            eyebrow='经营可视化驾驶舱 › YonSuite 全链路三阶段毛利率分析'
            title='全链路毛利率分析中心'
            description='独立于 MRP 模拟：构建订单行级毛利宽表，覆盖「T0 接单预估 → T1 采购动态(含MOQ呆滞) → T2 财务关账实际」三阶段双口径，支持四步质量红绿灯、4 大维度切片、自由勾选订单加权核算与「采购价差 vs 材料量差」四层下钻。'
            actions={
              <div className='flex flex-wrap items-center gap-2'>
                <PendingButton
                  variant='outline'
                  busy={refreshing}
                  pendingLabel='重新汇聚宽表中…'
                  onClick={() => void handleRefreshWideTable()}
                >
                  <RefreshCwIcon className='size-4' aria-hidden />
                  重新汇聚宽表
                </PendingButton>
                <Button
                  variant='outline'
                  onClick={() => {
                    const link = document.createElement('a');
                    link.href = exportUrl;
                    link.download = '';
                    document.body.appendChild(link);
                    link.click();
                    document.body.removeChild(link);
                  }}
                >
                  <DownloadIcon className='size-4' aria-hidden />
                  导出全量 CSV ({data?.total ?? 0} 行)
                </Button>
              </div>
            }
          />

          {/* 数据加载与后台自动汇聚进度条 */}
          <div className='rounded-lg border bg-muted/30 px-3 py-2 text-xs'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
              <div className='flex flex-wrap items-center gap-2 text-muted-foreground'>
                <RefreshCwIcon
                  className={`size-3.5 text-primary ${
                    refreshing ||
                    effectiveStatus?.running ||
                    overviewQuery.loading
                      ? 'animate-spin'
                      : ''
                  }`}
                  aria-hidden
                />
                {refreshing || effectiveStatus?.running ? (
                  <span className='font-medium text-primary'>
                    宽表后台汇聚中：{effectiveStatus?.phase || '正在计算…'}（
                    {effectiveStatus?.processed ?? 0} /{' '}
                    {effectiveStatus?.total ?? 0} 行 ·{' '}
                    {effectiveStatus?.percent ?? 0}%）
                  </span>
                ) : overviewQuery.loading ? (
                  <span className='font-medium text-primary'>
                    正在加载当前时间范围全量汇总与明细…
                  </span>
                ) : (
                  <span>
                    <strong className='text-foreground'>
                      宽表已就绪（库内全量{' '}
                      {(scopeMeta?.totalWideRowCount ?? 0).toLocaleString(
                        'zh-CN',
                      )}{' '}
                      条订单行）
                    </strong>
                    ｜ 上次汇聚：
                    {effectiveStatus?.lastRefreshedAt
                      ? new Date(
                          effectiveStatus.lastRefreshedAt,
                        ).toLocaleString('zh-CN')
                      : '已加载本地缓存'}
                    （YS 同步核心单据后自动联动重算）
                  </span>
                )}
              </div>
              <span className='text-[11px] text-muted-foreground'>
                已自动剔除状态：
                {(scopeMeta?.excludedStatuses ?? ['开立']).join(' / ')}
              </span>
            </div>
            {(refreshing || effectiveStatus?.running) && (
              <div className='mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted'>
                <div
                  className='h-full bg-primary transition-all duration-300'
                  style={{ width: `${effectiveStatus?.percent ?? 15}%` }}
                />
              </div>
            )}
          </div>

          {/* 四步交叉验证质量红绿灯（全部支持点击钻取或跳转核查） */}
          {qc && (
            <div className='grid gap-2 md:grid-cols-2 lg:grid-cols-4'>
              {/* ① 收入成本时间配比 */}
              <div className='flex flex-col justify-between gap-2 rounded-lg border bg-card p-2.5 text-xs'>
                <div>
                  <div className='flex items-center justify-between gap-1'>
                    <span className='font-semibold text-foreground'>
                      ① 收入成本时间配比校验
                    </span>
                    <StatusBadge
                      tone={
                        qc.timeMatching.status === 'ok' ? 'success' : 'warning'
                      }
                    >
                      {qc.timeMatching.status === 'ok' ? '正常' : '待核查'}
                    </StatusBadge>
                  </div>
                  <p className='mt-1 text-[11px] text-muted-foreground'>
                    {qc.timeMatching.summary}
                  </p>
                </div>
                <div className='flex flex-wrap gap-1'>
                  <Button
                    size='sm'
                    variant={
                      qualityFilter === 'rev_zero_cost' ? 'default' : 'outline'
                    }
                    className='h-6 px-2 text-[11px]'
                    onClick={() => {
                      const next =
                        qualityFilter === 'rev_zero_cost'
                          ? 'all'
                          : 'rev_zero_cost';
                      setQualityFilter(next);
                      setActiveView('orders');
                      setDrillBreadcrumb(
                        next === 'all'
                          ? null
                          : '质量校验 ① › 已确认收入但成本为 0',
                      );
                      setPage(1);
                    }}
                  >
                    钻取无成本 ({qc.timeMatching.revZeroCostCount ?? 0})
                  </Button>
                  <Button
                    size='sm'
                    variant={
                      qualityFilter === 'cost_zero_rev' ? 'default' : 'outline'
                    }
                    className='h-6 px-2 text-[11px]'
                    onClick={() => {
                      const next =
                        qualityFilter === 'cost_zero_rev'
                          ? 'all'
                          : 'cost_zero_rev';
                      setQualityFilter(next);
                      setActiveView('orders');
                      setDrillBreadcrumb(
                        next === 'all'
                          ? null
                          : '质量校验 ① › 已领料但在建未确认收入',
                      );
                      setPage(1);
                    }}
                  >
                    钻取在建履约 ({qc.timeMatching.costZeroRevCount ?? 0})
                  </Button>
                </div>
              </div>

              {/* ② 存货核算记账状态 */}
              <div className='flex flex-col justify-between gap-2 rounded-lg border bg-card p-2.5 text-xs'>
                <div>
                  <div className='flex items-center justify-between gap-1'>
                    <span className='font-semibold text-foreground'>
                      ② 存货核算记账状态校验
                    </span>
                    <StatusBadge
                      tone={
                        qc.inventoryPosting.status === 'ok'
                          ? 'success'
                          : 'warning'
                      }
                    >
                      {qc.inventoryPosting.status === 'ok' ? '正常' : '未关账'}
                    </StatusBadge>
                  </div>
                  <p className='mt-1 text-[11px] text-muted-foreground'>
                    {qc.inventoryPosting.summary}
                  </p>
                </div>
                <Button
                  size='sm'
                  variant='outline'
                  className='h-6 w-fit px-2 text-[11px]'
                  onClick={() =>
                    void navigate('/sync?tab=records&unit=scm_material_out')
                  }
                >
                  <ExternalLinkIcon className='size-3' aria-hidden />
                  查零金额材料出库单
                </Button>
              </div>

              {/* ③ 总账主营收入/成本勾稽 */}
              <div className='flex flex-col justify-between gap-2 rounded-lg border bg-card p-2.5 text-xs'>
                <div>
                  <div className='flex items-center justify-between gap-1'>
                    <span className='font-semibold text-foreground'>
                      ③ 总账主营收入/成本勾稽
                    </span>
                    <StatusBadge
                      tone={
                        qc.glReconciliation.status === 'ok'
                          ? 'success'
                          : qc.glReconciliation.status === 'warning'
                            ? 'warning'
                            : 'info'
                      }
                    >
                      {qc.glReconciliation.status === 'ok'
                        ? '勾稽通过'
                        : qc.glReconciliation.status === 'warning'
                          ? '存在差异'
                          : '月结核对'}
                    </StatusBadge>
                  </div>
                  <p className='mt-1 text-[11px] text-muted-foreground'>
                    {qc.glReconciliation.summary}
                  </p>
                </div>
                <Button
                  size='sm'
                  variant='outline'
                  className='h-6 w-fit px-2 text-[11px]'
                  onClick={() =>
                    void navigate('/sync?tab=records&unit=fin_subject_balance')
                  }
                >
                  <ExternalLinkIcon className='size-3' aria-hidden />
                  查科目余额表 (6001/6401)
                </Button>
              </div>

              {/* ④ 无 BOM / FXM 备件覆盖率 */}
              <div className='flex flex-col justify-between gap-2 rounded-lg border bg-card p-2.5 text-xs'>
                <div>
                  <div className='flex items-center justify-between gap-1'>
                    <span className='font-semibold text-foreground'>
                      ④ 无 BOM / FXM 备件覆盖率
                    </span>
                    <StatusBadge
                      tone={
                        qc.fxmCoverage.status === 'ok' ? 'success' : 'warning'
                      }
                    >
                      {qc.fxmCoverage.status === 'ok' ? '正常' : '待补录'}
                    </StatusBadge>
                  </div>
                  <p className='mt-1 text-[11px] text-muted-foreground'>
                    {qc.fxmCoverage.summary}
                  </p>
                </div>
                <Button
                  size='sm'
                  variant={
                    qualityFilter === 'missing_cost' ? 'default' : 'outline'
                  }
                  className='h-6 w-fit px-2 text-[11px]'
                  onClick={() => {
                    const next =
                      qualityFilter === 'missing_cost' ? 'all' : 'missing_cost';
                    setQualityFilter(next);
                    setActiveView('orders');
                    setDrillBreadcrumb(
                      next === 'all' ? null : '质量校验 ④ › 缺成本基准待补订单',
                    );
                    setPage(1);
                  }}
                >
                  钻取缺成本待补 ({qc.fxmCoverage.missingCostCount ?? 0})
                </Button>
              </div>
            </div>
          )}

          {/* 口径切换与全局筛选条 */}
          <Card>
            <CardContent className='space-y-2.5 pt-4 text-xs'>
              <div className='flex flex-wrap items-center gap-2'>
                <span className='font-medium text-muted-foreground'>
                  统计口径：
                </span>
                <Button
                  size='sm'
                  variant={basis === 'order' ? 'default' : 'outline'}
                  onClick={() => {
                    setBasis('order');
                    setPage(1);
                  }}
                >
                  订单签约口径（按订单日期）
                </Button>
                <Button
                  size='sm'
                  variant={basis === 'realized' ? 'default' : 'outline'}
                  onClick={() => {
                    setBasis('realized');
                    setPage(1);
                  }}
                >
                  财务关账口径（按会计期间）
                </Button>
                <span className='mx-1 text-muted-foreground'>｜</span>
                <Button
                  size='sm'
                  variant={
                    dateFrom === `${currentYear}-01-01` &&
                    dateTo === `${currentYear}-12-31`
                      ? 'default'
                      : 'outline'
                  }
                  onClick={() => {
                    setDateFrom(`${currentYear}-01-01`);
                    setDateTo(`${currentYear}-12-31`);
                    setPage(1);
                  }}
                >
                  当年（{currentYear}年）
                </Button>
                <Button
                  size='sm'
                  variant={
                    dateFrom === `${currentYear - 1}-01-01` &&
                    dateTo === `${currentYear - 1}-12-31`
                      ? 'default'
                      : 'outline'
                  }
                  onClick={() => {
                    setDateFrom(`${currentYear - 1}-01-01`);
                    setDateTo(`${currentYear - 1}-12-31`);
                    setPage(1);
                  }}
                >
                  上一年度（{currentYear - 1}年）
                </Button>
                <Button
                  size='sm'
                  variant={!dateFrom && !dateTo ? 'default' : 'outline'}
                  onClick={() => {
                    setDateFrom('');
                    setDateTo('');
                    setPage(1);
                  }}
                >
                  历年全部
                </Button>
              </div>

              <div className='flex flex-wrap items-center gap-2'>
                <Input
                  type='date'
                  className='h-8 w-36 text-xs'
                  value={dateFrom}
                  onChange={(e) => {
                    setDateFrom(e.target.value);
                    setPage(1);
                  }}
                />
                <span className='text-muted-foreground'>~</span>
                <Input
                  type='date'
                  className='h-8 w-36 text-xs'
                  value={dateTo}
                  onChange={(e) => {
                    setDateTo(e.target.value);
                    setPage(1);
                  }}
                />

                <select
                  className='h-8 rounded-md border bg-background px-2 text-xs'
                  value={salesType}
                  onChange={(e) => {
                    setSalesType(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value='all'>全部销售类型</option>
                  {(data?.filterOptions.salesTypes ?? []).map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>

                <select
                  className='h-8 rounded-md border bg-background px-2 text-xs'
                  value={salesDept}
                  onChange={(e) => {
                    setSalesDept(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value='all'>全部销售部门</option>
                  {(data?.filterOptions.salesDepts ?? []).map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>

                <select
                  className='h-8 rounded-md border bg-background px-2 text-xs'
                  value={orderStatus}
                  onChange={(e) => {
                    setOrderStatus(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value='all'>全部订单状态</option>
                  {(data?.filterOptions.orderStatuses ?? []).map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>

                <select
                  className='h-8 rounded-md border bg-background px-2 text-xs'
                  value={costBasis}
                  onChange={(e) => {
                    setCostBasis(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value='all'>全部成本基准</option>
                  <option value='bom'>BOM 展开</option>
                  <option value='fxm_stock_fallback'>
                    FXM 存货/采购价兜底
                  </option>
                  <option value='missing'>缺成本基准(待补)</option>
                </select>

                <Input
                  className='h-8 w-52 text-xs'
                  placeholder='搜订单号 / 项目号 / 客户 / 物料…'
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />

                <label className='flex items-center gap-1 text-muted-foreground'>
                  工费分摊%
                  <Input
                    type='number'
                    className='h-8 w-16 text-xs'
                    value={laborPct}
                    onChange={(e) => setLaborPct(e.target.value)}
                  />
                </label>
              </div>
            </CardContent>
          </Card>

          {/* 明确时间范围、全量统计口径与多币种当时汇率提示条 */}
          <div className='space-y-1.5 rounded-lg border border-primary/25 bg-primary/5 px-3 py-2 text-xs'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
              <div className='flex flex-wrap items-center gap-2'>
                <CalendarIcon className='size-3.5 text-primary' aria-hidden />
                <span>
                  <strong className='text-foreground'>
                    当前全量统计时间范围：
                  </strong>
                  {dateFrom || '最早'} ~ {dateTo || '至今'}（
                  {basis === 'realized' ? '财务关账口径' : '订单签约口径'}）
                </span>
                <span className='text-muted-foreground'>｜</span>
                <span>
                  全量汇总：
                  <strong className='text-primary'>
                    {(kpis?.orderCount ?? 0).toLocaleString('zh-CN')} 张订单
                  </strong>{' '}
                  /{' '}
                  <strong className='text-foreground'>
                    {(kpis?.lineCount ?? 0).toLocaleString('zh-CN')} 条明细行
                  </strong>
                  （有成本基准 {scopeMeta?.costedRowCount ?? 0} 行 · 缺成本待补{' '}
                  {scopeMeta?.missingCostRowCount ?? 0} 行；顶部 KPI
                  与透视矩阵均基于全量范围，非仅当前页）
                </span>
              </div>
              {(drillBreadcrumb || qualityFilter !== 'all') && (
                <Button
                  size='sm'
                  variant='secondary'
                  className='h-6 px-2 text-[11px]'
                  onClick={() => {
                    setQualityFilter('all');
                    setSalesType('all');
                    setSalesDept('all');
                    setSearch('');
                    setDrillBreadcrumb(null);
                    if (drillReturnView) {
                      setActiveView(drillReturnView);
                      setDrillReturnView(null);
                    }
                    setPage(1);
                  }}
                >
                  ← 返回原透视视图 / 清除切面
                  {drillBreadcrumb ? `（${drillBreadcrumb}）` : ''}
                </Button>
              )}
            </div>
            {(scopeMeta?.currencyBreakdown.length ?? 0) > 0 && (
              <div className='flex flex-wrap items-center gap-1.5 border-t border-primary/15 pt-1.5 text-[11px] text-muted-foreground'>
                <strong className='text-foreground'>
                  币种与折算汇率说明：
                </strong>
                <span>
                  所有金额均按各订单当时即期汇率折算为人民币 CNY 不含税口径；
                </span>
                {(scopeMeta?.currencyBreakdown ?? []).map((cb) => (
                  <span
                    key={cb.currency}
                    className='rounded bg-background px-1.5 py-0.5 text-foreground ring-1 ring-border'
                  >
                    {cb.currency}：{cb.orderCount} 单（
                    {fmtMoney(cb.cnyExclTaxAmt)}
                    {cb.currency !== 'CNY'
                      ? ` · 当时汇率 ${cb.minRate === cb.maxRate ? cb.avgRate : `${cb.minRate}~${cb.maxRate}，均 ${cb.avgRate}`}`
                      : ''}
                    ）
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* 4 张核心 KPI 卡片 */}
          <div className='grid gap-3 md:grid-cols-2 lg:grid-cols-4'>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-xs font-medium text-muted-foreground'>
                  不含税总收入（合同 / 已确认）
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold'>
                  {fmtMoney(kpis?.orderExclTaxAmt)}
                </div>
                <p className='text-xs text-muted-foreground'>
                  已确认收入 {fmtMoney(kpis?.realizedExclTaxAmt)} ·{' '}
                  {kpis?.orderCount ?? 0} 单 / {kpis?.lineCount ?? 0} 行
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                  <TrendingUpIcon
                    className='size-3.5 text-primary'
                    aria-hidden
                  />
                  T0 · 接单/报价预估毛利率
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold text-primary'>
                  {fmtPct(kpis?.t0GmPct)}
                </div>
                <p className='text-xs text-muted-foreground'>
                  预估毛利额 {fmtMoney(kpis?.t0ProfitAmt)}（含 FXM 兜底价）
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                  <AlertTriangleIcon
                    className='size-3.5 text-amber-600'
                    aria-hidden
                  />
                  T1 · 采购动态毛利率（账面 / 含呆滞）
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold'>
                  {fmtPct(kpis?.t1BookGmPct)} /{' '}
                  <span className='text-amber-600'>
                    {fmtPct(kpis?.t1RiskGmPct)}
                  </span>
                </div>
                <p className='text-xs text-muted-foreground'>
                  专用件 MOQ 呆滞折算 {fmtMoney(kpis?.moqIdleRiskCost)}
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                  <ShieldCheckIcon
                    className='size-3.5 text-emerald-600'
                    aria-hidden
                  />
                  T2 · 交付与财务实际毛利率
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold text-emerald-600'>
                  {fmtPct(kpis?.t2ActualGmPct)}
                </div>
                <p className='text-xs text-muted-foreground'>
                  已实现实际毛利额 {fmtMoney(kpis?.t2ProfitAmt)}
                </p>
              </CardContent>
            </Card>
          </div>

          {/* 4 大分析视角页签 */}
          <div className='flex flex-wrap gap-1.5 border-b pb-2'>
            {(
              [
                {
                  key: 'orders',
                  label: `① 订单明细与自由勾选分析 (${data?.total ?? 0})`,
                  icon: LayersIcon,
                },
                {
                  key: 'time',
                  label: '② 时间趋势视角 (年/季/月)',
                  icon: CalendarIcon,
                },
                {
                  key: 'salesType',
                  label: '③ 业务类型视角 (EPC/储能/FXM)',
                  icon: Building2Icon,
                },
                {
                  key: 'org',
                  label: '④ 组织与客户视角 (部门/业务员/客户)',
                  icon: UsersIcon,
                },
              ] as const
            ).map((tab) => {
              const Icon = tab.icon;
              return (
                <Button
                  key={tab.key}
                  size='sm'
                  variant={activeView === tab.key ? 'default' : 'ghost'}
                  onClick={() => setActiveView(tab.key)}
                >
                  <Icon className='size-3.5' aria-hidden />
                  {tab.label}
                </Button>
              );
            })}
          </div>

          {/* 视角 1：订单明细 + 自由勾选实时加权毛利 */}
          {activeView === 'orders' && (
            <div className='space-y-3'>
              {selectedOrderNos.length > 0 && (
                <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3 py-2 text-xs'>
                  <div className='flex flex-wrap items-center gap-3'>
                    <span className='flex items-center gap-1 font-semibold text-primary'>
                      <CheckCircle2Icon className='size-4' aria-hidden />
                      已自由勾选 {selectedOrderNos.length} 张订单
                    </span>
                    {selectionLoading ? (
                      <span className='text-muted-foreground'>
                        正在实时计算加权毛利率…
                      </span>
                    ) : selectionSummary ? (
                      <>
                        <span>
                          合计不含税收入{' '}
                          <strong>
                            {fmtMoney(selectionSummary.orderExclTaxAmt)}
                          </strong>
                        </span>
                        <span>
                          T0 加权毛利{' '}
                          <strong className='text-primary'>
                            {fmtPct(selectionSummary.t0GmPct)}
                          </strong>
                        </span>
                        <span>
                          T1 风险毛利{' '}
                          <strong>
                            {fmtPct(selectionSummary.t1RiskGmPct)}
                          </strong>
                        </span>
                        <span>
                          T2 实际毛利{' '}
                          <strong className='text-emerald-600'>
                            {fmtPct(selectionSummary.t2ActualGmPct)}
                          </strong>
                        </span>
                      </>
                    ) : null}
                  </div>
                  <Button
                    size='sm'
                    variant='ghost'
                    onClick={() => void recomputeSelection([])}
                  >
                    清空勾选
                  </Button>
                </div>
              )}

              <Card>
                <CardContent className='space-y-2.5 p-2 sm:p-3'>
                  <div className='max-h-[70vh] overflow-auto rounded-md border'>
                    <table className='w-full text-left text-xs'>
                      <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                        <tr>
                          <th className='w-8 px-1.5 py-2 text-center'>选</th>
                          <th className='whitespace-nowrap px-2 py-2'>
                            订单号
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2'>
                            日期
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2'>
                            状态
                          </th>
                          <th className='whitespace-nowrap px-2 py-2'>
                            项目 / 类型
                          </th>
                          <th className='whitespace-nowrap px-2 py-2'>
                            客户 / 部门
                          </th>
                          <th className='whitespace-nowrap px-2 py-2'>
                            成品 / 商品
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2'>
                            成本基准
                          </th>
                          <th className='whitespace-nowrap px-2 py-2 text-right'>
                            不含税收入
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2 text-right'>
                            T0预估
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2 text-right'>
                            T1风险
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2 text-right'>
                            T2实际
                          </th>
                          <th className='whitespace-nowrap px-1.5 py-2 text-right'>
                            偏差
                          </th>
                          <th className='sticky right-0 z-20 whitespace-nowrap bg-muted px-2 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]'>
                            穿透
                          </th>
                        </tr>
                      </thead>
                      <tbody className='divide-y'>
                        {rows.map((r) => {
                          const checked = selectedOrderNos.includes(r.orderNo);
                          return (
                            <tr
                              key={r.id}
                              className={
                                checked ? 'bg-primary/5' : 'hover:bg-muted/30'
                              }
                            >
                              <td className='px-1.5 py-1.5 text-center'>
                                <Checkbox
                                  checked={checked}
                                  onCheckedChange={() =>
                                    toggleOrderSelection(r.orderNo)
                                  }
                                />
                              </td>
                              <td
                                className='whitespace-nowrap px-2 py-1.5 font-mono text-[11px] font-medium'
                                title={r.orderNo}
                              >
                                {r.orderNo}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5 font-mono text-[11px] text-muted-foreground'>
                                {r.orderDate}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5'>
                                <StatusBadge
                                  tone={
                                    r.orderStatus === '已完成'
                                      ? 'success'
                                      : r.orderStatus === '待发货'
                                        ? 'info'
                                        : 'neutral'
                                  }
                                >
                                  {r.orderStatus}
                                </StatusBadge>
                              </td>
                              <td
                                className='max-w-[140px] truncate px-2 py-1.5 xl:max-w-[180px]'
                                title={`${r.projectCode || '未挂项目'} · ${r.salesType}`}
                              >
                                <div className='truncate font-medium'>
                                  {r.projectCode || '未挂项目'}
                                </div>
                                <div className='truncate text-[11px] text-muted-foreground'>
                                  {r.salesType}
                                </div>
                              </td>
                              <td
                                className='max-w-[160px] truncate px-2 py-1.5 xl:max-w-[220px]'
                                title={`${r.customerName || '—'}（${r.salesDept || '—'} · ${r.salesPerson || '—'}）`}
                              >
                                <div className='truncate'>
                                  {r.customerName || '—'}
                                </div>
                                <div className='truncate text-[11px] text-muted-foreground'>
                                  {r.salesDept || '—'} · {r.salesPerson || '—'}
                                </div>
                              </td>
                              <td
                                className='max-w-[160px] truncate px-2 py-1.5 xl:max-w-[220px]'
                                title={`${r.materialCode} ${r.materialName || ''}`}
                              >
                                <div className='truncate font-mono text-[11px]'>
                                  {r.materialCode}
                                </div>
                                <div className='truncate text-[11px] text-muted-foreground'>
                                  {r.materialName || '—'}
                                </div>
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5'>
                                {r.costBasis === 'bom' ? (
                                  <StatusBadge tone='success'>
                                    BOM展开
                                  </StatusBadge>
                                ) : r.costBasis === 'fxm_stock_fallback' ? (
                                  <StatusBadge tone='info'>FXM兜底</StatusBadge>
                                ) : r.costBasis === 'order_cost_fallback' ? (
                                  <StatusBadge tone='neutral'>
                                    订单价
                                  </StatusBadge>
                                ) : (
                                  <StatusBadge tone='warning'>
                                    缺成本
                                  </StatusBadge>
                                )}
                              </td>
                              <td
                                className='whitespace-nowrap px-2 py-1.5 text-right font-mono font-medium'
                                title={
                                  r.origCurrency && r.origCurrency !== 'CNY'
                                    ? `原币 ${r.origCurrency}，按订单当时即期汇率 ${r.exchangeRate ?? 1} 折算为人民币 CNY 不含税金额`
                                    : '人民币 CNY 不含税金额'
                                }
                              >
                                <div>{fmtMoney(r.orderExclTaxAmt)}</div>
                                {r.origCurrency && r.origCurrency !== 'CNY' && (
                                  <div className='text-[10px] font-normal text-amber-700'>
                                    {r.origCurrency}@{r.exchangeRate ?? 1}
                                  </div>
                                )}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5 text-right font-mono'>
                                {r.costBasis === 'missing' ? (
                                  <span className='text-amber-600'>待补</span>
                                ) : (
                                  fmtPct(r.t0GmPct)
                                )}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5 text-right font-mono'>
                                {r.costBasis === 'missing' ? (
                                  <span className='text-amber-600'>待补</span>
                                ) : (
                                  fmtPct(r.t1RiskGmPct)
                                )}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5 text-right font-mono font-semibold'>
                                {fmtPct(r.t2ActualGmPct)}
                              </td>
                              <td className='whitespace-nowrap px-1.5 py-1.5 text-right font-mono'>
                                {r.deviationPct === null ? (
                                  '—'
                                ) : (
                                  <span
                                    className={
                                      r.deviationPct <= -3
                                        ? 'font-semibold text-destructive'
                                        : 'text-emerald-600'
                                    }
                                  >
                                    {r.deviationPct > 0 ? '+' : ''}
                                    {r.deviationPct}%
                                  </span>
                                )}
                              </td>
                              <td
                                className={`sticky right-0 whitespace-nowrap px-1.5 py-1.5 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)] ${
                                  checked ? 'bg-primary/5' : 'bg-card'
                                }`}
                              >
                                <Button
                                  size='sm'
                                  variant='ghost'
                                  className='h-7 px-2 text-xs'
                                  title='查看价差/量差四层归因'
                                  onClick={() => setDrillOrderNo(r.orderNo)}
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

                  {/* 分页 */}
                  <div className='flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground'>
                    <div>
                      共{' '}
                      <strong className='text-foreground'>
                        {data?.total ?? 0}
                      </strong>{' '}
                      条订单行，第{' '}
                      <strong className='text-foreground'>
                        {data?.page ?? page} / {data?.totalPages ?? 1}
                      </strong>{' '}
                      页
                    </div>
                    <div className='flex items-center gap-2'>
                      <select
                        className='h-8 rounded-md border bg-background px-2 text-xs'
                        value={pageSize}
                        onChange={(e) => {
                          setPageSize(Number(e.target.value) || 50);
                          setPage(1);
                        }}
                      >
                        <option value={20}>20 条/页</option>
                        <option value={50}>50 条/页</option>
                        <option value={100}>100 条/页</option>
                      </select>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={page <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                      >
                        上一页
                      </Button>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={page >= (data?.totalPages ?? 1)}
                        onClick={() =>
                          setPage((p) => Math.min(data?.totalPages ?? 1, p + 1))
                        }
                      >
                        下一页
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* 视角 2：时间趋势 */}
          {activeView === 'time' && (
            <Card>
              <CardHeader className='flex flex-row flex-wrap items-center justify-between gap-2 pb-2'>
                <CardTitle className='text-sm'>
                  时间趋势毛利率矩阵（含环比变化）
                </CardTitle>
                <div className='flex gap-1'>
                  {(
                    [
                      { key: 'month', label: '按月' },
                      { key: 'quarter', label: '按季' },
                      { key: 'year', label: '按年' },
                    ] as const
                  ).map((g) => (
                    <Button
                      key={g.key}
                      size='sm'
                      variant={
                        timeGranularity === g.key ? 'default' : 'outline'
                      }
                      onClick={() => setTimeGranularity(g.key)}
                    >
                      {g.label}
                    </Button>
                  ))}
                </div>
              </CardHeader>
              <CardContent className='overflow-auto'>
                <DimensionMatrixTable rows={data?.timeSeries ?? []} showQoq />
              </CardContent>
            </Card>
          )}

          {/* 视角 3：业务类型 */}
          {activeView === 'salesType' && (
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-sm'>
                  按销售类型毛利率对比（EPC / 储能 / 非项目 FXM / 服务签收）
                </CardTitle>
              </CardHeader>
              <CardContent className='overflow-auto'>
                <DimensionMatrixTable
                  rows={data?.bySalesType ?? []}
                  onSelectKey={(k) => {
                    setSalesType(k);
                    setDrillReturnView('salesType');
                    setDrillBreadcrumb(`业务类型 › ${k}`);
                    setActiveView('orders');
                    setPage(1);
                  }}
                />
              </CardContent>
            </Card>
          )}

          {/* 视角 4：组织与客户 */}
          {activeView === 'org' && (
            <div className='space-y-4'>
              <Card>
                <CardHeader className='pb-2'>
                  <CardTitle className='text-sm'>按销售部门盈利排行</CardTitle>
                </CardHeader>
                <CardContent className='overflow-auto'>
                  <DimensionMatrixTable
                    rows={data?.byDepartment ?? []}
                    onSelectKey={(k) => {
                      setSalesDept(k);
                      setDrillReturnView('org');
                      setDrillBreadcrumb(`销售部门 › ${k}`);
                      setActiveView('orders');
                      setPage(1);
                    }}
                  />
                </CardContent>
              </Card>
              <Card>
                <CardHeader className='pb-2'>
                  <CardTitle className='text-sm'>
                    按销售业务员盈利排行
                  </CardTitle>
                </CardHeader>
                <CardContent className='overflow-auto'>
                  <DimensionMatrixTable
                    rows={data?.bySalesPerson ?? []}
                    onSelectKey={(k) => {
                      setSearch(k);
                      setDrillReturnView('org');
                      setDrillBreadcrumb(`业务员 › ${k}`);
                      setActiveView('orders');
                      setPage(1);
                    }}
                  />
                </CardContent>
              </Card>
              <Card>
                <CardHeader className='pb-2'>
                  <CardTitle className='text-sm'>
                    按客户盈利排行（Top 50）
                  </CardTitle>
                </CardHeader>
                <CardContent className='overflow-auto'>
                  <DimensionMatrixTable
                    rows={data?.byCustomer ?? []}
                    onSelectKey={(k) => {
                      setSearch(k);
                      setDrillReturnView('org');
                      setDrillBreadcrumb(`客户 › ${k}`);
                      setActiveView('orders');
                      setPage(1);
                    }}
                  />
                </CardContent>
              </Card>
            </div>
          )}

          <OrderAttributionDialog
            orderNo={drillOrderNo}
            laborPct={laborPct}
            onClose={() => setDrillOrderNo(null)}
          />
        </PageContainer>
      </RouteChildPage>
      <Outlet />
    </>
  );
}

function DimensionMatrixTable({
  rows,
  showQoq = false,
  onSelectKey,
}: {
  readonly rows: readonly GmDimBucket[];
  readonly showQoq?: boolean;
  readonly onSelectKey?: (key: string) => void;
}): ReactElement {
  return (
    <table className='w-full min-w-[820px] text-left text-xs'>
      <thead className='border-b bg-muted text-muted-foreground'>
        <tr>
          <th className='px-2.5 py-2'>维度</th>
          <th className='px-2.5 py-2 text-right'>订单数 / 行数</th>
          <th className='px-2.5 py-2 text-right'>合同不含税收入</th>
          <th className='px-2.5 py-2 text-right'>已确认不含税收入</th>
          <th className='px-2.5 py-2 text-right'>T0 预估毛利</th>
          <th className='px-2.5 py-2 text-right'>T1 风险毛利</th>
          <th className='px-2.5 py-2 text-right'>T2 实际毛利</th>
          {showQoq && <th className='px-2.5 py-2 text-right'>环比变化</th>}
        </tr>
      </thead>
      <tbody className='divide-y'>
        {rows.map((r) => (
          <tr key={r.key} className='hover:bg-muted/30'>
            <td className='px-2.5 py-2 font-medium'>
              {onSelectKey ? (
                <button
                  type='button'
                  className='text-left text-primary underline-offset-2 hover:underline'
                  onClick={() => onSelectKey(r.key)}
                >
                  {r.key}
                </button>
              ) : (
                r.key
              )}
            </td>
            <td className='px-2.5 py-2 text-right'>
              {r.orderCount} 单 / {r.lineCount} 行
            </td>
            <td className='px-2.5 py-2 text-right font-medium'>
              {fmtMoney(r.orderExclTaxAmt)}
            </td>
            <td className='px-2.5 py-2 text-right'>
              {fmtMoney(r.realizedExclTaxAmt)}
            </td>
            <td className='px-2.5 py-2 text-right text-primary'>
              {fmtPct(r.t0GmPct)}
            </td>
            <td className='px-2.5 py-2 text-right'>{fmtPct(r.t1RiskGmPct)}</td>
            <td className='px-2.5 py-2 text-right font-semibold text-emerald-600'>
              {fmtPct(r.t2ActualGmPct)}
            </td>
            {showQoq && (
              <td className='px-2.5 py-2 text-right'>
                {r.qoqDeltaPct === null || r.qoqDeltaPct === undefined ? (
                  '—'
                ) : (
                  <span
                    className={
                      r.qoqDeltaPct < 0
                        ? 'text-destructive'
                        : 'text-emerald-600'
                    }
                  >
                    {r.qoqDeltaPct > 0 ? '+' : ''}
                    {r.qoqDeltaPct}%
                  </span>
                )}
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function OrderAttributionDialog({
  orderNo,
  laborPct,
  onClose,
}: {
  readonly orderNo: string | null;
  readonly laborPct: string;
  readonly onClose: () => void;
}): ReactElement {
  return (
    <Dialog
      open={Boolean(orderNo)}
      disablePointerDismissal
      onOpenChange={(open, details) => {
        if (!open && details.reason === 'escape-key') return;
        if (!open) onClose();
      }}
    >
      {orderNo && (
        <OrderAttributionDialogBody
          key={orderNo}
          orderNo={orderNo}
          laborPct={laborPct}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function OrderAttributionDialogBody({
  orderNo,
  laborPct,
  onClose,
}: {
  readonly orderNo: string;
  readonly laborPct: string;
  readonly onClose: () => void;
}): ReactElement {
  const navigate = useNavigate();
  const [tab, setTab] = useState<'variance' | 'docs'>('variance');
  const query = useListData<GmDrilldownResponse>(
    `/gross-margin/drilldown?orderNo=${encodeURIComponent(orderNo)}&laborOverheadPct=${encodeURIComponent(laborPct || '8')}`,
    { keepPreviousData: false },
  );
  const d = query.data?.data;

  return (
    <DialogContent
      showCloseButton={false}
      className='flex h-[90vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1400px)]'
    >
      <DialogHeader className='shrink-0'>
        <div className='flex flex-wrap items-center justify-between gap-2'>
          <div>
            <DialogTitle>
              四层毛利归因下钻：{orderNo}（采购价差 vs 材料量差）
            </DialogTitle>
            <DialogDescription>
              T0 预估 {fmtPct(d?.summary.t0GmPct)} → T1 风险{' '}
              {fmtPct(d?.summary.t1RiskGmPct)} → T2 实际{' '}
              {fmtPct(d?.summary.t2ActualGmPct)}
            </DialogDescription>
          </div>
          <Button
            size='sm'
            variant='outline'
            onClick={() => {
              onClose();
              void navigate('/sync?tab=records&unit=sales_order');
            }}
          >
            <ExternalLinkIcon className='size-3.5' aria-hidden />
            前往 YS 台账查原始单据
          </Button>
        </div>
      </DialogHeader>

      {d && (
        <div className='grid gap-2 rounded-lg border bg-muted/30 p-3 text-xs sm:grid-cols-2'>
          <div>
            <div className='text-muted-foreground'>
              采购价差总额 = Σ(实际单价 − 标准单价) × 标准用量（采购部责任）
            </div>
            <div
              className={`mt-1 text-lg font-bold ${
                d.attribution.priceVarianceTotal > 0
                  ? 'text-destructive'
                  : 'text-emerald-600'
              }`}
            >
              {d.attribution.priceVarianceTotal > 0 ? '+' : ''}
              {fmtMoney(d.attribution.priceVarianceTotal)}
            </div>
          </div>
          <div>
            <div className='text-muted-foreground'>
              材料量差总额 = Σ(实际领料 − BOM标准需求) ×
              标准单价（工程/生产/仓库责任）
            </div>
            <div
              className={`mt-1 text-lg font-bold ${
                d.attribution.qtyVarianceTotal > 0
                  ? 'text-destructive'
                  : 'text-emerald-600'
              }`}
            >
              {d.attribution.qtyVarianceTotal > 0 ? '+' : ''}
              {fmtMoney(d.attribution.qtyVarianceTotal)}
            </div>
          </div>
        </div>
      )}

      <div className='flex gap-1.5 border-b pb-2'>
        <Button
          size='sm'
          variant={tab === 'variance' ? 'default' : 'ghost'}
          onClick={() => setTab('variance')}
        >
          ③ 价差 vs 量差逐料归因 ({d?.attribution.materialVariances.length ?? 0}
          )
        </Button>
        <Button
          size='sm'
          variant={tab === 'docs' ? 'default' : 'ghost'}
          onClick={() => setTab('docs')}
        >
          ④ 原始单据穿透 (采购 {d?.documents.purchaseOrders.length ?? 0} / 领料{' '}
          {d?.documents.materialOuts.length ?? 0} / 委外{' '}
          {d?.documents.subcontracts.length ?? 0})
        </Button>
      </div>

      <div className='min-h-0 flex-1 overflow-auto text-xs'>
        {query.loading ? (
          <div className='py-8 text-center text-muted-foreground'>
            正在拆解采购价差与材料量差…
          </div>
        ) : tab === 'variance' ? (
          <table className='w-full min-w-[980px] text-left text-xs'>
            <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
              <tr>
                <th className='px-2.5 py-2'>物料编码 / 名称</th>
                <th className='px-2.5 py-2 text-right'>BOM标准用量</th>
                <th className='px-2.5 py-2 text-right'>实际领料量</th>
                <th className='px-2.5 py-2 text-right'>标准单价</th>
                <th className='px-2.5 py-2 text-right'>实际单价</th>
                <th className='px-2.5 py-2 text-right'>采购价差</th>
                <th className='px-2.5 py-2 text-right'>材料量差</th>
                <th className='px-2.5 py-2'>主要责任归因</th>
                <th className='px-2.5 py-2'>关联采购单</th>
              </tr>
            </thead>
            <tbody className='divide-y'>
              {(d?.attribution.materialVariances ?? []).map((v) => (
                <tr key={v.materialCode}>
                  <td className='px-2.5 py-2'>
                    <div className='font-mono font-medium'>
                      {v.materialCode}
                    </div>
                    <div className='text-[11px] text-muted-foreground'>
                      {v.materialName}
                    </div>
                  </td>
                  <td className='px-2.5 py-2 text-right'>{v.stdQty}</td>
                  <td className='px-2.5 py-2 text-right'>{v.actualQty}</td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtMoney(v.stdUnitPrice)}
                  </td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtMoney(v.actualUnitPrice)}
                  </td>
                  <td
                    className={`px-2.5 py-2 text-right font-medium ${
                      v.priceVariance > 0
                        ? 'text-destructive'
                        : 'text-emerald-600'
                    }`}
                  >
                    {fmtMoney(v.priceVariance)}
                  </td>
                  <td
                    className={`px-2.5 py-2 text-right font-medium ${
                      v.qtyVariance > 0
                        ? 'text-destructive'
                        : 'text-emerald-600'
                    }`}
                  >
                    {fmtMoney(v.qtyVariance)}
                  </td>
                  <td className='px-2.5 py-2'>{v.ownerDept}</td>
                  <td className='px-2.5 py-2 font-mono text-[11px]'>
                    {v.poDocCode || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className='space-y-4'>
            <div>
              <div className='mb-1 font-semibold'>
                关联采购订单 ({d?.documents.purchaseOrders.length ?? 0})
              </div>
              <table className='w-full text-left text-xs'>
                <thead className='border-b bg-muted text-muted-foreground'>
                  <tr>
                    <th className='px-2 py-1.5'>采购单号</th>
                    <th className='px-2 py-1.5'>日期</th>
                    <th className='px-2 py-1.5'>供应商</th>
                    <th className='px-2 py-1.5'>物料</th>
                    <th className='px-2 py-1.5 text-right'>数量</th>
                    <th className='px-2 py-1.5 text-right'>不含税单价</th>
                  </tr>
                </thead>
                <tbody className='divide-y'>
                  {(d?.documents.purchaseOrders ?? []).map((p) => (
                    <tr key={`${p.docCode}-${p.materialCode}-${p.qty}`}>
                      <td className='px-2 py-1.5 font-mono'>{p.docCode}</td>
                      <td className='px-2 py-1.5'>{p.docDate}</td>
                      <td className='px-2 py-1.5'>{p.vendorName}</td>
                      <td className='px-2 py-1.5 font-mono'>
                        {p.materialCode}
                      </td>
                      <td className='px-2 py-1.5 text-right'>{p.qty}</td>
                      <td className='px-2 py-1.5 text-right'>
                        {fmtMoney(p.unitPriceExTax)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <div className='mb-1 font-semibold'>
                关联材料出库单 ({d?.documents.materialOuts.length ?? 0})
              </div>
              <table className='w-full text-left text-xs'>
                <thead className='border-b bg-muted text-muted-foreground'>
                  <tr>
                    <th className='px-2 py-1.5'>领料单号</th>
                    <th className='px-2 py-1.5'>日期</th>
                    <th className='px-2 py-1.5'>物料</th>
                    <th className='px-2 py-1.5 text-right'>实发数量</th>
                    <th className='px-2 py-1.5 text-right'>实际成本</th>
                  </tr>
                </thead>
                <tbody className='divide-y'>
                  {(d?.documents.materialOuts ?? []).map((m) => (
                    <tr
                      key={`${m.docCode}-${m.materialCode}-${m.qty}-${m.amount}`}
                    >
                      <td className='px-2 py-1.5 font-mono'>{m.docCode}</td>
                      <td className='px-2 py-1.5'>{m.docDate}</td>
                      <td className='px-2 py-1.5'>
                        {m.materialCode} · {m.materialName}
                      </td>
                      <td className='px-2 py-1.5 text-right'>{m.qty}</td>
                      <td className='px-2 py-1.5 text-right font-medium'>
                        {fmtMoney(m.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      <DialogFooter className='shrink-0 items-center border-t pt-3 sm:justify-between'>
        <span className='text-xs text-muted-foreground'>
          提示：正数价差/量差表示超支（侵蚀毛利），负数表示节约；核对完毕后点击右侧按钮返回。
        </span>
        <Button onClick={onClose}>确认并返回</Button>
      </DialogFooter>
    </DialogContent>
  );
}
