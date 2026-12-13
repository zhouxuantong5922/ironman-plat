import { useApiClient, useToaster } from '@nocobase/app-client';
import {
  AlertTriangleIcon,
  ArchiveIcon,
  ArchiveRestoreIcon,
  BookOpenIcon,
  CalculatorIcon,
  CalendarIcon,
  DatabaseIcon,
  DownloadIcon,
  GitCompareIcon,
  HelpCircleIcon,
  LayersIcon,
  LockIcon,
  PlayIcon,
  PlusIcon,
  RefreshCwIcon,
  Settings2Icon,
  SparklesIcon,
  Trash2Icon,
  TrendingUpIcon,
  UnlockIcon,
  UsersIcon,
} from 'lucide-react';
import { type ReactElement, useCallback, useMemo, useState } from 'react';
import { Outlet } from 'react-router';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
import { PendingButton } from '#components/pending-button';
import { RouteChildPage } from '#components/route-child-page';
import { StatusBadge } from '#components/status-badge';
import { Button } from '#components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '#components/ui/card';
import { Checkbox } from '#components/ui/checkbox';
import { Input } from '#components/ui/input';
import { useListData } from '#hooks/use-list-data';
import {
  MrpDemandSourceDialog,
  type MrpDemandSourceEntry,
  type MrpDemandSourceTarget,
  MrpFormulaGuideDialog,
  ProjectFormulaAuditDialog,
} from './formula-guide-dialog.js';
import {
  type FormulaAuditTarget,
  ROLE_PERSPECTIVES,
  type RolePerspectiveKey,
} from './perspectives.js';

// ==================== Types ====================

type ProjectLifecycleStatus =
  'quoting' | 'in_progress' | 'delivered' | 'obsolete' | 'unassigned';

interface ProjectMarginRow {
  readonly targetKey: string;
  readonly projectCode: string | null;
  readonly projectName: string | null;
  readonly inMasterProject: boolean;
  readonly hasSalesOrder: boolean;
  readonly hasBom: boolean;
  readonly isObsolete: boolean;
  readonly isArchived: boolean;
  readonly archiveNote: string | null;
  readonly bomLineCount: number;
  readonly salesOrderCodes: readonly string[];
  readonly customerName: string;
  readonly projectStatus: ProjectLifecycleStatus;
  readonly projectStatusLabel: string;
  readonly earliestOrderDate: string | null;
  readonly latestOrderDate: string | null;
  readonly deliveryProgressPct: number;
  readonly orderLineCount: number;
  readonly revenueExTax: number;
  readonly stage1EstCost: number;
  readonly stage1MarginPct: number | null;
  readonly stage1Source: 'bom' | 'order_cost' | 'po_fallback';
  readonly stage2BookCost: number;
  readonly stage2BookMarginPct: number | null;
  readonly stage2ObsolescenceCost: number;
  readonly stage2RiskCost: number;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3ActualMaterialCost: number;
  readonly stage3SubcontractCost: number;
  readonly stage3TotalCost: number;
  readonly stage3ActualMarginPct: number | null;
  readonly varianceVsStage1Pct: number | null;
  readonly belowRedline: boolean;
  readonly warningTags: readonly string[];
  readonly formulaTrace: FormulaAuditTarget['formulaTrace'];
}

interface StatusSummaryItem {
  readonly status: ProjectLifecycleStatus;
  readonly label: string;
  readonly count: number;
  readonly withoutBomCount: number;
  readonly revenueExTax: number;
  readonly avgStage1MarginPct: number | null;
  readonly avgStage2RiskMarginPct: number | null;
  readonly avgStage3ActualMarginPct: number | null;
  readonly belowRedlineCount: number;
}

interface TimeSeriesItem {
  readonly period: string;
  readonly count: number;
  readonly revenueExTax: number;
  readonly stage1Cost: number;
  readonly stage1MarginPct: number | null;
  readonly stage2RiskCost: number;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3Cost: number;
  readonly stage3MarginPct: number | null;
  readonly obsolescenceRisk: number;
  readonly belowRedlineCount: number;
}

interface RecentRunSummary {
  readonly id: string;
  readonly runCode: string;
  readonly title: string;
  readonly demandScope: string;
  readonly targetCode: string | null;
  readonly shortageItemsCount: number;
  readonly totalPurchaseAmount: number;
  readonly totalObsolescenceCost: number;
  readonly stage1MarginPct: number | null;
  readonly stage2BookMarginPct: number | null;
  readonly stage2RiskMarginPct: number | null;
  readonly stage3ActualMarginPct: number | null;
  readonly createdAt: string;
}

interface BomRelationRow {
  readonly id: string;
  readonly source: 'ys_bom' | 'engineering_snapshot';
  readonly projectCode: string | null;
  readonly parentCode: string;
  readonly parentName: string;
  readonly componentCode: string;
  readonly componentName: string;
  readonly unitQty: number;
  readonly scrapRate: number;
  readonly isVirtual: boolean;
  readonly versionOrStatus: string;
}

interface MrpOverviewEnvelope {
  readonly data: {
    readonly cacheMeta: {
      readonly lastComputedAt: string | null;
      readonly refreshing: boolean;
      readonly lastRefreshDurationMs: number;
      readonly totalMasterProjects: number;
      readonly masterProjectsWithoutBom: number;
      readonly obsoleteProjectsCount: number;
      readonly archivedCount: number;
    };
    readonly availableYears: readonly string[];
    readonly kpis: {
      readonly totalProjectsAndOrders: number;
      readonly belowRedlineCount: number;
      readonly totalRevenueExTax: number;
      readonly avgStage1MarginPct: number | null;
      readonly avgStage2RiskMarginPct: number | null;
      readonly avgStage3ActualMarginPct: number | null;
      readonly totalObsolescenceRisk: number;
      readonly bomCoverageParents: number;
      readonly activeReservationCount: number;
      readonly policyCount: number;
    };
    readonly marginRedlinePct: number;
    readonly laborOverheadPct: number;
    readonly timeBucket: 'month' | 'quarter' | 'year';
    readonly statusSummary: readonly StatusSummaryItem[];
    readonly timeSeries: readonly TimeSeriesItem[];
    readonly page: number;
    readonly pageSize: number;
    readonly totalPages: number;
    readonly rows: readonly ProjectMarginRow[];
    readonly totalMatched: number;
    readonly recentRuns: readonly RecentRunSummary[];
  };
}

interface PurchaseSuggestionItem {
  readonly materialCode: string;
  readonly materialName: string;
  readonly level: number;
  readonly sourceParents: readonly string[];
  readonly demandSources?: readonly MrpDemandSourceEntry[];
  readonly totalDemandSourceCount?: number;
  readonly grossRequirement: number;
  readonly currentStock: number;
  readonly availableStock: number;
  readonly otherReservedQty: number;
  readonly effectiveAvailable: number;
  readonly scheduledPoQty: number;
  readonly scheduledMoQty: number;
  readonly safetyStock: number;
  readonly netRequirement: number;
  readonly moq: number;
  readonly mpq: number;
  readonly suggestedPurchaseQty: number;
  readonly excessQty: number;
  readonly isDedicated: boolean;
  readonly stockUnitPrice: number;
  readonly purchaseUnitPrice: number;
  readonly lockedStockQty: number;
  readonly lockedStockCost: number;
  readonly purchaseCost: number;
  readonly obsolescenceRiskCost: number;
  readonly leadTimeDays: number;
  readonly ysPlanOrderQty: number;
  readonly duplicateOrderRisk: boolean;
}

interface RunDetailData {
  readonly run: RecentRunSummary & {
    readonly marginRedlinePct: number;
    readonly laborOverheadPct: number;
    readonly freightAmount: number;
    readonly totalDemandLines: number;
  };
  readonly summary: Record<string, unknown>;
  readonly marginBreakdown: {
    readonly stage1?: {
      readonly revenueExTax: number;
      readonly materialCost: number;
      readonly totalCost: number;
      readonly marginPct: number | null;
    };
    readonly stage2?: {
      readonly lockedStockCost: number;
      readonly netPurchaseCost: number;
      readonly obsolescenceRiskCost: number;
      readonly bookTotalCost: number;
      readonly bookMarginPct: number | null;
      readonly riskTotalCost: number;
      readonly riskMarginPct: number | null;
    };
    readonly stage3?: {
      readonly actualMaterialCost: number;
      readonly actualSubcontractCost: number;
      readonly totalCost: number;
      readonly marginPct: number | null;
    };
  };
  readonly purchaseSuggestions: readonly PurchaseSuggestionItem[];
}

interface PolicyRow {
  readonly id: string;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly isDedicated: boolean;
  readonly moq: number;
  readonly mpq: number;
  readonly safetyStock: number;
  readonly leadTimeDays: number;
  readonly defaultUnitPrice: number;
  readonly obsolescenceRate: number;
  readonly notes: string | null;
  readonly updatedAt: string;
}

interface ReservationRow {
  readonly id: string;
  readonly reservationCode: string;
  readonly projectCode: string | null;
  readonly salesOrderCode: string | null;
  readonly materialCode: string;
  readonly materialName: string | null;
  readonly reservedQty: number;
  readonly priority: number;
  readonly status: 'active' | 'released';
  readonly notes: string | null;
  readonly createdAt: string;
}

interface BomSnapshotRow {
  readonly id: string;
  readonly snapshotCode: string;
  readonly projectCode: string | null;
  readonly salesOrderCode: string | null;
  readonly parentMaterialCode: string;
  readonly parentMaterialName: string | null;
  readonly versionLabel: string;
  readonly sourceType: string;
  readonly lineCount: number;
  readonly totalEstimatedCost: number;
  readonly notes: string | null;
  readonly createdAt: string;
}

interface BomDiffResult {
  readonly fromSnapshot: {
    readonly snapshotCode: string;
    readonly versionLabel: string;
    readonly totalEstimatedCost: number;
  };
  readonly toSnapshot: {
    readonly snapshotCode: string;
    readonly versionLabel: string;
    readonly totalEstimatedCost: number;
  };
  readonly totalCostDelta: number;
  readonly marginImpactPct: number | null;
  readonly addedCount: number;
  readonly removedCount: number;
  readonly changedCount: number;
  readonly items: readonly {
    readonly componentCode: string;
    readonly componentName: string;
    readonly changeType: 'added' | 'removed' | 'changed' | 'unchanged';
    readonly fromQty: number;
    readonly toQty: number;
    readonly qtyDelta: number;
    readonly unitPrice: number;
    readonly costDelta: number;
  }[];
}

type MrpTabKey = 'margins' | 'simulate' | 'bom' | 'policies' | 'reservations';

// ==================== Formatting Helpers ====================

function fmtMoney(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  return `¥${n.toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`;
}

function fmtPct(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—';
  return `${n.toFixed(2)}%`;
}

function fmtNum(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '0';
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 4 });
}

function triggerDownloadUrl(url: string) {
  const link = document.createElement('a');
  link.href = url;
  link.download = '';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}

