"""个人受控 API 令牌（PAT）签发、哈希校验、吊销与离职自动吊销服务。"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import fetch_active_user_context
from app.core.config import settings
from app.schemas.fde_gateway import PatCreateResponse, PatItem

PAT_PREFIX = "im_pat_"


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def hash_pat_token(plaintext: str) -> str:
    return hashlib.sha256(plaintext.strip().encode("utf-8")).hexdigest()


def _serialize_pat(row: Any, now: datetime | None = None) -> PatItem:
    cur = now or _utc_now_naive()
    revoked_at = row.get("revoked_at")
    expires_at = row.get("expires_at")
    is_active = revoked_at is None and (expires_at is None or expires_at > cur)
    raw_scopes = row.get("scopes") or []
    if isinstance(raw_scopes, str):
        try:
            raw_scopes = json.loads(raw_scopes)
        except ValueError:
            raw_scopes = []
    return PatItem(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        token_prefix=str(row["token_prefix"]),
        scopes=[str(s) for s in raw_scopes],
        expires_at=_iso(expires_at),
        revoked_at=_iso(revoked_at),
        last_used_at=_iso(row.get("last_used_at")),
        last_used_ip=str(row["last_used_ip"]) if row.get("last_used_ip") else None,
        is_active=is_active,
        created_at=_iso(row.get("created_at")) or "",
    )


async def _resolve_pat_owner_user_id(
    db: AsyncSession,
    current_user: dict[str, Any],
) -> str:
    """解析 PAT 归属用户 ID；开发免登模式 dev-admin 若不在 sys_users 中，平滑映射至首个活跃本地管理员。"""
    uid = str(current_user.get("id") or "").strip()
    if uid:
        exists = (
            await db.execute(text("SELECT id FROM sys_users WHERE id = :uid"), {"uid": uid})
        ).scalar_one_or_none()
        if exists:
            return str(exists)

    if current_user.get("auth_mode") == "dev_bypass" and settings.auth_dev_bypass_active:
        admin_row = (
            await db.execute(
                text(
                    """
                    SELECT u.id
                    FROM sys_users u
                    JOIN sys_user_roles r ON r.user_id = u.id
                    WHERE u.is_active = true AND r.role_code = 'admin'
                    ORDER BY u.auth_type DESC, u.id ASC
                    LIMIT 1
                    """
                )
            )
        ).scalar_one_or_none()
        if admin_row:
            return str(admin_row)

        # 若开发库尚未初始化任何管理员行，幂等兜底创建本地 dev-admin
        dev_uid = "dev-admin"
        await db.execute(
            text(
                """
                INSERT INTO sys_users (
                    id, auth_type, username, password_hash, name, is_active, must_change_password
                ) VALUES (
                    :uid, 'local', 'dev-admin', '!dev-bypass-disabled!', 'Dev Admin', true, false
                )
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"uid": dev_uid},
        )
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                VALUES (:uid, 'admin')
                ON CONFLICT (user_id, role_code) DO NOTHING
                """
            ),
            {"uid": dev_uid},
        )
        await db.commit()
        return dev_uid

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="当前用户不存在于系统用户表中，无法签发受控令牌",
    )


async def list_user_pats(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    include_all_for_admin: bool = False,
) -> list[PatItem]:
    is_admin = bool(current_user.get("is_admin"))
    if include_all_for_admin and is_admin:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, user_id, name, token_prefix, scopes,
                           expires_at, revoked_at, last_used_at, last_used_ip, created_at
                    FROM sys_user_api_tokens
                    ORDER BY created_at DESC
                    LIMIT 200
                    """
                )
            )
        ).mappings().all()
    else:
        owner_uid = await _resolve_pat_owner_user_id(db, current_user)
        rows = (
            await db.execute(
                text(
                    """
                    SELECT id, user_id, name, token_prefix, scopes,
                           expires_at, revoked_at, last_used_at, last_used_ip, created_at
                    FROM sys_user_api_tokens
                    WHERE user_id = :uid
                    ORDER BY created_at DESC
                    LIMIT 100
                    """
                ),
                {"uid": owner_uid},
            )
        ).mappings().all()

    now = _utc_now_naive()
    return [_serialize_pat(r, now=now) for r in rows]


async def create_user_pat(
    db: AsyncSession,
    *,
    current_user: dict[str, Any],
    name: str,
    scopes: list[str],
    expires_in_days: int = 90,
) -> PatCreateResponse:
    owner_uid = await _resolve_pat_owner_user_id(db, current_user)
    clean_scopes = sorted({str(s).strip() for s in scopes if str(s).strip()})
    if not clean_scopes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="至少选择一个令牌 Scope")

    raw_secret = f"{PAT_PREFIX}{secrets.token_urlsafe(32)}"
    token_prefix = raw_secret[:12]  # e.g. im_pat_xxxxx（仅展示前 12 位标识，完整哈希存库）
    token_hash = hash_pat_token(raw_secret)
    token_id = f"pat-{uuid.uuid4().hex[:16]}"
    now = _utc_now_naive()
    expires_at = now + timedelta(days=max(1, min(365, int(expires_in_days))))

    await db.execute(
        text(
            """
            INSERT INTO sys_user_api_tokens (
                id, user_id, name, token_prefix, token_hash,
                scopes, expires_at, created_at, updated_at
            ) VALUES (
                :id, :user_id, :name, :token_prefix, :token_hash,
                CAST(:scopes AS jsonb), :expires_at, :now, :now
            )
            """
        ),
        {
            "id": token_id,
            "user_id": owner_uid,
            "name": name.strip(),
            "token_prefix": token_prefix,
            "token_hash": token_hash,
            "scopes": json.dumps(clean_scopes, ensure_ascii=False),
            "expires_at": expires_at,
            "now": now,
        },
    )
    await db.commit()

    row = (
        await db.execute(
            text(
                """
                SELECT id, user_id, name, token_prefix, scopes,
                       expires_at, revoked_at, last_used_at, last_used_ip, created_at
                FROM sys_user_api_tokens
                WHERE id = :id
                """
            ),
            {"id": token_id},
        )
    ).mappings().one()
    return PatCreateResponse(
        token=_serialize_pat(row, now=now),
        plaintext_token=raw_secret,
    )


