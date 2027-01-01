from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RoleDefinitionItem(BaseModel):
    code: str = Field(description="角色编码（存入 sys_user_roles.role_code）")
    name: str = Field(description="角色中文名称")
    category: Literal["system", "business", "dms"] = Field(description="系统管理角色、业务域角色或文控角色")
    sensitive_price_access: bool = Field(
        default=False,
        description="是否默认具备采购毛利与敏感底价模块可见权",
    )
    description: str = Field(description="关联业务域与权限范围说明")
    user_count: int = Field(default=0, description="当前已分配该角色的在职人数")


class RoleCatalogResponse(BaseModel):
    items: list[RoleDefinitionItem]


class RbacSummaryStats(BaseModel):
    total_departments: int
    active_departments: int
    total_dingtalk_users: int
    active_dingtalk_users: int
    inactive_dingtalk_users: int
    local_admin_users: int
    unassigned_dingtalk_users: int = Field(
        default=0,
        description="仅拥有默认 member 角色、尚未分配具体业务域角色的在职钉钉员工数",
    )
    last_synced_at: str | None = None


class DepartmentTreeItem(BaseModel):
    id: str
    dingtalk_dept_id: int
    parent_id: str | None = None
    name: str
    dept_path: str
    depth: int = 0
    is_active: bool = True
    direct_active_users: int = 0
    total_active_users: int = 0
    inferred_role_code: str | None = Field(
        default=None,
        description="按部门路径智能推荐的默认业务角色编码",
    )
    has_custom_menus: bool = Field(
        default=False,
        description="该钉钉部门是否已单独保存自定义可见菜单",
    )
    custom_menu_count: int | None = Field(
        default=None,
        description="该钉钉部门单独配置的可见菜单项数",
    )
    synced_at: str | None = None


class RbacDepartmentsResponse(BaseModel):
    summary: RbacSummaryStats
    items: list[DepartmentTreeItem]


class RbacUserItem(BaseModel):
    id: str
    auth_type: Literal["dingtalk", "local"]
    username: str | None = None
    union_id: str | None = None
    dingtalk_userid: str | None = None
    name: str
    job_number: str | None = None
    mobile_masked: str | None = None
    primary_dept_id: str | None = None
    dept_name: str | None = None
    dept_path: str | None = None
    title: str | None = None
    is_active: bool
    roles: list[str] = Field(default_factory=list)
    inferred_role_code: str | None = None
    has_menu_override: bool = False
    grant_menu_count: int = 0
    revoke_menu_count: int = 0
    is_admin: bool = False
    last_login_at: str | None = None
    synced_at: str | None = None


class RbacUserListResponse(BaseModel):
    items: list[RbacUserItem]
    total: int
    page: int
    page_size: int


class UpdateUserRolesRequest(BaseModel):
    roles: list[str] = Field(
        ...,
        min_length=1,
        max_length=16,
        description="赋予该人员的角色编码集合（至少保留 1 个角色）",
    )


class UpdateUserRolesResponse(BaseModel):
    user_id: str
    roles: list[str]
    is_admin: bool
    message: str


class BatchAssignRolesRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_ids: list[str] = Field(
        default_factory=list,
        alias="userIds",
        description="指定人员 ID 列表（与 dept_id 二选一或同时组合）",
    )
    dept_id: str | None = Field(
        default=None,
        alias="deptId",
        description="按部门批量赋权的目标部门 ID",
    )
    include_subdepts: bool = Field(
        default=True,
        alias="includeSubdepts",
        description="按部门赋权时是否包含所有下级子部门在职人员",
    )
    roles: list[str] = Field(
        ...,
        min_length=1,
        max_length=16,
        description="要赋予的角色编码集合",
    )
    mode: Literal["add", "replace"] = Field(
        default="replace",
        description="add=在原有角色基础上追加；replace=替换为当前所选角色集合（保留原 admin 防误摘除）",
    )


class BatchAssignRolesResponse(BaseModel):
    affected_users: int
    roles: list[str]
    mode: Literal["add", "replace"]
    message: str


class AutoMapDeptRolesRequest(BaseModel):
    only_unassigned: bool = Field(
        default=True,
        alias="onlyUnassigned",
        description="true=仅对当前只有 member 默认角色的员工赋权（不覆盖手工单独赋权）；false=按部门重新对齐非管理员业务角色",
    )
    model_config = ConfigDict(populate_by_name=True)


class AutoMapDeptRolesResponse(BaseModel):
    mapped_users: int
    skipped_users: int
    message: str


class UpdateUserStatusRequest(BaseModel):
    is_active: bool = Field(..., alias="isActive", description="是否启用该账号登录权限")
    model_config = ConfigDict(populate_by_name=True)


class UpdateUserStatusResponse(BaseModel):
    user_id: str
    is_active: bool
    message: str


class DeptMenuOverrideItem(BaseModel):
    dept_id: str
    dept_name: str
    dept_path: str
    menu_ids: list[str] = Field(default_factory=list)
    updated_by: str | None = None
    updated_at: str | None = None


class MenuPermissionsOverviewResponse(BaseModel):
    role_menus: dict[str, list[str]]
    default_role_menus: dict[str, list[str]]
    customized_roles: list[str] = Field(default_factory=list)
    dept_overrides: list[DeptMenuOverrideItem] = Field(default_factory=list)


class UpdateScopeMenuPermissionsRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    menu_ids: list[str] = Field(
        default_factory=list,
        alias="menuIds",
        description="允许可见的菜单 ID 列表（系统自动保底保留 role_home 首页）",
    )


class UpdateScopeMenuPermissionsResponse(BaseModel):
    scope_key: str
    menu_ids: list[str] = Field(default_factory=list)
    is_customized: bool
    message: str


class UserMenuOverrideDetailResponse(BaseModel):
    user_id: str
    user_name: str
    dept_name: str | None = None
    dept_path: str | None = None
    roles: list[str] = Field(default_factory=list)
    effective_role_codes: list[str] = Field(default_factory=list)
    base_menu_ids: list[str] = Field(default_factory=list)
    grant_menu_ids: list[str] = Field(default_factory=list)
    revoke_menu_ids: list[str] = Field(default_factory=list)
    effective_menu_ids: list[str] = Field(default_factory=list)
    remark: str = ""
    updated_at: str | None = None


class UpdateUserMenuOverrideRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    grant_menu_ids: list[str] = Field(
        default_factory=list,
        alias="grantMenuIds",
        description="针对该员工单独额外开放的菜单 ID 列表",
    )
    revoke_menu_ids: list[str] = Field(
        default_factory=list,
        alias="revokeMenuIds",
        description="针对该员工从部门默认菜单中单独屏蔽的菜单 ID 列表",
    )
    remark: str = Field(default="", max_length=500, description="特批备注说明")
