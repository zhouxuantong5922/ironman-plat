"""DMS custom coding rules JSONB column on dms_governance_settings.

Revision ID: f6a7b8c9d0e2
Revises: e5f6a7b8c9d1
Create Date: 2026-12-31 12:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "f6a7b8c9d0e2"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE dms_governance_settings
        ADD COLUMN IF NOT EXISTS coding_rules JSONB NOT NULL DEFAULT '{}'::jsonb
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE dms_governance_settings
        DROP COLUMN IF EXISTS coding_rules
        """
    )
