import {
  AlertTriangleIcon,
  ArrowUpDownIcon,
  BarChart3Icon,
  Building2Icon,
  DownloadIcon,
  ExternalLinkIcon,
  FactoryIcon,
  LandmarkIcon,
  RefreshCwIcon,
  ScaleIcon,
  ShoppingCartIcon,
  TrendingUpIcon,
} from 'lucide-react';
import { type ReactElement, useCallback, useMemo, useState } from 'react';
import { Outlet, useNavigate } from 'react-router';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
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

type AnalyticsDomainKey = 'procurement' | 'manufacturing' | 'sales' | 'finance';

interface SupplierPriceRow {
  readonly vendorCode: string;
  readonly vendorName: string;
  readonly materialCode: string;
  readonly materialName: string;
  readonly currency: string;
  readonly qty: number;
  readonly taxExcludedAmount: number;
  readonly taxIncludedAmount: number;
  readonly minPrice: number;
  readonly maxPrice: number;
  readonly latestPrice: number;
  readonly avgPrice: number;
  readonly variancePct: number;
  readonly orderCount: number;
  readonly latestDocDate: string;
}

interface SupplierPriceResponse {
  readonly data: {
    readonly sourceUnit: string;
    readonly priceMode: 'tax_included' | 'tax_excluded';
    readonly currencies: readonly string[];
    readonly kpis: {
      readonly totalGroups: number;
      readonly uniqueVendors: number;
      readonly uniqueMaterials: number;
      readonly totalQty: number;
      readonly totalTaxExcludedAmount: number;
      readonly totalTaxIncludedAmount: number;
      readonly highVarianceCount: number;
    };
    readonly page: number;
    readonly pageSize: number;
    readonly total: number;
    readonly totalPages: number;
    readonly rows: readonly SupplierPriceRow[];
  };
}

interface DrilldownResponse {
  readonly data: {
    readonly sourceUnit: string;
    readonly priceMode: 'tax_included' | 'tax_excluded';
    readonly vendorCode: string;
    readonly materialCode: string;
    readonly materialName: string;
    readonly orders: readonly {
      readonly docCode: string;
      readonly docDate: string;
      readonly projectCode: string | null;
      readonly qty: number;
      readonly taxRate: number;
      readonly currency: string;
      readonly unitPriceExTax: number;
      readonly unitPriceIncTax: number;
      readonly amountExTax: number;
      readonly amountIncTax: number;
    }[];
    readonly peerVendors: readonly {
      readonly vendorCode: string;
      readonly vendorName: string;
      readonly currency: string;
      readonly qty: number;
      readonly minPrice: number;
      readonly maxPrice: number;
      readonly latestPrice: number;
      readonly avgPrice: number;
      readonly latestDocDate: string;
      readonly orderCount: number;
      readonly isCurrentVendor: boolean;
    }[];
  };
}

