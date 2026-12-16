import {
  AlertCircle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Eye,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Terminal,
} from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import {
  type FdeDevTaskItem,
  type FdeTaskSortBy,
  useFdeDevTasksQuery,
} from "../../api/fde";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "#components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";
import { DevTaskDetailDrawer } from "./DevTaskDetailDrawer";
import { DevTaskFormDialog } from "./DevTaskFormDialog";
import { DevlogsPanel } from "./DevlogsPanel";

const STATUS_BADGE: Record<
  string,
  { label: string; variant: "default" | "secondary" | "destructive" | "outline" }
> = {
  draft: { label: "草稿", variant: "secondary" },
  queued: { label: "已排队", variant: "default" },
  running: { label: "执行中", variant: "default" },
  review: { label: "待验收", variant: "outline" },
  merged: { label: "已合入", variant: "default" },
  failed: { label: "失败", variant: "destructive" },
};

export default function DevTasksPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab =
    searchParams.get("tab") === "devlogs" ? "devlogs" : "tasks";

  const [statusFilter, setStatusFilter] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [sortBy, setSortBy] = useState<FdeTaskSortBy>("updated_at");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [formOpen, setFormOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<FdeDevTaskItem | null>(null);
  const [detailTaskId, setDetailTaskId] = useState<string | null>(null);

  const { data, isLoading, isError, error, isFetching, refetch } =
    useFdeDevTasksQuery({
      page,
      page_size: pageSize,
      status: statusFilter || undefined,
      target_domain: domainFilter || undefined,
      keyword: keyword || undefined,
      sort_by: sortBy,
      sort_order: "desc",
    });

  const handleTabChange = (nextTab: string) => {
    const next = new URLSearchParams(searchParams);
    next.set("tab", nextTab);
    setSearchParams(next, { replace: true });
  };

  const handleSearch = () => {
    setPage(1);
    setKeyword(keywordInput.trim());
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">
              数字员工研发工单台 (FDE Runner)
            </h1>
            <Badge variant="secondary" data-size="sm">
              Idempotency-Key 幂等派发
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            统一管理研发任务生命周期、Git 特性分支派发、执行报告归档与按日开发日志检索。
          </p>
        </div>

        <Button
          size="sm"
          onClick={() => {
            setEditingTask(null);
            setFormOpen(true);
          }}
        >
          <Plus className="size-3.5" />
          新建研发任务
        </Button>
      </div>

      <Tabs value={activeTab} onValueChange={handleTabChange}>
        <TabsList>
          <TabsTrigger value="tasks" className="gap-1.5">
            <Terminal className="size-3.5" />
            研发任务工单
          </TabsTrigger>
          <TabsTrigger value="devlogs" className="gap-1.5">
            <BookOpen className="size-3.5" />
            每日研发日志 (Devlogs)
          </TabsTrigger>
        </TabsList>

        <TabsContent value="tasks" className="mt-4 flex flex-col gap-4">
          <Card size="sm">
            <CardContent className="flex flex-wrap items-center gap-3 pt-4">
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
                className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                aria-label="状态筛选"
              >
                <option value="">全部状态</option>
                <option value="draft">草稿 (draft)</option>
                <option value="queued">已排队 (queued)</option>
                <option value="running">执行中 (running)</option>
                <option value="review">待验收 (review)</option>
                <option value="merged">已合入 (merged)</option>
                <option value="failed">失败 (failed)</option>
              </select>

              <select
                value={domainFilter}
                onChange={(e) => {
                  setDomainFilter(e.target.value);
                  setPage(1);
                }}
                className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                aria-label="业务域筛选"
              >
                <option value="">全部业务域</option>
                <option value="cockpit">cockpit</option>
                <option value="gross-margin">gross-margin</option>
                <option value="mrp">mrp</option>
                <option value="sync">sync</option>
                <option value="analytics">analytics</option>
                <option value="digital-human">digital-human</option>
                <option value="platform">platform</option>
              </select>

              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as FdeTaskSortBy)}
                className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                aria-label="排序字段"
              >
                <option value="updated_at">按更新时间</option>
                <option value="created_at">按创建时间</option>
                <option value="code">按任务编码</option>
                <option value="status">按状态</option>
              </select>

              <div className="flex min-w-[220px] flex-1 items-center gap-1.5">
                <Input
                  value={keywordInput}
                  onChange={(e) => setKeywordInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") handleSearch();
                  }}
                  placeholder="搜索编码、标题、分支名或需求摘要..."
                  className="h-8 text-xs"
                />
                <Button size="sm" variant="secondary" onClick={handleSearch}>
                  <Search className="size-3.5" />
                  搜索
                </Button>
              </div>

              <Button
                size="sm"
                variant="outline"
                disabled={isFetching}
                onClick={() => void refetch()}
              >
                <RefreshCw
                  className={`size-3.5 ${isFetching ? "animate-spin" : ""}`}
                />
                刷新
              </Button>
            </CardContent>
          </Card>

          {isLoading && !data ? (
            <Skeleton className="h-[320px] w-full rounded-xl" />
          ) : isError ? (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>研发任务列表加载失败</AlertTitle>
              <AlertDescription className="flex items-center justify-between">
                <span>
                  {error instanceof Error ? error.message : "未知错误"}
                </span>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => void refetch()}
                >
                  重试
                </Button>
              </AlertDescription>
            </Alert>
          ) : (
            <Card size="sm">
              <CardHeader>
                <CardTitle className="text-sm">任务队列</CardTitle>
                <CardDescription className="text-xs">
                  共 {data?.meta.total ?? 0} 条任务 · 点击行查看详情、执行派发与更新报告
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>编码</TableHead>
                        <TableHead>标题</TableHead>
                        <TableHead>业务域</TableHead>
                        <TableHead>特性分支</TableHead>
                        <TableHead>状态</TableHead>
                        <TableHead>最近 Run ID</TableHead>
                        <TableHead>更新时间</TableHead>
                        <TableHead className="text-right">操作</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {!data || data.data.length === 0 ? (
                        <TableRow>
                          <TableCell
                            colSpan={8}
                            className="py-10 text-center text-xs text-muted-foreground"
                          >
                            暂无研发任务，点击右上角「新建研发任务」创建第一条工单。
                          </TableCell>
                        </TableRow>
                      ) : (
                        data.data.map((task) => {
                          const badge = STATUS_BADGE[task.status] ?? {
                            label: task.status,
                            variant: "secondary" as const,
                          };
                          return (
                            <TableRow
                              key={task.id}
                              className="cursor-pointer hover:bg-muted/50"
                              onClick={() => setDetailTaskId(task.id)}
                            >
                              <TableCell className="font-mono text-xs font-medium">
                                {task.code}
                              </TableCell>
                              <TableCell className="max-w-[240px] truncate text-xs font-medium">
                                {task.title}
                              </TableCell>
                              <TableCell>
                                <Badge
                                  variant="outline"
                                  data-size="sm"
                                  className="font-mono"
                                >
                                  {task.target_domain}
                                </Badge>
                              </TableCell>
                              <TableCell className="max-w-[180px] truncate font-mono text-xs text-muted-foreground">
                                {task.branch_name}
                              </TableCell>
                              <TableCell>
                                <Badge variant={badge.variant} data-size="sm">
                                  {badge.label}
                                </Badge>
                              </TableCell>
                              <TableCell className="font-mono text-xs text-muted-foreground">
                                {task.latest_run_id || "—"}
                              </TableCell>
                              <TableCell className="font-mono text-xs text-muted-foreground">
                                {task.updated_at.slice(0, 16).replace("T", " ")}
                              </TableCell>
                              <TableCell className="text-right">
                                <div className="flex items-center justify-end gap-1">
                                  <Button
                                    size="icon-xs"
                                    variant="ghost"
                                    aria-label="查看与派发"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setDetailTaskId(task.id);
                                    }}
                                  >
                                    <Eye className="size-3.5" />
                                  </Button>
                                  <Button
                                    size="icon-xs"
                                    variant="ghost"
                                    aria-label="编辑任务"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      setEditingTask(task);
                                      setFormOpen(true);
                                    }}
                                  >
                                    <Pencil className="size-3.5" />
                                  </Button>
                                </div>
                              </TableCell>
                            </TableRow>
                          );
                        })
                      )}
                    </TableBody>
                  </Table>
                </div>

                {data && data.meta.total_pages > 1 && (
                  <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
                    <span>
                      第 {data.meta.page} / {data.meta.total_pages} 页
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Button
                        size="xs"
                        variant="outline"
                        disabled={page <= 1}
                        onClick={() => setPage((p) => Math.max(1, p - 1))}
                      >
                        <ChevronLeft className="size-3.5" />
                        上一页
                      </Button>
                      <Button
                        size="xs"
                        variant="outline"
                        disabled={page >= data.meta.total_pages}
                        onClick={() =>
                          setPage((p) =>
                            Math.min(data.meta.total_pages, p + 1),
                          )
                        }
                      >
                        下一页
                        <ChevronRight className="size-3.5" />
                      </Button>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="devlogs" className="mt-4">
          <DevlogsPanel />
        </TabsContent>
      </Tabs>

      <DevTaskFormDialog
        open={formOpen}
        editingTask={editingTask}
        onClose={() => {
          setFormOpen(false);
          setEditingTask(null);
        }}
      />

      <DevTaskDetailDrawer
        taskId={detailTaskId}
        onClose={() => setDetailTaskId(null)}
      />
    </div>
  );
}