function getDefaultYearDates(): { readonly from: string; readonly to: string } {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return {
    from: `${now.getFullYear()}-01-01`,
    to: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`,
  };
}

// ==================== Main Page ====================

export default function MrpMarginCenterPage(): ReactElement {
  const api = useApiClient();
  const toaster = useToaster();
  const notifySuccess = useCallback(
    (title: string) => toaster.show({ type: 'success', title }),
    [toaster],
  );
  const notifyError = useCallback(
    (title: string) => toaster.show({ type: 'error', title }),
    [toaster],
  );

  const [activeTab, setActiveTab] = useState<MrpTabKey>('margins');
  const [roleView, setRoleView] = useState<RolePerspectiveKey>('executive');
  const [formulaGuideOpen, setFormulaGuideOpen] = useState(false);
  const [auditRow, setAuditRow] = useState<FormulaAuditTarget | null>(null);
  const [redlinePct, setRedlinePct] = useState('18');
  const [overheadPct, setOverheadPct] = useState('8');
  const [marginSearch, setMarginSearch] = useState('');
  const [onlyBelowRedline, setOnlyBelowRedline] = useState(false);
  const [projectStatusFilter, setProjectStatusFilter] = useState<
    'all' | ProjectLifecycleStatus
  >('all');
  const [includeObsolete, setIncludeObsolete] = useState(false);
  const [bomFilter, setBomFilter] = useState<
    'all' | 'with_bom' | 'without_bom'
  >('all');
  const [archiveFilter, setArchiveFilter] = useState<
    'active' | 'all' | 'archived'
  >('active');
  const [dateFrom, setDateFrom] = useState(() => getDefaultYearDates().from);
  const [dateTo, setDateTo] = useState(() => getDefaultYearDates().to);
  const [datePreset, setDatePreset] = useState<
    'all' | 'this_month' | 'last_90d' | 'this_quarter' | 'this_year' | 'custom'
  >('this_year');
  const [customYearInput, setCustomYearInput] = useState('');
  const [timeBucket, setTimeBucket] = useState<'month' | 'quarter' | 'year'>(
    'month',
  );
  const [showTimeSeries, setShowTimeSeries] = useState(false);
  const [marginPage, setMarginPage] = useState(1);
  const [marginPageSize, setMarginPageSize] = useState(50);
  const [cacheRefreshing, setCacheRefreshing] = useState(false);
  const [batchArchiving, setBatchArchiving] = useState(false);

  // 母子件关联检索状态
  const [bomRelSearch, setBomRelSearch] = useState('');
  const [bomRelPage, setBomRelPage] = useState(1);

  const applyDatePreset = useCallback(
    (
      preset:
        | 'all'
        | 'this_month'
        | 'last_90d'
        | 'this_quarter'
        | 'this_year'
        | 'custom',
    ) => {
      setDatePreset(preset);
      setMarginPage(1);
      if (preset === 'custom') return;
      if (preset === 'all') {
        setDateFrom('');
        setDateTo('');
        return;
      }
      const now = new Date();
      const pad = (n: number) => String(n).padStart(2, '0');
      const toYmd = (d: Date) =>
        `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
      const today = toYmd(now);
      if (preset === 'this_month') {
        setDateFrom(`${now.getFullYear()}-${pad(now.getMonth() + 1)}-01`);
        setDateTo(today);
      } else if (preset === 'last_90d') {
        const d90 = new Date(now.getTime() - 90 * 86_400_000);
        setDateFrom(toYmd(d90));
        setDateTo(today);
      } else if (preset === 'this_quarter') {
        const qStartMonth = Math.floor(now.getMonth() / 3) * 3 + 1;
        setDateFrom(`${now.getFullYear()}-${pad(qStartMonth)}-01`);
        setDateTo(today);
      } else if (preset === 'this_year') {
        setDateFrom(`${now.getFullYear()}-01-01`);
        setDateTo(today);
      }
    },
    [],
  );

  // Simulation state
  const [simScope, setSimScope] = useState<
    'project' | 'sales_order' | 'forecast' | 'all_open'
  >('all_open');
  const [simTargetCode, setSimTargetCode] = useState('');
  const [simSnapshotId, setSimSnapshotId] = useState('');
  const [simFreight, setSimFreight] = useState('0');
  const [simRunning, setSimRunning] = useState(false);
  const [simRunningLabel, setSimRunningLabel] = useState('');
  const [activeRunDetail, setActiveRunDetail] = useState<RunDetailData | null>(
    null,
  );
  const [demandSourceTarget, setDemandSourceTarget] =
    useState<MrpDemandSourceTarget | null>(null);
  const [onlyShortages, setOnlyShortages] = useState(true);

  // BOM snapshot state
  const [bomParentCode, setBomParentCode] = useState('');
  const [bomParentName, setBomParentName] = useState('');
  const [bomProjectCode, setBomProjectCode] = useState('');
  const [bomVersionLabel, setBomVersionLabel] = useState('V1.0');
  const [bomCsvText, setBomCsvText] = useState(
    '0408054,法兰密封垫,2,2,18.5\n0503391,电磁释放阀,1,0,420\n0704303,专用压力传感器,1,0,680',
  );
  const [bomSaving, setBomSaving] = useState(false);
  const [diffFromId, setDiffFromId] = useState('');
  const [diffToId, setDiffToId] = useState('');
  const [diffRefRev, setDiffRefRev] = useState('50000');
  const [diffResult, setDiffResult] = useState<BomDiffResult | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);

  // Policy state
  const [polCode, setPolCode] = useState('');
  const [polName, setPolName] = useState('');
  const [polDedicated, setPolDedicated] = useState(true);
  const [polMoq, setPolMoq] = useState('5');
  const [polMpq, setPolMpq] = useState('1');
  const [polSafety, setPolSafety] = useState('0');
  const polLeadTime = '14';
  const [polPrice, setPolPrice] = useState('0');
  const polObsRate = '1';
  const [polSaving, setPolSaving] = useState(false);
  const [polInferring, setPolInferring] = useState(false);

  // Reservation state
  const [resProject, setResProject] = useState('');
  const [resOrder, setResOrder] = useState('');
  const [resMatCode, setResMatCode] = useState('');
  const [resMatName, setResMatName] = useState('');
  const [resQty, setResQty] = useState('10');
  const [resPriority, setResPriority] = useState('10');
  const [resSaving, setResSaving] = useState(false);

  const overviewQuery = useMemo(() => {
    const params = new URLSearchParams();
    if (redlinePct) params.set('marginRedlinePct', redlinePct);
    if (overheadPct) params.set('laborOverheadPct', overheadPct);
    if (marginSearch.trim()) params.set('search', marginSearch.trim());
    if (onlyBelowRedline) params.set('onlyBelowRedline', 'true');
    if (projectStatusFilter !== 'all')
      params.set('projectStatus', projectStatusFilter);
    if (includeObsolete) params.set('includeObsolete', 'true');
    if (bomFilter !== 'all') params.set('bomFilter', bomFilter);
    params.set('archiveFilter', archiveFilter);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    params.set('timeBucket', timeBucket);
    params.set('page', String(marginPage));
    params.set('pageSize', String(marginPageSize));
    return `/mrp/overview?${params.toString()}`;
  }, [
    redlinePct,
    overheadPct,
    marginSearch,
    onlyBelowRedline,
    projectStatusFilter,
    includeObsolete,
    bomFilter,
    archiveFilter,
    dateFrom,
    dateTo,
    timeBucket,
    marginPage,
    marginPageSize,
  ]);

  const bomRelationsPath = useMemo(() => {
    const params = new URLSearchParams({
      page: String(bomRelPage),
      pageSize: '30',
    });
    if (bomRelSearch.trim()) params.set('search', bomRelSearch.trim());
    return `/mrp/bom-relations?${params.toString()}`;
  }, [bomRelPage, bomRelSearch]);

  const overview = useListData<MrpOverviewEnvelope>(overviewQuery, {
    keepPreviousData: true,
  });
  const policiesQuery = useListData<{ readonly data: readonly PolicyRow[] }>(
    '/mrp/policies',
    { keepPreviousData: true },
  );
  const reservationsQuery = useListData<{
    readonly data: readonly ReservationRow[];
  }>('/mrp/reservations', { keepPreviousData: true });
  const snapshotsQuery = useListData<{
    readonly data: readonly BomSnapshotRow[];
  }>('/mrp/bom-snapshots', { keepPreviousData: true });
  const bomRelationsQuery = useListData<{
    readonly data: {
      readonly page: number;
      readonly pageSize: number;
      readonly totalPages: number;
      readonly total: number;
      readonly rows: readonly BomRelationRow[];
    };
  }>(bomRelationsPath, { keepPreviousData: true });

  const cacheMeta = overview.data?.data.cacheMeta;
  const rawAvailableYears = overview.data?.data.availableYears;
  const kpis = overview.data?.data.kpis;
  const currentYear = useMemo(
    () => Number.parseInt(getDefaultYearDates().from.slice(0, 4), 10),
    [],
  );
  const prevYear = currentYear - 1;
  const earliestYear = useMemo(() => {
    const numericYears = (rawAvailableYears ?? [])
      .map((y) => Number.parseInt(y, 10))
      .filter((n) => Number.isFinite(n) && n >= 2000 && n <= currentYear);
    return numericYears.length > 0 ? Math.min(...numericYears) : prevYear;
  }, [rawAvailableYears, currentYear, prevYear]);
  const activeSummaryScope = useMemo<
    'all' | 'current' | 'prev' | 'custom'
  >(() => {
    if (!dateFrom && !dateTo) return 'all';
    if (
      dateFrom === `${currentYear}-01-01` &&
      (dateTo === `${currentYear}-12-31` ||
        dateTo.startsWith(`${currentYear}-`))
    ) {
      return 'current';
    }
    if (dateFrom === `${prevYear}-01-01` && dateTo === `${prevYear}-12-31`) {
      return 'prev';
    }
    return 'custom';
  }, [dateFrom, dateTo, currentYear, prevYear]);
  const handleApplyCustomYear = useCallback(() => {
    const raw = customYearInput.trim();
    if (!raw) {
      applyDatePreset('all');
      return;
    }
    const singleMatch = /^(\d{4})$/.exec(raw);
    if (singleMatch) {
      const y = Number.parseInt(singleMatch[1], 10);
      if (y < 2000 || y > 2100) {
        notifyError('请输入有效年份（2000–2100）');
        return;
      }
      setDatePreset(y === currentYear ? 'this_year' : 'custom');
      setDateFrom(`${y}-01-01`);
      setDateTo(`${y}-12-31`);
      setMarginPage(1);
      return;
    }
    const rangeMatch = /^(\d{4})\s*[-~至]\s*(\d{4})$/.exec(raw);
    if (rangeMatch) {
      const y1 = Number.parseInt(rangeMatch[1], 10);
      const y2 = Number.parseInt(rangeMatch[2], 10);
      if (y1 < 2000 || y1 > 2100 || y2 < 2000 || y2 > 2100) {
        notifyError('请输入有效年份区间（2000–2100）');
        return;
      }
      const startY = Math.min(y1, y2);
      const endY = Math.max(y1, y2);
      setDatePreset('custom');
      setDateFrom(`${startY}-01-01`);
      setDateTo(`${endY}-12-31`);
      setMarginPage(1);
      return;
    }
    notifyError('请输入 4 位年份（如 2024）或年份区间（如 2024-2025）');
  }, [applyDatePreset, currentYear, customYearInput, notifyError]);
  const statusSummary = overview.data?.data.statusSummary ?? [];
  const timeSeries = overview.data?.data.timeSeries ?? [];
  const marginRows = overview.data?.data.rows ?? [];
  const totalMatchedMargins = overview.data?.data.totalMatched ?? 0;
  const currentMarginPage = overview.data?.data.page ?? marginPage;
  const totalMarginPages = overview.data?.data.totalPages ?? 1;
  const bomRelData = bomRelationsQuery.data?.data;
  const activeRoleConfig =
    ROLE_PERSPECTIVES.find((r) => r.key === roleView) ?? ROLE_PERSPECTIVES[0];
  const recentRuns = overview.data?.data.recentRuns ?? [];
  const policies = policiesQuery.data?.data ?? [];
  const reservations = reservationsQuery.data?.data ?? [];
  const snapshots = snapshotsQuery.data?.data ?? [];

  const handleRunSimulation = useCallback(
    async (overrides?: {
      scope?: 'project' | 'sales_order' | 'forecast' | 'all_open';
      targetCode?: string;
      snapshotId?: string;
    }) => {
      const scope = overrides?.scope ?? simScope;
      const target = overrides?.targetCode ?? simTargetCode.trim();
      const snapshotId = overrides?.snapshotId ?? simSnapshotId;
      setSimRunning(true);
      setSimRunningLabel(
        scope === 'all_open'
          ? '全局 MRP（全部有效项目 + 备货需求）'
          : target || (scope === 'forecast' ? '备货独立需求' : '所选范围'),
      );
      try {
        const resp = await api.request<{ readonly data: RunDetailData }>({
          path: '/mrp/simulate',
          method: 'POST',
          json: {
            demandScope: scope,
            targetCode: target || undefined,
            bomSnapshotId: snapshotId || undefined,
            marginRedlinePct: Number(redlinePct) || 18,
            laborOverheadPct: Number(overheadPct) || 8,
            freightAmount: Number(simFreight) || 0,
          },
        });
        setActiveRunDetail(resp.data);
        setActiveTab('simulate');
        overview.reload();
        notifySuccess(
          `MRP 模拟完成（${resp.data.run.runCode}）：检出 ${resp.data.run.shortageItemsCount} 项需采购物料`,
        );
      } catch (err) {
        notifyError(err instanceof Error ? err.message : 'MRP 模拟执行失败');
      } finally {
        setSimRunning(false);
        setSimRunningLabel('');
      }
    },
    [
      api,
      notifyError,
      notifySuccess,
      overheadPct,
      overview,
      redlinePct,
      simFreight,
      simScope,
      simSnapshotId,
      simTargetCode,
    ],
  );

  const handleLoadRunDetail = useCallback(
    async (runId: string) => {
      try {
        const resp = await api.request<{ readonly data: RunDetailData }>({
          path: `/mrp/runs/${encodeURIComponent(runId)}`,
          method: 'GET',
        });
        setActiveRunDetail(resp.data);
      } catch (err) {
        notifyError(err instanceof Error ? err.message : '加载模拟批次失败');
      }
    },
    [api, notifyError],
  );

  const handleImportBomSnapshot = useCallback(async () => {
    if (!bomParentCode.trim()) {
      notifyError('请填写母件物料编码');
      return;
    }
    const lines = bomCsvText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .map((line) => {
        const parts = line.split(/[,\t]/).map((p) => p.trim());
        return {
          componentCode: parts[0] || '',
          componentName: parts[1] || parts[0] || '',
          unitQty: Number(parts[2]) || 1,
          scrapRate: Number(parts[3]) || 0,
          unitPrice: Number(parts[4]) || 0,
        };
      })
      .filter((l) => l.componentCode);
    if (lines.length === 0) {
      notifyError(
        '请至少输入 1 行子件明细（格式：子件编码,子件名称,单耗,损耗率%,单价）',
      );
      return;
    }
    setBomSaving(true);
    try {
      await api.request({
        path: '/mrp/bom-snapshots',
        method: 'POST',
        json: {
          parentMaterialCode: bomParentCode.trim(),
          parentMaterialName: bomParentName.trim() || undefined,
          projectCode: bomProjectCode.trim() || undefined,
          versionLabel: bomVersionLabel.trim() || 'V1.0',
          sourceType: 'engineering_import',
          lines,
        },
      });
      notifySuccess(
        `已保存 BOM 快照 ${bomParentCode.trim()} (${bomVersionLabel})`,
      );
      snapshotsQuery.reload();
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '保存 BOM 快照失败');
    } finally {
      setBomSaving(false);
    }
  }, [
    api,
    bomCsvText,
    bomParentCode,
    bomParentName,
    bomProjectCode,
    bomVersionLabel,
    notifyError,
    notifySuccess,
    overview,
    snapshotsQuery,
  ]);

  const handleCompareSnapshots = useCallback(async () => {
    if (!diffFromId || !diffToId) {
      notifyError('请先选择要对比的基准版本与新版本');
      return;
    }
    setDiffLoading(true);
    try {
      const params = new URLSearchParams({
        fromId: diffFromId,
        toId: diffToId,
        referenceRevenueExTax: diffRefRev || '0',
      });
      const resp = await api.request<{ readonly data: BomDiffResult }>({
        path: `/mrp/bom-snapshots/diff?${params.toString()}`,
        method: 'GET',
      });
      setDiffResult(resp.data);
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '版本对比失败');
    } finally {
      setDiffLoading(false);
    }
  }, [api, diffFromId, diffRefRev, diffToId, notifyError]);

  const handleSavePolicy = useCallback(async () => {
    if (!polCode.trim()) {
      notifyError('请填写物料编码');
      return;
    }
    setPolSaving(true);
    try {
      await api.request({
        path: '/mrp/policies',
        method: 'POST',
        json: {
          materialCode: polCode.trim(),
          materialName: polName.trim() || undefined,
          isDedicated: polDedicated,
          moq: Number(polMoq) || 1,
          mpq: Number(polMpq) || 1,
          safetyStock: Number(polSafety) || 0,
          leadTimeDays: Number(polLeadTime) || 7,
          defaultUnitPrice: Number(polPrice) || 0,
          obsolescenceRate: Number(polObsRate) || 1,
        },
      });
      notifySuccess(`已保存物料 ${polCode.trim()} MRP 策略`);
      setPolCode('');
      setPolName('');
      policiesQuery.reload();
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '保存策略失败');
    } finally {
      setPolSaving(false);
    }
  }, [
    api,
    notifyError,
    notifySuccess,
    overview,
    polCode,
    polDedicated,
    polLeadTime,
    polMoq,
    polMpq,
    polName,
    polObsRate,
    polPrice,
    polSafety,
    policiesQuery,
  ]);

  const handleInferPolicies = useCallback(async () => {
    setPolInferring(true);
    try {
      const resp = await api.request<{
        readonly data: {
          readonly scanned: number;
          readonly createdCount: number;
          readonly updatedCount: number;
        };
      }>({
        path: '/mrp/policies/infer',
        method: 'POST',
        json: {},
      });
      notifySuccess(
        `已扫描 ${resp.data.scanned} 个采购物料：新增 ${resp.data.createdCount} 条、补全单价 ${resp.data.updatedCount} 条`,
      );
      policiesQuery.reload();
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '自动推断失败');
    } finally {
      setPolInferring(false);
    }
  }, [api, notifyError, notifySuccess, overview, policiesQuery]);

  const handleDeletePolicy = useCallback(
    async (id: string) => {
      try {
        await api.request({
          path: `/mrp/policies/${encodeURIComponent(id)}`,
          method: 'DELETE',
        });
        notifySuccess('已删除该物料策略');
        policiesQuery.reload();
      } catch (err) {
        notifyError(err instanceof Error ? err.message : '删除失败');
      }
    },
    [api, notifyError, notifySuccess, policiesQuery],
  );

  const handleCreateReservation = useCallback(async () => {
    if (!resMatCode.trim() || !(Number(resQty) > 0)) {
      notifyError('请填写物料编码与大于 0 的锁库数量');
      return;
    }
    setResSaving(true);
    try {
      await api.request({
        path: '/mrp/reservations',
        method: 'POST',
        json: {
          projectCode: resProject.trim() || undefined,
          salesOrderCode: resOrder.trim() || undefined,
          materialCode: resMatCode.trim(),
          materialName: resMatName.trim() || undefined,
          reservedQty: Number(resQty),
          priority: Number(resPriority) || 10,
        },
      });
      notifySuccess(
        `已为 ${resProject || resOrder || '目标订单'} 锁定 ${resQty} 件 ${resMatCode}`,
      );
      setResMatCode('');
      setResMatName('');
      reservationsQuery.reload();
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '新增软预留失败');
    } finally {
      setResSaving(false);
    }
  }, [
    api,
    notifyError,
    notifySuccess,
    overview,
    resMatCode,
    resMatName,
    resOrder,
    resPriority,
    resProject,
    resQty,
    reservationsQuery,
  ]);

  const handleToggleReservation = useCallback(
    async (row: ReservationRow) => {
      const nextStatus = row.status === 'active' ? 'released' : 'active';
      try {
        await api.request({
          path: `/mrp/reservations/${encodeURIComponent(row.id)}`,
          method: 'PATCH',
          json: { status: nextStatus },
        });
        notifySuccess(
          nextStatus === 'released' ? '已释放锁库' : '已重新激活锁库',
        );
        reservationsQuery.reload();
        overview.reload();
      } catch (err) {
        notifyError(err instanceof Error ? err.message : '更新状态失败');
      }
    },
    [api, notifyError, notifySuccess, overview, reservationsQuery],
  );

  const handleRefreshCache = useCallback(async () => {
    setCacheRefreshing(true);
    try {
      const resp = await api.request<{
        readonly data: {
          readonly skipped: boolean;
          readonly rowCount: number;
          readonly durationMs: number;
        };
      }>({
        path: '/mrp/cache/refresh',
        method: 'POST',
        json: {},
      });
      if (resp.data.skipped) {
        notifySuccess('后台汇聚任务正在运行中，请稍候刷新');
      } else {
        notifySuccess(
          `已完成预汇聚：${resp.data.rowCount} 个项目/订单，耗时 ${resp.data.durationMs}ms`,
        );
      }
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '重新汇聚失败');
    } finally {
      setCacheRefreshing(false);
    }
  }, [api, notifyError, notifySuccess, overview]);

  const handleToggleArchive = useCallback(
    async (row: ProjectMarginRow) => {
      const next = !row.isArchived;
      try {
        await api.request({
          path: `/mrp/projects/${encodeURIComponent(row.targetKey)}/archive`,
          method: 'PATCH',
          json: {
            isArchived: next,
            archiveNote: next ? '用户手动归档' : undefined,
          },
        });
        notifySuccess(
          next
            ? `已归档 ${row.projectCode || row.targetKey}`
            : `已取消归档 ${row.projectCode || row.targetKey}`,
        );
        overview.reload();
      } catch (err) {
        notifyError(err instanceof Error ? err.message : '归档状态更新失败');
      }
    },
    [api, notifyError, notifySuccess, overview],
  );

  const handleBatchArchiveHistory = useCallback(async () => {
    setBatchArchiving(true);
    try {
      const cutoff = `${new Date().getFullYear()}-01-01`;
      const resp = await api.request<{
        readonly data: { readonly archivedCount: number };
      }>({
        path: '/mrp/projects/archive-batch',
        method: 'POST',
        json: {
          beforeDate: cutoff,
          statuses: ['delivered', 'obsolete'],
          archiveNote: `批量归档（${cutoff} 前已交付/废弃项目）`,
        },
      });
      notifySuccess(
        `已批量归档 ${resp.data.archivedCount} 个历史已交付/废弃项目`,
      );
      overview.reload();
    } catch (err) {
      notifyError(err instanceof Error ? err.message : '批量归档失败');
    } finally {
      setBatchArchiving(false);
    }
  }, [api, notifyError, notifySuccess, overview]);

  const visibleSuggestions = useMemo(() => {
    const list = activeRunDetail?.purchaseSuggestions ?? [];
    return onlyShortages
      ? list.filter((s) => s.suggestedPurchaseQty > 0)
      : list;
  }, [activeRunDetail, onlyShortages]);

  return (
    <>
      <RouteChildPage>
        <PageContainer className='space-y-4'>
          <PageHeader
            eyebrow='数量流 × 价值流双向联动 · ETO 按单 + MTS 备货双轨 MRP'
            title='MRP 净需求模拟与三阶段毛利率测算中心'
            description='打通「销售订单 + 备货独立需求 → 多级 BOM 展开 → 可用库存与软预留冲减 → MOQ/MPQ 采购建议与专用件呆滞折算」及「报价预估 / MRP 动态 / 完工实际」三阶段毛利穿透。'
            actions={
              <div className='flex flex-wrap items-center gap-2'>
                <Button
                  variant='outline'
                  onClick={() => setFormulaGuideOpen(true)}
                >
                  <BookOpenIcon className='size-4' aria-hidden />
                  计算公式与原理说明
                </Button>
                <Button
                  variant='outline'
                  onClick={() => {
                    overview.reload();
                    policiesQuery.reload();
                    reservationsQuery.reload();
                    snapshotsQuery.reload();
                  }}
                >
                  <RefreshCwIcon className='size-4' aria-hidden />
                  刷新实时数据
                </Button>
                <Button
                  onClick={() => {
                    setSimScope('all_open');
                    setSimTargetCode('');
                    void handleRunSimulation({
                      scope: 'all_open',
                      targetCode: '',
                    });
                  }}
                >
                  <PlayIcon className='size-4' aria-hidden />
                  一键跑全量在手 MRP 模拟
                </Button>
              </div>
            }
          />

          {/* 后台预汇聚与项目主档案对账状态条 */}
          <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/30 px-3 py-2 text-xs'>
            <div className='flex flex-wrap items-center gap-2 text-muted-foreground'>
              <DatabaseIcon className='size-3.5 text-primary' aria-hidden />
              <span>
                <strong className='text-foreground'>
                  项目主档案（master_project）共{' '}
                  {cacheMeta?.totalMasterProjects ?? 0} 个
                </strong>
                ：其中{' '}
                <button
                  type='button'
                  className='font-medium text-amber-600 underline-offset-2 hover:underline'
                  onClick={() => {
                    setActiveTab('margins');
                    setBomFilter('without_bom');
                    setDatePreset('all');
                    setDateFrom('');
                    setDateTo('');
                    setMarginPage(1);
                  }}
                >
                  无 BOM {cacheMeta?.masterProjectsWithoutBom ?? 0} 个
                </button>{' '}
                ·{' '}
                <button
                  type='button'
                  className='font-medium text-muted-foreground underline-offset-2 hover:underline'
                  onClick={() => {
                    setActiveTab('margins');
                    setProjectStatusFilter('obsolete');
                    setDatePreset('all');
                    setDateFrom('');
                    setDateTo('');
                    setMarginPage(1);
                  }}
                >
                  废弃/无单 {cacheMeta?.obsoleteProjectsCount ?? 0} 个
                </button>{' '}
                · 已归档 {cacheMeta?.archivedCount ?? 0} 个
              </span>
              <span className='hidden sm:inline'>｜</span>
              <span>
                后台预汇聚：
                {cacheMeta?.lastComputedAt
                  ? new Date(cacheMeta.lastComputedAt).toLocaleString('zh-CN')
                  : '首次汇聚中'}
                （YS 导入同步后自动联动刷新）
              </span>
            </div>
            <div className='flex flex-wrap items-center gap-1.5'>
              <PendingButton
                size='sm'
                variant='outline'
                busy={cacheRefreshing || Boolean(cacheMeta?.refreshing)}
                pendingLabel='汇聚中…'
                onClick={() => void handleRefreshCache()}
              >
                <RefreshCwIcon className='size-3.5' aria-hidden />
                立即重新汇聚
              </PendingButton>
              <PendingButton
                size='sm'
                variant='ghost'
                busy={batchArchiving}
                pendingLabel='归档中…'
                onClick={() => void handleBatchArchiveHistory()}
              >
                <ArchiveIcon className='size-3.5' aria-hidden />
                归档往年已交付/废弃
              </PendingButton>
            </div>
          </div>

          {simRunning && (
            <div
              role='status'
              className='sticky top-2 z-30 flex items-center gap-2 rounded-lg border border-primary bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground shadow-lg'
            >
              <RefreshCwIcon className='size-4 animate-spin' aria-hidden />
              MRP 正在运行中：{simRunningLabel}。多级 BOM
              展开与库存冲减需要数秒，完成后将自动跳转到「MRP
              净需求模拟与采购建议」，请勿重复点击。
            </div>
          )}

          {/* 多角色视角一键切换条 */}
          <Card className='border-primary/20 bg-primary/5'>
            <CardContent className='space-y-2 pt-4'>
              <div className='flex flex-wrap items-center justify-between gap-2'>
                <div className='flex flex-wrap items-center gap-1.5'>
                  <span className='mr-1 flex items-center gap-1 text-xs font-medium text-muted-foreground'>
                    <UsersIcon className='size-3.5' aria-hidden />
                    角色视角：
                  </span>
                  {ROLE_PERSPECTIVES.map((role) => (
                    <Button
                      key={role.key}
                      size='sm'
                      variant={roleView === role.key ? 'default' : 'outline'}
                      onClick={() => {
                        setRoleView(role.key);
                        setProjectStatusFilter(role.defaultStatus);
                        setOnlyBelowRedline(role.defaultOnlyBelowRedline);
                        setActiveTab('margins');
                      }}
                    >
                      {role.label}
                    </Button>
                  ))}
                </div>
                <Button
                  size='sm'
                  variant='ghost'
                  onClick={() => setFormulaGuideOpen(true)}
                >
                  <HelpCircleIcon className='size-3.5' aria-hidden />
                  查看完整算法口径
                </Button>
              </div>
              <div className='text-xs text-muted-foreground'>
                <strong className='text-foreground'>
                  {activeRoleConfig.label}重点：
                </strong>
                {activeRoleConfig.focusSummary}
                {' · '}
                {activeRoleConfig.actionTips[0]}
              </div>
              <div className='flex flex-wrap items-center gap-1.5 border-t border-primary/15 pt-2'>
                <span className='mr-1 flex items-center gap-1 text-xs font-medium text-muted-foreground'>
                  <CalendarIcon className='size-3.5' aria-hidden />
                  汇总年度：
                </span>
                <Button
                  size='sm'
                  variant={
                    activeSummaryScope === 'current' ? 'default' : 'outline'
                  }
                  onClick={() => {
                    setCustomYearInput('');
                    setDatePreset('this_year');
                    setDateFrom(`${currentYear}-01-01`);
                    setDateTo(`${currentYear}-12-31`);
                    setMarginPage(1);
                  }}
                >
                  当年（{currentYear}年）
                </Button>
                <Button
                  size='sm'
                  variant={
                    activeSummaryScope === 'prev' ? 'default' : 'outline'
                  }
                  onClick={() => {
                    setCustomYearInput('');
                    setDatePreset('custom');
                    setDateFrom(`${prevYear}-01-01`);
                    setDateTo(`${prevYear}-12-31`);
                    setMarginPage(1);
                  }}
                >
                  上一年度（{prevYear}年）
                </Button>
                <Button
                  size='sm'
                  variant={activeSummaryScope === 'all' ? 'default' : 'outline'}
                  onClick={() => {
                    setCustomYearInput('');
                    applyDatePreset('all');
                  }}
                >
                  {earliestYear < currentYear
                    ? `历年（${earliestYear}–${currentYear}年）`
                    : '历年（全部）'}
                </Button>
                <div className='ml-1 flex items-center gap-1'>
                  <Input
                    value={customYearInput}
                    onChange={(e) => setCustomYearInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleApplyCustomYear();
                      }
                    }}
                    placeholder={`指定年度 如 ${prevYear} 或 2024-2025`}
                    className='h-8 w-44 bg-background text-xs'
                  />
                  <Button
                    size='sm'
                    variant='outline'
                    onClick={handleApplyCustomYear}
                  >
                    查询年度
                  </Button>
                </div>
                {activeSummaryScope === 'custom' && (dateFrom || dateTo) && (
                  <StatusBadge tone='info'>
                    当前口径：{dateFrom || '最早'} ~ {dateTo || '至今'}
                  </StatusBadge>
                )}
              </div>
            </CardContent>
          </Card>

          {/* 顶部 4 张核心 KPI 卡片 */}
          <div className='grid gap-3 md:grid-cols-2 lg:grid-cols-4'>
            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='text-xs font-medium text-muted-foreground'>
                  在手项目 / 订单与 BOM 覆盖
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold'>
                  {kpis?.totalProjectsAndOrders ?? 0} 个
                </div>
                <p className='text-xs text-muted-foreground'>
                  不含税总收入 {fmtMoney(kpis?.totalRevenueExTax)} · 已加载 BOM
                  母件 {kpis?.bomCoverageParents ?? 0} 套
                </p>
              </CardContent>
            </Card>

            <Card
              className='cursor-pointer transition-colors hover:border-destructive/60'
              onClick={() => {
                setActiveTab('margins');
                setOnlyBelowRedline((prev) => !prev);
              }}
            >
              <CardHeader className='pb-2'>
                <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                  <AlertTriangleIcon
                    className='size-3.5 text-destructive'
                    aria-hidden
                  />
                  低于红线（{redlinePct}%）预警单
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold text-destructive'>
                  {kpis?.belowRedlineCount ?? 0} 项
                </div>
                <p className='text-xs text-muted-foreground'>
                  点击一键筛选 / 取消筛选低毛利风险项目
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
                  三阶段综合毛利率（收入加权：预估 / 动态 / 实际）
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-lg font-bold'>
                  {fmtPct(kpis?.avgStage1MarginPct)} /{' '}
                  {fmtPct(kpis?.avgStage2RiskMarginPct)} /{' '}
                  {fmtPct(kpis?.avgStage3ActualMarginPct)}
                </div>
                <p className='text-xs text-muted-foreground'>
                  含工费分摊 {overheadPct}%（阶段 2 已扣减专用件 MOQ 呆滞）
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className='pb-2'>
                <CardTitle className='flex items-center gap-1.5 text-xs font-medium text-muted-foreground'>
                  <LockIcon className='size-3.5 text-primary' aria-hidden />
                  MOQ 呆滞风险与软预留锁库
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-1'>
                <div className='text-2xl font-bold'>
                  {fmtMoney(kpis?.totalObsolescenceRisk)}
                </div>
                <p className='text-xs text-muted-foreground'>
                  活跃软预留 {kpis?.activeReservationCount ?? 0} 条 · 物料策略{' '}
                  {kpis?.policyCount ?? 0} 条
                </p>
              </CardContent>
            </Card>
          </div>

          {/* 5 页签切换栏 */}
          <div className='flex flex-wrap gap-1.5 border-b pb-2'>
            {(
              [
                {
                  key: 'margins',
                  label: `三阶段毛利穿透总览 (${totalMatchedMargins})`,
                  icon: TrendingUpIcon,
                },
                {
                  key: 'simulate',
                  label: `MRP 净需求模拟与采购建议 (${recentRuns.length})`,
                  icon: CalculatorIcon,
                },
                {
                  key: 'bom',
                  label: `母子件关联管理与 BOM Diff (${bomRelData?.total ?? snapshots.length})`,
                  icon: GitCompareIcon,
                },
                {
                  key: 'policies',
                  label: `物料 MRP 策略与专用件 (${policies.length})`,
                  icon: Settings2Icon,
                },
                {
                  key: 'reservations',
                  label: `软预留锁库池 (${reservations.filter((r) => r.status === 'active').length})`,
                  icon: LockIcon,
                },
              ] as const
            ).map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.key;
              return (
                <Button
                  key={tab.key}
                  size='sm'
                  variant={active ? 'default' : 'ghost'}
                  onClick={() => setActiveTab(tab.key)}
                >
                  <Icon className='size-3.5' aria-hidden />
                  {tab.label}
                </Button>
              );
            })}
          </div>

          {/* ==================== TAB 1: 三阶段毛利穿透总览 ==================== */}
          {activeTab === 'margins' && (
            <div className='space-y-4'>
              <details className='rounded-lg border bg-muted/20 px-3 py-2 text-xs'>
                <summary className='cursor-pointer font-medium'>
                  统计口径与上下游关系说明（点击展开）
                </summary>
                <div className='mt-2 space-y-2 leading-relaxed text-muted-foreground'>
                  <p>
                    <strong className='text-foreground'>上下游链路：</strong>
                    项目主档案(master_project) →
                    销售订单(sales_order，经项目号关联) → BOM 多级展开 →
                    冲减现存量 / 在途采购 / 在途委外 → 采购建议 + 生产工单 +
                    仓库备料 → 材料出库(scm_material_out) / 委外订单 →
                    实际成本与阶段3毛利。
                  </p>
                  <p>
                    <strong className='text-foreground'>项目全集：</strong>
                    项目档案全部项目 + 销售订单上出现但档案缺失的项目号 +
                    未挂项目号订单。
                  </p>
                  <p>
                    <strong className='text-foreground'>
                      状态判定（按顺序）：
                    </strong>
                    ①无项目号→未挂项目号；②档案停用，或「无销售订单且无领料且无
                    BOM」→废弃/无单； ③有销售订单、发货进度≥95%
                    且有实际领料→已完工/已交付；④有实际领料或发货进度&gt;0→在制/履约中；⑤其余→报价/待排产。
                  </p>
                  <p>
                    <strong className='text-foreground'>顶部卡片：</strong>
                    「在手项目/订单」=
                    当前时间范围内、非废弃的项目数（默认隐藏废弃）；
                    「低于红线」= 阶段1、阶段2(风险调整)、阶段3
                    任一毛利率低于红线； 综合毛利率 = (Σ不含税收入 − Σ阶段成本)
                    ÷ Σ不含税收入（收入加权）； 各状态卡的「预警」=
                    该状态下低于红线的项目数，「无BOM」= 未匹配到 BOM 的项目数。
                  </p>
                  <p>
                    <strong className='text-foreground'>MRP 适用范围：</strong>
                    仅「报价/待排产、在制/履约中、未挂项目号」可运行；废弃与已完工项目的
                    MRP 按钮置灰。
                  </p>
                </div>
              </details>
              {/* 按项目状态汇总筛选卡 */}
              <div className='grid gap-2 sm:grid-cols-2 lg:grid-cols-6'>
                <button
                  type='button'
                  onClick={() => setProjectStatusFilter('all')}
                  className={`rounded-lg border p-3 text-left transition-colors ${
                    projectStatusFilter === 'all'
                      ? 'border-primary bg-primary/5'
                      : 'bg-card hover:bg-muted/30'
                  }`}
                >
                  <div className='text-xs text-muted-foreground'>
                    全部项目状态
                  </div>
                  <div className='mt-1 text-lg font-bold'>
                    {statusSummary.reduce((s, item) => s + item.count, 0)} 个
                  </div>
                  <div className='text-[11px] text-muted-foreground'>
                    点击恢复全量视图
                  </div>
                </button>
                {statusSummary.map((st) => (
                  <button
                    key={st.status}
                    type='button'
                    onClick={() =>
                      setProjectStatusFilter((prev) =>
                        prev === st.status ? 'all' : st.status,
                      )
                    }
                    className={`rounded-lg border p-3 text-left transition-colors ${
                      projectStatusFilter === st.status
                        ? 'border-primary bg-primary/5'
                        : 'bg-card hover:bg-muted/30'
                    }`}
                  >
                    <div className='flex items-center justify-between text-xs'>
                      <span className='font-medium'>{st.label}</span>
                      {st.belowRedlineCount > 0 && (
                        <span className='text-[11px] text-destructive'>
                          {st.belowRedlineCount} 预警
                        </span>
                      )}
                    </div>
                    <div className='mt-1 text-lg font-bold'>{st.count} 个</div>
                    <div className='text-[11px] text-muted-foreground'>
                      {fmtMoney(st.revenueExTax)} · 无BOM {st.withoutBomCount}
                    </div>
                  </button>
                ))}
              </div>

              {/* 按时间维度汇总（月 / 季 / 年） */}
              <Card>
                <CardHeader className='pb-2'>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <CardTitle className='flex items-center gap-1.5 text-sm'>
                      <CalendarIcon
                        className='size-4 text-primary'
                        aria-hidden
                      />
                      按时间汇总趋势（点击某期可快速筛选该时间范围）
                    </CardTitle>
                    <div className='flex flex-wrap items-center gap-1.5'>
                      {(
                        [
                          { key: 'month', label: '按月汇总' },
                          { key: 'quarter', label: '按季汇总' },
                          { key: 'year', label: '按年汇总' },
                        ] as const
                      ).map((b) => (
                        <Button
                          key={b.key}
                          size='sm'
                          variant={timeBucket === b.key ? 'default' : 'outline'}
                          onClick={() => setTimeBucket(b.key)}
                        >
                          {b.label}
                        </Button>
                      ))}
                      <Button
                        size='sm'
                        variant='ghost'
                        onClick={() => setShowTimeSeries((prev) => !prev)}
                      >
                        {showTimeSeries ? '收起' : '展开'}
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                {showTimeSeries && (
                  <CardContent className='overflow-x-auto'>
                    <table className='w-full text-left text-xs'>
                      <thead className='border-b bg-muted/40 text-muted-foreground'>
                        <tr>
                          <th className='px-2 py-1.5'>时间周期</th>
                          <th className='px-2 py-1.5 text-right'>
                            项目/订单数
                          </th>
                          <th className='px-2 py-1.5 text-right'>
                            不含税收入汇总
                          </th>
                          <th className='px-2 py-1.5 text-right'>
                            阶段1 预估毛利率
                          </th>
                          <th className='px-2 py-1.5 text-right'>
                            阶段2 风险动态毛利率
                          </th>
                          <th className='px-2 py-1.5 text-right'>
                            阶段3 实际毛利率
                          </th>
                          <th className='px-2 py-1.5 text-right'>
                            MOQ 呆滞风险
                          </th>
                          <th className='px-2 py-1.5 text-right'>低于红线数</th>
                        </tr>
                      </thead>
                      <tbody className='divide-y'>
                        {timeSeries.length === 0 ? (
                          <tr>
                            <td
                              colSpan={8}
                              className='px-2 py-4 text-center text-muted-foreground'
                            >
                              当前筛选范围内暂无时间汇总数据。
                            </td>
                          </tr>
                        ) : (
                          timeSeries.slice(0, 12).map((ts) => (
                            <tr
                              key={ts.period}
                              className='cursor-pointer hover:bg-muted/30'
                              onClick={() => {
                                if (/^\d{4}-\d{2}$/.test(ts.period)) {
                                  setDateFrom(`${ts.period}-01`);
                                  setDateTo(`${ts.period}-31`);
                                }
                              }}
                            >
                              <td className='px-2 py-1.5 font-medium'>
                                {ts.period}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {ts.count}
                              </td>
                              <td className='px-2 py-1.5 text-right font-medium'>
                                {fmtMoney(ts.revenueExTax)}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {fmtPct(ts.stage1MarginPct)}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {fmtPct(ts.stage2RiskMarginPct)}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {fmtPct(ts.stage3MarginPct)}
                              </td>
                              <td className='px-2 py-1.5 text-right text-destructive'>
                                {ts.obsolescenceRisk > 0
                                  ? fmtMoney(ts.obsolescenceRisk)
                                  : '—'}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {ts.belowRedlineCount > 0 ? (
                                  <StatusBadge tone='warning'>
                                    {ts.belowRedlineCount} 项
                                  </StatusBadge>
                                ) : (
                                  '0'
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </CardContent>
                )}
              </Card>

              <Card>
                <CardHeader className='space-y-3'>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <CardTitle className='text-base'>
                      项目 / 订单全生命周期三阶段毛利率穿透对比
                    </CardTitle>
                    <div className='flex flex-wrap items-center gap-2'>
                      <Button
                        size='sm'
                        variant='outline'
                        onClick={() => setFormulaGuideOpen(true)}
                      >
                        <HelpCircleIcon className='size-3.5' aria-hidden />
                        公式与原理
                      </Button>
                      <Button
                        size='sm'
                        variant='outline'
                        onClick={() => {
                          const params = new URLSearchParams({
                            marginRedlinePct: redlinePct || '18',
                            laborOverheadPct: overheadPct || '8',
                            ...(marginSearch.trim()
                              ? { search: marginSearch.trim() }
                              : {}),
                            ...(onlyBelowRedline
                              ? { onlyBelowRedline: 'true' }
                              : {}),
                            ...(projectStatusFilter !== 'all'
                              ? { projectStatus: projectStatusFilter }
                              : {}),
                            ...(includeObsolete
                              ? { includeObsolete: 'true' }
                              : {}),
                            ...(bomFilter !== 'all' ? { bomFilter } : {}),
                            archiveFilter,
                            ...(dateFrom ? { dateFrom } : {}),
                            ...(dateTo ? { dateTo } : {}),
                          });
                          triggerDownloadUrl(
                            `/api/mrp/margins/export?${params.toString()}`,
                          );
                        }}
                      >
                        <DownloadIcon className='size-3.5' aria-hidden />
                        导出当前筛选全部 ({totalMatchedMargins} 条)
                      </Button>
                    </div>
                  </div>

                  <div className='flex flex-wrap items-center gap-2.5 text-sm'>
                    <Input
                      className='w-52'
                      placeholder='搜项目号、订单号或客户…'
                      value={marginSearch}
                      onChange={(e) => {
                        setMarginSearch(e.target.value);
                        setMarginPage(1);
                      }}
                    />
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      项目状态
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs text-foreground'
                        value={projectStatusFilter}
                        onChange={(e) => {
                          setProjectStatusFilter(
                            e.target.value as 'all' | ProjectLifecycleStatus,
                          );
                          setMarginPage(1);
                        }}
                      >
                        <option value='all'>全部状态</option>
                        <option value='quoting'>报价/待排产</option>
                        <option value='in_progress'>在制/履约中</option>
                        <option value='delivered'>已完工/已交付</option>
                        <option value='obsolete'>废弃/无单项目</option>
                        <option value='unassigned'>未挂项目号</option>
                      </select>
                    </label>
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      BOM
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs text-foreground'
                        value={bomFilter}
                        onChange={(e) => {
                          setBomFilter(
                            e.target.value as
                              'all' | 'with_bom' | 'without_bom',
                          );
                          setMarginPage(1);
                        }}
                      >
                        <option value='all'>全部</option>
                        <option value='with_bom'>仅有 BOM</option>
                        <option value='without_bom'>仅看无 BOM</option>
                      </select>
                    </label>
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      归档
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs text-foreground'
                        value={archiveFilter}
                        onChange={(e) => {
                          setArchiveFilter(
                            e.target.value as 'active' | 'all' | 'archived',
                          );
                          setMarginPage(1);
                        }}
                      >
                        <option value='active'>仅看活跃</option>
                        <option value='all'>含已归档</option>
                        <option value='archived'>仅看已归档</option>
                      </select>
                    </label>
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      日期范围
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs text-foreground'
                        value={datePreset}
                        onChange={(e) =>
                          applyDatePreset(
                            e.target.value as
                              | 'all'
                              | 'this_month'
                              | 'last_90d'
                              | 'this_quarter'
                              | 'this_year'
                              | 'custom',
                          )
                        }
                      >
                        <option value='all'>全部时间</option>
                        <option value='this_month'>本月</option>
                        <option value='last_90d'>近 90 天</option>
                        <option value='this_quarter'>本季度</option>
                        <option value='this_year'>本年</option>
                        <option value='custom'>自定义起止</option>
                      </select>
                    </label>
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      起
                      <Input
                        className='w-36'
                        type='date'
                        value={dateFrom}
                        onChange={(e) => {
                          setDatePreset('custom');
                          setDateFrom(e.target.value);
                          setMarginPage(1);
                        }}
                      />
                    </label>
                    <label className='flex items-center gap-1 text-xs text-muted-foreground'>
                      止
                      <Input
                        className='w-36'
                        type='date'
                        value={dateTo}
                        onChange={(e) => {
                          setDatePreset('custom');
                          setDateTo(e.target.value);
                          setMarginPage(1);
                        }}
                      />
                    </label>
                    {(dateFrom || dateTo || projectStatusFilter !== 'all') && (
                      <Button
                        size='sm'
                        variant='ghost'
                        onClick={() => {
                          setDatePreset('all');
                          setDateFrom('');
                          setDateTo('');
                          setProjectStatusFilter('all');
                          setMarginPage(1);
                        }}
                      >
                        重置筛选
                      </Button>
                    )}
                    <label className='flex items-center gap-1.5 text-xs text-muted-foreground'>
                      红线(%)
                      <Input
                        className='w-16'
                        type='number'
                        value={redlinePct}
                        onChange={(e) => setRedlinePct(e.target.value)}
                      />
                    </label>
                    <label className='flex items-center gap-1.5 text-xs text-muted-foreground'>
                      工费(%)
                      <Input
                        className='w-16'
                        type='number'
                        value={overheadPct}
                        onChange={(e) => setOverheadPct(e.target.value)}
                      />
                    </label>
                    <label className='flex items-center gap-1.5 text-xs'>
                      <Checkbox
                        checked={includeObsolete}
                        onCheckedChange={(v) => {
                          setIncludeObsolete(Boolean(v));
                          setMarginPage(1);
                        }}
                      />
                      显示废弃/无单
                    </label>
                    <label className='flex items-center gap-1.5 text-xs'>
                      <Checkbox
                        checked={onlyBelowRedline}
                        onCheckedChange={(v) => {
                          setOnlyBelowRedline(Boolean(v));
                          setMarginPage(1);
                        }}
                      />
                      仅看低于红线
                    </label>
                  </div>
                </CardHeader>
                <CardContent className='space-y-3'>
                  <div className='max-h-[68vh] overflow-auto rounded-md border'>
                    <table className='w-full min-w-[1160px] text-left text-xs'>
                      <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                        <tr>
                          <th className='px-3 py-2'>项目编码 / 销售订单</th>
                          <th className='px-3 py-2'>项目状态</th>
                          <th className='px-3 py-2'>最新单据日期</th>
                          <th className='px-3 py-2'>客户</th>
                          <th className='px-3 py-2 text-right'>不含税收入</th>
                          <th className='px-3 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => setFormulaGuideOpen(true)}
                            >
                              1. 报价预估毛利
                              <HelpCircleIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-3 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => setFormulaGuideOpen(true)}
                            >
                              2. MRP 动态毛利（账面 / 风险调整）
                              <HelpCircleIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-3 py-2 text-right'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => setFormulaGuideOpen(true)}
                            >
                              3. 完工实际毛利（领料+委外）
                              <HelpCircleIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-3 py-2'>
                            <button
                              type='button'
                              className='inline-flex items-center gap-1 hover:text-foreground'
                              onClick={() => setFormulaGuideOpen(true)}
                            >
                              预警与偏差归因
                              <HelpCircleIcon className='size-3' aria-hidden />
                            </button>
                          </th>
                          <th className='px-3 py-2 text-right'>操作</th>
                        </tr>
                      </thead>
                      <tbody className='divide-y'>
                        {marginRows.length === 0 ? (
                          <tr>
                            <td
                              colSpan={10}
                              className='px-3 py-8 text-center text-muted-foreground'
                            >
                              暂无匹配的销售订单/项目数据。
                            </td>
                          </tr>
                        ) : (
                          marginRows.map((row) => (
                            <tr
                              key={row.targetKey}
                              className='hover:bg-muted/30'
                            >
                              <td className='px-3 py-2.5'>
                                <div className='flex items-center gap-1.5 font-medium'>
                                  <button
                                    type='button'
                                    className='text-left text-primary underline-offset-2 hover:underline'
                                    onClick={() => setAuditRow(row)}
                                  >
                                    {row.projectCode || '未挂项目号'}
                                  </button>
                                  {row.hasBom ? (
                                    <StatusBadge tone='success'>
                                      有BOM
                                    </StatusBadge>
                                  ) : (
                                    <StatusBadge tone='warning'>
                                      无BOM
                                    </StatusBadge>
                                  )}
                                  {row.isArchived && (
                                    <StatusBadge tone='neutral'>
                                      已归档
                                    </StatusBadge>
                                  )}
                                </div>
                                <div className='max-w-56 truncate text-[11px] text-muted-foreground'>
                                  {row.projectName &&
                                  row.projectName !== row.projectCode
                                    ? `${row.projectName} · `
                                    : ''}
                                  {row.salesOrderCodes.length > 0
                                    ? `${row.salesOrderCodes.slice(0, 2).join('、')}${row.salesOrderCodes.length > 2 ? ` 等 ${row.salesOrderCodes.length} 单` : ''}`
                                    : '无销售订单'}
                                </div>
                              </td>
                              <td className='whitespace-nowrap px-3 py-2.5'>
                                <StatusBadge
                                  tone={
                                    row.projectStatus === 'delivered'
                                      ? 'success'
                                      : row.projectStatus === 'in_progress'
                                        ? 'info'
                                        : row.projectStatus === 'unassigned'
                                          ? 'warning'
                                          : 'neutral'
                                  }
                                >
                                  {row.projectStatusLabel}
                                </StatusBadge>
                              </td>
                              <td className='whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-muted-foreground'>
                                {row.latestOrderDate || '—'}
                              </td>
                              <td className='max-w-44 truncate px-3 py-2.5'>
                                {row.customerName}
                              </td>
                              <td className='px-3 py-2.5 text-right font-medium'>
                                {fmtMoney(row.revenueExTax)}
                              </td>
                              <td className='px-3 py-2.5 text-right'>
                                {row.hasBom ? (
                                  <>
                                    <div className='font-medium'>
                                      {fmtPct(row.stage1MarginPct)}
                                    </div>
                                    <div className='text-[11px] text-muted-foreground'>
                                      成本 {fmtMoney(row.stage1EstCost)}
                                    </div>
                                  </>
                                ) : (
                                  <span
                                    className='font-medium text-amber-600'
                                    title='缺少 BOM 清单，无法计算标准材料成本'
                                  >
                                    待补BOM
                                  </span>
                                )}
                              </td>
                              <td
                                className='px-3 py-2.5 text-right'
                                title='账面：不含 MOQ 呆滞的动态毛利；含呆滞：扣除专用件 MOQ 超采呆滞成本后的风险调整毛利'
                              >
                                {row.hasBom ? (
                                  <>
                                    <div className='font-medium'>
                                      <span className='mr-1 text-[10px] font-normal text-muted-foreground'>
                                        账面
                                      </span>
                                      {fmtPct(row.stage2BookMarginPct)}
                                    </div>
                                    {row.stage2ObsolescenceCost > 0 ? (
                                      <div className='text-[11px] font-medium text-destructive'>
                                        含呆滞 {fmtPct(row.stage2RiskMarginPct)}
                                      </div>
                                    ) : (
                                      <div className='text-[11px] text-muted-foreground'>
                                        含呆滞 {fmtPct(row.stage2RiskMarginPct)}
                                        （无呆滞）
                                      </div>
                                    )}
                                  </>
                                ) : (
                                  <span
                                    className='font-medium text-amber-600'
                                    title='缺少 BOM 清单，无法进行 MRP 锁库毛利测算'
                                  >
                                    待补BOM
                                  </span>
                                )}
                              </td>
                              <td className='px-3 py-2.5 text-right'>
                                <div className='font-medium'>
                                  {fmtPct(row.stage3ActualMarginPct)}
                                </div>
                                {row.stage3TotalCost > 0 && (
                                  <div className='text-[11px] text-muted-foreground'>
                                    实际 {fmtMoney(row.stage3TotalCost)}
                                  </div>
                                )}
                              </td>
                              <td className='px-3 py-2.5'>
                                <div className='flex flex-wrap gap-1'>
                                  {row.belowRedline ? (
                                    <StatusBadge tone='warning'>
                                      低于红线
                                    </StatusBadge>
                                  ) : !row.hasBom && !row.isObsolete ? (
                                    <StatusBadge tone='warning'>
                                      缺BOM待测
                                    </StatusBadge>
                                  ) : row.isObsolete ? (
                                    <StatusBadge tone='neutral'>
                                      无单/废弃
                                    </StatusBadge>
                                  ) : (
                                    <StatusBadge tone='success'>
                                      健康
                                    </StatusBadge>
                                  )}
                                  {row.warningTags.slice(0, 2).map((tag) => (
                                    <span
                                      key={tag}
                                      className='rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground'
                                    >
                                      {tag}
                                    </span>
                                  ))}
                                </div>
                              </td>
                              <td className='px-3 py-2.5 text-right'>
                                <div className='flex justify-end gap-1'>
                                  <Button
                                    size='sm'
                                    variant='ghost'
                                    onClick={() => setAuditRow(row)}
                                  >
                                    穿透明细
                                  </Button>
                                  <Button
                                    size='sm'
                                    variant='ghost'
                                    title={
                                      row.isArchived ? '取消归档' : '标记归档'
                                    }
                                    onClick={() =>
                                      void handleToggleArchive(row)
                                    }
                                  >
                                    {row.isArchived ? (
                                      <ArchiveRestoreIcon className='size-3.5' />
                                    ) : (
                                      <ArchiveIcon className='size-3.5 text-muted-foreground' />
                                    )}
                                  </Button>
                                  <Button
                                    size='sm'
                                    variant='outline'
                                    disabled={
                                      simRunning ||
                                      row.projectStatus === 'obsolete' ||
                                      row.projectStatus === 'delivered'
                                    }
                                    title={
                                      row.projectStatus === 'obsolete'
                                        ? '废弃/无单项目不可运行 MRP'
                                        : row.projectStatus === 'delivered'
                                          ? '已完工/已交付项目不再需要 MRP'
                                          : '对该项目 / 订单运行 MRP'
                                    }
                                    onClick={() => {
                                      const scope = row.projectCode
                                        ? 'project'
                                        : 'sales_order';
                                      const code =
                                        row.projectCode ||
                                        row.salesOrderCodes[0] ||
                                        '';
                                      setSimScope(scope);
                                      setSimTargetCode(code);
                                      void handleRunSimulation({
                                        scope,
                                        targetCode: code,
                                      });
                                    }}
                                  >
                                    <PlayIcon className='size-3' aria-hidden />
                                    {simRunning &&
                                    simRunningLabel ===
                                      (row.projectCode ||
                                        row.salesOrderCodes[0] ||
                                        '')
                                      ? '运行中…'
                                      : '跑 MRP'}
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>

                  {/* 全量服务端翻页控件栏 */}
                  <div className='flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground'>
                    <div>
                      共{' '}
                      <strong className='text-foreground'>
                        {totalMatchedMargins}
                      </strong>{' '}
                      个项目 / 订单，当前第{' '}
                      <strong className='text-foreground'>
                        {currentMarginPage}
                      </strong>{' '}
                      / {totalMarginPages}{' '}
                      页（点击上方「导出三阶段毛利表」可无截断导出全部{' '}
                      {totalMatchedMargins} 条）
                    </div>
                    <div className='flex flex-wrap items-center gap-2'>
                      <label className='flex items-center gap-1'>
                        每页
                        <select
                          className='h-8 rounded-md border bg-background px-2 text-xs text-foreground'
                          value={marginPageSize}
                          onChange={(e) => {
                            setMarginPageSize(Number(e.target.value));
                            setMarginPage(1);
                          }}
                        >
                          <option value={20}>20 条</option>
                          <option value={50}>50 条</option>
                          <option value={100}>100 条</option>
                          <option value={200}>200 条</option>
                        </select>
                      </label>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={currentMarginPage <= 1}
                        onClick={() => setMarginPage(1)}
                      >
                        首页
                      </Button>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={currentMarginPage <= 1}
                        onClick={() => setMarginPage((p) => Math.max(1, p - 1))}
                      >
                        上一页
                      </Button>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={currentMarginPage >= totalMarginPages}
                        onClick={() =>
                          setMarginPage((p) =>
                            Math.min(totalMarginPages, p + 1),
                          )
                        }
                      >
                        下一页
                      </Button>
                      <Button
                        size='sm'
                        variant='outline'
                        disabled={currentMarginPage >= totalMarginPages}
                        onClick={() => setMarginPage(totalMarginPages)}
                      >
                        末页
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {/* ==================== TAB 2: MRP 净需求模拟与采购建议 ==================== */}
          {activeTab === 'simulate' && (
            <div className='space-y-4'>
              <Card className='border-primary/40 bg-primary/5'>
                <CardContent className='flex flex-wrap items-center justify-between gap-3 pt-4'>
                  <div className='space-y-1 text-xs'>
                    <div className='text-sm font-semibold'>
                      全局 MRP（面向仓库与采购，不限于单个项目）
                    </div>
                    <p className='text-muted-foreground'>
                      主需求(MPS) = 全部<strong>有效项目</strong>
                      在手订单未发货量 + 备货独立需求；经多级 BOM
                      展开得毛需求，按
                      <strong>
                        毛需求 − 可用库存 − 在途采购/生产 + 安全库存
                      </strong>
                      得净需求，再按 MOQ/MPQ
                      修约，同时输出：采购建议、仓库备料/发货指示、生产工单建议。已废弃
                      / 已完工项目自动排除。
                    </p>
                  </div>
                  <PendingButton
                    busy={simRunning && simScope === 'all_open'}
                    pendingLabel='全局 MRP 运行中…'
                    disabled={simRunning}
                    onClick={() => {
                      setSimScope('all_open');
                      setSimTargetCode('');
                      void handleRunSimulation({
                        scope: 'all_open',
                        targetCode: '',
                      });
                    }}
                  >
                    <PlayIcon className='size-4' aria-hidden />
                    运行全局 MRP
                  </PendingButton>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle className='text-base'>
                    发起多级 MRP 净需求模拟（含锁库防重占 + MOQ 修约 +
                    专用件呆滞折算）
                  </CardTitle>
                </CardHeader>
                <CardContent className='grid gap-3 md:grid-cols-6'>
                  <label className='space-y-1 text-xs'>
                    <span className='text-muted-foreground'>需求来源范围</span>
                    <select
                      className='h-9 w-full rounded-md border bg-background px-2 text-sm'
                      value={simScope}
                      onChange={(e) =>
                        setSimScope(
                          e.target.value as
                            'project' | 'sales_order' | 'forecast' | 'all_open',
                        )
                      }
                    >
                      <option value='project'>按项目号 (ETO)</option>
                      <option value='sales_order'>按销售订单号</option>
                      <option value='forecast'>按备货独立需求 (MTS)</option>
                      <option value='all_open'>全量在手订单 + 备货</option>
                    </select>
                  </label>

                  <label className='space-y-1 text-xs'>
                    <span className='text-muted-foreground'>
                      目标项目号 / 订单号（全量可留空）
                    </span>
                    <Input
                      placeholder='如 IMX2604... 或 XSDD...'
                      value={simTargetCode}
                      onChange={(e) => setSimTargetCode(e.target.value)}
                    />
                  </label>

                  <label className='space-y-1 text-xs'>
                    <span className='text-muted-foreground'>
                      指定工程 BOM 快照（可选）
                    </span>
                    <select
                      className='h-9 w-full rounded-md border bg-background px-2 text-sm'
                      value={simSnapshotId}
                      onChange={(e) => setSimSnapshotId(e.target.value)}
                    >
                      <option value=''>自动优先使用 YS 同步 BOM</option>
                      {snapshots.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.parentMaterialCode} · {s.versionLabel} (
                          {s.lineCount}
                          行)
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className='space-y-1 text-xs'>
                    <span className='text-muted-foreground'>
                      项目专用运费 (¥)
                    </span>
                    <Input
                      type='number'
                      value={simFreight}
                      onChange={(e) => setSimFreight(e.target.value)}
                    />
                  </label>

                  <label className='space-y-1 text-xs'>
                    <span className='text-muted-foreground'>
                      查看历史模拟批次
                    </span>
                    <select
                      className='h-9 w-full rounded-md border bg-background px-2 text-sm'
                      value={activeRunDetail?.run.id ?? ''}
                      onChange={(e) => {
                        if (e.target.value)
                          void handleLoadRunDetail(e.target.value);
                      }}
                    >
                      <option value=''>选择历史批次…</option>
                      {recentRuns.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.runCode} · {r.title}
                        </option>
                      ))}
                    </select>
                  </label>

                  <div className='flex items-end'>
                    <PendingButton
                      className='w-full'
                      busy={simRunning}
                      pendingLabel='多级展开计算中…'
                      onClick={() => void handleRunSimulation()}
                    >
                      <PlayIcon className='size-4' aria-hidden />
                      执行 MRP 模拟
                    </PendingButton>
                  </div>
                </CardContent>
              </Card>

              {activeRunDetail && (
                <>
                  {/* 本次模拟三阶段毛利卡片 */}
                  <div className='grid gap-3 md:grid-cols-3'>
                    <Card>
                      <CardHeader className='pb-1'>
                        <CardTitle className='text-xs text-muted-foreground'>
                          阶段 1 · 报价/接单预估毛利
                        </CardTitle>
                      </CardHeader>
                      <CardContent>
                        <div className='text-xl font-bold'>
                          {fmtPct(activeRunDetail.run.stage1MarginPct)}
                        </div>
                        <div className='text-xs text-muted-foreground'>
                          不含税收入{' '}
                          {fmtMoney(
                            activeRunDetail.marginBreakdown.stage1
                              ?.revenueExTax,
                          )}{' '}
                          · 预估总成本{' '}
                          {fmtMoney(
                            activeRunDetail.marginBreakdown.stage1?.totalCost,
                          )}
                        </div>
                      </CardContent>
                    </Card>

                    <Card>
                      <CardHeader className='pb-1'>
                        <CardTitle className='text-xs text-muted-foreground'>
                          阶段 2 · MRP 锁库动态毛利（账面 vs 风险调整）
                        </CardTitle>
                      </CardHeader>
                      <CardContent>
                        <div className='text-xl font-bold'>
                          {fmtPct(activeRunDetail.run.stage2BookMarginPct)} /{' '}
                          <span className='text-destructive'>
                            {fmtPct(activeRunDetail.run.stage2RiskMarginPct)}
                          </span>
                        </div>
                        <div className='text-xs text-muted-foreground'>
                          锁定库存{' '}
                          {fmtMoney(
                            activeRunDetail.marginBreakdown.stage2
                              ?.lockedStockCost,
                          )}{' '}
                          · 专用件呆滞{' '}
                          {fmtMoney(activeRunDetail.run.totalObsolescenceCost)}
                        </div>
                      </CardContent>
                    </Card>

                    <Card>
                      <CardHeader className='pb-1'>
                        <CardTitle className='text-xs text-muted-foreground'>
                          阶段 3 · 完工/交付实际毛利
                        </CardTitle>
                      </CardHeader>
                      <CardContent>
                        <div className='text-xl font-bold'>
                          {fmtPct(activeRunDetail.run.stage3ActualMarginPct)}
                        </div>
                        <div className='text-xs text-muted-foreground'>
                          实际领料{' '}
                          {fmtMoney(
                            activeRunDetail.marginBreakdown.stage3
                              ?.actualMaterialCost,
                          )}{' '}
                          · 委外{' '}
                          {fmtMoney(
                            activeRunDetail.marginBreakdown.stage3
                              ?.actualSubcontractCost,
                          )}
                        </div>
                      </CardContent>
                    </Card>
                  </div>

                  {/* 精准采购建议表 */}
                  <Card>
                    <CardHeader className='flex flex-row flex-wrap items-center justify-between gap-2'>
                      <div>
                        <CardTitle className='text-base'>
                          精准采购建议与防呆滞核算清单 ·{' '}
                          {activeRunDetail.run.runCode}
                        </CardTitle>
                        <p className='text-xs text-muted-foreground'>
                          共展开 {activeRunDetail.purchaseSuggestions.length}{' '}
                          种物料，其中需采购{' '}
                          {activeRunDetail.run.shortageItemsCount}{' '}
                          项，建议采购总额{' '}
                          {fmtMoney(activeRunDetail.run.totalPurchaseAmount)}
                          ，MOQ 专用件呆滞风险{' '}
                          {fmtMoney(activeRunDetail.run.totalObsolescenceCost)}
                        </p>
                      </div>
                      <div className='flex items-center gap-3'>
                        <label className='flex items-center gap-1.5 text-xs'>
                          <Checkbox
                            checked={onlyShortages}
                            onCheckedChange={(v) =>
                              setOnlyShortages(Boolean(v))
                            }
                          />
                          仅看需采购缺口项
                        </label>
                        <Button
                          size='sm'
                          variant='outline'
                          onClick={() =>
                            triggerDownloadUrl(
                              `/api/mrp/runs/${encodeURIComponent(activeRunDetail.run.id)}/export`,
                            )
                          }
                        >
                          <DownloadIcon className='size-3.5' aria-hidden />
                          导出采购建议 (Excel/CSV)
                        </Button>
                      </div>
                    </CardHeader>
                    <CardContent className='overflow-x-auto'>
                      <table className='w-full text-left text-xs'>
                        <thead className='border-b bg-muted/40 text-muted-foreground'>
                          <tr>
                            <th className='px-2 py-2'>物料编码 / 名称</th>
                            <th className='px-2 py-2 text-right'>
                              毛需求（点击钻取来源）
                            </th>
                            <th className='px-2 py-2 text-right'>
                              净可用（可用 - 他单锁）
                            </th>
                            <th className='px-2 py-2 text-right'>
                              在途 + 在制
                            </th>
                            <th className='px-2 py-2 text-right'>净需求</th>
                            <th className='px-2 py-2 text-right'>
                              建议采购量 (MOQ/MPQ)
                            </th>
                            <th className='px-2 py-2 text-right'>
                              呆滞超采 / 风险成本
                            </th>
                            <th className='px-2 py-2'>YS 计划单核验</th>
                          </tr>
                        </thead>
                        <tbody className='divide-y'>
                          {visibleSuggestions.length === 0 ? (
                            <tr>
                              <td
                                colSpan={8}
                                className='px-3 py-8 text-center text-muted-foreground'
                              >
                                当前库存与在途充足，无净采购缺口。
                              </td>
                            </tr>
                          ) : (
                            visibleSuggestions.map((s) => (
                              <tr
                                key={s.materialCode}
                                className='hover:bg-muted/30'
                              >
                                <td className='px-2 py-2'>
                                  <div className='flex items-center gap-1.5 font-medium'>
                                    <span>{s.materialCode}</span>
                                    {s.isDedicated && (
                                      <StatusBadge tone='warning'>
                                        专用件
                                      </StatusBadge>
                                    )}
                                  </div>
                                  <div className='max-w-52 truncate text-[11px] text-muted-foreground'>
                                    L{s.level} · {s.materialName}
                                  </div>
                                </td>
                                <td className='px-2 py-2 text-right'>
                                  <button
                                    type='button'
                                    onClick={() => setDemandSourceTarget(s)}
                                    className='cursor-pointer font-semibold text-primary underline decoration-dotted underline-offset-4 hover:decoration-solid'
                                    title='点击钻取毛需求数据源（销售订单 / 备货需求 / BOM 展开明细）'
                                  >
                                    {fmtNum(s.grossRequirement)}
                                  </button>
                                  <div className='text-[10px] text-muted-foreground'>
                                    {(s.demandSources?.length ?? 0) > 0
                                      ? `${s.demandSources?.length} 笔源单`
                                      : '查来源'}
                                  </div>
                                </td>
                                <td className='px-2 py-2 text-right'>
                                  <div>{fmtNum(s.effectiveAvailable)}</div>
                                  {s.otherReservedQty > 0 && (
                                    <div className='text-[11px] text-amber-600'>
                                      他单占 {fmtNum(s.otherReservedQty)}
                                    </div>
                                  )}
                                </td>
                                <td className='px-2 py-2 text-right'>
                                  {fmtNum(s.scheduledPoQty + s.scheduledMoQty)}
                                </td>
                                <td className='px-2 py-2 text-right font-medium'>
                                  {fmtNum(s.netRequirement)}
                                </td>
                                <td className='px-2 py-2 text-right'>
                                  <div className='font-bold text-primary'>
                                    {fmtNum(s.suggestedPurchaseQty)}
                                  </div>
                                  <div className='text-[11px] text-muted-foreground'>
                                    {fmtMoney(
                                      s.suggestedPurchaseQty *
                                        s.purchaseUnitPrice,
                                    )}{' '}
                                    ({s.moq}/{s.mpq})
                                  </div>
                                </td>
                                <td className='px-2 py-2 text-right'>
                                  {s.excessQty > 0 ? (
                                    <>
                                      <div>+{fmtNum(s.excessQty)}</div>
                                      {s.obsolescenceRiskCost > 0 && (
                                        <div className='font-medium text-destructive'>
                                          {fmtMoney(s.obsolescenceRiskCost)}
                                        </div>
                                      )}
                                    </>
                                  ) : (
                                    '—'
                                  )}
                                </td>
                                <td className='px-2 py-2'>
                                  {s.duplicateOrderRisk ? (
                                    <StatusBadge tone='warning'>
                                      YS 已有计划单 {fmtNum(s.ysPlanOrderQty)}
                                    </StatusBadge>
                                  ) : (
                                    <span className='text-muted-foreground'>
                                      无重复
                                    </span>
                                  )}
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </CardContent>
                  </Card>

                  {/* 仓库备料 / 发货指示（由全局净需求中「锁定库存」部分得出） */}
                  <Card>
                    <CardHeader>
                      <CardTitle className='text-base'>
                        仓库备料 / 发货管理指示（现有库存可满足部分）
                      </CardTitle>
                      <p className='text-xs text-muted-foreground'>
                        指示数量 = min(毛需求, 可用库存 −
                        他单软预留)；仓库据此冻结 / 备料 /
                        按项目发货，缺口部分转采购或生产。
                      </p>
                    </CardHeader>
                    <CardContent className='max-h-[420px] overflow-auto'>
                      <table className='w-full min-w-[820px] text-left text-xs'>
                        <thead className='sticky top-0 bg-muted text-muted-foreground'>
                          <tr>
                            <th className='px-2 py-1.5'>物料</th>
                            <th className='px-2 py-1.5 text-right'>账面库存</th>
                            <th className='px-2 py-1.5 text-right'>可用库存</th>
                            <th className='px-2 py-1.5 text-right'>毛需求</th>
                            <th className='px-2 py-1.5 text-right'>
                              建议备料/发货
                            </th>
                            <th className='px-2 py-1.5 text-right'>库存缺口</th>
                            <th className='px-2 py-1.5'>仓库动作</th>
                          </tr>
                        </thead>
                        <tbody className='divide-y'>
                          {activeRunDetail.purchaseSuggestions
                            .filter((s) => s.lockedStockQty > 0)
                            .slice(0, 300)
                            .map((s) => {
                              const gap = Math.max(
                                0,
                                s.grossRequirement - s.lockedStockQty,
                              );
                              return (
                                <tr key={`wh-${s.materialCode}`}>
                                  <td className='px-2 py-1.5'>
                                    <div className='font-medium'>
                                      {s.materialCode}
                                    </div>
                                    <div className='text-[11px] text-muted-foreground'>
                                      {s.materialName}
                                    </div>
                                  </td>
                                  <td className='px-2 py-1.5 text-right'>
                                    {fmtNum(s.currentStock)}
                                  </td>
                                  <td className='px-2 py-1.5 text-right'>
                                    {fmtNum(s.effectiveAvailable)}
                                  </td>
                                  <td className='px-2 py-1.5 text-right'>
                                    <button
                                      type='button'
                                      onClick={() => setDemandSourceTarget(s)}
                                      className='cursor-pointer font-semibold text-primary underline decoration-dotted underline-offset-4 hover:decoration-solid'
                                      title='点击钻取毛需求数据源（销售订单 / 备货需求 / BOM 展开明细）'
                                    >
                                      {fmtNum(s.grossRequirement)}
                                    </button>
                                  </td>
                                  <td className='px-2 py-1.5 text-right font-semibold text-primary'>
                                    {fmtNum(s.lockedStockQty)}
                                  </td>
                                  <td className='px-2 py-1.5 text-right'>
                                    {gap > 0 ? fmtNum(gap) : '—'}
                                  </td>
                                  <td className='px-2 py-1.5'>
                                    {gap > 0
                                      ? '部分备料，缺口转采购/生产'
                                      : '全额锁库，按项目备料发货'}
                                  </td>
                                </tr>
                              );
                            })}
                        </tbody>
                      </table>
                    </CardContent>
                  </Card>

                  {/* 生产工单建议（有 BOM 的自制件 / 半成品 / 成品冲减库存后的缺口） */}
                  <Card>
                    <CardHeader>
                      <CardTitle className='text-base'>
                        生产工单建议（半成品 / 成品冲减库存后需自制数量）
                      </CardTitle>
                    </CardHeader>
                    <CardContent className='max-h-[420px] overflow-auto'>
                      <table className='w-full min-w-[820px] text-left text-xs'>
                        <thead className='sticky top-0 bg-muted text-muted-foreground'>
                          <tr>
                            <th className='px-2 py-1.5'>自制物料</th>
                            <th className='px-2 py-1.5 text-right'>层级</th>
                            <th className='px-2 py-1.5 text-right'>
                              先用库存冲减
                            </th>
                            <th className='px-2 py-1.5 text-right'>
                              建议生产数量
                            </th>
                            <th className='px-2 py-1.5 text-right'>
                              提前期(天)
                            </th>
                            <th className='px-2 py-1.5'>来源需求</th>
                          </tr>
                        </thead>
                        <tbody className='divide-y'>
                          {(
                            (activeRunDetail.summary.productionOrders as
                              | readonly {
                                  readonly materialCode: string;
                                  readonly materialName: string;
                                  readonly level: number;
                                  readonly makeQty: number;
                                  readonly stockUsedQty: number;
                                  readonly leadTimeDays: number;
                                  readonly sourceParents: readonly string[];
                                }[]
                              | undefined) ?? []
                          ).map((m) => (
                            <tr key={`mo-${m.materialCode}`}>
                              <td className='px-2 py-1.5'>
                                <div className='font-medium'>
                                  {m.materialCode}
                                </div>
                                <div className='text-[11px] text-muted-foreground'>
                                  {m.materialName}
                                </div>
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                L{m.level}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {fmtNum(m.stockUsedQty)}
                              </td>
                              <td className='px-2 py-1.5 text-right font-semibold text-primary'>
                                {fmtNum(m.makeQty)}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {m.leadTimeDays}
                              </td>
                              <td className='px-2 py-1.5'>
                                {m.sourceParents.join('、')}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </CardContent>
                  </Card>
                </>
              )}
            </div>
          )}

          {/* ==================== TAB 3: 母子件关联管理与 BOM Diff ==================== */}
          {activeTab === 'bom' && (
            <div className='space-y-4'>
              {/* 全量母子件关联浏览与反查表 */}
              <Card>
                <CardHeader className='space-y-2'>
                  <div className='flex flex-wrap items-center justify-between gap-2'>
                    <CardTitle className='text-base'>
                      母子件关联总库（YS 标准/项目 BOM + 本地工程补录，共{' '}
                      {bomRelData?.total ?? 0} 条关联边）
                    </CardTitle>
                    <div className='flex items-center gap-2'>
                      <Input
                        className='w-72'
                        placeholder='搜项目号、母件编码/名称、或子件编码/名称…'
                        value={bomRelSearch}
                        onChange={(e) => {
                          setBomRelSearch(e.target.value);
                          setBomRelPage(1);
                        }}
                      />
                      <Button
                        size='sm'
                        variant='outline'
                        onClick={bomRelationsQuery.reload}
                      >
                        <RefreshCwIcon className='size-3.5' aria-hidden />
                        刷新
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className='space-y-3'>
                  <div className='max-h-[68vh] overflow-auto rounded-md border'>
                    <table className='w-full min-w-[1160px] text-left text-xs'>
                      <thead className='sticky top-0 z-10 border-b bg-muted text-muted-foreground'>
                        <tr>
                          <th className='px-2 py-1.5'>来源</th>
                          <th className='px-2 py-1.5'>关联项目 (WBS)</th>
                          <th className='px-2 py-1.5'>母件编码 / 名称</th>
                          <th className='px-2 py-1.5'>子件编码 / 名称</th>
                          <th className='px-2 py-1.5 text-right'>单耗</th>
                          <th className='px-2 py-1.5 text-right'>损耗率</th>
                          <th className='px-2 py-1.5'>版本 / 属性</th>
                        </tr>
                      </thead>
                      <tbody className='divide-y'>
                        {(bomRelData?.rows ?? []).length === 0 ? (
                          <tr>
                            <td
                              colSpan={7}
                              className='px-3 py-6 text-center text-muted-foreground'
                            >
                              暂无匹配的母子件关联记录，可在下方直接录入并保存工程母子件关联。
                            </td>
                          </tr>
                        ) : (
                          (bomRelData?.rows ?? []).map((rel) => (
                            <tr key={rel.id} className='hover:bg-muted/30'>
                              <td className='px-2 py-1.5'>
                                <StatusBadge
                                  tone={
                                    rel.source === 'engineering_snapshot'
                                      ? 'info'
                                      : 'neutral'
                                  }
                                >
                                  {rel.source === 'engineering_snapshot'
                                    ? '本地补录'
                                    : 'YS BOM'}
                                </StatusBadge>
                              </td>
                              <td className='px-2 py-1.5 font-mono text-[11px]'>
                                {rel.projectCode || '通用标准'}
                              </td>
                              <td className='px-2 py-1.5'>
                                <div className='font-medium'>
                                  {rel.parentCode}
                                </div>
                                <div className='max-w-44 truncate text-[11px] text-muted-foreground'>
                                  {rel.parentName}
                                </div>
                              </td>
                              <td className='px-2 py-1.5'>
                                <div className='font-medium'>
                                  {rel.componentCode}
                                </div>
                                <div className='max-w-48 truncate text-[11px] text-muted-foreground'>
                                  {rel.componentName}
                                </div>
                              </td>
                              <td className='px-2 py-1.5 text-right font-medium'>
                                {fmtNum(rel.unitQty)}
                              </td>
                              <td className='px-2 py-1.5 text-right'>
                                {fmtPct(rel.scrapRate * 100)}
                              </td>
                              <td className='px-2 py-1.5 text-[11px] text-muted-foreground'>
                                {rel.versionOrStatus}
                                {rel.isVirtual ? ' · 虚拟件' : ''}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                  {(bomRelData?.totalPages ?? 1) > 1 && (
                    <div className='flex items-center justify-between border-t pt-2 text-xs text-muted-foreground'>
                      <span>
                        第 {bomRelData?.page ?? 1} /{' '}
                        {bomRelData?.totalPages ?? 1} 页（共{' '}
                        {bomRelData?.total ?? 0} 条）
                      </span>
                      <div className='flex gap-1.5'>
                        <Button
                          size='sm'
                          variant='outline'
                          disabled={(bomRelData?.page ?? 1) <= 1}
                          onClick={() =>
                            setBomRelPage((p) => Math.max(1, p - 1))
                          }
                        >
                          上一页
                        </Button>
                        <Button
                          size='sm'
                          variant='outline'
                          disabled={
                            (bomRelData?.page ?? 1) >=
                            (bomRelData?.totalPages ?? 1)
                          }
                          onClick={() =>
                            setBomRelPage((p) =>
                              Math.min(bomRelData?.totalPages ?? 1, p + 1),
                            )
                          }
                        >
                          下一页
                        </Button>
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>

              <div className='grid gap-4 lg:grid-cols-2'>
                <Card>
                  <CardHeader>
                    <CardTitle className='text-base'>
                      导入工程/订单 BOM 草稿（ETO 报价前即可测算与留痕）
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-3'>
                    <div className='grid gap-2 sm:grid-cols-2'>
                      <Input
                        placeholder='母件编码（如 0408063）'
                        value={bomParentCode}
                        onChange={(e) => setBomParentCode(e.target.value)}
                      />
                      <Input
                        placeholder='母件名称（如 泄压口成套）'
                        value={bomParentName}
                        onChange={(e) => setBomParentName(e.target.value)}
                      />
                      <Input
                        placeholder='关联项目编码（可选）'
                        value={bomProjectCode}
                        onChange={(e) => setBomProjectCode(e.target.value)}
                      />
                      <Input
                        placeholder='版本号（如 V1.0 / V1.1）'
                        value={bomVersionLabel}
                        onChange={(e) => setBomVersionLabel(e.target.value)}
                      />
                    </div>
                    <div className='space-y-1'>
                      <div className='text-xs text-muted-foreground'>
                        粘贴子件 CSV（每行：
                        <code>子件编码,子件名称,单耗,损耗率%,单价</code>）
                      </div>
                      <textarea
                        className='min-h-32 w-full rounded-md border bg-background p-2 font-mono text-xs'
                        value={bomCsvText}
                        onChange={(e) => setBomCsvText(e.target.value)}
                      />
                    </div>
                    <PendingButton
                      busy={bomSaving}
                      pendingLabel='保存快照中…'
                      onClick={() => void handleImportBomSnapshot()}
                    >
                      <PlusIcon className='size-4' aria-hidden />
                      保存工程 BOM 版本快照
                    </PendingButton>

                    <div className='space-y-2 border-t pt-3'>
                      <div className='text-xs font-medium text-muted-foreground'>
                        已保存版本快照（{snapshots.length}）
                      </div>
                      {snapshots.map((s) => (
                        <div
                          key={s.id}
                          className='flex items-center justify-between rounded-md border p-2 text-xs'
                        >
                          <div>
                            <div className='font-medium'>
                              {s.parentMaterialCode} · {s.versionLabel}{' '}
                              <span className='text-muted-foreground'>
                                ({s.lineCount} 行 · 预估{' '}
                                {fmtMoney(s.totalEstimatedCost)})
                              </span>
                            </div>
                            <div className='text-[11px] text-muted-foreground'>
                              {s.snapshotCode}
                              {s.projectCode ? ` · 项目 ${s.projectCode}` : ''}
                            </div>
                          </div>
                          <Button
                            size='sm'
                            variant='outline'
                            onClick={() => {
                              setSimSnapshotId(s.id);
                              void handleRunSimulation({
                                scope: s.projectCode
                                  ? 'project'
                                  : 'sales_order',
                                targetCode: s.projectCode || '',
                                snapshotId: s.id,
                              });
                            }}
                          >
                            用此版跑 MRP
                          </Button>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle className='text-base'>
                      工程变更 BOM 版本 Diff 与毛利率波动测算
                    </CardTitle>
                  </CardHeader>
                  <CardContent className='space-y-3'>
                    <div className='grid gap-2 sm:grid-cols-3'>
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs'
                        value={diffFromId}
                        onChange={(e) => setDiffFromId(e.target.value)}
                      >
                        <option value=''>选择旧版本…</option>
                        {snapshots.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.parentMaterialCode} {s.versionLabel}
                          </option>
                        ))}
                      </select>
                      <select
                        className='h-9 rounded-md border bg-background px-2 text-xs'
                        value={diffToId}
                        onChange={(e) => setDiffToId(e.target.value)}
                      >
                        <option value=''>选择新版本…</option>
                        {snapshots.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.parentMaterialCode} {s.versionLabel}
                          </option>
                        ))}
                      </select>
                      <Input
                        type='number'
                        placeholder='参考不含税收入'
                        value={diffRefRev}
                        onChange={(e) => setDiffRefRev(e.target.value)}
                      />
                    </div>
                    <PendingButton
                      busy={diffLoading}
                      pendingLabel='对比计算中…'
                      onClick={() => void handleCompareSnapshots()}
                    >
                      <GitCompareIcon className='size-4' aria-hidden />
                      对比两版差异与毛利波动
                    </PendingButton>

                    {diffResult && (
                      <div className='space-y-3 border-t pt-3'>
                        <div className='grid grid-cols-3 gap-2 rounded-md bg-muted/40 p-2.5 text-xs'>
                          <div>
                            <div className='text-muted-foreground'>
                              物料成本差额
                            </div>
                            <div
                              className={`text-base font-bold ${diffResult.totalCostDelta > 0 ? 'text-destructive' : 'text-emerald-600'}`}
                            >
                              {diffResult.totalCostDelta > 0 ? '+' : ''}
                              {fmtMoney(diffResult.totalCostDelta)}
                            </div>
                          </div>
                          <div>
                            <div className='text-muted-foreground'>
                              毛利率波动
                            </div>
                            <div
                              className={`text-base font-bold ${(diffResult.marginImpactPct ?? 0) < 0 ? 'text-destructive' : 'text-emerald-600'}`}
                            >
                              {diffResult.marginImpactPct !== null
                                ? `${diffResult.marginImpactPct > 0 ? '+' : ''}${diffResult.marginImpactPct}%`
                                : '—'}
                            </div>
                          </div>
                          <div>
                            <div className='text-muted-foreground'>
                              变更项统计
                            </div>
                            <div className='font-medium'>
                              +{diffResult.addedCount} / -
                              {diffResult.removedCount} / 改{' '}
                              {diffResult.changedCount}
                            </div>
                          </div>
                        </div>
                        <div className='max-h-72 overflow-auto'>
                          <table className='w-full text-left text-xs'>
                            <thead className='border-b text-muted-foreground'>
                              <tr>
                                <th className='py-1.5'>子件</th>
                                <th className='py-1.5'>变更</th>
                                <th className='py-1.5 text-right'>
                                  旧 → 新用量
                                </th>
                                <th className='py-1.5 text-right'>成本差额</th>
                              </tr>
                            </thead>
                            <tbody className='divide-y'>
                              {diffResult.items.map((item) => (
                                <tr key={item.componentCode}>
                                  <td className='py-1.5'>
                                    {item.componentCode} · {item.componentName}
                                  </td>
                                  <td className='py-1.5'>
                                    <StatusBadge
                                      tone={
                                        item.changeType === 'added'
                                          ? 'warning'
                                          : item.changeType === 'removed'
                                            ? 'success'
                                            : item.changeType === 'changed'
                                              ? 'info'
                                              : 'neutral'
                                      }
                                    >
                                      {item.changeType}
                                    </StatusBadge>
                                  </td>
                                  <td className='py-1.5 text-right'>
                                    {fmtNum(item.fromQty)} →{' '}
                                    {fmtNum(item.toQty)}
                                  </td>
                                  <td className='py-1.5 text-right font-medium'>
                                    {item.costDelta > 0 ? '+' : ''}
                                    {fmtMoney(item.costDelta)}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          )}

          {/* ==================== TAB 4: 物料 MRP 策略与专用件 ==================== */}
          {activeTab === 'policies' && (
            <Card>
              <CardHeader className='flex flex-row flex-wrap items-center justify-between gap-2'>
                <CardTitle className='text-base'>
                  物料 MOQ / MPQ / 安全库存 / 专用件呆滞折算策略
                </CardTitle>
                <PendingButton
                  size='sm'
                  variant='outline'
                  busy={polInferring}
                  pendingLabel='扫描历史采购单中…'
                  onClick={() => void handleInferPolicies()}
                >
                  <SparklesIcon className='size-3.5' aria-hidden />
                  从历史采购单自动推断基准单价
                </PendingButton>
              </CardHeader>
              <CardContent className='space-y-4'>
                <div className='grid gap-2 rounded-md border bg-muted/20 p-3 sm:grid-cols-4 lg:grid-cols-8'>
                  <Input
                    placeholder='物料编码*'
                    value={polCode}
                    onChange={(e) => setPolCode(e.target.value)}
                  />
                  <Input
                    placeholder='物料名称'
                    value={polName}
                    onChange={(e) => setPolName(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='MOQ'
                    value={polMoq}
                    onChange={(e) => setPolMoq(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='MPQ 包装倍量'
                    value={polMpq}
                    onChange={(e) => setPolMpq(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='安全库存'
                    value={polSafety}
                    onChange={(e) => setPolSafety(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='基准单价(¥)'
                    value={polPrice}
                    onChange={(e) => setPolPrice(e.target.value)}
                  />
                  <label className='flex items-center gap-1.5 text-xs'>
                    <Checkbox
                      checked={polDedicated}
                      onCheckedChange={(v) => setPolDedicated(Boolean(v))}
                    />
                    专用件(算呆滞)
                  </label>
                  <PendingButton
                    size='sm'
                    busy={polSaving}
                    pendingLabel='保存中…'
                    onClick={() => void handleSavePolicy()}
                  >
                    保存策略
                  </PendingButton>
                </div>

                <div className='overflow-x-auto'>
                  <table className='w-full text-left text-xs'>
                    <thead className='border-b bg-muted/40 text-muted-foreground'>
                      <tr>
                        <th className='px-2 py-2'>物料编码 / 名称</th>
                        <th className='px-2 py-2'>属性</th>
                        <th className='px-2 py-2 text-right'>MOQ / MPQ</th>
                        <th className='px-2 py-2 text-right'>安全库存</th>
                        <th className='px-2 py-2 text-right'>提前期(天)</th>
                        <th className='px-2 py-2 text-right'>基准不含税价</th>
                        <th className='px-2 py-2 text-right'>呆滞折算系数</th>
                        <th className='px-2 py-2 text-right'>操作</th>
                      </tr>
                    </thead>
                    <tbody className='divide-y'>
                      {policies.length === 0 ? (
                        <tr>
                          <td
                            colSpan={8}
                            className='px-3 py-6 text-center text-muted-foreground'
                          >
                            暂无自定义物料策略，可点击右上角「从历史采购单自动推断基准单价」一键初始化。
                          </td>
                        </tr>
                      ) : (
                        policies.map((p) => (
                          <tr key={p.id} className='hover:bg-muted/30'>
                            <td className='px-2 py-2'>
                              <div className='font-medium'>
                                {p.materialCode}
                              </div>
                              <div className='text-[11px] text-muted-foreground'>
                                {p.materialName || '—'}
                              </div>
                            </td>
                            <td className='px-2 py-2'>
                              {p.isDedicated ? (
                                <StatusBadge tone='warning'>专用件</StatusBadge>
                              ) : (
                                <StatusBadge tone='neutral'>通用件</StatusBadge>
                              )}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              {p.moq} / {p.mpq}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              {p.safetyStock}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              {p.leadTimeDays}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              {fmtMoney(p.defaultUnitPrice)}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              {Math.round(p.obsolescenceRate * 100)}%
                            </td>
                            <td className='px-2 py-2 text-right'>
                              <Button
                                size='sm'
                                variant='ghost'
                                onClick={() => void handleDeletePolicy(p.id)}
                              >
                                <Trash2Icon className='size-3.5 text-destructive' />
                              </Button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}

          {/* ==================== TAB 5: 软预留锁库池 ==================== */}
          {activeTab === 'reservations' && (
            <Card>
              <CardHeader>
                <CardTitle className='flex items-center gap-2 text-base'>
                  <LayersIcon className='size-4' aria-hidden />
                  平台软预留锁库池（防止多个在制项目“一料多占”）
                </CardTitle>
              </CardHeader>
              <CardContent className='space-y-4'>
                <div className='grid gap-2 rounded-md border bg-muted/20 p-3 sm:grid-cols-3 lg:grid-cols-6'>
                  <Input
                    placeholder='项目编码（如 IMX2604...）'
                    value={resProject}
                    onChange={(e) => setResProject(e.target.value)}
                  />
                  <Input
                    placeholder='销售订单号（可选）'
                    value={resOrder}
                    onChange={(e) => setResOrder(e.target.value)}
                  />
                  <Input
                    placeholder='锁定物料编码*'
                    value={resMatCode}
                    onChange={(e) => setResMatCode(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='锁库数量*'
                    value={resQty}
                    onChange={(e) => setResQty(e.target.value)}
                  />
                  <Input
                    type='number'
                    placeholder='优先级(越小越优先)'
                    value={resPriority}
                    onChange={(e) => setResPriority(e.target.value)}
                  />
                  <PendingButton
                    size='sm'
                    busy={resSaving}
                    pendingLabel='锁库中…'
                    onClick={() => void handleCreateReservation()}
                  >
                    <LockIcon className='size-3.5' aria-hidden />
                    新增软预留
                  </PendingButton>
                </div>

                <div className='overflow-x-auto'>
                  <table className='w-full text-left text-xs'>
                    <thead className='border-b bg-muted/40 text-muted-foreground'>
                      <tr>
                        <th className='px-2 py-2'>预留单号</th>
                        <th className='px-2 py-2'>占用项目 / 订单</th>
                        <th className='px-2 py-2'>锁定物料</th>
                        <th className='px-2 py-2 text-right'>锁定数量</th>
                        <th className='px-2 py-2 text-right'>优先级</th>
                        <th className='px-2 py-2'>状态</th>
                        <th className='px-2 py-2 text-right'>操作</th>
                      </tr>
                    </thead>
                    <tbody className='divide-y'>
                      {reservations.length === 0 ? (
                        <tr>
                          <td
                            colSpan={7}
                            className='px-3 py-6 text-center text-muted-foreground'
                          >
                            暂无软预留记录。新增后，其他项目跑 MRP
                            时将自动从可用量中扣减已锁库存。
                          </td>
                        </tr>
                      ) : (
                        reservations.map((r) => (
                          <tr key={r.id} className='hover:bg-muted/30'>
                            <td className='px-2 py-2 font-mono'>
                              {r.reservationCode}
                            </td>
                            <td className='px-2 py-2'>
                              {r.projectCode || r.salesOrderCode || '—'}
                            </td>
                            <td className='px-2 py-2'>
                              {r.materialCode}{' '}
                              {r.materialName ? `· ${r.materialName}` : ''}
                            </td>
                            <td className='px-2 py-2 text-right font-medium'>
                              {fmtNum(r.reservedQty)}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              P{r.priority}
                            </td>
                            <td className='px-2 py-2'>
                              {r.status === 'active' ? (
                                <StatusBadge tone='info'>锁定中</StatusBadge>
                              ) : (
                                <StatusBadge tone='neutral'>已释放</StatusBadge>
                              )}
                            </td>
                            <td className='px-2 py-2 text-right'>
                              <Button
                                size='sm'
                                variant='outline'
                                onClick={() => void handleToggleReservation(r)}
                              >
                                {r.status === 'active' ? (
                                  <>
                                    <UnlockIcon
                                      className='size-3'
                                      aria-hidden
                                    />
                                    释放
                                  </>
                                ) : (
                                  <>
                                    <LockIcon className='size-3' aria-hidden />
                                    激活
                                  </>
                                )}
                              </Button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}
          <MrpFormulaGuideDialog
            open={formulaGuideOpen}
            onOpenChange={setFormulaGuideOpen}
            redlinePct={redlinePct}
            overheadPct={overheadPct}
          />

          <ProjectFormulaAuditDialog
            target={auditRow}
            redlinePct={redlinePct}
            overheadPct={overheadPct}
            onMaintainBom={(t) => {
              const code = t.projectCode || t.salesOrderCodes[0] || '';
              setBomProjectCode(t.projectCode || '');
              setBomParentCode(code);
              setBomParentName(t.customerName || '');
              setBomRelSearch(code);
              setActiveTab('bom');
            }}
            onClose={() => setAuditRow(null)}
          />

          <MrpDemandSourceDialog
            target={demandSourceTarget}
            runId={activeRunDetail?.run.id}
            runCode={activeRunDetail?.run.runCode}
            onClose={() => setDemandSourceTarget(null)}
          />
        </PageContainer>
      </RouteChildPage>
      <Outlet />
    </>
  );
}
