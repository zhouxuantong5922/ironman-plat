#!/usr/bin/env python3
"""Ironman Platform v1.6.1 Dev WSL 升级脚本

包含两项交付：
1. 生成/更新项目根目录 README.md（基于当前最新代码结构、41 同步单元、物料主数据治理、WSL 开发与 CentOS 9 离线发布流程）
2. 修复「白天差异 · 一键批量对账与物理清理工作台」中途 Failed to fetch 及异常中断被迫从头重跑的问题：
   - 后端单飞防重（默认自动复用运行中的 _batch 任务，杜绝重复并发扫描）
   - 后端逐表落盘 Checkpoint + 单表 180s 超时隔离（每完成 1 张表实时写入 result_payload，单表超时不拖垮整批）
   - 后端真·断点续扫（resume_from_job_id）：服务重启/异常中断/部分表报错时，自动继承已扫成功表结果，仅续扫剩余表或失败表，彻底告别从 1/18 重跑
   - 新增 GET /api/sync/reconcile/batch-jobs/latest 接口（自动续接运行中任务、加载中断断点或 0 秒复用 60 分钟内预演结果）
   - 前端轮询容错重试（最多 12 次退避重连，绝不清空已扫结果；提供「继续追踪该任务」「从断点续扫剩余表」「仅重扫失败表」一键操作）

用法（在开发机 WSL ~/ironman-platform 根目录执行）：
    python3 upgrade_readme_and_batch_reconcile_fix_v1_6_1.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path.cwd()

README_CONTENT = """# Ironman Platform（铁人消防企业数字化平台）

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
"""


def replace_once(content: str, old: str, new: str, label: str) -> str:
    if new in content:
        print(f"  [SKIP] {label} (已应用)")
        return content
    if old not in content:
        raise RuntimeError(f"未找到目标锚点，无法应用补丁：{label}")
    count = content.count(old)
    if count != 1:
        raise RuntimeError(f"锚点匹配了 {count} 次（预期 1 次）：{label}")
    print(f"  [OK]   {label}")
    return content.replace(old, new, 1)


def patch_readme() -> None:
    target = ROOT / "README.md"
    target.write_text(README_CONTENT, encoding="utf-8")
    print(f"[WRITE] {target.relative_to(ROOT)} ({len(README_CONTENT)} chars)")


def patch_schemas_sync() -> None:
    path = ROOT / "api/app/schemas/sync.py"
    text = path.read_text(encoding="utf-8")

    text = replace_once(
        text,
        '    purge_days: int = Field(default=0, ge=0, le=365, description="物理清理保留天数，默认 0 即刻物理清理")\n',
        '    purge_days: int = Field(default=0, ge=0, le=365, description="物理清理保留天数，默认 0 即刻物理清理")\n'
        '    force_new: bool = Field(\n'
        '        default=False,\n'
        '        description="是否忽略正在运行中的同类型批量任务并强制新建；默认 False 自动复用在跑任务避免重复扫描",\n'
        '    )\n'
        '    resume_from_job_id: str | None = Field(\n'
        '        default=None,\n'
        '        description="断点续扫源任务 ID：传入后将自动继承该任务中已成功扫描的表，仅续扫剩余表或失败表",\n'
        '    )\n',
        "schemas/sync.py: SyncBatchReconcileJobCreateRequest.force_new & resume_from_job_id",
    )

    text = replace_once(
        text,
        "class SyncReconcileJobResponse(SyncBaseModel):\n"
        "    data: SyncReconcileJobItem\n",
        "class SyncReconcileJobResponse(SyncBaseModel):\n"
        "    data: SyncReconcileJobItem\n"
        "\n"
        "\n"
        "class SyncReconcileJobOptionalResponse(SyncBaseModel):\n"
        "    data: SyncReconcileJobItem | None = None\n",
        "schemas/sync.py: SyncReconcileJobOptionalResponse",
    )

    path.write_text(text, encoding="utf-8")


def patch_reconcile_service() -> None:
    path = ROOT / "api/app/services/reconcile_service.py"
    text = path.read_text(encoding="utf-8")

    # 1. Update _run_batch_reconcile_job_bg signature to accept seed_units (for checkpoint resume)
    text = replace_once(
        text,
        "async def _run_batch_reconcile_job_bg(\n"
        "    job_id: str,\n"
        "    *,\n"
        "    scope: str,\n"
        "    target_units: list[str],\n"
        "    job_type: str,\n"
        "    remote_verify: bool,\n"
        "    purge_days: int,\n"
        "    operator_id: str | None,\n"
        ") -> None:\n",
        "async def _run_batch_reconcile_job_bg(\n"
        "    job_id: str,\n"
        "    *,\n"
        "    scope: str,\n"
        "    target_units: list[str],\n"
        "    job_type: str,\n"
        "    remote_verify: bool,\n"
        "    purge_days: int,\n"
        "    operator_id: str | None,\n"
        "    seed_units: list[dict[str, Any]] | None = None,\n"
        ") -> None:\n",
        "reconcile_service.py: _run_batch_reconcile_job_bg seed_units param",
    )

    # 2. Pre-seed counters from seed_units, build checkpoint helper, skip already-done units, add per-unit 180s timeout
    old_loop_head = (
        "            await _update_reconcile_job_progress(\n"
        "                db,\n"
        "                job_id,\n"
        '                status_val="running",\n'
        "                progress_pct=8,\n"
        '                progress_stage=f"准备按拓扑序批量处理 {total} 张业务表...",\n'
        "                started_at=utc_now_naive(),\n"
        "            )\n"
        "\n"
        "            unit_items: list[dict[str, Any]] = []\n"
        "            tot_orphan = 0\n"
        "            tot_del_remote = 0\n"
        "            tot_dup = 0\n"
        "            tot_soft_pool = 0\n"
        "            tot_would_freeze = 0\n"
        "            tot_affected = 0\n"
        "            tot_purged = 0\n"
        "            anomaly_units_count = 0\n"
        "            any_mutated = False\n"
        "\n"
        "            for idx, uk in enumerate(target_units, start=1):\n"
        "                meta = get_table_meta(uk)\n"
        '                title = (meta.title or "").strip() or uk\n'
        "                base_pct = 8 + int(((idx - 1) / max(1, total)) * 84)\n"
        "                action_verb = (\n"
        '                    "预演扫描"\n'
        '                    if job_type == "preview"\n'
        '                    else ("软删隔离" if job_type == "soft" else "软删并物理清理")\n'
        "                )\n"
        "                await _update_reconcile_job_progress(\n"
        "                    db,\n"
        "                    job_id,\n"
        "                    progress_pct=base_pct,\n"
        '                    progress_stage=f"[{idx}/{total}] 正在{action_verb}：{title} ({uk})...",\n'
        "                )\n"
        "                try:\n"
        '                    if job_type == "preview":\n'
        "                        prev = await preview_reconcile(db, uk, remote_verify=remote_verify)\n"
    )
    new_loop_head = (
        "            unit_items: list[dict[str, Any]] = []\n"
        "            tot_orphan = 0\n"
        "            tot_del_remote = 0\n"
        "            tot_dup = 0\n"
        "            tot_soft_pool = 0\n"
        "            tot_would_freeze = 0\n"
        "            tot_affected = 0\n"
        "            tot_purged = 0\n"
        "            anomaly_units_count = 0\n"
        "            any_mutated = False\n"
        "            seeded_keys: set[str] = set()\n"
        "            for su in seed_units or []:\n"
        '                suk = str(su.get("unit_key") or "").strip()\n'
        '                if not suk or su.get("error"):\n'
        "                    continue\n"
        "                seeded_keys.add(suk)\n"
        "                unit_items.append(dict(su))\n"
        '                c_o = int(su.get("orphan_count") or 0)\n'
        '                c_r = int(su.get("deleted_remote_count") or 0)\n'
        '                c_d = int(su.get("duplicate_count") or 0)\n'
        '                c_p = int(su.get("soft_deleted_total") or 0)\n'
        '                c_f = int(su.get("would_freeze_count") or 0)\n'
        '                c_a = int(su.get("affected_rows") or 0)\n'
        '                c_g = int(su.get("purged_rows") or 0)\n'
        "                tot_orphan += c_o\n"
        "                tot_del_remote += c_r\n"
        "                tot_dup += c_d\n"
        "                tot_soft_pool += c_p\n"
        "                tot_would_freeze += c_f\n"
        "                tot_affected += c_a\n"
        "                tot_purged += c_g\n"
        "                if (c_o + c_r + c_d) > 0 or c_p > 0 or c_a > 0 or c_g > 0:\n"
        "                    anomaly_units_count += 1\n"
        "\n"
        "            def _build_batch_payload(*, is_partial: bool, message: str) -> dict[str, Any]:\n"
        "                tot_anomalies_now = tot_orphan + tot_del_remote + tot_dup\n"
        "                return {\n"
        '                    "batch": True,\n'
        '                    "partial": is_partial,\n'
        '                    "scope": scope,\n'
        '                    "job_type": job_type,\n'
        '                    "remote_verify": remote_verify,\n'
        '                    "target_units": list(target_units),\n'
        '                    "total_units": total,\n'
        '                    "completed_units": len(unit_items),\n'
        '                    "anomaly_units_count": anomaly_units_count,\n'
        '                    "totals": {\n'
        '                        "orphan": tot_orphan,\n'
        '                        "deleted_remote": tot_del_remote,\n'
        '                        "duplicate": tot_dup,\n'
        '                        "total_anomalies": tot_anomalies_now,\n'
        '                        "soft_deleted_total": tot_soft_pool,\n'
        '                        "would_freeze_count": tot_would_freeze,\n'
        '                        "affected_rows": tot_affected,\n'
        '                        "purged_rows": tot_purged,\n'
        "                    },\n"
        '                    "units": list(unit_items),\n'
        '                    "message": message,\n'
        "                }\n"
        "\n"
        "            remaining_units = [uk for uk in target_units if uk not in seeded_keys]\n"
        "            init_pct = 8 + int((len(unit_items) / max(1, total)) * 84)\n"
        "            init_stage = (\n"
        '                f"断点续扫：已跳过 {len(unit_items)} 张已完成表，准备继续扫描剩余 {len(remaining_units)} 张表..."\n'
        "                if unit_items\n"
        '                else f"准备按拓扑序批量处理 {total} 张业务表..."\n'
        "            )\n"
        "            await _update_reconcile_job_progress(\n"
        "                db,\n"
        "                job_id,\n"
        '                status_val="running",\n'
        "                progress_pct=init_pct,\n"
        "                progress_stage=init_stage,\n"
        "                result_payload=_build_batch_payload(is_partial=True, message=init_stage),\n"
        "                started_at=utc_now_naive(),\n"
        "            )\n"
        "\n"
        "            per_unit_timeout_sec = 180.0\n"
        "            for uk in remaining_units:\n"
        "                idx = len(unit_items) + 1\n"
        "                meta = get_table_meta(uk)\n"
        '                title = (meta.title or "").strip() or uk\n'
        "                base_pct = 8 + int(((idx - 1) / max(1, total)) * 84)\n"
        "                done_pct = 8 + int((idx / max(1, total)) * 84)\n"
        "                action_verb = (\n"
        '                    "预演扫描"\n'
        '                    if job_type == "preview"\n'
        '                    else ("软删隔离" if job_type == "soft" else "软删并物理清理")\n'
        "                )\n"
        "                await _update_reconcile_job_progress(\n"
        "                    db,\n"
        "                    job_id,\n"
        "                    progress_pct=base_pct,\n"
        '                    progress_stage=f"[{idx}/{total}] 正在{action_verb}：{title} ({uk})...",\n'
        "                )\n"
        "                try:\n"
        '                    if job_type == "preview":\n'
        "                        prev = await asyncio.wait_for(\n"
        "                            preview_reconcile(db, uk, remote_verify=remote_verify),\n"
        "                            timeout=per_unit_timeout_sec,\n"
        "                        )\n"
    )
    text = replace_once(
        text,
        old_loop_head,
        new_loop_head,
        "reconcile_service.py: seed_units resume + _build_batch_payload + per-unit timeout",
    )

    # 3. Persist incremental checkpoint after each unit completes (including timeout/error)
    old_except_tail = (
        "                except Exception as unit_exc:\n"
        "                    await db.rollback()\n"
        '                    err_text = str(getattr(unit_exc, "detail", None) or unit_exc)[:300]\n'
        "                    logger.warning(\n"
        '                        "Batch reconcile unit %s failed: %s", uk, err_text, exc_info=True\n'
        "                    )\n"
        "                    unit_items.append(\n"
        "                        {\n"
        '                            "unit_key": uk,\n'
        '                            "title": title,\n'
        '                            "sync_category": meta.sync_category,\n'
        '                            "active_rows": 0,\n'
        '                            "orphan_count": 0,\n'
        '                            "deleted_remote_count": 0,\n'
        '                            "duplicate_count": 0,\n'
        '                            "total_anomalies": 0,\n'
        '                            "soft_deleted_total": 0,\n'
        '                            "would_freeze_count": 0,\n'
        '                            "affected_rows": 0,\n'
        '                            "purged_rows": 0,\n'
        '                            "remote_status": "error",\n'
        '                            "error": err_text,\n'
        "                        }\n"
        "                    )\n"
    )
    new_except_tail = (
        "                except TimeoutError:\n"
        "                    await db.rollback()\n"
        '                    err_text = f"单表{action_verb}超时（>{int(per_unit_timeout_sec)}s），已跳过并继续其余表"\n'
        '                    logger.warning("Batch reconcile unit %s timed out", uk)\n'
        "                    unit_items.append(\n"
        "                        {\n"
        '                            "unit_key": uk,\n'
        '                            "title": title,\n'
        '                            "sync_category": meta.sync_category,\n'
        '                            "active_rows": 0,\n'
        '                            "orphan_count": 0,\n'
        '                            "deleted_remote_count": 0,\n'
        '                            "duplicate_count": 0,\n'
        '                            "total_anomalies": 0,\n'
        '                            "soft_deleted_total": 0,\n'
        '                            "would_freeze_count": 0,\n'
        '                            "affected_rows": 0,\n'
        '                            "purged_rows": 0,\n'
        '                            "remote_status": "error",\n'
        '                            "error": err_text,\n'
        "                        }\n"
        "                    )\n"
        "                except Exception as unit_exc:\n"
        "                    await db.rollback()\n"
        '                    err_text = str(getattr(unit_exc, "detail", None) or unit_exc)[:300]\n'
        "                    logger.warning(\n"
        '                        "Batch reconcile unit %s failed: %s", uk, err_text, exc_info=True\n'
        "                    )\n"
        "                    unit_items.append(\n"
        "                        {\n"
        '                            "unit_key": uk,\n'
        '                            "title": title,\n'
        '                            "sync_category": meta.sync_category,\n'
        '                            "active_rows": 0,\n'
        '                            "orphan_count": 0,\n'
        '                            "deleted_remote_count": 0,\n'
        '                            "duplicate_count": 0,\n'
        '                            "total_anomalies": 0,\n'
        '                            "soft_deleted_total": 0,\n'
        '                            "would_freeze_count": 0,\n'
        '                            "affected_rows": 0,\n'
        '                            "purged_rows": 0,\n'
        '                            "remote_status": "error",\n'
        '                            "error": err_text,\n'
        "                        }\n"
        "                    )\n"
        "                # 每完成 1 张表立即落盘中间结果，断网、重启或异常中断后可直接从断点续扫剩余表\n"
        "                await _update_reconcile_job_progress(\n"
        "                    db,\n"
        "                    job_id,\n"
        "                    progress_pct=done_pct,\n"
        '                    progress_stage=f"[{idx}/{total}] 已完成：{title} ({uk})",\n'
        "                    result_payload=_build_batch_payload(\n"
        "                        is_partial=True,\n"
        '                        message=f"正在后台批量{action_verb}：已完成 {idx}/{total} 张表...",\n'
        "                    ),\n"
        "                )\n"
    )
    text = replace_once(
        text,
        old_except_tail,
        new_except_tail,
        "reconcile_service.py: per-unit checkpoint persistence",
    )

    # 4. Also include target_units in final succeeded payload
    text = replace_once(
        text,
        '                    "batch": True,\n'
        '                    "scope": scope,\n'
        '                    "job_type": job_type,\n'
        '                    "remote_verify": remote_verify,\n'
        '                    "total_units": total,\n',
        '                    "batch": True,\n'
        '                    "partial": False,\n'
        '                    "scope": scope,\n'
        '                    "job_type": job_type,\n'
        '                    "remote_verify": remote_verify,\n'
        '                    "target_units": list(target_units),\n'
        '                    "completed_units": len(unit_items),\n'
        '                    "total_units": total,\n',
        "reconcile_service.py: include target_units in final result_payload",
    )

    # 5. Add get_latest_batch_reconcile_job + single-flight guard + resume_from_job_id in create_batch_reconcile_job
    old_create = (
        "async def create_batch_reconcile_job(\n"
        "    db: AsyncSession,\n"
        "    *,\n"
        '    scope: str = "diff_only",\n'
        "    unit_keys: list[str] | None = None,\n"
        '    job_type: str = "preview",\n'
        "    remote_verify: bool = True,\n"
        "    purge_days: int = 0,\n"
        "    operator_id: str | None = None,\n"
        ") -> dict[str, Any]:\n"
        '    if scope not in ("diff_only", "all", "selected"):\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail=f"不支持的批量对账范围: {scope}",\n'
        "        )\n"
        '    if job_type not in ("preview", "soft", "purge"):\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail=f"不支持的批量对账类型: {job_type}",\n'
        "        )\n"
        '    if scope == "selected" and not unit_keys:\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail="选择『按勾选表对账』时请至少勾选 1 张业务表",\n'
        "        )\n"
        "\n"
        "    target_metas = await _resolve_batch_target_units(\n"
        "        db, scope=scope, unit_keys=unit_keys\n"
        "    )\n"
        "    target_keys = [m.unit_key for m in target_metas]\n"
        "\n"
        '    job_id = f"rjob-{uuid.uuid4().hex[:24]}"\n'
        "    now = utc_now_naive()\n"
        "    await db.execute(\n"
        "        text(\n"
        '            """\n'
        "            INSERT INTO sync_ys_reconcile_jobs (\n"
        "                id, unit_key, job_type, status, remote_verify, purge_days,\n"
        "                operator_id, progress_pct, progress_stage, created_at\n"
        "            ) VALUES (\n"
        "                :id, '_batch', :job_type, 'queued', :remote_verify, :purge_days,\n"
        "                :operator_id, 5, :stage, :now\n"
        "            )\n"
        '            """\n'
        "        ),\n"
        "        {\n"
        '            "id": job_id,\n'
        '            "job_type": job_type,\n'
        '            "remote_verify": bool(remote_verify),\n'
        '            "purge_days": max(0, int(purge_days)),\n'
        '            "operator_id": operator_id,\n'
        '            "stage": f"已提交批量对账队列（共 {len(target_keys)} 张表）...",\n'
        '            "now": now,\n'
        "        },\n"
        "    )\n"
        "    await db.commit()\n"
        "\n"
        "    task = asyncio.create_task(\n"
        "        _run_batch_reconcile_job_bg(\n"
        "            job_id,\n"
        "            scope=scope,\n"
        "            target_units=target_keys,\n"
        "            job_type=job_type,\n"
        "            remote_verify=bool(remote_verify),\n"
        "            purge_days=max(0, int(purge_days)),\n"
        "            operator_id=operator_id,\n"
        "        )\n"
        "    )\n"
    )
    new_create = (
        "async def get_latest_batch_reconcile_job(\n"
        "    db: AsyncSession,\n"
        "    *,\n"
        "    max_age_minutes: int = 60,\n"
        ") -> dict[str, Any] | None:\n"
        '    """获取最近一次可续接/可断点续扫/可复用的批量对账任务：\n'
        "    1. 优先返回 30 分钟内仍处于 queued / running 的 _batch 任务（前端直接续接进度，不重复起新任务）；\n"
        "    2. 否则返回 max_age_minutes 分钟内最近一条已结束的 preview 任务（succeeded 可 0 秒复用，failed 且含已扫断点可直接断点续扫）。\n"
        '    """\n'
        "    now = utc_now_naive()\n"
        "    active_cutoff = now - timedelta(minutes=30)\n"
        "    active_row = (\n"
        "        await db.execute(\n"
        "            text(\n"
        '                """\n'
        "                SELECT *\n"
        "                FROM sync_ys_reconcile_jobs\n"
        "                WHERE unit_key = '_batch'\n"
        "                  AND status IN ('queued', 'running')\n"
        "                  AND created_at >= :active_cutoff\n"
        "                ORDER BY created_at DESC\n"
        "                LIMIT 1\n"
        '                """\n'
        "            ),\n"
        '            {"active_cutoff": active_cutoff},\n'
        "        )\n"
        "    ).mappings().first()\n"
        "    if active_row is not None:\n"
        "        return _serialize_reconcile_job(active_row)\n"
        "\n"
        "    cache_cutoff = now - timedelta(minutes=max(5, min(1440, int(max_age_minutes))))\n"
        "    recent_row = (\n"
        "        await db.execute(\n"
        "            text(\n"
        '                """\n'
        "                SELECT *\n"
        "                FROM sync_ys_reconcile_jobs\n"
        "                WHERE unit_key = '_batch'\n"
        "                  AND job_type = 'preview'\n"
        "                  AND status IN ('succeeded', 'failed')\n"
        "                  AND result_payload IS NOT NULL\n"
        "                  AND COALESCE(finished_at, created_at) >= :cache_cutoff\n"
        "                ORDER BY COALESCE(finished_at, created_at) DESC\n"
        "                LIMIT 1\n"
        '                """\n'
        "            ),\n"
        '            {"cache_cutoff": cache_cutoff},\n'
        "        )\n"
        "    ).mappings().first()\n"
        "    if recent_row is not None:\n"
        "        return _serialize_reconcile_job(recent_row)\n"
        "    return None\n"
        "\n"
        "\n"
        "async def create_batch_reconcile_job(\n"
        "    db: AsyncSession,\n"
        "    *,\n"
        '    scope: str = "diff_only",\n'
        "    unit_keys: list[str] | None = None,\n"
        '    job_type: str = "preview",\n'
        "    remote_verify: bool = True,\n"
        "    purge_days: int = 0,\n"
        "    force_new: bool = False,\n"
        "    resume_from_job_id: str | None = None,\n"
        "    operator_id: str | None = None,\n"
        ") -> dict[str, Any]:\n"
        '    if scope not in ("diff_only", "all", "selected"):\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail=f"不支持的批量对账范围: {scope}",\n'
        "        )\n"
        '    if job_type not in ("preview", "soft", "purge"):\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail=f"不支持的批量对账类型: {job_type}",\n'
        "        )\n"
        '    if scope == "selected" and not unit_keys and not resume_from_job_id:\n'
        "        raise HTTPException(\n"
        "            status_code=status.HTTP_400_BAD_REQUEST,\n"
        '            detail="选择『按勾选表对账』时请至少勾选 1 张业务表",\n'
        "        )\n"
        "\n"
        "    # 单飞防重：默认若已有 30 分钟内在跑的同类型批量任务，直接复用避免重复压垮连接池与 QPS\n"
        "    if not force_new and not resume_from_job_id:\n"
        "        active_cutoff = utc_now_naive() - timedelta(minutes=30)\n"
        "        existing_running = (\n"
        "            await db.execute(\n"
        "                text(\n"
        '                    """\n'
        "                    SELECT *\n"
        "                    FROM sync_ys_reconcile_jobs\n"
        "                    WHERE unit_key = '_batch'\n"
        "                      AND job_type = :job_type\n"
        "                      AND status IN ('queued', 'running')\n"
        "                      AND created_at >= :active_cutoff\n"
        "                    ORDER BY created_at DESC\n"
        "                    LIMIT 1\n"
        '                    """\n'
        "                ),\n"
        '                {"job_type": job_type, "active_cutoff": active_cutoff},\n'
        "            )\n"
        "        ).mappings().first()\n"
        "        if existing_running is not None:\n"
        "            return _serialize_reconcile_job(existing_running)\n"
        "\n"
        "    seed_units: list[dict[str, Any]] = []\n"
        "    target_keys: list[str] = []\n"
        "    if resume_from_job_id:\n"
        "        prev_row = (\n"
        "            await db.execute(\n"
        '                text("SELECT * FROM sync_ys_reconcile_jobs WHERE id = :id"),\n'
        '                {"id": resume_from_job_id},\n'
        "            )\n"
        "        ).mappings().first()\n"
        "        if prev_row is not None:\n"
        '            prev_payload = prev_row.get("result_payload") or {}\n'
        "            if isinstance(prev_payload, dict):\n"
        '                prev_scope = prev_payload.get("scope")\n'
        '                if prev_scope in ("diff_only", "all", "selected"):\n'
        "                    scope = str(prev_scope)\n"
        '                prev_targets = prev_payload.get("target_units")\n'
        "                if isinstance(prev_targets, list) and prev_targets:\n"
        "                    target_keys = [str(k) for k in prev_targets if str(k) in UNIT_API_CONFIG_MAP]\n"
        '                prev_units = prev_payload.get("units")\n'
        "                if isinstance(prev_units, list):\n"
        "                    for u in prev_units:\n"
        '                        if isinstance(u, dict) and u.get("unit_key") and not u.get("error"):\n'
        "                            seed_units.append(u)\n"
        "\n"
        "    if not target_keys:\n"
        "        target_metas = await _resolve_batch_target_units(\n"
        "            db, scope=scope, unit_keys=unit_keys\n"
        "        )\n"
        "        target_keys = [m.unit_key for m in target_metas]\n"
        "\n"
        "    done_seed_cnt = len({str(u.get('unit_key')) for u in seed_units if u.get('unit_key') in target_keys})\n"
        "    remain_cnt = max(0, len(target_keys) - done_seed_cnt)\n"
        '    job_id = f"rjob-{uuid.uuid4().hex[:24]}"\n'
        "    now = utc_now_naive()\n"
        "    queue_stage = (\n"
        '        f"断点续扫入队：已继承 {done_seed_cnt} 张已完成表，仅扫描剩余 {remain_cnt} 张表..."\n'
        "        if done_seed_cnt > 0\n"
        '        else f"已提交批量对账队列（共 {len(target_keys)} 张表）..."\n'
        "    )\n"
        "    await db.execute(\n"
        "        text(\n"
        '            """\n'
        "            INSERT INTO sync_ys_reconcile_jobs (\n"
        "                id, unit_key, job_type, status, remote_verify, purge_days,\n"
        "                operator_id, progress_pct, progress_stage, created_at\n"
        "            ) VALUES (\n"
        "                :id, '_batch', :job_type, 'queued', :remote_verify, :purge_days,\n"
        "                :operator_id, 5, :stage, :now\n"
        "            )\n"
        '            """\n'
        "        ),\n"
        "        {\n"
        '            "id": job_id,\n'
        '            "job_type": job_type,\n'
        '            "remote_verify": bool(remote_verify),\n'
        '            "purge_days": max(0, int(purge_days)),\n'
        '            "operator_id": operator_id,\n'
        '            "stage": queue_stage,\n'
        '            "now": now,\n'
        "        },\n"
        "    )\n"
        "    await db.commit()\n"
        "\n"
        "    task = asyncio.create_task(\n"
        "        _run_batch_reconcile_job_bg(\n"
        "            job_id,\n"
        "            scope=scope,\n"
        "            target_units=target_keys,\n"
        "            job_type=job_type,\n"
        "            remote_verify=bool(remote_verify),\n"
        "            purge_days=max(0, int(purge_days)),\n"
        "            operator_id=operator_id,\n"
        "            seed_units=seed_units,\n"
        "        )\n"
        "    )\n"
    )
    text = replace_once(
        text,
        old_create,
        new_create,
        "reconcile_service.py: get_latest_batch_reconcile_job & single-flight & resume_from_job_id",
    )

    path.write_text(text, encoding="utf-8")


