from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class AuthBase(DeclarativeBase):
    pass


class SysDepartment(AuthBase):
    __tablename__ = "sys_departments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dingtalk_dept_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    parent_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("sys_departments.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    dept_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)


class SysUser(AuthBase):
    __tablename__ = "sys_users"
    __table_args__ = (
        CheckConstraint("auth_type IN ('dingtalk', 'local')", name="ck_sys_users_auth_type"),
        CheckConstraint(
            "(auth_type = 'local' AND username IS NOT NULL AND password_hash IS NOT NULL) "
            "OR (auth_type = 'dingtalk' AND union_id IS NOT NULL)",
            name="ck_sys_users_auth_type_fields",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    auth_type: Mapped[str] = mapped_column(String(16), nullable=False, default="dingtalk")
    username: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    union_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    dingtalk_userid: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    job_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mobile: Mapped[str | None] = mapped_column(String(32), nullable=True)
    primary_dept_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("sys_departments.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)


class SysUserRole(AuthBase):
    __tablename__ = "sys_user_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "role_code", name="uq_sys_user_roles_user_role"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sys_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_code: Mapped[str] = mapped_column(String(32), nullable=False)
