import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock,
  Database,
  GitMerge,
  UserCheck,
} from "lucide-react";
import { Link } from "react-router";
import { useHealthQuery } from "../api/health";
import {
  ALL_MENU_ITEMS,
  ERP_TAG_META,
  MENU_DOMAINS,
  PRIORITY_META,
  ROLE_META,
  STATUS_META,
} from "../config/menuManifest";
import { findRoleGuide } from "../config/hubBlueprintData";
import { usePortalView } from "../contexts/PortalViewContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";

export default function HomePage() {
  const { data, isLoading, isError } = useHealthQuery();
  const { role, uiMode, isItemVisible } = usePortalView();

  const roleMeta = ROLE_META[role];
  const roleGuide = findRoleGuide(role);
  const overallHealthy = !isLoading && !isError && data?.status === "ok";

  const roleItems = ALL_MENU_ITEMS.filter(
    (it) => it.id !== "role_home" && isItemVisible(it),
  );
  const liveRoleItems = roleItems.filter(
    (it) => it.status === "LIVE" || it.status === "SPLIT",
  );
  const plannedRoleItems = roleItems.filter(
    (it) => it.status === "PLANNED" || it.status === "SANDBOX",
  );
  const blueprintItem = ALL_MENU_ITEMS.find((it) => it.id === "blueprint");
  const canSeeBlueprint = blueprintItem ? isItemVisible(blueprintItem) : false;

  return (
    <div className="flex flex-col gap-5">
      {/* 角色工作台顶部概览 */}
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border bg-card p-5 shadow-2xs">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700 dark:bg-blue-950/50 dark:text-blue-300">
              <UserCheck className="size-3.5" />
              当前钉钉部门工作台：{roleMeta.label}（{roleMeta.count}）
            </span>
            <Badge variant="secondary" data-size="sm">
              已开放菜单 {liveRoleItems.length} 项
              {plannedRoleItems.length > 0
                ? ` · 待建设(置灰) ${plannedRoleItems.length} 项`
                : ""}
            </Badge>
          </div>
          <h1 className="text-xl font-bold tracking-tight">
            {uiMode === "SIMPLE"
              ? "今天我要干什么（本部门快捷工作台）"
              : `${roleMeta.label} · 极简业务工作台`}
          </h1>
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            本部门职责聚焦：{roleMeta.focus}。
            {plannedRoleItems.length > 0
              ? "彩色卡片可直接进入业务工作台，灰色虚线卡片为待建设规划模块。"
              : "仅展示与本部门职责直接对应的已上线核心菜单，保持清爽无干扰。"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" render={<Link to="/help" />}>
            界面使用帮助
          </Button>
          {canSeeBlueprint && (
            <Button size="sm" variant="outline" render={<Link to="/blueprint" />}>
              <GitMerge className="size-3.5" />
              协同中枢全景蓝图
            </Button>
          )}
        </div>

        {/* 本岗位上下游协作与新人快速定位条 */}
        <div className="mt-2 grid w-full grid-cols-1 gap-2 border-t border-slate-100 pt-3 text-xs md:grid-cols-3 dark:border-border">
          <div className="rounded-xl bg-slate-50/90 px-3 py-2 dark:bg-muted/30">
            <span className="font-semibold text-slate-500">← 上游输入：</span>
            <span className="text-slate-700 dark:text-foreground">{roleGuide.upstream}</span>
          </div>
          <div className="rounded-xl bg-blue-50/70 px-3 py-2 dark:bg-blue-950/30">
            <span className="font-semibold text-blue-700">★ 本岗核心：</span>
            <span className="text-slate-800 dark:text-foreground">{roleGuide.coreWork}</span>
          </div>
          <div className="rounded-xl bg-emerald-50/70 px-3 py-2 dark:bg-emerald-950/30">
            <span className="font-semibold text-emerald-700">交付下游 →：</span>
            <span className="text-slate-700 dark:text-foreground">{roleGuide.downstream}</span>
          </div>
        </div>
      </div>

      {/* 系统与双库底座状态 */}
      <div className="grid gap-3 md:grid-cols-3">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Activity className="size-3.5 text-primary" />
              后端服务健康度
            </CardDescription>
            <CardTitle className="text-base">
              {isLoading
                ? "检测中..."
                : isError
                  ? "服务不可达"
                  : overallHealthy
                    ? "运行正常 (OK)"
                    : "部分降级"}
            </CardTitle>
            <CardAction>
              <Badge
                variant={overallHealthy ? "default" : "secondary"}
                data-size="sm"
              >
                {data?.ys_sync_mode ?? "live"}
              </Badge>
            </CardAction>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            用友同步开关：{" "}
            <strong className="text-foreground">
              {data?.ys_sync_enabled ? "已开启" : "安全熔断只读"}
            </strong>{" "}
            （环境：<code>{data?.node_env ?? "development"}</code>）
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <Database className="size-3.5 text-primary" />
              PostgreSQL 16 双库隔离底座
            </CardDescription>
            <CardTitle className="text-base">主业务库 + 只读镜像库</CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-4 text-xs">
            <span className="text-muted-foreground">
              主库：
              <strong className="ml-1 text-foreground">
                {isLoading ? "..." : (data?.databases?.main ?? "异常")}
              </strong>
            </span>
            <span className="text-muted-foreground">
              镜像库：
              <strong className="ml-1 text-foreground">
                {isLoading ? "..." : (data?.databases?.ys_mirror ?? "异常")}
              </strong>
            </span>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-1">
            <CardDescription className="flex items-center gap-1.5 text-xs">
              <CheckCircle2 className="size-3.5 text-emerald-600" />
              分域架构收敛状态
            </CardDescription>
            <CardTitle className="text-base">
              MRP 与毛利已独立归入采购域
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            对标用友 YS 八大业务域锁定菜单位置，未投产项统一灰色标识，杜绝开发分散与菜单乱排。
          </CardContent>
        </Card>
      </div>

      {/* 按 8 大业务域分组渲染当前角色可见卡片（待建设明确置灰） */}
      <div className="space-y-4">
        {MENU_DOMAINS.map((dom) => {
          const items = dom.items.filter(
            (it) => it.id !== "role_home" && isItemVisible(it),
          );
          if (items.length === 0) return null;

          return (
            <section key={dom.id} className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-foreground">
                    {dom.title}
                  </h2>
                  <span className="rounded bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                    {dom.ysBadge}
                  </span>
                </div>
              </div>

              <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {items.map((it) => {
                  const Icon = it.icon;
                  const st = STATUS_META[it.status];
                  const erp = ERP_TAG_META[it.erpTag];
                  const prio = PRIORITY_META[it.priority];
                  const titleText =
                    uiMode === "SIMPLE" ? it.simpleTitle : it.title;

                  if (st.isPlannedGrey) {
                    // 待建设模块：明确整体灰色虚线标记
                    return (
                      <Link
                        key={it.id}
                        to={it.route}
                        className="group flex flex-col justify-between rounded-xl border border-dashed border-slate-300 bg-slate-100/75 p-4 text-slate-400 transition hover:border-slate-400 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900/40 dark:text-slate-500"
                      >
                        <div className="space-y-2">
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-center gap-2.5">
                              <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-slate-200/90 text-slate-400 dark:bg-slate-800 dark:text-slate-500">
                                <Icon className="size-4" />
                              </div>
                              <div>
                                <div className="text-sm font-semibold text-slate-500 dark:text-slate-400">
                                  {titleText}
                                </div>
                                <div className="font-mono text-[10px] text-slate-400">
                                  {it.route}
                                </div>
                              </div>
                            </div>
                            <span className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-300 bg-slate-200/80 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
                              <Clock className="size-2.5" />
                              待建设
                            </span>
                          </div>
                          <p className="line-clamp-2 text-[13px] leading-relaxed text-slate-400 dark:text-slate-500">
                            {it.desc}
                          </p>
                        </div>

                        <div className="mt-3 flex items-center justify-between border-t border-slate-200/80 pt-2 text-[11px] text-slate-400 dark:border-slate-800">
                          <span>规划预留 · {erp.label}</span>
                          <span className="group-hover:underline">查看规划定位</span>
                        </div>
                      </Link>
                    );
                  }

                  // 已投产 / 已拆独立 / 沙盒模块：高对比度正常卡片
                  return (
                    <Link
                      key={it.id}
                      to={it.route}
                      className="group flex flex-col justify-between rounded-xl border bg-card p-4 shadow-2xs transition hover:border-blue-400 hover:shadow-sm"
                    >
                      <div className="space-y-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2.5">
                            <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300">
                              <Icon className="size-4" />
                            </div>
                            <div>
                              <div className="text-sm font-bold text-foreground">
                                {titleText}
                              </div>
                              <div className="font-mono text-[10px] text-muted-foreground">
                                {it.route}
                              </div>
                            </div>
                          </div>
                          <span
                            className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${st.badgeCls}`}
                          >
                            {st.shortLabel}
                          </span>
                        </div>
                        <p className="line-clamp-2 text-[13px] leading-relaxed text-muted-foreground">
                          {it.desc}
                        </p>
                      </div>

                      <div className="mt-3 flex items-center justify-between border-t pt-2 text-[11px]">
                        <div className="flex items-center gap-1.5">
                          {it.priority === "P0" && (
                            <span
                              className={`rounded border px-1.5 py-0.2 text-[10px] font-semibold ${prio.cls}`}
                            >
                              P0
                            </span>
                          )}
                          <span
                            className={`rounded border px-1.5 py-0.2 text-[10px] font-medium ${erp.cls}`}
                          >
                            ERP·{erp.label}
                          </span>
                        </div>
                        <span className="inline-flex items-center gap-0.5 font-semibold text-blue-600 group-hover:translate-x-0.5 transition-transform dark:text-blue-400">
                          进入工作台
                          <ArrowRight className="size-3" />
                        </span>
                      </div>
                    </Link>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
