import { CheckCircle2, Play, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";
import {
  triggerAuditMirrorSyncApi,
  useAuditMirrorStatusQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

function fmtNum(val: number | null): string {
  if (val === null || Number.isNaN(val)) return "—";
  return val.toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtUtcToCst(iso: string | null): string {
  if (!iso) return "—";
  const normalized = iso.endsWith("Z") ? iso : `${iso}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false });
}

export function SyncAuditMirrorTab() {
  const query = useAuditMirrorStatusQuery();
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  const data = query.data;
  const summary = data?.summary;

  const handleRun = async () => {
    setBusy(true);
    setBanner(null);
    try {
      const res = await triggerAuditMirrorSyncApi();
      setBanner(res.message);
      void query.refetch();
    } catch (err) {
      setBanner(`触发失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border bg-card p-4">
          <div className="text-xs text-muted-foreground">全量 24h 新鲜度（34 + 7）</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">
            {summary ? `${summary.ok_count}/${summary.total_tables}` : "—"}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            超期或空表：{summary?.stale_count ?? 0} 项
          </div>
        </div>
        <div className="rounded-xl border bg-card p-4">
          <div className="text-xs text-muted-foreground">新增审计域镜像 (ods_ys.*)</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums text-emerald-600">
            {summary ? `${summary.ods_audit_ok}/${summary.ods_audit_total}` : "—"}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            累计落库：{(summary?.ods_total_rows ?? 0).toLocaleString("zh-CN")} 行
          </div>
        </div>
        <div className="rounded-xl border bg-card p-4">
          <div className="text-xs text-muted-foreground">历史 34 表新鲜度 (&lt;24h)</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">
            {summary ? `${summary.legacy_34_ok}/${summary.legacy_34_total}` : "—"}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            由 Sync Worker 双时段与夜间对账自动保鲜
          </div>
        </div>
        <div className="rounded-xl border bg-card p-4">
          <div className="text-xs text-muted-foreground">IPO 自动勾稽规则状态</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">
            {data
              ? `${data.alerts.filter((a) => a.severity === "INFO").length} 通过 / ${
                  data.alerts.filter((a) => a.severity !== "INFO").length
                } 提示`
              : "—"}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            含远端删清与每日现存量历史快照
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-muted-foreground">
          新增审计域每日随夜间加速窗口自动全量覆写并清理远端已删残留行，也可在此手动触发。
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="default"
            disabled={busy || Boolean(data?.running)}
            onClick={() => void handleRun()}
          >
            <Play className="size-3.5" />
            {data?.running ? "后台同步中..." : busy ? "启动中..." : "立即同步审计域并清理"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw className={`size-3.5 ${query.isFetching ? "animate-spin" : ""}`} />
            刷新
          </Button>
        </div>
      </div>

      {banner && (
        <Alert>
          <ShieldCheck className="size-4" />
          <AlertTitle>审计域同步任务提示</AlertTitle>
          <AlertDescription>{banner}</AlertDescription>
        </Alert>
      )}

      {/* 表 1：新增 7 张审计域镜像表 */}
      <div className="overflow-hidden rounded-xl border bg-card">
        <div className="border-b px-4 py-2.5 text-sm font-medium">
          新增审计域镜像清单（ods_ys.*，共 {data?.ods_tables.length ?? 0} 张表）
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">中文名称</th>
                <th className="px-4 py-2.5">物理表名</th>
                <th className="px-4 py-2.5 text-right">本地行数</th>
                <th className="px-4 py-2.5">最近同步时间 (CST)</th>
                <th className="px-4 py-2.5 text-right">滞后时长</th>
                <th className="px-4 py-2.5">24h 新鲜度</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(data?.ods_tables ?? []).map((row) => (
                <tr key={row.name} className="hover:bg-muted/20">
                  <td className="px-4 py-2.5 font-medium">{row.label}</td>
                  <td className="px-4 py-2.5 font-mono text-[11px] text-muted-foreground">
                    {row.name}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {row.row_count.toLocaleString("zh-CN")}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px]">
                    {fmtUtcToCst(row.last_synced_at)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {row.age_hours !== null ? `${row.age_hours.toFixed(2)}h` : "—"}
                  </td>
                  <td className="px-4 py-2.5">
                    {row.status === "OK" ? (
                      <Badge
                        variant="outline"
                        className="border-emerald-400 text-emerald-700 dark:text-emerald-400"
                      >
                        <CheckCircle2 className="mr-1 size-3" />
                        新鲜 (&lt;24h)
                      </Badge>
                    ) : (
                      <Badge
                        variant="outline"
                        className="border-amber-400 text-amber-700 dark:text-amber-400"
                      >
                        <ShieldAlert className="mr-1 size-3" />
                        {row.status}
                      </Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 表 2：自动勾稽与新鲜度告警 */}
      <div className="overflow-hidden rounded-xl border bg-card">
        <div className="border-b px-4 py-2.5 text-sm font-medium">
          自动勾稽与新鲜度体检结果（ads_audit.reconciliation_alerts）
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">期间</th>
                <th className="px-4 py-2.5">规则名称</th>
                <th className="px-4 py-2.5">级别</th>
                <th className="px-4 py-2.5 text-right">基准/期望值</th>
                <th className="px-4 py-2.5 text-right">实测值</th>
                <th className="px-4 py-2.5 text-right">差额</th>
                <th className="px-4 py-2.5">诊断说明</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {(data?.alerts ?? []).map((a) => (
                <tr key={a.alert_id} className="hover:bg-muted/20">
                  <td className="px-4 py-2.5 font-mono">{a.period}</td>
                  <td className="px-4 py-2.5 font-medium">{a.rule_name}</td>
                  <td className="px-4 py-2.5">
                    <Badge
                      variant="outline"
                      className={
                        a.severity === "INFO"
                          ? "border-emerald-400 text-emerald-700"
                          : a.severity === "ERROR"
                            ? "border-red-400 text-red-700"
                            : "border-amber-400 text-amber-700"
                      }
                    >
                      {a.severity}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {fmtNum(a.expected_amount)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {fmtNum(a.actual_amount)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {fmtNum(a.diff_amount)}
                  </td>
                  <td className="px-4 py-2.5 text-muted-foreground">{a.note ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
