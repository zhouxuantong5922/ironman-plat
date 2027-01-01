"""Digital employee declarative pipeline steps, revision step snapshots, and white-box debug sessions.

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2027-01-01 13:40:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "f5a6b7c8d9e0"
down_revision: str | Sequence[str] | None = "e4f5a6b7c8d9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. 幂等扩充 ai_employee_plans（空数组 [] 100% 回退到既有 workflow_key）
    op.execute(
        """
        ALTER TABLE ai_employee_plans
            ADD COLUMN IF NOT EXISTS steps_json JSONB NOT NULL DEFAULT '[]'::jsonb
        """
    )

    # 2. 幂等扩充 ai_employee_revisions（保存该版本对应的计划步骤快照映射）
    op.execute(
        """
        ALTER TABLE ai_employee_revisions
            ADD COLUMN IF NOT EXISTS plan_steps_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb
        """
    )

    # 3. 新建内部白盒调试会话与步骤轨迹表（与 ai_agent_runs 彻底物理隔离）
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_employee_debug_sessions (
            id                        VARCHAR(64) PRIMARY KEY,
            employee_code             VARCHAR(32) NOT NULL
                                          REFERENCES ai_digital_employees(code)
                                          ON UPDATE CASCADE ON DELETE CASCADE,
            plan_id                   VARCHAR(64),
            mode                      VARCHAR(24) NOT NULL DEFAULT 'full_debug',
            replayed_from_session_id  VARCHAR(64),
            replayed_from_step_index  INTEGER,
            input_payload             JSONB NOT NULL DEFAULT '{}'::jsonb,
            steps_config_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
            step_traces_json          JSONB NOT NULL DEFAULT '[]'::jsonb,
            final_output_json         JSONB NOT NULL DEFAULT '{}'::jsonb,
            status                    VARCHAR(24) NOT NULL DEFAULT 'completed',
            duration_ms               INTEGER NOT NULL DEFAULT 0,
            triggered_by_user_id      VARCHAR(64) REFERENCES sys_users(id) ON DELETE SET NULL,
            created_at                TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_emp_debug_mode
                CHECK (mode IN ('full_debug', 'replay_from_step', 'single_step')),
            CONSTRAINT ck_ai_emp_debug_status
                CHECK (status IN ('completed', 'failed', 'blocked_guardrail')),
            CONSTRAINT ck_ai_emp_debug_duration_nonneg
                CHECK (duration_ms >= 0)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_emp_debug_sessions_code_created
            ON ai_employee_debug_sessions (employee_code, created_at DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai_employee_debug_sessions")
    op.execute(
        """
        ALTER TABLE ai_employee_revisions
            DROP COLUMN IF EXISTS plan_steps_snapshot
        """
    )
    op.execute(
        """
        ALTER TABLE ai_employee_plans
            DROP COLUMN IF EXISTS steps_json
        """
    )
