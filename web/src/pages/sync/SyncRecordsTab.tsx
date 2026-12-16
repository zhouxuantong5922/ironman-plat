import { AlertCircle, Code2, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import {
  fmtDateTime,
  type SyncRecordItem,
  useSyncRecordsQuery,
} from "../../api/sync";
import { fmtMoney } from "../../api/gross-margin";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";

export function SyncRecordsTab({
  initialUnitKey,
  initialDomainGroup,
}: {
  readonly initialUnitKey?: string;
  readonly initialDomainGroup?: string;
}) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [domainGroup, setDomainGroup] = useState(initialDomainGroup || "all");
  const [unitKey, setUnitKey] = useState(initialUnitKey || "");
  const [projectCode, setProjectCode] = useState("");
  const [search, setSearch] = useState("");
  const [includeRaw, setIncludeRaw] = useState(false);
  const [inspectRecord, setInspectRecord] = useState<SyncRecordItem | null>(
    null,
  );

  useEffect(() => {
    if (initialUnitKey !== undefined) {
      setUnitKey(initialUnitKey);
      setPage(1);
    }
  }, [initialUnitKey]);

  useEffect(() => {
    if (initialDomainGroup !== undefined) {
      setDomainGroup(initialDomainGroup || "all");
      setPage(1);
    }
  }, [initialDomainGroup]);

  const recordsQuery = useSyncRecordsQuery({
    page,
    page_size: pageSize,
    domain_group: domainGroup,
    unit_key: unitKey.trim() || undefined,
    project_code: projectCode.trim() || undefined,
    search: search.trim() || undefined,
    include_raw_payload: includeRaw,
  });

  const rows = recordsQuery.data?.data ?? [];
  const meta = recordsQuery.data?.meta;

  return (
    <Card size="sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <CardTitle className="text-sm">
            标准化单据镜像明细（sync_ys_records · 匹配{" "}
            {(meta?.total ?? 0).toLocaleString("zh-CN")} 行）
          </CardTitle>
          <p className="text-[11px] text-muted-foreground">
            大表强制分页保护（单页上限 100 行），默认不拉取 <code>raw_payload</code> 载荷以保障响应速度。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={domainGroup}
            onChange={(e) => {
              setDomainGroup(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部领域</option>
            <option value="org">org（组织人员）</option>
            <option value="master">master（基础主档）</option>
            <option value="sales">sales（营销交付）</option>
            <option value="scm">scm（采购库存）</option>
            <option value="mfg">mfg（生产委外）</option>
            <option value="fin">fin（业财总账）</option>
          </select>
          <Input
            className="h-8 w-40 text-xs"
            placeholder="单元（如 sales_order）"
            value={unitKey}
            onChange={(e) => {
              setUnitKey(e.target.value);
              setPage(1);
            }}
          />
          <Input
            className="h-8 w-36 text-xs"
            placeholder="项目编码"
            value={projectCode}
            onChange={(e) => {
              setProjectCode(e.target.value);
              setPage(1);
            }}
          />
          <Input
            className="h-8 w-44 text-xs"
            placeholder="单号 / 客户 / 物料…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <input
              type="checkbox"
              checked={includeRaw}
              onChange={(e) => setIncludeRaw(e.target.checked)}
            />
            含原始载荷
          </label>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void recordsQuery.refetch()}
            disabled={recordsQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${recordsQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {recordsQuery.isLoading && rows.length === 0 ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        ) : recordsQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>明细记录加载失败</AlertTitle>
            <AlertDescription>
              {recordsQuery.error instanceof Error
                ? recordsQuery.error.message
                : "请求异常"}
            </AlertDescription>
          </Alert>
        ) : (
          <div className="max-h-[60vh] overflow-auto rounded-lg border">
            <table className="w-full min-w-[1040px] text-left text-xs">
              <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">单元</th>
                  <th className="px-2.5 py-2">单据编号</th>
                  <th className="px-2.5 py-2">单据日期</th>
                  <th className="px-2.5 py-2">项目编码</th>
                  <th className="px-2.5 py-2">往来单位</th>
                  <th className="px-2.5 py-2">物料编码 / 名称</th>
                  <th className="px-2.5 py-2 text-right">数量</th>
                  <th className="px-2.5 py-2 text-right">金额</th>
                  <th className="px-2.5 py-2">状态</th>
                  <th className="px-2.5 py-2">同步时间</th>
                  {includeRaw && (
                    <th className="px-2.5 py-2 text-right">载荷</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((r) => (
                  <tr key={r.id} className="hover:bg-muted/30">
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono text-[11px]">
                      <Badge variant="outline" className="font-mono text-[10px]">
                        {r.unit_key}
                      </Badge>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono font-medium">
                      {r.doc_code}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono text-muted-foreground">
                      {r.doc_date ? r.doc_date.slice(0, 10) : "—"}
                    </td>
                    <td className="px-2.5 py-2 font-mono text-[11px]">
                      {r.project_code || "—"}
                    </td>
                    <td
                      className="max-w-[160px] truncate px-2.5 py-2"
                      title={r.partner_name ?? ""}
                    >
                      {r.partner_name || "—"}
                    </td>
                    <td
                      className="max-w-[200px] truncate px-2.5 py-2"
                      title={`${r.material_code ?? ""} ${r.material_name ?? ""}`}
                    >
                      <div className="truncate font-mono text-[11px]">
                        {r.material_code || "—"}
                      </div>
                      <div className="truncate text-[11px] text-muted-foreground">
                        {r.material_name || "—"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono">
                      {r.qty}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono font-medium">
                      {fmtMoney(r.amount)}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                      {r.status || "—"}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                      {fmtDateTime(r.synced_at)}
                    </td>
                    {includeRaw && (
                      <td className="px-2.5 py-2 text-right">
                        <Button
                          size="xs"
                          variant="ghost"
                          disabled={!r.raw_payload}
                          onClick={() => setInspectRecord(r)}
                        >
                          <Code2 className="size-3" />
                          JSON
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
          <span>
            第 <strong>{meta?.page ?? page}</strong> /{" "}
            <strong>{meta?.total_pages ?? 1}</strong> 页
          </span>
          <div className="flex items-center gap-2">
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={pageSize}
              onChange={(e) => {
                setPageSize(Math.min(100, Number(e.target.value) || 20));
                setPage(1);
              }}
            >
              <option value={20}>20 条/页</option>
              <option value={50}>50 条/页</option>
              <option value={100}>100 条/页（上限）</option>
            </select>
            <Button
              size="sm"
              variant="outline"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              上一页
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={page >= (meta?.total_pages ?? 1)}
              onClick={() =>
                setPage((p) => Math.min(meta?.total_pages ?? 1, p + 1))
              }
            >
              下一页
            </Button>
          </div>
        </div>
      </CardContent>

      <Dialog
        open={Boolean(inspectRecord)}
        onOpenChange={(open) => {
          if (!open) setInspectRecord(null);
        }}
      >
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle className="font-mono text-sm">
              原始载荷：{inspectRecord?.unit_key} / {inspectRecord?.doc_code}
            </DialogTitle>
          </DialogHeader>
          <pre className="max-h-[60vh] overflow-auto rounded-lg bg-muted p-3 font-mono text-[11px]">
            {inspectRecord?.raw_payload ?? "无原始载荷"}
          </pre>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
