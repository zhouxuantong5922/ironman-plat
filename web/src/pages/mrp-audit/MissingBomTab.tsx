import {
  DOC_TYPE_LABELS,
  type MrpAuditIssue,
  useMrpAuditIssuesQuery,
} from "../../api/mrp-audit";
import { Button } from "#components/ui/button";
import {
  AckStatusBadge,
  PaginationBar,
  SeverityBadge,
  TableShell,
  asRecord,
  strVal,
  type AckDialogState,
} from "./shared";

export function MissingBomTab({
  runId,
  ackStatus,
  severity,
  keyword,
  page,
  onPageChange,
  onAck,
}: {
  readonly runId?: string;
  readonly ackStatus: string;
  readonly severity: string;
  readonly keyword: string;
  readonly page: number;
  readonly onPageChange: (page: number) => void;
  readonly onAck: (state: AckDialogState) => void;
}) {
  const params = {
    run_id: runId || undefined,
    rule_code: "MISSING_BOM",
    ack_status: ackStatus || undefined,
    severity: severity || undefined,
    keyword: keyword || undefined,
    page,
    page_size: 20,
  };
  const query = useMrpAuditIssuesQuery(params);
  const issues = query.data?.data ?? [];
  const meta = query.data?.meta;

  const openAck = (issue: MrpAuditIssue) => {
    onAck({
      issue,
      initialStatus:
        issue.ackStatus === "ACKNOWLEDGED"
          ? "ACKNOWLEDGED"
          : issue.ackStatus === "IGNORED_WHITELIST"
            ? "IGNORED_WHITELIST"
            : issue.ackStatus === "RESOLVED"
              ? "OPEN"
              : "ACKNOWLEDGED",
    });
  };

  return (
    <div className="space-y-3">
      <TableShell
        headers={[
          "来源类型",
          "单据号 / 行号",
          "项目号",
          "成品料号 / 名称",
          "数量",
          "计划发货 / 需求日期",
          "业务员 / 部门",
          "判定原因",
          "异常等级",
          "处置状态",
          "操作",
        ]}
        colSpan={11}
        loading={query.isLoading}
        empty={issues.length === 0}
      >
        {issues.map((issue) => {
          const detail = asRecord(issue.detail);
          const qty = issue.qty ?? Number(detail.qty ?? 0);
          return (
            <tr key={issue.id} className="hover:bg-muted/30">
              <td className="whitespace-nowrap px-2.5 py-2">
                {strVal(
                  detail.source_label,
                  DOC_TYPE_LABELS[issue.docType] ?? issue.docType,
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {issue.docNo ?? "—"}
                <span className="ml-1 text-muted-foreground">
                  / {issue.lineNo ?? strVal(detail.line_no, "—")}
                </span>
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {issue.projectCode || "—"}
              </td>
              <td className="px-2.5 py-2">
                <div className="font-mono font-medium">{issue.materialCode || "—"}</div>
                <div className="text-[11px] text-muted-foreground">
                  {issue.materialName || strVal(detail.material_name, "—")}
                </div>
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono">
                {Number.isFinite(qty) ? qty : "—"}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                {strVal(detail.plan_date)}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <div>{issue.ownerName || "—"}</div>
                <div className="text-[11px] text-muted-foreground">
                  {strVal(detail.department)}
                </div>
              </td>
              <td className="max-w-[220px] px-2.5 py-2 text-[11px] text-muted-foreground">
                {strVal(detail.severity_reason)}
                {detail.bom_version ? `（当前版本 v${String(detail.bom_version)}）` : ""}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <SeverityBadge severity={issue.severity} />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <AckStatusBadge status={issue.ackStatus} />
                {issue.ackNote && (
                  <div className="mt-0.5 max-w-[160px] truncate text-[10px] text-muted-foreground" title={issue.ackNote}>
                    {issue.ackNote}
                  </div>
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <Button size="xs" variant="outline" onClick={() => openAck(issue)}>
                  处置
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
