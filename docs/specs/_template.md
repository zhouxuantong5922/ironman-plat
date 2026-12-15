# 功能设计说明书（Spec）：<功能名称>

- **功能标识 / 所属域**：`<domain>-<feature>`（如 `cockpit-executive` / `sales-quotes` / `flow-ys-writeback`）
- **所属架构层级**：`L5 入口 / L4 统一平台 / L3 AI 中枢 / L2 数据连接`
- **面向 L5 角色视图**：`领导层 / 工程研发 / 采购部 / 项目交付 / 营销商务 / 全员`
- **数据安全分级**：`红级（核心密级，100% 内网） / 黄级（内部受控） / 绿级（脱敏可公开）`
- **数据库表前缀**：`<prefix>_`（严格遵循 `docs/architecture.md` 第 3 节）
- **Git 分支**：`feat/<domain>-<feature>`
- **当前状态**：`草稿 / 待审核 / 开发中 / 已验收`
- **参考规范**：开始实现前必须阅读 `docs/architecture.md`、`AGENTS.md` 及 `.agents/skills/nocobase-app-development/SKILL.md`

---

## 1. 目标与业务范围

### 1.1 业务目标与省时基线（FDE 视角）

<!-- 1. 解决什么痛点？2. 预期提升多少效率（如原耗时 vs 目标耗时）？ -->

### 1.2 核心场景与边界

- **本次包含（In Scope）**：
  -
- **本次不做（Out of Scope，含严禁越界修改用友 YS / 跨密级外发等约束）**：
  -

---

## 2. 数据表与外部数据源设计

### 2.1 新增 / 变更数据表（NocoBase 扩展库）

| 物理表名 (Collection) | 中文名称 | 数据密级 | 用途说明         | 关联公共表                 |
| :-------------------- | :------- | :------- | :--------------- | :------------------------- |
| `<prefix>_example`    | 示例表   | 黄级     | 存储业务扩展数据 | `user.id`（负责人/创建人） |

### 2.2 字段明细（`<prefix>_example`）

| 字段名                    | 类型          | 必填 | 默认值   | 唯一/索引 | 说明                                                              |
| :------------------------ | :------------ | :--- | :------- | :-------- | :---------------------------------------------------------------- |
| `id`                      | uuid / bigInt | 是   | 自动     | PK        | 主键                                                              |
| `code`                    | string        | 是   | —        | UNIQUE    | 业务编码                                                          |
| `name`                    | string        | 是   | —        | INDEX     | 名称                                                              |
| `status`                  | string        | 是   | `draft`  | INDEX     | 状态枚举（如 `draft` / `pending_review` / `approved` / `synced`） |
| `ownerId`                 | uuid          | 否   | —        | INDEX     | 关联 `user.id`                                                    |
| `createdById`             | uuid          | 是   | 当前用户 | INDEX     | 关联 `user.id`                                                    |
| `createdAt` / `updatedAt` | datetime      | 是   | 自动     | —         | 审计时间戳                                                        |

### 2.3 外部底座依赖与防环链设计（适用时填写）

- **结构化数据来源（YS PG16 镜像）**：只读查询哪几张镜像视图/表？更新延迟（15 分钟）是否满足场景？
- **非结构化 / AI 引擎**：是否接入 `WeKnora` 知识检索或本地 `Ollama`？如何确保红/黄级数据**100% 不走公网外部大模型**？
- **写回 YS 四段式与防环链机制（若涉及写回）**：
  - 明确四段式状态流转：`本地写 PG (flow_writeback_jobs)` → `人员审核 (禁止自审)` → `二次确认提交弹窗 (关键字段核对)` → `Adapter 正式提交 (Mock/Live)`；
  - 注明全局幂等键 `idempotencyKey` 规则、Mock 环境失败模拟用例（`validation_error` / `timeout`）以及生产回拉防环链识别字段。
- **环境开关与本地离线可用性**：说明该功能在开发离线模式（`YS_SYNC_MODE=mock`、`YS_WRITEBACK_MODE=mock`）下如何完全不依赖公司内网独立验证。
- **迁移与种子**：`database/main/migrations/YYYYMMDDNNNN_<action>.ts`；唯一冲突捕获 `isUniqueConstraintViolation` 返回 `409 ALREADY_EXISTS`。

