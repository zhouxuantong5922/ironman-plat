# 现状诊断、一致性与前端交互优化方案及模块 API 缺口报告

> 日期：2026-12-25　｜　阶段：**只读诊断 + 方案设计（未改代码、未写生产库）**
> 证据来源：生产库 `ironman_prod` 只读会话（`transaction_read_only=on`，快照时间 2026-12-25 10:13 CST）+ 前后端源码审计。
> 治理原则：① 远端修改→本地 Upsert 直接覆盖；② 远端已删/孤儿→**立即软删隔离**，不参与任何统计；③ 夜间自动物理清理 + 前端手动按钮兜底。

---

## 0. 结论速览（Executive Summary）

| # | 结论 | 严重度 |
|---|------|--------|
| 1 | 生产库目前 **软删/隔离记录 = 0**（`status='DELETED'`、`sync_status` 非 active 均为 0），12-23 审计清理后很干净；但 **`sync_ys_reconcile_logs` 中从未出现 `auto_nightly` 记录** → 夜间自动对账/清理**没有任何执行证据**，原则③目前未真正落地 | 🔴 高 |
| 2 | “有标记点开无数据”是**三套口径不同源**造成的：列表角标用 `remote_total − record_count`（行数差），弹窗只检测 `orphan/duplicate`（默认**不调远端**），已软删抽屉只查 `status='DELETED'`（不含 `sync_status` 隔离） | 🔴 高 |
| 3 | “一键对账清理”慢/卡的根因：**同步 HTTP 请求**内做全量回填 `biz_key`、把整表（最多 17 万行 + `raw_payload`）读进 Python、串行远端翻页；无任务化、无进度 | 🔴 高 |
| 4 | 34 张表中仅 **9 张**启用了对账规则；`mfg_plan_order`(本地48,630 vs 远端13,703)、`scm_current_stock`(+1,365)、`fin_ap_event`、`master_*` 等有“本地多”但**没有对账按钮、也没有自动处理路径** | 🔴 高 |
| 5 | 夜间闭环**完全可行**：昨夜同步总耗时 ≈ 9,073 s（2.5h）/14h 窗口，全表主键快照对账额外 ≈ 1h；但需把“远端复核”从“仅手动”改为夜间默认，且去掉 7 天观察期 | 🟢 可行 |
| 6 | 17 个已实施模块：**8 个基本覆盖、4 个部分覆盖、5 个无覆盖**；总账数据**月份严重缺失**（2026-02/03/04/06/08 完全无凭证）是对会计师最致命的缺口 | 🔴 高 |

---

## 第一章　任务一：生产库现状与 Bug 根因

### 1.1 镜像盘点（sync_ys_records = 882,672 行，34 个活跃单元，34/34 在 24h 内同步）

软删池（所有单元）：`status='DELETED'`=0，`orphan`=0，`deleted_remote`=0，`duplicate`=0，`mock`=0。→ **占比 0%**。

“本地与远端行数”差异（`wm.record_count` vs `unit_configs.remote_total`）：

| unit_key | 本地有效 | 远端总数 | 差 | 判断 |
|---|---:|---:|---:|---|
| mfg_bom | 170,950 | 191,720 | 缺20,770 | 锚点驱动表按销售订单过滤，**差额是过滤口径**，不应报缺行；但内含 **18,661 行重复 biz_key**（其中 2,715 行未冻结） |
| fin_gl_voucher | 161,453 | 271 | — | `remote_total` 是**凭证头/当页计数**，与分录行不可比；该表 status=partial |
| mfg_plan_order | 48,630 | 13,703 | 本地多34,927 | **远端总数口径可疑**（仅返回单条件结果）或存在大量历史计划单幽灵行，需主键快照核实 |
| scm_current_stock | 11,334 | 9,969 | 本地多1,365 | 快照表，**幽灵行**（已无库存的物料-仓库组合） |
| scm_material_out | 86,565 | 84,454 | 本地多2,111 | 疑似远端已删单 |
| scm_purchase_order / scm_apply | 41,360 / 42,627 | 41,237 / 42,692 | +123 / −65 | 采购订单本地多、请购本地少 |
| fin_ap_event / fin_ar_event | 50,798 / 14,601 | 50,745 / 14,557 | +53 / +44 | 应付/应收事件本地多 |
| mfg_sales_forecast | 250 | 225 | +25 | 疑似远端已删 |
| master_project / master_vendor | 2,076 / 1,221 | 2,086 / 1,205 | −10 / +16 | 主数据差异 |
| 其余 ≈ 20 张 | — | — | ±0~1 | 对齐 |