async def revoke_user_pat(
    db: AsyncSession,
    *,
    token_id: str,
    current_user: dict[str, Any],
) -> PatItem:
    row = (
        await db.execute(
            text(
                """
                SELECT id, user_id, name, token_prefix, scopes,
                       expires_at, revoked_at, last_used_at, last_used_ip, created_at
                FROM sys_user_api_tokens
                WHERE id = :id
                """
            ),
            {"id": token_id},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="受控令牌不存在")

    is_admin = bool(current_user.get("is_admin"))
    owner_uid = await _resolve_pat_owner_user_id(db, current_user)
    if not is_admin and str(row["user_id"]) != owner_uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权吊销他人的受控令牌")

    now = _utc_now_naive()
    await db.execute(
        text(
            """
            UPDATE sys_user_api_tokens
            SET revoked_at = COALESCE(revoked_at, :now),
                updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": token_id, "now": now},
    )
    await db.commit()

    updated = (
        await db.execute(
            text(
                """
                SELECT id, user_id, name, token_prefix, scopes,
                       expires_at, revoked_at, last_used_at, last_used_ip, created_at
                FROM sys_user_api_tokens
                WHERE id = :id
                """
            ),
            {"id": token_id},
        )
    ).mappings().one()
    return _serialize_pat(updated, now=now)


async def revoke_tokens_for_inactive_users(db: AsyncSession) -> int:
    """钉钉离职同步停用员工后，自动吊销全部已停用用户的活跃 PAT。"""
    now = _utc_now_naive()
    res = await db.execute(
        text(
            """
            UPDATE sys_user_api_tokens t
            SET revoked_at = :now,
                updated_at = :now
            FROM sys_users u
            WHERE t.user_id = u.id
              AND u.is_active = false
              AND t.revoked_at IS NULL
            """
        ),
        {"now": now},
    )
    return int(res.rowcount or 0)


def extract_pat_from_request(request: Request) -> str | None:
    """支持标准 Authorization: Bearer <PAT> 与 Anthropic SDK 常用的 X-API-Key: <PAT>。"""
    auth = (request.headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        tok = auth[7:].strip()
        if tok:
            return tok
    x_api_key = (request.headers.get("x-api-key") or "").strip()
    if x_api_key:
        return x_api_key
    return None


async def authenticate_pat_user(
    db: AsyncSession,
    *,
    request: Request,
    required_scope: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """校验个人 PAT（哈希、未吊销、未过期、Scope 命中、用户在职）并注入完整行级 RBAC 上下文。"""
    plaintext = extract_pat_from_request(request)
    if not plaintext:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少个人受控令牌（请在 Authorization: Bearer 或 X-API-Key 中提供 PAT）",
        )

    thash = hash_pat_token(plaintext)
    row = (
        await db.execute(
            text(
                """
                SELECT id, user_id, name, token_prefix, scopes, expires_at, revoked_at
                FROM sys_user_api_tokens
                WHERE token_hash = :thash
                """
            ),
            {"thash": thash},
        )
    ).mappings().first()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的个人受控令牌（PAT 不存在）",
        )

    now = _utc_now_naive()
    if row.get("revoked_at") is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="该受控令牌已被吊销（或因离职自动失效）",
        )
    if row.get("expires_at") is not None and row["expires_at"] <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="该受控令牌已过期，请在平台重新签发",
        )

    raw_scopes = row.get("scopes") or []
    if isinstance(raw_scopes, str):
        try:
            raw_scopes = json.loads(raw_scopes)
        except ValueError:
            raw_scopes = []
    scope_set = {str(s).strip() for s in raw_scopes}
    if required_scope not in scope_set:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"令牌权限不足：缺少所需 Scope '{required_scope}'",
        )

    # 校验用户仍在职并加载 100% 一致的行级 RBAC 上下文
    user_ctx = await fetch_active_user_context(db, str(row["user_id"]))

    client_ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "")
    )[:64]
    await db.execute(
        text(
            """
            UPDATE sys_user_api_tokens
            SET last_used_at = :now,
                last_used_ip = :ip,
                updated_at = :now
            WHERE id = :id
            """
        ),
        {"id": str(row["id"]), "now": now, "ip": client_ip or None},
    )
    await db.commit()

    return user_ctx, {
        "token_id": str(row["id"]),
        "token_name": str(row["name"]),
        "token_prefix": str(row["token_prefix"]),
        "scopes": sorted(scope_set),
    }
