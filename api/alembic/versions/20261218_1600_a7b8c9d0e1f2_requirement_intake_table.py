"""requirement_intake_table

Revision ID: a7b8c9d0e1f2
Revises: e5f6a7b8c9d0
Create Date: 2026-12-18 16:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sys_requirement_intakes (
            id VARCHAR(64) PRIMARY KEY,
            req_code VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(160) NOT NULL,
            category VARCHAR(48) NOT NULL,
            business_scenario TEXT NOT NULL,
            expected_outcome TEXT,
            frequency VARCHAR(32) NOT NULL DEFAULT 'weekly',
            priority VARCHAR(8) NOT NULL DEFAULT 'P2',
            submitter_id VARCHAR(64) NOT NULL,
            submitter_name VARCHAR(80) NOT NULL,
            department_name VARCHAR(120) NOT NULL,
            is_read BOOLEAN NOT NULL DEFAULT FALSE,
            read_by VARCHAR(80),
            read_at TIMESTAMP,
            status VARCHAR(24) NOT NULL DEFAULT 'submitted',
            is_completed BOOLEAN NOT NULL DEFAULT FALSE,
            refined_title VARCHAR(160),
            refined_plan TEXT,
            owner_name VARCHAR(80),
            delivery_channel VARCHAR(64),
            delivery_route VARCHAR(200),
            target_release VARCHAR(64),
            completion_note TEXT,
            completed_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC'),
            updated_at TIMESTAMP NOT NULL DEFAULT (clock_timestamp() AT TIME ZONE 'UTC')
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_dept ON sys_requirement_intakes (department_name)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_cat ON sys_requirement_intakes (category)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_req_intake_read_done "
        "ON sys_requirement_intakes (is_read, is_completed, status)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS sys_requirement_intakes")
