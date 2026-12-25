"""mirror reconcile v1.4: fix reconcile_logs action constraint and add async jobs

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-25 14:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f2a3b4c5d6e7"
down_revision: str | None = "e1f2a3b4c5d6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # 1. 扩宽 sync_ys_reconcile_logs.action 并放宽 CHECK 约束，修复夜间自动对账落库回滚
    op.alter_column(
        "sync_ys_reconcile_logs",
        "action",
        existing_type=sa.String(length=16),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
    op.execute(
        "ALTER TABLE sync_ys_reconcile_logs "
        "DROP CONSTRAINT IF EXISTS ck_sync_ys_reconcile_logs_action"
    )
    op.create_check_constraint(
        "ck_sync_ys_reconcile_logs_action",
        "sync_ys_reconcile_logs",
        "action IN ('preview', 'soft_delete', 'purge', "
        "'auto_clean_ok', 'auto_purge', 'manual_review_required', 'restore')",
    )

    # 2. 新建异步对账任务表 sync_ys_reconcile_jobs
    op.create_table(
        "sync_ys_reconcile_jobs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("unit_key", sa.String(length=64), nullable=False),
        sa.Column("job_type", sa.String(length=16), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column(
            "remote_verify",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("purge_days", sa.Integer(), nullable=True),
        sa.Column("operator_id", sa.String(length=64), nullable=True),
        sa.Column(
            "progress_pct",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("progress_stage", sa.String(length=128), nullable=True),
        sa.Column(
            "result_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            server_default=sa.text("(now() AT TIME ZONE 'UTC')"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=False), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=False), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sync_ys_reconcile_jobs"),
        sa.CheckConstraint(
            "job_type IN ('preview', 'soft', 'purge')",
            name="ck_sync_ys_reconcile_jobs_type",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')",
            name="ck_sync_ys_reconcile_jobs_status",
        ),
    )
    op.create_index(
        "ix_sync_ys_reconcile_jobs_unit_created",
        "sync_ys_reconcile_jobs",
        ["unit_key", "created_at"],
    )
    op.create_index(
        "ix_sync_ys_reconcile_jobs_status",
        "sync_ys_reconcile_jobs",
        ["status"],
    )

    # 3. 隔离池查询与清理部分索引
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_sync_ys_records_unit_status_reconciled "
        "ON sync_ys_records (unit_key, sync_status, last_reconciled_at) "
        "WHERE is_mock = false"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_sync_ys_records_unit_status_reconciled")
    op.drop_index("ix_sync_ys_reconcile_jobs_status", table_name="sync_ys_reconcile_jobs")
    op.drop_index("ix_sync_ys_reconcile_jobs_unit_created", table_name="sync_ys_reconcile_jobs")
    op.drop_table("sync_ys_reconcile_jobs")
    op.execute(
        "ALTER TABLE sync_ys_reconcile_logs "
        "DROP CONSTRAINT IF EXISTS ck_sync_ys_reconcile_logs_action"
    )
    op.create_check_constraint(
        "ck_sync_ys_reconcile_logs_action",
        "sync_ys_reconcile_logs",
        "action IN ('preview', 'soft_delete', 'purge')",
    )
    op.alter_column(
        "sync_ys_reconcile_logs",
        "action",
        existing_type=sa.String(length=32),
        type_=sa.String(length=16),
        existing_nullable=False,
    )
