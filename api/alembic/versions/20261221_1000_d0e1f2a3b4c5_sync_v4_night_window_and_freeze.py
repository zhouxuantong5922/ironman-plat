"""sync v4 night window, daytime/night qps limits, and configurable freeze grace days

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-21 10:00:00.000000
"""

from __future__ import annotations

from alembic import op

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sync_ys_settings
            ADD COLUMN IF NOT EXISTS freeze_grace_days INTEGER NOT NULL DEFAULT 7,
            ADD COLUMN IF NOT EXISTS daytime_qps_limit INTEGER NOT NULL DEFAULT 2,
            ADD COLUMN IF NOT EXISTS night_qps_limit INTEGER NOT NULL DEFAULT 5,
            ADD COLUMN IF NOT EXISTS night_reconcile_enabled BOOLEAN NOT NULL DEFAULT true
        """
    )
    # 若仍为旧版默认 07-22 白天快通道，则平滑切换为夜间 18:00 - 次日 08:00 加速窗口
    op.execute(
        """
        UPDATE sync_ys_settings
        SET fast_channel_start_hour = 18,
            fast_channel_end_hour = 8
        WHERE id = 'default'
          AND fast_channel_start_hour = 7
          AND fast_channel_end_hour = 22
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sync_ys_settings
            DROP COLUMN IF EXISTS night_reconcile_enabled,
            DROP COLUMN IF EXISTS night_qps_limit,
            DROP COLUMN IF EXISTS daytime_qps_limit,
            DROP COLUMN IF EXISTS freeze_grace_days
        """
    )
