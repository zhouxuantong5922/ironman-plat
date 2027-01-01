"""Phase A3 离线综合单测：版本递增/回滚、Few-Shot 幂等沉淀与10条截断、Shadow A/B 隔离与红区守卫、5岗位黄金基线评测、非管理员403。"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import MainSessionLocal
from app.main import app

TEST_JWT_SECRET = "unit-test-strong-ironman-jwt-secret-key-2026-32bytes"


async def _restore_employee_state(
    code: str,
    orig_skill: str,
    orig_tools: str,
    orig_kbs: str,
    orig_policy: str,
    orig_rev_no: int,
) -> None:
    async with MainSessionLocal() as db:
        await db.execute(
            text("DELETE FROM ai_employee_revisions WHERE employee_code = :c AND version_no > :vno"),
            {"c": code, "vno": orig_rev_no},
        )
        await db.execute(
            text(
                """
                UPDATE ai_digital_employees
                SET skill_markdown = :sk,
                    allowed_tools = CAST(:tools AS jsonb),
                    allowed_kbs = CAST(:kbs AS jsonb),
                    model_policy = :mp,
                    active_revision_no = :vno,
                    few_shot_examples = '[]'::jsonb
                WHERE code = :c
                """
            ),
            {"c": code, "sk": orig_skill, "tools": orig_tools, "kbs": orig_kbs, "mp": orig_policy, "vno": orig_rev_no},
        )
        await db.execute(
            text(
                """
                UPDATE ai_routing_policies
                SET red_zone_offline_policy = 'strict_block'
                WHERE policy_key = 'default'
                """
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_revisions_rollback_and_few_shot_idempotent_promote_and_fifo_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)

    async with MainSessionLocal() as db:
        orig = (
            await db.execute(
                text("SELECT skill_markdown, allowed_tools::text AS tools, allowed_kbs::text AS kbs, model_policy, active_revision_no FROM ai_digital_employees WHERE code = 'DE-ENG-01'")
            )
        ).mappings().one()
        orig_rev = int(orig["active_revision_no"] or 1)
        await db.execute(
            text(
                """
                INSERT INTO sys_users (id, auth_type, username, password_hash, name, is_active)
                VALUES
                    ('a3-test-admin', 'local', 'a3_admin', 'hash-a3-admin', 'A3管理员', true),
                    ('a3-test-member', 'local', 'a3_member', 'hash-a3-member', 'A3普通员工', true)
                ON CONFLICT (id) DO NOTHING
                """
            )
        )
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                VALUES ('a3-test-admin', 'admin'), ('a3-test-member', 'member')
                ON CONFLICT DO NOTHING
                """
            )
        )
        await db.commit()

    admin_tok, _ = create_access_token(user_id="a3-test-admin", auth_type="local", name="A3管理员")
    member_tok, _ = create_access_token(user_id="a3-test-member", auth_type="local", name="A3普通员工")
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    member_h = {"Authorization": f"Bearer {member_tok}"}

    created_runs: list[str] = []
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 非管理员调优写操作全部 403
            assert (await client.post("/api/digital-employees/DE-ENG-01/revisions/1/rollback", headers=member_h)).status_code == 403
            assert (await client.post("/api/digital-employees/DE-ENG-01/shadow-ab", json={}, headers=member_h)).status_code == 403
            assert (await client.post("/api/digital-employees/DE-ENG-01/eval-runs", json={}, headers=member_h)).status_code == 403

            # 2) 修改 SKILL.md 自动递增快照，再回滚至 v1 自动生成新审计快照
            upd = await client.put(
                "/api/digital-employees/DE-ENG-01",
                json={"skill_markdown": "# v2 临时调优测试提示词", "change_note": "调优测试 v2"},
                headers=admin_h,
            )
            assert upd.status_code == 200
            v_after_upd = upd.json()["active_revision_no"]
            assert v_after_upd == orig_rev + 1

            revs = await client.get("/api/digital-employees/DE-ENG-01/revisions", headers=admin_h)
            assert revs.status_code == 200
            assert revs.json()["active_revision_no"] == v_after_upd
            assert revs.json()["items"][0]["version_no"] == v_after_upd

            rb = await client.post("/api/digital-employees/DE-ENG-01/revisions/1/rollback", headers=admin_h)
            assert rb.status_code == 200
            assert rb.json()["active_revision_no"] == v_after_upd + 1
            assert rb.json()["skill_markdown"] == orig["skill_markdown"]

            # 3) Few-Shot 幂等沉淀（同一 run_id 原地更新，不新增版本快照、不重复追加）+ 10 条上限 FIFO 截断
            r = await client.post("/api/digital-employees/DE-ENG-01/run", json={"force_draft": True}, headers=admin_h)
            assert r.status_code == 200
            rid = r.json()["id"]
            created_runs.append(rid)

            # 未审批状态严禁沉淀
            bad_promo = await client.post(
                f"/api/digital-employees/runs/{rid}/promote-few-shot",
                json={"title": "不应成功"},
                headers=admin_h,
            )
            assert bad_promo.status_code == 400

            # 改稿批准后沉淀（夹带 .dwg 路径验证自动脱敏）
            rev = await client.post(
                f"/api/digital-employees/runs/{rid}/review",
                json={
                    "decision": "approved_with_edit",
                    "edited_draft_payload": {"note": "请检查图纸 drawing_001.dwg 并补交 PDF 交付版"},
                },
                headers=admin_h,
            )
            assert rev.status_code == 200

            p1 = await client.post(
                f"/api/digital-employees/runs/{rid}/promote-few-shot",
                json={"title": "工程齐套标准定稿"},
                headers=admin_h,
            )
            assert p1.status_code == 200
            b1 = p1.json()
            assert b1["idempotent_updated"] is False
            assert b1["total_examples"] == 1
            assert b1["example"]["source_run_id"] == rid
            assert ".dwg" not in b1["example"]["approved_snippet"].lower()
            ver_after_p1 = b1["active_revision_no"]

            # 同一 run_id 第二次沉淀 -> 幂等原地更新，不新增版本、不增加条数
            p2 = await client.post(
                f"/api/digital-employees/runs/{rid}/promote-few-shot",
                json={"title": "工程齐套标准定稿(更新标题)"},
                headers=admin_h,
            )
            assert p2.status_code == 200
            b2 = p2.json()
            assert b2["idempotent_updated"] is True
            assert b2["total_examples"] == 1
            assert b2["active_revision_no"] == ver_after_p1
            assert b2["example"]["title"] == "工程齐套标准定稿(更新标题)"

            # 构造 10 条历史范例后再沉淀 1 条新 run -> 验证严格截断上限 10 条 FIFO 淘汰
            async with MainSessionLocal() as db:
                fake_10 = [{"id": f"fs-old-{i}", "source_run_id": f"old-{i}", "title": f"旧范例{i}"} for i in range(10)]
                import json

                await db.execute(
                    text("UPDATE ai_digital_employees SET few_shot_examples = CAST(:f AS jsonb) WHERE code = 'DE-ENG-01'"),
                    {"f": json.dumps(fake_10, ensure_ascii=False)},
                )
                await db.commit()

            p3 = await client.post(
                f"/api/digital-employees/runs/{rid}/promote-few-shot",
                json={"title": "第11条应触发FIFO淘汰"},
                headers=admin_h,
            )
            assert p3.status_code == 200
            assert p3.json()["total_examples"] == 10
            ex_id = p3.json()["example"]["id"]

            # 删除 Few-Shot 范例
            del_fs = await client.delete(f"/api/digital-employees/DE-ENG-01/few-shots/{ex_id}", headers=admin_h)
            assert del_fs.status_code == 200
            assert del_fs.json()["remaining_examples"] == 9
    finally:
        await _restore_employee_state(
            "DE-ENG-01",
            orig["skill_markdown"],
            orig["tools"],
            orig["kbs"],
            orig["model_policy"],
            orig_rev,
        )
        async with MainSessionLocal() as db:
            for r_id in created_runs:
                await db.execute(text("DELETE FROM ai_agent_runs WHERE id = :id"), {"id": r_id})
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id IN ('a3-test-admin', 'a3-test-member')"))
            await db.execute(text("DELETE FROM sys_users WHERE id IN ('a3-test-admin', 'a3-test-member')"))
            await db.commit()


