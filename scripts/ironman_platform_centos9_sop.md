# Ironman-Platform CentOS 9 生产部署、日常操作、运维与故障排查 SOP

**适用项目**：企业统一数智平台（`ironman-platform`：FastAPI + React/Vite + PostgreSQL 16 + 用友 YonSuite 双通道同步 Worker）  
**部署架构**：CentOS Stream 9 单机 Docker Compose（`api` + `web` + `sync-worker`），由 `web` 容器内置 Nginx 同源反代 `/api/` 至 `api:8000`，**无需部署宿主机 Nginx**，直接通过 `http://<CentOS9_IP>:18080`（或 `:80`）提供服务。  
**数据库信息**：PostgreSQL 16，`192.168.60.206:15432`，应用账号 `ironman_app`，主业务库 `ironman_prod`。

---

## 一、环境拓扑与数据库规划

### 1. 服务组件与端口映射

| 组件 | 容器名 | 内部端口 | 宿主机端口 | 职责说明 |
| :--- | :--- | :--- | :--- | :--- |
| 前端与同源入口 | `ironman-web` | `80` | `18080`（可改 `80`） | 托管前端静态资源，内置 `location /api/` 反代至 `http://api:8000` |
| 后端 API 服务 | `ironman-api` | `8000` | `18000`（仅调试用） | FastAPI 业务接口、JWT/Cookie 鉴权、钉钉 OAuth、用友同步控制面 |
| 用友异步同步引擎 | `ironman-sync-worker` | 无 | 无 | 独立常驻进程，实时读取 `sync_ys_settings` 执行双通道增量与夜间对账 |
| 生产主数据库 | 独立 PG 16 | `15432` | `192.168.60.206:15432` | 承载全部业务表、用友镜像数据、用户/钉钉通讯录与 Alembic 迁移历史 |

### 2. 生产数据库清单（建几个库、导几个库）

| 数据库名 | 是否必须创建 | 是否导入数据 | 说明 |
| :--- | :--- | :--- | :--- |
| **`ironman_prod`** | **必须创建** | **需要（仅导此库）** | 主业务库，包含全部 `sync_ys_*`（68 万+行用友镜像）、`sys_*`（账号/角色/钉钉）、`mrp_*`、`cockpit_*` 与 `alembic_version` |
| **`ys_mirror_prod`** | **建议建空库** | **不需要导入** | 供 `/api/health` 探活与未来读写分离预留；若不建空库，可将 `.env` 中 `DB_YS_MIRROR_DATABASE` 直接指向 `ironman_prod` |
| `ironman_test` | 生产**不建** | 不需要 | 仅开发/CI 跑鉴权清表类单测使用 |

### 3. 四项关键避坑约束（部署前必读）

1. **纯 HTTP IP 访问必须关 `COOKIE_SECURE`**：无 HTTPS 时 `.env` 必须设 `COOKIE_SECURE=false`，否则浏览器会静默丢弃登录 Cookie 导致反复跳回登录页。
2. **密码含 `$` 符号必须加单引号**：Docker Compose v2 读取 `env_file: .env` 会对未加引号的值做 `$VAR` 展开，`.env` 中必须写 `DB_PASSWORD='3edc$RFV'`；命令行执行 `psql`/`pg_dump`/`pg_restore` 时也必须用单引号 `PGPASSWORD='3edc$RFV'`。
3. **脚本统一用 `bash` 执行**：所有 `.sh` 脚本均依赖 `bash` 特性（`pipefail`、`BASH_SOURCE`），在 Ubuntu/WSL 或 CentOS 上请使用 `bash ./scripts/xxx.sh` 或 `./scripts/xxx.sh`，勿用 `sh`。
4. **开发库与生产库严禁混用**：首次迁移后，生产数据仅由生产 `sync-worker` 对接用友 API 维护；开发机仅向生产推送代码与 Alembic 迁移脚本，绝不再次覆盖生产库。

---

## 二、首次生产部署 SOP

### 步骤 1：在开发机生成固化部署套件

