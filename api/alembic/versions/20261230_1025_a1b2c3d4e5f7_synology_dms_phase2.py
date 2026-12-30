"""Phase 2: Synology DMS document control tables (documents, versions, change requests, share links, audits)

Revision ID: a1b2c3d4e5f7
Revises: f8a9b0c1d2e3
Create Date: 2026-12-30 10:25:00
"""

from __future__ import annotations

from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: str | None = "f8a9b0c1d2e3"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_documents (
            id                  VARCHAR(64) PRIMARY KEY,
            doc_code            VARCHAR(128) NOT NULL UNIQUE,
            title               VARCHAR(255) NOT NULL,
            root_zone           VARCHAR(64) NOT NULL,
            dept_name           VARCHAR(128),
            business_line       VARCHAR(64),
            project_code        VARCHAR(64),
            project_name        VARCHAR(128),
            project_subdir      VARCHAR(64),
            current_version     VARCHAR(32) NOT NULL DEFAULT 'V1.0',
            status              VARCHAR(24) NOT NULL DEFAULT 'active',
            security_level      VARCHAR(24) NOT NULL DEFAULT 'internal',
            file_name           VARCHAR(255) NOT NULL,
            file_ext            VARCHAR(32) NOT NULL DEFAULT '',
            file_size           BIGINT NOT NULL DEFAULT 0,
            mime_type           VARCHAR(128),
            sha256              VARCHAR(64),
            nas_path            TEXT NOT NULL,
            local_storage_path  TEXT,
            smb_source_hint     TEXT,
            owner_user_id       VARCHAR(64),
            owner_name          VARCHAR(128),
            controller_user_id  VARCHAR(64),
            controller_name     VARCHAR(128),
            effective_at        TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            obsoleted_at        TIMESTAMP WITHOUT TIME ZONE,
            obsolete_reason     TEXT,
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_dms_documents_status CHECK (status IN ('active', 'obsolete')),
            CONSTRAINT ck_dms_documents_security CHECK (security_level IN ('public', 'internal', 'confidential'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_documents_zone_status ON dms_documents (root_zone, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_documents_project ON dms_documents (project_code, project_subdir)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_document_versions (
            id                  VARCHAR(64) PRIMARY KEY,
            document_id         VARCHAR(64) NOT NULL REFERENCES dms_documents(id) ON DELETE CASCADE,
            version_no          VARCHAR(32) NOT NULL,
            version_type        VARCHAR(16) NOT NULL DEFAULT 'minor',
            change_summary      TEXT,
            file_name           VARCHAR(255) NOT NULL,
            file_size           BIGINT NOT NULL DEFAULT 0,
            mime_type           VARCHAR(128),
            sha256              VARCHAR(64),
            nas_path            TEXT NOT NULL,
            local_storage_path  TEXT,
            status              VARCHAR(24) NOT NULL DEFAULT 'current',
            author_id           VARCHAR(64),
            author_name         VARCHAR(128),
            manager_id          VARCHAR(64),
            manager_name        VARCHAR(128),
            controller_id       VARCHAR(64),
            controller_name     VARCHAR(128),
            request_id          VARCHAR(64),
            published_at        TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            archived_at         TIMESTAMP WITHOUT TIME ZONE,
            CONSTRAINT ck_dms_doc_versions_status CHECK (status IN ('current', 'superseded', 'obsolete'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_doc_versions_doc ON dms_document_versions (document_id, published_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_change_requests (
            id                      VARCHAR(64) PRIMARY KEY,
            req_no                  VARCHAR(64) NOT NULL UNIQUE,
            action_type             VARCHAR(24) NOT NULL,
            document_id             VARCHAR(64),
            title                   VARCHAR(255) NOT NULL,
            root_zone               VARCHAR(64) NOT NULL,
            dept_name               VARCHAR(128),
            business_line           VARCHAR(64),
            project_code            VARCHAR(64),
            project_name            VARCHAR(128),
            project_subdir          VARCHAR(64),
            security_level          VARCHAR(24) NOT NULL DEFAULT 'internal',
            current_version         VARCHAR(32),
            proposed_version        VARCHAR(32) NOT NULL,
            version_bump            VARCHAR(16) NOT NULL DEFAULT 'minor',
            change_reason           TEXT NOT NULL,
            original_file_name      VARCHAR(255),
            standardized_file_name  VARCHAR(255),
            file_size               BIGINT NOT NULL DEFAULT 0,
            mime_type               VARCHAR(128),
            sha256                  VARCHAR(64),
            inbox_nas_path          TEXT,
            target_nas_path         TEXT,
            local_staging_path      TEXT,
            applicant_id            VARCHAR(64) NOT NULL,
            applicant_name          VARCHAR(128) NOT NULL,
            manager_id              VARCHAR(64),
            manager_name            VARCHAR(128),
            manager_status          VARCHAR(24) NOT NULL DEFAULT 'pending',
            manager_comment         TEXT,
            manager_decided_at      TIMESTAMP WITHOUT TIME ZONE,
            controller_id           VARCHAR(64),
            controller_name         VARCHAR(128),
            controller_status       VARCHAR(24) NOT NULL DEFAULT 'pending',
            controller_comment      TEXT,
            checklist_json          JSONB NOT NULL DEFAULT '{}'::jsonb,
            controller_decided_at   TIMESTAMP WITHOUT TIME ZONE,
            dingtalk_notify_log     JSONB NOT NULL DEFAULT '[]'::jsonb,
            status                  VARCHAR(32) NOT NULL DEFAULT 'pending_manager',
            execution_summary       TEXT,
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT ck_dms_requests_action CHECK (action_type IN ('publish', 'upgrade', 'obsolete')),
            CONSTRAINT ck_dms_requests_status CHECK (status IN ('pending_manager', 'pending_controller', 'executed', 'rejected'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_requests_status ON dms_change_requests (status, created_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_share_links (
            id                  VARCHAR(64) PRIMARY KEY,
            document_id         VARCHAR(64) NOT NULL REFERENCES dms_documents(id) ON DELETE CASCADE,
            version_no          VARCHAR(32) NOT NULL,
            recipient_org       VARCHAR(128) NOT NULL,
            share_url           TEXT NOT NULL,
            share_password      VARCHAR(64) NOT NULL,
            expires_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL,
            remark              TEXT,
            created_by          VARCHAR(64),
            created_by_name     VARCHAR(128),
            revoked_at          TIMESTAMP WITHOUT TIME ZONE,
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_share_links_doc ON dms_share_links (document_id, created_at DESC)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS dms_audit_logs (
            id                  VARCHAR(64) PRIMARY KEY,
            document_id         VARCHAR(64),
            request_id          VARCHAR(64),
            actor_id            VARCHAR(64),
            actor_name          VARCHAR(128),
            action              VARCHAR(32) NOT NULL,
            summary             TEXT,
            detail_json         JSONB NOT NULL DEFAULT '{}'::jsonb,
            client_ip           VARCHAR(64),
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dms_audit_logs_created ON dms_audit_logs (created_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS dms_audit_logs")
    op.execute("DROP TABLE IF EXISTS dms_share_links")
    op.execute("DROP TABLE IF EXISTS dms_change_requests")
    op.execute("DROP TABLE IF EXISTS dms_document_versions")
    op.execute("DROP TABLE IF EXISTS dms_documents")
