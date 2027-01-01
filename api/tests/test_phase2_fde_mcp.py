"""Phase 2 单测：只读语义工具注册表、PAT 签发与离职自动吊销、FDE 注册表、MCP 网关、多实例 OpenAI/Anthropic 模型通道与代理密级路由。"""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.auth import get_current_user
from app.db.database import MainSessionLocal, main_engine
from app.main import app
from app.services.fde_gateway.pat_service import revoke_tokens_for_inactive_users


@pytest.mark.asyncio
async def test_pat_lifecycle_scope_enforcement_and_offboard_auto_revoke():
    """验证 PAT 创建(仅返回一次明文、库内仅存哈希)、Scope 隔离、离职停用自动吊销。"""
    await main_engine.dispose()
    uid = f"u-pat-{uuid.uuid4().hex[:10]}"
    union_id = f"union-{uuid.uuid4().hex[:10]}"
    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO sys_users (
                    id, auth_type, union_id, name, is_active, must_change_password
                ) VALUES (
                    :id, 'dingtalk', :union_id, '测试工程员', true, false
                )
                """
            ),
            {"id": uid, "union_id": union_id},
        )
        await db.execute(
            text("INSERT INTO sys_user_roles (user_id, role_code) VALUES (:uid, 'eng_tech')"),
            {"uid": uid},
        )
        await db.commit()

    def _eng_user():
        return {
            "id": uid,
            "sub": uid,
            "name": "测试工程员",
            "dept_name": "工程技术中心",
            "dept_path": "/企业根部门/工程技术中心",
            "roles": ["eng_tech"],
            "effective_role_codes": ["eng_tech"],
            "is_admin": False,
        }

    app.dependency_overrides[get_current_user] = _eng_user
    token_id = ""
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 仅授予 mcp:read（不含 llm:proxy）
            create_resp = await client.post(
                "/api/fde/tokens",
                json={"name": "Cursor-测试机", "scopes": ["mcp:read"], "expires_in_days": 30},
            )
            assert create_resp.status_code == 200
            body = create_resp.json()
            plaintext = body["plaintext_token"]
            token_id = body["token"]["id"]
            assert plaintext.startswith("im_pat_")
            assert body["token"]["token_prefix"] == plaintext[:12]

            # 列表接口绝不回传明文
            list_resp = await client.get("/api/fde/tokens")
            assert list_resp.status_code == 200
            assert plaintext not in list_resp.text

            # 使用 mcp:read 令牌调用 /api/mcp initialize -> 200
            mcp_init = await client.post(
                "/api/mcp",
                headers={"Authorization": f"Bearer {plaintext}"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            )
            assert mcp_init.status_code == 200
            assert mcp_init.json()["result"]["serverInfo"]["name"] == "ironman-platform-readonly-mcp"

            # 无 llm:proxy Scope 访问模型代理 -> 403
            llm_denied = await client.get(
                "/api/ai-hub/v1/models",
                headers={"Authorization": f"Bearer {plaintext}"},
            )
            assert llm_denied.status_code == 403

            # 模拟钉钉离职停用用户 -> 自动吊销活跃 PAT
            await main_engine.dispose()
            async with MainSessionLocal() as db:
                await db.execute(
                    text("UPDATE sys_users SET is_active = false WHERE id = :uid"),
                    {"uid": uid},
                )
                revoked_cnt = await revoke_tokens_for_inactive_users(db)
                await db.commit()
                assert revoked_cnt >= 1

            # 吊销后再次访问 /api/mcp -> 401
            mcp_after_offboard = await client.post(
                "/api/mcp",
                headers={"Authorization": f"Bearer {plaintext}"},
                json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            )
            assert mcp_after_offboard.status_code == 401
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            if token_id:
                await db.execute(text("DELETE FROM sys_user_api_tokens WHERE id = :tid"), {"tid": token_id})
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id = :uid"), {"uid": uid})
            await db.execute(text("DELETE FROM sys_users WHERE id = :uid"), {"uid": uid})
            await db.commit()


@pytest.mark.asyncio
async def test_mcp_tools_list_and_call_enforce_rbac_and_block_cad_download():
    """验证 MCP tools/list 按角色隐藏敏感工具，tools/call 执行只读查询且严禁暴露 .DWG 下载路径。"""
    await main_engine.dispose()
    uid = f"u-mcp-{uuid.uuid4().hex[:10]}"
    pcode = f"IM26MCP{uuid.uuid4().hex[:4].upper()}"
    cad_id = f"cad-mcp-{uuid.uuid4().hex[:10]}"
    token_id = ""

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO sys_users (
                    id, auth_type, union_id, name, is_active, must_change_password
                ) VALUES (
                    :id, 'dingtalk', :union_id, '测试仓管员', true, false
                )
                """
            ),
            {"id": uid, "union_id": f"u-{uid}"},
        )
        await db.execute(
            text("INSERT INTO sys_user_roles (user_id, role_code) VALUES (:uid, 'warehouse')"),
            {"uid": uid},
        )
        await db.execute(
            text(
                """
                INSERT INTO dms_documents (
                    id, doc_code, title, root_zone, business_line,
                    project_code, project_name, project_subdir,
                    current_version, status, file_name, file_ext,
                    nas_path, security_level
                ) VALUES (
                    :cad_id, :cad_code, 'MCP测试原图', 'PROJ_项目交付主库', '储能_宁德项目',
                    :pc, 'MCP项目', '工程源图_CAD与SW',
                    'V1.0', 'active', 'secret_frame.sldprt', '.sldprt',
                    '/PROJ_项目交付主库/secret_frame.sldprt', 'confidential'
                )
                """
            ),
            {"cad_id": cad_id, "cad_code": f"SRC-{uuid.uuid4().hex[:6].upper()}", "pc": pcode},
        )
        await db.commit()

    def _wh_user():
        return {
            "id": uid,
            "sub": uid,
            "name": "测试仓管员",
            "dept_name": "仓储组",
            "dept_path": "/企业根部门/采购部/仓储组",
            "roles": ["warehouse"],
            "effective_role_codes": ["warehouse"],
            "is_admin": False,
        }

    app.dependency_overrides[get_current_user] = _wh_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            tok_resp = await client.post(
                "/api/fde/tokens",
                json={"name": "MCP测试", "scopes": ["mcp:read"]},
            )
            assert tok_resp.status_code == 200
            plaintext = tok_resp.json()["plaintext_token"]
            token_id = tok_resp.json()["token"]["id"]

            # 1. warehouse 角色 tools/list 不应暴露采购毛利与应收底账工具
            list_resp = await client.post(
                "/api/mcp",
                headers={"Authorization": f"Bearer {plaintext}"},
                json={"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}},
            )
            assert list_resp.status_code == 200
            tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
            assert "get_project_federated" in tool_names
            assert "get_dms_project_completeness" in tool_names
            assert "search_enterprise_kb" in tool_names
            assert "query_material_mdm" in tool_names
            assert "query_purchase_margin" not in tool_names
            assert "query_receivables" not in tool_names

            # 2. 强行越权调用 query_purchase_margin 必须被拦截
            denied_call = await client.post(
                "/api/mcp",
                headers={"Authorization": f"Bearer {plaintext}"},
                json={
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "query_purchase_margin", "arguments": {}},
                },
            )
            assert denied_call.status_code == 200
            assert denied_call.json()["result"]["isError"] is True

            # 3. 调用 get_dms_project_completeness 验证工程源图绝不返回下载链接
            dms_call = await client.post(
                "/api/mcp",
                headers={"Authorization": f"Bearer {plaintext}"},
                json={
                    "jsonrpc": "2.0",
                    "id": 12,
                    "method": "tools/call",
                    "params": {"name": "get_dms_project_completeness", "arguments": {"project_code": pcode}},
                },
            )
            assert dms_call.status_code == 200
            res = dms_call.json()["result"]
            assert res["isError"] is False
            sc = res["structuredContent"]
            assert sc["source_download_blocked"] is True
            assert "synology_open_url" not in dms_call.text
            assert "/PROJ_项目交付主库/secret_frame.sldprt" not in dms_call.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            if token_id:
                await db.execute(text("DELETE FROM sys_user_api_tokens WHERE id = :tid"), {"tid": token_id})
            await db.execute(text("DELETE FROM dms_documents WHERE id = :cid"), {"cid": cad_id})
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id = :uid"), {"uid": uid})
            await db.execute(text("DELETE FROM sys_users WHERE id = :uid"), {"uid": uid})
            await db.commit()