const ANALYTICS_DOMAINS: readonly {
  readonly key: AnalyticsDomainKey;
  readonly label: string;
  readonly icon: typeof ShoppingCartIcon;
  readonly readyCount: number;
  readonly plannedReports: readonly {
    readonly title: string;
    readonly ysSource: string;
    readonly desc: string;
  }[];
}[] = [
  {
    key: 'procurement',
    label: '采购与供应链分析',
    icon: ShoppingCartIcon,
    readyCount: 1,
    plannedReports: [
      {
        title: '采购执行与到货及时率',
        ysSource: '采购订单 + 采购入库单',
        desc: '按供应商追踪交期偏差、分批到货进度与逾期未到料清单。',
      },
      {
        title: '呆滞库存与库龄分析',
        ysSource: '现存量 + 存货核算期间结存',
        desc: '识别超 90/180 天静止库存及专用件呆滞金额占比。',
      },
    ],
  },
  {
    key: 'manufacturing',
    label: '生产与物料供需分析',
    icon: FactoryIcon,
    readyCount: 0,
    plannedReports: [
      {
        title: '供需追溯明细表',
        ysSource: '销售订单 + 计划订单 + 生产订单 + 采购订单',
        desc: '穿透每笔销售/备货需求对应的在库、在途采购与在制工单齐套情况。',
      },
      {
        title: '生产工单齐套与委外成本分析',
        ysSource: '生产订单 + 委外订单 + 材料出库单',
        desc: '对比工单标准 BOM 用量与实际领料偏差、委外加工费波动。',
      },
    ],
  },
  {
    key: 'sales',
    label: '销售与客户盈利分析',
    icon: TrendingUpIcon,
    readyCount: 0,
    plannedReports: [
      {
        title: '客户 / 区域营收排行与回款率',
        ysSource: '销售订单 + 销售出库单 + 应收事务单',
        desc: '按客户、行业与区域统计含税/无税营收贡献及回款周期。',
      },
      {
        title: '销售订单交付达成率',
        ysSource: '销售订单 + 销售发货单',
        desc: '对比计划发货日期与实际出库进度，预警临期交付风险。',
      },
    ],
  },
  {
    key: 'finance',
    label: '财务往来与资金分析',
    icon: LandmarkIcon,
    readyCount: 0,
    plannedReports: [
      {
        title: '应收 / 应付账龄分析',
        ysSource: '应收事务单 + 应付事务单 + 收付款单',
        desc: '按 30/60/90/180 天账龄区间识别超期应收与应付资金压力。',
      },
      {
        title: '存货收发存成本波动分析',
        ysSource: '存货核算期间结存 + 采购入库 + 材料出库',
        desc: '按月监控核心元器件加权结存单价变化对毛利的影响。',
      },
    ],
  },
];

function getDefault30DayRange(): {
  readonly from: string;
  readonly to: string;
} {
  const now = new Date();
  const prev = new Date(now.getTime() - 30 * 86_400_000);
  const fmt = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  return { from: fmt(prev), to: fmt(now) };
}