在开发机仓库根目录执行（已执行过可跳过，脚本幂等）：

```bash
cd ~/ironman-platform
python3 scripts/prepare_centos9_prod_deploy.py --repo-root .
```

该脚本会自动配置好 `web/nginx.conf`（`/api/` 同源反代）、`docker-compose.yml`（`web` 依赖 `api`）、V3 控制面 Alembic 迁移、`deploy/init_prod_db.sql`、`deploy/.env.prod.ip.template`、`scripts/export_dev_db.sh`、`scripts/import_prod_db.sh`、`scripts/deploy_prod.sh` 与 `scripts/release_to_prod.sh`。

### 步骤 2：在 PostgreSQL 服务器完成授权与建预留库

登录 PostgreSQL 服务器（`192.168.60.206`）切换至 `postgres` 系统用户，**不加 `-h`** 走本机 Unix Socket 免密执行（PG 15/16 必须显式授予 `public` schema 写权限，否则 Alembic 迁移会失败）：

```bash
psql -p 15432 -U postgres -v ON_ERROR_STOP=1 <<'SQL'
ALTER DATABASE ironman_prod OWNER TO ironman_app;
GRANT ALL PRIVILEGES ON DATABASE ironman_prod TO ironman_app;

\connect ironman_prod
ALTER SCHEMA public OWNER TO ironman_app;
GRANT ALL ON SCHEMA public TO ironman_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO ironman_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO ironman_app;

\connect postgres
SELECT 'CREATE DATABASE ys_mirror_prod OWNER ironman_app ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'ys_mirror_prod')\gexec

GRANT ALL PRIVILEGES ON DATABASE ys_mirror_prod TO ironman_app;
\connect ys_mirror_prod
ALTER SCHEMA public OWNER TO ironman_app;
GRANT ALL ON SCHEMA public TO ironman_app;
SQL
```

验证 `ironman_app` TCP 远程登录正常：

```bash
PGPASSWORD='3edc$RFV' psql -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod -c "SELECT current_user, current_database();"
```

### 步骤 3：首次数据库初始化（推荐复用开发库 68 万行底座）

#### 方案 A：导入开发库已有数据与账号（推荐，省去首次数小时全量拉取）

1. 在开发机停掉本地同步并导出（剥离开发机属主与权限）：
   ```bash
   cd ~/ironman-platform
   ./scripts/dev_sync_ctl.sh stop
   bash ./scripts/export_dev_db.sh
   ```
2. 导入到生产 `ironman_prod` 并清理开发机遗留运行态：
   ```bash
   # 开发机能直连 192.168.60.206:15432 时直接执行：
   DUMP_FILE=$(ls -1t backups/ironman_dev_init_*.dump | head -n 1)
   PGPASSWORD='3edc$RFV' pg_restore \
     -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod \
     --clean --if-exists --no-owner --no-privileges --exit-on-error \
     "${DUMP_FILE}"

   PGPASSWORD='3edc$RFV' psql -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod -v ON_ERROR_STOP=1 <<'SQL'
   UPDATE sync_ys_watermarks SET status = 'partial', last_error = '首次导入生产：已复位运行态' WHERE status IN ('running', 'queued');
   UPDATE sync_ys_backfill_jobs SET status = 'cancelled', finished_at = (clock_timestamp() AT TIME ZONE 'UTC') WHERE status IN ('running', 'queued');
   UPDATE sync_ys_rate_limit SET next_allowed_at = (clock_timestamp() AT TIME ZONE 'UTC') WHERE id = 'global';
   SELECT COUNT(*) AS prod_ys_records FROM sync_ys_records;
   SQL
   ```
   > 若开发机无法直连数据库，先 `scp backups/ironman_dev_init_*.dump root@<CentOS9_IP>:/opt/ironman-platform/backups/`，再在 CentOS 9 执行 `bash ./scripts/import_prod_db.sh backups/ironman_dev_init_*.dump`。

#### 方案 B：纯空库冷启动（仅在不需要迁移历史数据时使用）

