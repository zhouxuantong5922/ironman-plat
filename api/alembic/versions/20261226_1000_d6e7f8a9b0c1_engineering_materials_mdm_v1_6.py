"""engineering materials mdm v1.6: catalog, governance, phase2 requests, phase3 cad batch

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-12-26 10:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "d6e7f8a9b0c1"
down_revision: str | None = "c5d6e7f8a9b0"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_material_catalog (
            material_code          VARCHAR(128) PRIMARY KEY,
            material_name          VARCHAR(512) NOT NULL DEFAULT '',
            model                  VARCHAR(512) NOT NULL DEFAULT '',
            spec                   VARCHAR(512) NOT NULL DEFAULT '',
            params_text            TEXT NOT NULL DEFAULT '',
            brand                  VARCHAR(128) NOT NULL DEFAULT '',
            unit                   VARCHAR(64) NOT NULL DEFAULT '',
            cert_text              VARCHAR(256) NOT NULL DEFAULT '',
            std_text               VARCHAR(256) NOT NULL DEFAULT '',
            manage_class_code      VARCHAR(64) NOT NULL DEFAULT '',
            manage_class_name      VARCHAR(256) NOT NULL DEFAULT '',
            is_enabled             BOOLEAN NOT NULL DEFAULT true,
            creator                VARCHAR(128) NOT NULL DEFAULT '',
            ys_updated_at          TIMESTAMP WITHOUT TIME ZONE,

            l1_code                VARCHAR(16) NOT NULL DEFAULT '',
            l2_code                VARCHAR(16) NOT NULL DEFAULT '',
            seq_no                 INTEGER,
            code_pattern           VARCHAR(32) NOT NULL DEFAULT 'other',

            normalized_search_text TEXT NOT NULL DEFAULT '',
            model_tokens           JSONB NOT NULL DEFAULT '[]'::jsonb,
            canonical_fingerprint  VARCHAR(64) NOT NULL DEFAULT '',

            role_type              VARCHAR(32) NOT NULL DEFAULT 'unused',
            bom_parent_count       INTEGER NOT NULL DEFAULT 0,
            bom_used_count         INTEGER NOT NULL DEFAULT 0,
            current_stock_qty      NUMERIC(18, 4) NOT NULL DEFAULT 0,
            health_flags           JSONB NOT NULL DEFAULT '[]'::jsonb,

            refreshed_at           TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (now() AT TIME ZONE 'UTC')
        );
        """
    )

    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_cat_l1_l2
            ON eng_material_catalog (l1_code, l2_code, seq_no);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_cat_fingerprint
            ON eng_material_catalog (canonical_fingerprint);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_cat_role_enabled
            ON eng_material_catalog (role_type, is_enabled);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_cat_search_trgm
            ON eng_material_catalog USING gin (normalized_search_text gin_trgm_ops);
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_cat_tokens_gin
            ON eng_material_catalog USING gin (model_tokens);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_material_governance (
            material_code     VARCHAR(128) PRIMARY KEY,
            sub_category_l3   VARCHAR(128) NOT NULL DEFAULT '',
            custom_tags       JSONB NOT NULL DEFAULT '[]'::jsonb,
            disable_reason    VARCHAR(32) NOT NULL DEFAULT '',
            replacement_code  VARCHAR(128) NOT NULL DEFAULT '',
            governance_note   TEXT NOT NULL DEFAULT '',
            updated_by        VARCHAR(128) NOT NULL DEFAULT '',
            updated_at        TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
            CONSTRAINT ck_eng_mat_gov_disable_reason CHECK (
                disable_reason IN (
                    '', 'duplicate_obsolete', 'discontinued_replaced',
                    'test_mistake', 'dormant'
                )
            )
        );
        """
    )

    # Phase 2 预留：新建/复启查重申请与同步核销表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_material_requests (
            id                   VARCHAR(64) PRIMARY KEY,
            request_type         VARCHAR(32) NOT NULL,
            status               VARCHAR(32) NOT NULL DEFAULT 'pending',
            l2_code              VARCHAR(16) NOT NULL DEFAULT '',
            material_name        VARCHAR(512) NOT NULL DEFAULT '',
            model                VARCHAR(512) NOT NULL DEFAULT '',
            spec                 VARCHAR(512) NOT NULL DEFAULT '',
            brand                VARCHAR(128) NOT NULL DEFAULT '',
            unit                 VARCHAR(64) NOT NULL DEFAULT '',
            target_material_code VARCHAR(128) NOT NULL DEFAULT '',
            suggested_code       VARCHAR(128) NOT NULL DEFAULT '',
            dedup_snapshot       JSONB NOT NULL DEFAULT '{}'::jsonb,
            justification        TEXT NOT NULL DEFAULT '',
            requester_id         VARCHAR(128) NOT NULL DEFAULT '',
            reviewer_id          VARCHAR(128) NOT NULL DEFAULT '',
            review_note          TEXT NOT NULL DEFAULT '',
            created_at           TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
            reviewed_at          TIMESTAMP WITHOUT TIME ZONE,
            synced_verified_at   TIMESTAMP WITHOUT TIME ZONE,
            CONSTRAINT ck_eng_mat_req_type CHECK (request_type IN ('new_code', 'reactivate')),
            CONSTRAINT ck_eng_mat_req_status CHECK (
                status IN ('pending', 'approved_wait_erp', 'synced_active', 'rejected')
            )
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_mat_req_status_created
            ON eng_material_requests (status, created_at DESC);
        """
    )

    # Phase 3 预留：CAD / 项目 BOM 批量自动配码任务表
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_material_cad_batch_jobs (
            id                     VARCHAR(64) PRIMARY KEY,
            source_name            VARCHAR(256) NOT NULL DEFAULT '',
            project_code           VARCHAR(128) NOT NULL DEFAULT '',
            total_rows             INTEGER NOT NULL DEFAULT 0,
            matched_active_count   INTEGER NOT NULL DEFAULT 0,
            matched_replaced_count INTEGER NOT NULL DEFAULT 0,
            suspected_dup_count    INTEGER NOT NULL DEFAULT 0,
            need_new_count         INTEGER NOT NULL DEFAULT 0,
            result_payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_by             VARCHAR(128) NOT NULL DEFAULT '',
            created_at             TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT (now() AT TIME ZONE 'UTC')
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS eng_material_cad_batch_jobs;")
    op.execute("DROP TABLE IF EXISTS eng_material_requests;")
    op.execute("DROP TABLE IF EXISTS eng_material_governance;")
    op.execute("DROP TABLE IF EXISTS eng_material_catalog;")
