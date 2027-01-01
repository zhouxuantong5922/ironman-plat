import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  Gauge,
  RefreshCw,
  Server,
} from "lucide-react";
import { useState } from "react";
import { useAiTelemetrySummaryQuery } from "../../api/aiTelemetry";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";

export function ComputeTelemetryPanel() {
  const [days, setDays] = useState(7);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const { data, isLoading, isFetching, refetch } =
    useAiTelemetrySummaryQuery(days);

  const agentCommand = `python3 scripts/ai_node_telemetry_agent.py --api-base ${window.location.origin} --secret YOUR_TELEMETRY_SECRET --node-key gpu-office-01 --node-role ollama --interval 30`;

  const copyAgentCmd = async () => {
    await navigator.clipboard.writeText(agentCommand);
    setCopiedCmd(true);
    setTimeout(() => setCopiedCmd(false), 1800);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Gauge className="size-4 text-blue-600" />
          <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
            远端算力水位、软件性能与定量扩容决策灯
          </h3>
        </div>
        <div className="flex items-center gap-1.5">
          {[7, 30].map((d) => (
            <Button
              key={d}
              size="xs"
              variant={days === d ? "default" : "outline"}
              onClick={() => setDays(d)}
            >
              近 {d} 天
            </Button>
          ))}
          <Button
            size="xs"
            variant="outline"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            <RefreshCw className={`size-3.5 ${isFetching ? "animate-spin" : ""}`} />
            刷新
          </Button>
        </div>
      </div>

      {isLoading || !data ? (
        <div className="py-8 text-center text-xs text-muted-foreground">
          正在汇总 AI 性能与远端算力节点遥测数据...
        </div>
      ) : (
        <>
          {/* 1. 四项定量扩容告警灯 */}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {data.scaling_signals.map((sig) => (
              <div
                key={sig.key}
                className={`space-y-1 rounded-xl border p-3.5 text-xs ${
                  sig.triggered
                    ? sig.severity === "critical"
                      ? "border-rose-300 bg-rose-50/75 dark:border-rose-800 dark:bg-rose-950/30"
                      : "border-amber-300 bg-amber-50/75 dark:border-amber-800 dark:bg-amber-950/30"
                    : "border-emerald-200 bg-emerald-50/45 dark:border-emerald-900/50 dark:bg-emerald-950/20"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-800 dark:text-foreground">
                    {sig.label}
                  </span>
                  {sig.triggered ? (
                    <AlertTriangle className="size-4 shrink-0 text-amber-600" />
                  ) : (
                    <CheckCircle2 className="size-4 shrink-0 text-emerald-600" />
                  )}
                </div>
                <div className="text-base font-bold text-foreground">
                  {sig.current_value}
                </div>
                <div className="text-[10px] text-muted-foreground">
                  阈值：{sig.threshold_label}
                </div>
                <p className="text-[11px] leading-snug text-slate-600 dark:text-muted-foreground">
                  {sig.recommendation}
                </p>
              </div>
            ))}
          </div>

          {/* 2. 核心软件观测概览 */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Card size="sm">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">
                  近 {data.days} 天调用总量
                </CardTitle>
              </CardHeader>
              <CardContent className="text-lg font-bold">
                {data.total_calls.toLocaleString()}
                <div className="text-[10px] font-normal text-muted-foreground">
                  Live {data.live_calls} · 降级 {data.fallback_calls} · 异常 {data.error_calls}
                </div>
              </CardContent>
            </Card>
            <Card size="sm">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">
                  P50 / P95 TTFT
                </CardTitle>
              </CardHeader>
              <CardContent className="text-lg font-bold">
                {(data.p50_ttft_ms / 1000).toFixed(2)}s / {(data.p95_ttft_ms / 1000).toFixed(2)}s
              </CardContent>
            </Card>
            <Card size="sm">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">
                  平均生成速率
                </CardTitle>
              </CardHeader>
              <CardContent className="text-lg font-bold">
                {data.avg_tps.toFixed(1)} tok/s
              </CardContent>
            </Card>
            <Card size="sm">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">
                  Token 累计消耗
                </CardTitle>
              </CardHeader>
              <CardContent className="text-sm font-bold">
                输入 {(data.total_prompt_tokens / 1000).toFixed(1)}k
                <div className="text-xs font-semibold text-blue-700 dark:text-blue-400">
                  输出 {(data.total_completion_tokens / 1000).toFixed(1)}k
                </div>
              </CardContent>
            </Card>
            <Card size="sm">
              <CardHeader className="pb-1">
                <CardTitle className="text-xs font-medium text-muted-foreground">
                  周期实算 / 推算月费
                </CardTitle>
              </CardHeader>
              <CardContent className="text-sm font-bold">
                ¥{data.period_cost_cny.toFixed(2)}
                <div className="text-xs font-semibold text-amber-700 dark:text-amber-400">
                  月估 ¥{data.projected_monthly_cost_cny.toFixed(2)}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* 3. 远端独立算力机硬件水位 */}
          <Card size="sm">
            <CardHeader className="pb-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-1.5 text-sm">
                  <Server className="size-4 text-indigo-600" />
                  局域网远端算力节点水位（Ollama / Strata / vLLM）
                </CardTitle>
                <Button size="xs" variant="outline" onClick={() => void copyAgentCmd()}>
                  {copiedCmd ? <Check className="size-3.5 text-emerald-600" /> : <Copy className="size-3.5" />}
                  {copiedCmd ? "已复制上报命令" : "复制零依赖采集 Agent 启动命令"}
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {data.nodes.length === 0 ? (
                <div className="space-y-2 rounded-xl border border-dashed bg-slate-50/70 p-4 text-xs text-muted-foreground dark:bg-muted/20">
                  <div>尚未收到远端算力节点心跳上报。在独立 GPU 算力机（Windows/Linux）运行以下标准库脚本即可实时观测显存与负载：</div>
                  <pre className="overflow-x-auto rounded-lg bg-slate-950 p-2.5 font-mono text-[11px] text-slate-100">
                    {agentCommand}
                  </pre>
                </div>
              ) : (
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {data.nodes.map((node) => (
                    <div
                      key={node.node_key}
                      className="space-y-2 rounded-xl border border-slate-200 p-3 text-xs dark:border-border"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 font-bold">
                          <Cpu className="size-3.5 text-blue-600" />
                          <span>{node.node_key}</span>
                          <Badge variant="outline" data-size="sm">
                            {node.node_role}
                          </Badge>
                        </div>
                        <Badge
                          variant={node.is_online ? "default" : "secondary"}
                          data-size="sm"
                          className={node.is_online ? "bg-emerald-600 text-white" : ""}
                        >
                          {node.is_online ? "在线" : "离线"}
                        </Badge>
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {node.gpu_name || "无 GPU / CPU 节点"} · IP {node.host_ip || "-"}
                      </div>
                      <div className="grid grid-cols-2 gap-2 text-[11px]">
                        <div className="rounded bg-slate-50 p-1.5 dark:bg-muted/30">
                          GPU 利用率：<strong>{node.gpu_util_pct}%</strong>
                        </div>
                        <div className="rounded bg-slate-50 p-1.5 dark:bg-muted/30">
                          显存：<strong>{node.vram_used_mb}/{node.vram_total_mb}MB ({node.vram_util_pct}%)</strong>
                        </div>
                        <div className="rounded bg-slate-50 p-1.5 dark:bg-muted/30">
                          内存：<strong>{node.ram_used_gb}/{node.ram_total_gb}GB</strong>
                        </div>
                        <div className="rounded bg-slate-50 p-1.5 dark:bg-muted/30">
                          CPU 1m 负载：<strong>{node.cpu_load_1m}</strong>
                        </div>
                      </div>
                      {node.active_models.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {node.active_models.map((m) => (
                            <span
                              key={m}
                              className="rounded border bg-blue-50/70 px-1.5 py-0.2 font-mono text-[10px] text-blue-800 dark:bg-blue-950/30 dark:text-blue-200"
                            >
                              {m}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* 4. 按通道性能明细 */}
          {data.providers.length > 0 && (
            <Card size="sm">
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-1.5 text-sm">
                  <Activity className="size-4 text-blue-600" />
                  各通道性能与成本分布（近 {data.days} 天）
                </CardTitle>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b text-muted-foreground">
                    <tr>
                      <th className="py-1.5 pr-3">通道</th>
                      <th className="py-1.5 pr-3">调用/降级/异常</th>
                      <th className="py-1.5 pr-3">P95 TTFT</th>
                      <th className="py-1.5 pr-3">平均 TPS</th>
                      <th className="py-1.5 pr-3">排队率</th>
                      <th className="py-1.5 pr-3">Token (入/出)</th>
                      <th className="py-1.5">估算费用</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {data.providers.map((pr) => (
                      <tr key={pr.provider_key}>
                        <td className="py-1.5 pr-3 font-mono font-semibold">{pr.provider_key}</td>
                        <td className="py-1.5 pr-3">
                          {pr.calls} / {pr.fallback_calls} / {pr.error_calls}
                        </td>
                        <td className="py-1.5 pr-3 font-mono">{pr.p95_ttft_ms}ms</td>
                        <td className="py-1.5 pr-3 font-mono">{pr.avg_tps.toFixed(1)}</td>
                        <td className="py-1.5 pr-3 font-mono">{pr.queue_rate_pct.toFixed(1)}%</td>
                        <td className="py-1.5 pr-3 font-mono">
                          {pr.prompt_tokens.toLocaleString()} / {pr.completion_tokens.toLocaleString()}
                        </td>
                        <td className="py-1.5 font-mono">¥{pr.estimated_cost_cny.toFixed(4)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
