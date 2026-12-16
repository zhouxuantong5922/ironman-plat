import { AlertCircle, Download, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { fmtMoney, fmtPct } from "../../api/gross-margin";
import {
  buildMrpMaterialSourcesExportUrl,
  buildMrpRunExportUrl,
  runMrpSimulationApi,
  triggerBrowserDownload,
  useInvalidateMrp,
  useMrpRunDetailQuery,
  useMrpRunsQuery,
} from "../../api/mrp";
import { fmtDateTime } from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SimulationTab({
  initialTargetCode,
}: {
  readonly initialTargetCode?: string;
}) {
  const invalidate = useInvalidateMrp();
  const [demandScope, setDemandScope] = useState<
    "project" | "sales_order" | "forecast" | "all_open"
  >("project");
  const [targetCode, setTargetCode] = useState(initialTargetCode ?? "");
  const [redlinePct, setRedlinePct] = useState("18");
  const [laborPct, setLaborPct] = useState("8");
  const [freightAmt, setFreightAmt] = useState("0");
  const [running, setRunning] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  useEffect(() => {
    if (initialTargetCode) {
      setDemandScope("project");
      setTargetCode(initialTargetCode);
    }
  }, [initialTargetCode]);

  const runsQuery = useMrpRunsQuery(20);
  const runs = runsQuery.data ?? [];
  const activeRunId = selectedRunId ?? runs[0]?.id ?? null;
  const detailQuery = useMrpRunDetailQuery(activeRunId);
  const detail = detailQuery.data;

  const handleSimulate = async () => {
    setRunning(true);
    setSimError(null);
    try {
      const res = await runMrpSimulationApi({
        demandScope,
        targetCode: targetCode.trim() || null,
        marginRedlinePct: Number(redlinePct) || 18,
        laborOverheadPct: Number(laborPct) || 8,
        freightAmount: Number(freightAmt) || 0,
      });
      setSelectedRunId(res.run.id);
      invalidate();
    } catch (err) {
      setSimError(err instanceof Error ? err.message : "MRP 模拟运行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* 模拟参数配置 */}
      <Card size="sm">
        <CardHeader>
          <CardTitle className="text-sm">
            MRP 净需求与三阶段毛利模拟运行器（POST /api/mrp/simulate）
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="flex flex-wrap items-end gap-2.5">
            <label className="space-y-1">
              <span className="text-muted-foreground">需求范围</span>
              <select
                className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                value={demandScope}
                onChange={(e) =>
                  setDemandScope(
                    e.target.value as
                      | "project"
                      | "sales_order"
                      | "forecast"
                      | "all_open",
                  )
                }
              >
                <option value="project">单项目模拟 (project)</option>
                <option value="sales_order">单销售订单 (sales_order)</option>
                <option value="forecast">预测汇总 (forecast)</option>
                <option value="all_open">全量在制 (all_open)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">目标项目/订单号</span>
              <Input
                className="h-8 w-48 text-xs font-mono"
                placeholder="如 IMX2601AHPN-M5XM2"
                value={targetCode}
                onChange={(e) => setTargetCode(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">毛利红线%</span>
              <Input
                type="number"
                className="h-8 w-20 text-xs"
                value={redlinePct}
                onChange={(e) => setRedlinePct(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">工费分摊%</span>
              <Input
                type="number"
                className="h-8 w-20 text-xs"
                value={laborPct}
                onChange={(e) => setLaborPct(e.target.value)}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">运费(CNY)</span>
              <Input
                type="number"
                className="h-8 w-24 text-xs"
                value={freightAmt}
                onChange={(e) => setFreightAmt(e.target.value)}
              />
            </label>
            <Button
              size="sm"
              disabled={running}
              onClick={() => void handleSimulate()}
            >
              <Play className="size-3.5" />
              {running ? "模拟运算中…" : "执行 MRP 模拟"}
            </Button>
          </div>
          {simError && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>模拟失败</AlertTitle>
              <AlertDescription>{simError}</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      {/* 左侧历史运行列表 + 右侧单次运行详情 */}
      <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
        <Card size="sm" className="h-fit">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              历史模拟记录 ({runs.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="max-h-[60vh] space-y-1.5 overflow-auto text-xs">
            {runs.map((r) => (
              <button
                key={r.id}
                type="button"
                onClick={() => setSelectedRunId(r.id)}
                className={`w-full rounded-lg border p-2.5 text-left transition-colors ${
                  activeRunId === r.id
                    ? "border-primary bg-primary/5"
                    : "hover:bg-muted/30"
                }`}
              >
                <div className="truncate font-mono font-medium">
                  {r.runCode}
                </div>
                <div className="truncate text-[11px] text-muted-foreground">
                  {r.title}
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px]">
                  <span>缺料 {r.shortageItemsCount} 项</span>
                  <span className="font-mono text-primary">
                    {fmtMoney(r.totalPurchaseAmount)}
                  </span>
                </div>
                <div className="text-[10px] text-muted-foreground">
                  {fmtDateTime(r.createdAt)}
                </div>
              </button>
            ))}
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-sm">
              {detail
                ? `模拟详情：${detail.run.runCode} · ${detail.run.title}`
                : "选择左侧记录查看模拟结果"}
            </CardTitle>
            {detail && (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  triggerBrowserDownload(buildMrpRunExportUrl(detail.run.id))
                }
              >
                <Download className="size-3.5" />
                导出采购建议 CSV
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {detailQuery.isLoading ? (
              <Skeleton className="h-48 w-full" />
            ) : detail ? (
              <>
                <div className="grid gap-2 rounded-xl border bg-muted/20 p-3 sm:grid-cols-4">
                  <div>
                    <div className="text-muted-foreground">阶段1 预估毛利</div>
                    <div className="text-base font-bold text-primary">
                      {fmtPct(detail.run.stage1MarginPct)}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">阶段2 账面毛利</div>
                    <div className="text-base font-bold">
                      {fmtPct(detail.run.stage2BookMarginPct)}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">阶段2 风险毛利</div>
                    <div className="text-base font-bold text-amber-600">
                      {fmtPct(detail.run.stage2RiskMarginPct)}
                    </div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">阶段3 实际毛利</div>
                    <div className="text-base font-bold text-emerald-600">
                      {fmtPct(detail.run.stage3ActualMarginPct)}
                    </div>
                  </div>
                </div>

                <div className="max-h-[50vh] overflow-auto rounded-lg border">
                  <table className="w-full min-w-[920px] text-left text-xs">
                    <thead className="sticky top-0 border-b bg-muted text-muted-foreground">
                      <tr>
                        <th className="px-2 py-2">物料编码 / 名称</th>
                        <th className="px-2 py-2 text-right">毛需求</th>
                        <th className="px-2 py-2 text-right">可用库存</th>
                        <th className="px-2 py-2 text-right">净需求</th>
                        <th className="px-2 py-2 text-right">建议采购</th>
                        <th className="px-2 py-2 text-right">采购额</th>
                        <th className="px-2 py-2 text-right">呆滞风险</th>
                        <th className="px-2 py-2">防重预警</th>
                        <th className="px-2 py-2 text-right">来源追溯</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {detail.purchaseSuggestions.slice(0, 100).map((s) => (
                        <tr key={s.materialCode} className="hover:bg-muted/30">
                          <td className="max-w-[200px] truncate px-2 py-1.5">
                            <div className="font-mono font-medium">
                              {s.materialCode}
                            </div>
                            <div className="truncate text-[11px] text-muted-foreground">
                              {s.materialName}
                            </div>
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono">
                            {s.grossRequirement}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono">
                            {s.effectiveAvailable}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono">
                            {s.netRequirement}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono font-semibold text-primary">
                            {s.suggestedPurchaseQty}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono">
                            {fmtMoney(s.purchaseCost)}
                          </td>
                          <td className="px-2 py-1.5 text-right font-mono text-amber-600">
                            {fmtMoney(s.obsolescenceRiskCost)}
                          </td>
                          <td className="px-2 py-1.5">
                            {s.duplicateOrderRisk ? (
                              <StatusToneBadge tone="warning">
                                已有计划单 {s.ysPlanOrderQty}
                              </StatusToneBadge>
                            ) : (
                              <span className="text-muted-foreground">正常</span>
                            )}
                          </td>
                          <td className="px-2 py-1.5 text-right">
                            <Button
                              size="xs"
                              variant="ghost"
                              onClick={() =>
                                triggerBrowserDownload(
                                  buildMrpMaterialSourcesExportUrl(
                                    detail.run.id,
                                    s.materialCode,
                                  ),
                                )
                              }
                            >
                              <Download className="size-3" />
                              来源CSV
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <div className="py-12 text-center text-muted-foreground">
                暂无模拟结果，点击上方「执行 MRP 模拟」生成。
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
