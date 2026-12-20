"""roadmap_eval_and_ai_hub

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-19 19:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8c9d0e1f2a3"
down_revision: str | Sequence[str] | None = "a7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_platform_roadmap_items (
            id VARCHAR(64) PRIMARY KEY,
            code VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(160) NOT NULL,
            layer VARCHAR(32) NOT NULL DEFAULT 'L4_APP',
            category VARCHAR(24) NOT NULL DEFAULT 'build',
            track VARCHAR(24) NOT NULL DEFAULT 'system',
            status VARCHAR(24) NOT NULL DEFAULT 'planned',
            priority VARCHAR(8) NOT NULL DEFAULT 'P1',
            maturity_score INTEGER NOT NULL DEFAULT 0,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            can_parallel BOOLEAN NOT NULL DEFAULT FALSE,
            depends_on_json TEXT NOT NULL DEFAULT '[]',
            owner_dept VARCHAR(80) NOT NULL DEFAULT '数字化部 / IT',
            leadership_support_need TEXT NOT NULL DEFAULT '',
            route_path VARCHAR(160),
            notes TEXT NOT NULL DEFAULT '',
            updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_ai_provider_configs (
            provider_key VARCHAR(32) PRIMARY KEY,
            display_name VARCHAR(80) NOT NULL,
            mode VARCHAR(16) NOT NULL DEFAULT 'mock',
            base_url VARCHAR(255) NOT NULL DEFAULT '',
            default_model VARCHAR(120) NOT NULL DEFAULT '',
            data_zone VARCHAR(24) NOT NULL DEFAULT 'green_public',
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            extra_json TEXT NOT NULL DEFAULT '{}',
            updated_by VARCHAR(80) NOT NULL DEFAULT 'system',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_ai_audit_logs (
            id VARCHAR(64) PRIMARY KEY,
            user_id VARCHAR(80) NOT NULL DEFAULT 'anonymous',
            user_name VARCHAR(80) NOT NULL DEFAULT '未命名用户',
            department_name VARCHAR(80) NOT NULL DEFAULT '',
            scene VARCHAR(32) NOT NULL DEFAULT 'general_chat',
            data_zone VARCHAR(24) NOT NULL DEFAULT 'green_public',
            provider_key VARCHAR(32) NOT NULL DEFAULT 'mock',
            model_name VARCHAR(120) NOT NULL DEFAULT '',
            execution_mode VARCHAR(16) NOT NULL DEFAULT 'mock',
            tools_used_json TEXT NOT NULL DEFAULT '[]',
            prompt_preview TEXT NOT NULL DEFAULT '',
            response_preview TEXT NOT NULL DEFAULT '',
            latency_ms INTEGER NOT NULL DEFAULT 0,
            status VARCHAR(24) NOT NULL DEFAULT 'ok',
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_audit_created_at
        ON sys_ai_audit_logs (created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sys_ai_audit_logs;")
    op.execute("DROP TABLE IF EXISTS sys_ai_provider_configs;")
    op.execute("DROP TABLE IF EXISTS sys_platform_roadmap_items;")
