from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import fetch_active_user_context, get_current_user, require_roles
from app.core.config import settings
from app.core.security import (
    clear_auth_cookie,
    create_access_token,
    create_oauth_state,
    dummy_verify_password,
    hash_password,
    login_rate_limiter,
    set_auth_cookie,
    utc_now_naive,
    verify_oauth_state,
    verify_password,
)
from app.db.database import get_main_db
from app.schemas.auth import (
    AuthConfigResponse,
    AuthLoginResponse,
    AuthLogoutResponse,
    AuthMeResponse,
    AuthUserInfo,
    DingTalkAuthUrlResponse,
    DingTalkCallbackRequest,
    DingTalkSyncResponse,
    LocalChangePasswordRequest,
    LocalChangePasswordResponse,
    LocalLoginRequest,
)
from app.sync.dingtalk_sync import (
    exchange_dingtalk_code_for_union_id,
    run_dingtalk_directory_sync,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first_ip = xff.split(",")[0].strip()
        if first_ip:
            return first_ip
    real_ip = request.headers.get("x-real-ip")
    if real_ip and real_ip.strip():
        return real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _resolve_dingtalk_redirect_uri(request: Request) -> str:
    """支持 .env 配置相对路径（如默认 /auth/callback）并结合反代请求头自动补全协议与域名。"""
    configured = settings.DINGTALK_REDIRECT_URI.strip() or "/auth/callback"
    if configured.startswith(("http://", "https://")):
        return configured

    rel_path = configured if configured.startswith("/") else f"/{configured}"

    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if fwd_host:
        scheme = fwd_proto or request.url.scheme or "http"
        return f"{scheme}://{fwd_host}{rel_path}"

    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin.startswith(("http://", "https://")):
        return f"{origin}{rel_path}"

    host = (request.headers.get("host") or "").strip()
    if host:
        scheme = fwd_proto or request.url.scheme or "http"
        return f"{scheme}://{host}{rel_path}"

    base = str(request.base_url).rstrip("/")
    return f"{base}{rel_path}"


@router.get(
    "/config",
    response_model=AuthConfigResponse,
    summary="获取前端认证模式、钉钉配置就绪状态与本地管理员通道状态（无需鉴权）",
)
async def get_auth_config() -> AuthConfigResponse:
    dev_bypass = settings.auth_dev_bypass_active
    dt_ready = settings.dingtalk_oauth_configured or (
        settings.DINGTALK_SYNC_MODE.strip().lower() == "mock"
        and bool(settings.effective_dingtalk_client_id)
    )
    return AuthConfigResponse(
        auth_enabled=not dev_bypass,
        dev_bypass=dev_bypass,
        node_env=settings.NODE_ENV,
        local_login_enabled=True,
        dingtalk_configured=dt_ready,
        dingtalk_corp_id=settings.DINGTALK_CORP_ID.strip(),
    )


@router.post(
    "/local/login",
    response_model=AuthLoginResponse,
    summary="本地管理员账号密码直登（无需钉钉配置，带防爆破限流与 HttpOnly Cookie 签发）",
)
async def local_admin_login(
    payload: LocalLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_main_db),
) -> AuthLoginResponse:
    username = payload.username.strip()
    client_ip = _get_client_ip(request)
    login_rate_limiter.check_allowed(username, client_ip)

    row = (
        await db.execute(
            text(
                """
                SELECT id, auth_type, username, password_hash, name, is_active
                FROM sys_users
                WHERE username = :username
                """
            ),
            {"username": username},
        )
    ).mappings().first()

    # 强制限定仅 auth_type == 'local' 且 is_active == True 的账号允许走密码登录
    if (
        row is None
        or str(row["auth_type"]) != "local"
        or not bool(row["is_active"])
        or not row["password_hash"]
    ):
        dummy_verify_password(payload.password)
        login_rate_limiter.record_failure(username, client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误，或该账号不允许本地密码登录",
        )

    if not verify_password(payload.password, str(row["password_hash"])):
        login_rate_limiter.record_failure(username, client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误，或该账号不允许本地密码登录",
        )

    login_rate_limiter.record_success(username, client_ip)
    user_id = str(row["id"])
    now = utc_now_naive()
    await db.execute(
        text("UPDATE sys_users SET last_login_at = :now WHERE id = :id"),
        {"now": now, "id": user_id},
    )
    await db.commit()

    user_ctx = await fetch_active_user_context(db, user_id)
    token, expires_in = create_access_token(
        user_id=user_id,
        auth_type="local",
        name=user_ctx["name"],
    )
    set_auth_cookie(response, token, expires_in)
    return AuthLoginResponse(
        access_token=token,
        expires_in=expires_in,
        user=AuthUserInfo(**user_ctx),
    )


