# Spec：用友 YonSuite 精简 API 目录、开发期受控真同步、组织角色映射与上下游异常通知

- **日期**：2026-12-08
- **关联模块**：`sync`（外部底座桥接 & 业财数据质检前哨）
- **状态**：已完成（含 2026-12-09 断点续拉、单表自动同步调度与动态列配置升级）

---

## 1. 背景与第一性原理剖析

1. **开发期必须能受控拉取真数据**：此前 `sync-ys.ts` 在 `NODE_ENV !== 'production'` 下无真实 OpenAPI 客户端实现，仅支持本地静态 Mock，导致开发期无法针对真实 YonSuite 字段结构、编码规范与数据质量做联调验证。
2. **大而全的 YonSuite 必须极简收敛管理（KISS）**：
   - 已在 `https://c1.yonyoucloud.com/#/` 的「YS分析收集」应用完成精简授权，共开通 **60 条纯只读查询类 API**（0 写接口，排除全球司库/合并报表等二期未购模块）。
   - 若为 60 条接口建立数十张异构物理表，将造成严重的维护灾难。遵循在 `ys-stats` 已验证的工程实践，将 60 条 API 收敛为 **6 大业务分类域 × 31 个业务能力单元（Capability Units）**，采用「**单一声明式注册中心 + 统一标准化打平记录表（核心索引列 + `rawPayload`）+ 组织角色映射表 + 异常与上下游影响台账**」四层精简架构。
3. **保护业财白天办公（主动限速限流）**：
   - 提供运行时可切换的 **开发期真同步开关（`devOpenApiEnabled`）** 与 **QPS 限速档位（默认 `2 req/s`，即单请求间隔 `>= 500ms`，全局串行队列）** + **单次最大页数上限（开发期默认 `maxPages = 3`）** + **只读路径白名单硬拦截**。
4. **组织角色联动、上下游穿透与主动通知**：
   - 通过新增开通的组织/部门/员工/BIP角色 API，同步 YonSuite 员工与角色职责至本地 `sync_ys_org_members`，并与 NocoBase 登录用户（`user` 表）建立自动或手动绑定。
   - 数据同步与校验检出问题（如缺少 `projectCode`、条数偏差、金额异常、跨阶段超预算/缺主档）时，依据每个业务单元声明的 **上游溯源单元（`upstreamUnits`）** 与 **下游受影响单元（`downstreamUnits`）** 自动生成上下游影响分析，并通过 NocoBase 原生 `notificationServiceToken.notify('sync.ys.anomaly', ...)` 向对应责任人投递持久化站内通知（`/inbox`）。

---

## 2. 六大分类域与 60 条已开通只读 API 映射结构

| 领域编码 | 领域名称           | 对应采购概算模块             | 覆盖能力单元（共 28 个单元 / 60 条 API）                                                                                                                                                                               | 默认责任角色                                  |
| :------- | :----------------- | :--------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------- |
| `org`    | 组织、人员与角色   | 平台数字化建模 / 权限        | 业务单元(`org_unit`)、部门树(`org_dept`)、员工档案(`org_staff`)、BIP角色与用户身份(`org_role`)                                                                                                                         | `admin`（系统与主数据管理员）                 |
| `master` | 核心基础主档案     | 项目云 / 基础数据            | 项目主档(`master_project`)、物料档案(`master_material`)、客户档案(`master_customer`)、供应商档案(`master_vendor`)、仓库档案(`master_warehouse`)                                                                        | `pm` / `admin`                                |
| `sales`  | 营销与销售交付     | 供应链云 · 销售管理          | 销售订单(`sales_order`)、销售发货单(`sales_delivery`)、销售出库单(`sales_out`)、销售发票(`sales_invoice`)                                                                                                              | `sales`（营销商务负责人）                     |
| `scm`    | 采购与库存闭环     | 供应链云 · 采购/库存         | 请购单(`scm_apply`)、采购订单(`scm_purchase_order`)、到货单(`scm_arrival`)、采购入库(`scm_pur_in`)、材料出库(`scm_material_out`)、产品入库(`scm_product_in`)、现存量(`scm_current_stock`)、采购发票(`scm_pur_invoice`) | `buyer`（采购专员） / `warehouse`（仓储主管） |
| `mfg`    | 生产委外与质检     | 制造云 · 生产/委外/质检      | 生产订单(`mfg_production_order`)、委外订单(`mfg_subcontract_order`)、质量检验单(`mfg_inspect_order`)                                                                                                                   | `mfg`（生产与质检主管）                       |
| `fin`    | 业财往来与总账成本 | 财务云 · 应收/应付/总账/存货 | 应收事务(`fin_ar_event`)、收款单(`fin_collection`)、应付事务(`fin_ap_event`)、付款单(`fin_payment`)、总账凭证(`fin_gl_voucher`)、会计科目与余额(`fin_subject_balance`)、存货期间结存(`fin_inventory_cost`)             | `finance`（财务核算会计）                     |