跳过导入，待步骤 5 容器启动完成后执行一次初始化管理员：

```bash
docker compose exec api python -m app.scripts.init_admin --username admin --must-change-password
```

### 步骤 4：配置 CentOS 9 生产 `.env`

```bash
cd /opt/ironman-platform
cp deploy/.env.prod.ip.template .env && chmod 600 .env
openssl rand -hex 32   # 复制输出填入 AUTH_JWT_SECRET
vi .env
```

必须核对的关键字段：

| 配置项 | 生产推荐值 | 说明 |
| :--- | :--- | :--- |
| `NODE_ENV` | `production` | 强制开启生产安全锁 |
| `AUTH_DEV_BYPASS` | `false` | 禁止免登 |
| `BIND_IP` | `0.0.0.0` | 允许局域网直接通过 IP 访问 |
| `WEB_HOST_PORT` | `18080`（或 `80`） | 前端与 `/api/` 统一入口端口 |
| `DB_PASSWORD` | `'3edc$RFV'` | **必须单引号包裹**，防止 `$RFV` 被展开 |
| `DB_YS_MIRROR_PASSWORD` | `'3edc$RFV'` | 同上 |
| `COOKIE_SECURE` | `false` | 纯 HTTP IP 直连必须为 `false`（后续上 HTTPS 再改 `true`） |
| `AUTH_COOKIE_NAME` | `ironman_access_token` | 保持默认即可 |
| `YS_SYNC_ENABLED` | 验收前 `false`，验收后 `true` | 割接保护开关 |
| `YS_BASE_URL` | `https://c1.yonyoucloud.com` | 用友实际租户网关地址 |
| `DINGTALK_REDIRECT_URI` | `/auth/callback` | 启用钉钉扫码时，需在钉钉开放平台白名单登记 `http://<CentOS9_IP>:18080/auth/callback` |

### 步骤 5：构建镜像、数据库迁移、启动与放行防火墙

```bash
cd /opt/ironman-platform
BUILD_LOCAL=1 bash ./scripts/deploy_prod.sh

# 放行前端统一入口端口（如 .env 改为 80 则放行 80/tcp）
firewall-cmd --permanent --add-port=18080/tcp
firewall-cmd --reload
```

### 步骤 6：上线验收与开启生产定时同步

1. 浏览器访问 `http://<CentOS9_IP>:18080`，使用 `admin` 登录（或钉钉扫码登录）。
2. 进入「用友 YonSuite 数据同步中心」，核对：
   - 顶部状态栏显示 `NODE_ENV: production`、`YS_SYNC_MODE: live`、`Sync Worker: 在线`、`调度模式: auto (07:00-22:00)`。
   - 68 万+ 行单据镜像明细、业财拓扑、MRP 看板数据完整可查。
3. 验收通过后，正式打开生产同步开关：
   ```bash
   cd /opt/ironman-platform
   sed -i 's/^YS_SYNC_ENABLED=false/YS_SYNC_ENABLED=true/' .env
   docker compose up -d api sync-worker
   ```
4. 在前端顶部点一次「⚡ 一键快通道 (近72h)」，确认 `sales_order`、`scm_purchase_order`、`mfg_bom` 等核心表水位游标推进到当天最新时间。

---

## 三、日常操作 SOP（前端管理 + 开发机规范）

### 1. 前端统一控制面日常操作（免登终端、免重启 Worker）

「用友 YonSuite 数据同步中心」的全局设置与控制面参数已全部下沉至 `sync_ys_settings`，前端修改后 Worker 下个周期（默认 30 秒内）自动生效：