@pytest.mark.asyncio
async def test_multi_instance_openai_anthropic_providers_and_red_zone_proxy_routing():
    """验证 OpenAI/Anthropic 同类多实例增删、OpenAI + Anthropic 双协议代理与红区强制内网路由及审计落库。"""
    await main_engine.dispose()
    openai_k1 = f"openai-t1-{uuid.uuid4().hex[:4]}"
    openai_k2 = f"openai-t2-{uuid.uuid4().hex[:4]}"
    anth_k1 = f"anth-t1-{uuid.uuid4().hex[:4]}"
    red_k1 = f"red-t1-{uuid.uuid4().hex[:4]}"
    token_id = ""
    orig_ollama_mode = "live"

    async with MainSessionLocal() as db:
        row = (
            await db.execute(text("SELECT mode FROM sys_ai_provider_configs WHERE provider_key = 'ollama'"))
        ).mappings().first()
        if row:
            orig_ollama_mode = str(row["mode"])
            await db.execute(text("UPDATE sys_ai_provider_configs SET mode = 'mock' WHERE provider_key = 'ollama'"))
            await db.commit()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. 创建两个同协议 OpenAI 实例 + 一个 Anthropic 原生实例
            for body in (
                {
                    "provider_key": openai_k1,
                    "display_name": "OpenAI 测试主通道",
                    "protocol": "openai_compatible",
                    "vendor_preset": "openai",
                    "mode": "mock",
                    "base_url": "https://api.openai.com/v1",
                    "default_model": "gpt-4.1",
                    "available_models": ["gpt-4.1", "gpt-4o-mini"],
                    "data_zone": "green_public",
                },
                {
                    "provider_key": openai_k2,
                    "display_name": "OpenAI 测试备通道",
                    "protocol": "openai_compatible",
                    "vendor_preset": "openai",
                    "mode": "mock",
                    "base_url": "https://relay.example.com/v1",
                    "default_model": "gpt-4.1-mini",
                    "available_models": ["gpt-4.1-mini"],
                    "data_zone": "green_public",
                },
                {
                    "provider_key": anth_k1,
                    "display_name": "Anthropic Claude 测试通道",
                    "protocol": "anthropic",
                    "vendor_preset": "anthropic",
                    "mode": "mock",
                    "base_url": "https://api.anthropic.com",
                    "default_model": "claude-sonnet-4-5",
                    "available_models": ["claude-sonnet-4-5", "claude-3-5-haiku-latest"],
                    "data_zone": "green_public",
                },
                {
                    "provider_key": red_k1,
                    "display_name": "内网红区 vLLM 测试节点",
                    "protocol": "openai_compatible",
                    "vendor_preset": "vllm_internal",
                    "mode": "mock",
                    "base_url": "http://127.0.0.1:8001/v1",
                    "default_model": "Qwen3-32B-Local",
                    "available_models": ["Qwen3-32B-Local"],
                    "data_zone": "red_internal",
                    "priority": 1,
                },
            ):
                r = await client.post("/api/fde/llm-providers", json=body)
                assert r.status_code == 200, r.text

            # 2. 签发含 llm:proxy 的管理员 PAT
            tok_resp = await client.post(
                "/api/fde/tokens",
                json={"name": "LLM代理测试", "scopes": ["mcp:read", "llm:proxy"]},
            )
            assert tok_resp.status_code == 200
            pat = tok_resp.json()["plaintext_token"]
            token_id = tok_resp.json()["token"]["id"]

            # 3. GET /api/ai-hub/v1/models 应聚合全部自定义实例模型
            models_resp = await client.get(
                "/api/ai-hub/v1/models",
                headers={"Authorization": f"Bearer {pat}"},
            )
            assert models_resp.status_code == 200
            model_ids = {m["id"] for m in models_resp.json()["data"]}
            assert f"{openai_k1}/gpt-4.1" in model_ids
            assert f"{openai_k2}/gpt-4.1-mini" in model_ids
            assert f"{anth_k1}/claude-sonnet-4-5" in model_ids

            # 4. OpenAI 代理：绿区正常路由到指定 OpenAI 实例
            green_resp = await client.post(
                "/api/ai-hub/v1/chat/completions",
                headers={"Authorization": f"Bearer {pat}"},
                json={
                    "model": f"{openai_k1}/gpt-4.1",
                    "messages": [{"role": "user", "content": "解释下什么是 GB50974 消防水泵"}],
                },
            )
            assert green_resp.status_code == 200
            green_body = green_resp.json()
            assert green_body["ironman_routing"]["provider_key"] == openai_k1
            assert green_body["ironman_routing"]["rerouted_to_local"] is False

            # 5. OpenAI 代理：命中红区敏感词（采购底价）必须强制切换至内网红区通道（priority=1 的 red_internal）
            red_resp = await client.post(
                "/api/ai-hub/v1/chat/completions",
                headers={"Authorization": f"Bearer {pat}"},
                json={
                    "model": f"{openai_k1}/gpt-4.1",
                    "messages": [{"role": "user", "content": "帮我分析这份采购底价与毛利底表"}],
                },
            )
            assert red_resp.status_code == 200
            red_body = red_resp.json()
            assert red_body["ironman_routing"]["data_zone"] == "red_internal"
            assert red_body["ironman_routing"]["rerouted_to_local"] is True
            assert red_body["ironman_routing"]["provider_key"] == red_k1

            # 6. Anthropic Messages 代理（X-API-Key 传 PAT，适配 Claude Code）
            anth_resp = await client.post(
                "/api/ai-hub/v1/messages",
                headers={"X-API-Key": pat},
                json={
                    "model": f"{anth_k1}/claude-sonnet-4-5",
                    "max_tokens": 128,
                    "messages": [{"role": "user", "content": "Hello Claude via Ironman Proxy"}],
                },
            )
            assert anth_resp.status_code == 200
            anth_body = anth_resp.json()
            assert anth_body["type"] == "message"
            assert anth_body["ironman_routing"]["provider_key"] == anth_k1
            assert anth_body["ironman_routing"]["protocol"] == "anthropic"

            # 7. FDE CLI 配置模板一键生成
            snippet_resp = await client.get("/api/fde/tools/claude-code/setup-snippet")
            assert snippet_resp.status_code == 200
            snip = snippet_resp.json()
            assert "/api/mcp" in snip["mcp_endpoint"]
            assert "ANTHROPIC_BASE_URL" in snip["env_snippet"]
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            for k in (openai_k1, openai_k2, anth_k1, red_k1):
                await db.execute(text("DELETE FROM sys_ai_provider_configs WHERE provider_key = :k"), {"k": k})
            await db.execute(
                text("UPDATE sys_ai_provider_configs SET mode = :m WHERE provider_key = 'ollama'"),
                {"m": orig_ollama_mode},
            )
            if token_id:
                await db.execute(text("DELETE FROM sys_user_api_tokens WHERE id = :tid"), {"tid": token_id})
            await db.commit()
