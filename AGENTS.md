# AGENTS.md — 企业统一数智平台开发规范

## 1. 架构红线（强约束）
- 本项目采用**标准前后端分离 Monorepo 架构**：
  - `web/`: React 19 + TypeScript + Vite 6 + Tailwind CSS 4 + shadcn/ui + TanStack Query + ECharts 5 + React Flow。
  - `api/`: Python 3.12 + FastAPI + SQLAlchemy 2.0 (Async) + Pydantic v2 + Alembic。
  - 数据层：PostgreSQL 16 主业务库（`DB_*`）+ 用友 YonSuite 独立镜像库（`DB_YS_MIRROR_*`）。
- **严禁引入任何 `@nocobase/*` 依赖或私有插件 API**。
- `web/src/legacy-pages/` 仅作为原页面迁移参考，迁移完成并验证通过的模块应移入 `web/src/pages/` 并删除旧文件。

## 2. 数据与同步安全规范
- 驾驶舱与统计查询访问 `DB_YS_MIRROR` 时，必须保持**只读隔离**，严禁在查询路由中修改镜像表数据。
- 所有外部 ERP 同步任务必须通过 `YS_SYNC_MODE=mock|live` 开关控制，本地开发默认 `mock`，且必须保留 QPS 限流与分页上限保护。
- 生产环境认证统一收口至 Casdoor OIDC（`api/app/core/auth.py`），禁止私自维护多套账号密码表。

## 3. AI 编程与 Token 效率规范
- 遵循 `.agents/rules/token-efficiency.md` 与 `.agents/rules/devlogs.md`。
- 后端新增接口必须声明完整的 Pydantic Request/Response Schema，确保 `/openapi.json` 可直接作为前后端契约。
- 每次完成核心模块迁移后，必须在 `docs/devlogs/` 记录变更摘要与验证结果。
