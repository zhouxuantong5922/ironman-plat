import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Database,
  FileCheck2,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { Link } from "react-router";
import { useHealthQuery } from "../api/health";
import { useWorkspaceHomeQuery } from "../api/workspace";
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
import { ProjectFederatedDrawer } from "../components/workspace/ProjectFederatedDrawer";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";

type TodoTabKey = "dms" | "anomalies" | "drafts";

export default function HomePage() {
  const { data: healthData, isLoading: healthLoading, isError: healthError } =
    useHealthQuery();
  const {
    data: wsData,
    isLoading: wsLoading,
    isFetching: wsFetching,
    refetch: refetchWs,
  } = useWorkspaceHomeQuery(20);

  const { role, uiMode, isItemVisible, canAccessAdminZone } = usePortalView();

  const [activeTab, setActiveTab] = useState<TodoTabKey>("dms");
  const [projectInput, setProjectInput] = useState("");
  const [selectedProjectCode, setSelectedProjectCode] = useState<string | null>(
    null,
  );

  const roleMeta = ROLE_META[role];
  const roleGuide = findRoleGuide(role);
  const overallHealthy =
    !healthLoading && !healthError && healthData?.status === "ok";

  // 首页仅展示前台工作区业务与知识卡片（管理后台已独立收敛至管理后台模式）
  const workspaceCards = useMemo(
    () =>
      ALL_MENU_ITEMS.filter((it) => {
        if (it.id === "role_home") return false;
        if (!isItemVisible(it)) return false;
        if (canAccessAdminZone && it.zone === "admin") return false;
        return true;
      }),
    [isItemVisible, canAccessAdminZone],
  );

  const liveRoleItems = workspaceCards.filter(
    (it) => it.status === "LIVE" || it.status === "SPLIT",
  );
  const plannedRoleItems = workspaceCards.filter(
    (it) => it.status === "PLANNED" || it.status === "SANDBOX",
  );

  const handleProjectSearch = (e: FormEvent) => {
    e.preventDefault();
    const clean = projectInput.trim().toUpperCase();
    if (!clean) return;
    setSelectedProjectCode(clean);
  };

  const counts = wsData?.counts;

  return (
    <div className="flex flex-col gap-5">
      {/* 1. 顶部个人工作台概览 + 项目号「文+数」快查入口 */}
      <div className="flex flex-col gap-3 rounded-2xl border bg-card p-5 shadow-2xs">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700 dark:bg-blue-950/50 dark:text-blue-300">
                <UserCheck className="size-3.5" />
                {wsData?.user_name ? `${wsData.user_name} · ` : ""}
                {roleMeta.label}（{roleMeta.count}）
              </span>
              <Badge variant="secondary" data-size="sm">
                本工作区 {liveRoleItems.length} 项已投产
                {plannedRoleItems.length > 0
                  ? ` · ${plannedRoleItems.length} 项待建设`
                  : ""}
              </Badge>
              <Badge
                variant={overallHealthy ? "outline" : "destructive"}
                data-size="sm"
                className="gap-1"
              >
                <Activity className="size-3" />
                {healthLoading
                  ? "底座检测中"
                  : overallHealthy
                    ? "双库正常"
                    : "服务降级"}
              </Badge>
            </div>
            <h1 className="text-xl font-bold tracking-tight">
              {uiMode === "SIMPLE"
                ? "今天我要干什么（个人统一工作台）"
                : `${roleMeta.label} · 企业统一工作台`}
            </h1>
            <p className="text-[13px] leading-relaxed text-muted-foreground">
              聚合本人 DMS 待审批、关联异常工单、数字员工待确认草稿与今日晨报；输入项目号可一键穿透「毛利 + 应收 + BOM 门禁 + DMS 8 项齐套」。
            </p>
          </div>

          {/* 项目号快速联邦检索框 */}
          <form
            onSubmit={handleProjectSearch}
            className="flex w-full max-w-md items-center gap-2"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={projectInput}
                onChange={(e) => setProjectInput(e.target.value)}
                placeholder="输入项目号一页通快查（如 IM2601）..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-background pr-3 pl-9 text-xs focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none dark:border-border"
              />
            </div>
            <Button type="submit" size="sm" disabled={!projectInput.trim()}>
              项目一页通
            </Button>
            <Button
              type="button"
              size="icon-sm"
              variant="outline"
              onClick={() => void refetchWs()}
              disabled={wsFetching}
              title="刷新工作台待办与晨报"
            >
              <RefreshCw
                className={`size-3.5 ${wsFetching ? "animate-spin" : ""}`}
              />
            </Button>
          </form>
        </div>

        {/* 上下游定位条 */}
        <div className="grid w-full grid-cols-1 gap-2 border-t border-slate-100 pt-3 text-xs md:grid-cols-3 dark:border-border">
          <div className="rounded-xl bg-slate-50/90 px-3 py-2 dark:bg-muted/30">
            <span className="font-semibold text-slate-500">← 上游输入：</span>
            <span className="text-slate-700 dark:text-foreground">
              {roleGuide.upstream}
            </span>
          </div>
          <div className="rounded-xl bg-blue-50/70 px-3 py-2 dark:bg-blue-950/30">
            <span className="font-semibold text-blue-700">★ 本岗核心：</span>
            <span className="text-slate-800 dark:text-foreground">
              {roleGuide.coreWork}
            </span>
          </div>
          <div className="rounded-xl bg-emerald-50/70 px-3 py-2 dark:bg-emerald-950/30">
            <span className="font-semibold text-emerald-700">交付下游 →：</span>
            <span className="text-slate-700 dark:text-foreground">
              {roleGuide.downstream}
            </span>
          </div>
        </div>
      </div>

      {/* 2. 关注的异常与预警条 */}
      {wsData && wsData.alerts.length > 0 && (
        <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
          {wsData.alerts.map((alert) => {
            const isHigh =
              alert.severity === "high" || alert.severity === "critical";
            const isWarn = alert.severity === "warning";
            return (
              <Link
                key={alert.key}
                to={alert.route_path}
                className={`group flex items-start justify-between gap-2.5 rounded-xl border p-3.5 text-xs transition hover:shadow-xs ${
                  isHigh
                    ? "border-rose-200 bg-rose-50/70 hover:border-rose-300 dark:border-rose-900/60 dark:bg-rose-950/25"
                    : isWarn
                      ? "border-amber-200 bg-amber-50/70 hover:border-amber-300 dark:border-amber-900/60 dark:bg-amber-950/25"
                      : "border-blue-200 bg-blue-50/60 hover:border-blue-300 dark:border-blue-900/60 dark:bg-blue-950/25"
                }`}
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
                    <AlertTriangle
                      className={`size-3.5 shrink-0 ${
                        isHigh
                          ? "text-rose-600"
                          : isWarn
                            ? "text-amber-600"
                            : "text-blue-600"
                      }`}
                    />
                    <span className="truncate">{alert.title}</span>
                  </div>
                  <p className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">
                    {alert.detail}
                  </p>
                </div>
                <ArrowRight className="mt-0.5 size-3.5 shrink-0 text-slate-400 transition-transform group-hover:translate-x-0.5" />
              </Link>
            );
          })}
        </div>
      )}

      {/* 3. 核心双栏：我的待办聚合 Tab（左 2/3） + 今日数字员工晨报卡（右 1/3） */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* 我的待办聚合卡片 */}
        <Card className="lg:col-span-2">
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <ClipboardCheck className="size-4 text-blue-600" />
                  我的待办聚合
                </CardTitle>
                <CardDescription className="mt-0.5 text-xs">
                  按当前登录身份与行级 RBAC 自动汇聚待办，支持一键直达处理或查看项目联邦详情
                </CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setActiveTab("dms")}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    activeTab === "dms"
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-foreground"
                  }`}
                >
                  <FileCheck2 className="size-3.5" />
                  <span>DMS 待审</span>
                  <span className="rounded-full bg-black/10 px-1.5 py-0.2 text-[10px]">
                    {counts?.dms_approvals ?? 0}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("anomalies")}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    activeTab === "anomalies"
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-foreground"
                  }`}
                >
                  <ShieldAlert className="size-3.5" />
                  <span>异常工单</span>
                  <span className="rounded-full bg-black/10 px-1.5 py-0.2 text-[10px]">
                    {counts?.anomalies ?? 0}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("drafts")}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    activeTab === "drafts"
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-foreground"
                  }`}
                >
                  <Bot className="size-3.5" />
                  <span>AI 草稿确认</span>
                  <span className="rounded-full bg-black/10 px-1.5 py-0.2 text-[10px]">
                    {counts?.pending_drafts ?? 0}
                  </span>
                </button>
              </div>
            </div>
          </CardHeader>

          <CardContent className="space-y-2">
            {wsLoading ? (
              <div className="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
                <Loader2 className="size-4 animate-spin text-blue-600" />
                <span>正在加载个人待办聚合...</span>
              </div>
            ) : activeTab === "dms" ? (
              (wsData?.dms_approvals.length ?? 0) === 0 ? (
                <div className="flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed py-8 text-xs text-muted-foreground">
                  <CheckCircle2 className="size-5 text-emerald-500" />
                  <span>当前没有待您审批的 DMS 受控文档移交单</span>
                </div>
              ) : (
                <div className="divide-y divide-slate-100 rounded-xl border border-slate-200/80 dark:divide-border dark:border-border">
                  {wsData?.dms_approvals.slice(0, 8).map((item) => (
                    <div
                      key={item.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs hover:bg-slate-50/80 dark:hover:bg-muted/30"
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-[11px] font-semibold text-blue-700 dark:text-blue-400">
                            {item.req_no}
                          </span>
                          <span className="truncate font-semibold text-foreground">
                            {item.title}
                          </span>
                          <Badge variant="outline" data-size="sm">
                            {item.stage_label}
                          </Badge>
                          {item.assigned_to_me && (
                            <Badge variant="default" data-size="sm">
                              指派给我
                            </Badge>
                          )}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          申请人：{item.applicant_name} · 目标版：{item.proposed_version}
                          {item.project_code ? ` · 项目：${item.project_code}` : ""}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {item.project_code && (
                          <Button
                            size="xs"
                            variant="ghost"
                            onClick={() =>
                              setSelectedProjectCode(item.project_code)
                            }
                          >
                            项目一页通
                          </Button>
                        )}
                        <Button
                          size="xs"
                          variant="outline"
                          render={<Link to={item.route_path} />}
                        >
                          去审批
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )
            ) : activeTab === "anomalies" ? (
              (wsData?.anomalies.length ?? 0) === 0 ? (
                <div className="flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed py-8 text-xs text-muted-foreground">
                  <CheckCircle2 className="size-5 text-emerald-500" />
                  <span>当前无与您岗位关联的未闭环异常工单</span>
                </div>
              ) : (
                <div className="divide-y divide-slate-100 rounded-xl border border-slate-200/80 dark:divide-border dark:border-border">
                  {wsData?.anomalies.slice(0, 8).map((item) => (
                    <div
                      key={`${item.source}-${item.id}`}
                      className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs hover:bg-slate-50/80 dark:hover:bg-muted/30"
                    >
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge
                            variant={
                              item.severity === "high" ||
                              item.severity === "critical"
                                ? "destructive"
                                : "secondary"
                            }
                            data-size="sm"
                          >
                            {item.source === "bom_audit" ? "BOM门禁" : "业财异常"}
                          </Badge>
                          <span className="truncate font-semibold text-foreground">
                            {item.title}
                          </span>
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          规则：{item.rule_code}
                          {item.project_code ? ` · 项目：${item.project_code}` : ""}
                          {item.doc_code ? ` · 单号：${item.doc_code}` : ""}
                          {item.owner_name ? ` · 经办：${item.owner_name}` : ""}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {item.project_code && (
                          <Button
                            size="xs"
                            variant="ghost"
                            onClick={() =>
                              setSelectedProjectCode(item.project_code)
                            }
                          >
                            项目一页通
                          </Button>
                        )}
                        <Button
                          size="xs"
                          variant="outline"
                          render={<Link to={item.route_path} />}
                        >
                          去处置
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )
            ) : (wsData?.pending_drafts.length ?? 0) === 0 ? (
              <div className="flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed py-8 text-xs text-muted-foreground">
                <Bot className="size-5 text-blue-500" />
                <span>当前没有待人工确认的数字员工草稿（L2/L4 草稿将自动汇聚于此）</span>
                <Button
                  size="xs"
                  variant="outline"
                  className="mt-1"
                  render={<Link to="/digital-employees" />}
                >
                  前往数字员工中心
                </Button>
              </div>
            ) : (
              <div className="divide-y divide-slate-100 rounded-xl border border-slate-200/80 dark:divide-border dark:border-border">
                {wsData?.pending_drafts.slice(0, 8).map((draft) => (
                  <div
                    key={draft.run_id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs hover:bg-slate-50/80 dark:hover:bg-muted/30"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="outline" data-size="sm" className="font-mono">
                          {draft.employee_code}
                        </Badge>
                        <span className="font-semibold text-foreground">
                          {draft.employee_name}
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          ({draft.department})
                        </span>
                      </div>
                      <p className="line-clamp-2 text-[11px] text-slate-600 dark:text-muted-foreground">
                        {draft.output_summary}
                      </p>
                    </div>
                    <Button
                      size="xs"
                      variant="outline"
                      render={<Link to={draft.route_path} />}
                    >
                      复核确认
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* 今日数字员工晨报卡 + 快捷底座状态 */}
        <div className="flex flex-col gap-4">
          <Card className="flex-1">
            <CardHeader className="pb-2.5">
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-1.5 text-base">
                  <Sparkles className="size-4 text-indigo-600" />
                  今日数字员工晨报
                </CardTitle>
                <Link
                  to="/digital-employees"
                  className="text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                >
                  全部员工 →
                </Link>
              </div>
              <CardDescription className="text-xs">
                自动展示最近 24 小时本部门数字员工巡检结论
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {wsLoading ? (
                <div className="py-6 text-center text-xs text-muted-foreground">
                  加载中...
                </div>
              ) : (wsData?.morning_briefings.length ?? 0) === 0 ? (
                <div className="space-y-2 rounded-xl border border-dashed bg-slate-50/70 p-4 text-xs text-muted-foreground dark:bg-muted/20">
                  <div className="font-semibold text-foreground">
                    今日暂未生成巡检晨报
                  </div>
                  <p className="leading-relaxed">
                    数字员工（DE-ENG-01 / DE-MKT-01 / DE-FIN-01）完成晨间巡检或手动试跑后，结构化晨报将自动推送到此卡片。
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button
                      size="xs"
                      variant="outline"
                      render={<Link to="/ai-hub" />}
                    >
                      打开 AI 工作台
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      render={<Link to="/digital-employees" />}
                    >
                      查看数字员工
                    </Button>
                  </div>
                </div>
              ) : (
                wsData?.morning_briefings.map((brief) => (
                  <div
                    key={brief.run_id}
                    className="space-y-1.5 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 text-xs dark:border-indigo-900/40 dark:bg-indigo-950/20"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-slate-900 dark:text-foreground">
                        {brief.employee_code} · {brief.employee_name}
                      </span>
                      <Badge variant="outline" data-size="sm">
                        {brief.department}
                      </Badge>
                    </div>
                    <p className="leading-relaxed text-slate-700 dark:text-slate-200">
                      {brief.output_summary}
                    </p>
                    {brief.structured_highlights.length > 0 && (
                      <ul className="space-y-0.5 pl-3 text-[11px] text-muted-foreground list-disc">
                        {brief.structured_highlights.map((h) => (
                          <li key={h}>{h}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader className="pb-1">
              <CardDescription className="flex items-center gap-1.5 text-xs">
                <Database className="size-3.5 text-primary" />
                PG16 双库只读隔离底座
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-muted-foreground">
                主库：
                <strong className="ml-1 text-foreground">
                  {healthLoading ? "..." : (healthData?.databases?.main ?? "异常")}
                </strong>
              </span>
              <span className="text-muted-foreground">
                镜像库：
                <strong className="ml-1 text-foreground">
                  {healthLoading
                    ? "..."
                    : (healthData?.databases?.ys_mirror ?? "异常")}
                </strong>
              </span>
              <Badge variant="secondary" data-size="sm">
                {healthData?.ys_sync_enabled ? "同步开启" : "严格只读"}
              </Badge>
            </CardContent>
          </Card>
        </div>
      </div>

      {/* 4. 本部门高频业务作战区与知识快捷入口 */}
      <div className="space-y-4">
        {MENU_DOMAINS.map((dom) => {
          const items = dom.items.filter((it) => {
            if (it.id === "role_home") return false;
            if (!isItemVisible(it)) return false;
            if (canAccessAdminZone && (it.zoneOverride ?? dom.zone) === "admin") {
              return false;
            }
            return true;
          });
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
                        <span className="inline-flex items-center gap-0.5 font-semibold text-blue-600 transition-transform group-hover:translate-x-0.5 dark:text-blue-400">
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

      {/* 项目「文+数」联邦一页通侧滑抽屉 */}
      <ProjectFederatedDrawer
        projectCode={selectedProjectCode}
        onClose={() => setSelectedProjectCode(null)}
      />
    </div>
  );
}
