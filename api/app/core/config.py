from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    NODE_ENV: str = "development"
    API_PORT: int = 8000

    # 主业务库 (PostgreSQL 16)
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 5432
    DB_DATABASE: str = "ironman"
    DB_USERNAME: str = "postgres"
    DB_PASSWORD: str = ""

    # 用友 YonSuite 独立镜像库 (只读查询 / 独立同步写入)
    DB_YS_MIRROR_HOST: str = "127.0.0.1"
    DB_YS_MIRROR_PORT: int = 5432
    DB_YS_MIRROR_DATABASE: str = "ys_mirror"
    DB_YS_MIRROR_USERNAME: str = "postgres"
    DB_YS_MIRROR_PASSWORD: str = ""

    # 同步任务控制参数（环境变量级硬熔断优先级高于数据库 sync_ys_settings）
    YS_SYNC_ENABLED: bool = False
    YS_SYNC_MODE: str = "mock"  # mock | live
    YS_SYNC_QPS_LIMIT: int = 5
    YS_SYNC_MAX_PAGES: int = 50
    YS_WORKER_POLL_SECONDS: int = 60

    # 用友 YonSuite OpenAPI 连接选填配置（mock 模式与单测可留空）
    YS_BASE_URL: str = ""
    YS_APP_KEY: str = ""
    YS_APP_SECRET: str = ""
    YS_TENANT_ID: str = ""
    YS_TIMEOUT_SECONDS: float = 30.0

    # MRP 数据门禁只读巡检
    MRP_AUDIT_ENABLED: bool = True
    MRP_AUDIT_SCHEDULER_ENABLED: bool = True
    MRP_AUDIT_CRON_TIMES: str = "08:00,21:30"
    MRP_AUDIT_PROJECT_CODE_REGEX: str = r"^(IM|IN)[A-Z]\d{4}"
    MRP_AUDIT_DATA_SOURCE: str = "mirror"  # mirror | fixtures
    MRP_AUDIT_EXEMPT_MATERIAL_CODES: str = ""
    MRP_AUDIT_EXEMPT_CATEGORIES: str = ""
    MRP_AUDIT_EMAIL_ENABLED: bool = False
    MRP_AUDIT_SMTP_HOST: str = ""
    MRP_AUDIT_SMTP_PORT: int = 465
    MRP_AUDIT_SMTP_USER: str = ""
    MRP_AUDIT_SMTP_PASSWORD: str = ""
    MRP_AUDIT_SMTP_FROM: str = ""
    MRP_AUDIT_RECIPIENTS_ENGINEERING: str = ""
    MRP_AUDIT_RECIPIENTS_PLANNING: str = ""
    MRP_AUDIT_RECIPIENTS_PURCHASING: str = ""

    # AI 服务底座
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    WEKNORA_BASE_URL: str = "http://127.0.0.1:8080"

    # Casdoor OIDC 统一认证
    OIDC_ISSUER: str = ""
    OIDC_CLIENT_ID: str = ""
    OIDC_CLIENT_SECRET: str = ""
    OIDC_JWKS_URL: str = ""
    OIDC_AUDIENCE: str = ""
    OIDC_ADMIN_ROLES: str = "admin,super_admin,owner"
    OIDC_ADMIN_USERS: str = ""
    AUTH_DEV_BYPASS: bool = True

    @property
    def auth_dev_bypass_active(self) -> bool:
        """生产环境硬锁：NODE_ENV=production 时严禁免登。"""
        return bool(self.AUTH_DEV_BYPASS and self.NODE_ENV != "production")

    @property
    def oidc_jwks_url_effective(self) -> str:
        if self.OIDC_JWKS_URL.strip():
            return self.OIDC_JWKS_URL.strip()
        issuer = self.OIDC_ISSUER.strip().rstrip("/")
        if issuer:
            return f"{issuer}/.well-known/jwks"
        return ""

    @property
    def oidc_audience_effective(self) -> str:
        if self.OIDC_AUDIENCE.strip():
            return self.OIDC_AUDIENCE.strip()
        return self.OIDC_CLIENT_ID.strip()

    @property
    def oidc_admin_role_set(self) -> set[str]:
        return {r.strip().lower() for r in self.OIDC_ADMIN_ROLES.split(",") if r.strip()}

    @property
    def oidc_admin_user_set(self) -> set[str]:
        return {u.strip().lower() for u in self.OIDC_ADMIN_USERS.split(",") if u.strip()}

    @property
    def main_db_url(self) -> str:
        user = quote_plus(self.DB_USERNAME)
        pwd = quote_plus(self.DB_PASSWORD)
        return f"postgresql+asyncpg://{user}:{pwd}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_DATABASE}"

    @property
    def ys_mirror_db_url(self) -> str:
        user = quote_plus(self.DB_YS_MIRROR_USERNAME)
        pwd = quote_plus(self.DB_YS_MIRROR_PASSWORD)
        return (
            f"postgresql+asyncpg://{user}:{pwd}"
            f"@{self.DB_YS_MIRROR_HOST}:{self.DB_YS_MIRROR_PORT}/{self.DB_YS_MIRROR_DATABASE}"
        )


settings = Settings()
