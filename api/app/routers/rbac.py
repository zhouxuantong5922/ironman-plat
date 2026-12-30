from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.db.database import get_main_db
from app.schemas.rbac import (
    AutoMapDeptRolesRequest,
    AutoMapDeptRolesResponse,
    BatchAssignRolesRequest,
    BatchAssignRolesResponse,
    DepartmentTreeItem,
    MenuPermissionsOverviewResponse,
    RbacDepartmentsResponse,
    RbacSummaryStats,
    RbacUserItem,
    RbacUserListResponse,
    RoleCatalogResponse,
    RoleDefinitionItem,
    UpdateScopeMenuPermissionsRequest,
    UpdateScopeMenuPermissionsResponse,
    UpdateUserMenuOverrideRequest,
    UpdateUserRolesRequest,
    UpdateUserRolesResponse,
    UpdateUserStatusRequest,
    UpdateUserStatusResponse,
    UserMenuOverrideDetailResponse,
)
from app.services.rbac_menu_service import (
    ALLOWED_ROLE_CODES,
    CANONICAL_ROLE_CODES,
    ROLE_DEFINITIONS,
    ROLE_SORT_ORDER,
    _parse_json_str_list,
    get_menu_permissions_overview,
    get_user_menu_override_detail,
    infer_role_from_dept_and_title,
    normalize_role_code,
    reset_dept_menu_permissions,
    reset_role_menu_permissions,
    reset_user_menu_override,
    upsert_dept_menu_permissions,
    upsert_role_menu_permissions,
    upsert_user_menu_override,
)

router = APIRouter(prefix="/api/auth/rbac", tags=["auth-rbac"])


def _validate_and_normalize_roles(raw_roles: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for r in raw_roles:
        raw_code = str(r).strip().lower()
        if not raw_code:
            continue
        if raw_code not in ALLOWED_ROLE_CODES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的角色编码 '{raw_code}'，可选值：{', '.join(sorted(CANONICAL_ROLE_CODES))}",
            )
        code = normalize_role_code(raw_code)
        if code not in seen:
            seen.add(code)
            cleaned.append(code)
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="至少需要保留 1 个有效角色",
        )
    cleaned.sort(key=lambda c: ROLE_SORT_ORDER.get(c, 999))
    return cleaned


def _mask_mobile(mobile: str | None) -> str | None:
    if not mobile:
        return None
    m = mobile.strip()
    if len(m) >= 7:
        return f"{m[:3]}****{m[-4:]}"
    return m


