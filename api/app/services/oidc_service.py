"""企业公共 OIDC 1.0 Identity Provider 核心服务（钉钉登录转标准 OIDC 协议适配）。

支持：
- RS256 非对称密钥管理 + 标准 JWKS (RFC 7517) + Discovery (OIDC Core 1.0)
- OAuth2 Authorization Code + PKCE (S256 / plain) + nonce 防重放
- Token 端点同时支持 HTTP Basic Auth (client_secret_basic) 与表单体 (client_secret_post)
- 实时校验 sys_users.is_active（员工离职立即阻断 OIDC 签发与 UserInfo 查询）
- 多应用 client_id 注册表与统一登录审计（群晖 DSM 7.x / WeKnora / Grafana / GitLab 通用）
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password, utc_now_naive, verify_password
from app.services.nas_username_service import (
    chinese_name_to_pinyin_account,
    sanitize_account_token,
)

logger = logging.getLogger("ironman.oidc")

_CACHED_RSA_KEY: tuple[str, rsa.RSAPrivateKey, dict[str, Any]] | None = None


def _b64url_uint(val: int) -> str:
    length = (val.bit_length() + 7) // 8
    raw = val.to_bytes(length, byteorder="big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _compute_jwk_and_kid(private_key: rsa.RSAPrivateKey) -> tuple[str, dict[str, Any]]:
    pub = private_key.public_key()
    pub_der = pub.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    kid = hashlib.sha256(pub_der).hexdigest()[:16]
    pub_nums = pub.public_numbers()
    jwk = {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": kid,
        "n": _b64url_uint(pub_nums.n),
        "e": _b64url_uint(pub_nums.e),
    }
    return kid, jwk


def get_oidc_rsa_key() -> tuple[str, rsa.RSAPrivateKey, dict[str, Any]]:
    """加载或幂等生成持久化 RSA-2048 密钥对，返回 (kid, private_key, public_jwk)。"""
    global _CACHED_RSA_KEY
    if _CACHED_RSA_KEY is not None:
        return _CACHED_RSA_KEY

    pem_env = (settings.OIDC_RSA_PRIVATE_KEY_PEM or "").strip()
    if pem_env:
        pem_bytes = pem_env.replace("\\n", "\n").encode("utf-8")
        private_key = serialization.load_pem_private_key(pem_bytes, password=None)
        if not isinstance(private_key, rsa.RSAPrivateKey):
            raise RuntimeError("OIDC_RSA_PRIVATE_KEY_PEM 必须是 RSA 私钥")
        kid, jwk = _compute_jwk_and_kid(private_key)
        _CACHED_RSA_KEY = (kid, private_key, jwk)
        return _CACHED_RSA_KEY

    key_path = Path(settings.OIDC_RSA_PRIVATE_KEY_PATH or "data/oidc_rsa_private.pem")
    if not key_path.is_absolute():
        key_path = Path(__file__).resolve().parents[2] / key_path

    key_path.parent.mkdir(parents=True, exist_ok=True)
    if not key_path.is_file():
        private_key_new = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem_bytes = private_key_new.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        # 原子排他创建（O_CREAT | O_EXCL）：确保 Uvicorn --workers 2+ 并发启动时仅写入同一把密钥，绝不产生多 kid 分裂
        try:
            fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.write(fd, pem_bytes)
                os.fsync(fd)
            finally:
                os.close(fd)
            logger.info("已原子生成 OIDC RS256 持久化私钥文件: %s", key_path)
        except FileExistsError:
            logger.info("检测到同节点其他 Worker 已生成 OIDC 私钥，直接复用: %s", key_path)

    # 统一从磁盘读取最终胜出的那一把私钥，保证多进程 100% 一致
    raw_pem = key_path.read_bytes()
    if not raw_pem:
        # 极罕见并发窗口：另一进程刚 open 尚未 fsync，短暂等待后重读
        import time

        time.sleep(0.1)
        raw_pem = key_path.read_bytes()
    private_key = serialization.load_pem_private_key(raw_pem, password=None)
    if not isinstance(private_key, rsa.RSAPrivateKey):
        raise TypeError(f"{key_path} 不是有效的 RSA 私钥文件")

    kid, jwk = _compute_jwk_and_kid(private_key)
    _CACHED_RSA_KEY = (kid, private_key, jwk)
    return _CACHED_RSA_KEY


def resolve_oidc_issuer(request: Request, *, mount_prefix: str = "/api/oidc") -> str:
    """推导 OIDC Issuer URL：优先使用 OIDC_ISSUER，否则基于内网 IP/域名请求头动态拼接。"""
    configured = (settings.OIDC_ISSUER or "").strip().rstrip("/")
    if configured:
        return configured

    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if fwd_host:
        scheme = fwd_proto or request.url.scheme or "http"
        return f"{scheme}://{fwd_host}{mount_prefix}"

    host = (request.headers.get("host") or "").strip()
    if host:
        scheme = fwd_proto or request.url.scheme or "http"
        return f"{scheme}://{host}{mount_prefix}"

    base = str(request.base_url).rstrip("/")
    return f"{base}{mount_prefix}"


def build_discovery_document(issuer: str) -> dict[str, Any]:
    iss = issuer.rstrip("/")
    return {
        "issuer": iss,
        "authorization_endpoint": f"{iss}/authorize",
        "token_endpoint": f"{iss}/token",
        "userinfo_endpoint": f"{iss}/userinfo",
        "jwks_uri": f"{iss}/jwks.json",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "scopes_supported": ["openid", "profile", "email", "groups"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_basic",
            "client_secret_post",
        ],
        "code_challenge_methods_supported": ["S256", "plain"],
        "claims_supported": [
            "sub",
            "iss",
            "aud",
            "exp",
            "iat",
            "nonce",
            "preferred_username",
            "name",
            "email",
            "email_verified",
            "dept_name",
            "dept_path",
            "job_number",
            "groups",
        ],
    }


def _parse_json_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except ValueError:
            return []
    return []


def _serialize_client_row(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "client_id": str(row["client_id"]),
        "app_name": str(row["app_name"]),
        "app_category": str(row["app_category"] or "general"),
        "description": row["description"],
        "redirect_uris": _parse_json_list(row["redirect_uris"]),
        "allowed_scopes": _parse_json_list(row["allowed_scopes"]),
        "username_claim_strategy": str(row["username_claim_strategy"] or "nas_username"),
        "email_domain": str(row["email_domain"] or settings.OIDC_EMAIL_DOMAIN or "ironman.local"),
        "require_pkce": bool(row["require_pkce"]),
        "auto_consent": bool(row["auto_consent"]),
        "is_enabled": bool(row["is_enabled"]),
        "created_by": row["created_by"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }


async def write_oidc_audit(
    db: AsyncSession,
    *,
    client_id: str,
    app_name: str,
    event_type: str,
    user_id: str | None = None,
    username_claim: str | None = None,
    user_name: str | None = None,
    client_ip: str | None = None,
    detail: str | None = None,
) -> None:
    await db.execute(
        text(
            """
            INSERT INTO oidc_login_audits (
                id, client_id, app_name, user_id, username_claim, user_name,
                event_type, client_ip, detail, created_at
            ) VALUES (
                :id, :client_id, :app_name, :user_id, :username_claim, :user_name,
                :event_type, :client_ip, :detail, :now
            )
            """
        ),
        {
            "id": f"oidca-{uuid.uuid4().hex[:22]}",
            "client_id": client_id[:128],
            "app_name": (app_name or "")[:128],
            "user_id": user_id,
            "username_claim": (username_claim or "")[:128] or None,
            "user_name": (user_name or "")[:128] or None,
            "event_type": event_type[:32],
            "client_ip": (client_ip or "")[:64] or None,
            "detail": (detail or "")[:500] or None,
            "now": utc_now_naive(),
        },
    )


async def get_enabled_client_by_client_id(
    db: AsyncSession, client_id: str
) -> dict[str, Any] | None:
    row = (
        await db.execute(
            text("SELECT * FROM oidc_clients WHERE client_id = :cid LIMIT 1"),
            {"cid": client_id.strip()},
        )
    ).mappings().first()
    if row is None or not bool(row["is_enabled"]):
        return None
    data = _serialize_client_row(row)
    data["client_secret_hash"] = str(row["client_secret_hash"])
    return data


async def validate_authorize_client_and_redirect(
    db: AsyncSession,
    *,
    client_id: str,
    redirect_uri: str,
    response_type: str,
    scope: str,
    code_challenge: str | None = None,
) -> dict[str, Any]:
    if response_type != "code":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持标准授权码模式 (response_type=code)",
        )
    client = await get_enabled_client_by_client_id(db, client_id)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"未注册或已停用的 OIDC 客户端: {client_id}",
        )
    allowed_redirects = client["redirect_uris"]
    if redirect_uri not in allowed_redirects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="redirect_uri 未在应用白名单中注册，请检查 OIDC 应用配置",
        )
    if client["require_pkce"] and not (code_challenge and code_challenge.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前客户端强制启用了 PKCE，缺少 code_challenge 参数",
        )
    req_scopes = [s.strip() for s in (scope or "openid").split() if s.strip()]
    if "openid" not in req_scopes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC 授权请求必须包含 openid scope",
        )
    return client


async def _load_oidc_user_claims(
    db: AsyncSession,
    *,
    user_id: str,
    client: dict[str, Any],
) -> dict[str, Any]:
    row = (
        await db.execute(
            text(
                """
                SELECT u.id, u.auth_type, u.username, u.union_id, u.dingtalk_userid,
                       u.name, u.job_number, u.nas_username, u.title, u.is_active,
                       d.name AS dept_name, d.dept_path
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                WHERE u.id = :uid
                LIMIT 1
                """
            ),
            {"uid": user_id},
        )
    ).mappings().first()

    if row is None or not bool(row["is_active"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="该员工账号不存在或已在钉钉离职停用，OIDC 拒绝签发令牌",
        )

    role_rows = (
        await db.execute(
            text("SELECT role_code FROM sys_user_roles WHERE user_id = :uid ORDER BY role_code ASC"),
            {"uid": user_id},
        )
    ).scalars().all()
    roles = [str(r).strip() for r in role_rows if str(r).strip()] or ["member"]

    nas_username = str(row["nas_username"] or "").strip().lower()
    if not nas_username:
        if str(row["auth_type"]) == "local" and row["username"]:
            nas_username = sanitize_account_token(str(row["username"]))
        else:
            nas_username = chinese_name_to_pinyin_account(
                str(row["name"] or ""),
                fallback=str(row["username"] or row["job_number"] or user_id),
            )

    strategy = str(client.get("username_claim_strategy") or "nas_username")
    if strategy == "job_number" and row["job_number"]:
        preferred = str(row["job_number"]).strip()
    elif strategy == "username" and row["username"]:
        preferred = str(row["username"]).strip()
    elif strategy == "union_id" and row["union_id"]:
        preferred = str(row["union_id"]).strip()
    else:
        preferred = nas_username

    email_domain = str(client.get("email_domain") or settings.OIDC_EMAIL_DOMAIN or "ironman.local").strip()
    email_local = sanitize_account_token(preferred) or sanitize_account_token(nas_username) or "user"
    dept_name = str(row["dept_name"] or "").strip() or None
    groups = list(roles)
    if dept_name:
        groups.append(f"GRP_Dept_{dept_name}")

    return {
        "sub": str(row["id"]),
        "preferred_username": preferred,
        "username": preferred,
        "name": str(row["name"] or preferred),
        "email": f"{email_local}@{email_domain}",
        "email_verified": True,
        "dept_name": dept_name,
        "dept_path": str(row["dept_path"] or "").strip() or None,
        "job_number": str(row["job_number"] or "").strip() or None,
        "title": str(row["title"] or "").strip() or None,
        "groups": groups,
    }


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def issue_authorization_code(
    db: AsyncSession,
    *,
    client: dict[str, Any],
    user_id: str,
    redirect_uri: str,
    scope: str,
    nonce: str | None = None,
    code_challenge: str | None = None,
    code_challenge_method: str | None = None,
    client_ip: str | None = None,
) -> str:
    # 签发授权码前实时校验员工在职状态并计算目标用户名映射
    try:
        claims = await _load_oidc_user_claims(db, user_id=user_id, client=client)
    except HTTPException as exc:
        await write_oidc_audit(
            db,
            client_id=client["client_id"],
            app_name=client["app_name"],
            user_id=user_id,
            event_type="denied_inactive",
            client_ip=client_ip,
            detail=str(exc.detail),
        )
        await db.commit()
        raise

    raw_code = f"imcode_{secrets.token_urlsafe(32)}"
    code_hash = _sha256_hex(raw_code)
    now = utc_now_naive()
    ttl = max(30, min(300, int(settings.OIDC_CODE_EXPIRE_SECONDS or 120)))
    expires_at = now + timedelta(seconds=ttl)

    # 顺手清理超过 1 小时的过期授权码，保持表轻量
    await db.execute(
        text("DELETE FROM oidc_auth_codes WHERE expires_at < :old_cutoff"),
        {"old_cutoff": now - timedelta(hours=1)},
    )
    await db.execute(
        text(
            """
            INSERT INTO oidc_auth_codes (
                code_hash, client_id, user_id, redirect_uri, scope,
                nonce, code_challenge, code_challenge_method, expires_at, created_at
            ) VALUES (
                :code_hash, :client_id, :user_id, :redirect_uri, :scope,
                :nonce, :code_challenge, :code_challenge_method, :expires_at, :now
            )
            """
        ),
        {
            "code_hash": code_hash,
            "client_id": client["client_id"],
            "user_id": user_id,
            "redirect_uri": redirect_uri,
            "scope": (scope or "openid profile email")[:256],
            "nonce": (nonce or "")[:256] or None,
            "code_challenge": (code_challenge or "")[:256] or None,
            "code_challenge_method": (code_challenge_method or "")[:16] or None,
            "expires_at": expires_at,
            "now": now,
        },
    )
    await write_oidc_audit(
        db,
        client_id=client["client_id"],
        app_name=client["app_name"],
        user_id=user_id,
        username_claim=claims["preferred_username"],
        user_name=claims["name"],
        event_type="authorize_issued",
        client_ip=client_ip,
        detail=f"redirect_uri={redirect_uri}",
    )
    await db.commit()
    return raw_code


def _verify_pkce(code_verifier: str | None, code_challenge: str, method: str | None) -> bool:
    if not code_verifier:
        return False
    m = (method or "plain").upper()
    if m == "S256":
        digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
        computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return secrets.compare_digest(computed, code_challenge)
    if m == "PLAIN":
        return secrets.compare_digest(code_verifier, code_challenge)
    return False


async def exchange_code_for_tokens(
    db: AsyncSession,
    *,
    issuer: str,
    client_id: str,
    client_secret: str | None,
    code: str,
    redirect_uri: str,
    code_verifier: str | None = None,
    client_ip: str | None = None,
) -> dict[str, Any]:
    client = await get_enabled_client_by_client_id(db, client_id)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_client: 未注册或已停用的 OIDC 客户端",
        )
    if not client_secret or not verify_password(client_secret, client["client_secret_hash"]):
        await write_oidc_audit(
            db,
            client_id=client_id,
            app_name=client["app_name"],
            event_type="denied_invalid",
            client_ip=client_ip,
            detail="client_secret 校验失败",
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_client: client_secret 校验失败",
        )

    code_hash = _sha256_hex(code.strip())
    now = utc_now_naive()
    code_row = (
        await db.execute(
            text(
                """
                UPDATE oidc_auth_codes
                SET used_at = :now
                WHERE code_hash = :code_hash
                  AND client_id = :client_id
                  AND used_at IS NULL
                  AND expires_at >= :now
                RETURNING user_id, redirect_uri, scope, nonce, code_challenge, code_challenge_method
                """
            ),
            {"now": now, "code_hash": code_hash, "client_id": client_id},
        )
    ).mappings().first()

    if code_row is None:
        await write_oidc_audit(
            db,
            client_id=client_id,
            app_name=client["app_name"],
            event_type="denied_invalid",
            client_ip=client_ip,
            detail="授权码无效、已过期或已被重复使用",
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid_grant: 授权码无效、已过期或已被使用",
        )

    if str(code_row["redirect_uri"]) != redirect_uri:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid_grant: redirect_uri 与授权阶段不一致",
        )

    if code_row["code_challenge"] and not _verify_pkce(
        code_verifier,
        str(code_row["code_challenge"]),
        str(code_row["code_challenge_method"] or "plain"),
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invalid_grant: PKCE code_verifier 校验失败",
        )

    user_id = str(code_row["user_id"])
    claims = await _load_oidc_user_claims(db, user_id=user_id, client=client)

    kid, private_key, _jwk = get_oidc_rsa_key()
    now_utc = datetime.now(UTC)
    ttl = max(300, int(settings.OIDC_TOKEN_EXPIRE_SECONDS or 3600))
    exp_ts = int((now_utc + timedelta(seconds=ttl)).timestamp())
    iat_ts = int(now_utc.timestamp())

    id_token_payload: dict[str, Any] = {
        "iss": issuer.rstrip("/"),
        "sub": claims["sub"],
        "aud": client_id,
        "iat": iat_ts,
        "exp": exp_ts,
        "auth_time": iat_ts,
        "preferred_username": claims["preferred_username"],
        "username": claims["preferred_username"],
        "name": claims["name"],
        "email": claims["email"],
        "email_verified": True,
        "dept_name": claims["dept_name"],
        "groups": claims["groups"],
    }
    if code_row["nonce"]:
        id_token_payload["nonce"] = str(code_row["nonce"])

    access_token_payload: dict[str, Any] = {
        "iss": issuer.rstrip("/"),
        "sub": claims["sub"],
        "aud": client_id,
        "client_id": client_id,
        "scope": str(code_row["scope"] or "openid profile email"),
        "token_use": "access_token",
        "iat": iat_ts,
        "exp": exp_ts,
        "jti": uuid.uuid4().hex,
    }

    headers = {"kid": kid, "typ": "JWT"}
    id_token = jwt.encode(id_token_payload, private_key, algorithm="RS256", headers=headers)
    access_token = jwt.encode(access_token_payload, private_key, algorithm="RS256", headers=headers)

    await write_oidc_audit(
        db,
        client_id=client_id,
        app_name=client["app_name"],
        user_id=user_id,
        username_claim=claims["preferred_username"],
        user_name=claims["name"],
        event_type="token_exchanged",
        client_ip=client_ip,
        detail=f"scope={code_row['scope']}",
    )
    await db.commit()

    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": ttl,
        "id_token": id_token,
        "scope": str(code_row["scope"] or "openid profile email"),
    }


async def resolve_userinfo_from_access_token(
    db: AsyncSession,
    *,
    bearer_token: str,
    client_ip: str | None = None,
) -> dict[str, Any]:
    _kid, private_key, _jwk = get_oidc_rsa_key()
    pub_key = private_key.public_key()
    try:
        payload = jwt.decode(
            bearer_token,
            pub_key,
            algorithms=["RS256"],
            options={"verify_aud": False},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"invalid_token: OIDC access_token 无效或已过期 ({exc})",
        ) from exc

    if payload.get("token_use") != "access_token":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_token: 令牌类型不是 access_token",
        )

    client_id = str(payload.get("client_id") or payload.get("aud") or "").strip()
    user_id = str(payload.get("sub") or "").strip()
    client = await get_enabled_client_by_client_id(db, client_id)
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_client: 关联的 OIDC 客户端已停用",
        )
    claims = await _load_oidc_user_claims(db, user_id=user_id, client=client)
    await write_oidc_audit(
        db,
        client_id=client_id,
        app_name=client["app_name"],
        user_id=user_id,
        username_claim=claims["preferred_username"],
        user_name=claims["name"],
        event_type="userinfo_fetched",
        client_ip=client_ip,
    )
    await db.commit()
    return claims


# ==================== 管理面 CRUD（多应用接入中心） ====================

async def list_oidc_clients(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text("SELECT * FROM oidc_clients ORDER BY is_enabled DESC, created_at DESC")
        )
    ).mappings().all()
    return [_serialize_client_row(r) for r in rows]


async def create_oidc_client(
    db: AsyncSession,
    *,
    app_name: str,
    client_id: str | None,
    app_category: str,
    description: str | None,
    redirect_uris: list[str],
    allowed_scopes: list[str],
    username_claim_strategy: str,
    email_domain: str,
    require_pkce: bool,
    auto_consent: bool,
    is_enabled: bool,
    operator_id: str | None,
) -> tuple[dict[str, Any], str]:
    clean_redirects = [u.strip() for u in redirect_uris if u.strip()]
    if not clean_redirects:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="至少需要配置 1 个回调地址 (redirect_uri)",
        )
    clean_scopes = [s.strip() for s in allowed_scopes if s.strip()] or [
        "openid",
        "profile",
        "email",
        "groups",
    ]
    if "openid" not in clean_scopes:
        clean_scopes.insert(0, "openid")

    cid = (client_id or "").strip() or f"ironman-{secrets.token_hex(6)}"
    exists = (
        await db.execute(
            text("SELECT 1 FROM oidc_clients WHERE client_id = :cid LIMIT 1"),
            {"cid": cid},
        )
    ).first()
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"client_id '{cid}' 已存在，请更换标识",
        )

    raw_secret = f"imsec_{secrets.token_urlsafe(32)}"
    secret_hash = hash_password(raw_secret)
    rec_id = f"oidcc-{uuid.uuid4().hex[:20]}"
    now = utc_now_naive()

    await db.execute(
        text(
            """
            INSERT INTO oidc_clients (
                id, client_id, client_secret_hash, app_name, app_category, description,
                redirect_uris, allowed_scopes, username_claim_strategy, email_domain,
                require_pkce, auto_consent, is_enabled, created_by, created_at, updated_at
            ) VALUES (
                :id, :client_id, :secret_hash, :app_name, :app_category, :description,
                CAST(:redirect_uris AS jsonb), CAST(:allowed_scopes AS jsonb),
                :strategy, :email_domain, :require_pkce, :auto_consent, :is_enabled,
                :created_by, :now, :now
            )
            """
        ),
        {
            "id": rec_id,
            "client_id": cid,
            "secret_hash": secret_hash,
            "app_name": app_name.strip(),
            "app_category": app_category,
            "description": (description or "").strip() or None,
            "redirect_uris": json.dumps(clean_redirects, ensure_ascii=False),
            "allowed_scopes": json.dumps(clean_scopes, ensure_ascii=False),
            "strategy": username_claim_strategy,
            "email_domain": (email_domain or "ironman.local").strip(),
            "require_pkce": bool(require_pkce),
            "auto_consent": bool(auto_consent),
            "is_enabled": bool(is_enabled),
            "created_by": operator_id,
            "now": now,
        },
    )
    await db.commit()
    row = (
        await db.execute(text("SELECT * FROM oidc_clients WHERE id = :id"), {"id": rec_id})
    ).mappings().one()
    return _serialize_client_row(row), raw_secret


async def update_oidc_client(
    db: AsyncSession,
    record_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    existing = (
        await db.execute(text("SELECT * FROM oidc_clients WHERE id = :id"), {"id": record_id})
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC 应用不存在")

    set_clauses = ["updated_at = :now"]
    params: dict[str, Any] = {"id": record_id, "now": utc_now_naive()}

    for key in (
        "app_name",
        "app_category",
        "description",
        "username_claim_strategy",
        "email_domain",
        "require_pkce",
        "auto_consent",
        "is_enabled",
    ):
        if key in updates and updates[key] is not None:
            set_clauses.append(f"{key} = :{key}")
            params[key] = updates[key]

    if "redirect_uris" in updates and updates["redirect_uris"] is not None:
        clean_r = [str(u).strip() for u in updates["redirect_uris"] if str(u).strip()]
        if not clean_r:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="回调地址列表不能为空",
            )
        set_clauses.append("redirect_uris = CAST(:redirect_uris AS jsonb)")
        params["redirect_uris"] = json.dumps(clean_r, ensure_ascii=False)

    if "allowed_scopes" in updates and updates["allowed_scopes"] is not None:
        clean_s = [str(s).strip() for s in updates["allowed_scopes"] if str(s).strip()]
        if "openid" not in clean_s:
            clean_s.insert(0, "openid")
        set_clauses.append("allowed_scopes = CAST(:allowed_scopes AS jsonb)")
        params["allowed_scopes"] = json.dumps(clean_s, ensure_ascii=False)

    await db.execute(
        text(f"UPDATE oidc_clients SET {', '.join(set_clauses)} WHERE id = :id"),
        params,
    )
    await db.commit()
    row = (
        await db.execute(text("SELECT * FROM oidc_clients WHERE id = :id"), {"id": record_id})
    ).mappings().one()
    return _serialize_client_row(row)


async def rotate_oidc_client_secret(
    db: AsyncSession, record_id: str
) -> tuple[dict[str, Any], str]:
    existing = (
        await db.execute(text("SELECT * FROM oidc_clients WHERE id = :id"), {"id": record_id})
    ).mappings().first()
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC 应用不存在")

    raw_secret = f"imsec_{secrets.token_urlsafe(32)}"
    await db.execute(
        text(
            "UPDATE oidc_clients SET client_secret_hash = :h, updated_at = :now WHERE id = :id"
        ),
        {"h": hash_password(raw_secret), "now": utc_now_naive(), "id": record_id},
    )
    await db.commit()
    row = (
        await db.execute(text("SELECT * FROM oidc_clients WHERE id = :id"), {"id": record_id})
    ).mappings().one()
    return _serialize_client_row(row), raw_secret


async def delete_oidc_client(db: AsyncSession, record_id: str) -> None:
    res = await db.execute(text("DELETE FROM oidc_clients WHERE id = :id"), {"id": record_id})
    if not res.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC 应用不存在")
    await db.commit()


async def list_oidc_audits(
    db: AsyncSession, *, limit: int = 50, client_id: str | None = None
) -> list[dict[str, Any]]:
    where = "WHERE client_id = :cid" if client_id else ""
    params: dict[str, Any] = {"lim": max(1, min(200, int(limit)))}
    if client_id:
        params["cid"] = client_id
    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, client_id, app_name, user_id, username_claim, user_name,
                       event_type, client_ip, detail, created_at
                FROM oidc_login_audits
                {where}
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            params,
        )
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "client_id": str(r["client_id"]),
            "app_name": str(r["app_name"] or ""),
            "user_id": r["user_id"],
            "username_claim": r["username_claim"],
            "user_name": r["user_name"],
            "event_type": str(r["event_type"]),
            "client_ip": r["client_ip"],
            "detail": r["detail"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else "",
        }
        for r in rows
    ]
