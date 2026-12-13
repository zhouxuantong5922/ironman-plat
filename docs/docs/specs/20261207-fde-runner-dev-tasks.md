# 功能设计说明书（Spec）：平台内 Runner Git 分支研发工作台

- **功能标识 / 所属域**：`fde-runner-dev-tasks`
- **所属架构层级**：`L3 奇点 FDE 中枢` / `AI 研发协同`
- **面向 L5 角色视图**：`系统管理员 / 研发工程师`（严格权限隔离，普通业务成员不可见）
- **数据安全分级**：`红级（源码与系统架构变更仅限授权管理员与内部 Git 仓库）`
- **数据库表前缀**：`fde_`
- **Git 工作区策略**：**模式 2（`kind: 'repo'` 独立工作区拉分支）**
- **当前状态**：`开发中`

---

## 1. 目标与机制

打通 NocoBase 网页平台与本地已注册 `nocobase-runner`（`Antigravity CLI` / `Claude Code`）的源码开发闭环：

1. 在平台内创建研发工单（绑定目标菜单/模块、Spec 描述、Git 仓库地址与目标分支名）；
2. 通过 `agentsToken.subjects.register({ kind: 'devTask', ... })` 在网页点击 **「派发给 Agent 开发」**；
3. `context.assemble` 自动为 Runner 配置 `WorkspaceDir`：
   - `kind: 'repo'`、`defaultBranch: 'main'`、独立分支 `branch: task.branchName`（如 `feat/fde-<code >`）、`url` 优先读取工单仓库配置或环境变量 `DEV_TASK_REPO_URL`（默认当前仓库 `origin`）；
   - 自动在提示词上下文中注入必须遵守 `AGENTS.md` 与 `docs/architecture.md`，并在修改后执行 `pnpm typecheck` 与提交到目标分支；
4. Runner 执行完毕或提交后，可通过内置注册的 `fde:dev-task:report` CLI 命令回写变更分支、Commit 与摘要至工单卡片。

---

## 2. 数据表设计（`fde_dev_tasks`）

| 字段名                    | 类型        | 必填 | 说明                                                            |
| :------------------------ | :---------- | :--- | :-------------------------------------------------------------- |
| `id`                      | string(64)  | 是   | 主键                                                            |
| `code`                    | string(64)  | 是   | 唯一工单编号（如 `FDE-DEV-001`）                                |
| `title`                   | string(200) | 是   | 研发任务标题                                                    |
| `targetDomain`            | string(64)  | 是   | 所属能力域（如 `cockpit`、`flow`、`eng`）                       |
| `specSummary`             | text        | 是   | 需求说明书 / 改动要求                                           |
| `repoUrl`                 | string(512) | 否   | Git 仓库 URL（空则使用系统默认仓库配置）                        |
| `baseBranch`              | string(128) | 是   | 基础分支（默认 `main`）                                         |
| `branchName`              | string(128) | 是   | 目标开发分支（唯一，如 `feat/fde-dev-001`）                     |
| `status`                  | string(32)  | 是   | `draft` / `queued` / `running` / `review` / `merged` / `failed` |
| `latestRunId`             | string(64)  | 否   | 最近一次调度的 `ag_runs.id`                                     |
| `assignedAgentId`         | string(128) | 否   | 派发的目标 Agent ID                                             |
| `reportSummary`           | text        | 否   | Agent 执行后汇报的修改文件、检验结果与分支提交说明              |
| `ownerId`                 | string(64)  | 否   | 责任人 `user.id`                                                |
| `createdById`             | string(64)  | 是   | 创建人 `user.id`                                                |
| `createdAt` / `updatedAt` | datetime    | 是   | 时间戳                                                          |

---

## 3. API 路由与 CLI

- 页面路由：`/digital-human/dev-tasks`（`authz: { resource: { type: 'page', id: 'dh/devTasks' }, action: 'access' }`）
- 服务端接口（`/api/fde/devTasks`）：
  - `GET /api/fde/devTasks`：工单列表（分页/筛选，支持 `runToken` `fde:dev-task:list`）
  - `POST /api/fde/devTasks`：新建研发工单（唯一编码冲突捕获 `isUniqueConstraintViolation` -> `409 ALREADY_EXISTS`）
  - `GET /api/fde/devTasks/:id`：单条详情（含关联 Run 与上下文，支持 `runToken` `fde:dev-task:get`）
  - `POST /api/fde/devTasks/:id/dispatch`：选择已启用 Runner Agent，调用 `agents.runs.enqueue` 派发开发任务（显式 `useSubmission` 防重）
  - `POST /api/fde/devTasks/:id/report`：更新研发进度、Commit/分支汇报与状态（挂 `cliRoute('fde:dev-task:report')`，支持 `runToken`）
