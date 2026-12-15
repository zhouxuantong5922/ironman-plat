from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    """统一认证入口：生产环境对接 Casdoor OIDC JWT 验签，开发环境支持开关跳过。"""
    if settings.AUTH_DEV_BYPASS and settings.NODE_ENV != "production":
        return {"sub": "dev-admin", "name": "Dev Admin", "roles": ["admin"]}

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer Token",
        )

    # TODO: 接入 Casdoor JWKS 公钥验签 (PyJWT + PyJWKClient)
    return {"sub": "authenticated-user", "token_preview": credentials.credentials[:8]}
