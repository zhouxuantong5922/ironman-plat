import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Grid,
  KeyRound,
  Loader2,
  Lock,
  RotateCcw,
  ShieldCheck,
  UserCog,
  Users,
} from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import {
  fetchMenuPermissionsOverview,
  resetDeptMenuPermissions,
  resetRoleMenuPermissions,
  saveRoleMenuPermissions,
} from "../../api/rbac";
import {
  ALL_ROLE_PERSPECTIVE_KEYS,
  MENU_DOMAINS,
  ORG_DEPTS,
  ROLE_META,
  type RolePerspectiveKey,
  STATUS_META,
} from "../../config/menuManifest";
import { useAuth } from "../../contexts/AuthContext";
import { usePortalView } from "../../contexts/PortalViewContext";
import { DingTalkDirectoryTab } from "../rbac/DingTalkDirectoryTab";
import { OidcAppsTab } from "../rbac/OidcAppsTab";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";

export default function RbacMatrixPage() {
  const { user } = useAuth();
  const { role, setRole } = usePortalView();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const currentTab =
    tabParam === "matrix"
      ? "matrix"
      : tabParam === "oidc"
        ? "oidc"
        : "directory";

  const canWrite = Boolean(user?.is_admin);
  const [showPlanned, setShowPlanned] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [banner, setBanner] = useState<{
    readonly tone: "success" | "error";
    readonly text: string;
  } | null>(null);

  const menuPermsQuery = useQuery({
    queryKey: ["rbac", "menu-permissions"],
    queryFn: fetchMenuPermissionsOverview,
  });

  const roleMenus = menuPermsQuery.data?.role_menus ?? {};
  const customizedRoles = new Set(menuPermsQuery.data?.customized_roles ?? []);
  const deptOverrides = menuPermsQuery.data?.dept_overrides ?? [];

  const getRoleMenuSet = (rk: RolePerspectiveKey): Set<string> => {
    const dynamic = roleMenus[rk];
    if (dynamic) return new Set(dynamic);
    const fallback = new Set<string>();
    for (const dom of MENU_DOMAINS) {
      for (const it of dom.items) {
        if (it.roles.includes(rk)) fallback.add(it.id);
      }
    }
    return fallback;
  };

  const handleToggleCell = async (rk: RolePerspectiveKey, menuId: string) => {
    if (!canWrite || menuId === "role_home" || busyKey) return;
    const cellKey = `${rk}:${menuId}`;
    setBusyKey(cellKey);
    setBanner(null);
    try {
      const current = getRoleMenuSet(rk);
      if (current.has(menuId)) current.delete(menuId);
      else current.add(menuId);
      current.add("role_home");
      const res = await saveRoleMenuPermissions(rk, Array.from(current));
      await queryClient.invalidateQueries({ queryKey: ["rbac"] });
      setBanner({ tone: "success", text: res.message });
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "更新部门默认菜单失败",
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleResetRole = async (rk: RolePerspectiveKey) => {
    if (!canWrite || busyKey) return;
    setBusyKey(`reset:${rk}`);
    setBanner(null);
    try {
      const res = await resetRoleMenuPermissions(rk);
      await queryClient.invalidateQueries({ queryKey: ["rbac"] });
      setBanner({ tone: "success", text: res.message });
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "恢复极简默认失败",
      });
    } finally {
      setBusyKey(null);
    }
  };

  const handleClearDeptOverride = async (deptId: string) => {
    if (!canWrite || busyKey) return;
    setBusyKey(`dept:${deptId}`);
    setBanner(null);
    try {
      const res = await resetDeptMenuPermissions(deptId);
      await queryClient.invalidateQueries({ queryKey: ["rbac"] });
      setBanner({ tone: "success", text: res.message });
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "清除部门专属配置失败",
      });
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">
              钉钉实际部门极简赋权与个人菜单特批中心
            </h1>
            <Badge className="bg-emerald-600 text-white" data-size="sm">
              12+1 钉钉真实部门 · 部门默认可配 + 个人特批可配
            </Badge>
          </div>
          <p className="text-xs text-muted-foreground">
            严格对应钉钉实际部门（拆开采购部/仓储组、生产车间/质量管理部、营销外贸/客服部、工程技术/研发中心、行政人事/数字化部）；各部门默认仅保留 1~4 项已上线核心菜单，跨部门扩展支持按部门或个人单独勾选实时生效。
          </p>
        </div>
      </div>

      <Tabs
        value={currentTab}
        onValueChange={(val) => {
          setSearchParams(
            val === "matrix"
              ? { tab: "matrix" }
              : val === "oidc"
                ? { tab: "oidc" }
                : {},
            { replace: true },
          );
        }}
        className="w-full gap-4"
      >
        <TabsList className="h-9">
          <TabsTrigger
            value="directory"
            className="gap-1.5 px-3 text-xs sm:text-sm"
          >
            <UserCog className="size-3.5" />
            钉钉部门树与个人菜单特批
          </TabsTrigger>
          <TabsTrigger
            value="matrix"
            className="gap-1.5 px-3 text-xs sm:text-sm"
          >
            <Grid className="size-3.5" />
            12+1 部门默认菜单配置矩阵（可点击勾选）
          </TabsTrigger>
          <TabsTrigger
            value="oidc"
            className="gap-1.5 px-3 text-xs sm:text-sm"
          >
            <KeyRound className="size-3.5" />
            公共 OIDC 单点登录与群晖同步
          </TabsTrigger>
        </TabsList>

        {/* Tab 1: 钉钉部门树、员工列表、部门专属菜单与个人菜单特批 */}
        <TabsContent value="directory">
          <DingTalkDirectoryTab />
        </TabsContent>

        {/* Tab 2: 12+1 钉钉职能部门默认菜单在线勾选矩阵 */}
        <TabsContent value="matrix" className="space-y-4">
          {banner && (
            <Alert variant={banner.tone === "error" ? "destructive" : "default"}>
              {banner.tone === "error" ? (
                <AlertCircle className="size-4" />
              ) : (
                <CheckCircle2 className="size-4 text-emerald-600" />
              )}
              <AlertTitle>
                {banner.tone === "error" ? "保存失败" : "菜单权限已实时生效"}
              </AlertTitle>
              <AlertDescription className="text-xs">
                {banner.text}
              </AlertDescription>
            </Alert>
          )}

          {/* 敏感底价隔离规则双卡 */}
          <div className="grid gap-3 text-xs md:grid-cols-2">
            <div className="space-y-1.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 dark:border-emerald-900 dark:bg-emerald-950/25">
              <div className="flex items-center gap-1.5 font-bold text-emerald-800 dark:text-emerald-300">
                <ShieldCheck className="size-4" />
                默认可见「采购毛利 / 敏感底价」的钉钉部门
              </div>
              <p className="leading-relaxed text-slate-700 dark:text-slate-300">
                采购部本部（<code>purchase</code>，<strong>不含仓储组</strong>）、财务部（含摩世勒财务，
                <code>finance</code>）、董事办 / 总经办（<code>exec</code>）、数字化部（
                <code>it_admin</code> / <code>admin</code>）。若采购部个别普通专员无需看毛利，可在「个人菜单特批」中为其单独屏蔽。
              </p>
            </div>

            <div className="space-y-1.5 rounded-xl border bg-muted/30 p-4">
              <div className="flex items-center gap-1.5 font-bold text-foreground">
                <Lock className="size-4 text-amber-600" />
                自动屏蔽采购底价且隐藏所有「待建设/沙盒」干扰的部门
              </div>
              <p className="leading-relaxed text-muted-foreground">
                采购部-仓储组（<code>warehouse</code>）、营销/外贸（<code>sales</code>）、客服部（
                <code>cs</code>）、项目/现场项目部（<code>project</code>）、工程技术中心（
                <code>eng_tech</code>）、研发中心（<code>rd_center</code>）、生产车间（
                <code>mfg</code>）、质量管理部（<code>qa</code>）、行政人事部（
                <code>hr_admin</code>）。
              </p>
            </div>
          </div>

          {deptOverrides.length > 0 && (
            <Card size="sm">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  已单独定制菜单的钉钉部门 / 子部门（{deptOverrides.length} 个）
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2 text-xs">
                {deptOverrides.map((ov) => (
                  <div
                    key={ov.dept_id}
                    className="flex items-center gap-2 rounded-lg border bg-blue-50/60 px-3 py-1.5 dark:bg-blue-950/25"
                  >
                    <span className="font-medium">{ov.dept_path}</span>
                    <Badge variant="secondary" data-size="sm">
                      {ov.menu_ids.length} 项菜单
                    </Badge>
                    {canWrite && (
                      <button
                        type="button"
                        disabled={busyKey === `dept:${ov.dept_id}`}
                        onClick={() => void handleClearDeptOverride(ov.dept_id)}
                        className="text-[11px] text-rose-600 hover:underline"
                      >
                        清除定制
                      </button>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {/* 交互式矩阵表 */}
          <Card size="sm">
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Users className="size-4 text-primary" />
                钉钉 12+1 部门默认菜单矩阵（点击表头预览左侧菜单；点击单元格直接勾选/取消并自动落库）
              </CardTitle>
              <label className="flex cursor-pointer items-center gap-1.5 text-xs select-none">
                <input
                  type="checkbox"
                  checked={showPlanned}
                  onChange={(e) => setShowPlanned(e.target.checked)}
                  className="size-3.5 accent-primary"
                />
                <span>显示灰色待建设 / 沙盒菜单</span>
              </label>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-y bg-muted/50">
                      <th className="min-w-[210px] px-2.5 py-2">
                        业务域 / 菜单项
                      </th>
                      <th className="px-2 py-2">状态</th>
                      {ALL_ROLE_PERSPECTIVE_KEYS.map((rk) => {
                        const active = role === rk;
                        const count = getRoleMenuSet(rk).size;
                        const isCustom = customizedRoles.has(rk);
                        return (
                          <th
                            key={rk}
                            className="min-w-[74px] px-1.5 py-2 text-center align-top"
                          >
                            <div className="flex flex-col items-center gap-1">
                              <button
                                type="button"
                                onClick={() => setRole(rk)}
                                className={`rounded-md px-1.5 py-1 text-[11px] font-semibold transition ${
                                  active
                                    ? "bg-blue-600 text-white"
                                    : "bg-background text-foreground hover:bg-muted"
                                }`}
                                title={`点击在左侧导航栏实时预览「${ROLE_META[rk].label}」菜单`}
                              >
                                {ROLE_META[rk].label}
                              </button>
                              <span className="font-mono text-[10px] text-muted-foreground">
                                {count} 项{isCustom ? "·已改" : ""}
                              </span>
                              {canWrite && isCustom && (
                                <button
                                  type="button"
                                  disabled={busyKey === `reset:${rk}`}
                                  onClick={() => void handleResetRole(rk)}
                                  className="inline-flex items-center gap-0.5 text-[10px] text-amber-700 hover:underline dark:text-amber-400"
                                  title="恢复该部门极简默认菜单"
                                >
                                  <RotateCcw className="size-2.5" />
                                  重置
                                </button>
                              )}
                            </div>
                          </th>
                        );
                      })}
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {MENU_DOMAINS.flatMap((dom) =>
                      dom.items
                        .filter(
                          (it) =>
                            showPlanned ||
                            it.status === "LIVE" ||
                            it.status === "SPLIT",
                        )
                        .map((it) => {
                          const st = STATUS_META[it.status];
                          const locked = it.id === "role_home";
                          return (
                            <tr
                              key={it.id}
                              className={
                                st.isPlannedGrey
                                  ? "bg-slate-50/60 text-slate-400 dark:bg-slate-900/30 dark:text-slate-500"
                                  : "hover:bg-muted/20"
                              }
                            >
                              <td className="px-2.5 py-2">
                                <div className="font-medium">{it.title}</div>
                                <div className="text-[10px] opacity-75">
                                  {dom.title} ·{" "}
                                  <span className="font-mono">{it.route}</span>
                                </div>
                              </td>
                              <td className="whitespace-nowrap px-2 py-2">
                                <span
                                  className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${st.badgeCls}`}
                                >
                                  {st.shortLabel}
                                </span>
                              </td>
                              {ALL_ROLE_PERSPECTIVE_KEYS.map((rk) => {
                                const allowed = getRoleMenuSet(rk).has(it.id);
                                const cellBusy = busyKey === `${rk}:${it.id}`;
                                return (
                                  <td
                                    key={rk}
                                    className="px-1.5 py-2 text-center"
                                  >
                                    <button
                                      type="button"
                                      disabled={!canWrite || locked || Boolean(busyKey)}
                                      onClick={() =>
                                        void handleToggleCell(rk, it.id)
                                      }
                                      title={
                                        locked
                                          ? "工作台首页为全员必选入口"
                                          : canWrite
                                            ? `点击${allowed ? "取消" : "开启"}「${ROLE_META[rk].label}」对「${it.title}」的默认可见权`
                                            : "仅超级管理员可修改"
                                      }
                                      className={`mx-auto inline-flex size-5 items-center justify-center rounded border transition ${
                                        allowed
                                          ? "border-emerald-600 bg-emerald-600 text-white hover:bg-emerald-700"
                                          : "border-slate-300 bg-background text-transparent hover:border-blue-400 dark:border-slate-700"
                                      } ${!canWrite || locked ? "cursor-default opacity-80" : "cursor-pointer"}`}
                                    >
                                      {cellBusy ? (
                                        <Loader2 className="size-3 animate-spin text-current" />
                                      ) : (
                                        <Check className="size-3" />
                                      )}
                                    </button>
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        }),
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          {/* 钉钉实际部门对应卡片 */}
          <Card size="sm">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">
                钉钉实际部门与极简默认权限范围对照表
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {ORG_DEPTS.map((d) => (
                  <div
                    key={d.dept}
                    className="flex items-start justify-between gap-2 rounded-lg border bg-muted/15 p-3"
                  >
                    <div className="space-y-1">
                      <div className="font-bold">
                        {d.dept}{" "}
                        <span className="font-mono text-blue-700 dark:text-blue-400">
                          ({d.count}人)
                        </span>
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {d.subs}
                      </div>
                      <div className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                        {d.perms}
                      </div>
                    </div>
                    <Button
                      size="xs"
                      variant={role === d.roleKey ? "default" : "outline"}
                      onClick={() => setRole(d.roleKey)}
                    >
                      预览
                    </Button>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </TabsContent>

        {/* Tab 3: 企业公共 OIDC 身份中台与群晖全拼账号/项目目录同步 */}
        <TabsContent value="oidc">
          <OidcAppsTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}
