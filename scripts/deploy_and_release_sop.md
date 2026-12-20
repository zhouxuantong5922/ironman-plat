# 上海铁人消防统一数智平台（ironman-platform）部署、发版与运维交接手册

> **适用范围**：`ironman-platform`（FastAPI + async SQLAlchemy + Alembic + PostgreSQL 16 + React/Vite/TS）  
> **文档定位**：面向开发与运维交接人员的标准操作手册（SOP），完整覆盖 **全新环境首次部署**、**GitHub 代码与 Tag 同步**、**日常增量发版**、**一键回滚** 与 **生产踩坑速查**。

---

## 1. 环境分工与架构边界（务必先看）

为防止误操作，本平台严格区分 **开发机** 与 **生产机** 的执行边界：

| 节点 | 角色与位置 | 主要职责 | 允许执行的脚本 |
| :--- | :--- | :--- | :--- |
| **开发机（DEV）** | 本地 WSL (Ubuntu 24.04)，目录 `~/ironman-platform` | 日常编码、前后端门禁检查、Git 提交与推送 GitHub、构建 Docker 镜像并导出离线包 | `scripts/dev_release_pack.sh` |
| **生产应用机（PROD）** | 内网 CentOS 9，目录 `/opt/ironman-platform` | 运行 `api`、`web`、`sync-worker` 三个 Docker 容器，前端由宿主机/外部 Nginx 反代 | `scripts/deploy_prod.sh` |
| **生产数据库（PG 16）** | 内网独立库（如 `192.168.60.206:15432`，库 `ironman_prod`） | 承载业务同步数据、平台配置、AI 密钥与个人历史对话、审批/需求台账 | 仅通过 `alembic upgrade head` 增量升级 |

> **核心红线**：
> 1. **严禁对已上线生产库执行全库覆盖脚本**（如 `export_dev_db.sh`、`promote_test_to_prod.sh` 仅限空库首版初始化）。
> 2. **脚本统一用 `bash` 执行**（不要用 `sh`，避免 CentOS/Ubuntu 下 `dash` 不支持 `pipefail`）。
> 3. **生产 `.env` 中任何含 `$` 符号的密码必须用单引号 `'...'` 包裹**，否则 Docker Compose v2 会把 `$xxx` 解析成空环境变量导致鉴权失败。

---

## 2. 全新环境首次部署 SOP（从 0 到 1）

适用于新服务器搭建生产环境或灾备重建。

### 2.1 数据库准备（PostgreSQL 16）
在生产 PostgreSQL 实例创建专用库与最小权限账号（认证方式 `scram-sha-256`）：

```sql
CREATE ROLE ironman_app WITH LOGIN PASSWORD '<强密码>';
CREATE DATABASE ironman_prod OWNER ironman_app ENCODING 'UTF8';
-- 如启用 YonSuite 独立镜像库，按需同时创建 ys_mirror_prod
```

### 2.2 生产应用机目录初始化（CentOS 9）
```bash
sudo mkdir -p /opt/ironman-platform/{dist-images,backups,scripts}
sudo chown -R <运维账号>:<运维账号> /opt/ironman-platform
```

从开发机拷贝首次部署必备的 3 个文件到 `/opt/ironman-platform/`：
- `docker-compose.yml`
- `scripts/deploy_prod.sh`
- `.env.prod.example`（拷贝后重命名为 `.env`）

### 2.3 填写生产 `.env` 关键配置
```bash
cd /opt/ironman-platform
cp .env.prod.example .env
vim .env
```

必须逐项核对以下关键字段：
- `NODE_ENV=production`（硬锁，非 `production` 脚本会拒绝启动）
- `AUTH_DEV_BYPASS=false`（硬锁，禁止绕过登录）
- `IMAGE_REGISTRY=ironman`、`IMAGE_TAG=v1.0.0`（与本次导入的镜像版本一致）
- `BIND_IP=127.0.0.1`（Nginx 同机部署用 `127.0.0.1`；独立 Nginx 机改为 `0.0.0.0`）
- `API_HOST_PORT=18000`、`WEB_HOST_PORT=18080`
- `DATABASE_URL='postgresql+asyncpg://ironman_app:<密码>@192.168.60.206:15432/ironman_prod'`（**含 `$` 务必单引号**）
- `COOKIE_SECURE=false`（纯内网 HTTP IP 访问时必须为 `false`；启用 HTTPS 域名后改 `true`）
- `JWT_SECRET`：替换为 32 位以上随机密钥（不能残留 `REPLACE_ME_`）
- `YS_SYNC_ENABLED=false`（首版验收通过后再改为 `true` 开启 YonSuite 定时同步）
- 钉钉直连 OAuth2 参数：`DINGTALK_APP_KEY`、`DINGTALK_APP_SECRET`、`DINGTALK_CORP_ID`、`DINGTALK_REDIRECT_URI`