| 日常场景 | 前端操作位置 | 实际效果 |
| :--- | :--- | :--- |
| 盘中急需拉取当天最新单据 | 顶部「**⚡ 一键快通道 (近72h)**」 | 按核心锚点优先顺序触发全部 23 张快通道表近 72h 热增量，跳过慢表 |
| 调整白天/夜间切换时段或轮询频率 | 「**单元配置与全局设置**」Tab → 保存 | 实时修改 `worker_channel_mode`、`fast_channel_start_hour/end_hour`、`worker_poll_seconds`、`qps_limit`，免重启 |
| 发现任务卡在 `running/queued` | 顶部「**清理僵尸任务**」 | 清理超时运行态与过期限流冷却，保留已同步断点，返回 PG 残留锁数 |
| 计划维护或停机前安全落盘 | 顶部「**安全暂停 (关机前)**」 | 将调度置为 `paused`，等待在跑任务写完当前页保存断点并清理运行态 |
| 维护结束后恢复自动调度 | 顶部「**恢复自动调度**」 | 恢复为 `auto`（07:00–22:00 快通道，22:00–07:00 慢表与对账） |
| 单表补拉或调整频率 | 「**单元配置与全局设置**」单表行 / 水位线行「触发同步」 | 独立开关单表 `auto_sync_enabled` 与 `interval_minutes` |

### 2. 用友 34 接口双通道分级策略速查

| 分级 | 数量 | 代表单据 | 白天通道（07:00–22:00） | 夜间通道（22:00–07:00） |
| :--- | :--- | :--- | :--- | :--- |
| **A 类（真 `pubts` 过滤）** | 19 张 | 销售订单/发货/出库/发票、采购请购/订单/到货/入库/发票、生产/委外/质检/BOM、收付款、员工 | 每 15 分钟快通道近 72h 热增量 | 常规增量与差额对账 |
| **B 类（替代过滤生效）** | 3 张 | 项目档案(`top.pubts_range`)、仓库档案(`top.pubts_range`)、MRP计划订单(`startDate/endDate`) | 纳入快通道，自动走对应替代过滤 | 常规增量 |
| **C 类（会计期间过滤）** | 1 张 | 总账凭证(`fin_gl_voucher`) | 纳入快通道，按当月/上月会计期间拉取 | 常规增量 |
| **B 类（仅支持全量/慢表）** | 7 张 | 现存量、物料、供应商、客户、科目余额、应收/应付事务单 | **白天自动跳过**，不抢占 QPS | 夜间低峰全量更新与对账 |
| **D 类（组织/快照）** | 4 张 | 组织、部门、角色、存货成本快照 | 按需手工或低频同步 | 夜间同步 |

### 3. 非 24 小时开发机日常开关机 SOP

| 时机 | 开发机命令 | 说明 |
| :--- | :--- | :--- |
| 每天开机开发前 | `./scripts/dev_sync_ctl.sh start` | 清理上次残留孤儿进程、僵尸水位线与限流冷却后再启动 |
| 盘中检查状态 | `./scripts/dev_sync_ctl.sh status` | 查看进程存活、Worker 心跳、统一控制面配置、PG 锁与核心表水位 |
| 每天下班/休眠前 | `./scripts/dev_sync_ctl.sh stop` | 先在前端点「安全暂停」或直接执行此命令，等待当前页落盘后再停进程 |
| 跑本地代码检查 | `cd api && uv run ruff check . && uv run pytest -q` | `tests/conftest.py` 已加防误删护栏：连接非 `*_test` 库时自动跳过全表清库测试，不会再清空 `admin` 与钉钉通讯录 |

---

## 四、运维与增量发布 SOP

### 1. 后续增量开发推送与表/字段变更标准流程

**核心红线**：严禁直接在生产库手工 `ALTER TABLE`；所有新增表、新增字段、索引调整必须沉淀为 Alembic 迁移文件，随代码一起发布。

#### 第一步：开发机编写幂等迁移脚本（仅在有表/字段变更时）

```bash
cd ~/ironman-platform/api
uv run alembic revision -m "add_xxx_field"
```

在 `api/alembic/versions/` 新生成的迁移文件中编写 `upgrade()` / `downgrade()`（推荐使用 `ADD COLUMN IF NOT EXISTS` / `CREATE TABLE IF NOT EXISTS` 保持幂等），并在开发机先验证通过：

```bash
uv run alembic upgrade head
uv run alembic current
```

