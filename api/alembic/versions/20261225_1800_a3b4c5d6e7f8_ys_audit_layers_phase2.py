"""ys audit layers phase2: ods_ys, dwd_ys, ads_audit base

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-25 18:00:00.000000
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision: str = "a3b4c5d6e7f8"
down_revision: str | None = "f2a3b4c5d6e7"
branch_labels: str | None = None
depends_on: str | None = None

_SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _exec_sql_file(rel_path: str) -> None:
    raw = (_SQL_DIR / Path(rel_path).name).read_text(encoding="utf-8")
    cleaned = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("--"))
    for stmt in cleaned.split(";"):
        stmt = stmt.strip()
        if stmt:
            op.execute(stmt)


def upgrade() -> None:
    _exec_sql_file("sql/ods/001_ods_ys_tables.sql")
    _exec_sql_file("sql/dwd/001_dwd_ys_views.sql")
    _exec_sql_file("sql/ads/001_ads_audit_base.sql")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS ads_audit CASCADE")
    op.execute("DROP SCHEMA IF EXISTS dwd_ys CASCADE")
    op.execute("DROP SCHEMA IF EXISTS ods_ys CASCADE")