### 2.4 宿主机 Nginx 反向代理配置
参考仓库 `deploy/nginx.conf.example`，重点保留以下 3 项参数（关系到 CSV 导出、AI 长推理与附件上传）：

```nginx
client_max_body_size 50m;

location /api/ {
    proxy_pass http://127.0.0.1:18000/api/;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_connect_timeout 15s;
    proxy_read_timeout 120s;
    proxy_send_timeout 120s;
    proxy_buffering off;
}

location / {
    proxy_pass http://127.0.0.1:18080;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
}
```

校验并重载 Nginx：
```bash
sudo nginx -t && sudo systemctl reload nginx
```

### 2.5 首版建表、启动与（可选）冷启动导数
```bash
cd /opt/ironman-platform
# 导入首版离线镜像并自动执行 alembic upgrade head + 启动 + 健康验收
bash scripts/deploy_prod.sh v1.0.0
```
- 若首版需要把测试库初始存量业务数据一次性迁入空生产库，仅在**首版空库阶段**按历史工具 `export_dev_db.sh` / `import_prod_db.sh` 执行一次，之后切换 `YS_SYNC_ENABLED=true` 由 `sync-worker` 自主增量同步。
- 首次登录：使用本地应急管理员账号登录系统，配置钉钉通讯录同步与角色权限。

---

## 3. 日常增量发版标准流程（固定 4 步闭环）

以发布 `v1.1.0` 为例，后续每次发版（`v1.1.1`、`v1.2.0` 等）均严格复用此流程。

### 步骤 1：【开发机 WSL】提交代码并同步 Tag 到 GitHub
```bash
cd ~/ironman-platform

# 1. 确认前后端质量门禁全绿
(cd api && uv run ruff check .)
(cd web && pnpm build)

# 2. 查看改动并提交到本地仓库（确认未把 .env 或密钥文件加入暂存区）
git status
git add -A
git commit -m "release(v1.1.0): 规划评估台 + 铁人 AI 统一工作台原生查表与个人历史对话"

# 3. 推送代码到 GitHub 主分支
git push origin main

# 4. 打附注版本 Tag 并推送到 GitHub
git tag -a v1.1.0 -m "Release v1.1.0: Roadmap console & AI Hub native read-only agent"
git push origin v1.1.0
```

> **Tag 常用维护命令（如打错需要重打）**：
> ```bash
> # 删除本地与远程错误 Tag
> git tag -d v1.1.0
> git push origin :refs/tags/v1.1.0
> # 重新打 Tag 并推送
> git tag -a v1.1.0 -m "Release v1.1.0" && git push origin v1.1.0
> ```
> 如需一次性推送所有本地未推的 Tag：`git push origin --tags`。

### 步骤 2：【开发机 WSL】一键构建镜像并导出离线包
```bash
cd ~/ironman-platform
bash scripts/dev_release_pack.sh v1.1.0
```

脚本会自动完成：
1. 后端 `uv run ruff check .` 与前端 `pnpm build` 门禁检查
2. 构建 `ironman/ironman-api:v1.1.0` 与 `ironman/ironman-web:v1.1.0`
3. 导出离线镜像包与完整性校验文件：
   - `dist-images/ironman-images-v1.1.0.tar.gz`
   - `dist-images/ironman-images-v1.1.0.tar.gz.sha256`

### 步骤 3：【开发机 WSL → 生产机 CentOS 9】传输离线包
```bash
# 传输镜像包与 SHA256 校验文件
scp dist-images/ironman-images-v1.1.0.tar.gz \
    dist-images/ironman-images-v1.1.0.tar.gz.sha256 \
    <运维账号>@<生产IP>:/opt/ironman-platform/dist-images/

# 若 deploy_prod.sh 有更新（例如首次升级标准化脚本），顺带同步一次：
scp scripts/deploy_prod.sh <运维账号>@<生产IP>:/opt/ironman-platform/scripts/
```

### 步骤 4：【生产机 CentOS 9】一键增量发布
```bash
cd /opt/ironman-platform
bash scripts/deploy_prod.sh v1.1.0
```

脚本会自动依次完成：
1. `.env` 安全锁检查（`NODE_ENV=production`、`AUTH_DEV_BYPASS=false`、无占位符）
2. 校验 `tar.gz` 的 SHA256 并执行 `docker load`
3. 将当前旧版本写入 `backups/.last_image_tag`，自动更新 `.env` 的 `IMAGE_TAG=v1.1.0`
4. 若宿主机已安装 `pg_dump`，自动在迁移前备份表结构到 `backups/pre-release-v1.1.0-*.sql.gz`
5. 执行 `docker compose run --rm --no-deps api alembic upgrade head`（纯增量升级数据库表结构）
6. 执行 `docker compose up -d` 平滑重启 `api`、`web`、`sync-worker`
7. 自动轮询 `/api/health` 确认服务就绪，并将本次发版写入 `backups/release_history.log`