#### 第二步：开发机一键增量发布到生产 CentOS 9

```bash
cd ~/ironman-platform
bash ./scripts/release_to_prod.sh root@<CentOS9_IP>
```

脚本会自动串联 6 个固化动作，全程**绝不覆盖生产 `.env`、绝不清空生产账号与历史业务数据**：

1. **本地门禁**：执行 `uv run ruff check .`、`uv run pytest -q`、`pnpm build`，任一失败即刻中断。
2. **安全同步代码**：`rsync` 推送增量代码到 `/opt/ironman-platform`（自动排除 `.env`、`backups/`、`node_modules/`、`.venv/`）。
3. **发版前自动备份**：在 CentOS 9 自动 `pg_dump` 当前 `ironman_prod` 至 `/opt/ironman-platform/backups/`（自动滚动保留最近 10 份）。
4. **优雅停 Worker**：执行 `docker compose stop -t 15 sync-worker`，防止升级瞬间产生僵尸锁。
5. **自动结构迁移**：执行 `docker compose run --rm --no-deps api alembic upgrade head`，无痛应用新增表/字段。
6. **重建启动与验活**：重建 `api`/`web` 镜像、滚动启动 3 个容器并校验 `http://127.0.0.1:18080/api/health`。

### 2. 日常运维巡检清单

```bash
cd /opt/ironman-platform

# 1. 查看 3 个容器运行状态与健康状态
docker compose ps

# 2. 查看后端与 Worker 最近 100 行日志
docker compose logs --tail=100 api
docker compose logs --tail=100 sync-worker

# 3. 校验同源健康接口（应返回 node_env=production, main_db=ok, ys_mirror=ok）
curl -s http://127.0.0.1:18080/api/health && echo

# 4. 检查生产 PG 当前是否有残留 advisory 锁或异常慢查询
PGPASSWORD='3edc$RFV' psql -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod -c \
  "SELECT COUNT(*) AS advisory_locks FROM pg_locks WHERE locktype='advisory' AND granted=true;"
```

### 3. 版本回滚与数据恢复 SOP

若某次增量发布后发现表结构或业务逻辑异常，可按以下步骤在 3 分钟内回滚：

```bash
cd /opt/ironman-platform
# 1. 停止应用写入
docker compose stop sync-worker api

# 2. 仅回滚最近一次 Alembic 结构变更（若数据未受损）
docker compose run --rm --no-deps api alembic downgrade -1

# 3. 若需完整恢复发版前数据库快照（查看 backups/ 下最新 pre_deploy_*.dump）
ls -lh backups/
PGPASSWORD='3edc$RFV' pg_restore \
  -h 192.168.60.206 -p 15432 -U ironman_app -d ironman_prod \
  --clean --if-exists --no-owner --no-privileges \
  backups/ironman_prod_pre_deploy_YYYYMMDD_HHMMSS.dump

# 4. 重新启动容器
docker compose up -d
```

### 4. 后续接入域名与 HTTPS（外部 Nginx）时的切换清单

未来如果正式启用域名与 HTTPS，只需改 3 处：

1. `.env` 中将 `COOKIE_SECURE=false` 改为 `COOKIE_SECURE=true`，将 `BIND_IP=0.0.0.0` 改回 `127.0.0.1`。
2. 参考 `deploy/nginx.conf.example` 配置外部 HTTPS 反代指向 `127.0.0.1:18080`（保留 `X-Forwarded-Proto` 与 `Host` 请求头）。
3. 钉钉开放平台将回调白名单更新为 `https://<你的域名>/auth/callback`，随后执行 `docker compose up -d`。

---

## 五、高频故障排查 SOP

