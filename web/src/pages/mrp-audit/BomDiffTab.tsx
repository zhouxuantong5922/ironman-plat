import { useState } from "react";
import {
  fmtAuditDateTime,
  type MrpAuditIssue,
  useMrpAuditIssuesQuery,
} from "../../api/mrp-audit";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { BomDiffDrawer } from "./BomDiffDrawer";
import {
  AckStatusBadge,
  PaginationBar,
  SeverityBadge,
  TableShell,
  asArray,
  asRecord,
  numVal,
  strVal,
  type AckDialogState,
  type DetailRecord,
} from "./shared";

export function BomDiffTab({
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
  const [drawerIssue, setDrawerIssue] = useState<MrpAuditIssue | null>(null);
  const params = {
    run_id: runId || undefined,
    rule_code: "BOM_DIFF",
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
          "母件编码 / 名称",
          "版本变化",
          "变更时间",
          "子件增删改计数",
          "受影响下游在制单据",
          "异常等级",
          "处置状态",
          "操作",
        ]}
        colSpan={8}
        loading={query.isLoading}
        empty={issues.length === 0}
      >
        {issues.map((issue) => {
          const detail = asRecord(issue.detail);
          const counts = asRecord(detail.counts);
          const downstream = asArray<DetailRecord>(detail.downstream_docs);
          const typeCounter: Record<string, number> = {};
          for (const d of downstream) {
            const label = strVal(d.doc_type_label, strVal(d.doc_type));
            typeCounter[label] = (typeCounter[label] ?? 0) + 1;
          }
          return (
            <tr key={issue.id} className="hover:bg-muted/30">
              <td className="px-2.5 py-2">
                <div className="font-mono font-medium">
                  {issue.materialCode ?? issue.docNo ?? "—"}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {issue.materialName || strVal(detail.parent_name)}
                </div>
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {strVal(detail.old_version)} → {strVal(detail.new_version)}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                {fmtAuditDateTime(
                  typeof detail.new_modified_at === "string"
                    ? detail.new_modified_at
                    : null,
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-1">
                  <Badge variant="outline" className="border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                    +{numVal(counts.added)}
                  </Badge>
                  <Badge variant="outline" className="border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300">
                    -{numVal(counts.removed)}
                  </Badge>
                  <Badge variant="outline" className="border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300">
                    用量 {numVal(counts.dosage_changed)}
                  </Badge>
                  <Badge variant="outline" className="border-sky-500/30 bg-sky-500/10 text-sky-700 dark:text-sky-300">
                    属性 {numVal(counts.attr_changed)}
                  </Badge>
                </div>
              </td>
              <td className="px-2.5 py-2">
                {downstream.length === 0 ? (
                  <span className="text-[11px] text-muted-foreground">无（仅留痕）</span>
                ) : (
                  <div className="flex flex-wrap items-center gap-1">
                    <Badge
                      variant="outline"
                      className="border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300"
                    >
                      命中 {downstream.length} 条
                    </Badge>
                    {Object.entries(typeCounter).map(([label, count]) => (
                      <Badge key={label} variant="outline" className="font-normal">
                        {label}×{count}
                      </Badge>
                    ))}
                    <span className="w-full truncate text-[10px] text-muted-foreground" title={downstream.map((d) => strVal(d.doc_no)).join("、")}>
                      {downstream
                        .slice(0, 3)
                        .map((d) => strVal(d.doc_no))
                        .join("、")}
                      {downstream.length > 3 ? ` 等 ${downstream.length} 条` : ""}
                    </span>
                  </div>
                )}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <SeverityBadge severity={issue.severity} />
                <div className="mt-0.5 text-[10px] text-muted-foreground">
                  {strVal(detail.severity_reason)}
                </div>
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <AckStatusBadge status={issue.ackStatus} />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => setDrawerIssue(issue)}
                  >
                    查看 Diff 详情
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => openAck(issue)}
                  >
                    处置
                  </Button>
                </div>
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
      <BomDiffDrawer
        issue={drawerIssue}
        onClose={() => setDrawerIssue(null)}
        onAck={(issue) => {
          setDrawerIssue(null);
          openAck(issue);
        }}
      />
    </div>
  );
}
