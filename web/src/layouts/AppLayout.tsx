import type { LucideIcon } from "lucide-react";
import {
  BarChart3,
  Bot,
  Boxes,
  Cpu,
  Database,
  Gauge,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  UserCheck,
} from "lucide-react";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import { useHealthQuery } from "../api/health";
import { useAuth } from "../contexts/AuthContext";
import { Badge } from "#components/ui/badge";
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "#components/ui/breadcrumb";
import { Button } from "#components/ui/button";
import { Separator } from "#components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarSeparator,
  SidebarTrigger,
} from "#components/ui/sidebar";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "#components/ui/tooltip";

export interface PortalNavItem {
  path: string;
  label: string;
  description: string;
  icon: LucideIcon;
  migrated: boolean;
}

export const PORTAL_NAV_ITEMS: PortalNavItem[] = [
  {
    path: "/",
    label: "工作台首页",
    description: "双库健康监控、统一认证状态与六大核心业务工作台总览",
    icon: LayoutDashboard,
    migrated: true,
  },
  {
    path: "/cockpit",
    label: "经营驾驶舱与应收催收",
    description: "集团营收、利润达成、现金流看板与应收账款催收跟进台账",
    icon: Gauge,
    migrated: true,
  },
  {
    path: "/gross-margin",
    label: "订单毛利分析",
    description: "销售订单维度收入、BOM 成本穿透与毛利率偏差分析",
    icon: TrendingUp,
    migrated: true,
  },
  {
    path: "/mrp",
    label: "MRP 与项目毛利",
    description: "物料需求计划运算跟踪、BOM 快照对比与项目级三阶段毛利核算",
    icon: Boxes,
    migrated: true,
  },
  {
    path: "/mrp-audit",
    label: "MRP 数据门禁巡检",
    description: "只读巡检无 BOM 订单、订单号与成品料号错位、BOM 变更 Diff 与邮件告警预览",
    icon: ShieldAlert,
    migrated: true,
  },
  {
    path: "/analytics",
    label: "综合经营分析",
    description: "跨毛利/采购/应收/MRP 实时聚合、供应商采购比价钻取与 CSV 导出",
    icon: BarChart3,
    migrated: true,
  },
  {
    path: "/digital-human",
    label: "数字员工与 FDE",
    description: "四大数字员工协同、FDE 研发任务幂等派发与按日研发日志检索",
    icon: Bot,
    migrated: true,
  },
  {
    path: "/governance/ys-sync",
    label: "用友数据同步中心",
    description: "YonSuite 独立镜像库增量同步调度、限流监控、拓扑治理与联表导出",
    icon: RefreshCw,
    migrated: true,
  },
];

function isNavActive(path: string, pathname: string): boolean {
  if (path === "/") return pathname === "/";
  return pathname === path || pathname.startsWith(`${path}/`);
}

function DbStatusLight({
  label,
  status,
  isLoading,
  isError,
}: {
  label: string;
  status?: string;
  isLoading: boolean;
  isError: boolean;
}) {
  const isOk = !isLoading && !isError && status === "ok";
  const dotClass = isLoading
    ? "bg-amber-500 animate-pulse"
    : isOk
      ? "bg-emerald-500 shadow-[0_0_6px_rgba(16,185,129,0.65)]"
      : "bg-destructive shadow-[0_0_6px_rgba(239,68,68,0.65)]";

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
            className="gap-1.5 bg-background/80 font-normal text-foreground"
          />
        }
      >
        <span className={`inline-block size-2 shrink-0 rounded-full ${dotClass}`} />
        <Database className="size-3 text-muted-foreground" />
        <span>{label}</span>
      </TooltipTrigger>
      <TooltipContent side="bottom">
        {label}：{detailText}
      </TooltipContent>
    </Tooltip>
  );
}