| 编号 | 故障现象 | 常见根因 | 排查与修复命令 |
| :--- | :--- | :--- | :--- |
| **F01** | `asyncpg.exceptions.InvalidPasswordError: password authentication failed for user "ironman_app"` | Docker Compose v2 读取未加引号的 `.env` 时把密码中的 `$RFV` 当变量展开成空串 | 在 `.env` 中给密码加单引号：`DB_PASSWORD='3edc$RFV'`、`DB_YS_MIRROR_PASSWORD='3edc$RFV'`；验证：`docker compose run --rm --no-deps api python -c 'import os; print(len(os.environ["DB_PASSWORD"]))'` 应为 `8` |
| **F02** | `admin` 输入正确密码提示登录成功，但刷新后立刻跳回登录页 | 纯 HTTP IP 访问下 `.env` 中 `COOKIE_SECURE=true`，浏览器拒绝保存 Cookie | 将 `.env` 中 `COOKIE_SECURE=false`，执行 `docker compose up -d api` |
| **F03** | 浏览器打开正常，但登录或所有列表接口报 404 / JSON 解析失败（返回 HTML） | `web/nginx.conf` 缺少 `/api/` 反代规则，或 `ironman-api` 容器异常退出 | 检查 `docker compose ps` 与 `docker compose logs --tail=50 api`；确认 `web/nginx.conf` 包含 `location /api/ { proxy_pass http://api:8000; }` 并重新 `BUILD_LOCAL=1 bash ./scripts/deploy_prod.sh` |
| **F04** | `alembic upgrade head` 报错 `permission denied for schema public` | PG 15/16 默认回收了非 owner 对 `public` schema 的创建权限 | 在 PG 宿主机以 `postgres` 身份执行本文第二章步骤 2 的 `ALTER SCHEMA public OWNER TO ironman_app;` 授权 SQL |
| **F05** | PG 本机执行 `psql -h 192.168.60.206 -U postgres` 报 `fe_sendauth: no password supplied` | 加了 `-h` 触发 TCP 密码校验，而 `postgres` 未设置密码 | 去掉 `-h 192.168.60.206`，改为 `psql -p 15432 -U postgres` 走本机 Socket 免密认证 |
| **F06** | 同步中心多张表长期停在 `running` / `queued`，或新数据无法同步下来 | 宿主机异常断电/重启留下僵尸状态，或 `YS_SYNC_ENABLED=false` / `worker_channel_mode=paused` | 1）检查顶部状态栏是否为 `YS_SYNC_ENABLED: true` 且调度模式非 `已暂停`；2）点击前端顶部「清理僵尸任务」；3）查看 `docker compose logs --tail=80 sync-worker` |
| **F07** | `admin` 密码突然登录不了，且钉钉回调提示「您的钉钉账号尚未同步至平台通讯录」 | 误在非 `*_test` 库执行了未加护栏的全量 `pytest`，触发 `test_auth.py` 清空了 `sys_users` / `sys_departments` | 1）确认 `api/tests/conftest.py` 已启用 `DESTRUCTIVE_TEST_FILES` 护栏；2）恢复管理员：`docker compose exec api python -m app.scripts.init_admin --username admin --must-change-password`；3）登录后重新点击一次「钉钉通讯录同步」 |
| **F08** | 执行脚本报 `set: Illegal option -o pipefail` | Ubuntu/WSL 下 `sh` 指向 `dash`，不支持 `bash` 语法 | 统一改为 `bash ./scripts/xxx.sh` 或 `./scripts/xxx.sh` 执行 |
| **F09** | 钉钉扫码跳转后提示「回调域名不合法 / redirect_uri 不匹配」 | 钉钉开放平台未将当前 IP+端口的回调地址加入白名单 | 登录钉钉开放平台 → 应用管理 → 安全设置 → 重定向 URL，添加 `http://<CentOS9_IP>:18080/auth/callback` |
| **F10** | 外网/局域网其他电脑打不开 `http://<CentOS9_IP>:18080` | CentOS 9 `firewalld` 未放行端口，或 `.env` 中 `BIND_IP` 仍为 `127.0.0.1` | 1）确认 `.env` 中 `BIND_IP=0.0.0.0` 并 `docker compose up -d web`；2）执行 `firewall-cmd --permanent --add-port=18080/tcp && firewall-cmd --reload` |
