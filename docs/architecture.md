# 铁人统一平台（ironman-di-platform）工程架构总览

> 适用项目：当前练手验证项目 `my-app` → 正式统一平台 `ironman-di-platform`。
> 架构基准：**铁人五层协同架构（L1 基础设施 → L2 数据与计算服务 → L3 AI 赋能中枢 → L4 统一平台与应用 → L5 用户使用入口）**，全员 135 人覆盖。
> 工程模式：NocoBase 3 单体模块化架构（Code-as-Source），承接 **L4「AI 统一业务平台」+ L5「双入口统一协同触达与角色视图」**，严格保持 **用友 YS 产品零二开** 与 **企业密级数据 100% 不出内网**。

---

## 1. 五层全景定位与系统边界（先分清“谁归谁做”）

在动工前，先明确 NocoBase 统一平台与现有外部底座的职责边界，**不重复造轮子，也不越界修改外部核心系统**：

| 架构层级        | 外部系统 / 基础设施（NocoBase 对接，不重写）                                                                    | NocoBase 统一平台自身负责（源码建设）                                                                             |
| :-------------- | :-------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------------------------------------------------------- |
| **L5 用户入口** | **企业协同 IM（企业微信 / 钉钉 / 飞书）** 统一工作台入口、扫码/免登直达                                         | **企业统一门户 Web & 五大角色工作台**（领导层、工程研发、采购部、项目交付、营销/商务部）                          |
| **L4 平台应用** | **用友 YonSuite (YS)** 原生应用（标准进销存/业财一体/并表，**严守产品零二开**）                                 | **AI 统一业务平台（1+N 工程固化）**：经营驾驶舱、跨系统自动流、数据质检工具、交付与扩展流、销售/采购/工程扩展业务 |
| **L3 AI 赋能**  | **个人 AI 域**（WorkBuddy/豆包/DeepSeek 等，走连接器，严禁密级数据）                                            | **企业 AI 域**（四大数字员工：销/采/工/交付 + 人审防环链）、**奇点 FDE 演进中枢**（痛点申报→Demo→技能反哺→固化）  |
| **L2 数据计算** | **PG16 15 分钟只读镜像**（YS 唯一账套源）、**NAS 七大目录**、**WeKnora 密级知识引擎**、**Ollama 本地 GPU 推理** | 业务扩展表、指标快照表、只读连接器/MCP 网关适配、写回审批防环链中转表                                             |
| **L1 基础设施** | 2×A4000 + 1×A6000 算力、87TB NAS、**企业协同 IM 组织与身份源**、防泄密 VPN + Web DNAT                           | 通过 Better Auth `genericOAuth` 对接企业 IM 免密登录、调用全量审计日志（`@nocobase/audit`）、执行数据红黄绿分级   |

---

## 2. NocoBase 模块分域与目录结构

业务模块按能力域直接组织在根工程（`client/`、`server/`、`database/`），仅在需要跨应用复用或独立封装时才拆到 `packages/*`：

```text
client/
  pages/
    portal/           # L5：企业统一门户与 5 类角色工作台入口
    cockpit/          # L4：经营驾驶舱（董事长全景 + 团队领导分角色驾驶舱）
    flow/             # L4：跨系统自动流、异常催办、写回 YS 人审防环链工作台
    dq/               # L4：数据质检工具（单据一致性自动体检、异常闭环整改）
    sales/            # L4 扩展：营销与商务（自动报价单、RCM 销售辅助、子公司台账）
    procurement/      # L4 扩展：采购（BOM 自动算量、集中议价、比单）
    engineering/      # L4 扩展：工程研发与交付（方案/BOM、归档清单、电子签、无合同营业闭环）
    digital-human/    # L3/L4：四大数字员工编排（销/采/工/交付）与奇点 FDE 痛点/Demo 闭环
server/
  routes/<domain>/    # Hono API（auth.required + 显式鉴权 + apiValidator + describeRoute）
  providers/<domain>/ # 业务逻辑、ERP PG16 只读访问、WeKnora/Ollama 适配
database/
  main/migrations/    # 数据库迁移（已合并后不可修改历史迁移）
  main/seeds/         # 权限集、初始化配置种子
docs/
  architecture.md     # 本全景架构蓝图（每完成一个模块同步更新）
  specs/              # 所有功能必须先出 Spec 并过审再编码
```

