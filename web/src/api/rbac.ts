import { authFetch } from "../lib/auth-http";

export interface RoleDefinitionItem {
  readonly code: string;
  readonly name: string;
  readonly category: "system" | "business";
  readonly sensitive_price_access: boolean;
  readonly description: string;
  readonly user_count: number;
}

export interface RoleCatalogResponse {
  readonly items: readonly RoleDefinitionItem[];
}

export interface RbacSummaryStats {
  readonly total_departments: number;
  readonly active_departments: number;
  readonly total_dingtalk_users: number;
  readonly active_dingtalk_users: number;
  readonly inactive_dingtalk_users: number;
  readonly local_admin_users: number;
  readonly unassigned_dingtalk_users: number;
  readonly last_synced_at: string | null;
}

export interface DepartmentTreeItem {
  readonly id: string;
  readonly dingtalk_dept_id: number;
  readonly parent_id: string | null;
  readonly name: string;
  readonly dept_path: string;
  readonly depth: number;
  readonly is_active: boolean;
  readonly direct_active_users: number;
  readonly total_active_users: number;
  readonly inferred_role_code: string | null;
  readonly has_custom_menus?: boolean;
  readonly custom_menu_count?: number | null;
  readonly synced_at: string | null;
}

export interface RbacDepartmentsResponse {
  readonly summary: RbacSummaryStats;
  readonly items: readonly DepartmentTreeItem[];
}

export interface RbacUserItem {
  readonly id: string;
  readonly auth_type: "dingtalk" | "local";
  readonly username: string | null;
  readonly union_id: string | null;
  readonly dingtalk_userid: string | null;
  readonly name: string;
  readonly job_number: string | null;
  readonly mobile_masked: string | null;
  readonly primary_dept_id: string | null;
  readonly dept_name: string | null;
  readonly dept_path: string | null;
  readonly title: string | null;
  readonly is_active: boolean;
  readonly roles: readonly string[];
  readonly inferred_role_code?: string | null;
  readonly has_menu_override?: boolean;
  readonly grant_menu_count?: number;
  readonly revoke_menu_count?: number;
  readonly is_admin: boolean;
  readonly last_login_at: string | null;
  readonly synced_at: string | null;
}

export interface RbacUserListResponse {
  readonly items: readonly RbacUserItem[];
  readonly total: number;
  readonly page: number;
  readonly page_size: number;
}

export interface RbacUserQueryParams {
  readonly deptId?: string;
  readonly includeSubdepts?: boolean;
  readonly roleCode?: string;
  readonly authType?: "all" | "dingtalk" | "local";
  readonly activeFilter?: "active" | "inactive" | "all";
  readonly keyword?: string;
  readonly page?: number;
  readonly pageSize?: number;
}

export interface UpdateUserRolesResponse {
  readonly user_id: string;
  readonly roles: readonly string[];
  readonly is_admin: boolean;
  readonly message: string;
}

export interface BatchAssignRolesRequest {
  readonly userIds?: readonly string[];
  readonly deptId?: string | null;
  readonly includeSubdepts?: boolean;
  readonly roles: readonly string[];
  readonly mode: "add" | "replace";
}

export interface BatchAssignRolesResponse {
  readonly affected_users: number;
  readonly roles: readonly string[];
  readonly mode: "add" | "replace";
  readonly message: string;
}

export interface AutoMapDeptRolesResponse {
  readonly mapped_users: number;
  readonly skipped_users: number;
  readonly message: string;
}

export interface UpdateUserStatusResponse {
  readonly user_id: string;
  readonly is_active: boolean;
  readonly message: string;
}

