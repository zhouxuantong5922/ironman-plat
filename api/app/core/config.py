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
    # 平日夜间对 >3 万行分页大表的 pubts 对称滑动对账窗口天数（默认 180 天，周六晚仍执行全历史深扫）
    YS_WEEKDAY_RECONCILE_WINDOW_DAYS: int = 180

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
    AI_TELEMETRY_SECRET: str = ""
    PUBLIC_WEB_BASE_URL: str = ""  # 可选：钉钉卡片跳转前端根域名（留空则安全降级为相对/占位路径）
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
    # 通讯录自动同步默认每月 1 次（43200 分钟 = 30 天），平时有人员入离职按需手动点击同步，最大限度节省付费 API 额度
    DINGTALK_SYNC_INTERVAL_MINUTES: int = 43200
    DINGTALK_API_TIMEOUT_SECONDS: float = 20.0
    # 钉钉全局限流保护（企业上限 20 并发：平台侧严格压在最大并发 5 + QPS 5，留足 15 并发给其他应用）
    DINGTALK_MAX_CONCURRENCY: int = 5
    DINGTALK_QPS_LIMIT: float = 5.0
    # 工作通知每日预算软保护（0 表示不限；防止异常循环刷爆月度 1 万付费 API 额度）
    DINGTALK_NOTIFY_DAILY_CAP: int = 300
    DINGTALK_AGENT_ID: str = ""  # 钉钉企业内部应用 AgentId（用于审批方案 A 推送个人工作通知卡片）

    # 公共 OIDC 身份中台（钉钉登录转标准 OIDC 1.0，供群晖 DSM / WeKnora / Grafana 等通用接入）
    OIDC_ISSUER: str = ""  # 留空时按请求头自动推导 http(s)://<host>/api/oidc
    OIDC_RSA_PRIVATE_KEY_PEM: str = ""  # 优先读取环境变量 PEM；留空时自动读写挂载目录持久化密钥文件
    OIDC_RSA_PRIVATE_KEY_PATH: str = "data/oidc_rsa_private.pem"
    OIDC_CODE_EXPIRE_SECONDS: int = 120
    OIDC_TOKEN_EXPIRE_SECONDS: int = 3600
    OIDC_EMAIL_DOMAIN: str = "ironman.local"

    # 群晖 NAS Web API 集成配置（默认 mock 隔离；平台仅做控制面移交编排，上传/下载直接跳转群晖）
    SYNOLOGY_MODE: str = "mock"  # mock | live
    SYNOLOGY_BASE_URL: str = "http://192.168.60.205:5000"  # 后端调群晖 Web API 地址
    SYNOLOGY_WEB_URL: str = ""  # 浏览器端跳转群晖打开/上传/下载 URL（留空时复用 SYNOLOGY_BASE_URL）
    SYNOLOGY_API_ACCOUNT: str = ""
    SYNOLOGY_API_PASSWORD: str = ""
    SYNOLOGY_VERIFY_SSL: bool = False
    SYNOLOGY_TIMEOUT_SECONDS: float = 20.0
    SYNOLOGY_PUB_ROOT: str = "/PUB_公司制度与公共区"
    SYNOLOGY_DEPT_ROOT: str = "/DEPT_部门受控区"
    SYNOLOGY_PROJECT_ROOT: str = "/PROJ_项目交付主库"
    SYNOLOGY_LIB_ROOT: str = "/LIB_研发标准件与通用库"
    SYNOLOGY_SUB_ROOT: str = "/SUB_摩世勒独立区"
    SYNOLOGY_AI_ROOT: str = "/AI_知识语料库"
    SYNOLOGY_INBOX_ROOT: str = "/INBOX_待审交稿箱"
    SYNOLOGY_ARCHIVE_ROOT: str = "/ARC_历史归档冷库"
    SYNOLOGY_HOMES_ROOT: str = "/homes"
    # 员工个人 home 默认起始子目录（Synology Drive 备份同步默认落在 Backup；留空则停在 /home 根目录）
    SYNOLOGY_HOME_DEFAULT_SUBPATH: str = "Backup"
    DMS_LOCAL_STORAGE_DIR: str = "data/dms_storage"
    # 提交移交前 512B 透明加密文件头（天锐/新锐绿盾等）自动检测拦截开关
    DMS_ENCRYPTION_CHECK_ENABLED: bool = True
    DMS_ENCRYPTION_BLOCK_ON_DETECT: bool = True
    DMS_ENCRYPTION_EXTRA_SIGNATURES_HEX: str = ""  # 可选：逗号分隔十六进制加密头特征（如 54524C44,4C44454E43）
    # 可选：工程原图（DWG/SLDDRW）自动转 PDF 发布版的内网渲染服务挂钩（留空则走手动移交 PDF 兜底）
    DMS_CAD_TO_PDF_HOOK_URL: str = ""
    DMS_CAD_TO_PDF_HOOK_TOKEN: str = ""
    # 文控审批超时自动再次通知（默认 24 小时未审再次推送钉钉个人工作通知卡片）
    DMS_OVERDUE_REMINDER_ENABLED: bool = True
    DMS_OVERDUE_REMINDER_HOURS: int = 24
    DMS_OVERDUE_SCAN_INTERVAL_MINUTES: int = 30
    DMS_OVERDUE_MAX_REMINDERS: int = 7
    PLATFORM_PUBLIC_URL: str = ""  # 钉钉审批工作通知卡片跳转链接前缀（留空时自动取请求域名）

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
