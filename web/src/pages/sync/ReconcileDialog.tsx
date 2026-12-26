import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createUnitReconcileJobApi,
  fetchReconcileJobApi,
  previewPurgeDeletedSyncRecordsApi,
  type SyncDeletedRecordsPurgePreviewResponse,
  type SyncReconcileExecuteResponse,
  type SyncReconcileJobItem,
  type SyncReconcilePreviewData,
} from "../../api/sync";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

const CATEGORY_LABELS: Record<string, string> = {
  orphan: "无锚点孤单",
  deleted_remote: "远端已删单",
  duplicate: "历史重复行",
};

const CATEGORY_TONES: Record<string, string> = {
  orphan: "border-amber-400 bg-amber-50 text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-300",
  deleted_remote: "border-rose-400 bg-rose-50 text-rose-800 dark:border-rose-700 dark:bg-rose-950/40 dark:text-rose-300",
  duplicate: "border-sky-400 bg-sky-50 text-sky-800 dark:border-sky-700 dark:bg-sky-950/40 dark:text-sky-300",
};

interface ReconcileDialogProps {
  readonly open: boolean;
  readonly unitKey: string;
  readonly unitTitle: string;
  readonly purgeDaysDefault: number;
  readonly onClose: () => void;
  readonly onChanged: () => void;
}

