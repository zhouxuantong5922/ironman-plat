# 铁人统一数智平台（Ironman Platform）

上海铁人消防成套设备有限公司企业数智化底座与业财一体化平台（品牌色 `#D45220`，矢量图标 `web/public/ironman-logo.svg`）。围绕 **用友 YonSuite 只读镜像 + PostgreSQL 16 + FastAPI + React 19 + 群晖 NAS / 钉钉集成** 构建，覆盖数据同步与三层对账治理、企业文控中心（DMS）、工程技术物料主数据、经营毛利分析、大华 CPA IPO 审计底账、MRP 运算审计、公共 OIDC 身份中台及企业 AI 协同工作台。

---

## 核心功能模块

| 业务域 | 前端路由 / 页面 | 后端路由 | 核心能力 |
| :--- | :--- | :--- | :--- |
| **L2 数据连接底座（用友同步中心）** | `/platform/ys-sync`, `/platform/ys-sync/topology`（兼容 `/sync`） | `/api/sync/*` | 纳管 **41 个活跃同步单元**（34 业务表 + 7 张 `ods_ys.*` IPO 审计专表）、能力全景图谱（5 云 / 17 模块 / 45 开放 API）；**三层分级自动对账 + 夜间重试 SLA**（L1 日间 15 张核心闭环表零 API 轻校核与 4 宽表联动刷新；L2 平日夜间 >3 万行大表默认 180 天可配置滑动窗对称差集判删 + 冷却 15 分钟最多重试 3 次；L3 周六夜间全库全历史深扫）；白天批量对账工作台（逐表 Checkpoint 断点续扫、单表超时隔离与结果复用）、多卷关联导出与 `access_token` 日志脱敏 |
| **文控与密级知识域（企业 DMS）** | `/assets/nas` (`web/src/pages/dms/`) | `/api/dms/*` | 群晖 NAS 原生传输与签出/签入、6 大受控区 + 2 大隔离区治理；工程原图评审归档与外发强限 PDF（支持 `DMS_CAD_TO_PDF_HOOK_URL` 渲染挂钩）；发新/升版/改码/转 AI/作废全周期与可配置逐级编码规则；NAS 目录级审批路由（最长前缀匹配部门主管/文控专员）、转委派代审及审批工单严格行级权限隔离；按群晖真实项目目录找图、8 项可配置项目文档完备性检查及文档加密防泄密守卫 |
| **工程技术域 · 物料主数据治理** | `/engineering/*`, `/engineering/materials` | `/api/engineering/*`, `/api/engineering/materials/*` | ERP 物料分类树（`manageclass` 18 大类 + 二级小类）、全量物料与 BOM 子母件查询、一料多号查重、停用物料治理；已预留 Phase 2 申领审批（`eng_material_requests`）与 Phase 3 CAD 批量校验任务表（`eng_material_cad_batch_jobs`，详见 `docs/MATERIAL_MDM_ROADMAP_V1_6.md`） |
| **经营与业财域** | `/sales/orders`, `/sales/receivables`, `/purchase/gross-margin`, `/finance/analytics`（兼容 `/cockpit`, `/gross-margin`, `/analytics`） | `/api/cockpit/*`, `/api/gross-margin/*`, `/api/receivables/*`, `/api/analytics/*` | 经营驾驶舱、项目毛利核算、应收账款与大华 CPA 三层 IPO 审计镜像（`ods_ys` → `dwd_ys` → `ads_audit`）、业财血缘拓扑与自动勾稽 |
| **计划与数据质量域** | `/purchase/mrp`, `/purchase/bom-gate`, `/engineering/bom-ecn`, `/platform/data-quality` | `/api/mrp/*`, `/api/mrp-audit/*` | MRP 运算与审计追踪、BOM 差异与编码不一致门禁、业财异常工单闭环治理、外发催办派单 |
| **AI 与企业协同域** | `/ai-hub`, `/digital-employees`, `/lab/fde-tasks`, `/requirements`, `/roadmap`, `/help` | `/api/ai-hub/*`, `/api/fde/*`, `/api/requirements/*`, `/api/roadmap/*` | AI 能力中心、数字员工与数字人工作台、需求台账管理、数字化路线图、帮助中心（内置 `/help?cat=dms` 文控图文总体使用手册） |
| **统一身份认证（OIDC IdP）与权限治理** | `/login`, `/platform/rbac`, `/blueprint` | `/api/auth/*`, `/api/oidc/*`, `/oidc/*`, `/api/rbac/*` | 钉钉直连 OAuth2 SSO + **企业公共 OIDC 1.0 Identity Provider**（RS256、PKCE、离职秒级断权，供群晖 DSM 及内网应用统一免密登录）；全拼多音字账号映射与群晖账号同步、钉钉限流器、12+1 钉钉实际部门默认菜单配置与个人菜单特批中心 |

---

## 技术栈与目录结构

- **前端 (`web/`)**：React 19 + TypeScript + Vite 6 + Tailwind CSS 4 + shadcn/ui + Base UI + TanStack Query + ECharts 5 + React Flow（包管理器：`pnpm`）
- **后端 (`api/`)**：Python 3.12 + FastAPI + SQLAlchemy 2.0 (Async / `asyncpg`) + Pydantic v2 + Alembic（包管理器：`uv`）
- **数据库**：PostgreSQL 16（业务主库 + `ods_ys` / `dwd_ys` / `ads_audit` 三层审计 Schema）
- **外部集成**：用友 YonSuite OpenAPI（严格只读）、钉钉 OAuth2 / 组织架构与消息通知、群晖 Synology DSM Web API
- **容器化与编排**：Docker Compose（`ironman-api` + `ironman-web` + `ironman-sync-worker`）+ 宿主机 Nginx 反向代理

