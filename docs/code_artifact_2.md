# 企业统一数智平台 — 日常开发与运维操作手册

本手册适用于 **React 19 + FastAPI + PostgreSQL（双库）+ Docker Compose** 标准前后端分离架构（`ironman-platform`），涵盖 `uv` 与 `pnpm` 工具链管理、本地开发、容器化发版、数据库迁移及常见故障排查。

---

## 一、 环境与端口规划

| 服务模块 | 本地开发端口 | 生产/容器入口 | 说明 |
| :--- | :--- | :--- | :--- |
| **前端应用 (`web/`)** | `5173` | `8080` (经 Nginx) | Vite 热重载开发服务，`/api` 自动代理至后端 |
| **后端服务 (`api/`)** | `8000` | `8080/api/` | FastAPI 异步服务，自带 Swagger/OpenAPI 文档 |
| **主业务库 (`DB_*`)** | `5432` | 内网 PG 16 | 存放平台自建业务表，由 Alembic 管理迁移 |
| **用友镜像库 (`DB_YS_MIRROR_*`)** | `5432` | 内网 PG 16 | 独立镜像库，驾驶舱与统计查询保持**只读隔离** |

---

## 二、 后端工具链管理：`uv`（Python）

### 2.1 基础知识
* **无需手动安装 Python**：`uv` 内置 Python 版本管理能力，会自动按 `pyproject.toml` 的要求下载独立 Python 运行时（存放在 `~/.local/share/uv/python/`），**绝不污染** Ubuntu 系统自带的 `/usr/bin/python3`。
* **一站式替代**：用 Rust 统一了传统 Python 生态的 `pyenv`（版本管理）、`venv`（虚拟环境）、`pip/poetry`（包管理）和 `pipx`（临时 CLI 工具）。
* **项目隔离**：在项目下自动维护 `.venv/` 虚拟环境与 `uv.lock` 跨平台精确锁文件。

### 2.2 当前项目操作（`api/`）
```bash
cd ~/ironman-platform/api

# 同步环境（首次拉取代码或 pyproject.toml 变更后执行，自动下载 Python 3.12 并装齐依赖）
uv sync

# 启动 FastAPI 热重载开发服务（uv run 会自动挂载 .venv，无需手动 activate）
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 新增生产依赖（自动写入 pyproject.toml 并更新 uv.lock）
uv add redis arq

# 新增开发期依赖（测试、代码检查等，不打入生产镜像）
uv add --dev pytest ruff

# 卸载不再需要的依赖
uv remove <package_name>
```

### 2.3 扩展运维能力
* **国内网络加速配置**（推荐写入 `~/.bashrc` 并执行 `source ~/.bashrc`）：
  ```bash
  # PyPI 依赖包走清华源
  export UV_DEFAULT_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"

  # Python 预编译运行时走国内镜像
  export UV_PYTHON_INSTALL_MIRROR="https://gh-proxy.com/https://github.com/astral-sh/python-build-standalone/releases/download"
  ```
* **版本与缓存运维**：
  ```bash
  # 查看本地已安装和可下载的 Python 版本
  uv python list

  # 锁定当前项目 Python 版本（生成 .python-version 文件）
  uv python pin 3.12

  # 清理全局下载缓存，释放 WSL2 磁盘空间
  uv cache clean
  ```
* **免安装运行全局工具**：使用 `uvx ruff check .` 可临时运行代码检查工具，无需污染项目依赖。

### 2.4 故障排查
| 常见问题 | 原因 | 解决办法 |
| :--- | :--- | :--- |
| `uv sync` 下载超时或极慢 | 未配置国内镜像源，直连 GitHub/PyPI 受阻 | 按 2.3 节配置 `UV_DEFAULT_INDEX` 与 `UV_PYTHON_INSTALL_MIRROR`。 |
| IDE 提示找不到 `fastapi` 等模块 | IDE 未指向项目专属虚拟环境 | 在 VS Code / Antigravity 右下角将 Python 解释器切换为 `api/.venv/bin/python`。 |
| 依赖版本与生产不一致 | 手动用 `pip install` 绕过了锁文件 | 执行 `uv sync --frozen` 强制按 `uv.lock` 还原环境。 |