export const ROLE_SHORT_LABELS: Readonly<Record<string, string>> = {
  admin: "超级管理员",
  it_admin: "数字化部",
  exec: "董事办 / 总经办",
  sales: "营销部 / 外贸部",
  cs: "客服部",
  project: "项目部 / 现场项目部",
  eng_tech: "工程技术中心",
  rd_center: "研发中心",
  purchase: "采购部",
  warehouse: "仓储组",
  mfg: "生产车间",
  qa: "质量管理部",
  finance: "财务部",
  hr_admin: "行政人事部",
  rd_eng: "工程技术中心",
  mfg_qa: "生产 / 质量",
  member: "待分配(基础)",
};

async function readErrorDetail(
  res: Response,
  fallback: string,
): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore
  }
  return `${fallback} (${res.status})`;
}

export async function fetchRbacRoles(): Promise<RoleCatalogResponse> {
  const res = await authFetch("/api/auth/rbac/roles", {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取角色字典失败"));
  }
  return (await res.json()) as RoleCatalogResponse;
}

export async function fetchRbacDepartments(): Promise<RbacDepartmentsResponse> {
  const res = await authFetch("/api/auth/rbac/departments", {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取钉钉部门树失败"));
  }
  return (await res.json()) as RbacDepartmentsResponse;
}

export async function fetchRbacUsers(
  params: RbacUserQueryParams,
): Promise<RbacUserListResponse> {
  const sp = new URLSearchParams();
  if (params.deptId) sp.set("deptId", params.deptId);
  if (params.includeSubdepts !== undefined) {
    sp.set("includeSubdepts", String(params.includeSubdepts));
  }
  if (params.roleCode) sp.set("roleCode", params.roleCode);
  if (params.authType) sp.set("authType", params.authType);
  if (params.activeFilter) sp.set("activeFilter", params.activeFilter);
  if (params.keyword?.trim()) sp.set("keyword", params.keyword.trim());
  sp.set("page", String(params.page ?? 1));
  sp.set("pageSize", String(params.pageSize ?? 20));

  const res = await authFetch(`/api/auth/rbac/users?${sp.toString()}`, {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取人员列表失败"));
  }
  return (await res.json()) as RbacUserListResponse;
}

export async function updateSingleUserRoles(
  userId: string,
  roles: readonly string[],
): Promise<UpdateUserRolesResponse> {
  const res = await authFetch(
    `/api/auth/rbac/users/${encodeURIComponent(userId)}/roles`,
    {
      method: "PUT",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ roles }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "更新人员角色失败"));
  }
  return (await res.json()) as UpdateUserRolesResponse;
}

export async function batchAssignUserRoles(
  payload: BatchAssignRolesRequest,
): Promise<BatchAssignRolesResponse> {
  const res = await authFetch("/api/auth/rbac/users/batch-roles", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "批量赋权失败"));
  }
  return (await res.json()) as BatchAssignRolesResponse;
}

export async function autoMapDepartmentRoles(
  onlyUnassigned = true,
): Promise<AutoMapDeptRolesResponse> {
  const res = await authFetch("/api/auth/rbac/auto-map-dept-roles", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ onlyUnassigned }),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "按部门自动映射角色失败"));
  }
  return (await res.json()) as AutoMapDeptRolesResponse;
}

export async function updateUserActiveStatus(
  userId: string,
  isActive: boolean,
): Promise<UpdateUserStatusResponse> {
  const res = await authFetch(
    `/api/auth/rbac/users/${encodeURIComponent(userId)}/status`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ isActive }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "更新账号状态失败"));
  }
  return (await res.json()) as UpdateUserStatusResponse;
}

export interface DeptMenuOverrideItem {
  readonly dept_id: string;
  readonly dept_name: string;
  readonly dept_path: string;
  readonly menu_ids: readonly string[];
  readonly updated_by: string | null;
  readonly updated_at: string | null;
}

export interface MenuPermissionsOverviewResponse {
  readonly role_menus: Readonly<Record<string, readonly string[]>>;
  readonly default_role_menus: Readonly<Record<string, readonly string[]>>;
  readonly customized_roles: readonly string[];
  readonly dept_overrides: readonly DeptMenuOverrideItem[];
}