---

## 3. 数据库表设计（增量迁移 `202612080001_upgrade_ys_sync_hub.ts`）

在完整保留一期 5 张 `sync_ys_*` 表（向下兼容全部既有 API 与测试）基础上，新增 4 张精简核心表：

1. **`sync_ys_settings`（运行时同步控制开关表，单行主键 `id = 'default'`）**
   - `devOpenApiEnabled` (`boolean`, 默认读环境变量 `YS_DEV_ALLOW_OPENAPI === 'true'`)：开发期是否允许直连 YonSuite 只读网关。
   - `syncSource` (`string`: `'mock' | 'openapi'`)：当前生效数据源模式。
   - `qpsLimit` (`integer`, 1~5, 默认 `2`)：每秒最大请求数。
   - `maxPagesPerRun` (`integer`, 1~50, 默认 `3`)：单次拉取最大页数护栏。
   - `pageSize` (`integer`, 10~200, 默认 `50`)：单页记录条数。
   - `autoNotifyOnAnomaly` (`boolean`, 默认 `true`)：检出异常时是否自动通知对应责任人。
   - `updatedBy` (`string | null`)、`updatedAt` (`datetime`)。

2. **`sync_ys_records`（统一标准化只读单据/主档镜像表）**
   - 唯一约束：`(unit_key, row_uid)`
   - 核心字段：`id`、`domain_group`、`unit_key`、`doc_id`、`line_id`、`doc_code`、`doc_date`、`pubts`、`status`、`org_name`、`partner_name`、`project_code`、`owner_name`、`material_code`、`material_name`、`qty` (`decimal`)、`amount` (`decimal`)、`is_mock` (`boolean`)、`raw_payload` (`text`)、`synced_at` (`datetime`)。
   - 索引：`(unit_key, pubts)`、`(unit_key, project_code)`、`(domain_group, doc_code)`。

3. **`sync_ys_org_members`（YonSuite 组织员工、BIP角色与本地用户关联表）**
   - 唯一约束：`ys_member_key`（员工 ID 或友户通用户 ID）
   - 核心字段：`id`、`ys_member_key`、`staff_code`、`name`、`dept_name`、`org_name`、`email`、`mobile`、`ys_role_names`（JSON/逗号分隔角色名）、`business_role`（`pm | sales | buyer | warehouse | mfg | finance | admin`）、`nocobase_user_id`（关联本地 `user.id`）、`nocobase_user_name`、`notify_enabled` (`boolean`)、`is_mock` (`boolean`)、`synced_at` (`datetime`)。

4. **`sync_ys_anomalies`（业财数据校验异常、上下游影响分析与通知闭环表）**
   - 唯一约束：`fingerprint`（防重复生成同一条未解决异常）
   - 核心字段：`id`、`fingerprint`、`rule_code`（`count_mismatch | missing_project_code | invalid_amount | upstream_missing | budget_overrun | auth_or_api_error`）、`severity`（`high | medium | low`）、`domain_group`、`unit_key`、`unit_title`、`doc_code`、`project_code`、`title`、`detail`、`upstream_impact`（上游溯源说明）、`downstream_impact`（下游阻断影响说明）、`owner_role`、`owner_name`、`assignee_user_id`（解析到的本地 NocoBase 用户 ID）、`notification_status`（`pending | sent | skipped`）、`notified_at`、`status`（`open | resolved`）、`detected_at`、`updated_at`。

