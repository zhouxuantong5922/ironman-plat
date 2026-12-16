import {
  AlertCircle,
  CheckCircle2,
  GitBranch,
  Loader2,
  Play,
  Save,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  type FdeDevTaskDispatchData,
  type FdeTaskStatus,
  useDeleteFdeDevTaskMutation,
  useDispatchFdeDevTaskMutation,
  useFdeDevTaskDetailQuery,
  useUpdateFdeDevTaskMutation,
} from "../../api/fde";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";
import { Label } from "#components/ui/label";
import { Separator } from "#components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "#components/ui/sheet";
import { Skeleton } from "#components/ui/skeleton";
import { Textarea } from "#components/ui/textarea";

const STATUS_BADGE_MAP: Record<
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

export function DevTaskDetailDrawer({
  taskId,
  onClose,
}: {
  readonly taskId: string | null;
  readonly onClose: () => void;
}) {
  const { data: task, isLoading, isError, error } =
    useFdeDevTaskDetailQuery(taskId);

  const dispatchMut = useDispatchFdeDevTaskMutation();
  const updateMut = useUpdateFdeDevTaskMutation();
  const deleteMut = useDeleteFdeDevTaskMutation();

  const [dispatchAgent, setDispatchAgent] = useState("");
  const [dispatchPrompt, setDispatchPrompt] = useState("");
  const [lastDispatch, setLastDispatch] =
    useState<FdeDevTaskDispatchData | null>(null);
  const [dispatchError, setDispatchError] = useState<string | null>(null);

  const [reportDraft, setReportDraft] = useState("");
  const [statusDraft, setStatusDraft] = useState<FdeTaskStatus>("draft");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!task) return;
    setDispatchAgent(task.assigned_agent_id ?? "agent-fde-01");
    setReportDraft(task.report_summary ?? "");
    setStatusDraft((task.status as FdeTaskStatus) || "draft");
    setLastDispatch(null);
    setDispatchError(null);
    setSaveMessage(null);
  }, [task]);

  const handleDispatch = async () => {
    if (!task) return;
    setDispatchError(null);
    setLastDispatch(null);
    try {
      const res = await dispatchMut.mutateAsync({
        taskId: task.id,
        payload: {
          assigned_agent_id: dispatchAgent.trim() || undefined,
          prompt: dispatchPrompt.trim() || undefined,
        },
      });
      setLastDispatch(res);
    } catch (err) {
      setDispatchError(err instanceof Error ? err.message : "派发失败");
    }
  };

  const handleSaveReport = async () => {
    if (!task) return;
    setSaveMessage(null);
    try {
      await updateMut.mutateAsync({
        taskId: task.id,
        payload: {
          status: statusDraft,
          report_summary: reportDraft.trim() || null,
        },
      });
      setSaveMessage("已保存状态与执行报告");
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "保存失败");
    }
  };

  const handleDelete = async () => {
    if (!task) return;
    if (!window.confirm(`确认删除研发任务 ${task.code}？该操作不可撤销。`)) {
      return;
    }
    await deleteMut.mutateAsync(task.id);
    onClose();
  };

  const statusMeta = STATUS_BADGE_MAP[task?.status ?? "draft"] ?? {
    label: task?.status ?? "未知",
    variant: "secondary" as const,
  };

  return (
    <Sheet
      open={Boolean(taskId)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        side="right"
        className="w-full overflow-y-auto sm:max-w-2xl"
      >
        <SheetHeader>
          <SheetTitle className="flex flex-wrap items-center gap-2 text-base">
            <span className="font-mono">{task?.code ?? "加载中..."}</span>
            {task && (
              <Badge variant={statusMeta.variant} data-size="sm">
                {statusMeta.label}
              </Badge>
            )}
          </SheetTitle>
          <SheetDescription className="text-xs">
            {task?.title ?? "正在加载研发任务详情..."}
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 flex flex-col gap-5 px-4 pb-6">
          {isLoading && (
            <div className="flex flex-col gap-3">
              <Skeleton className="h-24 w-full rounded-lg" />
              <Skeleton className="h-36 w-full rounded-lg" />
            </div>
          )}

          {isError && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>加载失败</AlertTitle>
              <AlertDescription>
                {error instanceof Error ? error.message : "未知错误"}
              </AlertDescription>
            </Alert>
          )}

          {task && (
            <>
              <div className="grid gap-2 rounded-lg border bg-muted/30 p-3 text-xs sm:grid-cols-2">
                <div>
                  <span className="text-muted-foreground">业务域：</span>
                  <span className="font-mono font-medium">
                    {task.target_domain}
                  </span>
                </div>
                <div className="flex items-center gap-1">
                  <GitBranch className="size-3.5 text-muted-foreground" />
                  <span className="font-mono">
                    {task.base_branch} ← {task.branch_name}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground">最近运行 ID：</span>
                  <span className="font-mono">
                    {task.latest_run_id || "尚未派发"}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground">指派 Agent：</span>
                  <span className="font-mono">
                    {task.assigned_agent_id || "未指派"}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground">创建人：</span>
                  <span className="font-mono">{task.created_by_id}</span>
                </div>
                <div>
                  <span className="text-muted-foreground">更新时间：</span>
                  <span className="font-mono">
                    {task.updated_at.slice(0, 19).replace("T", " ")}
                  </span>
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="text-xs font-medium text-muted-foreground">
                  需求规格摘要
                </div>
                <div className="whitespace-pre-wrap rounded-lg border bg-background p-3 text-xs leading-relaxed">
                  {task.spec_summary}
                </div>
              </div>

              <Separator />

              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <div className="text-sm font-medium">
                    派发执行（自动携带 Idempotency-Key 防重）
                  </div>
                  <Badge variant="outline" data-size="sm">
                    Safe Simulated Runner
                  </Badge>
                </div>

                {dispatchError && (
                  <Alert variant="destructive">
                    <AlertCircle className="size-4" />
                    <AlertDescription>{dispatchError}</AlertDescription>
                  </Alert>
                )}

                {lastDispatch && (
                  <Alert>
                    <CheckCircle2 className="size-4 text-emerald-600" />
                    <AlertTitle className="text-xs">
                      {lastDispatch.idempotent_replay
                        ? "幂等重放命中"
                        : "派发成功"}
                    </AlertTitle>
                    <AlertDescription className="text-xs">
                      Run ID:{" "}
                      <code className="font-mono">{lastDispatch.run_id}</code> ·{" "}
                      {lastDispatch.message}
                    </AlertDescription>
                  </Alert>
                )}

                <div className="grid gap-2 sm:grid-cols-2">
                  <div className="flex flex-col gap-1">
                    <Label htmlFor="dispatch-agent" className="text-xs">
                      执行 Agent ID
                    </Label>
                    <Input
                      id="dispatch-agent"
                      value={dispatchAgent}
                      onChange={(e) => setDispatchAgent(e.target.value)}
                      placeholder="agent-fde-01"
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="flex flex-col gap-1">
                    <Label htmlFor="dispatch-prompt" className="text-xs">
                      补充派发指令（选填）
                    </Label>
                    <Input
                      id="dispatch-prompt"
                      value={dispatchPrompt}
                      onChange={(e) => setDispatchPrompt(e.target.value)}
                      placeholder="例如：优先补齐单测并生成 diff 报告"
                      className="h-8 text-xs"
                    />
                  </div>
                </div>

                <Button
                  size="sm"
                  disabled={dispatchMut.isPending}
                  onClick={() => void handleDispatch()}
                >
                  {dispatchMut.isPending ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Play className="size-3.5" />
                  )}
                  立即派发任务
                </Button>
              </div>

              <Separator />

              <div className="flex flex-col gap-3">
                <div className="text-sm font-medium">状态流转与执行报告</div>
                <div className="flex items-center gap-2">
                  <Label htmlFor="drawer-status" className="text-xs">
                    状态
                  </Label>
                  <select
                    id="drawer-status"
                    value={statusDraft}
                    onChange={(e) =>
                      setStatusDraft(e.target.value as FdeTaskStatus)
                    }
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    <option value="draft">草稿 (draft)</option>
                    <option value="queued">已排队 (queued)</option>
                    <option value="running">执行中 (running)</option>
                    <option value="review">待验收 (review)</option>
                    <option value="merged">已合入 (merged)</option>
                    <option value="failed">失败 (failed)</option>
                  </select>
                </div>

                <Textarea
                  value={reportDraft}
                  onChange={(e) => setReportDraft(e.target.value)}
                  placeholder="记录执行摘要、验证结果、PR/分支链接或失败原因..."
                  rows={4}
                  className="text-xs"
                />

                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={updateMut.isPending}
                      onClick={() => void handleSaveReport()}
                    >
                      {updateMut.isPending ? (
                        <Loader2 className="size-3.5 animate-spin" />
                      ) : (
                        <Save className="size-3.5" />
                      )}
                      保存报告与状态
                    </Button>
                    {saveMessage && (
                      <span className="text-xs text-muted-foreground">
                        {saveMessage}
                      </span>
                    )}
                  </div>

                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={deleteMut.isPending}
                    onClick={() => void handleDelete()}
                  >
                    <Trash2 className="size-3.5" />
                    删除任务
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
