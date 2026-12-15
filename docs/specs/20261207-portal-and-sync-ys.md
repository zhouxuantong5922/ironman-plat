# 功能设计说明书（Spec）：统一门户导航骨架与用友 YS 数据同步基座

- **功能标识 / 所属域**：`portal-shell` + `sync-ys`
- **所属架构层级**：`L5 入口` / `L4 统一平台` / `L2 数据连接`
- **面向 L5 角色视图**：`全员工作台` / `领导层` / `财务/商务/采购/工程/运维管理员`
- **数据安全分级**：`红级 / 黄级（内部受控，严禁直接写回 YS 源库）`
- **数据库表前缀**：`sync_`
- **Git 分支**：`main`（一期基座）
- **当前状态**：`开发中`
- **参考规范**：`docs/architecture.md`、`AGENTS.md`、`.agents/skills/nocobase-app-development/SKILL.md`

---

## 1. 目标与业务范围

### 1.1 业务目标与门户菜单骨架

- 搭建同源兼容「入口 A（钉钉/飞书工作台卡片视角）」与「入口 B（内网 Web 门户视角）」的一级菜单导航骨架（`client/routes.ts`）。
- 为「经营可视化驾驶舱」「销采跟单与交付进度表」提供强依赖的上游数据底座：**YS 数据同步**（只读镜像台账 + 同步水位 + 同步流水）。

### 1.2 核心场景与边界

- **本次包含（In Scope）**：
  1. 门户首页工作台（`/`）及 7 个业务一级菜单路由骨架：`/sync`（完整实现）、`/cockpit`、`/eng/drawings`、`/flow/tracking`、`/digital-human`（含 `/digital-human/dev-tasks`）、`/eng/sop`、`/assets/audit`。
  2. `sync_` 域 5 张核心表的数据库迁移与开发样本种子数据（脱敏 Mock 数据）。
  3. `/api/sync/*` 只读查询与受控手动/Mock 同步触发接口，同步注册 `cliRoute`（`sync watermark list`、`sync log list`、`sync contract list`、`sync purchase list`、`sync cost list`、`sync trigger`），让 `nocobase-app` CLI 可在网页侧 Runner 调用。
  4. 前端「YS 数据同步」页面（模式状态卡、一键触发防重、5 个分页数据台账 Tab）。
- **本次不做（Out of Scope）**：
  - 不在开发环境开启高频自动轮询 YS OpenAPI（强限制 `NODE_ENV !== 'production'` 禁开 auto cron）；
  - 不在本模块执行 YS 反向写回（写回统一收口于后续 `flow_writeback_jobs` 四段式审批闭环）。

---

## 2. 数据表与外部数据源设计

| 物理表名                  | Collection 名          | 中文名称                | 用途                                                              |
| :------------------------ | :--------------------- | :---------------------- | :---------------------------------------------------------------- |
| `sync_ys_watermarks`      | `syncYsWatermarks`     | YS 同步任务与水位线     | 按业务域维护同步周期、水位游标、模式与状态                        |
| `sync_ys_logs`            | `syncYsLogs`           | YS 同步流水日志         | 记录同步批次、模式(`mock`/`manual`/`live`)、条数、耗时、幂等键    |
| `sync_ys_sales_contracts` | `syncYsSalesContracts` | YS 销售合同镜像(只读)   | 合同编号、项目号、客户、合同额、开票、回款、应收节点              |
| `sync_ys_purchase_orders` | `syncYsPurchaseOrders` | YS 采购订单镜像(只读)   | 采购单号、项目号、供应商、金额、历史均价/预算、预计交期、已付金额 |
| `sync_ys_cost_ledgers`    | `syncYsCostLedgers`    | YS 报销与工时成本(只读) | 项目/合同维度的报销与工时成本明细，供驾驶舱计算全口径毛利         |

---

## 3. API 路由、CLI 与权限 ID 设计

- **页面权限 ID**：
  - `page:sync/ys`、`page:cockpit/view`、`page:eng/drawings`、`page:flow/tracking`、`page:dh/hub`、`page:eng/sop`、`page:assets/audit`
- **服务端接口（`/api/sync/...`，全部支持 `cookieAuth` / `apiKey` / `runToken` + 显式权限检查）**：
  - `GET /api/sync/status`（当前环境 `YS_SYNC_MODE` / `YS_SYNC_ENABLED` 与统计摘要）
  - `GET /api/sync/watermarks`（`sync:watermark:list`）
  - `GET /api/sync/logs`（`sync:log:list`）
  - `GET /api/sync/contracts`（`sync:contract:list`）
  - `GET /api/sync/purchaseOrders`（`sync:purchase:list`）
  - `GET /api/sync/costLedgers`（`sync:cost:list`）
  - `POST /api/sync/trigger`（`sync:trigger`，受 `Idempotency-Key` / `useSubmission` 保护，开发模式走 Mock 适配器安全落库）
- **权限集合注册**：`syncYsWatermarks`、`syncYsLogs`、`syncYsSalesContracts`、`syncYsPurchaseOrders`、`syncYsCostLedgers` 均在 `AppDomainProvider` `boot()` 注册至 `authorizationToken`；严格禁止向 `member` 或 `authenticated:*` 静默授权。

---

## 4. 验收门禁

```bash
pnpm nocobase db apply
pnpm nocobase collections generate
pnpm nocobase locales check
pnpm check
```