@pytest.mark.asyncio
async def test_shadow_ab_isolation_red_zone_guard_and_five_role_golden_eval_suites(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)

    from app.services.ai_runtime import action_dispatcher

    dingtalk_called = {"count": 0}

    async def _forbid_dingtalk(**_kwargs: Any) -> dict[str, Any]:
        dingtalk_called["count"] += 1
        raise AssertionError("Shadow A/B 或黄金评测严禁触发钉钉推送！")

    monkeypatch.setattr(action_dispatcher, "send_dingtalk_work_card", _forbid_dingtalk)

    created_eval_runs: list[str] = []
    created_eval_cases: list[str] = []
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            async with MainSessionLocal() as db:
                runs_before = int((await db.execute(text("SELECT COUNT(*) FROM ai_agent_runs"))).scalar_one())

            # 1) 加固点 #1：local_only 岗位在 strict_block 下传绿区通道 deepseek -> 必须显式 403 拦截
            await client.put(
                "/api/fde/routing-policy",
                json={"red_zone_offline_policy": "strict_block"},
            )
            blocked = await client.post(
                "/api/digital-employees/DE-ENG-01/shadow-ab",
                json={
                    "force_draft": True,
                    "candidate_provider_key": "deepseek",
                    "candidate_skill_markdown": "# 临时候选提示词",
                },
            )
            assert blocked.status_code == 403

            # 2) 切换全局策略为 fallback_green_live -> 允许以 dev_cloud_fallback 执行 Shadow A/B
            await client.put(
                "/api/fde/routing-policy",
                json={"red_zone_offline_policy": "fallback_green_live"},
            )
            ab_ok = await client.post(
                "/api/digital-employees/DE-ENG-01/shadow-ab",
                json={
                    "force_draft": True,
                    "candidate_provider_key": "deepseek",
                    "candidate_skill_markdown": "# 候选调优提示词（开发降级演练）",
                    "candidate_params_override": {"project_limit": 3},
                },
            )
            assert ab_ok.status_code == 200
            ab_body = ab_ok.json()
            created_eval_runs.append(ab_body["id"])
            assert ab_body["run_mode"] == "shadow_ab"
            assert ab_body["candidate_result_json"]["execution_mode"] == "dev_cloud_fallback"
            assert ab_body["candidate_result_json"]["diff_summary"]["candidate_cad_clean"] is True

            # 还原为默认 strict_block
            await client.put(
                "/api/fde/routing-policy",
                json={"red_zone_offline_policy": "strict_block"},
            )

            # 3) 加固点 #3：5 个已激活岗位的预置黄金基线用例在开发机空宽表 + 离线 Mock 下必须全部 100% 通过
            for emp_code in ("DE-ENG-01", "DE-MKT-01", "DE-FIN-01", "DE-PUR-01", "DE-MFG-01"):
                ev = await client.post(f"/api/digital-employees/{emp_code}/eval-runs", json={})
                assert ev.status_code == 200, f"{emp_code} eval failed: {ev.text}"
                ev_body = ev.json()
                created_eval_runs.append(ev_body["id"])
                assert ev_body["run_mode"] == "golden_suite"
                assert ev_body["total_count"] >= 1
                assert ev_body["pass_rate_pct"] == 100.0, f"{emp_code} assertions failed: {ev_body['candidate_result_json']}"

            # 4) 自定义黄金用例 CRUD + 诊断接口
            new_c = await client.post(
                "/api/digital-employees/DE-FIN-01/eval-cases",
                json={
                    "title": "自定义晨报关键词校验",
                    "workflow_key": "fin_daily_brief",
                    "input_payload": {},
                    "expected_assertions": {"expected_status_in": ["completed"], "must_contain_keywords": ["晨报"]},
                },
            )
            assert new_c.status_code == 200
            cid = new_c.json()["id"]
            created_eval_cases.append(cid)

            upd_c = await client.put(f"/api/digital-employees/eval-cases/{cid}", json={"is_enabled": False})
            assert upd_c.status_code == 200
            assert upd_c.json()["is_enabled"] is False

            diag = await client.get("/api/digital-employees/DE-ENG-01/diagnostics?days=30")
            assert diag.status_code == 200
            assert diag.json()["employee_code"] == "DE-ENG-01"
            assert len(diag.json()["recommendations"]) >= 1

            # 5) 绝对隔离断言：整个 Shadow A/B 与 5 岗位黄金评测期间，ai_agent_runs 零新增且零调用钉钉
            async with MainSessionLocal() as db:
                runs_after = int((await db.execute(text("SELECT COUNT(*) FROM ai_agent_runs"))).scalar_one())
            assert runs_after == runs_before
            assert dingtalk_called["count"] == 0
    finally:
        async with MainSessionLocal() as db:
            for rid in created_eval_runs:
                await db.execute(text("DELETE FROM ai_employee_eval_runs WHERE id = :id"), {"id": rid})
            for cid in created_eval_cases:
                await db.execute(text("DELETE FROM ai_employee_eval_cases WHERE id = :id"), {"id": cid})
            await db.execute(
                text("UPDATE ai_routing_policies SET red_zone_offline_policy = 'strict_block' WHERE policy_key = 'default'")
            )
            await db.commit()
