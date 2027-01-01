import {
  ArrowLeftRight,
  ChevronDown,
  ChevronRight,
  Database,
  FileCode2,
  KeyRound,
  LayoutGrid,
  Loader2,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import { triggerDingTalkDirectorySync } from "../api/auth";
import { useHealthQuery } from "../api/health";
import { ROLE_SHORT_LABELS } from "../api/rbac";
import {
  ADMIN_NAV_GROUPS,
  ALL_MENU_ITEMS,
  findMenuItemByPathname,
  type FlattenedMenuItem,
  ROLE_META,
  type RolePerspectiveKey,
  STATUS_META,
  WORKSPACE_NAV_GROUPS,
} from "../config/menuManifest";
import { useAuth } from "../contexts/AuthContext";
import {
  type PortalStatusFilter,
  usePortalView,
} from "../contexts/PortalViewContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "#components/ui/tooltip";
import { ChangePasswordDialog } from "../pages/auth/ChangePasswordDialog";
import { GlobalCopilotDrawer } from "../components/GlobalCopilotDrawer";
import { QuickFeedbackDock } from "../components/QuickFeedbackDock";
import { UiDesignPromptDialog } from "../pages/portal/UiDesignPromptDialog";

function DbStatusLight({
  label,
  status,
  isLoading,
  isError,
}: {
  readonly label: string;
  readonly status?: string;
  readonly isLoading: boolean;
  readonly isError: boolean;
}) {
  const isOk = !isLoading && !isError && status === "ok";
  const dotClass = isLoading
    ? "bg-amber-500 animate-pulse"
    : isOk
      ? "bg-emerald-500"
      : "bg-destructive";

  const detailText = isLoading
    ? "检测中..."
    : isError
      ? "连接异常（API 不可达）"
      : status === "ok"
        ? "连接正常 (ok)"
        : `异常 (${status ?? "unknown"})`;

  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Badge
            variant="outline"
            data-size="sm"
            className="gap-1 bg-background/90 font-normal text-foreground"
          />
        }
      >
        <span className={`inline-block size-1.5 shrink-0 rounded-full ${dotClass}`} />
        <Database className="size-3 text-muted-foreground" />
        <span className="hidden 2xl:inline">{label}</span>
      </TooltipTrigger>
      <TooltipContent side="bottom">
        {label}：{detailText}
      </TooltipContent>
    </Tooltip>
  );
}

const FILTER_PILLS: readonly {
  readonly key: PortalStatusFilter;
  readonly label: string;
}[] = [
  { key: "ALL", label: "全部" },
  { key: "P0", label: "🔥 第一批紧迫" },
  { key: "LIVE", label: "已投产/拆" },
  { key: "PLANNED", label: "待建设(灰)" },
];

