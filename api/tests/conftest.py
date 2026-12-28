from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine


@pytest.fixture(autouse=True)
def _default_test_auth_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    """保证业务模块单测不受本地 .env 中 AUTH_DEV_BYPASS=false 影响；鉴权专项单测在用例内显式覆盖。"""
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)


@pytest_asyncio.fixture(autouse=True)
async def _preserve_auth_directory_tables(request: pytest.FixtureRequest):
    """在执行 test_auth.py / test_rbac.py 前完整备份并在收尾原样还原用户与通讯录表，保护本地 admin 密码与钉钉账号不被单测清空。"""
    file_name = Path(str(request.node.fspath)).name
    if file_name not in {"test_auth.py", "test_rbac.py"}:
        yield
        return

    await main_engine.dispose()
    async with MainSessionLocal() as db:
        dept_rows = [
            dict(r)
            for r in (
                await db.execute(text("SELECT * FROM sys_departments ORDER BY id ASC"))
            )
            .mappings()
            .all()
        ]
        user_rows = [
            dict(r)
            for r in (
                await db.execute(text("SELECT * FROM sys_users ORDER BY id ASC"))
            )
            .mappings()
            .all()
        ]
        role_rows = [
            dict(r)
            for r in (
                await db.execute(text("SELECT * FROM sys_user_roles ORDER BY id ASC"))
            )
            .mappings()
            .all()
        ]
        dept_menu_rows = [
            dict(r)
            for r in (
                await db.execute(
                    text("SELECT scope_key, scope_type, scope_label, menu_ids::text AS menu_ids_json, updated_by, updated_at FROM sys_dept_menu_configs ORDER BY scope_key ASC")
                )
            )
            .mappings()
            .all()
        ]
        user_menu_rows = [
            dict(r)
            for r in (
                await db.execute(
                    text("SELECT user_id, grant_menu_ids::text AS grant_json, revoke_menu_ids::text AS revoke_json, remark, updated_by, updated_at FROM sys_user_menu_overrides ORDER BY user_id ASC")
                )
            )
            .mappings()
            .all()
        ]

    try:
        yield
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await db.execute(text("DELETE FROM sys_user_menu_overrides"))
            await db.execute(text("DELETE FROM sys_dept_menu_configs"))
            await db.execute(text("DELETE FROM sys_user_roles"))
            await db.execute(text("DELETE FROM sys_users"))
            await db.execute(text("DELETE FROM sys_departments"))

            if dept_rows:
                dept_no_parent = [{**r, "parent_id": None} for r in dept_rows]
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_departments (
                            id, dingtalk_dept_id, parent_id, name, dept_path, is_active, synced_at
                        ) VALUES (
                            :id, :dingtalk_dept_id, :parent_id, :name, :dept_path, :is_active, :synced_at
                        )
                        """
                    ),
                    dept_no_parent,
                )
                dept_with_parent = [
                    {"id": r["id"], "parent_id": r["parent_id"]}
                    for r in dept_rows
                    if r.get("parent_id") is not None
                ]
                if dept_with_parent:
                    await db.execute(
                        text("UPDATE sys_departments SET parent_id = :parent_id WHERE id = :id"),
                        dept_with_parent,
                    )

            if user_rows:
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_users (
                            id, auth_type, username, password_hash, union_id, dingtalk_userid,
                            name, job_number, mobile, primary_dept_id, title, is_active,
                            must_change_password, last_login_at, synced_at
                        ) VALUES (
                            :id, :auth_type, :username, :password_hash, :union_id, :dingtalk_userid,
                            :name, :job_number, :mobile, :primary_dept_id, :title, :is_active,
                            :must_change_password, :last_login_at, :synced_at
                        )
                        """
                    ),
                    user_rows,
                )

            if role_rows:
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_user_roles (id, user_id, role_code)
                        VALUES (:id, :user_id, :role_code)
                        """
                    ),
                    role_rows,
                )
            if dept_menu_rows:
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_dept_menu_configs (
                            scope_key, scope_type, scope_label, menu_ids, updated_by, updated_at
                        ) VALUES (
                            :scope_key, :scope_type, :scope_label, CAST(:menu_ids_json AS jsonb), :updated_by, :updated_at
                        )
                        """
                    ),
                    dept_menu_rows,
                )
            if user_menu_rows:
                await db.execute(
                    text(
                        """
                        INSERT INTO sys_user_menu_overrides (
                            user_id, grant_menu_ids, revoke_menu_ids, remark, updated_by, updated_at
                        ) VALUES (
                            :user_id, CAST(:grant_json AS jsonb), CAST(:revoke_json AS jsonb), :remark, :updated_by, :updated_at
                        )
                        """
                    ),
                    user_menu_rows,
                )
            await db.commit()


@pytest_asyncio.fixture(autouse=True)
async def _dispose_db_pools_between_tests():
    """防止跨异步单测事件循环复用 asyncpg 连接池引发 attached to a different loop。"""
    await main_engine.dispose()
    await ys_mirror_engine.dispose()
    yield
    await main_engine.dispose()
    await ys_mirror_engine.dispose()


DESTRUCTIVE_TEST_FILES = {"test_auth.py", "test_rbac.py", "test_mrp_audit.py"}


def _is_isolated_test_db() -> bool:
    db_name = (settings.DB_DATABASE or "").strip().lower()
    return db_name.endswith("_test") or db_name.startswith("test_")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """防误删护栏：未连接独立 *_test 测试库时，自动跳过全表清库类单测，保护开发库 admin 与钉钉通讯录。"""
    if _is_isolated_test_db():
        return
    skip_marker = pytest.mark.skip(
        reason="当前 DATABASE_URL 指向非 *_test 库，已跳过全表清空类测试以保护 admin 账号与钉钉通讯录",
    )
    for item in items:
        if Path(str(item.fspath)).name in DESTRUCTIVE_TEST_FILES:
            item.add_marker(skip_marker)
