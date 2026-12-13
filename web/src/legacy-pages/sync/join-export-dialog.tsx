import { useApiClient, useToaster } from '@nocobase/app-client';
import {
  DownloadIcon,
  FileSpreadsheetIcon,
  LayersIcon,
  SearchIcon,
} from 'lucide-react';
import { type ReactElement, useCallback, useMemo, useState } from 'react';
import { PendingButton } from '#components/pending-button';
import { StatusBadge } from '#components/status-badge';
import { Button } from '#components/ui/button';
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

type JoinExportPresetKey =
  | 'sales_order_bom'
  | 'sales_order_project_cost'
  | 'purchase_order_vendor_cost'
  | 'production_order_bom';

interface JoinExportPresetMeta {
  readonly key: JoinExportPresetKey;
  readonly title: string;
  readonly leftUnit: string;
  readonly rightUnits: readonly string[];
  readonly joinRule: string;
  readonly description: string;
  readonly columnCount: number;
  readonly defaultPartSize: number;
}

interface JoinExportPreviewResult {
  readonly preset: JoinExportPresetKey;
  readonly columnCount: number;
  readonly leftCount: number;
  readonly matchedLeftCount: number;
  readonly unmatchedLeftCount: number;
  readonly totalRows: number;
  readonly partSize: number;
  readonly totalParts: number;
  readonly parts: readonly {
    readonly part: number;
    readonly fromRow: number;
    readonly toRow: number;
    readonly rowCount: number;
  }[];
}

function getCurrentYearNumber(): number {
  return new Date().getFullYear();
}

export function YsJoinExportDialog({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}): ReactElement {
  return (
    <Dialog
      open={open}
      disablePointerDismissal
      onOpenChange={(next, details) => {
        if (!next && details.reason === 'escape-key') return;
        if (!next) onClose();
      }}
    >
      {open && <YsJoinExportDialogBody onClose={onClose} />}
    </Dialog>
  );
}