同时为 `sync_ys_watermarks` 增加可选扩展列（或通过种子自动补齐 28 个单元的水位线记录）：`domain_group`、`remote_total`、`api_authorized`。

---

## 4. API 与 CLI 暴露设计（`/api/sync/*` & `nocobase-app sync ...`）

保留原有全部端点，新增：

- `GET /api/sync/catalog` (`cli: sync catalog`)：查询 6 大分类域、28 个业务能力单元及全部 **60 条已开通 API**（支持按域、关键字过滤，含每个单元的本地实时行数、远端总数、水位线、上下游关系与责任角色）。
- `GET /api/sync/settings` & `PUT /api/sync/settings` (`cli: sync settings get / update`)：读取和动态切换开发期真同步开关（`devOpenApiEnabled`）、数据源（`mock` / `openapi`）、`qpsLimit`、`maxPagesPerRun`、`autoNotifyOnAnomaly`。
- `POST /api/sync/units/:unitKey/trigger` (`cli: sync unit-trigger`)：按单个能力单元（或 `POST /api/sync/trigger-group` 按分类域）执行限速只读同步（支持 `mode: 'incremental' | 'full' | 'range'`、`startTime`、`endTime`），同步完成后若开启自动校验则即时运行校验并通知责任人。
- `GET /api/sync/records` (`cli: sync record list`)：按 `domainGroup`、`unitKey`、`projectCode`、`q` 分页查询已同步落库的标准化记录及 `rawPayload`。
- `GET /api/sync/org-members`、`POST /api/sync/org-members/sync`、`PATCH /api/sync/org-members/:id` (`cli: sync org list / sync`)：同步 YonSuite 部门/员工/BIP角色，自动按姓名/邮箱匹配本地 NocoBase 用户，并支持手动改绑责任角色与本地账号。
- `GET /api/sync/anomalies`、`POST /api/sync/validate`、`POST /api/sync/anomalies/:id/notify`、`PATCH /api/sync/anomalies/:id/resolve` (`cli: sync anomaly list / validate / notify`)：一键执行数据校验与上下游分析，自动或手动向责任人发送 NocoBase 站内信（`/inbox`）。

---

## 5. 通知集成规范

- 在 `server/config/notification.ts` 默认启用 `inbox: { type: 'in-app' }` 通道。
- 在 `DomainSetupProvider` 通过 `notificationKindRegistryToken` 注册 `sync.ys.anomaly` 通知类型（`channels: { 'in-app': 'required' }`），提供中英文纯渲染函数 `content` 与合成预览 `sample`。
- 发送时调用 `notificationService.notify('sync.ys.anomaly', { to: [assigneeUserId], data, target: { type: 'route', path: '/sync' }, idempotencyKey })`，确保站内右上角消息盒实时收到可点击跳转的上下游异常提醒。

---

## 6. 验收标准

1. 页面可完整检索全部 **60 条已开通 YonSuite 只读 API** 及其所属采购模块、HTTP 方法、网关路径与业务功能。
2. Web 界面具备显式的 **「开发期真同步开关」** 与 **「QPS 限速档位」**；开启后在限速保护下可直连 `c1.yonyoucloud.com` 真实拉取 YonSuite 数据落库，也可随时切回 `mock` 模式。
3. 能够同步并展示 YonSuite 组织员工与角色，关联本地 NocoBase 用户；执行数据校验后，能准确生成包含**上游溯源 + 下游影响分析**的异常记录，并将通知真实送达对应用户的站内收件箱（`/inbox`）。
4. 原有测试与新增集成测试、`pnpm typecheck`、`pnpm nocobase locales check`、`oxlint`、`pnpm build` 全部 0 错误通过。
