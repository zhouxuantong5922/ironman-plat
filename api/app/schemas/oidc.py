from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

UsernameClaimStrategy = Literal["nas_username", "job_number", "username", "union_id"]
OidcAppCategory = Literal["nas", "ai", "devops", "bi", "general"]


class OidcClientItem(BaseModel):
    id: str
    client_id: str
    app_name: str
    app_category: str = "general"
    description: str | None = None
    redirect_uris: list[str] = Field(default_factory=list)
    allowed_scopes: list[str] = Field(default_factory=list)
    username_claim_strategy: str = "nas_username"
    email_domain: str = "ironman.local"
    require_pkce: bool = False
    auto_consent: bool = True
    is_enabled: bool = True
    created_by: str | None = None
    created_at: str
    updated_at: str


class OidcClientCreateRequest(BaseModel):
    app_name: str = Field(..., min_length=1, max_length=128)
    client_id: str | None = Field(
        default=None,
        max_length=128,
        description="可选自定义 client_id（留空时自动生成，如 synology-nas）",
    )
    app_category: OidcAppCategory = "general"
    description: str | None = Field(default=None, max_length=500)
    redirect_uris: list[str] = Field(..., min_length=1)
    allowed_scopes: list[str] = Field(
        default_factory=lambda: ["openid", "profile", "email", "groups"]
    )
    username_claim_strategy: UsernameClaimStrategy = "nas_username"
    email_domain: str = Field(default="ironman.local", max_length=128)
    require_pkce: bool = False
    auto_consent: bool = True
    is_enabled: bool = True


class OidcClientUpdateRequest(BaseModel):
    app_name: str | None = Field(default=None, min_length=1, max_length=128)
    app_category: OidcAppCategory | None = None
    description: str | None = Field(default=None, max_length=500)
    redirect_uris: list[str] | None = Field(default=None, min_length=1)
    allowed_scopes: list[str] | None = None
    username_claim_strategy: UsernameClaimStrategy | None = None
    email_domain: str | None = Field(default=None, max_length=128)
    require_pkce: bool | None = None
    auto_consent: bool | None = None
    is_enabled: bool | None = None


class OidcClientSecretResponse(BaseModel):
    client: OidcClientItem
    client_secret: str = Field(description="明文密钥仅本次返回，请立即复制保存")
    discovery_url: str
    issuer: str
    message: str


class OidcClientListResponse(BaseModel):
    items: list[OidcClientItem]
    total: int


class OidcAuditLogItem(BaseModel):
    id: str
    client_id: str
    app_name: str
    user_id: str | None = None
    username_claim: str | None = None
    user_name: str | None = None
    event_type: str
    client_ip: str | None = None
    detail: str | None = None
    created_at: str


class OidcAuditListResponse(BaseModel):
    items: list[OidcAuditLogItem]
    total: int


class OidcOverviewResponse(BaseModel):
    issuer: str
    discovery_url: str
    jwks_url: str
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str
    rsa_kid: str
    total_clients: int
    enabled_clients: int
    total_logins_24h: int
    synology_mode: str
    synology_base_url: str
    synology_configured: bool
    synology_project_root: str
    users_total: int
    users_active: int
    users_with_nas_username: int


class NasUserMappingItem(BaseModel):
    id: str
    name: str
    auth_type: str
    nas_username: str | None = None
    job_number: str | None = None
    dept_name: str | None = None
    dept_path: str | None = None
    title: str | None = None
    is_active: bool
    nas_group_name: str | None = None


class NasUserMappingListResponse(BaseModel):
    items: list[NasUserMappingItem]
    total: int
    missing_nas_username_count: int


class NasBackfillUsernamesResponse(BaseModel):
    total_users: int
    updated_count: int
    samples: list[dict[str, str]]
    message: str


class NasAccountSyncRequest(BaseModel):
    dry_run: bool = Field(
        default=True,
        description="默认 true 仅预演差异清单；置 false 后按 SYNOLOGY_MODE 执行真实/模拟同步",
    )


class NasAccountSyncResponse(BaseModel):
    sync_log_id: str
    sync_mode: str
    dry_run: bool
    status: str
    users_checked: int
    users_created: int
    users_updated: int
    users_disabled: int
    groups_synced: int
    summary: str
    planned_actions: list[dict[str, Any]] = Field(default_factory=list)


class NasProjectInitDirsRequest(BaseModel):
    business_line: Literal[
        "储能_宁德项目",
        "储能_非宁德项目",
        "EPC工程项目",
        "标准产品项目",
    ] = Field(default="储能_宁德项目", description="一级业务线目录（对齐手册 2.2 节）")
    project_code: str = Field(..., min_length=2, max_length=64, description="项目编号，如 IMA202601")
    project_name: str = Field(..., min_length=1, max_length=128, description="项目简称")


class NasProjectInitDirsResponse(BaseModel):
    sync_mode: str
    project_folder_path: str
    created_subdirs: list[str]
    message: str


class NasSyncLogItem(BaseModel):
    id: str
    sync_mode: str
    trigger_type: str
    status: str
    users_checked: int
    users_created: int
    users_updated: int
    users_disabled: int
    groups_synced: int
    summary: str | None = None
    operator_id: str | None = None
    created_at: str


class NasSyncLogListResponse(BaseModel):
    items: list[NasSyncLogItem]
    total: int
