"""sync_control_enhancements

Revision ID: c3a9f1b2d4e5
Revises: 8f3c2a1b9d4e
Create Date: 2026-12-17 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3a9f1b2d4e5"
down_revision: str | Sequence[str] | None = "8f3c2a1b9d4e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sync_ys_rate_limit",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("next_allowed_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=False), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_sync_ys_rate_limit"),
    )
    op.execute(
        """
        INSERT INTO sync_ys_rate_limit (id, next_allowed_at, updated_at)
        VALUES (
            'global',
            (clock_timestamp() AT TIME ZONE 'UTC'),
            (clock_timestamp() AT TIME ZONE 'UTC')
        )
        ON CONFLICT (id) DO NOTHING
        """
    )

    watermark_columns = (
        ("sync_started_at", sa.DateTime(timezone=False)),
        ("sync_phase", sa.String(length=32)),
        ("progress_pages", sa.Integer()),
        ("progress_total_pages", sa.Integer()),
        ("progress_rows", sa.Integer()),
        ("eta_seconds", sa.Integer()),
    )
    for col_name, col_type in watermark_columns:
        op.add_column("sync_ys_watermarks", sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    for col_name, _ in (
        ("sync_started_at", None),
        ("sync_phase", None),
        ("progress_pages", None),
        ("progress_total_pages", None),
        ("progress_rows", None),
        ("eta_seconds", None),
    ):
        op.drop_column("sync_ys_watermarks", col_name)
    op.drop_table("sync_ys_rate_limit")