export default function AppLayout() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { user, logout, markPasswordChanged } = useAuth();
  const { data, isLoading, isError, isFetching, refetch } = useHealthQuery();

  const {
    role,
    setRole,
    canSwitchRolePerspective,
    uiMode,
    setUiMode,
    entryMode,
    setEntryMode,
    statusFilter,
    setStatusFilter,
    isItemVisible,
    portalZone,
    setPortalZone,
    canAccessAdminZone,
    setDesignPromptOpen,
  } = usePortalView();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [desktopSidebarCollapsed, setDesktopSidebarCollapsed] = useState(false);
  const [collapsedDomains, setCollapsedDomains] = useState<
    Record<string, boolean | undefined>
  >({});
  const [changePwdOpen, setChangePwdOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [dtSyncing, setDtSyncing] = useState(false);
  const [dtSyncHint, setDtSyncHint] = useState<string | null>(null);

  const isForceChangePwd = Boolean(
    user &&
      user.auth_mode !== "dev_bypass" &&
      user.auth_type === "local" &&
      user.must_change_password,
  );

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const handleDingTalkSync = async () => {
    setDtSyncing(true);
    setDtSyncHint(null);
    try {
      const res = await triggerDingTalkDirectorySync();
      setDtSyncHint(
        `[${res.mode}] 已同步 ${res.departments_upserted} 部门 / ${res.users_upserted} 在职 / 停用 ${res.users_deactivated}`,
      );
    } catch (err) {
      setDtSyncHint(
        err instanceof Error ? `同步失败：${err.message}` : "钉钉通讯录同步失败",
      );
    } finally {
      setDtSyncing(false);
    }
  };

  const toggleDomain = (domainId: string, defaultCollapsed: boolean) => {
    setCollapsedDomains((prev) => ({
      ...prev,
      [domainId]: !(prev[domainId] ?? defaultCollapsed),
    }));
  };

  const currentItem =
    findMenuItemByPathname(pathname) ?? ALL_MENU_ITEMS[0];
  const isCurrentPlanned = currentItem.status === "PLANNED";

  // 路由直达或点击历史书签时，管理员自动对齐当前路由对应的工作区/管理后台视图
  useEffect(() => {
    if (!canAccessAdminZone) return;
    if (currentItem.zone === "admin" && portalZone !== "admin") {
      setPortalZone("admin");
    } else if (currentItem.zone === "workspace" && portalZone !== "workspace") {
      setPortalZone("workspace");
    }
  }, [canAccessAdminZone, currentItem.zone, pathname]);

  // 全局快捷键 Alt+K 唤起/收起 AI 副驾驶抽屉
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCopilotOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleTogglePortalZone = () => {
    if (!canAccessAdminZone) return;
    setMobileOpen(false);
    if (portalZone === "admin") {
      setPortalZone("workspace");
      if (currentItem.zone === "admin") {
        navigate("/");
      }
    } else {
      setPortalZone("admin");
      if (currentItem.zone !== "admin") {
        navigate("/platform/ys-sync");
      }
    }
  };

  interface SidebarSection {
    readonly id: string;
    readonly title: string;
    readonly subtitle: string;
    readonly visibleItems: readonly FlattenedMenuItem[];
  }

  const sidebarSections = useMemo<readonly SidebarSection[]>(() => {
    const allVisible = ALL_MENU_ITEMS.filter(isItemVisible);

    if (canAccessAdminZone && portalZone === "admin") {
      const adminItems = allVisible.filter((it) => it.zone === "admin");
      return ADMIN_NAV_GROUPS.map((grp) => ({
        id: `admin_${grp.key}`,
        title: grp.title,
        subtitle: grp.subtitle,
        visibleItems: adminItems.filter(
          (it) => it.resolvedAdminGroup === grp.key,
        ),
      })).filter((sec) => sec.visibleItems.length > 0);
    }

    // 前台统一工作区（极简 4 大入口 + 公共支撑）
    // 管理员切换到前台时自动收敛掉后台管理项；普通员工若被显式授权限项（如财务/质量看 ERP 校验），保留在业务作战区不破坏既有入口
    const workspaceItems = allVisible.filter((it) =>
      canAccessAdminZone ? it.zone === "workspace" : true,
    );

    return WORKSPACE_NAV_GROUPS.map((grp) => ({
      id: `ws_${grp.key}`,
      title: grp.title,
      subtitle: grp.subtitle,
      visibleItems: workspaceItems.filter((it) =>
        it.zone === "admin"
          ? grp.key === "business"
          : it.resolvedWorkspaceGroup === grp.key,
      ),
    })).filter((sec) => sec.visibleItems.length > 0);
  }, [isItemVisible, canAccessAdminZone, portalZone]);

  const visibleCount = useMemo(
    () => sidebarSections.reduce((acc, s) => acc + s.visibleItems.length, 0),
    [sidebarSections],
  );

  return (
    <TooltipProvider delay={150}>
      <div className="flex min-h-screen w-full bg-[#f4f6f9] text-foreground dark:bg-background">
        {/* 移动端遮罩 */}
        {mobileOpen && (
          <div
            className="fixed inset-0 z-30 bg-slate-900/40 lg:hidden"
            onClick={() => setMobileOpen(false)}
          />
        )}

        {/* 左侧 8 大 YS 业务域分域导航栏 */}
        <aside
          className={`fixed top-0 left-0 z-40 flex h-screen w-72 shrink-0 flex-col border-r border-slate-200 bg-white transition-all duration-200 dark:border-border dark:bg-card ${
            mobileOpen ? "translate-x-0" : "-translate-x-full"
          } ${
            desktopSidebarCollapsed
              ? "lg:hidden"
              : "lg:sticky lg:translate-x-0"
          }`}
        >
          {/* 品牌区 */}
          <div className="flex h-15 shrink-0 items-center justify-between border-b border-slate-200 px-4 dark:border-border">
            <Link
              to="/"
              onClick={() => setMobileOpen(false)}
              className="flex min-w-0 items-center gap-2.5"
            >
              <div className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white p-1.5 shadow-2xs dark:border-border dark:bg-slate-900">
                <img src="/ironman-logo.svg" alt="铁人LOGO" className="size-full object-contain" />
              </div>
              <div className="min-w-0">
                <div className="truncate text-sm font-bold text-slate-900 dark:text-foreground">
                  铁人统一数智平台
                </div>
                <div className="truncate text-[11px] text-slate-500 dark:text-muted-foreground">
                  {portalZone === "admin" && canAccessAdminZone
                    ? "平台支撑后台 · 运维与治理"
                    : "企业统一工作区 · 按部门赋权"}
                </div>
              </div>
            </Link>
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden"
              aria-label="关闭菜单"
            >
              <X className="size-4" />
            </button>
          </div>

          {/* 角色可见计数 + 模式提示 + 状态筛选胶囊 */}
          <div className="space-y-2 border-b border-slate-100 bg-slate-50/80 px-3 py-2.5 dark:border-border dark:bg-muted/20">
            <div className="flex items-center justify-between px-0.5 text-xs text-slate-600 dark:text-muted-foreground">
              <span>
                {portalZone === "admin" && canAccessAdminZone
                  ? "平台支撑后台菜单"
                  : "当前工作区可见菜单"}
              </span>
              <span
                className={`font-bold ${
                  portalZone === "admin" && canAccessAdminZone
                    ? "text-indigo-700 dark:text-indigo-400"
                    : "text-blue-700 dark:text-blue-400"
                }`}
              >
                {visibleCount} 项
              </span>
            </div>
            {(role === "it_admin" || statusFilter !== "ALL") && (
              <div className="grid grid-cols-2 gap-1.5">
                {FILTER_PILLS.map((pill) => {
                  const active = statusFilter === pill.key;
                  return (
                    <button
                      key={pill.key}
                      type="button"
                      onClick={() => setStatusFilter(pill.key)}
                      className={`rounded-md px-2 py-1.5 text-xs font-medium transition ${
                        active
                          ? "bg-blue-600 text-white shadow-2xs"
                          : pill.key === "P0"
                            ? "border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300"
                            : pill.key === "PLANNED"
                              ? "border border-slate-200 bg-slate-100 text-slate-500 hover:bg-slate-200/70 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-400"
                              : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-muted-foreground"
                      }`}
                    >
                      {pill.label}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* 分区导航树：前台极简 4 大工作区入口 / 后台 3 大支撑底座 */}
          <nav
            aria-label={
              portalZone === "admin" && canAccessAdminZone
                ? "平台支撑后台分组导航"
                : "企业统一工作区分组导航"
            }
            className="flex-1 space-y-2.5 overflow-y-auto px-2.5 py-3"
          >
            {sidebarSections.map((sec) => {
              const defaultCollapsed =
                sec.id === "ws_business" && sec.visibleItems.length > 14;
              const isCollapsed = collapsedDomains[sec.id] ?? defaultCollapsed;
              return (
                <div key={sec.id} className="space-y-0.5">
                  <button
                    type="button"
                    onClick={() => toggleDomain(sec.id, defaultCollapsed)}
                    className="flex w-full items-center justify-between rounded px-2 py-1.5 text-left hover:bg-slate-50 dark:hover:bg-muted/40"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-bold text-slate-800 dark:text-foreground">
                        {sec.title}
                      </div>
                      <div className="truncate text-[11px] text-slate-500 dark:text-muted-foreground">
                        {sec.subtitle}
                      </div>
                    </div>
                    {isCollapsed ? (
                      <ChevronRight className="size-3.5 shrink-0 text-slate-400" />
                    ) : (
                      <ChevronDown className="size-3.5 shrink-0 text-slate-400" />
                    )}
                  </button>

                  {!isCollapsed && (
                    <div className="space-y-0.5 pl-1">
                      {sec.visibleItems.map((it) => {
                        const Icon = it.icon;
                        const st = STATUS_META[it.status];
                        const active = currentItem.id === it.id;
                        const labelText =
                          uiMode === "SIMPLE" ? it.simpleTitle : it.title;

                        return (
                          <Link
                            key={it.id}
                            to={it.route}
                            onClick={() => setMobileOpen(false)}
                            title={
                              st.isPlannedGrey
                                ? `${it.title}（待建设 · 规划预留）`
                                : it.title
                            }
                            className={`flex w-full items-center justify-between gap-1.5 rounded-lg border px-2.5 py-2 text-[13px] leading-snug transition ${
                              active
                                ? st.isPlannedGrey
                                  ? "border-slate-300 bg-slate-100 font-semibold text-slate-600 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-300"
                                  : "border-blue-200 bg-blue-50 font-semibold text-blue-700 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300"
                                : st.isPlannedGrey
                                  ? "border-transparent text-slate-400 hover:bg-slate-100/70 hover:text-slate-500 dark:text-slate-500 dark:hover:bg-slate-800/40"
                                  : "border-transparent text-slate-700 hover:bg-slate-100 dark:text-foreground/90 dark:hover:bg-muted/50"
                            }`}
                          >
                            <span className="flex min-w-0 items-center gap-2">
                              <Icon
                                className={`size-4 shrink-0 ${
                                  active
                                    ? st.isPlannedGrey
                                      ? "text-slate-500"
                                      : "text-blue-700 dark:text-blue-400"
                                    : st.isPlannedGrey
                                      ? "text-slate-300 dark:text-slate-600"
                                      : "text-slate-500"
                                }`}
                              />
                              <span className="truncate">{labelText}</span>
                            </span>

                            <span className="flex shrink-0 items-center gap-1">
                              {st.isPlannedGrey ? (
                                <span className="rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-400 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-500">
                                  待建设
                                </span>
                              ) : (
                                <>
                                  {it.priority === "P0" && (
                                    <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700 dark:bg-rose-950 dark:text-rose-300">
                                      P0
                                    </span>
                                  )}
                                  <span
                                    className={`size-2 rounded-full ${st.dotCls}`}
                                    title={st.label}
                                  />
                                </>
                              )}
                            </span>
                          </Link>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </nav>

          {/* 底部管理后台切换按钮（仅管理员/运维可见）与登录用户栏 */}
          <div className="shrink-0 space-y-2 border-t border-slate-200 bg-slate-50 p-3 text-[11px] text-slate-600 dark:border-border dark:bg-muted/20 dark:text-muted-foreground">
            {canAccessAdminZone ? (
              <button
                type="button"
                onClick={handleTogglePortalZone}
                className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-xs font-semibold transition ${
                  portalZone === "admin"
                    ? "border-blue-300 bg-blue-600 text-white shadow-2xs hover:bg-blue-700"
                    : "border-indigo-200 bg-indigo-50/90 text-indigo-800 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/50 dark:text-indigo-200"
                }`}
              >
                <span className="flex items-center gap-1.5">
                  {portalZone === "admin" ? (
                    <LayoutGrid className="size-3.5" />
                  ) : (
                    <Settings2 className="size-3.5" />
                  )}
                  <span>
                    {portalZone === "admin"
                      ? "返回企业统一工作区"
                      : "进入平台管理后台"}
                  </span>
                </span>
                <ArrowLeftRight className="size-3.5 opacity-80" />
              </button>
            ) : (
              <div className="space-y-0.5">
                <div className="flex items-center gap-1.5 font-semibold text-slate-800 dark:text-foreground">
                  <ShieldCheck className="size-3.5 text-blue-600" />
                  <span>企业统一工作区 · 按部门赋权</span>
                </div>
                <p className="leading-snug text-[10px] text-slate-500 dark:text-muted-foreground">
                  已自动收口平台后台项，仅展示与本岗位相关的核心业务与知识入口。
                </p>
              </div>
            )}

            {user && (
              <div className="space-y-1.5 rounded-lg border border-slate-200/90 bg-white px-2.5 py-2 text-[11px] dark:border-border dark:bg-background">
                <div className="flex items-center justify-between gap-1.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1 truncate font-semibold text-slate-800 dark:text-foreground">
                      <UserCheck className="size-3.5 shrink-0 text-blue-600" />
                      <span className="truncate">{user.name}</span>
                    </div>
                    {user.dept_name && (
                      <div className="truncate pl-4.5 text-[10px] text-slate-500 dark:text-muted-foreground">
                        {user.dept_name}
                      </div>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Badge variant="outline" data-size="sm">
                      {user.auth_mode === "dev_bypass"
                        ? "开发免登"
                        : user.auth_type === "local"
                          ? "本地运维"
                          : "钉钉"}
                    </Badge>
                    <Badge
                      variant={user.is_admin ? "default" : "secondary"}
                      data-size="sm"
                    >
                      {user.is_admin ? "管理员" : (user.roles[0] ?? "员工")}
                    </Badge>
                  </div>
                </div>

                {(user.is_admin || user.auth_mode !== "dev_bypass") && (
                  <div className="flex flex-wrap items-center justify-end gap-1 border-t border-slate-100 pt-1.5 dark:border-border">
                    {(user.is_admin ||
                      user.roles.includes("it_admin")) && (
                      <Button
                        size="xs"
                        variant="outline"
                        className="h-5 gap-1 px-1.5 text-[10px]"
                        onClick={() => {
                          setMobileOpen(false);
                          navigate("/platform/rbac");
                        }}
                        title="管理钉钉同步部门、人员列表与单人/批量角色赋权"
                      >
                        <ShieldCheck className="size-3 text-blue-600" />
                        人员赋权
                      </Button>
                    )}

                    {user.is_admin && (
                      <Button
                        size="xs"
                        variant="outline"
                        className="h-5 gap-1 px-1.5 text-[10px]"
                        disabled={dtSyncing}
                        onClick={() => void handleDingTalkSync()}
                        title="立即从钉钉同步企业部门树与在职成员通讯录"
                      >
                        {dtSyncing ? (
                          <Loader2 className="size-3 animate-spin" />
                        ) : (
                          <Users className="size-3" />
                        )}
                        同步钉钉
                      </Button>
                    )}

                    {user.auth_mode !== "dev_bypass" &&
                      user.auth_type === "local" && (
                        <Button
                          size="xs"
                          variant="ghost"
                          className="h-5 gap-1 px-1.5 text-[10px]"
                          onClick={() => setChangePwdOpen(true)}
                        >
                          <KeyRound className="size-3" />
                          改密
                        </Button>
                      )}

                    {user.auth_mode !== "dev_bypass" && (
                      <Button
                        size="xs"
                        variant="ghost"
                        className="h-5 gap-1 px-1.5 text-[10px]"
                        onClick={() => void handleLogout()}
                      >
                        <LogOut className="size-3" />
                        退出
                      </Button>
                    )}
                  </div>
                )}

                {dtSyncHint && (
                  <div className="rounded bg-slate-50 px-2 py-1 text-[10px] leading-snug text-slate-600 dark:bg-muted dark:text-muted-foreground">
                    {dtSyncHint}
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>

        {/* 右侧主内容区 */}
        <div className="flex min-w-0 flex-1 flex-col">
          {/* 顶栏 */}
          <header className="sticky top-0 z-20 flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-2.5 border-b border-slate-200 bg-white/95 px-3 py-2 backdrop-blur sm:px-4 lg:px-5 dark:border-border dark:bg-card/95">
            <div className="flex min-w-0 items-center gap-2">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-slate-200 p-1.5 text-slate-600 lg:hidden dark:border-border dark:text-foreground"
                aria-label="打开菜单"
              >
                <Menu className="size-4" />
              </button>

              <button
                type="button"
                onClick={() => setDesktopSidebarCollapsed((v) => !v)}
                className="hidden rounded-lg border border-slate-200 p-1.5 text-slate-600 transition hover:bg-slate-100 lg:inline-flex dark:border-border dark:text-foreground dark:hover:bg-muted"
                title={
                  desktopSidebarCollapsed
                    ? "展开左侧业务域菜单"
                    : "收起左侧菜单以最大化主视图空间"
                }
                aria-label="切换左侧菜单折叠状态"
              >
                {desktopSidebarCollapsed ? (
                  <PanelLeftOpen className="size-4" />
                ) : (
                  <PanelLeftClose className="size-4" />
                )}
              </button>

              <div className="flex min-w-0 items-center gap-1.5 truncate text-xs sm:text-sm">
                <Link
                  to="/"
                  className="shrink-0 text-slate-400 hover:text-slate-600 dark:hover:text-foreground"
                >
                  铁人门户
                </Link>
                <ChevronRight className="size-3.5 shrink-0 text-slate-300" />
                <span className="hidden truncate text-slate-500 md:inline dark:text-muted-foreground">
                  {currentItem.domainTitle}
                </span>
                <ChevronRight className="hidden size-3.5 shrink-0 text-slate-300 md:inline" />
                <span
                  className={`truncate font-semibold ${
                    isCurrentPlanned
                      ? "text-slate-500 dark:text-slate-400"
                      : "text-slate-900 dark:text-foreground"
                  }`}
                >
                  {uiMode === "SIMPLE"
                    ? currentItem.simpleTitle
                    : currentItem.title}
                </span>
                {isCurrentPlanned && (
                  <span className="shrink-0 rounded border border-slate-300 bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400">
                    待建设
                  </span>
                )}
              </div>
            </div>

            {/* 右侧：AI 副驾驶 + 后台模式切换(管理员) + 极简/专业模式 + Web/钉钉入口 + 角色视角切换 + 界面设计提示词 + 双库探针 */}
            <div className="flex flex-wrap items-center justify-end gap-2">
              <Button
                size="xs"
                variant={copilotOpen ? "default" : "outline"}
                className={
                  copilotOpen
                    ? "bg-blue-600 text-white hover:bg-blue-700"
                    : "border-blue-200 bg-blue-50/80 text-blue-700 hover:bg-blue-100 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-300"
                }
                onClick={() => setCopilotOpen((v) => !v)}
                title="随时唤起全局 AI 副驾驶（快捷键 Alt+K），自动注入当前页面上下文"
              >
                <Sparkles className="size-3.5" />
                <span>AI 副驾驶</span>
              </Button>
              {canAccessAdminZone && (
                <Button
                  size="xs"
                  variant={portalZone === "admin" ? "default" : "outline"}
                  className={
                    portalZone === "admin"
                      ? "bg-indigo-600 text-white hover:bg-indigo-700"
                      : "border-indigo-200 bg-indigo-50/70 text-indigo-700 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-300"
                  }
                  onClick={handleTogglePortalZone}
                  title="在前台业务工作区与平台支撑管理后台之间一键切换"
                >
                  {portalZone === "admin" ? (
                    <LayoutGrid className="size-3.5" />
                  ) : (
                    <Settings2 className="size-3.5" />
                  )}
                  <span className="hidden sm:inline">
                    {portalZone === "admin" ? "返回工作区" : "平台管理后台"}
                  </span>
                </Button>
              )}
              <div className="flex items-center rounded-lg border border-emerald-200 bg-emerald-50 p-0.5 text-xs dark:border-emerald-900 dark:bg-emerald-950/40">
                <button
                  type="button"
                  onClick={() => setUiMode("SIMPLE")}
                  className={`rounded-md px-2.5 py-1 font-semibold transition ${
                    uiMode === "SIMPLE"
                      ? "bg-emerald-600 text-white shadow-2xs"
                      : "text-emerald-800 hover:bg-emerald-100/70 dark:text-emerald-300"
                  }`}
                >
                  极简员工模式
                </button>
                <button
                  type="button"
                  onClick={() => setUiMode("PRO")}
                  className={`rounded-md px-2.5 py-1 font-semibold transition ${
                    uiMode === "PRO"
                      ? "bg-white text-blue-700 shadow-2xs dark:bg-background dark:text-blue-400"
                      : "text-emerald-800 hover:bg-emerald-100/70 dark:text-emerald-300"
                  }`}
                >
                  专业管理模式
                </button>
              </div>

              <div className="hidden items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs xl:flex dark:border-border dark:bg-muted">
                <button
                  type="button"
                  onClick={() => setEntryMode("WEB")}
                  className={`rounded-md px-2 py-1 font-medium transition ${
                    entryMode === "WEB"
                      ? "bg-white text-blue-700 shadow-2xs dark:bg-background dark:text-blue-400"
                      : "text-slate-600 dark:text-muted-foreground"
                  }`}
                >
                  Web 门户 (15%)
                </button>
                <button
                  type="button"
                  onClick={() => setEntryMode("IM")}
                  className={`rounded-md px-2 py-1 font-medium transition ${
                    entryMode === "IM"
                      ? "bg-white text-blue-700 shadow-2xs dark:bg-background dark:text-blue-400"
                      : "text-slate-600 dark:text-muted-foreground"
                  }`}
                >
                  钉钉卡片 (85%)
                </button>
              </div>

              {canSwitchRolePerspective ? (
                <div className="flex items-center gap-1.5">
                  <label
                    htmlFor="portalRoleSelect"
                    className="hidden text-xs font-medium text-slate-500 md:inline dark:text-muted-foreground"
                  >
                    钉钉部门视角:
                  </label>
                  <select
                    id="portalRoleSelect"
                    value={role}
                    onChange={(e) =>
                      setRole(e.target.value as RolePerspectiveKey)
                    }
                    className="h-8 max-w-[230px] rounded-lg border border-blue-200 bg-blue-50/80 px-2 text-xs font-semibold text-blue-900 focus:ring-2 focus:ring-blue-500 focus:outline-none dark:border-blue-900 dark:bg-blue-950/50 dark:text-blue-200"
                  >
                    {(Object.keys(ROLE_META) as RolePerspectiveKey[]).map(
                      (rk) => (
                        <option key={rk} value={rk}>
                          {ROLE_META[rk].selectLabel}
                        </option>
                      ),
                    )}
                  </select>
                </div>
              ) : (
                user && (
                  <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs dark:border-border dark:bg-muted/40">
                    <span className="text-muted-foreground">已赋角色:</span>
                    <span className="font-semibold text-blue-700 dark:text-blue-300">
                      {user.roles
                        .map((rc) => ROLE_SHORT_LABELS[rc] ?? rc)
                        .join(" + ")}
                    </span>
                  </div>
                )
              )}

              <Button
                size="xs"
                variant="outline"
                className="border-blue-200 bg-blue-50/70 text-blue-700 hover:bg-blue-100 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-300"
                onClick={() => setDesignPromptOpen(true)}
                title="查看平台统一界面设计与菜单分域提示词"
              >
                <FileCode2 className="size-3.5" />
                <span className="hidden sm:inline">界面设计提示词</span>
              </Button>

              <div className="hidden items-center gap-1 sm:flex">
                <DbStatusLight
                  label="主库"
                  status={data?.databases?.main}
                  isLoading={isLoading}
                  isError={isError}
                />
                <DbStatusLight
                  label="镜像库"
                  status={data?.databases?.ys_mirror}
                  isLoading={isLoading}
                  isError={isError}
                />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => void refetch()}
                  disabled={isFetching}
                  title="刷新双库连接状态"
                  aria-label="刷新双库连接状态"
                >
                  <RefreshCw
                    className={`size-3.5 text-muted-foreground ${
                      isFetching ? "animate-spin" : ""
                    }`}
                  />
                </Button>
              </div>
            </div>
          </header>

          {/* 主画布：流式铺满右侧全宽，去除 max-w-7xl 两侧留白，最大化空间利用率与表格可读性 */}
          <main className="flex min-w-0 w-full flex-1 flex-col gap-4 px-3 py-3.5 sm:px-4 lg:px-5 lg:py-4">
            {data && data.db_schema_synced === false && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-900 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200">
                <div className="flex items-center gap-2">
                  <span className="inline-block size-2 animate-pulse rounded-full bg-rose-600" />
                  <span>
                    <strong>数据库迁移版本未对齐：</strong>
                    当前库版本 <code className="font-mono font-semibold">{data.db_revision || "未知"}</code> ≠ 代码要求{" "}
                    <code className="font-mono font-semibold">{data.db_head || "未知"}</code>，部分新增功能将报错。请运维执行{" "}
                    <code className="rounded bg-rose-100 px-1 py-0.5 font-mono dark:bg-rose-900/60">
                      bash scripts/deploy_prod.sh --db-only &lt;版本号&gt;
                    </code>{" "}
                    升级库表后刷新。
                  </span>
                </div>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => void refetch()}
                >
                  重新检查
                </Button>
              </div>
            )}
            {uiMode === "SIMPLE" && !isCurrentPlanned && (
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/90 px-4 py-2.5 text-[13px] dark:border-emerald-900 dark:bg-emerald-950/30">
                <span className="shrink-0 font-bold text-emerald-800 dark:text-emerald-300">
                  🧭 本页怎么用：
                </span>
                {currentItem.steps.map((stepTxt, idx) => (
                  <span
                    key={stepTxt}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200/80 bg-white px-2.5 py-1 text-xs text-slate-700 dark:border-emerald-800 dark:bg-slate-950 dark:text-slate-200"
                  >
                    <span className="inline-flex size-4 items-center justify-center rounded-full bg-emerald-600 text-[11px] font-bold text-white">
                      {idx + 1}
                    </span>
                    <span>{stepTxt}</span>
                  </span>
                ))}
              </div>
            )}

            <Outlet />
          </main>
        </div>
      </div>

      {/* 首次登录强制改密 / 本地管理员主动改密弹窗 */}
      <ChangePasswordDialog
        open={isForceChangePwd || changePwdOpen}
        forced={isForceChangePwd}
        username={user?.username ?? user?.name}
        onOpenChange={setChangePwdOpen}
        onPasswordChanged={markPasswordChanged}
        onLogout={() => void handleLogout()}
      />

      {/* 全局右侧滑出 AI 副驾驶抽屉 */}
      <GlobalCopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
      />

      {/* 全局右侧悬浮：需求与反馈快捷抽屉 */}
      <QuickFeedbackDock />

      {/* 全局唯一的界面设计规范提示词弹窗 */}
      <UiDesignPromptDialog />
    </TooltipProvider>
  );
}
