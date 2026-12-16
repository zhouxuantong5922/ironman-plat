import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Loader2,
  Search,
} from "lucide-react";
import { useState } from "react";
import {
  type SortDir,
  type SupplierPriceDrilldownParams,
  type SupplierPriceMode,
  type SupplierPriceRow,
  type SupplierPriceSortBy,
  type SupplierSourceUnit,
  exportSupplierPricesCsv,
  useSupplierPricesQuery,
} from "../../api/analytics";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { Switch } from "#components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "#components/ui/table";
import { SupplierPriceDrilldownSheet } from "./SupplierPriceDrilldownSheet";

const SOURCE_UNIT_OPTIONS: ReadonlyArray<{
  value: SupplierSourceUnit;
  label: string;
}> = [
  { value: "scm_purchase_order", label: "采购订单" },
  { value: "mfg_subcontract_order", label: "委外订单" },
  { value: "scm_purchase_in", label: "采购入库" },
];

const SORT_OPTIONS: ReadonlyArray<{
  value: SupplierPriceSortBy;
  label: string;
}> = [
  { value: "taxIncludedAmount", label: "含税总额" },
  { value: "taxExcludedAmount", label: "无税总额" },
  { value: "variancePct", label: "价格波动率" },
  { value: "qty", label: "总采购量" },
  { value: "latestPrice", label: "最新单价" },
  { value: "avgPrice", label: "加权均价" },
];

function fmtWan(val: number): string {
  if (!Number.isFinite(val)) return "—";
  if (Math.abs(val) >= 10_000) return `¥${(val / 10_000).toFixed(2)} 万`;
  return `¥${val.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}`;
}

function fmtPrice(val: number): string {
  if (!Number.isFinite(val)) return "—";
  return val.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
}