其他质量事实：
- `biz_key` 为空：`mfg_bom` 152,289 行、`sales_order` 4,638 行（全表）、`scm_purchase_order` 41,360 行（全表）。`ensure_keys_backfilled` 只在对账时才回填，同步写入不生成 `biz_key` → **去重对账对大部分行是“盲”的**。
- `project_code` 为空：`fin_ap_event/ar_event/payment/collection/gl_voucher` 全部 0 覆盖 → 财务账无法直接关联项目。
- `scm_apply` 存在非法单据日期 `0004-01-04`。
- 冻结行：`mfg_bom` 118,324、`scm_material_out` 75,120、`scm_pur_in` 37,488（冻结行不再拉取，若上游后续改单将**不被覆盖**，与原则① 有冲突风险）。
- 对账日志仅 27 条，最近一次 12-23（`dahua-audit-cleanup`）；**无 `auto_nightly`**。

### 1.2 “一键对账清理”卡顿/超时根因（代码级）

文件：[reconcile_service.py](file:///home/zhaoyh/ironman-platform/api/app/services/reconcile_service.py)、[ReconcileDialog.tsx](file:///home/zhaoyh/ironman-platform/web/src/pages/sync/ReconcileDialog.tsx)、[table_registry.py](file:///home/zhaoyh/ironman-platform/api/app/sync/table_registry.py)

| # | 位置 | 问题 |
|---|---|---|
| R1 | `preview_reconcile` / `_classify_unit_rows` | 在 **同一次 HTTP 请求**内：①`ensure_keys_backfilled`（每批 5,000 行、最多 40 批 = 20 万行 `raw_payload::jsonb` 解析 + 逐批 commit）；②`_load_anchor_context` 把**上游全部有效行（含 raw_payload）**读进 Python 逐行 `json.loads`；③再把本表全部未冻结行取回 Python 分类。BOM 17 万行下耗时分钟级 → 网关超时 |
| R2 | `_fetch_remote_keys_for_anchors` | 勾选“远端复核”后，对每 50 个 productId 串行翻页调用 YS（全局 QPS 限流），**无并发、无进度、无断点**；失败时整个请求 502 |
| R3 | `execute_reconcile` | **每次执行再重复一遍 R1+R2**（预演结果未缓存/未复用），且预演与执行之间数据可能变化，二者结果不一致 |
| R4 | `ReconcileDialog.tsx` L120-125 | 打开弹窗即自动 `runPreview(false)`（重算一遍）；执行后再 `previewUnitReconcileApi` 一次——**每次点击 2 次整表扫描** |
| R5 | 前端 | 无任务 ID、无进度条、无取消；`executing` 仅 spinner。浏览器/网关超时后后端仍在跑，用户重复点击造成并发扫描 |
| R6 | `_REMOTE_KEY_CACHE` | 进程内缓存，多 worker/重启即失效；且 key 含 sorted(product_ids) 的 hash，数据稍变即全失效 |
| R7 | 注册表 | `reconcile.enabled` 仅 9 个单元为 True，其余 25 张表**直接无按钮** |

### 1.3 “列表有标记，点开无数据”根因

三个入口使用**三种互不相同的口径**：

| 入口 | 数据来源 | 口径 |
|---|---|---|
| 列表“待对账/缺行”角标 | `compute_watermark_diff()`：`remote_total − watermarks.record_count`（[ys_sync.py#L140](file:///home/zhaoyh/ironman-platform/api/app/sync/ys_sync.py#L140)） | 行数差，`record_count` 是**存储字段**（上次同步/对账写入），`remote_total` 也是上次同步时记录的值 → 均为**静态快照** |
| “隔离 N”/“已软删 (N)” | `_get_watermark_record_stats`（30s 内存缓存）：`status='DELETED' OR sync_status<>'active'` | 两种软删**合并计数** |
| 已软删抽屉列表 | `list_deleted_sync_records`：仅 `status='DELETED'` | **不含** `sync_status IN (orphan, deleted_remote, duplicate)` |
| 对账弹窗 | `_classify_unit_rows`：orphan/duplicate（`remote_verify=false` 默认**不查 deleted_remote**） | 与行数差无关 |

由此产生的具体“有标记无数据”场景：
1. **“待对账（本地多 N）”**：角标来自行数差；弹窗默认不调远端 → 看不到 `deleted_remote`，显示“未发现异常记录”（前端甚至写了一段话让用户去勾选）。
2. **“已软删 (N)”按钮计数 ≠ 抽屉内容**：N 含 `sync_status` 隔离行，抽屉只列 `status='DELETED'` → 数字有、列表空；抽屉“清空”也只删 `status='DELETED'`，隔离池永远清不掉。
3. **“隔离 N”标签**点击无抽屉/明细入口。
4. **远端总数口径错位**（gl_voucher=头、mfg_bom=全库、plan_order=单条件）→ 永远显示差异，但本地**根本不存在可清理的行**。
5. **缓存**：`_WM_STATS_CACHE` 30s；`reconcile` 后虽调用 `invalidate_watermark_stats_cache()`，但 `watermarks.record_count` 的更新只在 `execute_reconcile` 内，**夜间 purge 分支和 `purge_deleted_sync_records` 不更新 `record_count`**，角标不归零。
6. 前端 `onChanged` 仅 `invalidateQueries(["sync"])`，而抽屉 `useDeletedSyncRecordsQuery` 的 key 若不在 `sync` 前缀下则不刷新（需确认，见改造项）。

### 1.4 夜间自动对账“无执行证据”的疑点

[run_nightly_auto_reconcile](file:///home/zhaoyh/ironman-platform/api/app/services/reconcile_service.py)：
- 即便 0 异常也会写 `_nightly_summary/auto_clean_ok` 哨兵，但生产 `sync_ys_reconcile_logs` 中**一条也没有** → 函数要么没被触发、要么在写哨兵前抛错（外层 `except` 只 `logger.exception`）。
- 强相关嫌疑：每个单元 `_classify_unit_rows` 对 BOM 做 R1 级别扫描，`except Exception: rollback` 吞错；Worker 同一个 tick 中还要跑同步，tick 时长不可控。
- **行动项**（只读）：核对 worker 日志中 `Nightly auto-reconcile` 字样；这是上线前必须确认的事实。
- 设计缺陷：夜间调用 `remote_verify=False` → **永远检测不到远端已删单**；且保留 7 天观察期，与原则②（立即隔离）不符。

---

## 第二章　任务二：整体对账策略与夜间闭环可行性

### 2.1 分层对账策略（覆盖全部 34 单元）

| 层级 | 适用单元 | 对账方式 | 删除判定 |
|---|---|---|---|
| **S 快照替换** | `scm_current_stock`、`fin_subject_balance`、`fin_inventory_cost`、`org_*`、`master_warehouse`、`master_*`（总量 ≤ 1.2 万） | 每晚**全量拉取** → 以本轮 `synced_at` 为标记；**未被本轮命中的行立即软删** | 快照差集 |
| **A 主键窗口对账** | `sales_order`、`scm_purchase_order`、`scm_apply`、`mfg_sales_forecast` 等锚点源表 | 拉取远端**主键列表**（仅 id/code/pubts 轻量字段，页大小 500）与本地 `biz_key` 全集求差 | 本地有、远端无 → `deleted_remote` |
| **B 锚点级联** | `mfg_bom`、`mfg_production_order`、`mfg_subcontract_order`、`mfg_plan_order`、`sales_delivery/out/invoice`、`scm_arrival/pur_in/pur_invoice/material_out/product_in`、`mfg_inspect_order` | 上游锚点（A 层）确定后：① 上游软删 → 下游**级联软删(orphan)**；② 对近 N 月单据做主键窗口对账 | 级联 + 窗口差集 |
| **L 账簿期间重拉** | `fin_gl_voucher`、`fin_ar_event`、`fin_ap_event`、`fin_payment`、`fin_collection` | 按会计期间（近 2~3 个月滚动 + 周日全年）重拉整期，期间内未命中行软删；已关账期间不动 | 期间差集 |

关键前置修复（否则 A/B 层无法工作）：
1. **同步写入时即生成 `biz_key`/`anchor_key`**（`_extract_normalized_fields`），废除“对账时回填”。
2. 所有 34 单元补 `reconcile` 配置（由当前 9 → 34），`categories` 统一为 `orphan/deleted_remote/duplicate`。
3. 同步 Upsert 命中冻结行时**自动解冻**（当前仅零成本场景解冻），保证原则①。
4. 修正 `remote_total` 口径：gl_voucher 取凭证头、BOM 取“过滤后总数”或不展示行数差。

### 2.2 夜间闭环量化（窗口 18:00–08:00 = 14h = 50,400 s）

昨夜实测（`sync_ys_logs` 近 24h，night_qps=5）：

| 项 | 数值 |
|---|---|
| 总同步耗时 | **9,073 s（2.52 h）**，占窗口 18% |
| 处理行数 | 797,910 行 |
| Top3 耗时 | `fin_inventory_cost` 3,268 s（逐物料调用，7.5 行/s）、`fin_ap_event` 2,511 s、`fin_gl_voucher` 1,221 s |
| 失败 | 0 |

新增对账负载估算：
- 主键轻量快照：全表约 88 万行 / 500 行每页 ≈ **1,800 页**；按实测吞吐 ~300 行/s（gl 412 行/s、普通表 20–100 行/s 保守取 80）→ 88万/80 ≈ **3 h（保守）**，乐观 ≈ 50 min。
- 软删差集 SQL、级联软删：纯 SQL，< 10 min。
- 物理清理（`DELETE … WHERE sync_status<>'active'`）：分批 5,000 行，< 5 min。
- 宽表重算（毛利/应收/MRP）：昨夜 08:01–08:03 约 3 min。

**合计 ≈ 2.5h + 3h + 0.3h ≈ 5.8 h ≪ 14 h**，余量 > 8 h。结论：**“增量/全量同步 → 差异比对自动软删 → 自动物理清理 → 宽表重算”可以全部在夜间闭环**，24h 新鲜度 34/34 已达成。风险点与对策：

| 风险 | 对策 |
|---|---|
| 远端接口抖动导致主键快照不完整，误软删 | **完整性闸门**：仅当本轮快照 `页数完整 && 行数 ≥ 远端 total×0.98` 才允许软删；否则本表跳过并告警（不是 7 天观察，而是“扫描不完整不判删”） |
| 单表软删比例异常（接口改版/参数错） | 保留熔断：单表一次软删 > 5% 或 > 2,000 行 → 暂停该表、置“待人工确认”，不阻塞其他表 |
| `fin_inventory_cost` 过慢 | 单独通道，改按成本域+期间批量（需补 API 参数评估） |
| Worker tick 阻塞 | 对账独立成**夜间 Job 协程**（advisory lock），与同步分离 |

---

## 第三章　任务三：状态流转与前端交互重构方案

### 3.1 统一三态模型

```
active ──(同步/对账判定远端已删·孤儿·重复)──► soft_deleted ──(夜间自动/手动物理清理)──► purged(行不存在，仅留审计日志)
  ▲                                              │
  └──────(远端重新出现/再次 Upsert 命中)◄────────┘  (自动复活，覆盖写)
```

数据库收敛（Alembic 迁移，先 Dry-run）：
- 新增列 `lifecycle_state VARCHAR(16) NOT NULL DEFAULT 'active'`，`soft_deleted_at TIMESTAMP`，`soft_delete_reason VARCHAR(24)`（`deleted_remote/orphan/duplicate/snapshot_missing`）。
- 迁移：`status='DELETED' OR sync_status<>'active'` → `soft_deleted`；`status='DELETED'` 不再作为业务写入值（保留只读兼容）。
- 部分索引：`CREATE INDEX … ON sync_ys_records(unit_key) WHERE lifecycle_state='soft_deleted'`；业务查询统一 `lifecycle_state='active'`。
- **唯一视图 `v_ys_active_records`**（`WHERE lifecycle_state='active' AND is_mock=false`），驾驶舱/毛利/应收/MRP/异常治理一律走视图，**从机制上杜绝统计口径遗漏**（现状分散在十余处手写 `COALESCE(status,'')<>'DELETED' AND COALESCE(sync_status,'active')='active'`）。

### 3.2 同源联动（彻底解决“有标记无数据”）

后端新增唯一统计函数 `get_reconcile_overview(unit_key?)`，**实时聚合**（单次 `GROUP BY unit_key, lifecycle_state, soft_delete_reason`，走部分索引，<100 ms），列表角标、抽屉、弹窗、清理确认弹窗全部读它；**删除**读 `watermarks.record_count` 做差异判断、删除 30 s 内存缓存。

| 接口 | 说明 |
|---|---|
| `GET /api/sync/reconcile/overview` | 返回每单元 `{active, soft_deleted:{deleted_remote,orphan,duplicate,snapshot_missing}, frozen, last_reconcile_at, last_purge_at}` |
| `GET /api/sync/reconcile/soft-deleted?unit_key&reason&page` | 抽屉/明细唯一列表接口（与角标同一个 WHERE） |
| `POST /api/sync/reconcile/jobs` | 创建异步对账任务（`unit_keys[]|all`，`remote_verify` 默认 true）→ 返回 `job_id` |
| `GET /api/sync/reconcile/jobs/{id}` | 进度：`state, current_unit, unit_index/total, pages_done/total, soft_deleted_new, elapsed_s, error` |
| `POST /api/sync/reconcile/jobs/{id}/cancel` | 取消 |
| `POST /api/sync/reconcile/purge/preview` | 返回将物理删除的 **分表精确行数**（仅 `soft_deleted`） |
| `POST /api/sync/reconcile/purge` | 带 `confirm_token`（preview 返回，含行数哈希，防止预览后数据变化）执行 |
| `GET /api/sync/reconcile/nightly-status` | 最近一次夜间对账/清理：开始/结束时间、耗时、新增软删数、物理清理数、熔断单元 |

均须声明 Pydantic Request/Response（符合 AGENTS.md §3）。

### 3.3 前端交互规范

1. **列表**：角标 = `overview.soft_deleted_total`（0 则不渲染）；点击角标直接打开抽屉且**预置 unit_key 过滤**；“远端差异”列改为 `行数口径提示` 仅作参考，不再驱动“待对账”徽标。徽标仅由：①未完成同步 ②`soft_deleted>0` ③最近对账失败 触发。
2. **一键对账（异步）**：点击 → `POST jobs` → 顶部浮条展示 `当前表名 / 进度条 / 已发现软删 N / 取消`，TanStack Query `refetchInterval=2s`；完成后 `invalidateQueries(['sync','reconcile'])`（统一 key 前缀，列表/抽屉/统计一次性刷新）。关闭弹窗不影响任务；防重复点击（同 unit 已有 running job 则直接附着）。
3. **手动物理清理**：仅在存在 `soft_deleted` 时可点；弹窗 = `purge/preview` 结果的分表表格（表名/行数/原因分布）+ 红色提示：“**本地为镜像库，清理后不可恢复，但源端 YonSuite 保留完整底账**”；勾选确认后才可点“确认物理清理”；完成后立即刷新 overview 与角标。
4. **页面顶部夜间状态栏**：`最近夜间对账：12-25 01:40 · 耗时 52m · 新增软删 N · 物理清理 M · 熔断 K 张`；失败/未执行显示红色并给出“立即补跑”按钮。
5. **抽屉**：按 `reason` 分页签（远端已删/孤儿/重复/快照缺失），支持勾选清理；“清空”同样走 purge/preview 确认。
6. 删除 `ReconcileDialog` 中打开即自动预演的逻辑，改为“预演（dry-run）”按钮显式触发，复用最近一次 job 的结果。

### 3.4 Dry-run 验证方案（任何破坏性动作之前）

| 步骤 | 内容 | 写生产? |
|---|---|---|
| D1 | 迁移脚本先在 **本地 `ironman_test`（生产镜像）** 执行，校验：迁移前后 `active` 行数一致、统计视图结果与现有驾驶舱数字一致（毛利/应收/MRP 三宽表对比 diff=0） | 否 |
| D2 | 新对账引擎在本地以 **dry-run 模式**对 34 单元跑一遍，只产出 `would_soft_delete` 明细与每表比例，不落库；人工抽查 20 条/表对照 YonSuite | 否 |
| D3 | 对生产做只读 **SQL 影子校验**：`SELECT COUNT(*)` 预计软删数与 D2 对比 | 只读 |
| D4 | 灰度：生产先对 **2 张小表**（`scm_current_stock`、`mfg_sales_forecast`）正式软删，观察 24h 驾驶舱数字 | **需您批准** |
| D5 | 全量启用夜间任务；物理清理首周保持“仅手动按钮”，核对无误后开启自动清理 | **需您批准** |

---

## 第四章　任务四：模块镜像覆盖与 API 缺口对照表

图例：✅ 覆盖 ｜ 🟡 部分 ｜ ❌ 无

| 云 | 模块 | 现有 unit_key（生产行数） | 完整性评估 | 覆盖 | 是否需补 OpenAPI / 建议 | 优先级 |
|---|---|---|---|:-:|---|:-:|
| 财务云 | **总账** | `fin_gl_voucher` 161,453 行 / 30,620 张凭证；`fin_subject_balance` 1,186 行 | ① **月份缺失**：仅有 2025-10~12、2026-01、05(1张)、07(2张)、09(29张)、10~12；**2026-02/03/04/06/08 完全无数据**，05/07/09 明显残缺；水位 `partial`。② `fin_subject_balance` 实际只含 `code/id/name`（**科目字典，不是科目余额**）；③ 分录无 `project_code` | 🟡 | **需要**：a) 补采缺失期间（现有 `queryVouchers` 按期间重拉，无需新 API，P0 立即做）；b) 新增**科目余额表/辅助核算余额**接口（`/yonbip/fi/ficloud/openapi/…balance` 类，需在 YonBIP 开放平台确认）；c) 辅助核算（项目/客商）字段需在凭证分录请求中带出 | **P0** |
| 财务云 | 企业报表 | 无 | 无表无数据 | ❌ | **需要**：资产负债表/利润表/现金流量表取数接口（企业报表 `EFI/report` 类）；也可由总账自算替代，但与会计师口径需对齐 | P1 |
| 财务云 | 固定资产 | 无 | 无 | ❌ | **需要**：固定资产卡片、折旧明细、资产变动（`fa/assetcard`、`depreciation`） | P1 |
| 财务云 | 应收管理 | `fin_ar_event` 14,601（5,870 单）、`fin_collection` 2,232 | 数据日期 2025-08~2026-12；本地比远端多 44；无 `project_code`；**缺应收余额/账龄/核销关系** | 🟡 | **需要**：应收核销/余额接口（`arBalance`、`verification`），用于与 `cockpit_ar_ledgers` 对账 | P1 |
| 财务云 | 应付管理 | `fin_ap_event` 50,798（4,722 单，status=partial）、`fin_payment` 51,227 | partial 未续完；本地多 53；缺应付核销/余额 | 🟡 | **需要**：应付核销/余额；并先续拉 partial | P1 |
| 财务云 | 存货核算 | `fin_inventory_cost` 7,855 行 | **仅 2026-12-24 单日快照**，无期间历史、无出入库成本明细；逐物料调用 3,268 s/夜 | 🟡 | **需要**：按**期间**的存货收发存汇总/出库成本明细接口（`EFI/fieia` 系列期间参数），否则无法复核毛利成本 | **P0** |
| 供应链云 | 采购管理 | `scm_apply` 42,627、`scm_purchase_order` 41,360、`scm_arrival` 39,947、`scm_pur_in` 39,746、`scm_pur_invoice` 40,076 | 链路完整；`biz_key` 为空（订单类）；`scm_apply` 有 `0004-01-04` 非法日期；订单本地多 123 | ✅ | 否（仅修对账与脏数据）；可选补采购退货/价格表 | P2 |
| 供应链云 | 销售管理 | `sales_order` 4,638、`sales_delivery` 3,775、`sales_out` 4,712、`sales_invoice` 4,803 | 完整；`sales_order` 项目码匹配 master_project 仅 870/1,525（**项目号 43% 未对应主数据**） | ✅ | 否；需核查销售订单项目号来源（主数据缺失 10 个项目，见 `master_project` 少 10） | P1 |
| 供应链云 | 库存管理 | `scm_current_stock` 11,334、`scm_material_out` 86,565、`scm_product_in` 1,398、`master_warehouse` 120 | 现存量为快照且有幽灵行；**缺其他出入库、调拨、盘点、库存期初** | 🟡 | **需要**：其他入库/其他出库/调拨/盘点单（`otherinrecord`、`otheroutrecord`、`transferapply`、`stocktaking`） | P1 |
| 供应链云 | 条码管理 | 无 | 无 | ❌ | 需求评估：若无业务依赖可不镜像；如需追溯需条码/序列号接口 | P2 |
| 制造云 | 质量管理 | `mfg_inspect_order` 34,495 | 检验单头/数量有；**缺检验结果明细、不良/缺陷分类、质量处置单** | 🟡 | **需要**：检验结果明细、不合格处理单（QMS_QIT 其他接口） | P2 |
| 制造云 | 委外管理 | `mfg_subcontract_order` 1,341 | 仅委外订单；**缺委外领料/委外入库/委外对账** | 🟡 | **需要**：委外材料出库、委外入库（`subcontract/…`）才能核算委外成本 | P1 |
| 制造云 | 生产计划 | `mfg_plan_order` 48,630、`mfg_sales_forecast` 250 | plan_order 与远端 13,703 差异巨大（**需主键快照核实**）；无 MPS/MRP 运行结果 | 🟡 | 否（先核实口径）；可选 MPS 主计划 | P1 |
| 制造云 | 生产管理 | `mfg_production_order` 1,510、`scm_material_out`、`scm_product_in`、`mfg_bom` 170,950 | 订单—领料—入库链完整；**缺生产报工/工序汇报、工时**；BOM 重复 18,661 行 | 🟡 | **需要**：生产报工（`productionorder/…report`）、工序计划，用于人工/制造费用归集 | P1 |
| 项目云 | 项目管理 | `master_project` 2,076（远端 2,086） | **仅项目档案**；无预算、里程碑、项目收支、WBS | 🟡 | **需要**：项目预算/项目成本/里程碑接口（PM 模块） | P1 |
| 管理会计 | 产品成本 | 无（毛利宽表为**自算**） | 无官方成本核算结果；自算口径与用友不一致风险 | ❌ | **需要**：产品成本核算结果（成本中心/产品成本报表）接口，与自算毛利做差异比对 | **P0**（会计师最关心） |
| 管理会计 | 项目成本 | 无（`mrp_project_margins` 自算） | 同上 | ❌ | **需要**：项目成本归集/分摊结果 | **P0** |

