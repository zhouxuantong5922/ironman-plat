import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RotateCcw,
  Search,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  fmtDateTime,
  previewPurgeDeletedSyncRecordsApi,
  type SyncDeletedRecordsPurgePreviewResponse,
  type SyncWatermarkItem,
  useDeletedSyncRecordsQuery,
  usePurgeDeletedRecordsMutation,
  useRestoreDeletedRecordsMutation,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "#components/ui/sheet";
import { Skeleton } from "#components/ui/skeleton";

export function DeletedRecordsDrawer({
  open,
  watermarks,
  initialUnitKey = "all",
  onClose,
}: {
  readonly open: boolean;
  readonly watermarks: readonly SyncWatermarkItem[];
  readonly initialUnitKey?: string;
  readonly onClose: () => void;
}) {
  const [unitKey, setUnitKey] = useState(initialUnitKey);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [notice, setNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [purgeConfirm, setPurgeConfirm] = useState<{
    readonly payload: { ids?: string[]; unit_key?: string; purge_all?: boolean };
    readonly preview: SyncDeletedRecordsPurgePreviewResponse;
  } | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setUnitKey(initialUnitKey || "all");
    setPage(1);
    setSelectedIds(new Set());
    setPurgeConfirm(null);
  }, [open, initialUnitKey]);

  const query = useDeletedSyncRecordsQuery(
    {
      page,
      page_size: 20,
      unit_key: unitKey,
      search: search || undefined,
    },
    open,
  );
  const purgeMut = usePurgeDeletedRecordsMutation();
  const restoreMut = useRestoreDeletedRecordsMutation();

  const items = query.data?.data ?? [];
  const meta = query.data?.meta;

  const titleMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const w of watermarks) map.set(w.domain, w.domain_title);
    return map;
  }, [watermarks]);

  const allPageSelected =
    items.length > 0 && items.every((item) => selectedIds.has(item.id));

  const toggleAllPage = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allPageSelected) {
        for (const item of items) next.delete(item.id);
      } else {
        for (const item of items) next.add(item.id);
      }
      return next;
    });
  };

  const toggleOne = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const openPurgePreview = async (payload: {
    ids?: string[];
    unit_key?: string;
    purge_all?: boolean;
  }) => {
    setNotice(null);
    setPreviewBusy(true);
    try {
      const preview = await previewPurgeDeletedSyncRecordsApi(payload);
      if (preview.total_rows === 0) {
        setNotice({ type: "error", text: "当前范围内没有可物理删除的已软删记录。" });
        return;
      }
      setPurgeConfirm({ payload, preview });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "物理删除预览统计失败",
      });
    } finally {
      setPreviewBusy(false);
    }
  };

  const handleConfirmPurge = async () => {
    if (!purgeConfirm) return;
    setNotice(null);
    try {
      const res = await purgeMut.mutateAsync(purgeConfirm.payload);
      setPurgeConfirm(null);
      setSelectedIds(new Set());
      setPage(1);
      setNotice({ type: "success", text: res.message });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "物理删除失败",
      });
    }
  };

  const handleRestore = async (mode: "selected" | "scope") => {
    setNotice(null);
    setPurgeConfirm(null);
    try {
      const payload =
        mode === "selected"
          ? { ids: Array.from(selectedIds) }
          : unitKey !== "all"
            ? { unit_key: unitKey }
            : { restore_all: true };
      const res = await restoreMut.mutateAsync(payload);
      setSelectedIds(new Set());
      setPage(1);
      setNotice({ type: "success", text: res.message });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "恢复失败",
      });
    }
  };

  return (
    <Sheet
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) onClose();
      }}
    >
      <SheetContent
        side="right"
        className="w-full overflow-y-auto sm:max-w-4xl"
      >
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2 text-base">
            <Trash2 className="size-4 text-muted-foreground" />
            已软删本地数据隔离区（默认不参与驾驶舱统计）
          </SheetTitle>
          <SheetDescription className="text-xs">
            展示已软删与对账隔离（远端已删 / 无锚点孤单 / 历史重复）记录，全局统计与宽表已自动剔除。支持一键原地恢复误软删数据，或二次确认后物理清除。
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 flex flex-col gap-4 px-4 pb-6">
          {notice && (
            <Alert variant={notice.type === "error" ? "destructive" : "default"}>
              {notice.type === "error" ? (
                <AlertCircle className="size-4" />
              ) : (
                <CheckCircle2 className="size-4 text-emerald-600" />
              )}
              <AlertTitle className="text-xs">
                {notice.type === "error" ? "操作失败" : "操作完成"}
              </AlertTitle>
              <AlertDescription className="text-xs">
                {notice.text}
              </AlertDescription>
            </Alert>
          )}

          {purgeConfirm && (
            <div className="space-y-2.5 rounded-xl border border-rose-400 bg-rose-50/85 p-3 text-xs text-rose-950 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-100">
              <div className="flex items-center gap-2 font-semibold text-rose-700 dark:text-rose-300">
                <AlertTriangle className="size-4 shrink-0" />
                <span>
                  二次确认：即将物理删除以下 {purgeConfirm.preview.units.length} 张表共{" "}
                  {purgeConfirm.preview.total_rows.toLocaleString("zh-CN")} 行已软删隔离记录
                </span>
              </div>
              <div className="max-h-40 overflow-auto rounded-lg border border-rose-200 bg-background/90 dark:border-rose-900">
                <table className="w-full text-left text-[11px]">
                  <thead className="border-b bg-muted/60 text-muted-foreground">
                    <tr>
                      <th className="px-2.5 py-1.5">表名（业务域）</th>
                      <th className="px-2.5 py-1.5 text-right">精确待删行数</th>
                      <th className="px-2.5 py-1.5">分类构成</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {purgeConfirm.preview.units.map((u) => (
                      <tr key={u.unit_key}>
                        <td className="px-2.5 py-1.5 font-medium">
                          {u.domain_title}{" "}
                          <span className="font-mono text-[10px] text-muted-foreground">
                            ({u.unit_key})
                          </span>
                        </td>
                        <td className="px-2.5 py-1.5 text-right font-mono font-semibold text-rose-700 dark:text-rose-300">
                          {u.total_rows.toLocaleString("zh-CN")}
                        </td>
                        <td className="px-2.5 py-1.5 text-[10px] text-muted-foreground">
                          {[
                            u.deleted_remote_rows > 0 ? `远端已删 ${u.deleted_remote_rows}` : "",
                            u.orphan_rows > 0 ? `无锚点孤单 ${u.orphan_rows}` : "",
                            u.duplicate_rows > 0 ? `历史重复 ${u.duplicate_rows}` : "",
                            u.status_deleted_rows > 0 ? `软删标记 ${u.status_deleted_rows}` : "",
                          ]
                            .filter(Boolean)
                            .join(" · ") || "已软删"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] font-medium text-rose-800 dark:text-rose-300">
                ⚠️ 本地为镜像库，物理清理后不可恢复，但源端 YonSuite 保留完整底账（仅作用已软删隔离数据，绝不触碰正常有效数据）。
              </p>
              <div className="flex items-center justify-end gap-2">
                <Button
                  size="xs"
                  variant="outline"
                  disabled={purgeMut.isPending}
                  onClick={() => setPurgeConfirm(null)}
                >
                  取消
                </Button>
                <Button
                  size="xs"
                  variant="destructive"
                  disabled={purgeMut.isPending}
                  onClick={() => void handleConfirmPurge()}
                >
                  {purgeMut.isPending ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <Trash2 className="size-3.5" />
                  )}
                  确认彻底物理删除 ({purgeConfirm.preview.total_rows.toLocaleString("zh-CN")} 行)
                </Button>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={unitKey}
              onChange={(e) => {
                setUnitKey(e.target.value);
                setPage(1);
                setSelectedIds(new Set());
                setPurgeConfirm(null);
              }}
              aria-label="按业务域筛选已软删数据"
            >
              <option value="all">全部业务域</option>
              {watermarks.map((w) => (
                <option key={w.domain} value={w.domain}>
                  {w.domain_title} ({w.deleted_count ?? 0})
                </option>
              ))}
            </select>

            <div className="flex min-w-[200px] flex-1 items-center gap-1.5">
              <Input
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    setPage(1);
                    setSearch(searchInput.trim());
                  }
                }}
                placeholder="搜索单据号、项目号、往来单位或物料…"
                className="h-8 text-xs"
              />
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setPage(1);
                  setSearch(searchInput.trim());
                }}
              >
                <Search className="size-3.5" />
                搜索
              </Button>
            </div>

            {selectedIds.size > 0 ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={restoreMut.isPending || purgeMut.isPending}
                onClick={() => void handleRestore("selected")}
                title="将勾选的误软删记录原地恢复为 active 并刷新统计宽表"
              >
                {restoreMut.isPending ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <RotateCcw className="size-3.5" />
                )}
                恢复选中 ({selectedIds.size})
              </Button>
            ) : (
              unitKey !== "all" &&
              (meta?.total ?? 0) > 0 && (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={restoreMut.isPending || purgeMut.isPending}
                  onClick={() => void handleRestore("scope")}
                  title="将当前筛选业务域的全部已软删记录恢复为正常有效状态"
                >
                  {restoreMut.isPending ? (
                    <Loader2 className="size-3.5 animate-spin" />
                  ) : (
                    <RotateCcw className="size-3.5" />
                  )}
                  恢复当前域
                </Button>
              )
            )}

            <Button
              size="sm"
              variant="destructive"
              disabled={selectedIds.size === 0 || purgeMut.isPending || previewBusy}
              onClick={() => void openPurgePreview({ ids: Array.from(selectedIds) })}
            >
              {previewBusy ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Trash2 className="size-3.5" />
              )}
              物理删除选中 ({selectedIds.size})
            </Button>

            <Button
              size="sm"
              variant="outline"
              disabled={(meta?.total ?? 0) === 0 || purgeMut.isPending || previewBusy}
              onClick={() =>
                void openPurgePreview(
                  unitKey !== "all" ? { unit_key: unitKey } : { purge_all: true },
                )
              }
            >
              物理清空{unitKey !== "all" ? "当前域" : "全部"}已软删
            </Button>
          </div>

          {query.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : query.isError ? (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>加载失败</AlertTitle>
              <AlertDescription>
                {query.error instanceof Error ? query.error.message : "请求异常"}
              </AlertDescription>
            </Alert>
          ) : items.length === 0 ? (
            <div className="rounded-lg border py-12 text-center text-xs text-muted-foreground">
              当前没有已软删除的本地隔离数据。
            </div>
          ) : (
            <>
              <div className="overflow-auto rounded-lg border">
                <table className="w-full min-w-[720px] text-left text-xs">
                  <thead className="border-b bg-muted text-muted-foreground">
                    <tr>
                      <th className="w-9 px-2.5 py-2 text-center">
                        <input
                          type="checkbox"
                          checked={allPageSelected}
                          onChange={toggleAllPage}
                          aria-label="全选当前页软删记录"
                          className="size-3.5 cursor-pointer accent-primary"
                        />
                      </th>
                      <th className="px-2.5 py-2">业务域</th>
                      <th className="px-2.5 py-2">隔离状态</th>
                      <th className="px-2.5 py-2">单据号</th>
                      <th className="px-2.5 py-2">项目号</th>
                      <th className="px-2.5 py-2">往来单位 / 物料</th>
                      <th className="px-2.5 py-2 text-right">金额</th>
                      <th className="px-2.5 py-2">标记时间</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {items.map((item) => {
                      const checked = selectedIds.has(item.id);
                      return (
                        <tr
                          key={item.id}
                          className={
                            checked ? "bg-destructive/5" : "hover:bg-muted/30"
                          }
                        >
                          <td className="px-2.5 py-2 text-center">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleOne(item.id)}
                              aria-label={`选择 ${item.doc_code}`}
                              className="size-3.5 cursor-pointer accent-primary"
                            />
                          </td>
                          <td className="px-2.5 py-2">
                            <Badge variant="outline" data-size="sm">
                              {titleMap.get(item.unit_key) ?? item.unit_key}
                            </Badge>
                          </td>
                          <td className="px-2.5 py-2">
                            <Badge variant="secondary" data-size="sm">
                              {item.sync_status === "orphan"
                                ? "无锚点孤单"
                                : item.sync_status === "deleted_remote"
                                  ? "远端已删"
                                  : item.sync_status === "duplicate"
                                    ? "历史重复"
                                    : "已软删"}
                            </Badge>
                          </td>
                          <td className="px-2.5 py-2 font-mono font-medium">
                            {item.doc_code}
                          </td>
                          <td className="px-2.5 py-2 font-mono text-muted-foreground">
                            {item.project_code || "—"}
                          </td>
                          <td className="max-w-[200px] truncate px-2.5 py-2 text-muted-foreground">
                            {item.partner_name || item.material_name || "—"}
                          </td>
                          <td className="px-2.5 py-2 text-right font-mono">
                            {item.amount !== null && item.amount !== undefined
                              ? item.amount.toLocaleString("zh-CN", {
                                  maximumFractionDigits: 2,
                                })
                              : "—"}
                          </td>
                          <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                            {fmtDateTime(item.synced_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {meta && meta.total_pages > 1 && (
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>
                    共 {meta.total.toLocaleString("zh-CN")} 条 · 第 {meta.page} /{" "}
                    {meta.total_pages} 页
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                    >
                      <ChevronLeft className="size-3.5" />
                      上一页
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={page >= meta.total_pages}
                      onClick={() =>
                        setPage((p) => Math.min(meta.total_pages, p + 1))
                      }
                    >
                      下一页
                      <ChevronRight className="size-3.5" />
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