def patch_routers_sync() -> None:
    path = ROOT / "api/app/routers/sync.py"
    text = path.read_text(encoding="utf-8")

    text = replace_once(
        text,
        "    SyncReconcileJobResponse,\n",
        "    SyncReconcileJobOptionalResponse,\n"
        "    SyncReconcileJobResponse,\n",
        "routers/sync.py: import SyncReconcileJobOptionalResponse",
    )

    old_endpoint = (
        "@router.post(\n"
        '    "/reconcile/batch-jobs",\n'
        "    response_model=SyncReconcileJobResponse,\n"
        '    summary="[YS_MIRROR_RECONCILE_V1_6_0] 创建批量异步对账清理任务（白天差异表快速对账 / 全库一键对账清理）",\n'
        ")\n"
        "async def create_batch_reconcile_job_endpoint(\n"
        "    payload: SyncBatchReconcileJobCreateRequest,\n"
        "    db: AsyncSession = Depends(get_main_db),\n"
        '    user: dict = Depends(require_roles("admin")),\n'
        ") -> SyncReconcileJobResponse:\n"
        "    item = await reconcile_service.create_batch_reconcile_job(\n"
        "        db,\n"
        "        scope=payload.scope,\n"
        "        unit_keys=payload.unit_keys,\n"
        "        job_type=payload.job_type,\n"
        "        remote_verify=payload.remote_verify,\n"
        "        purge_days=payload.purge_days,\n"
        '        operator_id=str(user.get("sub") or "unknown"),\n'
        "    )\n"
        "    return SyncReconcileJobResponse(data=SyncReconcileJobItem(**item))\n"
    )
    new_endpoint = (
        "@router.get(\n"
        '    "/reconcile/batch-jobs/latest",\n'
        "    response_model=SyncReconcileJobOptionalResponse,\n"
        '    summary="[YS_MIRROR_RECONCILE_V1_6_1] 获取最近一条运行中、中断断点或近期已完成的批量对账任务",\n'
        ")\n"
        "async def get_latest_batch_reconcile_job_endpoint(\n"
        '    max_age_minutes: int = Query(default=60, ge=5, le=1440, alias="maxAgeMinutes"),\n'
        "    db: AsyncSession = Depends(get_main_db),\n"
        "    _user: dict = Depends(get_current_user),\n"
        ") -> SyncReconcileJobOptionalResponse:\n"
        "    item = await reconcile_service.get_latest_batch_reconcile_job(\n"
        "        db,\n"
        "        max_age_minutes=max_age_minutes,\n"
        "    )\n"
        "    return SyncReconcileJobOptionalResponse(\n"
        "        data=SyncReconcileJobItem(**item) if item is not None else None\n"
        "    )\n"
        "\n"
        "\n"
        "@router.post(\n"
        '    "/reconcile/batch-jobs",\n'
        "    response_model=SyncReconcileJobResponse,\n"
        '    summary="[YS_MIRROR_RECONCILE_V1_6_0] 创建批量异步对账清理任务（白天差异表快速对账 / 全库一键对账清理 / 断点续扫）",\n'
        ")\n"
        "async def create_batch_reconcile_job_endpoint(\n"
        "    payload: SyncBatchReconcileJobCreateRequest,\n"
        "    db: AsyncSession = Depends(get_main_db),\n"
        '    user: dict = Depends(require_roles("admin")),\n'
        ") -> SyncReconcileJobResponse:\n"
        "    item = await reconcile_service.create_batch_reconcile_job(\n"
        "        db,\n"
        "        scope=payload.scope,\n"
        "        unit_keys=payload.unit_keys,\n"
        "        job_type=payload.job_type,\n"
        "        remote_verify=payload.remote_verify,\n"
        "        purge_days=payload.purge_days,\n"
        "        force_new=payload.force_new,\n"
        "        resume_from_job_id=payload.resume_from_job_id,\n"
        '        operator_id=str(user.get("sub") or "unknown"),\n'
        "    )\n"
        "    return SyncReconcileJobResponse(data=SyncReconcileJobItem(**item))\n"
    )
    text = replace_once(
        text,
        old_endpoint,
        new_endpoint,
        "routers/sync.py: GET /reconcile/batch-jobs/latest & force_new & resume_from_job_id",
    )

    path.write_text(text, encoding="utf-8")


