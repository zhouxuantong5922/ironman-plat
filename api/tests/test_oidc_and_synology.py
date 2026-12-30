"""Phase 1 公共 OIDC 1.0 身份中台 + 全拼多音字账号映射 + 群晖账号同步与项目建档集成测试。"""

from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import MainSessionLocal, main_engine
from app.main import app
from app.services.nas_username_service import (
    backfill_nas_usernames,
    chinese_name_to_pinyin_account,
)
from app.services.oidc_service import get_oidc_rsa_key


def test_polyphone_surname_pinyin_rules() -> None:
    assert chinese_name_to_pinyin_account("刘雄") == "liuxiong"
    assert chinese_name_to_pinyin_account("单伟") == "shanwei"
    assert chinese_name_to_pinyin_account("解强") == "xieqiang"
    assert chinese_name_to_pinyin_account("曾敏") == "zengmin"
    assert chinese_name_to_pinyin_account("欧阳明") == "ouyangming"
    assert chinese_name_to_pinyin_account("查林") == "zhalin"
    assert chinese_name_to_pinyin_account("吕布") == "lvbu"


@pytest.mark.asyncio
async def test_oidc_end_to_end_discovery_pkce_rs256_offboard_and_nas_sync() -> None:
    old_bypass = settings.AUTH_DEV_BYPASS
    old_syno_mode = settings.SYNOLOGY_MODE
    test_client_id = "pytest-synology-nas"
    redirect_uri = "http://192.168.60.205:5000/webman/sso/SSOOauthCallback.cgi"
    user_active_id = "pytest-oidc-u1"
    user_dup_id = "pytest-oidc-u2"
    user_inactive_id = "pytest-oidc-u3"
    dept_id = "pytest-oidc-dept"

    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            # 清理历史测试数据
            await db.execute(
                text("DELETE FROM oidc_clients WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM oidc_auth_codes WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM oidc_login_audits WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM sys_user_roles WHERE user_id IN (:u1, :u2, :u3)"),
                {"u1": user_active_id, "u2": user_dup_id, "u3": user_inactive_id},
            )
            await db.execute(
                text("DELETE FROM sys_users WHERE id IN (:u1, :u2, :u3)"),
                {"u1": user_active_id, "u2": user_dup_id, "u3": user_inactive_id},
            )
            await db.execute(
                text("DELETE FROM sys_departments WHERE id = :did"),
                {"did": dept_id},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sys_departments (id, dingtalk_dept_id, name, dept_path, synced_at)
                    VALUES (:did, 999881, '工程技术中心', '/企业根部门/工程技术中心', NOW())
                    """
                ),
                {"did": dept_id},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sys_users (
                        id, auth_type, username, union_id, dingtalk_userid,
                        name, job_number, primary_dept_id, title, is_active,
                        must_change_password, synced_at
                    ) VALUES
                    (:u1, 'dingtalk', 'dt_u1', 'union_oidc_u1', 'dt_u1', '单测星', 'IM901', :did, '工程师', true, false, NOW()),
                    (:u2, 'dingtalk', 'dt_u2', 'union_oidc_u2', 'dt_u2', '单测星', 'IM902', :did, '工程师', true, false, NOW()),
                    (:u3, 'dingtalk', 'dt_u3', 'union_oidc_u3', 'dt_u3', '离职测', 'IM903', :did, '前员工', false, false, NOW())
                    """
                ),
                {
                    "u1": user_active_id,
                    "u2": user_dup_id,
                    "u3": user_inactive_id,
                    "did": dept_id,
                },
            )
            await db.execute(
                text(
                    "INSERT INTO sys_user_roles (user_id, role_code) VALUES (:u1, 'eng_tech')"
                ),
                {"u1": user_active_id},
            )
            await db.commit()

            # 1) 全拼多音字 + 重名追加工号防冲突
            bf = await backfill_nas_usernames(db)
            assert bf["updated_count"] >= 3
            nu_rows = dict(
                (
                    await db.execute(
                        text(
                            "SELECT id, nas_username FROM sys_users WHERE id IN (:u1, :u2, :u3)"
                        ),
                        {"u1": user_active_id, "u2": user_dup_id, "u3": user_inactive_id},
                    )
                ).all()
            )
            assert nu_rows[user_active_id] == "shancexing"
            assert nu_rows[user_dup_id] == "shancexingim902"
            assert nu_rows[user_inactive_id] == "lizhice"

        settings.AUTH_DEV_BYPASS = True
        settings.SYNOLOGY_MODE = "mock"
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://192.168.60.206:8000") as ac:
            # 2) OIDC Discovery & JWKS
            disc_resp = await ac.get("/api/oidc/.well-known/openid-configuration")
            assert disc_resp.status_code == 200
            disc = disc_resp.json()
            assert disc["issuer"] == "http://192.168.60.206:8000/api/oidc"
            assert disc["jwks_uri"] == "http://192.168.60.206:8000/api/oidc/jwks.json"
            assert "RS256" in disc["id_token_signing_alg_values_supported"]

            jwks_resp = await ac.get("/api/oidc/jwks.json")
            assert jwks_resp.status_code == 200
            keys = jwks_resp.json()["keys"]
            assert len(keys) == 1 and keys[0]["alg"] == "RS256" and keys[0]["kty"] == "RSA"

            # 3) 管理接口创建群晖 OIDC 应用
            create_resp = await ac.post(
                "/api/oidc-admin/clients",
                json={
                    "app_name": "测试群晖 NAS",
                    "client_id": test_client_id,
                    "app_category": "nas",
                    "redirect_uris": [redirect_uri],
                    "username_claim_strategy": "nas_username",
                    "require_pkce": True,
                },
            )
            assert create_resp.status_code == 200
            created = create_resp.json()
            client_record_id = created["client"]["id"]
            client_secret = created["client_secret"]
            assert client_secret.startswith("imsec_")

            # 4) 未登录时访问 /authorize -> 302 跳转 /login?next=...
            settings.AUTH_DEV_BYPASS = False
            verifier = "test_pkce_verifier_1234567890_abcdefghijklmnopqrstuvwxyz"
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            unauth_resp = await ac.get(
                "/api/oidc/authorize",
                params={
                    "client_id": test_client_id,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid profile email groups",
                    "state": "st_xyz",
                    "nonce": "nonce_abc",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
                follow_redirects=False,
            )
            assert unauth_resp.status_code == 302
            assert unauth_resp.headers["location"].startswith("/login?next=")

            # 5) 携带平台登录 Cookie -> 直接 302 静默签发授权码回跳群晖
            session_jwt, _ttl = create_access_token(
                user_id=user_active_id,
                auth_type="dingtalk",
                name="单测星",
            )
            auth_resp = await ac.get(
                "/api/oidc/authorize",
                params={
                    "client_id": test_client_id,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid profile email groups",
                    "state": "st_xyz",
                    "nonce": "nonce_abc",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
                cookies={settings.AUTH_COOKIE_NAME: session_jwt},
                follow_redirects=False,
            )
            assert auth_resp.status_code == 302
            cb_url = auth_resp.headers["location"]
            assert cb_url.startswith(redirect_uri)
            qs = parse_qs(urlsplit(cb_url).query)
            assert qs["state"] == ["st_xyz"]
            raw_code = qs["code"][0]

            # 6) 换取 RS256 id_token + access_token（验证 Basic Auth + PKCE + 一次性防重放）
            basic_b64 = base64.b64encode(
                f"{test_client_id}:{client_secret}".encode()
            ).decode("ascii")
            tok_resp = await ac.post(
                "/api/oidc/token",
                headers={"Authorization": f"Basic {basic_b64}"},
                data={
                    "grant_type": "authorization_code",
                    "code": raw_code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                },
            )
            assert tok_resp.status_code == 200
            tok_data = tok_resp.json()
            assert tok_data["token_type"] == "Bearer"

            _kid, priv_key, _jwk = get_oidc_rsa_key()
            decoded_id = jwt.decode(
                tok_data["id_token"],
                priv_key.public_key(),
                algorithms=["RS256"],
                audience=test_client_id,
            )
            assert decoded_id["sub"] == user_active_id
            assert decoded_id["preferred_username"] == "shancexing"
            assert decoded_id["nonce"] == "nonce_abc"
            assert "GRP_Dept_工程技术中心" in decoded_id["groups"]

            # 重放同一授权码必须被拒
            replay_resp = await ac.post(
                "/api/oidc/token",
                headers={"Authorization": f"Basic {basic_b64}"},
                data={
                    "grant_type": "authorization_code",
                    "code": raw_code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                },
            )
            assert replay_resp.status_code == 400

            # 7) UserInfo 端点校验
            ui_resp = await ac.get(
                "/api/oidc/userinfo",
                headers={"Authorization": f"Bearer {tok_data['access_token']}"},
            )
            assert ui_resp.status_code == 200
            ui_data = ui_resp.json()
            assert ui_data["preferred_username"] == "shancexing"
            assert ui_data["name"] == "单测星"

            # 8) 模拟员工离职 -> 同一 access_token 访问 UserInfo 立刻被拒 (403)
            async with MainSessionLocal() as db:
                await db.execute(
                    text("UPDATE sys_users SET is_active = false WHERE id = :u1"),
                    {"u1": user_active_id},
                )
                await db.commit()
            revoked_resp = await ac.get(
                "/api/oidc/userinfo",
                headers={"Authorization": f"Bearer {tok_data['access_token']}"},
            )
            assert revoked_resp.status_code == 403

            # 9) 群晖账号同步 (mock dry-run) 与按需创建项目 5 大标准子目录
            settings.AUTH_DEV_BYPASS = True
            sync_resp = await ac.post(
                "/api/oidc-admin/nas/sync-accounts",
                json={"dry_run": True},
            )
            assert sync_resp.status_code == 200
            assert sync_resp.json()["sync_mode"] == "mock"

            proj_resp = await ac.post(
                "/api/oidc-admin/nas/projects/init-dirs",
                json={
                    "business_line": "储能_宁德项目",
                    "project_code": "IMA202699",
                    "project_name": "测试项目",
                },
            )
            assert proj_resp.status_code == 200
            proj_data = proj_resp.json()
            assert len(proj_data["created_subdirs"]) == 5
            assert any("正式发布图纸_PDF" in p for p in proj_data["created_subdirs"])

            # 清理新建客户端
            del_resp = await ac.delete(f"/api/oidc-admin/clients/{client_record_id}")
            assert del_resp.status_code == 200
    finally:
        settings.AUTH_DEV_BYPASS = old_bypass
        settings.SYNOLOGY_MODE = old_syno_mode
        async with MainSessionLocal() as db:
            await db.execute(
                text("DELETE FROM oidc_clients WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM oidc_auth_codes WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM oidc_login_audits WHERE client_id = :cid"),
                {"cid": test_client_id},
            )
            await db.execute(
                text("DELETE FROM dms_nas_sync_logs WHERE summary LIKE '%IMA202699%' OR trigger_type = 'dry_run'")
            )
            await db.execute(
                text("DELETE FROM sys_user_roles WHERE user_id IN (:u1, :u2, :u3)"),
                {"u1": user_active_id, "u2": user_dup_id, "u3": user_inactive_id},
            )
            await db.execute(
                text("DELETE FROM sys_users WHERE id IN (:u1, :u2, :u3)"),
                {"u1": user_active_id, "u2": user_dup_id, "u3": user_inactive_id},
            )
            await db.execute(
                text("DELETE FROM sys_departments WHERE id = :did"),
                {"did": dept_id},
            )
            await db.commit()
        await main_engine.dispose()