export interface UpdateScopeMenuPermissionsResponse {
  readonly scope_key: string;
  readonly menu_ids: readonly string[];
  readonly is_customized: boolean;
  readonly message: string;
}

export interface UserMenuOverrideDetailResponse {
  readonly user_id: string;
  readonly user_name: string;
  readonly dept_name: string | null;
  readonly dept_path: string | null;
  readonly roles: readonly string[];
  readonly effective_role_codes: readonly string[];
  readonly base_menu_ids: readonly string[];
  readonly grant_menu_ids: readonly string[];
  readonly revoke_menu_ids: readonly string[];
  readonly effective_menu_ids: readonly string[];
  readonly remark: string;
  readonly updated_at: string | null;
}

export async function fetchMenuPermissionsOverview(): Promise<MenuPermissionsOverviewResponse> {
  const res = await authFetch("/api/auth/rbac/menu-permissions", {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取部门菜单权限配置失败"));
  }
  return (await res.json()) as MenuPermissionsOverviewResponse;
}

export async function saveRoleMenuPermissions(
  roleCode: string,
  menuIds: readonly string[],
): Promise<UpdateScopeMenuPermissionsResponse> {
  const res = await authFetch(
    `/api/auth/rbac/menu-permissions/roles/${encodeURIComponent(roleCode)}`,
    {
      method: "PUT",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ menuIds }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "保存部门默认菜单失败"));
  }
  return (await res.json()) as UpdateScopeMenuPermissionsResponse;
}

export async function resetRoleMenuPermissions(
  roleCode: string,
): Promise<UpdateScopeMenuPermissionsResponse> {
  const res = await authFetch(
    `/api/auth/rbac/menu-permissions/roles/${encodeURIComponent(roleCode)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "恢复极简默认菜单失败"));
  }
  return (await res.json()) as UpdateScopeMenuPermissionsResponse;
}

export async function saveDeptMenuPermissions(
  deptId: string,
  menuIds: readonly string[],
): Promise<UpdateScopeMenuPermissionsResponse> {
  const res = await authFetch(
    `/api/auth/rbac/menu-permissions/departments/${encodeURIComponent(deptId)}`,
    {
      method: "PUT",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ menuIds }),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "保存钉钉部门专属菜单失败"));
  }
  return (await res.json()) as UpdateScopeMenuPermissionsResponse;
}

export async function resetDeptMenuPermissions(
  deptId: string,
): Promise<UpdateScopeMenuPermissionsResponse> {
  const res = await authFetch(
    `/api/auth/rbac/menu-permissions/departments/${encodeURIComponent(deptId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "恢复部门继承菜单失败"));
  }
  return (await res.json()) as UpdateScopeMenuPermissionsResponse;
}

export async function fetchUserMenuOverride(
  userId: string,
): Promise<UserMenuOverrideDetailResponse> {
  const res = await authFetch(
    `/api/auth/rbac/users/${encodeURIComponent(userId)}/menu-override`,
    {
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取个人菜单特批详情失败"));
  }
  return (await res.json()) as UserMenuOverrideDetailResponse;
}

export async function saveUserMenuOverride(
  userId: string,
  payload: {
    readonly grantMenuIds: readonly string[];
    readonly revokeMenuIds: readonly string[];
    readonly remark?: string;
  },
): Promise<UserMenuOverrideDetailResponse> {
  const res = await authFetch(
    `/api/auth/rbac/users/${encodeURIComponent(userId)}/menu-override`,
    {
      method: "PUT",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "保存个人菜单特批失败"));
  }
  return (await res.json()) as UserMenuOverrideDetailResponse;
}

export async function resetUserMenuOverride(
  userId: string,
): Promise<UserMenuOverrideDetailResponse> {
  const res = await authFetch(
    `/api/auth/rbac/users/${encodeURIComponent(userId)}/menu-override`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "清除个人菜单特批失败"));
  }
  return (await res.json()) as UserMenuOverrideDetailResponse;
}
