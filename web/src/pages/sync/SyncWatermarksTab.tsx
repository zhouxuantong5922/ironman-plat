import {
  AlertCircle,
  CheckCircle2,
  Database,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  fmtDateTime,
  type SyncStatusResponse,
  useTriggerSyncMutation,
  useWatermarksQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SyncWatermarksTab({
  statusData,
  onOpenUnitRecords,
}: {
  readonly statusData: SyncStatusResponse | undefined;
  readonly onOpenUnitRecords: (unitKey: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const watermarksQuery = useWatermarksQuery({ status: statusFilter });
  const triggerMutation = useTriggerSyncMutation();
  const syncEnabled = statusData?.enabled ?? false;
  const summary = statusData?.summary;

  const filtered = useMemo(() => {
    const list = watermarksQuery.data?.data ?? [];
    const kw = search.trim().toLowerCase();
    if (!kw) return list;
    return list.filter(
      (item) =>
        item.domain.toLowerCase().includes(kw) ||
        item.domain_title.toLowerCase().includes(kw),
    );
  }, [watermarksQuery.data, search]);

  const handleTrigger = async (domain: string) => {
    setFeedback(null);
    try {
      const res = await triggerMutation.mutateAsync({
        domain,
        payload: { mode: "incremental" },
      });
      setFeedback({ type: "success", text: res.message });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "触发同步失败",
      });
    }
  };

  return (
    <div className="space-y-4">
      {/* 核心统计卡片 */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              标准化单据镜像总行数
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {(summary?.records_count ?? 0).toLocaleString("zh-CN")}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              覆盖 {summary?.watermarks_count ?? 0} 个水位线域 /{" "}
              {summary?.unit_configs_count ?? 0} 个同步单元
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              未解决业财校验异常
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-amber-600">
              {summary?.open_anomalies_count ?? 0}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              历史累计异常 {summary?.anomalies_count ?? 0} 条
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              历史回补任务 / 同步流水
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {summary?.backfill_jobs_count ?? 0}{" "}
              <span className="text-sm font-normal text-muted-foreground">
                / {(summary?.logs_count ?? 0).toLocaleString("zh-CN")} 条日志
              </span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              组织成员映射 {summary?.org_members_count ?? 0} 人
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              限流护栏（QPS / 单次页上限）
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {statusData?.qps_limit ?? 2} req/s{" "}
              <span className="text-sm font-normal text-muted-foreground">
                / {statusData?.max_pages ?? 3} 页
              </span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              凭证状态：
              {statusData?.credentials_configured ? "已配置" : "未配置（仅 mock）"}
            </p>
          </CardContent>
        </Card>
      </div>

      {feedback && (
        <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "同步触发失败" : "同步执行完成"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 水位线列表卡片 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div className="space-y-0.5">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Database className="size-4 text-primary" />
              同步水位线清单（sync_ys_watermarks · 共 {filtered.length} 项）
            </CardTitle>
            {!syncEnabled && (
              <p className="flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
                <ShieldAlert className="size-3.5" />
                当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false），手动拉取按钮已置灰禁用，仅开放只读查看。
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input
                className="h-8 w-52 pl-8 text-xs"
                placeholder="筛选业务域编码或名称…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="按水位状态筛选"
            >
              <option value="all">全部状态</option>
              <option value="succeeded">succeeded</option>
              <option value="failed">failed</option>
              <option value="idle">idle</option>
            </select>
            <Button
              size="sm"
              variant="outline"
              onClick={() => void watermarksQuery.refetch()}
              disabled={watermarksQuery.isFetching}
            >
              <RefreshCw
                className={`size-3.5 ${watermarksQuery.isFetching ? "animate-spin" : ""}`}
              />
              刷新
            </Button>
          </div>
        </CardHeader>

        <CardContent>
          {watermarksQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : watermarksQuery.isError ? (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>水位线加载失败</AlertTitle>
              <AlertDescription>
                {watermarksQuery.error instanceof Error
                  ? watermarksQuery.error.message
                  : "请求异常"}
              </AlertDescription>
            </Alert>
          ) : (
            <div className="max-h-[60vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[900px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-2">业务域编码</th>
                    <th className="px-2.5 py-2">中文名称</th>
                    <th className="px-2.5 py-2">同步模式</th>
                    <th className="px-2.5 py-2">状态</th>
                    <th className="px-2.5 py-2 text-right">本地行数</th>
                    <th className="px-2.5 py-2">水位游标 (cursor)</th>
                    <th className="px-2.5 py-2">最近同步时间</th>
                    <th className="px-2.5 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {filtered.map((wm) => {
                    const isTriggering =
                      triggerMutation.isPending &&
                      triggerMutation.variables?.domain === wm.domain;
                    return (
                      <tr key={wm.id} className="hover:bg-muted/30">
                        <td className="px-2.5 py-2 font-mono font-medium">
                          {wm.domain}
                        </td>
                        <td className="px-2.5 py-2">{wm.domain_title}</td>
                        <td className="px-2.5 py-2">
                          <Badge variant="outline" className="font-mono text-[11px]">
                            {wm.sync_mode}
                          </Badge>
                        </td>
                        <td className="px-2.5 py-2">
                          <StatusToneBadge
                            tone={
                              wm.status === "succeeded"
                                ? "success"
                                : wm.status === "failed"
                                  ? "danger"
                                  : "neutral"
                            }
                          >
                            {wm.status}
                          </StatusToneBadge>
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono font-medium">
                          {wm.record_count.toLocaleString("zh-CN")}
                        </td>
                        <td className="max-w-[160px] truncate px-2.5 py-2 font-mono text-[11px] text-muted-foreground">
                          {wm.cursor || "—"}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                          {fmtDateTime(wm.last_synced_at)}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              size="xs"
                              variant="ghost"
                              onClick={() => onOpenUnitRecords(wm.domain)}
                            >
                              明细
                            </Button>
                            <Button
                              size="xs"
                              variant="outline"
                              disabled={!syncEnabled || isTriggering}
                              title={
                                syncEnabled
                                  ? `触发 ${wm.domain} 增量同步`
                                  : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
                              }
                              onClick={() => void handleTrigger(wm.domain)}
                            >
                              <Play className="size-3" />
                              {isTriggering ? "同步中…" : "触发同步"}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
