import {
  fmtAuditDateTime,
  fmtAuditDuration,
  useMrpAuditRunsQuery,
} from "../../api/mrp-audit";
import { Button } from "#components/ui/button";
import {
  NotifyStatusBadge,
  PaginationBar,
  RunStatusBadge,
  TableShell,
  asRecord,
  numVal,
} from "./shared";

export function RunsTab({
  page,
  onPageChange,
  onPreviewEmail,
}: {
  readonly page: number;
  readonly onPageChange: (page: number) => void;
  readonly onPreviewEmail: (runId: string) => void;
}) {
  const query = useMrpAuditRunsQuery(page, 20);
  const runs = query.data?.data ?? [];
  const meta = query.data?.meta;

  return (
    <div className="space-y-3">
      <TableShell
        headers={[
          "批次号",
          "触发方式",
          "状态",
          "开始时间",
          "耗时",
          "异常汇总",
          "通知状态",
          "通知 / 错误详情",
          "操作",
        ]}
        colSpan={9}
        loading={query.isLoading}
        empty={runs.length === 0}
      >
        {runs.map((run) => {
          const summary = asRecord(run.summary);
          const totals = asRecord(summary.totals);
          const missing = asRecord(summary.missing_bom);
          const mismatch = asRecord(summary.code_mismatch);
          const bomDiff = asRecord(summary.bom_diff);
          const firstLog = run.notifyLogs[0];
          const notifyStatus = run.notifyStatus ?? firstLog?.status ?? null;
          const total = numVal(totals.total);
          const critical = numVal(totals.critical);
          return (
            <tr key={run.id} className="hover:bg-muted/30">
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {run.runNo}
                {run.triggerType === "SCHEDULED" && (
                  <span className="ml-1.5 text-[10px] text-muted-foreground">定时</span>
                )}
                {run.triggerType === "MANUAL" && (
                  <span className="ml-1.5 text-[10px] text-muted-foreground">手动</span>
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                {run.triggerType === "SCHEDULED"
                  ? "定时任务"
                  : run.triggerType === "MANUAL"
                    ? "手动触发"
                    : run.triggerType}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <RunStatusBadge status={run.status} />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                {fmtAuditDateTime(run.startedAt)}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {fmtAuditDuration(run.durationMs)}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-1 text-[11px]">
                  <span>总 {total}</span>
                  <span className="text-red-600 dark:text-red-400">高危 {critical}</span>
                  <span className="text-muted-foreground">
                    无BOM {numVal(missing.count)}
                  </span>
                  <span className="text-muted-foreground">
                    错位 {numVal(mismatch.count)}
                  </span>
                  <span className="text-muted-foreground">
                    BOM {numVal(bomDiff.count)}
                  </span>
                </div>
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <NotifyStatusBadge status={notifyStatus} />
              </td>
              <td className="max-w-[260px] px-2.5 py-2 text-[11px] text-muted-foreground">
                {run.errorMessage ? (
                  <div className="text-red-600 dark:text-red-400" title={run.errorMessage}>
                    {run.errorMessage}
                  </div>
                ) : firstLog ? (
                  <div className="space-y-0.5">
                    <div className="truncate" title={firstLog.subject ?? ""}>
                      {firstLog.subject || "—"}
                    </div>
                    <div className="truncate" title={firstLog.recipients ?? ""}>
                      收件人：{firstLog.recipients || "未配置"}
                      {firstLog.issueCount ? ` ｜ ${firstLog.issueCount} 项告警` : ""}
                    </div>
                    {firstLog.errorMessage && (
                      <div className="truncate text-red-600 dark:text-red-400" title={firstLog.errorMessage}>
                        {firstLog.errorMessage}
                      </div>
                    )}
                    {firstLog.sentAt && <div>发送：{fmtAuditDateTime(firstLog.sentAt)}</div>}
                  </div>
                ) : (
                  "—"
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => onPreviewEmail(run.id)}
                >
                  预览邮件
                </Button>
              </td>
            </tr>
          );
        })}
      </TableShell>
      {meta && meta.total > 0 && (
        <PaginationBar
          page={meta.page}
          totalPages={meta.totalPages}
          total={meta.total}
          onPageChange={onPageChange}
        />
      )}
    </div>
  );
}
