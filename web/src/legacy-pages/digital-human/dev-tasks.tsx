import { useApiClient, useSubmission, useToaster } from '@nocobase/app-client';
import type { ColumnDef, PaginationState } from '@tanstack/react-table';
import {
  BookOpenTextIcon,
  CalendarIcon,
  FileTextIcon,
  GitBranchIcon,
  PlayIcon,
  PlusIcon,
  RefreshCwIcon,
} from 'lucide-react';
import { type ReactElement, useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { useSearchParams } from 'react-router';
import remarkGfm from 'remark-gfm';
import { DataTable } from '#components/data-table';
import { PageContainer } from '#components/page-container';
import { PageHeader } from '#components/page-header';
import { PendingButton } from '#components/pending-button';
import { StatusBadge } from '#components/status-badge';
import { Alert, AlertDescription, AlertTitle } from '#components/ui/alert';
import { Button } from '#components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '#components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '#components/ui/dialog';
import { Input } from '#components/ui/input';
import { Label } from '#components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '#components/ui/select';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '#components/ui/tabs';
import { Textarea } from '#components/ui/textarea';
import { useListData } from '#hooks/use-list-data';

interface DevTaskItem {
  readonly id: string;
  readonly code: string;
  readonly title: string;
  readonly targetDomain: string;
  readonly specSummary: string;
  readonly repoUrl: string | null;
  readonly effectiveRepoUrl: string;
  readonly baseBranch: string;
  readonly branchName: string;
  readonly status: string;
  readonly latestRunId: string | null;
  readonly assignedAgentId: string | null;
  readonly reportSummary: string | null;
  readonly updatedAt: string;
}

interface AvailableAgent {
  readonly id: string;
  readonly name: string;
  readonly tool: string;
  readonly model: string;
  readonly available?: boolean;
}

interface DevlogItem {
  readonly date: string;
  readonly fileName: string;
  readonly relativePath: string;
  readonly title: string;
  readonly summary: string;
  readonly requirementCount: number;
  readonly updatedAt: string;
  readonly content: string;
}

const DOMAIN_OPTIONS = [
  { value: 'cockpit', label: '经营可视化驾驶舱 (cockpit)' },
  { value: 'flow', label: '销采跟单与写回闭环 (flow)' },
  { value: 'eng', label: '工程图纸与 SOP (eng)' },
  { value: 'sales', label: '营销与商务 (sales)' },
  { value: 'proc', label: '采购管理 (proc)' },
  { value: 'dq', label: '数据质检 (dq)' },
  { value: 'sync', label: '外部数据同步 (sync)' },
] as const;

function statusTone(
  status: string,
): 'success' | 'info' | 'warning' | 'neutral' {
  if (status === 'merged' || status === 'review') return 'success';
  if (status === 'queued' || status === 'running') return 'info';
  if (status === 'failed') return 'warning';
  return 'neutral';
}

export default function RunnerDevTasksPage(): ReactElement {
  const api = useApiClient();
  const toaster = useToaster();
  const [searchParams, setSearchParams] = useSearchParams();
  const createSubmission = useSubmission({ scope: 'fde-dev-task-create' });
  const dispatchSubmission = useSubmission({ scope: 'fde-dev-task-dispatch' });

  const activeTab = searchParams.get('tab') === 'devlogs' ? 'devlogs' : 'tasks';
  const [devlogSearch, setDevlogSearch] = useState('');
  const [selectedDevlogDate, setSelectedDevlogDate] = useState<string | null>(
    null,
  );

  const [search, setSearch] = useState('');
  const [pagination, setPagination] = useState<PaginationState>({
    pageIndex: 0,
    pageSize: 10,
  });

  const [createOpen, setCreateOpen] = useState(false);
  const [code, setCode] = useState('FDE-DEV-001');
  const [title, setTitle] = useState('');
  const [targetDomain, setTargetDomain] = useState('cockpit');
  const [branchName, setBranchName] = useState('feat/fde-dev-001');
  const [baseBranch, setBaseBranch] = useState('main');
  const [repoUrl, setRepoUrl] = useState('');
  const [specSummary, setSpecSummary] = useState('');

  const [dispatchTarget, setDispatchTarget] = useState<DevTaskItem | null>(
    null,
  );
  const [selectedAgentId, setSelectedAgentId] = useState('');
  const [dispatchPrompt, setDispatchPrompt] = useState('');

  const queryStr = useMemo(() => {
    const p = new URLSearchParams({
      page: String(pagination.pageIndex + 1),
      pageSize: String(pagination.pageSize),
    });
    if (search.trim()) p.set('q', search.trim());
    return p.toString();
  }, [pagination, search]);

  const tasksQuery = useListData<{
    readonly data: readonly DevTaskItem[];
    readonly meta: { readonly total: number };
  }>(`/fde/devTasks?${queryStr}`, { keepPreviousData: true });

  const agentsQuery = useListData<{ readonly data: readonly AvailableAgent[] }>(
    '/agents/available',
    { active: Boolean(dispatchTarget) },
  );

  const devlogsQueryStr = useMemo(() => {
    const p = new URLSearchParams();
    if (devlogSearch.trim()) p.set('q', devlogSearch.trim());
    return p.toString();
  }, [devlogSearch]);

  const devlogsQuery = useListData<{
    readonly data: readonly DevlogItem[];
    readonly meta: { readonly total: number };
  }>(`/fde/devlogs${devlogsQueryStr ? `?${devlogsQueryStr}` : ''}`, {
    keepPreviousData: true,
  });

  const devlogs = devlogsQuery.data?.data ?? [];
  const activeDevlog =
    devlogs.find((d) => d.date === selectedDevlogDate) ?? devlogs[0] ?? null;

  const agents = agentsQuery.data?.data ?? [];

  const handleCreate = async (): Promise<void> => {
    try {
      const created = await createSubmission.run(
        {
          code,
          title,
          targetDomain,
          branchName,
          baseBranch,
          repoUrl: repoUrl.trim() || null,
          specSummary,
        },
        async (_key, signal, payload) =>
          api.request<{ data: DevTaskItem }>({
            path: '/fde/devTasks',
            method: 'POST',
            json: payload,
            signal,
          }),
      );
      if (created) {
        toaster.show({
          type: 'success',
          title: `研发工单 ${created.data.code} 已创建`,
        });
        setCreateOpen(false);
        setTitle('');
        setSpecSummary('');
        tasksQuery.reload();
      }
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '创建工单失败',
      });
    }
  };

  const handleDispatch = async (): Promise<void> => {
    if (!dispatchTarget) return;
    const agentId = selectedAgentId || agents[0]?.id || '';
    if (!agentId) {
      toaster.show({ type: 'error', title: '当前没有可用的 Runner Agent' });
      return;
    }
    try {
      const res = await dispatchSubmission.run(
        {
          id: dispatchTarget.id,
          agentId,
          prompt: dispatchPrompt.trim() || undefined,
        },
        async (_key, signal, payload) =>
          api.request<{ data: { task: DevTaskItem } }>({
            path: `/fde/devTasks/${payload.id}/dispatch`,
            method: 'POST',
            json: { agentId: payload.agentId, prompt: payload.prompt },
            signal,
          }),
      );
      if (res) {
        toaster.show({
          type: 'success',
          title: `已派发至 Runner，分支 ${res.data.task.branchName} 排队执行中`,
        });
        setDispatchTarget(null);
        setDispatchPrompt('');
        tasksQuery.reload();
      }
    } catch (error) {
      toaster.show({
        type: 'error',
        title: error instanceof Error ? error.message : '派发任务失败',
      });
    }
  };

  const columns = useMemo<ColumnDef<DevTaskItem>[]>(
    () => [
      { accessorKey: 'code', header: '工单号' },
      { accessorKey: 'title', header: '任务标题' },
      { accessorKey: 'targetDomain', header: '目标域' },
      {
        accessorKey: 'branchName',
        header: '开发分支',
        cell: ({ row }) => (
          <span className='inline-flex items-center gap-1 font-mono text-xs'>
            <GitBranchIcon
              className='size-3.5 text-muted-foreground'
              aria-hidden
            />
            {row.original.branchName}
          </span>
        ),
      },
      {
        accessorKey: 'status',
        header: '状态',
        cell: ({ row }) => (
          <StatusBadge tone={statusTone(row.original.status)}>
            {row.original.status}
          </StatusBadge>
        ),
      },
      {
        accessorKey: 'reportSummary',
        header: 'Runner 汇报 / 摘要',
        cell: ({ row }) => (
          <span className='line-clamp-2 max-w-xs text-xs text-muted-foreground'>
            {row.original.reportSummary || '尚未汇报'}
          </span>
        ),
      },
      {
        id: 'actions',
        header: '操作',
        cell: ({ row }) => (
          <Button
            size='sm'
            variant='outline'
            onClick={() => {
              setDispatchTarget(row.original);
              setSelectedAgentId(row.original.assignedAgentId || '');
            }}
          >
            <PlayIcon className='size-3.5' aria-hidden />
            派发 Runner 开发
          </Button>
        ),
      },
    ],
    [],
  );

  return (
    <PageContainer>
      <PageHeader
        eyebrow='L3 奇点 FDE · Git 分支研发协同与按日开发日志'
        title='研发工单台与按日开发日志'
        description='管理绑定 Git 分支的 Runner 研发工单，并按日期查阅每次需求对应的能力实现、改动代码与验证记录（源文件位于 docs/devlogs/YYYY-MM-DD.md）。'
        actions={
          <div className='flex flex-wrap items-center gap-2'>
            <Button
              variant='outline'
              onClick={() => {
                if (activeTab === 'devlogs') {
                  devlogsQuery.reload();
                } else {
                  tasksQuery.reload();
                }
              }}
            >
              <RefreshCwIcon className='size-4' aria-hidden />
              刷新
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <PlusIcon className='size-4' aria-hidden />
              新建研发工单
            </Button>
          </div>
        }
      />

      <Tabs
        value={activeTab}
        onValueChange={(next) => {
          const p = new URLSearchParams(searchParams);
          if (next === 'devlogs') {
            p.set('tab', 'devlogs');
          } else {
            p.delete('tab');
          }
          setSearchParams(p);
        }}
      >
        <TabsList>
          <TabsTrigger value='tasks'>
            <GitBranchIcon className='size-3.5' aria-hidden />
            Runner 研发工单 ({tasksQuery.data?.meta.total ?? 0})
          </TabsTrigger>
          <TabsTrigger value='devlogs'>
            <BookOpenTextIcon className='size-3.5' aria-hidden />
            按日开发日志 ({devlogs.length} 天)
          </TabsTrigger>
        </TabsList>

        <TabsContent value='tasks' className='mt-4 space-y-4'>
          <Alert>
            <GitBranchIcon className='size-4' aria-hidden />
            <AlertTitle>Git 隔离开发保护机制已生效</AlertTitle>
            <AlertDescription>
              派发后 Runner
              会在独立工作区拉取仓库并切出工单分支进行开发与校验，不会直接打断正在运行的本地
              dev 主目录服务；完成后可审核或合并回 main。
            </AlertDescription>
          </Alert>

          <DataTable
            columns={columns}
            data={tasksQuery.data?.data ?? []}
            manualPagination
            rowCount={tasksQuery.data?.meta.total ?? 0}
            paginationState={pagination}
            onPaginationChange={setPagination}
            loading={tasksQuery.loading}
            loadingIdentity={`fde-tasks-${queryStr}`}
            onRetry={tasksQuery.reload}
            searchBox={{
              value: search,
              label: '搜索研发工单',
              onSearch: (value) => {
                setSearch(value);
                setPagination((p) => ({ ...p, pageIndex: 0 }));
              },
              placeholder: '搜索工单号、标题或分支…',
            }}
          />
        </TabsContent>

        <TabsContent value='devlogs' className='mt-4 space-y-4'>
          <div className='flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-card p-3 text-xs'>
            <div className='flex items-center gap-2'>
              <FileTextIcon
                className='size-4 text-muted-foreground'
                aria-hidden
              />
              <span>
                日志目录：<code>docs/devlogs/YYYY-MM-DD.md</code>
                （每次需求完成后按日期自动追加记录）
              </span>
            </div>
            <Input
              value={devlogSearch}
              onChange={(e) => setDevlogSearch(e.target.value)}
              placeholder='按日期、需求号、模块或关键字全文搜索…'
              className='h-8 w-72 text-xs'
            />
          </div>

          <div className='grid gap-4 lg:grid-cols-12'>
            <div className='lg:col-span-4 space-y-2'>
              {devlogs.length === 0 ? (
                <Card>
                  <CardContent className='p-6 text-center text-xs text-muted-foreground'>
                    暂无匹配的按日开发日志
                  </CardContent>
                </Card>
              ) : (
                devlogs.map((item) => {
                  const selected = activeDevlog?.date === item.date;
                  return (
                    <button
                      key={item.date}
                      type='button'
                      onClick={() => setSelectedDevlogDate(item.date)}
                      className={`w-full rounded-lg border p-3 text-left transition-colors cursor-pointer ${
                        selected
                          ? 'border-primary bg-primary/5 ring-1 ring-primary'
                          : 'border-border bg-card hover:bg-muted/40'
                      }`}
                    >
                      <div className='flex items-center justify-between gap-2'>
                        <span className='font-semibold text-sm flex items-center gap-1.5'>
                          <CalendarIcon className='size-3.5' aria-hidden />
                          {item.date}
                        </span>
                        <StatusBadge tone='info'>
                          {item.requirementCount} 项需求
                        </StatusBadge>
                      </div>
                      <div className='mt-1 text-xs text-muted-foreground line-clamp-2'>
                        {item.summary || item.title}
                      </div>
                      <div className='mt-1.5 text-[11px] text-muted-foreground font-mono'>
                        {item.relativePath}
                      </div>
                    </button>
                  );
                })
              )}
            </div>

            <div className='lg:col-span-8'>
              <Card>
                <CardHeader className='border-b pb-3'>
                  <CardTitle className='text-base flex flex-wrap items-center justify-between gap-2'>
                    <span>{activeDevlog?.title ?? '请选择左侧日期日志'}</span>
                    {activeDevlog ? (
                      <code className='text-xs font-normal text-muted-foreground'>
                        {activeDevlog.relativePath}
                      </code>
                    ) : null}
                  </CardTitle>
                </CardHeader>
                <CardContent className='pt-4'>
                  {activeDevlog ? (
                    <div className='prose prose-sm dark:prose-invert max-w-none overflow-x-auto [&_table]:w-full [&_table]:border-collapse [&_th]:border [&_th]:bg-muted/50 [&_th]:p-2 [&_th]:text-left [&_td]:border [&_td]:p-2 [&_td]:align-top [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_code]:text-xs'>
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {activeDevlog.content}
                      </ReactMarkdown>
                    </div>
                  ) : (
                    <div className='py-12 text-center text-sm text-muted-foreground'>
                      暂无可展示的开发日志内容
                    </div>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        </TabsContent>
      </Tabs>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className='sm:max-w-lg'>
          <DialogHeader>
            <DialogTitle>新建 FDE Runner 研发工单</DialogTitle>
            <DialogDescription>
              填写目标能力域、分支名与需求 Spec，创建后即可直接派发给在线
              Runner（Antigravity CLI / Claude）。
            </DialogDescription>
          </DialogHeader>
          <div className='grid gap-4 py-2'>
            <div className='grid grid-cols-2 gap-3'>
              <div className='grid gap-1.5'>
                <Label htmlFor='dev-code'>工单编码</Label>
                <Input
                  id='dev-code'
                  value={code}
                  onChange={(e) => {
                    setCode(e.target.value);
                    const nextSlug = e.target.value
                      .trim()
                      .toLowerCase()
                      .replaceAll(/[^a-z0-9-]+/gu, '-');
                    if (nextSlug) setBranchName(`feat/${nextSlug}`);
                  }}
                />
              </div>
              <div className='grid gap-1.5'>
                <Label htmlFor='dev-domain'>目标域</Label>
                <Select
                  value={targetDomain}
                  onValueChange={(value) => {
                    if (value) setTargetDomain(value);
                  }}
                >
                  <SelectTrigger id='dev-domain'>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {DOMAIN_OPTIONS.map((opt) => (
                      <SelectItem key={opt.value} value={opt.value}>
                        {opt.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div className='grid gap-1.5'>
              <Label htmlFor='dev-title'>任务标题</Label>
              <Input
                id='dev-title'
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder='例如：实现经营驾驶舱四大核心 KPI 与红灯预警卡片'
              />
            </div>
            <div className='grid grid-cols-2 gap-3'>
              <div className='grid gap-1.5'>
                <Label htmlFor='dev-base'>基线分支</Label>
                <Input
                  id='dev-base'
                  value={baseBranch}
                  onChange={(e) => setBaseBranch(e.target.value)}
                />
              </div>
              <div className='grid gap-1.5'>
                <Label htmlFor='dev-branch'>开发分支名</Label>
                <Input
                  id='dev-branch'
                  value={branchName}
                  onChange={(e) => setBranchName(e.target.value)}
                />
              </div>
            </div>
            <div className='grid gap-1.5'>
              <Label htmlFor='dev-repo'>
                Git 仓库地址（留空则默认使用当前应用 origin 仓库）
              </Label>
              <Input
                id='dev-repo'
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                placeholder='https://github.com/zhouxuantong5922/nocobase-app.git'
              />
            </div>
            <div className='grid gap-1.5'>
              <Label htmlFor='dev-spec'>需求描述 / Spec 要点</Label>
              <Textarea
                id='dev-spec'
                rows={4}
                value={specSummary}
                onChange={(e) => setSpecSummary(e.target.value)}
                placeholder='描述要修改的页面、接口、数据口径及验收要点…'
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant='outline' onClick={() => setCreateOpen(false)}>
              取消
            </Button>
            <PendingButton
              busy={createSubmission.submitting}
              onClick={() => void handleCreate()}
              disabled={!code.trim() || !title.trim() || !specSummary.trim()}
            >
              创建工单
            </PendingButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(dispatchTarget)}
        onOpenChange={(open) => {
          if (!open) setDispatchTarget(null);
        }}
      >
        <DialogContent className='sm:max-w-lg'>
          <DialogHeader>
            <DialogTitle>
              派发工单 {dispatchTarget?.code} 至 Runner Agent
            </DialogTitle>
            <DialogDescription>
              Runner 将在分支{' '}
              <span className='font-mono'>{dispatchTarget?.branchName}</span>{' '}
              上运行选定的编码工具并回传结果。
            </DialogDescription>
          </DialogHeader>
          <div className='grid gap-4 py-2'>
            <div className='grid gap-1.5'>
              <Label htmlFor='dispatch-agent'>选择可用 Agent</Label>
              <Select
                value={selectedAgentId || agents[0]?.id || ''}
                onValueChange={(value) => {
                  if (value) setSelectedAgentId(value);
                }}
              >
                <SelectTrigger id='dispatch-agent'>
                  <SelectValue placeholder='加载在线 Agent…' />
                </SelectTrigger>
                <SelectContent>
                  {agents.map((agent) => (
                    <SelectItem key={agent.id} value={agent.id}>
                      {agent.name} ({agent.tool})
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className='grid gap-1.5'>
              <Label htmlFor='dispatch-prompt'>补充指令（可选）</Label>
              <Textarea
                id='dispatch-prompt'
                rows={3}
                value={dispatchPrompt}
                onChange={(e) => setDispatchPrompt(e.target.value)}
                placeholder='留空则按工单 Spec 全自动下发执行…'
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant='outline' onClick={() => setDispatchTarget(null)}>
              取消
            </Button>
            <PendingButton
              busy={dispatchSubmission.submitting}
              onClick={() => void handleDispatch()}
              disabled={agents.length === 0}
            >
              确认派发执行
            </PendingButton>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </PageContainer>
  );
}
