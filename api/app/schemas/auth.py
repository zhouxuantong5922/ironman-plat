from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuthUserInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    sub: str
    auth_type: Literal["dingtalk", "local"] = "dingtalk"
    auth_mode: Literal["dev_bypass", "dingtalk", "local"] = "dingtalk"
    username: str | None = None
    name: str
    primary_dept_id: str | None = None
    dept_name: str | None = None
    dept_path: str | None = None
    title: str | None = None
    roles: list[str] = Field(default_factory=list)
    effective_role_codes: list[str] = Field(default_factory=list)
    allowed_menu_ids: list[str] | None = None
    has_custom_menu_override: bool = False
    is_admin: bool = False
    must_change_password: bool = False


class AuthConfigResponse(BaseModel):
    auth_enabled: bool = Field(description="是否启用正式 JWT 会话认证（非开发免登模式）")
    dev_bypass: bool = Field(description="当前是否处于开发免登模式（生产环境恒为 False）")
    node_env: str
    local_login_enabled: bool = True
    dingtalk_configured: bool = False
    dingtalk_corp_id: str = ""


class LocalLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, description="本地管理员用户名")
    password: str = Field(..., min_length=1, max_length=256, description="本地管理员密码")


class LocalChangePasswordRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    old_password: str = Field(
        ...,
        min_length=1,
        max_length=256,
        alias="oldPassword",
        description="原密码",
    )
    new_password: str = Field(
        ...,
        min_length=8,
        max_length=256,
        alias="newPassword",
        description="新密码（至少 8 位）",
    )


class LocalChangePasswordResponse(BaseModel):
    changed: bool = True
    message: str


class DingTalkAuthUrlResponse(BaseModel):
    authorize_url: str
    state: str
    redirect_uri: str


class DingTalkCallbackRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    auth_code: str = Field(
        ...,
        min_length=1,
        max_length=1024,
        alias="authCode",
        description="钉钉扫码回调返回的 authCode",
    )
    state: str = Field(..., min_length=1, max_length=1024, description="防 CSRF state 令牌")


class AuthLoginResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: AuthUserInfo


class AuthMeResponse(BaseModel):
    """同时提供顶层规范字段与 data 包装对象，兼顾新认证契约与前端无感读取。"""

    id: str
    sub: str
    auth_type: Literal["dingtalk", "local"]
    name: str
    dept_name: str | None = None
    roles: list[str] = Field(default_factory=list)
    is_admin: bool = False
    must_change_password: bool = False
    data: AuthUserInfo


class AuthLogoutResponse(BaseModel):
    logged_out: bool = True
    message: str


class DingTalkSyncResponse(BaseModel):
    mode: Literal["mock", "live"]
    departments_upserted: int
    users_upserted: int
    users_deactivated: int
    synced_at: str
