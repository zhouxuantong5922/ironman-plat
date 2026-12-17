import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import {
  ACK_STATUS_LABELS,
  type MrpAuditAckStatus,
  type MrpAuditIssue,
  type MrpAuditSeverity,
  useAckMrpAuditIssueMutation,
} from "../../api/mrp-audit";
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
import { Textarea } from "#components/ui/textarea";

export type DetailRecord = Record<string, unknown>;

export function asRecord(value: unknown): DetailRecord {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as DetailRecord;
  }
  return {};
}

export function asArray<T = DetailRecord>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

export function strVal(value: unknown, fallback = "—"): string {
  if (value === null || value === undefined || value === "") return fallback;
  return String(value);
}

export function numVal(value: unknown, fallback = 0): number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

const SEVERITY_CLASS: Record<string, string> = {
  CRITICAL:
    "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-400",
  WARNING:
    "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  INFO: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-400",
};

const SEVERITY_LABEL: Record<string, string> = {
  CRITICAL: "高危",
  WARNING: "警告",
  INFO: "提示",
};

export function SeverityBadge({ severity }: { readonly severity: MrpAuditSeverity | string }) {
  return (
    <Badge
      variant="outline"
      className={`font-medium ${SEVERITY_CLASS[severity] ?? ""}`}
    >
      {SEVERITY_LABEL[severity] ?? severity}
    </Badge>
  );
}

const ACK_CLASS: Record<string, string> = {
  OPEN: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-400",
  ACKNOWLEDGED:
    "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  IGNORED_WHITELIST: "border-border bg-muted text-muted-foreground",
  RESOLVED:
    "border-slate-400/30 bg-slate-500/10 text-slate-700 dark:text-slate-300",
};

export function AckStatusBadge({ status }: { readonly status: MrpAuditAckStatus | string }) {
  return (
    <Badge variant="outline" className={`font-medium ${ACK_CLASS[status] ?? ""}`}>
      {ACK_STATUS_LABELS[status] ?? status}
    </Badge>
  );
}

const RUN_STATUS_CLASS: Record<string, string> = {
  SUCCESS: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  PARTIAL_FAILED:
    "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400",
  FAILED: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-400",
  RUNNING: "border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-400",
};

const RUN_STATUS_LABEL: Record<string, string> = {
  SUCCESS: "成功",
  PARTIAL_FAILED: "部分失败",
  FAILED: "失败",
  RUNNING: "运行中",
};

export function RunStatusBadge({ status }: { readonly status: string }) {
  return (
    <Badge variant="outline" className={`font-medium ${RUN_STATUS_CLASS[status] ?? ""}`}>
      {RUN_STATUS_LABEL[status] ?? status}
    </Badge>
  );
}

const NOTIFY_CLASS: Record<string, string> = {
  SENT: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  FAILED: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-400",
  SKIPPED_DISABLED: "border-border bg-muted text-muted-foreground",
};

const NOTIFY_LABEL: Record<string, string> = {
  SENT: "已发送",
  FAILED: "发送失败",
  SKIPPED_DISABLED: "未启用(跳过)",
};

export function NotifyStatusBadge({ status }: { readonly status: string | null }) {
  if (!status) {
    return <span className="text-xs text-muted-foreground">—</span>;
  }
  return (
    <Badge variant="outline" className={`font-medium ${NOTIFY_CLASS[status] ?? ""}`}>
      {NOTIFY_LABEL[status] ?? status}
    </Badge>
  );
}

export function TableShell({
  children,
  headers,
  colSpan,
  loading,
  empty,
}: {
  readonly children: ReactNode;
  readonly headers: readonly string[];
  readonly colSpan: number;
  readonly loading?: boolean;
  readonly empty?: boolean;
}) {
  return (
    <div className="overflow-auto rounded-lg border">
      <table className="w-full min-w-[900px] text-left text-xs">
        <thead className="border-b bg-muted text-muted-foreground">
          <tr>
            {headers.map((h) => (
              <th key={h} className="whitespace-nowrap px-2.5 py-2 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {loading ? (
            <tr>
              <td colSpan={colSpan} className="px-3 py-8 text-center text-muted-foreground">
                正在加载…
              </td>
            </tr>
          ) : empty ? (
            <tr>
              <td colSpan={colSpan} className="px-3 py-8 text-center text-muted-foreground">
                当前筛选条件下暂无异常记录
              </td>
            </tr>
          ) : (
            children
          )}
        </tbody>
      </table>
    </div>
  );
}

export function PaginationBar({
  page,
  totalPages,
  total,
  onPageChange,
}: {
  readonly page: number;
  readonly totalPages: number;
  readonly total: number;
  readonly onPageChange: (page: number) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
      <span>
        共 <strong className="text-foreground">{total}</strong> 条，第 {page} / {totalPages} 页
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          size="xs"
          variant="outline"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          上一页
        </Button>
        <Button
          size="xs"
          variant="outline"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
        >
          下一页
        </Button>
      </div>
    </div>
  );
}

export interface AckDialogState {
  readonly issue: MrpAuditIssue;
  readonly initialStatus: "ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN";
}

export function AckIssueDialog({
  state,
  onClose,
  onDone,
}: {
  readonly state: AckDialogState | null;
  readonly onClose: () => void;
  readonly onDone?: (status: string) => void;
}) {
  const mutation = useAckMrpAuditIssueMutation();
  const [status, setStatus] = useState<"ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN">(
    "ACKNOWLEDGED",
  );
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (state) {
      setStatus(state.initialStatus);
      setNote(state.issue.ackNote ?? "");
      setError(null);
    }
  }, [state]);

  const handleSubmit = async () => {
    if (!state) return;
    setError(null);
    try {
      const updated = await mutation.mutateAsync({
        issueId: state.issue.id,
        ackStatus: status,
        ackNote: note.trim() || null,
      });
      onDone?.(updated.ackStatus);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "处置提交失败");
    }
  };

  return (
    <Dialog
      open={Boolean(state)}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {state && (
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>处置异常记录</DialogTitle>
            <DialogDescription>
              {state.issue.title}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <div className="space-y-1.5">
              <label className="font-medium text-foreground" htmlFor="ack-status-select">
                处置状态
              </label>
              <select
                id="ack-status-select"
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                value={status}
                onChange={(e) =>
                  setStatus(
                    e.target.value as "ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN",
                  )
                }
              >
                <option value="ACKNOWLEDGED">已确认（ACKNOWLEDGED）</option>
                <option value="IGNORED_WHITELIST">
                  加入白名单忽略（IGNORED_WHITELIST，后续批次不重复告警）
                </option>
                <option value="OPEN">重新打开（OPEN）</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <label className="font-medium text-foreground" htmlFor="ack-note-input">
                处理说明
              </label>
              <Textarea
                id="ack-note-input"
                value={note}
                maxLength={500}
                placeholder="例如：已通知工程补建 BOM / 已确认属纯外购物料"
                onChange={(e) => setNote(e.target.value)}
              />
            </div>
            {error && <p className="text-destructive">{error}</p>}
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>
              取消
            </Button>
            <Button
              disabled={mutation.isPending}
              onClick={() => void handleSubmit()}
            >
              {mutation.isPending ? "提交中…" : "确认提交"}
            </Button>
          </DialogFooter>
        </DialogContent>
      )}
    </Dialog>
  );
}
