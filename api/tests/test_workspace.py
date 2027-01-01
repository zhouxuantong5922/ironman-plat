"""Phase 1 单测：4 张新表与 8 名数字员工 seed、工作台首页聚合 RBAC、项目联邦脱敏与源图零暴露。"""

from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.auth import get_current_user
from app.db.database import MainSessionLocal, main_engine
from app.main import app


@pytest.mark.asyncio
async def test_phase1_tables_and_seed_8_digital_employees():
    """校验 4 张新表均存在且 8 名数字员工幂等预置完成。"""
    await main_engine.dispose()
    async with MainSessionLocal() as db:
        tables = (
            await db.execute(
                text(
                    """
                    SELECT tablename FROM pg_tables
                    WHERE schemaname = 'public'
                      AND tablename IN (
                          'ai_digital_employees',
                          'ai_agent_runs',
                          'sys_user_api_tokens',
                          'lab_tool_registry'
                      )
                    ORDER BY tablename ASC
                    """
                )
            )
        ).scalars().all()
        assert tables == [
            "ai_agent_runs",
            "ai_digital_employees",
            "lab_tool_registry",
            "sys_user_api_tokens",
        ]

        codes = (
            await db.execute(
                text("SELECT code FROM ai_digital_employees ORDER BY code ASC")
            )
        ).scalars().all()
        expected_codes = {
            "DE-ENG-01",
            "DE-ENG-02",
            "DE-ENG-03",
            "DE-FIN-01",
            "DE-MFG-01",
            "DE-MKT-01",
            "DE-PRJ-01",
            "DE-PUR-01",
        }
        assert expected_codes.issubset(set(codes))


