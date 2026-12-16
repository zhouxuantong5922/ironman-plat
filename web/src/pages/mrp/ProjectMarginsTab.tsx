import {
  AlertCircle,
  Archive,
  ArchiveRestore,
  Calculator,
  Download,
  Play,
  RotateCcw,
  Users,
} from "lucide-react";
import { useState } from "react";
import { fmtMoney, fmtPct } from "../../api/gross-margin";
import {
  buildMrpMarginsExportUrl,
  type MrpOverviewParams,
  type MrpSortBy,
  type ProjectMarginRow,
  type RolePerspectiveKey,
  type SortOrder,
  triggerBrowserDownload,
  useArchiveBatchMutation,
  useArchiveProjectMutation,
  useMrpOverviewQuery,
} from "../../api/mrp";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Checkbox } from "#components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";
import { ProjectFormulaAuditDialog } from "./FormulaGuideDialog";
import { ROLE_PERSPECTIVES } from "./perspectives";
import { ProjectDrilldownDialog } from "./ProjectDrilldownDialog";

export function ProjectMarginsTab({
  onRunMrpForProject,
}: {
  readonly onRunMrpForProject: (targetCode: string) => void;
}) {
  const [perspective, setPerspective] =
    useState<RolePerspectiveKey>("executive");
  const [statusFilter, setStatusFilter] = useState("all");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [onlyBelowRedline, setOnlyBelowRedline] = useState(false);
  const [hasBom, setHasBom] = useState<boolean | null>(null);
  const [year, setYear] = useState("all");
  const [search, setSearch] = useState("");
  const [redlinePct, setRedlinePct] = useState("18");
  const [laborPct, setLaborPct] = useState("8");
  const [sortBy, setSortBy] = useState<MrpSortBy>("latest_order_date");
  const [sortOrder, setSortOrder] = useState<SortOrder>("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);

  const [selectedKeys, setSelectedKeys] = useState<readonly string[]>([]);
  const [drillKey, setDrillKey] = useState<string | null>(null);
  const [auditRow, setAuditRow] = useState<ProjectMarginRow | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<{
    keys: readonly string[];
    archived: boolean;
  } | null>(null);
  const [archiveNote, setArchiveNote] = useState("");

  const numRedline = Math.min(100, Math.max(0, Number(redlinePct) || 18));
  const numLabor = Math.min(100, Math.max(0, Number(laborPct) || 8));

  const queryParams: MrpOverviewParams = {
    perspective,
    status: statusFilter,
    include_archived: includeArchived,
    has_bom: hasBom,
    only_below_redline: onlyBelowRedline,
    year,
    search,
    time_bucket: "month",
    margin_redline_pct: numRedline,
    labor_overhead_pct: numLabor,
    sort_by: sortBy,
    sort_order: sortOrder,
    page,
    page_size: pageSize,
  };

  const overviewQuery = useMrpOverviewQuery(queryParams);
  const archiveOne = useArchiveProjectMutation();
  const archiveBatch = useArchiveBatchMutation();

  const data = overviewQuery.data;
  const rows = data?.rows ?? [];
  const activePerspective = ROLE_PERSPECTIVES.find(
    (p) => p.key === perspective,
  );

  const toggleSelect = (tk: string) => {
    setSelectedKeys((prev) =>
      prev.includes(tk) ? prev.filter((k) => k !== tk) : [...prev, tk],
    );
  };

  const handleConfirmArchive = async () => {
    if (!archiveTarget) return;
    if (archiveTarget.keys.length === 1) {
      await archiveOne.mutateAsync({
        targetKey: archiveTarget.keys[0],
        archived: archiveTarget.archived,
        archiveNote,
      });
    } else {
      await archiveBatch.mutateAsync({
        targetKeys: archiveTarget.keys,
        archived: archiveTarget.archived,
        archiveNote,
      });
    }
    setArchiveTarget(null);
    setArchiveNote("");
    setSelectedKeys([]);
  };

  return (
    <div className="space-y-4">
      {/* 5 大角色视角切换 */}
      <div className="grid gap-2 md:grid-cols-5">
        {ROLE_PERSPECTIVES.map((p) => {
          const active = perspective === p.key;
          const cnt = data?.perspectiveCounts?.[p.key];
          return (
            <button
              key={p.key}
              type="button"
              onClick={() => {
                setPerspective(p.key);
                setStatusFilter(p.defaultStatus);
                setPage(1);
              }}
              className={`rounded-xl border p-2.5 text-left text-xs transition-colors ${
                active
                  ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                  : "bg-card hover:bg-muted/30"
              }`}
            >
              <div className="flex items-center justify-between gap-1 font-semibold">
                <span className="flex items-center gap-1">
                  <Users className="size-3.5 text-primary" />
                  {p.label}
                </span>
                {cnt !== undefined && (
                  <span className="font-mono text-[11px] text-primary">
                    {cnt}
                  </span>
                )}
              </div>
              <p className="mt-1 line-clamp-2 text-[11px] text-muted-foreground">
                {p.focusSummary}
              </p>
            </button>
          );
        })}
      </div>

      {activePerspective && (
        <div className="rounded-xl border border-primary/20 bg-primary/5 px-3 py-2 text-xs text-muted-foreground">
          <strong className="text-foreground">
            {activePerspective.label}关注提示：
          </strong>
          {activePerspective.actionTips.join(" ｜ ")}
        </div>
      )}

      {/* 核心 KPI 卡 */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              匹配项目数 / 低于红线
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {(data?.kpis.totalProjectsAndOrders ?? 0).toLocaleString("zh-CN")}{" "}
              <span className="text-sm font-normal text-destructive">
                / {data?.kpis.belowRedlineCount ?? 0} 风险
              </span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              不含税总额 {fmtMoney(data?.kpis.totalRevenueExTax)}
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              阶段 1 预估综合毛利
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-primary">
              {fmtPct(data?.kpis.avgStage1MarginPct)}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              BOM 覆盖项目 {data?.kpis.bomCoverageParents ?? 0} 个
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              阶段 2 风险调整动态毛利
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-amber-600">
              {fmtPct(data?.kpis.avgStage2RiskMarginPct)}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              MOQ 呆滞风险 {fmtMoney(data?.kpis.totalObsolescenceRisk)}
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              阶段 3 财务实际毛利
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-emerald-600">
              {fmtPct(data?.kpis.avgStage3ActualMarginPct)}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              策略 {data?.kpis.policyCount ?? 0} 条 · 软预留{" "}
              {data?.kpis.activeReservationCount ?? 0} 条
            </p>
          </CardContent>
        </Card>
      </div>

      {/* 筛选、批量归档与导出 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm">
            项目三阶段毛利台账（共 {data?.totalMatched ?? 0} 项）
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            {selectedKeys.length > 0 && (
              <>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    setArchiveTarget({ keys: selectedKeys, archived: true })
                  }
                >
                  <Archive className="size-3.5" />
                  批量归档 ({selectedKeys.length})
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    setArchiveTarget({ keys: selectedKeys, archived: false })
                  }
                >
                  <ArchiveRestore className="size-3.5" />
                  批量取消归档
                </Button>
              </>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                triggerBrowserDownload(buildMrpMarginsExportUrl(queryParams))
              }
            >
              <Download className="size-3.5" />
              导出 CSV
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Input
              className="h-8 w-52 text-xs"
              placeholder="搜项目号 / 名称 / 客户 / 订单…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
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
              <option value="quoting">报价/待排产</option>
              <option value="in_progress">在制/履约中</option>
              <option value="delivered">已完工/已交付</option>
              <option value="obsolete">已作废/停滞</option>
              <option value="unassigned">未挂项目</option>
            </select>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={year}
              onChange={(e) => {
                setYear(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">全部年份</option>
              {(data?.availableYears ?? []).map((yr) => (
                <option key={yr} value={yr}>
                  {yr} 年
                </option>
              ))}
            </select>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={hasBom === null ? "all" : String(hasBom)}
              onChange={(e) => {
                setHasBom(
                  e.target.value === "all" ? null : e.target.value === "true",
                );
                setPage(1);
              }}
            >
              <option value="all">BOM：全部</option>
              <option value="true">仅有 BOM</option>
              <option value="false">仅无 BOM</option>
            </select>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={`${sortBy}:${sortOrder}`}
              onChange={(e) => {
                const [sb, so] = e.target.value.split(":") as [
                  MrpSortBy,
                  SortOrder,
                ];
                setSortBy(sb);
                setSortOrder(so);
              }}
            >
              <option value="latest_order_date:desc">按最新订单日 ↓</option>
              <option value="revenue_ex_tax:desc">按不含税收入 ↓</option>
              <option value="stage2_obs_cost:desc">按呆滞风险 ↓</option>
              <option value="stage3_actual_mat_cost:desc">按实际成本 ↓</option>
            </select>
            <label className="flex items-center gap-1 text-muted-foreground">
              红线%
              <Input
                type="number"
                className="h-8 w-14 text-xs"
                value={redlinePct}
                onChange={(e) => setRedlinePct(e.target.value)}
              />
            </label>
            <label className="flex items-center gap-1 text-muted-foreground">
              工费%
              <Input
                type="number"
                className="h-8 w-14 text-xs"
                value={laborPct}
                onChange={(e) => setLaborPct(e.target.value)}
              />
            </label>
            <label className="flex items-center gap-1 text-muted-foreground">
              <input
                type="checkbox"
                checked={onlyBelowRedline}
                onChange={(e) => {
                  setOnlyBelowRedline(e.target.checked);
                  setPage(1);
                }}
              />
              仅低红线
            </label>
            <label className="flex items-center gap-1 text-muted-foreground">
              <input
                type="checkbox"
                checked={includeArchived}
                onChange={(e) => {
                  setIncludeArchived(e.target.checked);
                  setPage(1);
                }}
              />
              含已归档
            </label>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setSearch("");
                setStatusFilter("all");
                setYear("all");
                setHasBom(null);
                setOnlyBelowRedline(false);
                setIncludeArchived(false);
                setPage(1);
              }}
            >
              <RotateCcw className="size-3.5" />
              重置
            </Button>
          </div>

          {overviewQuery.isError ? (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>项目毛利列表加载失败</AlertTitle>
              <AlertDescription>
                {overviewQuery.error instanceof Error
                  ? overviewQuery.error.message
                  : "请求异常"}
              </AlertDescription>
            </Alert>
          ) : overviewQuery.isLoading && rows.length === 0 ? (
            <div className="space-y-2">
              {Array.from({ length: 8 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : (
            <div className="max-h-[60vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[1120px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="w-8 px-2 py-2 text-center">选</th>
                    <th className="px-2 py-2">项目 / 客户</th>
                    <th className="px-2 py-2">状态</th>
                    <th className="px-2 py-2 text-right">不含税收入</th>
                    <th className="px-2 py-2 text-right">阶段1预估</th>
                    <th className="px-2 py-2 text-right">阶段2风险</th>
                    <th className="px-2 py-2 text-right">阶段3实际</th>
                    <th className="px-2 py-2">风险预警标签</th>
                    <th className="sticky right-0 z-20 bg-muted px-2 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]">
                      操作
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((r) => {
                    const checked = selectedKeys.includes(r.targetKey);
                    return (
                      <tr key={r.targetKey} className="hover:bg-muted/30">
                        <td className="px-2 py-2 text-center">
                          <Checkbox
                            checked={checked}
                            onCheckedChange={() => toggleSelect(r.targetKey)}
                          />
                        </td>
                        <td className="max-w-[230px] px-2 py-2">
                          <div className="truncate font-mono font-medium">
                            {r.projectCode || r.targetKey}
                          </div>
                          <div
                            className="truncate text-[11px] text-muted-foreground"
                            title={r.customerName}
                          >
                            {r.customerName} · {r.latestOrderDate || "—"}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2 py-2">
                          <StatusToneBadge
                            tone={
                              r.isArchived
                                ? "neutral"
                                : r.projectStatus === "delivered"
                                  ? "success"
                                  : "info"
                            }
                          >
                            {r.isArchived ? "已归档" : r.projectStatusLabel}
                          </StatusToneBadge>
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-right font-mono font-medium">
                          {fmtMoney(r.revenueExTax)}
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-right font-mono text-primary">
                          {fmtPct(r.stage1MarginPct)}
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-right font-mono text-amber-600">
                          {fmtPct(r.stage2RiskMarginPct)}
                        </td>
                        <td className="whitespace-nowrap px-2 py-2 text-right font-mono font-semibold text-emerald-600">
                          {fmtPct(r.stage3ActualMarginPct)}
                        </td>
                        <td className="px-2 py-2">
                          <div className="flex flex-wrap gap-1">
                            {r.warningTags.slice(0, 3).map((tag) => (
                              <StatusToneBadge key={tag} tone="warning">
                                {tag}
                              </StatusToneBadge>
                            ))}
                          </div>
                        </td>
                        <td className="sticky right-0 whitespace-nowrap bg-card px-2 py-2 text-right shadow-[-4px_0_8px_-4px_rgba(0,0,0,0.08)]">
                          <div className="inline-flex items-center gap-1">
                            <Button
                              size="xs"
                              variant="ghost"
                              onClick={() => setDrillKey(r.targetKey)}
                            >
                              钻取
                            </Button>
                            <Button
                              size="xs"
                              variant="ghost"
                              title="算式审计"
                              onClick={() => setAuditRow(r)}
                            >
                              <Calculator className="size-3" />
                            </Button>
                            <Button
                              size="xs"
                              variant="outline"
                              onClick={() =>
                                onRunMrpForProject(
                                  r.projectCode || r.targetKey,
                                )
                              }
                            >
                              <Play className="size-3" />
                              跑MRP
                            </Button>
                            <Button
                              size="xs"
                              variant="ghost"
                              title={r.isArchived ? "取消归档" : "归档"}
                              onClick={() =>
                                setArchiveTarget({
                                  keys: [r.targetKey],
                                  archived: !r.isArchived,
                                })
                              }
                            >
                              {r.isArchived ? (
                                <ArchiveRestore className="size-3" />
                              ) : (
                                <Archive className="size-3" />
                              )}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* 分页 */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
            <span>
              第 <strong>{data?.page ?? page}</strong> /{" "}
              <strong>{data?.totalPages ?? 1}</strong> 页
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
                disabled={page >= (data?.totalPages ?? 1)}
                onClick={() =>
                  setPage((p) => Math.min(data?.totalPages ?? 1, p + 1))
                }
              >
                下一页
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      <ProjectDrilldownDialog
        targetKey={drillKey}
        marginRedlinePct={numRedline}
        laborOverheadPct={numLabor}
        onClose={() => setDrillKey(null)}
      />

      <ProjectFormulaAuditDialog
        project={auditRow}
        onClose={() => setAuditRow(null)}
      />

      <Dialog
        open={Boolean(archiveTarget)}
        onOpenChange={(open) => {
          if (!open) setArchiveTarget(null);
        }}
      >
        <DialogContent className="max-w-md text-xs">
          <DialogHeader>
            <DialogTitle>
              {archiveTarget?.archived ? "确认归档项目" : "确认取消归档"}（
              {archiveTarget?.keys.length ?? 0} 项）
            </DialogTitle>
          </DialogHeader>
          {archiveTarget?.archived && (
            <label className="space-y-1">
              <span className="text-muted-foreground">归档备注（可选）</span>
              <Input
                className="h-8 text-xs"
                placeholder="如：已完成年度结算归档"
                value={archiveNote}
                onChange={(e) => setArchiveNote(e.target.value)}
              />
            </label>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setArchiveTarget(null)}>
              取消
            </Button>
            <Button
              disabled={archiveOne.isPending || archiveBatch.isPending}
              onClick={() => void handleConfirmArchive()}
            >
              确认
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
