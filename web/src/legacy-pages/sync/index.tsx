import { useApiClient, useToaster } from '@nocobase/app-client';
import type { ColumnDef, PaginationState } from '@tanstack/react-table';
import {
  AlertTriangleIcon,
  ArrowLeftIcon,
  ArrowUpRightIcon,
  BellRingIcon,
  CheckCircle2Icon,
  ClockIcon,
  Columns3Icon,
  DatabaseIcon,
  DownloadIcon,
  GitForkIcon,
  LayersIcon,
  PlayIcon,
  RefreshCwIcon,
  RotateCcwIcon,
  SearchIcon,
  Settings2Icon,
  ShieldCheckIcon,
  SquareIcon,
  UsersIcon,
} from 'lucide-react';
import {
  type ReactElement,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react';
import { Outlet, useNavigate, useSearchParams } from 'react-router';
import { DataTable } from '#components/data-table';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
import { PendingButton } from '#components/pending-button';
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
import { Switch } from '#components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '#components/ui/tabs';
import { Textarea } from '#components/ui/textarea';
import { useListData } from '#hooks/use-list-data';
import { YsJoinExportDialog } from './join-export-dialog.js';
import { YsEngineeringTopologyView } from './topology-view.js';

interface EffectiveSettings {
  readonly devOpenApiEnabled: boolean;
  readonly syncSource: 'mock' | 'openapi';
  readonly effectiveSource: 'mock' | 'openapi';
  readonly qpsLimit: number;
  readonly maxPagesPerRun: number;
  readonly pageSize: number;
  readonly autoNotifyOnAnomaly: boolean;
  readonly autoSyncEnabled: boolean;
  readonly defaultIntervalMinutes: number;
  readonly nodeEnv: string;
  readonly credentialsConfigured: boolean;
  readonly baseUrl: string;
  readonly tenantId: string;
  readonly guardReason: string;
  readonly updatedAt: string;
}

interface DomainGroupSummary {
  readonly key: string;
  readonly title: string;
  readonly subtitle: string;
  readonly defaultRole: string;
  readonly defaultRoleTitle: string;
  readonly unitCount: number;
  readonly apiCount: number;
  readonly localRows: number;
  readonly openAnomalies: number;
  readonly openSyncErrors: number;
  readonly openDataHealthIssues: number;
}

interface AuthorizedApiItem {
  readonly seq: number;
  readonly name: string;
  readonly method: 'GET' | 'POST';
  readonly proxyPath: string;
  readonly gatewayPath: string;
  readonly categoryPath: string;
  readonly role: 'list' | 'detail' | 'tree' | 'query';
  readonly newlyAdded: boolean;
}

interface CapabilityUnitItem {
  readonly unitKey: string;
  readonly title: string;
  readonly domainGroup: string;
  readonly erpModule: string;
  readonly businessPurpose: string;
  readonly ownerRole: string;
  readonly ownerRoleTitle: string;
  readonly requireProjectCode: boolean;
  readonly extraParamsHint: string | null;
  readonly apiCount: number;
  readonly apis: readonly AuthorizedApiItem[];
  readonly upstreamUnits: readonly { unitKey: string; title: string }[];
  readonly downstreamUnits: readonly { unitKey: string; title: string }[];
  readonly localRows: number;
  readonly remoteTotal: number | null;
  readonly syncMode: string;
  readonly syncPhase: 'idle' | 'backfilling' | 'incremental';
  readonly cursor: string | null;
  readonly lastSyncedAt: string | null;
  readonly status: string;
  readonly lastError: string | null;
  readonly openAnomalies: number;
  readonly openSyncErrors: number;
  readonly openDataHealthIssues: number;
  readonly autoSyncEnabled: boolean;
  readonly intervalMinutes: number;
  readonly backfillNextPage: number;
  readonly backfillDone: boolean;
  readonly visibleColumns: readonly string[] | null;
  readonly extraParams: Readonly<Record<string, unknown>> | null;
  readonly lastRunMessage: string | null;
  readonly lastRunAt: string | null;
  readonly nextRunAt: string | null;
}

interface CatalogApiRow extends AuthorizedApiItem {
  readonly unitKey: string;
  readonly unitTitle: string;
  readonly domainGroup: string;
  readonly erpModule: string;
  readonly businessPurpose: string;
  readonly ownerRole: string;
  readonly ownerRoleTitle: string;
}

interface CatalogOverviewResponse {
  readonly data: {
    readonly settings: EffectiveSettings;
    readonly totals: {
      readonly totalAuthorizedApis: number;
      readonly totalUnits: number;
      readonly syncedUnits: number;
      readonly totalLocalRows: number;
      readonly openAnomalies: number;
      readonly openSyncErrors: number;
      readonly openDataHealthIssues: number;
      readonly orgMembersCount: number;
      readonly autoSyncEnabledUnits: number;
    };
    readonly domainGroups: readonly DomainGroupSummary[];
    readonly units: readonly CapabilityUnitItem[];
    readonly apis: readonly CatalogApiRow[];
  };
}

interface SyncedRecordItem {
  readonly id: string;
  readonly domainGroup: string;
  readonly unitKey: string;
  readonly unitTitle: string;
  readonly rowUid: string;
  readonly docCode: string;
  readonly docDate: string | null;
  readonly pubts: string | null;
  readonly status: string | null;
  readonly orgName: string | null;
  readonly partnerName: string | null;
  readonly projectCode: string | null;
  readonly ownerName: string | null;
  readonly materialCode: string | null;
  readonly materialName: string | null;
  readonly qty: number;
  readonly amount: number;
  readonly isMock: boolean;
  readonly rawPayload: string | null;
  readonly syncedAt: string;
}

interface UnitFieldOption {
  readonly key: string;
  readonly label: string;
  readonly source: 'standard' | 'raw';
  readonly defaultVisible: boolean;
  readonly sample: string;
}

interface UnitFieldCatalogResponse {
  readonly data: {
    readonly unitKey: string;
    readonly unitTitle: string;
    readonly sampleCount: number;
    readonly visibleColumns: readonly string[];
    readonly fields: readonly UnitFieldOption[];
  };
}

interface OrgMemberItem {
  readonly id: string;
  readonly ysMemberKey: string;
  readonly staffCode: string | null;
  readonly name: string;
  readonly deptName: string | null;
  readonly orgName: string | null;
  readonly ysRoleNames: string | null;
  readonly businessRole: string;
  readonly businessRoleTitle: string;
  readonly nocobaseUserId: string | null;
  readonly nocobaseUserName: string | null;
  readonly notifyEnabled: boolean;
  readonly isMock: boolean;
  readonly syncedAt: string;
}

interface LocalUserOption {
  readonly id: string;
  readonly displayName: string;
  readonly username: string;
  readonly email: string;
}

interface OrgMembersResponse {
  readonly data: {
    readonly rows: readonly OrgMemberItem[];
    readonly total: number;
    readonly localUsers: readonly LocalUserOption[];
  };
}

interface AnomalyItem {
  readonly id: string;
  readonly ruleCode: string;
  readonly category: 'sync_error' | 'data_health';
  readonly severity: 'high' | 'medium' | 'low';
  readonly domainGroup: string;
  readonly unitKey: string;
  readonly unitTitle: string;
  readonly docCode: string | null;
  readonly projectCode: string | null;
  readonly title: string;
  readonly detail: string;
  readonly upstreamImpact: string;
  readonly downstreamImpact: string;
  readonly ownerRole: string;
  readonly ownerRoleTitle: string;
  readonly ownerName: string | null;
  readonly assigneeUserId: string | null;
  readonly assigneeUserName: string | null;
  readonly notificationStatus: 'pending' | 'sent' | 'skipped';
  readonly notifiedAt: string | null;
  readonly status: 'open' | 'resolved';
  readonly detectedAt: string;
  readonly updatedAt: string;
}

interface SyncLogItem {
  readonly id: string;
  readonly batchNo: string;
  readonly domain: string;
  readonly mode: string;
  readonly status: string;
  readonly recordCount: number;
  readonly durationMs: number;
  readonly message: string | null;
  readonly createdAt: string;
}

interface ListEnvelope<T> {
  readonly data: readonly T[];
  readonly meta: {
    readonly page: number;
    readonly pageSize: number;
    readonly total: number;
  };
}

interface BackgroundJobUnitProgress {
  readonly unitKey: string;
  readonly unitTitle: string;
  readonly status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped';
  readonly backfillDone: boolean;
  readonly backfillNextPage: number;
  readonly localRows: number;
  readonly remoteTotal: number | null;
  readonly fetched: number;
  readonly message: string;
}

interface BackgroundJobSnapshot {
  readonly jobId: string | null;
  readonly status: 'idle' | 'running' | 'completed' | 'cancelled';
  readonly mode: 'until_all_done' | 'single_pass';
  readonly scope: 'all' | 'unfinished' | 'domainGroup' | 'units';
  readonly round: number;
  readonly pagesPerCycle: number;
  readonly totalUnits: number;
  readonly completedUnits: number;
  readonly failedUnits: number;
  readonly remainingUnits: number;
  readonly currentUnitKey: string | null;
  readonly currentUnitTitle: string | null;
  readonly totalFetched: number;
  readonly totalInserted: number;
  readonly totalUpdated: number;
  readonly totalSkippedRows: number;
  readonly startedAt: string | null;
  readonly finishedAt: string | null;
  readonly updatedAt: string;
  readonly message: string;
  readonly unitProgress: readonly BackgroundJobUnitProgress[];
}

const ROLE_OPTIONS = [
  { value: 'pm', label: '项目经理 / PMO' },
  { value: 'sales', label: '营销与商务专员' },
  { value: 'buyer', label: '采购与供应链专员' },
  { value: 'warehouse', label: '仓储与发料主管' },
  { value: 'mfg', label: '生产委外与质检主管' },
  { value: 'finance', label: '财务核算会计' },
  { value: 'admin', label: '系统与主数据管理员' },
] as const;

const INTERVAL_OPTIONS = [
  { value: 15, label: '每 15 分钟' },
  { value: 30, label: '每 30 分钟' },
  { value: 60, label: '每 1 小时' },
  { value: 120, label: '每 2 小时' },
  { value: 360, label: '每 6 小时' },
  { value: 720, label: '每 12 小时' },
  { value: 1440, label: '每天 1 次' },
] as const;

const DEFAULT_RECORD_VISIBLE_COLUMNS = [
  'unitTitle',
  'docCode',
  'projectCode',
  'partnerName',
  'materialName',
  'qty',
  'amount',
  'pubts',
] as const;

const RECORD_FILTER_FIELD_OPTIONS = [
  { value: 'docCode', label: '单据 / 档案编码' },
  { value: 'projectCode', label: '项目编码' },
  { value: 'partnerName', label: '往来单位 / 部门' },
  { value: 'materialName', label: '物料 / 名称摘要' },
  { value: 'materialCode', label: '物料编码' },
  { value: 'status', label: '单据状态' },
  { value: 'orgName', label: '组织名称' },
  { value: 'ownerName', label: '经办人 / 制单人' },
  { value: 'docDate', label: '单据日期' },
] as const;

function formatMoney(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return '—';
  return `¥${amount.toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return '尚未同步';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('zh-CN');
}

function escapeCsvCell(value: unknown): string {
  if (value === null || value === undefined) return '';
  let str =
    typeof value === 'string'
      ? value
      : typeof value === 'number' || typeof value === 'boolean'
        ? String(value)
        : '';
  if (/^[=@\t\r]/u.test(str)) {
    str = `'${str}`;
  }
  if (/[",\r\n]/u.test(str)) {
    return `"${str.replace(/"/gu, '""')}"`;
  }
  return str;
}

function downloadClientCsv(
  filename: string,
  headers: readonly string[],
  rows: readonly (readonly unknown[])[],
): void {
  const lines = [
    headers.map(escapeCsvCell).join(','),
    ...rows.map((row) => row.map(escapeCsvCell).join(',')),
  ];
  const blob = new Blob([`\uFEFF${lines.join('\r\n')}`], {
    type: 'text/csv;charset=utf-8;',
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function formatShortTime(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function extractRawFieldValue(
  rawPayload: string | null,
  fieldKey: string,
): string {
  if (!rawPayload) return '—';
  try {
    const parsed = JSON.parse(rawPayload) as Record<string, unknown>;
    const obj =
      parsed &&
      typeof parsed === 'object' &&
      'line' in parsed &&
      parsed.line &&
      typeof parsed.line === 'object'
        ? {
            ...(parsed.head && typeof parsed.head === 'object'
              ? (parsed.head as Record<string, unknown>)
              : {}),
            ...(parsed.line as Record<string, unknown>),
          }
        : parsed;
    const val = obj[fieldKey];
    if (val === null || val === undefined || val === '') return '—';
    if (typeof val === 'string') return val;
    if (typeof val === 'number' || typeof val === 'boolean') return String(val);
    if (typeof val === 'object' && !Array.isArray(val)) {
      const o = val as Record<string, unknown>;
      const text = o.zh_CN ?? o.zh_TW ?? o.en_US ?? o.name ?? o.code;
      if (typeof text === 'string' && text.trim()) return text;
    }
    return JSON.stringify(val).slice(0, 60);
  } catch {
    return '—';
  }
}

export default function SyncYsPage(): ReactElement {
  const api = useApiClient();
  const toaster = useToaster();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  // 通过 URL 参数管理当前页签与钻取筛选：
  // 1) 点击左侧菜单“YS 数据同步”(/sync) 会清空参数并立即返回业务表总览；
  // 2) 浏览器后退/前进和页内“返回”按钮可逐级回到钻取前视图。
  const tab = searchParams.get('tab') || 'units';
  const selectedGroup = searchParams.get('group') || 'all';
  const selectedUnitForRecords = searchParams.get('unit') || 'all';
  const projectFilter = searchParams.get('project') || '';
  const missingProjectOnly = searchParams.get('missingPrj') === '1';
  const anomalyUnitFilter = searchParams.get('anomalyUnit') || 'all';
  const anomalyStatus = searchParams.get('anomalyStatus') || 'open';
  const anomalyCategory = searchParams.get('anomalyCategory') || 'all';

  const updateViewParams = useCallback(
    (
      patch: Partial<{
        tab: string | null;
        group: string | null;
        unit: string | null;
        project: string | null;
        missingPrj: string | null;
        anomalyUnit: string | null;
        anomalyStatus: string | null;
        anomalyCategory: string | null;
      }>,
      replace = false,
    ): void => {
      const next = new URLSearchParams(searchParams);
      for (const [k, v] of Object.entries(patch)) {
        if (
          v === null ||
          v === '' ||
          (k === 'tab' && v === 'units') ||
          (k === 'group' && v === 'all') ||
          (k === 'unit' && v === 'all') ||
          (k === 'anomalyUnit' && v === 'all') ||
          (k === 'anomalyStatus' && v === 'open') ||
          (k === 'anomalyCategory' && v === 'all') ||
          (k === 'missingPrj' && v !== '1')
        ) {
          next.delete(k);
        } else {
          next.set(k, v);
        }
      }
      setSearchParams(next, { replace });
    },
    [searchParams, setSearchParams],
  );

  const [catalogSearch, setCatalogSearch] = useState('');
  const [unitStatusFilter, setUnitStatusFilter] = useState('all');
  const [unitQuickFilter, setUnitQuickFilter] = useState('all');
  const [recordSearch, setRecordSearch] = useState('');
  const [recordSourceFilter, setRecordSourceFilter] = useState<
    'all' | 'real' | 'mock'
  >('all');
  const [recordFilterField, setRecordFilterField] = useState('docCode');
  const [recordFilterValue, setRecordFilterValue] = useState('');
  const [columnSourceFilter, setColumnSourceFilter] = useState<
    'all' | 'standard' | 'raw' | 'selected'
  >('all');
  const [anomalySearch, setAnomalySearch] = useState('');
  const [logSearch, setLogSearch] = useState('');
  const [logStatusFilter, setLogStatusFilter] = useState('all');
  const [logDomainFilter, setLogDomainFilter] = useState('all');
  const [logModeFilter, setLogModeFilter] = useState('all');

  const [recordPage, setRecordPage] = useState<PaginationState>({
    pageIndex: 0,
    pageSize: 15,
  });
  const [anomalyPage, setAnomalyPage] = useState<PaginationState>({
    pageIndex: 0,
    pageSize: 10,
  });
  const [logPage, setLogPage] = useState<PaginationState>({
    pageIndex: 0,
    pageSize: 10,
  });

  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [inspectRecord, setInspectRecord] = useState<SyncedRecordItem | null>(
    null,
  );
  const [inspectAnomaly, setInspectAnomaly] = useState<AnomalyItem | null>(
    null,
  );

  // 全局 / 批量手动拉取弹窗状态
  const [batchDialogOpen, setBatchDialogOpen] = useState(false);
  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [batchMode, setBatchMode] = useState<'until_all_done' | 'single_pass'>(
    'until_all_done',
  );
  const [batchScope, setBatchScope] = useState<
    'unfinished' | 'all' | 'domainGroup'
  >('unfinished');
  const [batchPagesPerCycle, setBatchPagesPerCycle] = useState(5);
  const [dismissedJobId, setDismissedJobId] = useState<string | null>(null);

  // 单表配置弹窗状态
  const [configUnitKey, setConfigUnitKey] = useState<string | null>(null);
  const [draftAutoSync, setDraftAutoSync] = useState(false);
  const [draftInterval, setDraftInterval] = useState(60);
  const [draftExtraParamsText, setDraftExtraParamsText] = useState('');
  const [draftRangeStart, setDraftRangeStart] = useState('');
  const [draftRangeEnd, setDraftRangeEnd] = useState('');

  // 列配置弹窗状态
  const [columnDialogOpen, setColumnDialogOpen] = useState(false);
  const [columnFilterText, setColumnFilterText] = useState('');
  const [draftVisibleColumns, setDraftVisibleColumns] = useState<string[]>([]);

  const catalogQueryStr = useMemo(() => {
    const p = new URLSearchParams();
    if (selectedGroup !== 'all') p.set('domainGroup', selectedGroup);
    if (catalogSearch.trim()) p.set('q', catalogSearch.trim());
    return p.toString();
  }, [selectedGroup, catalogSearch]);

  const catalog = useListData<CatalogOverviewResponse>(
    `/sync/catalog${catalogQueryStr ? `?${catalogQueryStr}` : ''}`,
    { keepPreviousData: true },
  );

  // 全量单元列表（用于下拉选择与弹窗查找，不受当前搜索词影响）
  const allCatalog = useListData<CatalogOverviewResponse>('/sync/catalog', {
    keepPreviousData: true,
  });

  const recordsQueryStr = useMemo(() => {
    const p = new URLSearchParams({
      page: String(recordPage.pageIndex + 1),
      pageSize: String(recordPage.pageSize),
    });
    if (selectedGroup !== 'all') p.set('domainGroup', selectedGroup);
    if (selectedUnitForRecords !== 'all') {
      p.set('unitKey', selectedUnitForRecords);
    }
    if (projectFilter.trim()) {
      p.set('projectCode', projectFilter.trim());
    }
    if (missingProjectOnly) {
      p.set('missingProjectCode', 'true');
    }
    if (recordSourceFilter !== 'all') {
      p.set('source', recordSourceFilter);
    }
    if (recordFilterValue.trim()) {
      p.set('filterField', recordFilterField);
      p.set('filterValue', recordFilterValue.trim());
    }
    if (recordSearch.trim()) p.set('q', recordSearch.trim());
    return p.toString();
  }, [
    recordPage,
    selectedGroup,
    selectedUnitForRecords,
    projectFilter,
    missingProjectOnly,
    recordSourceFilter,
    recordFilterField,
    recordFilterValue,
    recordSearch,
  ]);

  const records = useListData<ListEnvelope<SyncedRecordItem>>(
    `/sync/records?${recordsQueryStr}`,
    { active: tab === 'records', keepPreviousData: true },
  );

  const unitFields = useListData<UnitFieldCatalogResponse>(
    selectedUnitForRecords !== 'all'
      ? `/sync/units/${selectedUnitForRecords}/fields`
      : '/sync/units/org_unit/fields',
    {
      active:
        selectedUnitForRecords !== 'all' &&
        (tab === 'records' || columnDialogOpen),
      keepPreviousData: true,
    },
  );

  const orgMembers = useListData<OrgMembersResponse>('/sync/orgMembers', {
    active: tab === 'org',
    keepPreviousData: true,
  });

  const anomaliesQueryStr = useMemo(() => {
    const p = new URLSearchParams({
      page: String(anomalyPage.pageIndex + 1),
      pageSize: String(anomalyPage.pageSize),
    });
    if (anomalyStatus !== 'all') p.set('status', anomalyStatus);
    if (anomalyCategory !== 'all') p.set('category', anomalyCategory);
    if (selectedGroup !== 'all') p.set('domainGroup', selectedGroup);
    if (anomalyUnitFilter !== 'all') p.set('unitKey', anomalyUnitFilter);
    if (anomalySearch.trim()) p.set('q', anomalySearch.trim());
    return p.toString();
  }, [
    anomalyPage,
    anomalyStatus,
    anomalyCategory,
    selectedGroup,
    anomalyUnitFilter,
    anomalySearch,
  ]);

  const anomalies = useListData<ListEnvelope<AnomalyItem>>(
    `/sync/anomalies?${anomaliesQueryStr}`,
    { active: tab === 'anomalies', keepPreviousData: true },
  );

  const logsQueryStr = useMemo(() => {
    const p = new URLSearchParams({
      page: String(logPage.pageIndex + 1),
      pageSize: String(logPage.pageSize),
    });
    if (logStatusFilter !== 'all') p.set('status', logStatusFilter);
    if (logDomainFilter !== 'all') p.set('domain', logDomainFilter);
    if (logModeFilter !== 'all') p.set('mode', logModeFilter);
    if (logSearch.trim()) p.set('q', logSearch.trim());
    return p.toString();
  }, [logPage, logStatusFilter, logDomainFilter, logModeFilter, logSearch]);

  const logs = useListData<ListEnvelope<SyncLogItem>>(
    `/sync/logs?${logsQueryStr}`,
    { active: tab === 'logs', keepPreviousData: true },
  );

  const bgJob = useListData<{ data: BackgroundJobSnapshot }>(
    '/sync/jobs/current',
    { keepPreviousData: true },
  );
  const bgJobData = bgJob.data?.data ?? null;
  const isBgJobRunning = bgJobData?.status === 'running';

  useEffect(() => {
    if (!isBgJobRunning) return;
    const timer = window.setInterval(() => {
      bgJob.reload();
      catalog.reload();
      allCatalog.reload();
      if (tab === 'logs') logs.reload();
      if (tab === 'anomalies') anomalies.reload();
    }, 3000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only re-arm interval when running status or tab changes
  }, [isBgJobRunning, tab]);

  const settings = catalog.data?.data.settings;
  const totals = catalog.data?.data.totals;
  const domainGroups = catalog.data?.data.domainGroups ?? [];
  const rawUnits = catalog.data?.data.units;
  const units = useMemo(() => rawUnits ?? [], [rawUnits]);
  const filteredUnits = useMemo(() => {
    return units.filter((u) => {
      if (unitStatusFilter !== 'all' && u.status !== unitStatusFilter) {
        return false;
      }
      if (unitQuickFilter === 'sync_error') {
        return u.openSyncErrors > 0 || u.status === 'failed';
      }
      if (unitQuickFilter === 'data_health') {
        return u.openDataHealthIssues > 0;
      }
      if (unitQuickFilter === 'backfilling') {
        return u.syncPhase === 'backfilling';
      }
      if (unitQuickFilter === 'incremental') {
        return u.syncPhase === 'incremental';
      }
      if (unitQuickFilter === 'auto_sync') {
        return u.autoSyncEnabled;
      }
      return true;
    });
  }, [units, unitStatusFilter, unitQuickFilter]);
  const allUnits = allCatalog.data?.data.units ?? units;
  const apis = catalog.data?.data.apis ?? [];

  const activeRecordUnit = useMemo(
    () =>
      selectedUnitForRecords === 'all'
        ? null
        : (allUnits.find((u) => u.unitKey === selectedUnitForRecords) ?? null),
    [allUnits, selectedUnitForRecords],
  );

  const configUnit = useMemo(
    () =>
      configUnitKey
        ? (allUnits.find((u) => u.unitKey === configUnitKey) ?? null)
        : null,
    [allUnits, configUnitKey],
  );

  const openConfigDialog = (u: CapabilityUnitItem): void => {
    setConfigUnitKey(u.unitKey);
    setDraftAutoSync(u.autoSyncEnabled);
    setDraftInterval(u.intervalMinutes);
    setDraftExtraParamsText(
      u.extraParams ? JSON.stringify(u.extraParams, null, 2) : '',
    );
    setDraftRangeStart('');
    setDraftRangeEnd('');
  };

  const openColumnDialog = (): void => {
    const initialCols =
      unitFields.data?.data.visibleColumns ??
      activeRecordUnit?.visibleColumns ??
      DEFAULT_RECORD_VISIBLE_COLUMNS;
    setDraftVisibleColumns([...initialCols]);
    setColumnFilterText('');
    setColumnDialogOpen(true);
  };

  const reloadAll = (): void => {
    catalog.reload();
    allCatalog.reload();
    if (tab === 'records') {
      records.reload();
      if (selectedUnitForRecords !== 'all') unitFields.reload();
    }
    if (tab === 'org') orgMembers.reload();
    if (tab === 'anomalies') anomalies.reload();
    if (tab === 'logs') logs.reload();
  };

  const handleUpdateSettings = async (
    patch: Partial<{
      devOpenApiEnabled: boolean;
      syncSource: 'mock' | 'openapi';
      qpsLimit: number;
      maxPagesPerRun: number;
      autoNotifyOnAnomaly: boolean;
      autoSyncEnabled: boolean;
      defaultIntervalMinutes: number;
    }>,
    customToast?: string,
  ): Promise<void> => {
    setBusyKey('settings');
    try {
      await api.request({
        path: '/sync/settings',
        method: 'PUT',
        json: patch,
      });
      toaster.show({
        type: 'success',
        title: customToast ?? '同步控制与调度设置已更新',
      });
      catalog.reload();
      allCatalog.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '更新设置失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleUpdateUnitConfig = async (
    unitKey: string,
    patch: {
      autoSyncEnabled?: boolean;
      intervalMinutes?: number;
      visibleColumns?: readonly string[] | null;
      extraParams?: Record<string, unknown> | null;
      resetBackfill?: boolean;
    },
    successMessage?: string,
  ): Promise<boolean> => {
    setBusyKey(`cfg-${unitKey}`);
    try {
      await api.request({
        path: `/sync/units/${unitKey}/config`,
        method: 'PATCH',
        json: patch,
      });
      toaster.show({
        type: 'success',
        title: successMessage ?? '单表同步配置已保存',
      });
      catalog.reload();
      allCatalog.reload();
      if (selectedUnitForRecords === unitKey) unitFields.reload();
      return true;
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '保存配置失败',
      });
      return false;
    } finally {
      setBusyKey(null);
    }
  };

  const handleTriggerUnit = async (
    unitKey: string,
    mode: 'incremental' | 'full' | 'range' = 'incremental',
    range?: { startTime?: string; endTime?: string },
  ): Promise<void> => {
    setBusyKey(`unit-${unitKey}`);
    try {
      const resp = await api.request<{
        data: { status: string; message: string };
      }>({
        path: `/sync/units/${unitKey}/trigger`,
        method: 'POST',
        json: {
          mode,
          ...(range?.startTime ? { startTime: range.startTime } : {}),
          ...(range?.endTime ? { endTime: range.endTime } : {}),
        },
      });
      toaster.show({
        type: resp.data.status === 'succeeded' ? 'success' : 'warning',
        title: resp.data.message,
      });
      reloadAll();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '同步执行失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleStartBackgroundJob = async (): Promise<void> => {
    setBusyKey('batch-sync');
    try {
      const resp = await api.request<{ data: BackgroundJobSnapshot }>({
        path: '/sync/jobs/start',
        method: 'POST',
        json: {
          mode: batchMode,
          scope: batchScope,
          ...(batchScope === 'domainGroup' && selectedGroup !== 'all'
            ? { domainGroup: selectedGroup }
            : {}),
          pagesPerCycle: batchPagesPerCycle,
        },
      });
      setDismissedJobId(null);
      setBatchDialogOpen(false);
      toaster.show({
        type: 'success',
        title: resp.data.message,
      });
      bgJob.reload();
      reloadAll();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '启动后台拉取任务失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleCancelBackgroundJob = async (): Promise<void> => {
    setBusyKey('cancel-job');
    try {
      const resp = await api.request<{ data: BackgroundJobSnapshot }>({
        path: '/sync/jobs/cancel',
        method: 'POST',
      });
      toaster.show({
        type: 'info',
        title: resp.data.message,
      });
      bgJob.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '停止任务失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleBatchAutoSync = async (
    enabled: boolean,
    scope: 'unfinished' | 'all' = 'unfinished',
  ): Promise<void> => {
    setBusyKey('batch-auto-sync');
    try {
      const resp = await api.request<{
        data: { updatedCount: number; enabled: boolean };
      }>({
        path: '/sync/units/batchAutoSync',
        method: 'POST',
        json: { enabled, scope },
      });
      toaster.show({
        type: 'success',
        title: enabled
          ? `已一键开启 ${resp.data.updatedCount} 张表的定时自动续拉（每 5 分钟由调度器自动推进断点直到完成）`
          : `已关闭 ${resp.data.updatedCount} 张表的定时自动同步`,
      });
      reloadAll();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '批量配置自动同步失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleAutoRunDue = async (): Promise<void> => {
    setBusyKey('auto-run');
    try {
      const resp = await api.request<{
        data: {
          skipped: boolean;
          reason: string | null;
          syncedUnits: string[];
          fetched: number;
          failedCount: number;
        };
      }>({
        path: '/sync/autoRunDue',
        method: 'POST',
        json: { maxUnitsPerTick: 2 },
      });
      const d = resp.data;
      if (d.skipped) {
        toaster.show({
          type: 'info',
          title:
            d.reason === 'global-auto-sync-disabled'
              ? '自动同步总开关尚未开启，请先打开上方「定时自动同步」开关。'
              : '当前没有已启用且到期的自动同步单元。',
        });
      } else {
        toaster.show({
          type: d.failedCount > 0 ? 'warning' : 'success',
          title: `本轮自动调度完成：同步 ${d.syncedUnits.length} 个单元（${d.syncedUnits.join(', ')}），共拉取 ${d.fetched} 条。`,
        });
        reloadAll();
      }
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '执行到期调度失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleSyncOrg = async (): Promise<void> => {
    setBusyKey('sync-org');
    try {
      const resp = await api.request<{ data: { message: string } }>({
        path: '/sync/orgMembers/sync',
        method: 'POST',
        json: {},
      });
      toaster.show({ type: 'success', title: resp.data.message });
      orgMembers.reload();
      catalog.reload();
      allCatalog.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '组织角色同步失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleUpdateOrgMember = async (
    id: string,
    patch: {
      businessRole?: string;
      nocobaseUserId?: string | null;
      notifyEnabled?: boolean;
    },
  ): Promise<void> => {
    setBusyKey(`org-${id}`);
    try {
      await api.request({
        path: `/sync/orgMembers/${id}`,
        method: 'PATCH',
        json: patch,
      });
      toaster.show({ type: 'success', title: '责任人与本地账号绑定已保存' });
      orgMembers.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '更新绑定失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleValidate = async (): Promise<void> => {
    setBusyKey('validate');
    try {
      const resp = await api.request<{
        data: {
          checkedUnits: number;
          upsertedAnomalies: number;
          newlyNotified: number;
          totalOpen: number;
        };
      }>({
        path: '/sync/validate',
        method: 'POST',
        json: { autoNotify: true },
      });
      const d = resp.data;
      toaster.show({
        type: d.totalOpen > 0 ? 'warning' : 'success',
        title: `已扫描 ${d.checkedUnits} 个业务单元：当前待处理异常 ${d.totalOpen} 项，本次发送站内告警 ${d.newlyNotified} 条`,
      });
      anomalies.reload();
      catalog.reload();
      allCatalog.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '校验执行失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleNotifyAnomaly = async (id: string): Promise<void> => {
    setBusyKey(`notify-${id}`);
    try {
      const resp = await api.request<{
        data: { sent: boolean; message: string };
      }>({
        path: `/sync/anomalies/${id}/notify`,
        method: 'POST',
        json: {},
      });
      toaster.show({
        type: resp.data.sent ? 'success' : 'info',
        title: resp.data.message,
      });
      anomalies.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '发送通知失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleResolveAnomaly = async (id: string): Promise<void> => {
    setBusyKey(`resolve-${id}`);
    try {
      await api.request({
        path: `/sync/anomalies/${id}/resolve`,
        method: 'PATCH',
        json: {},
      });
      anomalies.reload();
      catalog.reload();
      allCatalog.reload();
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '状态切换失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  // 重排后的紧凑 5 列矩阵：彻底解决右侧「查数据」裁切，并内置量级、断点位置与单表自动同步开关
  const unitColumns: ColumnDef<CapabilityUnitItem>[] = [
    {
      accessorKey: 'title',
      header: '业务单元 / 模块与岗位',
      cell: ({ row }) => {
        const u = row.original;
        return (
          <div className='min-w-[180px] max-w-[260px] space-y-0.5'>
            <div className='font-medium flex flex-wrap items-center gap-1.5'>
              <span>{u.title}</span>
              {u.requireProjectCode ? (
                <StatusBadge tone='info'>必挂项目号</StatusBadge>
              ) : null}
            </div>
            <div className='text-xs text-muted-foreground truncate'>
              {u.erpModule} · {u.ownerRoleTitle} · {u.apiCount} API
            </div>
            <div
              className='text-[11px] text-muted-foreground truncate'
              title={u.businessPurpose}
            >
              <code>{u.unitKey}</code> · {u.businessPurpose}
            </div>
          </div>
        );
      },
    },
    {
      accessorKey: 'localRows',
      header: '量级 (本地 / 远端)',
      cell: ({ row }) => {
        const u = row.original;
        const pct =
          u.remoteTotal && u.remoteTotal > 0
            ? Math.min(100, Math.round((u.localRows / u.remoteTotal) * 100))
            : null;
        return (
          <button
            type='button'
            className='min-w-[115px] space-y-0.5 text-left text-xs tabular-nums hover:underline cursor-pointer'
            title='点击钻取查看该表已导入数据明细'
            onClick={() => {
              setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              updateViewParams({
                tab: 'records',
                unit: u.unitKey,
                project: null,
                missingPrj: null,
              });
            }}
          >
            <div className='font-semibold text-foreground'>
              {u.localRows.toLocaleString('zh-CN')}
              {u.remoteTotal !== null ? (
                <span className='font-normal text-muted-foreground'>
                  {' '}
                  / {u.remoteTotal.toLocaleString('zh-CN')}
                </span>
              ) : (
                <span className='font-normal text-muted-foreground'> 条</span>
              )}
            </div>
            <div className='text-[11px] text-muted-foreground'>
              {pct !== null
                ? `已覆盖 ${pct}%`
                : u.localRows > 0
                  ? '本地已入库'
                  : '待首次同步'}
            </div>
          </button>
        );
      },
    },
    {
      accessorKey: 'status',
      header: '同步位置 / 状态',
      cell: ({ row }) => {
        const u = row.original;
        return (
          <div className='min-w-[155px] max-w-[220px] space-y-1 text-xs'>
            <div className='flex flex-wrap items-center gap-1'>
              <StatusBadge
                tone={
                  u.status === 'succeeded'
                    ? 'success'
                    : u.status === 'failed'
                      ? 'warning'
                      : u.status === 'running'
                        ? 'info'
                        : 'neutral'
                }
              >
                {u.status === 'succeeded'
                  ? '正常'
                  : u.status === 'failed'
                    ? '失败'
                    : u.status === 'running'
                      ? '同步中'
                      : '未同步'}
              </StatusBadge>
              <StatusBadge
                tone={
                  u.syncPhase === 'incremental'
                    ? 'success'
                    : u.syncPhase === 'backfilling'
                      ? 'info'
                      : 'neutral'
                }
              >
                {u.syncPhase === 'incremental'
                  ? '增量模式'
                  : u.syncPhase === 'backfilling'
                    ? `断点第${u.backfillNextPage}页`
                    : '待初始化'}
              </StatusBadge>
              {u.openSyncErrors > 0 ? (
                <button
                  type='button'
                  className='cursor-pointer'
                  title='拉取/同步异常（配置、接口或源数据错）— 点击排查'
                  onClick={() => {
                    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                    updateViewParams({
                      tab: 'anomalies',
                      anomalyUnit: u.unitKey,
                      anomalyCategory: 'sync_error',
                      anomalyStatus: 'open',
                    });
                  }}
                >
                  <StatusBadge tone='warning'>
                    拉取异常 {u.openSyncErrors} →
                  </StatusBadge>
                </button>
              ) : null}
              {u.openDataHealthIssues > 0 ? (
                <button
                  type='button'
                  className='cursor-pointer'
                  title='业务数据健康度告警（如缺项目号）— 点击查看'
                  onClick={() => {
                    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                    updateViewParams({
                      tab: 'anomalies',
                      anomalyUnit: u.unitKey,
                      anomalyCategory: 'data_health',
                      anomalyStatus: 'open',
                    });
                  }}
                >
                  <StatusBadge tone='info'>
                    健康度 {u.openDataHealthIssues} →
                  </StatusBadge>
                </button>
              ) : null}
            </div>
            <div
              className='text-[11px] text-muted-foreground truncate'
              title={u.lastError || u.lastRunMessage || u.cursor || ''}
            >
              {u.lastError
                ? `错误：${u.lastError}`
                : u.syncPhase === 'backfilling'
                  ? `下次续拉第 ${u.backfillNextPage} 页`
                  : u.cursor
                    ? `水位：${u.cursor}`
                    : formatDate(u.lastSyncedAt)}
            </div>
          </div>
        );
      },
    },
    {
      id: 'autoSync',
      header: '自动同步 / 间隔',
      cell: ({ row }) => {
        const u = row.original;
        const isSaving = busyKey === `cfg-${u.unitKey}`;
        return (
          <div className='min-w-[150px] space-y-1 text-xs'>
            <div className='flex items-center gap-2'>
              <Switch
                size='sm'
                aria-label={`${u.title}自动同步开关`}
                checked={u.autoSyncEnabled}
                disabled={isSaving}
                onCheckedChange={(checked) =>
                  void handleUpdateUnitConfig(
                    u.unitKey,
                    { autoSyncEnabled: checked },
                    checked
                      ? `已启用【${u.title}】自动同步（每 ${u.intervalMinutes} 分钟）`
                      : `已暂停【${u.title}】自动同步`,
                  )
                }
              />
              <select
                aria-label={`${u.title}同步间隔`}
                className='h-7 rounded-md border border-input bg-background px-1.5 text-xs'
                value={u.intervalMinutes}
                disabled={isSaving}
                onChange={(e) =>
                  void handleUpdateUnitConfig(
                    u.unitKey,
                    { intervalMinutes: Number(e.target.value) },
                    `已更新【${u.title}】同步间隔`,
                  )
                }
              >
                {INTERVAL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div className='text-[11px] text-muted-foreground'>
              {u.autoSyncEnabled
                ? `下次：${formatShortTime(u.nextRunAt)}`
                : '仅手动触发'}
            </div>
          </div>
        );
      },
    },
    {
      id: 'actions',
      header: '操作',
      cell: ({ row }) => {
        const u = row.original;
        const isBusy = busyKey === `unit-${u.unitKey}`;
        const triggerLabel =
          u.syncPhase === 'backfilling'
            ? `续拉(P${u.backfillNextPage})`
            : '同步';
        return (
          <div className='flex items-center gap-1 whitespace-nowrap'>
            <PendingButton
              size='sm'
              variant='outline'
              busy={isBusy}
              pendingLabel='同步中…'
              onClick={() => void handleTriggerUnit(u.unitKey, 'incremental')}
            >
              <PlayIcon className='size-3.5' aria-hidden />
              {triggerLabel}
            </PendingButton>
            <Button
              size='sm'
              variant='secondary'
              onClick={() => {
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                updateViewParams({
                  tab: 'records',
                  unit: u.unitKey,
                  project: null,
                  missingPrj: null,
                });
              }}
            >
              查数据
            </Button>
            <Button
              size='sm'
              variant='ghost'
              aria-label={`配置${u.title}`}
              onClick={() => openConfigDialog(u)}
            >
              <Settings2Icon className='size-3.5' aria-hidden />
            </Button>
          </div>
        );
      },
    },
  ];

  const apiColumns: ColumnDef<CatalogApiRow>[] = [
    {
      accessorKey: 'seq',
      header: '#',
      cell: ({ row }) => (
        <span className='tabular-nums text-muted-foreground'>
          {row.original.seq}
        </span>
      ),
    },
    {
      accessorKey: 'name',
      header: '已开通只读 API 名称',
      cell: ({ row }) => (
        <div className='space-y-0.5'>
          <div className='font-medium flex items-center gap-1.5'>
            <span>{row.original.name}</span>
            <StatusBadge tone={row.original.newlyAdded ? 'success' : 'info'}>
              {row.original.newlyAdded ? '本次新开' : '原有已开'}
            </StatusBadge>
          </div>
          <div className='text-xs text-muted-foreground'>
            {row.original.categoryPath}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'method',
      header: '方法',
      cell: ({ row }) => (
        <StatusBadge tone={row.original.method === 'POST' ? 'info' : 'neutral'}>
          {row.original.method}
        </StatusBadge>
      ),
    },
    {
      accessorKey: 'gatewayPath',
      header: '精确网关路径',
      cell: ({ row }) => (
        <code className='text-xs break-all'>{row.original.gatewayPath}</code>
      ),
    },
    {
      accessorKey: 'unitTitle',
      header: '归属业务表 & 作用',
      cell: ({ row }) => (
        <div className='min-w-[200px] max-w-sm whitespace-normal break-words text-xs space-y-0.5'>
          <div className='font-medium text-foreground'>
            {row.original.unitTitle}（{row.original.ownerRoleTitle}）
          </div>
          <div className='text-muted-foreground'>
            {row.original.businessPurpose}
          </div>
        </div>
      ),
    },
  ];

  const activeVisibleColumnKeys = useMemo<readonly string[]>(() => {
    if (selectedUnitForRecords === 'all') {
      return DEFAULT_RECORD_VISIBLE_COLUMNS;
    }
    const saved =
      unitFields.data?.data.visibleColumns ??
      activeRecordUnit?.visibleColumns ??
      DEFAULT_RECORD_VISIBLE_COLUMNS;
    return saved.length > 0 ? saved : DEFAULT_RECORD_VISIBLE_COLUMNS;
  }, [selectedUnitForRecords, unitFields.data, activeRecordUnit]);

  const triggerApiCsvDownload = async (
    busyId: string,
    apiPath: string,
    fallbackFilename: string,
  ): Promise<void> => {
    setBusyKey(busyId);
    try {
      const apiPrefix = window.location.pathname.startsWith('/main/')
        ? '/main/api'
        : '/api';
      const resp = await fetch(`${apiPrefix}${apiPath}`, {
        method: 'GET',
        credentials: 'include',
      });
      if (!resp.ok) {
        throw new Error(`导出失败 (HTTP ${resp.status})`);
      }
      const blob = await resp.blob();
      const exportedCount = Number(resp.headers.get('X-Export-Count') || '0');
      const totalMatched = Number(resp.headers.get('X-Total-Matched') || '0');
      const truncated = resp.headers.get('X-Export-Truncated') === '1';
      const disp = resp.headers.get('Content-Disposition') || '';
      const fileMatch = /filename="([^"]+)"/u.exec(disp);
      const filename = fileMatch?.[1] || fallbackFilename;

      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);

      toaster.show({
        type: truncated ? 'warning' : 'success',
        title: truncated
          ? `已导出前 ${exportedCount.toLocaleString('zh-CN')} 条（共匹配 ${totalMatched.toLocaleString('zh-CN')} 条，建议缩小筛选范围分批导出）`
          : `已成功导出 ${exportedCount.toLocaleString('zh-CN')} 条筛选数据（UTF-8 CSV，可直接用 Excel 打开）`,
      });
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '导出筛选数据失败',
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleExportRecordsCsv = async (): Promise<void> => {
    const p = new URLSearchParams();
    if (selectedGroup !== 'all') p.set('domainGroup', selectedGroup);
    if (selectedUnitForRecords !== 'all') {
      p.set('unitKey', selectedUnitForRecords);
    }
    if (projectFilter.trim()) p.set('projectCode', projectFilter.trim());
    if (missingProjectOnly) p.set('missingProjectCode', 'true');
    if (recordSourceFilter !== 'all') p.set('source', recordSourceFilter);
    if (recordFilterValue.trim()) {
      p.set('filterField', recordFilterField);
      p.set('filterValue', recordFilterValue.trim());
    }
    if (recordSearch.trim()) p.set('q', recordSearch.trim());
    if (activeVisibleColumnKeys.length > 0) {
      p.set('columns', activeVisibleColumnKeys.join(','));
    }
    await triggerApiCsvDownload(
      'export-csv',
      `/sync/records/export?${p.toString()}`,
      'ys-records-export.csv',
    );
  };

  const handleExportAnomaliesCsv = async (): Promise<void> => {
    const p = new URLSearchParams();
    if (anomalyStatus !== 'all') p.set('status', anomalyStatus);
    if (anomalyCategory !== 'all') p.set('category', anomalyCategory);
    if (selectedGroup !== 'all') p.set('domainGroup', selectedGroup);
    if (anomalyUnitFilter !== 'all') p.set('unitKey', anomalyUnitFilter);
    if (anomalySearch.trim()) p.set('q', anomalySearch.trim());
    await triggerApiCsvDownload(
      'export-anomalies',
      `/sync/anomalies/export?${p.toString()}`,
      'ys-anomalies-export.csv',
    );
  };

  const handleExportLogsCsv = async (): Promise<void> => {
    const p = new URLSearchParams();
    if (logStatusFilter !== 'all') p.set('status', logStatusFilter);
    if (logDomainFilter !== 'all') p.set('domain', logDomainFilter);
    if (logModeFilter !== 'all') p.set('mode', logModeFilter);
    if (logSearch.trim()) p.set('q', logSearch.trim());
    await triggerApiCsvDownload(
      'export-logs',
      `/sync/logs/export?${p.toString()}`,
      'ys-logs-export.csv',
    );
  };

  const handleExportUnitsCsv = (): void => {
    downloadClientCsv(
      `ys-units-${selectedGroup}-${new Date().toISOString().slice(0, 10)}.csv`,
      [
        '业务表标识',
        '业务表名称',
        '所属领域',
        'ERP模块',
        '责任岗位',
        '本地条数',
        '远端总量',
        '同步状态',
        '同步阶段',
        '断点页/增量水位',
        '自动同步',
        '拉取异常数',
        '数据健康度告警',
        '最近同步说明',
      ],
      filteredUnits.map((u) => [
        u.unitKey,
        u.title,
        u.domainGroup,
        u.erpModule,
        u.ownerRoleTitle,
        u.localRows,
        u.remoteTotal ?? '',
        u.status,
        u.syncPhase,
        u.syncPhase === 'backfilling'
          ? `第 ${u.backfillNextPage} 页`
          : (u.cursor ?? ''),
        u.autoSyncEnabled ? `每 ${u.intervalMinutes} 分钟` : '关闭',
        u.openSyncErrors,
        u.openDataHealthIssues,
        u.lastRunMessage ?? u.lastError ?? '',
      ]),
    );
    toaster.show({
      type: 'success',
      title: `已导出 ${filteredUnits.length} 张业务表清单（Excel 可直接打开）`,
    });
  };

  const handleExportApisCsv = (): void => {
    downloadClientCsv(
      `ys-apis-${selectedGroup}-${new Date().toISOString().slice(0, 10)}.csv`,
      [
        '序号',
        'API名称',
        '请求方法',
        '网关路径',
        '所属业务单元',
        '用友模块分类',
        '接口类型',
      ],
      apis.map((a) => [
        a.seq,
        a.name,
        a.method,
        a.gatewayPath,
        a.unitTitle,
        a.categoryPath,
        a.role,
      ]),
    );
    toaster.show({
      type: 'success',
      title: `已导出 ${apis.length} 条已开通 API 目录（Excel 可直接打开）`,
    });
  };

  const handleExportOrgCsv = (): void => {
    const rows = orgMembers.data?.data.rows ?? [];
    downloadClientCsv(
      `ys-org-members-${new Date().toISOString().slice(0, 10)}.csv`,
      [
        '员工姓名',
        '工号',
        '用友部门',
        '所属组织',
        'YonSuite角色',
        '映射业务职责',
        '关联本地通知账号',
        '通知状态',
      ],
      rows.map((m) => [
        m.name,
        m.staffCode ?? m.ysMemberKey,
        m.deptName ?? '',
        m.orgName ?? '',
        m.ysRoleNames ?? '',
        m.businessRoleTitle,
        m.nocobaseUserName ?? '',
        m.notifyEnabled ? '已启用' : '已静音',
      ]),
    );
    toaster.show({
      type: 'success',
      title: `已导出 ${rows.length} 条组织与责任人映射（Excel 可直接打开）`,
    });
  };

  const fieldLabelMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const f of unitFields.data?.data.fields ?? []) {
      map.set(f.key, f.label);
    }
    return map;
  }, [unitFields.data]);

  const recordColumns = useMemo<ColumnDef<SyncedRecordItem>[]>(() => {
    const standardMap: Record<string, ColumnDef<SyncedRecordItem>> = {
      unitTitle: { accessorKey: 'unitTitle', header: '业务表' },
      docCode: {
        accessorKey: 'docCode',
        header: '单据 / 档案编码',
        cell: ({ row }) => (
          <div className='space-y-0.5'>
            <div className='font-medium'>{row.original.docCode}</div>
            {row.original.isMock ? (
              <StatusBadge tone='info'>Mock样本</StatusBadge>
            ) : (
              <StatusBadge tone='success'>YS真数据</StatusBadge>
            )}
          </div>
        ),
      },
      projectCode: {
        accessorKey: 'projectCode',
        header: '项目编码',
        cell: ({ row }) =>
          row.original.projectCode ? (
            <button
              type='button'
              className='text-xs font-mono text-primary hover:underline cursor-pointer'
              title='点击按该项目编码跨表钻取全部关联单据'
              onClick={() => {
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                updateViewParams({
                  tab: 'records',
                  unit: 'all',
                  group: 'all',
                  project: row.original.projectCode,
                  missingPrj: null,
                });
              }}
            >
              {row.original.projectCode}
            </button>
          ) : (
            <span className='text-xs text-muted-foreground'>—</span>
          ),
      },
      partnerName: {
        accessorKey: 'partnerName',
        header: '往来单位 / 部门',
        cell: ({ row }) =>
          row.original.partnerName || row.original.orgName || '—',
      },
      materialName: {
        accessorKey: 'materialName',
        header: '物料 / 名称摘要',
        cell: ({ row }) => row.original.materialName || '—',
      },
      materialCode: {
        accessorKey: 'materialCode',
        header: '物料编码',
        cell: ({ row }) =>
          row.original.materialCode ? (
            <code className='text-xs'>{row.original.materialCode}</code>
          ) : (
            '—'
          ),
      },
      qty: {
        accessorKey: 'qty',
        header: '数量',
        cell: ({ row }) =>
          row.original.qty ? row.original.qty.toLocaleString('zh-CN') : '—',
      },
      amount: {
        accessorKey: 'amount',
        header: '金额',
        cell: ({ row }) =>
          row.original.amount ? formatMoney(row.original.amount) : '—',
      },
      status: {
        accessorKey: 'status',
        header: '单据状态',
        cell: ({ row }) => row.original.status || '—',
      },
      orgName: {
        accessorKey: 'orgName',
        header: '组织名称',
        cell: ({ row }) => row.original.orgName || '—',
      },
      ownerName: {
        accessorKey: 'ownerName',
        header: '经办人 / 制单人',
        cell: ({ row }) => row.original.ownerName || '—',
      },
      docDate: {
        accessorKey: 'docDate',
        header: '单据日期',
        cell: ({ row }) => row.original.docDate || '—',
      },
      pubts: {
        accessorKey: 'pubts',
        header: 'YS 更新时间',
        cell: ({ row }) => row.original.pubts || row.original.docDate || '—',
      },
    };

    const cols: ColumnDef<SyncedRecordItem>[] = [];
    for (const key of activeVisibleColumnKeys) {
      const standardCol = standardMap[key];
      if (standardCol) {
        cols.push(standardCol);
      } else if (key.startsWith('raw.')) {
        const rawKey = key.slice(4);
        cols.push({
          id: `col-${key}`,
          header: fieldLabelMap.get(key) ?? rawKey,
          cell: ({ row }) => (
            <span className='text-xs break-all'>
              {extractRawFieldValue(row.original.rawPayload, rawKey)}
            </span>
          ),
        });
      }
    }

    cols.push({
      id: 'raw',
      header: '原始载荷',
      cell: ({ row }) => (
        <Button
          size='sm'
          variant='ghost'
          onClick={() => setInspectRecord(row.original)}
        >
          查看JSON
        </Button>
      ),
    });

    return cols;
  }, [activeVisibleColumnKeys, fieldLabelMap, updateViewParams]);

  const anomalyColumns: ColumnDef<AnomalyItem>[] = [
    {
      accessorKey: 'severity',
      header: '分类 / 业务表',
      cell: ({ row }) => {
        const isSyncErr = row.original.category === 'sync_error';
        return (
          <div className='min-w-[115px] space-y-1'>
            <StatusBadge tone={isSyncErr ? 'warning' : 'info'}>
              {isSyncErr ? '拉取异常' : '数据健康度'}
            </StatusBadge>
            <div className='text-xs font-medium'>{row.original.unitTitle}</div>
            <div className='text-[11px] text-muted-foreground'>
              {row.original.severity.toUpperCase()}
            </div>
          </div>
        );
      },
    },
    {
      accessorKey: 'title',
      header: '检出问题与明细',
      cell: ({ row }) => (
        <div className='min-w-[220px] max-w-[340px] whitespace-normal break-words space-y-1 text-xs leading-relaxed'>
          <div className='font-medium text-sm text-foreground'>
            {row.original.title}
          </div>
          <div className='text-muted-foreground'>{row.original.detail}</div>
        </div>
      ),
    },
    {
      accessorKey: 'upstreamImpact',
      header: '上下游影响链路分析',
      cell: ({ row }) => (
        <div className='min-w-[220px] max-w-[340px] whitespace-normal break-words space-y-1 text-xs leading-relaxed'>
          <div className='text-foreground'>{row.original.upstreamImpact}</div>
          <div className='text-muted-foreground'>
            {row.original.downstreamImpact}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'assigneeUserName',
      header: '责任岗位 & 通知状态',
      cell: ({ row }) => (
        <div className='min-w-[140px] whitespace-normal break-words space-y-1 text-xs'>
          <div className='font-medium'>{row.original.ownerRoleTitle}</div>
          <div className='text-muted-foreground'>
            接收人：{row.original.assigneeUserName || '未绑定'}
          </div>
          <StatusBadge
            tone={
              row.original.notificationStatus === 'sent' ? 'success' : 'neutral'
            }
          >
            {row.original.notificationStatus === 'sent'
              ? '已送达站内信'
              : '待通知'}
          </StatusBadge>
        </div>
      ),
    },
    {
      id: 'actions',
      header: '定位与处置闭环',
      cell: ({ row }) => {
        const a = row.original;
        return (
          <div className='flex flex-col gap-1.5 whitespace-nowrap'>
            <Button
              size='sm'
              variant='secondary'
              onClick={() => {
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                if (a.ruleCode === 'missing_project_code') {
                  setRecordSearch('');
                  updateViewParams({
                    tab: 'records',
                    unit: a.unitKey,
                    group: 'all',
                    project: null,
                    missingPrj: '1',
                  });
                } else {
                  setRecordSearch(a.docCode ?? '');
                  updateViewParams({
                    tab: 'records',
                    unit: a.unitKey,
                    group: 'all',
                    project: null,
                    missingPrj: null,
                  });
                }
              }}
            >
              <SearchIcon className='size-3.5' aria-hidden />
              查看异常单据
            </Button>
            <Button
              size='sm'
              variant='outline'
              onClick={() => setInspectAnomaly(a)}
            >
              如何解决 / 详情
            </Button>
            <PendingButton
              size='sm'
              variant='outline'
              busy={busyKey === `notify-${a.id}`}
              pendingLabel='发送中…'
              onClick={() => void handleNotifyAnomaly(a.id)}
            >
              <BellRingIcon className='size-3.5' aria-hidden />
              通知责任人
            </PendingButton>
            <Button
              size='sm'
              variant='ghost'
              onClick={() => void handleResolveAnomaly(a.id)}
            >
              {a.status === 'open' ? '标记已解决' : '重新打开'}
            </Button>
          </div>
        );
      },
    },
  ];

  const logColumns: ColumnDef<SyncLogItem>[] = [
    { accessorKey: 'batchNo', header: '批次号' },
    { accessorKey: 'domain', header: '同步单元' },
    { accessorKey: 'mode', header: '数据源' },
    {
      accessorKey: 'status',
      header: '结果',
      cell: ({ row }) => (
        <StatusBadge
          tone={row.original.status === 'succeeded' ? 'success' : 'warning'}
        >
          {row.original.status}
        </StatusBadge>
      ),
    },
    { accessorKey: 'recordCount', header: '处理条数' },
    {
      accessorKey: 'durationMs',
      header: '耗时',
      cell: ({ row }) => `${row.original.durationMs} ms`,
    },
    {
      accessorKey: 'message',
      header: '详情说明',
      cell: ({ row }) => (
        <div className='min-w-[200px] max-w-md whitespace-normal break-words text-xs'>
          {row.original.message || '—'}
        </div>
      ),
    },
    {
      accessorKey: 'createdAt',
      header: '执行时间',
      cell: ({ row }) => formatDate(row.original.createdAt),
    },
  ];

  const isLiveOpenApi = settings?.effectiveSource === 'openapi';
  const hasDrilldownContext =
    tab !== 'units' ||
    selectedGroup !== 'all' ||
    selectedUnitForRecords !== 'all' ||
    Boolean(projectFilter) ||
    missingProjectOnly ||
    anomalyUnitFilter !== 'all';

  const currentTabTitle =
    tab === 'apis'
      ? '已开通 API 目录'
      : tab === 'records'
        ? activeRecordUnit
          ? `只读台账明细查询 › ${activeRecordUnit.title}`
          : '只读台账明细查询'
        : tab === 'topology'
          ? '业财工程拓扑'
          : tab === 'org'
            ? '组织角色与责任人映射'
            : tab === 'anomalies'
              ? '数据校验与上下游通知'
              : tab === 'logs'
                ? '同步批次日志'
                : '业务表同步管理';

  const handleResetToOverview = (): void => {
    setRecordPage((p) => ({ ...p, pageIndex: 0 }));
    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
    setSearchParams(new URLSearchParams());
  };

  const handleGoBack = (): void => {
    if (window.history.length > 1) {
      void navigate(-1);
    } else {
      handleResetToOverview();
    }
  };

  const filteredFieldOptions = useMemo(() => {
    const all = unitFields.data?.data.fields ?? [];
    const kw = columnFilterText.trim().toLowerCase();
    return all.filter((f) => {
      if (columnSourceFilter === 'standard' && f.source !== 'standard') {
        return false;
      }
      if (columnSourceFilter === 'raw' && f.source !== 'raw') {
        return false;
      }
      if (
        columnSourceFilter === 'selected' &&
        !draftVisibleColumns.includes(f.key)
      ) {
        return false;
      }
      if (!kw) return true;
      return (
        f.label.toLowerCase().includes(kw) ||
        f.key.toLowerCase().includes(kw) ||
        f.sample.toLowerCase().includes(kw)
      );
    });
  }, [
    unitFields.data,
    columnFilterText,
    columnSourceFilter,
    draftVisibleColumns,
  ]);

  const handleSaveColumnConfig = async (): Promise<void> => {
    if (!activeRecordUnit) return;
    if (draftVisibleColumns.length === 0) {
      toaster.show({
        type: 'warning',
        title: '请至少保留 1 个显示列',
      });
      return;
    }
    const ok = await handleUpdateUnitConfig(
      activeRecordUnit.unitKey,
      { visibleColumns: draftVisibleColumns },
      `已保存【${activeRecordUnit.title}】的显示列配置（${draftVisibleColumns.length} 列）`,
    );
    if (ok) setColumnDialogOpen(false);
  };

  const handleSaveUnitConfigDialog = async (): Promise<void> => {
    if (!configUnit) return;
    let parsedExtra: Record<string, unknown> | null = null;
    if (draftExtraParamsText.trim()) {
      try {
        const obj = JSON.parse(draftExtraParamsText) as unknown;
        if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
          toaster.show({
            type: 'error',
            title: '扩展查询参数必须是合法的 JSON 对象',
          });
          return;
        }
        parsedExtra = obj as Record<string, unknown>;
      } catch {
        toaster.show({
          type: 'error',
          title: '扩展查询参数 JSON 格式错误，请检查引号与逗号',
        });
        return;
      }
    }
    const ok = await handleUpdateUnitConfig(
      configUnit.unitKey,
      {
        autoSyncEnabled: draftAutoSync,
        intervalMinutes: draftInterval,
        extraParams: parsedExtra,
      },
      `已保存【${configUnit.title}】的同步与参数配置`,
    );
    if (ok) setConfigUnitKey(null);
  };

  return (
    <PageContainer>
      <PageHeader
        eyebrow='L2 业财数据底座 · 60条只读API · 断点续拉与定时调度'
        title='用友 YS 数据同步、API 能力目录与业财质检中枢'
        description='将 YonSuite 接口收敛为 6 大领域 × 31 个业务单元统一管理。支持开发期真同步开关、按表量级配置自动同步与时间间隔、断点续拉与增量水位线，以及自定义台账显示列。'
        actions={
          <div className='flex flex-wrap items-center gap-2'>
            {hasDrilldownContext ? (
              <Button variant='secondary' onClick={handleGoBack}>
                <ArrowLeftIcon className='size-4' aria-hidden />
                返回上一视图
              </Button>
            ) : null}
            <Button
              onClick={() => {
                setBatchMode('until_all_done');
                setBatchScope(
                  selectedGroup !== 'all' ? 'domainGroup' : 'unfinished',
                );
                setBatchDialogOpen(true);
              }}
            >
              <LayersIcon className='size-4' aria-hidden />
              {isBgJobRunning ? '后台持续拉取中…' : '全局 / 后台持续拉取'}
            </Button>
            <PendingButton
              variant='outline'
              busy={busyKey === 'validate'}
              pendingLabel='校验分析中…'
              onClick={() => void handleValidate()}
            >
              <GitForkIcon className='size-4' aria-hidden />
              数据校验与上下游通知
            </PendingButton>
            <Button variant='outline' onClick={() => setJoinExportOpen(true)}>
              <DownloadIcon className='size-4' aria-hidden />
              组合关联导出
            </Button>
            <Button variant='outline' onClick={reloadAll}>
              <RefreshCwIcon className='size-4' aria-hidden />
              刷新统计
            </Button>
          </div>
        }
      />

      {/* 顶部控制中心：数据源模式 + QPS限速护栏 + 自动同步调度总控 */}
      {settings ? (
        <Card>
          <CardContent className='space-y-3 pt-4'>
            <div className='flex flex-wrap items-center justify-between gap-3'>
              <div className='flex flex-wrap items-center gap-2 text-sm'>
                <ShieldCheckIcon
                  className='size-4 text-primary shrink-0'
                  aria-hidden
                />
                <span>
                  当前模式：
                  <strong>
                    {isLiveOpenApi
                      ? 'YonSuite 只读直连真同步 (OpenAPI)'
                      : '本地安全测试样本 (Mock)'}
                  </strong>
                </span>
                <StatusBadge tone={isLiveOpenApi ? 'success' : 'info'}>
                  {settings.baseUrl} · 租户 {settings.tenantId || '未设'}
                </StatusBadge>
                <StatusBadge
                  tone={settings.credentialsConfigured ? 'success' : 'warning'}
                >
                  {settings.credentialsConfigured
                    ? '只读凭证已就绪'
                    : '凭证未配置'}
                </StatusBadge>
              </div>

              <div className='flex flex-wrap items-center gap-2 text-xs'>
                <Button
                  size='sm'
                  variant={isLiveOpenApi ? 'default' : 'outline'}
                  disabled={busyKey === 'settings'}
                  onClick={() =>
                    void handleUpdateSettings(
                      isLiveOpenApi
                        ? { devOpenApiEnabled: false, syncSource: 'mock' }
                        : { devOpenApiEnabled: true, syncSource: 'openapi' },
                      isLiveOpenApi
                        ? '已切回本地安全 Mock 模式'
                        : '已开启 YonSuite 只读真同步！请在下方业务表点击「同步」或在「查数据」页同步当前表',
                    )
                  }
                >
                  {isLiveOpenApi
                    ? '已开启 Dev 真同步（点击切回 Mock）'
                    : '开启 Dev 只读真同步'}
                </Button>

                <label className='flex items-center gap-1'>
                  <span className='text-muted-foreground'>限速：</span>
                  <select
                    aria-label='QPS限速档位'
                    className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                    value={settings.qpsLimit}
                    disabled={busyKey === 'settings'}
                    onChange={(e) =>
                      void handleUpdateSettings({
                        qpsLimit: Number(e.target.value),
                      })
                    }
                  >
                    <option value={1}>1 req/s (极低避峰)</option>
                    <option value={2}>2 req/s (标准推荐)</option>
                    <option value={3}>3 req/s (快速联调)</option>
                  </select>
                </label>

                <label className='flex items-center gap-1'>
                  <span className='text-muted-foreground'>单次页上限：</span>
                  <select
                    aria-label='单次同步页数上限'
                    className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                    value={settings.maxPagesPerRun}
                    disabled={busyKey === 'settings'}
                    onChange={(e) =>
                      void handleUpdateSettings({
                        maxPagesPerRun: Number(e.target.value),
                      })
                    }
                  >
                    <option value={1}>1 页 (50条探活)</option>
                    <option value={3}>3 页 (150条抽样)</option>
                    <option value={10}>10 页 (500条增量)</option>
                    <option value={30}>30 页 (1500条批量)</option>
                  </select>
                </label>
              </div>
            </div>

            <div className='flex flex-wrap items-center justify-between gap-3 border-t pt-3 text-xs'>
              <div className='flex flex-wrap items-center gap-3'>
                <div className='flex items-center gap-2'>
                  <ClockIcon
                    className='size-3.5 text-muted-foreground'
                    aria-hidden
                  />
                  <span className='font-medium'>定时自动同步总开关</span>
                  <Switch
                    aria-label='定时自动同步总开关'
                    checked={settings.autoSyncEnabled}
                    disabled={busyKey === 'settings'}
                    onCheckedChange={(checked) =>
                      void handleUpdateSettings(
                        { autoSyncEnabled: checked },
                        checked
                          ? '已开启定时自动同步（Scheduler 每 5 分钟巡检到期单元）'
                          : '已暂停全局定时自动同步',
                      )
                    }
                  />
                  <StatusBadge
                    tone={settings.autoSyncEnabled ? 'success' : 'neutral'}
                  >
                    {settings.autoSyncEnabled
                      ? `运行中 · 已勾选 ${totals?.autoSyncEnabledUnits ?? 0} 表`
                      : `已暂停 · 已勾选 ${totals?.autoSyncEnabledUnits ?? 0} 表`}
                  </StatusBadge>
                </div>

                <label className='flex items-center gap-1'>
                  <span className='text-muted-foreground'>默认间隔：</span>
                  <select
                    aria-label='全局默认同步间隔'
                    className='h-7 rounded-md border border-input bg-background px-2 text-xs'
                    value={settings.defaultIntervalMinutes}
                    disabled={busyKey === 'settings'}
                    onChange={(e) =>
                      void handleUpdateSettings({
                        defaultIntervalMinutes: Number(e.target.value),
                      })
                    }
                  >
                    {INTERVAL_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className='flex flex-wrap items-center gap-2'>
                <Button
                  size='sm'
                  onClick={() => {
                    setBatchMode('until_all_done');
                    setBatchScope(
                      selectedGroup !== 'all' ? 'domainGroup' : 'unfinished',
                    );
                    setBatchDialogOpen(true);
                  }}
                >
                  <LayersIcon className='size-3.5' aria-hidden />
                  {isBgJobRunning ? '查看后台持续拉取' : '后台持续拉取直到完成'}
                </Button>
                <PendingButton
                  size='sm'
                  variant='outline'
                  busy={busyKey === 'batch-auto-sync'}
                  pendingLabel='批量配置中…'
                  onClick={() => void handleBatchAutoSync(true, 'unfinished')}
                >
                  <ClockIcon className='size-3.5' aria-hidden />
                  一键开启未完成表定时续拉
                </PendingButton>
                <PendingButton
                  size='sm'
                  variant='outline'
                  busy={busyKey === 'auto-run'}
                  pendingLabel='巡检执行中…'
                  onClick={() => void handleAutoRunDue()}
                >
                  <PlayIcon className='size-3.5' aria-hidden />
                  立即执行到期自动同步
                </PendingButton>
              </div>
            </div>

            <div className='text-xs text-muted-foreground'>
              {settings.guardReason}{' '}
              点击「后台持续拉取直到完成」可在后台分轮自动续拉所有未完结业务表并自动跳过异常表，页面可随时刷新或切换。
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* 后台持续全量回填实时进度条 */}
      {bgJobData &&
      bgJobData.status !== 'idle' &&
      bgJobData.jobId !== dismissedJobId ? (
        <Card className='border-primary/40 bg-primary/5'>
          <CardContent className='space-y-2.5 py-3 text-xs'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
              <div className='flex flex-wrap items-center gap-2'>
                <StatusBadge
                  tone={
                    bgJobData.status === 'running'
                      ? 'info'
                      : bgJobData.status === 'completed'
                        ? 'success'
                        : 'warning'
                  }
                >
                  {bgJobData.status === 'running'
                    ? `后台拉取中 · 第 ${bgJobData.round} 轮`
                    : bgJobData.status === 'completed'
                      ? '后台任务已完成'
                      : '后台任务已停止（断点已保留）'}
                </StatusBadge>
                <span className='font-medium text-foreground'>
                  已完成 {bgJobData.completedUnits}/{bgJobData.totalUnits} 表
                  {bgJobData.failedUnits > 0
                    ? ` · 已跳过异常 ${bgJobData.failedUnits} 表`
                    : ''}
                  {bgJobData.remainingUnits > 0
                    ? ` · 剩余 ${bgJobData.remainingUnits} 表`
                    : ''}
                </span>
                <span className='text-muted-foreground'>
                  累计拉取 {bgJobData.totalFetched.toLocaleString('zh-CN')}{' '}
                  条（新增 {bgJobData.totalInserted.toLocaleString('zh-CN')} /
                  更新 {bgJobData.totalUpdated.toLocaleString('zh-CN')}）
                </span>
              </div>
              <div className='flex items-center gap-2'>
                {bgJobData.status === 'running' ? (
                  <PendingButton
                    size='sm'
                    variant='outline'
                    busy={busyKey === 'cancel-job'}
                    pendingLabel='停止中…'
                    onClick={() => void handleCancelBackgroundJob()}
                  >
                    <SquareIcon className='size-3' aria-hidden />
                    停止后台任务（保留断点）
                  </PendingButton>
                ) : (
                  <Button
                    size='sm'
                    variant='ghost'
                    onClick={() => setDismissedJobId(bgJobData.jobId)}
                  >
                    收起提示
                  </Button>
                )}
              </div>
            </div>
            <div className='h-2 w-full overflow-hidden rounded-full bg-muted'>
              <div
                className='h-full rounded-full bg-primary transition-all duration-300'
                style={{
                  width: `${
                    bgJobData.totalUnits > 0
                      ? Math.min(
                          100,
                          Math.round(
                            ((bgJobData.completedUnits +
                              bgJobData.failedUnits) /
                              bgJobData.totalUnits) *
                              100,
                          ),
                        )
                      : 0
                  }%`,
                }}
              />
            </div>
            <div className='text-muted-foreground'>{bgJobData.message}</div>
          </CardContent>
        </Card>
      ) : null}

      {/* 全局关键指标概览（全卡片支持点击钻取至对应明细页签） */}
      <div className='grid gap-3 sm:grid-cols-4'>
        <button
          type='button'
          className='text-left group'
          onClick={() => {
            updateViewParams({ tab: 'apis', group: 'all' });
          }}
        >
          <Card className='transition-colors group-hover:border-primary/60 group-hover:bg-muted/20'>
            <CardHeader className='pb-1'>
              <CardTitle className='text-xs text-muted-foreground flex items-center justify-between gap-1.5'>
                <span className='flex items-center gap-1.5'>
                  <CheckCircle2Icon className='size-3.5' aria-hidden />
                  已开通只读 API 总数
                </span>
                <ArrowUpRightIcon
                  className='size-3.5 opacity-60 group-hover:opacity-100'
                  aria-hidden
                />
              </CardTitle>
            </CardHeader>
            <CardContent className='text-2xl font-semibold tabular-nums'>
              {totals?.totalAuthorizedApis ?? 60} 条
              <span className='ml-2 text-xs font-normal text-muted-foreground'>
                点击查看 {totals?.totalUnits ?? 31} 个单元目录
              </span>
            </CardContent>
          </Card>
        </button>

        <button
          type='button'
          className='text-left group'
          onClick={() => {
            setRecordPage((p) => ({ ...p, pageIndex: 0 }));
            updateViewParams({
              tab: 'records',
              group: 'all',
              unit: 'all',
              project: null,
              missingPrj: null,
            });
          }}
        >
          <Card className='transition-colors group-hover:border-primary/60 group-hover:bg-muted/20'>
            <CardHeader className='pb-1'>
              <CardTitle className='text-xs text-muted-foreground flex items-center justify-between gap-1.5'>
                <span className='flex items-center gap-1.5'>
                  <DatabaseIcon className='size-3.5' aria-hidden />
                  本地已导入只读总行数
                </span>
                <ArrowUpRightIcon
                  className='size-3.5 opacity-60 group-hover:opacity-100'
                  aria-hidden
                />
              </CardTitle>
            </CardHeader>
            <CardContent className='text-2xl font-semibold tabular-nums'>
              {(totals?.totalLocalRows ?? 0).toLocaleString('zh-CN')} 条
              <span className='ml-2 text-xs font-normal text-muted-foreground'>
                已覆盖 {totals?.syncedUnits ?? 0} 表 · 点击钻取
              </span>
            </CardContent>
          </Card>
        </button>

        <button
          type='button'
          className='text-left group'
          onClick={() => {
            updateViewParams({ tab: 'org', group: 'all' });
          }}
        >
          <Card className='transition-colors group-hover:border-primary/60 group-hover:bg-muted/20'>
            <CardHeader className='pb-1'>
              <CardTitle className='text-xs text-muted-foreground flex items-center justify-between gap-1.5'>
                <span className='flex items-center gap-1.5'>
                  <UsersIcon className='size-3.5' aria-hidden />
                  组织角色与责任人映射
                </span>
                <ArrowUpRightIcon
                  className='size-3.5 opacity-60 group-hover:opacity-100'
                  aria-hidden
                />
              </CardTitle>
            </CardHeader>
            <CardContent className='text-2xl font-semibold tabular-nums'>
              {totals?.orgMembersCount ?? 0} 人
              <span className='ml-2 text-xs font-normal text-muted-foreground'>
                点击查看具体名单与绑定
              </span>
            </CardContent>
          </Card>
        </button>

        <Card className='transition-colors hover:border-primary/60'>
          <CardHeader className='pb-1'>
            <CardTitle className='text-xs text-muted-foreground flex items-center justify-between gap-1.5'>
              <span className='flex items-center gap-1.5'>
                <AlertTriangleIcon className='size-3.5' aria-hidden />
                拉取异常 vs 数据健康度
              </span>
              <ArrowUpRightIcon className='size-3.5 opacity-60' aria-hidden />
            </CardTitle>
          </CardHeader>
          <CardContent className='space-y-1.5'>
            <div className='flex flex-wrap items-center gap-3 text-xs'>
              <button
                type='button'
                className='text-left hover:underline cursor-pointer'
                onClick={() => {
                  setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({
                    tab: 'anomalies',
                    group: 'all',
                    anomalyUnit: 'all',
                    anomalyCategory: 'sync_error',
                    anomalyStatus: 'open',
                  });
                }}
              >
                <span className='text-muted-foreground'>拉取异常：</span>
                <strong className='text-lg tabular-nums text-destructive'>
                  {totals?.openSyncErrors ?? 0}
                </strong>
              </button>
              <button
                type='button'
                className='text-left hover:underline cursor-pointer'
                onClick={() => {
                  setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({
                    tab: 'anomalies',
                    group: 'all',
                    anomalyUnit: 'all',
                    anomalyCategory: 'data_health',
                    anomalyStatus: 'open',
                  });
                }}
              >
                <span className='text-muted-foreground'>数据健康度：</span>
                <strong className='text-lg tabular-nums text-primary'>
                  {totals?.openDataHealthIssues ?? 0}
                </strong>
              </button>
            </div>
            <div className='text-[11px] text-muted-foreground'>
              点击分别钻取 IT 配置排查或业务质检
            </div>
          </CardContent>
        </Card>
      </div>

      {/* 6 大业务领域分类筛选卡片 */}
      <div className='grid gap-2.5 sm:grid-cols-3 lg:grid-cols-6'>
        {domainGroups.map((g) => {
          const active = selectedGroup === g.key;
          return (
            <div
              key={g.key}
              className={`rounded-lg border p-3 text-left transition-colors ${
                active
                  ? 'border-primary bg-primary/5 ring-1 ring-primary'
                  : 'border-border bg-card hover:bg-muted/40'
              }`}
            >
              <button
                type='button'
                className='w-full text-left cursor-pointer'
                onClick={() => {
                  const nextGroup = selectedGroup === g.key ? 'all' : g.key;
                  setUnitStatusFilter('all');
                  setUnitQuickFilter('all');
                  setCatalogSearch('');
                  setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                  setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                  setRecordSearch('');
                  setRecordFilterValue('');
                  // 统一回到该领域默认的「业务表同步管理」全量视图，避免停留在不同子 Tab 造成切换错乱
                  updateViewParams({
                    tab: 'units',
                    group: nextGroup,
                    unit: null,
                    project: null,
                    missingPrj: null,
                    anomalyUnit: null,
                    anomalyCategory: null,
                  });
                }}
              >
                <div className='text-xs font-semibold truncate'>{g.title}</div>
                <div className='mt-1 flex items-baseline justify-between'>
                  <span className='text-lg font-bold tabular-nums'>
                    {g.localRows.toLocaleString('zh-CN')}
                  </span>
                  <span className='text-[11px] text-muted-foreground'>
                    {g.unitCount}表 / {g.apiCount} API
                  </span>
                </div>
              </button>
              <div className='mt-1 flex items-center justify-between text-[11px] text-muted-foreground'>
                <span className='truncate'>{g.defaultRoleTitle}</span>
                {g.openAnomalies > 0 ? (
                  <button
                    type='button'
                    className='text-destructive font-medium hover:underline cursor-pointer'
                    onClick={() => {
                      setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                      updateViewParams({
                        tab: 'anomalies',
                        group: g.key,
                        anomalyUnit: 'all',
                        anomalyStatus: 'open',
                      });
                    }}
                  >
                    {g.openAnomalies} 异常 →
                  </button>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>

      {/* 统一钻取返回导航栏：进入任意子页签/筛选视图时始终可见 */}
      {hasDrilldownContext ? (
        <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-xs'>
          <div className='flex flex-wrap items-center gap-2'>
            <Button size='sm' variant='outline' onClick={handleGoBack}>
              <ArrowLeftIcon className='size-3.5' aria-hidden />
              返回上一视图
            </Button>
            <Button size='sm' variant='ghost' onClick={handleResetToOverview}>
              返回业务表总览
            </Button>
            <span className='text-muted-foreground'>
              当前视图：
              <strong className='text-foreground'>{currentTabTitle}</strong>
              {selectedGroup !== 'all'
                ? ` · 分类：${domainGroups.find((g) => g.key === selectedGroup)?.title ?? selectedGroup}`
                : ''}
            </span>
          </div>
        </div>
      ) : null}

      {/* 主体功能页签 */}
      <Tabs
        value={tab}
        onValueChange={(next) => {
          if (typeof next === 'string') {
            updateViewParams({ tab: next });
          }
        }}
      >
        <TabsList>
          <TabsTrigger value='units'>
            业务表同步管理 ({units.length})
          </TabsTrigger>
          <TabsTrigger value='apis'>
            已开通 API 目录 ({apis.length})
          </TabsTrigger>
          <TabsTrigger value='records'>只读台账明细查询</TabsTrigger>
          <TabsTrigger value='topology'>业财工程拓扑</TabsTrigger>
          <TabsTrigger value='org'>组织角色与责任人映射</TabsTrigger>
          <TabsTrigger value='anomalies'>
            数据校验与上下游通知 ({totals?.openAnomalies ?? 0})
          </TabsTrigger>
          <TabsTrigger value='logs'>同步批次日志</TabsTrigger>
        </TabsList>

        {/* 页签 1：31个业务能力单元同步矩阵（紧凑排版 + 状态/专项筛选 + 量级 + 断点位置 + 自动同步开关） */}
        <TabsContent value='units' className='mt-4 space-y-3'>
          <div className='flex flex-wrap items-center gap-2 rounded-lg border bg-card p-2.5 text-xs'>
            <span className='text-muted-foreground'>列筛选：</span>
            <select
              aria-label='按同步状态筛选'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={unitStatusFilter}
              onChange={(e) => setUnitStatusFilter(e.target.value)}
            >
              <option value='all'>全部同步状态</option>
              <option value='succeeded'>正常 (succeeded)</option>
              <option value='failed'>失败 (failed)</option>
              <option value='idle'>未同步 (idle)</option>
            </select>
            <select
              aria-label='按专项状态筛选'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={unitQuickFilter}
              onChange={(e) => setUnitQuickFilter(e.target.value)}
            >
              <option value='all'>全部阶段与告警</option>
              <option value='sync_error'>仅看拉取失败 / 拉取异常</option>
              <option value='data_health'>仅看数据健康度告警</option>
              <option value='backfilling'>仅看断点回填中</option>
              <option value='incremental'>仅看已入增量模式</option>
              <option value='auto_sync'>仅看已开自动同步</option>
            </select>
            {unitStatusFilter !== 'all' || unitQuickFilter !== 'all' ? (
              <Button
                size='sm'
                variant='ghost'
                onClick={() => {
                  setUnitStatusFilter('all');
                  setUnitQuickFilter('all');
                }}
              >
                重置筛选 ({filteredUnits.length}/{units.length})
              </Button>
            ) : null}
            <div className='ml-auto'>
              <Button
                size='sm'
                variant='outline'
                onClick={handleExportUnitsCsv}
              >
                <DownloadIcon className='size-3.5' aria-hidden />
                导出当前表清单 (Excel/CSV)
              </Button>
            </div>
          </div>

          <DataTable
            columns={unitColumns}
            data={filteredUnits}
            loading={catalog.loading}
            loadingIdentity={`units-${catalogQueryStr}-${unitStatusFilter}-${unitQuickFilter}`}
            onRetry={catalog.reload}
            searchBox={{
              value: catalogSearch,
              label: '搜索业务表或功能',
              onSearch: setCatalogSearch,
              placeholder: '搜表名、模块（如：采购、收款、项目、现存量）…',
            }}
          />
        </TabsContent>

        {/* 页签 2：60条已开通只读 API 全量目录 */}
        <TabsContent value='apis' className='mt-4 space-y-3'>
          <div className='flex items-center justify-end'>
            <Button size='sm' variant='outline' onClick={handleExportApisCsv}>
              <DownloadIcon className='size-3.5' aria-hidden />
              导出当前 API 目录 (Excel/CSV)
            </Button>
          </div>
          <DataTable
            columns={apiColumns}
            data={apis}
            loading={catalog.loading}
            loadingIdentity={`apis-${catalogQueryStr}`}
            onRetry={catalog.reload}
            searchBox={{
              value: catalogSearch,
              label: '搜索已开通 API',
              onSearch: setCatalogSearch,
              placeholder: '搜 API 名称、/yonbip/ 路径或业务用途…',
            }}
          />
        </TabsContent>

        {/* 页签 3：统一标准化只读台账明细（支持原地同步 + 异常/项目钻取 + 自定义显示列） */}
        <TabsContent value='records' className='mt-4 space-y-3'>
          <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-card p-3 text-xs'>
            <div className='flex flex-wrap items-center gap-2'>
              <span className='text-muted-foreground'>按业务表筛选：</span>
              <select
                aria-label='选择查询业务表'
                className='h-8 rounded-md border border-input bg-background px-2.5 text-sm'
                value={selectedUnitForRecords}
                onChange={(e) => {
                  setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({
                    unit: e.target.value,
                    missingPrj: null,
                  });
                }}
              >
                <option value='all'>
                  {selectedGroup !== 'all'
                    ? `全部【${domainGroups.find((g) => g.key === selectedGroup)?.title ?? selectedGroup}】业务表`
                    : '全部已同步业务表'}
                </option>
                {(selectedGroup !== 'all'
                  ? allUnits.filter((u) => u.domainGroup === selectedGroup)
                  : allUnits
                ).map((u) => (
                  <option key={u.unitKey} value={u.unitKey}>
                    {u.title} ({u.localRows.toLocaleString('zh-CN')}
                    {u.remoteTotal !== null
                      ? ` / ${u.remoteTotal.toLocaleString('zh-CN')}`
                      : ' 条'}
                    )
                  </option>
                ))}
              </select>

              {activeRecordUnit ? (
                <span className='text-muted-foreground'>
                  {activeRecordUnit.syncPhase === 'backfilling'
                    ? `断点：下次续拉第 ${activeRecordUnit.backfillNextPage} 页`
                    : activeRecordUnit.cursor
                      ? `增量水位：${activeRecordUnit.cursor}`
                      : '尚未拉取'}
                </span>
              ) : null}
            </div>

            <div className='flex flex-wrap items-center gap-2'>
              <PendingButton
                size='sm'
                variant='outline'
                busy={busyKey === 'export-csv'}
                pendingLabel='导出中…'
                onClick={() => void handleExportRecordsCsv()}
              >
                <DownloadIcon className='size-3.5' aria-hidden />
                导出当前筛选 (CSV)
              </PendingButton>
              {activeRecordUnit ? (
                <>
                  <PendingButton
                    size='sm'
                    busy={busyKey === `unit-${activeRecordUnit.unitKey}`}
                    pendingLabel='同步中…'
                    onClick={() =>
                      void handleTriggerUnit(
                        activeRecordUnit.unitKey,
                        'incremental',
                      )
                    }
                  >
                    <PlayIcon className='size-3.5' aria-hidden />
                    {activeRecordUnit.syncPhase === 'backfilling'
                      ? `继续同步第 ${activeRecordUnit.backfillNextPage} 页`
                      : `立即同步当前表 (${isLiveOpenApi ? 'OpenAPI' : 'Mock'})`}
                  </PendingButton>

                  <Button
                    size='sm'
                    variant='outline'
                    onClick={openColumnDialog}
                  >
                    <Columns3Icon className='size-3.5' aria-hidden />
                    配置显示列 ({activeVisibleColumnKeys.length})
                  </Button>

                  <Button
                    size='sm'
                    variant='ghost'
                    onClick={() => openConfigDialog(activeRecordUnit)}
                  >
                    <Settings2Icon className='size-3.5' aria-hidden />
                    表设置
                  </Button>
                </>
              ) : null}
            </div>
          </div>

          <div className='flex flex-wrap items-center gap-2 rounded-lg border bg-card p-2.5 text-xs'>
            <span className='text-muted-foreground'>字段筛选：</span>
            <select
              aria-label='按数据源筛选台账'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={recordSourceFilter}
              onChange={(e) => {
                setRecordSourceFilter(
                  e.target.value as 'all' | 'real' | 'mock',
                );
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              }}
            >
              <option value='all'>全部数据源</option>
              <option value='real'>仅 YS 真数据</option>
              <option value='mock'>仅 Mock 样本</option>
            </select>

            <select
              aria-label='选择筛选字段'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={recordFilterField}
              onChange={(e) => {
                setRecordFilterField(e.target.value);
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              }}
            >
              {RECORD_FILTER_FIELD_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <Input
              value={recordFilterValue}
              onChange={(e) => {
                setRecordFilterValue(e.target.value);
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              }}
              placeholder='输入该字段包含的值…'
              className='h-8 w-48 text-xs'
            />

            <label className='flex items-center gap-1.5 cursor-pointer select-none'>
              <Checkbox
                checked={missingProjectOnly}
                onCheckedChange={(checked) => {
                  setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({ missingPrj: checked ? '1' : null });
                }}
              />
              <span>仅看缺项目编码</span>
            </label>

            {recordSourceFilter !== 'all' ||
            recordFilterValue.trim() ||
            missingProjectOnly ? (
              <Button
                size='sm'
                variant='ghost'
                onClick={() => {
                  setRecordSourceFilter('all');
                  setRecordFilterValue('');
                  setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({ missingPrj: null });
                }}
              >
                清除字段筛选
              </Button>
            ) : null}
          </div>

          {projectFilter || missingProjectOnly ? (
            <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3 py-2 text-xs'>
              <div className='flex flex-wrap items-center gap-2'>
                {projectFilter ? (
                  <span>
                    当前按项目跨表钻取：
                    <strong className='font-mono text-foreground'>
                      {projectFilter}
                    </strong>
                  </span>
                ) : null}
                {missingProjectOnly ? (
                  <span>
                    当前仅展示<strong>缺失项目编码的异常单据</strong>
                    （可在右侧「查看JSON」核实原始字段，例如是否属于“非项目销售”或需在
                    YonSuite 补填项目号）
                  </span>
                ) : null}
              </div>
              <Button
                size='sm'
                variant='ghost'
                onClick={() => {
                  setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({ project: null, missingPrj: null });
                }}
              >
                清除钻取筛选
              </Button>
            </div>
          ) : null}

          {activeRecordUnit &&
          activeRecordUnit.localRows === 0 &&
          !records.loading ? (
            <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed bg-muted/30 p-4 text-xs'>
              <div className='space-y-0.5'>
                <div className='font-medium text-foreground'>
                  【{activeRecordUnit.title}】本地尚无镜像数据
                </div>
                <div className='text-muted-foreground'>
                  当前数据源为{' '}
                  <strong>
                    {isLiveOpenApi ? 'YonSuite OpenAPI 真同步' : '本地 Mock'}
                  </strong>
                  ，点击右侧按钮即可立即拉取（受单次 {settings?.maxPagesPerRun}{' '}
                  页、{settings?.qpsLimit} req/s 护栏保护）。
                </div>
              </div>
              <PendingButton
                size='sm'
                busy={busyKey === `unit-${activeRecordUnit.unitKey}`}
                pendingLabel='正在拉取…'
                onClick={() =>
                  void handleTriggerUnit(
                    activeRecordUnit.unitKey,
                    'incremental',
                  )
                }
              >
                <PlayIcon className='size-3.5' aria-hidden />
                立即拉取【{activeRecordUnit.title}】
              </PendingButton>
            </div>
          ) : null}

          <DataTable
            columns={recordColumns}
            data={records.data?.data ?? []}
            manualPagination
            rowCount={records.data?.meta.total ?? 0}
            paginationState={recordPage}
            onPaginationChange={setRecordPage}
            loading={records.loading}
            loadingIdentity={`records-${recordsQueryStr}`}
            onRetry={records.reload}
            searchBox={{
              value: recordSearch,
              label: '搜索台账明细',
              onSearch: (v) => {
                setRecordSearch(v);
                setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              },
              placeholder: '搜单据号、项目编码、客户/供应商或物料名称…',
            }}
          />
        </TabsContent>

        {/* 页签 4：组织员工、BIP角色与本地通知接收人绑定 */}
        <TabsContent value='org' className='mt-4 space-y-3'>
          <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/30 p-3 text-xs'>
            <div>
              <strong>组织角色与异常通知路由规则：</strong>
              单据检出问题时，优先匹配单据经办人姓名 →
              其次按业务表所属岗位角色匹配下方责任人 → 发送实时提醒至绑定的本地
              NocoBase 用户收件箱（右上角铃铛）。
            </div>
            <div className='flex flex-wrap items-center gap-2'>
              <Button size='sm' variant='outline' onClick={handleExportOrgCsv}>
                <DownloadIcon className='size-3.5' aria-hidden />
                导出组织映射 (Excel/CSV)
              </Button>
              <PendingButton
                size='sm'
                busy={busyKey === 'sync-org'}
                pendingLabel='正在同步组织与角色…'
                onClick={() => void handleSyncOrg()}
              >
                <UsersIcon className='size-3.5' aria-hidden />
                同步 YonSuite 员工与角色
              </PendingButton>
            </div>
          </div>

          <div className='overflow-x-auto rounded-lg border'>
            <table className='w-full text-sm'>
              <thead className='bg-muted/50 text-left text-xs text-muted-foreground'>
                <tr>
                  <th className='p-3'>员工姓名 / 工号</th>
                  <th className='p-3'>用友部门 / 组织</th>
                  <th className='p-3'>YonSuite BIP 角色</th>
                  <th className='p-3'>映射业务职责角色</th>
                  <th className='p-3'>关联本地 NocoBase 通知账号</th>
                  <th className='p-3'>告警通知</th>
                </tr>
              </thead>
              <tbody className='divide-y'>
                {(orgMembers.data?.data.rows ?? []).length === 0 ? (
                  <tr>
                    <td
                      colSpan={6}
                      className='p-6 text-center text-muted-foreground'
                    >
                      暂无组织角色成员，请点击右上方「同步 YonSuite
                      员工与角色」初始化。
                    </td>
                  </tr>
                ) : (
                  (orgMembers.data?.data.rows ?? []).map((m) => (
                    <tr key={m.id}>
                      <td className='p-3 font-medium'>
                        <div>{m.name}</div>
                        <div className='text-xs text-muted-foreground'>
                          {m.staffCode || m.ysMemberKey}
                        </div>
                      </td>
                      <td className='p-3 text-xs'>
                        <div>{m.deptName || '—'}</div>
                        <div className='text-muted-foreground'>
                          {m.orgName || ''}
                        </div>
                      </td>
                      <td className='p-3 text-xs'>{m.ysRoleNames || '—'}</td>
                      <td className='p-3'>
                        <select
                          aria-label={`${m.name}的业务职责`}
                          className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                          value={m.businessRole}
                          disabled={busyKey === `org-${m.id}`}
                          onChange={(e) =>
                            void handleUpdateOrgMember(m.id, {
                              businessRole: e.target.value,
                            })
                          }
                        >
                          {ROLE_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className='p-3'>
                        <select
                          aria-label={`${m.name}绑定的本地用户`}
                          className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                          value={m.nocobaseUserId ?? ''}
                          disabled={busyKey === `org-${m.id}`}
                          onChange={(e) =>
                            void handleUpdateOrgMember(m.id, {
                              nocobaseUserId: e.target.value || null,
                            })
                          }
                        >
                          <option value=''>-- 未绑定 --</option>
                          {(orgMembers.data?.data.localUsers ?? []).map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.displayName} ({u.email || u.username})
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className='p-3'>
                        <Button
                          size='sm'
                          variant={m.notifyEnabled ? 'outline' : 'ghost'}
                          disabled={busyKey === `org-${m.id}`}
                          onClick={() =>
                            void handleUpdateOrgMember(m.id, {
                              notifyEnabled: !m.notifyEnabled,
                            })
                          }
                        >
                          {m.notifyEnabled ? '已启用' : '已暂停'}
                        </Button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </TabsContent>

        {/* 页签 5：拉取异常 vs 数据健康度（拆分处置） */}
        <TabsContent value='anomalies' className='mt-4 space-y-3'>
          <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-card p-2.5 text-xs'>
            <div className='flex flex-wrap items-center gap-2'>
              <div className='flex items-center gap-1'>
                <Button
                  size='sm'
                  variant={anomalyCategory === 'all' ? 'default' : 'outline'}
                  onClick={() => {
                    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                    updateViewParams({ anomalyCategory: 'all' });
                  }}
                >
                  全部 ({totals?.openAnomalies ?? 0})
                </Button>
                <Button
                  size='sm'
                  variant={
                    anomalyCategory === 'sync_error' ? 'default' : 'outline'
                  }
                  onClick={() => {
                    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                    updateViewParams({ anomalyCategory: 'sync_error' });
                  }}
                >
                  拉取/同步异常 ({totals?.openSyncErrors ?? 0})
                </Button>
                <Button
                  size='sm'
                  variant={
                    anomalyCategory === 'data_health' ? 'default' : 'outline'
                  }
                  onClick={() => {
                    setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                    updateViewParams({ anomalyCategory: 'data_health' });
                  }}
                >
                  数据健康度 ({totals?.openDataHealthIssues ?? 0})
                </Button>
              </div>

              <span className='text-muted-foreground'>处理状态：</span>
              <select
                aria-label='异常状态筛选'
                className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                value={anomalyStatus}
                onChange={(e) => {
                  setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
                  updateViewParams({ anomalyStatus: e.target.value });
                }}
              >
                <option value='open'>待处理 (open)</option>
                <option value='resolved'>已解决归档 (resolved)</option>
                <option value='all'>全部状态</option>
              </select>

              {anomalyUnitFilter !== 'all' ? (
                <div className='flex items-center gap-1.5 rounded-md border bg-muted/40 px-2 py-1'>
                  <span>
                    已限定业务表：
                    <strong>
                      {allUnits.find((u) => u.unitKey === anomalyUnitFilter)
                        ?.title ?? anomalyUnitFilter}
                    </strong>
                  </span>
                  <Button
                    size='sm'
                    variant='ghost'
                    className='h-6 px-1.5 text-xs'
                    onClick={() => updateViewParams({ anomalyUnit: null })}
                  >
                    清除
                  </Button>
                </div>
              ) : null}
            </div>
            <PendingButton
              size='sm'
              variant='outline'
              busy={busyKey === 'export-anomalies'}
              pendingLabel='导出中…'
              onClick={() => void handleExportAnomaliesCsv()}
            >
              <DownloadIcon className='size-3.5' aria-hidden />
              导出当前筛选异常 (Excel/CSV)
            </PendingButton>
          </div>

          <DataTable
            columns={anomalyColumns}
            data={anomalies.data?.data ?? []}
            manualPagination
            rowCount={anomalies.data?.meta.total ?? 0}
            paginationState={anomalyPage}
            onPaginationChange={setAnomalyPage}
            loading={anomalies.loading}
            loadingIdentity={`anomalies-${anomaliesQueryStr}`}
            onRetry={anomalies.reload}
            searchBox={{
              value: anomalySearch,
              label: '搜索异常或项目号',
              onSearch: (v) => {
                setAnomalySearch(v);
                setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
              },
              placeholder: '搜问题标题、单据号或项目编码…',
            }}
          />
        </TabsContent>

        {/* 页签 6：同步批次日志（支持按结果、同步单元、数据源筛选） */}
        <TabsContent value='logs' className='mt-4 space-y-3'>
          <div className='flex flex-wrap items-center gap-2 rounded-lg border bg-card p-2.5 text-xs'>
            <span className='text-muted-foreground'>列筛选：</span>
            <select
              aria-label='按执行结果筛选日志'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={logStatusFilter}
              onChange={(e) => {
                setLogStatusFilter(e.target.value);
                setLogPage((p) => ({ ...p, pageIndex: 0 }));
              }}
            >
              <option value='all'>全部结果</option>
              <option value='failed'>仅看失败 (failed)</option>
              <option value='succeeded'>仅看成功 (succeeded)</option>
            </select>

            <select
              aria-label='按同步单元筛选日志'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={logDomainFilter}
              onChange={(e) => {
                setLogDomainFilter(e.target.value);
                setLogPage((p) => ({ ...p, pageIndex: 0 }));
              }}
            >
              <option value='all'>全部同步单元</option>
              {allUnits.map((u) => (
                <option key={u.unitKey} value={u.unitKey}>
                  {u.title} ({u.unitKey})
                </option>
              ))}
            </select>

            <select
              aria-label='按数据源筛选日志'
              className='h-8 rounded-md border border-input bg-background px-2 text-xs'
              value={logModeFilter}
              onChange={(e) => {
                setLogModeFilter(e.target.value);
                setLogPage((p) => ({ ...p, pageIndex: 0 }));
              }}
            >
              <option value='all'>全部数据源</option>
              <option value='openapi'>OpenAPI 真同步</option>
              <option value='mock'>Mock 样本</option>
            </select>

            {logStatusFilter !== 'all' ||
            logDomainFilter !== 'all' ||
            logModeFilter !== 'all' ? (
              <Button
                size='sm'
                variant='ghost'
                onClick={() => {
                  setLogStatusFilter('all');
                  setLogDomainFilter('all');
                  setLogModeFilter('all');
                  setLogPage((p) => ({ ...p, pageIndex: 0 }));
                }}
              >
                重置日志筛选
              </Button>
            ) : null}
            <div className='ml-auto'>
              <PendingButton
                size='sm'
                variant='outline'
                busy={busyKey === 'export-logs'}
                pendingLabel='导出中…'
                onClick={() => void handleExportLogsCsv()}
              >
                <DownloadIcon className='size-3.5' aria-hidden />
                导出当前筛选日志 (Excel/CSV)
              </PendingButton>
            </div>
          </div>

          <DataTable
            columns={logColumns}
            data={logs.data?.data ?? []}
            manualPagination
            rowCount={logs.data?.meta.total ?? 0}
            paginationState={logPage}
            onPaginationChange={setLogPage}
            loading={logs.loading}
            loadingIdentity={`logs-${logsQueryStr}`}
            onRetry={logs.reload}
            searchBox={{
              value: logSearch,
              label: '搜索同步批次日志',
              onSearch: (v) => {
                setLogSearch(v);
                setLogPage((p) => ({ ...p, pageIndex: 0 }));
              },
              placeholder: '搜批次号、单元标识或结果…',
            }}
          />
        </TabsContent>

        {/* 页签 7：全链路业财工程拓扑（明确关联字段、未明确/易断链依赖与录入注意事项） */}
        <TabsContent value='topology' className='mt-4'>
          <YsEngineeringTopologyView
            units={allUnits}
            selectedGroup={selectedGroup}
            onOpenUnitRecords={(uk) => {
              const target = allUnits.find((u) => u.unitKey === uk);
              setRecordPage((p) => ({ ...p, pageIndex: 0 }));
              updateViewParams({
                tab: 'records',
                group: target?.domainGroup ?? 'all',
                unit: uk,
                project: null,
                missingPrj: null,
              });
            }}
            onOpenUnitAnomalies={(uk) => {
              setAnomalyPage((p) => ({ ...p, pageIndex: 0 }));
              updateViewParams({
                tab: 'anomalies',
                group: 'all',
                anomalyUnit: uk,
                anomalyStatus: 'open',
              });
            }}
          />
        </TabsContent>
      </Tabs>

      {/* 单表同步策略、断点续拉与扩展参数配置弹窗 */}
      <Dialog
        open={configUnit !== null}
        onOpenChange={(open) => {
          if (!open) setConfigUnitKey(null);
        }}
      >
        <DialogContent className='max-w-xl'>
          <DialogHeader>
            <DialogTitle>
              单表同步配置：{configUnit?.title} ({configUnit?.unitKey})
            </DialogTitle>
            <DialogDescription>
              {configUnit?.erpModule} · {configUnit?.businessPurpose}
            </DialogDescription>
          </DialogHeader>

          {configUnit ? (
            <div className='space-y-4 text-xs'>
              <div className='rounded-md border bg-muted/30 p-3 space-y-1.5'>
                <div className='flex flex-wrap justify-between gap-2'>
                  <span>
                    本地 / 远端量级：
                    <strong className='tabular-nums'>
                      {configUnit.localRows.toLocaleString('zh-CN')}
                      {configUnit.remoteTotal !== null
                        ? ` / ${configUnit.remoteTotal.toLocaleString('zh-CN')}`
                        : ' 条'}
                    </strong>
                  </span>
                  <span>
                    当前阶段：
                    <strong>
                      {configUnit.syncPhase === 'incremental'
                        ? '增量水位线模式'
                        : configUnit.syncPhase === 'backfilling'
                          ? `历史回填断点（下次第 ${configUnit.backfillNextPage} 页）`
                          : '待首次拉取'}
                    </strong>
                  </span>
                </div>
                <div className='text-muted-foreground'>
                  增量水位线：{configUnit.cursor || '尚未建立'} ｜ 上次运行：
                  {formatDate(configUnit.lastRunAt || configUnit.lastSyncedAt)}
                </div>
                <div className='text-muted-foreground'>
                  上游：
                  {configUnit.upstreamUnits.map((x) => x.title).join('、') ||
                    '源头主数据'}{' '}
                  ｜ 下游：
                  {configUnit.downstreamUnits.map((x) => x.title).join('、') ||
                    '驾驶舱 / 期末总账'}
                </div>
                {configUnit.lastRunMessage ? (
                  <div className='text-muted-foreground break-all'>
                    最近记录：{configUnit.lastRunMessage}
                  </div>
                ) : null}
              </div>

              <div className='grid gap-3 sm:grid-cols-2'>
                <div className='flex items-center justify-between rounded-md border p-3'>
                  <div>
                    <div className='font-medium text-foreground'>
                      开启自动同步
                    </div>
                    <div className='text-muted-foreground'>
                      需同时开启顶部定时总开关
                    </div>
                  </div>
                  <Switch
                    checked={draftAutoSync}
                    onCheckedChange={setDraftAutoSync}
                  />
                </div>

                <div className='rounded-md border p-3 space-y-1'>
                  <div className='font-medium text-foreground'>同步间隔</div>
                  <select
                    aria-label='单表自动同步间隔'
                    className='h-8 w-full rounded-md border border-input bg-background px-2 text-xs'
                    value={draftInterval}
                    onChange={(e) => setDraftInterval(Number(e.target.value))}
                  >
                    {INTERVAL_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className='space-y-1.5'>
                <div className='font-medium text-foreground'>
                  扩展查询参数 JSON（可选）
                </div>
                {configUnit.extraParamsHint ? (
                  <div className='text-muted-foreground'>
                    {configUnit.extraParamsHint}
                  </div>
                ) : (
                  <div className='text-muted-foreground'>
                    如需为特定 YonSuite 接口附加查询条件，可填写 JSON 对象。
                  </div>
                )}
                <Textarea
                  rows={3}
                  value={draftExtraParamsText}
                  onChange={(e) => setDraftExtraParamsText(e.target.value)}
                  placeholder='例如 {"accbookCode":"001"}'
                  className='font-mono text-xs'
                />
              </div>

              <div className='rounded-md border p-3 space-y-2'>
                <div className='font-medium text-foreground'>
                  手动同步与断点控制
                </div>
                <div className='flex flex-wrap gap-2'>
                  <PendingButton
                    size='sm'
                    variant='outline'
                    busy={busyKey === `unit-${configUnit.unitKey}`}
                    pendingLabel='执行中…'
                    onClick={() =>
                      void handleTriggerUnit(configUnit.unitKey, 'incremental')
                    }
                  >
                    <PlayIcon className='size-3.5' aria-hidden />
                    {configUnit.syncPhase === 'backfilling'
                      ? `续拉第 ${configUnit.backfillNextPage} 页`
                      : '立即增量同步'}
                  </PendingButton>
                  <PendingButton
                    size='sm'
                    variant='outline'
                    busy={busyKey === `cfg-${configUnit.unitKey}`}
                    pendingLabel='重置中…'
                    onClick={() =>
                      void handleUpdateUnitConfig(
                        configUnit.unitKey,
                        { resetBackfill: true },
                        `已重置【${configUnit.title}】的回填断点与水位线`,
                      )
                    }
                  >
                    <RotateCcwIcon className='size-3.5' aria-hidden />
                    重置断点（从第1页重拉）
                  </PendingButton>
                </div>

                <div className='grid gap-2 pt-1 sm:grid-cols-3'>
                  <Input
                    value={draftRangeStart}
                    onChange={(e) => setDraftRangeStart(e.target.value)}
                    placeholder='开始时间 2026-01-01 00:00:00'
                    className='h-8 text-xs'
                  />
                  <Input
                    value={draftRangeEnd}
                    onChange={(e) => setDraftRangeEnd(e.target.value)}
                    placeholder='结束时间 2026-12-31 23:59:59'
                    className='h-8 text-xs'
                  />
                  <PendingButton
                    size='sm'
                    variant='secondary'
                    busy={busyKey === `unit-${configUnit.unitKey}`}
                    pendingLabel='补采中…'
                    onClick={() =>
                      void handleTriggerUnit(configUnit.unitKey, 'range', {
                        startTime: draftRangeStart.trim() || undefined,
                        endTime: draftRangeEnd.trim() || undefined,
                      })
                    }
                  >
                    按时间窗补采
                  </PendingButton>
                </div>
              </div>
            </div>
          ) : null}

          <DialogFooter>
            <Button variant='outline' onClick={() => setConfigUnitKey(null)}>
              取消
            </Button>
            <PendingButton
              busy={
                configUnit !== null && busyKey === `cfg-${configUnit.unitKey}`
              }
              pendingLabel='保存中…'
              onClick={() => void handleSaveUnitConfigDialog()}
            >
              保存单表配置
            </PendingButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 配置台账显示列弹窗（支持勾选标准列 + rawPayload 自动发现的真实 YonSuite 字段） */}
      <Dialog open={columnDialogOpen} onOpenChange={setColumnDialogOpen}>
        <DialogContent className='max-w-xl'>
          <DialogHeader>
            <DialogTitle>
              配置表格显示列：{activeRecordUnit?.title ?? ''}
            </DialogTitle>
            <DialogDescription>
              已基于本地最近 {unitFields.data?.data.sampleCount ?? 0}{' '}
              条记录自动发现 YonSuite 原始字段，勾选后将按当前业务表持久化保存。
            </DialogDescription>
          </DialogHeader>

          <div className='space-y-3'>
            <div className='flex flex-wrap items-center gap-2'>
              <Input
                value={columnFilterText}
                onChange={(e) => setColumnFilterText(e.target.value)}
                placeholder='搜索字段名、键名或示例值…'
                className='h-8 flex-1 min-w-[180px] text-xs'
              />
              <select
                aria-label='按字段来源筛选'
                className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                value={columnSourceFilter}
                onChange={(e) =>
                  setColumnSourceFilter(
                    e.target.value as 'all' | 'standard' | 'raw' | 'selected',
                  )
                }
              >
                <option value='all'>全部字段</option>
                <option value='standard'>仅标准列</option>
                <option value='raw'>仅原始字段</option>
                <option value='selected'>仅已勾选</option>
              </select>
              <Button
                size='sm'
                variant='outline'
                onClick={() =>
                  setDraftVisibleColumns([...DEFAULT_RECORD_VISIBLE_COLUMNS])
                }
              >
                恢复默认
              </Button>
            </div>

            <div className='max-h-80 overflow-y-auto rounded-md border divide-y'>
              {filteredFieldOptions.map((field) => {
                const checked = draftVisibleColumns.includes(field.key);
                return (
                  <label
                    key={field.key}
                    className='flex items-center justify-between gap-3 px-3 py-2 text-xs hover:bg-muted/40 cursor-pointer'
                  >
                    <div className='flex items-center gap-2.5 min-w-0'>
                      <Checkbox
                        checked={checked}
                        onCheckedChange={(next) => {
                          setDraftVisibleColumns((prev) =>
                            next
                              ? Array.from(new Set([...prev, field.key]))
                              : prev.filter((k) => k !== field.key),
                          );
                        }}
                      />
                      <div className='min-w-0'>
                        <div className='font-medium text-foreground flex items-center gap-1.5'>
                          <span>{field.label}</span>
                          <StatusBadge
                            tone={
                              field.source === 'standard' ? 'info' : 'neutral'
                            }
                          >
                            {field.source === 'standard'
                              ? '标准列'
                              : '原始字段'}
                          </StatusBadge>
                        </div>
                        <div className='text-[11px] text-muted-foreground truncate'>
                          <code>{field.key}</code>
                          {field.sample ? ` · 示例：${field.sample}` : ''}
                        </div>
                      </div>
                    </div>
                  </label>
                );
              })}
              {filteredFieldOptions.length === 0 ? (
                <div className='p-6 text-center text-xs text-muted-foreground'>
                  没有匹配的字段，请先同步该表数据以发现更多 YonSuite 原始字段。
                </div>
              ) : null}
            </div>
          </div>

          <DialogFooter>
            <Button
              variant='outline'
              onClick={() => setColumnDialogOpen(false)}
            >
              取消
            </Button>
            <PendingButton
              busy={
                activeRecordUnit !== null &&
                busyKey === `cfg-${activeRecordUnit.unitKey}`
              }
              pendingLabel='保存中…'
              onClick={() => void handleSaveColumnConfig()}
            >
              保存列配置
            </PendingButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 全局 / 批量手动拉取弹窗 */}
      <Dialog open={batchDialogOpen} onOpenChange={setBatchDialogOpen}>
        <DialogContent className='max-w-lg'>
          <DialogHeader>
            <DialogTitle>全局 / 批量手动拉取（限速串行保护）</DialogTitle>
            <DialogDescription>
              采用后台异步队列按限速（{settings?.qpsLimit ?? 2}{' '}
              req/s）轮询推进，中小表优先完成、大表稳步续拉，遇到单行/单表接口异常自动记录
              YS 源信息并略过，绝不阻断其余业务表同步。
            </DialogDescription>
          </DialogHeader>

          <div className='space-y-3 text-xs'>
            <div className='space-y-1.5'>
              <div className='font-medium text-foreground'>拉取模式</div>
              <div className='grid gap-2 sm:grid-cols-2'>
                <label className='flex items-start gap-2 rounded-md border p-2.5 cursor-pointer hover:bg-muted/30'>
                  <input
                    type='radio'
                    name='batch-mode'
                    className='mt-0.5'
                    checked={batchMode === 'until_all_done'}
                    onChange={() => setBatchMode('until_all_done')}
                  />
                  <div>
                    <div className='font-medium'>
                      持续拉取直到全部完成（推荐）
                    </div>
                    <div className='text-muted-foreground'>
                      后台自动分轮断点续拉，直至每张表回填完结；随时可停止
                    </div>
                  </div>
                </label>
                <label className='flex items-start gap-2 rounded-md border p-2.5 cursor-pointer hover:bg-muted/30'>
                  <input
                    type='radio'
                    name='batch-mode'
                    className='mt-0.5'
                    checked={batchMode === 'single_pass'}
                    onChange={() => setBatchMode('single_pass')}
                  />
                  <div>
                    <div className='font-medium'>
                      仅推进一轮（抽样 / 增量刷新）
                    </div>
                    <div className='text-muted-foreground'>
                      所选每张表仅执行一轮指定页数后自动结束
                    </div>
                  </div>
                </label>
              </div>
            </div>

            <div className='space-y-1.5'>
              <div className='font-medium text-foreground'>选择拉取范围</div>
              <div className='grid gap-2'>
                <label className='flex items-center gap-2 rounded-md border p-2.5 cursor-pointer hover:bg-muted/30'>
                  <input
                    type='radio'
                    name='batch-scope'
                    checked={batchScope === 'unfinished'}
                    onChange={() => setBatchScope('unfinished')}
                  />
                  <div>
                    <div className='font-medium'>
                      仅尚未回填完成的业务表（
                      {allUnits.filter((u) => !u.backfillDone).length}{' '}
                      张，推荐）
                    </div>
                    <div className='text-muted-foreground'>
                      自动跳过已完成表，集中推进所有断点中与未同步的表
                    </div>
                  </div>
                </label>

                <label className='flex items-center gap-2 rounded-md border p-2.5 cursor-pointer hover:bg-muted/30'>
                  <input
                    type='radio'
                    name='batch-scope'
                    checked={batchScope === 'all'}
                    onChange={() => setBatchScope('all')}
                  />
                  <div>
                    <div className='font-medium'>
                      全部 {totals?.totalUnits ?? 31} 个业务单元
                    </div>
                    <div className='text-muted-foreground'>
                      遍历 6
                      大领域全部表（已完结表自动走增量水位，未完结表续拉断点）
                    </div>
                  </div>
                </label>

                {selectedGroup !== 'all' ? (
                  <label className='flex items-center gap-2 rounded-md border p-2.5 cursor-pointer hover:bg-muted/30'>
                    <input
                      type='radio'
                      name='batch-scope'
                      checked={batchScope === 'domainGroup'}
                      onChange={() => setBatchScope('domainGroup')}
                    />
                    <div>
                      <div className='font-medium'>
                        仅当前选中分类：
                        {domainGroups.find((g) => g.key === selectedGroup)
                          ?.title ?? selectedGroup}
                      </div>
                      <div className='text-muted-foreground'>
                        仅拉取该分类域下的 {units.length} 张业务表
                      </div>
                    </div>
                  </label>
                ) : null}
              </div>
            </div>

            <div className='flex items-center justify-between gap-2 rounded-md border p-2.5'>
              <div>
                <div className='font-medium text-foreground'>
                  每轮每表推进页数
                </div>
                <div className='text-muted-foreground'>
                  轮询调度防止超大表阻塞中小表，建议 5～10 页/轮
                </div>
              </div>
              <select
                aria-label='每轮每表推进页数'
                className='h-8 rounded-md border border-input bg-background px-2 text-xs'
                value={batchPagesPerCycle}
                onChange={(e) => setBatchPagesPerCycle(Number(e.target.value))}
              >
                <option value={3}>3 页 / 轮 (150条)</option>
                <option value={5}>5 页 / 轮 (250条 · 推荐)</option>
                <option value={10}>10 页 / 轮 (500条)</option>
                <option value={20}>20 页 / 轮 (1000条)</option>
              </select>
            </div>
          </div>

          <DialogFooter>
            <Button variant='outline' onClick={() => setBatchDialogOpen(false)}>
              关闭
            </Button>
            <PendingButton
              busy={busyKey === 'batch-sync'}
              disabled={isBgJobRunning}
              pendingLabel='正在启动后台任务…'
              onClick={() => void handleStartBackgroundJob()}
            >
              <PlayIcon className='size-3.5' aria-hidden />
              {isBgJobRunning ? '已有后台任务运行中' : '启动后台拉取任务'}
            </PendingButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 异常详情与解决步骤指引弹窗 */}
      <Dialog
        open={inspectAnomaly !== null}
        onOpenChange={(open) => {
          if (!open) setInspectAnomaly(null);
        }}
      >
        <DialogContent className='max-w-xl'>
          <DialogHeader>
            <DialogTitle>
              异常定位与处置指引：{inspectAnomaly?.title}
            </DialogTitle>
            <DialogDescription>
              所属业务表：{inspectAnomaly?.unitTitle} ｜ 规则：
              {inspectAnomaly?.ruleCode} ｜ 责任岗位：
              {inspectAnomaly?.ownerRoleTitle}
            </DialogDescription>
          </DialogHeader>

          {inspectAnomaly ? (
            <div className='space-y-3 text-xs'>
              <div className='rounded-md border bg-muted/30 p-3 space-y-1.5'>
                <div className='font-medium text-foreground flex items-center gap-2'>
                  <span>
                    {inspectAnomaly.category === 'sync_error'
                      ? 'YS 源信息与同步报错明细'
                      : '问题详情与业务健康度诊断'}
                  </span>
                  <StatusBadge
                    tone={
                      inspectAnomaly.category === 'sync_error'
                        ? 'warning'
                        : 'info'
                    }
                  >
                    {inspectAnomaly.category === 'sync_error'
                      ? '拉取/同步异常'
                      : '业务数据健康度'}
                  </StatusBadge>
                </div>
                <pre className='whitespace-pre-wrap break-words font-sans text-muted-foreground'>
                  {inspectAnomaly.detail}
                </pre>
                <div className='pt-1 text-foreground'>
                  {inspectAnomaly.upstreamImpact}
                </div>
                <div className='text-muted-foreground'>
                  {inspectAnomaly.downstreamImpact}
                </div>
              </div>

              <div className='rounded-md border p-3 space-y-1.5'>
                <div className='font-medium text-foreground'>
                  {inspectAnomaly.category === 'sync_error'
                    ? '拉取异常处置步骤（已自动略过，不阻断其余同步）'
                    : '业务数据健康度整改步骤（严守 YS 源库只读原则）'}
                </div>
                {inspectAnomaly.category === 'sync_error' ? (
                  <ol className='list-decimal pl-4 space-y-1 text-muted-foreground'>
                    <li>
                      若为接口缺参/配置异常（如账簿编码、会计主体），点击该表的「配置」图标补充扩展参数
                      JSON 后重拉即可自动核销。
                    </li>
                    <li>
                      若为单条记录略过，请复制上方「YS源信息」中的单据号 / docId
                      去 YonSuite
                      核查原单异常字段，其他正常数据已自动继续同步不受影响。
                    </li>
                    <li>
                      处理完毕后点击下方「重拉该表并复检」自动恢复，或点「标记已解决」归档。
                    </li>
                  </ol>
                ) : (
                  <ol className='list-decimal pl-4 space-y-1 text-muted-foreground'>
                    <li>
                      点击下方「查看异常单据」，定位具体单据号及 YonSuite
                      原始字段（如销售订单需区分“项目销售”还是“非项目销售”）。
                    </li>
                    <li>
                      如属真实漏填，点击「通知责任人」推送站内待办，由责任人在用友
                      YonSuite 原单补齐项目辅助项或修正异常数据。
                    </li>
                    <li>
                      修正完成后点击下方「重拉该表并复检」，系统自动重新同步并核销；若确认属于合理例外（如非项目零星销售），可直接点击「标记已解决」归档。
                    </li>
                  </ol>
                )}
              </div>
            </div>
          ) : null}

          <DialogFooter className='flex-wrap gap-2'>
            {inspectAnomaly ? (
              <>
                <Button
                  size='sm'
                  variant='secondary'
                  onClick={() => {
                    const a = inspectAnomaly;
                    setInspectAnomaly(null);
                    setRecordPage((p) => ({ ...p, pageIndex: 0 }));
                    if (a.ruleCode === 'missing_project_code') {
                      setRecordSearch('');
                      updateViewParams({
                        tab: 'records',
                        unit: a.unitKey,
                        group: 'all',
                        project: null,
                        missingPrj: '1',
                      });
                    } else {
                      setRecordSearch(a.docCode ?? '');
                      updateViewParams({
                        tab: 'records',
                        unit: a.unitKey,
                        group: 'all',
                        project: null,
                        missingPrj: null,
                      });
                    }
                  }}
                >
                  <SearchIcon className='size-3.5' aria-hidden />
                  查看异常单据
                </Button>
                <PendingButton
                  size='sm'
                  variant='outline'
                  busy={busyKey === `unit-${inspectAnomaly.unitKey}`}
                  pendingLabel='重拉复检中…'
                  onClick={() =>
                    void handleTriggerUnit(
                      inspectAnomaly.unitKey,
                      'incremental',
                    )
                  }
                >
                  <RefreshCwIcon className='size-3.5' aria-hidden />
                  重拉该表并复检
                </PendingButton>
                <PendingButton
                  size='sm'
                  variant='outline'
                  busy={busyKey === `notify-${inspectAnomaly.id}`}
                  pendingLabel='发送中…'
                  onClick={() => void handleNotifyAnomaly(inspectAnomaly.id)}
                >
                  <BellRingIcon className='size-3.5' aria-hidden />
                  通知责任人
                </PendingButton>
                <Button
                  size='sm'
                  onClick={() => {
                    const id = inspectAnomaly.id;
                    setInspectAnomaly(null);
                    void handleResolveAnomaly(id);
                  }}
                >
                  {inspectAnomaly.status === 'open' ? '标记已解决' : '重新打开'}
                </Button>
              </>
            ) : null}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 原始 JSON 载荷查看弹窗 */}
      <Dialog
        open={inspectRecord !== null}
        onOpenChange={(open) => {
          if (!open) setInspectRecord(null);
        }}
      >
        <DialogContent className='max-w-2xl'>
          <DialogHeader>
            <DialogTitle>
              原始 YonSuite 字段载荷：{inspectRecord?.unitTitle} ·{' '}
              {inspectRecord?.docCode}
            </DialogTitle>
            <DialogDescription>
              行唯一标识：{inspectRecord?.rowUid} ｜ 同步时间：
              {formatDate(inspectRecord?.syncedAt)}
            </DialogDescription>
          </DialogHeader>
          <pre className='max-h-96 overflow-auto rounded-md bg-muted p-3 text-xs'>
            {(() => {
              if (!inspectRecord?.rawPayload) return '{}';
              try {
                return JSON.stringify(
                  JSON.parse(inspectRecord.rawPayload),
                  null,
                  2,
                );
              } catch {
                return inspectRecord.rawPayload;
              }
            })()}
          </pre>
        </DialogContent>
      </Dialog>

      <YsJoinExportDialog
        open={joinExportOpen}
        onClose={() => setJoinExportOpen(false)}
      />

      <Outlet />
    </PageContainer>
  );
}
