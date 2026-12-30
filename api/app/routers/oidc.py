"""公共 OIDC 1.0 Identity Provider 路由 + 多应用接入与群晖同步管理路由。

协议路由同时挂载于：
- /api/oidc/* （推荐：直接复用生产 Nginx /api/ 反向代理，零运维改配）
- /oidc/*     （标准短路径别名）
"""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import fetch_active_user_context, require_roles
from app.core.config import settings
from app.core.security import decode_access_token, utc_now_naive
from app.db.database import get_main_db
from app.schemas.oidc import (
    NasAccountSyncRequest,
    NasAccountSyncResponse,
    NasBackfillUsernamesResponse,
    NasProjectInitDirsRequest,
    NasProjectInitDirsResponse,
    NasSyncLogItem,
    NasSyncLogListResponse,
    NasUserMappingItem,
    NasUserMappingListResponse,
    OidcAuditListResponse,
    OidcAuditLogItem,
    OidcClientCreateRequest,
    OidcClientItem,
    OidcClientListResponse,
    OidcClientSecretResponse,
    OidcClientUpdateRequest,
    OidcOverviewResponse,
)
from app.services import oidc_service, synology_sync_service
from app.services.nas_username_service import backfill_nas_usernames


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


def _mount_prefix_for(request: Request) -> str:
    return "/api/oidc" if request.url.path.startswith("/api/oidc") else "/oidc"


def _append_query_params(url: str, extra: dict[str, str]) -> str:
    parts = urlsplit(url)
    existing = parse_qsl(parts.query, keep_blank_values=True)
    for k, v in extra.items():
        if v:
            existing.append((k, v))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(existing), parts.fragment))


def _extract_basic_client_credentials(request: Request) -> tuple[str | None, str | None]:
    auth_header = (request.headers.get("authorization") or "").strip()
    if not auth_header.lower().startswith("basic "):
        return None, None
    b64 = auth_header[6:].strip()
    try:
        decoded = base64.b64decode(b64).decode("utf-8")
        cid, csec = decoded.split(":", 1)
        return cid, csec
    except (ValueError, UnicodeDecodeError):
        return None, None


async def _try_resolve_logged_in_user_id(request: Request, db: AsyncSession) -> str | None:
    """检查浏览器当前是否已持有有效的铁人平台会话 Cookie（支持无缝免扫码秒登第三方应用）。"""
    token = (request.cookies.get(settings.AUTH_COOKIE_NAME) or "").strip()
    if token:
        try:
            claims = decode_access_token(token)
            uid = str(claims.get("sub") or "").strip()
            if uid:
                ctx = await fetch_active_user_context(db, uid)
                return str(ctx["id"])
        except HTTPException:
            return None
    if settings.auth_dev_bypass_active:
        row = (
            await db.execute(
                text(
                    "SELECT id FROM sys_users WHERE is_active = true "
                    "ORDER BY CASE WHEN auth_type = 'dingtalk' THEN 0 ELSE 1 END, id ASC LIMIT 1"
                )
            )
        ).first()
        if row:
            return str(row[0])
    return None


