from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core import auth as auth_core
from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine
from app.main import app


def _generate_rsa_keypair() -> tuple[Any, Any]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@dataclass
class _FakeSigningKey:
    key: Any


class _FakeJWKClient:
    def __init__(self, public_key: Any) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, _token: str) -> _FakeSigningKey:
        return _FakeSigningKey(key=self._public_key)


@pytest.mark.asyncio
async def test_auth_dev_bypass_config_me_and_logout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
    monkeypatch.setattr(settings, "OIDC_ISSUER", "https://casdoor.example.local")
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", "ironman-web")

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            cfg = await client.get("/api/auth/config")
            assert cfg.status_code == 200
            cfg_body = cfg.json()
            assert cfg_body["dev_bypass"] is True
            assert cfg_body["auth_enabled"] is False
            assert cfg_body["node_env"] == "development"
            assert cfg_body["oidc_issuer"] == "https://casdoor.example.local"
            assert cfg_body["oidc_client_id"] == "ironman-web"
            assert cfg_body["authorize_url"].startswith(
                "https://casdoor.example.local/login/oauth/authorize?"
            )

            me = await client.get("/api/auth/me")
            assert me.status_code == 200
            user = me.json()["data"]
            assert user["sub"] == "dev-admin"
            assert user["is_admin"] is True
            assert user["auth_mode"] == "dev_bypass"
            assert "admin" in user["roles"]

            logout = await client.post("/api/auth/logout")
            assert logout.status_code == 200
            assert logout.json()["logged_out"] is True
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_production_hard_lock_blocks_dev_bypass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            cfg = await client.get("/api/auth/config")
            assert cfg.status_code == 200
            assert cfg.json()["dev_bypass"] is False
            assert cfg.json()["auth_enabled"] is True

            me = await client.get("/api/auth/me")
            assert me.status_code == 401
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_oidc_jwt_verification_rbac_and_invalid_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    priv_key, pub_key = _generate_rsa_keypair()
    other_priv_key, _ = _generate_rsa_keypair()
    issuer = "https://casdoor.ironman.local"
    client_id = "ironman-client"

    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "OIDC_ISSUER", issuer)
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", client_id)
    monkeypatch.setattr(settings, "OIDC_AUDIENCE", "")
    monkeypatch.setattr(settings, "OIDC_JWKS_URL", "")
    monkeypatch.setattr(auth_core, "get_jwk_client", lambda _url: _FakeJWKClient(pub_key))

    now = datetime.now(UTC)

    admin_token = jwt.encode(
        {
            "sub": "u-admin-01",
            "displayName": "张管理员",
            "email": "admin@ironman.local",
            "owner": "ironman",
            "roles": [{"name": "admin"}, {"name": "finance"}],
            "iss": issuer,
            "aud": client_id,
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
    )

    viewer_token = jwt.encode(
        {
            "sub": "u-viewer-02",
            "name": "李员工",
            "email": "viewer@ironman.local",
            "roles": ["viewer"],
            "isAdmin": False,
            "iss": issuer,
            "aud": client_id,
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
    )

    expired_token = jwt.encode(
        {
            "sub": "u-expired",
            "iss": issuer,
            "aud": client_id,
            "exp": int((now - timedelta(minutes=5)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
    )

    wrong_sig_token = jwt.encode(
        {
            "sub": "u-forged",
            "roles": ["admin"],
            "iss": issuer,
            "aud": client_id,
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        other_priv_key,
        algorithm="RS256",
    )

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. 管理员 JWT 放行 /api/auth/me 与管理员写接口 (dryRun=true 零写库)
            me_admin = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert me_admin.status_code == 200
            admin_user = me_admin.json()["data"]
            assert admin_user["sub"] == "u-admin-01"
            assert admin_user["name"] == "张管理员"
            assert admin_user["is_admin"] is True
            assert admin_user["auth_mode"] == "oidc"

            mrp_admin = await client.post(
                "/api/mrp/cache/refresh",
                json={"dryRun": True},
                headers={"Authorization": f"Bearer {admin_token}"},
            )
            assert mrp_admin.status_code == 200

            # 2. 普通员工 JWT 放行 /api/auth/me 与只读接口，但被 require_roles("admin") 拦截返回 403
            me_viewer = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {viewer_token}"},
            )
            assert me_viewer.status_code == 200
            assert me_viewer.json()["data"]["is_admin"] is False

            readonly_resp = await client.get(
                "/api/sync/status",
                headers={"Authorization": f"Bearer {viewer_token}"},
            )
            assert readonly_resp.status_code == 200

            forbidden_sync = await client.patch(
                "/api/sync/unit-configs/sales_order",
                json={"enabled": True},
                headers={"Authorization": f"Bearer {viewer_token}"},
            )
            assert forbidden_sync.status_code == 403

            forbidden_mrp = await client.post(
                "/api/mrp/cache/refresh",
                json={"dryRun": True},
                headers={"Authorization": f"Bearer {viewer_token}"},
            )
            assert forbidden_mrp.status_code == 403

            # 3. 过期 JWT 与错误签名 JWT 返回 HTTP 401
            exp_resp = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {expired_token}"},
            )
            assert exp_resp.status_code == 401

            bad_sig_resp = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {wrong_sig_token}"},
            )
            assert bad_sig_resp.status_code == 401
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_auth_exchange_code_with_mocked_casdoor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    priv_key, pub_key = _generate_rsa_keypair()
    issuer = "https://casdoor.ironman.local"
    client_id = "ironman-client"

    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "OIDC_ISSUER", issuer)
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", client_id)
    monkeypatch.setattr(settings, "OIDC_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(settings, "OIDC_AUDIENCE", "")
    monkeypatch.setattr(settings, "OIDC_JWKS_URL", "")
    monkeypatch.setattr(auth_core, "get_jwk_client", lambda _url: _FakeJWKClient(pub_key))

    now = datetime.now(UTC)
    signed_token = jwt.encode(
        {
            "sub": "dd-user-99",
            "displayName": "王钉钉",
            "email": "wang@ironman.local",
            "roles": ["sales"],
            "iss": issuer,
            "aud": client_id,
            "exp": int((now + timedelta(hours=2)).timestamp()),
        },
        priv_key,
        algorithm="RS256",
    )

    class _MockUpstreamResponse:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {
                "access_token": signed_token,
                "token_type": "Bearer",
                "expires_in": 7200,
            }

    orig_post = httpx.AsyncClient.post

    async def _fake_post(self: httpx.AsyncClient, url: Any, *args: Any, **kwargs: Any) -> Any:
        if str(url).startswith(f"{issuer}/api/login/oauth/access_token"):
            return _MockUpstreamResponse()
        return await orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/auth/exchange",
                json={
                    "code": "mock-auth-code-123",
                    "redirect_uri": "http://localhost:5173/auth/callback",
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["access_token"] == signed_token
            assert body["token_type"] == "Bearer"
            assert body["expires_in"] == 7200
            assert body["user"]["sub"] == "dd-user-99"
            assert body["user"]["name"] == "王钉钉"
            assert body["user"]["roles"] == ["sales"]
            assert body["user"]["is_admin"] is False
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
