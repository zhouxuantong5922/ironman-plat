import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Search,
  Trash2,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  fmtDateTime,
  type SyncWatermarkItem,
  useDeletedSyncRecordsQuery,
  usePurgeDeletedRecordsMutation,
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
  onClose,
}: {
  readonly open: boolean;
  readonly watermarks: readonly SyncWatermarkItem[];
  readonly onClose: () => void;
}) {
  const [unitKey, setUnitKey] = useState("all");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [notice, setNotice] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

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

  const handlePurgeSelected = async () => {
    if (selectedIds.size === 0) return;
    if (
      !window.confirm(
        `确认彻底物理删除已勾选的 ${selectedIds.size} 条软删记录？删除后不可恢复（不影响有效业务数据）。`,
      )
    ) {
      return;
    }
    setNotice(null);
    try {
      const res = await purgeMut.mutateAsync({ ids: Array.from(selectedIds) });
      setSelectedIds(new Set());
      setNotice({ type: "success", text: res.message });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "彻底删除失败",
      });
    }
  };

  const handlePurgeAll = async () => {
    const scopeText =
      unitKey !== "all"
        ? `【${titleMap.get(unitKey) ?? unitKey}】下的全部软删记录`
        : "全库所有已软删记录";
    if (
      !window.confirm(
        `确认彻底物理清空${scopeText}？删除后不可恢复（仅删除 status=DELETED 的隔离数据，不影响有效数据）。`,
      )
    ) {
      return;
    }
    setNotice(null);
    try {
      const res = await purgeMut.mutateAsync(
        unitKey !== "all" ? { unit_key: unitKey } : { purge_all: true },
      );
      setSelectedIds(new Set());
      setPage(1);
      setNotice({ type: "success", text: res.message });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "清空失败",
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
            展示全量对账时发现用友远端已删除、并在本地标记为 DELETED
            的隔离记录。您可按需勾选并彻底物理删除本地记录。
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
                {notice.type === "error" ? "清理失败" : "清理完成"}
              </AlertTitle>
              <AlertDescription className="text-xs">
                {notice.text}
              </AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={unitKey}
              onChange={(e) => {
                setUnitKey(e.target.value);
                setPage(1);
                setSelectedIds(new Set());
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

            <Button
              size="sm"
              variant="destructive"
              disabled={selectedIds.size === 0 || purgeMut.isPending}
              onClick={() => void handlePurgeSelected()}
            >
              {purgeMut.isPending ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Trash2 className="size-3.5" />
              )}
              彻底删除选中 ({selectedIds.size})
            </Button>

            <Button
              size="sm"
              variant="outline"
              disabled={(meta?.total ?? 0) === 0 || purgeMut.isPending}
              onClick={() => void handlePurgeAll()}
            >
              清空{unitKey !== "all" ? "当前域" : "全部"}已软删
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
