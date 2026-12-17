import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FolderDown,
  Layers,
  Loader2,
  Play,
  Search,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  buildJoinExportJobFileUrl,
  fetchJoinExportJobApi,
  type JoinExportGeneratedFile,
  type JoinExportJobData,
  type JoinExportOrderReconcileSummary,
  type JoinExportPresetKey,
  type JoinExportPreviewData,
  previewJoinExportApi,
  startJoinExportJobApi,
  useJoinExportPresetsQuery,
} from "../../api/sync";
import { downloadWithAuth } from "../../lib/auth-http";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

function formatFileSize(bytes: number): string {
  if (bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function JoinExportDialog({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {open && <JoinExportDialogBody onClose={onClose} />}
    </Dialog>
  );
}

function JoinExportDialogBody({
  onClose,
}: {
  readonly onClose: () => void;
}) {
  const currentYear = useMemo(() => new Date().getFullYear(), []);
  const presetsQuery = useJoinExportPresetsQuery(true);
  const presets = presetsQuery.data ?? [];

  const [preset, setPreset] = useState<JoinExportPresetKey>("sales_order_bom");
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);
  const [projectCode, setProjectCode] = useState("");
  const [search, setSearch] = useState("");
  const [joinMode, setJoinMode] = useState<"left" | "inner">("left");
  const [partSize, setPartSize] = useState(45000);

  const [previewing, setPreviewing] = useState(false);
  const [startingJob, setStartingJob] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [preview, setPreview] = useState<JoinExportPreviewData | null>(null);
  const [job, setJob] = useState<JoinExportJobData | null>(null);
  const [showMissingPreview, setShowMissingPreview] = useState(false);

  const [downloadingKeys, setDownloadingKeys] = useState<Set<string>>(
    () => new Set(),
  );
  const [downloadedKeys, setDownloadedKeys] = useState<Set<string>>(
    () => new Set(),
  );
  const [downloadingAll, setDownloadingAll] = useState(false);

  const isJobRunning = job?.status === "running";

  // 轮询服务端多卷生成任务进度（每 800ms 刷新直至 completed / failed）
  useEffect(() => {
    if (!job || job.status !== "running") return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const latest = await fetchJoinExportJobApi(job.job_id);
        if (!cancelled) {
          setJob(latest);
        }
      } catch (err) {
        if (!cancelled) {
          setActionError(
            err instanceof Error ? err.message : "查询分卷生成进度失败",
          );
        }
      }
    }, 800);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [job]);

  const resetResults = () => {
    setPreview(null);
    setActionError(null);
  };

  const buildRequestPayload = () => ({
    preset,
    dateFrom: dateFrom || undefined,
    dateTo: dateTo || undefined,
    projectCode: projectCode.trim() || undefined,
    search: search.trim() || undefined,
    joinMode,
    partSize,
  });

  const handleStartGenerateVolumes = async () => {
    setStartingJob(true);
    setActionError(null);
    setDownloadedKeys(new Set());
    try {
      const created = await startJoinExportJobApi(buildRequestPayload());
      setJob(created);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "启动多卷生成任务失败",
      );
    } finally {
      setStartingJob(false);
    }
  };

  const handlePreviewOnly = async () => {
    setPreviewing(true);
    setActionError(null);
    try {
      const data = await previewJoinExportApi(buildRequestPayload());
      setPreview(data);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "预估联表导出范围失败",
      );
    } finally {
      setPreviewing(false);
    }
  };

  const handleDownloadFile = async (file: JoinExportGeneratedFile) => {
    if (!job) return;
    setActionError(null);
    setDownloadingKeys((prev) => new Set(prev).add(file.file_key));
    try {
      const url = buildJoinExportJobFileUrl(job.job_id, file.file_key);
      await downloadWithAuth(url, file.filename);
      setDownloadedKeys((prev) => new Set(prev).add(file.file_key));
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : `下载 ${file.filename} 失败`,
      );
    } finally {
      setDownloadingKeys((prev) => {
        const next = new Set(prev);
        next.delete(file.file_key);
        return next;
      });
    }
  };

  const volumeFiles = useMemo(
    () => (job?.files ?? []).filter((f) => f.kind === "volume"),
    [job?.files],
  );
  const reconcileFile = useMemo(
    () => (job?.files ?? []).find((f) => f.kind === "reconcile") ?? null,
    [job?.files],
  );

  const handleDownloadAllVolumes = async () => {
    if (!job || volumeFiles.length === 0) return;
    setDownloadingAll(true);
    setActionError(null);
    try {
      for (const vf of volumeFiles) {
        await handleDownloadFile(vf);
        // 间隔 250ms 防止浏览器拦截连续多文件下载弹窗
        await new Promise((r) => window.setTimeout(r, 250));
      }
    } finally {
      setDownloadingAll(false);
    }
  };

  const activeReconcile: JoinExportOrderReconcileSummary | null =
    job?.reconciliation ?? preview?.reconciliation ?? null;
  const activeStats = job && (job.status === "completed" || job.total_rows > 0)
    ? {
        columnCount: job.column_count,
        leftCount: job.left_count,
        matchedLeftCount: job.matched_left_count,
        unmatchedLeftCount: job.unmatched_left_count,
        totalRows: job.total_rows,
        totalParts: job.total_parts,
        partSize: job.part_size,
      }
    : preview
      ? {
          columnCount: preview.column_count,
          leftCount: preview.left_count,
          matchedLeftCount: preview.matched_left_count,
          unmatchedLeftCount: preview.unmatched_left_count,
          totalRows: preview.total_rows,
          totalParts: preview.total_parts,
          partSize: preview.part_size,
        }
      : null;

  return (
    <DialogContent
      showCloseButton={false}
      className="flex h-[90vh] w-[96vw] flex-col gap-3.5 overflow-hidden p-5 sm:max-w-[min(96vw,1440px)]"
    >
      <DialogHeader className="shrink-0">
        <DialogTitle className="flex items-center gap-2">
          <FileSpreadsheet className="size-5 text-primary" />
          组合关联多卷导出与核对向导（UTF-8 BOM CSV · 自动按 45,000 行分卷）
        </DialogTitle>
        <DialogDescription>
          沿用原版 71 列「销售订单 × BOM」等完整业务关联规则；点击「开始生成分卷文件」后自动按
          45,000 行/卷生成多个 CSV 文件并同步输出订单×BOM关联差异核对报告，生成完成后即可逐卷或一键全部下载。
        </DialogDescription>
      </DialogHeader>

      <div className="min-h-0 flex-1 space-y-3.5 overflow-auto pr-1 text-xs">
        {/* 1. 组合预设 */}
        <div className="space-y-2">
          <div className="font-semibold text-foreground">
            第一步：选择多表关联组合预设
          </div>
          <div className="grid gap-2 md:grid-cols-2">
            {presets.map((p) => {
              const selected = preset === p.key;
              return (
                <button
                  key={p.key}
                  type="button"
                  disabled={isJobRunning}
                  onClick={() => {
                    setPreset(p.key);
                    setPartSize(p.default_part_size || 45000);
                    resetResults();
                  }}
                  className={`rounded-xl border p-3 text-left transition-colors ${
                    selected
                      ? "border-primary bg-primary/5 ring-1 ring-primary/30"
                      : "bg-card hover:bg-muted/30"
                  } ${isJobRunning ? "cursor-not-allowed opacity-70" : ""}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      {p.title}
                    </span>
                    <StatusToneBadge tone={selected ? "info" : "neutral"}>
                      {p.column_count} 列中文表头
                    </StatusToneBadge>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                    {p.join_rule}
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {p.description}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* 2. 筛选条件与开始生成按钮 */}
        <div className="space-y-2.5 rounded-xl border bg-muted/20 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-foreground">
              第二步：设定筛选范围与分卷行数（默认 45,000 行/卷）
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-muted-foreground">快捷日期：</span>
              <Button
                type="button"
                size="xs"
                variant="outline"
                disabled={isJobRunning}
                onClick={() => {
                  setDateFrom(`${currentYear}-01-01`);
                  setDateTo(`${currentYear}-12-31`);
                  resetResults();
                }}
              >
                {currentYear} 全年
              </Button>
              <Button
                type="button"
                size="xs"
                variant="outline"
                disabled={isJobRunning}
                onClick={() => {
                  setDateFrom(`${currentYear - 1}-01-01`);
                  setDateTo(`${currentYear}-12-31`);
                  resetResults();
                }}
              >
                {currentYear - 1}~{currentYear} 两年
              </Button>
              <Button
                type="button"
                size="xs"
                variant="ghost"
                disabled={isJobRunning}
                onClick={() => {
                  setDateFrom("");
                  setDateTo("");
                  resetResults();
                }}
              >
                不限日期
              </Button>
            </div>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            <label className="space-y-1">
              <span className="text-muted-foreground">起始单据日期</span>
              <Input
                type="date"
                className="h-8 text-xs"
                disabled={isJobRunning}
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  resetResults();
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">截止单据日期</span>
              <Input
                type="date"
                className="h-8 text-xs"
                disabled={isJobRunning}
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  resetResults();
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">项目编码（可选）</span>
              <Input
                className="h-8 font-mono text-xs"
                placeholder="如 IMX2610..."
                disabled={isJobRunning}
                value={projectCode}
                onChange={(e) => {
                  setProjectCode(e.target.value);
                  resetResults();
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">关键词（单号/客户/物料）</span>
              <Input
                className="h-8 text-xs"
                placeholder="支持单据编号、客户或物料模糊搜索"
                disabled={isJobRunning}
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  resetResults();
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">关联连接方式</span>
              <select
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                disabled={isJobRunning}
                value={joinMode}
                onChange={(e) => {
                  setJoinMode(e.target.value === "inner" ? "inner" : "left");
                  resetResults();
                }}
              >
                <option value="left">LEFT JOIN（保留无 BOM/未匹配主单行）</option>
                <option value="inner">INNER JOIN（仅导出成功匹配关联行）</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">自动分卷单卷行数</span>
              <select
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                disabled={isJobRunning}
                value={partSize}
                onChange={(e) => {
                  setPartSize(Number(e.target.value) || 45000);
                  resetResults();
                }}
              >
                <option value={20000}>20,000 行 / 卷</option>
                <option value={45000}>45,000 行 / 卷（推荐标准分卷）</option>
                <option value={49000}>49,000 行 / 卷（接近 5 万行上限）</option>
              </select>
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Button
              size="sm"
              disabled={startingJob || isJobRunning || previewing}
              onClick={() => void handleStartGenerateVolumes()}
            >
              {startingJob || isJobRunning ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Play className="size-3.5" />
              )}
              {isJobRunning
                ? `正在生成分卷文件 (${job.progress_pct}%)…`
                : `开始生成分卷文件（${partSize.toLocaleString("zh-CN")} 行/卷）`}
            </Button>

            <Button
              size="sm"
              variant="outline"
              disabled={previewing || startingJob || isJobRunning}
              onClick={() => void handlePreviewOnly()}
            >
              {previewing ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Search className="size-3.5" />
              )}
              {previewing ? "正在快速核对关联范围…" : "仅预估行数与关联覆盖"}
            </Button>
          </div>
        </div>

        {actionError && (
          <Alert variant="destructive">
            <AlertCircle className="size-4" />
            <AlertTitle>操作异常</AlertTitle>
            <AlertDescription>{actionError}</AlertDescription>
          </Alert>
        )}

        {/* 3. 实时生成进度条 */}
        {job && (
          <div
            className={`space-y-2.5 rounded-xl border p-3.5 ${
              job.status === "failed"
                ? "border-destructive/50 bg-destructive/5"
                : job.status === "completed"
                  ? "border-emerald-300 bg-emerald-50/60 dark:border-emerald-800 dark:bg-emerald-950/25"
                  : "border-primary/40 bg-primary/5"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-foreground">
                {job.status === "running" ? (
                  <Loader2 className="size-4 animate-spin text-primary" />
                ) : job.status === "completed" ? (
                  <CheckCircle2 className="size-4 text-emerald-600" />
                ) : (
                  <AlertCircle className="size-4 text-destructive" />
                )}
                <span>
                  {job.status === "running"
                    ? "第三步：正在后台关联并自动切分生成多卷 CSV 文件…"
                    : job.status === "completed"
                      ? "第三步：多卷 CSV 文件与关联核对报告已生成就绪"
                      : "分卷生成失败"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {job.total_parts > 0 && (
                  <Badge variant="outline" className="font-mono">
                    分卷进度 {job.completed_parts} / {job.total_parts} 卷
                  </Badge>
                )}
                <Badge
                  variant={job.status === "completed" ? "secondary" : "default"}
                  className="font-mono"
                >
                  {job.progress_pct}%
                </Badge>
              </div>
            </div>

            <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  job.status === "completed"
                    ? "bg-emerald-600"
                    : job.status === "failed"
                      ? "bg-destructive"
                      : "bg-primary"
                }`}
                style={{ width: `${job.progress_pct}%` }}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
              <span>{job.stage_label}</span>
              {job.total_rows > 0 && (
                <span className="font-mono">
                  已写入 {job.generated_rows.toLocaleString("zh-CN")} /{" "}
                  {job.total_rows.toLocaleString("zh-CN")} 行
                </span>
              )}
            </div>
          </div>
        )}

        {/* 4. 订单 × BOM 关联核对汇总卡片（解决“只看到 BOM 看不到与销售订单关联情况”） */}
        {(activeStats || activeReconcile) && (
          <div className="space-y-2.5 rounded-xl border bg-card p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-foreground">
                主表 × 关联表（订单与 BOM）匹配核对汇总
              </span>
              {activeStats && (
                <StatusToneBadge tone="info">
                  {activeStats.columnCount} 列中文表头 · 共{" "}
                  {activeStats.totalParts} 卷（≤
                  {activeStats.partSize.toLocaleString("zh-CN")} 行/卷）
                </StatusToneBadge>
              )}
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              {activeReconcile && (
                <>
                  <div className="rounded-lg border bg-muted/20 p-2.5">
                    <div className="text-[11px] text-muted-foreground">
                      去重主单（订单号）总数
                    </div>
                    <div className="mt-0.5 text-base font-bold font-mono">
                      {activeReconcile.unique_order_count.toLocaleString("zh-CN")}{" "}
                      <span className="text-xs font-normal text-muted-foreground">
                        单
                      </span>
                    </div>
                    {activeStats && (
                      <div className="text-[11px] text-muted-foreground">
                        对应主表明细 {activeStats.leftCount.toLocaleString("zh-CN")} 行
                      </div>
                    )}
                  </div>

                  <div className="rounded-lg border bg-emerald-50/50 p-2.5 dark:bg-emerald-950/20">
                    <div className="text-[11px] text-muted-foreground">
                      已成功匹配 BOM/关联的订单数
                    </div>
                    <div className="mt-0.5 text-base font-bold font-mono text-emerald-700 dark:text-emerald-400">
                      {activeReconcile.matched_order_count.toLocaleString("zh-CN")}{" "}
                      <span className="text-xs font-normal">单</span>
                    </div>
                    {activeStats && (
                      <div className="text-[11px] text-muted-foreground">
                        命中明细 {activeStats.matchedLeftCount.toLocaleString("zh-CN")} 行
                      </div>
                    )}
                  </div>

                  <div className="rounded-lg border border-amber-300/70 bg-amber-50/60 p-2.5 dark:border-amber-800 dark:bg-amber-950/25">
                    <div className="text-[11px] text-amber-900 dark:text-amber-300">
                      【重点差异】缺失 BOM/关联订单数
                    </div>
                    <div className="mt-0.5 text-base font-bold font-mono text-amber-700 dark:text-amber-400">
                      {activeReconcile.missing_order_count.toLocaleString("zh-CN")}{" "}
                      <span className="text-xs font-normal">单</span>
                    </div>
                    {activeStats && (
                      <div className="text-[11px] text-muted-foreground">
                        未命中明细 {activeStats.unmatchedLeftCount.toLocaleString("zh-CN")} 行
                      </div>
                    )}
                  </div>
                </>
              )}

              {activeStats && (
                <div className="rounded-lg border bg-primary/5 p-2.5">
                  <div className="text-[11px] text-muted-foreground">
                    关联展开导出总行数
                  </div>
                  <div className="mt-0.5 text-base font-bold font-mono text-primary">
                    {activeStats.totalRows.toLocaleString("zh-CN")}{" "}
                    <span className="text-xs font-normal">行</span>
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    自动切分为 {activeStats.totalParts} 个 CSV 分卷文件
                  </div>
                </div>
              )}
            </div>

            {activeReconcile &&
              activeReconcile.missing_sample_orders.length > 0 && (
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() => setShowMissingPreview((v) => !v)}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-700 hover:underline dark:text-amber-400"
                  >
                    {showMissingPreview ? (
                      <ChevronUp className="size-3.5" />
                    ) : (
                      <ChevronDown className="size-3.5" />
                    )}
                    {showMissingPreview
                      ? "收起缺失 BOM/关联的主单抽样预览"
                      : `展开查看前 ${activeReconcile.missing_sample_orders.length} 张缺失 BOM/关联的订单预览（全量明细可在下方核对文件下载）`}
                  </button>

                  {showMissingPreview && (
                    <div className="mt-2 max-h-44 overflow-auto rounded-lg border bg-background">
                      <table className="w-full text-left text-[11px]">
                        <thead className="sticky top-0 bg-muted/80 text-muted-foreground">
                          <tr>
                            <th className="px-2.5 py-1.5">单据编号</th>
                            <th className="px-2.5 py-1.5">单据日期</th>
                            <th className="px-2.5 py-1.5">状态</th>
                            <th className="px-2.5 py-1.5">客户/往来单位</th>
                            <th className="px-2.5 py-1.5">项目编码</th>
                            <th className="px-2.5 py-1.5">商品编码</th>
                            <th className="px-2.5 py-1.5 text-right">含税金额</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y">
                          {activeReconcile.missing_sample_orders.map((o, idx) => (
                            <tr key={`${o.doc_code ?? idx}`} className="hover:bg-muted/30">
                              <td className="px-2.5 py-1.5 font-mono font-medium">
                                {o.doc_code || "—"}
                              </td>
                              <td className="px-2.5 py-1.5 font-mono">
                                {o.doc_date || "—"}
                              </td>
                              <td className="px-2.5 py-1.5">{o.status || "—"}</td>
                              <td className="max-w-[180px] truncate px-2.5 py-1.5">
                                {o.partner_name || "—"}
                              </td>
                              <td className="px-2.5 py-1.5 font-mono">
                                {o.project_code || "—"}
                              </td>
                              <td className="px-2.5 py-1.5 font-mono">
                                {o.material_code || "—"}
                              </td>
                              <td className="px-2.5 py-1.5 text-right font-mono">
                                {(o.amount ?? 0).toLocaleString("zh-CN", {
                                  minimumFractionDigits: 2,
                                  maximumFractionDigits: 2,
                                })}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
          </div>
        )}

        {/* 5. 已产生分卷 CSV 文件下载清单 */}
        {job && volumeFiles.length > 0 && (
          <div className="space-y-2.5 rounded-xl border border-primary/30 bg-primary/5 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-foreground">
                <FileCheck2 className="size-4 text-primary" />
                <span>
                  已生成分卷文件列表（共 {volumeFiles.length} 卷 CSV 文件，每卷 ≤{" "}
                  {job.part_size.toLocaleString("zh-CN")} 行）
                </span>
              </div>

              {volumeFiles.length > 1 && (
                <Button
                  size="sm"
                  disabled={downloadingAll || isJobRunning}
                  onClick={() => void handleDownloadAllVolumes()}
                >
                  {downloadingAll ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <FolderDown className="size-3.5" />
                  )}
                  {downloadingAll
                    ? "正在依次下载全部文件…"
                    : `一键依次下载全部 (${volumeFiles.length} 卷)`}
                </Button>
              )}
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              {volumeFiles.map((vf) => {
                const isBusy = downloadingKeys.has(vf.file_key);
                const isDone = downloadedKeys.has(vf.file_key);
                return (
                  <div
                    key={vf.file_key}
                    className="flex items-center justify-between gap-2.5 rounded-lg border bg-background p-2.5 shadow-2xs"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex items-center gap-1.5">
                        <Badge variant="secondary" data-size="sm" className="shrink-0 font-mono">
                          第 {vf.part} 卷
                        </Badge>
                        <span
                          className="truncate font-medium text-foreground"
                          title={vf.filename}
                        >
                          {vf.filename}
                        </span>
                      </div>
                      <div className="font-mono text-[11px] text-muted-foreground">
                        第 {vf.from_row.toLocaleString("zh-CN")} ~{" "}
                        {vf.to_row.toLocaleString("zh-CN")} 行 · 共{" "}
                        <strong className="text-foreground">
                          {vf.row_count.toLocaleString("zh-CN")}
                        </strong>{" "}
                        行 · {formatFileSize(vf.size_bytes)}
                      </div>
                    </div>

                    <Button
                      size="sm"
                      variant={isDone ? "outline" : "default"}
                      className="shrink-0"
                      disabled={isBusy}
                      onClick={() => void handleDownloadFile(vf)}
                    >
                      {isBusy ? (
                        <Loader2 className="size-3.5 animate-spin" />
                      ) : isDone ? (
                        <CheckCircle2 className="size-3.5 text-emerald-600" />
                      ) : (
                        <Download className="size-3.5" />
                      )}
                      {isBusy ? "下载中…" : isDone ? "重新下载" : "下载此卷"}
                    </Button>
                  </div>
                );
              })}
            </div>

            {/* 关联差异核对附属报告下载 */}
            {reconcileFile && (
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300/80 bg-amber-50/70 p-2.5 dark:border-amber-800 dark:bg-amber-950/30">
                <div className="min-w-0 space-y-0.5">
                  <div className="flex items-center gap-1.5">
                    <Badge
                      variant="outline"
                      data-size="sm"
                      className="border-amber-500 text-amber-800 dark:text-amber-300"
                    >
                      关联核对报告
                    </Badge>
                    <span className="truncate font-medium text-foreground">
                      {reconcileFile.filename}
                    </span>
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    含主表与 BOM/关联表核对汇总及{" "}
                    <strong>
                      {reconcileFile.row_count.toLocaleString("zh-CN")}
                    </strong>{" "}
                    张缺失关联（无 BOM）主单完整明细 ·{" "}
                    {formatFileSize(reconcileFile.size_bytes)}
                  </div>
                </div>

                <Button
                  size="sm"
                  variant="outline"
                  disabled={downloadingKeys.has(reconcileFile.file_key)}
                  onClick={() => void handleDownloadFile(reconcileFile)}
                >
                  {downloadingKeys.has(reconcileFile.file_key) ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Download className="size-3.5" />
                  )}
                  下载差异核对明细
                </Button>
              </div>
            )}
          </div>
        )}

        {/* 仅点击预估、尚未点“开始生成”时的引导提示 */}
        {preview && !job && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-primary/40 bg-primary/5 p-3">
            <span className="text-muted-foreground">
              预估完成：展开总计{" "}
              <strong className="text-primary">
                {preview.total_rows.toLocaleString("zh-CN")}
              </strong>{" "}
              行，将自动按 {preview.part_size.toLocaleString("zh-CN")} 行/卷生成{" "}
              <strong>{preview.total_parts}</strong> 个 CSV 文件。
            </span>
            {preview.total_rows > 0 && (
              <Button
                size="sm"
                onClick={() => void handleStartGenerateVolumes()}
              >
                <Play className="size-3.5" />
                立即开始生成 {preview.total_parts} 个分卷文件
              </Button>
            )}
          </div>
        )}
      </div>

      <DialogFooter className="shrink-0 items-center border-t pt-3 sm:justify-between">
        <span className="flex items-center gap-1 text-xs text-muted-foreground">
          <Layers className="size-3.5" />
          UTF-8 BOM CSV 格式，Windows Excel 双击直接打开无乱码；包含完整「单据编号」与
          BOM 明细列。
        </span>
        <Button variant="outline" onClick={onClose}>
          关闭
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
