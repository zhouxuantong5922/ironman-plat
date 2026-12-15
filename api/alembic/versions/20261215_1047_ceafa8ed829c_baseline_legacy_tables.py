"""baseline_legacy_tables

Revision ID: ceafa8ed829c
Revises:
"""

import inspect
from pathlib import Path

from sqlalchemy.util import await_only

from alembic import context, op

revision: str = "ceafa8ed829c"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

BASELINE_SQL = Path(__file__).resolve().parents[1] / "sql" / "baseline_legacy.sql"


def upgrade() -> None:
    sql_text = BASELINE_SQL.read_text(encoding="utf-8")
    if context.is_offline_mode():
        op.execute(sql_text)
        return

    raw_conn = op.get_bind().connection
    driver_conn = getattr(raw_conn, "driver_connection", None)
    is_asyncpg = driver_conn is not None and (
        inspect.iscoroutinefunction(getattr(driver_conn, "execute", None))
        or type(driver_conn).__module__.startswith("asyncpg")
    )
    if is_asyncpg:
        await_only(driver_conn.execute(sql_text))
    else:
        with raw_conn.cursor() as cur:
            cur.execute(sql_text)


def downgrade() -> None:
    raise RuntimeError("Baseline migration does not support automatic downgrade.")
