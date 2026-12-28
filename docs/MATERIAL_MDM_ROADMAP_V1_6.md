# 工程技术域 · 物料主数据与编码治理 (MDM) 演进规范 (`v1.6.0`)

## 1. Phase 1（当前版本已上线）
- **归属域与菜单**：`2. 工程技术域` → `物料主数据与编码治理` (`/engineering/materials`)
- **数据源与只读原则**：严格只读本地 PG16 `sync_ys_records`（`master_material` / `mfg_bom` / `scm_current_stock`），不向 YonSuite 发起任何写操作。
- **核心表**：
  - `eng_material_catalog`：物化治理宽表（7 位码 `2+2+3` 解析、`IMX` 母件识别、`pg_trgm` 跨列检索、`model_tokens` GIN 索引、标准化指纹、BOM 引用数、现存量、体检异常标签）。
  - `eng_material_governance`：平台在线治理表（替代管理员个人 Excel 的第三级细类 `sub_category_l3`、自定义标签 `custom_tags`、停用生死簿 `disable_reason` + `replacement_code`）。

---

## 2. Phase 2 后续深化设计要求（建码/复启审批闭环）
**已预留资产**：表 `eng_material_requests`；接口 `GET/POST /api/engineering/materials/requests`、`PATCH /requests/{id}/review`、`POST /requests/{id}/verify-synced`。

后续开发需补齐以下 4 项要求：
1. **角色权限硬隔离（RBAC）**：
   - 普通研发/项目/采购人员：仅可查询、执行 4 级查重、提交 `new_code` / `reactivate` 申请。
   - 物料管理员 / 工程中心负责人 / IT 管理员：可编辑 `eng_material_governance`（L3 细类/停用替代码）、审批申请单、分配最终编码。
2. **停用料复启硬门禁**：
   - 当 `disable_reason IN ('duplicate_obsolete', 'discontinued_replaced')` 且 `replacement_code` 非空时，前端和后端接口必须强制阻断 `reactivate` 申请，提示直接使用 `replacement_code`。
3. **YonSuite 标准导入模板一键导出**：
   - 审批通过进入 `approved_wait_erp` 后，提供「导出用友物料导入 Excel」按钮（按 YonSuite 物料导入列头格式化名称、型号、规格、主计量单位、4 位 `manageClass` 编码、建议 7 位物料编码），管理员导入 ERP 后点击「同步并核销」自动调用 `master_material` 同步 + `verify-synced` 将状态扭转为 `synced_active`。
4. **并发取号防撞码**：
   - 审批分配 `suggested_code` 时，需同时检查 `eng_material_catalog` 与 `eng_material_requests (status='approved_wait_erp')` 两张表的最大值，防止两位管理员同时批出同一个流水号。

---

## 3. Phase 3 后续深化设计要求（CAD / BOM 批量配码与全链路联动）
**已预留资产**：表 `eng_material_cad_batch_jobs`；接口 `POST /api/engineering/materials/cad-bom/batch-match`、`GET /cad-bom/jobs/{job_id}`。

后续开发需补齐以下 4 项要求：
1. **对接 CAD 工作台 (`/engineering/cad`)**：
   - 解析中望 CAD 属性块或上传 BOM Excel 后，自动调用 `cad-bom/batch-match`，按 4 种状态分色展示：`BLOCK_EXISTING`（自动回填在用编码）、`DISABLED_USE_REPLACEMENT`（标橙并自动替换为新码）、`WARN_SIMILAR`（人工二选一）、`ALLOW_NEW`（勾选后一键批量生成 `eng_material_requests`）。
2. **联动 `66 临时编码` 自动转正提醒**：
   - 当某条 `66` 开头临时编码进入正式项目 BOM（`bom_used_count > 0`）超过 15 天仍未转正时，推送治理预警至工程 BOM 审校页面 (`/engineering/bom-ecn`)。
3. **同 BOM 内同名子件单位混用校验**：
   - 针对同一项目 BOM 中出现同名多码且单位不一致（如同一钢瓶组混用“套”与“个”）的场景，在 BOM 审校门禁中增加自动告警规则。
4. **选型优选件标签回流**：
   - 在 `eng_material_governance.custom_tags` 中标记 `优选件` 的物料，在「技术方案与智能选型计算 (`/engineering/selection-poc`)」五维打分中自动加权优先推荐。