---

## 3. 数据库表前缀约定（严格隔离）

所有自定义集合与物理表名必须使用所属能力域前缀，**禁止占用 NocoBase 系统保留前缀**：

| 所属层级 / 能力域     | 表前缀              | 典型表名示例                                                              | 核心职责                                                        |
| :-------------------- | :------------------ | :------------------------------------------------------------------------ | :-------------------------------------------------------------- |
| **核心主数据 / 门户** | `core_` / `portal_` | `core_departments`、`core_projects`、`portal_cards`                       | 跨模块主数据、L5 工作台卡片与快捷入口                           |
| **L4 经营驾驶舱**     | `cockpit_`          | `cockpit_metric_snapshots`、`cockpit_erp_sync_logs`                       | 董事长现金流/毛利快照、各团队领导 KPI 汇总                      |
| **L4 跨系统自动流**   | `flow_`             | `flow_writeback_jobs`、`flow_writeback_mock_receipts`、`flow_alert_tasks` | 销/采节点制单、异常催办、**写回 YS 四段式状态机与本地模拟回执** |
| **L4 数据质检工具**   | `dq_`               | `dq_check_rules`、`dq_check_issues`                                       | 单据一致性体检规则、异常单据整改闭环                            |
| **L4 销售 / 商务**    | `sales_`            | `sales_quotes`、`sales_subsidiary_ledgers`                                | 自动报价单、营销辅助、子公司并表扩展台账                        |
| **L4 采购扩展**       | `proc_`             | `proc_bom_calcs`、`proc_bid_comparisons`                                  | BOM 自动算量、集中议价与比单记录                                |
| **L4 工程与交付**     | `eng_`              | `eng_deliverables`、`eng_archive_checklists`                              | 方案/BOM、进度卡点、归档清单、电子签、无合同闭环                |
| **L3 四大数字员工**   | `dh_`               | `dh_agents`、`dh_task_logs`                                               | 销/采/工/交付四大数字员工运行与人审记录                         |
| **L3 奇点 FDE 中枢**  | `fde_`              | `fde_pain_points`、`fde_demo_baselines`                                   | 痛点申报（≥5人或≥10分）、14–28 天 Demo 省时基线与固化台账       |
| **L2 外部连接同步**   | `sync_`             | `sync_ys_watermarks`、`sync_weknora_refs`、`sync_im_org_logs`             | YS PG16 镜像水位、WeKnora 映射、**企业 IM 组织/离职同步流水**   |

> **系统保留前缀（业务严禁自建占用）**：`ag_*`（Agents/Runner）、`kb_*`（内置 Knowledge）、`mail_*`、`notification_*`、`schedule_*`、`authorization*`、`apiKey*`、`user*`、`account`、`session`、`verification`。

---

## 4. 公共表、外部连接与安全治理红线

### 4.1 平台公共表（严禁业务自建重复表）

- **用户与认证（以现有企业微信 / 钉钉 / 飞书为唯一主身份源，零自建 LDAP/Casdoor）**：
  - 复用公共表：`user`、`account`、`session`、`verification`、`deviceCode`、`userInvitations`、`userPreferences`、`apikey` / `apiKeyRules`
  - **接入方案**：在 `server/config/auth.ts` 与 `client/config/auth.ts` 通过 Better Auth 的 **`genericOAuth`** 插件对接企业 IM OAuth2/OIDC（直接复用 `account` 表 `providerId` + `accountId` 映射 `userId`，无需自建密码表）。
  - **身份唯一性与入离职同步**：必须以企业 IM 不可变外部 ID（如 `unionId` / `userid`）作为 `accountId`，**严禁仅按邮箱自动合并账号**；员工在企业 IM 离职禁用后，自动触发 `UserAdministrationService.disable` + `revokeSessions` 吊销会话并同步部门归属至 `core_departments`。
- **权限与数据范围（`@nocobase/app-plugin-authorization`）**：
  - `authorizationPermissionSets`（角色/权限集）、`authorizationPermissionSetAssignments`、`authorizationDefaultAccessRules`、`authorizationRestrictionRules`、`authorizationSharingRules`
  - **严格按 L5 五大角色及领导层区分数据范围**：领导层看全局；各团队领导（工程研发/采购/项目交付/营销商务）仅看本团队管辖数据，后端接口强制校验，严禁将业务权限挂载到 `authenticated:*` 或 `member`。