---

## 3. API 路由与权限 ID 设计

### 3.1 后端接口列表

> 规范：路径使用 `camelCase` 挂在 `/api/<domain>/...`；强制 `auth.required()` + 显式权限检查 + `apiValidator()` + `describeRoute()`；成功返回 `{ data }`，失败抛 `ApiError`。

| 方法    | 路径                           | 权限标识 / 动作              | 请求参数 (Zod)                         | 返回说明                                  |
| :------ | :----------------------------- | :--------------------------- | :------------------------------------- | :---------------------------------------- |
| `GET`   | `/api/<domain>/<resource>`     | `<domain>.<resource>:view`   | `page`, `pageSize`, `search`, `status` | `{ data: [...], meta: { total } }`        |
| `POST`  | `/api/<domain>/<resource>`     | `<domain>.<resource>:create` | body 校验                              | `{ data: { id, ... } }`（重复返回 `409`） |
| `PATCH` | `/api/<domain>/<resource>/:id` | `<domain>.<resource>:edit`   | body 校验                              | `{ data: { ... } }`                       |

### 3.2 权限 ID 与多角色数据隔离

- **页面权限 ID**：`page:<domain>/<resource>`
- **业务操作权限 ID**：`<domain>.<resource>`（`view` / `create` / `edit` / `delete` / `approve`）
- **数据范围与隔离边界**：
  - **董事长 / 领导层**：可见范围说明（如全公司汇总）。
  - **团队领导（工程研发 / 采购 / 交付 / 营销商务）**：仅限本团队/本部门管辖数据，后端必须按当前用户身份强制过滤，严禁信任前端传入 `teamId` / `scope`。
  - **普通成员**：仅本人负责或有共享权限的记录。
- **权限标题注册**：同步登记到 `client/pages/settings/page-permission-titles.ts`、`permission-catalog.ts`、`permission-workspace.ts`。

### 3.3 指标口径说明（驾驶舱 / 质检 / 报表类功能适用）

- 列出核心 KPI 的精确分子/分母口径、统计时间基准、状态过滤条件，保证董事长全局视图与各团队领导视图数字一致。

---

## 4. 前端页面路径与交互设计

### 4.1 路由与门户挂载（`client/routes.ts`）

- **访问路径**：`/<domain>/<resource>`（不写 `/main` 前缀）
- **角色工作台归属**：是否同步挂接为 L5 角色工作台卡片（领导层 / 工程研发 / 采购部 / 项目交付 / 营销商务）？
- **权限绑定（`authz`）**：`page:<domain>/<resource>`
- **源码目录**：`client/pages/<domain>/<resource>/`

### 4.2 页面与组件规范

- **列表页**：复用 `#components/data-table`（`DataTable`），支持服务端分页、搜索与状态筛选。
- **弹窗 / 表单**：使用 `Dialog` / `RouteDrawer` / `Sheet`，提交按钮必须接入 `useSubmission` 防重。
- **样式与词条**：仅用语义化 Tailwind Token；同步补齐 `client/locales/` 与 `server/locales/` 的 `zh-CN` / `en-US`。

---

## 5. 验收用例（Acceptance Criteria，目标 ≥80 分验收）

### 5.1 业务与协同验收

1. **核心功能闭环**：建/改/查/审批流程正常，Swagger (`/main/api/swagger/docs`) 文档完整。
2. **唯一性与异常处理**：重复提交返回 `409 ALREADY_EXISTS`；外部数据源（如 PG16/Ollama/WeKnora）不可达时有明确降级提示且不产生脏数据。
3. **写回防环链验证（如涉及）**：未经人工审核确认前，绝不触发自动写回外部系统。

### 5.2 权限与安全红线验收

1. **角色隔离验证**：用普通员工、不同团队领导、领导层账号分别验证，越权请求直接返回 `403` 且无跨团队数据泄漏。
2. **授权安全测试**：`pnpm exec vitest run tests/server/authorization-assignment-safety.test.ts` 通过，未向 `authenticated:*` 或 `member` 误授业务权限。

### 5.3 工程自动化门禁（交付前必跑）

```bash
pnpm nocobase db apply
pnpm nocobase collections generate
pnpm nocobase locales check
pnpm check
```