@router.get(
    "/roles",
    response_model=RoleCatalogResponse,
    summary="获取平台标准角色字典与各角色当前在职人数",
)
async def list_rbac_roles(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> RoleCatalogResponse:
    rows = (
        await db.execute(
            text(
                """
                SELECT ur.role_code, COUNT(DISTINCT ur.user_id) AS cnt
                FROM sys_user_roles ur
                JOIN sys_users u ON u.id = ur.user_id
                WHERE u.is_active = true
                GROUP BY ur.role_code
                """
            )
        )
    ).mappings().all()
    counts = {str(r["role_code"]): int(r["cnt"] or 0) for r in rows}

    items = [
        RoleDefinitionItem(
            code=defn["code"],
            name=defn["name"],
            category=defn["category"],
            sensitive_price_access=defn["sensitive_price_access"],
            description=defn["description"],
            user_count=counts.get(defn["code"], 0),
        )
        for defn in ROLE_DEFINITIONS
    ]
    return RoleCatalogResponse(items=items)


@router.get(
    "/departments",
    response_model=RbacDepartmentsResponse,
    summary="获取已同步的钉钉部门树、各部门在职人数统计与推荐角色映射",
)
async def list_rbac_departments(
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> RbacDepartmentsResponse:
    dept_rows = (
        await db.execute(
            text(
                """
                SELECT d.id,
                       d.dingtalk_dept_id,
                       d.parent_id,
                       d.name,
                       d.dept_path,
                       d.is_active,
                       d.synced_at,
                       COUNT(u.id) FILTER (WHERE u.is_active = true) AS direct_active_users
                FROM sys_departments d
                LEFT JOIN sys_users u ON u.primary_dept_id = d.id AND u.auth_type = 'dingtalk'
                GROUP BY d.id, d.dingtalk_dept_id, d.parent_id, d.name, d.dept_path, d.is_active, d.synced_at
                ORDER BY d.dept_path ASC, d.dingtalk_dept_id ASC
                """
            )
        )
    ).mappings().all()

    stat_row = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) FILTER (WHERE auth_type = 'dingtalk') AS total_dt,
                    COUNT(*) FILTER (WHERE auth_type = 'dingtalk' AND is_active = true) AS active_dt,
                    COUNT(*) FILTER (WHERE auth_type = 'dingtalk' AND is_active = false) AS inactive_dt,
                    COUNT(*) FILTER (WHERE auth_type = 'local' AND is_active = true) AS local_admins,
                    MAX(synced_at) FILTER (WHERE auth_type = 'dingtalk') AS max_user_sync
                FROM sys_users
                """
            )
        )
    ).mappings().one()

    unassigned_cnt = (
        await db.execute(
            text(
                """
                SELECT COUNT(*)
                FROM sys_users u
                WHERE u.auth_type = 'dingtalk'
                  AND u.is_active = true
                  AND NOT EXISTS (
                      SELECT 1
                      FROM sys_user_roles ur
                      WHERE ur.user_id = u.id
                        AND ur.role_code <> 'member'
                  )
                """
            )
        )
    ).scalar_one()

    # 计算包含子部门的累计在职人数（基于 dept_path 前缀）+ 钉钉部门专属菜单状态
    dept_cfg_rows = (
        await db.execute(
            text(
                """
                SELECT scope_key, menu_ids
                FROM sys_dept_menu_configs
                WHERE scope_type = 'dept'
                """
            )
        )
    ).mappings().all()
    dept_cfg_map = {
        str(r["scope_key"]).split("dept:", 1)[1]: len(_parse_json_str_list(r["menu_ids"]))
        for r in dept_cfg_rows
        if str(r["scope_key"]).startswith("dept:")
    }

    raw_depts = [dict(r) for r in dept_rows]
    max_dept_sync = None
    items: list[DepartmentTreeItem] = []
    for d in raw_depts:
        did = str(d["id"])
        path = str(d["dept_path"] or f"/{d['name']}")
        prefix = f"{path}/"
        total_active = int(d["direct_active_users"] or 0) + sum(
            int(other["direct_active_users"] or 0)
            for other in raw_depts
            if str(other["dept_path"] or "").startswith(prefix)
        )
        depth = max(0, path.strip("/").count("/")) if path.strip("/") else 0
        synced_iso = d["synced_at"].isoformat() if d["synced_at"] else None
        if synced_iso and (max_dept_sync is None or synced_iso > max_dept_sync):
            max_dept_sync = synced_iso

        items.append(
            DepartmentTreeItem(
                id=did,
                dingtalk_dept_id=int(d["dingtalk_dept_id"]),
                parent_id=str(d["parent_id"]) if d["parent_id"] else None,
                name=str(d["name"]),
                dept_path=path,
                depth=depth,
                is_active=bool(d["is_active"]),
                direct_active_users=int(d["direct_active_users"] or 0),
                total_active_users=total_active,
                inferred_role_code=infer_role_from_dept_and_title(path),
                has_custom_menus=(did in dept_cfg_map),
                custom_menu_count=dept_cfg_map.get(did),
                synced_at=synced_iso,
            )
        )

    last_sync = (
        stat_row["max_user_sync"].isoformat()
        if stat_row["max_user_sync"]
        else max_dept_sync
    )
    summary = RbacSummaryStats(
        total_departments=len(items),
        active_departments=sum(1 for it in items if it.is_active),
        total_dingtalk_users=int(stat_row["total_dt"] or 0),
        active_dingtalk_users=int(stat_row["active_dt"] or 0),
        inactive_dingtalk_users=int(stat_row["inactive_dt"] or 0),
        local_admin_users=int(stat_row["local_admins"] or 0),
        unassigned_dingtalk_users=int(unassigned_cnt or 0),
        last_synced_at=last_sync,
    )
    return RbacDepartmentsResponse(summary=summary, items=items)


@router.get(
    "/users",
    response_model=RbacUserListResponse,
    summary="分页查询钉钉同步员工与本地管理员列表（支持按部门/子部门/角色/状态/关键词筛选）",
)
async def list_rbac_users(
    dept_id: str | None = Query(default=None, alias="deptId"),
    include_subdepts: bool = Query(default=True, alias="includeSubdepts"),
    role_code: str | None = Query(default=None, alias="roleCode"),
    auth_type: Literal["all", "dingtalk", "local"] = Query(default="all", alias="authType"),
    active_filter: Literal["active", "inactive", "all"] = Query(
        default="active", alias="activeFilter"
    ),
    keyword: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100, alias="pageSize"),
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> RbacUserListResponse:
    conditions: list[str] = ["1=1"]
    params: dict[str, Any] = {}

    if auth_type in ("dingtalk", "local"):
        conditions.append("u.auth_type = :auth_type")
        params["auth_type"] = auth_type

    if active_filter == "active":
        conditions.append("u.is_active = true")
    elif active_filter == "inactive":
        conditions.append("u.is_active = false")

    if dept_id and dept_id.strip():
        clean_dept = dept_id.strip()
        if include_subdepts:
            dept_row = (
                await db.execute(
                    text("SELECT dept_path FROM sys_departments WHERE id = :dept_id"),
                    {"dept_id": clean_dept},
                )
            ).mappings().first()
            if dept_row and dept_row["dept_path"]:
                base_path = str(dept_row["dept_path"])
                conditions.append("(u.primary_dept_id = :dept_id OR d.dept_path LIKE :dept_prefix)")
                params["dept_id"] = clean_dept
                params["dept_prefix"] = f"{base_path}/%"
            else:
                conditions.append("u.primary_dept_id = :dept_id")
                params["dept_id"] = clean_dept
        else:
            conditions.append("u.primary_dept_id = :dept_id")
            params["dept_id"] = clean_dept

    if role_code and role_code.strip():
        clean_role = role_code.strip().lower()
        if clean_role == "unassigned":
            conditions.append(
                """
                NOT EXISTS (
                    SELECT 1 FROM sys_user_roles ur_sub
                    WHERE ur_sub.user_id = u.id AND ur_sub.role_code <> 'member'
                )
                """
            )
        else:
            conditions.append(
                """
                EXISTS (
                    SELECT 1 FROM sys_user_roles ur_sub
                    WHERE ur_sub.user_id = u.id AND ur_sub.role_code = :role_code
                )
                """
            )
            params["role_code"] = clean_role

    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        conditions.append(
            """
            (
                u.name ILIKE :kw
                OR COALESCE(u.job_number, '') ILIKE :kw
                OR COALESCE(u.mobile, '') ILIKE :kw
                OR COALESCE(u.title, '') ILIKE :kw
                OR COALESCE(u.username, '') ILIKE :kw
                OR COALESCE(u.dingtalk_userid, '') ILIKE :kw
                OR COALESCE(d.name, '') ILIKE :kw
            )
            """
        )
        params["kw"] = kw

    where_sql = " AND ".join(conditions)

    total = int(
        (
            await db.execute(
                text(
                    f"""
                    SELECT COUNT(*)
                    FROM sys_users u
                    LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                    WHERE {where_sql}
                    """
                ),
                params,
            )
        ).scalar_one()
        or 0
    )

    offset = (page - 1) * page_size
    list_params = {**params, "limit": page_size, "offset": offset}
    user_rows = (
        await db.execute(
            text(
                f"""
                SELECT u.id,
                       u.auth_type,
                       u.username,
                       u.union_id,
                       u.dingtalk_userid,
                       u.name,
                       u.job_number,
                       u.mobile,
                       u.primary_dept_id,
                       d.name AS dept_name,
                       d.dept_path,
                       u.title,
                       u.is_active,
                       u.last_login_at,
                       u.synced_at
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                WHERE {where_sql}
                ORDER BY
                    u.is_active DESC,
                    CASE WHEN u.auth_type = 'local' THEN 0 ELSE 1 END ASC,
                    COALESCE(d.dept_path, '') ASC,
                    COALESCE(u.job_number, u.name) ASC
                LIMIT :limit OFFSET :offset
                """
            ),
            list_params,
        )
    ).mappings().all()

    user_ids = [str(r["id"]) for r in user_rows]
    roles_by_user: dict[str, list[str]] = {uid: [] for uid in user_ids}
    overrides_by_user: dict[str, tuple[int, int]] = {}
    if user_ids:
        role_rows = (
            await db.execute(
                text(
                    """
                    SELECT user_id, role_code
                    FROM sys_user_roles
                    WHERE user_id = ANY(:user_ids)
                    """
                ),
                {"user_ids": user_ids},
            )
        ).mappings().all()
        for rr in role_rows:
            uid = str(rr["user_id"])
            if uid in roles_by_user:
                roles_by_user[uid].append(normalize_role_code(str(rr["role_code"])))

        ov_rows = (
            await db.execute(
                text(
                    """
                    SELECT user_id, grant_menu_ids, revoke_menu_ids
                    FROM sys_user_menu_overrides
                    WHERE user_id = ANY(:user_ids)
                    """
                ),
                {"user_ids": user_ids},
            )
        ).mappings().all()
        for ov in ov_rows:
            g_cnt = len(_parse_json_str_list(ov["grant_menu_ids"]))
            r_cnt = len(_parse_json_str_list(ov["revoke_menu_ids"]))
            if g_cnt > 0 or r_cnt > 0:
                overrides_by_user[str(ov["user_id"])] = (g_cnt, r_cnt)

    items: list[RbacUserItem] = []
    for r in user_rows:
        uid = str(r["id"])
        u_roles = sorted(
            dict.fromkeys(roles_by_user.get(uid) or ["member"]),
            key=lambda c: ROLE_SORT_ORDER.get(c, 999),
        )
        g_cnt, r_cnt = overrides_by_user.get(uid, (0, 0))
        d_path = str(r["dept_path"]) if r["dept_path"] else None
        u_title = str(r["title"]) if r["title"] else None
        items.append(
            RbacUserItem(
                id=uid,
                auth_type="local" if str(r["auth_type"]) == "local" else "dingtalk",
                username=str(r["username"]) if r["username"] else None,
                union_id=str(r["union_id"]) if r["union_id"] else None,
                dingtalk_userid=str(r["dingtalk_userid"]) if r["dingtalk_userid"] else None,
                name=str(r["name"]),
                job_number=str(r["job_number"]) if r["job_number"] else None,
                mobile_masked=_mask_mobile(str(r["mobile"]) if r["mobile"] else None),
                primary_dept_id=str(r["primary_dept_id"]) if r["primary_dept_id"] else None,
                dept_name=str(r["dept_name"]) if r["dept_name"] else None,
                dept_path=d_path,
                title=u_title,
                is_active=bool(r["is_active"]),
                roles=u_roles,
                inferred_role_code=infer_role_from_dept_and_title(d_path, u_title),
                has_menu_override=(g_cnt > 0 or r_cnt > 0),
                grant_menu_count=g_cnt,
                revoke_menu_count=r_cnt,
                is_admin=("admin" in u_roles),
                last_login_at=r["last_login_at"].isoformat() if r["last_login_at"] else None,
                synced_at=r["synced_at"].isoformat() if r["synced_at"] else None,
            )
        )

    return RbacUserListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.put(
    "/users/{user_id}/roles",
    response_model=UpdateUserRolesResponse,
    summary="单独为指定人员分配/修改角色组合（仅超级管理员可操作）",
)
async def update_single_user_roles(
    user_id: str,
    payload: UpdateUserRolesRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateUserRolesResponse:
    roles = _validate_and_normalize_roles(payload.roles)

    target = (
        await db.execute(
            text("SELECT id, name FROM sys_users WHERE id = :id"),
            {"id": user_id},
        )
    ).mappings().first()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="目标用户不存在",
        )

    # 防自锁保护：禁止当前登录管理员摘除自己的 admin 超级管理员角色
    if str(operator.get("id")) == user_id and "admin" not in roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="安全防自锁保护：不能移除当前登录管理员自身的 admin 角色",
        )

    await db.execute(
        text("DELETE FROM sys_user_roles WHERE user_id = :user_id"),
        {"user_id": user_id},
    )
    for code in roles:
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                VALUES (:user_id, :role_code)
                ON CONFLICT (user_id, role_code) DO NOTHING
                """
            ),
            {"user_id": user_id, "role_code": code},
        )
    await db.commit()

    return UpdateUserRolesResponse(
        user_id=user_id,
        roles=roles,
        is_admin=("admin" in roles),
        message=f"已更新「{target['name']}」的角色权限为：{', '.join(roles)}",
    )


