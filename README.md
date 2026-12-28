# Ironman Platform（铁人消防企业数字化平台）

上海铁人消防成套设备有限公司企业数字化底座与业财一体化平台，围绕 **用友 YonSuite 只读镜像 + PostgreSQL 16 + FastAPI + React 19** 构建，覆盖数据同步治理、工程技术物料主数据、经营毛利分析、大华 CPA IPO 审计底账、MRP 运算审计及企业 AI 协同工作台。

---

## 核心功能模块

| 业务域 | 前端路由 / 页面 | 后端路由 | 核心能力 |
| :--- | :--- | :--- | :--- |
| **L2 数据连接底座（用友同步中心）** | `/sync` (`web/src/pages/sync/`) | `/api/sync/*` | 纳管 **41 个活跃同步单元**（34 业务表 + 7 张 `ods_ys.*` IPO 审计专表）、能力全景图谱（5 云 / 17 模块 / 45 开放 API）、双时段智能调度、夜间自动 API 对账与当场物理清理、白天一键批量对账工作台（支持逐表 Checkpoint 断点续扫、单表超时隔离与结果复用）、多卷关联导出 |
| **工程技术域 · 物料主数据治理** | `/engineering`, `/engineering/materials` | `/api/engineering/*`, `/api/engineering/materials/*` | ERP 物料分类树（`manageclass` 18 大类 + 二级小类）、全量物料与 BOM 子母件查询、一料多号查重、停用物料治理；已预留 Phase 2 申领审批表与 Phase 3 CAD 批量校验任务表（详见 `docs/MATERIAL_MDM_ROADMAP_V1_6.md`） |
| **经营与业财域** | `/cockpit`, `/gross-margin`, `/analytics` | `/api/cockpit/*`, `/api/gross-margin/*`, `/api/receivables/*`, `/api/analytics/*` | 经营驾驶舱、项目毛利核算、应收账款与大华 CPA 三层 IPO 审计镜像（`ods_ys` → `dwd_ys` → `ads_audit`）、业财血缘拓扑与自动勾稽 |
| **计划与数据质量域** | `/mrp`, `/mrp-audit`, `/data-quality` | `/api/mrp/*` | MRP 运算与审计追踪、业财异常工单闭环治理、外发催办派单 |
| **AI 与企业协同域** | `/ai-hub`, `/digital-employees`, `/digital-human`, `/requirements`, `/roadmap` | `/api/ai-hub/*`, `/api/fde/*`, `/api/requirements/*`, `/api/roadmap/*` | AI 能力中心、数字员工与数字人工作台、需求台账管理、数字化路线图 |
| **认证与权限治理** | `/auth`, `/rbac`, `/portal` | `/api/auth/*`, `/api/rbac/*` | 钉钉直连 OAuth2 SSO、部门与用户级菜单权限矩阵 |

---

## 技术栈与目录结构

- **前端 (`web/`)**：React 19 + TypeScript + Vite 6 + Tailwind CSS 4 + shadcn/ui + Base UI + TanStack Query + ECharts 5 + React Flow（包管理器：`pnpm`）
- **后端 (`api/`)**：Python 3.12 + FastAPI + SQLAlchemy 2.0 (Async / `asyncpg`) + Pydantic v2 + Alembic（包管理器：`uv`）
- **数据库**：PostgreSQL 16（业务主库 + `ods_ys` / `dwd_ys` / `ads_audit` 三层审计 Schema）
- **容器化与编排**：Docker Compose（`ironman-api` + `ironman-web` + `ironman-sync-worker`）+ 宿主机 Nginx 反向代理

