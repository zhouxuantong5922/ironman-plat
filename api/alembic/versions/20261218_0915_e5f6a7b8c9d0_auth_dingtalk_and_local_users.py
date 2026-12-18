"""auth_dingtalk_and_local_users

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18 09:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sys_departments",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("dingtalk_dept_id", sa.BigInteger(), nullable=False),
        sa.Column("parent_id", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("dept_path", sa.String(length=512), server_default=sa.text("''"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["sys_departments.id"],
            name="fk_sys_departments_parent_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sys_departments"),
        sa.UniqueConstraint("dingtalk_dept_id", name="uq_sys_departments_dt_dept_id"),
    )
    op.create_index("ix_sys_departments_parent_id", "sys_departments", ["parent_id"])
    op.create_index("ix_sys_departments_is_active", "sys_departments", ["is_active"])

    op.create_table(
        "sys_users",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column(
            "auth_type",
            sa.String(length=16),
            server_default=sa.text("'dingtalk'"),
            nullable=False,
        ),
        sa.Column("username", sa.String(length=64), nullable=True),
        sa.Column("password_hash", sa.String(length=256), nullable=True),
        sa.Column("union_id", sa.String(length=128), nullable=True),
        sa.Column("dingtalk_userid", sa.String(length=128), nullable=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("job_number", sa.String(length=64), nullable=True),
        sa.Column("mobile", sa.String(length=32), nullable=True),
        sa.Column("primary_dept_id", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=False), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=False), nullable=True),
        sa.CheckConstraint("auth_type IN ('dingtalk', 'local')", name="ck_sys_users_auth_type"),
        sa.CheckConstraint(
            "(auth_type = 'local' AND username IS NOT NULL AND password_hash IS NOT NULL) "
            "OR (auth_type = 'dingtalk' AND union_id IS NOT NULL)",
            name="ck_sys_users_auth_type_fields",
        ),
        sa.ForeignKeyConstraint(
            ["primary_dept_id"],
            ["sys_departments.id"],
            name="fk_sys_users_primary_dept_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sys_users"),
        sa.UniqueConstraint("username", name="uq_sys_users_username"),
        sa.UniqueConstraint("union_id", name="uq_sys_users_union_id"),
        sa.UniqueConstraint("dingtalk_userid", name="uq_sys_users_dingtalk_userid"),
    )
    op.create_index("ix_sys_users_auth_type_active", "sys_users", ["auth_type", "is_active"])
    op.create_index("ix_sys_users_primary_dept_id", "sys_users", ["primary_dept_id"])

    op.create_table(
        "sys_user_roles",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("role_code", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["sys_users.id"],
            name="fk_sys_user_roles_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sys_user_roles"),
        sa.UniqueConstraint("user_id", "role_code", name="uq_sys_user_roles_user_role"),
    )
    op.create_index("ix_sys_user_roles_role_code", "sys_user_roles", ["role_code"])


def downgrade() -> None:
    op.drop_index("ix_sys_user_roles_role_code", table_name="sys_user_roles")
    op.drop_table("sys_user_roles")

    op.drop_index("ix_sys_users_primary_dept_id", table_name="sys_users")
    op.drop_index("ix_sys_users_auth_type_active", table_name="sys_users")
    op.drop_table("sys_users")

    op.drop_index("ix_sys_departments_is_active", table_name="sys_departments")
    op.drop_index("ix_sys_departments_parent_id", table_name="sys_departments")
    op.drop_table("sys_departments")
