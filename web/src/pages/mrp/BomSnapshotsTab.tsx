import { GitCompare, Plus, RefreshCw } from "lucide-react";
import { useState } from "react";
import { fmtMoney } from "../../api/gross-margin";
import {
  createBomSnapshotApi,
  useBomRelationsQuery,
  useBomSnapshotDiffQuery,
  useBomSnapshotsQuery,
  useInvalidateMrp,
} from "../../api/mrp";
import { fmtDateTime } from "../../api/sync";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function BomSnapshotsTab() {
  const invalidate = useInvalidateMrp();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [projectCode, setProjectCode] = useState("");

  const [newParentCode, setNewParentCode] = useState("");
  const [newProjectCode, setNewProjectCode] = useState("");
  const [newVersion, setNewVersion] = useState("V1.0");
  const [creating, setCreating] = useState(false);

  const [baseSnapId, setBaseSnapId] = useState<string | null>(null);
  const [targetSnapId, setTargetSnapId] = useState<string>("");

  const bomQuery = useBomRelationsQuery({
    page,
    page_size: 20,
    project_code: projectCode || undefined,
    search: search || undefined,
  });
  const snapsQuery = useBomSnapshotsQuery();
  const diffQuery = useBomSnapshotDiffQuery(
    baseSnapId,
    targetSnapId || null,
  );

  const snaps = snapsQuery.data ?? [];

  const handleCreateSnapshot = async () => {
    if (!newParentCode.trim()) return;
    setCreating(true);
    try {
      await createBomSnapshotApi({
        parentMaterialCode: newParentCode.trim(),
        projectCode: newProjectCode.trim() || null,
        versionLabel: newVersion.trim() || "V1.0",
      });
      setNewParentCode("");
      invalidate();
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* 1. BOM 快照创建与版本 Diff 对比 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-1.5 text-sm">
            <GitCompare className="size-4 text-primary" />
            BOM 版本快照与变更 Diff（共 {snaps.length} 份）
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Input
              className="h-8 w-40 text-xs font-mono"
              placeholder="母件编码（必填）"
              value={newParentCode}
              onChange={(e) => setNewParentCode(e.target.value)}
            />
            <Input
              className="h-8 w-36 text-xs font-mono"
              placeholder="项目编码（可选）"
              value={newProjectCode}
              onChange={(e) => setNewProjectCode(e.target.value)}
            />
            <Input
              className="h-8 w-24 text-xs"
              placeholder="版本号"
              value={newVersion}
              onChange={(e) => setNewVersion(e.target.value)}
            />
            <Button
              size="sm"
              disabled={creating || !newParentCode.trim()}
              onClick={() => void handleCreateSnapshot()}
            >
              <Plus className="size-3.5" />
              留存快照
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-3 text-xs">
          <div className="overflow-auto rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">快照编号</th>
                  <th className="px-2.5 py-2">母件 / 项目</th>
                  <th className="px-2.5 py-2">版本</th>
                  <th className="px-2.5 py-2 text-right">子件行数</th>
                  <th className="px-2.5 py-2 text-right">预估成本</th>
                  <th className="px-2.5 py-2">创建时间</th>
                  <th className="px-2.5 py-2 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {snaps.map((s) => (
                  <tr key={s.id} className="hover:bg-muted/30">
                    <td className="px-2.5 py-2 font-mono">{s.snapshotCode}</td>
                    <td className="px-2.5 py-2 font-mono">
                      {s.parentMaterialCode}
                      {s.projectCode ? ` · ${s.projectCode}` : ""}
                    </td>
                    <td className="px-2.5 py-2">{s.versionLabel}</td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {s.lineCount}
                    </td>
                    <td className="px-2.5 py-2 text-right font-mono">
                      {fmtMoney(s.totalEstimatedCost)}
                    </td>
                    <td className="px-2.5 py-2 text-muted-foreground">
                      {fmtDateTime(s.createdAt)}
                    </td>
                    <td className="px-2.5 py-2 text-right">
                      <Button
                        size="xs"
                        variant={baseSnapId === s.id ? "default" : "outline"}
                        onClick={() => setBaseSnapId(s.id)}
                      >
                        设为 Diff 基准
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {baseSnapId && (
            <div className="space-y-2.5 rounded-xl border border-primary/25 bg-primary/5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  BOM 版本差异对比（基准：{baseSnapId.slice(0, 8)}）
                </span>
                <select
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  value={targetSnapId}
                  onChange={(e) => setTargetSnapId(e.target.value)}
                >
                  <option value="">对比：当前最新 YS BOM</option>
                  {snaps
                    .filter((s) => s.id !== baseSnapId)
                    .map((s) => (
                      <option key={s.id} value={s.id}>
                        对比快照：{s.snapshotCode}
                      </option>
                    ))}
                </select>
              </div>

              {diffQuery.isLoading ? (
                <Skeleton className="h-24 w-full" />
              ) : diffQuery.data ? (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-3 text-muted-foreground">
                    <span>新增：{diffQuery.data.addedCount} 行</span>
                    <span>删减：{diffQuery.data.removedCount} 行</span>
                    <span>变更：{diffQuery.data.modifiedCount} 行</span>
                    <span>
                      成本差异：
                      <strong className="text-foreground">
                        {fmtMoney(diffQuery.data.totalCostDelta)}
                      </strong>
                    </span>
                  </div>
                  <div className="max-h-56 overflow-auto rounded-lg border bg-card">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b bg-muted text-muted-foreground">
                        <tr>
                          <th className="px-2 py-1.5">子件编码 / 名称</th>
                          <th className="px-2 py-1.5">变更类型</th>
                          <th className="px-2 py-1.5 text-right">原用量 → 现用量</th>
                          <th className="px-2 py-1.5 text-right">成本差</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y">
                        {diffQuery.data.diffs.map((d) => (
                          <tr key={d.componentCode}>
                            <td className="px-2 py-1.5 font-mono">
                              {d.componentCode} · {d.componentName}
                            </td>
                            <td className="px-2 py-1.5">
                              <StatusToneBadge
                                tone={
                                  d.changeType === "added"
                                    ? "success"
                                    : d.changeType === "removed"
                                      ? "danger"
                                      : "warning"
                                }
                              >
                                {d.changeType}
                              </StatusToneBadge>
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono">
                              {d.fromQty} → {d.toQty}
                            </td>
                            <td className="px-2 py-1.5 text-right font-mono">
                              {fmtMoney(d.costDelta)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </CardContent>
      </Card>

      {/* 2. BOM 关系分页查询 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm">
            母子件 BOM 关系查询（共{" "}
            {(bomQuery.data?.meta.total ?? 0).toLocaleString("zh-CN")} 行）
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              className="h-8 w-40 text-xs font-mono"
              placeholder="按项目编码过滤"
              value={projectCode}
              onChange={(e) => {
                setProjectCode(e.target.value);
                setPage(1);
              }}
            />
            <Input
              className="h-8 w-48 text-xs"
              placeholder="搜母件 / 子件编码或名称…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <Button
              size="sm"
              variant="outline"
              onClick={() => void bomQuery.refetch()}
            >
              <RefreshCw className="size-3.5" />
              刷新
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="max-h-[48vh] overflow-auto rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 border-b bg-muted text-muted-foreground">
                <tr>
                  <th className="px-2.5 py-2">项目编码</th>
                  <th className="px-2.5 py-2">母件编码</th>
                  <th className="px-2.5 py-2">子件编码 / 名称</th>
                  <th className="px-2.5 py-2 text-right">单耗用量</th>
                  <th className="px-2.5 py-2">状态</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(bomQuery.data?.data ?? []).map((r) => (
                  <tr key={r.id} className="hover:bg-muted/30">
                    <td className="px-2.5 py-1.5 font-mono">
                      {r.projectCode || "—"}
                    </td>
                    <td className="px-2.5 py-1.5 font-mono font-medium">
                      {r.parentCode}
                    </td>
                    <td className="px-2.5 py-1.5">
                      <span className="font-mono">{r.componentCode}</span> ·{" "}
                      {r.componentName}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono">
                      {r.unitQty}
                    </td>
                    <td className="px-2.5 py-1.5 text-muted-foreground">
                      {r.versionOrStatus}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              第 {bomQuery.data?.meta.page ?? page} /{" "}
              {bomQuery.data?.meta.totalPages ?? 1} 页
            </span>
            <div className="flex gap-2">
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
                disabled={page >= (bomQuery.data?.meta.totalPages ?? 1)}
                onClick={() => setPage((p) => p + 1)}
              >
                下一页
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
