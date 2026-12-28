import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  createBatchReconcileJobApi,
  fetchReconcileJobApi,
  type SyncBatchReconcileResultPayload,
  type SyncBatchReconcileScope,
  type SyncBatchReconcileUnitResult,
  type SyncReconcileJobItem,
} from "../../api/sync";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

const REMOTE_STATUS_LABELS: Record<string, string> = {
  completed: "API 已复核",
  skipped_period_scoped: "按期切片保护",
  skipped_non_live: "Mock 跳过远端",
  skipped_no_anchor: "无待查锚点",
  skipped_incomplete_scan: "半截页保护跳过",
  skipped_empty_guard: "空返回保护跳过",
  skipped: "仅本地扫描",
  error: "执行异常",
};

interface BatchReconcileDialogProps {
  readonly open: boolean;
  readonly selectedDomains: readonly string[];
  readonly diffCount: number;
  readonly reconcilableCount: number;
  readonly onClose: () => void;
  readonly onChanged: () => void;
}

export function BatchReconcileDialog({
  open,
  selectedDomains,
  diffCount,
  reconcilableCount,
  onClose,
  onChanged,
}: BatchReconcileDialogProps) {
  const [scope, setScope] = useState<SyncBatchReconcileScope>("diff_only");
  const [remoteVerify, setRemoteVerify] = useState(true);
  const [onlyShowAnomalies, setOnlyShowAnomalies] = useState(true);
  const [activeJob, setActiveJob] = useState<SyncReconcileJobItem | null>(null);
  const [previewPayload, setPreviewPayload] =
    useState<SyncBatchReconcileResultPayload | null>(null);
  const [execPayload, setExecPayload] =
    useState<SyncBatchReconcileResultPayload | null>(null);
  const [busyMode, setBusyMode] = useState<"preview" | "soft" | "purge" | null>(
    null,
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [checkedUnits, setCheckedUnits] = useState<Set<string>>(() => new Set());
  const [confirmingPurge, setConfirmingPurge] = useState(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const pollBatchJob = useCallback(
    async (jobId: string): Promise<SyncReconcileJobItem> => {
      for (let i = 0; i < 900; i += 1) {
        const latest = await fetchReconcileJobApi(jobId);
        if (!mountedRef.current) return latest;
        setActiveJob(latest);
        if (latest.status === "succeeded" || latest.status === "failed") {
          return latest;
        }
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
      }
      throw new Error("批量对账任务仍在后台运行中，请稍后重新打开查看结果");
    },
    [],
  );

  const runBatchPreview = useCallback(
    async (
      targetScope: SyncBatchReconcileScope,
      verify: boolean,
      explicitKeys?: readonly string[],
    ) => {
      setBusyMode("preview");
      setErrorMsg(null);
      setExecPayload(null);
      setConfirmingPurge(false);
      try {
        const created = await createBatchReconcileJobApi({
          scope: targetScope,
          unit_keys: targetScope === "selected" ? explicitKeys : undefined,
          job_type: "preview",
          remote_verify: verify,
          purge_days: 0,
        });
        if (!mountedRef.current) return;
        setActiveJob(created);
        const done = await pollBatchJob(created.id);
        if (!mountedRef.current) return;
        if (done.status === "failed") {
          throw new Error(done.error_message || "批量对账预演失败");
        }
        const data =
          (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??
          null;
        setPreviewPayload(data);
        const autoChecked = new Set<string>();
        for (const u of data?.units ?? []) {
          if (u.total_anomalies > 0 || u.soft_deleted_total > 0) {
            autoChecked.add(u.unit_key);
          }
        }
        setCheckedUnits(autoChecked);
      } catch (err) {
        if (!mountedRef.current) return;
        setPreviewPayload(null);
        setCheckedUnits(new Set());
        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");
      } finally {
        if (mountedRef.current) {
          setBusyMode(null);
        }
      }
    },
    [pollBatchJob],
  );

  useEffect(() => {
    if (!open) return;
    const initScope: SyncBatchReconcileScope =
      selectedDomains.length > 0 ? "selected" : "diff_only";
    setScope(initScope);
    setRemoteVerify(true);
    setOnlyShowAnomalies(true);
    setConfirmingPurge(false);
    void runBatchPreview(initScope, true, selectedDomains);
  }, [open, runBatchPreview, selectedDomains]);

  const allUnits = previewPayload?.units ?? [];
  const anomalyUnits = useMemo(
    () =>
      allUnits.filter(
        (u) => u.total_anomalies > 0 || u.soft_deleted_total > 0 || Boolean(u.error),
      ),
    [allUnits],
  );
  const displayedUnits = useMemo(
    () =>
      onlyShowAnomalies && anomalyUnits.length > 0 ? anomalyUnits : allUnits,
    [allUnits, anomalyUnits, onlyShowAnomalies],
  );

  const checkedUnitRows = useMemo(
    () => allUnits.filter((u) => checkedUnits.has(u.unit_key)),
    [allUnits, checkedUnits],
  );
  const checkedNewAnomalies = useMemo(
    () => checkedUnitRows.reduce((acc, u) => acc + u.total_anomalies, 0),
    [checkedUnitRows],
  );
  const checkedPurgeTotal = useMemo(
    () =>
      checkedUnitRows.reduce(
        (acc, u) => acc + u.total_anomalies + u.soft_deleted_total,
        0,
      ),
    [checkedUnitRows],
  );

  const toggleUnit = (unitKey: string) => {
    setConfirmingPurge(false);
    setCheckedUnits((prev) => {
      const next = new Set(prev);
      if (next.has(unitKey)) next.delete(unitKey);
      else next.add(unitKey);
      return next;
    });
  };

  const toggleAllAnomalies = () => {
    setConfirmingPurge(false);
    const selectable = anomalyUnits
      .filter((u) => u.total_anomalies > 0 || u.soft_deleted_total > 0)
      .map((u) => u.unit_key);
    const allSelected =
      selectable.length > 0 && selectable.every((k) => checkedUnits.has(k));
    setCheckedUnits(allSelected ? new Set() : new Set(selectable));
  };

  const handleExecute = async (mode: "soft" | "purge") => {
    const targetKeys = checkedUnitRows.map((u) => u.unit_key);
    if (targetKeys.length === 0 || busyMode !== null) return;
    setBusyMode(mode);
    setErrorMsg(null);
    setConfirmingPurge(false);
    try {
      const created = await createBatchReconcileJobApi({
        scope: "selected",
        unit_keys: targetKeys,
        job_type: mode,
        remote_verify: remoteVerify,
        purge_days: 0,
      });
      setActiveJob(created);
      const done = await pollBatchJob(created.id);
      if (done.status === "failed") {
        throw new Error(done.error_message || "批量对账清理执行失败");
      }
      const data =
        (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??
        null;
      setExecPayload(data);
      onChanged();
      await runBatchPreview(
        scope,
        remoteVerify,
        scope === "selected" ? selectedDomains : undefined,
      );
      if (data) {
        setExecPayload(data);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "批量对账清理执行失败");
    } finally {
      if (mountedRef.current) {
        setBusyMode(null);
      }
    }
  };

  if (!open) return null;

  const isRunning = busyMode !== null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-background shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b px-5 py-3.5">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <ShieldAlert className="size-4 text-amber-600" />
              <h3 className="text-base font-semibold">
                白天差异 · 一键批量对账与物理清理工作台
              </h3>
              <Badge variant="outline" className="font-mono text-[11px]">
                夜间 18:00–08:00 已开启「同步一表 → 自动对账清理一表」免确认闭环
              </Badge>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              夜间同步数据由后台自动 API 对账并当场物理清理；本工作台专用于白天业务变更产生差异时的快速批量排查或全库一键清理，告别逐表点击。
            </p>
          </div>
          <Button
            size="icon"
            variant="ghost"
            onClick={onClose}
            disabled={busyMode === "soft" || busyMode === "purge"}
          >
            <X className="size-4" />
          </Button>
        </div>

        {/* Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2.5 border-b bg-muted/30 px-5 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium text-muted-foreground">扫描范围：</span>
            <Button
              size="xs"
              variant={scope === "diff_only" ? "default" : "outline"}
              disabled={isRunning}
              onClick={() => {
                setScope("diff_only");
                void runBatchPreview("diff_only", remoteVerify);
              }}
            >
              白天差异/待清理表 ({diffCount})
            </Button>
            <Button
              size="xs"
              variant={scope === "all" ? "default" : "outline"}
              disabled={isRunning}
              onClick={() => {
                setScope("all");
                void runBatchPreview("all", remoteVerify);
              }}
            >
              全库业务表 ({reconcilableCount})
            </Button>
            <Button
              size="xs"
              variant={scope === "selected" ? "default" : "outline"}
              disabled={isRunning || selectedDomains.length === 0}
              onClick={() => {
                setScope("selected");
                void runBatchPreview("selected", remoteVerify, selectedDomains);
              }}
            >
              列表已勾选表 ({selectedDomains.length})
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex cursor-pointer items-center gap-1.5 select-none">
              <input
                type="checkbox"
                className="size-3.5 accent-primary"
                checked={remoteVerify}
                disabled={isRunning}
                onChange={(e) => {
                  const next = e.target.checked;
                  setRemoteVerify(next);
                  void runBatchPreview(
                    scope,
                    next,
                    scope === "selected" ? selectedDomains : undefined,
                  );
                }}
              />
              <span>
                调用远端 OpenAPI 复核「远端已删单」
                <span className="text-muted-foreground">
                  （按期凭证表自动受切片禁删保护）
                </span>
              </span>
            </label>
            <Button
              size="xs"
              variant="outline"
              disabled={isRunning}
              onClick={() =>
                void runBatchPreview(
                  scope,
                  remoteVerify,
                  scope === "selected" ? selectedDomains : undefined,
                )
              }
            >
              <RefreshCw
                className={`size-3.5 ${busyMode === "preview" ? "animate-spin" : ""}`}
              />
              重新扫描预演
            </Button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-3.5 text-xs">
          {/* Async Progress Bar */}
          {isRunning && activeJob && (
            <div className="space-y-1.5 rounded-xl border border-primary/40 bg-primary/5 px-3.5 py-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 font-medium text-primary">
                  <Loader2 className="size-3.5 animate-spin" />
                  {activeJob.progress_stage || "正在后台批量扫描与对账..."}
                </span>
                <span className="font-mono text-[11px] font-semibold">
                  {activeJob.progress_pct}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary transition-all duration-300"
                  style={{ width: `${activeJob.progress_pct}%` }}
                />
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">
              <AlertTriangle className="size-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {execPayload && !isRunning && (
            <div className="flex items-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300">
              <CheckCircle2 className="size-4 shrink-0 text-emerald-600" />
              <span>{execPayload.message}</span>
            </div>
          )}

          {previewPayload && (
            <>
              {/* KPI Strip */}
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
                <div className="rounded-lg border bg-muted/20 px-3 py-2">
                  <div className="text-[11px] text-muted-foreground">已扫描表</div>
                  <div className="mt-0.5 text-sm font-semibold">
                    {previewPayload.total_units} 张
                  </div>
                </div>
                <div className="rounded-lg border bg-muted/20 px-3 py-2">
                  <div className="text-[11px] text-muted-foreground">检出异常表</div>
                  <div className="mt-0.5 text-sm font-semibold text-amber-600">
                    {previewPayload.anomaly_units_count} 张
                  </div>
                </div>
                <div className="rounded-lg border bg-amber-50/50 px-3 py-2 dark:bg-amber-950/20">
                  <div className="text-[11px] text-muted-foreground">无锚点孤单</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-amber-700 dark:text-amber-300">
                    {previewPayload.totals.orphan.toLocaleString("zh-CN")}
                  </div>
                </div>
                <div className="rounded-lg border bg-rose-50/50 px-3 py-2 dark:bg-rose-950/20">
                  <div className="text-[11px] text-muted-foreground">远端已删单</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-rose-700 dark:text-rose-300">
                    {previewPayload.totals.deleted_remote.toLocaleString("zh-CN")}
                  </div>
                </div>
                <div className="rounded-lg border bg-sky-50/50 px-3 py-2 dark:bg-sky-950/20">
                  <div className="text-[11px] text-muted-foreground">历史重复行</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-sky-700 dark:text-sky-300">
                    {previewPayload.totals.duplicate.toLocaleString("zh-CN")}
                  </div>
                </div>
                <div className="rounded-lg border bg-muted/30 px-3 py-2">
                  <div className="text-[11px] text-muted-foreground">已在隔离池</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold">
                    {previewPayload.totals.soft_deleted_total.toLocaleString("zh-CN")}
                  </div>
                </div>
              </div>

              {/* Filter header */}
              {allUnits.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-muted-foreground">
                    {previewPayload.message}
                  </span>
                  {allUnits.length > anomalyUnits.length && anomalyUnits.length > 0 && (
                    <label className="flex cursor-pointer items-center gap-1.5 select-none">
                      <input
                        type="checkbox"
                        className="size-3.5 accent-primary"
                        checked={onlyShowAnomalies}
                        onChange={(e) => setOnlyShowAnomalies(e.target.checked)}
                      />
                      <span>
                        仅显示有待处理项的表 ({anomalyUnits.length}/{allUnits.length})
                      </span>
                    </label>
                  )}
                </div>
              )}

              {/* Units Table */}
              {displayedUnits.length === 0 ? (
                <div className="flex flex-col items-center justify-center rounded-xl border border-dashed py-10 text-muted-foreground">
                  <CheckCircle2 className="mb-2 size-7 text-emerald-600" />
                  <p className="font-medium text-foreground">
                    当前范围内所有业务表均与源端口径对齐，无重复行、孤单或待清理记录
                  </p>
                </div>
              ) : (
                <div className="overflow-x-auto rounded-xl border">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b bg-muted/40 text-[11px] text-muted-foreground">
                        <th className="w-9 px-2.5 py-2 text-center">
                          <input
                            type="checkbox"
                            className="size-3.5 accent-primary"
                            checked={
                              anomalyUnits.length > 0 &&
                              anomalyUnits
                                .filter(
                                  (u) =>
                                    u.total_anomalies > 0 ||
                                    u.soft_deleted_total > 0,
                                )
                                .every((u) => checkedUnits.has(u.unit_key))
                            }
                            disabled={isRunning || anomalyUnits.length === 0}
                            onChange={toggleAllAnomalies}
                          />
                        </th>
                        <th className="px-3 py-2">业务表</th>
                        <th className="px-2.5 py-2 text-right">当前活跃行</th>
                        <th className="px-2.5 py-2 text-right">无锚点孤单</th>
                        <th className="px-2.5 py-2 text-right">远端已删</th>
                        <th className="px-2.5 py-2 text-right">历史重复</th>
                        <th className="px-2.5 py-2 text-right">已软删池</th>
                        <th className="px-2.5 py-2 text-right">待清理合计</th>
                        <th className="px-3 py-2">远端复核</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {displayedUnits.map((u: SyncBatchReconcileUnitResult) => {
                        const rowCleanTotal =
                          u.total_anomalies + u.soft_deleted_total;
                        const canCheck = rowCleanTotal > 0 && !u.error;
                        return (
                          <tr
                            key={u.unit_key}
                            className={
                              rowCleanTotal > 0
                                ? "bg-amber-50/30 hover:bg-amber-50/60 dark:bg-amber-950/10"
                                : "hover:bg-muted/20"
                            }
                          >
                            <td className="px-2.5 py-2 text-center">
                              <input
                                type="checkbox"
                                className="size-3.5 accent-primary"
                                checked={checkedUnits.has(u.unit_key)}
                                disabled={!canCheck || isRunning}
                                onChange={() => toggleUnit(u.unit_key)}
                              />
                            </td>
                            <td className="px-3 py-2">
                              <div className="font-medium text-foreground">
                                {u.title}
                              </div>
                              <code className="text-[11px] text-muted-foreground">
                                {u.unit_key}
                              </code>
                              {u.error && (
                                <div className="mt-0.5 text-[11px] text-rose-600">
                                  {u.error}
                                </div>
                              )}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {u.active_rows.toLocaleString("zh-CN")}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {u.orphan_count > 0 ? (
                                <span className="font-semibold text-amber-700 dark:text-amber-300">
                                  {u.orphan_count.toLocaleString("zh-CN")}
                                </span>
                              ) : (
                                "0"
                              )}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {u.deleted_remote_count > 0 ? (
                                <span className="font-semibold text-rose-700 dark:text-rose-300">
                                  {u.deleted_remote_count.toLocaleString("zh-CN")}
                                </span>
                              ) : (
                                "0"
                              )}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {u.duplicate_count > 0 ? (
                                <span className="font-semibold text-sky-700 dark:text-sky-300">
                                  {u.duplicate_count.toLocaleString("zh-CN")}
                                </span>
                              ) : (
                                "0"
                              )}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono">
                              {u.soft_deleted_total.toLocaleString("zh-CN")}
                            </td>
                            <td className="px-2.5 py-2 text-right font-mono font-semibold">
                              {rowCleanTotal > 0 ? (
                                <span className="text-rose-600 dark:text-rose-400">
                                  {rowCleanTotal.toLocaleString("zh-CN")}
                                </span>
                              ) : (
                                <span className="text-emerald-600">0</span>
                              )}
                            </td>
                            <td className="px-3 py-2">
                              <Badge variant="outline" data-size="sm">
                                {REMOTE_STATUS_LABELS[u.remote_status] ??
                                  u.remote_status}
                              </Badge>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {/* Secondary Confirmation Box for Immediate Physical Purge */}
              {confirmingPurge && checkedUnitRows.length > 0 && (
                <div className="space-y-2 rounded-xl border border-rose-400 bg-rose-50/90 p-3.5 text-xs dark:border-rose-700 dark:bg-rose-950/40">
                  <div className="flex items-center gap-1.5 font-semibold text-rose-800 dark:text-rose-200">
                    <AlertTriangle className="size-4 shrink-0" />
                    <span>
                      二次确认：即将对以下 {checkedUnitRows.length} 张表执行软删隔离并当场物理删除（共{" "}
                      {checkedPurgeTotal.toLocaleString("zh-CN")} 行）
                    </span>
                  </div>
                  <p className="text-rose-700 dark:text-rose-300">
                    本地 PostgreSQL 为只读业务镜像库，物理清理后本地记录不可恢复，但源端用友 YonSuite 保留完整底账；历史重复行严格保留最新{" "}
                    <code>pubts</code> 唯一主记录，清理后将自动重算全部 4 张统计宽表。
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {checkedUnitRows.map((u) => (
                      <Badge
                        key={u.unit_key}
                        variant="outline"
                        className="border-rose-300 bg-background font-mono text-[11px]"
                      >
                        {u.title} ({u.unit_key}):{" "}
                        {(u.total_anomalies + u.soft_deleted_total).toLocaleString(
                          "zh-CN",
                        )}{" "}
                        行
                      </Badge>
                    ))}
                  </div>
                  <div className="flex justify-end gap-2 pt-1">
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={isRunning}
                      onClick={() => setConfirmingPurge(false)}
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      variant="destructive"
                      disabled={isRunning}
                      onClick={() => void handleExecute("purge")}
                    >
                      <Trash2 className="size-3.5" />
                      确认立即物理清理 ({checkedPurgeTotal.toLocaleString("zh-CN")} 行)
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t bg-muted/20 px-5 py-3 text-xs">
          <div className="text-muted-foreground">
            已勾选{" "}
            <strong className="text-foreground">{checkedUnitRows.length}</strong>{" "}
            张表 · 新增异常{" "}
            <strong className="text-foreground">
              {checkedNewAnomalies.toLocaleString("zh-CN")}
            </strong>{" "}
            行 · 合计可物理清理{" "}
            <strong className="text-foreground">
              {checkedPurgeTotal.toLocaleString("zh-CN")}
            </strong>{" "}
            行
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={isRunning || checkedNewAnomalies === 0}
              onClick={() => void handleExecute("soft")}
              title="仅将新增异常标记为软删隔离（立即退出所有看板与宽表统计，留待夜间自动物理删除）"
            >
              仅软删隔离 ({checkedNewAnomalies.toLocaleString("zh-CN")})
            </Button>
            <Button
              size="sm"
              variant="destructive"
              disabled={isRunning || checkedPurgeTotal === 0}
              onClick={() => setConfirmingPurge(true)}
              title="一步完成软删隔离与物理删除（弹出分表精确行数二次确认）"
            >
              <Trash2 className="size-3.5" />
              一键软删并物理清理 ({checkedPurgeTotal.toLocaleString("zh-CN")})
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={busyMode === "soft" || busyMode === "purge"}
              onClick={onClose}
            >
              关闭
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
