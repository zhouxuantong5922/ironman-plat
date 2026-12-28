from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.database import get_main_db
from app.services.rbac_menu_service import resolve_user_menu_access

security = HTTPBearer(auto_error=False)


async def fetch_active_user_context(
    db: AsyncSession,
    user_id: str,
) -> dict[str, Any]:
    """按主键查询在职用户、主属部门名称与角色集合（不存在或已停用均抛出 HTTP 401）。"""
    row = (
        await db.execute(
            text(
                """
                SELECT u.id,
                       u.auth_type,
                       u.username,
                       u.name,
                       u.job_number,
                       u.primary_dept_id,
                       u.title,
                       u.is_active,
                       u.must_change_password,
                       d.name AS dept_name,
                       d.dept_path
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                WHERE u.id = :user_id
                """
            ),
            {"user_id": user_id},
        )
    ).mappings().first()

    if row is None or not bool(row["is_active"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在或账号已被停用，请重新登录或联系管理员",
        )

    role_rows = (
        await db.execute(
            text(
                """
                SELECT role_code
                FROM sys_user_roles
                WHERE user_id = :user_id
                ORDER BY role_code ASC
                """
            ),
            {"user_id": user_id},
        )
    ).scalars().all()

    roles = [str(r).strip() for r in role_rows if str(r).strip()]
    if not roles:
        roles = ["member"]

    is_admin = any(r.lower() == "admin" for r in roles)
    auth_type = str(row["auth_type"])
    primary_dept_id = str(row["primary_dept_id"]) if row["primary_dept_id"] else None
    dept_path = str(row["dept_path"]) if row["dept_path"] else None
    title = str(row["title"]) if row["title"] else None

    allowed_menu_ids, effective_role_codes, has_custom_menu_override = (
        await resolve_user_menu_access(
            db,
            user_id=str(row["id"]),
            roles=roles,
            primary_dept_id=primary_dept_id,
            dept_path=dept_path,
            title=title,
            is_admin=is_admin,
        )
    )

    return {
        "id": str(row["id"]),
        "sub": str(row["id"]),
        "auth_type": auth_type,
        "auth_mode": auth_type,
        "username": str(row["username"]) if row["username"] else None,
        "name": str(row["name"]),
        "primary_dept_id": primary_dept_id,
        "dept_name": str(row["dept_name"]) if row["dept_name"] else None,
        "dept_path": dept_path,
        "title": title,
        "roles": roles,
        "effective_role_codes": effective_role_codes,
        "allowed_menu_ids": allowed_menu_ids,
        "has_custom_menu_override": has_custom_menu_override,
        "is_admin": is_admin,
        "must_change_password": bool(row["must_change_password"]),
    }


def _extract_request_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
) -> str | None:
    """优先从 HttpOnly Cookie 读取平台 JWT，未命中时回退读取 Authorization: Bearer 头。"""
    cookie_token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if cookie_token and cookie_token.strip():
        return cookie_token.strip()
    if credentials and credentials.credentials and credentials.credentials.strip():
        return credentials.credentials.strip()
    return None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    """统一认证依赖：业务路由无需感知用户来自钉钉扫码还是本地管理员直登。"""
    if settings.auth_dev_bypass_active:
        return {
            "id": "dev-admin",
            "sub": "dev-admin",
            "auth_type": "local",
            "auth_mode": "dev_bypass",
            "username": "dev-admin",
            "name": "Dev Admin",
            "dept_name": "数字化部（开发免登）",
            "dept_path": "/企业根部门/行政人事部/数字化部",
            "title": "开发管理员",
            "roles": ["admin"],
            "effective_role_codes": ["it_admin"],
            "allowed_menu_ids": None,
            "has_custom_menu_override": False,
            "is_admin": True,
            "must_change_password": False,
        }

    token = _extract_request_token(request, credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录或缺少有效的认证凭证（Cookie / Bearer Token）",
        )

    claims = decode_access_token(token)
    user_id = str(claims.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌缺少用户标识 (sub)",
        )

    return await fetch_active_user_context(db, user_id)


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """RBAC 角色守卫依赖工厂：管理员 (is_admin=True / 'admin' in roles) 或具备任一允许角色时放行。"""
    normalized_allowed = {r.strip().lower() for r in allowed_roles if r.strip()}

    async def _guard(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("is_admin") is True:
            return user
        user_roles = {str(r).strip().lower() for r in (user.get("roles") or [])}
        if "admin" in user_roles:
            return user
        if normalized_allowed and (user_roles & normalized_allowed):
            return user
        required_str = ", ".join(sorted(normalized_allowed)) or "admin"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"权限不足：当前接口需要角色 [{required_str}]",
        )

    return _guard