```text
ironman-plat/
├── api/                    # FastAPI 后端、Alembic 迁移、用友同步 Worker 与对账引擎
│   ├── alembic/versions/   # 数据库迁移脚本（最新 head: e7f8a9b0c1d2）
│   └── app/
│       ├── routers/        # API 路由层
│       ├── services/       # 业务服务、对账引擎、宽表刷新、物料治理
│       ├── schemas/        # Pydantic v2 请求/响应模型
│       └── sync/           # 用友 YonSuite API 适配与后台同步 Worker
├── web/                    # React 19 + Vite 6 前端工程
│   └── src/
│       ├── api/            # 前端 API 客户端
│       └── pages/          # 各业务域页面与组件
├── deploy/                 # Nginx 配置与生产部署模板
├── docs/                   # 架构文档、发布 SOP、物料 MDM 路线图、Schema 变更记录
├── scripts/                # 开发机打包、生产机部署、同步控制、数据核对脚本
├── sql/                    # 审计视图与手工校验 SQL
└── docker-compose.yml      # 生产容器编排（api:18000 / web:18080 / sync-worker）
```

---

## 开发机 WSL 本地启动指南 (`~/ironman-platform`)

### 1. 环境变量准备

```bash
cp .env.example .env
# 按需填写本地 PostgreSQL 连接串与钉钉 / 用友只读凭证
# 注意：开发机默认保持 YS_SYNC_ENABLED=false，防止误触发生产/用友全量同步
```

### 2. 数据库迁移与后端启动

```bash
cd api
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. 前端启动

```bash
cd web
pnpm install
pnpm dev
```

### 4. 本地代码检查（提交前必跑）

```bash
# 后端代码风格与静态检查
cd api && uv run ruff check .

# 前端 TypeScript 编译与生产构建校验
cd web && pnpm build
```

### 5. 本地同步 Worker 控制（可选）

```bash
bash scripts/dev_sync_ctl.sh status
```

---

## 生产机 CentOS 9 离线发布与部署 (`/opt/ironman-plat`)

生产环境采用 **开发机 WSL 离线打包镜像 + 生产机 CentOS 9 分步部署** 流程（数据库外接 PostgreSQL 16）：

### 第一步：开发机 WSL 打包发布包

```bash
cd ~/ironman-platform
bash scripts/dev_release_pack.sh v1.6.1
```

将生成的离线发布包上传至生产机 `/opt/ironman-plat/releases/` 并解压。

### 第二步：生产机 CentOS 9 分步部署

```bash
cd /opt/ironman-plat

# 1) 若本次版本包含 Alembic 数据库迁移，先预览 SQL 再执行迁移：
bash scripts/deploy_prod.sh --db-preview v1.6.1
bash scripts/deploy_prod.sh --db-only v1.6.1

# 2) 更新应用镜像并重启容器（无表结构变更时可直接执行 --app-only）：
bash scripts/deploy_prod.sh --app-only v1.6.1
```

### 服务端口与健康检查

| 容器服务 | 宿主机映射端口 | 健康检查 |
| :--- | :--- | :--- |
| `ironman-api` | `127.0.0.1:18000 -> 8000` | `GET /api/health` |
| `ironman-web` | `127.0.0.1:18080 -> 80` | `GET /` |
| `ironman-sync-worker` | 无对外端口（后台守护进程） | `docker logs -f ironman-sync-worker` |

---

## 开发与运维安全红线

1. **用友 YonSuite 严格只读**：所有 OpenAPI 调用仅限只读查询，严禁调用任何写回、删除或审核接口。
2. **禁止裸改生产库表结构**：所有表结构变更必须通过 `api/alembic/versions/` 迁移脚本推进，部署前执行 `--db-preview`。
3. **开发机默认熔断**：开发机 `.env` 保持 `YS_SYNC_ENABLED=false`，避免与生产 `sync-worker` 争抢用友 API QPS 配额。
4. **核心参考文档**：
   - 开发规范与协作约定：`AGENTS.md`
   - 系统架构设计：`docs/architecture.md`
   - 生产发布与回滚 SOP：`docs/deploy_and_release_sop.md`
   - 物料主数据治理三阶段路线图：`docs/MATERIAL_MDM_ROADMAP_V1_6.md`
   - 数据库 Schema 变更台账：`docs/SCHEMA_CHANGELOG.md`
