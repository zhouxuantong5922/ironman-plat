"""Phase 1: public OIDC IdP hub tables + sys_users.nas_username + NAS sync logs

Revision ID: f8a9b0c1d2e3
Revises: e7f8a9b0c1d2
Create Date: 2026-12-30 10:15:00
"""

from __future__ import annotations

from alembic import op

revision: str = "f8a9b0c1d2e3"
down_revision: str | None = "e7f8a9b0c1d2"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE sys_users ADD COLUMN IF NOT EXISTS nas_username VARCHAR(64)")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_sys_users_nas_username
            ON sys_users (nas_username)
            WHERE nas_username IS NOT NULL AND nas_username <> ''
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS oidc_clients (
            id                      VARCHAR(64) PRIMARY KEY,
            client_id               VARCHAR(128) NOT NULL UNIQUE,
            client_secret_hash      VARCHAR(256) NOT NULL,
            app_name                VARCHAR(128) NOT NULL,
            app_category            VARCHAR(32) NOT NULL DEFAULT 'general',
            description             TEXT,
            redirect_uris           JSONB NOT NULL DEFAULT '[]'::jsonb,
            allowed_scopes          JSONB NOT NULL DEFAULT '["openid","profile","email","groups"]'::jsonb,
            username_claim_strategy VARCHAR(32) NOT NULL DEFAULT 'nas_username',
            email_domain            VARCHAR(128) NOT NULL DEFAULT 'ironman.local',
            require_pkce            BOOLEAN NOT NULL DEFAULT false,
            auto_consent            BOOLEAN NOT NULL DEFAULT true,
            is_enabled              BOOLEAN NOT NULL DEFAULT true,
            created_by              VARCHAR(128),
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_oidc_clients_username_strategy
                CHECK (username_claim_strategy IN ('nas_username', 'job_number', 'username', 'union_id'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_oidc_clients_enabled
            ON oidc_clients (is_enabled, app_category)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS oidc_auth_codes (
            code_hash               VARCHAR(128) PRIMARY KEY,
            client_id               VARCHAR(128) NOT NULL,
            user_id                 VARCHAR(64) NOT NULL,
            redirect_uri            TEXT NOT NULL,
            scope                   VARCHAR(256) NOT NULL DEFAULT 'openid profile email',
            nonce                   VARCHAR(256),
            code_challenge          VARCHAR(256),
            code_challenge_method   VARCHAR(16),
            expires_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL,
            used_at                 TIMESTAMP WITHOUT TIME ZONE,
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_oidc_auth_codes_expires ON oidc_auth_codes (expires_at)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS oidc_login_audits (
            id                      VARCHAR(64) PRIMARY KEY,
            client_id               VARCHAR(128) NOT NULL,
            app_name                VARCHAR(128) NOT NULL DEFAULT '',
            user_id                 VARCHAR(64),
            username_claim          VARCHAR(128),
            user_name               VARCHAR(128),
            event_type              VARCHAR(32) NOT NULL,
            client_ip               VARCHAR(64),
            detail                  TEXT,
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_oidc_login_audits_created ON oidc_login_audits (created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_oidc_login_audits_client ON oidc_login_audits (client_id, created_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_nas_sync_logs (
            id                      VARCHAR(64) PRIMARY KEY,
            sync_mode               VARCHAR(16) NOT NULL DEFAULT 'mock',
            trigger_type            VARCHAR(32) NOT NULL DEFAULT 'manual',
            status                  VARCHAR(24) NOT NULL DEFAULT 'succeeded',
            users_checked           INTEGER NOT NULL DEFAULT 0,
            users_created           INTEGER NOT NULL DEFAULT 0,
            users_updated           INTEGER NOT NULL DEFAULT 0,
            users_disabled          INTEGER NOT NULL DEFAULT 0,
            groups_synced           INTEGER NOT NULL DEFAULT 0,
            summary                 TEXT,
            details_json            JSONB NOT NULL DEFAULT '{}'::jsonb,
            operator_id             VARCHAR(128),
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_nas_sync_logs_created ON dms_nas_sync_logs (created_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dms_nas_sync_logs")
    op.execute("DROP TABLE IF EXISTS oidc_login_audits")
    op.execute("DROP TABLE IF EXISTS oidc_auth_codes")
    op.execute("DROP TABLE IF EXISTS oidc_clients")
    op.execute("DROP INDEX IF EXISTS idx_sys_users_nas_username")
    op.execute("ALTER TABLE sys_users DROP COLUMN IF EXISTS nas_username")