- **文件存储与密级知识分离**：
  - 普通业务附件复用 `@nocobase/app-plugin-file` / `@nocobase/drive`（`storage/` 或 NAS 挂载）；
  - **密级文件与知识库（红/黄级）**：历史标书、图集、隐蔽缺陷知识库由 **NAS 七大目录 + WeKnora 密级知识引擎** 承载（L2/L3），NocoBase 仅通过受控内网连接器检索，**严禁将红级密级数据发送到公网外部大模型**。

### 4.2 贯穿 L1–L5 的安全与工程治理红线（开发必查）

1. **YS 唯一账套源与零二开**：YS 结构化数据统一读取 **PG16 15 分钟只读镜像**，绝不直改 YS 库；确需写回 YS 的操作必须经 **`flow_` 写回防环链 + 审批校验 + 人工审核**。
2. **数据红黄绿分级**：每张业务表和接口需明确数据密级；**企业 AI 域（100% 限于企业内网，本地 Ollama 推理 + 企业 IM 强鉴权）与个人 AI 域（连接器仅限脱敏/非密数据）物理/逻辑隔离**。
3. **全量审计与留痕**：关键写回、审批、数据修改与 AI 连接器调用必须留存审计日志（复用 `@nocobase/audit`）。
4. **工程治理闭环**：每个需求走 `Spec 审核 → 分支开发 → pnpm check 门禁 → ≥80 分验收 → 源码留存 → FDE 省时基线复盘`。

---

## 5. 当前已完成的模块清单与演进路线

### 5.1 已就绪的平台底座与能力

| 组件 / 插件                                                              | 当前状态                                     | 对应五层角色                            |
| :----------------------------------------------------------------------- | :------------------------------------------- | :-------------------------------------- |
| 用户、认证与 API Key (`users`, `authentication`, `api-keys`)             | 已就绪（待配置 `genericOAuth` 对接企业 IM）  | L1/L5 统一认证底座                      |
| 权限中心 (`authorization`, `default-access`, `sharing`, `restriction`)   | 已就绪                                       | 全栈 RBAC 与团队数据隔离                |
| 文件、邮件、通知、定时调度 (`file`, `mail`, `notification`, `scheduler`) | 已就绪                                       | L4 消息、催办与定时快照基础             |
| Agents 与 Runner (`@nocobase/app-plugin-agents`, `nocobase-runner`)      | 已就绪（DeepSeek/Gemini/Antigravity/Claude） | L3 AI 开发与执行协同通道                |
| 内置知识库 (`@nocobase/app-plugin-knowledge`)                            | 已启用                                       | 轻量文档知识（后续与 WeKnora 分级协同） |

### 5.2 五层业务模块建设清单（当前基线）

| 能力域                                                               | 表前缀              | L5 对应核心角色          | 当前状态                                                                                       |
| :------------------------------------------------------------------- | :------------------ | :----------------------- | :--------------------------------------------------------------------------------------------- |
| 统一门户与角色入口 (`portal`)                                        | `portal_` / `core_` | 135 人全员（5 类工作台） | 骨架已就绪（8 项一级导航路由与门户快捷入口已上线）                                             |
| 经营驾驶舱 (`cockpit`)                                               | `cockpit_`          | 董事长 / 各团队领导      | 菜单骨架已就绪（`/cockpit`，业务指标大屏待建设）                                               |
| 跨系统自动流与防环链 (`flow`)                                        | `flow_`             | 全体业务 + 审批人        | 菜单骨架已就绪（`/flow/tracking`，四段式写回状态机待建设）                                     |
| 数据质检工具 (`dq` / `assets`)                                       | `dq_`               | 财务 / 商务 / 系统管理员 | 菜单骨架已就绪（`/assets/audit`，质检与审计细项待建设）                                        |
| 营销与商务扩展 (`sales`)                                             | `sales_`            | 营销部、商务部           | YS 合同镜像表一期已落地（`sync_ys_sales_contracts`），营销扩展模块待建设                       |
| 采购管理扩展 (`proc`)                                                | `proc_`             | 采购部                   | YS 采购镜像表一期已落地（`sync_ys_purchase_orders`），采购扩展模块待建设                       |
| 工程研发与项目交付 (`eng`)                                           | `eng_`              | 工程研发、项目交付       | 菜单骨架已就绪（`/eng/drawings`、`/eng/sop`，核心台账待建设）                                  |
| 四大数字员工与奇点 FDE (`digital-human`)                             | `dh_` / `fde_`      | 销/采/工/交付 + 全员申报 | FDE 研发工单与 Git 分支调度一期已落地（`fde_dev_tasks`、`/digital-human/dev-tasks`），数字员工待建设 |
| 外部底座桥接 (`sync`: YS PG16 / WeKnora / Ollama / 企业 IM 组织同步) | `sync_`             | L1–L2 连接层             | YS 同步一期已落地（水位线/日志/合同/采购/成本镜像表、`/sync` 控制台与 `sync:*` CLI 命令）    |