function fmtMoney(n: number | null | undefined, currency = 'CNY'): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  const symbol = currency === 'USD' ? '$' : currency === 'EUR' ? '€' : '¥';
  return `${symbol}${n.toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtPrice(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  return n.toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
}

function fmtQty(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '0';
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

export default function AnalyticsHubPage(): ReactElement {
  const [activeDomain, setActiveDomain] =
    useState<AnalyticsDomainKey>('procurement');
  const [sourceUnit, setSourceUnit] = useState<
    'scm_purchase_order' | 'mfg_subcontract_order' | 'scm_purchase_in'
  >('scm_purchase_order');
  const [priceMode, setPriceMode] = useState<'tax_included' | 'tax_excluded'>(
    'tax_included',
  );
  const [datePreset, setDatePreset] = useState<
    '30d' | 'quarter' | 'year' | 'all' | 'custom'
  >('30d');
  const [dateFrom, setDateFrom] = useState(() => getDefault30DayRange().from);
  const [dateTo, setDateTo] = useState(() => getDefault30DayRange().to);
  const [currency, setCurrency] = useState('ALL');
  const [search, setSearch] = useState('');
  const [onlyHighVariance, setOnlyHighVariance] = useState(false);
  const [sortBy, setSortBy] = useState<
    | 'taxIncludedAmount'
    | 'taxExcludedAmount'
    | 'qty'
    | 'latestPrice'
    | 'avgPrice'
    | 'variancePct'
    | 'vendorCode'
    | 'materialCode'
  >('taxIncludedAmount');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [drillTarget, setDrillTarget] = useState<SupplierPriceRow | null>(null);

  const applyDatePreset = useCallback(
    (preset: '30d' | 'quarter' | 'year' | 'all') => {
      setDatePreset(preset);
      setPage(1);
      if (preset === 'all') {
        setDateFrom('');
        setDateTo('');
        return;
      }
      const now = new Date();
      const fmt = (d: Date) =>
        `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      const today = fmt(now);
      if (preset === '30d') {
        setDateFrom(fmt(new Date(now.getTime() - 30 * 86_400_000)));
        setDateTo(today);
      } else if (preset === 'quarter') {
        const qm = Math.floor(now.getMonth() / 3) * 3 + 1;
        setDateFrom(`${now.getFullYear()}-${String(qm).padStart(2, '0')}-01`);
        setDateTo(today);
      } else {
        setDateFrom(`${now.getFullYear()}-01-01`);
        setDateTo(today);
      }
    },
    [],
  );

  const queryPath = useMemo(() => {
    const params = new URLSearchParams({
      sourceUnit,
      priceMode,
      sortBy,
      sortDir,
      page: String(page),
      pageSize: String(pageSize),
    });
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (currency !== 'ALL') params.set('currency', currency);
    if (search.trim()) params.set('search', search.trim());
    if (onlyHighVariance) params.set('onlyHighVariance', 'true');
    return `/analytics/supplier-prices?${params.toString()}`;
  }, [
    sourceUnit,
    priceMode,
    sortBy,
    sortDir,
    page,
    pageSize,
    dateFrom,
    dateTo,
    currency,
    search,
    onlyHighVariance,
  ]);

  const exportUrl = useMemo(() => {
    const params = new URLSearchParams({ sourceUnit, priceMode });
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (currency !== 'ALL') params.set('currency', currency);
    if (search.trim()) params.set('search', search.trim());
    if (onlyHighVariance) params.set('onlyHighVariance', 'true');
    return `/api/analytics/supplier-prices/export?${params.toString()}`;
  }, [
    sourceUnit,
    priceMode,
    dateFrom,
    dateTo,
    currency,
    search,
    onlyHighVariance,
  ]);

  const priceQuery = useListData<SupplierPriceResponse>(queryPath, {
    keepPreviousData: true,
  });
  const payload = priceQuery.data?.data;
  const kpis = payload?.kpis;
  const rows = payload?.rows ?? [];
  const currencies = payload?.currencies ?? [];

  const toggleSort = useCallback(
    (col: typeof sortBy) => {
      setPage(1);
      if (sortBy === col) {
        setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
      } else {
        setSortBy(col);
        setSortDir('desc');
      }
    },
    [sortBy],
  );

  const activeDomainMeta =
    ANALYTICS_DOMAINS.find((d) => d.key === activeDomain) ??
    ANALYTICS_DOMAINS[0];

  return (
    <>
      <RouteChildPage>
        <PageContainer className='space-y-4'>
          <PageHeader
            eyebrow='经营可视化驾驶舱 › YonSuite 数据分析管理看板'
            title='数据分析中心'
            description='按「采购供应 / 生产供需 / 销售客户 / 业财往来」4 大领域归类管理 YonSuite 分析报表；本期已上线采购供应域第 1 张实盘报表「供应商采购价格分析」。'
            actions={
              <Button variant='outline' onClick={priceQuery.reload}>
                <RefreshCwIcon className='size-4' aria-hidden />
                刷新实时数据
              </Button>
            }
          />

          {/* YonSuite 4 大数据分析域归类导航 */}
          <div className='grid gap-2 sm:grid-cols-2 lg:grid-cols-4'>
            {ANALYTICS_DOMAINS.map((domain) => {
              const Icon = domain.icon;
              const isActive = activeDomain === domain.key;
              return (
                <button
                  key={domain.key}
                  type='button'
                  onClick={() => setActiveDomain(domain.key)}
                  className={`rounded-lg border p-3 text-left transition-colors ${
                    isActive
                      ? 'border-primary bg-primary/5'
                      : 'bg-card hover:bg-muted/30'
                  }`}
                >
                  <div className='flex items-center justify-between gap-2'>
                    <span className='flex items-center gap-1.5 text-sm font-semibold'>
                      <Icon className='size-4 text-primary' aria-hidden />
                      {domain.label}
                    </span>
                    <StatusBadge
                      tone={domain.readyCount > 0 ? 'success' : 'neutral'}
                    >
                      {domain.readyCount > 0
                        ? `已上线 ${domain.readyCount} 表`
                        : `规划 ${domain.plannedReports.length} 表`}
                    </StatusBadge>
                  </div>
                  <p className='mt-1 text-xs text-muted-foreground'>
                    {domain.key === 'procurement'
                      ? '① 供应商采购价格分析（实盘可用）'
                      : domain.plannedReports.map((r) => r.title).join(' · ')}
                  </p>
                </button>
              );
            })}
          </div>

          {activeDomain === 'procurement' ? (
            <div className='space-y-4'>
              {/* 4 张 KPI 概览卡 */}
              <div className='grid gap-3 md:grid-cols-2 lg:grid-cols-4'>
                <Card>
                  <CardHeader className='pb-2'>
                    <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                      <BarChart3Icon
                        className='size-3.5 text-primary'
                        aria-hidden
                      />
                      供应商 × 物料组合数
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-1'>
                    <div className='text-2xl font-bold'>
                      {(kpis?.totalGroups ?? 0).toLocaleString('zh-CN')} 组
                    </div>
                    <p className='text-xs text-muted-foreground'>
                      覆盖 {kpis?.uniqueVendors ?? 0} 家供应商 ·{' '}
                      {kpis?.uniqueMaterials ?? 0} 种物料
                    </p>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className='pb-2'>
                    <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                      <Building2Icon
                        className='size-3.5 text-primary'
                        aria-hidden
                      />
                      含税采购总额
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-1'>
                    <div className='text-2xl font-bold'>
                      {fmtMoney(
                        kpis?.totalTaxIncludedAmount ?? 0,
                        currency === 'ALL' ? 'CNY' : currency,
                      )}
                    </div>
                    <p className='text-xs text-muted-foreground'>
                      累计计价数量 {fmtQty(kpis?.totalQty)}
                    </p>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className='pb-2'>
                    <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                      <ScaleIcon
                        className='size-3.5 text-primary'
                        aria-hidden
                      />
                      无税采购总额
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-1'>
                    <div className='text-2xl font-bold'>
                      {fmtMoney(
                        kpis?.totalTaxExcludedAmount ?? 0,
                        currency === 'ALL' ? 'CNY' : currency,
                      )}
                    </div>
                    <p className='text-xs text-muted-foreground'>
                      当前单价取值：
                      {priceMode === 'tax_included' ? '含税' : '无税'}
                    </p>
                  </CardContent>
                </Card>

                <Card
                  className='cursor-pointer transition-colors hover:border-amber-500/60'
                  onClick={() => {
                    setOnlyHighVariance((v) => !v);
                    setPage(1);
                  }}
                >
                  <CardHeader className='pb-2'>
                    <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                      <AlertTriangleIcon
                        className='size-3.5 text-amber-600'
                        aria-hidden
                      />
                      高价差波动项（≥10%）
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-1'>
                    <div className='text-2xl font-bold text-amber-600'>
                      {kpis?.highVarianceCount ?? 0} 项
                    </div>
                    <p className='text-xs text-muted-foreground'>
                      点击一键筛选 / 取消高价差波动物料
                    </p>
                  </CardContent>
                </Card>
              </div>

              {/* 供应商采购价格分析主卡片 */}
              <Card>
                <CardHeader className='space-y-3'>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <div>
                      <CardTitle className='text-base'>
                        供应商采购价格分析
                      </CardTitle>
                      <p className='text-xs text-muted-foreground'>
                        对齐 YonSuite「供应商采购价格分析」口径，按供应商 × 物料
                        ×
                        币种汇总计价数量、无税/含税金额及最低/最高/最新/平均价，点击任意行可钻取历史明细与同料多商比价。
                      </p>
                    </div>
                    <Button
                      size='sm'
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
                      <DownloadIcon className='size-3.5' aria-hidden />
                      导出当前筛选全部 ({payload?.total ?? 0} 条 CSV)
                    </Button>
                  </div>

                  {/* 筛选条件栏 */}
                  <div className='flex flex-wrap items-center gap-2 text-xs'>
                    <label className='flex items-center gap-1'>
                      <span className='text-muted-foreground'>采购价来源</span>
                      <select
                        className='h-8 rounded-md border bg-background px-2 text-xs'
                        value={sourceUnit}
                        onChange={(e) => {
                          setSourceUnit(
                            e.target.value as
                              | 'scm_purchase_order'
                              | 'mfg_subcontract_order'
                              | 'scm_purchase_in',
                          );
                          setPage(1);
                        }}
                      >
                        <option value='scm_purchase_order'>采购订单</option>
                        <option value='mfg_subcontract_order'>委外订单</option>
                        <option value='scm_purchase_in'>采购入库单</option>
                      </select>
                    </label>

                    <label className='flex items-center gap-1'>
                      <span className='text-muted-foreground'>价格取值</span>
                      <select
                        className='h-8 rounded-md border bg-background px-2 text-xs'
                        value={priceMode}
                        onChange={(e) => {
                          setPriceMode(
                            e.target.value as 'tax_included' | 'tax_excluded',
                          );
                          setPage(1);
                        }}
                      >
                        <option value='tax_included'>含税</option>
                        <option value='tax_excluded'>无税</option>
                      </select>
                    </label>

                    <div className='flex items-center gap-1'>
                      {(
                        [
                          { key: '30d', label: '近30天' },
                          { key: 'quarter', label: '本季度' },
                          { key: 'year', label: '本年度' },
                          { key: 'all', label: '历年全部' },
                        ] as const
                      ).map((p) => (
                        <Button
                          key={p.key}
                          size='sm'
                          variant={datePreset === p.key ? 'default' : 'outline'}
                          onClick={() => applyDatePreset(p.key)}
                        >
                          {p.label}
                        </Button>
                      ))}
                    </div>

                    <Input
                      type='date'
                      className='h-8 w-36 text-xs'
                      value={dateFrom}
                      onChange={(e) => {
                        setDatePreset('custom');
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
                        setDatePreset('custom');
                        setDateTo(e.target.value);
                        setPage(1);
                      }}
                    />

                    <label className='flex items-center gap-1'>
                      <span className='text-muted-foreground'>币种</span>
                      <select
                        className='h-8 rounded-md border bg-background px-2 text-xs'
                        value={currency}
                        onChange={(e) => {
                          setCurrency(e.target.value);
                          setPage(1);
                        }}
                      >
                        <option value='ALL'>全部币种</option>
                        {currencies.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </label>

                    <Input
                      className='h-8 w-56 text-xs'
                      placeholder='搜供应商编码/名称、物料编码/名称…'
                      value={search}
                      onChange={(e) => {
                        setSearch(e.target.value);
                        setPage(1);
                      }}
                    />

                    <label className='flex items-center gap-1.5'>
                      <Checkbox
                        checked={onlyHighVariance}
                        onCheckedChange={(v) => {
                          setOnlyHighVariance(Boolean(v));
                          setPage(1);
                        }}
                      />
                      仅看波动 ≥10%
                    </label>
                  </div>
                </CardHeader>

                <CardContent className='space-y-3'>
                  <div className='max-h-[65vh] overflow-auto rounded-md border'>
                    <table className='w-full min-w-[1220px] text-left text-xs'>
                      <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                        <tr>
                          <th className='px-2.5 py-2'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('vendorCode')}
                            >
                              供应商编码
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2'>供应商名称</th>
                          <th className='px-2.5 py-2'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('materialCode')}
                            >
                              物料编码
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2'>物料名称</th>
                          <th className='px-2.5 py-2'>币种</th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('qty')}
                            >
                              计价数量
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('taxExcludedAmount')}
                            >
                              无税金额
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('taxIncludedAmount')}
                            >
                              含税金额
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            最低价(
                            {priceMode === 'tax_included' ? '含税' : '无税'})
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            最高价(
                            {priceMode === 'tax_included' ? '含税' : '无税'})
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('latestPrice')}
                            >
                              最新价
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('avgPrice')}
                            >
                              平均价
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => toggleSort('variancePct')}
                            >
                              价差波动
                              <ArrowUpDownIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-2.5 py-2 text-right'>操作</th>
                        </tr>
                      </thead>
                      <tbody className='divide-y'>
                        {priceQuery.loading && rows.length === 0 ? (
                          <tr>
                            <td
                              colSpan={14}
                              className='px-3 py-8 text-center text-muted-foreground'
                            >
                              正在聚合供应商采购价格数据…
                            </td>
                          </tr>
                        ) : rows.length === 0 ? (
                          <tr>
                            <td
                              colSpan={14}
                              className='px-3 py-8 text-center text-muted-foreground'
                            >
                              当前筛选条件下暂无采购价格数据（可尝试切换「本年度」或「历年全部」）。
                            </td>
                          </tr>
                        ) : (
                          rows.map((row) => (
                            <tr
                              key={`${row.vendorCode}-${row.materialCode}-${row.currency}`}
                              className='hover:bg-muted/30'
                            >
                              <td className='whitespace-nowrap px-2.5 py-2 font-mono font-medium'>
                                {row.vendorCode}
                              </td>
                              <td
                                className='max-w-48 truncate px-2.5 py-2'
                                title={row.vendorName}
                              >
                                {row.vendorName}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 font-mono font-medium'>
                                {row.materialCode}
                              </td>
                              <td
                                className='max-w-48 truncate px-2.5 py-2'
                                title={row.materialName}
                              >
                                {row.materialName}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2'>
                                {row.currency}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {fmtQty(row.qty)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {fmtMoney(row.taxExcludedAmount, row.currency)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right font-medium'>
                                {fmtMoney(row.taxIncludedAmount, row.currency)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {fmtPrice(row.minPrice)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {fmtPrice(row.maxPrice)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right font-semibold text-primary'>
                                {fmtPrice(row.latestPrice)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {fmtPrice(row.avgPrice)}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                {row.variancePct >= 10 ? (
                                  <StatusBadge tone='warning'>
                                    +{row.variancePct}%
                                  </StatusBadge>
                                ) : row.variancePct > 0 ? (
                                  <span className='text-muted-foreground'>
                                    +{row.variancePct}%
                                  </span>
                                ) : (
                                  <span className='text-muted-foreground'>
                                    0%
                                  </span>
                                )}
                              </td>
                              <td className='whitespace-nowrap px-2.5 py-2 text-right'>
                                <Button
                                  size='sm'
                                  variant='ghost'
                                  onClick={() => setDrillTarget(row)}
                                >
                                  比价 / 明细 ({row.orderCount})
                                </Button>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* 服务端分页 */}
                  <div className='flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground'>
                    <div>
                      共{' '}
                      <strong className='text-foreground'>
                        {payload?.total ?? 0}
                      </strong>{' '}
                      组，当前第{' '}
                      <strong className='text-foreground'>
                        {payload?.page ?? page} / {payload?.totalPages ?? 1}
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
                        disabled={page >= (payload?.totalPages ?? 1)}
                        onClick={() =>
                          setPage((p) =>
                            Math.min(payload?.totalPages ?? 1, p + 1),
                          )
                        }
                      >
                        下一页
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>

              {/* 采购供应域后续规划报表卡片 */}
              <div className='grid gap-3 md:grid-cols-2'>
                {activeDomainMeta.plannedReports.map((rep) => (
                  <Card key={rep.title} className='border-dashed bg-muted/20'>
                    <CardHeader className='pb-2'>
                      <div className='flex items-center justify-between'>
                        <CardTitle className='text-sm'>{rep.title}</CardTitle>
                        <StatusBadge tone='neutral'>规划中</StatusBadge>
                      </div>
                    </CardHeader>
                    <CardContent className='space-y-1 text-xs text-muted-foreground'>
                      <div>数据源：{rep.ysSource}</div>
                      <div>{rep.desc}</div>
                    </CardContent>
                  </Card>
                ))}
              </div>
            </div>
          ) : (
            <div className='grid gap-3 md:grid-cols-2'>
              {activeDomainMeta.plannedReports.map((rep) => (
                <Card key={rep.title} className='border-dashed'>
                  <CardHeader className='pb-2'>
                    <div className='flex items-center justify-between'>
                      <CardTitle className='text-base'>{rep.title}</CardTitle>
                      <StatusBadge tone='neutral'>待排期开发</StatusBadge>
                    </div>
                  </CardHeader>
                  <CardContent className='space-y-1.5 text-xs text-muted-foreground'>
                    <div>
                      <strong className='text-foreground'>
                        YonSuite 数据源：
                      </strong>
                      {rep.ysSource}
                    </div>
                    <div>{rep.desc}</div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          {/* 锁定宽幅钻取弹窗：历史采购订单明细 + 同物料多供应商比价 */}
          <SupplierPriceDrilldownDialog
            target={drillTarget}
            sourceUnit={sourceUnit}
            priceMode={priceMode}
            dateFrom={dateFrom}
            dateTo={dateTo}
            onClose={() => setDrillTarget(null)}
          />
        </PageContainer>
      </RouteChildPage>
      <Outlet />
    </>
  );
}

function SupplierPriceDrilldownDialog({
  target,
  sourceUnit,
  priceMode,
  dateFrom,
  dateTo,
  onClose,
}: {
  readonly target: SupplierPriceRow | null;
  readonly sourceUnit: string;
  readonly priceMode: 'tax_included' | 'tax_excluded';
  readonly dateFrom: string;
  readonly dateTo: string;
  readonly onClose: () => void;
}): ReactElement {
  return (
    <Dialog
      open={Boolean(target)}
      disablePointerDismissal
      onOpenChange={(open, details) => {
        if (!open && details.reason === 'escape-key') return;
        if (!open) onClose();
      }}
    >
      {target && (
        <SupplierPriceDrilldownBody
          key={`${target.vendorCode}-${target.materialCode}-${target.currency}`}
          target={target}
          sourceUnit={sourceUnit}
          priceMode={priceMode}
          dateFrom={dateFrom}
          dateTo={dateTo}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function SupplierPriceDrilldownBody({
  target,
  sourceUnit,
  priceMode,
  dateFrom,
  dateTo,
  onClose,
}: {
  readonly target: SupplierPriceRow;
  readonly sourceUnit: string;
  readonly priceMode: 'tax_included' | 'tax_excluded';
  readonly dateFrom: string;
  readonly dateTo: string;
  readonly onClose: () => void;
}): ReactElement {
  const navigate = useNavigate();
  const [innerTab, setInnerTab] = useState<'orders' | 'peers'>('orders');

  const path = useMemo(() => {
    const params = new URLSearchParams({
      sourceUnit,
      priceMode,
      vendorCode: target.vendorCode,
      materialCode: target.materialCode,
      currency: target.currency,
    });
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    return `/analytics/supplier-prices/drilldown?${params.toString()}`;
  }, [sourceUnit, priceMode, target, dateFrom, dateTo]);

  const query = useListData<DrilldownResponse>(path, {
    keepPreviousData: false,
  });
  const detail = query.data?.data;

  return (
    <DialogContent
      showCloseButton={false}
      className='flex h-[88vh] w-[94vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(94vw,1360px)]'
    >
      <DialogHeader className='shrink-0'>
        <div className='flex flex-wrap items-center justify-between gap-2'>
          <div>
            <DialogTitle>
              采购价格钻取与比价：{target.vendorCode} {target.vendorName} ·{' '}
              {target.materialCode} {target.materialName}
            </DialogTitle>
            <DialogDescription>
              币种：{target.currency} ｜ 最低价 {fmtPrice(target.minPrice)} ｜
              最高价 {fmtPrice(target.maxPrice)} ｜ 最新价{' '}
              {fmtPrice(target.latestPrice)} ｜ 平均价{' '}
              {fmtPrice(target.avgPrice)}
            </DialogDescription>
          </div>
          <Button
            size='sm'
            variant='outline'
            onClick={() => {
              onClose();
              void navigate(`/sync?tab=records&unit=${sourceUnit}`);
            }}
          >
            <ExternalLinkIcon className='size-3.5' aria-hidden />
            前往 YS 台账查原单
          </Button>
        </div>
      </DialogHeader>

      <div className='flex gap-1.5 border-b pb-2'>
        <Button
          size='sm'
          variant={innerTab === 'orders' ? 'default' : 'ghost'}
          onClick={() => setInnerTab('orders')}
        >
          ① 历史采购订单明细 ({detail?.orders.length ?? target.orderCount})
        </Button>
        <Button
          size='sm'
          variant={innerTab === 'peers' ? 'default' : 'ghost'}
          onClick={() => setInnerTab('peers')}
        >
          ② 同物料多供应商比价 ({detail?.peerVendors.length ?? '…'})
        </Button>
      </div>

      <div className='min-h-0 flex-1 overflow-auto text-xs'>
        {query.loading ? (
          <div className='py-8 text-center text-muted-foreground'>
            正在加载历史单据与比价明细…
          </div>
        ) : innerTab === 'orders' ? (
          <table className='w-full min-w-[900px] text-left text-xs'>
            <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
              <tr>
                <th className='px-2.5 py-2'>采购单号</th>
                <th className='px-2.5 py-2'>单据日期</th>
                <th className='px-2.5 py-2'>项目编码</th>
                <th className='px-2.5 py-2 text-right'>计价数量</th>
                <th className='px-2.5 py-2 text-right'>税率(%)</th>
                <th className='px-2.5 py-2 text-right'>无税单价</th>
                <th className='px-2.5 py-2 text-right'>含税单价</th>
                <th className='px-2.5 py-2 text-right'>无税金额</th>
                <th className='px-2.5 py-2 text-right'>含税金额</th>
              </tr>
            </thead>
            <tbody className='divide-y'>
              {(detail?.orders ?? []).map((o) => (
                <tr
                  key={`${o.docCode}-${o.docDate}-${o.qty}-${o.unitPriceIncTax}`}
                >
                  <td className='px-2.5 py-2 font-mono font-medium'>
                    {o.docCode}
                  </td>
                  <td className='px-2.5 py-2'>{o.docDate}</td>
                  <td className='px-2.5 py-2'>{o.projectCode || '—'}</td>
                  <td className='px-2.5 py-2 text-right'>{fmtQty(o.qty)}</td>
                  <td className='px-2.5 py-2 text-right'>{o.taxRate}%</td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtPrice(o.unitPriceExTax)}
                  </td>
                  <td className='px-2.5 py-2 text-right font-medium text-primary'>
                    {fmtPrice(o.unitPriceIncTax)}
                  </td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtMoney(o.amountExTax, o.currency)}
                  </td>
                  <td className='px-2.5 py-2 text-right font-medium'>
                    {fmtMoney(o.amountIncTax, o.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table className='w-full min-w-[900px] text-left text-xs'>
            <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
              <tr>
                <th className='px-2.5 py-2'>供应商编码</th>
                <th className='px-2.5 py-2'>供应商名称</th>
                <th className='px-2.5 py-2'>币种</th>
                <th className='px-2.5 py-2 text-right'>累计数量</th>
                <th className='px-2.5 py-2 text-right'>最低价</th>
                <th className='px-2.5 py-2 text-right'>最高价</th>
                <th className='px-2.5 py-2 text-right'>最新价</th>
                <th className='px-2.5 py-2 text-right'>加权平均价</th>
                <th className='px-2.5 py-2'>最新日期</th>
              </tr>
            </thead>
            <tbody className='divide-y'>
              {(detail?.peerVendors ?? []).map((p, idx) => (
                <tr
                  key={`${p.vendorCode}-${p.currency}`}
                  className={p.isCurrentVendor ? 'bg-primary/5' : ''}
                >
                  <td className='px-2.5 py-2 font-mono font-medium'>
                    {p.vendorCode}
                    {idx === 0 && (
                      <span className='ml-1.5'>
                        <StatusBadge tone='success'>最低均价</StatusBadge>
                      </span>
                    )}
                    {p.isCurrentVendor && (
                      <span className='ml-1.5'>
                        <StatusBadge tone='info'>当前</StatusBadge>
                      </span>
                    )}
                  </td>
                  <td className='px-2.5 py-2'>{p.vendorName}</td>
                  <td className='px-2.5 py-2'>{p.currency}</td>
                  <td className='px-2.5 py-2 text-right'>{fmtQty(p.qty)}</td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtPrice(p.minPrice)}
                  </td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtPrice(p.maxPrice)}
                  </td>
                  <td className='px-2.5 py-2 text-right'>
                    {fmtPrice(p.latestPrice)}
                  </td>
                  <td className='px-2.5 py-2 text-right font-semibold text-primary'>
                    {fmtPrice(p.avgPrice)}
                  </td>
                  <td className='px-2.5 py-2'>{p.latestDocDate}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <DialogFooter className='shrink-0 items-center border-t pt-3 sm:justify-between'>
        <span className='text-xs text-muted-foreground'>
          提示：同物料多供应商比价按加权平均价升序排列，核对完毕请点击右侧按钮返回。
        </span>
        <Button onClick={onClose}>确认并返回</Button>
      </DialogFooter>
    </DialogContent>
  );
}
