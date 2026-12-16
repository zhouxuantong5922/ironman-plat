import { AlertCircle, RefreshCw } from "lucide-react";
import { useState } from "react";
import { fmtMoney, fmtPct } from "../../api/gross-margin";
import { useMrpDrilldownQuery } from "../../api/mrp";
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
import { Skeleton } from "#components/ui/skeleton";

export function ProjectDrilldownDialog({
  targetKey,
  marginRedlinePct,
  laborOverheadPct,
  onClose,
}: {
  readonly targetKey: string | null;
  readonly marginRedlinePct: number;
  readonly laborOverheadPct: number;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={Boolean(targetKey)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      {targetKey && (
        <ProjectDrilldownBody
          key={targetKey}
          targetKey={targetKey}
          marginRedlinePct={marginRedlinePct}
          laborOverheadPct={laborOverheadPct}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function ProjectDrilldownBody({
  targetKey,
  marginRedlinePct,
  laborOverheadPct,
  onClose,
}: {
  readonly targetKey: string;
  readonly marginRedlinePct: number;
  readonly laborOverheadPct: number;
  readonly onClose: () => void;
}) {
  const [tab, setTab] = useState<"orders" | "bom" | "costs">("orders");
  const query = useMrpDrilldownQuery(
    targetKey,
    marginRedlinePct,
    laborOverheadPct,
  );
  const d = query.data;

  return (
    <DialogContent
      showCloseButton={false}
      className="flex h-[88vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1240px)]"
    >
      <DialogHeader className="shrink-0">
        <DialogTitle className="flex flex-wrap items-center gap-2">
          <span>单项目三阶段毛利钻取：{targetKey}</span>
          {d && <Badge variant="outline">{d.project.projectStatusLabel}</Badge>}
        </DialogTitle>
        <DialogDescription>
          {d
            ? `客户：${d.project.customerName} ｜ 不含税收入 ${fmtMoney(d.project.revenueExTax)} ｜ 阶段1 ${fmtPct(d.project.stage1MarginPct)} → 阶段2风险 ${fmtPct(d.project.stage2RiskMarginPct)} → 阶段3实际 ${fmtPct(d.project.stage3ActualMarginPct)}`
            : "正在加载关联销售订单、BOM 展开与实际成本单据…"}
        </DialogDescription>
      </DialogHeader>

      <div className="flex shrink-0 gap-1.5 border-b pb-2">
        <Button
          size="sm"
          variant={tab === "orders" ? "default" : "ghost"}
          onClick={() => setTab("orders")}
        >
          关联销售订单 ({d?.salesOrders.length ?? 0})
        </Button>
        <Button
          size="sm"
          variant={tab === "bom" ? "default" : "ghost"}
          onClick={() => setTab("bom")}
        >
          BOM 展开行 ({d?.bomLines.length ?? 0})
        </Button>
        <Button
          size="sm"
          variant={tab === "costs" ? "default" : "ghost"}
          onClick={() => setTab("costs")}
        >
          实际领料与委外 ({d?.actualCosts.length ?? 0})
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-auto text-xs">
        {query.isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        ) : query.isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>项目钻取加载失败</AlertTitle>
            <AlertDescription className="flex items-center justify-between gap-2">
              <span>
                {query.error instanceof Error ? query.error.message : "请求异常"}
              </span>
              <Button size="xs" variant="outline" onClick={() => void query.refetch()}>
                <RefreshCw className="size-3" />
                重试
              </Button>
            </AlertDescription>
          </Alert>
        ) : tab === "orders" ? (
          <div className="rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">订单号</th>
                  <th className="px-2.5 py-2">日期</th>
                  <th className="px-2.5 py-2">客户</th>
                  <th className="px-2.5 py-2">物料编码 / 名称</th>
                  <th className="px-2.5 py-2 text-right">数量</th>
                  <th className="px-2.5 py-2 text-right">金额</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(d?.salesOrders ?? []).map((o, idx) => (
                  <tr key={`${o.docCode}-${idx}`}>
                    <td className="px-2.5 py-2 font-mono">{o.docCode}</td>
                    <td className="px-2.5 py-2">{o.docDate?.slice(0, 10) || "—"}</td>
                    <td className="px-2.5 py-2">{o.partnerName || "—"}</td>
                    <td className="px-2.5 py-2">
                      {o.materialCode || "—"} · {o.materialName || "—"}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">{o.qty}</td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {fmtMoney(o.amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : tab === "bom" ? (
          <div className="rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">子件编码</th>
                  <th className="px-2.5 py-2">子件名称</th>
                  <th className="px-2.5 py-2 text-right">BOM 数量</th>
                  <th className="px-2.5 py-2 text-right">基准单价</th>
                  <th className="px-2.5 py-2 text-right">预估成本</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(d?.bomLines ?? []).map((b) => (
                  <tr key={b.materialCode}>
                    <td className="px-2.5 py-2 font-mono">{b.materialCode}</td>
                    <td className="px-2.5 py-2">{b.materialName || "—"}</td>
                    <td className="px-2.5 py-2 text-right font-mono">{b.qty}</td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {fmtMoney(b.unitPrice)}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono font-medium">
                      {fmtMoney(b.estimatedCost)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">单据类型</th>
                  <th className="px-2.5 py-2">单号</th>
                  <th className="px-2.5 py-2">日期</th>
                  <th className="px-2.5 py-2">物料 / 往来</th>
                  <th className="px-2.5 py-2 text-right">数量</th>
                  <th className="px-2.5 py-2 text-right">实际成本</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(d?.actualCosts ?? []).map((c, idx) => (
                  <tr key={`${c.docCode}-${idx}`}>
                    <td className="px-2.5 py-2 font-mono">{c.unitKey}</td>
                    <td className="px-2.5 py-2 font-mono">{c.docCode}</td>
                    <td className="px-2.5 py-2">{c.docDate?.slice(0, 10) || "—"}</td>
                    <td className="px-2.5 py-2">
                      {c.materialCode || c.partnerName || "—"} ·{" "}
                      {c.materialName || ""}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">{c.qty}</td>
                    <td className="px-2.5 py-2 text-right font-mono font-medium">
                      {fmtMoney(c.amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <DialogFooter className="shrink-0">
        <Button onClick={onClose}>关闭</Button>
      </DialogFooter>
    </DialogContent>
  );
}
