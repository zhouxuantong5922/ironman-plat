import {
  AlertCircle,
  CheckCircle2,
  History,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
} from "lucide-react";
import { useState } from "react";
import {
  fmtDateTime,
  type SyncStatusResponse,
  useBackfillJobsQuery,
  useRetryBackfillMutation,
  useStartBackfillMutation,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SyncBackfillTab({
  statusData,
}: {
  readonly statusData: SyncStatusResponse | undefined;
}) {
  const syncEnabled = statusData?.enabled ?? false;
  const jobsQuery = useBackfillJobsQuery({ limit: 50 });
  const startMutation = useStartBackfillMutation();
  const retryMutation = useRetryBackfillMutation();

  const [unitKey, setUnitKey] = useState("sales_order");
  const [startTime, setStartTime] = useState("");
  const [endTime, setEndTime] = useState("");
  const [pagesPerCycle, setPagesPerCycle] = useState("3");
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const handleStart = async () => {
    setFeedback(null);
    try {
      const job = await startMutation.mutateAsync({
        unit_key: unitKey.trim() || "sales_order",
        start_time: startTime || null,
        end_time: endTime || null,
        pages_per_cycle: Math.min(50, Math.max(1, Number(pagesPerCycle) || 3)),
        mode: "single_pass",
        scope: "unit",
      });
      setFeedback({ type: "success", text: `回补任务 ${job.id} 已完成：${job.message}` });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "启动回补任务失败",
      });
    }
  };

  const handleRetry = async (jobId: string) => {
    setFeedback(null);
    try {
      const job = await retryMutation.mutateAsync(jobId);
      setFeedback({ type: "success", text: `重试任务 ${job.id} 已完成：${job.message}` });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "重试回补任务失败",
      });
    }
  };

  return (
    <div className="space-y-4">
      {feedback && (
        <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "操作失败" : "回补任务已执行"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 创建历史区间回补任务表单 */}
      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <History className="size-4 text-primary" />
            新建历史区间回补任务
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {!syncEnabled && (
            <Alert>
              <ShieldAlert />
              <AlertTitle>当前环境已熔断用友 API 同步</AlertTitle>
              <AlertDescription>
                <code>YS_SYNC_ENABLED=false</code>，已禁用新建与重试回补任务，仅开放历史任务记录查询。
              </AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-end gap-2.5">
            <label className="space-y-1">
              <span className="text-muted-foreground">同步单元编码</span>
              <Input
                className="h-8 w-48 text-xs font-mono"
                value={unitKey}
                onChange={(e) => setUnitKey(e.target.value)}
                placeholder="如 sales_order"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">起始日期（可选）</span>
              <Input
                type="date"
                className="h-8 w-36 text-xs"
                value={startTime}
                onChange={(e) => setStartTime(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">截止日期（可选）</span>
              <Input
                type="date"
                className="h-8 w-36 text-xs"
                value={endTime}
                onChange={(e) => setEndTime(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">单轮最大页数</span>
              <Input
                type="number"
                min={1}
                max={50}
                className="h-8 w-24 text-xs"
                value={pagesPerCycle}
                onChange={(e) => setPagesPerCycle(e.target.value)}
              />
            </label>
            <Button
              size="sm"
              disabled={!syncEnabled || startMutation.isPending}
              title={
                syncEnabled
                  ? "创建并执行历史区间回补"
                  : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
              }
              onClick={() => void handleStart()}
            >
              <Play className="size-3.5" />
              {startMutation.isPending ? "执行回补中…" : "启动区间回补"}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* 历史回补任务列表 */}
      <Card size="sm">
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-sm">
            历史回补任务台账（sync_ys_backfill_jobs · 共{" "}
            {jobsQuery.data?.length ?? 0} 条）
          </CardTitle>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void jobsQuery.refetch()}
            disabled={jobsQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${jobsQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </CardHeader>
        <CardContent>
          {jobsQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : (
            <div className="max-h-[55vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[920px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-2">任务 ID</th>
                    <th className="px-2.5 py-2">状态 / 模式</th>
                    <th className="px-2.5 py-2">当前单元</th>
                    <th className="px-2.5 py-2 text-right">拉取 / 写入</th>
                    <th className="px-2.5 py-2">开始 / 结束时间</th>
                    <th className="px-2.5 py-2">执行消息</th>
                    <th className="px-2.5 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(jobsQuery.data ?? []).map((job) => (
                    <tr key={job.id} className="hover:bg-muted/30">
                      <td className="whitespace-nowrap px-2.5 py-2 font-mono text-[11px]">
                        {job.id}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2">
                        <div className="flex items-center gap-1.5">
                          <StatusToneBadge
                            tone={
                              job.status === "completed"
                                ? "success"
                                : job.status === "running"
                                  ? "info"
                                  : "warning"
                            }
                          >
                            {job.status}
                          </StatusToneBadge>
                          <Badge variant="outline" className="font-mono text-[10px]">
                            {job.mode}
                          </Badge>
                        </div>
                      </td>
                      <td className="px-2.5 py-2">
                        <div className="font-mono font-medium">
                          {job.current_unit_key || "—"}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {job.current_unit_title || "—"}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono">
                        {job.total_fetched.toLocaleString("zh-CN")} /{" "}
                        {job.total_inserted.toLocaleString("zh-CN")}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                        <div>起：{fmtDateTime(job.started_at)}</div>
                        <div>止：{fmtDateTime(job.finished_at)}</div>
                      </td>
                      <td
                        className="max-w-[260px] truncate px-2.5 py-2 text-muted-foreground"
                        title={job.message}
                      >
                        {job.message}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 text-right">
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={
                            !syncEnabled ||
                            (retryMutation.isPending &&
                              retryMutation.variables === job.id)
                          }
                          title={
                            syncEnabled
                              ? "重新执行该单元回补"
                              : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
                          }
                          onClick={() => void handleRetry(job.id)}
                        >
                          <RotateCcw className="size-3" />
                          重试
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
