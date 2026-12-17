import { useMrpAuditEmailPreviewQuery } from "../../api/mrp-audit";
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

export function EmailPreviewDialog({
  runId,
  onClose,
}: {
  readonly runId: string | null;
  readonly onClose: () => void;
}) {
  const query = useMrpAuditEmailPreviewQuery(runId);
  const preview = query.data;

  return (
    <Dialog
      open={Boolean(runId)}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {runId && (
        <DialogContent className="flex max-h-[92vh] w-[94vw] flex-col gap-3 overflow-hidden sm:max-w-4xl">
          <DialogHeader className="shrink-0">
            <DialogTitle>告警邮件预览</DialogTitle>
            <DialogDescription>
              开启自动发送前确认 HTML 版式；当前仅预览，不会真实发送邮件。
            </DialogDescription>
          </DialogHeader>

          {query.isLoading ? (
            <div className="py-10 text-center text-xs text-muted-foreground">正在渲染邮件预览…</div>
          ) : query.isError ? (
            <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-xs text-destructive">
              {query.error instanceof Error ? query.error.message : "邮件预览加载失败"}
            </div>
          ) : preview ? (
            <div className="min-h-0 flex-1 space-y-2.5 overflow-auto pr-1 text-xs">
              <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/40 px-3 py-2">
                <span className="font-semibold">主题：</span>
                <span>{preview.subject}</span>
                <Badge variant="outline">告警 {preview.issueCount} 项</Badge>
                <Badge
                  variant="outline"
                  className={
                    preview.emailEnabled
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                      : "border-border bg-muted text-muted-foreground"
                  }
                >
                  {preview.emailEnabled ? "邮件自动发送：已启用" : "邮件自动发送：未启用"}
                </Badge>
              </div>
              {!preview.emailEnabled && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-300">
                  当前 <code>MRP_AUDIT_EMAIL_ENABLED=false</code>，巡检结束后仅记录
                  SKIPPED_DISABLED 日志；配置 SMTP 并将开关设为 true 后将按下方版式自动发送。
                </div>
              )}
              <div className="text-[11px] text-muted-foreground">
                收件人（按规则分组）：
                {preview.recipients.length > 0
                  ? preview.recipients.join(", ")
                  : "未配置任何收件人（MRP_AUDIT_RECIPIENTS_* 为空）"}
                {Object.entries(preview.recipientGroups).map(([group, list]) => (
                  <span key={group} className="ml-2">
                    {group}: {list.length ? list.join("/") : "—"}
                  </span>
                ))}
              </div>
              <iframe
                title="MRP 告警邮件 HTML 预览"
                sandbox=""
                srcDoc={preview.html}
                className="h-[62vh] w-full rounded-lg border bg-white"
              />
            </div>
          ) : null}

          <DialogFooter className="shrink-0">
            <Button onClick={onClose}>关闭预览</Button>
          </DialogFooter>
        </DialogContent>
      )}
    </Dialog>
  );
}
