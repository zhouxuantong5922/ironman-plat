"""ys audit ads views phase3: 5 core IPO audit views

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-12-25 20:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "b4c5d6e7f8a9"
down_revision: str | Sequence[str] | None = "a3b4c5d6e7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _exec_sql_file(rel_path: str) -> None:
    raw = (_SQL_DIR / Path(rel_path).name).read_text(encoding="utf-8")
    cleaned = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("--"))
    for stmt in cleaned.split(";"):
        stmt = stmt.strip()
        if stmt:
            op.execute(stmt)


def upgrade() -> None:
    _exec_sql_file("sql/ads/002_ads_audit_views.sql")


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS ads_audit.v_fixed_asset_depreciation")
    op.execute("DROP VIEW IF EXISTS ads_audit.v_ar_ap_aging_collection")
    op.execute("DROP VIEW IF EXISTS ads_audit.v_inventory_reconciliation")
    op.execute("DROP VIEW IF EXISTS ads_audit.v_product_cost_breakdown")
    op.execute("DROP VIEW IF EXISTS ads_audit.v_project_full_lifecycle_cost")
