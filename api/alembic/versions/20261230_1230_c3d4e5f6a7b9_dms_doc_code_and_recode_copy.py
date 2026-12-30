"""DMS doc_code on change requests for explicit coding, auto-generation, and non-destructive recode copy.

Revision ID: c3d4e5f6a7b9
Revises: b2c3d4e5f6a8
Create Date: 2026-12-30 12:30:00
"""

from __future__ import annotations

from alembic import op

revision: str = "c3d4e5f6a7b9"
down_revision: str | None = "b2c3d4e5f6a8"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE dms_change_requests ADD COLUMN IF NOT EXISTS doc_code VARCHAR(128)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_requests_doc_code ON dms_change_requests (doc_code)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_dms_requests_doc_code")
    op.execute("ALTER TABLE dms_change_requests DROP COLUMN IF EXISTS doc_code")
