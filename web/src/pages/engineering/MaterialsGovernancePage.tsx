import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  GitBranch,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  type DedupCheckResponse,
  type MaterialCatalogItem,
  createMaterialRequestApi,
  refreshMaterialCatalogApi,
  runDedupCheckApi,
  updateMaterialGovernanceApi,
  useHealthAuditQuery,
  useMaterialRequestsQuery,
  useMaterialsListQuery,
  useMaterialsOverviewQuery,
  useMaterialsTreeQuery,
} from "../../api/engineeringMaterials";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

type MainTab = "catalog" | "dedup" | "audit" | "roadmap";
type AuditSubTab = "suspected_dup" | "class_mismatch" | "temp_66" | "zombie";

const DISABLE_REASON_LABELS: Record<string, string> = {
  "": "未标明原因",
  duplicate_obsolete: "重复废弃（禁止复启）",
  discontinued_replaced: "停产替代（请用替代码）",
  test_mistake: "测试/误建作废",
  dormant: "阶段休眠（可评估复启）",
};

const ROLE_LABELS: Record<string, string> = {
  project_parent: "项目母件",
  semi_parent: "自制母件",
  component: "通用子件",
  unused: "孤立未使用",
};

export default function MaterialsGovernancePage() {
  const qc = useQueryClient();
  const [activeTab, setActiveTab] = useState<MainTab>("catalog");
  const [refreshing, setRefreshing] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  // 台账筛选
  const [q, setQ] = useState("");
  const [l1, setL1] = useState("");
  const [l2, setL2] = useState("");
  const [l3, setL3] = useState("");
  const [roleType, setRoleType] = useState("");
  const [enabledFilter, setEnabledFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [expandedL1, setExpandedL1] = useState<Record<string, boolean>>({
    "01": true,
    "02": true,
  });

  // 右侧在线治理编辑
  const [editing, setEditing] = useState<MaterialCatalogItem | null>(null);
  const [govL3, setGovL3] = useState("");
  const [govTags, setGovTags] = useState("");
  const [govReason, setGovReason] = useState("");
  const [govRepl, setGovRepl] = useState("");
  const [govNote, setGovNote] = useState("");
  const [savingGov, setSavingGov] = useState(false);

  // 4 级查重表单
  const [dName, setDName] = useState("");
  const [dModel, setDModel] = useState("");
  const [dSpec, setDSpec] = useState("");
  const [dBrand, setDBrand] = useState("");
  const [dL2, setDL2] = useState("");
  const [dUnit, setDUnit] = useState("个");
  const [dJust, setDJust] = useState("");
  const [dedupBusy, setDedupBusy] = useState(false);
  const [dedupRes, setDedupRes] = useState<DedupCheckResponse | null>(null);

  // 体检子视图
  const [auditSub, setAuditSub] = useState<AuditSubTab>("suspected_dup");

  const overviewQ = useMaterialsOverviewQuery();
  const treeQ = useMaterialsTreeQuery();
  const listQ = useMaterialsListQuery({
    q,
    l1_code: l1,
    l2_code: l2,
    l3_name: l3,
    role_type: roleType,
    enabled: enabledFilter,
    page,
    page_size: 25,
  });
  const auditQ = useHealthAuditQuery(auditSub);
  const reqsQ = useMaterialRequestsQuery();

  const ov = overviewQ.data;

  const openEditor = (item: MaterialCatalogItem) => {
    setEditing(item);
    setGovL3(item.sub_category_l3 || "");
    setGovTags((item.custom_tags || []).join(", "));
    setGovReason(item.disable_reason || "");
    setGovRepl(item.replacement_code || "");
    setGovNote(item.governance_note || "");
  };

  const handleSaveGov = async () => {
    if (!editing) return;
    setSavingGov(true);
    try {
      await updateMaterialGovernanceApi(editing.material_code, {
        sub_category_l3: govL3,
        custom_tags: govTags
          .split(/[,，]/)
          .map((s) => s.trim())
          .filter(Boolean),
        disable_reason: govReason,
        replacement_code: govRepl,
        governance_note: govNote,
      });
      setBanner(`已保存 ${editing.material_code} 的在线治理信息（替代个人 Excel）。`);
      setEditing(null);
      await qc.invalidateQueries({ queryKey: ["engineering", "materials"] });
    } finally {
      setSavingGov(false);
    }
  };

  const handleRefreshCatalog = async () => {
    setRefreshing(true);
    try {
      const res = await refreshMaterialCatalogApi();
      setBanner(`已从本地最新 PG16 镜像重建 ${res.refreshed_count.toLocaleString("zh-CN")} 条物料治理宽表与体检标签。`);
      await qc.invalidateQueries({ queryKey: ["engineering", "materials"] });
    } finally {
      setRefreshing(false);
    }
  };

  const handleRunDedup = async () => {
    if (!dName.trim()) return;
    setDedupBusy(true);
    try {
      const res = await runDedupCheckApi({
        material_name: dName,
        model: dModel,
        spec: dSpec,
        brand: dBrand,
        l2_code: dL2,
      });
      setDedupRes(res);
    } finally {
      setDedupBusy(false);
    }
  };

  const handleSubmitRequest = async () => {
    if (!dName.trim()) return;
    await createMaterialRequestApi({
      request_type:
        dedupRes?.decision === "DISABLED_REVIEW_REACTIVATE"
          ? "reactivate"
          : "new_code",
      l2_code: dL2,
      material_name: dName,
      model: dModel,
      spec: dSpec,
      brand: dBrand,
      unit: dUnit,
      justification: dJust,
    });
    setBanner("已提交 Phase 2 建码/复启申请单（已附带本次 4 级查重留痕快照）。");
    await qc.invalidateQueries({
      queryKey: ["engineering", "materials", "requests"],
    });
  };

  return (
    <div className="space-y-4">
      {/* 页头 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            2. 工程技术域 › 物料主数据与编码治理（MDM · 替代管理员个人 Excel）
          </div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Boxes className="size-6 text-blue-600" />
            物料主数据与编码治理中心
          </h1>
          <p className="text-xs text-muted-foreground">
            以 YonSuite manageClass 为两级骨架，在线补齐平台第三级细类与停用替代码生死簿；新建前强制 4 级跨列查重并自动推算 MAX+1 流水号。
          </p>
        </div>

        <Button
          size="sm"
          variant="outline"
          disabled={refreshing}
          onClick={() => void handleRefreshCatalog()}
        >
          <RefreshCw className={`size-3.5 ${refreshing ? "animate-spin" : ""}`} />
          重算治理宽表与体检
        </Button>
      </div>

      {banner && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800">
          <span>{banner}</span>
          <button
            type="button"
            className="text-[11px] underline"
            onClick={() => setBanner(null)}
          >
            关闭
          </button>
        </div>
      )}

      {/* 顶部家底 KPI */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">物料总数 / 在用</div>
          <div className="mt-1 text-xl font-bold tabular-nums">
            {(ov?.total_count ?? 0).toLocaleString("zh-CN")}
          </div>
          <div className="text-[11px] text-emerald-700">
            在用 {ov?.enabled_count ?? 0} · 停用 {ov?.disabled_count ?? 0}
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">母件 / 通用子件</div>
          <div className="mt-1 text-xl font-bold tabular-nums">
            {(ov?.parent_count ?? 0).toLocaleString("zh-CN")}
          </div>
          <div className="text-[11px] text-muted-foreground">
            BOM 子件 {ov?.component_count ?? 0}
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">疑似一料多号组</div>
          <div className="mt-1 text-xl font-bold tabular-nums text-red-600">
            {ov?.suspected_dup_groups ?? 0} 组
          </div>
          <div className="text-[11px] text-muted-foreground">
            涉及 {ov?.suspected_dup_rows ?? 0} 条在用料
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">分类错挂 / 测试料</div>
          <div className="mt-1 text-xl font-bold tabular-nums text-amber-600">
            {ov?.mismatch_dirty_count ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground">
            需纠正 manageClass 或清理
          </div>
        </div>
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">66 临时编码</div>
          <div className="mt-1 text-xl font-bold tabular-nums text-indigo-600">
            {ov?.temp_66_count ?? 0}
          </div>
          <div className="text-[11px] text-muted-foreground">待评估转正或归档</div>
        </div>
        <div className="rounded-xl border bg-card p-3.5 shadow-xs">
          <div className="text-[11px] text-muted-foreground">零库存无 BOM 僵尸码</div>
          <div className="mt-1 text-xl font-bold tabular-nums text-slate-700">
            {(ov?.zombie_count ?? 0).toLocaleString("zh-CN")}
          </div>
          <div className="text-[11px] text-muted-foreground">
            已在线治理 {ov?.governed_count ?? 0} 条
          </div>
        </div>
      </div>

      {/* 高对比分段主导航 */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-slate-200/90 bg-slate-100/90 p-1.5 shadow-xs">
        {(
          [
            { key: "catalog", label: "1. 分类台账与极速检索", icon: Boxes },
            { key: "dedup", label: "2. 新建/复启前 4 级查重", icon: ShieldCheck },
            { key: "audit", label: "3. 存量体检与烂账清洗", icon: ShieldAlert },
            {
              key: "roadmap",
              label: `4. 申请闭环与 CAD 预留 (${ov?.pending_requests_count ?? 0})`,
              icon: GitBranch,
            },
          ] as const
        ).map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs transition-all ${
                active
                  ? "bg-primary font-semibold text-primary-foreground shadow-sm"
                  : "border border-slate-200/80 bg-white/90 font-medium text-slate-700 hover:border-primary/40 hover:text-primary"
              }`}
            >
              <Icon className="size-3.5" />
              {t.label}
            </button>
          );
        })}
      </div>

      {/* TAB 1: 分类台账与极速检索 */}
      {activeTab === "catalog" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* 左：L1 -> L2 -> 平台 L3 分类树 */}
          <div className="max-h-[700px] overflow-y-auto rounded-xl border bg-card p-3 shadow-xs lg:col-span-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold">
                物料分类树（含 MAX+1 取号）
              </span>
              {(l1 || l2 || l3) && (
                <button
                  type="button"
                  className="text-[11px] text-primary hover:underline"
                  onClick={() => {
                    setL1("");
                    setL2("");
                    setL3("");
                    setPage(1);
                  }}
                >
                  全部
                </button>
              )}
            </div>
            <div className="space-y-1 text-xs">
              {(treeQ.data ?? []).map((n1) => {
                const open = Boolean(expandedL1[n1.code]);
                return (
                  <div key={n1.code} className="space-y-0.5">
                    <div
                      className={`flex cursor-pointer items-center justify-between rounded-md px-2 py-1.5 ${
                        l1 === n1.code && !l2
                          ? "bg-primary/10 font-semibold text-primary"
                          : "hover:bg-slate-100"
                      }`}
                    >
                      <button
                        type="button"
                        className="flex items-center gap-1 text-left"
                        onClick={() =>
                          setExpandedL1((prev) => ({
                            ...prev,
                            [n1.code]: !prev[n1.code],
                          }))
                        }
                      >
                        {open ? (
                          <ChevronDown className="size-3.5 shrink-0" />
                        ) : (
                          <ChevronRight className="size-3.5 shrink-0" />
                        )}
                        <span
                          onClick={(e) => {
                            e.stopPropagation();
                            setL1(n1.code);
                            setL2("");
                            setL3("");
                            setPage(1);
                          }}
                        >
                          {n1.code} {n1.name}
                        </span>
                      </button>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {n1.item_count}
                      </span>
                    </div>
                    {open && (
                      <div className="ml-4 space-y-0.5 border-l pl-2">
                        {n1.children.map((n2) => (
                          <div key={n2.code}>
                            <button
                              type="button"
                              onClick={() => {
                                setL1(n1.code);
                                setL2(n2.code);
                                setL3("");
                                setPage(1);
                              }}
                              className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-[11px] ${
                                l2 === n2.code && !l3
                                  ? "bg-blue-50 font-semibold text-blue-700"
                                  : "text-slate-700 hover:bg-slate-50"
                              }`}
                            >
                              <span className="truncate">
                                {n2.code} {n2.name}
                              </span>
                              <span className="ml-1 shrink-0 font-mono text-[10px] text-muted-foreground">
                                {n2.item_count}
                              </span>
                            </button>
                            {l2 === n2.code && n2.next_suggested_code && (
                              <div className="px-2 py-0.5 text-[10px] text-emerald-700">
                                建议下一号：
                                <span className="font-mono font-semibold">
                                  {n2.next_suggested_code}
                                </span>
                              </div>
                            )}
                            {n2.l3_tags.map((t3) => (
                              <button
                                key={t3.name}
                                type="button"
                                onClick={() => {
                                  setL1(n1.code);
                                  setL2(n2.code);
                                  setL3(t3.name);
                                  setPage(1);
                                }}
                                className={`ml-3 flex w-[calc(100%-0.75rem)] items-center justify-between rounded px-2 py-0.5 text-[10px] ${
                                  l2 === n2.code && l3 === t3.name
                                    ? "bg-indigo-50 font-semibold text-indigo-700"
                                    : "text-indigo-600 hover:bg-indigo-50/50"
                                }`}
                              >
                                <span>↳ {t3.name}</span>
                                <span className="font-mono">{t3.item_count}</span>
                              </button>
                            ))}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* 右：检索条 + 台账表 */}
          <div className="space-y-3 lg:col-span-9">
            <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-card p-3 shadow-xs">
              <div className="relative flex-1 min-w-[220px]">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                <input
                  type="text"
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value);
                    setPage(1);
                  }}
                  placeholder="空格分词跨列搜：编码 / 名称 / 型号 / 规格 / 品牌 / 平台L3..."
                  className="h-8 w-full rounded-md border bg-background pr-2.5 pl-8 text-xs outline-none focus:border-primary"
                />
              </div>
              <select
                value={roleType}
                onChange={(e) => {
                  setRoleType(e.target.value);
                  setPage(1);
                }}
                className="h-8 rounded-md border bg-background px-2 text-xs"
              >
                <option value="">全部角色（母/子件）</option>
                <option value="parents">全部母件（项目+自制）</option>
                <option value="project_parent">项目成品母件</option>
                <option value="component">BOM 通用子件</option>
                <option value="unused">孤立未使用</option>
              </select>
              <select
                value={enabledFilter}
                onChange={(e) => {
                  setEnabledFilter(e.target.value);
                  setPage(1);
                }}
                className="h-8 rounded-md border bg-background px-2 text-xs"
              >
                <option value="all">全部状态</option>
                <option value="true">仅看在用</option>
                <option value="false">仅看已停用</option>
              </select>
            </div>

            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-slate-50/80 text-[11px] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">物料编码 / 分类</th>
                    <th className="px-3 py-2">名称 / 型号 / 规格</th>
                    <th className="px-3 py-2">平台 L3 细类与状态</th>
                    <th className="px-3 py-2">角色 / BOM / 库存</th>
                    <th className="px-3 py-2 text-right">治理操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(listQ.data?.items ?? []).map((m) => (
                    <tr key={m.material_code} className="hover:bg-slate-50/60">
                      <td className="px-3 py-2 align-top">
                        <div className="font-mono font-semibold text-slate-900">
                          {m.material_code}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {m.manage_class_code || m.l2_code} {m.manage_class_name}
                        </div>
                      </td>
                      <td className="max-w-[320px] px-3 py-2 align-top">
                        <div className="font-medium text-slate-900">
                          {m.material_name}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-600">
                          型号：{m.model || "—"} · 规格：{m.spec || "—"}
                        </div>
                        {m.brand && (
                          <div className="text-[10px] text-muted-foreground">
                            品牌：{m.brand} · 单位：{m.unit || "—"}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2 align-top">
                        <div className="flex flex-wrap gap-1">
                          {m.is_enabled ? (
                            <Badge className="bg-emerald-600 text-white">在用</Badge>
                          ) : (
                            <Badge variant="outline" className="border-red-300 text-red-700">
                              已停用
                            </Badge>
                          )}
                          {m.sub_category_l3 && (
                            <Badge
                              variant="outline"
                              className="border-indigo-300 bg-indigo-50 text-indigo-700"
                            >
                              L3: {m.sub_category_l3}
                            </Badge>
                          )}
                        </div>
                        {m.replacement_code && (
                          <div className="mt-1 text-[11px] font-medium text-amber-700">
                            替代编码：{m.replacement_code}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2 align-top text-[11px]">
                        <div>{ROLE_LABELS[m.role_type] ?? m.role_type}</div>
                        <div className="text-muted-foreground">
                          BOM 引用 {m.bom_used_count} · 库存 {m.current_stock_qty}
                        </div>
                      </td>
                      <td className="px-3 py-2 text-right align-top">
                        <Button
                          size="xs"
                          variant="outline"
                          onClick={() => openEditor(m)}
                        >
                          <Wrench className="size-3" />
                          L3/替代码
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="flex items-center justify-between border-t px-3 py-2 text-xs text-muted-foreground">
                <span>
                  共 {(listQ.data?.total ?? 0).toLocaleString("zh-CN")} 条 · 第{" "}
                  {page} 页
                </span>
                <div className="flex gap-1.5">
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                  >
                    上一页
                  </Button>
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={(listQ.data?.items.length ?? 0) < 25}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    下一页
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 在线治理弹窗（替代管理员 Excel 的核心入口） */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-lg space-y-3 rounded-xl border bg-card p-5 shadow-xl">
            <div className="flex items-center justify-between border-b pb-2">
              <h3 className="text-sm font-semibold">
                在线治理维护 · {editing.material_code} ({editing.material_name})
              </h3>
              <button
                type="button"
                className="text-xs text-muted-foreground hover:text-foreground"
                onClick={() => setEditing(null)}
              >
                关闭
              </button>
            </div>
            <div className="space-y-2.5 text-xs">
              <div>
                <label className="mb-1 block font-medium">
                  平台第三级细类（替代个人 Excel 二次分类）
                </label>
                <input
                  value={govL3}
                  onChange={(e) => setGovL3(e.target.value)}
                  placeholder="例如：释放模块 / 输入模块 / 304卡箍"
                  className="h-8 w-full rounded-md border bg-background px-2.5"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium">
                  自定义标签（逗号分隔，如：优选件, 长周期大件, 船检）
                </label>
                <input
                  value={govTags}
                  onChange={(e) => setGovTags(e.target.value)}
                  className="h-8 w-full rounded-md border bg-background px-2.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-medium">
                    停用原因（停用生死簿）
                  </label>
                  <select
                    value={govReason}
                    onChange={(e) => setGovReason(e.target.value)}
                    className="h-8 w-full rounded-md border bg-background px-2"
                  >
                    {Object.entries(DISABLE_REASON_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium">
                    指向替代编码（防旧码复启）
                  </label>
                  <input
                    value={govRepl}
                    onChange={(e) => setGovRepl(e.target.value)}
                    placeholder="例如：0106268"
                    className="h-8 w-full rounded-md border bg-background px-2.5 font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block font-medium">治理备注</label>
                <textarea
                  rows={2}
                  value={govNote}
                  onChange={(e) => setGovNote(e.target.value)}
                  className="w-full rounded-md border bg-background p-2"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t pt-3">
              <Button
                size="sm"
                variant="outline"
                onClick={() => setEditing(null)}
              >
                取消
              </Button>
              <Button
                size="sm"
                disabled={savingGov}
                onClick={() => void handleSaveGov()}
              >
                保存治理信息
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: 新建/复启前 4 级查重 */}
      {activeTab === "dedup" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-3 rounded-xl border bg-card p-4 shadow-xs lg:col-span-5">
            <h3 className="text-sm font-semibold">
              新建/复启前强制 4 级跨列查重（防一料多号）
            </h3>
            <p className="text-xs text-muted-foreground">
              无论历史数据把型号填在名称列还是规格列，系统均自动打平做型号精确拦截、指纹查重、类内相似召回与停用替代码校验。
            </p>
            <div className="space-y-2.5 text-xs">
              <div>
                <label className="mb-1 block font-medium">拟建物料名称 *</label>
                <input
                  value={dName}
                  onChange={(e) => setDName(e.target.value)}
                  placeholder="例如：网路接口卡 / 气溶胶固定支架"
                  className="h-8 w-full rounded-md border bg-background px-2.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-medium">型号 / 原厂号</label>
                  <input
                    value={dModel}
                    onChange={(e) => setDModel(e.target.value)}
                    placeholder="如：4007-6308 / FP-200S"
                    className="h-8 w-full rounded-md border bg-background px-2.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium">规格 / 参数</label>
                  <input
                    value={dSpec}
                    onChange={(e) => setDSpec(e.target.value)}
                    placeholder="如：DN100 304 / RAL7035"
                    className="h-8 w-full rounded-md border bg-background px-2.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block font-medium">4 位二级分类</label>
                  <input
                    value={dL2}
                    onChange={(e) => setDL2(e.target.value)}
                    placeholder="如：0123"
                    className="h-8 w-full rounded-md border bg-background px-2.5 font-mono"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium">品牌</label>
                  <input
                    value={dBrand}
                    onChange={(e) => setDBrand(e.target.value)}
                    placeholder="如：SIMPLEX"
                    className="h-8 w-full rounded-md border bg-background px-2.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium">单位</label>
                  <input
                    value={dUnit}
                    onChange={(e) => setDUnit(e.target.value)}
                    className="h-8 w-full rounded-md border bg-background px-2.5"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block font-medium">
                  差异说明 / 申请理由（提交申请时填写）
                </label>
                <input
                  value={dJust}
                  onChange={(e) => setDJust(e.target.value)}
                  placeholder="确认与候选物料差异点后填写"
                  className="h-8 w-full rounded-md border bg-background px-2.5"
                />
              </div>
              <div className="flex gap-2 pt-1">
                <Button
                  size="sm"
                  disabled={dedupBusy || !dName.trim()}
                  onClick={() => void handleRunDedup()}
                >
                  <Sparkles className="size-3.5" />
                  立即执行 4 级查重
                </Button>
                {dedupRes && dedupRes.decision !== "BLOCK_EXISTING" && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleSubmitRequest()}
                  >
                    提交 Phase 2 建码/复启申请
                  </Button>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-3 rounded-xl border bg-card p-4 shadow-xs lg:col-span-7">
            <h3 className="text-sm font-semibold">查重判定结论与建议编码</h3>
            {!dedupRes ? (
              <div className="py-10 text-center text-xs text-muted-foreground">
                在左侧输入物料名称/型号/规格后点击「立即执行 4 级查重」。
              </div>
            ) : (
              <div className="space-y-3">
                <div
                  className={`rounded-lg border p-3 text-xs ${
                    dedupRes.decision === "ALLOW_NEW"
                      ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                      : dedupRes.decision === "WARN_SIMILAR"
                        ? "border-amber-300 bg-amber-50 text-amber-900"
                        : "border-red-300 bg-red-50 text-red-900"
                  }`}
                >
                  <div className="flex items-center gap-2 font-semibold">
                    {dedupRes.decision === "ALLOW_NEW" ? (
                      <CheckCircle2 className="size-4 text-emerald-600" />
                    ) : (
                      <AlertTriangle className="size-4 text-red-600" />
                    )}
                    <span>{dedupRes.decision}</span>
                    {dedupRes.suggested_code && (
                      <Badge className="ml-auto bg-white font-mono text-slate-900">
                        建议新码：{dedupRes.suggested_code}
                      </Badge>
                    )}
                  </div>
                  <p className="mt-1">{dedupRes.summary}</p>
                </div>

                {[
                  { title: "L1 型号/原厂号跨列精确命中", list: dedupRes.l1_hits },
                  { title: "L2 标准化指纹命中", list: dedupRes.l2_hits },
                  { title: "L3 同类相似候选 Top-5", list: dedupRes.l3_hits },
                ].map(
                  (sec) =>
                    sec.list.length > 0 && (
                      <div key={sec.title} className="space-y-1.5">
                        <div className="text-xs font-semibold">{sec.title}</div>
                        <div className="divide-y rounded-lg border text-xs">
                          {sec.list.map((h) => (
                            <div
                              key={`${sec.title}-${h.material_code}`}
                              className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
                            >
                              <div>
                                <span className="font-mono font-semibold">
                                  {h.material_code}
                                </span>{" "}
                                <span>{h.material_name}</span>
                                <div className="text-[11px] text-muted-foreground">
                                  型号：{h.model || "—"} · 规格：{h.spec || "—"} · 分类：
                                  {h.l2_code} {h.manage_class_name}
                                </div>
                              </div>
                              <div className="flex items-center gap-1.5">
                                {h.sim_score !== undefined && (
                                  <Badge variant="outline">
                                    相似 {Math.round(h.sim_score * 100)}%
                                  </Badge>
                                )}
                                {h.is_enabled ? (
                                  <Badge className="bg-emerald-600 text-white">
                                    在用
                                  </Badge>
                                ) : (
                                  <Badge
                                    variant="outline"
                                    className="border-red-300 text-red-700"
                                  >
                                    已停用
                                    {h.replacement_code
                                      ? ` → 改用 ${h.replacement_code}`
                                      : ""}
                                  </Badge>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ),
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: 存量体检与烂账清洗 */}
      {activeTab === "audit" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-blue-200/80 bg-blue-50/50 px-3 py-2">
            <span className="text-[11px] font-semibold text-blue-800">
              体检维度：
            </span>
            <div className="inline-flex flex-wrap gap-1 rounded-md border bg-slate-100/90 p-1">
              {(
                [
                  { key: "suspected_dup", label: "疑似一料多号聚类" },
                  { key: "class_mismatch", label: "分类错挂与测试脏数据" },
                  { key: "temp_66", label: "66 临时编码治理" },
                  { key: "zombie", label: "零库存无 BOM 僵尸码" },
                ] as const
              ).map((s) => (
                <button
                  key={s.key}
                  type="button"
                  onClick={() => setAuditSub(s.key)}
                  className={`rounded-md px-3 py-1.5 text-xs ${
                    auditSub === s.key
                      ? "bg-white font-semibold text-primary shadow-xs"
                      : "text-slate-600 hover:bg-white/70"
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          {auditSub === "suspected_dup" ? (
            <div className="space-y-2.5">
              {(auditQ.data?.groups ?? []).map((g) => (
                <div
                  key={g.fingerprint}
                  className="rounded-xl border bg-card p-3 shadow-xs"
                >
                  <div className="mb-2 flex items-center justify-between text-xs">
                    <span className="font-semibold text-red-700">
                      疑似同物组（{g.count} 条）· 建议保留主码：
                      <span className="font-mono">{g.recommended_keep}</span>
                    </span>
                  </div>
                  <div className="divide-y rounded border text-xs">
                    {g.members.map((m) => (
                      <div
                        key={m.material_code}
                        className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5"
                      >
                        <div>
                          <span className="font-mono font-semibold">
                            {m.material_code}
                          </span>{" "}
                          {m.material_name}（型号：{m.model || "—"} / 规格：
                          {m.spec || "—"}）
                        </div>
                        <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                          <span>BOM引用 {m.bom_used_count}</span>
                          <span>库存 {m.current_stock_qty}</span>
                          <Button
                            size="xs"
                            variant="outline"
                            onClick={() => openEditor(m)}
                          >
                            标记替代码
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
              {(auditQ.data?.groups.length ?? 0) === 0 && (
                <div className="rounded-xl border bg-card p-8 text-center text-xs text-muted-foreground">
                  暂未检出同指纹疑似重复组。
                </div>
              )}
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-card shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-slate-50/80 text-[11px] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">物料编码</th>
                    <th className="px-3 py-2">名称 / 型号</th>
                    <th className="px-3 py-2">编码前缀 vs ERP分类</th>
                    <th className="px-3 py-2">BOM / 库存</th>
                    <th className="px-3 py-2">体检标记</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(auditQ.data?.items ?? []).map((m) => (
                    <tr key={m.material_code} className="hover:bg-slate-50/60">
                      <td className="px-3 py-2 font-mono font-semibold">
                        {m.material_code}
                      </td>
                      <td className="px-3 py-2">
                        <div>{m.material_name}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {m.model || "—"} / {m.spec || "—"}
                        </div>
                      </td>
                      <td className="px-3 py-2 text-[11px]">
                        码段 {m.l2_code || m.l1_code} · ERP{" "}
                        {m.manage_class_code} {m.manage_class_name}
                      </td>
                      <td className="px-3 py-2 text-[11px]">
                        BOM {m.bom_used_count} · 库存 {m.current_stock_qty}
                      </td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap gap-1">
                          {m.health_flags.map((f) => (
                            <Badge key={f} variant="outline" className="text-[10px]">
                              {f}
                            </Badge>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 4: Phase 2 申请单列表与 Phase 3 CAD 批量配码预留 */}
      {activeTab === "roadmap" && (
        <div className="space-y-4">
          <div className="rounded-xl border bg-card p-4 shadow-xs">
            <h3 className="text-sm font-semibold">
              Phase 2（已预留表与接口）：新建 / 复启查重申请单队列
            </h3>
            <p className="mt-1 text-xs text-muted-foreground">
              已打通 <code>POST /api/engineering/materials/requests</code>、
              <code>PATCH .../review</code> 与{" "}
              <code>POST .../verify-synced</code>，后续按审批角色接入钉钉通知与 YonSuite 导入模板导出。
            </p>
            <div className="mt-3 overflow-x-auto rounded border">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-slate-50 text-[11px] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">申请单号</th>
                    <th className="px-3 py-2">类型</th>
                    <th className="px-3 py-2">物料名称 / 型号</th>
                    <th className="px-3 py-2">建议编码</th>
                    <th className="px-3 py-2">状态</th>
                    <th className="px-3 py-2">申请人</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(reqsQ.data ?? []).map((r) => (
                    <tr key={r.id}>
                      <td className="px-3 py-2 font-mono">{r.id}</td>
                      <td className="px-3 py-2">
                        {r.request_type === "reactivate" ? "停用复启" : "新建编码"}
                      </td>
                      <td className="px-3 py-2">
                        {r.material_name} ({r.model || "—"})
                      </td>
                      <td className="px-3 py-2 font-mono font-semibold text-emerald-700">
                        {r.suggested_code || "—"}
                      </td>
                      <td className="px-3 py-2">
                        <Badge variant="outline">{r.status}</Badge>
                      </td>
                      <td className="px-3 py-2 text-muted-foreground">
                        {r.requester_id}
                      </td>
                    </tr>
                  ))}
                  {(reqsQ.data?.length ?? 0) === 0 && (
                    <tr>
                      <td
                        colSpan={6}
                        className="px-3 py-6 text-center text-muted-foreground"
                      >
                        暂无建码/复启申请单，可在「2. 新建/复启前 4 级查重」发起测试申请。
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 text-xs">
            <div className="font-semibold text-indigo-900">
              Phase 3（已预留表与批量引擎）：CAD / 项目 BOM 自动配码接口
            </div>
            <p className="mt-1 text-indigo-800/90">
              后端已就绪 <code>POST /api/engineering/materials/cad-bom/batch-match</code> 与{" "}
              <code>GET /api/engineering/materials/cad-bom/jobs/{"{job_id}"}</code>，
              可直接由「工程图纸协同 (`/engineering/cad`)」上传图纸 BOM 批量输出：
              已存在直接回填 / 停用料自动切替代码 / 疑似重复人工二选一 / 确认新料一键批量转建码申请。
              完整演进契约见仓库文档 <code>docs/MATERIAL_MDM_ROADMAP_V1_6.md</code>。
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