@router.post(
    "/users/batch-roles",
    response_model=BatchAssignRolesResponse,
    summary="按勾选人员列表或整个部门批量赋权（支持追加或覆盖角色）",
)
async def batch_assign_user_roles(
    payload: BatchAssignRolesRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> BatchAssignRolesResponse:
    roles = _validate_and_normalize_roles(payload.roles)
    target_ids: set[str] = {uid.strip() for uid in payload.user_ids if uid.strip()}

    if payload.dept_id and payload.dept_id.strip():
        clean_dept = payload.dept_id.strip()
        if payload.include_subdepts:
            dept_row = (
                await db.execute(
                    text("SELECT dept_path FROM sys_departments WHERE id = :id"),
                    {"id": clean_dept},
                )
            ).mappings().first()
            if dept_row and dept_row["dept_path"]:
                dept_users = (
                    await db.execute(
                        text(
                            """
                            SELECT u.id
                            FROM sys_users u
                            LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                            WHERE u.is_active = true
                              AND u.auth_type = 'dingtalk'
                              AND (u.primary_dept_id = :dept_id OR d.dept_path LIKE :prefix)
                            """
                        ),
                        {"dept_id": clean_dept, "prefix": f"{dept_row['dept_path']}/%"},
                    )
                ).scalars().all()
            else:
                dept_users = (
                    await db.execute(
                        text(
                            """
                            SELECT id FROM sys_users
                            WHERE is_active = true AND auth_type = 'dingtalk' AND primary_dept_id = :dept_id
                            """
                        ),
                        {"dept_id": clean_dept},
                    )
                ).scalars().all()
        else:
            dept_users = (
                await db.execute(
                    text(
                        """
                        SELECT id FROM sys_users
                        WHERE is_active = true AND auth_type = 'dingtalk' AND primary_dept_id = :dept_id
                        """
                    ),
                    {"dept_id": clean_dept},
                )
            ).scalars().all()
        target_ids.update(str(uid) for uid in dept_users)

    if not target_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未命中任何可赋权的目标人员，请先选择部门或勾选人员",
        )

    existing_ids = [
        str(uid)
        for uid in (
            await db.execute(
                text("SELECT id FROM sys_users WHERE id = ANY(:ids)"),
                {"ids": list(target_ids)},
            )
        ).scalars().all()
    ]
    if not existing_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="所选人员在数据库中不存在",
        )

    operator_id = str(operator.get("id") or "")
    for uid in existing_ids:
        effective_roles = list(roles)
        if payload.mode == "replace":
            # 批量覆盖时不误摘除操作者自身的 admin 角色
            if uid == operator_id and "admin" not in effective_roles:
                effective_roles.insert(0, "admin")
            await db.execute(
                text("DELETE FROM sys_user_roles WHERE user_id = :user_id"),
                {"user_id": uid},
            )
        for code in effective_roles:
            await db.execute(
                text(
                    """
                    INSERT INTO sys_user_roles (user_id, role_code)
                    VALUES (:user_id, :role_code)
                    ON CONFLICT (user_id, role_code) DO NOTHING
                    """
                ),
                {"user_id": uid, "role_code": code},
            )

    await db.commit()
    return BatchAssignRolesResponse(
        affected_users=len(existing_ids),
        roles=roles,
        mode=payload.mode,
        message=f"已成功为 {len(existing_ids)} 名人员批量赋权（{', '.join(roles)}）",
    )


