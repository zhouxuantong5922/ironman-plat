"""mrp_audit_tables

Revision ID: 8f3c2a1b9d4e
Revises: ceafa8ed829c
Create Date: 2026-12-17 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "8f3c2a1b9d4e"
down_revision: str | Sequence[str] | None = "ceafa8ed829c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mrp_audit_runs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("run_no", sa.String(length=64), nullable=False),
        sa.Column("trigger_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_mrp_audit_runs"),
        sa.UniqueConstraint("run_no", name="uq_mrp_audit_runs_run_no"),
    )
    op.create_index("ix_mrp_audit_runs_started_at", "mrp_audit_runs", ["started_at"])
    op.create_index("ix_mrp_audit_runs_status", "mrp_audit_runs", ["status"])

    op.create_table(
        "mrp_audit_issues",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("rule_code", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("fingerprint", sa.String(length=160), nullable=False),
        sa.Column("doc_type", sa.String(length=64), nullable=False),
        sa.Column("doc_no", sa.String(length=160), nullable=True),
        sa.Column("material_code", sa.String(length=128), nullable=True),
        sa.Column("material_name", sa.String(length=255), nullable=True),
        sa.Column("project_code", sa.String(length=128), nullable=True),
        sa.Column("owner_name", sa.String(length=100), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column(
            "detail_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "ack_status",
            sa.String(length=32),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column("ack_by", sa.String(length=100), nullable=True),
        sa.Column("ack_note", sa.Text(), nullable=True),
        sa.Column("ack_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["mrp_audit_runs.id"],
            name="fk_mrp_audit_issues_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_mrp_audit_issues"),
        sa.UniqueConstraint("run_id", "fingerprint", name="uq_mrp_audit_issues_run_fingerprint"),
    )
    op.create_index("ix_mrp_audit_issues_fingerprint", "mrp_audit_issues", ["fingerprint"])
    op.create_index(
        "ix_mrp_audit_issues_rule_severity", "mrp_audit_issues", ["rule_code", "severity"]
    )
    op.create_index("ix_mrp_audit_issues_ack_status", "mrp_audit_issues", ["ack_status"])
    op.create_index("ix_mrp_audit_issues_doc_no", "mrp_audit_issues", ["doc_no"])
    op.create_index("ix_mrp_audit_issues_material_code", "mrp_audit_issues", ["material_code"])
    op.create_index("ix_mrp_audit_issues_project_code", "mrp_audit_issues", ["project_code"])

    op.create_table(
        "mrp_audit_bom_snapshots",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("parent_material_code", sa.String(length=128), nullable=False),
        sa.Column("bom_version", sa.String(length=64), nullable=True),
        sa.Column("ys_modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "components_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_latest",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("captured_run_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["captured_run_id"],
            ["mrp_audit_runs.id"],
            name="fk_mrp_audit_bom_snapshots_run_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_mrp_audit_bom_snapshots"),
    )
    op.create_index(
        "ix_mrp_audit_bom_snapshots_parent", "mrp_audit_bom_snapshots", ["parent_material_code"]
    )
    op.create_index("ix_mrp_audit_bom_snapshots_latest", "mrp_audit_bom_snapshots", ["is_latest"])
    op.create_index(
        "ix_mrp_audit_bom_snapshots_run", "mrp_audit_bom_snapshots", ["captured_run_id"]
    )

    op.create_table(
        "mrp_audit_notify_logs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("recipients", sa.Text(), nullable=True),
        sa.Column("subject", sa.String(length=500), nullable=True),
        sa.Column("issue_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["mrp_audit_runs.id"],
            name="fk_mrp_audit_notify_logs_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_mrp_audit_notify_logs"),
        sa.UniqueConstraint("run_id", "channel", name="uq_mrp_audit_notify_run_channel"),
    )
    op.create_index("ix_mrp_audit_notify_logs_status", "mrp_audit_notify_logs", ["status"])


def downgrade() -> None:
    op.drop_table("mrp_audit_notify_logs")
    op.drop_table("mrp_audit_bom_snapshots")
    op.drop_table("mrp_audit_issues")
    op.drop_table("mrp_audit_runs")
