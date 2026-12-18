import base64
import hashlib
import hmac
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import HTTPException, Response, status

from app.core.config import settings

_SCRYPT_N = 16384  # 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 64
_DUMMY_SALT = b"ironman-constant-dummy-salt-16b!"


def utc_now_naive() -> datetime:
    """统一返回无时区 UTC 时间，对齐 PostgreSQL TIMESTAMP WITHOUT TIME ZONE。"""
    return datetime.now(UTC).replace(tzinfo=None)


def hash_password(plain_password: str) -> str:
    """使用 Python 3.12 标准库 hashlib.scrypt + 16 字节随机盐生成密码哈希（零 passlib 依赖）。"""
    if not plain_password:
        raise ValueError("密码不能为空")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        plain_password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(plain_password: str, password_hash: str | None) -> bool:
    """解析 scrypt 哈希并使用 hmac.compare_digest 做恒定时间比对。"""
    if not plain_password or not password_hash:
        return False
    parts = password_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected_dk = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        actual_dk = hashlib.scrypt(
            plain_password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected_dk),
        )
        return hmac.compare_digest(actual_dk, expected_dk)
    except (ValueError, TypeError, OverflowError):
        return False


def dummy_verify_password(plain_password: str) -> None:
    """账号不存在时执行同等开销的 scrypt 计算，防止通过响应耗时枚举本地管理员用户名。"""
    hashlib.scrypt(
        (plain_password or "dummy").encode("utf-8"),
        salt=_DUMMY_SALT,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )


def _get_jwt_secret() -> str:
    secret = settings.AUTH_JWT_SECRET.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="平台尚未配置 AUTH_JWT_SECRET，无法签发或验证会话令牌",
        )
    if settings.NODE_ENV == "production" and (
        secret.startswith(("dev-only-", "replace-with-", "REPLACE_ME_"))
        or len(secret) < 24
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="生产环境必须配置至少 24 位的高强度 AUTH_JWT_SECRET，严禁使用默认开发占位密钥",
        )
    return secret


def create_access_token(
    *,
    user_id: str,
    auth_type: str,
    name: str,
    expire_hours: int | None = None,
) -> tuple[str, int]:
    """签发平台统一 JWT（钉钉员工与本地管理员共用同一签发与载荷结构）。"""
    secret = _get_jwt_secret()
    hours = max(1, int(expire_hours if expire_hours is not None else settings.AUTH_JWT_EXPIRE_HOURS))
    expires_in = hours * 3600
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "auth_type": auth_type,
        "name": name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, secret, algorithm=settings.AUTH_JWT_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    """校验平台 JWT 签名与过期时间。"""
    secret = _get_jwt_secret()
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[settings.AUTH_JWT_ALGORITHM],
            options={"require": ["sub", "exp"], "verify_signature": True, "verify_exp": True},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录会话已过期，请重新登录",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"无效的访问令牌: {exc}",
        ) from exc
    return claims


def create_oauth_state(ttl_seconds: int = 300) -> str:
    """生成带 HMAC 签名的短期防 CSRF OAuth2 state 参数（默认 5 分钟有效）。"""
    secret = _get_jwt_secret()
    now = datetime.now(UTC)
    payload = {
        "purpose": "dt_oauth_state",
        "nonce": secrets.token_urlsafe(16),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=settings.AUTH_JWT_ALGORITHM)


def verify_oauth_state(state_token: str | None) -> None:
    """校验钉钉 OAuth2 回调 state 参数，防御跨站登录 CSRF。"""
    if not state_token or not state_token.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="缺少防 CSRF 校验参数 state，请重新发起扫码登录",
        )
    secret = _get_jwt_secret()
    try:
        claims = jwt.decode(
            state_token.strip(),
            secret,
            algorithms=[settings.AUTH_JWT_ALGORITHM],
            options={"require": ["purpose", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="扫码登录请求已超时（state 过期），请刷新二维码重试",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="非法的扫码登录 state 参数，拒绝换取令牌",
        ) from exc

    if claims.get("purpose") != "dt_oauth_state":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="state 令牌用途不匹配",
        )


def set_auth_cookie(response: Response, token: str, max_age: int) -> None:
    """写入 HttpOnly; SameSite=Lax 认证 Cookie（Secure 由 COOKIE_SECURE 控制）。"""
    response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=bool(settings.COOKIE_SECURE),
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    """清除认证 Cookie。"""
    response.delete_cookie(
        key=settings.AUTH_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=bool(settings.COOKIE_SECURE),
    )


class LoginRateLimiter:
    """轻量进程内防爆破限流器：按用户名与客户端 IP 统计连续失败次数，超阈值锁定 15 分钟。"""

    def __init__(self) -> None:
        # key -> (fail_count, first_fail_mono, locked_until_mono)
        self._records: dict[str, tuple[int, float, float]] = {}

    def _cleanup_expired(self, now: float) -> None:
        if len(self._records) < 512:
            return
        window = max(60.0, float(settings.AUTH_LOGIN_LOCKOUT_SECONDS))
        expired = [
            k
            for k, (_, first_ts, lock_until) in self._records.items()
            if (lock_until > 0 and now >= lock_until)
            or (lock_until == 0 and (now - first_ts) > window)
        ]
        for k in expired:
            self._records.pop(k, None)

    def check_allowed(self, username: str, client_ip: str) -> None:
        now = time.monotonic()
        self._cleanup_expired(now)
        keys = (f"user:{username.strip().lower()}", f"ip:{client_ip}")
        for key in keys:
            rec = self._records.get(key)
            if rec is None:
                continue
            _, _, locked_until = rec
            if locked_until > now:
                remain_sec = max(1, int(locked_until - now))
                remain_min = max(1, (remain_sec + 59) // 60)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"密码连续错误次数过多，账号或终端已临时锁定，请 {remain_min} 分钟后再试",
                )

    def record_failure(self, username: str, client_ip: str) -> None:
        now = time.monotonic()
        max_attempts = max(1, int(settings.AUTH_LOGIN_MAX_ATTEMPTS))
        lockout_sec = max(1, int(settings.AUTH_LOGIN_LOCKOUT_SECONDS))
        keys = (f"user:{username.strip().lower()}", f"ip:{client_ip}")
        for key in keys:
            prev = self._records.get(key)
            if prev is None:
                count, first_ts, locked_until = 0, now, 0.0
            else:
                count, first_ts, locked_until = prev
                if (locked_until > 0 and now >= locked_until) or (now - first_ts) > lockout_sec:
                    count, first_ts, locked_until = 0, now, 0.0
            count += 1
            if count >= max_attempts:
                locked_until = now + lockout_sec
            self._records[key] = (count, first_ts, locked_until)

    def record_success(self, username: str, client_ip: str) -> None:
        self._records.pop(f"user:{username.strip().lower()}", None)
        self._records.pop(f"ip:{client_ip}", None)

    def reset(self) -> None:
        self._records.clear()


login_rate_limiter = LoginRateLimiter()