### 2.5 最佳实践
1. **必须提交 `uv.lock` 和 `.python-version` 到 Git**，严禁将 `.venv/` 提交到仓库。
2. **禁止在 `api/` 下混用 `pip` 和 `uv`**，所有依赖增删统一走 `uv add` / `uv remove`。
3. 严格区分生产依赖与开发依赖（`--dev`），保持 `api/Dockerfile` 镜像精简。

---

## 三、 前端工具链管理：`pnpm`（Node.js）

### 3.1 基础知识
* **全局单份存储 + 硬链接**：所有下载的包统一存入全局仓库（WSL2 下通常在 `~/.local/share/pnpm/store`），各项目的 `node_modules` 通过硬链接指向全局仓库，极速安装且大幅节省磁盘空间。
* **严格依赖隔离**：通过符号链接杜绝“幽灵依赖”，代码只能引用显式声明在 `package.json` 中的包，避免本地能跑、上线报错。
* **精简命令**：执行 `package.json` 中的脚本时可省略 `run`（如直接敲 `pnpm dev`）。

### 3.2 当前项目操作（`web/`）
```bash
cd ~/ironman-platform/web

# 安装/同步前端依赖
pnpm install

# 启动 Vite 开发服务器（已配置 /api 自动代理至 8000 端口）
pnpm dev

# TypeScript 类型检查 + 生产环境打包
pnpm build

# 新增生产依赖（如引入图表或工具库）
pnpm add axios

# 新增开发期依赖（如类型定义、测试工具）
pnpm add -D @types/node

# 卸载依赖
pnpm remove <package_name>

# 临时运行 CLI 工具（例如按需添加 shadcn/ui 组件）
pnpm dlx shadcn@latest add button
```

### 3.3 扩展运维能力
* **WSL2 启用 `pnpm`**：
  ```bash
  # 方式一（推荐）：通过 Node.js 24 自带的 Corepack 启用
  corepack enable

  # 方式二：全局安装
  npm install -g pnpm

  # 验证版本
  pnpm -v
  ```
* **配置国内镜像源**（全局生效）：
  ```bash
  pnpm config set registry https://registry.npmmirror.com
  pnpm config get registry
  ```
* **磁盘与仓库维护**：
  ```bash
  # 查看全局 store 路径
  pnpm store path

  # 清理不再被任何本地项目引用的孤立依赖包，释放磁盘空间
  pnpm store prune
  ```

### 3.4 故障排查
| 常见问题 | 原因 | 解决办法 |
| :--- | :--- | :--- |
| 报错找不到某模块（幽灵依赖） | 旧代码引用了未在 `package.json` 声明的间接依赖 | 执行 `pnpm add <缺失的包名>` 显式声明即可。 |
| 依赖树冲突或安装异常 | 在 `web/` 目录下误执行了 `npm install` 生成了 `package-lock.json` | 删除 `package-lock.json` 和 `node_modules`，重新执行 `pnpm install`。 |
| Docker 构建时拉包失败 | 锁文件与 `package.json` 不同步或网络超时 | 本地执行 `pnpm install` 更新 `pnpm-lock.yaml` 并提交，检查容器网络或镜像源配置。 |

### 3.5 最佳实践
1. **严禁在同一目录混用 `npm`、`yarn` 和 `pnpm`**，进入 `web/` 全程只用 `pnpm`。
2. **必须将 `pnpm-lock.yaml` 提交到 Git**，在 CI/CD 或生产构建中推荐使用 `pnpm install --frozen-lockfile` 防止版本漂移。
3. 定期执行 `pnpm store prune` 清理废弃缓存，保持 WSL2 虚拟磁盘轻量化。

---

## 四、 本地日常开发（WSL2 热重载模式）

日常编码与联调建议直接在宿主机运行热重载服务，无需反复构建 Docker 镜像：

* **终端 1（后端）**：`cd ~/ironman-platform/api && uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`
* **终端 2（前端）**：`cd ~/ironman-platform/web && pnpm dev`