@pytest.mark.asyncio
async def test_workspace_home_aggregates_todos_and_enforces_rbac():
    """校验 /api/workspace/home 聚合 DMS 待审、数字员工草稿与晨报，并严格按角色隔离。"""
    await main_engine.dispose()
    run_draft_id = f"test-draft-{uuid.uuid4().hex[:12]}"
    run_brief_id = f"test-brief-{uuid.uuid4().hex[:12]}"
    dms_req_id = f"test-dms-req-{uuid.uuid4().hex[:12]}"
    dms_req_no = f"TEST-REQ-{uuid.uuid4().hex[:8].upper()}"

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO ai_agent_runs (
                    id, employee_code, trigger_type, status,
                    output_summary, structured_output, draft_action_type, draft_payload
                ) VALUES
                (
                    :draft_id, 'DE-MKT-01', 'schedule', 'draft_pending_review',
                    '【测试草稿】客户 A 逾期应收催收话术待确认',
                    '{"highlights": ["逾期 35 天"]}'::jsonb,
                    'ar_collection_draft',
                    '{"customer": "测试客户A"}'::jsonb
                ),
                (
                    :brief_id, 'DE-ENG-01', 'schedule', 'completed',
                    '【测试晨报】工程技术中心项目齐套巡检正常',
                    '{"highlights": ["巡检 3 个在制项目", "无新增红灯"]}'::jsonb,
                    NULL, NULL
                )
                """
            ),
            {"draft_id": run_draft_id, "brief_id": run_brief_id},
        )
        await db.execute(
            text(
                """
                INSERT INTO dms_change_requests (
                    id, req_no, action_type, title, root_zone,
                    project_code, proposed_version, change_reason,
                    applicant_id, applicant_name,
                    manager_id, manager_name, status
                ) VALUES (
                    :req_id, :req_no, 'publish', '测试受控PDF审批单', 'PROJ_项目交付主库',
                    'IM26TEST', 'V1.0', 'Phase1单测',
                    'u-applicant', '张三',
                    'u-mgr-eng', '工程经理', 'pending_manager'
                )
                """
            ),
            {"req_id": dms_req_id, "req_no": dms_req_no},
        )
        await db.commit()

    try:
        # 1. 管理员视角（默认 dev_bypass）：可见全部待审单、草稿与晨报，且可看成本与应收
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            resp = await client.get("/api/workspace/home")
            assert resp.status_code == 200
            data = resp.json()
            assert data["can_view_sensitive_cost"] is True
            assert data["can_view_receivables"] is True
            assert any(item["id"] == dms_req_id for item in data["dms_approvals"])
            assert any(item["run_id"] == run_draft_id for item in data["pending_drafts"])
            assert any(item["run_id"] == run_brief_id for item in data["morning_briefings"])

        # 2. 工程部普通员工视角（非审批人）：不可见非本人待审单、不可见营销草稿、屏蔽成本与应收金额，但可见工程晨报
        def _eng_user():
            return {
                "id": "u-eng-staff",
                "sub": "u-eng-staff",
                "name": "工程员小李",
                "dept_name": "工程技术中心",
                "dept_path": "/企业根部门/工程技术中心",
                "roles": ["eng_tech"],
                "effective_role_codes": ["eng_tech"],
                "is_admin": False,
            }

        app.dependency_overrides[get_current_user] = _eng_user
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                resp = await client.get("/api/workspace/home")
                assert resp.status_code == 200
                data = resp.json()
                assert data["can_view_sensitive_cost"] is False
                assert data["can_view_receivables"] is False
                assert all(item["id"] != dms_req_id for item in data["dms_approvals"])
                assert all(item["run_id"] != run_draft_id for item in data["pending_drafts"])
                assert any(item["run_id"] == run_brief_id for item in data["morning_briefings"])
                assert all(a["key"] != "ar_overdue_alert" for a in data["alerts"])
        finally:
            app.dependency_overrides.pop(get_current_user, None)
    finally:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await db.execute(
                text("DELETE FROM ai_agent_runs WHERE id IN (:d1, :d2)"),
                {"d1": run_draft_id, "d2": run_brief_id},
            )
            await db.execute(
                text("DELETE FROM dms_change_requests WHERE id = :rid"),
                {"rid": dms_req_id},
            )
            await db.commit()


@pytest.mark.asyncio
async def test_workspace_project_federated_masks_cost_and_blocks_cad_download():
    """校验项目联邦聚合：普通工程/仓储角色成本与应收脱敏，且绝不暴露 .DWG/.SLDPRT 下载链接。"""
    await main_engine.dispose()
    pcode = f"IM26FED{uuid.uuid4().hex[:5].upper()}"
    doc_cad_id = f"test-cad-{uuid.uuid4().hex[:10]}"
    doc_pdf_id = f"test-pdf-{uuid.uuid4().hex[:10]}"

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO dms_documents (
                    id, doc_code, title, root_zone, business_line,
                    project_code, project_name, project_subdir,
                    current_version, status, file_name, file_ext,
                    nas_path, security_level
                ) VALUES
                (
                    :cad_id, :cad_code, '储能柜总装原图', 'PROJ_项目交付主库', '储能_宁德项目',
                    :pc, '测试联邦项目', '工程源图_CAD与SW',
                    'V1.0', 'active', 'IM26_total.dwg', '.dwg',
                    '/PROJ_项目交付主库/储能_宁德项目/IM26_total.dwg', 'confidential'
                ),
                (
                    :pdf_id, :pdf_code, '储能柜发布图纸PDF', 'PROJ_项目交付主库', '储能_宁德项目',
                    :pc, '测试联邦项目', '正式发布图纸_PDF',
                    'V1.0', 'active', 'IM26_pub.pdf', '.pdf',
                    '/PROJ_项目交付主库/储能_宁德项目/IM26_pub.pdf', 'internal'
                )
                """
            ),
            {
                "cad_id": doc_cad_id,
                "cad_code": f"DWG-{uuid.uuid4().hex[:6].upper()}",
                "pdf_id": doc_pdf_id,
                "pdf_code": f"PDF-{uuid.uuid4().hex[:6].upper()}",
                "pc": pcode,
            },
        )
        await db.commit()

    def _warehouse_user():
        return {
            "id": "u-wh-01",
            "sub": "u-wh-01",
            "name": "仓管小王",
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
            resp = await client.get(f"/api/workspace/projects/{pcode}/federated")
            assert resp.status_code == 200
            body = resp.json()
            assert body["project_code"] == pcode
            assert body["found_in_dms"] is True
            # 仓储组严格屏蔽采购底价、毛利与应收金额
            assert body["margin"]["cost_masked"] is True
            assert body["margin"]["dyn_mrp_mat_cost"] is None
            assert body["margin"]["gross_margin_pct"] is None
            assert body["receivables"]["ar_masked"] is True
            assert body["receivables"]["unpaid_total_amt"] is None
            # 严禁暴露任何源图下载 URL，且源图标记 is_protected_source=True
            assert body["dms_completeness"]["source_download_blocked"] is True
            cad_item = next(
                (i for i in body["dms_completeness"]["items"] if i["rule_code"] == "COMP_CAD_SRC"),
                None,
            )
            assert cad_item is not None
            assert cad_item["satisfied"] is True
            assert len(cad_item["matched_docs"]) == 1
            cad_doc = cad_item["matched_docs"][0]
            assert cad_doc["is_protected_source"] is True
            assert "synology_open_url" not in cad_doc
            assert "nas_path" not in cad_doc
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await db.execute(
                text("DELETE FROM dms_documents WHERE id IN (:c1, :c2)"),
                {"c1": doc_cad_id, "c2": doc_pdf_id},
            )
            await db.commit()
