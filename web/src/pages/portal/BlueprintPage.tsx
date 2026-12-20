import {
  AlertTriangle,
  ArrowRight,
  Compass,
  GitBranch,
  GraduationCap,
  Layers,
  Network,
  Printer,
  Search,
  ShieldAlert,
  Sparkles,
  Table2,
  Unlock,
  Users,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  CAPABILITY_INVENTORY,
  type CapStatus,
  EXTERNAL_PLATFORMS,
  HUB_PILLARS,
  type HubPillarId,
  LIFECYCLE_STAGES,
  ROLE_GUIDES,
  TEAM_DEPENDENCIES,
} from "../../config/hubBlueprintData";

type BlueprintTab = "overview" | "lifecycle" | "roles" | "dependencies" | "inventory";

function StatusPill({ status, label }: { status: CapStatus; label?: string }) {
  if (status === "LIVE") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
        <span className="size-1.5 rounded-full bg-emerald-500" />
        {label || "已投产 / 已解决"}
      </span>
    );
  }
  if (status === "PARTIAL") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <span className="size-1.5 rounded-full bg-amber-500" />
        {label || "已拆分 / 推进中"}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
      <span className="size-1.5 rounded-full bg-slate-400" />
      {label || "待补齐"}
    </span>
  );
}

const PILLAR_LABELS: Record<HubPillarId, string> = {
  orchestrator: "项目主线编排器",
  hub: "跨系统流转枢纽",
  gatekeeper: "规则校验守门员",
  brain: "经营数据汇总大脑",
};

