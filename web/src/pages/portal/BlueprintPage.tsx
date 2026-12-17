import {
  ArrowRight,
  CheckCircle2,
  Clock,
  FileCode2,
  Sparkles,
  UserCheck,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import {
  ALL_MENU_ITEMS,
  MENU_DOMAINS,
  ORG_DEPTS,
  ROLE_META,
  STATUS_META,
} from "../../config/menuManifest";
import { usePortalView } from "../../contexts/PortalViewContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

type BlueprintTabKey = "wave1" | "org" | "split" | "ys_map" | "rules";

function QuickNavItem({
  itemId,
  title,
  summary,
}: {
  readonly itemId: string;
  readonly title: string;
  readonly summary: string;
}) {
  const item = ALL_MENU_ITEMS.find((i) => i.id === itemId);
  const isPlanned = item?.status === "PLANNED";
  const to = item?.route ?? "/";

  return (
    <Link
      to={to}
      className={`block w-full rounded-lg border p-2.5 text-left transition ${
        isPlanned
          ? "border-dashed border-slate-300 bg-slate-100/80 text-slate-500 hover:border-slate-400 dark:border-slate-700 dark:bg-slate-900/50 dark:text-slate-400"
          : "border-slate-200 bg-white text-slate-800 hover:border-blue-400 hover:shadow-2xs dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <strong className={isPlanned ? "font-semibold text-slate-500" : "font-bold"}>
          {title}
        </strong>
        {isPlanned ? (
          <span className="shrink-0 rounded border border-slate-300 bg-slate-200/70 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
            待建设
          </span>
        ) : (
          <span className="inline-flex shrink-0 items-center gap-0.5 text-[10px] font-semibold text-blue-600 dark:text-blue-400">
            已就绪
            <ArrowRight className="size-3" />
          </span>
        )}
      </div>
      <div className="mt-1 text-xs leading-relaxed opacity-90">{summary}</div>
    </Link>
  );
}

export default function BlueprintPage() {
  const { role, setRole, setStatusFilter, setDesignPromptOpen } = usePortalView();
  const [activeTab, setActiveTab] = useState<BlueprintTabKey>("wave1");

  const rInfo = ROLE_META[role];
  const liveCount = ALL_MENU_ITEMS.filter(
    (i) => i.status === "LIVE" || i.status === "SPLIT",
  ).length;
  const plannedCount = ALL_MENU_ITEMS.filter((i) => i.status === "PLANNED").length;

  return (
    <div className="space-y-5">
      {/* 顶部角色与总体架构横幅 */}
      <div className="rounded-2xl bg-gradient-to-r from-blue-700 via-blue-800 to-indigo-800 p-5 text-white shadow-sm">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-medium">
                <UserCheck className="size-3.5" />
                当前角色视角：{rInfo.label}（{rInfo.count}）
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-400/20 px-2.5 py-0.5 text-[11px] font-medium text-emerald-100">
                <CheckCircle2 className="size-3" />
                已建设 {liveCount} 项
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-300/20 px-2.5 py-0.5 text-[11px] font-medium text-slate-200">
                <Clock className="size-3" />
                待建设(置灰) {plannedCount} 项
              </span>
            </div>
            <h1 className="text-lg font-bold sm:text-xl">
              对标用友 YS 业务云 × 真实 135 人部门角色赋权总图
            </h1>
            <p className="text-[13px] leading-relaxed text-blue-100">
              本视角核心关注：{rInfo.focus}。左侧分域导航已按当前角色实时过滤；所有规划中尚未投产的功能统一以灰色「待建设」明确标记，避免开发与使用分散。
            </p>
          </div>

          <div className="flex flex-col items-stretch gap-2.5 sm:flex-row sm:items-center lg:flex-col lg:items-end">
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-center">
                <div className="text-base font-bold">135 人</div>
                <div className="text-[10px] text-blue-100">通讯录去重员工</div>
              </div>
              <div className="rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-center">
                <div className="text-base font-bold">13 部门</div>
                <div className="text-[10px] text-blue-100">19 位部门主管</div>
              </div>
              <div className="rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-center">
                <div className="text-base font-bold">8 大域</div>
                <div className="text-[10px] text-blue-100">销/采/项/制/财/文/治/沙</div>
              </div>
            </div>
            <Button
              size="sm"
              variant="secondary"
              className="bg-white text-blue-800 hover:bg-blue-50"
              onClick={() => setDesignPromptOpen(true)}
            >
              <FileCode2 className="size-3.5" />
              查看界面设计总体提示词
            </Button>
          </div>
        </div>
      </div>

      {/* 蓝图分栏切换 */}
      <div className="flex flex-wrap gap-2">
        {(
          [
            { id: "wave1", label: "🔥 第一批紧迫需求（P0 路线）" },
            { id: "org", label: "① 通讯录 13 部门 → 角色与菜单赋权矩阵" },
            { id: "split", label: "② 关键架构：MRP 与毛利分开（同归采购域）" },
            { id: "ys_map", label: "③ 用友 YS 官方菜单 → 统一门户全量映射" },
            { id: "rules", label: "④ ERP 治理 / 校验防呆 / 统计 / 看板能力矩阵" },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setActiveTab(t.id)}
            className={`rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
              activeTab === t.id
                ? "border-blue-600 bg-blue-600 text-white shadow-2xs"
                : "border-border bg-card text-foreground hover:bg-muted/50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Tab 1: 第一批紧迫需求 */}
      {activeTab === "wave1" && (
        <div className="space-y-4 rounded-2xl border border-rose-200/80 bg-card p-5 shadow-2xs dark:border-rose-900/60">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold">
                🔥 第一批紧迫落地清单（P0 · 治准源头 → 拆分采购算需与控本 → 业财零拼表）
              </h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                彩色卡片为已投产可直接使用模块，虚线灰色卡片为已锁定的第一批待建设模块。
              </p>
            </div>
            <Button
              size="sm"
              variant="outline"
              className="border-rose-300 text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-300"
              onClick={() => setStatusFilter("P0")}
            >
              左侧导航仅筛选 P0 紧迫项
            </Button>
          </div>

          <div className="grid gap-3.5 text-[13px] md:grid-cols-2 2xl:grid-cols-4">
            <div className="space-y-2 rounded-xl border border-rose-200 bg-rose-50/50 p-4 dark:border-rose-900/50 dark:bg-rose-950/20">
              <div className="flex items-center justify-between">
                <span className="font-bold text-rose-800 dark:text-rose-300">
                  紧迫线 1：治准源头与防呆（不先治脏数据，看板必失真）
                </span>
                <Badge className="bg-rose-600 text-white" data-size="sm">
                  最高优
                </Badge>
              </div>
              <div className="space-y-1.5">
                <QuickNavItem
                  itemId="plat_sync"
                  title="1. 用友数据同步中心"
                  summary="稳住 37 个水位线域镜像一致性，支持按差异追平与 45,000 行多卷关联导出核对。"
                />
                <QuickNavItem
                  itemId="pur_bom_gate"
                  title="2. MRP / BOM 数据校验防呆"
                  summary="只读巡检「缺 BOM + 订单成品编码错位 + BOM 变更差异」，拦截脏数据进入算需。"
                />
              </div>
            </div>

            <div className="space-y-2 rounded-xl border border-blue-200 bg-blue-50/50 p-4 dark:border-blue-900/50 dark:bg-blue-950/20">
              <div className="flex items-center justify-between">
                <span className="font-bold text-blue-800 dark:text-blue-300">
                  紧迫线 2：采购 MRP 与毛利独立拆开 + 控本归因
                </span>
                <Badge className="bg-blue-600 text-white" data-size="sm">
                  首波提效
                </Badge>
              </div>
              <div className="space-y-1.5">
                <QuickNavItem
                  itemId="pur_mrp"
                  title="3. MRP 算需与齐套看板（独立）"
                  summary="面向采购/仓储/车间看净需求缺口、物料策略与软预留齐套，与底价毛利解耦。"
                />
                <QuickNavItem
                  itemId="pur_margin"
                  title="4. 采购毛利与成本控制（独立）"
                  summary="面向采购控本经理、财务与高管穿透 T0/T1/T2 成本及采购价差/量差归因。"
                />
              </div>
            </div>

            <div className="space-y-2 rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 dark:border-emerald-900/50 dark:bg-emerald-950/20">
              <div className="flex items-center justify-between">
                <span className="font-bold text-emerald-800 dark:text-emerald-300">
                  紧迫线 3：订单回款、逾期催收与月末零拼表
                </span>
                <Badge className="bg-emerald-600 text-white" data-size="sm">
                  管理层刚需
                </Badge>
              </div>
              <div className="space-y-1.5">
                <QuickNavItem
                  itemId="fin_analytics"
                  title="5. 综合经营分析与业财对账"
                  summary="唯一财务公式汇总经营大盘与供应商历史采购比价钻取，告别手工拼表。"
                />
                <QuickNavItem
                  itemId="sales_receivables"
                  title="6. 应收催收与跟单草稿"
                  summary="逾期账龄分档透视、多渠道标准化催收话术预览与人工确认跟进留痕。"
                />
                <QuickNavItem
                  itemId="fin_cashflow"
                  title="7. 千万级大单 90 天现金流推演"
                  summary="结合回款延迟与采购付款排期滚动推演未来 30/60/90 天资金净额（规划待建设）。"
                />
              </div>
            </div>

            <div className="space-y-2 rounded-xl border border-violet-200 bg-violet-50/50 p-4 dark:border-violet-900/50 dark:bg-violet-950/20">
              <div className="flex items-center justify-between">
                <span className="font-bold text-violet-800 dark:text-violet-300">
                  紧迫线 4：权限不乱排 + 极简入口 + 密级知识库
                </span>
                <Badge className="bg-violet-600 text-white" data-size="sm">
                  全员接受度
                </Badge>
              </div>
              <div className="space-y-1.5">
                <QuickNavItem
                  itemId="plat_rbac"
                  title="8. 135 人部门×角色权限矩阵 + 极简模式"
                  summary="一线员工可一键切换大白话极简模式 + 3 步操作指引，敏感底价严格按角色隔离。"
                />
                <QuickNavItem
                  itemId="asset_kb"
                  title="9. 小而专密级知识库（WeKnora 试点）"
                  summary="按角色隔离储能国标、历史标书与调试案例，内网本地推理溯源（规划待建设）。"
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: 13 部门赋权矩阵 */}
      {activeTab === "org" && (
        <div className="space-y-3 rounded-2xl border bg-card p-5 shadow-2xs">
          <div>
            <h2 className="text-sm font-bold">
              公司 13 个一级部门权限规划矩阵（脱敏版 · 点击「切换预览」可实时体验该部门左侧菜单）
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              覆盖全部 135 名员工岗位分工，同目标聚合、不同角色拆开赋权。
            </p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead>
                <tr className="border-y bg-muted/50 text-xs text-muted-foreground">
                  <th className="px-3.5 py-3">一级部门</th>
                  <th className="px-3.5 py-3">人数</th>
                  <th className="px-3.5 py-3">下设子组与核心岗位</th>
                  <th className="px-3.5 py-3">映射 YS 业务域</th>
                  <th className="px-3.5 py-3">赋权菜单范围</th>
                  <th className="px-3.5 py-3 text-right">预览视角</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {ORG_DEPTS.map((d) => {
                  const isCurrent = role === d.roleKey;
                  return (
                    <tr
                      key={d.dept}
                      className={
                        isCurrent
                          ? "bg-blue-50/70 dark:bg-blue-950/25"
                          : "hover:bg-muted/30"
                      }
                    >
                      <td className="whitespace-nowrap px-3 py-2.5 font-bold">
                        {d.dept}
                      </td>
                      <td className="px-3 py-2.5 font-mono font-semibold text-blue-700 dark:text-blue-400">
                        {d.count}
                      </td>
                      <td className="px-3 py-2.5 text-muted-foreground">
                        {d.subs}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="rounded bg-muted px-2 py-0.5 text-[11px]">
                          {d.ysMap}
                        </span>
                      </td>
                      <td className="px-3 py-2.5">{d.perms}</td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right">
                        <Button
                          size="xs"
                          variant={isCurrent ? "default" : "outline"}
                          onClick={() => setRole(d.roleKey)}
                        >
                          {isCurrent ? "当前视角" : "切换预览"}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 3: MRP 与毛利拆分对比 */}
      {activeTab === "split" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="space-y-3 rounded-2xl border border-rose-200 bg-rose-50/60 p-5 dark:border-rose-900/60 dark:bg-rose-950/20">
            <div className="flex items-center gap-1.5 text-xs font-bold text-rose-800 dark:text-rose-300">
              <XCircle className="size-4" />
              原先不合理的设计（导致无法按岗位精细赋权）
            </div>
            <div className="space-y-1.5 rounded-xl border border-rose-200 bg-background p-4 text-xs">
              <div className="font-bold">菜单混装：MRP 与项目毛利混在同一入口</div>
              <p className="text-muted-foreground">
                • 仓储员、普通采购跟单与车间主管需要看 MRP 算需缺料，但不应看到订单/采购毛利率与敏感底价；
              </p>
              <p className="text-muted-foreground">
                • 项目经理关注项目全周期预算执行偏差，不负责采购单品议价毛利核算；
              </p>
              <p className="text-muted-foreground">
                • 「MRP / BOM 数据校验防呆」散落在外，未能直观归口采购源头门禁。
              </p>
            </div>
          </div>

          <div className="space-y-3 rounded-2xl border border-emerald-200 bg-emerald-50/60 p-5 dark:border-emerald-900/60 dark:bg-emerald-950/20">
            <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-800 dark:text-emerald-300">
              <CheckCircle2 className="size-4" />
              重构后标准设计（MRP 与毛利独立成项，双双归属采购域）
            </div>
            <div className="space-y-2 text-xs">
              <QuickNavItem
                itemId="pur_mrp"
                title="1. 采购域 → MRP 算需与齐套看板 (/purchase/mrp)"
                summary="赋权：采购专员、仓储组、生产主管、项目经理（聚焦净需求算需与齐套，解耦敏感底价）"
              />
              <QuickNavItem
                itemId="pur_margin"
                title="2. 采购域 → 采购毛利与成本控制 (/purchase/gross-margin)"
                summary="赋权：高级采购经理、成本控制经理、财务部、管理层（独立管控三阶段毛利与价差归因）"
              />
              <QuickNavItem
                itemId="pur_bom_gate"
                title="3. 采购域 → MRP / BOM 数据校验防呆 (/purchase/bom-gate)"
                summary="赋权：采购、研发/工程文控、质量部（源头拦截缺 BOM、编码不一致与版本变更差异）"
              />
            </div>
          </div>
        </div>
      )}

      {/* Tab 4: 用友 YS 官方菜单全量映射（含待建设灰色标记） */}
      {activeTab === "ys_map" && (
        <div className="space-y-3 rounded-2xl border bg-card p-5 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold">
              用友 YonSuite 业务云与统一数智平台 8 大域全量菜单映射（灰色为待建设）
            </h2>
            <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
              <span className="inline-flex items-center gap-1">
                <span className="size-2 rounded-full bg-emerald-500" />
                已投产 / 已拆独立
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="size-2 rounded-full bg-slate-300" />
                待建设（置灰）
              </span>
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
            {MENU_DOMAINS.filter((d) => d.id !== "domain_overview").map((dom) => (
              <div
                key={dom.id}
                className="flex flex-col justify-between rounded-xl border bg-muted/20 p-3.5 text-xs"
              >
                <div className="space-y-2">
                  <div>
                    <div className="text-[10px] font-semibold text-muted-foreground">
                      {dom.ysBadge}
                    </div>
                    <div className="text-sm font-bold text-foreground">
                      {dom.title}
                    </div>
                  </div>
                  <div className="space-y-1">
                    {dom.items.map((it) => {
                      const st = STATUS_META[it.status];
                      return (
                        <Link
                          key={it.id}
                          to={it.route}
                          className={`flex items-center justify-between gap-1.5 rounded-md px-2 py-1.5 text-xs transition ${
                            st.isPlannedGrey
                              ? "text-slate-400 hover:bg-slate-100 dark:text-slate-500 dark:hover:bg-slate-800/40"
                              : "font-medium text-foreground hover:bg-blue-50 dark:hover:bg-blue-950/30"
                          }`}
                        >
                          <span className="flex min-w-0 items-center gap-1.5">
                            <span
                              className={`size-1.5 shrink-0 rounded-full ${st.dotCls}`}
                            />
                            <span className="truncate">{it.title}</span>
                          </span>
                          <span
                            className={`shrink-0 rounded border px-1 py-0.2 text-[9px] ${st.badgeCls}`}
                          >
                            {st.shortLabel}
                          </span>
                        </Link>
                      );
                    })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 5: ERP 五大能力矩阵 */}
      {activeTab === "rules" && (
        <div className="space-y-3 rounded-2xl border bg-card p-5 shadow-2xs">
          <h2 className="text-sm font-bold">
            ERP 整体数智化能力矩阵：治理 · 校验防呆 · 统计 · 看板 · 使用/优化
          </h2>
          <div className="grid gap-3 text-xs md:grid-cols-5">
            {[
              {
                k: "1. 数据治理",
                cls: "border-emerald-200 bg-emerald-50/70 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200",
                d: "sync_ys_* 11 张治理表镜像同步、135 人部门角色权限矩阵、核心指标唯一口径字典。",
              },
              {
                k: "2. 校验防呆",
                cls: "border-rose-200 bg-rose-50/70 text-rose-900 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200",
                d: "缺 BOM / 编码错位 / 版本差异前置拦截、车间报工防错、人为错录 24–48h 闭环整改。",
              },
              {
                k: "3. 自动统计",
                cls: "border-sky-200 bg-sky-50/70 text-sky-900 dark:border-sky-900 dark:bg-sky-950/30 dark:text-sky-200",
                d: "采购控本毛利归因、综合经营分析与供应商比价、45,000 行多卷关联导出及月末零拼表。",
              },
              {
                k: "4. 角色看板",
                cls: "border-indigo-200 bg-indigo-50/70 text-indigo-900 dark:border-indigo-900 dark:bg-indigo-950/30 dark:text-indigo-200",
                d: "角色工作台首页、销售订单回款看板、独立 MRP 齐套看板、项目里程碑与 90 天现金流。",
              },
              {
                k: "5. 使用/优化",
                cls: "border-orange-200 bg-orange-50/70 text-orange-900 dark:border-orange-900 dark:bg-orange-950/30 dark:text-orange-200",
                d: "应收催收多渠道话术草稿、采购比价草稿与调试知识回流（人审防环路、用友 YS 零二开）。",
              },
            ].map((x) => (
              <div key={x.k} className={`space-y-1.5 rounded-xl border p-3.5 ${x.cls}`}>
                <div className="flex items-center gap-1.5 font-bold">
                  <Sparkles className="size-3.5 shrink-0" />
                  <span>{x.k}</span>
                </div>
                <p className="leading-relaxed opacity-90">{x.d}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
