import {
  CheckCircle2,
  Clock,
  Edit3,
  ExternalLink,
  GitBranch,
  Layers,
  Lock,
  Plus,
  Printer,
  RefreshCw,
  Trash2,
  Zap,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import {
  createRoadmapItemApi,
  deleteRoadmapItemApi,
  fetchRoadmapItemsApi,
  type RoadmapCategory,
  type RoadmapItem,
  type RoadmapItemPayload,
  type RoadmapLayer,
  type RoadmapListResponse,
  type RoadmapPriority,
  type RoadmapStatus,
  type RoadmapTrack,
  updateRoadmapItemApi,
} from "../../api/roadmap";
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

const LAYER_LABELS: Record<RoadmapLayer, string> = {
  L1_INFRA: "L1 基础设施底座",
  L2_DATA: "L2 数据与计算服务",
  L3_AI: "L3 AI 赋能中枢",
  L4_APP: "L4 统一平台与应用",
  L5_PORTAL: "L5 用户入口与治理",
};

const CATEGORY_META: Record<
  RoadmapCategory,
  { label: string; badgeClass: string }
> = {
  build: {
    label: "自研开发",
    badgeClass: "bg-blue-100 text-blue-800 border-blue-200",
  },
  external: {
    label: "外部/基础建设",
    badgeClass: "bg-amber-100 text-amber-800 border-amber-200",
  },
  integrate: {
    label: "对接体现",
    badgeClass: "bg-emerald-100 text-emerald-800 border-emerald-200",
  },
};

const STATUS_META: Record<
  RoadmapStatus,
  { label: string; badgeClass: string }
> = {
  live: { label: "已投产", badgeClass: "bg-emerald-600 text-white" },
  in_progress: { label: "推进中", badgeClass: "bg-blue-600 text-white" },
  planned: { label: "规划中", badgeClass: "bg-slate-200 text-slate-700" },
  blocked: { label: "受阻待拍板", badgeClass: "bg-red-600 text-white" },
  paused: { label: "暂缓观察", badgeClass: "bg-slate-400 text-white" },
};

const EMPTY_FORM: RoadmapItemPayload = {
  code: "",
  title: "",
  layer: "L4_APP",
  category: "build",
  track: "system",
  status: "planned",
  priority: "P1",
  maturity_score: 0,
  progress_pct: 0,
  can_parallel: false,
  depends_on: [],
  owner_dept: "数字化部 / IT",
  leadership_support_need: "",
  route_path: "",
  notes: "",
};

export default function RoadmapEvalPage() {
  const [data, setData] = useState<RoadmapListResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<
    "matrix" | "parallel" | "leadership"
  >("matrix");
  const [filterCategory, setFilterCategory] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [filterTrack, setFilterTrack] = useState<string>("all");

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<RoadmapItem | null>(null);
  const [form, setForm] = useState<RoadmapItemPayload>(EMPTY_FORM);
  const [depsText, setDepsText] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchRoadmapItemsApi();
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    return items.filter((it) => {
      if (filterCategory !== "all" && it.category !== filterCategory) {
        return false;
      }
      if (filterStatus !== "all" && it.status !== filterStatus) return false;
      if (filterTrack !== "all" && it.track !== filterTrack) return false;
      return true;
    });
  }, [data, filterCategory, filterStatus, filterTrack]);

  const openCreate = () => {
    setEditingItem(null);
    setForm({ ...EMPTY_FORM });
    setDepsText("");
    setDialogOpen(true);
  };

  const openEdit = (item: RoadmapItem) => {
    setEditingItem(item);
    setForm({
      code: item.code,
      title: item.title,
      layer: item.layer,
      category: item.category,
      track: item.track,
      status: item.status,
      priority: item.priority,
      maturity_score: item.maturity_score,
      progress_pct: item.progress_pct,
      can_parallel: item.can_parallel,
      depends_on: [...item.depends_on],
      owner_dept: item.owner_dept,
      leadership_support_need: item.leadership_support_need,
      route_path: item.route_path ?? "",
      notes: item.notes,
    });
    setDepsText(item.depends_on.join(", "));
    setDialogOpen(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    const deps = depsText
      .split(/[,，\s]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    try {
      const payload: RoadmapItemPayload = {
        ...form,
        depends_on: deps,
        route_path: (form.route_path || "").trim() || null,
      };
      if (editingItem) {
        await updateRoadmapItemApi(editingItem.id, payload);
      } else {
        await createRoadmapItemApi(payload);
      }
      setDialogOpen(false);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleQuickStatus = async (item: RoadmapItem, nextStatus: RoadmapStatus) => {
    try {
      const nextProgress =
        nextStatus === "live"
          ? 100
          : nextStatus === "planned"
            ? Math.min(item.progress_pct, 20)
            : item.progress_pct;
      await updateRoadmapItemApi(item.id, {
        status: nextStatus,
        progress_pct: nextProgress,
      });
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDelete = async (item: RoadmapItem) => {
    try {
      await deleteRoadmapItemApi(item.id);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const summary = data?.summary;
  const parallelReadyItems = (data?.items ?? []).filter(
    (it) => it.status !== "live" && it.unmet_depends_on.length === 0 && it.can_parallel,
  );
  const serialBlockedItems = (data?.items ?? []).filter(
    (it) => it.status !== "live" && it.unmet_depends_on.length > 0,
  );

  return (
    <div className="space-y-4">
      {/* 顶部标题与操作栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-xs text-muted-foreground">
            总览与治理 › 动态能力评估与演进账本（落库可编辑）
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            平台规划评估与演进控制台
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            明确区分「自研开发 / 外部基建 / 对接体现」，看清先后硬依赖与可并行通道，按领导投入与资源变化随时调整进度与成熟度。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void loadData()}>
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
          <Button size="sm" variant="outline" onClick={() => window.print()}>
            <Printer className="size-3.5" />
            打印汇报
          </Button>
          <Button size="sm" onClick={openCreate}>
            <Plus className="size-3.5" />
            新增规划能力
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
          {errorMsg}
        </div>
      )}

      {/* 核心指标卡片 */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">总规划能力</div>
          <div className="mt-1 text-xl font-bold">{summary?.total ?? 0} 项</div>
          <div className="text-[11px] text-emerald-700">
            已投产 {summary?.by_status.live ?? 0} · 推进中{" "}
            {summary?.by_status.in_progress ?? 0}
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">自研开发 (Build)</div>
          <div className="mt-1 text-xl font-bold text-blue-700">
            {summary?.by_category.build ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">铁人 IT 核心自研</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">外部/基础建设</div>
          <div className="mt-1 text-xl font-bold text-amber-700">
            {summary?.by_category.external ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">开源/硬件/制度</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">对接体现</div>
          <div className="mt-1 text-xl font-bold text-emerald-700">
            {summary?.by_category.integrate ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">镜像/SSO/API 聚合</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">立即可并行推进</div>
          <div className="mt-1 text-xl font-bold text-indigo-700">
            {summary?.ready_parallel_count ?? 0} 项
          </div>
          <div className="text-[11px] text-muted-foreground">无前置阻塞可先做</div>
        </div>
        <div className="rounded-xl border bg-card p-3">
          <div className="text-[11px] text-muted-foreground">平均成熟度 / 进度</div>
          <div className="mt-1 text-xl font-bold">
            {summary?.avg_maturity ?? 0}/5
          </div>
          <div className="text-[11px] text-muted-foreground">
            综合进度 {summary?.avg_progress_pct ?? 0}%
          </div>
        </div>
      </div>

      {/* 视图切换 + 筛选栏 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card p-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="sm"
            variant={viewMode === "matrix" ? "default" : "ghost"}
            onClick={() => setViewMode("matrix")}
          >
            <Layers className="size-3.5" />
            三类属性评估台账
          </Button>
          <Button
            size="sm"
            variant={viewMode === "parallel" ? "default" : "ghost"}
            onClick={() => setViewMode("parallel")}
          >
            <GitBranch className="size-3.5" />
            串行硬依赖 vs 可并行通道
          </Button>
          <Button
            size="sm"
            variant={viewMode === "leadership" ? "default" : "ghost"}
            onClick={() => setViewMode("leadership")}
          >
            <Zap className="size-3.5" />
            领导资源拍板清单
          </Button>
        </div>

        {viewMode === "matrix" && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={filterCategory}
              onChange={(e) => setFilterCategory(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部建设属性</option>
              <option value="build">仅自研开发</option>
              <option value="external">仅外部/基础建设</option>
              <option value="integrate">仅对接体现</option>
            </select>
            <select
              value={filterTrack}
              onChange={(e) => setFilterTrack(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部双轨方向</option>
              <option value="system">轨道A：系统化标准规范</option>
              <option value="ai_parallel">轨道B：AI 并行体验</option>
            </select>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部状态</option>
              <option value="live">已投产</option>
              <option value="in_progress">推进中</option>
              <option value="planned">规划中</option>
              <option value="blocked">受阻待拍板</option>
              <option value="paused">暂缓观察</option>
            </select>
          </div>
        )}
      </div>

      {/* 视图 1：三类属性可编辑评估台账 */}
      {viewMode === "matrix" && (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full min-w-[960px] text-left text-xs">
            <thead className="border-b bg-muted/40 text-[11px] text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">编号 / 分层</th>
                <th className="px-3 py-2.5">能力项与备注</th>
                <th className="px-3 py-2.5">建设属性 / 轨道</th>
                <th className="px-3 py-2.5">前置依赖 / 并行</th>
                <th className="px-3 py-2.5">状态（可速切）</th>
                <th className="px-3 py-2.5">进度 & 成熟度</th>
                <th className="px-3 py-2.5 text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filteredItems.map((it) => (
                <tr key={it.id} className="hover:bg-muted/20">
                  <td className="px-3 py-2.5 align-top">
                    <div className="font-mono font-bold text-slate-800 dark:text-foreground">
                      {it.code}
                    </div>
                    <div className="mt-0.5 text-[10px] text-muted-foreground">
                      {LAYER_LABELS[it.layer]}
                    </div>
                    <Badge variant="outline" className="mt-1 text-[10px]">
                      {it.priority}
                    </Badge>
                  </td>
                  <td className="max-w-xs px-3 py-2.5 align-top">
                    <div className="font-semibold text-foreground">{it.title}</div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      责任方：{it.owner_dept}
                    </div>
                    {it.notes && (
                      <div className="mt-1 text-[11px] text-slate-600 dark:text-slate-400">
                        {it.notes}
                      </div>
                    )}
                    {it.route_path && (
                      <Link
                        to={it.route_path}
                        className="mt-1 inline-flex items-center gap-1 text-[11px] text-blue-600 hover:underline"
                      >
                        进入页面 ({it.route_path})
                        <ExternalLink className="size-3" />
                      </Link>
                    )}
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <span
                      className={`inline-block rounded-md border px-2 py-0.5 text-[11px] font-medium ${CATEGORY_META[it.category].badgeClass}`}
                    >
                      {CATEGORY_META[it.category].label}
                    </span>
                    <div className="mt-1.5 text-[11px] text-muted-foreground">
                      {it.track === "ai_parallel"
                        ? "⚡ AI 并行体验轨"
                        : "🧱 系统化规范轨"}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    {it.depends_on.length === 0 ? (
                      <span className="text-[11px] text-emerald-700">无硬前置</span>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        {it.depends_on.map((dep) => {
                          const unmet = it.unmet_depends_on.includes(dep);
                          return (
                            <span
                              key={dep}
                              className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                                unmet
                                  ? "bg-red-100 text-red-700"
                                  : "bg-emerald-100 text-emerald-700"
                              }`}
                            >
                              {unmet ? "⏳" : "✓"} {dep}
                            </span>
                          );
                        })}
                      </div>
                    )}
                    <div className="mt-1.5 text-[10px] text-muted-foreground">
                      {it.can_parallel ? "允许并行推进" : "需按序串行"}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <select
                      value={it.status}
                      onChange={(e) =>
                        void handleQuickStatus(it, e.target.value as RoadmapStatus)
                      }
                      className={`h-7 rounded-md px-2 text-[11px] font-medium ${STATUS_META[it.status].badgeClass}`}
                    >
                      <option value="live" className="bg-white text-slate-900">
                        已投产
                      </option>
                      <option value="in_progress" className="bg-white text-slate-900">
                        推进中
                      </option>
                      <option value="planned" className="bg-white text-slate-900">
                        规划中
                      </option>
                      <option value="blocked" className="bg-white text-slate-900">
                        受阻待拍板
                      </option>
                      <option value="paused" className="bg-white text-slate-900">
                        暂缓观察
                      </option>
                    </select>
                  </td>
                  <td className="px-3 py-2.5 align-top">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-mono font-semibold">
                        {it.progress_pct}%
                      </span>
                      <span className="text-amber-600">
                        {"★".repeat(it.maturity_score)}
                        {"☆".repeat(5 - it.maturity_score)}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-28 overflow-hidden rounded-full bg-slate-200">
                      <div
                        className="h-full bg-blue-600"
                        style={{ width: `${it.progress_pct}%` }}
                      />
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right align-top">
                    <div className="inline-flex items-center gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => openEdit(it)}
                        title="编辑能力评估详情"
                      >
                        <Edit3 className="size-3.5" />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void handleDelete(it)}
                        title="删除此项"
                      >
                        <Trash2 className="size-3.5 text-red-500" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 视图 2：串行硬依赖 vs 立即可并行通道 */}
      {viewMode === "parallel" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 dark:border-indigo-900/50 dark:bg-indigo-950/20">
            <div className="flex items-center gap-2 font-semibold text-indigo-900 dark:text-indigo-300">
              <CheckCircle2 className="size-4" />
              零前置阻塞 · 立即可并行推进 ({parallelReadyItems.length} 项)
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              不依赖其他部门先行改流程，IT 或单个部门立刻就能做出直观体感。
            </p>
            <div className="mt-3 space-y-2">
              {parallelReadyItems.map((it) => (
                <div
                  key={it.id}
                  className="rounded-lg border bg-card p-3 text-xs shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      [{it.code}] {it.title}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] ${CATEGORY_META[it.category].badgeClass}`}
                    >
                      {CATEGORY_META[it.category].label}
                    </span>
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    当前进度 {it.progress_pct}% · 责任方：{it.owner_dept}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 dark:border-amber-900/50 dark:bg-amber-950/20">
            <div className="flex items-center gap-2 font-semibold text-amber-900 dark:text-amber-300">
              <Lock className="size-4" />
              存在未完成前置硬依赖 · 必须串行等待 ({serialBlockedItems.length} 项)
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              前置条件未落稳前强行开发会返工，先推动红色未满足的前置项。
            </p>
            <div className="mt-3 space-y-2">
              {serialBlockedItems.map((it) => (
                <div
                  key={it.id}
                  className="rounded-lg border bg-card p-3 text-xs shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      [{it.code}] {it.title}
                    </span>
                    <Badge variant="outline">{it.priority}</Badge>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[11px]">
                    <Clock className="size-3 text-red-500" />
                    <span className="text-red-700">等待前置：</span>
                    {it.unmet_depends_on.map((dep) => (
                      <span
                        key={dep}
                        className="rounded bg-red-100 px-1.5 py-0.5 font-mono text-[10px] text-red-700"
                      >
                        {dep}
                      </span>
                    ))}
                  </div>
                  {it.leadership_support_need && (
                    <div className="mt-1 text-[11px] text-amber-800 dark:text-amber-300">
                      解锁所需支持：{it.leadership_support_need}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 视图 3：领导资源拍板清单 */}
      {viewMode === "leadership" && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {(data?.items ?? [])
            .filter((it) => it.status !== "live" && it.leadership_support_need)
            .map((it) => (
              <div key={it.id} className="rounded-xl border bg-card p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-foreground">
                    [{it.code}] {it.title}
                  </div>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-medium ${STATUS_META[it.status].badgeClass}`}
                  >
                    {STATUS_META[it.status].label}
                  </span>
                </div>
                <div className="mt-2 rounded-lg bg-amber-50/80 p-2.5 text-amber-950 dark:bg-amber-950/30 dark:text-amber-200">
                  <strong>需要领导拍板 / 部门配合：</strong>
                  {it.leadership_support_need}
                </div>
                <div className="mt-2 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>
                    属性：{CATEGORY_META[it.category].label} · 责任方：{it.owner_dept}
                  </span>
                  <Button size="sm" variant="ghost" onClick={() => openEdit(it)}>
                    调整评估
                  </Button>
                </div>
              </div>
            ))}
        </div>
      )}

      {/* 新增 / 编辑弹窗 */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-h-[88vh] max-w-xl overflow-y-auto text-xs">
          <DialogHeader>
            <DialogTitle>
              {editingItem ? `编辑规划项 · ${editingItem.code}` : "新增平台规划能力"}
            </DialogTitle>
            <DialogDescription>
              所有修改实时写入数据库，用于动态评估建设进展与汇报资源需求。
            </DialogDescription>
          </DialogHeader>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-muted-foreground">编号（如 L4-08）</span>
              <Input
                value={form.code ?? ""}
                disabled={Boolean(editingItem)}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="L4-08"
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">所属架构层</span>
              <select
                value={form.layer}
                onChange={(e) =>
                  setForm({ ...form, layer: e.target.value as RoadmapLayer })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                {Object.entries(LAYER_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">能力名称</span>
              <Input
                value={form.title ?? ""}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">建设属性</span>
              <select
                value={form.category}
                onChange={(e) =>
                  setForm({
                    ...form,
                    category: e.target.value as RoadmapCategory,
                  })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="build">自研开发 (Build)</option>
                <option value="external">外部/基础建设 (External)</option>
                <option value="integrate">对接体现 (Integrate)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">双轨方向</span>
              <select
                value={form.track}
                onChange={(e) =>
                  setForm({ ...form, track: e.target.value as RoadmapTrack })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="system">轨道A：系统化标准规范</option>
                <option value="ai_parallel">轨道B：AI 并行体验</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">当前状态</span>
              <select
                value={form.status}
                onChange={(e) =>
                  setForm({ ...form, status: e.target.value as RoadmapStatus })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="live">已投产</option>
                <option value="in_progress">推进中</option>
                <option value="planned">规划中</option>
                <option value="blocked">受阻待拍板</option>
                <option value="paused">暂缓观察</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">优先级</span>
              <select
                value={form.priority}
                onChange={(e) =>
                  setForm({
                    ...form,
                    priority: e.target.value as RoadmapPriority,
                  })
                }
                className="h-8 w-full rounded-md border bg-background px-2 text-xs"
              >
                <option value="P0">P0（最紧迫）</option>
                <option value="P1">P1（第二批）</option>
                <option value="P2">P2（按需演进）</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                成熟度打分 (0–5)：{form.maturity_score}
              </span>
              <Input
                type="number"
                min={0}
                max={5}
                value={form.maturity_score ?? 0}
                onChange={(e) =>
                  setForm({ ...form, maturity_score: Number(e.target.value) })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                实际完成度 (%)：{form.progress_pct}%
              </span>
              <Input
                type="number"
                min={0}
                max={100}
                value={form.progress_pct ?? 0}
                onChange={(e) =>
                  setForm({ ...form, progress_pct: Number(e.target.value) })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">
                前置依赖编号（逗号分隔，如 L2-01, L2-02）
              </span>
              <Input
                value={depsText}
                onChange={(e) => setDepsText(e.target.value)}
                placeholder="留空表示无前置硬依赖"
                className="h-8 text-xs"
              />
            </label>
            <label className="flex items-center gap-2 pt-5">
              <input
                type="checkbox"
                checked={Boolean(form.can_parallel)}
                onChange={(e) =>
                  setForm({ ...form, can_parallel: e.target.checked })
                }
                className="size-4 accent-blue-600"
              />
              <span>允许与其他主线并行推进</span>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">责任部门</span>
              <Input
                value={form.owner_dept ?? ""}
                onChange={(e) =>
                  setForm({ ...form, owner_dept: e.target.value })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">平台跳转路由（可选）</span>
              <Input
                value={form.route_path ?? ""}
                onChange={(e) =>
                  setForm({ ...form, route_path: e.target.value })
                }
                placeholder="/ai-hub"
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">
                需要领导拍板 / 跨部门提供的支持条件
              </span>
              <Input
                value={form.leadership_support_need ?? ""}
                onChange={(e) =>
                  setForm({ ...form, leadership_support_need: e.target.value })
                }
                className="h-8 text-xs"
              />
            </label>
            <label className="space-y-1 sm:col-span-2">
              <span className="text-muted-foreground">评估备注</span>
              <Input
                value={form.notes ?? ""}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                className="h-8 text-xs"
              />
            </label>
          </div>

          <DialogFooter>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setDialogOpen(false)}
            >
              取消
            </Button>
            <Button size="sm" disabled={saving} onClick={() => void handleSave()}>
              {saving ? "保存中..." : "保存评估"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
