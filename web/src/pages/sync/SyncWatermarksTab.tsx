import {
  AlertCircle,
  CheckCircle2,
  Database,
  Layers,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Square,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  confirmUnitBackfillApi,
  fetchWatermarks,
  fmtDateTime,
  stopUnitSyncApi,
  triggerSyncDomainApi,
  type SyncStatusResponse,
  type SyncWatermarkItem,
  useTriggerSyncMutation,
  useOvernightReportQuery,
  useWatermarksQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";
import { BatchReconcileDialog } from "./BatchReconcileDialog";
import { DeletedRecordsDrawer } from "./DeletedRecordsDrawer";
import { ReconcileDialog } from "./ReconcileDialog";

interface BatchItemResult {
  readonly domain: string;
  readonly title: string;
  readonly ok: boolean;
  readonly message: string;
}

interface BatchProgressState {
  readonly mode: "selected" | "diff" | "all";
  readonly status: "running" | "paused" | "stopped" | "completed";
  readonly total: number;
  readonly completed: number;
  readonly succeeded: number;
  readonly failed: number;
  readonly currentDomain: string | null;
  readonly currentTitle: string | null;
  readonly results: readonly BatchItemResult[];
}

const sleep = (ms: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, ms));

const parseUtcDate = (raw: string | null | undefined): Date | null => {
  if (!raw) return null;
  const trimmed = raw.trim();
  const normalized = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$/.test(trimmed)
    ? `${trimmed.replace(" ", "T")}Z`
    : trimmed;
  const d = new Date(normalized);
  return Number.isNaN(d.getTime()) ? null : d;
};