export function SupplierPricesSection({
  dateFrom,
  dateTo,
}: {
  readonly dateFrom?: string;
  readonly dateTo?: string;
}) {
  const [sourceUnit, setSourceUnit] =
    useState<SupplierSourceUnit>("scm_purchase_order");
  const [priceMode, setPriceMode] = useState<SupplierPriceMode>("tax_included");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [onlyHighVariance, setOnlyHighVariance] = useState(false);
  const [sortBy, setSortBy] =
    useState<SupplierPriceSortBy>("taxIncludedAmount");
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [drillTarget, setDrillTarget] = useState<
    | (SupplierPriceDrilldownParams & {
        vendorName: string;
        materialName: string;
      })
    | null
  >(null);

  const queryParams = {
    sourceUnit,
    priceMode,
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
    search: search || undefined,
    onlyHighVariance,
    sortBy,
    sortDir,
    page,
    pageSize,
  };

  const { data, isLoading, isError, error, isFetching, refetch } =
    useSupplierPricesQuery(queryParams);

  const handleSearchSubmit = () => {
    setPage(1);
    setSearch(searchInput.trim());
  };

  const handleExport = async () => {
    setExporting(true);
    setExportError(null);
    try {
      await exportSupplierPricesCsv({
        sourceUnit,
        priceMode,
        dateFrom: dateFrom || undefined,
        dateTo: dateTo || undefined,
        search: search || undefined,
        onlyHighVariance,
        sortBy,
        sortDir,
      });
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExporting(false);
    }
  };

  const openDrilldown = (row: SupplierPriceRow) => {
    setDrillTarget({
      vendorCode: row.vendorCode,
      vendorName: row.vendorName,
      materialCode: row.materialCode,
      materialName: row.materialName,
      sourceUnit,
      priceMode,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
    });
  };

  return (
    <div className="flex flex-col gap-4">
      <Card size="sm">
        <CardContent className="flex flex-wrap items-center gap-3 pt-4">
          <div className="flex items-center gap-1 rounded-lg border bg-muted/40 p-1">
            {SOURCE_UNIT_OPTIONS.map((opt) => (
              <Button
                key={opt.value}
                size="xs"
                variant={sourceUnit === opt.value ? "default" : "ghost"}
                onClick={() => {
                  setSourceUnit(opt.value);
                  setPage(1);
                }}
              >
                {opt.label}
              </Button>
            ))}
          </div>

          <div className="flex items-center gap-1 rounded-lg border bg-muted/40 p-1">
            <Button
              size="xs"
              variant={priceMode === "tax_included" ? "default" : "ghost"}
              onClick={() => {
                setPriceMode("tax_included");
                setPage(1);
              }}
            >
              含税价
            </Button>
            <Button
              size="xs"
              variant={priceMode === "tax_excluded" ? "default" : "ghost"}
              onClick={() => {
                setPriceMode("tax_excluded");
                setPage(1);
              }}
            >
              无税价
            </Button>
          </div>

          <div className="flex min-w-[220px] flex-1 items-center gap-1.5">
            <Input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleSearchSubmit();
              }}
              placeholder="搜索供应商、物料编码或名称..."
              className="h-8 text-xs"
            />
            <Button size="sm" variant="secondary" onClick={handleSearchSubmit}>
              <Search className="size-3.5" />
              搜索
            </Button>
          </div>

          <label className="flex cursor-pointer items-center gap-1.5 text-xs">
            <Switch
              checked={onlyHighVariance}
              onCheckedChange={(checked) => {
                setOnlyHighVariance(Boolean(checked));
                setPage(1);
              }}
            />
            <span>仅看高波动 (&gt;10%)</span>
          </label>

          <div className="flex items-center gap-1.5 text-xs">
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value as SupplierPriceSortBy);
                setPage(1);
              }}
              className="h-8 rounded-md border border-input bg-background px-2 text-xs"
            >
              {SORT_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  按{opt.label}
                </option>
              ))}
            </select>
            <Button
              size="xs"
              variant="outline"
              onClick={() =>
                setSortDir((d) => (d === "desc" ? "asc" : "desc"))
              }
            >
              {sortDir === "desc" ? "降序" : "升序"}
            </Button>
          </div>

          <Button
            size="sm"
            variant="default"
            disabled={exporting}
            onClick={() => void handleExport()}
          >
            {exporting ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Download className="size-3.5" />
            )}
            导出比价 CSV
          </Button>
        </CardContent>
      </Card>

      {exportError && (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>导出失败</AlertTitle>
          <AlertDescription>{exportError}</AlertDescription>
        </Alert>
      )}

      {data && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Card size="sm">
            <CardHeader>
              <CardDescription>供应商 × 物料组合</CardDescription>
              <CardTitle className="font-mono text-lg">
                {data.kpis.totalGroups.toLocaleString("zh-CN")} 组
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {data.kpis.uniqueVendors} 家供应商 · {data.kpis.uniqueMaterials}{" "}
              种物料
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardDescription>含税采购总额</CardDescription>
              <CardTitle className="font-mono text-lg">
                {fmtWan(data.kpis.totalTaxIncludedAmount)}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              不含税 {fmtWan(data.kpis.totalTaxExcludedAmount)}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardDescription>累计采购数量</CardDescription>
              <CardTitle className="font-mono text-lg">
                {data.kpis.totalQty.toLocaleString("zh-CN", {
                  maximumFractionDigits: 2,
                })}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              币种：{data.currencies.join(", ") || "CNY"}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardDescription>高波动预警项</CardDescription>
              <CardTitle className="font-mono text-lg text-amber-600">
                {data.kpis.highVarianceCount.toLocaleString("zh-CN")} 项
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              价格波动率 ≥ 10%，点击行可查看比价钻取
            </CardContent>
          </Card>
        </div>
      )}

      {isLoading && !data ? (
        <Skeleton className="h-[360px] w-full rounded-xl" />
      ) : isError ? (
        <Alert variant="destructive">
          <AlertCircle className="size-4" />
          <AlertTitle>供应商比价查询失败</AlertTitle>
          <AlertDescription className="flex items-center justify-between">
            <span>{error instanceof Error ? error.message : "未知错误"}</span>
            <Button size="xs" variant="outline" onClick={() => void refetch()}>
              重试
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <Card size="sm">
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <CardTitle className="text-sm">供应商采购价格明细</CardTitle>
              <CardDescription className="text-xs">
                共 {data?.total.toLocaleString("zh-CN") ?? 0} 条记录
                {isFetching ? "（更新中...）" : " · 点击任意行查看历史单据与同料比价"}
              </CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>供应商</TableHead>
                    <TableHead>物料编码</TableHead>
                    <TableHead>物料名称</TableHead>
                    <TableHead className="text-right">采购量</TableHead>
                    <TableHead className="text-right">
                      {priceMode === "tax_included" ? "含税总额" : "无税总额"}
                    </TableHead>
                    <TableHead className="text-right">最低/最高价</TableHead>
                    <TableHead className="text-right">最新价</TableHead>
                    <TableHead className="text-right">波动率</TableHead>
                    <TableHead className="text-right">单据数</TableHead>
                    <TableHead className="text-right">钻取</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {!data || data.rows.length === 0 ? (
                    <TableRow>
                      <TableCell
                        colSpan={10}
                        className="py-10 text-center text-xs text-muted-foreground"
                      >
                        暂无匹配的采购价格记录
                      </TableCell>
                    </TableRow>
                  ) : (
                    data.rows.map((row) => (
                      <TableRow
                        key={`${row.vendorCode}-${row.materialCode}-${row.currency}`}
                        className="cursor-pointer hover:bg-muted/50"
                        onClick={() => openDrilldown(row)}
                      >
                        <TableCell className="max-w-[180px] truncate text-xs font-medium">
                          {row.vendorName}
                        </TableCell>
                        <TableCell className="font-mono text-xs">
                          {row.materialCode}
                        </TableCell>
                        <TableCell className="max-w-[180px] truncate text-xs">
                          {row.materialName}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs">
                          {row.qty.toLocaleString("zh-CN")}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs">
                          {fmtWan(
                            priceMode === "tax_included"
                              ? row.taxIncludedAmount
                              : row.taxExcludedAmount,
                          )}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs text-muted-foreground">
                          {fmtPrice(row.minPrice)} / {fmtPrice(row.maxPrice)}
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs font-medium">
                          {fmtPrice(row.latestPrice)}
                        </TableCell>
                        <TableCell className="text-right">
                          <Badge
                            variant={
                              row.variancePct >= 10
                                ? "destructive"
                                : "secondary"
                            }
                            data-size="sm"
                            className="font-mono"
                          >
                            {row.variancePct.toFixed(1)}%
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs">
                          {row.orderCount}
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            size="icon-xs"
                            variant="ghost"
                            onClick={(e) => {
                              e.stopPropagation();
                              openDrilldown(row);
                            }}
                            aria-label="查看比价钻取"
                          >
                            <ExternalLink className="size-3.5" />
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </div>

            {data && data.totalPages > 1 && (
              <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
                <span>
                  第 {data.page} / {data.totalPages} 页（每页 {data.pageSize}{" "}
                  条）
                </span>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    <ChevronLeft className="size-3.5" />
                    上一页
                  </Button>
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={page >= data.totalPages}
                    onClick={() =>
                      setPage((p) => Math.min(data.totalPages, p + 1))
                    }
                  >
                    下一页
                    <ChevronRight className="size-3.5" />
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      <SupplierPriceDrilldownSheet
        target={drillTarget}
        onClose={() => setDrillTarget(null)}
      />
    </div>
  );
}
