"""Workspace, AI digital employee runtime, PAT tokens, and FDE tool registry tables.

Revision ID: b1c2d3e4f5a6
Revises: a7b8c9d0e1f3
Create Date: 2027-01-01 10:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: str | Sequence[str] | None = "a7b8c9d0e1f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. 数字员工配置档案表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_digital_employees (
            id                  VARCHAR(64) PRIMARY KEY,
            code                VARCHAR(32) NOT NULL UNIQUE,
            name                VARCHAR(128) NOT NULL,
            department          VARCHAR(128) NOT NULL,
            report_to           VARCHAR(128) NOT NULL DEFAULT '',
            current_level       VARCHAR(8) NOT NULL DEFAULT 'L1',
            target_level        VARCHAR(8) NOT NULL DEFAULT 'L3',
            service_user_id     VARCHAR(64) REFERENCES sys_users(id) ON DELETE SET NULL,
            skill_markdown      TEXT NOT NULL DEFAULT '',
            allowed_tools       JSONB NOT NULL DEFAULT '[]'::jsonb,
            allowed_kbs         JSONB NOT NULL DEFAULT '[]'::jsonb,
            model_policy        VARCHAR(24) NOT NULL DEFAULT 'local_only',
            schedule_cron       VARCHAR(64),
            is_enabled          BOOLEAN NOT NULL DEFAULT true,
            max_steps           INTEGER NOT NULL DEFAULT 6,
            max_tokens          INTEGER NOT NULL DEFAULT 4096,
            related_route       VARCHAR(128),
            metadata_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_de_current_level CHECK (current_level IN ('L1', 'L2', 'L3', 'L4')),
            CONSTRAINT ck_ai_de_target_level CHECK (target_level IN ('L1', 'L2', 'L3', 'L4')),
            CONSTRAINT ck_ai_de_model_policy CHECK (model_policy IN ('local_only', 'masked_cloud', 'auto')),
            CONSTRAINT ck_ai_de_max_steps CHECK (max_steps >= 1 AND max_steps <= 30),
            CONSTRAINT ck_ai_de_max_tokens CHECK (max_tokens >= 256 AND max_tokens <= 128000)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_digital_employees_dept_enabled
            ON ai_digital_employees (department, is_enabled)
        """
    )

    # 2. 数字员工运行记录与草稿审批队列表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_agent_runs (
            id                      VARCHAR(64) PRIMARY KEY,
            employee_code           VARCHAR(32) NOT NULL
                                        REFERENCES ai_digital_employees(code)
                                        ON UPDATE CASCADE ON DELETE RESTRICT,
            trigger_type            VARCHAR(24) NOT NULL DEFAULT 'manual',
            triggered_by_user_id    VARCHAR(64) REFERENCES sys_users(id) ON DELETE SET NULL,
            input_payload           JSONB NOT NULL DEFAULT '{}'::jsonb,
            status                  VARCHAR(32) NOT NULL DEFAULT 'running',
            output_summary          TEXT,
            structured_output       JSONB NOT NULL DEFAULT '{}'::jsonb,
            draft_action_type       VARCHAR(64),
            draft_payload           JSONB,
            reviewed_by_user_id     VARCHAR(64) REFERENCES sys_users(id) ON DELETE SET NULL,
            reviewed_at             TIMESTAMP WITHOUT TIME ZONE,
            token_usage             JSONB NOT NULL DEFAULT '{}'::jsonb,
            error_message           TEXT,
            duration_ms             INTEGER NOT NULL DEFAULT 0,
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_agent_runs_trigger_type
                CHECK (trigger_type IN ('manual', 'schedule', 'event', 'copilot')),
            CONSTRAINT ck_ai_agent_runs_status
                CHECK (status IN ('running', 'completed', 'failed', 'draft_pending_review', 'approved', 'rejected')),
            CONSTRAINT ck_ai_agent_runs_duration_ms CHECK (duration_ms >= 0)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_agent_runs_emp_created
            ON ai_agent_runs (employee_code, created_at DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_agent_runs_status_created
            ON ai_agent_runs (status, created_at DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_agent_runs_user_created
            ON ai_agent_runs (triggered_by_user_id, created_at DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_agent_runs_pending_drafts
            ON ai_agent_runs (created_at DESC)
            WHERE status = 'draft_pending_review'
        """
    )

    # 3. 个人受控 API 令牌表（PAT，仅存 SHA-256 哈希，不存明文）
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_user_api_tokens (
            id                  VARCHAR(64) PRIMARY KEY,
            user_id             VARCHAR(64) NOT NULL REFERENCES sys_users(id) ON DELETE CASCADE,
            name                VARCHAR(128) NOT NULL,
            token_prefix        VARCHAR(16) NOT NULL,
            token_hash          VARCHAR(64) NOT NULL UNIQUE,
            scopes              JSONB NOT NULL DEFAULT '["mcp:read"]'::jsonb,
            expires_at          TIMESTAMP WITHOUT TIME ZONE,
            revoked_at          TIMESTAMP WITHOUT TIME ZONE,
            last_used_at        TIMESTAMP WITHOUT TIME ZONE,
            last_used_ip        VARCHAR(64),
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_sys_user_api_tokens_user_active
            ON sys_user_api_tokens (user_id, revoked_at, expires_at)
        """
    )

    # 4. FDE 外部单体与实验工具注册表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_tool_registry (
            id                  VARCHAR(64) PRIMARY KEY,
            tool_key            VARCHAR(64) NOT NULL UNIQUE,
            name                VARCHAR(128) NOT NULL,
            description         TEXT NOT NULL DEFAULT '',
            tool_type           VARCHAR(16) NOT NULL DEFAULT 'web',
            entry_url           TEXT,
            oidc_client_id      VARCHAR(128),
            allowed_departments JSONB NOT NULL DEFAULT '[]'::jsonb,
            config_template     JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_enabled          BOOLEAN NOT NULL DEFAULT true,
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_lab_tool_registry_type CHECK (tool_type IN ('web', 'cli'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_lab_tool_registry_enabled_type
            ON lab_tool_registry (is_enabled, tool_type)
        """
    )

    # 5. 幂等预置现有 8 名数字员工档案
    op.execute(
        """
        INSERT INTO ai_digital_employees (
            id, code, name, department, report_to,
            current_level, target_level, skill_markdown,
            allowed_tools, allowed_kbs, model_policy, schedule_cron,
            is_enabled, max_steps, max_tokens, related_route, metadata_json
        ) VALUES
        (
            'de_sales_bid', 'DE-MKT-01', '售前标书与回款专员', '营销中心', '营销中心负责人',
            'L2', 'L3',
            $$# DE-MKT-01 售前标书与回款专员
- 职责：巡检逾期应收账龄并起草温和/正式/升级三档催收跟单草稿；辅助招标技术偏离初筛。
- 红线：严禁直接对外发送消息或邮件，所有催收草稿必须置为 draft_pending_review 等待人工确认；严禁泄露采购底价。$$,
            '["query_sales_orders", "query_receivables", "get_project_federated", "search_enterprise_kb"]'::jsonb,
            '["weknora_bidding_specs", "dms_commercial_controlled"]'::jsonb,
            'local_only', '0 8 * * 1-5', true, 6, 4096, '/sales/receivables',
            $${
                "dataMaterials": [
                    "历史中标标书与技术方案库 (WeKnora)",
                    "YS 销售订单与合同明细镜像",
                    "应收账龄表与客户回款记录"
                ],
                "workflowTouchpoints": [
                    "投标前：自动初筛招标文件技术偏离项与资质红线",
                    "回款前 7 天：按账龄自动生成钉钉催收跟单草稿供业务员确认"
                ],
                "liveCapabilities": ["应收催收与跟单草稿联动", "销售回款风险看板"],
                "backlogItems": [
                    "标书技术偏离表自动比对助手",
                    "气灭/储能消防成套配置快速报价清单",
                    "钉钉应收催收一键审批发送卡"
                ],
                "relatedRouteLabel": "应收催收与跟单草稿"
            }$$::jsonb
        ),
        (
            'de_eng_bom', 'DE-ENG-01', 'BOM 审查与文控助理', '工程技术中心', '工程技术中心总监',
            'L3', 'L4',
            $$# DE-ENG-01 BOM 审查与文控助理
- 职责：每日巡检重点项目 DMS 8 项齐套缺口与工程 BOM 门禁红灯（无 BOM、错码、停用料），输出结构化巡检报告与整改提醒草稿。
- 红线：严禁暴露或导出 .DWG/.SLDPRT 工程源图下载链接；仅检索现行受控版文档。$$,
            '["query_bom_audit", "get_dms_project_completeness", "get_project_federated", "query_material_mdm", "search_enterprise_kb"]'::jsonb,
            '["dms_engineering_controlled", "weknora_fire_standards"]'::jsonb,
            'local_only', '30 8 * * 1-5', true, 8, 4096, '/engineering/bom-ecn',
            $${
                "dataMaterials": [
                    "NAS 七级受控图纸与技术规格书",
                    "YS 物料主数据与多级 BOM 清单",
                    "历史 ECN 工程变更记录与 3C 规范库"
                ],
                "workflowTouchpoints": [
                    "新 BOM 下发前：自动拦截编码缺失、规格冲突与异常用量",
                    "ECN 变更提交时：拆解受影响的在途采购单与车间在制工单"
                ],
                "liveCapabilities": ["MRP / BOM 数据校验防呆门禁", "项目 DMS 8 项齐套核验"],
                "backlogItems": [
                    "ECN 变更影响面自动评估报告",
                    "BOM 变更后 5 分钟内钉钉定向通知采购与计划",
                    "图纸水印归档与版本冲突自动检查"
                ],
                "relatedRouteLabel": "工程 BOM 审校与 ECN"
            }$$::jsonb
        ),
        (
            'de_eng_selection', 'DE-ENG-02', '技术方案与规范审查专员', '工程技术中心·虚拟规范组', '工程技术中心负责人',
            'L3', 'L4',
            $$# DE-ENG-02 技术方案与规范审查专员
- 职责：依据 GB 50370 / NFPA 2001 规范门禁与实时物料主数据，核验商机技术评审立项单缺项与选型合规性。
- 红线：严格遵守只读查询与确定性工程计算口径，不臆造国标条款编号。$$,
            '["query_material_mdm", "search_enterprise_kb", "get_dms_project_completeness"]'::jsonb,
            '["weknora_fire_standards", "dms_engineering_controlled"]'::jsonb,
            'local_only', NULL, true, 6, 4096, '/engineering/selection-poc',
            $${
                "dataMaterials": [
                    "五大类商机技术评审立项单（几何/合规/业主/物料/质量）",
                    "GB 50370 / NFPA 2001 合规门禁与五维打分权重库",
                    "PG16 用友物料档案与实时现存量只读镜像"
                ],
                "workflowTouchpoints": [
                    "立项评审前：自动拦截缺失必填参数并置为 BLOCKED_MISSING",
                    "选型计算时：执行确定性灭火剂计算 + 0/1 硬门禁 + 100 分五维打分"
                ],
                "liveCapabilities": ["商机技术立项缺项拦截", "确定性双层智能选型引擎", "L2 虚拟规范中枢"],
                "backlogItems": [
                    "历史中标方案相似度检索与参数推荐",
                    "多集装箱并柜水力计算书自动导出 PDF"
                ],
                "relatedRouteLabel": "技术方案选型与规范中枢"
            }$$::jsonb
        ),
        (
            'de_eng_sop_itp', 'DE-ENG-03', '工艺 SOP 与调试 ITP 编排助理', '工程技术中心·工艺/验证/调试组', '工程技术中心总监',
            'L2', 'L4',
            $$# DE-ENG-03 工艺 SOP 与调试 ITP 编排助理
- 职责：围绕锁定选型快照与受控图纸清单，辅助编排装配 SOP 步骤与带 W/H 见证停工点的调试 ITP 清单。
- 红线：仅引用受控文档元数据与标准条目，不修改底层工程配置。$$,
            '["get_dms_project_completeness", "query_material_mdm", "search_enterprise_kb"]'::jsonb,
            '["dms_engineering_controlled", "weknora_sop_itp"]'::jsonb,
            'local_only', NULL, true, 6, 4096, '/engineering/sop-itp',
            $${
                "dataMaterials": [
                    "人工锁定的工程选型快照与配套 BOM 明细",
                    "霍尼韦尔/西门子控制器、探测器与手报积木式 ITP 条目库",
                    "成套消防装配工艺标准 SOP 模板"
                ],
                "workflowTouchpoints": [
                    "选型锁定后：自动拼装成套装配 SOP 与带 W/H 点的调试 ITP 清单",
                    "出厂前：一键导出 FAT/SAT 检查表交付车间与现场调试组"
                ],
                "liveCapabilities": ["积木式 SOP/ITP 自动编排", "W/H 见证停工点标注与 CSV 导出"],
                "backlogItems": [
                    "现场移动端扫码打勾与照片留痕回传",
                    "调试不合格项自动回流工程错题本"
                ],
                "relatedRouteLabel": "工艺交底(SOP)与调试(ITP)"
            }$$::jsonb
        ),
        (
            'de_pur_mrp', 'DE-PUR-01', 'MRP 齐套与比价专员', '采购部', '采购部经理',
            'L3', 'L4',
            $$# DE-PUR-01 MRP 齐套与比价专员
- 职责：巡检活跃项目缺料齐套进度、呆滞风险与采购毛利偏差，识别低毛利预警订单。
- 红线：采购底价与毛利数据严禁流出本地模型（强制 local_only），严禁写回用友采购订单。$$,
            '["query_mrp_kitting", "query_purchase_margin", "query_bom_audit", "query_material_mdm", "get_project_federated"]'::jsonb,
            '["weknora_procurement_policy"]'::jsonb,
            'local_only', NULL, true, 6, 4096, '/purchase/mrp',
            $${
                "dataMaterials": [
                    "YS 采购订单与历史成交价曲线",
                    "MRP 算需结果与库存/在途明细",
                    "供应商交期履约与质检合格率记录"
                ],
                "workflowTouchpoints": [
                    "每日晨间：自动巡检重点项目缺料清单与长交期物料风险",
                    "采购下单前：对比历史最低价，识别异常涨幅与潜在呆滞料"
                ],
                "liveCapabilities": ["MRP 算需与齐套看板", "采购毛利与成本偏差监控"],
                "backlogItems": [
                    "供应商交期临近自动催办钉钉卡片",
                    "缺料件合规替代料自动推荐引擎",
                    "呆滞料跨项目优先消化建议"
                ],
                "relatedRouteLabel": "MRP 算需与齐套看板"
            }$$::jsonb
        ),
        (
            'de_mfg_qa', 'DE-MFG-01', '质量合规与资料包专员', '质量管理部', '质量管理部经理',
            'L1', 'L3',
            $$# DE-MFG-01 质量合规与资料包专员
- 职责：核查项目出厂随行受控资料（FAT/合格证/说明书/3C 证书）完备性与工程 BOM 质量异常。
- 红线：仅校验现行受控版本，屏蔽草稿与历史作废版本。$$,
            '["get_dms_project_completeness", "query_bom_audit", "search_enterprise_kb"]'::jsonb,
            '["weknora_fire_standards", "dms_quality_controlled"]'::jsonb,
            'local_only', NULL, true, 6, 4096, '/mfg/cert-dossier',
            $${
                "dataMaterials": [
                    "3C 强制认证证书与型式检验报告库",
                    "特种设备/压力容器资质效期台账",
                    "车间装配报工与出厂检验记录"
                ],
                "workflowTouchpoints": [
                    "证书到期前 60 天：自动发起续证预警并跟踪进度",
                    "设备出货前：按项目发货清单自动核对「一机一档」随行资料缺页"
                ],
                "liveCapabilities": ["基础质量与合规台账规划"],
                "backlogItems": [
                    "3C / 型检报告效期自动预警看板",
                    "项目出厂随行资料包一键校验与打包",
                    "高频质检缺陷原因自动聚类分析"
                ],
                "relatedRouteLabel": "3C 认证与出厂资料包"
            }$$::jsonb
        ),
        (
            'de_prj_site', 'DE-PRJ-01', '现场验收与交付督办员', '现场项目部', '项目交付负责人',
            'L1', 'L3',
            $$# DE-PRJ-01 现场验收与交付督办员
- 职责：按项目号跟踪物料齐套进度、现场调试交付资料（SAT/说明书）缺口与全员现场痛点提报。
- 红线：严格屏蔽采购敏感底价与毛利明细。$$,
            '["query_mrp_kitting", "get_dms_project_completeness", "get_project_federated", "search_enterprise_kb"]'::jsonb,
            '["dms_project_controlled", "weknora_sop_itp"]'::jsonb,
            'local_only', NULL, true, 6, 4096, '/project/acceptance-rectify',
            $${
                "dataMaterials": [
                    "项目里程碑与发货清单",
                    "3D 装配 SOP 与现场调试检查表",
                    "现场整改照片与签证增补单记录"
                ],
                "workflowTouchpoints": [
                    "现场施工期：将钉钉群里的现场异常拍照自动归档并派单至责任人",
                    "消防验收前：按验收条款逐项核销整改闭环，防止漏项返工"
                ],
                "liveCapabilities": ["全员痛点拍照快速提报"],
                "backlogItems": [
                    "消防验收整改拍照打卡与复验销项闭环",
                    "现场签证/增补项金额归集与结算联动",
                    "现场调试常见故障 WeKnora 问答助手"
                ],
                "relatedRouteLabel": "现场签证与验收闭环"
            }$$::jsonb
        ),
        (
            'de_fin_ops', 'DE-FIN-01', '业财对账与需求分拣员', '财务与数字化部', '财务总监 / 数字化负责人',
            'L2', 'L3',
            $$# DE-FIN-01 业财对账与需求分拣员
- 职责：每日晨间汇总用友同步健康度、跨部门业财异常闭环进展、逾期应收敞口与未读需求池，生成高管/财务晨报。
- 红线：所有财务与毛利数据强制走本地模型（local_only），严禁写入或篡改镜像表。$$,
            '["query_sales_orders", "query_receivables", "query_purchase_margin", "query_bom_audit", "query_requirements", "query_roadmap", "get_project_federated"]'::jsonb,
            '["weknora_finance_policy"]'::jsonb,
            'local_only', '45 8 * * 1-5', true, 8, 4096, '/finance/analytics',
            $${
                "dataMaterials": [
                    "核心指标唯一口径字典",
                    "应收/应付/成本毛利镜像流水",
                    "全员需求与痛点收集池 (sys_requirement_intakes)"
                ],
                "workflowTouchpoints": [
                    "月度结账前：自动巡检业财口径差异与异常单据",
                    "全员提报后：自动对新需求按部门/类型打标、归类相似痛点并推荐落地模块"
                ],
                "liveCapabilities": ["综合经营分析与业财对账", "全员需求与痛点台账"],
                "backlogItems": [
                    "全员痛点 AI 自动聚类与重复需求合并",
                    "千万级大单 90 天现金流滚动预警推送",
                    "月度数字员工投入产出 (ROI) 统计简报"
                ],
                "relatedRouteLabel": "综合经营分析与业财对账"
            }$$::jsonb
        )
        ON CONFLICT (code) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS lab_tool_registry")
    op.execute("DROP TABLE IF EXISTS sys_user_api_tokens")
    op.execute("DROP TABLE IF EXISTS ai_agent_runs")
    op.execute("DROP TABLE IF EXISTS ai_digital_employees")
