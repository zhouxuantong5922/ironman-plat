import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  UserCheck,
  UserCog,
  Users,
  UserX,
} from "lucide-react";
import { useMemo, useState } from "react";
import { triggerDingTalkDirectorySync } from "../../api/auth";
import {
  autoMapDepartmentRoles,
  batchAssignUserRoles,
  type DepartmentTreeItem,
  fetchMenuPermissionsOverview,
  fetchRbacDepartments,
  fetchRbacRoles,
  fetchRbacUsers,
  type RbacUserItem,
  ROLE_SHORT_LABELS,
  updateSingleUserRoles,
  updateUserActiveStatus,
} from "../../api/rbac";
import { useAuth } from "../../contexts/AuthContext";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { DeptMenuConfigDialog } from "./DeptMenuConfigDialog";
import { RoleAssignDialog } from "./RoleAssignDialog";
import { UserMenuOverrideDialog } from "./UserMenuOverrideDialog";

function formatCstTime(iso: string | null): string {
  if (!iso) return "尚未同步";
  const normalized = iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}

export function DingTalkDirectoryTab() {
  const { user: currentUser, refreshSession } = useAuth();
  const queryClient = useQueryClient();

  const canWrite = Boolean(currentUser?.is_admin);

  const [selectedDeptId, setSelectedDeptId] = useState<string>("");
  const [includeSubdepts, setIncludeSubdepts] = useState(true);
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [authTypeFilter, setAuthTypeFilter] = useState<
    "all" | "dingtalk" | "local"
  >("all");
  const [activeFilter, setActiveFilter] = useState<
    "active" | "inactive" | "all"
  >("active");
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [selectedUserIds, setSelectedUserIds] = useState<string[]>([]);
  const [actionBanner, setActionBanner] = useState<{
    readonly tone: "success" | "error";
    readonly text: string;
  } | null>(null);
  const [syncingDt, setSyncingDt] = useState(false);
  const [autoMapping, setAutoMapping] = useState(false);
  const [togglingUserId, setTogglingUserId] = useState<string | null>(null);

  // 赋权弹窗目标：单人 / 已勾选人员批量 / 指定部门批量
  const [dialogTarget, setDialogTarget] = useState<
    | { readonly kind: "single"; readonly user: RbacUserItem }
    | { readonly kind: "batch_users"; readonly userIds: readonly string[] }
    | { readonly kind: "batch_dept"; readonly dept: DepartmentTreeItem }
    | null
  >(null);
  const [dialogSubmitting, setDialogSubmitting] = useState(false);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [userMenuTarget, setUserMenuTarget] = useState<{
    readonly id: string;
    readonly name: string;
  } | null>(null);
  const [deptMenuTarget, setDeptMenuTarget] =
    useState<DepartmentTreeItem | null>(null);

  const menuPermsQuery = useQuery({
    queryKey: ["rbac", "menu-permissions"],
    queryFn: fetchMenuPermissionsOverview,
  });

  const rolesQuery = useQuery({
    queryKey: ["rbac", "roles"],
    queryFn: fetchRbacRoles,
  });

  const deptsQuery = useQuery({
    queryKey: ["rbac", "departments"],
    queryFn: fetchRbacDepartments,
  });

  const usersQuery = useQuery({
    queryKey: [
      "rbac",
      "users",
      selectedDeptId,
      includeSubdepts,
      roleFilter,
      authTypeFilter,
      activeFilter,
      keyword,
      page,
      pageSize,
    ],
    queryFn: () =>
      fetchRbacUsers({
        deptId: selectedDeptId || undefined,
        includeSubdepts,
        roleCode: roleFilter || undefined,
        authType: authTypeFilter,
        activeFilter,
        keyword: keyword || undefined,
        page,
        pageSize,
      }),
  });

  const invalidateRbacQueries = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["rbac"] }),
    ]);
  };

  const selectedDept = useMemo(
    () =>
      deptsQuery.data?.items.find((d) => d.id === selectedDeptId) ?? null,
    [deptsQuery.data, selectedDeptId],
  );

  const handleSyncDingTalk = async () => {
    setSyncingDt(true);
    setActionBanner(null);
    try {
      const res = await triggerDingTalkDirectorySync();
      await invalidateRbacQueries();
      setActionBanner({
        tone: "success",
        text: `钉钉通讯录同步完成 (${res.mode})：同步 ${res.departments_upserted} 个部门、${res.users_upserted} 名在职员工，自动停用离职账号 ${res.users_deactivated} 人。`,
      });
    } catch (err) {
      setActionBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "钉钉通讯录同步失败",
      });
    } finally {
      setSyncingDt(false);
    }
  };

  const handleAutoMapDeptRoles = async (onlyUnassigned = true) => {
    setAutoMapping(true);
    setActionBanner(null);
    try {
      const res = await autoMapDepartmentRoles(onlyUnassigned);
      await invalidateRbacQueries();
      setActionBanner({
        tone: "success",
        text: res.message,
      });
    } catch (err) {
      setActionBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "按部门智能初始化角色失败",
      });
    } finally {
      setAutoMapping(false);
    }
  };

  const handleToggleUserStatus = async (item: RbacUserItem) => {
    setTogglingUserId(item.id);
    setActionBanner(null);
    try {
      const res = await updateUserActiveStatus(item.id, !item.is_active);
      await invalidateRbacQueries();
      setActionBanner({ tone: "success", text: res.message });
    } catch (err) {
      setActionBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "切换账号状态失败",
      });
    } finally {
      setTogglingUserId(null);
    }
  };

  const handleDialogConfirm = async (
    roles: readonly string[],
    mode: "replace" | "add",
  ) => {
    if (!dialogTarget) return;
    setDialogSubmitting(true);
    setDialogError(null);
    try {
      if (dialogTarget.kind === "single") {
        const res = await updateSingleUserRoles(dialogTarget.user.id, roles);
        setActionBanner({ tone: "success", text: res.message });
        if (dialogTarget.user.id === currentUser?.id) {
          await refreshSession();
        }
      } else if (dialogTarget.kind === "batch_users") {
        const res = await batchAssignUserRoles({
          userIds: dialogTarget.userIds,
          roles,
          mode,
        });
        setSelectedUserIds([]);
        setActionBanner({ tone: "success", text: res.message });
      } else {
        const res = await batchAssignUserRoles({
          deptId: dialogTarget.dept.id,
          includeSubdepts,
          roles,
          mode,
        });
        setActionBanner({ tone: "success", text: res.message });
      }
      await invalidateRbacQueries();
      setDialogTarget(null);
    } catch (err) {
      setDialogError(err instanceof Error ? err.message : "保存角色权限失败");
    } finally {
      setDialogSubmitting(false);
    }
  };

  const summary = deptsQuery.data?.summary;
  const users = usersQuery.data?.items ?? [];
  const totalUsers = usersQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalUsers / pageSize));

  const allCurrentPageSelected =
    users.length > 0 && users.every((u) => selectedUserIds.includes(u.id));

  const toggleSelectAllPage = () => {
    if (allCurrentPageSelected) {
      const pageIds = new Set(users.map((u) => u.id));
      setSelectedUserIds((prev) => prev.filter((id) => !pageIds.has(id)));
    } else {
      const next = new Set(selectedUserIds);
      for (const u of users) next.add(u.id);
      setSelectedUserIds(Array.from(next));
    }
  };

  const toggleSelectOne = (userId: string) => {
    setSelectedUserIds((prev) =>
      prev.includes(userId)
        ? prev.filter((id) => id !== userId)
        : [...prev, userId],
    );
  };

  if (deptsQuery.isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="size-4" />
        <AlertTitle>无法加载钉钉通讯录与人员权限台账</AlertTitle>
        <AlertDescription className="text-xs">
          {deptsQuery.error instanceof Error
            ? deptsQuery.error.message
            : "请确认当前登录账号具备管理员 (admin / it_admin) 权限"}
        </AlertDescription>
      </Alert>
    );
  }

  return (
    <div className="space-y-4">
      {/* 顶部同步统计卡片与快捷治理动作 */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Card size="sm">
          <CardContent className="flex items-center justify-between pt-3">
            <div>
              <div className="text-xs text-muted-foreground">已同步钉钉部门</div>
              <div className="mt-1 text-2xl font-bold">
                {summary?.active_departments ?? 0}
              </div>
              <div className="mt-0.5 text-[11px] text-muted-foreground">
                累计归档部门 {summary?.total_departments ?? 0} 个
              </div>
            </div>
            <Building2 className="size-8 text-blue-600/70" />
          </CardContent>
        </Card>

        <Card size="sm">
          <CardContent className="flex items-center justify-between pt-3">
            <div>
              <div className="text-xs text-muted-foreground">在职钉钉员工</div>
              <div className="mt-1 text-2xl font-bold text-emerald-700 dark:text-emerald-400">
                {summary?.active_dingtalk_users ?? 0}
              </div>
              <div className="mt-0.5 text-[11px] text-muted-foreground">
                离职/停用 {summary?.inactive_dingtalk_users ?? 0} 人
              </div>
            </div>
            <Users className="size-8 text-emerald-600/70" />
          </CardContent>
        </Card>

        <Card
          size="sm"
          className={
            (summary?.unassigned_dingtalk_users ?? 0) > 0
              ? "border-amber-300 bg-amber-50/40 dark:border-amber-800 dark:bg-amber-950/20"
              : ""
          }
        >
          <CardContent className="flex items-center justify-between pt-3">
            <div>
              <div className="text-xs text-muted-foreground">
                待分配业务角色员工
              </div>
              <div className="mt-1 text-2xl font-bold text-amber-700 dark:text-amber-400">
                {summary?.unassigned_dingtalk_users ?? 0}
              </div>
              <button
                type="button"
                onClick={() => {
                  setRoleFilter(
                    roleFilter === "unassigned" ? "" : "unassigned",
                  );
                  setPage(1);
                }}
                className="mt-0.5 text-[11px] font-medium text-blue-700 underline-offset-2 hover:underline dark:text-blue-400"
              >
                {roleFilter === "unassigned"
                  ? "取消仅看待分配"
                  : "点击筛选待赋权人员"}
              </button>
            </div>
            <UserCog className="size-8 text-amber-600/70" />
          </CardContent>
        </Card>

        <Card size="sm">
          <CardContent className="flex flex-col justify-between gap-2 pt-3">
            <div className="flex items-center justify-between text-xs">
              <span className="text-muted-foreground">
                本地管理员：{summary?.local_admin_users ?? 0} 人
              </span>
              <span className="truncate text-[11px] text-muted-foreground">
                {formatCstTime(summary?.last_synced_at ?? null)}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                size="xs"
                disabled={!canWrite || syncingDt}
                onClick={() => void handleSyncDingTalk()}
                className="flex-1"
              >
                {syncingDt ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="size-3.5" />
                )}
                同步钉钉通讯录
              </Button>
              <Button
                size="xs"
                variant="outline"
                disabled={!canWrite || autoMapping}
                onClick={() => void handleAutoMapDeptRoles(true)}
                title="按钉钉实际部门路径自动为尚未分配业务角色的新员工绑定 12 部门角色（不覆盖已单独修改的人员）"
              >
                {autoMapping ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Sparkles className="size-3.5 text-amber-600" />
                )}
                初始化待分配
              </Button>
              <Button
                size="xs"
                variant="outline"
                disabled={!canWrite || autoMapping}
                onClick={() => void handleAutoMapDeptRoles(false)}
                title="按钉钉实际部门路径（拆开采购/仓储、车间/质检、营销/客服、工程/研发、人事/数字化）全量重新对齐默认部门角色（保留超级管理员 admin）"
              >
                按钉钉部门重对齐
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      {actionBanner && (
        <Alert
          variant={actionBanner.tone === "error" ? "destructive" : "default"}
        >
          {actionBanner.tone === "error" ? (
            <AlertCircle className="size-4" />
          ) : (
            <CheckCircle2 className="size-4 text-emerald-600" />
          )}
          <AlertTitle>
            {actionBanner.tone === "error" ? "操作未完成" : "权限台账已更新"}
          </AlertTitle>
          <AlertDescription className="text-xs">
            {actionBanner.text}
          </AlertDescription>
        </Alert>
      )}

      {/* 左部门树 + 右人员赋权明细 */}
      <div className="grid gap-4 lg:grid-cols-[270px_minmax(0,1fr)]">
        {/* 左侧：同步的钉钉部门树 */}
        <Card size="sm" className="h-fit">
          <CardHeader className="space-y-2 border-b pb-2.5">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-1.5 text-sm">
                <Building2 className="size-4 text-blue-600" />
                钉钉同步部门树
              </CardTitle>
              <label className="flex cursor-pointer items-center gap-1 text-[11px] text-muted-foreground">
                <input
                  type="checkbox"
                  checked={includeSubdepts}
                  onChange={(e) => {
                    setIncludeSubdepts(e.target.checked);
                    setPage(1);
                  }}
                  className="rounded"
                />
                含子部门
              </label>
            </div>
          </CardHeader>
          <CardContent className="max-h-[62vh] space-y-0.5 overflow-y-auto pt-2">
            <button
              type="button"
              onClick={() => {
                setSelectedDeptId("");
                setPage(1);
              }}
              className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                selectedDeptId === ""
                  ? "bg-blue-600 font-semibold text-white"
                  : "hover:bg-muted"
              }`}
            >
              <span>全部人员（钉钉 + 本地）</span>
              <span className="font-mono text-[11px]">
                {(summary?.active_dingtalk_users ?? 0) +
                  (summary?.local_admin_users ?? 0)}
              </span>
            </button>

            {(deptsQuery.data?.items ?? []).length === 0 &&
              !deptsQuery.isLoading && (
                <div className="px-2 py-6 text-center text-xs text-muted-foreground">
                  暂未同步钉钉部门，请点击上方「同步钉钉通讯录」拉取企业组织架构。
                </div>
              )}

            {(deptsQuery.data?.items ?? []).map((dept) => {
              const active = selectedDeptId === dept.id;
              return (
                <button
                  key={dept.id}
                  type="button"
                  onClick={() => {
                    setSelectedDeptId(dept.id);
                    setPage(1);
                  }}
                  style={{ paddingLeft: `${Math.min(dept.depth, 5) * 12 + 10}px` }}
                  className={`flex w-full items-center justify-between gap-1.5 rounded-lg pr-2.5 py-1.5 text-left text-xs transition ${
                    active
                      ? "bg-blue-600 font-semibold text-white"
                      : dept.is_active
                        ? "text-foreground hover:bg-muted"
                        : "text-muted-foreground line-through opacity-60 hover:bg-muted"
                  }`}
                  title={dept.dept_path}
                >
                  <span className="flex min-w-0 items-center gap-1 truncate">
                    <span className="truncate">{dept.name}</span>
                    {dept.has_custom_menus && (
                      <span
                        className={`shrink-0 rounded px-1 py-0.2 text-[9px] font-medium ${
                          active
                            ? "bg-white/20 text-white"
                            : "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300"
                        }`}
                      >
                        定制{dept.custom_menu_count ?? ""}
                      </span>
                    )}
                  </span>
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] ${
                      active
                        ? "bg-blue-500 text-white"
                        : "bg-muted text-muted-foreground"
                    }`}
                  >
                    {includeSubdepts
                      ? dept.total_active_users
                      : dept.direct_active_users}
                  </span>
                </button>
              );
            })}
          </CardContent>
        </Card>

        {/* 右侧：人员列表、搜索筛选与单独/批量赋权 */}
        <Card size="sm">
          <CardHeader className="space-y-3 border-b pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle className="text-sm">
                  {selectedDept
                    ? `部门人员：${selectedDept.dept_path}`
                    : "全员账号与个人角色赋权台账"}
                </CardTitle>
                <Badge variant="outline" data-size="sm">
                  共 {totalUsers} 人
                </Badge>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {canWrite && selectedDept && selectedDept.dingtalk_dept_id !== 1 && (
                  <Button
                    size="xs"
                    variant="outline"
                    className="border-blue-300 bg-blue-50/70 text-blue-800 hover:bg-blue-100 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-200"
                    onClick={() => setDeptMenuTarget(selectedDept)}
                  >
                    <SlidersHorizontal className="size-3.5" />
                    配置「{selectedDept.name}」部门菜单
                  </Button>
                )}
                {canWrite && selectedDept && (
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => {
                      setDialogError(null);
                      setDialogTarget({
                        kind: "batch_dept",
                        dept: selectedDept,
                      });
                    }}
                  >
                    <Building2 className="size-3.5 text-blue-600" />
                    为「{selectedDept.name}」批量赋权
                  </Button>
                )}

                {canWrite && selectedUserIds.length > 0 && (
                  <Button
                    size="xs"
                    onClick={() => {
                      setDialogError(null);
                      setDialogTarget({
                        kind: "batch_users",
                        userIds: selectedUserIds,
                      });
                    }}
                  >
                    <UserCog className="size-3.5" />
                    批量赋权已选 ({selectedUserIds.length} 人)
                  </Button>
                )}
              </div>
            </div>

            {/* 筛选栏 */}
            <div className="flex flex-wrap items-center gap-2">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setKeyword(keywordInput);
                  setPage(1);
                }}
                className="flex min-w-[220px] flex-1 items-center gap-1.5"
              >
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={keywordInput}
                    onChange={(e) => setKeywordInput(e.target.value)}
                    placeholder="搜姓名 / 工号 / 手机号 / 职位 / 账号..."
                    className="h-8 pl-8 text-xs"
                  />
                </div>
                <Button type="submit" size="xs" variant="outline" className="h-8">
                  查询
                </Button>
                {keyword && (
                  <Button
                    type="button"
                    size="xs"
                    variant="ghost"
                    className="h-8"
                    onClick={() => {
                      setKeywordInput("");
                      setKeyword("");
                      setPage(1);
                    }}
                  >
                    重置
                  </Button>
                )}
              </form>

              <select
                value={roleFilter}
                onChange={(e) => {
                  setRoleFilter(e.target.value);
                  setPage(1);
                }}
                aria-label="按角色筛选"
                className="h-8 rounded-lg border bg-background px-2 text-xs"
              >
                <option value="">全部角色</option>
                <option value="unassigned">⚠️ 待分配业务角色 (仅 member)</option>
                {(rolesQuery.data?.items ?? []).map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.name} ({r.user_count})
                  </option>
                ))}
              </select>

              <select
                value={authTypeFilter}
                onChange={(e) => {
                  setAuthTypeFilter(
                    e.target.value as "all" | "dingtalk" | "local",
                  );
                  setPage(1);
                }}
                aria-label="按账号来源筛选"
                className="h-8 rounded-lg border bg-background px-2 text-xs"
              >
                <option value="all">全部来源</option>
                <option value="dingtalk">钉钉员工</option>
                <option value="local">本地管理员</option>
              </select>

              <select
                value={activeFilter}
                onChange={(e) => {
                  setActiveFilter(
                    e.target.value as "active" | "inactive" | "all",
                  );
                  setPage(1);
                }}
                aria-label="按在职状态筛选"
                className="h-8 rounded-lg border bg-background px-2 text-xs"
              >
                <option value="active">在职 / 启用</option>
                <option value="inactive">离职 / 已停用</option>
                <option value="all">全部状态</option>
              </select>
            </div>
          </CardHeader>

          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b bg-muted/40 text-muted-foreground">
                    {canWrite && (
                      <th className="w-9 px-3 py-2.5">
                        <input
                          type="checkbox"
                          checked={allCurrentPageSelected}
                          onChange={toggleSelectAllPage}
                          aria-label="全选本页人员"
                          className="rounded"
                        />
                      </th>
                    )}
                    <th className="px-3 py-2.5">姓名 / 工号 / 账号</th>
                    <th className="px-2.5 py-2.5">来源</th>
                    <th className="px-2.5 py-2.5">钉钉部门路径 / 职位</th>
                    <th className="px-2.5 py-2.5">已分配角色（支持一人多角色）</th>
                    <th className="px-2.5 py-2.5">状态</th>
                    <th className="px-3 py-2.5 text-right">单独赋权与管控</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {usersQuery.isLoading && (
                    <tr>
                      <td
                        colSpan={canWrite ? 7 : 6}
                        className="px-4 py-10 text-center text-muted-foreground"
                      >
                        <Loader2 className="mx-auto mb-2 size-5 animate-spin text-primary" />
                        正在加载人员与权限数据...
                      </td>
                    </tr>
                  )}

                  {!usersQuery.isLoading && users.length === 0 && (
                    <tr>
                      <td
                        colSpan={canWrite ? 7 : 6}
                        className="px-4 py-10 text-center text-muted-foreground"
                      >
                        未找到符合当前筛选条件的人员记录。若刚配置好钉钉凭证，请点击上方
                        <strong>「同步钉钉通讯录」</strong>拉取全员数据。
                      </td>
                    </tr>
                  )}

                  {users.map((u) => {
                    const isSelf = u.id === currentUser?.id;
                    const checked = selectedUserIds.includes(u.id);
                    const onlyMember =
                      u.roles.length === 1 && u.roles[0] === "member";

                    return (
                      <tr
                        key={u.id}
                        className={
                          u.is_active
                            ? "hover:bg-muted/20"
                            : "bg-muted/25 text-muted-foreground"
                        }
                      >
                        {canWrite && (
                          <td className="px-3 py-2.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleSelectOne(u.id)}
                              aria-label={`选择 ${u.name}`}
                              className="rounded"
                            />
                          </td>
                        )}
                        <td className="px-3 py-2.5">
                          <div className="flex items-center gap-1.5 font-semibold text-foreground">
                            <span>{u.name}</span>
                            {u.job_number && (
                              <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] font-normal text-muted-foreground">
                                {u.job_number}
                              </span>
                            )}
                            {isSelf && (
                              <Badge variant="outline" data-size="sm">
                                当前登录
                              </Badge>
                            )}
                          </div>
                          <div className="mt-0.5 font-mono text-[10.5px] text-muted-foreground">
                            {u.auth_type === "local"
                              ? `账号: ${u.username ?? "-"}`
                              : [
                                  u.mobile_masked,
                                  u.dingtalk_userid
                                    ? `dt:${u.dingtalk_userid}`
                                    : null,
                                ]
                                  .filter(Boolean)
                                  .join(" · ") || "已绑定 unionId"}
                          </div>
                        </td>

                        <td className="whitespace-nowrap px-2.5 py-2.5">
                          {u.auth_type === "local" ? (
                            <Badge variant="secondary" data-size="sm">
                              本地运维
                            </Badge>
                          ) : (
                            <Badge
                              variant="outline"
                              data-size="sm"
                              className="border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300"
                            >
                              钉钉
                            </Badge>
                          )}
                        </td>

                        <td className="px-2.5 py-2.5">
                          <div className="font-medium text-foreground">
                            {u.dept_path || u.dept_name || (
                              <span className="text-muted-foreground">
                                {u.auth_type === "local"
                                  ? "系统本地直登通道"
                                  : "未归属部门"}
                              </span>
                            )}
                          </div>
                          {u.title && (
                            <div className="mt-0.5 text-[11px] text-muted-foreground">
                              {u.title}
                            </div>
                          )}
                        </td>

                        <td className="px-2.5 py-2.5">
                          {onlyMember ? (
                            <span className="inline-flex items-center rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
                              待分配业务角色 (member)
                            </span>
                          ) : (
                            <div className="flex flex-wrap items-center gap-1">
                              {u.roles.map((rc) => (
                                <Badge
                                  key={rc}
                                  variant={
                                    rc === "admin" ? "default" : "secondary"
                                  }
                                  data-size="sm"
                                >
                                  {ROLE_SHORT_LABELS[rc] ?? rc}
                                </Badge>
                              ))}
                              {u.has_menu_override && (
                                <Badge
                                  variant="outline"
                                  data-size="sm"
                                  className="border-emerald-400 bg-emerald-50 text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300"
                                >
                                  菜单特批
                                  {u.grant_menu_count
                                    ? ` +${u.grant_menu_count}`
                                    : ""}
                                  {u.revoke_menu_count
                                    ? ` -${u.revoke_menu_count}`
                                    : ""}
                                </Badge>
                              )}
                            </div>
                          )}
                        </td>

                        <td className="whitespace-nowrap px-2.5 py-2.5">
                          {u.is_active ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                              <span className="size-1.5 rounded-full bg-emerald-500" />
                              在职启用
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[11px] text-rose-600 dark:text-rose-400">
                              <span className="size-1.5 rounded-full bg-rose-500" />
                              已停用
                            </span>
                          )}
                        </td>

                        <td className="whitespace-nowrap px-3 py-2.5 text-right">
                          {canWrite ? (
                            <div className="inline-flex items-center gap-1">
                              {!u.is_admin && (
                                <Button
                                  size="xs"
                                  variant="outline"
                                  className={
                                    u.has_menu_override
                                      ? "border-emerald-400 bg-emerald-50/70 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-300"
                                      : ""
                                  }
                                  onClick={() =>
                                    setUserMenuTarget({
                                      id: u.id,
                                      name: u.name,
                                    })
                                  }
                                  title="针对该员工单独勾选扩展菜单或屏蔽某项部门默认菜单（不影响同部门其他人员）"
                                >
                                  <SlidersHorizontal className="size-3.5 text-emerald-600" />
                                  菜单特批
                                </Button>
                              )}
                              <Button
                                size="xs"
                                variant="outline"
                                onClick={() => {
                                  setDialogError(null);
                                  setDialogTarget({ kind: "single", user: u });
                                }}
                              >
                                <UserCog className="size-3.5 text-blue-600" />
                                角色
                              </Button>

                              <Button
                                size="xs"
                                variant="ghost"
                                disabled={isSelf || togglingUserId === u.id}
                                onClick={() => void handleToggleUserStatus(u)}
                                title={
                                  isSelf
                                    ? "不能停用当前登录管理员自身"
                                    : u.is_active
                                      ? "手动停用该账号登录权限"
                                      : "重新启用该账号登录权限"
                                }
                              >
                                {togglingUserId === u.id ? (
                                  <Loader2 className="size-3.5 animate-spin" />
                                ) : u.is_active ? (
                                  <>
                                    <UserX className="size-3.5 text-rose-600" />
                                    停用
                                  </>
                                ) : (
                                  <>
                                    <UserCheck className="size-3.5 text-emerald-600" />
                                    启用
                                  </>
                                )}
                              </Button>
                            </div>
                          ) : (
                            <span className="text-[11px] text-muted-foreground">
                              只读查看
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* 分页条 */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-2.5 text-xs text-muted-foreground">
              <span>
                第 {page} / {totalPages} 页 · 共 {totalUsers} 条人员记录
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  size="xs"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="size-3.5" />
                  上一页
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  下一页
                  <ChevronRight className="size-3.5" />
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* 单人 / 批量角色赋权弹窗 */}
      <RoleAssignDialog
        open={dialogTarget !== null}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) setDialogTarget(null);
        }}
        title={
          dialogTarget?.kind === "single"
            ? `单独为「${dialogTarget.user.name}」配置角色权限`
            : dialogTarget?.kind === "batch_dept"
              ? `为部门「${dialogTarget.dept.name}」批量赋权`
              : `为已勾选的 ${dialogTarget?.kind === "batch_users" ? dialogTarget.userIds.length : 0} 名人员批量赋权`
        }
        subtitle={
          dialogTarget?.kind === "single"
            ? `所属部门：${dialogTarget.user.dept_path ?? "系统本地直登"} · 职位：${dialogTarget.user.title ?? "—"}。可勾选 1 个或多个角色进行跨岗位组合授权。`
            : dialogTarget?.kind === "batch_dept"
              ? `目标范围：${dialogTarget.dept.dept_path}${includeSubdepts ? "（含所有下级子部门在职人员）" : "（仅直属在职人员）"}`
              : "批量赋予相同角色后，您仍可随时针对个别特殊岗位人员点击「单独赋权」做个性化增减。"
        }
        roleCatalog={rolesQuery.data?.items ?? []}
        initialRoles={
          dialogTarget?.kind === "single"
            ? dialogTarget.user.roles
            : dialogTarget?.kind === "batch_dept" &&
                dialogTarget.dept.inferred_role_code
              ? [dialogTarget.dept.inferred_role_code]
              : ["member"]
        }
        isBatch={dialogTarget?.kind !== "single"}
        isSelf={
          dialogTarget?.kind === "single" &&
          dialogTarget.user.id === currentUser?.id
        }
        submitting={dialogSubmitting}
        error={dialogError}
        onConfirm={(roles, mode) => void handleDialogConfirm(roles, mode)}
      />

      {/* 个人菜单特批弹窗 */}
      <UserMenuOverrideDialog
        open={userMenuTarget !== null}
        userId={userMenuTarget?.id ?? null}
        userName={userMenuTarget?.name ?? ""}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) setUserMenuTarget(null);
        }}
        onSaved={(msg) => {
          setActionBanner({ tone: "success", text: msg });
          void invalidateRbacQueries();
          if (userMenuTarget?.id === currentUser?.id) {
            void refreshSession();
          }
        }}
      />

      {/* 指定钉钉部门专属菜单弹窗 */}
      <DeptMenuConfigDialog
        open={deptMenuTarget !== null}
        dept={deptMenuTarget}
        initialMenuIds={
          deptMenuTarget
            ? (menuPermsQuery.data?.dept_overrides.find(
                (o) => o.dept_id === deptMenuTarget.id,
              )?.menu_ids ??
              (deptMenuTarget.inferred_role_code
                ? menuPermsQuery.data?.role_menus[
                    deptMenuTarget.inferred_role_code
                  ]
                : undefined) ?? ["role_home"])
            : ["role_home"]
        }
        onOpenChange={(nextOpen) => {
          if (!nextOpen) setDeptMenuTarget(null);
        }}
        onSaved={(msg) => {
          setActionBanner({ tone: "success", text: msg });
          void invalidateRbacQueries();
        }}
      />
    </div>
  );
}
