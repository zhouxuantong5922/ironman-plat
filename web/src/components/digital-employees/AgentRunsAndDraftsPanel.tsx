import {
  BookmarkPlus,
  CalendarClock,
  CheckCircle2,
  Clock,
  Edit3,
  Loader2,
  Send,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import {
  type AgentRunItem,
  type DispatchStatus,
  type ReviewFeedbackTag,
  promoteRunToFewShotApi,
  promoteToEvalCaseApi,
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
  approved: { label: "已直接批准", variant: "outline" },
  approved_with_edit: { label: "改稿后批准", variant: "outline" },
  rejected: { label: "已驳回", variant: "secondary" },
};

const DISPATCH_BADGE: Record<
  DispatchStatus,
  { label: string; className: string }
> = {
  not_required: { label: "无需派发", className: "border-slate-200 text-slate-500" },
  pending: { label: "待审批派发", className: "border-amber-300 text-amber-700" },
  dispatched: { label: "钉钉已推送", className: "border-emerald-300 bg-emerald-50 text-emerald-700" },
  skipped_disabled: { label: "推送总开关关闭(已跳过)", className: "border-slate-300 bg-slate-50 text-slate-600" },
  failed: { label: "钉钉推送失败", className: "border-rose-300 bg-rose-50 text-rose-700" },
};

const FEEDBACK_TAGS: ReadonlyArray<{ value: ReviewFeedbackTag; label: string }> = [
  { value: "threshold_too_sensitive", label: "预警阈值过敏感" },
  { value: "data_mismatch", label: "业务数据口径偏差" },
  { value: "missing_item", label: "关键项目/明细遗漏" },
  { value: "tone_format", label: "措辞或格式需调整" },
  { value: "hallucination", label: "疑似编造/不准确结论" },
  { value: "other", label: "其他原因" },
];

export function AgentRunsAndDraftsPanel({
  runs,
  isLoading,
  onlyDrafts,
  canPromote = false,
  onReviewed,
}: {
  readonly runs: readonly AgentRunItem[];
  readonly isLoading: boolean;
  readonly onlyDrafts: boolean;
  readonly canPromote?: boolean;
  readonly onReviewed: () => Promise<void>;
}) {
  const [comments, setComments] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [promoMsg, setPromoMsg] = useState<string | null>(null);

  // 编辑终稿后批准弹窗状态
  const [editModalRun, setEditModalRun] = useState<AgentRunItem | null>(null);
  const [editDraftText, setEditDraftText] = useState("");
  const [editNote, setEditNote] = useState("");

  // 驳回原因标签弹窗状态
  const [rejectModalRun, setRejectModalRun] = useState<AgentRunItem | null>(null);
  const [rejectTag, setRejectTag] = useState<ReviewFeedbackTag>("threshold_too_sensitive");
  const [rejectComment, setRejectComment] = useState("");

  const visible = onlyDrafts
    ? runs.filter((r) => r.status === "draft_pending_review")
    : runs;

  const handleDirectApprove = async (runId: string) => {
    setBusyId(runId);
    setErr(null);
    try {
      await reviewAgentRun(runId, {
        decision: "approved",
        comment: comments[runId]?.trim() || undefined,
      });
      await onReviewed();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "审批操作失败");
    } finally {
      setBusyId(null);
    }
  };

  const openEditApproveModal = (run: AgentRunItem) => {
    setEditModalRun(run);
    setEditDraftText(JSON.stringify(run.draft_payload ?? {}, null, 2));
    setEditNote(comments[run.id] ?? "");
    setErr(null);
  };

  const submitEditApprove = async () => {
    if (!editModalRun) return;
    let parsed: Record<string, unknown>;
    try {
      const obj: unknown = JSON.parse(editDraftText || "{}");
      if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
        throw new Error("not object");
      }
      parsed = obj as Record<string, unknown>;
    } catch {
      setErr("终稿内容必须是合法的 JSON 对象，请检查格式。");
      return;
    }

    setBusyId(editModalRun.id);
    setErr(null);
    try {
      await reviewAgentRun(editModalRun.id, {
        decision: "approved_with_edit",
        comment: editNote.trim() || undefined,
        edited_draft_payload: parsed,
      });
      setEditModalRun(null);
      await onReviewed();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "改稿批准失败");
    } finally {
      setBusyId(null);
    }
  };

  const openRejectModal = (run: AgentRunItem) => {
    setRejectModalRun(run);
    setRejectTag("threshold_too_sensitive");
    setRejectComment(comments[run.id] ?? "");
    setErr(null);
  };

  const submitReject = async () => {
    if (!rejectModalRun) return;
    setBusyId(rejectModalRun.id);
    setErr(null);
    try {
      await reviewAgentRun(rejectModalRun.id, {
        decision: "rejected",
        feedback_tag: rejectTag,
        comment: rejectComment.trim() || undefined,
      });
      setRejectModalRun(null);
      await onReviewed();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "驳回草稿失败");
    } finally {
      setBusyId(null);
    }
  };

  const handlePromoteFewShot = async (run: AgentRunItem) => {
    setBusyId(`fs-${run.id}`);
    setErr(null);
    setPromoMsg(null);
    try {
      const res = await promoteRunToFewShotApi(run.id);
      await onReviewed();
      setPromoMsg(
        res.idempotent_updated
          ? `已幂等刷新 ${res.employee_code} 的该条 Few-Shot 范例（当前共 ${res.total_examples}/10 条）。`
          : `已将 ${res.employee_code} 定稿沉淀为 Few-Shot 范例（当前共 ${res.total_examples}/10 条，自动升至 v${res.active_revision_no}）。`,
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "沉淀 Few-Shot 范例失败");
    } finally {
      setBusyId(null);
    }
  };

  const handlePromoteEvalCase = async (run: AgentRunItem) => {
    setBusyId(`ec-${run.id}`);
    setErr(null);
    setPromoMsg(null);
    try {
      const c = await promoteToEvalCaseApi({
        source_type: "agent_run",
        source_id: run.id,
      });
      await onReviewed();
      setPromoMsg(
        `已将该记录沉淀为永久黄金回归用例「${c.title}」（自动带入工具轨迹断言）。`,
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "转为黄金用例失败");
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
          ? "当前没有待人工确认的数字员工草稿（试跑任意巡检岗位后，待确认草稿将汇聚于此）。"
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
      {promoMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800">
          {promoMsg}
        </div>
      )}

      {visible.map((run) => {
        const st = STATUS_BADGE[run.status] ?? {
          label: run.status,
          variant: "outline" as const,
        };
        const ds = DISPATCH_BADGE[run.dispatch_status] ?? DISPATCH_BADGE.not_required;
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
                {run.plan_name && (
                  <Badge variant="outline" data-size="sm" className="gap-1 text-[10px]">
                    <CalendarClock className="size-2.5" />
                    {run.plan_name}
                  </Badge>
                )}
                {run.draft_action_type && (
                  <Badge variant="outline" data-size="sm" className="font-mono">
                    {run.draft_action_type}
                  </Badge>
                )}
                {run.dispatch_status !== "not_required" && (
                  <span
                    className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${ds.className}`}
                  >
                    <Send className="size-2.5" />
                    {ds.label}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                {canPromote &&
                  (run.status === "approved" ||
                    run.status === "approved_with_edit") && (
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={busyId === `fs-${run.id}`}
                      className="h-6 border-indigo-200 px-2 text-[10px] text-indigo-700 hover:bg-indigo-50"
                      onClick={() => void handlePromoteFewShot(run)}
                    >
                      {busyId === `fs-${run.id}` ? (
                        <Loader2 className="size-3 animate-spin" />
                      ) : (
                        <BookmarkPlus className="size-3" />
                      )}
                      沉淀为范例
                    </Button>
                  )}
                {canPromote &&
                  (run.status === "rejected" ||
                    run.status === "approved_with_edit") && (
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={busyId === `ec-${run.id}`}
                      className="h-6 border-emerald-200 px-2 text-[10px] text-emerald-700 hover:bg-emerald-50"
                      onClick={() => void handlePromoteEvalCase(run)}
                    >
                      {busyId === `ec-${run.id}` ? (
                        <Loader2 className="size-3 animate-spin" />
                      ) : (
                        <ShieldCheck className="size-3" />
                      )}
                      转为黄金用例
                    </Button>
                  )}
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

            {(run.review_feedback_tag || run.review_comment) && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600 dark:bg-muted/30 dark:text-muted-foreground">
                {run.review_feedback_tag && (
                  <Badge variant="secondary" data-size="sm">
                    原因标签：{FEEDBACK_TAGS.find((t) => t.value === run.review_feedback_tag)?.label ?? run.review_feedback_tag}
                  </Badge>
                )}
                {run.review_comment && <span>审批意见：{run.review_comment}</span>}
              </div>
            )}

            {run.draft_payload && (
              <details className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-2.5 dark:border-border dark:bg-muted/20">
                <summary className="cursor-pointer font-semibold text-slate-700 dark:text-foreground">
                  展开原始草稿{run.edited_draft_payload ? " / 人工终稿" : ""}与派发回执（JSON）
                </summary>
                <pre className="mt-2 max-h-56 overflow-auto font-mono text-[10px] leading-relaxed">
                  {JSON.stringify(
                    {
                      draft_payload: run.draft_payload,
                      ...(run.edited_draft_payload
                        ? { edited_draft_payload: run.edited_draft_payload }
                        : {}),
                      ...(Object.keys(run.dispatch_receipt ?? {}).length > 0
                        ? { dispatch_receipt: run.dispatch_receipt }
                        : {}),
                    },
                    null,
                    2,
                  )}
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
                  placeholder="可选填写审批说明..."
                  className="h-8 max-w-sm flex-1 text-xs"
                />
                <Button
                  size="xs"
                  disabled={isBusy}
                  className="bg-emerald-600 text-white hover:bg-emerald-700"
                  onClick={() => void handleDirectApprove(run.id)}
                >
                  {isBusy ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <CheckCircle2 className="size-3" />
                  )}
                  直接批准
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={isBusy}
                  className="border-blue-200 text-blue-700 hover:bg-blue-50"
                  onClick={() => openEditApproveModal(run)}
                >
                  <Edit3 className="size-3" />
                  编辑终稿后批准
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={isBusy}
                  className="border-rose-200 text-rose-700 hover:bg-rose-50"
                  onClick={() => openRejectModal(run)}
                >
                  <XCircle className="size-3" />
                  驳回
                </Button>
              </div>
            )}
          </div>
        );
      })}

      {/* 编辑终稿后批准弹窗 */}
      {editModalRun && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
            onClick={() => setEditModalRun(null)}
          />
          <div className="relative z-10 w-full max-w-2xl rounded-2xl border bg-white p-5 text-xs shadow-2xl dark:bg-card">
            <div className="flex items-center justify-between border-b pb-3">
              <div className="font-bold text-foreground">
                编辑终稿后批准 · {editModalRun.employee_code} ({editModalRun.employee_name})
              </div>
              <Button size="icon-sm" variant="ghost" onClick={() => setEditModalRun(null)}>
                <X className="size-4" />
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-muted-foreground">
              修改后的内容将保存至 <code>edited_draft_payload</code> 并作为最终派发依据；原始 AI 草稿将完整保留，用于后续 Prompt 质量对比与调优。
            </p>
            <textarea
              rows={12}
              value={editDraftText}
              onChange={(e) => setEditDraftText(e.target.value)}
              className="mt-3 w-full rounded-xl border border-input bg-background p-3 font-mono text-[11px] leading-relaxed"
            />
            <div className="mt-3">
              <label className="mb-1 block text-[11px] text-muted-foreground">
                审批修改说明（可选）
              </label>
              <Input
                value={editNote}
                onChange={(e) => setEditNote(e.target.value)}
                placeholder="例如：补充了指定钉钉收件人或调整了催收措辞"
                className="h-8 text-xs"
              />
            </div>
            <div className="mt-4 flex items-center justify-end gap-2">
              <Button size="sm" variant="outline" onClick={() => setEditModalRun(null)}>
                取消
              </Button>
              <Button
                size="sm"
                disabled={busyId === editModalRun.id}
                className="bg-blue-600 text-white hover:bg-blue-700"
                onClick={() => void submitEditApprove()}
              >
                {busyId === editModalRun.id ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <CheckCircle2 className="size-3.5" />
                )}
                保存终稿并批准
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 驳回并选原因标签弹窗 */}
      {rejectModalRun && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
            onClick={() => setRejectModalRun(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-2xl border bg-white p-5 text-xs shadow-2xl dark:bg-card">
            <div className="flex items-center justify-between border-b pb-3">
              <div className="font-bold text-foreground">
                驳回数字员工草稿 · {rejectModalRun.employee_code}
              </div>
              <Button size="icon-sm" variant="ghost" onClick={() => setRejectModalRun(null)}>
                <X className="size-4" />
              </Button>
            </div>
            <div className="mt-3 space-y-2">
              <div className="font-semibold text-slate-700 dark:text-foreground">
                请选择驳回原因标签（必选，用于 7 天质量看板与阈值调优）
              </div>
              <div className="grid grid-cols-2 gap-2">
                {FEEDBACK_TAGS.map((t) => (
                  <label
                    key={t.value}
                    className={`flex cursor-pointer items-center gap-2 rounded-lg border p-2 ${
                      rejectTag === t.value
                        ? "border-rose-400 bg-rose-50 font-semibold text-rose-800"
                        : "border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <input
                      type="radio"
                      name="reject_tag"
                      checked={rejectTag === t.value}
                      onChange={() => setRejectTag(t.value)}
                    />
                    <span>{t.label}</span>
                  </label>
                ))}
              </div>
            </div>
            <div className="mt-3">
              <label className="mb-1 block text-[11px] text-muted-foreground">
                补充说明（可选）
              </label>
              <Input
                value={rejectComment}
                onChange={(e) => setRejectComment(e.target.value)}
                placeholder="例如：毛利阈值建议调低至 12% 或排除某测试项目"
                className="h-8 text-xs"
              />
            </div>
            <div className="mt-4 flex items-center justify-end gap-2">
              <Button size="sm" variant="outline" onClick={() => setRejectModalRun(null)}>
                取消
              </Button>
              <Button
                size="sm"
                variant="destructive"
                disabled={busyId === rejectModalRun.id}
                onClick={() => void submitReject()}
              >
                {busyId === rejectModalRun.id ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <XCircle className="size-3.5" />
                )}
                确认驳回
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
