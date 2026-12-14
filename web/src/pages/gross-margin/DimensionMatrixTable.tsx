import { Inbox } from "lucide-react";
import {
  fmtMoney,
  fmtPct,
  type GmDimBucket,
} from "../../api/gross-margin";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";

export function DimensionMatrixTable({
  rows,
  showQoq = false,
  onSelectKey,
}: {
  readonly rows: readonly GmDimBucket[];
  readonly showQoq?: boolean;
  readonly onSelectKey?: (key: string) => void;
}) {
  if (rows.length === 0) {
    return (
      <Empty className="min-h-40 border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <Inbox />
          </EmptyMedia>
          <EmptyTitle>暂无维度聚合数据</EmptyTitle>
          <EmptyDescription>当前筛选范围内无匹配的订单记录。</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }

  return (
    <div className="overflow-auto rounded-lg border">
      <table className="w-full min-w-[820px] text-left text-xs">
        <thead className="border-b bg-muted text-muted-foreground">
          <tr>
            <th className="px-2.5 py-2">维度</th>
            <th className="px-2.5 py-2 text-right">订单数 / 行数</th>
            <th className="px-2.5 py-2 text-right">合同不含税收入</th>
            <th className="px-2.5 py-2 text-right">已确认不含税收入</th>
            <th className="px-2.5 py-2 text-right">T0 预估毛利</th>
            <th className="px-2.5 py-2 text-right">T1 风险毛利</th>
            <th className="px-2.5 py-2 text-right">T2 实际毛利</th>
            {showQoq && <th className="px-2.5 py-2 text-right">环比变化</th>}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r) => (
            <tr key={r.key} className="hover:bg-muted/30">
              <td className="px-2.5 py-2 font-medium">
                {onSelectKey ? (
                  <button
                    type="button"
                    className="text-left text-primary underline-offset-2 hover:underline"
                    onClick={() => onSelectKey(r.key)}
                  >
                    {r.key}
                  </button>
                ) : (
                  r.key
                )}
              </td>
              <td className="px-2.5 py-2 text-right">
                {r.orderCount} 单 / {r.lineCount} 行
              </td>
              <td className="px-2.5 py-2 text-right font-mono font-medium">
                {fmtMoney(r.orderExclTaxAmt)}
              </td>
              <td className="px-2.5 py-2 text-right font-mono">
                {fmtMoney(r.realizedExclTaxAmt)}
              </td>
              <td className="px-2.5 py-2 text-right font-mono text-primary">
                {fmtPct(r.t0GmPct)}
              </td>
              <td className="px-2.5 py-2 text-right font-mono">
                {fmtPct(r.t1RiskGmPct)}
              </td>
              <td className="px-2.5 py-2 text-right font-mono font-semibold text-emerald-600">
                {fmtPct(r.t2ActualGmPct)}
              </td>
              {showQoq && (
                <td className="px-2.5 py-2 text-right font-mono">
                  {r.qoqDeltaPct === null || r.qoqDeltaPct === undefined ? (
                    "—"
                  ) : (
                    <span
                      className={
                        r.qoqDeltaPct < 0
                          ? "text-destructive"
                          : "text-emerald-600"
                      }
                    >
                      {r.qoqDeltaPct > 0 ? "+" : ""}
                      {r.qoqDeltaPct}%
                    </span>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
