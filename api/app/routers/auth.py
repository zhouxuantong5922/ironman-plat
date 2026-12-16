from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import get_current_user, verify_oidc_token
from app.core.config import settings
from app.schemas.auth import (
    AuthConfigResponse,
    AuthExchangeRequest,
    AuthExchangeResponse,
    AuthLogoutResponse,
    AuthMeResponse,
    AuthUserInfo,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _build_authorize_url() -> str | None:
    issuer = settings.OIDC_ISSUER.strip().rstrip("/")
    client_id = settings.OIDC_CLIENT_ID.strip()
    if not issuer or not client_id:
        return None
    qs = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "scope": "openid profile email",
        }
    )
    return f"{issuer}/login/oauth/authorize?{qs}"


@router.get(
    "/config",
    response_model=AuthConfigResponse,
    summary="获取前端认证模式与 Casdoor OIDC 配置（无需鉴权）",
)
async def get_auth_config() -> AuthConfigResponse:
    dev_bypass = settings.auth_dev_bypass_active
    return AuthConfigResponse(
        auth_enabled=not dev_bypass,
        dev_bypass=dev_bypass,
        node_env=settings.NODE_ENV,
        oidc_issuer=settings.OIDC_ISSUER.strip().rstrip("/"),
        oidc_client_id=settings.OIDC_CLIENT_ID.strip(),
        authorize_url=_build_authorize_url(),
    )


@router.post(
    "/exchange",
    response_model=AuthExchangeResponse,
    summary="使用 Casdoor 授权码换取并验签 OIDC JWT（无需鉴权）",
)
async def exchange_oidc_code(payload: AuthExchangeRequest) -> AuthExchangeResponse:
    issuer = settings.OIDC_ISSUER.strip().rstrip("/")
    client_id = settings.OIDC_CLIENT_ID.strip()
    client_secret = settings.OIDC_CLIENT_SECRET.strip()
    if not issuer or not client_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Casdoor OIDC 尚未配置（缺少 OIDC_ISSUER 或 OIDC_CLIENT_ID）",
        )

    token_url = f"{issuer}/api/login/oauth/access_token"
    form_data = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "code": payload.code,
        "redirect_uri": payload.redirect_uri,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
            upstream = await client.post(
                token_url,
                data=form_data,
                headers={"Accept": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"请求 Casdoor 令牌接口失败: {exc}",
        ) from exc

    if upstream.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Casdoor 令牌接口返回异常状态码 ({upstream.status_code})",
        )

    try:
        token_body = upstream.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Casdoor 令牌接口未返回合法 JSON",
        ) from exc

    if token_body.get("error"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Casdoor 换取令牌被拒绝: {token_body.get('error_description') or token_body['error']}",
        )

    access_token = str(token_body.get("access_token") or token_body.get("id_token") or "").strip()
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Casdoor 响应中缺少 access_token",
        )

    verified_user = verify_oidc_token(access_token)
    expires_raw = token_body.get("expires_in")
    expires_in = int(expires_raw) if isinstance(expires_raw, (int, float)) else None

    return AuthExchangeResponse(
        access_token=access_token,
        token_type=str(token_body.get("token_type") or "Bearer"),
        expires_in=expires_in,
        user=AuthUserInfo(**verified_user),
    )


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="获取当前已认证用户标准化信息",
)
async def get_auth_me(user: dict = Depends(get_current_user)) -> AuthMeResponse:
    return AuthMeResponse(data=AuthUserInfo(**user))


@router.post(
    "/logout",
    response_model=AuthLogoutResponse,
    summary="退出登录确认及可选 Casdoor 登出地址",
)
async def logout_user() -> AuthLogoutResponse:
    issuer = settings.OIDC_ISSUER.strip().rstrip("/")
    logout_url = f"{issuer}/api/logout" if issuer else None
    return AuthLogoutResponse(
        logged_out=True,
        message="已清除本地会话凭证，请在前端移除本地保存的 Bearer Token。",
        logout_url=logout_url,
    )
