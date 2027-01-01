import {
  CheckCircle2,
  Clock,
  Loader2,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import {
  type AgentRunItem,
  reviewAgentRun,
} from "../../api/digitalEmployees";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

const STATUS_BADGE: Record<
  string,
  { label: string; variant: "default" | "secondary" | "destructive" | "outline" }
> = {
  running: { label: "运行中", variant: "secondary" },
  completed: { label: "已完成/晨报", variant: "outline" },
  failed: { label: "执行失败", variant: "destructive" },
  draft_pending_review: { label: "草稿待确认", variant: "default" },
  approved: { label: "已人工批准", variant: "outline" },
  rejected: { label: "已驳回", variant: "secondary" },
};

export function AgentRunsAndDraftsPanel({
  runs,
  isLoading,
  onlyDrafts,
  onReviewed,
}: {
  readonly runs: readonly AgentRunItem[];
  readonly isLoading: boolean;
  readonly onlyDrafts: boolean;
  readonly onReviewed: () => Promise<void>;
}) {
  const [comments, setComments] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const visible = onlyDrafts
    ? runs.filter((r) => r.status === "draft_pending_review")
    : runs;

  const handleReview = async (
    runId: string,
    decision: "approve" | "reject",
  ) => {
    setBusyId(runId);
    setErr(null);
    try {
      await reviewAgentRun(runId, {
        decision,
        comment: comments[runId]?.trim() || undefined,
      });
      await onReviewed();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "审批操作失败");
    } finally {
      setBusyId(null);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 py-12 text-xs text-muted-foreground">
        <Loader2 className="size-4 animate-spin text-blue-600" />
        <span>正在加载执行与草稿记录...</span>
      </div>
    );
  }

  if (visible.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed bg-white py-12 text-center text-xs text-muted-foreground dark:bg-card">
        {onlyDrafts
          ? "当前没有待人工确认的数字员工草稿（试跑 DE-ENG-01 或 DE-MKT-01 后，待确认草稿将汇聚于此）。"
          : "暂无数字员工运行记录，点击任意数字员工卡片的「一键试跑」即可激活。"}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">
          {err}
        </div>
      )}

      {visible.map((run) => {
        const st = STATUS_BADGE[run.status] ?? {
          label: run.status,
          variant: "outline" as const,
        };
        const isPending = run.status === "draft_pending_review";
        const isBusy = busyId === run.id;

        return (
          <div
            key={run.id}
            className={`space-y-2.5 rounded-2xl border bg-white p-4 text-xs shadow-2xs dark:bg-card ${
              isPending
                ? "border-amber-300 dark:border-amber-800"
                : "border-slate-200 dark:border-border"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-700 dark:bg-muted dark:text-foreground">
                  {run.employee_code}
                </span>
                <span className="font-bold text-foreground">
                  {run.employee_name}
                </span>
                <span className="text-[11px] text-muted-foreground">
                  ({run.department})
                </span>
                <Badge variant={st.variant} data-size="sm">
                  {st.label}
                </Badge>
                {run.draft_action_type && (
                  <Badge variant="outline" data-size="sm" className="font-mono">
                    {run.draft_action_type}
                  </Badge>
                )}
              </div>
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <Clock className="size-3" />
                  {run.duration_ms}ms
                </span>
                <span>{run.created_at.slice(0, 19).replace("T", " ")}</span>
              </div>
            </div>

            <p className="leading-relaxed text-slate-700 dark:text-slate-200">
              {run.output_summary || run.error_message || "（无摘要）"}
            </p>

            {run.draft_payload && (
              <details className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 dark:border-border dark:bg-muted/20">
                <summary className="cursor-pointer font-semibold text-slate-700 dark:text-foreground">
                  展开草稿明细与审批回执（JSON）
                </summary>
                <pre className="mt-2 max-h-56 overflow-auto font-mono text-[10px] leading-relaxed">
                  {JSON.stringify(run.draft_payload, null, 2)}
                </pre>
              </details>
            )}

            {isPending && (
              <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5 dark:border-border">
                <Input
                  value={comments[run.id] ?? ""}
                  onChange={(e) =>
                    setComments((prev) => ({ ...prev, [run.id]: e.target.value }))
                  }
                  placeholder="可选填写审批确认或驳回意见..."
                  className="h-8 max-w-md flex-1 text-xs"
                />
                <Button
                  size="xs"
                  disabled={isBusy}
                  className="bg-emerald-600 text-white hover:bg-emerald-700"
                  onClick={() => void handleReview(run.id, "approve")}
                >
                  {isBusy ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <CheckCircle2 className="size-3" />
                  )}
                  人工确认批准
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={isBusy}
                  className="border-rose-200 text-rose-700 hover:bg-rose-50"
                  onClick={() => void handleReview(run.id, "reject")}
                >
                  <XCircle className="size-3" />
                  驳回草稿
                </Button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