---

## 4. 发版后 2 分钟验收清单

1. **接口与容器健康**：`docker compose ps` 确认 `ironman-api`、`ironman-web`、`ironman-sync-worker` 均为 `Up (healthy)`。
2. **规划评估台（`/roadmap`）**：打开页面确认默认规划项已自动初始化，可编辑状态并保存。
3. **AI 统一工作台（`/ai-hub`）**：
   - **首次上线配置**（后续发版自动保留在库中，无需重复填）：点击右上角 **「模型配置、验证与审计」**，填入生产环境 DeepSeek / 阿里云百炼千问 / 本地 Ollama / WeKnora 的地址与 API Key → 点击 **「一键测试」** → 点击 **「保存并切为 Live」**。
   - **容器内网络地址注意**：
     - 若 Ollama / WeKnora 与 `ironman-api` 部署在**同一台宿主机**，Base URL 请填 `http://host.docker.internal:11434`（切勿填 `127.0.0.1`）。
     - 若部署在**独立内网 GPU/应用机**，直接填内网 IP（如 `http://192.168.x.x:11434`）。
   - **功能验收**：点选 1 张推荐卡片发出提问，确认真实业务明细表正常渲染、底部耗时诊断条无红字报错、左侧历史对话自动保存、联网开关默认关闭且可手动切换。
4. **多用户隔离确认**：用两个不同钉钉/本地账号分别登录 `/ai-hub`，确认各自仅能看到自己的历史会话。

---

## 5. 应急回滚与常见排错速查

### 5.1 一键回滚上一版本（生产机 CentOS 9）
```bash
cd /opt/ironman-platform
bash scripts/deploy_prod.sh --rollback
```
- 脚本会读取 `backups/.last_image_tag`，自动把 `.env` 的 `IMAGE_TAG` 切回上一版并重启容器。
- **安全机制**：回滚模式默认**跳过 Alembic 降级**，保留现有数据库表结构与已产生的新业务/历史对话数据，避免误删数据。

### 5.2 生产高频问题速查表

| 现象 | 常见原因 | 解决方案 |
| :--- | :--- | :--- |
| `deploy_prod.sh` 报 `pipefail` 语法错 | 使用了 `sh scripts/deploy_prod.sh` | 改用 `bash scripts/deploy_prod.sh` |
| 容器启动报数据库密码认证失败 | `.env` 中密码含 `$` 未加单引号，被 Compose 展开 | 将整串 `DATABASE_URL` 或密码用单引号 `'...'` 包裹 |
| 登录后刷新页面退回登录页 | HTTP IP 访问时 `.env` 误设 `COOKIE_SECURE=true` | 非 HTTPS 环境保持 `COOKIE_SECURE=false` |
| AI 通道测试报连接拒绝（Connection refused） | 容器内填写了 `http://127.0.0.1:11434` | 同宿主机改 `http://host.docker.internal:11434`，跨机填内网 IP |
| AI 问答 60 秒报 504 Gateway Timeout | 外部 Nginx `proxy_read_timeout` 过短 | 确认 Nginx `/api/` 块已配置 `proxy_read_timeout 120s;` |
| 查看实时后端日志 | 排查接口或同步异常 | `docker compose logs -f --tail=100 api` 或 `sync-worker` |

---

## 6. 交接资产与配置位置清单（交接备忘）

| 资产类别 | 存放位置 | 说明 |
| :--- | :--- | :--- |
| 源代码与版本 Tag | GitHub 仓库（`main` 分支 + `vX.Y.Z` Tags） | 每次发版必须先 `push main` 和 `push <tag>` |
| 开发机打包脚本 | `scripts/dev_release_pack.sh` | 仅在开发机运行，产出 `dist-images/*.tar.gz` |
| 生产机发版脚本 | `/opt/ironman-platform/scripts/deploy_prod.sh` | 仅在生产机运行，支持发版与 `--rollback` |
| 生产环境变量 | `/opt/ironman-platform/.env` | 含数据库、JWT、钉钉、YonSuite 密钥（**严禁提交 Git**） |
| AI 模型密钥与配置 | 生产库 `sys_ai_provider_configs` 表 | 通过 `/ai-hub` 前台维护，脱敏展示，发版自动保留 |
| 历史发版日志与备份 | `/opt/ironman-platform/backups/` | 含 `release_history.log`、`.last_image_tag` 与迁移前 schema 备份 |
