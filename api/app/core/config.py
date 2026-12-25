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

    # 手动从生产源库导入 YS 同步数据（仅开发/测试环境手动点击触发，密码存 .env 不入库）
    PROD_IMPORT_HOST: str = "192.168.60.206"
    PROD_IMPORT_PORT: int = 15432
    PROD_IMPORT_DATABASE: str = "ironman_prod"
    PROD_IMPORT_USERNAME: str = "ironman-app"
    PROD_IMPORT_PASSWORD: str = ""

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
    # [YS_AUDIT_PHASE1_V1] 动态网关发现、Token 续期提前量与审计探针配置（向后兼容旧 YS_BASE_URL）
    YS_GATEWAY_DISCOVERY_ENABLED: bool = True
    YS_GATEWAY_DISCOVERY_URL: str = (
        "https://apigateway.yonyoucloud.com/open-auth/dataCenter/getGatewayAddress"
    )
    YS_TOKEN_REFRESH_MARGIN_SECONDS: int = 300
    YS_AUDIT_DEFAULT_ACCBOOK_CODE: str = ""
    YS_AUDIT_SAMPLES_DIR: str = "samples" 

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

    # AI 服务底座与多模型密级路由（支持 mock / live 热切换）
    AI_GATEWAY_MODE: str = "mock"  # mock | live
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_DEFAULT_MODEL: str = "gpt-oss:20b"
    WEKNORA_BASE_URL: str = "http://127.0.0.1:8080"
    WEKNORA_API_KEY: str = ""
    WEKNORA_KB_ID: str = ""
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"
    DEEPSEEK_MODEL: str = "deepseek-chat"
    QWEN_API_KEY: str = ""
    QWEN_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    QWEN_MODEL: str = "qwen-plus"
    CODEX_RUNNER_ENABLED: bool = False
    CODEX_CLI_CMD: str = "codex"

    # 统一身份认证（平台 JWT + HttpOnly Cookie + 本地管理员兜底，零 Casdoor 依赖）
    AUTH_DEV_BYPASS: bool = True
    AUTH_JWT_SECRET: str = "dev-only-ironman-jwt-secret-change-in-production-32bytes"
    AUTH_JWT_ALGORITHM: str = "HS256"
    AUTH_JWT_EXPIRE_HOURS: int = 12
    AUTH_COOKIE_NAME: str = "ironman_access_token"
    COOKIE_SECURE: bool = False
    AUTH_LOGIN_MAX_ATTEMPTS: int = 5
    AUTH_LOGIN_LOCKOUT_SECONDS: int = 900

    # 钉钉主身份源（OAuth2 扫码登录 + 通讯录同步；未配置时本地管理员仍可独立登录）
    DINGTALK_CLIENT_ID: str = ""
    DINGTALK_CLIENT_SECRET: str = ""
    # 兼容历史钉钉环境变量命名（钉钉新版 Client ID / Secret 即旧版 AppKey / AppSecret）
    DINGTALK_APP_KEY: str = ""
    DINGTALK_APP_SECRET: str = ""
    DINGTALK_CORP_ID: str = ""
    # 预设钉钉超级管理员 unionId（支持逗号分隔多个，通讯录同步时自动授予 admin 角色）
    DINGTALK_ADMIN_UNION_ID: str = ""
    # 历史只读保护开关（本平台仅做离职 is_active=false 软停用，从不物理删除用户记录）
    DINGTALK_ALLOW_DELETE: bool = False
    # 支持相对路径（默认 /auth/callback，由后端结合请求头自动拼装完整域名）或完整 URL
    DINGTALK_REDIRECT_URI: str = "/auth/callback"
    DINGTALK_SYNC_ENABLED: bool = False
    DINGTALK_SYNC_MODE: str = "mock"  # mock | live
    DINGTALK_SYNC_INTERVAL_MINUTES: int = 60
    DINGTALK_API_TIMEOUT_SECONDS: float = 20.0

    @property
    def auth_dev_bypass_active(self) -> bool:
        """生产环境硬锁：NODE_ENV=production 时严禁免登。"""
        return bool(self.AUTH_DEV_BYPASS and self.NODE_ENV != "production")

    @property
    def effective_dingtalk_client_id(self) -> str:
        return self.DINGTALK_CLIENT_ID.strip() or self.DINGTALK_APP_KEY.strip()

    @property
    def effective_dingtalk_client_secret(self) -> str:
        return self.DINGTALK_CLIENT_SECRET.strip() or self.DINGTALK_APP_SECRET.strip()

    @property
    def dingtalk_admin_union_ids(self) -> set[str]:
        return {
            item.strip()
            for item in self.DINGTALK_ADMIN_UNION_ID.split(",")
            if item.strip()
        }

    @property
    def dingtalk_oauth_configured(self) -> bool:
        return bool(self.effective_dingtalk_client_id and self.effective_dingtalk_client_secret)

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
