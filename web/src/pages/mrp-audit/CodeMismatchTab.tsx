import {
  type MrpAuditIssue,
  useMrpAuditIssuesQuery,
} from "../../api/mrp-audit";
import { Button } from "#components/ui/button";
import {
  AckStatusBadge,
  PaginationBar,
  SeverityBadge,
  TableShell,
  asArray,
  asRecord,
  strVal,
  type AckDialogState,
  type DetailRecord,
} from "./shared";

function HighlightedCode({
  code,
  diffs,
  side,
}: {
  readonly code: string;
  readonly diffs: readonly DetailRecord[];
  readonly side: "so" | "material";
}) {
  const diffIndices = new Set<number>();
  for (const d of diffs) {
    const idx = side === "so" ? d.soIndex : d.materialIndex;
    if (typeof idx === "number") diffIndices.add(idx);
  }
  const chars = Array.from(code);
  return (
    <span className="font-mono text-xs tracking-tight">
      {chars.map((ch, idx) => {
        const changed = diffIndices.has(idx);
        const op = diffs.find((d) =>
          side === "so" ? d.soIndex === idx : d.materialIndex === idx,
        )?.op;
        const isDelete = side === "so" && op === "delete";
        const isInsert = side === "material" && op === "insert";
        return (
          <span
            key={`${idx}-${ch}`}
            className={
              changed
                ? `rounded px-0.5 font-bold ${
                    isDelete || isInsert
                      ? "bg-red-500/25 text-red-700 dark:text-red-300"
                      : "bg-red-500/20 text-red-700 ring-1 ring-red-500/40 dark:text-red-300"
                  }`
                : ""
            }
          >
            {ch}
          </span>
        );
      })}
    </span>
  );
}

export function CodeMismatchTab({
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
    rule_code: "CODE_MISMATCH",
    ack_status: ackStatus || undefined,
    severity: severity || undefined,
    keyword: keyword || undefined,
    page,
    page_size: 20,
  };
  const query = useMrpAuditIssuesQuery(params);
  const issues = query.data?.data ?? [];
  const meta = query.data?.meta;

  const openAck = (
    issue: MrpAuditIssue,
    initialStatus: "ACKNOWLEDGED" | "IGNORED_WHITELIST" | "OPEN",
  ) => onAck({ issue, initialStatus });

  return (
    <div className="space-y-3">
      <TableShell
        headers={[
          "销售订单号",
          "商品编码（成品料号）",
          "编辑距离",
          "客户",
          "制单人",
          "项目号",
          "异常等级",
          "处置状态",
          "快捷操作",
        ]}
        colSpan={9}
        loading={query.isLoading}
        empty={issues.length === 0}
      >
        {issues.map((issue) => {
          const detail = asRecord(issue.detail);
          const diffs = asArray<DetailRecord>(detail.char_diffs);
          const soCode = strVal(detail.so_code, issue.docNo ?? "—");
          const materialCode = strVal(
            detail.material_code,
            issue.materialCode ?? "—",
          );
          return (
            <tr key={issue.id} className="hover:bg-muted/30">
              <td className="whitespace-nowrap px-2.5 py-2">
                <HighlightedCode code={soCode} diffs={diffs} side="so" />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <HighlightedCode code={materialCode} diffs={diffs} side="material" />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 text-center">
                <span
                  className={`inline-flex min-w-7 justify-center rounded-full px-2 py-0.5 font-mono font-semibold ${
                    issue.severity === "CRITICAL"
                      ? "bg-red-500/15 text-red-700 dark:text-red-300"
                      : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                  }`}
                >
                  {strVal(detail.edit_distance)}
                </span>
              </td>
              <td className="max-w-[180px] truncate px-2.5 py-2" title={strVal(detail.customer, "")}>
                {strVal(detail.customer)}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                {strVal(detail.creator, issue.ownerName ?? "—")}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                {strVal(detail.project_code, issue.projectCode ?? "—")}
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <SeverityBadge severity={issue.severity} />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <AckStatusBadge status={issue.ackStatus} />
              </td>
              <td className="whitespace-nowrap px-2.5 py-2">
                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => openAck(issue, "ACKNOWLEDGED")}
                  >
                    标记已确认
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => openAck(issue, "IGNORED_WHITELIST")}
                  >
                    白名单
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
    </div>
  );
}