```text
ironman-plat/
├── api/                    # FastAPI 后端、Alembic 迁移、同步 Worker 与治理引擎
│   ├── alembic/versions/   # 数据库迁移脚本（最新 head: a7b8c9d0e1f3）
│   ├── tests/              # 后端自动化测试套件（sync / dms / oidc / mrp / rbac 等）
│   └── app/
│       ├── integrations/   # 群晖 NAS Web API 客户端、钉钉限流器
│       ├── modules/        # MRP 审计独立子模块
│       ├── routers/        # API 路由层（含 dms / oidc / sync / rbac / engineering 等）
│       ├── services/       # 业务服务（DMS 文控、OIDC IdP、三层对账、宽表刷新、物料治理）
│       ├── schemas/        # Pydantic v2 请求/响应模型
│       └── sync/           # 用友 YonSuite 适配、钉钉组织同步与后台同步 Worker
├── web/                    # React 19 + Vite 6 前端工程
│   ├── public/             # 铁人矢量品牌图标（ironman-logo.svg）
│   └── src/
│       ├── api/            # 前端 API 客户端
│       └── pages/          # 各业务域页面（dms / sync / engineering / rbac / help 等）
├── deploy/                 # Nginx 配置与生产部署模板
├── docs/                   # 架构文档、发布 SOP、物料 MDM 路线图、开发日志、Schema 变更记录
├── scripts/                # 开发机打包、生产机部署、同步控制、数据核对与升级脚本
├── sql/                    # 审计视图与手工校验 SQL
└── docker-compose.yml      # 生产容器编排（api:18000 / web:18080 / sync-worker）
```

---

## 开发机 WSL 本地启动指南 (`~/ironman-platform`)

### 1. 环境变量准备

```bash
cd ~/ironman-platform
cp .env.example .env
# 按需填写本地 PostgreSQL 连接串、钉钉 / 用友只读凭证、OIDC 与群晖 NAS 配置
# 注意：开发机默认保持 YS_SYNC_ENABLED=false，防止误触发生产/用友全量同步
```

### 2. 数据库迁移与后端启动

```bash
cd ~/ironman-platform/api
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. 前端启动

```bash
cd ~/ironman-platform/web
pnpm install
pnpm dev
```

### 4. 本地代码检查（提交前必跑）

```bash
# 后端代码风格、静态检查与核心回归测试
cd ~/ironman-platform/api && uv run ruff check .
cd ~/ironman-platform/api && uv run pytest tests/test_dms_workflow.py tests/test_oidc_and_synology.py tests/test_sync_reconcile.py

# 前端 TypeScript 编译与生产构建校验
cd ~/ironman-platform/web && pnpm build
```

### 5. 本地同步 Worker 控制（可选）

```bash
cd ~/ironman-platform
bash scripts/dev_sync_ctl.sh status
```

---

## 生产机 CentOS 9 离线发布与部署 (`/opt/ironman-plat`)

生产环境采用 **开发机 WSL 离线打包镜像 + 生产机 CentOS 9 标准化部署** 流程（数据库外接 PostgreSQL 16：`192.168.60.206:15432`）：

### 第一步：开发机 WSL 打包发布包

```bash
cd ~/ironman-platform
bash scripts/dev_release_pack.sh vX.Y.Z
```

将生成的离线发布包上传至生产机 `/opt/ironman-plat/releases/` 并解压。

### 第二步：生产机 CentOS 9 执行部署

**推荐默认使用全量模式**（自动执行备份、Alembic 迁移、强制核验 `alembic current == head` 并重启容器，避免误用 `--app-only` 漏跑迁移）：

```bash
cd /opt/ironman-plat

# 1) 可选：先预览待执行 DDL SQL（不改库、不重启）
bash scripts/deploy_prod.sh --db-preview vX.Y.Z

# 2) 默认全量发布（导包 -> 备份+DB迁移 -> 核验 head -> 应用重启+健康检查）
bash scripts/deploy_prod.sh vX.Y.Z
```

> 仅在明确确认无任何 Alembic 迁移变更时，方可使用 `bash scripts/deploy_prod.sh --app-only vX.Y.Z`；如需回滚应用镜像可执行 `bash scripts/deploy_prod.sh --rollback`。

### 服务端口与健康检查

| 容器服务 | 宿主机映射端口 | 健康检查 |
| :--- | :--- | :--- |
| `ironman-api` | `127.0.0.1:18000 -> 8000` | `GET /api/health` |
| `ironman-web` | `127.0.0.1:18080 -> 80` | `GET /` |
| `ironman-sync-worker` | 无对外端口（后台守护进程） | `docker logs -f ironman-sync-worker` |

---

## 开发与运维安全红线

1. **用友 YonSuite 严格只读**：所有 OpenAPI 调用仅限只读查询，严禁调用任何写回、删除或审核接口。
2. **禁止裸改生产库表结构**：所有表结构变更必须通过 `api/alembic/versions/` 迁移脚本推进，部署后核验 `alembic current == head`（当前最新：`a7b8c9d0e1f3`）。
3. **开发机默认熔断**：开发机 `.env` 保持 `YS_SYNC_ENABLED=false`，避免与生产 `sync-worker` 争抢用友 API QPS 配额。
4. **核心参考文档**：
   - 开发规范与协作约定：`AGENTS.md`
   - 系统架构设计：`docs/architecture.md`
   - 生产发布与回滚 SOP：`docs/deploy_and_release_sop.md`
   - 物料主数据治理三阶段路线图：`docs/MATERIAL_MDM_ROADMAP_V1_6.md`
   - 数据库 Schema 变更台账：`docs/SCHEMA_CHANGELOG.md`
   - 每日开发演进日志：`docs/devlogs/`
