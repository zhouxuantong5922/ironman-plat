import { AlertCircle, RefreshCw } from "lucide-react";
import { useState } from "react";
import { fmtDateTime, useSyncLogsQuery } from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SyncLogsTab() {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [domain, setDomain] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [modeFilter, setModeFilter] = useState("all");

  const logsQuery = useSyncLogsQuery({
    page,
    page_size: pageSize,
    domain: domain.trim() || undefined,
    status: statusFilter,
    mode: modeFilter,
  });

  const rows = logsQuery.data?.data ?? [];
  const meta = logsQuery.data?.meta;

  return (
    <Card size="sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="text-sm">
          同步流水日志（sync_ys_logs · 共{" "}
          {(meta?.total ?? 0).toLocaleString("zh-CN")} 条）
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            className="h-8 w-44 text-xs"
            placeholder="精确业务域（如 sales_order）"
            value={domain}
            onChange={(e) => {
              setDomain(e.target.value);
              setPage(1);
            }}
          />
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部状态</option>
            <option value="succeeded">succeeded</option>
            <option value="failed">failed</option>
          </select>
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={modeFilter}
            onChange={(e) => {
              setModeFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部模式</option>
            <option value="openapi">openapi</option>
            <option value="mock">mock</option>
            <option value="live">live</option>
          </select>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void logsQuery.refetch()}
            disabled={logsQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${logsQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {logsQuery.isLoading && rows.length === 0 ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        ) : logsQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>同步日志加载失败</AlertTitle>
            <AlertDescription>
              {logsQuery.error instanceof Error
                ? logsQuery.error.message
                : "请求异常"}
            </AlertDescription>
          </Alert>
        ) : (
          <div className="max-h-[60vh] overflow-auto rounded-lg border">
            <table className="w-full min-w-[920px] text-left text-xs">
              <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">时间</th>
                  <th className="px-2.5 py-2">批次号</th>
                  <th className="px-2.5 py-2">业务域</th>
                  <th className="px-2.5 py-2">模式</th>
                  <th className="px-2.5 py-2">状态</th>
                  <th className="px-2.5 py-2 text-right">写入条数</th>
                  <th className="px-2.5 py-2 text-right">耗时(ms)</th>
                  <th className="px-2.5 py-2">执行摘要</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((log) => (
                  <tr key={log.id} className="hover:bg-muted/30">
                    <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                      {fmtDateTime(log.created_at)}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 font-mono text-[11px]">
                      {log.batch_no}
                    </td>
                    <td className="px-2.5 py-2 font-mono font-medium">
                      {log.domain}
                    </td>
                    <td className="px-2.5 py-2">
                      <Badge variant="outline" className="font-mono text-[11px]">
                        {log.mode}
                      </Badge>
                    </td>
                    <td className="px-2.5 py-2">
                      <StatusToneBadge
                        tone={
                          log.status === "succeeded" ? "success" : "danger"
                        }
                      >
                        {log.status}
                      </StatusToneBadge>
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {log.record_count.toLocaleString("zh-CN")}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono text-muted-foreground">
                      {log.duration_ms.toLocaleString("zh-CN")}
                    </td>
                    <td
                      className="max-w-[320px] truncate px-2.5 py-2 text-muted-foreground"
                      title={log.message ?? ""}
                    >
                      {log.message || "—"}
                    </td>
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
                setPageSize(Number(e.target.value) || 20);
                setPage(1);
              }}
            >
              <option value={20}>20 条/页</option>
              <option value={50}>50 条/页</option>
              <option value={100}>100 条/页</option>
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
    </Card>
  );
}
