// [YS_SYNC_V125_READABLE_LOGS] 同步流水日志：中文名称对齐 + 完整执行结论展示
import { AlertCircle, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import {
  fmtDateTime,
  useSyncLogsQuery,
  useWatermarksQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

function fmtDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0ms";
  if (ms < 1000) return `${ms}ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`;
  const mins = Math.floor(ms / 60_000);
  const secs = Math.round((ms % 60_000) / 1000);
  return `${mins}m${secs}s`;
}

function fmtModeLabel(mode: string): string {
  if (mode === "live") return "实连";
  if (mode === "mock") return "模拟";
  if (mode === "openapi") return "API";
  return mode;
}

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
  const watermarksQuery = useWatermarksQuery({ status: "all" });

  const titleByDomain = useMemo(() => {
    const map = new Map<string, string>();
    for (const wm of watermarksQuery.data?.data ?? []) {
      if (wm.domain && wm.domain_title) {
        map.set(wm.domain, wm.domain_title);
      }
    }
    return map;
  }, [watermarksQuery.data]);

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
            className="h-8 w-56 text-xs"
            placeholder="搜中文表名或编码（如 部门 / org_dept）"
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
            <option value="succeeded">成功 (succeeded)</option>
            <option value="failed">失败 (failed)</option>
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
            <option value="live">实连 (live)</option>
            <option value="openapi">openapi</option>
            <option value="mock">模拟 (mock)</option>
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
        ) : rows.length === 0 ? (
          <div className="rounded-lg border py-8 text-center text-xs text-muted-foreground">
            暂无符合条件的同步流水日志
          </div>
        ) : (
          <div className="max-h-[65vh] overflow-auto rounded-lg border">
            <table className="w-full min-w-[1040px] text-left text-xs">
              <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="whitespace-nowrap px-2.5 py-2">时间</th>
                  <th className="whitespace-nowrap px-2.5 py-2">表名 / 业务域</th>
                  <th className="whitespace-nowrap px-2.5 py-2">结果</th>
                  <th className="whitespace-nowrap px-2.5 py-2 text-right">写入 / 耗时</th>
                  <th className="px-2.5 py-2">完整执行结论</th>
                  <th className="whitespace-nowrap px-2.5 py-2">批次号</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((log) => {
                  const cnTitle =
                    (log.domain_title && log.domain_title !== log.domain
                      ? log.domain_title
                      : titleByDomain.get(log.domain)) ?? log.domain;
                  const isOk = log.status === "succeeded";
                  return (
                    <tr key={log.id} className="align-top hover:bg-muted/30">
                      <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                        {fmtDateTime(log.created_at)}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2">
                        <div className="font-medium text-foreground">{cnTitle}</div>
                        <div className="font-mono text-[11px] text-muted-foreground">
                          {log.domain}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2">
                        <div className="flex items-center gap-1.5">
                          <StatusToneBadge tone={isOk ? "success" : "danger"}>
                            {isOk ? "成功" : "失败"}
                          </StatusToneBadge>
                          <Badge variant="outline" className="text-[10px]">
                            {fmtModeLabel(log.mode)}
                          </Badge>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 text-right font-mono">
                        <div className="font-medium text-foreground">
                          {log.record_count.toLocaleString("zh-CN")} 条
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {fmtDuration(log.duration_ms)}
                        </div>
                      </td>
                      <td className="min-w-[380px] max-w-[560px] whitespace-normal break-words px-2.5 py-2 leading-relaxed text-foreground/90">
                        {log.message || "—"}
                      </td>
                      <td className="whitespace-nowrap px-2.5 py-2 font-mono text-[11px] text-muted-foreground">
                        {log.batch_no}
                      </td>
                    </tr>
                  );
                })}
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
