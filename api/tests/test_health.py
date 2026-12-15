import httpx
import pytest

from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine
from app.main import app


@pytest.mark.asyncio
async def test_health_endpoint_returns_expected_fields() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/health")
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("ok", "degraded")
    assert isinstance(body["databases"], dict)
    assert "main" in body["databases"]
    assert "ys_mirror" in body["databases"]
    assert body["node_env"] == settings.NODE_ENV
    assert body["ys_sync_enabled"] is settings.YS_SYNC_ENABLED
    assert body["ys_sync_mode"] == settings.YS_SYNC_MODE
