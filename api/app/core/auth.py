from collections.abc import Callable
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient, PyJWKClientError

from app.core.config import settings

security = HTTPBearer(auto_error=False)

_jwk_clients: dict[str, PyJWKClient] = {}


def get_jwk_client(jwks_url: str) -> PyJWKClient:
    """按 JWKS URL 缓存 PyJWKClient 实例，避免每次请求重复拉取公钥。"""
    client = _jwk_clients.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)
        _jwk_clients[jwks_url] = client
    return client


def _extract_roles(claims: dict[str, Any]) -> list[str]:
    """兼容 Casdoor / 钉钉同步 JWT 中的多种角色声明结构。"""
    collected: list[str] = []
    seen: set[str] = set()

    def _add(role_name: str) -> None:
        cleaned = role_name.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            collected.append(cleaned)

    raw_roles = claims.get("roles")
    if isinstance(raw_roles, list):
        for item in raw_roles:
            if isinstance(item, str):
                _add(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("displayName") or item.get("id")
                if isinstance(name, str):
                    _add(name)
    elif isinstance(raw_roles, str):
        for part in raw_roles.split(","):
            _add(part)

    raw_groups = claims.get("groups")
    if isinstance(raw_groups, list):
        for grp in raw_groups:
            if isinstance(grp, str):
                _add(grp)

    if claims.get("isAdmin") is True or claims.get("isGlobalAdmin") is True:
        _add("admin")

    return collected


def _normalize_oidc_claims(claims: dict[str, Any]) -> dict[str, Any]:
    sub = str(claims.get("sub") or claims.get("id") or claims.get("name") or "").strip()
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="令牌缺少有效的用户主体标识 (sub)",
        )

    display_name = (
        claims.get("displayName")
        or claims.get("name")
        or claims.get("preferred_username")
        or sub
    )
    email = claims.get("email")
    owner = claims.get("owner")
    roles = _extract_roles(claims)

    admin_role_set = settings.oidc_admin_role_set
    admin_user_set = settings.oidc_admin_user_set

    identity_candidates = {
        str(v).strip().lower()
        for v in (sub, claims.get("name"), claims.get("preferred_username"), email)
        if v
    }

    is_admin = bool(
        claims.get("isAdmin") is True
        or claims.get("isGlobalAdmin") is True
        or any(r.lower() in admin_role_set for r in roles)
        or bool(identity_candidates & admin_user_set)
    )

    return {
        "sub": sub,
        "name": str(display_name),
        "email": str(email) if email else None,
        "owner": str(owner) if owner else None,
        "roles": roles,
        "is_admin": is_admin,
        "auth_mode": "oidc",
    }


def verify_oidc_token(token: str) -> dict[str, Any]:
    """使用 Casdoor JWKS 公钥校验 OIDC JWT（RS256/ES256），返回标准化用户上下文。"""
    jwks_url = settings.oidc_jwks_url_effective
    if not jwks_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OIDC 认证未配置（缺少 OIDC_ISSUER / OIDC_JWKS_URL），拒绝放行未验签令牌",
        )

    try:
        jwk_client = get_jwk_client(jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)

        issuer = settings.OIDC_ISSUER.strip().rstrip("/") or None
        audience = settings.oidc_audience_effective or None

        decode_kwargs: dict[str, Any] = {
            "algorithms": ["RS256", "ES256"],
            "options": {
                "require": ["exp"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": bool(issuer),
                "verify_aud": bool(audience),
            },
        }
        if issuer:
            decode_kwargs["issuer"] = issuer
        if audience:
            decode_kwargs["audience"] = audience

        claims = jwt.decode(token, signing_key.key, **decode_kwargs)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="访问令牌已过期，请重新登录",
        ) from exc
    except (jwt.InvalidTokenError, PyJWKClientError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"无效的访问令牌或签名校验失败: {exc}",
        ) from exc

    return _normalize_oidc_claims(claims)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    """统一认证入口：生产环境强制 Casdoor OIDC JWT 验签，开发环境支持开关免登。"""
    if settings.auth_dev_bypass_active:
        return {
            "sub": "dev-admin",
            "name": "Dev Admin",
            "email": "dev@ironman.local",
            "owner": "built-in",
            "roles": ["admin"],
            "is_admin": True,
            "auth_mode": "dev_bypass",
        }

    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer Token",
        )

    return verify_oidc_token(credentials.credentials)


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """RBAC 角色守卫依赖工厂：管理员 (is_admin=True) 或具备任一允许角色时放行。"""
    normalized_allowed = {r.strip().lower() for r in allowed_roles if r.strip()}

    async def _guard(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("is_admin") is True:
            return user
        user_roles = {str(r).strip().lower() for r in (user.get("roles") or [])}
        if normalized_allowed and (user_roles & normalized_allowed):
            return user
        required_str = ", ".join(sorted(normalized_allowed)) or "admin"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"权限不足：当前接口需要角色 [{required_str}]",
        )

    return _guard
