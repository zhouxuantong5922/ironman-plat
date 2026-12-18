import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _default_test_auth_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    """保证业务模块单测不受本地 .env 中 AUTH_DEV_BYPASS=false 影响；鉴权专项单测在用例内显式覆盖。"""
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