def patch_web_api_sync() -> None:
    path = ROOT / "web/src/api/sync.ts"
    text = path.read_text(encoding="utf-8")

    text = replace_once(
        text,
        "  readonly purge_days?: number;\n"
        "}\n",
        "  readonly purge_days?: number;\n"
        "  readonly force_new?: boolean;\n"
        "  readonly resume_from_job_id?: string;\n"
        "}\n",
        "web/src/api/sync.ts: SyncBatchReconcileJobCreateRequest.force_new & resume_from_job_id",
    )

    text = replace_once(
        text,
        "  readonly batch: boolean;\n"
        "  readonly scope: SyncBatchReconcileScope;\n",
        "  readonly batch: boolean;\n"
        "  readonly partial?: boolean;\n"
        "  readonly completed_units?: number;\n"
        "  readonly target_units?: readonly string[];\n"
        "  readonly scope: SyncBatchReconcileScope;\n",
        "web/src/api/sync.ts: SyncBatchReconcileResultPayload.partial/completed_units/target_units",
    )

    text = replace_once(
        text,
        "export async function createBatchReconcileJobApi(\n"
        "  payload: SyncBatchReconcileJobCreateRequest,\n"
        "): Promise<SyncReconcileJobItem> {\n"
        '  const res = await authFetch("/api/sync/reconcile/batch-jobs", {\n'
        '    method: "POST",\n'
        '    headers: { "Content-Type": "application/json" },\n'
        "    body: JSON.stringify(payload),\n"
        "  });\n"
        "  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem }>(res);\n"
        "  return body.data;\n"
        "}\n",
        "export async function fetchLatestBatchReconcileJobApi(\n"
        "  maxAgeMinutes = 60,\n"
        "): Promise<SyncReconcileJobItem | null> {\n"
        "  const res = await authFetch(\n"
        "    `/api/sync/reconcile/batch-jobs/latest?maxAgeMinutes=${maxAgeMinutes}`,\n"
        "  );\n"
        "  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem | null }>(res);\n"
        "  return body.data;\n"
        "}\n"
        "\n"
        "export async function createBatchReconcileJobApi(\n"
        "  payload: SyncBatchReconcileJobCreateRequest,\n"
        "): Promise<SyncReconcileJobItem> {\n"
        '  const res = await authFetch("/api/sync/reconcile/batch-jobs", {\n'
        '    method: "POST",\n'
        '    headers: { "Content-Type": "application/json" },\n'
        "    body: JSON.stringify(payload),\n"
        "  });\n"
        "  const body = await parseJsonOrThrow<{ data: SyncReconcileJobItem }>(res);\n"
        "  return body.data;\n"
        "}\n",
        "web/src/api/sync.ts: fetchLatestBatchReconcileJobApi",
    )

    path.write_text(text, encoding="utf-8")