def build_oidc_public_router(prefix: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=["oidc-public"])

    @router.get(
        "/.well-known/openid-configuration",
        summary="OpenID Connect 1.0 自动发现元数据（群晖 DSM / 通用 OIDC 客户端填入此地址即可）",
    )
    async def openid_configuration(request: Request) -> dict[str, Any]:
        issuer = oidc_service.resolve_oidc_issuer(
            request, mount_prefix=_mount_prefix_for(request)
        )
        return oidc_service.build_discovery_document(issuer)

    @router.get(
        "/jwks.json",
        summary="OIDC RS256 公钥集 (JWKS)",
    )
    async def jwks_endpoint() -> dict[str, Any]:
        _kid, _priv, jwk = oidc_service.get_oidc_rsa_key()
        return {"keys": [jwk]}

    @router.get(
        "/authorize",
        summary="OIDC 授权入口（已登录用户静默签发授权码秒登；未登录引导钉钉扫码后自动回跳）",
    )
    async def authorize_endpoint(
        request: Request,
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        response_type: str = Query(default="code"),
        scope: str = Query(default="openid profile email"),
        state: str | None = Query(default=None),
        nonce: str | None = Query(default=None),
        code_challenge: str | None = Query(default=None),
        code_challenge_method: str | None = Query(default=None),
        db: AsyncSession = Depends(get_main_db),
    ) -> RedirectResponse:
        client = await oidc_service.validate_authorize_client_and_redirect(
            db,
            client_id=client_id,
            redirect_uri=redirect_uri,
            response_type=response_type,
            scope=scope,
            code_challenge=code_challenge,
        )
        user_id = await _try_resolve_logged_in_user_id(request, db)
        if not user_id:
            # 未登录时跳转到平台统一登录页（钉钉扫码 / 本地直登），登录成功后自动回跳当前 /authorize 请求
            current_target = request.url.path
            if request.url.query:
                current_target = f"{current_target}?{request.url.query}"
            login_url = f"/login?{urlencode({'next': current_target})}"
            return RedirectResponse(url=login_url, status_code=status.HTTP_302_FOUND)

        raw_code = await oidc_service.issue_authorization_code(
            db,
            client=client,
            user_id=user_id,
            redirect_uri=redirect_uri,
            scope=scope,
            nonce=nonce,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            client_ip=_get_client_ip(request),
        )
        cb_params: dict[str, str] = {"code": raw_code}
        if state:
            cb_params["state"] = state
        return RedirectResponse(
            url=_append_query_params(redirect_uri, cb_params),
            status_code=status.HTTP_302_FOUND,
        )

    @router.post(
        "/token",
        summary="OIDC 令牌端点（授权码换取 RS256 id_token 与 access_token，兼容 Basic 与 POST 表单认证）",
    )
    async def token_endpoint(
        request: Request,
        db: AsyncSession = Depends(get_main_db),
    ) -> JSONResponse:
        raw_body = (await request.body()).decode("utf-8", errors="ignore")
        content_type = (request.headers.get("content-type") or "").lower()
        fields: dict[str, str] = {}
        if "application/json" in content_type and raw_body.strip():
            import json

            try:
                parsed_json = json.loads(raw_body)
                if isinstance(parsed_json, dict):
                    fields = {str(k): str(v) for k, v in parsed_json.items() if v is not None}
            except ValueError:
                fields = {}
        else:
            for k, v in parse_qsl(raw_body, keep_blank_values=True):
                fields[k] = v

        grant_type = (fields.get("grant_type") or "authorization_code").strip()
        code = (fields.get("code") or "").strip()
        redirect_uri = (fields.get("redirect_uri") or "").strip()
        client_id = fields.get("client_id")
        client_secret = fields.get("client_secret")
        code_verifier = fields.get("code_verifier")

        if grant_type != "authorization_code":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="unsupported_grant_type: 仅支持 authorization_code",
            )
        basic_cid, basic_secret = _extract_basic_client_credentials(request)
        eff_cid = (basic_cid or client_id or "").strip()
        eff_secret = basic_secret or client_secret
        if not eff_cid or not code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="invalid_request: 缺少 client_id 或 code",
            )
        issuer = oidc_service.resolve_oidc_issuer(
            request, mount_prefix=_mount_prefix_for(request)
        )
        token_payload = await oidc_service.exchange_code_for_tokens(
            db,
            issuer=issuer,
            client_id=eff_cid,
            client_secret=eff_secret,
            code=code,
            redirect_uri=redirect_uri,
            code_verifier=code_verifier,
            client_ip=_get_client_ip(request),
        )
        return JSONResponse(
            content=token_payload,
            headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
        )

    @router.api_route(
        "/userinfo",
        methods=["GET", "POST"],
        summary="OIDC UserInfo 端点（返回 preferred_username 全拼账号、姓名、邮箱与部门组）",
    )
    async def userinfo_endpoint(
        request: Request,
        db: AsyncSession = Depends(get_main_db),
    ) -> dict[str, Any]:
        auth_header = (request.headers.get("authorization") or "").strip()
        if not auth_header.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="缺少有效的 Bearer access_token",
            )
        bearer = auth_header[7:].strip()
        return await oidc_service.resolve_userinfo_from_access_token(
            db,
            bearer_token=bearer,
            client_ip=_get_client_ip(request),
        )

    return router


oidc_api_router = build_oidc_public_router("/api/oidc")
oidc_short_router = build_oidc_public_router("/oidc")

# ==================== 管理面 API（OIDC 多应用接入中心 & 群晖账号同步） ====================

oidc_admin_router = APIRouter(prefix="/api/oidc-admin", tags=["oidc-admin"])


