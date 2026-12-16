from typing import Literal

from pydantic import BaseModel, Field


class AuthUserInfo(BaseModel):
    sub: str
    name: str
    email: str | None = None
    owner: str | None = None
    roles: list[str] = Field(default_factory=list)
    is_admin: bool = False
    auth_mode: Literal["dev_bypass", "oidc"] = "oidc"


class AuthConfigResponse(BaseModel):
    auth_enabled: bool = Field(description="是否强制要求 OIDC JWT 认证（非免登模式）")
    dev_bypass: bool = Field(description="当前是否处于开发免登模式（生产环境恒为 False）")
    node_env: str
    oidc_issuer: str
    oidc_client_id: str
    authorize_url: str | None = Field(
        default=None,
        description="Casdoor OAuth2/OIDC 授权入口地址（issuer 与 client_id 均配置时返回）",
    )


class AuthExchangeRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=1024, description="Casdoor 回调授权码")
    redirect_uri: str = Field(..., min_length=1, max_length=1024, description="前端 OIDC 回调地址")


class AuthExchangeResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int | None = None
    user: AuthUserInfo


class AuthMeResponse(BaseModel):
    data: AuthUserInfo


class AuthLogoutResponse(BaseModel):
    logged_out: bool = True
    message: str
    logout_url: str | None = None
