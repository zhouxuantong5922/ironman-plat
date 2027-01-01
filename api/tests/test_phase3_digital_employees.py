"""Phase 3 单测：数字员工档案与配置维护、首批 3 岗位(DE-ENG-01/DE-MKT-01/DE-FIN-01)试跑、草稿人工审批闭环与首页联动。"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.database import MainSessionLocal, main_engine
from app.main import app


@pytest.mark.asyncio
async def test_digital_employees_list_and_config_update():
    """验证 /api/digital-employees 读取 8 名数据库驱动档案及管理员更新 SKILL.md 与工具白名单。"""
    await main_engine.dispose()
    orig_skill = ""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/digital-employees")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["items"]) >= 8
        assert len(body["available_tools"]) == 11

        eng = next(i for i in body["items"] if i["code"] == "DE-ENG-01")
        assert eng["has_deterministic_workflow"] is True
        orig_skill = eng["skill_markdown"]

        try:
            upd = await client.put(
                "/api/digital-employees/DE-ENG-01",
                json={"skill_markdown": orig_skill + "\n- 测试规则补充", "max_steps": 10},
            )
            assert upd.status_code == 200
            assert upd.json()["max_steps"] == 10
            assert "测试规则补充" in upd.json()["skill_markdown"]

            # 非法工具名必须拦截
            bad = await client.put(
                "/api/digital-employees/DE-ENG-01",
                json={"allowed_tools": ["drop_all_tables_hack"]},
            )
            assert bad.status_code == 400
        finally:
            await client.put(
                "/api/digital-employees/DE-ENG-01",
                json={"skill_markdown": orig_skill, "max_steps": 8},
            )


@pytest.mark.asyncio
async def test_activate_three_workflows_and_human_review_loop():
    """验证 DE-ENG-01 / DE-MKT-01 / DE-FIN-01 真实试跑、草稿人工审批闭环及工作台首页晨报联动。"""
    await main_engine.dispose()
    created_run_ids: list[str] = []
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            # 1. DE-ENG-01 试跑（含 force_draft=True 验收整改草稿产出 + 源图禁下载）
            r_eng = await client.post(
                "/api/digital-employees/DE-ENG-01/run",
                json={"project_code": "IM26DEMO", "force_draft": True},
            )
            assert r_eng.status_code == 200, r_eng.text
            eng_run = r_eng.json()
            created_run_ids.append(eng_run["id"])
            assert eng_run["status"] == "draft_pending_review"
            assert eng_run["draft_action_type"] == "engineering_rectify_notice"
            assert eng_run["structured_output"]["source_download_blocked"] is True

            # 2. DE-MKT-01 试跑（应收催收草稿，强制人工确认）
            r_mkt = await client.post(
                "/api/digital-employees/DE-MKT-01/run",
                json={"force_draft": True},
            )
            assert r_mkt.status_code == 200, r_mkt.text
            mkt_run = r_mkt.json()
            created_run_ids.append(mkt_run["id"])
            assert mkt_run["status"] == "draft_pending_review"
            assert mkt_run["draft_action_type"] == "ar_collection_draft"

            # 3. DE-FIN-01 试跑（每日同步与业财异常晨报）
            r_fin = await client.post(
                "/api/digital-employees/DE-FIN-01/run",
                json={},
            )
            assert r_fin.status_code == 200, r_fin.text
            fin_run = r_fin.json()
            created_run_ids.append(fin_run["id"])
            assert fin_run["status"] == "completed"
            assert len(fin_run["structured_output"]["highlights"]) >= 3

            # 4. 联动验证 Phase 1 首页 /api/workspace/home 可直接看到最新晨报与待确认草稿
            ws_home = await client.get("/api/workspace/home")
            assert ws_home.status_code == 200
            ws_data = ws_home.json()
            assert any(b["run_id"] == fin_run["id"] for b in ws_data["morning_briefings"])
            assert any(d["run_id"] == eng_run["id"] for d in ws_data["pending_drafts"])

            # 5. 人工一键批准 DE-ENG-01 草稿、驳回 DE-MKT-01 草稿
            rev_ok = await client.post(
                f"/api/digital-employees/runs/{eng_run['id']}/review",
                json={"decision": "approve", "comment": "核对无误，同意归档工程整改提醒"},
            )
            assert rev_ok.status_code == 200
            assert rev_ok.json()["status"] == "approved"
            assert rev_ok.json()["draft_payload"]["review_receipt"]["decision"] == "approve"

            rev_rej = await client.post(
                f"/api/digital-employees/runs/{mkt_run['id']}/review",
                json={"decision": "reject", "comment": "客户已沟通延期，暂不催收"},
            )
            assert rev_rej.status_code == 200
            assert rev_rej.json()["status"] == "rejected"

            # 重复审批必须拒绝（400）
            rev_dup = await client.post(
                f"/api/digital-employees/runs/{eng_run['id']}/review",
                json={"decision": "approve"},
            )
            assert rev_dup.status_code == 400
    finally:
        await main_engine.dispose()
        if created_run_ids:
            async with MainSessionLocal() as db:
                for rid in created_run_ids:
                    await db.execute(text("DELETE FROM ai_agent_runs WHERE id = :id"), {"id": rid})
                await db.commit()
