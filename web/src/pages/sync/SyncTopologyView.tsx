import {
  AlertCircle,
  AlertTriangle,
  Database,
  GitFork,
  RefreshCw,
  Search,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  fmtDateTime,
  type SyncTopologyNode,
  useSyncTopologyQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

const NODE_W = 200;
const NODE_H = 74;
const COL_GAP = 64;
const ROW_GAP = 16;
const PAD_X = 20;
const PAD_Y = 48;

export function SyncTopologyView({
  onOpenUnitRecords,
  onOpenUnitAnomalies,
}: {
  readonly onOpenUnitRecords: (unitKey: string, domainGroup?: string) => void;
  readonly onOpenUnitAnomalies: (unitKey: string) => void;
}) {
  const topologyQuery = useSyncTopologyQuery();
  const [search, setSearch] = useState("");
  const [selectedUnitKey, setSelectedUnitKey] = useState<string | null>(null);

  const domains = topologyQuery.data?.domains ?? [];
  const nodes = topologyQuery.data?.nodes ?? [];
  const edges = topologyQuery.data?.edges ?? [];

  const layout = useMemo(() => {
    const laneIndexMap = new Map<string, number>();
    domains.forEach((d, idx) => laneIndexMap.set(d.key, idx));

    const byLane = new Map<number, SyncTopologyNode[]>();
    for (const node of nodes) {
      const col = laneIndexMap.get(node.domain_group) ?? domains.length;
      const list = byLane.get(col) ?? [];
      list.push(node);
      byLane.set(col, list);
    }

    const posMap = new Map<
      string,
      { x: number; y: number; node: SyncTopologyNode }
    >();
    let maxRows = 1;
    for (const [col, list] of byLane.entries()) {
      maxRows = Math.max(maxRows, list.length);
      list.forEach((node, rowIdx) => {
        posMap.set(node.unit_key, {
          x: PAD_X + col * (NODE_W + COL_GAP),
          y: PAD_Y + rowIdx * (NODE_H + ROW_GAP),
          node,
        });
      });
    }

    const colCount = Math.max(domains.length, byLane.size, 1);
    const width = PAD_X * 2 + colCount * NODE_W + (colCount - 1) * COL_GAP;
    const height = PAD_Y + maxRows * (NODE_H + ROW_GAP) + 24;
    return { posMap, width, height };
  }, [domains, nodes]);

  const kw = search.trim().toLowerCase();
  const selectedNode = useMemo(
    () =>
      nodes.find((n) => n.unit_key === selectedUnitKey) ??
      nodes[0] ??
      null,
    [nodes, selectedUnitKey],
  );

  const activeKey = selectedNode?.unit_key ?? null;
  const connectedEdges = useMemo(() => {
    if (!activeKey) return [];
    return edges.filter(
      (e) => e.source === activeKey || e.target === activeKey,
    );
  }, [edges, activeKey]);

  if (topologyQuery.isLoading) {
    return <Skeleton className="h-[480px] w-full rounded-xl" />;
  }

  if (topologyQuery.isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle />
        <AlertTitle>拓扑数据加载失败</AlertTitle>
        <AlertDescription>
          {topologyQuery.error instanceof Error
            ? topologyQuery.error.message
            : "无法获取 /api/sync/topology"}
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="space-y-4">
      {/* 顶部控制栏与 6 泳道摘要 */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="flex items-center gap-1 font-medium text-foreground">
            <GitFork className="size-4 text-primary" />
            全链路业财拓扑（{nodes.length} 节点 / {edges.length} 关联边）
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-0.5 w-4 bg-blue-500" />
            显式外键关联
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-amber-500" />
            弱关联 / 易断链
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-2 left-2.5 size-3.5 text-muted-foreground" />
            <Input
              className="h-8 w-52 pl-8 text-xs"
              placeholder="定位节点编码或名称…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void topologyQuery.refetch()}
            disabled={topologyQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${topologyQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </div>

      {/* 主体：左侧 6 泳道 SVG 拓扑画布 + 右侧节点检查器 */}
      <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
        <div className="overflow-auto rounded-xl border bg-muted/15">
          <div
            className="relative"
            style={{ width: layout.width, height: layout.height }}
          >
            {/* 6 大泳道标题 */}
            {domains.map((d, idx) => (
              <div
                key={d.key}
                className="absolute top-2 flex items-center justify-between rounded-lg border bg-card px-2.5 py-1 text-[11px] font-semibold shadow-xs"
                style={{
                  left: PAD_X + idx * (NODE_W + COL_GAP),
                  width: NODE_W,
                }}
              >
                <span className="truncate">{d.label}</span>
                <span className="font-mono text-[10px] text-muted-foreground">
                  {d.unit_count}
                </span>
              </div>
            ))}

            {/* SVG 关联连线层 */}
            <svg
              className="pointer-events-none absolute inset-0"
              width={layout.width}
              height={layout.height}
            >
              <defs>
                <marker
                  id="arrow-explicit"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#3b82f6" />
                </marker>
                <marker
                  id="arrow-ambiguous"
                  viewBox="0 0 10 10"
                  refX="8"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#d97706" />
                </marker>
              </defs>
              {edges.map((edge) => {
                const src = layout.posMap.get(edge.source);
                const tgt = layout.posMap.get(edge.target);
                if (!src || !tgt) return null;
                const x1 = src.x + NODE_W;
                const y1 = src.y + NODE_H / 2;
                const x2 = tgt.x;
                const y2 = tgt.y + NODE_H / 2;
                const dx = Math.max(36, Math.abs(x2 - x1) * 0.45);
                const dPath = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
                const highlighted =
                  activeKey === edge.source || activeKey === edge.target;
                const isAmb = edge.kind === "ambiguous";
                return (
                  <path
                    key={edge.id}
                    d={dPath}
                    fill="none"
                    stroke={isAmb ? "#d97706" : "#3b82f6"}
                    strokeWidth={highlighted ? 2.4 : 1.3}
                    strokeDasharray={isAmb ? "5 4" : undefined}
                    opacity={activeKey ? (highlighted ? 0.95 : 0.22) : 0.65}
                    markerEnd={
                      isAmb ? "url(#arrow-ambiguous)" : "url(#arrow-explicit)"
                    }
                  />
                );
              })}
            </svg>

            {/* 节点卡片层 */}
            {Array.from(layout.posMap.values()).map(({ x, y, node }) => {
              const isSelected = activeKey === node.unit_key;
              const matched =
                !kw ||
                node.unit_key.toLowerCase().includes(kw) ||
                node.title.toLowerCase().includes(kw);
              return (
                <button
                  key={node.unit_key}
                  type="button"
                  onClick={() => setSelectedUnitKey(node.unit_key)}
                  style={{
                    left: x,
                    top: y,
                    width: NODE_W,
                    height: NODE_H,
                  }}
                  className={`absolute flex flex-col justify-between rounded-xl border p-2.5 text-left text-xs shadow-xs transition-all ${
                    isSelected
                      ? "border-primary bg-primary/5 ring-2 ring-primary/30"
                      : "bg-card hover:border-primary/50"
                  } ${matched ? "opacity-100" : "opacity-30"}`}
                >
                  <div className="flex items-start justify-between gap-1">
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-foreground">
                        {node.title}
                      </div>
                      <div className="truncate font-mono text-[10px] text-muted-foreground">
                        {node.unit_key}
                      </div>
                    </div>
                    {node.open_anomalies > 0 && (
                      <Badge
                        variant="destructive"
                        className="h-4 px-1 text-[10px]"
                      >
                        {node.open_anomalies}
                      </Badge>
                    )}
                  </div>
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-mono font-medium text-primary">
                      {node.local_rows.toLocaleString("zh-CN")} 行
                    </span>
                    <span className="text-[10px] text-muted-foreground">
                      {node.backfill_done ? "已全量" : node.status}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* 右侧节点详情检查器 */}
        <Card size="sm" className="h-fit">
          <CardHeader>
            <CardTitle className="text-sm">
              {selectedNode ? selectedNode.title : "点击节点查看详情"}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {selectedNode ? (
              <>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline" className="font-mono">
                    {selectedNode.unit_key}
                  </Badge>
                  <StatusToneBadge
                    tone={
                      selectedNode.status === "succeeded"
                        ? "success"
                        : "warning"
                    }
                  >
                    {selectedNode.status}
                  </StatusToneBadge>
                  {selectedNode.auto_sync_enabled && (
                    <StatusToneBadge tone="info">自动同步</StatusToneBadge>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-2 rounded-lg border bg-muted/30 p-2.5">
                  <div>
                    <div className="text-[11px] text-muted-foreground">
                      本地镜像行数
                    </div>
                    <div className="font-mono text-sm font-semibold">
                      {selectedNode.local_rows.toLocaleString("zh-CN")}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-muted-foreground">
                      未解决异常
                    </div>
                    <div className="font-mono text-sm font-semibold text-amber-600">
                      {selectedNode.open_anomalies}
                    </div>
                  </div>
                  <div className="col-span-2 text-[11px] text-muted-foreground">
                    最近同步：{fmtDateTime(selectedNode.last_synced_at)}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="font-semibold text-foreground">
                    上下游关联关系 ({connectedEdges.length})
                  </div>
                  {connectedEdges.length === 0 ? (
                    <p className="text-muted-foreground">暂无直接关联边</p>
                  ) : (
                    <div className="space-y-1.5">
                      {connectedEdges.map((e) => (
                        <div
                          key={e.id}
                          className="rounded-lg border p-2 text-[11px]"
                        >
                          <div className="flex items-center justify-between gap-1 font-medium">
                            <span>{e.label}</span>
                            <StatusToneBadge
                              tone={
                                e.kind === "ambiguous" ? "warning" : "info"
                              }
                            >
                              {e.source === selectedNode.unit_key
                                ? `→ ${e.target}`
                                : `← ${e.source}`}
                            </StatusToneBadge>
                          </div>
                          <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                            {e.join_fields}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex flex-col gap-2 pt-1">
                  <Button
                    size="sm"
                    onClick={() =>
                      onOpenUnitRecords(
                        selectedNode.unit_key,
                        selectedNode.domain_group,
                      )
                    }
                  >
                    <Database className="size-3.5" />
                    查看该单元明细记录
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onOpenUnitAnomalies(selectedNode.unit_key)}
                  >
                    <AlertTriangle className="size-3.5" />
                    查看关联异常 ({selectedNode.open_anomalies})
                  </Button>
                </div>
              </>
            ) : (
              <p className="text-muted-foreground">暂无可展示的拓扑节点。</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