export default function BlueprintPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get("tab") as BlueprintTab) || "overview";

  const [activeTab, setActiveTab] = useState<BlueprintTab>(
    ["overview", "lifecycle", "roles", "dependencies", "inventory"].includes(initialTab)
      ? initialTab
      : "overview",
  );
  const [selectedPillar, setSelectedPillar] = useState<HubPillarId | "ALL">("ALL");
  const [selectedNode, setSelectedNode] = useState<string>("S1");
  const [selectedStageId, setSelectedStageId] = useState<string>("S1");
  const [selectedRoleId, setSelectedRoleId] = useState<string>("sales");
  const [invSearch, setInvSearch] = useState("");
  const [invStatus, setInvStatus] = useState<CapStatus | "ALL">("ALL");

  const [depReady, setDepReady] = useState<Record<string, boolean>>(() => {
    const base = Object.fromEntries(TEAM_DEPENDENCIES.map((d) => [d.id, d.defaultReady]));
    try {
      const saved = localStorage.getItem("ironman_v3_deps");
      if (saved) return { ...base, ...(JSON.parse(saved) as Record<string, boolean>) };
    } catch {
      // ignore
    }
    return base;
  });

  const [checkedSops, setCheckedSops] = useState<Record<string, boolean>>(() => {
    try {
      const saved = localStorage.getItem("ironman_v3_sops");
      if (saved) return JSON.parse(saved) as Record<string, boolean>;
    } catch {
      // ignore
    }
    return {};
  });

  useEffect(() => {
    const tabParam = searchParams.get("tab") as BlueprintTab | null;
    if (
      tabParam &&
      ["overview", "lifecycle", "roles", "dependencies", "inventory"].includes(tabParam)
    ) {
      setActiveTab(tabParam);
    }
  }, [searchParams]);

  const changeTab = (tab: BlueprintTab) => {
    setActiveTab(tab);
    setSearchParams(tab === "overview" ? {} : { tab }, { replace: true });
  };

  const toggleDep = (id: string) => {
    setDepReady((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try {
        localStorage.setItem("ironman_v3_deps", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleSop = (key: string) => {
    setCheckedSops((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      try {
        localStorage.setItem("ironman_v3_sops", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const liveCount = useMemo(
    () => CAPABILITY_INVENTORY.filter((c) => c.status === "LIVE").length,
    [],
  );
  const readyDepCount = useMemo(
    () => TEAM_DEPENDENCIES.filter((d) => depReady[d.id]).length,
    [depReady],
  );
  const unlockPct = Math.round((readyDepCount / TEAM_DEPENDENCIES.length) * 100);

  const selectedStage =
    LIFECYCLE_STAGES.find((s) => s.id === selectedStageId) ?? LIFECYCLE_STAGES[0];
  const selectedRole =
    ROLE_GUIDES.find((r) => r.id === selectedRoleId) ?? ROLE_GUIDES[0];

  const groupedDeps = useMemo(() => {
    const map = new Map<string, typeof TEAM_DEPENDENCIES[number][]>();
    for (const d of TEAM_DEPENDENCIES) {
      const list = map.get(d.team) ?? [];
      list.push(d);
      map.set(d.team, list);
    }
    return Array.from(map.entries());
  }, []);

  const filteredInventory = useMemo(() => {
    const kw = invSearch.trim().toLowerCase();
    return CAPABILITY_INVENTORY.filter((c) => {
      if (selectedPillar !== "ALL" && c.pillar !== selectedPillar) return false;
      if (invStatus !== "ALL" && c.status !== invStatus) return false;
      if (kw) {
        const hay = `${c.name} ${c.goal} ${c.source} ${c.team} ${c.stage}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
  }, [invSearch, selectedPillar, invStatus]);

  const nodeStage = LIFECYCLE_STAGES.find((s) => s.id === selectedNode);
  const nodePlatform = EXTERNAL_PLATFORMS.find((p) => p.id === selectedNode);

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部标题与五大视角切换 */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-3.5 shadow-2xs dark:border-border dark:bg-card">
        <div className="flex items-center gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-slate-900 text-white">
            <Layers className="size-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-base font-bold text-slate-900 dark:text-foreground">
                消防成套项目制统一协同中枢蓝图
              </h1>
              <span className="rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                V3.0 中枢重构版
              </span>
            </div>
            <p className="text-xs text-slate-500">
              领导看全局与对接平台 · 员工看部门定位与上下游 · 团队看前置输入与能力解锁
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "overview" as const, label: "领导全局总览", icon: Compass },
            { id: "lifecycle" as const, label: "S1–S6 环节与数据流", icon: GitBranch },
            { id: "roles" as const, label: "部门岗位与新人上手", icon: Users },
            { id: "dependencies" as const, label: "团队支持与解锁矩阵", icon: Unlock },
            { id: "inventory" as const, label: "能力总账盘点", icon: Table2 },
          ].map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => changeTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "border-blue-600 bg-blue-600 text-white"
                    : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-foreground"
                }`}
              >
                <Icon className="size-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* ==================== TAB 1: 领导全局总览 ==================== */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-gradient-to-br from-slate-900 via-slate-800 to-blue-950 p-5 text-white">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="max-w-3xl">
                <div className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-[11px] font-medium text-blue-200">
                  <Sparkles className="size-3.5" />
                  <span>严守四层边界 · 零增量软件采购 · 团队依赖驱动解锁</span>
                </div>
                <h2 className="mt-2 text-lg font-bold">
                  统一平台不做重型替代，只做全公司的“四大中枢”
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
                  用友管账、CAD/NAS 管图档、钉钉管触达、中台管主线/校验/汇总/AI。不强迫一线改用 Markdown 或双份录单；取消脱离协作实际的机械排期，明确每个团队给出什么前置输入，就能立即解锁哪项能力。
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-2">
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">可跳转/对接平台</div>
                  <div className="mt-0.5 text-lg font-bold">6 大系统</div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">已跑通核心底座</div>
                  <div className="mt-0.5 text-lg font-bold text-emerald-300">
                    {liveCount} 项已投产
                  </div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">覆盖全周期环节</div>
                  <div className="mt-0.5 text-lg font-bold text-blue-200">S1–S6 闭环</div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">当前团队解锁度</div>
                  <div className="mt-0.5 text-lg font-bold text-amber-300">{unlockPct}%</div>
                </div>
              </div>
            </div>
          </div>

          {/* 四大中枢定位 */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            {HUB_PILLARS.map((p) => {
              const isSel = selectedPillar === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => {
                    setSelectedPillar(isSel ? "ALL" : p.id);
                    if (p.id === "gatekeeper") setSelectedNode("hub_gate");
                    else if (p.id === "brain") setSelectedNode("hub_brain");
                    else if (p.id === "hub") setSelectedNode("ext_ys");
                    else setSelectedNode("S1");
                  }}
                  className={`flex flex-col rounded-2xl border p-4 text-left transition ${
                    isSel
                      ? "border-blue-600 bg-blue-50/40 ring-2 ring-blue-500/20"
                      : "border-slate-200 bg-white hover:border-blue-300 dark:border-border dark:bg-card"
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500">
                    <span>{p.en}</span>
                    <span>
                      已就绪 {p.liveCount} · 待补 {p.plannedCount}
                    </span>
                  </div>
                  <div className="mt-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                    {p.title}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
                    {p.goal}
                  </p>
                  <div className="mt-auto pt-3 text-[11px] text-slate-500">
                    <span className="font-semibold text-slate-700 dark:text-foreground">
                      汇总来源：
                    </span>
                    {p.sources}
                  </div>
                </button>
              );
            })}
          </div>

          {/* 可点击全景数据流 SVG + 右侧穿透面板 */}
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                  端到端全景数据流与中枢流转可视化
                </h3>
                <p className="text-xs text-slate-500">
                  点击图中任意 S1–S6 阶段或外部对接平台，右侧实时穿透数据来源、防呆规则与现状进度
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3 text-[11px]">
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-emerald-500" />
                  已投产/已打通
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-amber-500" />
                  部分就绪/待补齐
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-rose-500" />
                  硬性防呆拦截线
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="overflow-x-auto rounded-xl border border-slate-100 bg-slate-50/70 p-2 lg:col-span-8">
                <svg
                  viewBox="0 0 860 465"
                  className="h-auto w-full min-w-[640px] select-none"
                  aria-label="端到端全景数据流架构图"
                >
                  <defs>
                    <marker id="bpArrowBlue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#3b82f6" />
                    </marker>
                    <marker id="bpArrowGreen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981" />
                    </marker>
                  </defs>

                  <rect x="16" y="10" width="828" height="72" rx="12" fill="#eff6ff" stroke="#bfdbfe" />
                  <text x="30" y="30" fontSize="11" fontWeight="700" fill="#1e40af">
                    统一身份与交互触达层（领导看三张行动看板 · 一线看岗位导航 · 钉钉精准推卡片）
                  </text>

                  {[
                    { id: "ext_dingtalk", x: 30, w: 245, dot: "#10b981", text: "钉钉工作台 (SSO免登 / 异常卡片 / 补料)" },
                    { id: "hub_brain", x: 295, w: 265, dot: "#10b981", text: "领导经营大脑 (齐套 / 实时毛利 / 应收催收)" },
                    { id: "ext_ai", x: 580, w: 250, dot: "#f59e0b", text: "WeKnora 知识库 + 部门数字员工花名册" },
                  ].map((n) => (
                    <g
                      key={n.id}
                      onClick={() => setSelectedNode(n.id)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={n.x}
                        y={40}
                        width={n.w}
                        height={32}
                        rx={7}
                        fill="#ffffff"
                        stroke={selectedNode === n.id ? "#1d4ed8" : "#3b82f6"}
                        strokeWidth={selectedNode === n.id ? 2.5 : 1.2}
                      />
                      <circle cx={n.x + 14} cy={56} r={4} fill={n.dot} />
                      <text x={n.x + 24} y={60} fontSize="11" fontWeight="600" fill="#0f172a">
                        {n.text}
                      </text>
                    </g>
                  ))}

                  <line x1="150" y1="82" x2="150" y2="120" stroke="#3b82f6" strokeWidth="1.6" markerEnd="url(#bpArrowBlue)" markerStart="url(#bpArrowBlue)" />
                  <line x1="430" y1="82" x2="430" y2="120" stroke="#10b981" strokeWidth="1.6" markerStart="url(#bpArrowGreen)" />
                  <line x1="705" y1="82" x2="705" y2="120" stroke="#3b82f6" strokeWidth="1.6" markerEnd="url(#bpArrowBlue)" markerStart="url(#bpArrowBlue)" />

                  <rect x="16" y="120" width="828" height="196" rx="14" fill="#0f172a" />
                  <text x="32" y="144" fontSize="12" fontWeight="700" fill="#ffffff">
                    统一协同与汇总中枢：ironman-platform (React + FastAPI + PostgreSQL 16)
                  </text>
                  <text x="515" y="144" fontSize="11" fill="#93c5fd">
                    全局唯一主键：Project_ID 串联 S1–S6 全生命周期
                  </text>

                  {LIFECYCLE_STAGES.map((st, idx) => {
                    const x = 30 + idx * 136;
                    const active = selectedNode === st.id;
                    const dot =
                      st.status === "LIVE"
                        ? "#10b981"
                        : st.status === "PARTIAL"
                          ? "#f59e0b"
                          : "#94a3b8";
                    return (
                      <g key={st.id}>
                        <g
                          onClick={() => setSelectedNode(st.id)}
                          className="cursor-pointer"
                        >
                          <rect
                            x={x}
                            y={160}
                            width={122}
                            height={72}
                            rx={9}
                            fill="#1e293b"
                            stroke={active ? "#38bdf8" : "#60a5fa"}
                            strokeWidth={active ? 2.6 : 1.2}
                          />
                          <circle cx={x + 108} cy={173} r={4.5} fill={dot} />
                          <text x={x + 10} y={178} fontSize="11" fontWeight="700" fill="#93c5fd">
                            {st.id} {st.short}
                          </text>
                          <text x={x + 10} y={197} fontSize="9.8" fill="#e2e8f0">
                            {st.solved[0]?.label.slice(0, 10) || "待补齐能力"}
                          </text>
                          <text x={x + 10} y={214} fontSize="9.5" fill="#cbd5e1">
                            {st.todo[0]?.slice(0, 11) || ""}
                          </text>
                        </g>
                        {idx < 5 && (
                          <line
                            x1={x + 122}
                            y1={196}
                            x2={x + 135}
                            y2={196}
                            stroke="#60a5fa"
                            strokeWidth="1.6"
                            markerEnd="url(#bpArrowBlue)"
                          />
                        )}
                      </g>
                    );
                  })}

                  <g
                    onClick={() => setSelectedNode("hub_gate")}
                    className="cursor-pointer"
                  >
                    <rect
                      x="30"
                      y="248"
                      width="800"
                      height="52"
                      rx="9"
                      fill="#4c0519"
                      stroke="#f43f5e"
                      strokeWidth={selectedNode === "hub_gate" ? 2.5 : 1.4}
                      strokeDasharray="5 3"
                    />
                    <text x="44" y="269" fontSize="11" fontWeight="700" fill="#fecdd3">
                      规则校验守门员（四条硬拦截防呆红线）：
                    </text>
                    <text x="44" y="288" fontSize="10.5" fill="#ffe4e6">
                      ① 缺码/停用料禁止导出 BOM   ② ECN 改图 5 分钟穿透在途采购与车间工单   ③ 3C/型检缺项禁发运   ④ 无 Project_ID 禁工地补料
                    </text>
                  </g>

                  <line x1="150" y1="316" x2="150" y2="354" stroke="#10b981" strokeWidth="1.6" markerStart="url(#bpArrowGreen)" />
                  <line x1="430" y1="316" x2="430" y2="354" stroke="#3b82f6" strokeWidth="1.6" markerStart="url(#bpArrowBlue)" markerEnd="url(#bpArrowBlue)" />
                  <line x1="705" y1="316" x2="705" y2="354" stroke="#3b82f6" strokeWidth="1.6" markerStart="url(#bpArrowBlue)" markerEnd="url(#bpArrowBlue)" />

                  <rect x="16" y="354" width="828" height="100" rx="12" fill="#f1f5f9" stroke="#cbd5e1" />
                  <text x="30" y="374" fontSize="11" fontWeight="700" fill="#334155">
                    底层专业系统底座（各司其职 · 零侵入 · 可一键跳转对接）
                  </text>

                  {[
                    { id: "ext_ys", x: 30, w: 252, dot: "#10b981", title: "用友 YonSuite (账务与供应链)", sub: "只读 OpenAPI 镜像 (68万+行)", red: "红线：零内核二开 · 严禁直写" },
                    { id: "ext_cad_nas", x: 302, w: 256, dot: "#f59e0b", title: "中望 CAD + 群晖 NAS 文控", sub: "ezdxf 抽明细 + 受控发布区", red: "红线：保留原生 Office，不推 MD" },
                    { id: "ext_preview", x: 578, w: 252, dot: "#3b82f6", title: "kkFileView + ONLYOFFICE 容器", sub: "动态水印审图 · Word/Excel 协同", red: "红线：车间禁下 DWG 源文件" },
                  ].map((b) => (
                    <g
                      key={b.id}
                      onClick={() => setSelectedNode(b.id)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={b.x}
                        y={386}
                        width={b.w}
                        height={58}
                        rx={8}
                        fill="#ffffff"
                        stroke={selectedNode === b.id ? "#1d4ed8" : "#94a3b8"}
                        strokeWidth={selectedNode === b.id ? 2.4 : 1.2}
                      />
                      <circle cx={b.x + 14} cy={402} r={4} fill={b.dot} />
                      <text x={b.x + 24} y={406} fontSize="11" fontWeight="700" fill="#0f172a">
                        {b.title}
                      </text>
                      <text x={b.x + 10} y={423} fontSize="10" fill="#475569">
                        {b.sub}
                      </text>
                      <text x={b.x + 10} y={437} fontSize="9.5" fill="#1d4ed8">
                        {b.red}
                      </text>
                    </g>
                  ))}
                </svg>
              </div>

              {/* 右侧节点穿透面板 */}
              <div className="flex flex-col rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-xs lg:col-span-4 dark:border-border dark:bg-muted/20">
                {nodeStage ? (
                  <>
                    <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
                      <span className="text-sm font-bold text-slate-900 dark:text-foreground">
                        {nodeStage.name}
                      </span>
                      <StatusPill status={nodeStage.status} label={nodeStage.statusLabel} />
                    </div>
                    <div className="mt-3 space-y-3">
                      <div>
                        <div className="font-semibold text-rose-700">当前要解决的核心痛点</div>
                        <p className="mt-1 leading-relaxed text-slate-600">{nodeStage.pain}</p>
                      </div>
                      <div>
                        <div className="font-semibold text-blue-700">端到端数据流向</div>
                        <p className="mt-1 rounded-lg bg-blue-50/70 p-2 leading-relaxed text-slate-700">
                          {nodeStage.dataFlow}
                        </p>
                      </div>
                      <div>
                        <div className="font-semibold text-emerald-700">已解决好的能力（点击直达）</div>
                        <ul className="mt-1 space-y-1">
                          {nodeStage.solved.map((x) => (
                            <li key={x.label} className="flex items-center gap-1.5">
                              <span className="size-1.5 shrink-0 rounded-full bg-emerald-500" />
                              {x.route ? (
                                <Link to={x.route} className="font-medium text-blue-700 hover:underline">
                                  {x.label} →
                                </Link>
                              ) : (
                                <span className="text-slate-600">{x.label}</span>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <div className="font-semibold text-amber-700">待补齐能力</div>
                        <ul className="mt-1 space-y-1 text-slate-600">
                          {nodeStage.todo.map((x) => (
                            <li key={x} className="flex items-start gap-1.5">
                              <span className="mt-1 size-1.5 shrink-0 rounded-full bg-amber-500" />
                              <span>{x}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedStageId(nodeStage.id);
                        changeTab("lifecycle");
                      }}
                      className="mt-auto inline-flex items-center gap-1 pt-3 font-semibold text-blue-600 hover:underline"
                    >
                      <span>查看该环节四大中枢详细分工</span>
                      <ArrowRight className="size-3.5" />
                    </button>
                  </>
                ) : nodePlatform ? (
                  <>
                    <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
                      <span className="text-sm font-bold text-slate-900">{nodePlatform.name}</span>
                      <StatusPill status={nodePlatform.status} label={nodePlatform.statusLabel} />
                    </div>
                    <div className="mt-3 space-y-2.5">
                      <div>
                        <span className="font-semibold text-slate-700">系统定位：</span>
                        <span className="text-slate-600">{nodePlatform.role}</span>
                      </div>
                      <div className="rounded-lg bg-blue-50/70 p-2 text-blue-900">
                        <strong>数据流向：</strong>
                        {nodePlatform.direction}
                      </div>
                      <p className="leading-relaxed text-slate-600">{nodePlatform.jumpCapability}</p>
                      <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-2.5 text-rose-800">
                        <strong>架构红线：</strong>
                        {nodePlatform.redline}
                      </div>
                    </div>
                    <Link
                      to={nodePlatform.internalRoute}
                      className="mt-auto inline-flex items-center gap-1 pt-3 font-semibold text-blue-600 hover:underline"
                    >
                      <span>{nodePlatform.internalRouteLabel}</span>
                      <ArrowRight className="size-3.5" />
                    </Link>
                  </>
                ) : selectedNode === "hub_gate" ? (
                  <>
                    <div className="border-b border-slate-200 pb-2.5 text-sm font-bold text-rose-700">
                      规则校验守门员（四条硬拦截红线）
                    </div>
                    <ul className="mt-3 space-y-2 text-slate-700">
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>1. BOM 编码预检拦截：</strong>缺码/停用料自动标红拦截导出用友（已投产）。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>2. ECN 改图 5 分钟雷达：</strong>自动 Diff 新旧 BOM，5 分钟穿透在途采购与车间工单。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>3. 3C/型检 0 漏带放行：</strong>出厂前未勾全关键证书，禁止生成发运放行单。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>4. 工地补料强挂项目号：</strong>无 Project_ID 或未填补料根因，钉钉审批无法提交。
                      </li>
                    </ul>
                  </>
                ) : (
                  <>
                    <div className="border-b border-slate-200 pb-2.5 text-sm font-bold text-emerald-700">
                      经营数据汇总大脑（三张行动看板）
                    </div>
                    <ul className="mt-3 space-y-2 text-slate-700">
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 1 · 分层齐套预警：</strong>按主泵/控制柜/管阀/辅材拆解，齐套 ≥95% 锁定尾料。
                      </li>
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 2 · 单项目实时毛利：</strong>汇总合同+采购+补料+差旅，跌破阈值红灯止损。
                      </li>
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 3 · 应收逾期催收：</strong>按逾期天数阶梯自动推送钉钉催收草稿。
                      </li>
                    </ul>
                  </>
                )}
              </div>
            </div>
          </div>

          {/* 6 大对接与跳转平台全景 */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {EXTERNAL_PLATFORMS.map((p) => (
              <div
                key={p.id}
                className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                      <Network className="size-3.5 text-blue-600" />
                      <span>{p.name}</span>
                    </div>
                    <div className="text-[11px] text-slate-500">{p.role}</div>
                  </div>
                  <StatusPill status={p.status} label={p.statusLabel} />
                </div>
                <div className="mt-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] font-medium text-blue-700 dark:bg-muted/40">
                  数据流向：{p.direction}
                </div>
                <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
                  {p.jumpCapability}
                </p>
                <div className="mt-2 text-[11px] text-rose-700">
                  <strong>严守红线：</strong>
                  {p.redline}
                </div>
                <Link
                  to={p.internalRoute}
                  className="mt-auto inline-flex items-center gap-1 pt-3 text-xs font-semibold text-blue-600 hover:underline"
                >
                  <span>{p.internalRouteLabel}</span>
                  <ArrowRight className="size-3.5" />
                </Link>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================== TAB 2: S1-S6 环节与数据流 ==================== */}
      {activeTab === "lifecycle" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-border dark:bg-card">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                S1–S6 全生命周期环节穿透
              </h2>
              <p className="text-xs text-slate-500">
                逐环节看清：当前痛点 · 数据流向 · 四大中枢分工 · 已解决底座 · 待补齐与依赖团队
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {LIFECYCLE_STAGES.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedStageId(s.id)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    selectedStageId === s.id
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {s.id} {s.short}
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-900 dark:text-foreground">
                  {selectedStage.name}
                </h3>
                <p className="mt-1 text-xs text-rose-700">
                  <strong>当前要解决的痛点：</strong>
                  {selectedStage.pain}
                </p>
              </div>
              <StatusPill status={selectedStage.status} label={selectedStage.statusLabel} />
            </div>

            <div className="mt-4 rounded-xl border border-blue-200 bg-blue-50/60 p-3.5 text-xs">
              <div className="font-bold text-blue-900">该环节端到端数据流</div>
              <p className="mt-1 leading-relaxed text-slate-800">{selectedStage.dataFlow}</p>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
              {[
                { t: "① 项目主线编排器", v: selectedStage.hubRoles.orchestrator, cls: "border-slate-200 bg-slate-50/70 text-blue-700" },
                { t: "② 跨系统流转枢纽", v: selectedStage.hubRoles.hub, cls: "border-slate-200 bg-slate-50/70 text-indigo-700" },
                { t: "③ 规则校验守门员", v: selectedStage.hubRoles.gatekeeper, cls: "border-rose-200 bg-rose-50/40 text-rose-700" },
                { t: "④ 经营数据汇总大脑", v: selectedStage.hubRoles.brain, cls: "border-emerald-200 bg-emerald-50/40 text-emerald-700" },
              ].map((b) => (
                <div key={b.t} className={`rounded-xl border p-3 text-xs ${b.cls}`}>
                  <div className="font-bold">{b.t}</div>
                  <p className="mt-1.5 leading-relaxed text-slate-700">{b.v}</p>
                </div>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3 text-xs">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/30 p-3.5">
                <div className="font-bold text-emerald-800">当前已解决好的底座</div>
                <ul className="mt-2 space-y-1.5">
                  {selectedStage.solved.map((it) => (
                    <li key={it.label} className="flex items-center gap-1.5">
                      <span className="size-1.5 shrink-0 rounded-full bg-emerald-500" />
                      {it.route ? (
                        <Link to={it.route} className="font-medium text-blue-700 hover:underline">
                          {it.label} →
                        </Link>
                      ) : (
                        <span>{it.label}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50/30 p-3.5">
                <div className="font-bold text-amber-800">待补齐能力清单</div>
                <ul className="mt-2 space-y-1.5 text-slate-700">
                  {selectedStage.todo.map((it) => (
                    <li key={it} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-amber-500" />
                      <span>{it}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-blue-200 bg-blue-50/30 p-3.5">
                <div className="font-bold text-blue-800">继续推进依赖的团队支持</div>
                <ul className="mt-2 space-y-1.5 text-slate-700">
                  {selectedStage.dependsOn.map((it) => (
                    <li key={it} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-blue-600" />
                      <span>{it}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 3: 部门岗位与新人上手 ==================== */}
      {activeTab === "roles" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-border dark:bg-card">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                部门岗位定位、上下游交接与新人快速上手指南
              </h2>
              <p className="text-xs text-slate-500">
                点击切换岗位，1 分钟看懂“我是做什么的、上游给我什么、我交付给谁、每日必做清单与红线”
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {ROLE_GUIDES.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSelectedRoleId(r.id)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    selectedRoleId === r.id
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {r.name}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                      所属部门：{selectedRole.dept}
                    </span>
                    <h3 className="mt-1.5 text-base font-bold text-slate-900 dark:text-foreground">
                      {selectedRole.name} · 岗位定位
                    </h3>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedRole.tools.map((t) =>
                      t.route ? (
                        <Link
                          key={t.label}
                          to={t.route}
                          className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                        >
                          {t.label} →
                        </Link>
                      ) : (
                        <span
                          key={t.label}
                          className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                        >
                          {t.label}
                        </span>
                      ),
                    )}
                  </div>
                </div>
                <p className="mt-2.5 text-xs leading-relaxed text-slate-600">
                  {selectedRole.mission}
                </p>

                <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3 text-xs">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                    <div className="text-[11px] font-bold text-slate-500">← 上游给我什么</div>
                    <p className="mt-1 leading-relaxed text-slate-700">{selectedRole.upstream}</p>
                  </div>
                  <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-3">
                    <div className="text-[11px] font-bold text-blue-700">★ 本岗核心动作</div>
                    <p className="mt-1 leading-relaxed font-medium text-slate-900">
                      {selectedRole.coreWork}
                    </p>
                  </div>
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
                    <div className="text-[11px] font-bold text-emerald-700">我交付给下游谁 →</div>
                    <p className="mt-1 leading-relaxed text-slate-700">{selectedRole.downstream}</p>
                  </div>
                </div>
              </div>

              <div className="rounded-2xl border border-indigo-200 bg-indigo-50/50 p-4 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-indigo-900">
                  <GraduationCap className="size-4" />
                  <span>新增员工快速上手指南</span>
                </div>
                <p className="mt-1.5 leading-relaxed text-indigo-950/90">
                  {selectedRole.onboarding}
                </p>
              </div>

              <div className="rounded-2xl border border-rose-200 bg-rose-50/50 p-4 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-rose-800">
                  <ShieldAlert className="size-4" />
                  <span>本岗绝不能踩的系统防呆红线</span>
                </div>
                <ul className="mt-2 space-y-1.5 text-rose-900">
                  {selectedRole.redlines.map((rl) => (
                    <li key={rl} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-rose-600" />
                      <span>{rl}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs lg:col-span-5 dark:border-border dark:bg-card">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div>
                  <h4 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    日常标准工作清单 (SOP)
                  </h4>
                  <p className="text-[11px] text-slate-500">新人可逐条勾选演练，熟悉本岗每日节奏</p>
                </div>
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-bold text-blue-700">
                  {selectedRole.sop.filter((_, i) => checkedSops[`${selectedRole.id}_${i}`]).length}{" "}
                  / {selectedRole.sop.length}
                </span>
              </div>
              <div className="mt-3 space-y-2.5">
                {selectedRole.sop.map((step, idx) => {
                  const key = `${selectedRole.id}_${idx}`;
                  const checked = !!checkedSops[key];
                  return (
                    <label
                      key={key}
                      className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-xs transition ${
                        checked
                          ? "border-emerald-200 bg-emerald-50/50 text-slate-500 line-through"
                          : "border-slate-200 bg-slate-50/50 text-slate-800 hover:border-blue-300"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSop(key)}
                        className="mt-0.5 size-4 rounded border-slate-300 text-blue-600"
                      />
                      <span className="leading-relaxed">
                        <strong>步骤 {idx + 1}：</strong>
                        {step}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 4: 团队支持与解锁矩阵 ==================== */}
      {activeTab === "dependencies" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="max-w-2xl">
                <div className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                  <AlertTriangle className="size-3.5" />
                  <span>取代“16 周机械排期”：以团队前置输入决定功能解锁进度</span>
                </div>
                <h2 className="mt-2 text-base font-bold text-slate-900 dark:text-foreground">
                  跨团队支持与能力解锁矩阵（开会对齐沙盘）
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  点击任意一项「已到位 / 待提供」按钮，实时模拟对应团队提供标准、样本或制度后可立即解锁的功能进度。
                </p>
              </div>
              <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div>
                  <div className="text-[11px] text-slate-500">已到位前置条件</div>
                  <div className="text-lg font-bold text-slate-900">
                    {readyDepCount} / {TEAM_DEPENDENCIES.length}
                  </div>
                </div>
                <div className="h-9 w-px bg-slate-200" />
                <div>
                  <div className="text-[11px] text-slate-500">可解锁能力进度</div>
                  <div className="text-lg font-bold text-blue-700">{unlockPct}%</div>
                </div>
              </div>
            </div>
            <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-gradient-to-r from-blue-600 to-emerald-500 transition-all duration-300"
                style={{ width: `${unlockPct}%` }}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {groupedDeps.map(([team, items]) => {
              const readyCnt = items.filter((i) => depReady[i.id]).length;
              return (
                <div
                  key={team}
                  className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card"
                >
                  <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
                    <div className="text-sm font-bold text-slate-900 dark:text-foreground">
                      {team}
                    </div>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                      已到位 {readyCnt} / {items.length}
                    </span>
                  </div>
                  <div className="mt-3 space-y-3">
                    {items.map((it) => {
                      const isReady = !!depReady[it.id];
                      return (
                        <div
                          key={it.id}
                          className={`rounded-xl border p-3 text-xs transition ${
                            isReady
                              ? "border-emerald-200 bg-emerald-50/40"
                              : "border-slate-200 bg-slate-50/60"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="font-semibold text-slate-900">
                              需要提供：{it.input}
                            </div>
                            <button
                              type="button"
                              onClick={() => toggleDep(it.id)}
                              className={`shrink-0 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                                isReady
                                  ? "bg-emerald-600 text-white hover:bg-emerald-700"
                                  : "border border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100"
                              }`}
                            >
                              {isReady ? "✓ 已到位" : "待提供 (点击模拟)"}
                            </button>
                          </div>
                          <div className="mt-2 text-[11px] text-blue-700">
                            <strong>→ 立即解锁能力：</strong>
                            {it.unlocks}
                          </div>
                          <div className="mt-1 text-[11px] text-rose-700">
                            <strong>× 若缺失则阻塞：</strong>
                            {it.ifMissing}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ==================== TAB 5: 能力总账盘点 ==================== */}
      {activeTab === "inventory" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-foreground">
                平台全量能力总账（已解决 vs 待补齐）
              </h2>
              <p className="text-xs text-slate-500">
                清晰标注每项能力的业务目标、数据来源、当前状态与推进依赖团队，已投产项支持直接点击进入
              </p>
            </div>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Printer className="size-3.5" />
              <span>打印 / 导出 PDF</span>
            </button>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <div className="relative min-w-[220px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
              <input
                value={invSearch}
                onChange={(e) => setInvSearch(e.target.value)}
                placeholder="搜索能力名称、痛点、数据来源或依赖部门..."
                className="w-full rounded-lg border border-slate-200 py-1.5 pr-3 pl-9 text-xs focus:border-blue-500 focus:outline-none"
              />
            </div>
            <select
              value={selectedPillar}
              onChange={(e) => setSelectedPillar(e.target.value as HubPillarId | "ALL")}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">全部四大中枢</option>
              <option value="orchestrator">项目主线编排器</option>
              <option value="hub">跨系统流转枢纽</option>
              <option value="gatekeeper">规则校验守门员</option>
              <option value="brain">经营数据汇总大脑</option>
            </select>
            <select
              value={invStatus}
              onChange={(e) => setInvStatus(e.target.value as CapStatus | "ALL")}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">全部状态</option>
              <option value="LIVE">已投产 / 已解决</option>
              <option value="PARTIAL">已拆分 / 推进中</option>
              <option value="PLANNED">待补齐（依赖团队输入）</option>
            </select>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-y border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2.5 font-semibold">能力名称与所属中枢</th>
                  <th className="px-3 py-2.5 font-semibold">核心目标与解决痛点</th>
                  <th className="px-3 py-2.5 font-semibold">汇总数据来源 / 对接平台</th>
                  <th className="px-3 py-2.5 font-semibold">当前状态</th>
                  <th className="px-3 py-2.5 font-semibold">推进依赖团队</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredInventory.map((c) => (
                  <tr key={c.name} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2.5">
                      {c.route ? (
                        <Link
                          to={c.route}
                          className="font-semibold text-blue-700 hover:underline"
                        >
                          {c.name} →
                        </Link>
                      ) : (
                        <div className="font-semibold text-slate-900">{c.name}</div>
                      )}
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {PILLAR_LABELS[c.pillar]} · {c.stage}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-slate-700">{c.goal}</td>
                    <td className="px-3 py-2.5 font-medium text-blue-700">{c.source}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <StatusPill status={c.status} />
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">{c.team}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
