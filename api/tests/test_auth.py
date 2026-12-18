from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token, create_oauth_state, login_rate_limiter
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app
from app.scripts.init_admin import upsert_local_admin
from app.sync.dingtalk_sync import DEFAULT_MOCK_USERS, run_dingtalk_directory_sync

TEST_JWT_SECRET = "unit-test-strong-ironman-jwt-secret-key-2026-32bytes"


async def _cleanup_auth_tables() -> None:
    """清理测试创建的通讯录部门、用户与角色记录，确保 ironman_test 零污染。"""
    login_rate_limiter.reset()
    async with MainSessionLocal() as db:
        await db.execute(text("DELETE FROM sys_user_roles"))
        await db.execute(text("DELETE FROM sys_users"))
        await db.execute(text("DELETE FROM sys_departments"))
        await db.commit()


@pytest.mark.asyncio
async def test_auth_dev_bypass_and_production_hard_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            cfg = await client.get("/api/auth/config")
            assert cfg.status_code == 200
            cfg_body = cfg.json()
            assert cfg_body["dev_bypass"] is True
            assert cfg_body["auth_enabled"] is False
            assert cfg_body["local_login_enabled"] is True

            me = await client.get("/api/auth/me")
            assert me.status_code == 200
            me_body = me.json()
            assert me_body["id"] == "dev-admin"
            assert me_body["auth_type"] == "local"
            assert me_body["is_admin"] is True
            assert "admin" in me_body["roles"]
            assert me_body["data"]["auth_mode"] == "dev_bypass"

            logout = await client.post("/api/auth/logout")
            assert logout.status_code == 200
            assert logout.json()["logged_out"] is True

        # 生产环境硬锁：即使 AUTH_DEV_BYPASS=True 也必须强制鉴权
        monkeypatch.setattr(settings, "NODE_ENV", "production")
        monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            prod_cfg = await client.get("/api/auth/config")
            assert prod_cfg.status_code == 200
            assert prod_cfg.json()["dev_bypass"] is False
            assert prod_cfg.json()["auth_enabled"] is True

            prod_me = await client.get("/api/auth/me")
            assert prod_me.status_code == 401

        # 生产环境弱默认密钥拦截（返回 HTTP 503）
        monkeypatch.setattr(
            settings,
            "AUTH_JWT_SECRET",
            "dev-only-ironman-jwt-secret-change-in-production-32bytes",
        )
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            weak_resp = await client.get(
                "/api/auth/me",
                headers={"Authorization": "Bearer any-token"},
            )
            assert weak_resp.status_code == 503
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_local_admin_bootstrap_login_cookie_bearer_and_change_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 验证未配置任何钉钉参数时，本地管理员依然可以独立初始化、登录、访问业务接口与改密
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_ID", "")
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_SECRET", "")
    monkeypatch.setattr(settings, "DINGTALK_APP_KEY", "")
    monkeypatch.setattr(settings, "DINGTALK_APP_SECRET", "")
    monkeypatch.setattr(settings, "DINGTALK_SYNC_MODE", "live")
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)

    transport = httpx.ASGITransport(app=app)
    try:
        await _cleanup_auth_tables()

        async with MainSessionLocal() as db:
            first_init = await upsert_local_admin(
                db,
                username="root_ops",
                plain_password="InitialStrong#2026",
                display_name="系统运维管理员",
                must_change_password=True,
            )
            assert first_init["action"] == "created"

            # 再次执行验证幂等更新能力
            second_init = await upsert_local_admin(
                db,
                username="root_ops",
                plain_password="InitialStrong#2026",
                display_name="系统运维管理员",
                must_change_password=True,
            )
            assert second_init["action"] == "updated"
            assert second_init["user_id"] == first_init["user_id"]

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 未配置钉钉时，获取钉钉扫码 URL 给出清晰 400 提示，但本地登录完全可用
            dt_url_resp = await client.get("/api/auth/dingtalk/url")
            assert dt_url_resp.status_code == 400

            login_resp = await client.post(
                "/api/auth/local/login",
                json={"username": "root_ops", "password": "InitialStrong#2026"},
            )
            assert login_resp.status_code == 200
            set_cookie_hdr = login_resp.headers.get("set-cookie", "")
            assert settings.AUTH_COOKIE_NAME in set_cookie_hdr
            assert "HttpOnly" in set_cookie_hdr
            assert "SameSite=lax" in set_cookie_hdr

            login_body = login_resp.json()
            token = login_body["access_token"]
            assert login_body["user"]["auth_type"] == "local"
            assert login_body["user"]["must_change_password"] is True
            assert "admin" in login_body["user"]["roles"]

            # 1) 仅凭 HttpOnly Cookie 即可通过鉴权与管理员接口
            me_cookie = await client.get("/api/auth/me")
            assert me_cookie.status_code == 200
            assert me_cookie.json()["id"] == first_init["user_id"]
            assert me_cookie.json()["auth_type"] == "local"
            assert me_cookie.json()["must_change_password"] is True

            admin_mrp = await client.post("/api/mrp/cache/refresh", json={"dryRun": True})
            assert admin_mrp.status_code == 200

            # 2) 修改密码校验（原密码错误 -> 400，新旧相同 -> 400，正常修改 -> 200 并清除强制改密标记）
            bad_old = await client.post(
                "/api/auth/local/change-password",
                json={"oldPassword": "WrongOldPassword!", "newPassword": "UpdatedStrong#2027"},
            )
            assert bad_old.status_code == 400

            same_pwd = await client.post(
                "/api/auth/local/change-password",
                json={"oldPassword": "InitialStrong#2026", "newPassword": "InitialStrong#2026"},
            )
            assert same_pwd.status_code == 400

            ok_change = await client.post(
                "/api/auth/local/change-password",
                json={"oldPassword": "InitialStrong#2026", "newPassword": "UpdatedStrong#2027"},
            )
            assert ok_change.status_code == 200
            assert ok_change.json()["changed"] is True

            # 3) 退出登录清除 Cookie，验证无 Cookie 返回 401，而携带 Bearer Token 仍兼容通过
            logout_resp = await client.post("/api/auth/logout")
            assert logout_resp.status_code == 200
            client.cookies.clear()

            unauth_me = await client.get("/api/auth/me")
            assert unauth_me.status_code == 401

            bearer_me = await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert bearer_me.status_code == 200
            assert bearer_me.json()["must_change_password"] is False

            # 4) 验证旧密码失效、新密码可正常登录
            old_login = await client.post(
                "/api/auth/local/login",
                json={"username": "root_ops", "password": "InitialStrong#2026"},
            )
            assert old_login.status_code == 401

            new_login = await client.post(
                "/api/auth/local/login",
                json={"username": "root_ops", "password": "UpdatedStrong#2027"},
            )
            assert new_login.status_code == 200

            # 5) 过期或篡改签名的 JWT 一律返回 401
            now = datetime.now(UTC)
            expired_jwt = jwt.encode(
                {
                    "sub": first_init["user_id"],
                    "exp": int((now - timedelta(minutes=5)).timestamp()),
                },
                TEST_JWT_SECRET,
                algorithm="HS256",
            )
            forged_jwt = jwt.encode(
                {
                    "sub": first_init["user_id"],
                    "exp": int((now + timedelta(hours=1)).timestamp()),
                },
                "forged-wrong-secret-key-32bytes-xxxx",
                algorithm="HS256",
            )
            client.cookies.clear()
            assert (
                await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {expired_jwt}"},
                )
            ).status_code == 401
            assert (
                await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {forged_jwt}"},
                )
            ).status_code == 401
    finally:
        await _cleanup_auth_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_local_login_brute_force_rate_limiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_LOGIN_MAX_ATTEMPTS", 5)
    monkeypatch.setattr(settings, "AUTH_LOGIN_LOCKOUT_SECONDS", 900)

    transport = httpx.ASGITransport(app=app)
    try:
        await _cleanup_auth_tables()
        async with MainSessionLocal() as db:
            await upsert_local_admin(
                db,
                username="lock_target",
                plain_password="CorrectPassword#123",
            )

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            for _ in range(5):
                res = await client.post(
                    "/api/auth/local/login",
                    json={"username": "lock_target", "password": "BadPassword!"},
                    headers={"X-Forwarded-For": "10.20.30.40"},
                )
                assert res.status_code == 401

            # 第 6 次请求触发防爆破锁定，即使输入正确密码也必须拒绝并返回 HTTP 429
            locked_res = await client.post(
                "/api/auth/local/login",
                json={"username": "lock_target", "password": "CorrectPassword#123"},
                headers={"X-Forwarded-For": "10.20.30.40"},
            )
            assert locked_res.status_code == 429
    finally:
        await _cleanup_auth_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_dingtalk_sync_anti_kill_redline_oauth_and_rbac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setattr(settings, "DINGTALK_SYNC_MODE", "mock")
    # 同时验证历史环境变量名 DINGTALK_APP_KEY / DINGTALK_APP_SECRET 与 DINGTALK_ADMIN_UNION_ID 自动映射
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_ID", "")
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_SECRET", "")
    monkeypatch.setattr(settings, "DINGTALK_APP_KEY", "dt_legacy_app_key")
    monkeypatch.setattr(settings, "DINGTALK_APP_SECRET", "dt_legacy_app_secret")
    monkeypatch.setattr(settings, "DINGTALK_ADMIN_UNION_ID", "mock_union_dt_002")
    monkeypatch.setattr(settings, "DINGTALK_REDIRECT_URI", "/auth/callback")

    transport = httpx.ASGITransport(app=app)
    try:
        await _cleanup_auth_tables()

        async with MainSessionLocal() as db:
            local_admin = await upsert_local_admin(
                db,
                username="local_guardian",
                plain_password="GuardianPassword#2026",
                display_name="应急本地管理员",
            )

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as admin_client:
            # 1) 本地管理员登录并手动触发钉钉通讯录同步
            admin_login = await admin_client.post(
                "/api/auth/local/login",
                json={"username": "local_guardian", "password": "GuardianPassword#2026"},
            )
            assert admin_login.status_code == 200

            sync_resp = await admin_client.post("/api/auth/dingtalk/sync")
            assert sync_resp.status_code == 200
            sync_stats = sync_resp.json()
            assert sync_stats["mode"] == "mock"
            assert sync_stats["departments_upserted"] == 6
            assert sync_stats["users_upserted"] == 3
            assert sync_stats["users_deactivated"] == 0

        # 2) 钉钉员工扫码登录：校验相对路径 /auth/callback 自动补全反代域名 + state 防 CSRF
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as emp_client:
            url_resp = await emp_client.get(
                "/api/auth/dingtalk/url",
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-Host": "erp.ironman.cn",
                },
            )
            assert url_resp.status_code == 200
            url_data = url_resp.json()
            assert url_data["redirect_uri"] == "https://erp.ironman.cn/auth/callback"
            assert "https%3A%2F%2Ferp.ironman.cn%2Fauth%2Fcallback" in url_data["authorize_url"]
            valid_state = url_data["state"]

            # 伪造/篡改 state 必须被 400 拦截
            bad_state_cb = await emp_client.post(
                "/api/auth/dingtalk/callback",
                json={"authCode": "mock_code:mock_union_dt_001", "state": "forged-csrf-state"},
            )
            assert bad_state_cb.status_code == 400

            # 合法 state + 已同步员工张三扫码成功，签发 HttpOnly JWT Cookie
            cb_resp = await emp_client.post(
                "/api/auth/dingtalk/callback",
                json={"authCode": "mock_code:mock_union_dt_001", "state": valid_state},
            )
            assert cb_resp.status_code == 200
            assert settings.AUTH_COOKIE_NAME in cb_resp.headers.get("set-cookie", "")

            emp_me = await emp_client.get("/api/auth/me")
            assert emp_me.status_code == 200
            emp_body = emp_me.json()
            assert emp_body["auth_type"] == "dingtalk"
            assert emp_body["name"] == "张三"
            assert emp_body["dept_name"] == "数字化部"
            assert emp_body["roles"] == ["member"]
            assert emp_body["is_admin"] is False

            # 普通钉钉员工可正常访问只读业务路由，但访问管理员接口返回 403，访问本地改密返回 400
            assert (await emp_client.get("/api/sync/status")).status_code == 200
            assert (await emp_client.post("/api/auth/dingtalk/sync")).status_code == 403
            assert (
                await emp_client.post("/api/mrp/cache/refresh", json={"dryRun": True})
            ).status_code == 403
            assert (
                await emp_client.post(
                    "/api/auth/local/change-password",
                    json={"oldPassword": "any", "newPassword": "NewPassword#123"},
                )
            ).status_code == 400

        # 2.1) 验证命中 DINGTALK_ADMIN_UNION_ID 的李四 (mock_union_dt_002) 同步后自动获得 admin 角色
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as dt_admin_client:
            lisi_state = create_oauth_state()
            lisi_cb = await dt_admin_client.post(
                "/api/auth/dingtalk/callback",
                json={"authCode": "mock_code:mock_union_dt_002", "state": lisi_state},
            )
            assert lisi_cb.status_code == 200
            lisi_me = (await dt_admin_client.get("/api/auth/me")).json()
            assert lisi_me["is_admin"] is True
            assert "admin" in lisi_me["roles"]

        # 3) 核心防误杀红线验证：模拟王五 (mock_union_dt_003) 离职后再次同步钉钉通讯录
        async with MainSessionLocal() as db:
            wangwu_row = (
                await db.execute(
                    text("SELECT id FROM sys_users WHERE union_id = 'mock_union_dt_003'")
                )
            ).mappings().one()
            wangwu_id = str(wangwu_row["id"])
            wangwu_token, _ = create_access_token(
                user_id=wangwu_id,
                auth_type="dingtalk",
                name="王五",
            )

            remaining_dt_users = [
                u for u in DEFAULT_MOCK_USERS if u["unionid"] != "mock_union_dt_003"
            ]
            resync_stats = await run_dingtalk_directory_sync(
                db,
                mode="mock",
                mock_users=remaining_dt_users,
            )
            assert resync_stats["users_upserted"] == 2
            assert resync_stats["users_deactivated"] == 1

            # 校验数据库：离职钉钉员工王五被置为 is_active=false，而本地管理员 local_guardian 必须保持 is_active=true！
            db_states = (
                await db.execute(
                    text(
                        """
                        SELECT id, auth_type, username, union_id, is_active
                        FROM sys_users
                        WHERE id IN (:local_id, :wangwu_id)
                        """
                    ),
                    {"local_id": local_admin["user_id"], "wangwu_id": wangwu_id},
                )
            ).mappings().all()
            by_id = {str(r["id"]): r for r in db_states}
            assert by_id[local_admin["user_id"]]["auth_type"] == "local"
            assert bool(by_id[local_admin["user_id"]]["is_active"]) is True
            assert by_id[wangwu_id]["auth_type"] == "dingtalk"
            assert bool(by_id[wangwu_id]["is_active"]) is False

        # 4) 验证离职员工既有 JWT 立即失效 (401)，重新扫码返回 403，而本地管理员会话不受任何影响 (200)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as check_client:
            deactivated_me = await check_client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {wangwu_token}"},
            )
            assert deactivated_me.status_code == 401

            fresh_state = create_oauth_state()
            deactivated_cb = await check_client.post(
                "/api/auth/dingtalk/callback",
                json={"authCode": "mock_code:mock_union_dt_003", "state": fresh_state},
            )
            assert deactivated_cb.status_code == 403

            local_token, _ = create_access_token(
                user_id=local_admin["user_id"],
                auth_type="local",
                name="应急本地管理员",
            )
            local_me = await check_client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {local_token}"},
            )
            assert local_me.status_code == 200
            assert local_me.json()["is_admin"] is True
    finally:
        await _cleanup_auth_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_dingtalk_live_oauth_callback_with_mocked_httpx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setattr(settings, "DINGTALK_SYNC_MODE", "live")
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_ID", "ding_live_app_id")
    monkeypatch.setattr(settings, "DINGTALK_CLIENT_SECRET", "ding_live_app_secret")

    class _MockTokenResp:
        status_code = 200
        text = '{"accessToken":"dt_u_tok_123"}'

        def json(self) -> dict[str, Any]:
            return {"accessToken": "dt_u_tok_123", "expireIn": 7200}

    class _MockUserMeResp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"unionId": "live_union_888", "nick": "赵研发"}

    orig_post = httpx.AsyncClient.post
    orig_get = httpx.AsyncClient.get

    async def _fake_post(self: httpx.AsyncClient, url: Any, *args: Any, **kwargs: Any) -> Any:
        if "api.dingtalk.com/v1.0/oauth2/userAccessToken" in str(url):
            return _MockTokenResp()
        return await orig_post(self, url, *args, **kwargs)

    async def _fake_get(self: httpx.AsyncClient, url: Any, *args: Any, **kwargs: Any) -> Any:
        if "api.dingtalk.com/v1.0/contact/users/me" in str(url):
            return _MockUserMeResp()
        return await orig_get(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post)
    monkeypatch.setattr(httpx.AsyncClient, "get", _fake_get)

    transport = httpx.ASGITransport(app=app)
    try:
        await _cleanup_auth_tables()
        async with MainSessionLocal() as db:
            await run_dingtalk_directory_sync(
                db,
                mode="mock",
                mock_departments=[{"dept_id": 1, "parent_id": None, "name": "上海铁人"}],
                mock_users=[
                    {
                        "unionid": "live_union_888",
                        "userid": "dt_zhao",
                        "name": "赵研发",
                        "job_number": "IM888",
                        "dept_id": 1,
                        "title": "架构师",
                    }
                ],
            )

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            url_resp = await client.get("/api/auth/dingtalk/url")
            assert url_resp.status_code == 200
            state = url_resp.json()["state"]

            cb_resp = await client.post(
                "/api/auth/dingtalk/callback",
                json={"authCode": "real_dt_oauth_code_xyz", "state": state},
            )
            assert cb_resp.status_code == 200
            body = cb_resp.json()
            assert body["user"]["name"] == "赵研发"
            assert body["user"]["auth_type"] == "dingtalk"
            assert body["user"]["dept_name"] == "上海铁人"
    finally:
        await _cleanup_auth_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
