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
  fetchLatestBatchReconcileJobApi,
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
  completed_windowed: "滑动窗 API 已复核",
  deferred_weekly_global: "周六全史深扫",
  retry_pending: "待自动重试",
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
  const [reconnectNotice, setReconnectNotice] = useState<string | null>(null);
  const [reusedHint, setReusedHint] = useState<string | null>(null);
  const [checkedUnits, setCheckedUnits] = useState<Set<string>>(() => new Set());
  const [confirmingPurge, setConfirmingPurge] = useState(false);
  const mountedRef = useRef(true);
  const pollTokenRef = useRef(0);
  const onChangedRef = useRef(onChanged);
  onChangedRef.current = onChanged;
  const selectedDomainsRef = useRef(selectedDomains);
  selectedDomainsRef.current = selectedDomains;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      pollTokenRef.current += 1;
    };
  }, []);

  const applyPreviewResult = useCallback(
    (data: SyncBatchReconcileResultPayload | null) => {
      setPreviewPayload(data);
      const autoChecked = new Set<string>();
      for (const u of data?.units ?? []) {
        if (u.total_anomalies > 0 || u.soft_deleted_total > 0) {
          autoChecked.add(u.unit_key);
        }
      }
      setCheckedUnits(autoChecked);
    },
    [],
  );

  const pollBatchJob = useCallback(
    async (jobId: string): Promise<SyncReconcileJobItem> => {
      const token = ++pollTokenRef.current;
      let consecutiveErrors = 0;
      const maxRetries = 12;
      for (let i = 0; i < 1200; i += 1) {
        if (!mountedRef.current || pollTokenRef.current !== token) {
          throw new Error("__POLL_CANCELLED__");
        }
        try {
          const latest = await fetchReconcileJobApi(jobId);
          if (!mountedRef.current || pollTokenRef.current !== token) return latest;
          consecutiveErrors = 0;
          setReconnectNotice(null);
          setActiveJob(latest);
          const partial =
            (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??
            null;
          if (partial && Array.isArray(partial.units) && partial.units.length > 0) {
            setPreviewPayload(partial);
          }
          if (latest.status === "succeeded" || latest.status === "failed") {
            return latest;
          }
          await new Promise((resolve) => window.setTimeout(resolve, 2500));
        } catch (err) {
          if (!mountedRef.current || pollTokenRef.current !== token) {
            throw new Error("__POLL_CANCELLED__");
          }
          consecutiveErrors += 1;
          if (consecutiveErrors > maxRetries) {
            const detail = err instanceof Error ? err.message : "网络连接中断";
            throw new Error(
              `轮询连接连续失败 ${maxRetries} 次（${detail}）。后台扫描任务并未中断，可点击「继续追踪该任务」或「从断点续扫剩余表」，无需从头重跑。`,
            );
          }
          const backoffMs = Math.min(6000, 2000 + consecutiveErrors * 500);
          setReconnectNotice(
            `网络短暂波动，正在自动重连后台任务（第 ${consecutiveErrors}/${maxRetries} 次）— 后台仍在持续扫描，无需重跑...`,
          );
          await new Promise((resolve) => window.setTimeout(resolve, backoffMs));
        }
      }
      throw new Error("批量对账任务仍在后台运行中，请点击「继续追踪该任务」或稍后重新打开查看结果");
    },
    [],
  );

  const trackExistingJob = useCallback(
    async (job: SyncReconcileJobItem, mode: "preview" | "soft" | "purge") => {
      setBusyMode(mode);
      setErrorMsg(null);
      setReconnectNotice(null);
      setActiveJob(job);
      try {
        const done = await pollBatchJob(job.id);
        if (!mountedRef.current) return;
        if (done.status === "failed") {
          throw new Error(done.error_message || "批量对账任务执行失败");
        }
        const data =
          (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??
          null;
        if (mode === "preview") {
          applyPreviewResult(data);
        } else {
          setExecPayload(data);
          onChangedRef.current();
        }
      } catch (err) {
        if (!mountedRef.current) return;
        if (err instanceof Error && err.message === "__POLL_CANCELLED__") return;
        // 断网或任务异常中断时保留已扫描出的 previewPayload 与勾选状态，支持直接断点续扫
        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");
      } finally {
        if (mountedRef.current) {
          setBusyMode(null);
          setReconnectNotice(null);
        }
      }
    },
    [applyPreviewResult, pollBatchJob],
  );

  const runBatchPreview = useCallback(
    async (
      targetScope: SyncBatchReconcileScope,
      verify: boolean,
      explicitKeys?: readonly string[],
      forceNew = false,
      resumeFromJobId?: string,
      preserveExecBanner = false,
    ) => {
      setBusyMode("preview");
      setErrorMsg(null);
      setReconnectNotice(null);
      setReusedHint(
        resumeFromJobId
          ? "正在从上次断点续扫剩余/失败表（已成功扫描的表自动跳过）..."
          : null,
      );
      if (!preserveExecBanner) {
        setExecPayload(null);
      }
      setConfirmingPurge(false);
      try {
        const created = await createBatchReconcileJobApi({
          scope: targetScope,
          unit_keys: targetScope === "selected" ? explicitKeys : undefined,
          job_type: "preview",
          remote_verify: verify,
          purge_days: 0,
          force_new: forceNew || Boolean(resumeFromJobId),
          resume_from_job_id: resumeFromJobId,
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
        applyPreviewResult(data);
        if (resumeFromJobId) {
          setReusedHint("断点续扫已完成，已合并历史成功表与本次续扫结果。");
        }
      } catch (err) {
        if (!mountedRef.current) return;
        if (err instanceof Error && err.message === "__POLL_CANCELLED__") return;
        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");
      } finally {
        if (mountedRef.current) {
          setBusyMode(null);
          setReconnectNotice(null);
        }
      }
    },
    [applyPreviewResult, pollBatchJob],
  );

  useEffect(() => {
    if (!open) {
      pollTokenRef.current += 1;
      return;
    }
    const initSelected = selectedDomainsRef.current;
    const initScope: SyncBatchReconcileScope =
      initSelected.length > 0 ? "selected" : "diff_only";
    setScope(initScope);
    setRemoteVerify(true);
    setOnlyShowAnomalies(true);
    setConfirmingPurge(false);
    setErrorMsg(null);
    setReusedHint(null);

    let cancelled = false;
    const bootstrap = async () => {
      // 1. 优先尝试续接后台仍在运行的批量任务、加载中断断点或 0 秒复用 60 分钟内预演结果
      if (initSelected.length === 0) {
        try {
          const latest = await fetchLatestBatchReconcileJobApi(60);
          if (cancelled || !mountedRef.current) return;
          if (latest) {
            if (latest.status === "queued" || latest.status === "running") {
              const partial =
                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??
                null;
              if (partial?.scope) setScope(partial.scope);
              if (partial && Array.isArray(partial.units) && partial.units.length > 0) {
                setPreviewPayload(partial);
              }
              setReusedHint("检测到后台已有正在运行的批量对账任务，已自动续接进度（未重复启动）");
              await trackExistingJob(latest, latest.job_type);
              return;
            }
            if (latest.status === "failed" && latest.job_type === "preview") {
              const partial =
                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??
                null;
              if (partial && Array.isArray(partial.units) && partial.units.length > 0) {
                setActiveJob(latest);
                if (partial.scope) setScope(partial.scope);
                setRemoteVerify(Boolean(partial.remote_verify));
                applyPreviewResult(partial);
                const okCnt = partial.units.filter((u) => !u.error).length;
                const remainCnt = Math.max(0, (partial.total_units || 0) - okCnt);
                setErrorMsg(
                  `上次批量扫描异常中断（已保存 ${okCnt} 张成功表断点，剩余 ${remainCnt} 张未完成）。点击右侧「从断点续扫剩余表」直接续跑，无需从头扫描。`,
                );
                return;
              }
            }
            if (latest.status === "succeeded" && latest.job_type === "preview") {
              const cached =
                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??
                null;
              if (cached) {
                setActiveJob(latest);
                if (cached.scope) setScope(cached.scope);
                setRemoteVerify(Boolean(cached.remote_verify));
                applyPreviewResult(cached);
                const finishedLabel = latest.finished_at
                  ? latest.finished_at.replace("T", " ").slice(0, 19)
                  : "刚刚";
                setReusedHint(
                  `已自动复用 ${finishedLabel} 的批量预演结果（0 秒加载）。如需最新扫描，请点击右上角「重新扫描预演」。`,
                );
                return;
              }
            }
          }
        } catch {
          // 查询最近任务失败时静默回退到新建预演
        }
      }
      if (cancelled || !mountedRef.current) return;
      await runBatchPreview(initScope, true, initSelected, false);
    };
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [open, applyPreviewResult, runBatchPreview, trackExistingJob]);

  const allUnits = previewPayload?.units ?? [];
  const succeededUnitsCount = useMemo(
    () => allUnits.filter((u) => !u.error).length,
    [allUnits],
  );
  const failedUnitsCount = useMemo(
    () => allUnits.filter((u) => Boolean(u.error)).length,
    [allUnits],
  );
  const remainingUnitsCount = Math.max(
    0,
    (previewPayload?.total_units ?? 0) - succeededUnitsCount,
  );
  const canResumeCheckpoint =
    !busyMode &&
    Boolean(activeJob?.id) &&
    succeededUnitsCount > 0 &&
    (remainingUnitsCount > 0 || failedUnitsCount > 0);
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
        force_new: true,
      });
      if (!mountedRef.current) return;
      setActiveJob(created);
      const done = await pollBatchJob(created.id);
      if (!mountedRef.current) return;
      if (done.status === "failed") {
        throw new Error(done.error_message || "批量对账清理执行失败");
      }
      const data =
        (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??
        null;
      setExecPayload(data);
      onChangedRef.current();
      try {
        await runBatchPreview(
          scope,
          remoteVerify,
          scope === "selected" ? selectedDomainsRef.current : undefined,
          true,
          undefined,
          true,
        );
      } catch {
        // 清理已落库成功，后续列表复扫如遇网络抖动不覆盖清理完成横幅
      }
      if (data) {
        setExecPayload(data);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      if (err instanceof Error && err.message === "__POLL_CANCELLED__") return;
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
                void runBatchPreview("diff_only", remoteVerify, undefined, true);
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
                void runBatchPreview("all", remoteVerify, undefined, true);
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
                void runBatchPreview("selected", remoteVerify, selectedDomains, true);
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
                    true,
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
                  true,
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
          {/* Reused / Auto-Resumed Hint */}
          {reusedHint && !errorMsg && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-300 bg-sky-50 px-3.5 py-2 text-sky-800 dark:border-sky-800 dark:bg-sky-950/30 dark:text-sky-300">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="size-3.5 shrink-0 text-sky-600" />
                <span>{reusedHint}</span>
              </div>
              {canResumeCheckpoint && activeJob && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() =>
                    void runBatchPreview(
                      scope,
                      remoteVerify,
                      scope === "selected" ? selectedDomains : undefined,
                      true,
                      activeJob.id,
                    )
                  }
                >
                  <RefreshCw className="size-3" />
                  {failedUnitsCount > 0 && remainingUnitsCount === failedUnitsCount
                    ? `仅重扫失败表 (${failedUnitsCount} 张)`
                    : `从断点续扫剩余 ${remainingUnitsCount} 张表`}
                </Button>
              )}
            </div>
          )}

          {/* Partial / Failed Units Quick Resume Banner */}
          {canResumeCheckpoint && !isRunning && !errorMsg && !reusedHint && activeJob && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
              <div className="flex items-center gap-2">
                <AlertTriangle className="size-3.5 shrink-0 text-amber-600" />
                <span>
                  本次扫描有 {failedUnitsCount > 0 ? `${failedUnitsCount} 张表异常/超时` : `${remainingUnitsCount} 张表未完成`}，其余 {succeededUnitsCount} 张表已保存断点。
                </span>
              </div>
              <Button
                size="xs"
                variant="default"
                onClick={() =>
                  void runBatchPreview(
                    scope,
                    remoteVerify,
                    scope === "selected" ? selectedDomains : undefined,
                    true,
                    activeJob.id,
                  )
                }
              >
                <RefreshCw className="size-3" />
                {failedUnitsCount > 0 && remainingUnitsCount === failedUnitsCount
                  ? `仅重扫失败表 (${failedUnitsCount} 张)`
                  : `从断点续扫剩余 ${remainingUnitsCount} 张表`}
              </Button>
            </div>
          )}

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
              <div className="text-[11px] text-muted-foreground">
                提示：任务在服务端后台逐表执行并实时落盘断点，关闭弹窗、短暂断网或服务重启均不会丢失已完成表，可随时从断点续扫剩余表。
              </div>
            </div>
          )}

          {/* Non-destructive Reconnect Notice */}
          {reconnectNotice && (
            <div className="flex items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
              <Loader2 className="size-3.5 shrink-0 animate-spin text-amber-600" />
              <span>{reconnectNotice}</span>
            </div>
          )}

          {errorMsg && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">
              <div className="flex items-center gap-2">
                <AlertTriangle className="size-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {activeJob && (activeJob.status === "queued" || activeJob.status === "running") && (
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => void trackExistingJob(activeJob, activeJob.job_type)}
                  >
                    <RefreshCw className="size-3" />
                    继续追踪该任务
                  </Button>
                )}
                {canResumeCheckpoint && activeJob && (
                  <Button
                    size="xs"
                    variant="default"
                    onClick={() =>
                      void runBatchPreview(
                        scope,
                        remoteVerify,
                        scope === "selected" ? selectedDomains : undefined,
                        true,
                        activeJob.id,
                      )
                    }
                  >
                    <RefreshCw className="size-3" />
                    从断点续扫剩余 {remainingUnitsCount} 张表（跳过已扫 {succeededUnitsCount} 张）
                  </Button>
                )}
              </div>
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

            </>
          )}
        </div>

        {/* Pinned Secondary Confirmation Bar right above Footer (always visible without scrolling) */}
        {confirmingPurge && checkedUnitRows.length > 0 && (
          <div className="space-y-2 border-t border-rose-300 bg-rose-50/95 px-5 py-3 text-xs dark:border-rose-800 dark:bg-rose-950/50">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-rose-800 dark:text-rose-200">
                <AlertTriangle className="size-4 shrink-0" />
                <span>
                  二次确认：即将对 {checkedUnitRows.length} 张表执行软删隔离并当场物理删除（共{" "}
                  {checkedPurgeTotal.toLocaleString("zh-CN")} 行）
                </span>
              </div>
              <div className="flex items-center gap-2">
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
          </div>
        )}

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