@router.post(
    "/auto-map-dept-roles",
    response_model=AutoMapDeptRolesResponse,
    summary="按钉钉部门路径与岗位一键智能分配默认业务角色（默认仅处理未分配业务角色的新员工，不覆盖手工单独赋权）",
)
async def auto_map_department_roles(
    payload: AutoMapDeptRolesRequest,
    _operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> AutoMapDeptRolesResponse:
    rows = (
        await db.execute(
            text(
                """
                SELECT u.id,
                       u.title,
                       d.dept_path,
                       ARRAY_REMOVE(ARRAY_AGG(ur.role_code), NULL) AS current_roles
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                LEFT JOIN sys_user_roles ur ON ur.user_id = u.id
                WHERE u.auth_type = 'dingtalk' AND u.is_active = true
                GROUP BY u.id, u.title, d.dept_path
                """
            )
        )
    ).mappings().all()

    mapped = 0
    skipped = 0
    for r in rows:
        uid = str(r["id"])
        curr_roles = {str(c) for c in (r["current_roles"] or []) if c}
        non_member_roles = curr_roles - {"member"}
        if payload.only_unassigned and non_member_roles:
            skipped += 1
            continue

        inferred = infer_role_from_dept_and_title(
            str(r["dept_path"]) if r["dept_path"] else None,
            str(r["title"]) if r["title"] else None,
        )
        if not inferred:
            skipped += 1
            continue

        # 保留已有的 admin 及文控叠加职能角色（dms_controller / dms_manager），移除仅作初始占位的 member，写入部门推荐业务角色
        await db.execute(
            text(
                "DELETE FROM sys_user_roles WHERE user_id = :uid AND role_code NOT IN ('admin', 'dms_controller', 'dms_manager')"
            ),
            {"uid": uid},
        )
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                VALUES (:uid, :role_code)
                ON CONFLICT (user_id, role_code) DO NOTHING
                """
            ),
            {"uid": uid, "role_code": inferred},
        )
        mapped += 1

    await db.commit()
    return AutoMapDeptRolesResponse(
        mapped_users=mapped,
        skipped_users=skipped,
        message=f"已完成按部门智能角色映射：自动赋权 {mapped} 人，跳过已单独配置或未匹配 {skipped} 人",
    )


@router.patch(
    "/users/{user_id}/status",
    response_model=UpdateUserStatusResponse,
    summary="启用或停用指定人员的平台登录权限（仅超级管理员可操作）",
)
async def update_user_active_status(
    user_id: str,
    payload: UpdateUserStatusRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateUserStatusResponse:
    if str(operator.get("id")) == user_id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="安全防自锁保护：不能停用当前正在登录的管理员自身账号",
        )

    target = (
        await db.execute(
            text("SELECT id, name FROM sys_users WHERE id = :id"),
            {"id": user_id},
        )
    ).mappings().first()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="目标用户不存在",
        )

    await db.execute(
        text("UPDATE sys_users SET is_active = :is_active WHERE id = :id"),
        {"is_active": payload.is_active, "id": user_id},
    )
    await db.commit()
    state_label = "已启用" if payload.is_active else "已停用"
    return UpdateUserStatusResponse(
        user_id=user_id,
        is_active=payload.is_active,
        message=f"账号「{target['name']}」{state_label}",
    )


@router.get(
    "/menu-permissions",
    response_model=MenuPermissionsOverviewResponse,
    summary="获取 12+1 钉钉部门角色当前可见菜单与部门专属菜单覆盖配置",
)
async def get_rbac_menu_permissions(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> MenuPermissionsOverviewResponse:
    overview = await get_menu_permissions_overview(db)
    return MenuPermissionsOverviewResponse(**overview)


@router.put(
    "/menu-permissions/roles/{role_code}",
    response_model=UpdateScopeMenuPermissionsResponse,
    summary="保存指定钉钉部门角色的默认可见菜单集合（落库实时生效）",
)
async def save_role_menu_permissions(
    role_code: str,
    payload: UpdateScopeMenuPermissionsRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateScopeMenuPermissionsResponse:
    res = await upsert_role_menu_permissions(
        db,
        role_code=role_code,
        menu_ids=payload.menu_ids,
        operator_id=str(operator.get("sub") or "admin"),
    )
    return UpdateScopeMenuPermissionsResponse(**res)


@router.delete(
    "/menu-permissions/roles/{role_code}",
    response_model=UpdateScopeMenuPermissionsResponse,
    summary="将指定部门角色恢复为极简默认菜单基线",
)
async def delete_role_menu_permissions(
    role_code: str,
    _operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateScopeMenuPermissionsResponse:
    res = await reset_role_menu_permissions(db, role_code=role_code)
    return UpdateScopeMenuPermissionsResponse(**res)


@router.put(
    "/menu-permissions/departments/{dept_id}",
    response_model=UpdateScopeMenuPermissionsResponse,
    summary="按具体钉钉部门（含二级/三级子部门）单独配置默认可见菜单集合",
)
async def save_department_menu_permissions(
    dept_id: str,
    payload: UpdateScopeMenuPermissionsRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateScopeMenuPermissionsResponse:
    res = await upsert_dept_menu_permissions(
        db,
        dept_id=dept_id,
        menu_ids=payload.menu_ids,
        operator_id=str(operator.get("sub") or "admin"),
    )
    return UpdateScopeMenuPermissionsResponse(**res)


@router.delete(
    "/menu-permissions/departments/{dept_id}",
    response_model=UpdateScopeMenuPermissionsResponse,
    summary="清除具体钉钉部门的单独菜单配置，恢复继承部门角色默认菜单",
)
async def delete_department_menu_permissions(
    dept_id: str,
    _operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UpdateScopeMenuPermissionsResponse:
    res = await reset_dept_menu_permissions(db, dept_id=dept_id)
    return UpdateScopeMenuPermissionsResponse(**res)


@router.get(
    "/users/{user_id}/menu-override",
    response_model=UserMenuOverrideDetailResponse,
    summary="查询指定员工的部门继承菜单与个人菜单特批明细",
)
async def get_single_user_menu_override(
    user_id: str,
    _operator: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UserMenuOverrideDetailResponse:
    detail = await get_user_menu_override_detail(db, user_id=user_id)
    return UserMenuOverrideDetailResponse(**detail)


@router.put(
    "/users/{user_id}/menu-override",
    response_model=UserMenuOverrideDetailResponse,
    summary="为指定员工单独扩展或屏蔽菜单权限（不影响同部门其他人员，实时生效）",
)
async def save_single_user_menu_override(
    user_id: str,
    payload: UpdateUserMenuOverrideRequest,
    operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UserMenuOverrideDetailResponse:
    detail = await upsert_user_menu_override(
        db,
        user_id=user_id,
        grant_menu_ids=payload.grant_menu_ids,
        revoke_menu_ids=payload.revoke_menu_ids,
        remark=payload.remark,
        operator_id=str(operator.get("sub") or "admin"),
    )
    return UserMenuOverrideDetailResponse(**detail)


@router.delete(
    "/users/{user_id}/menu-override",
    response_model=UserMenuOverrideDetailResponse,
    summary="清除指定员工的个人菜单特批，恢复纯部门默认菜单",
)
async def delete_single_user_menu_override(
    user_id: str,
    _operator: dict[str, Any] = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_main_db),
) -> UserMenuOverrideDetailResponse:
    detail = await reset_user_menu_override(db, user_id=user_id)
    return UserMenuOverrideDetailResponse(**detail)
