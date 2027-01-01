"""AI audit telemetry columns, remote compute node metrics, and global AI routing policies.

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2027-01-01 11:45:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: str | Sequence[str] | None = "b1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. 扩充 sys_ai_audit_logs 性能与成本观测字段（幂等）
    op.execute(
        """
        ALTER TABLE sys_ai_audit_logs
            ADD COLUMN IF NOT EXISTS prompt_tokens INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS completion_tokens INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS ttft_ms INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS tps NUMERIC(10, 2) NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS queue_wait_ms INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS estimated_cost_cny NUMERIC(12, 6) NOT NULL DEFAULT 0
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_audit_provider_created
            ON sys_ai_audit_logs (provider_key, created_at DESC)
        """
    )

    # 2. 新建远端算力节点遥测表（独立 GPU/算力机主动心跳上报）
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_compute_node_metrics (
            id                  VARCHAR(64) PRIMARY KEY,
            node_key            VARCHAR(64) NOT NULL,
            node_role           VARCHAR(24) NOT NULL DEFAULT 'ollama',
            host_ip             VARCHAR(64) NOT NULL DEFAULT '',
            gpu_name            VARCHAR(128) NOT NULL DEFAULT '',
            gpu_util_pct        NUMERIC(5, 2) NOT NULL DEFAULT 0,
            vram_used_mb        INTEGER NOT NULL DEFAULT 0,
            vram_total_mb       INTEGER NOT NULL DEFAULT 0,
            ram_used_gb         NUMERIC(8, 2) NOT NULL DEFAULT 0,
            ram_total_gb        NUMERIC(8, 2) NOT NULL DEFAULT 0,
            cpu_load_1m         NUMERIC(8, 2) NOT NULL DEFAULT 0,
            active_models_json  JSONB NOT NULL DEFAULT '[]'::jsonb,
            reported_at         TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_compute_node_role
                CHECK (node_role IN ('ollama', 'strata', 'vllm', 'other'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_compute_node_metrics_key_reported
            ON ai_compute_node_metrics (node_key, reported_at DESC)
        """
    )

    # 3. 新建单行全局 AI 路由策略表（页面化切换红区离线策略）
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_routing_policies (
            policy_key              VARCHAR(32) PRIMARY KEY,
            red_zone_offline_policy VARCHAR(32) NOT NULL DEFAULT 'strict_block',
            updated_by              VARCHAR(80) NOT NULL DEFAULT 'system',
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_ai_routing_red_zone_policy
                CHECK (red_zone_offline_policy IN ('strict_block', 'fallback_green_live'))
        )
        """
    )
    op.execute(
        """
        INSERT INTO ai_routing_policies (policy_key, red_zone_offline_policy, updated_by)
        VALUES ('default', 'strict_block', 'system_init')
        ON CONFLICT (policy_key) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai_routing_policies")
    op.execute("DROP TABLE IF EXISTS ai_compute_node_metrics")
    op.execute("DROP INDEX IF EXISTS idx_ai_audit_provider_created")
    op.execute(
        """
        ALTER TABLE sys_ai_audit_logs
            DROP COLUMN IF EXISTS estimated_cost_cny,
            DROP COLUMN IF EXISTS queue_wait_ms,
            DROP COLUMN IF EXISTS tps,
            DROP COLUMN IF EXISTS ttft_ms,
            DROP COLUMN IF EXISTS completion_tokens,
            DROP COLUMN IF EXISTS prompt_tokens
        """
    )
