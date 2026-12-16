# Ironman 企业统一数智平台 — 生产割接与回滚操作手册 (Runbook)

本文档用于指导将 **Ironman Platform（React 19 + FastAPI + PostgreSQL 16）** 从测试环境平滑割接至 CentOS 9 生产服务器，并建立“首版测迁产 + 常态化产刷测”的双向数据闭环与应急回滚预案。

---

## 1. 架构与双向数据流闭环

```mermaid
flowchart LR
    Legacy["原 NocoBase 库（只读兜底保留）"] -->|Phase 0 抽取 21 张业务表| TestDB["测试主库 ironman_test\n(YS_SYNC_ENABLED=false)"]
    TestDB -->|首版测迁产 promote_test_to_prod.sh| ProdDB["CentOS 9 生产主库 ironman_prod\n(:15432 + pgBackRest)"]
    ProdDB -->|常态化产刷测 refresh_test_from_prod.sh| TestDB
    YS["用友 YonSuite OpenAPI"] -->|生产 sync-worker 限流增量同步| ProdDB
    ExtNginx["外部 / 宿主机 Nginx\n(80/443)"] -->|/api/ -> 127.0.0.1:18000| API["ironman-api"]
    ExtNginx -->|/ -> 127.0.0.1:18080| Web["ironman-web"]
```

- **双库隔离**：主业务库（`ironman_prod`）与用友只读镜像库（`ys_mirror_prod`）均运行于 CentOS 9 PostgreSQL 16（端口 `15432`），共包含 **21 张核心业务表 + `alembic_version` = 22 张表**。
- **单向外部写入红线**：全环境仅允许**生产环境 `sync-worker`** 在 `YS_SYNC_ENABLED=true` 时主动调用用友 YonSuite API；测试环境恒定保持 `YS_SYNC_ENABLED=false`，通过常态化产刷测获取最新生产快照。

---

## 2. 割接前检查清单（Pre-Cutover Checklist）

在执行首版割接前，逐项确认以下前置条件：

1. **CentOS 9 PostgreSQL 16（`:15432`）**
   - 已创建空生产主库 `ironman_prod` 与镜像库 `ys_mirror_prod`，以及最小权限业务账号（如 `ironman_app`、`ys_readonly`）。
   - `pg_hba.conf` 已启用 `scram-sha-256` 认证，并放行容器宿主机网段（`host.docker.internal` / Docker bridge 网段）访问 `:15432`。
2. **`pgBackRest` 基线备份就绪**
   - 确认 `pgbackrest --stanza=ironman info` 状态正常，归档链路畅通，且具备在割接前后随时触发全量/增量备份的能力。
3. **Casdoor OIDC 生产配置**
   - 在 Casdoor 生产应用中注册前端回调地址：`https://<prod-domain>/auth/callback`。
   - 确认已获取 `OIDC_ISSUER`、`OIDC_CLIENT_ID`、`OIDC_CLIENT_SECRET`，并确认管理员角色（`OIDC_ADMIN_ROLES`）或钉钉同步管理员兜底名单（`OIDC_ADMIN_USERS`）。
4. **外部 / 宿主机 Nginx 反向代理**
   - 参考 `deploy/nginx.conf.example` 配置站点，确保 `/api/` 已设置 `proxy_buffering off` 与 `proxy_read_timeout 120s`（保障大表 CSV 流式导出不截断），并透传 `X-Forwarded-Proto` 与 `Host`。
   - 保留原 NocoBase 站点配置备份（如 `.bak`），以便需要时 30 秒内切回。

---

## 3. 首版上线分步 SOP

### 步骤 3.1：构建与分发生产镜像

在构建机（开发机 / CI）执行：

```sh
# 方式 A：构建并推送至私有镜像仓库
IMAGE_REGISTRY=registry.example.com/ironman IMAGE_TAG=v1.0.0 PUSH_IMAGES=1 ./scripts/build_images.sh

# 方式 B：离线导出压缩包拷贝至生产机导入
IMAGE_REGISTRY=ironman IMAGE_TAG=v1.0.0 EXPORT_TAR=1 ./scripts/build_images.sh
# 生产机导入：gunzip -c ironman-images-v1.0.0.tar.gz | docker load
```

### 步骤 3.2：首版测迁产数据割接（含 22 表自动对账）

> 该脚本内置**目标库非空防误覆硬锁**，仅当目标 `ironman_prod` 为空库时放行（除非显式传入 `ALLOW_NON_EMPTY_TARGET=YES_OVERWRITE_PROD`）。

```sh
TGT_DB_HOST=<centos9-pg-host> \
TGT_DB_PORT=15432 \
TGT_DB_DATABASE=ironman_prod \
TGT_DB_USERNAME=ironman_app \
TGT_DB_PASSWORD='<prod-db-password>' \
./scripts/promote_test_to_prod.sh
```

确认末尾输出：
- `[OK]   alembic_version matched exactly.`
- `[PASS] Reconciliation PASSED: all 22 tables and alembic_version match 100%.`

