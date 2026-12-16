import { AlertCircle, Building2, FileSpreadsheet } from "lucide-react";
import {
  type SupplierPriceDrilldownParams,
  useSupplierPriceDrilldownQuery,
} from "../../api/analytics";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "#components/ui/sheet";
import { Skeleton } from "#components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "#components/ui/table";

function fmtPrice(val: number): string {
  if (!Number.isFinite(val)) return "—";
  return val.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
}

function fmtAmount(val: number): string {
  if (!Number.isFinite(val)) return "—";
  return val.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function SupplierPriceDrilldownSheet({
  target,
  onClose,
}: {
  readonly target:
    | (SupplierPriceDrilldownParams & {
        readonly vendorName?: string;
        readonly materialName?: string;
      })
    | null;
  readonly onClose: () => void;
}) {
  const { data, isLoading, isError, error } = useSupplierPriceDrilldownQuery(
    target
      ? {
          vendorCode: target.vendorCode,
          materialCode: target.materialCode,
          sourceUnit: target.sourceUnit,
          priceMode: target.priceMode,
          dateFrom: target.dateFrom,
          dateTo: target.dateTo,
        }
      : null,
  );

  const isTaxInc = (target?.priceMode ?? "tax_included") === "tax_included";

  return (
    <Sheet
      open={Boolean(target)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <SheetContent
        side="right"
        className="w-full overflow-y-auto sm:max-w-3xl"
      >
        <SheetHeader>
          <SheetTitle className="flex flex-wrap items-center gap-2 text-base">
            <span>
              {target?.materialName || data?.materialName || target?.materialCode}
            </span>
            <Badge variant="outline" data-size="sm" className="font-mono">
              {target?.materialCode}
            </Badge>
          </SheetTitle>
          <SheetDescription className="flex flex-wrap items-center gap-2 text-xs">
            <span>
              当前供应商：{target?.vendorName || target?.vendorCode}（
              {target?.vendorCode}）
            </span>
            <Badge variant="secondary" data-size="sm">
              {isTaxInc ? "含税单价口径" : "不含税单价口径"}
            </Badge>
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 flex flex-col gap-5 px-4 pb-6">
          {isLoading && (
            <div className="flex flex-col gap-3">
              <Skeleton className="h-32 w-full rounded-lg" />
              <Skeleton className="h-40 w-full rounded-lg" />
            </div>
          )}

          {isError && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>钻取明细加载失败</AlertTitle>
              <AlertDescription>
                {error instanceof Error ? error.message : "未知错误"}
              </AlertDescription>
            </Alert>
          )}

          {data && (
            <>
              <div className="flex flex-col gap-2">
                <div className="flex items-center gap-1.5 text-sm font-medium">
                  <Building2 className="size-4 text-primary" />
                  同物料多供应商比价（共 {data.peerVendors.length} 家）
                </div>
                {data.peerVendors.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    暂无同物料其他供应商报价记录。
                  </p>
                ) : (
                  <div className="overflow-x-auto rounded-lg border">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>供应商</TableHead>
                          <TableHead className="text-right">采购量</TableHead>
                          <TableHead className="text-right">最低价</TableHead>
                          <TableHead className="text-right">加权均价</TableHead>
                          <TableHead className="text-right">最新价</TableHead>
                          <TableHead className="text-right">最高价</TableHead>
                          <TableHead className="text-right">最近日期</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {data.peerVendors.map((peer) => (
                          <TableRow
                            key={`${peer.vendorCode}-${peer.currency}`}
                            className={
                              peer.isCurrentVendor ? "bg-primary/5" : undefined
                            }
                          >
                            <TableCell className="max-w-[200px] truncate text-xs font-medium">
                              <div className="flex items-center gap-1.5">
                                <span className="truncate">
                                  {peer.vendorName}
                                </span>
                                {peer.isCurrentVendor && (
                                  <Badge variant="default" data-size="sm">
                                    当前
                                  </Badge>
                                )}
                              </div>
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {peer.qty.toLocaleString("zh-CN")}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {fmtPrice(peer.minPrice)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs font-medium">
                              {fmtPrice(peer.avgPrice)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {fmtPrice(peer.latestPrice)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {fmtPrice(peer.maxPrice)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs text-muted-foreground">
                              {peer.latestDocDate || "—"}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>

              <div className="flex flex-col gap-2">
                <div className="flex items-center gap-1.5 text-sm font-medium">
                  <FileSpreadsheet className="size-4 text-primary" />
                  历史采购单据明细（共 {data.orders.length} 条）
                </div>
                {data.orders.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    当前筛选区间无历史单据明细。
                  </p>
                ) : (
                  <div className="overflow-x-auto rounded-lg border">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>单据号</TableHead>
                          <TableHead>单据日期</TableHead>
                          <TableHead>项目号</TableHead>
                          <TableHead className="text-right">数量</TableHead>
                          <TableHead className="text-right">税率%</TableHead>
                          <TableHead className="text-right">
                            {isTaxInc ? "含税单价" : "无税单价"}
                          </TableHead>
                          <TableHead className="text-right">
                            {isTaxInc ? "含税金额" : "无税金额"}
                          </TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {data.orders.map((ord, idx) => (
                          <TableRow key={`${ord.docCode}-${idx}`}>
                            <TableCell className="font-mono text-xs">
                              {ord.docCode}
                            </TableCell>
                            <TableCell className="font-mono text-xs text-muted-foreground">
                              {ord.docDate || "—"}
                            </TableCell>
                            <TableCell className="font-mono text-xs text-muted-foreground">
                              {ord.projectCode || "—"}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {ord.qty.toLocaleString("zh-CN")}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {ord.taxRate}%
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {fmtPrice(
                                isTaxInc
                                  ? ord.unitPriceIncTax
                                  : ord.unitPriceExTax,
                              )}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs">
                              {fmtAmount(
                                isTaxInc ? ord.amountIncTax : ord.amountExTax,
                              )}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