@oidc_admin_router.get(
    "/overview",
    response_model=OidcOverviewResponse,
    summary="获取公共 OIDC 身份中台配置概览、发现地址与群晖同步状态",
)
async def get_oidc_overview(
    request: Request,
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcOverviewResponse:
    issuer = oidc_service.resolve_oidc_issuer(request, mount_prefix="/api/oidc")
    disc = oidc_service.build_discovery_document(issuer)
    kid, _priv, _jwk = oidc_service.get_oidc_rsa_key()

    client_stats = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_clients,
                    COUNT(*) FILTER (WHERE is_enabled) AS enabled_clients
                FROM oidc_clients
                """
            )
        )
    ).mappings().one()

    from datetime import timedelta

    logins_24h = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM oidc_login_audits
                    WHERE event_type = 'token_exchanged'
                      AND created_at >= :since
                    """
                ),
                {"since": utc_now_naive() - timedelta(hours=24)},
            )
        ).scalar_one()
        or 0
    )

    user_stats = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_u,
                    COUNT(*) FILTER (WHERE is_active) AS active_u,
                    COUNT(*) FILTER (WHERE nas_username IS NOT NULL AND nas_username <> '') AS nas_u
                FROM sys_users
                """
            )
        )
    ).mappings().one()

    return OidcOverviewResponse(
        issuer=issuer,
        discovery_url=f"{issuer}/.well-known/openid-configuration",
        jwks_url=disc["jwks_uri"],
        authorization_endpoint=disc["authorization_endpoint"],
        token_endpoint=disc["token_endpoint"],
        userinfo_endpoint=disc["userinfo_endpoint"],
        rsa_kid=kid,
        total_clients=int(client_stats["total_clients"] or 0),
        enabled_clients=int(client_stats["enabled_clients"] or 0),
        total_logins_24h=logins_24h,
        synology_mode=(settings.SYNOLOGY_MODE or "mock").strip().lower(),
        synology_base_url=settings.SYNOLOGY_BASE_URL.strip(),
        synology_configured=bool(
            settings.SYNOLOGY_BASE_URL.strip()
            and settings.SYNOLOGY_API_ACCOUNT.strip()
            and settings.SYNOLOGY_API_PASSWORD
        ),
        synology_project_root=settings.SYNOLOGY_PROJECT_ROOT.strip() or "/PROJ_项目交付主库",
        users_total=int(user_stats["total_u"] or 0),
        users_active=int(user_stats["active_u"] or 0),
        users_with_nas_username=int(user_stats["nas_u"] or 0),
    )


@oidc_admin_router.get(
    "/clients",
    response_model=OidcClientListResponse,
    summary="列出所有已注册的 OIDC 接入应用（群晖 NAS / WeKnora / Grafana 等）",
)
async def list_clients_endpoint(
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcClientListResponse:
    items = await oidc_service.list_oidc_clients(db)
    return OidcClientListResponse(
        items=[OidcClientItem(**item) for item in items],
        total=len(items),
    )


@oidc_admin_router.post(
    "/clients",
    response_model=OidcClientSecretResponse,
    summary="新增 OIDC 接入应用并返回一次性明文 client_secret",
)
async def create_client_endpoint(
    payload: OidcClientCreateRequest,
    request: Request,
    admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcClientSecretResponse:
    client, raw_secret = await oidc_service.create_oidc_client(
        db,
        app_name=payload.app_name,
        client_id=payload.client_id,
        app_category=payload.app_category,
        description=payload.description,
        redirect_uris=payload.redirect_uris,
        allowed_scopes=payload.allowed_scopes,
        username_claim_strategy=payload.username_claim_strategy,
        email_domain=payload.email_domain,
        require_pkce=payload.require_pkce,
        auto_consent=payload.auto_consent,
        is_enabled=payload.is_enabled,
        operator_id=str(admin.get("name") or admin.get("id") or "admin"),
    )
    issuer = oidc_service.resolve_oidc_issuer(request, mount_prefix="/api/oidc")
    return OidcClientSecretResponse(
        client=OidcClientItem(**client),
        client_secret=raw_secret,
        discovery_url=f"{issuer}/.well-known/openid-configuration",
        issuer=issuer,
        message=f"OIDC 应用「{client['app_name']}」创建成功，请立即复制保存 client_secret（后续不可再次查看）。",
    )


@oidc_admin_router.patch(
    "/clients/{record_id}",
    response_model=OidcClientItem,
    summary="更新 OIDC 接入应用配置（回调地址、账号映射策略、启停状态）",
)
async def update_client_endpoint(
    record_id: str,
    payload: OidcClientUpdateRequest,
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcClientItem:
    updated = await oidc_service.update_oidc_client(
        db,
        record_id,
        payload.model_dump(exclude_unset=True),
    )
    return OidcClientItem(**updated)


@oidc_admin_router.post(
    "/clients/{record_id}/rotate-secret",
    response_model=OidcClientSecretResponse,
    summary="轮换 OIDC 应用密钥并返回新明文 client_secret",
)
async def rotate_secret_endpoint(
    record_id: str,
    request: Request,
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcClientSecretResponse:
    client, raw_secret = await oidc_service.rotate_oidc_client_secret(db, record_id)
    issuer = oidc_service.resolve_oidc_issuer(request, mount_prefix="/api/oidc")
    return OidcClientSecretResponse(
        client=OidcClientItem(**client),
        client_secret=raw_secret,
        discovery_url=f"{issuer}/.well-known/openid-configuration",
        issuer=issuer,
        message=f"已轮换「{client['app_name']}」的 client_secret，旧密钥已失效，请同步更新客户端配置。",
    )


@oidc_admin_router.delete(
    "/clients/{record_id}",
    summary="删除 OIDC 接入应用",
)
async def delete_client_endpoint(
    record_id: str,
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    await oidc_service.delete_oidc_client(db, record_id)
    return {"ok": True, "message": "已删除 OIDC 应用配置"}


@oidc_admin_router.get(
    "/audits",
    response_model=OidcAuditListResponse,
    summary="查看公共 OIDC 单点登录审计日志",
)
async def list_audits_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    client_id: str | None = Query(default=None),
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> OidcAuditListResponse:
    items = await oidc_service.list_oidc_audits(db, limit=limit, client_id=client_id)
    return OidcAuditListResponse(
        items=[OidcAuditLogItem(**item) for item in items],
        total=len(items),
    )


@oidc_admin_router.get(
    "/nas/users",
    response_model=NasUserMappingListResponse,
    summary="查看员工全拼群晖账号 (nas_username) 与部门组映射表",
)
async def list_nas_users_endpoint(
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> NasUserMappingListResponse:
    data = await synology_sync_service.list_nas_user_mappings(db)
    return NasUserMappingListResponse(
        items=[NasUserMappingItem(**i) for i in data["items"]],
        total=data["total"],
        missing_nas_username_count=data["missing_nas_username_count"],
    )


@oidc_admin_router.post(
    "/nas/backfill-usernames",
    response_model=NasBackfillUsernamesResponse,
    summary="一键为全体在职员工补齐规范化全拼 nas_username（内置多音字词典 + 重名追加工号）",
)
async def backfill_nas_usernames_endpoint(
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> NasBackfillUsernamesResponse:
    res = await backfill_nas_usernames(db, overwrite_existing=False)
    return NasBackfillUsernamesResponse(
        total_users=res["total_users"],
        updated_count=res["updated_count"],
        samples=res["samples"],
        message=f"已完成全拼账号检查（共 {res['total_users']} 人，本次新补齐 {res['updated_count']} 人）。",
    )


@oidc_admin_router.post(
    "/nas/sync-accounts",
    response_model=NasAccountSyncResponse,
    summary="触发钉钉通讯录 → 群晖 NAS 账号与部门组同步（支持 dry_run 预演与离职停权）",
)
async def sync_nas_accounts_endpoint(
    payload: NasAccountSyncRequest,
    admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> NasAccountSyncResponse:
    res = await synology_sync_service.sync_dingtalk_users_to_synology(
        db,
        dry_run=payload.dry_run,
        operator_id=str(admin.get("name") or admin.get("id") or "admin"),
    )
    return NasAccountSyncResponse(**res)


@oidc_admin_router.post(
    "/nas/projects/init-dirs",
    response_model=NasProjectInitDirsResponse,
    summary="按需在群晖 PROJ_项目交付主库 下为新项目一键创建 5 大标准子目录",
)
async def init_nas_project_dirs_endpoint(
    payload: NasProjectInitDirsRequest,
    admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> NasProjectInitDirsResponse:
    res = await synology_sync_service.init_synology_project_dirs(
        db,
        business_line=payload.business_line,
        project_code=payload.project_code,
        project_name=payload.project_name,
        operator_id=str(admin.get("name") or admin.get("id") or "admin"),
    )
    return NasProjectInitDirsResponse(**res)


@oidc_admin_router.get(
    "/nas/sync-logs",
    response_model=NasSyncLogListResponse,
    summary="查看群晖账号同步与项目建档审计日志",
)
async def list_nas_sync_logs_endpoint(
    limit: int = Query(default=30, ge=1, le=100),
    _admin: dict[str, Any] = Depends(require_roles("admin", "it_admin")),
    db: AsyncSession = Depends(get_main_db),
) -> NasSyncLogListResponse:
    items = await synology_sync_service.list_nas_sync_logs(db, limit=limit)
    return NasSyncLogListResponse(
        items=[NasSyncLogItem(**i) for i in items],
        total=len(items),
    )