汇总：✅ 2、🟡 10、❌ 5（企业报表、固定资产、条码、产品成本、项目成本）。**P0 = 总账缺期补采、存货核算期间化、产品成本、项目成本**（直接决定“企业财务数据是否准确”）。

---

## 第五章　整改路线图（待您批准后逐阶段执行）

| 阶段 | 内容 | 写生产 | 依赖 |
|---|---|---|---|
| P1 只读确认 | 核对 worker 日志中夜间对账是否执行；用 YS 主键快照（只读 API）核实 `mfg_plan_order/scm_current_stock/scm_material_out` 的真实差异 | 否 | 无 |
| P2 本地开发 | 三态迁移 + 统一视图 + 异步对账 Job + 新 overview/purge 接口 + 前端重构 + 夜间状态栏；同步写入生成 `biz_key`；补全 34 单元对账配置；完整性闸门 | 否 | 您批准方案 |
| P3 本地 Dry-run | 在 `ironman_test` 验证（见 3.4 D1–D3），附 devlog | 否 | P2 |
| P4 生产灰度 | 迁移 + 发版；2 张小表灰度软删 | **是（需批准）** | P3 |
| P5 全量启用 | 夜间任务全表启用；首周仅手动物理清理，随后自动 | **是（需批准）** | P4 |
| P6 数据补齐 | 总账缺失月份补采；P0 新 API 接入（存货期间、产品/项目成本） | 是（需批准） | 用友开放平台权限 |

## 附：待您决策事项

1. 是否批准按第三章方案进入 P2 本地开发（不触碰生产）？
2. 物理清理：夜间**立即**自动清理（符合您的原则）还是“首周手动 + 之后自动”（我建议后者作为上线保护）？
3. P0 新增 API（科目余额、存货期间、产品成本、项目成本）是否已在 YonBIP 开放平台开通权限？需要您提供接口文档/权限。
4. 冻结机制与“远端修改直接覆盖”存在冲突（冻结行不再拉取）：是否同意改为“冻结仅用于降频，命中增量/快照时仍覆盖并自动解冻”？

> 证据快照（已脱敏，不含凭证/raw_payload）：`/home/zhaoyh/.gemini/antigravity/brain/54d07224-2ec8-4694-a1b5-fe480ec2fea6/scratch/prod_audit_snapshot.json`；采集脚本同目录 `prod_full_reconcile_and_module_audit.py`（只读会话）。