### 步骤 3.3：准备生产 `.env` 并首次部署（保持 `YS_SYNC_ENABLED=false`）

在 CentOS 9 生产部署目录（如 `/opt/ironman-platform`）：

```sh
cp .env.prod.example .env
chmod 600 .env
# 编辑 .env：替换全部 REPLACE_ME_* 占位符，固定 IMAGE_TAG=v1.0.0
# 首次启动务必保持：NODE_ENV=production、AUTH_DEV_BYPASS=false、YS_SYNC_ENABLED=false
```

执行幂等发布脚本：

```sh
PULL_IMAGES=1 ./scripts/deploy_prod.sh
```

脚本将自动校验生产红线配置、执行 `alembic upgrade head`、启动 `api` / `web` / `sync-worker` 三个容器，并探活 `/api/health` 确认返回 `"node_env":"production"` 与 `"ys_sync_enabled":false`。

### 步骤 3.4：冒烟测试与 Casdoor 登录验收

1. 切换或预热外部 Nginx 指向 `127.0.0.1:18000`（`/api/`）与 `127.0.0.1:18080`（`/`）。
2. 访问 `https://<prod-domain>`，确认未登录时自动跳转 `/login`，通过 Casdoor / 钉钉登录回调 `/auth/callback` 后正常进入首页。
3. 抽查 6 大核心模块：经营驾驶舱与应收催收（`/cockpit`）、订单毛利（`/gross-margin`）、MRP 与项目毛利（`/mrp`）、综合经营分析与比价（`/analytics`）、数字员工 FDE（`/digital-human`）、用友同步中心只读视图（`/sync`）。
4. 验证普通员工访问管理员写接口（如修改同步配置）返回 `HTTP 403`，管理员可正常操作；验证 CSV 导出携带鉴权正常下载。

### 步骤 3.5：开启用友正式同步并执行割接后基线备份

冒烟验收全部通过后：

```sh
# 1. 将生产 .env 中 YS_SYNC_ENABLED 改为 true
sed -i 's/^YS_SYNC_ENABLED=false/YS_SYNC_ENABLED=true/' .env

# 2. 重建 api 与 sync-worker 使新环境变量生效
docker compose up -d api sync-worker

# 3. 探活确认 ys_sync_enabled=true，并观察 worker 首轮日志
curl -fsS http://127.0.0.1:18000/api/health
docker logs --tail 50 ironman-sync-worker

# 4. 在 CentOS 9 宿主机触发割接后 pgBackRest 备份
pgbackrest --stanza=ironman --type=diff backup
```

---

## 4. 常态化生产回刷测试 SOP

日常研发或排障需要用最新生产数据刷新本地/测试库 `ironman_test` 时，执行：

```sh
# 前提：本地 .env 必须明确配置 YS_SYNC_ENABLED=false（脚本强制校验，否则拒绝运行）
SRC_DB_HOST=<centos9-pg-host> \
SRC_DB_PORT=15432 \
SRC_DB_DATABASE=ironman_prod \
SRC_DB_USERNAME=ironman_app \
SRC_DB_PASSWORD='<prod-db-password>' \
./scripts/refresh_test_from_prod.sh
```

安全保障：
1. **禁刷生产硬锁**：目标库名包含 `prod`（忽略大小写）或源目同址时无条件中止。
2. **测试熔断硬锁**：校验本地 `.env` 中 `YS_SYNC_ENABLED=false`。
3. **自动对账与纵深防御**：回刷后自动运行 `scripts/db_reconcile.py` 验证 22 张表行数与 `alembic_version` 一致，并将测试库 `sync_ys_settings` 表中的 `auto_sync_enabled` 与 `dev_open_api_enabled` 置为 `false`。

---

## 5. 应急回滚方案

若割接后出现 P0 故障需要立即回滚：

1. **立即熔断用友同步（防止数据继续变更）**：
   ```sh
   cd /opt/ironman-platform
   sed -i 's/^YS_SYNC_ENABLED=true/YS_SYNC_ENABLED=false/' .env
   docker compose up -d api sync-worker
   ```
2. **外部 Nginx 切回原 NocoBase 服务**：
   ```sh
   cp /etc/nginx/conf.d/ironman.conf.legacy.bak /etc/nginx/conf.d/ironman.conf
   nginx -t && systemctl reload nginx
   ```
3. **如需回滚生产数据库（`pgBackRest` PITR / 全量恢复）**：
   ```sh
   # 停止写入服务
   docker compose stop api sync-worker
   # 在 CentOS 9 PostgreSQL 宿主机按 pgBackRest 预案停库恢复至割接前基线备份点
   systemctl stop postgresql-16
   pgbackrest --stanza=ironman --delta restore
   systemctl start postgresql-16
   ```
4. 确认原系统恢复对外服务后，保留 `ironman-api` / `ironman-sync-worker` 日志与 `scripts/db_reconcile.py` 对账输出供复盘定位。