def patch_batch_reconcile_dialog() -> None:
    path = ROOT / "web/src/pages/sync/BatchReconcileDialog.tsx"
    text = path.read_text(encoding="utf-8")

    # 1. Import fetchLatestBatchReconcileJobApi
    text = replace_once(
        text,
        "import {\n"
        "  createBatchReconcileJobApi,\n"
        "  fetchReconcileJobApi,\n",
        "import {\n"
        "  createBatchReconcileJobApi,\n"
        "  fetchLatestBatchReconcileJobApi,\n"
        "  fetchReconcileJobApi,\n",
        "BatchReconcileDialog.tsx: import fetchLatestBatchReconcileJobApi",
    )

    # 2. Replace state + pollBatchJob + runBatchPreview + useEffect with resilient resume/cache/checkpoint logic
    old_logic = (
        "  const [errorMsg, setErrorMsg] = useState<string | null>(null);\n"
        "  const [checkedUnits, setCheckedUnits] = useState<Set<string>>(() => new Set());\n"
        "  const [confirmingPurge, setConfirmingPurge] = useState(false);\n"
        "  const mountedRef = useRef(true);\n"
        "\n"
        "  useEffect(() => {\n"
        "    mountedRef.current = true;\n"
        "    return () => {\n"
        "      mountedRef.current = false;\n"
        "    };\n"
        "  }, []);\n"
        "\n"
        "  const pollBatchJob = useCallback(\n"
        "    async (jobId: string): Promise<SyncReconcileJobItem> => {\n"
        "      for (let i = 0; i < 900; i += 1) {\n"
        "        const latest = await fetchReconcileJobApi(jobId);\n"
        "        if (!mountedRef.current) return latest;\n"
        "        setActiveJob(latest);\n"
        '        if (latest.status === "succeeded" || latest.status === "failed") {\n'
        "          return latest;\n"
        "        }\n"
        "        await new Promise((resolve) => window.setTimeout(resolve, 1200));\n"
        "      }\n"
        '      throw new Error("批量对账任务仍在后台运行中，请稍后重新打开查看结果");\n'
        "    },\n"
        "    [],\n"
        "  );\n"
        "\n"
        "  const runBatchPreview = useCallback(\n"
        "    async (\n"
        "      targetScope: SyncBatchReconcileScope,\n"
        "      verify: boolean,\n"
        "      explicitKeys?: readonly string[],\n"
        "    ) => {\n"
        '      setBusyMode("preview");\n'
        "      setErrorMsg(null);\n"
        "      setExecPayload(null);\n"
        "      setConfirmingPurge(false);\n"
        "      try {\n"
        "        const created = await createBatchReconcileJobApi({\n"
        "          scope: targetScope,\n"
        '          unit_keys: targetScope === "selected" ? explicitKeys : undefined,\n'
        '          job_type: "preview",\n'
        "          remote_verify: verify,\n"
        "          purge_days: 0,\n"
        "        });\n"
        "        if (!mountedRef.current) return;\n"
        "        setActiveJob(created);\n"
        "        const done = await pollBatchJob(created.id);\n"
        "        if (!mountedRef.current) return;\n"
        '        if (done.status === "failed") {\n'
        '          throw new Error(done.error_message || "批量对账预演失败");\n'
        "        }\n"
        "        const data =\n"
        "          (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "          null;\n"
        "        setPreviewPayload(data);\n"
        "        const autoChecked = new Set<string>();\n"
        "        for (const u of data?.units ?? []) {\n"
        "          if (u.total_anomalies > 0 || u.soft_deleted_total > 0) {\n"
        "            autoChecked.add(u.unit_key);\n"
        "          }\n"
        "        }\n"
        "        setCheckedUnits(autoChecked);\n"
        "      } catch (err) {\n"
        "        if (!mountedRef.current) return;\n"
        "        setPreviewPayload(null);\n"
        "        setCheckedUnits(new Set());\n"
        '        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");\n'
        "      } finally {\n"
        "        if (mountedRef.current) {\n"
        "          setBusyMode(null);\n"
        "        }\n"
        "      }\n"
        "    },\n"
        "    [pollBatchJob],\n"
        "  );\n"
        "\n"
        "  useEffect(() => {\n"
        "    if (!open) return;\n"
        "    const initScope: SyncBatchReconcileScope =\n"
        '      selectedDomains.length > 0 ? "selected" : "diff_only";\n'
        "    setScope(initScope);\n"
        "    setRemoteVerify(true);\n"
        "    setOnlyShowAnomalies(true);\n"
        "    setConfirmingPurge(false);\n"
        "    void runBatchPreview(initScope, true, selectedDomains);\n"
        "  }, [open, runBatchPreview, selectedDomains]);\n"
    )

    new_logic = (
        "  const [errorMsg, setErrorMsg] = useState<string | null>(null);\n"
        "  const [reconnectNotice, setReconnectNotice] = useState<string | null>(null);\n"
        "  const [reusedHint, setReusedHint] = useState<string | null>(null);\n"
        "  const [checkedUnits, setCheckedUnits] = useState<Set<string>>(() => new Set());\n"
        "  const [confirmingPurge, setConfirmingPurge] = useState(false);\n"
        "  const mountedRef = useRef(true);\n"
        "  const pollTokenRef = useRef(0);\n"
        "\n"
        "  useEffect(() => {\n"
        "    mountedRef.current = true;\n"
        "    return () => {\n"
        "      mountedRef.current = false;\n"
        "      pollTokenRef.current += 1;\n"
        "    };\n"
        "  }, []);\n"
        "\n"
        "  const applyPreviewResult = useCallback(\n"
        "    (data: SyncBatchReconcileResultPayload | null) => {\n"
        "      setPreviewPayload(data);\n"
        "      const autoChecked = new Set<string>();\n"
        "      for (const u of data?.units ?? []) {\n"
        "        if (u.total_anomalies > 0 || u.soft_deleted_total > 0) {\n"
        "          autoChecked.add(u.unit_key);\n"
        "        }\n"
        "      }\n"
        "      setCheckedUnits(autoChecked);\n"
        "    },\n"
        "    [],\n"
        "  );\n"
        "\n"
        "  const pollBatchJob = useCallback(\n"
        "    async (jobId: string): Promise<SyncReconcileJobItem> => {\n"
        "      const token = ++pollTokenRef.current;\n"
        "      let consecutiveErrors = 0;\n"
        "      const maxRetries = 12;\n"
        "      for (let i = 0; i < 1200; i += 1) {\n"
        "        if (!mountedRef.current || pollTokenRef.current !== token) {\n"
        '          throw new Error("__POLL_CANCELLED__");\n'
        "        }\n"
        "        try {\n"
        "          const latest = await fetchReconcileJobApi(jobId);\n"
        "          if (!mountedRef.current || pollTokenRef.current !== token) return latest;\n"
        "          consecutiveErrors = 0;\n"
        "          setReconnectNotice(null);\n"
        "          setActiveJob(latest);\n"
        "          const partial =\n"
        "            (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "            null;\n"
        "          if (partial && Array.isArray(partial.units) && partial.units.length > 0) {\n"
        "            setPreviewPayload(partial);\n"
        "          }\n"
        '          if (latest.status === "succeeded" || latest.status === "failed") {\n'
        "            return latest;\n"
        "          }\n"
        "          await new Promise((resolve) => window.setTimeout(resolve, 2500));\n"
        "        } catch (err) {\n"
        "          if (!mountedRef.current || pollTokenRef.current !== token) {\n"
        '            throw new Error("__POLL_CANCELLED__");\n'
        "          }\n"
        "          consecutiveErrors += 1;\n"
        "          if (consecutiveErrors > maxRetries) {\n"
        '            const detail = err instanceof Error ? err.message : "网络连接中断";\n'
        "            throw new Error(\n"
        "              `轮询连接连续失败 ${maxRetries} 次（${detail}）。后台扫描任务并未中断，可点击「继续追踪该任务」或「从断点续扫剩余表」，无需从头重跑。`,\n"
        "            );\n"
        "          }\n"
        "          const backoffMs = Math.min(6000, 2000 + consecutiveErrors * 500);\n"
        "          setReconnectNotice(\n"
        "            `网络短暂波动，正在自动重连后台任务（第 ${consecutiveErrors}/${maxRetries} 次）— 后台仍在持续扫描，无需重跑...`,\n"
        "          );\n"
        "          await new Promise((resolve) => window.setTimeout(resolve, backoffMs));\n"
        "        }\n"
        "      }\n"
        '      throw new Error("批量对账任务仍在后台运行中，请点击「继续追踪该任务」或稍后重新打开查看结果");\n'
        "    },\n"
        "    [],\n"
        "  );\n"
        "\n"
        "  const trackExistingJob = useCallback(\n"
        '    async (job: SyncReconcileJobItem, mode: "preview" | "soft" | "purge") => {\n'
        "      setBusyMode(mode);\n"
        "      setErrorMsg(null);\n"
        "      setReconnectNotice(null);\n"
        "      setActiveJob(job);\n"
        "      try {\n"
        "        const done = await pollBatchJob(job.id);\n"
        "        if (!mountedRef.current) return;\n"
        '        if (done.status === "failed") {\n'
        '          throw new Error(done.error_message || "批量对账任务执行失败");\n'
        "        }\n"
        "        const data =\n"
        "          (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "          null;\n"
        '        if (mode === "preview") {\n'
        "          applyPreviewResult(data);\n"
        "        } else {\n"
        "          setExecPayload(data);\n"
        "          onChanged();\n"
        "        }\n"
        "      } catch (err) {\n"
        "        if (!mountedRef.current) return;\n"
        '        if (err instanceof Error && err.message === "__POLL_CANCELLED__") return;\n'
        "        // 断网或任务异常中断时保留已扫描出的 previewPayload 与勾选状态，支持直接断点续扫\n"
        '        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");\n'
        "      } finally {\n"
        "        if (mountedRef.current) {\n"
        "          setBusyMode(null);\n"
        "          setReconnectNotice(null);\n"
        "        }\n"
        "      }\n"
        "    },\n"
        "    [applyPreviewResult, onChanged, pollBatchJob],\n"
        "  );\n"
        "\n"
        "  const runBatchPreview = useCallback(\n"
        "    async (\n"
        "      targetScope: SyncBatchReconcileScope,\n"
        "      verify: boolean,\n"
        "      explicitKeys?: readonly string[],\n"
        "      forceNew = false,\n"
        "      resumeFromJobId?: string,\n"
        "    ) => {\n"
        '      setBusyMode("preview");\n'
        "      setErrorMsg(null);\n"
        "      setReconnectNotice(null);\n"
        "      setReusedHint(\n"
        "        resumeFromJobId\n"
        '          ? "正在从上次断点续扫剩余/失败表（已成功扫描的表自动跳过）..."\n'
        "          : null,\n"
        "      );\n"
        "      setExecPayload(null);\n"
        "      setConfirmingPurge(false);\n"
        "      try {\n"
        "        const created = await createBatchReconcileJobApi({\n"
        "          scope: targetScope,\n"
        '          unit_keys: targetScope === "selected" ? explicitKeys : undefined,\n'
        '          job_type: "preview",\n'
        "          remote_verify: verify,\n"
        "          purge_days: 0,\n"
        "          force_new: forceNew || Boolean(resumeFromJobId),\n"
        "          resume_from_job_id: resumeFromJobId,\n"
        "        });\n"
        "        if (!mountedRef.current) return;\n"
        "        setActiveJob(created);\n"
        "        const done = await pollBatchJob(created.id);\n"
        "        if (!mountedRef.current) return;\n"
        '        if (done.status === "failed") {\n'
        '          throw new Error(done.error_message || "批量对账预演失败");\n'
        "        }\n"
        "        const data =\n"
        "          (done.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "          null;\n"
        "        applyPreviewResult(data);\n"
        "        if (resumeFromJobId) {\n"
        '          setReusedHint("断点续扫已完成，已合并历史成功表与本次续扫结果。");\n'
        "        }\n"
        "      } catch (err) {\n"
        "        if (!mountedRef.current) return;\n"
        '        if (err instanceof Error && err.message === "__POLL_CANCELLED__") return;\n'
        '        setErrorMsg(err instanceof Error ? err.message : "批量对账预演失败");\n'
        "      } finally {\n"
        "        if (mountedRef.current) {\n"
        "          setBusyMode(null);\n"
        "          setReconnectNotice(null);\n"
        "        }\n"
        "      }\n"
        "    },\n"
        "    [applyPreviewResult, pollBatchJob],\n"
        "  );\n"
        "\n"
        "  useEffect(() => {\n"
        "    if (!open) {\n"
        "      pollTokenRef.current += 1;\n"
        "      return;\n"
        "    }\n"
        "    const initScope: SyncBatchReconcileScope =\n"
        '      selectedDomains.length > 0 ? "selected" : "diff_only";\n'
        "    setScope(initScope);\n"
        "    setRemoteVerify(true);\n"
        "    setOnlyShowAnomalies(true);\n"
        "    setConfirmingPurge(false);\n"
        "    setErrorMsg(null);\n"
        "    setReusedHint(null);\n"
        "\n"
        "    let cancelled = false;\n"
        "    const bootstrap = async () => {\n"
        "      // 1. 优先尝试续接后台仍在运行的批量任务、加载中断断点或 0 秒复用 60 分钟内预演结果\n"
        "      if (selectedDomains.length === 0) {\n"
        "        try {\n"
        "          const latest = await fetchLatestBatchReconcileJobApi(60);\n"
        "          if (cancelled || !mountedRef.current) return;\n"
        "          if (latest) {\n"
        '            if (latest.status === "queued" || latest.status === "running") {\n'
        "              const partial =\n"
        "                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "                null;\n"
        "              if (partial?.scope) setScope(partial.scope);\n"
        "              if (partial && Array.isArray(partial.units) && partial.units.length > 0) {\n"
        "                setPreviewPayload(partial);\n"
        "              }\n"
        '              setReusedHint("检测到后台已有正在运行的批量对账任务，已自动续接进度（未重复启动）");\n'
        "              await trackExistingJob(latest, latest.job_type);\n"
        "              return;\n"
        "            }\n"
        '            if (latest.status === "failed" && latest.job_type === "preview") {\n'
        "              const partial =\n"
        "                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "                null;\n"
        "              if (partial && Array.isArray(partial.units) && partial.units.length > 0) {\n"
        "                setActiveJob(latest);\n"
        "                if (partial.scope) setScope(partial.scope);\n"
        "                setRemoteVerify(Boolean(partial.remote_verify));\n"
        "                applyPreviewResult(partial);\n"
        "                const okCnt = partial.units.filter((u) => !u.error).length;\n"
        "                const remainCnt = Math.max(0, (partial.total_units || 0) - okCnt);\n"
        "                setErrorMsg(\n"
        "                  `上次批量扫描异常中断（已保存 ${okCnt} 张成功表断点，剩余 ${remainCnt} 张未完成）。点击右侧「从断点续扫剩余表」直接续跑，无需从头扫描。`,\n"
        "                );\n"
        "                return;\n"
        "              }\n"
        "            }\n"
        '            if (latest.status === "succeeded" && latest.job_type === "preview") {\n'
        "              const cached =\n"
        "                (latest.result_payload as unknown as SyncBatchReconcileResultPayload) ??\n"
        "                null;\n"
        "              if (cached) {\n"
        "                setActiveJob(latest);\n"
        "                if (cached.scope) setScope(cached.scope);\n"
        "                setRemoteVerify(Boolean(cached.remote_verify));\n"
        "                applyPreviewResult(cached);\n"
        "                const finishedLabel = latest.finished_at\n"
        '                  ? latest.finished_at.replace("T", " ").slice(0, 19)\n'
        '                  : "刚刚";\n'
        "                setReusedHint(\n"
        "                  `已自动复用 ${finishedLabel} 的批量预演结果（0 秒加载）。如需最新扫描，请点击右上角「重新扫描预演」。`,\n"
        "                );\n"
        "                return;\n"
        "              }\n"
        "            }\n"
        "          }\n"
        "        } catch {\n"
        "          // 查询最近任务失败时静默回退到新建预演\n"
        "        }\n"
        "      }\n"
        "      if (cancelled || !mountedRef.current) return;\n"
        "      await runBatchPreview(initScope, true, selectedDomains, false);\n"
        "    };\n"
        "    void bootstrap();\n"
        "    return () => {\n"
        "      cancelled = true;\n"
        "    };\n"
        "  }, [open, applyPreviewResult, runBatchPreview, selectedDomains, trackExistingJob]);\n"
    )
    text = replace_once(
        text,
        old_logic,
        new_logic,
        "BatchReconcileDialog.tsx: resilient polling + auto-resume + checkpoint resume",
    )

    # 3. Compute succeeded/failed/remaining counts for smart checkpoint resume buttons
    text = replace_once(
        text,
        "  const allUnits = previewPayload?.units ?? [];\n",
        "  const allUnits = previewPayload?.units ?? [];\n"
        "  const succeededUnitsCount = useMemo(\n"
        "    () => allUnits.filter((u) => !u.error).length,\n"
        "    [allUnits],\n"
        "  );\n"
        "  const failedUnitsCount = useMemo(\n"
        "    () => allUnits.filter((u) => Boolean(u.error)).length,\n"
        "    [allUnits],\n"
        "  );\n"
        "  const remainingUnitsCount = Math.max(\n"
        "    0,\n"
        "    (previewPayload?.total_units ?? 0) - succeededUnitsCount,\n"
        "  );\n"
        "  const canResumeCheckpoint =\n"
        "    !busyMode &&\n"
        "    Boolean(activeJob?.id) &&\n"
        "    succeededUnitsCount > 0 &&\n"
        "    (remainingUnitsCount > 0 || failedUnitsCount > 0);\n",
        "BatchReconcileDialog.tsx: compute checkpoint resume metrics",
    )

    # 4. Pass forceNew=true on explicit button clicks (scope change / remoteVerify toggle / 重新扫描预演)
    text = replace_once(
        text,
        '                setScope("diff_only");\n'
        '                void runBatchPreview("diff_only", remoteVerify);\n',
        '                setScope("diff_only");\n'
        '                void runBatchPreview("diff_only", remoteVerify, undefined, true);\n',
        "BatchReconcileDialog.tsx: forceNew on diff_only button",
    )
    text = replace_once(
        text,
        '                setScope("all");\n'
        '                void runBatchPreview("all", remoteVerify);\n',
        '                setScope("all");\n'
        '                void runBatchPreview("all", remoteVerify, undefined, true);\n',
        "BatchReconcileDialog.tsx: forceNew on all button",
    )
    text = replace_once(
        text,
        '                setScope("selected");\n'
        '                void runBatchPreview("selected", remoteVerify, selectedDomains);\n',
        '                setScope("selected");\n'
        '                void runBatchPreview("selected", remoteVerify, selectedDomains, true);\n',
        "BatchReconcileDialog.tsx: forceNew on selected button",
    )
    text = replace_once(
        text,
        "                  void runBatchPreview(\n"
        "                    scope,\n"
        "                    next,\n"
        '                    scope === "selected" ? selectedDomains : undefined,\n'
        "                  );\n",
        "                  void runBatchPreview(\n"
        "                    scope,\n"
        "                    next,\n"
        '                    scope === "selected" ? selectedDomains : undefined,\n'
        "                    true,\n"
        "                  );\n",
        "BatchReconcileDialog.tsx: forceNew on remoteVerify toggle",
    )
    text = replace_once(
        text,
        "              onClick={() =>\n"
        "                void runBatchPreview(\n"
        "                  scope,\n"
        "                  remoteVerify,\n"
        '                  scope === "selected" ? selectedDomains : undefined,\n'
        "                )\n"
        "              }\n",
        "              onClick={() =>\n"
        "                void runBatchPreview(\n"
        "                  scope,\n"
        "                  remoteVerify,\n"
        '                  scope === "selected" ? selectedDomains : undefined,\n'
        "                  true,\n"
        "                )\n"
        "              }\n",
        "BatchReconcileDialog.tsx: forceNew on 重新扫描预演 button",
    )

    # 5. Enhance progress bar + reconnectNotice + reusedHint + errorMsg with 「继续追踪该任务」 & 「从断点续扫剩余表」
    old_banners = (
        "          {/* Async Progress Bar */}\n"
        "          {isRunning && activeJob && (\n"
        '            <div className="space-y-1.5 rounded-xl border border-primary/40 bg-primary/5 px-3.5 py-2.5">\n'
        '              <div className="flex items-center justify-between gap-2">\n'
        '                <span className="flex items-center gap-1.5 font-medium text-primary">\n'
        '                  <Loader2 className="size-3.5 animate-spin" />\n'
        '                  {activeJob.progress_stage || "正在后台批量扫描与对账..."}\n'
        "                </span>\n"
        '                <span className="font-mono text-[11px] font-semibold">\n'
        "                  {activeJob.progress_pct}%\n"
        "                </span>\n"
        "              </div>\n"
        '              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">\n'
        "                <div\n"
        '                  className="h-full rounded-full bg-primary transition-all duration-300"\n'
        "                  style={{ width: `${activeJob.progress_pct}%` }}\n"
        "                />\n"
        "              </div>\n"
        "            </div>\n"
        "          )}\n"
        "\n"
        "          {errorMsg && (\n"
        '            <div className="flex items-center gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">\n'
        '              <AlertTriangle className="size-4 shrink-0" />\n'
        "              <span>{errorMsg}</span>\n"
        "            </div>\n"
        "          )}\n"
    )
    new_banners = (
        "          {/* Reused / Auto-Resumed Hint */}\n"
        "          {reusedHint && !errorMsg && (\n"
        '            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-300 bg-sky-50 px-3.5 py-2 text-sky-800 dark:border-sky-800 dark:bg-sky-950/30 dark:text-sky-300">\n'
        '              <div className="flex items-center gap-2">\n'
        '                <CheckCircle2 className="size-3.5 shrink-0 text-sky-600" />\n'
        "                <span>{reusedHint}</span>\n"
        "              </div>\n"
        "              {canResumeCheckpoint && activeJob && (\n"
        "                <Button\n"
        '                  size="xs"\n'
        '                  variant="outline"\n'
        "                  onClick={() =>\n"
        "                    void runBatchPreview(\n"
        "                      scope,\n"
        "                      remoteVerify,\n"
        '                      scope === "selected" ? selectedDomains : undefined,\n'
        "                      true,\n"
        "                      activeJob.id,\n"
        "                    )\n"
        "                  }\n"
        "                >\n"
        '                  <RefreshCw className="size-3" />\n'
        "                  {failedUnitsCount > 0 && remainingUnitsCount === failedUnitsCount\n"
        "                    ? `仅重扫失败表 (${failedUnitsCount} 张)`\n"
        "                    : `从断点续扫剩余 ${remainingUnitsCount} 张表`}\n"
        "                </Button>\n"
        "              )}\n"
        "            </div>\n"
        "          )}\n"
        "\n"
        "          {/* Partial / Failed Units Quick Resume Banner */}\n"
        "          {canResumeCheckpoint && !isRunning && !errorMsg && !reusedHint && activeJob && (\n"
        '            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300">\n'
        '              <div className="flex items-center gap-2">\n'
        '                <AlertTriangle className="size-3.5 shrink-0 text-amber-600" />\n'
        "                <span>\n"
        "                  本次扫描有 {failedUnitsCount > 0 ? `${failedUnitsCount} 张表异常/超时` : `${remainingUnitsCount} 张表未完成`}，其余 {succeededUnitsCount} 张表已保存断点。\n"
        "                </span>\n"
        "              </div>\n"
        "              <Button\n"
        '                size="xs"\n'
        '                variant="default"\n'
        "                onClick={() =>\n"
        "                  void runBatchPreview(\n"
        "                    scope,\n"
        "                    remoteVerify,\n"
        '                    scope === "selected" ? selectedDomains : undefined,\n'
        "                    true,\n"
        "                    activeJob.id,\n"
        "                  )\n"
        "                }\n"
        "              >\n"
        '                <RefreshCw className="size-3" />\n'
        "                {failedUnitsCount > 0 && remainingUnitsCount === failedUnitsCount\n"
        "                  ? `仅重扫失败表 (${failedUnitsCount} 张)`\n"
        "                  : `从断点续扫剩余 ${remainingUnitsCount} 张表`}\n"
        "              </Button>\n"
        "            </div>\n"
        "          )}\n"
        "\n"
        "          {/* Async Progress Bar */}\n"
        "          {isRunning && activeJob && (\n"
        '            <div className="space-y-1.5 rounded-xl border border-primary/40 bg-primary/5 px-3.5 py-2.5">\n'
        '              <div className="flex items-center justify-between gap-2">\n'
        '                <span className="flex items-center gap-1.5 font-medium text-primary">\n'
        '                  <Loader2 className="size-3.5 animate-spin" />\n'
        '                  {activeJob.progress_stage || "正在后台批量扫描与对账..."}\n'
        "                </span>\n"
        '                <span className="font-mono text-[11px] font-semibold">\n'
        "                  {activeJob.progress_pct}%\n"
        "                </span>\n"
        "              </div>\n"
        '              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">\n'
        "                <div\n"
        '                  className="h-full rounded-full bg-primary transition-all duration-300"\n'
        "                  style={{ width: `${activeJob.progress_pct}%` }}\n"
        "                />\n"
        "              </div>\n"
        '              <div className="text-[11px] text-muted-foreground">\n'
        "                提示：任务在服务端后台逐表执行并实时落盘断点，关闭弹窗、短暂断网或服务重启均不会丢失已完成表，可随时从断点续扫剩余表。\n"
        "              </div>\n"
        "            </div>\n"
        "          )}\n"
        "\n"
        "          {/* Non-destructive Reconnect Notice */}\n"
        "          {reconnectNotice && (\n"
        '            <div className="flex items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300">\n'
        '              <Loader2 className="size-3.5 shrink-0 animate-spin text-amber-600" />\n'
        "              <span>{reconnectNotice}</span>\n"
        "            </div>\n"
        "          )}\n"
        "\n"
        "          {errorMsg && (\n"
        '            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300">\n'
        '              <div className="flex items-center gap-2">\n'
        '                <AlertTriangle className="size-4 shrink-0" />\n'
        "                <span>{errorMsg}</span>\n"
        "              </div>\n"
        '              <div className="flex flex-wrap items-center gap-1.5">\n'
        '                {activeJob && (activeJob.status === "queued" || activeJob.status === "running") && (\n'
        "                  <Button\n"
        '                    size="xs"\n'
        '                    variant="outline"\n'
        "                    onClick={() => void trackExistingJob(activeJob, activeJob.job_type)}\n"
        "                  >\n"
        '                    <RefreshCw className="size-3" />\n'
        "                    继续追踪该任务\n"
        "                  </Button>\n"
        "                )}\n"
        "                {canResumeCheckpoint && activeJob && (\n"
        "                  <Button\n"
        '                    size="xs"\n'
        '                    variant="default"\n'
        "                    onClick={() =>\n"
        "                      void runBatchPreview(\n"
        "                        scope,\n"
        "                        remoteVerify,\n"
        '                        scope === "selected" ? selectedDomains : undefined,\n'
        "                        true,\n"
        "                        activeJob.id,\n"
        "                      )\n"
        "                    }\n"
        "                  >\n"
        '                    <RefreshCw className="size-3" />\n'
        "                    从断点续扫剩余 {remainingUnitsCount} 张表（跳过已扫 {succeededUnitsCount} 张）\n"
        "                  </Button>\n"
        "                )}\n"
        "              </div>\n"
        "            </div>\n"
        "          )}\n"
    )
    text = replace_once(
        text,
        old_banners,
        new_banners,
        "BatchReconcileDialog.tsx: progress hint + reconnect notice + checkpoint resume buttons",
    )

    path.write_text(text, encoding="utf-8")


def main() -> int:
    if not (ROOT / "api/app/services/reconcile_service.py").exists():
        print("错误：请在 ironman-platform 仓库根目录执行本脚本。", file=sys.stderr)
        return 1

    print("=== 开始应用 Ironman Platform v1.6.1 升级补丁（含真·断点续扫） ===")
    patch_readme()
    patch_schemas_sync()
    patch_reconcile_service()
    patch_routers_sync()
    patch_web_api_sync()
    patch_batch_reconcile_dialog()
    print("=== v1.6.1 升级补丁应用完成（无数据库迁移） ===")
    print("后续验证命令：")
    print("  cd api && uv run ruff check .")
    print("  cd web && pnpm build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())