"""engineering domain tables: intakes, selection snapshots, standard rules, and rbac group mappings

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-24 11:00:00.000000
"""

from __future__ import annotations

from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_project_intakes (
            id VARCHAR(64) PRIMARY KEY,
            intake_no VARCHAR(64) NOT NULL UNIQUE,
            project_name VARCHAR(255) NOT NULL,
            sales_opp_ref VARCHAR(128) NOT NULL DEFAULT '',
            business_track VARCHAR(32) NOT NULL DEFAULT 'EPC',
            owner_group VARCHAR(64) NOT NULL DEFAULT '',
            status VARCHAR(32) NOT NULL DEFAULT 'DRAFT',
            container_size VARCHAR(32) NOT NULL DEFAULT '',
            zone_count INTEGER NOT NULL DEFAULT 1,
            zone_volume_m3 NUMERIC(12, 2) NOT NULL DEFAULT 0,
            altitude_m INTEGER NOT NULL DEFAULT 0,
            ambient_temp_range VARCHAR(64) NOT NULL DEFAULT '',
            country_region VARCHAR(64) NOT NULL DEFAULT '',
            fire_standard VARCHAR(64) NOT NULL DEFAULT '',
            cert_requirements JSONB NOT NULL DEFAULT '[]'::jsonb,
            owner_shortlist JSONB NOT NULL DEFAULT '[]'::jsonb,
            redundancy_level VARCHAR(32) NOT NULL DEFAULT '',
            comm_protocol VARCHAR(64) NOT NULL DEFAULT '',
            delivery_language VARCHAR(32) NOT NULL DEFAULT '',
            prefer_existing_stock BOOLEAN NOT NULL DEFAULT true,
            fat_sat_level VARCHAR(64) NOT NULL DEFAULT '',
            input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            missing_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
            review_note TEXT NOT NULL DEFAULT '',
            reviewed_by VARCHAR(128),
            reviewed_at TIMESTAMP WITHOUT TIME ZONE,
            created_by VARCHAR(128) NOT NULL DEFAULT '',
            created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_project_intakes_track_status
        ON eng_project_intakes (business_track, status, updated_at DESC)
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_selection_snapshots (
            id VARCHAR(64) PRIMARY KEY,
            intake_id VARCHAR(64) NOT NULL REFERENCES eng_project_intakes(id) ON DELETE CASCADE,
            snapshot_version INTEGER NOT NULL DEFAULT 1,
            is_locked BOOLEAN NOT NULL DEFAULT false,
            locked_by VARCHAR(128),
            locked_at TIMESTAMP WITHOUT TIME ZONE,
            calc_result JSONB NOT NULL DEFAULT '{}'::jsonb,
            veto_gate_results JSONB NOT NULL DEFAULT '[]'::jsonb,
            scoring_matrix JSONB NOT NULL DEFAULT '[]'::jsonb,
            top1_option JSONB,
            top2_option JSONB,
            selected_option JSONB,
            stock_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
            bom_preview JSONB NOT NULL DEFAULT '[]'::jsonb,
            itp_sop_preview JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_by VARCHAR(128) NOT NULL DEFAULT '',
            created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_selection_snapshots_intake
        ON eng_selection_snapshots (intake_id, snapshot_version DESC)
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_standard_rules (
            id VARCHAR(64) PRIMARY KEY,
            rule_type VARCHAR(32) NOT NULL,
            business_track VARCHAR(32) NOT NULL DEFAULT 'ALL',
            rule_key VARCHAR(128) NOT NULL,
            title VARCHAR(255) NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_by VARCHAR(128) NOT NULL DEFAULT '',
            created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_eng_standard_rules_type_track_key UNIQUE (rule_type, business_track, rule_key)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_eng_standard_rules_type_active
        ON eng_standard_rules (rule_type, is_active)
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS eng_rbac_group_mappings (
            id VARCHAR(64) PRIMARY KEY,
            dept_keyword VARCHAR(128) NOT NULL UNIQUE,
            group_label VARCHAR(128) NOT NULL,
            default_track VARCHAR(32) NOT NULL DEFAULT 'ALL',
            menu_permissions JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_active BOOLEAN NOT NULL DEFAULT true,
            updated_by VARCHAR(128) NOT NULL DEFAULT '',
            updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS eng_rbac_group_mappings")
    op.execute("DROP TABLE IF EXISTS eng_standard_rules")
    op.execute("DROP TABLE IF EXISTS eng_selection_snapshots")
    op.execute("DROP TABLE IF EXISTS eng_project_intakes")
