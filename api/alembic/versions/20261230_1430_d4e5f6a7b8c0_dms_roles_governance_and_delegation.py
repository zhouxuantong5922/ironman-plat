"""DMS governance settings, delegation log, withdrawn status, and RBAC dms_controller/dms_manager support.

Revision ID: d4e5f6a7b8c0
Revises: c3d4e5f6a7b9
Create Date: 2026-12-30 14:30:00
"""

from __future__ import annotations

from alembic import op

revision: str = "d4e5f6a7b8c0"
down_revision: str | None = "c3d4e5f6a7b9"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_governance_settings (
            id                              VARCHAR(32) PRIMARY KEY,
            require_manager_for_publish     BOOLEAN NOT NULL DEFAULT false,
            require_manager_for_upgrade     BOOLEAN NOT NULL DEFAULT false,
            require_manager_for_to_ai       BOOLEAN NOT NULL DEFAULT false,
            require_manager_for_obsolete    BOOLEAN NOT NULL DEFAULT true,
            allow_self_approve              BOOLEAN NOT NULL DEFAULT true,
            updated_by                      VARCHAR(128),
            updated_at                      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        INSERT INTO dms_governance_settings (
            id,
            require_manager_for_publish,
            require_manager_for_upgrade,
            require_manager_for_to_ai,
            require_manager_for_obsolete,
            allow_self_approve,
            updated_by
        ) VALUES (
            'default', false, false, false, true, true, 'system-init'
        )
        ON CONFLICT (id) DO NOTHING
        """
    )
    op.execute(
        "ALTER TABLE dms_change_requests ADD COLUMN IF NOT EXISTS delegation_log JSONB NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        "ALTER TABLE dms_change_requests DROP CONSTRAINT IF EXISTS ck_dms_requests_status"
    )
    op.execute(
        """
        ALTER TABLE dms_change_requests
        ADD CONSTRAINT ck_dms_requests_status
        CHECK (status IN ('pending_manager', 'pending_controller', 'executed', 'rejected', 'withdrawn'))
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE dms_change_requests DROP CONSTRAINT IF EXISTS ck_dms_requests_status"
    )
    op.execute(
        """
        ALTER TABLE dms_change_requests
        ADD CONSTRAINT ck_dms_requests_status
        CHECK (status IN ('pending_manager', 'pending_controller', 'executed', 'rejected'))
        """
    )
    op.execute(
        "ALTER TABLE dms_change_requests DROP COLUMN IF EXISTS delegation_log"
    )
    op.execute("DROP TABLE IF EXISTS dms_governance_settings")
