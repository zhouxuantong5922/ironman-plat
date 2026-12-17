import { AlertCircle, ExternalLink, Inbox, RefreshCw } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import {
  fmtMoney,
  fmtPct,
  useGrossMarginDrilldownQuery,
} from "../../api/gross-margin";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "#components/ui/empty";
import { Skeleton } from "#components/ui/skeleton";

export function OrderAttributionDialog({
  orderNo,
  laborOverheadPct,
  onClose,
}: {
  readonly orderNo: string | null;
  readonly laborOverheadPct: number;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={Boolean(orderNo)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      {orderNo && (
        <OrderAttributionDialogBody
          key={orderNo}
          orderNo={orderNo}
          laborOverheadPct={laborOverheadPct}
          onClose={onClose}
        />
      )}
    </Dialog>
  );
}

function OrderAttributionDialogBody({
  orderNo,
  laborOverheadPct,
  onClose,
}: {
  readonly orderNo: string;
  readonly laborOverheadPct: number;
  readonly onClose: () => void;
}) {
  const navigate = useNavigate();
  const [tab, setTab] = useState<"variance" | "docs">("variance");
  const { data, isLoading, isError, error, refetch } =
    useGrossMarginDrilldownQuery(orderNo, laborOverheadPct);

  return (
    <DialogContent
      showCloseButton={false}
      className="flex h-[88vh] w-[96vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[min(96vw,1380px)]"
    >
      <DialogHeader className="shrink-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <DialogTitle>
              四层毛利归因下钻：{orderNo}（采购价差 vs 材料量差）
            </DialogTitle>
            <DialogDescription>
              T0 预估 {fmtPct(data?.summary.t0GmPct)} → T1 风险{" "}
              {fmtPct(data?.summary.t1RiskGmPct)} → T2 实际{" "}
              {fmtPct(data?.summary.t2ActualGmPct)}
            </DialogDescription>
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              onClose();
              void navigate("/governance/ys-sync?tab=records&unit=sales_order");
            }}
          >
            <ExternalLink className="size-3.5" aria-hidden />
            前往 YS 台账查原始单据
          </Button>
        </div>
      </DialogHeader>

      {data && (
        <div className="grid shrink-0 gap-2.5 rounded-xl border bg-muted/30 p-3 text-xs sm:grid-cols-2">
          <div>
            <div className="text-muted-foreground">
              采购价差总额 = Σ(实际单价 − 标准单价) × 标准用量（采购部责任）
            </div>
            <div
              className={`mt-1 text-lg font-bold ${
                data.attribution.priceVarianceTotal > 0
                  ? "text-destructive"
                  : "text-emerald-600"
              }`}
            >
              {data.attribution.priceVarianceTotal > 0 ? "+" : ""}
              {fmtMoney(data.attribution.priceVarianceTotal)}
            </div>
          </div>
          <div>
            <div className="text-muted-foreground">
              材料量差总额 = Σ(实际领料 − BOM标准需求) ×
              标准单价（工程/生产/仓库责任）
            </div>
            <div
              className={`mt-1 text-lg font-bold ${
                data.attribution.qtyVarianceTotal > 0
                  ? "text-destructive"
                  : "text-emerald-600"
              }`}
            >
              {data.attribution.qtyVarianceTotal > 0 ? "+" : ""}
              {fmtMoney(data.attribution.qtyVarianceTotal)}
            </div>
          </div>
        </div>
      )}

      <div className="flex shrink-0 gap-1.5 border-b pb-2">
        <Button
          size="sm"
          variant={tab === "variance" ? "default" : "ghost"}
          onClick={() => setTab("variance")}
        >
          ③ 价差 vs 量差逐料归因 (
          {data?.attribution.materialVariances.length ?? 0})
        </Button>
        <Button
          size="sm"
          variant={tab === "docs" ? "default" : "ghost"}
          onClick={() => setTab("docs")}
        >
          ④ 原始单据穿透 (采购 {data?.documents.purchaseOrders.length ?? 0} / 领料{" "}
          {data?.documents.materialOuts.length ?? 0} / 委外{" "}
          {data?.documents.subcontracts.length ?? 0})
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-auto text-xs">
        {isLoading ? (
          <div className="space-y-2 py-2">
            {Array.from({ length: 6 }).map((_, idx) => (
              <Skeleton key={idx} className="h-9 w-full" />
            ))}
          </div>
        ) : isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>订单归因数据加载失败</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {error instanceof Error ? error.message : "请求异常"}
              </span>
              <Button size="xs" variant="outline" onClick={() => void refetch()}>
                <RefreshCw className="size-3" />
                重试
              </Button>
            </AlertDescription>
          </Alert>
        ) : tab === "variance" ? (
          (data?.attribution.materialVariances.length ?? 0) === 0 ? (
            <Empty className="min-h-48 border">
              <EmptyHeader>
                <EmptyMedia variant="icon">
                  <Inbox />
                </EmptyMedia>
                <EmptyTitle>暂无物料级归因明细</EmptyTitle>
                <EmptyDescription>
                  该订单尚未同步关联 BOM 或领料成本记录。
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : (
            <div className="rounded-lg border">
              <table className="w-full min-w-[960px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-2">物料编码 / 名称</th>
                    <th className="px-2.5 py-2 text-right">BOM标准用量</th>
                    <th className="px-2.5 py-2 text-right">实际领料量</th>
                    <th className="px-2.5 py-2 text-right">标准单价</th>
                    <th className="px-2.5 py-2 text-right">实际单价</th>
                    <th className="px-2.5 py-2 text-right">采购价差</th>
                    <th className="px-2.5 py-2 text-right">材料量差</th>
                    <th className="px-2.5 py-2">主要责任归因</th>
                    <th className="px-2.5 py-2">关联采购单</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(data?.attribution.materialVariances ?? []).map((v) => (
                    <tr key={v.materialCode} className="hover:bg-muted/30">
                      <td className="px-2.5 py-2">
                        <div className="font-mono font-medium">
                          {v.materialCode}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {v.materialName}
                        </div>
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {v.stdQty}
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {v.actualQty}
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {fmtMoney(v.stdUnitPrice)}
                      </td>
                      <td className="px-2.5 py-2 text-right font-mono">
                        {fmtMoney(v.actualUnitPrice)}
                      </td>
                      <td
                        className={`px-2.5 py-2 text-right font-mono font-medium ${
                          v.priceVariance > 0
                            ? "text-destructive"
                            : "text-emerald-600"
                        }`}
                      >
                        {fmtMoney(v.priceVariance)}
                      </td>
                      <td
                        className={`px-2.5 py-2 text-right font-mono font-medium ${
                          v.qtyVariance > 0
                            ? "text-destructive"
                            : "text-emerald-600"
                        }`}
                      >
                        {fmtMoney(v.qtyVariance)}
                      </td>
                      <td className="px-2.5 py-2">{v.ownerDept}</td>
                      <td className="px-2.5 py-2 font-mono text-[11px]">
                        {v.poDocCode || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : (
          <div className="space-y-4">
            <DocSection
              title={`关联采购订单 (${data?.documents.purchaseOrders.length ?? 0})`}
              empty={!(data?.documents.purchaseOrders.length ?? 0)}
            >
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">采购单号</th>
                    <th className="px-2.5 py-1.5">日期</th>
                    <th className="px-2.5 py-1.5">供应商</th>
                    <th className="px-2.5 py-1.5">物料</th>
                    <th className="px-2.5 py-1.5 text-right">数量</th>
                    <th className="px-2.5 py-1.5 text-right">不含税单价</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(data?.documents.purchaseOrders ?? []).map((p, idx) => (
                    <tr key={`${p.docCode}-${p.materialCode}-${idx}`}>
                      <td className="px-2.5 py-1.5 font-mono">{p.docCode}</td>
                      <td className="px-2.5 py-1.5">{p.docDate}</td>
                      <td className="px-2.5 py-1.5">{p.vendorName}</td>
                      <td className="px-2.5 py-1.5 font-mono">
                        {p.materialCode}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {p.qty}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {fmtMoney(p.unitPriceExTax)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DocSection>

            <DocSection
              title={`关联材料出库单 (${data?.documents.materialOuts.length ?? 0})`}
              empty={!(data?.documents.materialOuts.length ?? 0)}
            >
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">领料单号</th>
                    <th className="px-2.5 py-1.5">日期</th>
                    <th className="px-2.5 py-1.5">物料</th>
                    <th className="px-2.5 py-1.5 text-right">实发数量</th>
                    <th className="px-2.5 py-1.5 text-right">实际成本</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(data?.documents.materialOuts ?? []).map((m, idx) => (
                    <tr key={`${m.docCode}-${m.materialCode}-${idx}`}>
                      <td className="px-2.5 py-1.5 font-mono">{m.docCode}</td>
                      <td className="px-2.5 py-1.5">{m.docDate}</td>
                      <td className="px-2.5 py-1.5">
                        {m.materialCode} · {m.materialName}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono">
                        {m.qty}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-medium">
                        {fmtMoney(m.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DocSection>

            <DocSection
              title={`关联委外加工单 (${data?.documents.subcontracts.length ?? 0})`}
              empty={!(data?.documents.subcontracts.length ?? 0)}
            >
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-1.5">委外单号</th>
                    <th className="px-2.5 py-1.5">日期</th>
                    <th className="px-2.5 py-1.5">加工商</th>
                    <th className="px-2.5 py-1.5">物料</th>
                    <th className="px-2.5 py-1.5 text-right">委外金额</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(data?.documents.subcontracts ?? []).map((s, idx) => (
                    <tr key={`${s.docCode}-${s.materialCode}-${idx}`}>
                      <td className="px-2.5 py-1.5 font-mono">{s.docCode}</td>
                      <td className="px-2.5 py-1.5">{s.docDate}</td>
                      <td className="px-2.5 py-1.5">{s.vendorName}</td>
                      <td className="px-2.5 py-1.5 font-mono">
                        {s.materialCode}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono font-medium">
                        {fmtMoney(s.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DocSection>
          </div>
        )}
      </div>

      <DialogFooter className="shrink-0 items-center sm:justify-between">
        <span className="text-xs text-muted-foreground">
          提示：正数价差/量差表示成本超支（侵蚀毛利），负数表示节约。
        </span>
        <Button onClick={onClose}>确认并返回</Button>
      </DialogFooter>
    </DialogContent>
  );
}

function DocSection({
  title,
  empty,
  children,
}: {
  readonly title: string;
  readonly empty: boolean;
  readonly children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <div className="font-semibold text-foreground">{title}</div>
      {empty ? (
        <div className="rounded-lg border border-dashed px-3 py-4 text-center text-muted-foreground">
          无关联单据记录
        </div>
      ) : (
        <div className="overflow-auto rounded-lg border">{children}</div>
      )}
    </div>
  );
}
