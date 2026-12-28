import {
  CheckCircle2,
  Clock3,
  ExternalLink,
  Layers,
  Plug,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  type CapabilityApiItem,
  type CapabilityModuleItem,
  useCapabilityCatalogQuery,
} from "../../api/sync";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

interface SyncCapabilityCatalogTabProps {
  readonly onOpenUnitRecords?: (unitKey: string) => void;
}

const GROUP_ORDER = [
  "财务云",
  "供应链云",
  "制造云",
  "项目云",
  "管理会计",
  "公共底座",
] as const;

function coverageBadge(level: CapabilityModuleItem["coverage_level"]) {
  switch (level) {
    case "full":
      return (
        <Badge className="bg-emerald-600 text-white hover:bg-emerald-600">
          完整采集
        </Badge>
      );
    case "partial":
      return (
        <Badge className="bg-blue-600 text-white hover:bg-blue-600">
          核心采集
        </Badge>
      );
    case "derived":
      return (
        <Badge className="bg-amber-500 text-white hover:bg-amber-500">
          视图派生
        </Badge>
      );
    default:
      return (
        <Badge variant="outline" className="border-slate-300 text-slate-500">
          暂未采集
        </Badge>
      );
  }
}

function progressBarColor(level: CapabilityModuleItem["coverage_level"]) {
  switch (level) {
    case "full":
      return "bg-emerald-500";
    case "partial":
      return "bg-blue-500";
    case "derived":
      return "bg-amber-500";
    default:
      return "bg-slate-300";
  }
}

function apiStatusBadge(status: CapabilityApiItem["integration_status"]) {
  switch (status) {
    case "connected_standard":
      return (
        <Badge
          variant="outline"
          className="border-emerald-300 bg-emerald-50 text-emerald-700"
        >
          已对接 · 标准镜像
        </Badge>
      );
    case "connected_audit_ods":
      return (
        <Badge
          variant="outline"
          className="border-indigo-300 bg-indigo-50 text-indigo-700"
        >
          已对接 · 审计专表
        </Badge>
      );
    default:
      return (
        <Badge
          variant="outline"
          className="border-amber-300 bg-amber-50 text-amber-700"
        >
          已开通 · 待接入
        </Badge>
      );
  }
}

