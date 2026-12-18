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
  it_admin: "数字化 / IT",
  exec: "董事办 / 总经办",
  purchase: "采购与控本",
  finance: "财务与风控",
  sales: "营销 / 外贸 / 客服",
  project: "项目 / 现场工程",
  mfg_qa: "生产 / QA+QC",
  rd_eng: "工程技术 / 研发",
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
