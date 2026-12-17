"""sync governance fields and reconcile audit

Revision ID: d4e5f6a7b8c9
Revises: c3a9f1b2d4e5
Create Date: 2026-12-17 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3a9f1b2d4e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sync_ys_records",
        sa.Column(
            "sync_status",
            sa.String(length=16),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
    )
    op.add_column(
        "sync_ys_records",
        sa.Column(
            "is_frozen",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "sync_ys_records",
        sa.Column("frozen_at", sa.DateTime(timezone=False), nullable=True),
    )
    op.add_column(
        "sync_ys_records",
        sa.Column("last_reconciled_at", sa.DateTime(timezone=False), nullable=True),
    )
    op.add_column(
        "sync_ys_records",
        sa.Column("biz_key", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "sync_ys_records",
        sa.Column("anchor_key", sa.String(length=255), nullable=True),
    )
    op.create_check_constraint(
        "ck_sync_ys_records_sync_status",
        "sync_ys_records",
        "sync_status IN ('active', 'orphan', 'deleted_remote', 'duplicate')",
    )
    op.create_index(
        "ix_sync_ys_records_unit_status_frozen",
        "sync_ys_records",
        ["unit_key", "sync_status", "is_frozen"],
    )
    op.create_index(
        "ix_sync_ys_records_unit_biz_key",
        "sync_ys_records",
        ["unit_key", "biz_key"],
    )
    op.create_index(
        "ix_sync_ys_records_unit_anchor_key",
        "sync_ys_records",
        ["unit_key", "anchor_key"],
    )
    op.create_index(
        "ix_sync_ys_records_active",
        "sync_ys_records",
        ["unit_key"],
        postgresql_where=sa.text("sync_status = 'active' AND is_frozen = false"),
    )

    op.create_table(
        "sync_ys_reconcile_logs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("unit_key", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column(
            "category_counts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("affected_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("purged_rows", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "sampled_rows",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("sql_summary", sa.Text(), nullable=True),
        sa.Column("operator_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            server_default=sa.text("(now() AT TIME ZONE 'UTC')"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sync_ys_reconcile_logs"),
        sa.CheckConstraint(
            "action IN ('preview', 'soft_delete', 'purge')",
            name="ck_sync_ys_reconcile_logs_action",
        ),
    )
    op.create_index(
        "ix_sync_ys_reconcile_logs_unit_created",
        "sync_ys_reconcile_logs",
        ["unit_key", "created_at"],
    )

    op.add_column(
        "sync_ys_settings",
        sa.Column("worker_heartbeat_at", sa.DateTime(timezone=False), nullable=True),
    )

    # 清理早于最近运行时间的过期 next_run_at，避免前端长期展示陈旧调度时间
    op.execute(
        """
        UPDATE sync_ys_unit_configs
        SET next_run_at = NULL,
            updated_at = (now() AT TIME ZONE 'UTC')
        WHERE next_run_at IS NOT NULL
          AND last_run_at IS NOT NULL
          AND next_run_at < last_run_at
        """
    )


def downgrade() -> None:
    op.drop_column("sync_ys_settings", "worker_heartbeat_at")
    op.drop_index("ix_sync_ys_reconcile_logs_unit_created", table_name="sync_ys_reconcile_logs")
    op.drop_table("sync_ys_reconcile_logs")
    op.drop_index("ix_sync_ys_records_active", table_name="sync_ys_records")
    op.drop_index("ix_sync_ys_records_unit_anchor_key", table_name="sync_ys_records")
    op.drop_index("ix_sync_ys_records_unit_biz_key", table_name="sync_ys_records")
    op.drop_index("ix_sync_ys_records_unit_status_frozen", table_name="sync_ys_records")
    op.drop_constraint("ck_sync_ys_records_sync_status", "sync_ys_records", type_="check")
    op.drop_column("sync_ys_records", "anchor_key")
    op.drop_column("sync_ys_records", "biz_key")
    op.drop_column("sync_ys_records", "last_reconciled_at")
    op.drop_column("sync_ys_records", "frozen_at")
    op.drop_column("sync_ys_records", "is_frozen")
    op.drop_column("sync_ys_records", "sync_status")