function formatTime(iso: string | null) {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
  return d.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function SyncCapabilityCatalogTab({
  onOpenUnitRecords,
}: SyncCapabilityCatalogTabProps) {
  const query = useCapabilityCatalogQuery();
  const data = query.data;

  const [groupFilter, setGroupFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [onlyExcelNew, setOnlyExcelNew] = useState<boolean>(false);
  const [keyword, setKeyword] = useState<string>("");

  const groupedModules = useMemo(() => {
    const map = new Map<string, CapabilityModuleItem[]>();
    for (const g of GROUP_ORDER) map.set(g, []);
    for (const m of data?.modules ?? []) {
      const list = map.get(m.module_group) ?? [];
      list.push(m);
      map.set(m.module_group, list);
    }
    return GROUP_ORDER.map((g) => ({
      group: g,
      items: map.get(g) ?? [],
    })).filter((g) => g.items.length > 0);
  }, [data?.modules]);

  const filteredApis = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return (data?.apis ?? []).filter((a) => {
      if (groupFilter !== "all" && a.module_group !== groupFilter) return false;
      if (statusFilter !== "all" && a.integration_status !== statusFilter) {
        return false;
      }
      if (onlyExcelNew && a.source_batch !== "apilist1.xlsx 新增") return false;
      if (!kw) return true;
      return (
        a.api_name.toLowerCase().includes(kw) ||
        a.path.toLowerCase().includes(kw) ||
        a.capability.toLowerCase().includes(kw) ||
        a.module_name.toLowerCase().includes(kw) ||
        (a.unit_key ?? "").toLowerCase().includes(kw)
      );
    });
  }, [data?.apis, groupFilter, statusFilter, onlyExcelNew, keyword]);

  const summary = data?.summary;

  return (
    <div className="space-y-5">
      {/* 顶部汇总 KPI 卡片 */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border bg-card p-4 shadow-xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>已实施模块数据覆盖（5 大云）</span>
            <Layers className="size-4 text-blue-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums">
              {(summary?.implemented_modules ?? 17) -
                (summary?.not_started_modules ?? 1)}
              /{summary?.implemented_modules ?? 17}
            </span>
            <span className="text-xs font-medium text-emerald-600">
              平均覆盖 {summary?.avg_module_coverage_pct ?? 0}%
            </span>
          </div>
          <div className="mt-1.5 text-[11px] text-muted-foreground">
            完整 {summary?.full_modules ?? 0} · 核心 {summary?.partial_modules ?? 0} ·
            视图派生 {summary?.derived_modules ?? 0} · 未采{" "}
            {summary?.not_started_modules ?? 0}
          </div>
        </div>

        <div className="rounded-xl border bg-card p-4 shadow-xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>已开通 YonSuite API 对接率</span>
            <Plug className="size-4 text-emerald-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums text-emerald-700">
              {summary?.connected_apis ?? 41}/{summary?.total_opened_apis ?? 45}
            </span>
            <span className="text-xs text-muted-foreground">
              （{summary?.pending_apis ?? 4} 个已开通备用）
            </span>
          </div>
          <div className="mt-1.5 text-[11px] text-muted-foreground">
            全量接口执行只读护栏，禁止写操作回写 ERP
          </div>
        </div>

        <div className="rounded-xl border bg-card p-4 shadow-xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>审计新增 API（apilist1.xlsx）</span>
            <Sparkles className="size-4 text-indigo-600" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums text-indigo-700">
              {summary?.apilist_excel_connected ?? 5}/
              {summary?.apilist_excel_total ?? 9}
            </span>
            <span className="text-xs text-muted-foreground">已投产运行</span>
          </div>
          <div className="mt-1.5 text-[11px] text-muted-foreground">
            剩余 4 个接口已获授权，可按审计深度随时启用
          </div>
        </div>

        <div className="rounded-xl border bg-card p-4 shadow-xs">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>已沉淀镜像数据总量</span>
            <CheckCircle2 className="size-4 text-primary" />
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tabular-nums">
              {(summary?.total_mirrored_rows ?? 0).toLocaleString("zh-CN")}
            </span>
            <span className="text-xs text-muted-foreground">行</span>
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground">
            <span>含 34 业务镜像 + 7 审计专表</span>
            <Button
              size="xs"
              variant="ghost"
              className="h-5 px-1.5 text-[11px]"
              onClick={() => void query.refetch()}
              disabled={query.isFetching}
            >
              <RefreshCw
                className={`size-3 ${query.isFetching ? "animate-spin" : ""}`}
              />
              刷新
            </Button>
          </div>
        </div>
      </div>

      {/* 区块 A：已实施模块采集程度看板 */}
      <div className="rounded-xl border bg-card shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold">
              一、用友 YonSuite 已实施模块与数据收集程度（5 大云 · 17 个模块 + 公共底座）
            </h3>
            <p className="text-xs text-muted-foreground">
              点击模块下的同步单元徽章，可直接跳转「单据镜像与导出」查看对应数据明细。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-emerald-700">
              <span className="size-2 rounded-full bg-emerald-500" />
              完整采集
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-2 py-0.5 text-blue-700">
              <span className="size-2 rounded-full bg-blue-500" />
              核心采集
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-amber-700">
              <span className="size-2 rounded-full bg-amber-500" />
              视图派生
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
              <span className="size-2 rounded-full bg-slate-400" />
              暂未采集
            </span>
          </div>
        </div>

        <div className="space-y-4 p-4">
          {groupedModules.map(({ group, items }) => (
            <div key={group} className="space-y-2">
              <div className="flex items-center gap-2">
                <span className="rounded-md bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-800">
                  {group}
                </span>
                <span className="text-xs text-muted-foreground">
                  {items.length} 个模块 · 累计{" "}
                  {items
                    .reduce((acc, m) => acc + m.total_rows, 0)
                    .toLocaleString("zh-CN")}{" "}
                  行
                </span>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {items.map((mod) => (
                  <div
                    key={mod.module_id}
                    className="flex flex-col justify-between rounded-lg border bg-background/70 p-3.5 transition-colors hover:border-primary/40"
                  >
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold">
                            {mod.module_name}
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            {mod.unit_count > 0
                              ? `${mod.unit_count} 个关联单元 · ${mod.total_rows.toLocaleString("zh-CN")} 行`
                              : "暂无关联同步单元"}
                          </div>
                        </div>
                        {coverageBadge(mod.coverage_level)}
                      </div>

                      {/* 采集覆盖度进度条 */}
                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="text-muted-foreground">收集程度</span>
                          <span className="font-mono font-semibold tabular-nums">
                            {mod.coverage_pct}%
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full rounded-full ${progressBarColor(mod.coverage_level)}`}
                            style={{ width: `${mod.coverage_pct}%` }}
                          />
                        </div>
                      </div>

                      <p className="text-xs leading-relaxed text-slate-700">
                        {mod.capability_summary}
                      </p>

                      {mod.units.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {mod.units.map((u) => (
                            <button
                              key={u.unit_key}
                              type="button"
                              onClick={() => onOpenUnitRecords?.(u.unit_key)}
                              title={`点击查看 ${u.title}（${u.record_count.toLocaleString("zh-CN")} 行）`}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] text-slate-700 transition-colors hover:border-primary/50 hover:bg-primary/5 hover:text-primary"
                            >
                              <span>{u.title.replace(" (审计专表)", "")}</span>
                              <span className="font-mono text-[10px] text-muted-foreground">
                                {u.record_count.toLocaleString("zh-CN")}
                              </span>
                              <ExternalLink className="size-2.5 opacity-60" />
                            </button>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="mt-2.5 border-t pt-2 text-[11px] text-muted-foreground">
                      <span className="font-medium text-slate-600">缺口/建议：</span>
                      {mod.gap_note}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 区块 B：全部已开通 API 能力与对接明细表 */}
      <div className="rounded-xl border bg-card shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold">
              二、已开通 YonSuite OpenAPI 能力与对接台账（共 {filteredApis.length} /{" "}
              {data?.apis.length ?? 45} 项）
            </h3>
            <p className="text-xs text-muted-foreground">
              包含 34 个业务镜像接口 + 7 个审计专表接口 + 4 个已开通待接入扩展接口，实时显示落库表与同步状态。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="搜 API 名称 / 路径 / 能力..."
                className="h-8 w-52 rounded-md border bg-background pr-2.5 pl-8 text-xs outline-none focus:border-primary"
              />
            </div>

            <select
              value={groupFilter}
              onChange={(e) => setGroupFilter(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部模块组</option>
              {GROUP_ORDER.map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="all">全部对接状态</option>
              <option value="connected_standard">已对接 · 标准镜像</option>
              <option value="connected_audit_ods">已对接 · 审计专表</option>
              <option value="opened_pending">已开通 · 待接入</option>
            </select>

            <Button
              size="sm"
              variant={onlyExcelNew ? "default" : "outline"}
              className="h-8 text-xs"
              onClick={() => setOnlyExcelNew((v) => !v)}
            >
              <Sparkles className="size-3.5" />
              仅看 apilist1.xlsx 新增 (9)
            </Button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b bg-slate-50/80 text-[11px] text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5 font-medium">#</th>
                <th className="px-3 py-2.5 font-medium">API 名称与接口地址</th>
                <th className="px-3 py-2.5 font-medium">归属模块</th>
                <th className="px-3 py-2.5 font-medium">接口能力说明</th>
                <th className="px-3 py-2.5 font-medium">对接状态</th>
                <th className="px-3 py-2.5 font-medium">落库位置</th>
                <th className="px-3 py-2.5 text-right font-medium">本地行数</th>
                <th className="px-3 py-2.5 font-medium">最近同步</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {filteredApis.map((api) => (
                <tr key={api.api_code} className="hover:bg-slate-50/60">
                  <td className="px-3 py-2.5 font-mono text-muted-foreground">
                    {api.seq}
                  </td>
                  <td className="max-w-[300px] px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-1.5 font-medium text-slate-900">
                      <span>{api.api_name}</span>
                      {api.source_batch === "apilist1.xlsx 新增" && (
                        <Badge
                          variant="outline"
                          className="h-4 border-indigo-200 bg-indigo-50 px-1 text-[10px] text-indigo-700"
                        >
                          Excel新增
                        </Badge>
                      )}
                    </div>
                    <div className="mt-0.5 break-all font-mono text-[10px] text-muted-foreground">
                      <span className="mr-1 rounded bg-slate-100 px-1 py-0.5 font-semibold text-slate-700">
                        {api.method}
                      </span>
                      {api.path}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5">
                    <div className="font-medium text-slate-800">
                      {api.module_group}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {api.module_name}
                    </div>
                  </td>
                  <td className="max-w-[260px] px-3 py-2.5 leading-relaxed text-slate-700">
                    {api.capability}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5">
                    {apiStatusBadge(api.integration_status)}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                    {api.storage_table}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums">
                    {api.integration_status === "opened_pending" ? (
                      <span className="text-muted-foreground">—</span>
                    ) : (
                      api.record_count.toLocaleString("zh-CN")
                    )}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-[11px] text-muted-foreground">
                    {api.integration_status === "opened_pending" ? (
                      <span className="inline-flex items-center gap-1 text-amber-700">
                        <Clock3 className="size-3" />
                        待接入
                      </span>
                    ) : (
                      formatTime(api.last_synced_at)
                    )}
                  </td>
                </tr>
              ))}
              {filteredApis.length === 0 && (
                <tr>
                  <td
                    colSpan={8}
                    className="px-4 py-8 text-center text-xs text-muted-foreground"
                  >
                    未找到匹配的 API 记录，请调整筛选条件。
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