const fmtDuration = (seconds: number): string => {
  const safe = Math.max(0, Math.floor(seconds));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  if (m >= 60) {
    const h = Math.floor(m / 60);
    return `${h}:${String(m % 60).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${m}:${String(s).padStart(2, "0")}`;
};

// [YS_SYNC_V126_TOOLTIPS_HANDBOOK] 各类标签鼠标悬浮指引（含义 + 如何校验 + 如何处理）
const CATEGORY_LABELS: Record<string, string> = {
  anchor: "核心锚点",
  anchor_driven: "锚点驱动",
  master_data: "基础主数据",
  ledger: "流水/财务",
  legacy: "历史汇总",
};

const CATEGORY_TOOLTIPS: Record<string, string> = {
  anchor:
    "【核心锚点表】顶层源头单据（如销售订单、采购订单、请购单）。\n校验：本地有效行数应与用友远端总数基本一致。\n处理：缺行时点「触发同步」或「切片补采」；本地多行（待对账）时点「一键对账清理」并勾选「调用远端API复核」。",
  anchor_driven:
    "【锚点驱动表】依赖上游核心锚点（如 BOM 依赖销售订单）。\n校验：有效行 + 已隔离行 ≈ 远端全库总数即属健康。\n处理：夜间 18:00–08:00 按『同步一表→对账清理一表』全自动 API 对账并当场物理清理（无需人工确认）；白天有差异可点顶部「一键批量对账」。",
  master_data:
    "【基础主数据】组织/物料/客户/供应商/仓库等字典表。\n校验：看最近同步时间是否在 24h 内。\n处理：超 24h 时点顶部「补同步超24h」或行内「触发同步」刷新全量快照。",
  ledger:
    "【流水/财务表】应收/应付/收付款/总账凭证/存货结存。\n校验：核对 24h 新鲜度与同步运行日志中的完整结论。\n处理：存货结存如遇用友 999 无量有额报错，系统已自动二分隔离异常物料，按后端日志交财务在用友调账。",
  legacy:
    "【历史汇总表】一期遗留汇总域，默认隐藏且不参与自动同步。",
};

function buildDiffBadgeTooltip(wm: SyncWatermarkItem, diffState: string): string {
  const isAnchorDriven = wm.sync_category === "anchor_driven";
  if (diffState === "extra") {
    return [
      "【待对账：本地行数多于用友远端】",
      "原因：用友端已删除/作废部分单据，或存在历史重复行。",
      "如何校验：点击右侧「一键对账清理」，若本地无孤单/重复行，请务必勾选弹窗左上角「调用远端 API 复核『远端已删单』」后点「重新预演」。",
      "如何处理：夜间 18:00–08:00 已开启『同步一表→自动 API 对账并当场物理清理一表』（免确认）；白天需立即排查时点击顶部「一键批量对账」即可跨表一键处理。",
    ].join("\n");
  }
  if (diffState === "missing") {
    return isAnchorDriven
      ? [
          "【缺行（锚点驱动表）】",
          "原因：该表依赖上游有效锚点，本地已主动过滤/隔离无锚点历史单据；或确有近期漏拉。",
          "如何校验：先看「本地有效行 + 隔离行数」是否接近远端总量；再点「触发同步」核对是否有新增量。",
          "如何处理：若增量拉取为 0 且差额全为无锚点历史行，无需重复全拉；如确有历史缺口可按月切片补采。",
        ].join("\n")
      : [
          "【缺行（核心锚点/主数据表）】",
          "原因：历史同步中断留有缺口，或用友端在早于水位游标的日期补录/修改了单据。",
          "如何校验：点击右侧「触发同步」并在「同步运行日志」查看本次拉取与本地/远端对比结论。",
          "如何处理：非切片表会自动转断点全量补扫；按月切片表可点「切片补采」补齐缺失月份；确认已扫全仍有接口口径差时点「确认首同步」锁定基线。",
        ].join("\n");
  }
  if (diffState === "backfill_pending" || diffState === "backfill_queued" || diffState === "backfilling") {
    return [
      "【历史回填待续拉 / 进行中】",
      "原因：首次历史回填尚未跑完，断点已自动保存。",
      "如何校验：查看「进度与自动调度」列的当前页码/月份与预计剩余时间。",
      "如何处理：夜间 18:00–08:00 窗口会自动加速续拉；白天如需立即补齐可点「触发同步」或「切片补采」。",
    ].join("\n");
  }
  return wm.sync_hint || "点击右侧「触发同步」执行差异同步，并在「同步运行日志」查看完整结论。";
}

const CATEGORY_ORDER: Record<string, number> = {
  anchor: 0,
  anchor_driven: 1,
  master_data: 2,
  ledger: 3,
  legacy: 4,
};

const CATEGORY_BADGE_TONES: Record<string, string> = {
  anchor: "border-violet-300 bg-violet-50 text-violet-800 dark:border-violet-700 dark:bg-violet-950/50 dark:text-violet-300",
  anchor_driven: "border-sky-300 bg-sky-50 text-sky-800 dark:border-sky-700 dark:bg-sky-950/50 dark:text-sky-300",
  master_data: "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300",
  ledger: "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-700 dark:bg-amber-950/50 dark:text-amber-300",
  legacy: "border-muted-foreground/30 bg-muted text-muted-foreground",
};

const PHASE_LABEL: Record<string, string> = {
  backfill: "断点回填",
  slice_backfill: "按月切片回填",
  incremental: "水位增量",
  range: "时间窗补采",
  backfill_pending: "待补扫历史",
};

const buildProgressText = (
  wm: SyncWatermarkItem,
  active = true,
): string => {
  const parts: string[] = [];
  if (wm.sync_phase) {
    if (wm.sync_phase === "slice_backfill") {
      const rangeLabel =
        wm.slice_range_start && wm.slice_range_end
          ? `${wm.slice_range_start}~${wm.slice_range_end}`
          : wm.current_slice_month;
      const currentLabel =
        wm.current_slice_month && wm.current_slice_month !== rangeLabel
          ? ` · 当前 ${wm.current_slice_month}`
          : "";
      parts.push(
        rangeLabel ? `按月切片 ${rangeLabel}${currentLabel}` : "按月切片补采",
      );
    } else {
      parts.push(PHASE_LABEL[wm.sync_phase] ?? wm.sync_phase);
    }
  }
  if (wm.progress_pages != null) {
    parts.push(
      wm.progress_total_pages != null
        ? `第 ${wm.progress_pages}/${wm.progress_total_pages} 页`
        : `已处理 ${wm.progress_pages} 页`,
    );
  }
  if (wm.progress_rows != null && wm.progress_rows > 0) {
    parts.push(`本段 ${wm.progress_rows.toLocaleString("zh-CN")} 行`);
  }
  if (active) {
    const started = parseUtcDate(wm.sync_started_at);
    if (started) {
      const elapsed = (Date.now() - started.getTime()) / 1000;
      if (elapsed > 0) parts.push(`已用 ${fmtDuration(elapsed)}`);
    }
    if (wm.eta_seconds != null) {
      parts.push(`预计剩余 ${fmtDuration(wm.eta_seconds)}`);
    }
  }
  return parts.join(" · ");
};

export function SyncWatermarksTab({
  statusData,
  onOpenUnitRecords,
}: {
  readonly statusData: SyncStatusResponse | undefined;
  readonly onOpenUnitRecords: (unitKey: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [deletedDrawerOpen, setDeletedDrawerOpen] = useState(false);
  const [deletedDrawerUnit, setDeletedDrawerUnit] = useState("all");
  const [selectedDomains, setSelectedDomains] = useState<Set<string>>(
    () => new Set(),
  );
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [batchProgress, setBatchProgress] = useState<BatchProgressState | null>(
    null,
  );
  const cancelBatchRef = useRef(false);
  const pauseBatchRef = useRef(false);
  const resumeResolverRef = useRef<(() => void) | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const [sliceTarget, setSliceTarget] = useState<{
    domain: string;
    title: string;
  } | null>(null);
  const [sliceStartMonth, setSliceStartMonth] = useState("");
  const [sliceEndMonth, setSliceEndMonth] = useState("");
  const [sliceSubmitting, setSliceSubmitting] = useState(false);
  const [confirmingDomain, setConfirmingDomain] = useState<string | null>(null);
  const [reconcileTarget, setReconcileTarget] = useState<{
    domain: string;
    title: string;
    purgeDaysDefault: number;
  } | null>(null);
  const [batchReconcileOpen, setBatchReconcileOpen] = useState(false);

  const triggerMutation = useTriggerSyncMutation();
  const overnightQuery = useOvernightReportQuery();
  const overnightReport = overnightQuery.data;
  const queryClient = useQueryClient();
  const isBatchRunning = batchProgress?.status === "running";
  const isBatchPaused = batchProgress?.status === "paused";
  const isBatchActive = isBatchRunning || isBatchPaused;
  const summary = statusData?.summary;
  const hasRemoteActive =
    (summary?.running_units ?? 0) > 0 || (summary?.queued_units ?? 0) > 0;
  const watermarksQuery = useWatermarksQuery(
    { status: statusFilter },
    {
      polling:
        isBatchRunning || triggerMutation.isPending || hasRemoteActive,
    },
  );
  const syncEnabled = statusData?.enabled ?? false;
  const isMockMode = (statusData?.mode ?? "mock") === "mock";
  const allItems = watermarksQuery.data?.data ?? [];

  const runningCount = useMemo(
    () => allItems.filter((item) => item.status === "running").length,
    [allItems],
  );
  const queuedCount = useMemo(
    () => allItems.filter((item) => item.status === "queued").length,
    [allItems],
  );

  const isDocExpandedMatch = (item: SyncWatermarkItem): boolean =>
    item.remote_total !== null &&
    item.remote_total !== undefined &&
    item.doc_count !== null &&
    item.doc_count !== undefined &&
    item.doc_count === item.remote_total &&
    item.record_count > item.remote_total;

  const hasRowDiff = (item: SyncWatermarkItem): boolean => {
    if (item.diff_state) {
      // 仅未在运行且需要处理的差异计入“待同步差异”；running/queued 已在执行中
      return (
        item.diff_state === "backfill_pending" ||
        item.diff_state === "missing" ||
        item.diff_state === "extra"
      );
    }
    return (
      item.remote_total !== null &&
      item.remote_total !== undefined &&
      item.remote_total !== item.record_count &&
      !isDocExpandedMatch(item)
    );
  };

  const diffItems = useMemo(
    () => allItems.filter(hasRowDiff),
    [allItems],
  );
  const diffCount = diffItems.length;
  const totalDeletedCount = useMemo(
    () => allItems.reduce((acc, item) => acc + (item.deleted_count ?? 0), 0),
    [allItems],
  );
  const reconcilableCount = useMemo(
    () => allItems.filter((item) => item.reconcile_enabled).length,
    [allItems],
  );
  const selectedReconcilableDomains = useMemo(
    () =>
      Array.from(selectedDomains).filter((d) =>
        allItems.some((item) => item.domain === d && item.reconcile_enabled),
      ),
    [allItems, selectedDomains],
  );

  const filtered = useMemo(() => {
    const kw = search.trim().toLowerCase();
    return allItems
      .filter((item) => {
        if (onlyDiff && !hasRowDiff(item)) return false;
        // [YS_SYNC_V4_HIDE_LEGACY] 默认隐藏 3 个一期废弃 legacy 汇总域，仅在主动筛选 legacy 时显示
        const itemCat = item.sync_category ?? "master_data";
        if (categoryFilter === "all") {
          if (itemCat === "legacy") return false;
        } else if (itemCat !== categoryFilter) {
          return false;
        }
        if (!kw) return true;
        return (
          item.domain.toLowerCase().includes(kw) ||
          item.domain_title.toLowerCase().includes(kw)
        );
      })
      .slice()
      .sort((a, b) => {
        const ca = CATEGORY_ORDER[a.sync_category ?? "master_data"] ?? 9;
        const cb = CATEGORY_ORDER[b.sync_category ?? "master_data"] ?? 9;
        if (ca !== cb) return ca - cb;
        return a.domain.localeCompare(b.domain);
      });
  }, [allItems, search, onlyDiff, categoryFilter]);

  const filteredDomains = useMemo(
    () => filtered.map((item) => item.domain),
    [filtered],
  );
  const selectedVisibleCount = useMemo(
    () => filteredDomains.filter((d) => selectedDomains.has(d)).length,
    [filteredDomains, selectedDomains],
  );
  const allVisibleSelected =
    filteredDomains.length > 0 &&
    selectedVisibleCount === filteredDomains.length;

  const toggleSelectAllVisible = () => {
    setSelectedDomains((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        for (const d of filteredDomains) next.delete(d);
      } else {
        for (const d of filteredDomains) next.add(d);
      }
      return next;
    });
  };

  const toggleSelectOne = (domain: string) => {
    setSelectedDomains((prev) => {
      const next = new Set(prev);
      if (next.has(domain)) next.delete(domain);
      else next.add(domain);
      return next;
    });
  };

  // [YS_SYNC_V125_STALE_REFRESH] 快照类域（如 fin_inventory_cost）在补同步时自动走 full，避免被 diff 跳过
  const computeSyncPayload = (
    domain?: string,
    forceFull = false,
  ): { mode: "diff" | "full"; background: true } => ({
    mode: forceFull || domain === "fin_inventory_cost" ? "full" : "diff",
    background: true,
  });

  /** 触发后台同步并轮询水位直至后台任务结束；期间支持停止（服务端保留断点） */
  const syncUnitUntilDone = async (
    item: SyncWatermarkItem,
    onProgressUpdate?: (progressMsg: string) => void,
    options?: { forceFull?: boolean },
  ): Promise<string> => {
    const controller = new AbortController();
    abortControllerRef.current = controller;
    let lastMsg = item.last_run_message ?? item.sync_hint ?? "";
    let finalStatus = "";
    let finalError = "";
    try {
      const res = await triggerMutation.mutateAsync({
        domain: item.domain,
        payload: computeSyncPayload(item.domain, Boolean(options?.forceFull)),
        signal: controller.signal,
      });
      lastMsg = res.message;
      if (onProgressUpdate) onProgressUpdate(res.message);
      if (res.status === "running" && !res.has_more) {
        return lastMsg;
      }
      let pollCount = 0;
      const maxPolls = 1200; // 约 40 分钟，足够后台任务按周期连续续拉
      while (pollCount < maxPolls) {
        if (cancelBatchRef.current) {
          await stopUnitSyncApi(item.domain).catch(() => undefined);
          break;
        }
        await sleep(2000);
        pollCount += 1;
        try {
          const wmRes = await fetchWatermarks(
            { domain: item.domain },
            controller.signal,
          );
          const wm = wmRes.data[0];
          if (!wm) break;
          const progressMsg = buildProgressText(
            wm,
            wm.status === "running" || wm.status === "queued",
          );
          if (progressMsg && onProgressUpdate) {
            onProgressUpdate(progressMsg);
          }
          if (wm.last_run_message) lastMsg = wm.last_run_message;
          finalStatus = wm.status;
          finalError = wm.last_error ?? "";
          if (wm.status !== "running" && wm.status !== "queued") break;
        } catch (pollErr) {
          if (pollErr instanceof DOMException && pollErr.name === "AbortError") {
            throw pollErr;
          }
          // 忽略偶发轮询抖动，继续等待后台任务
        }
      }
      if (finalStatus === "failed") {
        throw new Error(finalError || lastMsg || `${item.domain_title} 同步失败`);
      }
      return lastMsg;
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      void queryClient.invalidateQueries({ queryKey: ["sync"] });
      void queryClient.refetchQueries({ queryKey: ["sync", "overnight-report"] });
    }
  };

  const openSliceRange = (wm: SyncWatermarkItem) => {
    const fallbackMonth = new Date().toISOString().slice(0, 7);
    const defaultMonth =
      wm.slice_range_end || wm.current_slice_month || fallbackMonth;
    setSliceTarget({ domain: wm.domain, title: wm.domain_title });
    setSliceStartMonth(wm.slice_range_start || defaultMonth);
    setSliceEndMonth(wm.slice_range_end || defaultMonth);
    setFeedback(null);
  };

  const handleSubmitSlice = async () => {
    if (
      !sliceTarget ||
      !sliceStartMonth ||
      !sliceEndMonth ||
      sliceSubmitting
    ) {
      return;
    }
    setSliceSubmitting(true);
    try {
      const res = await triggerSyncDomainApi(sliceTarget.domain, {
        mode: "full",
        background: true,
        sliceStartMonth,
        sliceEndMonth,
      });
      setFeedback({
        type: "success",
        text: `已提交 ${sliceTarget.title} 切片补采（${sliceStartMonth}~${sliceEndMonth}）：${res.message}`,
      });
      setSliceTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["sync"] });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "提交切片补采失败",
      });
    } finally {
      setSliceSubmitting(false);
    }
  };

  const handleConfirmBackfill = async (wm: SyncWatermarkItem) => {
    if (confirmingDomain) return;
    setConfirmingDomain(wm.domain);
    try {
      const res = await confirmUnitBackfillApi(wm.domain);
      setFeedback({ type: "success", text: res.message });
      await queryClient.invalidateQueries({ queryKey: ["sync"] });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "确认首次同步完成失败",
      });
    } finally {
      setConfirmingDomain(null);
    }
  };

  const handleTrigger = async (wm: SyncWatermarkItem) => {
    setFeedback(null);
    cancelBatchRef.current = false;
    pauseBatchRef.current = false;
    try {
      const msg = await syncUnitUntilDone(wm, (progressMsg) => {
        setFeedback({ type: "success", text: progressMsg });
      });
      setFeedback({ type: "success", text: msg });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        await stopUnitSyncApi(wm.domain).catch(() => undefined);
        setFeedback({ type: "error", text: `已手动停止 ${wm.domain_title} 同步（已落库页进度已保留）` });
      } else {
        setFeedback({
          type: "error",
          text: err instanceof Error ? err.message : "触发同步失败",
        });
      }
    }
  };

  const handlePauseBatch = () => {
    pauseBatchRef.current = true;
    setBatchProgress((prev) =>
      prev && prev.status === "running" ? { ...prev, status: "paused" } : prev,
    );
  };

  const handleResumeBatch = () => {
    pauseBatchRef.current = false;
    setBatchProgress((prev) =>
      prev && prev.status === "paused" ? { ...prev, status: "running" } : prev,
    );
    if (resumeResolverRef.current) {
      const resolve = resumeResolverRef.current;
      resumeResolverRef.current = null;
      resolve();
    }
  };

  const handleStopBatch = () => {
    cancelBatchRef.current = true;
    pauseBatchRef.current = false;
    const currentDomain = batchProgress?.currentDomain;
    if (currentDomain) {
      void stopUnitSyncApi(currentDomain).catch(() => undefined);
    }
    abortControllerRef.current?.abort();
    if (resumeResolverRef.current) {
      const resolve = resumeResolverRef.current;
      resumeResolverRef.current = null;
      resolve();
    }
  };

  const runBatchSync = async (
    targets: readonly SyncWatermarkItem[],
    mode: "selected" | "diff" | "all",
  ) => {
    if (targets.length === 0 || !syncEnabled || isBatchActive) return;

    setFeedback(null);
    cancelBatchRef.current = false;
    pauseBatchRef.current = false;

    let completed = 0;
    let succeeded = 0;
    let failed = 0;
    const results: BatchItemResult[] = [];

    setBatchProgress({
      mode,
      status: "running",
      total: targets.length,
      completed: 0,
      succeeded: 0,
      failed: 0,
      currentDomain: targets[0]?.domain ?? null,
      currentTitle: targets[0]?.domain_title ?? null,
      results: [],
    });

    for (const item of targets) {
      // 若用户点击了暂停，在当前表完成后原地挂起等待“继续”或“停止”
      if (pauseBatchRef.current && !cancelBatchRef.current) {
        setBatchProgress({
          mode,
          status: "paused",
          total: targets.length,
          completed,
          succeeded,
          failed,
          currentDomain: item.domain,
          currentTitle: item.domain_title,
          results: [...results],
        });
        await new Promise<void>((resolve) => {
          resumeResolverRef.current = resolve;
        });
      }

      if (cancelBatchRef.current) {
        setBatchProgress({
          mode,
          status: "stopped",
          total: targets.length,
          completed,
          succeeded,
          failed,
          currentDomain: null,
          currentTitle: null,
          results: [...results],
        });
        return;
      }

      setBatchProgress({
        mode,
        status: pauseBatchRef.current ? "paused" : "running",
        total: targets.length,
        completed,
        succeeded,
        failed,
        currentDomain: item.domain,
        currentTitle: item.domain_title,
        results: [...results],
      });

      try {
        const finalMsg = await syncUnitUntilDone(item, (roundMsg) => {
          setBatchProgress((prev) =>
            prev
              ? {
                  ...prev,
                  currentTitle: `${item.domain_title}（${roundMsg}）`,
                }
              : prev,
          );
        });
        succeeded += 1;
        results.push({
          domain: item.domain,
          title: item.domain_title,
          ok: true,
          message: finalMsg,
        });
      } catch (err) {
        const isAborted = err instanceof DOMException && err.name === "AbortError";
        if (isAborted || cancelBatchRef.current) {
          await stopUnitSyncApi(item.domain).catch(() => undefined);
          results.push({
            domain: item.domain,
            title: item.domain_title,
            ok: false,
            message: "已手动停止（已落库页进度与断点已保留）",
          });
          setBatchProgress({
            mode,
            status: "stopped",
            total: targets.length,
            completed,
            succeeded,
            failed: failed + 1,
            currentDomain: null,
            currentTitle: null,
            results: [...results],
          });
          return;
        }
        failed += 1;
        results.push({
          domain: item.domain,
          title: item.domain_title,
          ok: false,
          message: err instanceof Error ? err.message : "同步失败",
        });
      }

      completed += 1;
      setBatchProgress({
        mode,
        status:
          completed >= targets.length
            ? "completed"
            : cancelBatchRef.current
              ? "stopped"
              : pauseBatchRef.current
                ? "paused"
                : "running",
        total: targets.length,
        completed,
        succeeded,
        failed,
        currentDomain: completed >= targets.length ? null : item.domain,
        currentTitle: completed >= targets.length ? null : item.domain_title,
        results: [...results],
      });
    }

    if (mode === "selected") {
      setSelectedDomains(new Set());
    }
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["sync"] }),
      queryClient.refetchQueries({ queryKey: ["sync", "overnight-report"] }),
      queryClient.refetchQueries({ queryKey: ["sync", "watermarks"] }),
      queryClient.refetchQueries({ queryKey: ["sync", "logs"] }),
    ]);
  };

  const handleSyncSelected = () => {
    const targets = allItems.filter((item) => selectedDomains.has(item.domain));
    void runBatchSync(targets, "selected");
  };

  const handleSyncDiff = () => {
    void runBatchSync(diffItems, "diff");
  };

  const handleSyncAll = () => {
    void runBatchSync(allItems, "all");
  };

  const progressPct =
    batchProgress && batchProgress.total > 0
      ? Math.round((batchProgress.completed / batchProgress.total) * 100)
      : 0;

  return (
    <div className="space-y-4">
      {/* 核心统计卡片 */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              标准化单据镜像总行数
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {(summary?.records_count ?? 0).toLocaleString("zh-CN")}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              覆盖 {summary?.watermarks_count ?? 0} 个水位线域 /{" "}
              {summary?.unit_configs_count ?? 0} 个同步单元
            </p>
            <p className="mt-1 text-[11px] text-muted-foreground">
              运行中 {summary?.running_units ?? runningCount} · 排队 {summary?.queued_units ?? queuedCount} · 待续拉{" "}
              {summary?.partial_units ?? 0} · 失败 {summary?.failed_units ?? 0}
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              未解决业财校验异常
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-amber-600">
              {summary?.open_anomalies_count ?? 0}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              历史累计异常 {summary?.anomalies_count ?? 0} 条
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              24h 数据新鲜度 / 同步流水
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">
              {overnightReport
                ? `${overnightReport.freshness.within_24h}/${overnightReport.total_active_units}`
                : "—"}
              <span className="ml-1.5 text-sm font-normal text-muted-foreground">
                ({overnightReport?.freshness.freshness_24h_pct ?? 0}%)
              </span>
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              ≤8h: {overnightReport?.freshness.within_8h ?? 0} · 8-16h:{" "}
              {overnightReport?.freshness.h8_to_16h ?? 0} · 16-24h:{" "}
              {overnightReport?.freshness.h16_to_24h ?? 0} · &gt;24h:{" "}
              <span
                className={
                  (overnightReport?.freshness.over_24h_count ?? 0) > 0
                    ? "font-semibold text-rose-600"
                    : ""
                }
              >
                {overnightReport?.freshness.over_24h_count ?? 0}
              </span>
            </p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              累计日志 {(summary?.logs_count ?? 0).toLocaleString("zh-CN")} 条 · 手工回补{" "}
              {summary?.backfill_jobs_count ?? 0} 次
            </p>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              限流护栏（QPS / 单次页上限）
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="text-2xl font-bold">
              {statusData?.qps_limit ?? 2} req/s{" "}
              <span className="text-sm font-normal text-muted-foreground">
                / {statusData?.max_pages ?? 3} 页
              </span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              凭证状态：
              {statusData?.credentials_configured ? "已配置" : "未配置（仅 mock）"}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* [YS_SYNC_V126_COMPACT_DUAL_BANNER] 紧凑左右并排：左=昨夜晨报核心指标，右=镜像一致性与折叠运维速查 */}
      <div className="grid gap-2.5 lg:grid-cols-2">
        {overnightReport && (
          <div
            className={`rounded-xl border px-3 py-2 text-xs ${
              overnightReport.needs_manual_action
                ? "border-amber-300 bg-amber-50/70 dark:border-amber-800 dark:bg-amber-950/25"
                : "border-emerald-300 bg-emerald-50/60 dark:border-emerald-800 dark:bg-emerald-950/25"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex flex-wrap items-center gap-1.5 font-medium">
                {overnightReport.needs_manual_action ? (
                  <AlertCircle className="size-3.5 text-amber-600" />
                ) : (
                  <CheckCircle2 className="size-3.5 text-emerald-600" />
                )}
                <span>昨夜晨报</span>
                <Badge
                  variant="outline"
                  data-size="sm"
                  className={
                    overnightReport.needs_manual_action
                      ? "border-amber-500 text-[10px] text-amber-700"
                      : "border-emerald-500 text-[10px] text-emerald-700"
                  }
                >
                  {overnightReport.needs_manual_action ? "需关注" : "无需干预"}
                </Badge>
                <span className="text-[11px] font-normal text-muted-foreground">
                  {overnightReport.overnight.synced_units_count}/{overnightReport.total_active_units} 表 · 夜间软删{" "}
                  <strong className="text-foreground">{overnightReport.reconcile_24h.soft_deleted_rows}</strong> · 物理清理{" "}
                  <strong className="text-foreground">{overnightReport.reconcile_24h.purged_rows}</strong> · 当前隔离池{" "}
                  <button
                    type="button"
                    className="font-semibold text-foreground underline decoration-dotted hover:text-primary"
                    onClick={() => {
                      setDeletedDrawerUnit("all");
                      setDeletedDrawerOpen(true);
                    }}
                  >
                    {overnightReport.reconcile_24h.soft_pool_total.toLocaleString("zh-CN")}
                  </button>
                  {overnightReport.reconcile_24h.last_nightly_at
                    ? ` · 最近对账 ${fmtDateTime(overnightReport.reconcile_24h.last_nightly_at)}`
                    : ""}
                </span>
              </div>
              {overnightReport.freshness.stale_over_24h.length > 0 && (
                <Button
                  size="xs"
                  variant="outline"
                  disabled={isBatchRunning}
                  onClick={() => {
                    const itemByDomain = new Map(allItems.map((it) => [it.domain, it]));
                    const targets: SyncWatermarkItem[] = overnightReport.freshness.stale_over_24h.map(
                      (u) =>
                        itemByDomain.get(u.unit_key) ?? {
                          id: `wm-${u.unit_key}`,
                          domain: u.unit_key,
                          domain_title: u.title,
                          sync_mode: "live",
                          cursor: null,
                          last_synced_at: u.last_synced_at,
                          status: u.status,
                          record_count: 0,
                          remote_total: null,
                          last_error: null,
                          created_at: "",
                          updated_at: "",
                        },
                    );
                    if (targets.length > 0) {
                      void runBatchSync(targets, "selected");
                    }
                  }}
                >
                  <Play className="size-3" />
                  补同步超24h ({overnightReport.freshness.stale_over_24h.length})
                </Button>
              )}
            </div>
            <details className="mt-1 text-[11px] text-muted-foreground">
              <summary className="cursor-pointer select-none hover:text-foreground">
                {overnightReport.manual_action_summary} · 展开明细（超24h:{" "}
                {overnightReport.freshness.stale_over_24h.length} / 未跑:{" "}
                {overnightReport.overnight.missed_units.length} / 隔离池:{" "}
                {overnightReport.reconcile_24h.soft_pool_total.toLocaleString("zh-CN")}）
              </summary>
              <div className="mt-1.5 space-y-1 border-t pt-1.5">
                <div>
                  窗口：{overnightReport.window_label} · 写入{" "}
                  {overnightReport.overnight.rows_written.toLocaleString("zh-CN")} 行
                  {overnightReport.reconcile_24h.last_nightly_summary
                    ? ` · 夜间巡检：${overnightReport.reconcile_24h.last_nightly_summary}`
                    : " · 夜间自动对账：18:00-08:00 按『同步一表→自动 API 对账并当场物理清理一表』免人工确认运行"}
                </div>
                {overnightReport.freshness.stale_over_24h.length > 0 && (
                  <div>
                    <span className="font-medium text-rose-600">超过 24h 未更新：</span>
                    {overnightReport.freshness.stale_over_24h
                      .map((u) =>
                        u.hours_ago != null
                          ? `${u.title}(${u.hours_ago}h前)`
                          : `${u.title}(从未同步)`,
                      )
                      .join("、")}
                  </div>
                )}
                {overnightReport.overnight.missed_units.length > 0 && (
                  <div>
                    <span className="font-medium text-amber-700">昨夜窗口未同步：</span>
                    {overnightReport.overnight.missed_units.map((u) => u.title).join("、")}
                  </div>
                )}
                {overnightReport.reconcile_24h.manual_review_alerts.length > 0 && (
                  <div>
                    <span className="font-medium text-rose-600">对账熔断待复核：</span>
                    {overnightReport.reconcile_24h.manual_review_alerts.join("；")}
                  </div>
                )}
              </div>
            </details>
          </div>
        )}

        <div
          className={`rounded-xl border px-3 py-2 text-xs ${
            diffCount === 0
              ? "border-emerald-300 bg-emerald-50/70 dark:border-emerald-800 dark:bg-emerald-950/30"
              : "border-amber-300 bg-amber-50/60 dark:border-amber-800 dark:bg-amber-950/25"
          } ${overnightReport ? "" : "lg:col-span-2"}`}
        >
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex flex-wrap items-center gap-1.5 font-medium">
              {diffCount === 0 ? (
                <CheckCircle2 className="size-3.5 text-emerald-600" />
              ) : (
                <AlertCircle className="size-3.5 text-amber-600" />
              )}
              <span>
                {diffCount === 0
                  ? `镜像已对齐（全部 ${allItems.length} 张表口径一致）`
                  : `镜像一致性：已对齐 ${allItems.length - diffCount} 张 · 待处理 ${diffCount} 张`}
              </span>
            </div>
            <span className="text-[11px] text-muted-foreground">悬浮下方标签看处理方式</span>
          </div>
          <details className="mt-1 text-[11px] text-muted-foreground">
            <summary className="cursor-pointer select-none hover:text-foreground">
              📘 展开数据治理与异常处理速查（缺行 / 待对账 / 存货999 / 时间范围 / 24h校验）
            </summary>
            <div className="mt-1.5 space-y-1.5 border-t pt-1.5 leading-relaxed">
              <div>
                <strong className="text-foreground">1. 缺行：</strong>
                锚点驱动表（如 BOM）看「有效行 + 隔离行 ≈ 远端」即正常过滤；核心锚点表点「触发同步」或「切片补采」，扫全仍有口径差可点「确认首同步」。
              </div>
              <div>
                <strong className="text-foreground">2. 待对账（夜间自动 / 白天批量）：</strong>
                夜间 18:00–08:00 按「同步一表 → 自动 API 对账并物理清理一表」全自动闭环；白天出现差异请直接点击右侧工具栏<strong>「一键批量对账」</strong>一次扫描并清理多张表，无需逐表点击。
              </div>
              <div>
                <strong className="text-foreground">3. 存货结存 [999] 无量有额：</strong>
                系统已自动二分隔离异常物料保障其余落库，按后端日志交财务在用友存货核算做金额调整单调平。
              </div>
              <div>
                <strong className="text-foreground">4. 时间范围控制：</strong>
                在「双时段策略、回补与日志 → 全局同步配置」可设仅同步 2026+ 年份或近 6/12 个月单据（主数据自动豁免）。
              </div>
            </div>
          </details>
        </div>
      </div>

      {/* 批量 / 一键全同步实时进度提示卡片 */}
      {batchProgress && (
        <Card size="sm" className="border-primary/40 bg-primary/5">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
            <div className="flex flex-wrap items-center gap-2">
              {batchProgress.status === "running" ? (
                <Loader2 className="size-4 animate-spin text-primary" />
              ) : batchProgress.status === "paused" ? (
                <Pause className="size-4 text-amber-600" />
              ) : batchProgress.status === "stopped" || batchProgress.failed > 0 ? (
                <AlertCircle className="size-4 text-amber-600" />
              ) : (
                <CheckCircle2 className="size-4 text-emerald-600" />
              )}
              <CardTitle className="text-sm">
                {batchProgress.mode === "all"
                  ? "一键全同步"
                  : batchProgress.mode === "diff"
                    ? "仅同步差异项"
                    : "批量同步选中项"}
                {batchProgress.status === "running"
                  ? "进行中（逐表真实落库）"
                  : batchProgress.status === "paused"
                    ? "已暂停"
                    : batchProgress.status === "stopped"
                      ? "已停止"
                      : "已全部完成"}
              </CardTitle>
              <Badge variant="outline" data-size="sm" className="font-mono">
                {batchProgress.completed} / {batchProgress.total} ({progressPct}
                %)
              </Badge>
              <Badge
                variant="secondary"
                data-size="sm"
                className="text-emerald-700 dark:text-emerald-400"
              >
                完成 {batchProgress.succeeded}
              </Badge>
              {batchProgress.failed > 0 && (
                <Badge variant="destructive" data-size="sm">
                  失败/中断 {batchProgress.failed}
                </Badge>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              {batchProgress.status === "running" && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={handlePauseBatch}
                  title="当前表后台任务继续完成，完成后暂停队列并保留断点"
                >
                  <Pause className="size-3" />
                  暂停
                </Button>
              )}
              {batchProgress.status === "paused" && (
                <Button size="xs" variant="default" onClick={handleResumeBatch}>
                  <Play className="size-3" />
                  继续同步
                </Button>
              )}
              {(batchProgress.status === "running" ||
                batchProgress.status === "paused") ? (
                <Button
                  size="xs"
                  variant="destructive"
                  onClick={handleStopBatch}
                  title="立即中止当前同步并停止队列（已落库页进度自动保留）"
                >
                  <Square className="size-3" />
                  立即停止
                </Button>
              ) : (
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => setBatchProgress(null)}
                >
                  <X className="size-3.5" />
                  关闭
                </Button>
              )}
            </div>
          </CardHeader>

          <CardContent className="space-y-2.5">
            <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full rounded-full bg-primary transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>

            {batchProgress.status === "running" && batchProgress.currentDomain && (
              <p className="text-xs text-muted-foreground">
                正在同步第 {batchProgress.completed + 1} / {batchProgress.total} 项：
                <span className="font-medium text-foreground">
                  {batchProgress.currentTitle}
                </span>{" "}
                <code className="rounded bg-muted px-1 py-0.5 text-[11px]">
                  {batchProgress.currentDomain}
                </code>
                （表格行数每 2.5 秒实时递增；待本轮全部完成后，看板汇总口径即完全对齐）
              </p>
            )}

            {batchProgress.status === "paused" && (
              <p className="text-xs text-amber-700 dark:text-amber-400">
                队列已暂停（已完成 {batchProgress.completed} / {batchProgress.total} 项）。点击右上角「继续同步」从断点接着拉取，或点击「立即停止」结束本轮。
              </p>
            )}

            {batchProgress.status === "completed" && batchProgress.failed === 0 && (
              <p className="text-xs text-emerald-700 dark:text-emerald-400">
                全部 {batchProgress.total} 项已真实落库完成，当前镜像数据已可用于经营驾驶舱与分析看板汇总。
              </p>
            )}

            {batchProgress.results.length > 0 && (
              <div className="max-h-36 space-y-1 overflow-auto rounded-md border bg-background/80 p-2 text-xs">
                {batchProgress.results.map((r) => (
                  <div
                    key={r.domain}
                    className="flex items-center justify-between gap-2"
                  >
                    <div className="flex min-w-0 items-center gap-1.5">
                      {r.ok ? (
                        <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" />
                      ) : (
                        <XCircle className="size-3.5 shrink-0 text-destructive" />
                      )}
                      <span className="truncate font-medium">{r.title}</span>
                      <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                        ({r.domain})
                      </span>
                    </div>
                    <span className="max-w-[50%] truncate text-[11px] text-muted-foreground">
                      {r.message}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {feedback && (
        <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "同步触发失败" : "同步执行完成"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 水位线列表卡片 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div className="space-y-0.5">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Database className="size-4 text-primary" />
              同步水位线清单（sync_ys_watermarks · 共 {filtered.length} 项）
              {(runningCount > 0 || queuedCount > 0 || isBatchRunning || triggerMutation.isPending) && (
                <Badge
                  variant="secondary"
                  data-size="sm"
                  className="gap-1 bg-sky-100 text-sky-800 dark:bg-sky-950/60 dark:text-sky-300"
                >
                  <Loader2 className="size-3 animate-spin" />
                  后台同步中 {runningCount}
                  {queuedCount > 0 ? ` · 排队中 ${queuedCount}` : ""}
                  （每 2.5s 自动刷新）
                </Badge>
              )}
            </CardTitle>
            {!syncEnabled && (
              <p className="flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
                <ShieldAlert className="size-3.5" />
                当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false），手动拉取按钮已置灰禁用，仅开放只读查看。
              </p>
            )}
            {syncEnabled && isMockMode && (
              <p className="flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
                <AlertCircle className="size-3.5" />
                当前处于模拟模式（YS_SYNC_MODE=mock），触发同步仅幂等写入 1 条测试记录，不会真实拉取远端差异数据；如需补齐远端差额，请在 .env 中配置用友凭证并切换 YS_SYNC_MODE=live 后重启 API。
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
              <Input
                className="h-8 w-48 pl-8 text-xs"
                placeholder="筛选中文名称或编码…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="按水位状态筛选"
            >
              <option value="all">全部状态</option>
              <option value="running">后台同步中 (running)</option>
              <option value="queued">排队等待 (queued)</option>
              <option value="succeeded">succeeded</option>
              <option value="failed">failed</option>
              <option value="idle">idle</option>
            </select>
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              aria-label="按同步分类筛选"
              title="按 Table Sync Registry 的 sync_category 分组筛选"
            >
              <option value="all">全部分类</option>
              <option value="anchor">核心锚点表 (anchor)</option>
              <option value="anchor_driven">锚点驱动表 (anchor_driven)</option>
              <option value="master_data">基础主数据 (master_data)</option>
              <option value="ledger">流水/财务 (ledger)</option>
              <option value="legacy">历史汇总 (legacy)</option>
            </select>
            <Button
              size="sm"
              variant={onlyDiff ? "default" : "outline"}
              className={
                !onlyDiff && diffCount > 0
                  ? "border-amber-400 text-amber-700 hover:bg-amber-50 dark:border-amber-600 dark:text-amber-400 dark:hover:bg-amber-950/40"
                  : undefined
              }
              onClick={() => setOnlyDiff((v) => !v)}
              title="仅显示本地行数与远端行数存在差异、需要同步的业务域"
            >
              待同步差异 ({diffCount})
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={!syncEnabled || selectedDomains.size === 0 || isBatchActive}
              title={
                syncEnabled
                  ? `同步已勾选的 ${selectedDomains.size} 个业务域`
                  : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
              }
              onClick={handleSyncSelected}
            >
              <Play className="size-3.5" />
              同步选中 ({selectedDomains.size})
            </Button>
            <Button
              size="sm"
              variant="outline"
              className={
                diffCount > 0 && syncEnabled
                  ? "border-amber-400 bg-amber-50 text-amber-800 hover:bg-amber-100 dark:border-amber-600 dark:bg-amber-950/40 dark:text-amber-300"
                  : undefined
              }
              disabled={!syncEnabled || diffCount === 0 || isBatchActive}
              title={
                syncEnabled
                  ? `仅同步存在本地/远端行数差异的 ${diffCount} 个业务域`
                  : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
              }
              onClick={handleSyncDiff}
            >
              <Play className="size-3.5" />
              仅同步差异 ({diffCount})
            </Button>
            <Button
              size="sm"
              variant="default"
              disabled={!syncEnabled || allItems.length === 0 || isBatchActive}
              title={
                syncEnabled
                  ? `顺序同步全部 ${allItems.length} 个业务域并展示实时进度`
                  : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
              }
              onClick={handleSyncAll}
            >
              <Layers className="size-3.5" />
              一键全同步 ({allItems.length})
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="border-amber-500 bg-amber-50 text-amber-900 hover:bg-amber-100 dark:border-amber-600 dark:bg-amber-950/40 dark:text-amber-200"
              disabled={isBatchActive || reconcilableCount === 0}
              title="白天差异一键批量对账与物理清理（夜间 18:00-08:00 已自动按『同步一表→对账清理一表』免确认闭环）"
              onClick={() => setBatchReconcileOpen(true)}
            >
              <ShieldAlert className="size-3.5" />
              {selectedReconcilableDomains.length > 0
                ? `批量对账勾选 (${selectedReconcilableDomains.length})`
                : "一键批量对账"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setDeletedDrawerUnit("all");
                setDeletedDrawerOpen(true);
              }}
              title="点击展开查看已软删除（不参与看板统计）的本地隔离数据，支持恢复或二次确认物理删除"
            >
              <Trash2 className="size-3.5 text-muted-foreground" />
              已软删 ({totalDeletedCount.toLocaleString("zh-CN")})
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => void watermarksQuery.refetch()}
              disabled={watermarksQuery.isFetching || isBatchActive}
            >
              <RefreshCw
                className={`size-3.5 ${watermarksQuery.isFetching ? "animate-spin" : ""}`}
              />
              刷新
            </Button>
          </div>
        </CardHeader>

        <CardContent>
          {sliceTarget && (
            <div className="mb-3 flex flex-wrap items-end gap-2 rounded-lg border border-sky-300 bg-sky-50/60 px-3 py-2 text-xs dark:border-sky-800 dark:bg-sky-950/25">
              <div className="pb-1 font-medium text-foreground">
                按月切片补采：{sliceTarget.title}（{sliceTarget.domain}）
              </div>
              <label className="space-y-1">
                <span className="block text-[10px] text-muted-foreground">
                  起始月份
                </span>
                <Input
                  type="month"
                  className="h-7 w-32 text-xs"
                  value={sliceStartMonth}
                  onChange={(e) => setSliceStartMonth(e.target.value)}
                />
              </label>
              <span className="pb-1 text-muted-foreground">至</span>
              <label className="space-y-1">
                <span className="block text-[10px] text-muted-foreground">
                  截止月份
                </span>
                <Input
                  type="month"
                  className="h-7 w-32 text-xs"
                  value={sliceEndMonth}
                  onChange={(e) => setSliceEndMonth(e.target.value)}
                />
              </label>
              <Button
                size="xs"
                disabled={
                  sliceSubmitting || !sliceStartMonth || !sliceEndMonth
                }
                onClick={() => void handleSubmitSlice()}
              >
                {sliceSubmitting ? "提交中…" : "提交后台切片"}
              </Button>
              <Button
                size="xs"
                variant="ghost"
                onClick={() => setSliceTarget(null)}
              >
                取消
              </Button>
              <span className="max-w-xl pb-1 text-[10px] leading-relaxed text-muted-foreground">
                仅扫描所选月份范围；完成后回到水位增量，不再自动全量按月切片。可先“确认首同步完成”直接退出切片模式。
              </span>
            </div>
          )}
          {watermarksQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : watermarksQuery.isError ? (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>水位线加载失败</AlertTitle>
              <AlertDescription>
                {watermarksQuery.error instanceof Error
                  ? watermarksQuery.error.message
                  : "请求异常"}
              </AlertDescription>
            </Alert>
          ) : (
            <div className="max-h-[60vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[1220px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="w-9 px-2.5 py-2 text-center">
                      <input
                        type="checkbox"
                        checked={allVisibleSelected}
                        disabled={isBatchRunning || filtered.length === 0}
                        onChange={toggleSelectAllVisible}
                        aria-label="全选当前列表"
                        className="size-3.5 cursor-pointer accent-primary"
                      />
                    </th>
                    <th className="px-2.5 py-2">中文名称</th>
                    <th className="px-2.5 py-2">业务域编码</th>
                    <th className="px-2.5 py-2">同步模式</th>
                    <th className="px-2.5 py-2">状态</th>
                    <th className="px-2.5 py-2 text-right">本地行数</th>
                    <th className="px-2.5 py-2 text-right">远端差异</th>
                    <th className="px-2.5 py-2">水位游标 (cursor)</th>
                    <th className="px-2.5 py-2">最近同步时间</th>
                    <th className="px-2.5 py-2">进度与自动调度</th>
                    <th className="px-2.5 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {filtered.map((wm) => {
                    const isSelected = selectedDomains.has(wm.domain);
                    const hasRemote =
                      wm.remote_total !== null && wm.remote_total !== undefined;
                    const docExpandedOk = isDocExpandedMatch(wm);
                    const diffState = wm.diff_state ?? "";
                    const rowDiff = hasRemote
                      ? (wm.remote_total as number) - wm.record_count
                      : 0;
                    const diffAmount =
                      wm.diff_rows !== null && wm.diff_rows !== undefined
                        ? Math.abs(wm.diff_rows)
                        : Math.abs(rowDiff);
                    const needsSync = hasRowDiff(wm);
                    const isQueued = wm.status === "queued";
                    const isPartial = wm.status === "partial";
                    const isExecuting =
                      wm.status === "running" || wm.status === "queued";
                    const isTriggering =
                      wm.status === "running" ||
                      isQueued ||
                      (triggerMutation.isPending &&
                        triggerMutation.variables?.domain === wm.domain) ||
                      (isBatchRunning &&
                        batchProgress?.currentDomain === wm.domain);
                    const progressText = buildProgressText(wm, isExecuting);
                    const progressPct =
                      isExecuting &&
                      wm.progress_pages != null &&
                      wm.progress_total_pages != null &&
                      wm.progress_total_pages > 0
                        ? Math.min(
                            100,
                            Math.round(
                              (wm.progress_pages / wm.progress_total_pages) * 100,
                            ),
                          )
                        : null;
                    const pendingBadgeLabel =
                      diffState === "backfill_pending"
                        ? "待续拉"
                        : diffState === "backfill_queued"
                          ? "排队回填"
                          : diffState === "backfilling"
                            ? "回填中"
                            : diffState === "missing"
                              ? "缺行"
                              : diffState === "extra"
                                ? "待对账"
                                : "待同步";
                    return (
                      <tr
                        key={wm.id}
                        className={`hover:bg-muted/30 ${
                          isSelected
                            ? "bg-primary/5"
                            : needsSync
                              ? "bg-amber-50/75 dark:bg-amber-950/25"
                              : ""
                        }`}
                      >
                        <td className="px-2.5 py-2 text-center">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            disabled={isBatchRunning}
                            onChange={() => toggleSelectOne(wm.domain)}
                            aria-label={`选择 ${wm.domain_title}`}
                            className="size-3.5 cursor-pointer accent-primary"
                          />
                        </td>
                        <td className="px-2.5 py-2 font-medium" title={wm.sync_hint}>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span>{wm.domain_title}</span>
                            {needsSync && (
                              <Badge
                                variant="outline"
                                data-size="sm"
                                title={buildDiffBadgeTooltip(wm, diffState)}
                                className="cursor-help border-amber-400 bg-amber-100/80 text-[10px] text-amber-800 dark:border-amber-600 dark:bg-amber-950/60 dark:text-amber-300"
                              >
                                {pendingBadgeLabel}
                              </Badge>
                            )}
                          </div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[10px] font-normal text-muted-foreground">
                            {/* // [YS_SYNC_UPGRADE_V2] */}
                            <span
                              className={`cursor-help rounded border px-1 py-0.5 ${CATEGORY_BADGE_TONES[wm.sync_category ?? "master_data"] ?? CATEGORY_BADGE_TONES.master_data}`}
                              title={
                                CATEGORY_TOOLTIPS[wm.sync_category ?? "master_data"] ||
                                wm.dependency_hint ||
                                "Table Sync Registry 分类"
                              }
                            >
                              {CATEGORY_LABELS[wm.sync_category ?? "master_data"] ?? wm.sync_category}
                            </span>
                            {wm.inc_tier && (
                              <span
                                className={`rounded border px-1 py-0.5 font-mono ${
                                  wm.sync_channel === "fast"
                                    ? "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300"
                                    : wm.sync_channel === "night_slow"
                                      ? "border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-300"
                                      : "border-slate-300 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                                }`}
                                title={`实测增量分级：${wm.inc_tier}类 | 过滤模式：${wm.inc_filter_mode ?? "unknown"} | 通道：${wm.sync_channel ?? "unknown"}`}
                              >
                                {wm.inc_tier}类·
                                {wm.sync_channel === "fast"
                                  ? "快通道"
                                  : wm.sync_channel === "night_slow"
                                    ? "夜间慢通道"
                                    : "快照"}
                              </span>
                            )}
                            {wm.upstream_anchor_table && (
                              <span title={wm.dependency_hint || ""}>
                                依赖上游：{wm.upstream_anchor_table}
                              </span>
                            )}
                            {(wm.isolated_count ?? 0) > 0 && (
                              <button
                                type="button"
                                className="cursor-pointer text-rose-600 underline decoration-dotted hover:text-rose-700 dark:text-rose-400"
                                title="点击打开该表已软删隔离明细（已彻底退出看板统计，支持恢复或物理清理）"
                                onClick={() => {
                                  setDeletedDrawerUnit(wm.domain);
                                  setDeletedDrawerOpen(true);
                                }}
                              >
                                隔离 {wm.isolated_count}
                              </button>
                            )}
                            {(wm.frozen_count ?? 0) > 0 && (
                              <span
                                className="cursor-help text-sky-600 underline decoration-dotted dark:text-sky-400"
                                title="【已终态冻结】上游单据已关闭/结案满缓冲期，已冻结不再重复拉取以节省夜间 QPS 带宽。"
                              >
                                冻结 {wm.frozen_count}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 font-mono text-muted-foreground">
                          {wm.domain}
                        </td>
                        <td className="px-2.5 py-2">
                          <Badge variant="outline" className="font-mono text-[11px]">
                            {wm.sync_mode}
                          </Badge>
                        </td>
                        <td className="px-2.5 py-2" title={wm.last_error ?? undefined}>
                          {isQueued ? (
                            <Badge
                              variant="outline"
                              data-size="sm"
                              className="border-amber-400 bg-amber-50 text-amber-800 dark:border-amber-600 dark:bg-amber-950/40 dark:text-amber-300"
                            >
                              排队等待中
                            </Badge>
                          ) : isTriggering ? (
                            <Badge
                              variant="secondary"
                              data-size="sm"
                              className="gap-1 bg-sky-100 text-sky-800 dark:bg-sky-950/60 dark:text-sky-300"
                            >
                              <Loader2 className="size-3 animate-spin" />
                              后台同步中
                            </Badge>
                          ) : (
                            <StatusToneBadge
                              tone={
                                wm.status === "succeeded"
                                  ? "success"
                                  : wm.status === "failed"
                                    ? "danger"
                                    : wm.status === "partial"
                                      ? "info"
                                      : "neutral"
                              }
                            >
                              {wm.status === "partial" ? "待续拉(未运行)" : wm.status}
                            </StatusToneBadge>
                          )}
                        </td>
                        <td
                          className={`px-2.5 py-2 text-right font-mono font-medium ${
                            needsSync
                              ? "font-semibold text-amber-700 dark:text-amber-400"
                              : ""
                          }`}
                        >
                          {wm.record_count.toLocaleString("zh-CN")}
                        </td>
                        <td
                          className="px-2.5 py-2 text-right font-mono"
                          title={
                            wm.sync_hint ||
                            (hasRemote
                              ? `远端总量 ${(wm.remote_total as number).toLocaleString("zh-CN")} / 本地有效 ${wm.record_count.toLocaleString("zh-CN")}`
                              : "该用友接口不返回远端总行数")
                          }
                        >
                          {hasRemote ? (
                            docExpandedOk ||
                            diffState === "aligned" ||
                            rowDiff === 0 ? (
                              <div className="inline-flex items-center justify-end gap-1.5">
                                <span className="text-emerald-700 dark:text-emerald-400">
                                  0
                                </span>
                                {docExpandedOk && (
                                  <span
                                    className="rounded bg-emerald-100 px-1 py-0.5 text-[10px] font-medium text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                                    title={`本地按分录展开共 ${wm.record_count} 行，去重单据数 ${wm.doc_count} 与远端一致`}
                                  >
                                    已同步(分录展开)
                                  </span>
                                )}
                              </div>
                            ) : diffState === "backfilling" ||
                              diffState === "backfill_queued" ||
                              diffState === "backfill_pending" ? (
                              <span
                                className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                  diffState === "backfilling"
                                    ? "bg-sky-100 text-sky-800 dark:bg-sky-950/60 dark:text-sky-300"
                                    : "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                                }`}
                                title={wm.sync_hint}
                              >
                                {diffState === "backfilling"
                                  ? "回填中"
                                  : diffState === "backfill_queued"
                                    ? "排队回填"
                                    : "待续拉"}
                                {wm.diff_rows != null && wm.diff_rows < 0
                                  ? ` · 本地多 ${Math.abs(wm.diff_rows).toLocaleString("zh-CN")}`
                                  : diffAmount > 0
                                    ? ` · 缺 ${diffAmount.toLocaleString("zh-CN")}`
                                    : ""}
                              </span>
                            ) : diffState === "count_mismatch" ? (
                              <span
                                className="rounded bg-muted px-1.5 py-0.5 text-[10px] text-muted-foreground"
                                title={wm.sync_hint}
                              >
                                {wm.diff_rows != null && wm.diff_rows < 0
                                  ? `远端口径 · 本地多 ${diffAmount.toLocaleString("zh-CN")}`
                                  : `远端口径 · 缺 ${diffAmount.toLocaleString("zh-CN")}`}
                              </span>
                            ) : rowDiff > 0 ? (
                              <span className="rounded bg-amber-200/80 px-1.5 py-0.5 font-semibold text-amber-900 dark:bg-amber-900/60 dark:text-amber-200">
                                +{diffAmount.toLocaleString("zh-CN")}
                              </span>
                            ) : (
                              <div className="inline-flex items-center justify-end gap-1.5">
                                <span className="text-muted-foreground">0</span>
                                <span
                                  className="rounded bg-rose-100 px-1 py-0.5 text-[10px] font-semibold text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                                  title={wm.sync_hint}
                                >
                                  本地多 {Math.abs(rowDiff).toLocaleString("zh-CN")}
                                </span>
                              </div>
                            )
                          ) : diffState === "unsupported" ? (
                            <span
                              className="text-[10px] text-muted-foreground"
                              title={wm.sync_hint}
                            >
                              不支持直连
                            </span>
                          ) : diffState === "incremental_only" ? (
                            <span
                              className="text-[10px] text-muted-foreground"
                              title={wm.sync_hint}
                            >
                              仅增量
                            </span>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="max-w-[160px] truncate px-2.5 py-2 font-mono text-[11px] text-muted-foreground">
                          {wm.cursor ? fmtDateTime(wm.cursor) : "—"}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                          {fmtDateTime(wm.last_synced_at)}
                        </td>
                        <td className="min-w-[220px] px-2.5 py-2 text-muted-foreground">
                          {isExecuting && progressText ? (
                            <div className="space-y-1">
                              <div className="text-[11px] text-sky-700 dark:text-sky-300">
                                {progressText}
                              </div>
                              {progressPct != null && (
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                                  <div
                                    className="h-full rounded-full bg-primary transition-all"
                                    style={{ width: `${progressPct}%` }}
                                  />
                                </div>
                              )}
                            </div>
                          ) : isPartial && progressText ? (
                            <div className="space-y-0.5">
                              <div className="text-[11px] text-amber-700 dark:text-amber-400">
                                未运行（待续拉）· {progressText}
                              </div>
                              <div
                                className="line-clamp-2 text-[10px]"
                                title={wm.sync_hint}
                              >
                                {wm.sync_hint}
                              </div>
                            </div>
                          ) : (
                            <span
                              className="line-clamp-2 text-[10px]"
                              title={wm.sync_hint}
                            >
                              {wm.sync_hint || "—"}
                            </span>
                          )}
                          <div className="mt-1 text-[10px] text-muted-foreground">
                            {(() => {
                              if (wm.auto_sync_enabled === false) return "自动同步：关闭";
                              if (!wm.auto_sync_enabled) return "自动同步：—";
                              const nextRun = parseUtcDate(wm.next_run_at);
                              const lastSync = parseUtcDate(wm.last_synced_at);
                              if (!nextRun) {
                                return `自动：每 ${wm.interval_minutes ?? "—"} 分钟 · 下次待调度`;
                              }
                              if (lastSync && nextRun < lastSync) {
                                return `自动：每 ${wm.interval_minutes ?? "—"} 分钟 · 下次已过期（${fmtDateTime(wm.next_run_at)}，调度器可能未运行）`;
                              }
                              return `自动：每 ${wm.interval_minutes ?? "—"} 分钟 · 下次 ${fmtDateTime(wm.next_run_at)}`;
                            })()}
                          </div>
                          {wm.slice_capable && (
                            <div className="mt-0.5 text-[10px] text-muted-foreground">
                              {wm.slice_range_start && wm.slice_range_end
                                ? `切片范围：${wm.slice_range_start}~${wm.slice_range_end}`
                                : wm.backfill_done === false
                                  ? "切片表：待指定范围或确认首同步完成"
                                  : "切片表：已转水位增量"}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              size="xs"
                              variant="ghost"
                              onClick={() => onOpenUnitRecords(wm.domain)}
                            >
                              明细
                            </Button>
                            <Button
                              size="xs"
                              variant="outline"
                              disabled={
                                !syncEnabled ||
                                isTriggering ||
                                isBatchRunning ||
                                wm.live_supported === false
                              }
                              title={
                                wm.live_supported === false
                                  ? wm.sync_hint || "该业务域未配置用友直连 API"
                                  : syncEnabled
                                    ? `按服务端差异策略同步 ${wm.domain}（后台执行，自动从断点/水位续拉）`
                                    : "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
                              }
                              onClick={() => void handleTrigger(wm)}
                            >
                              {isTriggering ? (
                                <>
                                  <Loader2 className="size-3 animate-spin" />
                                  同步中…
                                </>
                              ) : (
                                <>
                                  <Play className="size-3" />
                                  触发同步
                                </>
                              )}
                            </Button>
                            {(wm.status === "running" || isQueued) && (
                              <Button
                                size="xs"
                                variant="ghost"
                                title="停止当前后台任务并保留断点"
                                onClick={() => {
                                  void stopUnitSyncApi(wm.domain).catch(() => undefined);
                                }}
                              >
                                <Square className="size-3" />
                              </Button>
                            )}
                            {wm.backfill_done === false &&
                              wm.status !== "running" &&
                              wm.status !== "queued" && (
                                <Button
                                  size="xs"
                                  variant="secondary"
                                  disabled={confirmingDomain === wm.domain}
                                  title="确认首次同步已完成：后续仅按水位增量，不再参与全量/按月切片"
                                  onClick={() => void handleConfirmBackfill(wm)}
                                >
                                  {confirmingDomain === wm.domain
                                    ? "确认中…"
                                    : "确认首同步完成"}
                                </Button>
                              )}
                            {wm.slice_capable && (
                              <Button
                                size="xs"
                                variant="ghost"
                                title="指定月份范围执行按月切片补采（不再自动全量切片）"
                                onClick={() => openSliceRange(wm)}
                              >
                                切片范围
                              </Button>
                            )}
                            {wm.reconcile_enabled && (
                              <Button
                                size="xs"
                                variant="outline"
                                className="border-amber-400 text-amber-800 hover:bg-amber-50 dark:border-amber-700 dark:text-amber-300 dark:hover:bg-amber-950/30"
                                title="两阶段对账清理：先 Dry-Run 预演无锚点/远端已删/历史重复，再确认软删或物理清理"
                                onClick={() =>
                                  setReconcileTarget({
                                    domain: wm.domain,
                                    title: wm.domain_title,
                                    purgeDaysDefault:
                                      wm.reconcile_purge_days_default ?? 7,
                                  })
                                }
                              >
                                一键对账清理
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <DeletedRecordsDrawer
        open={deletedDrawerOpen}
        watermarks={allItems}
        initialUnitKey={deletedDrawerUnit}
        onClose={() => setDeletedDrawerOpen(false)}
      />
      <BatchReconcileDialog
        open={batchReconcileOpen}
        selectedDomains={selectedReconcilableDomains}
        diffCount={diffCount}
        reconcilableCount={reconcilableCount}
        onClose={() => setBatchReconcileOpen(false)}
        onChanged={() => {
          void queryClient.invalidateQueries({ queryKey: ["sync"] });
        }}
      />
      {reconcileTarget && (
        <ReconcileDialog
          open={true}
          unitKey={reconcileTarget.domain}
          unitTitle={reconcileTarget.title}
          purgeDaysDefault={reconcileTarget.purgeDaysDefault}
          onClose={() => setReconcileTarget(null)}
          onChanged={() => {
            void queryClient.invalidateQueries({ queryKey: ["sync"] });
          }}
        />
      )}
    </div>
  );
}