function YsJoinExportDialogBody({
  onClose,
}: {
  readonly onClose: () => void;
}): ReactElement {
  const api = useApiClient();
  const toaster = useToaster();
  const currentYear = useMemo(() => getCurrentYearNumber(), []);

  const presetsQuery = useListData<{
    readonly data: readonly JoinExportPresetMeta[];
  }>('/sync/join-export/presets', { keepPreviousData: true });
  const presets = presetsQuery.data?.data ?? [];

  const [preset, setPreset] = useState<JoinExportPresetKey>('sales_order_bom');
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);
  const [projectCode, setProjectCode] = useState('');
  const [search, setSearch] = useState('');
  const [joinMode, setJoinMode] = useState<'left' | 'inner'>('left');
  const [partSize, setPartSize] = useState(45_000);
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState<JoinExportPreviewResult | null>(null);

  const activePresetMeta = presets.find((p) => p.key === preset);

  const handlePreview = useCallback(async () => {
    setPreviewing(true);
    try {
      const resp = await api.request<{
        readonly data: JoinExportPreviewResult;
      }>({
        method: 'POST',
        path: '/sync/join-export/preview',
        json: {
          preset,
          dateFrom: dateFrom || undefined,
          dateTo: dateTo || undefined,
          projectCode: projectCode.trim() || undefined,
          search: search.trim() || undefined,
          joinMode,
          partSize,
        },
      });
      setPreview(resp.data);
    } catch (err) {
      toaster.show({
        title: err instanceof Error ? err.message : '预估组合导出范围失败',
        type: 'error',
      });
    } finally {
      setPreviewing(false);
    }
  }, [
    api,
    dateFrom,
    dateTo,
    joinMode,
    partSize,
    preset,
    projectCode,
    search,
    toaster,
  ]);

  const triggerPartDownload = useCallback(
    (partNum: number) => {
      const params = new URLSearchParams({
        preset,
        joinMode,
        partSize: String(partSize),
        part: String(partNum),
      });
      if (dateFrom) params.set('dateFrom', dateFrom);
      if (dateTo) params.set('dateTo', dateTo);
      if (projectCode.trim()) params.set('projectCode', projectCode.trim());
      if (search.trim()) params.set('search', search.trim());
      const link = document.createElement('a');
      link.href = `/api/sync/join-export/download?${params.toString()}`;
      link.download = '';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    },
    [dateFrom, dateTo, joinMode, partSize, preset, projectCode, search],
  );

  return (
    <DialogContent
      showCloseButton={false}
      className='flex h-[88vh] w-[94vw] flex-col gap-4 overflow-hidden p-5 sm:max-w-[min(94vw,1120px)]'
    >
      <DialogHeader className='shrink-0'>
        <DialogTitle className='flex items-center gap-2'>
          <FileSpreadsheetIcon className='size-5 text-primary' aria-hidden />
          组合关联导出向导（多表联查 · 中文表头 · 自动分卷 &lt;5 万行）
        </DialogTitle>
        <DialogDescription>
          选择要组合关联的 YonSuite
          业务表并设定导出范围，系统先实时预估主表命中行数与展开总行数，再按每卷小于
          5 万行自动拆分为 UTF-8 BOM CSV 文件供 Excel 直接打开。
        </DialogDescription>
      </DialogHeader>

      <div className='min-h-0 flex-1 space-y-4 overflow-auto pr-1 text-xs'>
        {/* 1. 选择组合预设 */}
        <div className='space-y-2'>
          <div className='font-semibold text-foreground'>
            第一步：选择多表组合方案
          </div>
          <div className='grid gap-2 md:grid-cols-2'>
            {presets.map((p) => {
              const selected = preset === p.key;
              return (
                <button
                  key={p.key}
                  type='button'
                  onClick={() => {
                    setPreset(p.key);
                    setPartSize(p.defaultPartSize);
                    setPreview(null);
                  }}
                  className={`rounded-lg border p-3 text-left transition-colors ${
                    selected
                      ? 'border-primary bg-primary/5'
                      : 'bg-card hover:bg-muted/30'
                  }`}
                >
                  <div className='flex items-center justify-between gap-2'>
                    <span className='font-semibold text-foreground'>
                      {p.title}
                    </span>
                    <StatusBadge tone={selected ? 'info' : 'neutral'}>
                      {p.columnCount} 列中文表头
                    </StatusBadge>
                  </div>
                  <div className='mt-1 text-[11px] text-muted-foreground'>
                    关联规则：{p.joinRule}
                  </div>
                  <div className='mt-1 text-[11px] text-muted-foreground'>
                    {p.description}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* 2. 设定导出数据范围 */}
        <div className='space-y-2 rounded-lg border bg-muted/20 p-3'>
          <div className='font-semibold text-foreground'>
            第二步：设定导出数据范围与分卷上限
          </div>
          <div className='flex flex-wrap items-center gap-1.5'>
            <span className='text-muted-foreground'>快捷年度：</span>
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
                setPreview(null);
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
                setPreview(null);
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
                setPreview(null);
              }}
            >
              历年全部
            </Button>
          </div>

          <div className='grid gap-2.5 pt-1 sm:grid-cols-2 lg:grid-cols-3'>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>起始单据日期</span>
              <Input
                type='date'
                className='h-8 text-xs'
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>截止单据日期</span>
              <Input
                type='date'
                className='h-8 text-xs'
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>项目编码（可选）</span>
              <Input
                className='h-8 text-xs'
                placeholder='如 IMX2609...'
                value={projectCode}
                onChange={(e) => {
                  setProjectCode(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>
                关键词筛选（单号 / 客户 / 物料）
              </span>
              <Input
                className='h-8 text-xs'
                placeholder='可选关键字…'
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>关联方式</span>
              <select
                className='h-8 w-full rounded-md border bg-background px-2 text-xs'
                value={joinMode}
                onChange={(e) => {
                  setJoinMode(e.target.value as 'left' | 'inner');
                  setPreview(null);
                }}
              >
                <option value='left'>左连接（保留未命中右表的原单据行）</option>
                <option value='inner'>内连接（仅导出命中关联的数据行）</option>
              </select>
            </label>
            <label className='space-y-1'>
              <span className='text-muted-foreground'>单卷最大行数</span>
              <select
                className='h-8 w-full rounded-md border bg-background px-2 text-xs'
                value={partSize}
                onChange={(e) => {
                  setPartSize(Number(e.target.value) || 45_000);
                  setPreview(null);
                }}
              >
                <option value={20000}>20,000 行 / 卷</option>
                <option value={45000}>45,000 行 / 卷（推荐 &lt;5万行）</option>
                <option value={49000}>49,000 行 / 卷（上限）</option>
              </select>
            </label>
          </div>

          <div className='pt-1'>
            <PendingButton
              busy={previewing}
              pendingLabel='正在计算匹配范围与分卷…'
              onClick={() => void handlePreview()}
            >
              <SearchIcon className='size-3.5' aria-hidden />
              预估导出范围与分卷
            </PendingButton>
          </div>
        </div>

        {/* 3. 预估结果与一键分卷下载 */}
        {preview && (
          <div className='space-y-3 rounded-lg border border-primary/30 bg-primary/5 p-3'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
              <div className='font-semibold text-foreground'>
                第三步：确认预估范围并分卷导出（{activePresetMeta?.title}）
              </div>
              <StatusBadge tone='info'>
                共 {preview.totalParts} 卷 · 每卷 ≤{' '}
                {preview.partSize.toLocaleString('zh-CN')} 行
              </StatusBadge>
            </div>
            <div className='grid gap-2 sm:grid-cols-4'>
              <div className='rounded border bg-background p-2'>
                <div className='text-[11px] text-muted-foreground'>
                  主表筛选行数
                </div>
                <div className='text-base font-bold'>
                  {preview.leftCount.toLocaleString('zh-CN')} 行
                </div>
              </div>
              <div className='rounded border bg-background p-2'>
                <div className='text-[11px] text-muted-foreground'>
                  命中关联 / 未命中
                </div>
                <div className='text-base font-bold'>
                  <span className='text-primary'>
                    {preview.matchedLeftCount.toLocaleString('zh-CN')}
                  </span>{' '}
                  /{' '}
                  <span className='text-muted-foreground'>
                    {preview.unmatchedLeftCount.toLocaleString('zh-CN')}
                  </span>
                </div>
              </div>
              <div className='rounded border bg-background p-2'>
                <div className='text-[11px] text-muted-foreground'>
                  组合展开总行数
                </div>
                <div className='text-base font-bold text-primary'>
                  {preview.totalRows.toLocaleString('zh-CN')} 行
                </div>
              </div>
              <div className='rounded border bg-background p-2'>
                <div className='text-[11px] text-muted-foreground'>
                  中文字段列数
                </div>
                <div className='text-base font-bold'>
                  {preview.columnCount} 列
                </div>
              </div>
            </div>

            {preview.totalRows === 0 ? (
              <div className='text-muted-foreground'>
                当前条件下无可导出的数据，请放宽日期或关键字筛选后重新预估。
              </div>
            ) : (
              <div className='flex flex-wrap gap-2'>
                {preview.parts.map((pt) => (
                  <Button
                    key={pt.part}
                    size='sm'
                    onClick={() => triggerPartDownload(pt.part)}
                  >
                    <DownloadIcon className='size-3.5' aria-hidden />
                    导出第 {pt.part} 卷（{pt.fromRow.toLocaleString('zh-CN')} ~{' '}
                    {pt.toRow.toLocaleString('zh-CN')} 行，共{' '}
                    {pt.rowCount.toLocaleString('zh-CN')} 行 CSV）
                  </Button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <DialogFooter className='shrink-0 items-center border-t pt-3 sm:justify-between'>
        <span className='flex items-center gap-1 text-xs text-muted-foreground'>
          <LayersIcon className='size-3.5' aria-hidden />
          UTF-8 BOM CSV 格式，Windows Excel
          双击直接打开无乱码；点击右侧按钮返回。
        </span>
        <Button variant='outline' onClick={onClose}>
          关闭并返回
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
