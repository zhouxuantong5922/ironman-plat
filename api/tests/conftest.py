from pathlib import Path

import pytest
import pytest_asyncio

from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine


@pytest.fixture(autouse=True)
def _default_test_auth_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    """保证业务模块单测不受本地 .env 中 AUTH_DEV_BYPASS=false 影响；鉴权专项单测在用例内显式覆盖。"""
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)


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