export function ReconcileDialog({
  open,
  unitKey,
  unitTitle,
  purgeDaysDefault,
  onClose,
  onChanged,
}: ReconcileDialogProps) {
  const [remoteVerify, setRemoteVerify] = useState(false);
  const [preview, setPreview] = useState<SyncReconcilePreviewData | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [executing, setExecuting] = useState<"soft" | "purge" | null>(null);
  const [executeError, setExecuteError] = useState<string | null>(null);
  const [result, setResult] = useState<SyncReconcileExecuteResponse | null>(null);
  const [activeJob, setActiveJob] = useState<SyncReconcileJobItem | null>(null);
  const [purgeDays, setPurgeDays] = useState(String(purgeDaysDefault));
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [purgePreview, setPurgePreview] =
    useState<SyncDeletedRecordsPurgePreviewResponse | null>(null);
  const [purgePreviewBusy, setPurgePreviewBusy] = useState(false);

  // [YS_MIRROR_RECONCILE_V1_4_0] 异步轮询辅助：提交后台任务后每 1.2s 轮询进度，彻底告别 HTTP 超时
  const pollReconcileJob = useCallback(async (jobId: string): Promise<SyncReconcileJobItem> => {
    for (let i = 0; i < 600; i += 1) {
      const latest = await fetchReconcileJobApi(jobId);
      setActiveJob(latest);
      if (latest.status === "succeeded" || latest.status === "failed") {
        return latest;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 1200));
    }
    throw new Error("后台对账任务仍在运行中，请稍后刷新查看结果");
  }, []);

  const runPreview = useCallback(
    async (verify: boolean) => {
      setPreviewLoading(true);
      setPreviewError(null);
      setResult(null);
      setExecuteError(null);
      setSelectedIds(new Set());
      try {
        const created = await createUnitReconcileJobApi(unitKey, {
          job_type: "preview",
          remote_verify: verify,
        });
        setActiveJob(created);
        const done = await pollReconcileJob(created.id);
        if (done.status === "failed") {
          throw new Error(done.error_message || "预演对账扫描失败");
        }
        setPreview((done.result_payload as unknown as SyncReconcilePreviewData) ?? null);
      } catch (err) {
        setPreview(null);
        setPreviewError(
          err instanceof Error ? err.message : "预演对账扫描失败",
        );
      } finally {
        setPreviewLoading(false);
      }
    },
    [pollReconcileJob, unitKey],
  );

  useEffect(() => {
    if (!open) return;
    setPurgeDays(String(purgeDaysDefault));
    setRemoteVerify(false);
    setPurgePreview(null);
    void runPreview(false);
  }, [open, purgeDaysDefault, runPreview]);

  const samples = useMemo(() => {
    if (!preview) return [];
    const rows: {
      category: string;
      id: string;
      row_uid?: string;
      doc_code?: string;
      material_code?: string;
      material_name?: string;
      project_code?: string;
      pubts?: string;
      biz_key?: string;
      anchor_key?: string;
    }[] = [];
    for (const category of ["orphan", "deleted_remote", "duplicate"]) {
      const cat = preview.categories[category];
      for (const raw of cat?.samples ?? []) {
        const s = raw as Record<string, unknown>;
        rows.push({
          category,
          id: String(s.id ?? ""),
          row_uid: s.row_uid ? String(s.row_uid) : undefined,
          doc_code: s.doc_code ? String(s.doc_code) : undefined,
          material_code: s.material_code ? String(s.material_code) : undefined,
          material_name: s.material_name ? String(s.material_name) : undefined,
          project_code: s.project_code ? String(s.project_code) : undefined,
          pubts: s.pubts ? String(s.pubts) : undefined,
          biz_key: s.biz_key ? String(s.biz_key) : undefined,
          anchor_key: s.anchor_key ? String(s.anchor_key) : undefined,
        });
      }
    }
    return rows;
  }, [preview]);

  const totalAnomalies = useMemo(() => {
    if (!preview) return 0;
    return ["orphan", "deleted_remote", "duplicate"].reduce(
      (acc, cat) => acc + (preview.categories[cat]?.count ?? 0),
      0,
    );
  }, [preview]);

  const toggleId = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const allSamplesSelected =
    samples.length > 0 && samples.every((s) => selectedIds.has(s.id));

  const toggleSelectAll = () => {
    if (allSamplesSelected) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(samples.map((s) => s.id)));
    }
  };

  const requestPurgeConfirm = async () => {
    if (!preview || executing || purgePreviewBusy) return;
    setExecuteError(null);
    if (selectedIds.size > 0) {
      setPurgePreview({
        total_rows: selectedIds.size,
        units: [
          {
            unit_key: unitKey,
            domain_title: unitTitle,
            total_rows: selectedIds.size,
            orphan_rows: 0,
            deleted_remote_rows: 0,
            duplicate_rows: 0,
            status_deleted_rows: 0,
          },
        ],
        warning_message:
          "本地为镜像库，物理清理后不可恢复，但源端 YonSuite 保留完整底账。",
      });
      return;
    }
    const days = Number(purgeDays);
    if (!Number.isFinite(days) || days < 0) {
      setExecuteError("请输入有效的清理天数（≥0）");
      return;
    }
    setPurgePreviewBusy(true);
    try {
      const p = await previewPurgeDeletedSyncRecordsApi({
        unit_key: unitKey,
        min_age_days: Math.max(0, days),
      });
      if (p.total_rows === 0) {
        setExecuteError(
          `当前表【${unitTitle}】没有已软删满 ${days} 天的记录可物理删除（请先点「确认软删隔离」，或将天数设为 0）。`,
        );
        return;
      }
      setPurgePreview(p);
    } catch (err) {
      setExecuteError(
        err instanceof Error ? err.message : "物理清理预览统计失败",
      );
    } finally {
      setPurgePreviewBusy(false);
    }
  };

  const handleExecute = async (mode: "soft" | "purge") => {
    if (!preview || executing) return;
    setPurgePreview(null);
    if (mode === "purge" && selectedIds.size === 0) {
      const days = Number(purgeDays);
      if (!Number.isFinite(days) || days < 0) {
        setExecuteError("请输入有效的清理天数（≥0）");
        return;
      }
    }
    setExecuting(mode);
    setExecuteError(null);
    try {
      const ids = Array.from(selectedIds);
      const created = await createUnitReconcileJobApi(unitKey, {
        job_type: mode,
        remote_verify: remoteVerify,
        ...(mode === "purge"
          ? ids.length > 0
            ? { ids }
            : { purge_days: Math.max(0, Number(purgeDays) || 0) }
          : {}),
      });
      setActiveJob(created);
      const done = await pollReconcileJob(created.id);
      if (done.status === "failed") {
        throw new Error(done.error_message || "对账清理执行失败");
      }
      setResult((done.result_payload as unknown as SyncReconcileExecuteResponse) ?? null);
      setSelectedIds(new Set());
      onChanged();
      void runPreview(remoteVerify);
    } catch (err) {
      setExecuteError(
        err instanceof Error ? err.message : "对账清理执行失败",
      );
    } finally {
      setExecuting(null);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
      <div className="flex max-h-[88vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl border bg-background shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b px-4 py-3">
          <div>
            <div className="flex items-center gap-2 text-sm font-semibold">
              <ShieldAlert className="size-4 text-amber-600" />
              一键对账清理 · {unitTitle}
              <Badge variant="outline" className="font-mono text-[10px]">
                {unitKey}
              </Badge>
            </div>
            <p className="mt-1 text-[11px] text-muted-foreground">
              两阶段安全执行：阶段一预演不修改数据；阶段二支持软删隔离（默认）或按已软删天数/勾选记录物理清理并写审计日志。
            </p>
          </div>
          <Button size="xs" variant="ghost" onClick={onClose}>
            <X className="size-3.5" />
          </Button>
        </div>

        <div className="flex-1 space-y-3 overflow-auto px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <input
                type="checkbox"
                className="size-3.5 accent-primary"
                checked={remoteVerify}
                onChange={(e) => setRemoteVerify(e.target.checked)}
                disabled={previewLoading || executing !== null}
              />
              调用远端 API 复核「远端已删单」（按全局限速执行，数据量大时耗时较长）
            </label>
            <Button
              size="xs"
              variant="outline"
              disabled={previewLoading || executing !== null}
              onClick={() => void runPreview(remoteVerify)}
            >
              <RefreshCw
                className={`size-3 ${previewLoading ? "animate-spin" : ""}`}
              />
              重新预演
            </Button>
          </div>

          {previewError && (
            <div className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">
              预演失败：{previewError}
            </div>
          )}

          {(previewLoading || executing !== null) && (
            <div className="space-y-2 rounded-lg border bg-muted/30 px-3 py-3 text-muted-foreground">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Loader2 className="size-4 animate-spin text-primary" />
                  <span>
                    {activeJob?.progress_stage ||
                      "正在后台异步执行对账任务（不阻塞页面）..."}
                  </span>
                </div>
                <span className="font-mono text-[11px] font-medium text-foreground">
                  {activeJob?.progress_pct ?? 10}%
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-primary transition-all duration-300"
                  style={{ width: `${Math.max(5, activeJob?.progress_pct ?? 10)}%` }}
                />
              </div>
            </div>
          )}

          {preview && !previewLoading && (
            <>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
                <div className="rounded-lg border px-3 py-2">
                  <div className="text-[10px] text-muted-foreground">活跃待检行</div>
                  <div className="text-lg font-semibold">
                    {preview.total_active_rows.toLocaleString("zh-CN")}
                  </div>
                </div>
                {(["orphan", "deleted_remote", "duplicate"] as const).map(
                  (cat) => (
                    <div key={cat} className="rounded-lg border px-3 py-2">
                      <div className="text-[10px] text-muted-foreground">
                        {CATEGORY_LABELS[cat]}
                      </div>
                      <div className="text-lg font-semibold">
                        {(preview.categories[cat]?.count ?? 0).toLocaleString(
                          "zh-CN",
                        )}
                      </div>
                    </div>
                  ),
                )}
                <div className="rounded-lg border px-3 py-2">
                  <div className="text-[10px] text-muted-foreground">
                    将自动冻结（上游终态）
                  </div>
                  <div className="text-lg font-semibold">
                    {preview.would_freeze_count.toLocaleString("zh-CN")}
                  </div>
                </div>
              </div>

              <div className="rounded-lg border bg-muted/25 px-3 py-2 text-[11px] leading-relaxed text-muted-foreground">
                <div>
                  上游锚点：{preview.upstream_anchor_keys.toLocaleString("zh-CN")} 个有效锚点键 /
                  终态锚点 {preview.terminal_anchor_keys.toLocaleString("zh-CN")} 个；远端复核状态：
                  <span className="font-medium text-foreground">
                    {String(preview.remote_check?.status ?? "unknown")}
                  </span>
                  {preview.remote_check?.remote_key_count != null
                    ? `（远端键 ${Number(preview.remote_check.remote_key_count).toLocaleString("zh-CN")} 个）`
                    : ""}
                </div>
                <div className="mt-0.5">{preview.message}</div>
              </div>

              <div className="rounded-lg border">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/40 px-3 py-1.5">
                  <span className="text-[11px] font-medium">
                    抽样预览（各分类最多 20 条，可勾选后执行物理清理）
                  </span>
                  <span className="text-[10px] text-muted-foreground">
                    已勾选 {selectedIds.size} 条
                  </span>
                </div>
                <div className="max-h-64 overflow-auto">
                  <table className="w-full min-w-[760px] text-left text-[11px]">
                    <thead className="sticky top-0 border-b bg-background text-muted-foreground">
                      <tr>
                        <th className="w-8 px-2 py-1.5 text-center">
                          <input
                            type="checkbox"
                            className="size-3.5 accent-primary"
                            title="全选/取消全选当前抽样记录"
                            checked={allSamplesSelected}
                            disabled={samples.length === 0}
                            onChange={toggleSelectAll}
                          />
                        </th>
                        <th className="px-2 py-1.5">分类</th>
                        <th className="px-2 py-1.5">单据号</th>
                        <th className="px-2 py-1.5">物料/项目</th>
                        <th className="px-2 py-1.5">业务唯一键</th>
                        <th className="px-2 py-1.5">锚点键</th>
                        <th className="px-2 py-1.5">pubts</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {samples.length === 0 ? (
                        <tr>
                          <td
                            colSpan={7}
                            className="px-3 py-4 text-center text-muted-foreground"
                          >
                            {/* [YS_SYNC_V126_EMPTY_GUIDE] */}
                            {preview?.remote_check?.status === "skipped_period_scoped" ? (
                              <div className="space-y-1">
                                <div className="font-medium text-foreground">
                                  全量底账切片保护已生效（未发现本地重复行）
                                </div>
                                <div className="text-[11px] text-emerald-700 dark:text-emerald-400">
                                  该表属于按月/按会计期间查询接口，系统已锁定禁止跨期全表判删，确保 24h 前历史月份底账绝不丢失。
                                </div>
                              </div>
                            ) : preview?.remote_check?.status === "skipped" ? (
                              <div className="space-y-1">
                                <div className="font-medium text-foreground">
                                  本地未发现无锚点孤单或历史重复行（当前未勾选远端 API 复核）
                                </div>
                                <div className="text-[11px] text-amber-700 dark:text-amber-400">
                                  若列表显示「待对账 / 本地多 N 行」，通常是「用友远端已删单」。请勾选上方
                                  <strong>「调用远端 API 复核『远端已删单』」</strong>
                                  后点击<strong>「重新预演」</strong>即可按完整性闸门安全核对并软删隔离。
                                </div>
                              </div>
                            ) : (
                              "未发现异常记录"
                            )}
                          </td>
                        </tr>
                      ) : (
                        samples.map((s) => (
                          <tr key={`${s.category}-${s.id}`} className="hover:bg-muted/30">
                            <td className="px-2 py-1.5 text-center">
                              <input
                                type="checkbox"
                                className="size-3.5 accent-primary"
                                checked={selectedIds.has(s.id)}
                                onChange={() => toggleId(s.id)}
                              />
                            </td>
                            <td className="px-2 py-1.5">
                              <span
                                className={`rounded border px-1 py-0.5 text-[10px] font-medium ${CATEGORY_TONES[s.category]}`}
                              >
                                {CATEGORY_LABELS[s.category]}
                              </span>
                            </td>
                            <td className="px-2 py-1.5 font-mono">{s.doc_code || "—"}</td>
                            <td className="max-w-[200px] truncate px-2 py-1.5">
                              {s.material_code || "—"}
                              {s.material_name ? ` · ${s.material_name}` : ""}
                              {s.project_code ? ` / ${s.project_code}` : ""}
                            </td>
                            <td className="max-w-[220px] truncate px-2 py-1.5 font-mono text-[10px]">
                              {s.biz_key || "—"}
                            </td>
                            <td className="max-w-[180px] truncate px-2 py-1.5 font-mono text-[10px]">
                              {s.anchor_key || "—"}
                            </td>
                            <td className="whitespace-nowrap px-2 py-1.5 text-muted-foreground">
                              {s.pubts || "—"}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {purgePreview && (
                <div className="space-y-2 rounded-lg border border-rose-400 bg-rose-50/90 px-3 py-2.5 text-rose-950 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-100">
                  <div className="flex items-center gap-1.5 font-semibold text-rose-700 dark:text-rose-300">
                    <AlertTriangle className="size-4 shrink-0" />
                    <span>
                      二次确认：即将物理彻底删除【{unitTitle} ({unitKey})】共{" "}
                      {purgePreview.total_rows.toLocaleString("zh-CN")} 行记录
                    </span>
                  </div>
                  <p className="text-[11px] text-rose-800 dark:text-rose-300">
                    ⚠️ 本地为镜像库，物理清理后不可恢复，但源端 YonSuite 保留完整底账（仅清理已软删/勾选异常行，不影响有效统计数据）。
                  </p>
                  <div className="flex items-center justify-end gap-2">
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={executing !== null}
                      onClick={() => setPurgePreview(null)}
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      variant="destructive"
                      disabled={executing !== null}
                      onClick={() => void handleExecute("purge")}
                    >
                      确认执行物理删除 ({purgePreview.total_rows.toLocaleString("zh-CN")} 行)
                    </Button>
                  </div>
                </div>
              )}
              {result && (
                <div className="rounded-lg border border-emerald-300 bg-emerald-50/70 px-3 py-2 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300">
                  <div className="flex items-center gap-1.5 font-medium">
                    <CheckCircle2 className="size-4" />
                    执行完成：{result.message}
                  </div>
                  <div className="mt-1 text-[11px] opacity-80">
                    审计日志 ID：{result.audit_id}
                    {result.frozen_count > 0 ? ` · 冻结 ${result.frozen_count} 条` : ""}
                  </div>
                </div>
              )}
              {executeError && (
                <div className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">
                  执行失败：{executeError}
                </div>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-3">
          <div className="text-[11px] text-muted-foreground">
            {preview
              ? `待处理异常 ${totalAnomalies.toLocaleString("zh-CN")} 条 · 已软删隔离池 ${(preview.soft_deleted_total ?? 0).toLocaleString("zh-CN")} 条（满 ${purgeDays} 天可清理 ${(preview.purgeable_now ?? 0).toLocaleString("zh-CN")} 条，每晚 20:00 后自动清理）`
              : "等待预演结果"}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] text-muted-foreground">
                物理清理阈值(天)
              </span>
              <Input
                type="number"
                min={0}
                className="h-7 w-16 text-xs"
                value={purgeDays}
                onChange={(e) => setPurgeDays(e.target.value)}
                disabled={previewLoading || executing !== null}
              />
            </div>
            <Button
              size="sm"
              variant="outline"
              disabled={!preview || previewLoading || executing !== null || purgePreviewBusy || (selectedIds.size === 0 && (preview.soft_deleted_total ?? 0) === 0)}
              onClick={() => void requestPurgeConfirm()}
              title={
                selectedIds.size > 0
                  ? `物理清理已勾选的 ${selectedIds.size} 条异常记录`
                  : `物理清理已软删超过 ${purgeDays} 天的隔离池记录（弹出精确行数二次确认）`
              }
            >
              {executing === "purge" || purgePreviewBusy ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Trash2 className="size-3.5" />
              )}
              {selectedIds.size > 0
                ? `物理清理选中 (${selectedIds.size})`
                : `物理清理（超 ${purgeDays} 天）`}
            </Button>
            <Button
              size="sm"
              variant="destructive"
              disabled={!preview || previewLoading || executing !== null || totalAnomalies === 0}
              onClick={() => void handleExecute("soft")}
              title="将异常记录更新为 orphan / deleted_remote / duplicate，立即从看板隐藏（推荐）"
            >
              {executing === "soft" ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <AlertTriangle className="size-3.5" />
              )}
              确认软删隔离 ({totalAnomalies.toLocaleString("zh-CN")})
            </Button>
            <Button size="sm" variant="ghost" onClick={onClose}>
              关闭
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
