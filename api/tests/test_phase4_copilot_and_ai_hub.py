"""Phase 4 单测：全局 AI 副驾驶上下文路由 + /ai-hub 底层统一 tool_registry 切换与 RBAC 脱敏验证。"""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.auth import get_current_user
from app.db.database import MainSessionLocal, main_engine
from app.main import app


@pytest.mark.asyncio
async def test_ai_hub_switches_to_unified_tool_registry_with_rbac():
    """验证 /api/ai-hub/overview 暴露统一扩展工具目录，且 /api/ai-hub/chat 走统一 tool_registry 并按角色阻断越权毛利。"""
    await main_engine.dispose()

    def _warehouse_user():
        return {
            "id": "u-wh-p4",
            "sub": "u-wh-p4",
            "name": "仓管测试员",
            "dept_name": "仓储组",
            "dept_path": "/企业根部门/采购部/仓储组",
            "roles": ["warehouse"],
            "effective_role_codes": ["warehouse"],
            "is_admin": False,
        }

    app.dependency_overrides[get_current_user] = _warehouse_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            ov = await client.get("/api/ai-hub/overview")
            assert ov.status_code == 200
            tool_keys = {t["key"] for t in ov.json()["biz_tools"]}
            assert {"project_federated", "dms_completeness", "material_mdm", "enterprise_kb"}.issubset(tool_keys)

            # 仓管角色在 /api/ai-hub/chat 显式请求 purchase_margin -> 必须经 tool_registry RBAC 拒绝（不能返回毛利表）
            chat_resp = await client.post(
                "/api/ai-hub/chat",
                json={
                    "question": "查看低毛利预警订单",
                    "scene": "biz_data",
                    "provider_key": "deepseek",
                    "selected_tools": ["purchase_margin"],
                },
            )
            assert chat_resp.status_code == 200, chat_resp.text
            body = chat_resp.json()
            assert all(t["key"] != "purchase_margin" for t in body.get("tables", []))
            assert any(
                tr.get("status") == "denied" and "统一语义工具" in str(tr.get("label"))
                for tr in body.get("trace", [])
            )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_global_copilot_context_actions_and_cad_download_block():
    """验证 /api/workspace/copilot/ask 支持项目一页通、DMS 齐套缺口与毛利归因脱敏，且绝不暴露 .DWG 下载链接。"""
    await main_engine.dispose()
    pcode = f"IM26COP{uuid.uuid4().hex[:4].upper()}"
    cad_id = f"cop-cad-{uuid.uuid4().hex[:10]}"

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO dms_documents (
                    id, doc_code, title, root_zone, business_line,
                    project_code, project_name, project_subdir,
                    current_version, status, file_name, file_ext,
                    nas_path, security_level
                ) VALUES (
                    :cid, :ccode, '副驾驶测试原图', 'PROJ_项目交付主库', '储能_宁德项目',
                    :pc, '副驾驶测试项目', '工程源图_CAD与SW',
                    'V1.0', 'active', 'cabinet_src.dwg', '.dwg',
                    '/PROJ_项目交付主库/cabinet_src.dwg', 'confidential'
                )
                """
            ),
            {"cid": cad_id, "ccode": f"SRC-{uuid.uuid4().hex[:6].upper()}", "pc": pcode},
        )
        await db.commit()

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. 项目文数一页通快捷动作
            r1 = await client.post(
                "/api/workspace/copilot/ask",
                json={
                    "action": "project_federated",
                    "pathname": "/assets/nas",
                    "domain_title": "文控与知识区",
                    "project_code": pcode,
                },
            )
            assert r1.status_code == 200
            b1 = r1.json()
            assert b1["resolved_project_code"] == pcode
            assert "get_project_federated" in b1["tools_used"]
            assert len(b1["tables"]) == 1
            assert "synology_open_url" not in r1.text
            assert "/PROJ_项目交付主库/cabinet_src.dwg" not in r1.text

            # 2. 查 DMS 8 项齐套缺口
            r2 = await client.post(
                "/api/workspace/copilot/ask",
                json={
                    "action": "dms_completeness",
                    "pathname": "/assets/nas",
                    "project_code": pcode,
                },
            )
            assert r2.status_code == 200
            assert "get_dms_project_completeness" in r2.json()["tools_used"]

            # 3. 工程员角色调用毛利归因 -> RBAC 拒绝
            def _eng_user():
                return {
                    "id": "u-eng-p4",
                    "sub": "u-eng-p4",
                    "name": "工程员",
                    "dept_name": "工程技术中心",
                    "dept_path": "/企业根部门/工程技术中心",
                    "roles": ["eng_tech"],
                    "effective_role_codes": ["eng_tech"],
                    "is_admin": False,
                }

            app.dependency_overrides[get_current_user] = _eng_user
            try:
                r3 = await client.post(
                    "/api/workspace/copilot/ask",
                    json={"action": "margin_attribution", "project_code": pcode},
                )
                assert r3.status_code == 200
                assert "权限" in r3.json()["answer"]
            finally:
                app.dependency_overrides.pop(get_current_user, None)
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await db.execute(text("DELETE FROM dms_documents WHERE id = :cid"), {"cid": cad_id})
            await db.commit()
