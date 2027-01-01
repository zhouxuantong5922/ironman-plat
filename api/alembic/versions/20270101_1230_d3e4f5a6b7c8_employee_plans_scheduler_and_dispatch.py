"""Digital employee 1-to-N plans, scheduler switches, 3-state review and DingTalk dispatch columns.

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2027-01-01 12:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "d3e4f5a6b7c8"
down_revision: str | Sequence[str] | None = "c2d3e4f5a6b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. 新建 1 对 N 岗位独立计划表（Expand-Only 幂等）
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_employee_plans (
            id                    VARCHAR(64) PRIMARY KEY,
            employee_code         VARCHAR(32) NOT NULL
                                      REFERENCES ai_digital_employees(code)
                                      ON UPDATE CASCADE ON DELETE CASCADE,
            plan_key              VARCHAR(64) NOT NULL UNIQUE,
            plan_name             VARCHAR(128) NOT NULL,
            workflow_key          VARCHAR(64) NOT NULL,
            trigger_mode          VARCHAR(16) NOT NULL DEFAULT 'cron',
            schedule_cron         VARCHAR(64),
            timezone              VARCHAR(32) NOT NULL DEFAULT 'Asia/Shanghai',
            skip_weekends         BOOLEAN NOT NULL DEFAULT true,
            params_json           JSONB NOT NULL DEFAULT '{}'::jsonb,
            delivery_policy_json  JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_enabled            BOOLEAN NOT NULL DEFAULT true,
            last_run_at           TIMESTAMP WITHOUT TIME ZONE,
            last_run_status       VARCHAR(32),
            consecutive_failures  INTEGER NOT NULL DEFAULT 0,
            paused_reason         TEXT,
            created_at            TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at            TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_employee_plans_trigger_mode
                CHECK (trigger_mode IN ('cron', 'event', 'manual')),
            CONSTRAINT ck_ai_employee_plans_failures_nonneg
                CHECK (consecutive_failures >= 0)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_employee_plans_emp_enabled
            ON ai_employee_plans (employee_code, is_enabled)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_employee_plans_trigger_enabled
            ON ai_employee_plans (trigger_mode, is_enabled)
        """
    )

    # 幂等预置 5 个错峰早间巡检计划 + 3 个按需计划（仅在对应员工存在时插入，防止老库缺 seed 报错）
    op.execute(
        """
        INSERT INTO ai_employee_plans (
            id, employee_code, plan_key, plan_name, workflow_key,
            trigger_mode, schedule_cron, timezone, skip_weekends,
            params_json, delivery_policy_json, is_enabled
        )
        SELECT v.id, v.employee_code, v.plan_key, v.plan_name, v.workflow_key,
               v.trigger_mode, v.schedule_cron, v.timezone, v.skip_weekends,
               v.params_json::jsonb, v.delivery_policy_json::jsonb, v.is_enabled
        FROM (VALUES
            (
                'plan-mkt-ar-morning', 'DE-MKT-01', 'plan_mkt_ar_morning',
                '工作日 08:00 逾期应收分级催收草稿', 'mkt_receivables_dunning',
                'cron', '0 8 * * 1-5', 'Asia/Shanghai', true,
                '{"min_overdue_days": 1, "tier_l2_days": 30, "tier_l3_days": 90, "top_n": 10}',
                '{"require_approval": true, "channel": "dingtalk", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-pur-kitting-morning', 'DE-PUR-01', 'plan_pur_kitting_margin_morning',
                '工作日 08:15 MRP 缺料与低毛利采购预警', 'pur_kitting_margin_alert',
                'cron', '15 8 * * 1-5', 'Asia/Shanghai', true,
                '{"min_margin_pct": 15, "top_n": 20, "missing_bom_only": false}',
                '{"require_approval": true, "channel": "dingtalk", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-eng-bom-morning', 'DE-ENG-01', 'plan_eng_bom_dms_morning',
                '工作日 08:30 项目 DMS 8 项齐套与 BOM 门禁巡检', 'eng_bom_dms_patrol',
                'cron', '30 8 * * 1-5', 'Asia/Shanghai', true,
                '{"project_limit": 5, "bom_limit": 30}',
                '{"require_approval": true, "channel": "dingtalk", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-fin-brief-morning', 'DE-FIN-01', 'plan_fin_daily_brief_morning',
                '工作日 08:45 每日业财异常与同步健康晨报', 'fin_daily_brief',
                'cron', '45 8 * * 1-5', 'Asia/Shanghai', true,
                '{"bom_limit": 20, "req_limit": 10, "ar_limit": 10}',
                '{"require_approval": false, "channel": "workspace_brief", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-mfg-cert-monday', 'DE-MFG-01', 'plan_mfg_cert_dossier_monday',
                '每周一 09:00 出厂随行资料包与 3C 合规核查', 'mfg_cert_dossier_check',
                'cron', '0 9 * * 1', 'Asia/Shanghai', true,
                '{"project_limit": 15, "cert_warn_days": 60}',
                '{"require_approval": true, "channel": "dingtalk", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-eng-sel-manual', 'DE-ENG-02', 'plan_eng_selection_manual',
                '按需触发：技术方案与规范合规复核', 'generic_tool_loop',
                'manual', NULL, 'Asia/Shanghai', true,
                '{}',
                '{"require_approval": true, "channel": "workspace_only", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-eng-sop-manual', 'DE-ENG-03', 'plan_eng_sop_itp_manual',
                '按需触发：工艺 SOP 与调试 ITP 核对', 'generic_tool_loop',
                'manual', NULL, 'Asia/Shanghai', true,
                '{}',
                '{"require_approval": true, "channel": "workspace_only", "target_mode": "dept_owner"}',
                true
            ),
            (
                'plan-prj-site-manual', 'DE-PRJ-01', 'plan_prj_acceptance_manual',
                '按需触发：现场验收齐套与交付督办核查', 'generic_tool_loop',
                'manual', NULL, 'Asia/Shanghai', true,
                '{}',
                '{"require_approval": true, "channel": "workspace_only", "target_mode": "dept_owner"}',
                true
            )
        ) AS v(
            id, employee_code, plan_key, plan_name, workflow_key,
            trigger_mode, schedule_cron, timezone, skip_weekends,
            params_json, delivery_policy_json, is_enabled
        )
        WHERE EXISTS (
            SELECT 1 FROM ai_digital_employees e WHERE e.code = v.employee_code
        )
        ON CONFLICT (plan_key) DO NOTHING
        """
    )

    # 2. 幂等扩充 ai_agent_runs（计划关联 + 三态审批 + 钉钉派发状态与回执）
    op.execute(
        """
        ALTER TABLE ai_agent_runs
            ADD COLUMN IF NOT EXISTS plan_id VARCHAR(64),
            ADD COLUMN IF NOT EXISTS review_decision VARCHAR(32),
            ADD COLUMN IF NOT EXISTS review_feedback_tag VARCHAR(64),
            ADD COLUMN IF NOT EXISTS review_comment TEXT,
            ADD COLUMN IF NOT EXISTS edited_draft_payload JSONB,
            ADD COLUMN IF NOT EXISTS dispatch_status VARCHAR(32) NOT NULL DEFAULT 'not_required',
            ADD COLUMN IF NOT EXISTS dispatched_at TIMESTAMP WITHOUT TIME ZONE,
            ADD COLUMN IF NOT EXISTS dispatch_receipt JSONB NOT NULL DEFAULT '{}'::jsonb
        """
    )
    op.execute("ALTER TABLE ai_agent_runs DROP CONSTRAINT IF EXISTS ck_ai_agent_runs_status")
    op.execute(
        """
        ALTER TABLE ai_agent_runs
            ADD CONSTRAINT ck_ai_agent_runs_status
            CHECK (status IN (
                'running', 'completed', 'failed',
                'draft_pending_review', 'approved', 'approved_with_edit', 'rejected'
            ))
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_agent_runs_plan_created
            ON ai_agent_runs (plan_id, created_at DESC)
        """
    )

    # 3. 扩充 ai_routing_policies 全局后台调度与钉钉派发总开关（默认静默关闭）
    op.execute(
        """
        ALTER TABLE ai_routing_policies
            ADD COLUMN IF NOT EXISTS ai_scheduler_enabled BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS ai_dingtalk_dispatch_enabled BOOLEAN NOT NULL DEFAULT false
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE ai_routing_policies
            DROP COLUMN IF EXISTS ai_dingtalk_dispatch_enabled,
            DROP COLUMN IF EXISTS ai_scheduler_enabled
        """
    )
    op.execute("DROP INDEX IF EXISTS idx_ai_agent_runs_plan_created")
    op.execute("ALTER TABLE ai_agent_runs DROP CONSTRAINT IF EXISTS ck_ai_agent_runs_status")
    op.execute(
        """
        UPDATE ai_agent_runs
        SET status = 'approved'
        WHERE status = 'approved_with_edit'
        """
    )
    op.execute(
        """
        ALTER TABLE ai_agent_runs
            ADD CONSTRAINT ck_ai_agent_runs_status
            CHECK (status IN (
                'running', 'completed', 'failed',
                'draft_pending_review', 'approved', 'rejected'
            ))
        """
    )
    op.execute(
        """
        ALTER TABLE ai_agent_runs
            DROP COLUMN IF EXISTS dispatch_receipt,
            DROP COLUMN IF EXISTS dispatched_at,
            DROP COLUMN IF EXISTS dispatch_status,
            DROP COLUMN IF EXISTS edited_draft_payload,
            DROP COLUMN IF EXISTS review_comment,
            DROP COLUMN IF EXISTS review_feedback_tag,
            DROP COLUMN IF EXISTS review_decision,
            DROP COLUMN IF EXISTS plan_id
        """
    )
    op.execute("DROP TABLE IF EXISTS ai_employee_plans")