---

## 6. 多环境切换、YS 同步与四段式写回规范

### 6.1 物理环境与环境变量切换

- 仓库只提交无密钥模板 `.env.example`；本地 WSL 开发环境与公司生产服务器各自维护 `.env` 与 `config.yml`（均已加入 `.gitignore`）。
- 加载优先级遵循 `@nocobase/app-server` 原生规则：`process.env` ＞ `.env.local` ＞ `.env` ＞ `config.yml`。
- **本地 WSL 离线开发保障**：开发机本地部署 PostgreSQL 16（主业务库 `ironman_dev` + 本地镜像库 `ys_mirror_dev`），移动/出差离线时可独立完成全部业务与模拟写回测试。
- **公司内网开发快照同步**：开发机**禁止定时直连用友 YS OpenAPI**。在公司内网时，通过只读账号 `PROD_YS_READONLY_URL` 从生产 PG16 镜像库单向拉取近 N 天脱敏数据到本地 WSL `ys_mirror_dev`（0 次消耗 YS API 额度）。

### 6.2 用友 YS 正向增量同步（仅生产开启）

- **生产环境（`YS_SYNC_ENABLED=true`, `YS_SYNC_MODE=live`）**：每 15 分钟通过 `@nocobase/app-plugin-scheduler` 增量拉取（按 `sync_ys_watermarks` 水位线），受 `@nocobase/app-plugin-concurrency` 并发锁与 `YS_SYNC_QPS_LIMIT` 限流保护。
- **开发环境（`YS_SYNC_ENABLED=false`）**：日常使用 `YS_SYNC_MODE=mock`（本地 PG 脱敏快照/测试数据）；仅在极少接口联调时切为 `manual` 手动单次触发，且代码层强限制 `NODE_ENV !== 'production'` 禁止自动高频轮询，单次最多拉取 `YS_SYNC_MAX_PAGES` 页。

### 6.3 反向写回用友 YS 的「四段式闭环」

所有需反向写回 YS 的单据/操作统一收口至 `flow_writeback_jobs` 状态机，开发与生产走完全相同的界面、审批、二次确认与幂等校验：

1. **阶段 1 · 本地先落 PG（`draft` → `pending_review`）**：写回意图先存本地 PG（携带全局幂等键 `idempotencyKey`、目标接口、载荷快照与变更前后对比）。
2. **阶段 2 · 人员审核（`pending_review` → `approved` / `rejected`）**：审核人核对后批准或驳回（记录 `reviewerId` 与意见，禁止提交人自己审自己）。
3. **阶段 3 · 写回前二次确认（`approved` → `confirmed`）**：审核通过后不直接外发，操作人须在待提交界面核对最终单据明细与关键金额/数量并二次确认（接入 `useSubmission` 防重与并发锁）。
4. **阶段 4 · 正式提交与防环链（`confirmed` → `submitting` → `synced` / `failed`）**：
   - `YS_WRITEBACK_MODE=mock`（开发环境）：走 `MockWritebackAdapter`，不发外网请求，写入 `flow_writeback_mock_receipts` 并按 `YS_MOCK_OUTCOME`（`success` / `validation_error` / `timeout`）全真验证成功与失败重试。
   - `YS_WRITEBACK_MODE=live`（生产环境）：调用用友 YS API，保存真实 `ysDocId` 与 `@nocobase/audit` 全量审计日志；后续正向 15 分钟同步命中 `idempotencyKey` / `ysDocId` 时自动识别为本系统写回，仅更新对账状态、绝不循环触发新流程。
