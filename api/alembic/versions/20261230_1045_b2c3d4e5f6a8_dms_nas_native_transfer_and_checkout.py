"""Phase 2.1: NAS-native zero-traffic transfer, formal-to-home draft checkouts, and to_ai workflow

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-30 10:45:00
"""

from __future__ import annotations

from alembic import op

revision: str = "b2c3d4e5f6a8"
down_revision: str | None = "a1b2c3d4e5f7"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE dms_change_requests DROP CONSTRAINT IF EXISTS ck_dms_requests_action"
    )
    op.execute(
        """
        ALTER TABLE dms_change_requests
            ADD CONSTRAINT ck_dms_requests_action
            CHECK (action_type IN ('publish', 'upgrade', 'obsolete', 'to_ai'))
        """
    )
    op.execute("ALTER TABLE dms_change_requests ADD COLUMN IF NOT EXISTS source_nas_path TEXT")
    op.execute("ALTER TABLE dms_change_requests ADD COLUMN IF NOT EXISTS checkout_id VARCHAR(64)")
    op.execute("ALTER TABLE dms_change_requests ADD COLUMN IF NOT EXISTS ai_category VARCHAR(64)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_draft_checkouts (
            id                      VARCHAR(64) PRIMARY KEY,
            document_id             VARCHAR(64) NOT NULL REFERENCES dms_documents(id) ON DELETE CASCADE,
            base_version            VARCHAR(32) NOT NULL,
            target_version          VARCHAR(32) NOT NULL,
            version_bump            VARCHAR(16) NOT NULL DEFAULT 'minor',
            user_id                 VARCHAR(64) NOT NULL,
            user_name               VARCHAR(128) NOT NULL,
            nas_username            VARCHAR(64) NOT NULL,
            source_formal_nas_path  TEXT NOT NULL,
            draft_nas_path          TEXT NOT NULL,
            draft_file_name         VARCHAR(255) NOT NULL,
            status                  VARCHAR(24) NOT NULL DEFAULT 'checked_out',
            request_id              VARCHAR(64),
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_dms_checkouts_status
                CHECK (status IN ('checked_out', 'submitted', 'cancelled'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_checkouts_user_status ON dms_draft_checkouts (user_id, status, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_checkouts_doc ON dms_draft_checkouts (document_id, status)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dms_draft_checkouts")
    op.execute("ALTER TABLE dms_change_requests DROP COLUMN IF EXISTS ai_category")
    op.execute("ALTER TABLE dms_change_requests DROP COLUMN IF EXISTS checkout_id")
    op.execute("ALTER TABLE dms_change_requests DROP COLUMN IF EXISTS source_nas_path")
    op.execute(
        "ALTER TABLE dms_change_requests DROP CONSTRAINT IF EXISTS ck_dms_requests_action"
    )
    op.execute(
        """
        ALTER TABLE dms_change_requests
            ADD CONSTRAINT ck_dms_requests_action
            CHECK (action_type IN ('publish', 'upgrade', 'obsolete'))
        """
    )
