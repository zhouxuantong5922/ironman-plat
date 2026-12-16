import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  History,
  Mail,
  Phone,
  Save,
  Send,
  User,
} from "lucide-react";
import { useEffect, useState } from "react";
import { fmtMoney } from "../../api/gross-margin";
import {
  ACTION_TYPE_LABELS,
  type ActionType,
  RISK_POOL_LABELS,
  useCreateReceivablesActionMutation,
  useReceivablesLedgerDetailQuery,
  useReceivablesRemindTemplateQuery,
  useUpdateReceivablesFlagsMutation,
} from "../../api/receivables";
import { fmtDateTime } from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { Switch } from "#components/ui/switch";
import { Textarea } from "#components/ui/textarea";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fallback for HTTP LAN environments
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function ReceivablesDetailDrawer({
  ledgerId,
  onClose,
}: {
  readonly ledgerId: string | null;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={Boolean(ledgerId)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      {ledgerId && (
        <ReceivablesDetailBody
          key={ledgerId}
          ledgerId={ledgerId}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function ReceivablesDetailBody({
  ledgerId,
  onClose,
}: {
  readonly ledgerId: string;
  readonly onClose: () => void;
}) {
  const detailQuery = useReceivablesLedgerDetailQuery(ledgerId);
  const templateQuery = useReceivablesRemindTemplateQuery(ledgerId);
  const createAction = useCreateReceivablesActionMutation(ledgerId);
  const updateFlags = useUpdateReceivablesFlagsMutation(ledgerId);

  const ledger = detailQuery.data?.ledger;
  const actions = detailQuery.data?.actions ?? [];

  // 状态标记表单
  const [isWarranty, setIsWarranty] = useState(false);
  const [isDisputed, setIsDisputed] = useState(false);
  const [riskPool, setRiskPool] = useState("upcoming");
  const [flagPromisedDate, setFlagPromisedDate] = useState("");
  const [assigneeUserId, setAssigneeUserId] = useState("");
  const [flagNote, setFlagNote] = useState("");

  // 多渠道话术
  const [channel, setChannel] = useState<"dingtalk" | "email" | "wechat">(
    "dingtalk",
  );
  const [copied, setCopied] = useState(false);

  // 新增催收跟进表单
  const [actionType, setActionType] = useState<ActionType>("remind");
  const [actionPromisedDate, setActionPromisedDate] = useState("");
  const [actionNote, setActionNote] = useState("");

  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!ledger) return;
    setIsWarranty(ledger.is_warranty);
    setIsDisputed(ledger.is_disputed);
    setRiskPool(ledger.risk_pool);
    setFlagPromisedDate(ledger.promised_date ?? "");
    setAssigneeUserId(ledger.assignee_user_id ?? "");
  }, [ledger]);

  const activeTemplate = templateQuery.data?.templates.find(
    (t) => t.channel === channel,
  );

  const handleSaveFlags = async () => {
    setFeedback(null);
    try {
      await updateFlags.mutateAsync({
        is_warranty: isWarranty,
        is_disputed: isDisputed,
        risk_pool: riskPool,
        promised_date: flagPromisedDate || null,
        assignee_user_id: assigneeUserId.trim() || null,
        note: flagNote.trim() || null,
      });
      setFlagNote("");
      setFeedback({ type: "success", text: "台账状态标记已保存。" });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "保存状态标记失败",
      });
    }
  };

  const handleSubmitAction = async () => {
    setFeedback(null);
    try {
      await createAction.mutateAsync({
        action_type: actionType,
        promised_date: actionPromisedDate || null,
        note: actionNote.trim() || null,
      });
      setActionNote("");
      setActionPromisedDate("");
      setFeedback({
        type: "success",
        text: `已记录「${ACTION_TYPE_LABELS[actionType]}」跟进动作。`,
      });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "提交跟进记录失败",
      });
    }
  };

  const handleCopyTemplate = async () => {
    if (!activeTemplate) return;
    const textToCopy = `${activeTemplate.title}\n\n${activeTemplate.content}`;
    const ok = await copyText(textToCopy);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  return (
    <DialogContent
      showCloseButton={false}
      className="flex h-[90vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1200px)]"
    >
      <DialogHeader className="shrink-0">
        <DialogTitle className="flex flex-wrap items-center gap-2">
          <span>应收催收跟进详情：{ledger?.customer_name ?? ledgerId}</span>
          {ledger && (
            <Badge variant="outline" className="font-mono text-xs">
              {ledger.ar_doc_code}
            </Badge>
          )}
        </DialogTitle>
        <DialogDescription>
          {ledger
            ? `项目：${ledger.project_name || ledger.project_code || "未挂项目"} ｜ 未收 ${fmtMoney(ledger.unpaid_amt)} ｜ 到期日 ${ledger.due_date}（${ledger.overdue_days > 0 ? `逾期 ${ledger.overdue_days} 天` : "未逾期"}）`
            : "正在加载台账详情与跟进历史…"}
        </DialogDescription>
      </DialogHeader>

      <div className="min-h-0 flex-1 space-y-4 overflow-auto pr-1 text-xs">
        {feedback && (
          <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
            {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
            <AlertTitle>
              {feedback.type === "error" ? "操作失败" : "已更新"}
            </AlertTitle>
            <AlertDescription>{feedback.text}</AlertDescription>
          </Alert>
        )}

        {detailQuery.isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-36 w-full" />
          </div>
        ) : detailQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>台账详情加载失败</AlertTitle>
            <AlertDescription>
              {detailQuery.error instanceof Error
                ? detailQuery.error.message
                : "请求异常"}
            </AlertDescription>
          </Alert>
        ) : ledger ? (
          <>
            {/* 1. 核心金额与客户联系方式 */}
            <div className="grid gap-3 rounded-xl border bg-muted/20 p-3 md:grid-cols-3">
              <div className="space-y-1">
                <div className="font-semibold text-foreground">金额与账期</div>
                <div>合同额：{fmtMoney(ledger.contract_amt)}</div>
                <div>已开票：{fmtMoney(ledger.invoiced_amt)}</div>
                <div>已回款：{fmtMoney(ledger.received_amt)}</div>
                <div className="font-semibold text-destructive">
                  未收余额：{fmtMoney(ledger.unpaid_amt)}
                </div>
              </div>
              <div className="space-y-1">
                <div className="font-semibold text-foreground">
                  客户联系方式
                </div>
                <div className="flex items-center gap-1.5">
                  <User className="size-3.5 text-muted-foreground" />
                  联系人：{ledger.customer_contact || "—"}
                </div>
                <div className="flex items-center gap-1.5">
                  <Phone className="size-3.5 text-muted-foreground" />
                  电话：{ledger.customer_phone || "—"}
                </div>
                <div className="flex items-center gap-1.5">
                  <Mail className="size-3.5 text-muted-foreground" />
                  邮箱：{ledger.customer_email || "—"}
                </div>
              </div>
              <div className="space-y-1">
                <div className="font-semibold text-foreground">
                  责任归属与催收进度
                </div>
                <div>
                  部门 / 业务员：{ledger.sales_dept || "未分配"} /{" "}
                  {ledger.sales_person || "—"}
                </div>
                <div>账期口径：{ledger.stage_label || "—"}</div>
                <div>
                  已催收 <strong>{ledger.remind_count}</strong> 次（最近：
                  {fmtDateTime(ledger.last_reminded_at)}）
                </div>
                <div>承诺回款日：{ledger.promised_date || "未登记"}</div>
              </div>
            </div>

            {/* 2. 状态标记编辑区 + 多渠道话术预览 */}
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="space-y-2.5 rounded-xl border p-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-foreground">
                    状态标记与风险池调整（PATCH /flags）
                  </span>
                  <Button
                    size="xs"
                    disabled={updateFlags.isPending}
                    onClick={() => void handleSaveFlags()}
                  >
                    <Save className="size-3" />
                    {updateFlags.isPending ? "保存中…" : "保存标记"}
                  </Button>
                </div>

                <div className="grid gap-2.5 sm:grid-cols-2">
                  <div className="flex items-center justify-between rounded-lg border px-2.5 py-1.5">
                    <span>质保金标记</span>
                    <Switch
                      size="sm"
                      checked={isWarranty}
                      onCheckedChange={setIsWarranty}
                    />
                  </div>
                  <div className="flex items-center justify-between rounded-lg border px-2.5 py-1.5">
                    <span>争议款标记</span>
                    <Switch
                      size="sm"
                      checked={isDisputed}
                      onCheckedChange={setIsDisputed}
                    />
                  </div>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">风险池分类</span>
                    <select
                      className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                      value={riskPool}
                      onChange={(e) => setRiskPool(e.target.value)}
                    >
                      {Object.entries(RISK_POOL_LABELS).map(([k, label]) => (
                        <option key={k} value={k}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">承诺回款日</span>
                    <Input
                      type="date"
                      className="h-8 text-xs"
                      value={flagPromisedDate}
                      onChange={(e) => setFlagPromisedDate(e.target.value)}
                    />
                  </label>
                  <label className="space-y-1 sm:col-span-2">
                    <span className="text-muted-foreground">
                      指派跟进人 ID（可选）
                    </span>
                    <Input
                      className="h-8 text-xs font-mono"
                      placeholder="输入负责人账号或 ID"
                      value={assigneeUserId}
                      onChange={(e) => setAssigneeUserId(e.target.value)}
                    />
                  </label>
                  <label className="space-y-1 sm:col-span-2">
                    <span className="text-muted-foreground">
                      变更留痕备注（填写时自动写入跟进历史）
                    </span>
                    <Input
                      className="h-8 text-xs"
                      placeholder="如：核实为 5% 质保金，调整风险标记"
                      value={flagNote}
                      onChange={(e) => setFlagNote(e.target.value)}
                    />
                  </label>
                </div>
              </div>

              <div className="space-y-2.5 rounded-xl border p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">
                    多渠道标准化催收话术预览
                  </span>
                  <div className="flex items-center gap-1">
                    {(
                      [
                        { key: "dingtalk", label: "钉钉" },
                        { key: "email", label: "邮件" },
                        { key: "wechat", label: "微信" },
                      ] as const
                    ).map((ch) => (
                      <Button
                        key={ch.key}
                        size="xs"
                        variant={channel === ch.key ? "default" : "outline"}
                        onClick={() => setChannel(ch.key)}
                      >
                        {ch.label}
                      </Button>
                    ))}
                    <Button
                      size="xs"
                      variant="secondary"
                      disabled={!activeTemplate}
                      onClick={() => void handleCopyTemplate()}
                    >
                      {copied ? (
                        <Check className="size-3 text-emerald-600" />
                      ) : (
                        <Copy className="size-3" />
                      )}
                      {copied ? "已复制" : "复制"}
                    </Button>
                  </div>
                </div>

                {templateQuery.isLoading ? (
                  <Skeleton className="h-40 w-full" />
                ) : activeTemplate ? (
                  <div className="space-y-1.5 rounded-lg bg-muted/40 p-2.5">
                    <div className="font-medium text-foreground">
                      {activeTemplate.title}
                    </div>
                    <pre className="max-h-44 overflow-auto whitespace-pre-wrap font-sans text-xs leading-relaxed text-muted-foreground">
                      {activeTemplate.content}
                    </pre>
                  </div>
                ) : null}
              </div>
            </div>

            {/* 3. 新增催收跟进表单 */}
            <div className="space-y-2.5 rounded-xl border border-primary/25 bg-primary/5 p-3">
              <div className="font-semibold text-foreground">
                新增催收跟进记录（POST /actions）
              </div>
              <div className="flex flex-wrap items-end gap-2.5">
                <label className="space-y-1">
                  <span className="text-muted-foreground">跟进动作</span>
                  <select
                    className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                    value={actionType}
                    onChange={(e) =>
                      setActionType(e.target.value as ActionType)
                    }
                  >
                    <option value="remind">发起催收 (remind，次数+1)</option>
                    <option value="promise">登记承诺回款 (promise)</option>
                    <option value="dispute">争议项沟通 (dispute)</option>
                    <option value="note">常规跟进备忘 (note)</option>
                    <option value="escalate">升级领导督办 (escalate)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">
                    承诺回款日（可选）
                  </span>
                  <Input
                    type="date"
                    className="h-8 w-36 text-xs"
                    value={actionPromisedDate}
                    onChange={(e) => setActionPromisedDate(e.target.value)}
                  />
                </label>
                <div className="min-w-[240px] flex-1 space-y-1">
                  <span className="text-muted-foreground">跟进详情备注</span>
                  <Textarea
                    className="min-h-8 text-xs"
                    rows={2}
                    placeholder="记录客户反馈、财务排款进度或下一步计划…"
                    value={actionNote}
                    onChange={(e) => setActionNote(e.target.value)}
                  />
                </div>
                <Button
                  size="sm"
                  disabled={createAction.isPending}
                  onClick={() => void handleSubmitAction()}
                >
                  <Send className="size-3.5" />
                  {createAction.isPending ? "提交中…" : "提交跟进"}
                </Button>
              </div>
            </div>

            {/* 4. 历史催收跟进记录 */}
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 font-semibold text-foreground">
                <History className="size-4 text-primary" />
                历史催收跟进记录 ({actions.length})
              </div>
              {actions.length === 0 ? (
                <div className="rounded-lg border border-dashed px-3 py-5 text-center text-muted-foreground">
                  暂无历史催收跟进记录，请在上方提交首条催收或备注。
                </div>
              ) : (
                <div className="divide-y rounded-lg border">
                  {actions.map((a) => (
                    <div
                      key={a.id}
                      className="flex flex-wrap items-start justify-between gap-2 p-2.5"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <StatusToneBadge
                            tone={
                              a.action_type === "remind"
                                ? "info"
                                : a.action_type === "escalate" ||
                                    a.action_type === "dispute"
                                  ? "warning"
                                  : "success"
                            }
                          >
                            {ACTION_TYPE_LABELS[a.action_type] ?? a.action_type}
                          </StatusToneBadge>
                          <span className="font-medium text-foreground">
                            {a.operator_name || a.operator_id || "系统"}
                          </span>
                          {a.promised_date && (
                            <Badge variant="outline" className="font-mono text-[10px]">
                              承诺日：{a.promised_date}
                            </Badge>
                          )}
                        </div>
                        <p className="text-muted-foreground">
                          {a.note || "（无备注）"}
                        </p>
                      </div>
                      <span className="whitespace-nowrap font-mono text-[11px] text-muted-foreground">
                        {fmtDateTime(a.created_at)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        ) : null}
      </div>

      <DialogFooter className="shrink-0">
        <Button variant="outline" onClick={onClose}>
          关闭
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
