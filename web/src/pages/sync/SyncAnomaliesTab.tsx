import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import {
  fmtDateTime,
  useResolveAnomalyMutation,
  useSyncAnomaliesQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SyncAnomaliesTab({
  initialUnitKey,
  initialStatus,
}: {
  readonly initialUnitKey?: string;
  readonly initialStatus?: string;
}) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState(initialStatus || "open");
  const [severity, setSeverity] = useState("all");
  const [unitKey, setUnitKey] = useState(initialUnitKey || "");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (initialUnitKey !== undefined) {
      setUnitKey(initialUnitKey);
      setPage(1);
    }
  }, [initialUnitKey]);

  useEffect(() => {
    if (initialStatus !== undefined) {
      setStatusFilter(initialStatus);
      setPage(1);
    }
  }, [initialStatus]);

  const anomaliesQuery = useSyncAnomaliesQuery({
    page,
    page_size: pageSize,
    status: statusFilter,
    severity,
    unit_key: unitKey.trim() || undefined,
    search: search.trim() || undefined,
  });
  const resolveMutation = useResolveAnomalyMutation();

  const rows = anomaliesQuery.data?.data ?? [];
  const meta = anomaliesQuery.data?.meta;

  return (
    <Card size="sm">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="text-sm">
          业财校验异常台账（sync_ys_anomalies · 共 {meta?.total ?? 0} 条）
        </CardTitle>
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部状态</option>
            <option value="open">未解决 (open)</option>
            <option value="resolved">已解决 (resolved)</option>
          </select>
          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={severity}
            onChange={(e) => {
              setSeverity(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部级别</option>
            <option value="high">高危 (high)</option>
            <option value="medium">中危 (medium)</option>
            <option value="low">提示 (low)</option>
          </select>
          <Input
            className="h-8 w-40 text-xs"
            placeholder="单元编码（如 sales_order）"
            value={unitKey}
            onChange={(e) => {
              setUnitKey(e.target.value);
              setPage(1);
            }}
          />
          <Input
            className="h-8 w-48 text-xs"
            placeholder="搜标题 / 单号 / 项目号…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <Button
            size="sm"
            variant="outline"
            onClick={() => void anomaliesQuery.refetch()}
            disabled={anomaliesQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${anomaliesQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {anomaliesQuery.isLoading && rows.length === 0 ? (
          <div className="space-y-2">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        ) : anomaliesQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>异常记录加载失败</AlertTitle>
            <AlertDescription>
              {anomaliesQuery.error instanceof Error
                ? anomaliesQuery.error.message
                : "请求异常"}
            </AlertDescription>
          </Alert>
        ) : (
          <div className="max-h-[60vh] overflow-auto rounded-lg border">
            <table className="w-full min-w-[980px] text-left text-xs">
              <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">级别 / 状态</th>
                  <th className="px-2.5 py-2">单元 / 单据</th>
                  <th className="px-2.5 py-2">异常标题与详情</th>
                  <th className="px-2.5 py-2">上下游影响</th>
                  <th className="px-2.5 py-2">责任角色</th>
                  <th className="px-2.5 py-2">发现时间</th>
                  <th className="px-2.5 py-2 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((item) => (
                  <tr key={item.id} className="hover:bg-muted/30">
                    <td className="whitespace-nowrap px-2.5 py-2">
                      <div className="flex flex-col gap-1">
                        <StatusToneBadge
                          tone={
                            item.severity === "high"
                              ? "danger"
                              : item.severity === "medium"
                                ? "warning"
                                : "info"
                          }
                        >
                          {item.severity}
                        </StatusToneBadge>
                        <StatusToneBadge
                          tone={
                            item.status === "resolved" ? "success" : "neutral"
                          }
                        >
                          {item.status}
                        </StatusToneBadge>
                      </div>
                    </td>
                    <td className="px-2.5 py-2">
                      <div className="font-mono font-medium">
                        {item.unit_key}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {item.doc_code || item.project_code || "—"}
                      </div>
                    </td>
                    <td className="max-w-[280px] px-2.5 py-2">
                      <div className="font-medium">{item.title}</div>
                      <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                        {item.detail}
                      </div>
                    </td>
                    <td className="max-w-[240px] px-2.5 py-2 text-[11px] text-muted-foreground">
                      <div className="truncate" title={item.upstream_impact}>
                        上游：{item.upstream_impact}
                      </div>
                      <div className="truncate" title={item.downstream_impact}>
                        下游：{item.downstream_impact}
                      </div>
                    </td>
                    <td className="px-2.5 py-2">
                      <div>{item.owner_role}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {item.assignee_user_name || item.owner_name || "未指派"}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                      {fmtDateTime(item.detected_at)}
                    </td>
                    <td className="whitespace-nowrap px-2.5 py-2 text-right">
                      {item.status === "open" ? (
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={
                            resolveMutation.isPending &&
                            resolveMutation.variables === item.id
                          }
                          onClick={() => void resolveMutation.mutate(item.id)}
                        >
                          <CheckCircle2 className="size-3" />
                          标记解决
                        </Button>
                      ) : (
                        <span className="text-muted-foreground">已闭环</span>
                      )}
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