export default function AppLayout() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { data, isLoading, isError, isFetching, refetch } = useHealthQuery();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const currentNav =
    PORTAL_NAV_ITEMS.find((item) => isNavActive(item.path, pathname)) ??
    PORTAL_NAV_ITEMS[0];

  return (
    <TooltipProvider delay={150}>
      <SidebarProvider defaultOpen>
        <Sidebar collapsible="icon" className="border-r border-sidebar-border">
          <SidebarHeader className="p-3">
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  size="lg"
                  render={<Link to="/" />}
                  tooltip="企业统一数智平台"
                >
                  <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                    <Cpu className="size-4" />
                  </div>
                  <div className="grid flex-1 text-left text-sm leading-tight group-data-[collapsible=icon]:hidden">
                    <span className="truncate font-semibold">
                      企业统一数智平台
                    </span>
                    <span className="truncate text-xs text-muted-foreground">
                      Ironman Platform
                    </span>
                  </div>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarHeader>

          <SidebarSeparator />

          <SidebarContent className="app-navigation">
            <nav aria-label="核心业务菜单">
              <SidebarGroup>
                <SidebarGroupLabel>业务导航</SidebarGroupLabel>
                <SidebarGroupContent>
                  <SidebarMenu>
                    {PORTAL_NAV_ITEMS.map((item) => {
                      const Icon = item.icon;
                      const isActive = isNavActive(item.path, pathname);

                      return (
                        <SidebarMenuItem key={item.path}>
                          <SidebarMenuButton
                            render={<Link to={item.path} />}
                            isActive={isActive}
                            tooltip={item.label}
                          >
                            <Icon />
                            <span>{item.label}</span>
                          </SidebarMenuButton>
                          {!item.migrated && (
                            <SidebarMenuBadge className="text-[10px] text-muted-foreground">
                              待迁
                            </SidebarMenuBadge>
                          )}
                        </SidebarMenuItem>
                      );
                    })}
                  </SidebarMenu>
                </SidebarGroupContent>
              </SidebarGroup>
            </nav>
          </SidebarContent>

          <SidebarFooter className="border-t border-sidebar-border p-3 group-data-[collapsible=icon]:hidden">
            {user && (
              <div className="mb-2 flex flex-col gap-1.5 rounded-lg border border-sidebar-border/80 bg-sidebar-accent/40 p-2 text-xs">
                <div className="flex items-center justify-between gap-1.5">
                  <span className="flex items-center gap-1 truncate font-medium">
                    <UserCheck className="size-3.5 shrink-0 text-primary" />
                    <span className="truncate">{user.name}</span>
                  </span>
                  <Badge
                    variant={user.is_admin ? "default" : "secondary"}
                    data-size="sm"
                  >
                    {user.is_admin ? "管理员" : (user.roles[0] ?? "员工")}
                  </Badge>
                </div>
                <div className="flex items-center justify-between gap-1.5 text-[11px] text-muted-foreground">
                  <span className="flex items-center gap-1">
                    <ShieldCheck className="size-3" />
                    {user.auth_mode === "dev_bypass"
                      ? "开发免登"
                      : "Casdoor OIDC"}
                  </span>
                  {user.auth_mode !== "dev_bypass" && (
                    <Button
                      size="xs"
                      variant="ghost"
                      className="h-5 px-1.5 text-[11px]"
                      onClick={() => void handleLogout()}
                    >
                      <LogOut className="size-3" />
                      退出
                    </Button>
                  )}
                </div>
              </div>
            )}
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>前后端分离架构</span>
              <span className="font-mono">v1.0.0</span>
            </div>
          </SidebarFooter>

          <SidebarRail />
        </Sidebar>

        <SidebarInset className="app-brand-surface min-h-svh">
          <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-background/85 px-4 backdrop-blur-sm">
            <div className="flex items-center gap-2.5">
              <SidebarTrigger title="折叠/展开侧边栏 (Ctrl+B)" />
              <Separator orientation="vertical" className="my-auto h-4" />
              <Breadcrumb>
                <BreadcrumbList>
                  <BreadcrumbItem className="hidden sm:inline-flex">
                    <BreadcrumbLink render={<Link to="/" />}>
                      统一门户
                    </BreadcrumbLink>
                  </BreadcrumbItem>
                  <BreadcrumbSeparator className="hidden sm:inline-flex" />
                  <BreadcrumbItem>
                    <BreadcrumbPage className="font-medium">
                      {currentNav.label}
                    </BreadcrumbPage>
                  </BreadcrumbItem>
                </BreadcrumbList>
              </Breadcrumb>
            </div>

            <div className="flex items-center gap-2">
              <DbStatusLight
                label="主业务库"
                status={data?.databases?.main}
                isLoading={isLoading}
                isError={isError}
              />
              <DbStatusLight
                label="用友镜像库"
                status={data?.databases?.ys_mirror}
                isLoading={isLoading}
                isError={isError}
              />
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => void refetch()}
                disabled={isFetching}
                title="立即刷新双库健康状态"
                aria-label="刷新双库健康状态"
              >
                <RefreshCw
                  className={`size-3.5 text-muted-foreground ${isFetching ? "animate-spin" : ""}`}
                />
              </Button>
            </div>
          </header>

          <div className="mx-auto flex w-full max-w-(--app-content-max-width) flex-1 flex-col p-6">
            <Outlet />
          </div>
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  );
}