@router.post(
    "/local/change-password",
    response_model=LocalChangePasswordResponse,
    summary="已登录本地管理员修改密码",
)
async def change_local_password(
    payload: LocalChangePasswordRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> LocalChangePasswordResponse:
    if user.get("auth_mode") == "dev_bypass":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前处于开发免登模式，请先使用真实本地管理员账号登录后再修改密码",
        )
    if user.get("auth_type") != "local":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅本地管理员账号支持修改平台密码，钉钉员工请使用钉钉扫码登录",
        )
    if payload.new_password == payload.old_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码不能与原密码相同",
        )

    user_id = str(user["id"])
    row = (
        await db.execute(
            text(
                "SELECT password_hash FROM sys_users "
                "WHERE id = :id AND auth_type = 'local' AND is_active = true"
            ),
            {"id": user_id},
        )
    ).mappings().first()

    if row is None or not verify_password(payload.old_password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="原密码校验失败",
        )

    new_hash = hash_password(payload.new_password)
    await db.execute(
        text(
            """
            UPDATE sys_users
            SET password_hash = :password_hash,
                must_change_password = false,
                synced_at = :now
            WHERE id = :id AND auth_type = 'local'
            """
        ),
        {"password_hash": new_hash, "now": utc_now_naive(), "id": user_id},
    )
    await db.commit()
    return LocalChangePasswordResponse(
        changed=True,
        message="密码已成功更新",
    )


@router.get(
    "/dingtalk/url",
    response_model=DingTalkAuthUrlResponse,
    summary="生成带防 CSRF state 的钉钉新版 OAuth2 扫码登录地址",
)
async def get_dingtalk_authorize_url(request: Request) -> DingTalkAuthUrlResponse:
    client_id = settings.effective_dingtalk_client_id
    is_mock = settings.DINGTALK_SYNC_MODE.strip().lower() == "mock"
    if not client_id:
        if is_mock:
            client_id = "mock_dingtalk_client_id"
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="钉钉扫码登录尚未配置（缺少 DINGTALK_CLIENT_ID），请先使用本地管理员账号登录",
            )

    redirect_uri = _resolve_dingtalk_redirect_uri(request)
    state = create_oauth_state()
    qs = urlencode(
        {
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "client_id": client_id,
            "scope": "openid",
            "state": state,
            "prompt": "consent",
        }
    )
    authorize_url = f"https://login.dingtalk.com/oauth2/auth?{qs}"
    return DingTalkAuthUrlResponse(
        authorize_url=authorize_url,
        state=state,
        redirect_uri=redirect_uri,
    )


@router.post(
    "/dingtalk/callback",
    response_model=AuthLoginResponse,
    summary="使用钉钉回调 authCode 换取 unionId、校验在职状态并签发平台 JWT Cookie",
)
async def dingtalk_oauth_callback(
    payload: DingTalkCallbackRequest,
    response: Response,
    db: AsyncSession = Depends(get_main_db),
) -> AuthLoginResponse:
    verify_oauth_state(payload.state)
    dt_identity = await exchange_dingtalk_code_for_union_id(payload.auth_code)
    union_id = dt_identity["union_id"]

    row = (
        await db.execute(
            text(
                """
                SELECT id, is_active
                FROM sys_users
                WHERE union_id = :union_id AND auth_type = 'dingtalk'
                """
            ),
            {"union_id": union_id},
        )
    ).mappings().first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="您的钉钉账号尚未同步至平台通讯录，请联系管理员执行钉钉通讯录同步",
        )
    if not bool(row["is_active"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="您的企业账号已离职或被停用，无法登录系统",
        )

    user_id = str(row["id"])
    await db.execute(
        text("UPDATE sys_users SET last_login_at = :now WHERE id = :id"),
        {"now": utc_now_naive(), "id": user_id},
    )
    await db.commit()

    user_ctx = await fetch_active_user_context(db, user_id)
    token, expires_in = create_access_token(
        user_id=user_id,
        auth_type="dingtalk",
        name=user_ctx["name"],
    )
    set_auth_cookie(response, token, expires_in)
    return AuthLoginResponse(
        access_token=token,
        expires_in=expires_in,
        user=AuthUserInfo(**user_ctx),
    )


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="获取当前登录用户信息（含 id、auth_type、name、dept_name、roles、must_change_password）",
)
async def get_auth_me(user: dict = Depends(get_current_user)) -> AuthMeResponse:
    user_info = AuthUserInfo(**user)
    return AuthMeResponse(
        id=user_info.id,
        sub=user_info.sub,
        auth_type=user_info.auth_type,
        name=user_info.name,
        dept_name=user_info.dept_name,
        roles=user_info.roles,
        is_admin=user_info.is_admin,
        must_change_password=user_info.must_change_password,
        data=user_info,
    )


@router.post(
    "/logout",
    response_model=AuthLogoutResponse,
    summary="退出登录并清除 HttpOnly 认证 Cookie",
)
async def logout_user(response: Response) -> AuthLogoutResponse:
    clear_auth_cookie(response)
    return AuthLogoutResponse(
        logged_out=True,
        message="已安全退出登录并清除会话 Cookie",
    )


@router.post(
    "/dingtalk/sync",
    response_model=DingTalkSyncResponse,
    summary="手动触发钉钉通讯录部门与成员同步（仅 admin 角色可调用）",
)
async def trigger_dingtalk_sync(
    db: AsyncSession = Depends(get_main_db),
    _admin: dict = Depends(require_roles("admin")),
) -> DingTalkSyncResponse:
    stats = await run_dingtalk_directory_sync(db)
    return DingTalkSyncResponse(**stats)
