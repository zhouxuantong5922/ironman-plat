"""unify 41 sync units v1.5: register 7 audit ods_ys tables into control plane

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-25 18:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "c5d6e7f8a9b0"
down_revision: str | None = "b4c5d6e7f8a9"
branch_labels: str | None = None
depends_on: str | None = None

_AUDIT_UNITS: list[tuple[str, str, str]] = [
    ("audit_gl_balance", "总账科目余额 (审计专表)", "ods_ys.gl_subject_balance"),
    ("audit_inv_posting", "存货事项过账状态 (审计专表)", "ods_ys.inv_event_posting_status"),
    ("audit_fa_card", "固定/无形资产卡片 (审计专表)", "ods_ys.fa_card"),
    ("audit_fa_depreciation", "固定资产折旧清单 (审计专表)", "ods_ys.fa_depreciation"),
    ("audit_ar_writeoff", "应收核销事务 (审计专表)", "ods_ys.ar_writeoff_event"),
    ("audit_prj_register", "项目登记单 (审计专表)", "ods_ys.prj_register"),
    ("audit_stock_snapshot", "现存量每日快照 (审计专表)", "ods_ys.inv_current_stock_daily_snapshot"),
]


def upgrade() -> None:
    for unit_key, title, ods_table in _AUDIT_UNITS:
        op.execute(
            f"""
            INSERT INTO sync_ys_unit_configs (
                id, auto_sync_enabled, interval_minutes, backfill_next_page,
                backfill_done, last_run_message, updated_at
            ) VALUES (
                '{unit_key}', true, 720, 1,
                true, '已纳入统一 41 单元控制面（物理表 {ods_table}）',
                (now() AT TIME ZONE 'UTC')
            )
            ON CONFLICT (id) DO NOTHING;
            """
        )

        op.execute(
            f"""
            INSERT INTO sync_ys_watermarks (
                id, domain, domain_title, sync_mode, cursor, last_synced_at,
                status, record_count, last_error, created_at, updated_at
            ) VALUES (
                'wm-{unit_key}', '{unit_key}', '{title}', 'live', NULL, NULL,
                'idle', 0, NULL, (now() AT TIME ZONE 'UTC'), (now() AT TIME ZONE 'UTC')
            )
            ON CONFLICT (domain) DO NOTHING;
            """
        )

        op.execute(
            f"""
            DO $$
            DECLARE
                v_cnt INTEGER := 0;
                v_ts TIMESTAMP := NULL;
            BEGIN
                IF to_regclass('{ods_table}') IS NOT NULL THEN
                    EXECUTE 'SELECT COUNT(*)::int, MAX(synced_at) FROM {ods_table}'
                    INTO v_cnt, v_ts;

                    UPDATE sync_ys_watermarks
                    SET record_count = COALESCE(v_cnt, 0),
                        last_synced_at = COALESCE(v_ts, last_synced_at),
                        status = CASE WHEN COALESCE(v_cnt, 0) > 0 THEN 'succeeded' ELSE status END,
                        updated_at = (now() AT TIME ZONE 'UTC')
                    WHERE domain = '{unit_key}';
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    keys_sql = ", ".join(f"'{u[0]}'" for u in _AUDIT_UNITS)
    op.execute(f"DELETE FROM sync_ys_watermarks WHERE domain IN ({keys_sql});")
    op.execute(f"DELETE FROM sync_ys_unit_configs WHERE id IN ({keys_sql});")
