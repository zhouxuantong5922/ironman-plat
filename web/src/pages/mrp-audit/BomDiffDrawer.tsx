import {
  type MrpAuditIssue,
  fmtAuditDateTime,
} from "../../api/mrp-audit";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "#components/ui/sheet";
import {
  asArray,
  asRecord,
  numVal,
  strVal,
  type DetailRecord,
} from "./shared";

const CHANGE_META: Record<
  string,
  { label: string; rowClass: string; badgeClass: string }
> = {
  ADDED: {
    label: "新增子件",
    rowClass: "bg-emerald-500/10",
    badgeClass: "border-emerald-500/30 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  },
  REMOVED: {
    label: "删除子件",
    rowClass: "bg-red-500/10",
    badgeClass: "border-red-500/30 bg-red-500/15 text-red-700 dark:text-red-300",
  },
  DOSAGE_CHANGED: {
    label: "用量变更",
    rowClass: "bg-amber-500/10",
    badgeClass: "border-amber-500/30 bg-amber-500/15 text-amber-700 dark:text-amber-300",
  },
  ATTR_CHANGED: {
    label: "属性/损耗变更",
    rowClass: "bg-sky-500/10",
    badgeClass: "border-sky-500/30 bg-sky-500/15 text-sky-700 dark:text-sky-300",
  },
};

function fmtValue(value: unknown, fallback = "—"): string {
  if (value === null || value === undefined || value === "") return fallback;
  if (typeof value === "boolean") return value ? "是" : "否";
  return String(value);
}

function DiffCell({
  oldValue,
  newValue,
  changed,
}: {
  readonly oldValue: unknown;
  readonly newValue: unknown;
  readonly changed: boolean;
}) {
  if (!changed) {
    return <span className="font-mono">{fmtValue(newValue ?? oldValue)}</span>;
  }
  return (
    <span className="inline-flex items-center gap-1 font-mono">
      <span className="text-muted-foreground line-through">
        {fmtValue(oldValue)}
      </span>
      <span className="text-muted-foreground">→</span>
      <span className="font-semibold text-foreground">{fmtValue(newValue)}</span>
    </span>
  );
}

export function BomDiffDrawer({
  issue,
  onClose,
  onAck,
}: {
  readonly issue: MrpAuditIssue | null;
  readonly onClose: () => void;
  readonly onAck?: (issue: MrpAuditIssue) => void;
}) {
  const detail = issue ? asRecord(issue.detail) : {};
  const diffs = asArray<DetailRecord>(detail.diffs);
  const downstream = asArray<DetailRecord>(detail.downstream_docs);
  const counts = asRecord(detail.counts);

  return (
    <Sheet
      open={Boolean(issue)}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {issue && (
        <SheetContent
          side="right"
          className="flex w-[94vw] flex-col gap-0 overflow-y-auto p-0 sm:max-w-3xl"
        >
          <SheetHeader className="border-b p-4">
            <SheetTitle className="flex flex-wrap items-center gap-2">
              BOM 变更 Diff 详情
              <Badge variant="outline" className="font-mono">
                {issue.materialCode ?? issue.docNo}
              </Badge>
            </SheetTitle>
            <SheetDescription>
              {issue.materialName || strVal(detail.parent_name)} ｜ 版本{" "}
              {strVal(detail.old_version)} → {strVal(detail.new_version)} ｜ 变更时间{" "}
              {fmtAuditDateTime(
                typeof detail.new_modified_at === "string"
                  ? detail.new_modified_at
                  : null,
              )}
            </SheetDescription>
          </SheetHeader>

          <div className="space-y-4 p-4 text-xs">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-2.5">
                <div className="text-muted-foreground">新增子件</div>
                <div className="mt-1 text-lg font-semibold text-emerald-600 dark:text-emerald-400">
                  +{numVal(counts.added)}
                </div>
              </div>
              <div className="rounded-lg border border-red-500/25 bg-red-500/5 p-2.5">
                <div className="text-muted-foreground">删除子件</div>
                <div className="mt-1 text-lg font-semibold text-red-600 dark:text-red-400">
                  -{numVal(counts.removed)}
                </div>
              </div>
              <div className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-2.5">
                <div className="text-muted-foreground">用量变更</div>
                <div className="mt-1 text-lg font-semibold text-amber-600 dark:text-amber-400">
                  {numVal(counts.dosage_changed)}
                </div>
              </div>
              <div className="rounded-lg border border-sky-500/25 bg-sky-500/5 p-2.5">
                <div className="text-muted-foreground">属性变更</div>
                <div className="mt-1 text-lg font-semibold text-sky-600 dark:text-sky-400">
                  {numVal(counts.attr_changed)}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">子件级变更明细（红绿对比）</h3>
                <span className="text-[11px] text-muted-foreground">
                  旧哈希 {strVal(detail.old_hash).slice(0, 12)}… → 新哈希{" "}
                  {strVal(detail.new_hash).slice(0, 12)}…
                </span>
              </div>
              <div className="overflow-auto rounded-lg border">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead className="border-b bg-muted text-muted-foreground">
                    <tr>
                      <th className="px-2.5 py-2">变更类型</th>
                      <th className="px-2.5 py-2">子件编码 / 名称</th>
                      <th className="px-2.5 py-2">用量</th>
                      <th className="px-2.5 py-2">损耗率</th>
                      <th className="px-2.5 py-2">虚拟件</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {diffs.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                          无子件差异
                        </td>
                      </tr>
                    ) : (
                      diffs.map((d, idx) => {
                        const type = strVal(d.change_type, "ATTR_CHANGED");
                        const meta = CHANGE_META[type] ?? CHANGE_META.ATTR_CHANGED;
                        return (
                          <tr key={`${type}-${strVal(d.child_code)}-${idx}`} className={meta.rowClass}>
                            <td className="whitespace-nowrap px-2.5 py-2">
                              <Badge variant="outline" className={meta.badgeClass}>
                                {meta.label}
                              </Badge>
                            </td>
                            <td className="px-2.5 py-2">
                              <div className="font-mono font-medium">
                                {strVal(d.child_code)}
                              </div>
                              <div className="text-[11px] text-muted-foreground">
                                {strVal(d.child_name)}
                              </div>
                            </td>
                            <td className="whitespace-nowrap px-2.5 py-2">
                              <DiffCell
                                oldValue={d.old_dosage}
                                newValue={d.new_dosage}
                                changed={type === "DOSAGE_CHANGED" || type === "ADDED" || type === "REMOVED"}
                              />
                            </td>
                            <td className="whitespace-nowrap px-2.5 py-2">
                              <DiffCell
                                oldValue={d.old_scrap_rate}
                                newValue={d.new_scrap_rate}
                                changed={type === "ATTR_CHANGED" || type === "ADDED" || type === "REMOVED"}
                              />
                            </td>
                            <td className="whitespace-nowrap px-2.5 py-2">
                              <DiffCell
                                oldValue={d.old_is_virtual}
                                newValue={d.new_is_virtual}
                                changed={type === "ATTR_CHANGED" || type === "ADDED" || type === "REMOVED"}
                              />
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">
                  受影响的未关闭下游在制单据
                  <span
                    className={`ml-2 ${
                      downstream.length > 0
                        ? "text-red-600 dark:text-red-400"
                        : "text-emerald-600 dark:text-emerald-400"
                    }`}
                  >
                    {downstream.length > 0
                      ? `${downstream.length} 条命中（高危）`
                      : "0 条（仅设计阶段留痕）"}
                  </span>
                </h3>
                {onAck && (
                  <Button size="xs" variant="outline" onClick={() => onAck(issue)}>
                    处置此变更
                  </Button>
                )}
              </div>
              {downstream.length === 0 ? (
                <div className="rounded-lg border border-dashed p-4 text-center text-muted-foreground">
                  下游暂无未关闭的请购单 / 采购订单 / 生产订单 / 委外订单，本次变更仅作为 INFO 留痕。
                </div>
              ) : (
                <div className="overflow-auto rounded-lg border">
                  <table className="w-full min-w-[680px] text-left text-xs">
                    <thead className="border-b bg-muted text-muted-foreground">
                      <tr>
                        <th className="px-2.5 py-2">单据类型</th>
                        <th className="px-2.5 py-2">单据号 / 行号</th>
                        <th className="px-2.5 py-2">物料编码 / 名称</th>
                        <th className="px-2.5 py-2">项目号</th>
                        <th className="px-2.5 py-2 text-right">数量</th>
                        <th className="px-2.5 py-2">状态</th>
                        <th className="px-2.5 py-2">命中方式</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {downstream.map((d, idx) => (
                        <tr key={`${strVal(d.doc_no)}-${strVal(d.line_no)}-${idx}`}>
                          <td className="whitespace-nowrap px-2.5 py-2">
                            <Badge variant="outline" className="border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300">
                              {strVal(d.doc_type_label, strVal(d.doc_type))}
                            </Badge>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                            {strVal(d.doc_no)}
                            <span className="ml-1 text-muted-foreground">
                              / {strVal(d.line_no)}
                            </span>
                          </td>
                          <td className="px-2.5 py-2">
                            <div className="font-mono">{strVal(d.material_code)}</div>
                            <div className="text-[11px] text-muted-foreground">
                              {strVal(d.material_name)}
                            </div>
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2 font-mono">
                            {strVal(d.project_code)}
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono">
                            {fmtValue(d.qty, "0")}
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2">
                            {strVal(d.status)}
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                            {strVal(d.match_reason)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="rounded-lg bg-muted/50 p-3 text-[11px] leading-relaxed text-muted-foreground">
              <div>母件名称：{strVal(detail.parent_name)}</div>
              <div>旧版本修改时间：{fmtAuditDateTime(typeof detail.old_modified_at === "string" ? detail.old_modified_at : null)}</div>
              <div>判定原因：{strVal(detail.severity_reason)}</div>
            </div>
          </div>
        </SheetContent>
      )}
    </Sheet>
  );
}