**常用本地访问地址**：
* **前端页面**：`http://localhost:5173`
* **后端 Swagger 接口文档**：`http://localhost:8000/docs`
* **双库健康检查**：`http://localhost:8000/api/health`

---

## 五、 生产与预发运维（Docker Compose）

以下所有命令均在项目根目录（`~/ironman-platform`）下执行。对外统一通过 Nginx 网关（`gateway`）的 `8080` 端口提供服务。

```bash
# 首次构建镜像并后台启动全套服务（api + web + gateway）
docker compose up -d --build

# 查看各容器运行状态与端口映射
docker compose ps

# 仅更新并重启后端（改动 api/ 后最常用，不影响前端）
docker compose up -d --build api

# 仅更新并重启前端（改动 web/ 后最常用，不影响后端）
docker compose up -d --build web

# 修改 deploy/nginx.conf 后重载网关
docker compose restart gateway

# 实时追踪日志（按 Ctrl+C 退出，不影响容器运行）
docker compose logs -f --tail=100 api
docker compose logs -f --tail=100 gateway

# 停止并移除容器（保留数据库数据与 .env 配置）
docker compose down

# 清理频繁构建产生的悬空（dangling）旧镜像，释放磁盘空间
docker image prune -f
```

> **注意**：修改 `.env` 环境变量后，`docker compose restart` 不会重新加载配置，必须执行 `docker compose up -d --force-recreate api` 重建容器使其生效。

---

## 六、 数据库迁移（Alembic）

> **安全红线**：Alembic **仅管理主业务库自建表**，严禁对 `DB_YS_MIRROR` 用友镜像库执行任何自动迁移或破坏性 DDL 操作。

```bash
cd ~/ironman-platform/api

# 1. 根据 SQLAlchemy Model 变更自动生成迁移脚本
uv run alembic revision --autogenerate -m "描述本次变更内容"

# 2. 检查生成的迁移脚本无误后，执行升级到最新版本
uv run alembic upgrade head

# 3. 查看当前数据库所处的迁移版本
uv run alembic current

# 4. 如遇异常，回退至上一个版本
uv run alembic downgrade -1
```

---

## 七、 接口探活与用友同步（YS_SYNC）

```bash
# 检查 Nginx -> FastAPI -> 主库 & 用友镜像库 全链路连通性
curl -s http://localhost:8080/api/health | python3 -m json.tool

# 查看当前同步开关、模式（mock/live）及限流配置
curl -s http://localhost:8080/api/sync/status | python3 -m json.tool

# 手动触发指定业务域同步（开发环境默认 YS_SYNC_MODE=mock，不请求真实 ERP）
curl -s -X POST http://localhost:8080/api/sync/trigger/sales_order | python3 -m json.tool
```

---

## 八、 发版前自检清单

```bash
# 1. 后端代码规范检查
cd ~/ironman-platform/api
uv run ruff check .
uv run ruff format --check .

# 2. 前端 TypeScript 类型检查与生产构建验证
cd ~/ironman-platform/web
pnpm build
```

---

## 九、 常见系统故障排查速查表

| 故障现象 | 排查命令 | 常见原因与解决办法 |
| :--- | :--- | :--- |
| `/api/health` 返回 `degraded` | `docker compose logs --tail=50 api` | 容器内连宿主机 PG 时，`.env` 中的 `DB_HOST` 仍为 `127.0.0.1`（容器部署需改为 `host.docker.internal` 或内网 IP）。 |
| 前端请求 `/api` 报 `502 Bad Gateway` | `docker compose ps` + `docker compose logs api` | `api` 容器启动报错崩溃，或 `uvicorn` 尚未监听 `8000` 端口。 |
| 修改 `.env` 后不生效 | `docker compose up -d --force-recreate api` | `docker compose restart` 不会重载环境变量，必须重建容器。 |
| 磁盘空间被旧镜像占满 | `docker image prune -f` | 频繁 `--build` 产生大量悬空镜像，定期清理即可。 |