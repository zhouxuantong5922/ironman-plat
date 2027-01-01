"""Phase A4 离线综合单测：Pydantic v2 判别联合步骤、安全正则模板、30条快照截断、断点重放不重调前序工具、Mock 注入、2次自纠错有界退出、空快照回滚保护、红区守卫、轨迹断言与错题转黄金用例。"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import MainSessionLocal
from app.main import app
from app.services.ai_runtime import action_dispatcher, pipeline_engine
from app.services.ai_runtime.pipeline_engine import (
    render_template_value,
    sanitize_and_truncate_snapshot,
    validate_pipeline_steps,
)

TEST_JWT_SECRET = "unit-test-strong-ironman-jwt-secret-key-2026-32bytes"


def test_pydantic_discriminated_union_safe_template_and_snapshot_truncation() -> None:
    # 1) 判别联合强校验：合法步骤通过，非法 step_type / max_validation_retries > 2 拒绝
    valid_steps = validate_pipeline_steps(
        [
            {"step_type": "tool_call", "step_key": "s1", "tool_name": "query_bom_audit", "args_template": {"limit": 10}},
            {"step_type": "llm_synthesize", "step_key": "s2", "output_schema_key": "generic_summary", "max_validation_retries": 2},
        ]
    )
    assert len(valid_steps) == 2

    with pytest.raises(Exception):  # noqa: B017
        validate_pipeline_steps([{"step_type": "unknown_type", "step_key": "x"}])

    with pytest.raises(Exception):  # noqa: B017
        validate_pipeline_steps([{"step_type": "llm_synthesize", "step_key": "s2", "max_validation_retries": 5}])

    # 2) 加固点 #1：纯正则安全模板渲染，缺失键优雅降级不抛 500，拒绝 format/eval 注入
    ctx = {"params": {"min_margin_pct": 12}, "input": {"project_code": "IM2601"}, "steps": {"s1": {"count": 3}}}
    assert render_template_value("{{params.min_margin_pct}}", ctx) == 12
    assert render_template_value("项目 {{input.project_code}} 缺失 {{params.not_exist}}", ctx) == "项目 IM2601 缺失 "
    assert render_template_value("{{__class__.__mro__}}", ctx) == ""

    # 3) 加固点 #2：大体积快照安全截断（列表 > 30 条截断并附 _total_rows / _truncated + 密钥/CAD 脱敏）
    big_out = {
        "items": [{"idx": i, "secret": "sk-1234567890abcdef", "file": "part_a.dwg"} for i in range(120)],
        "long_text": "A" * 3500,
    }
    truncated = sanitize_and_truncate_snapshot(big_out)
    assert len(truncated["items"]) == 30
    assert truncated["_total_rows"] == 120
    assert truncated["_truncated"] is True
    assert "sk-1234567890abcdef" not in str(truncated["items"][0]["secret"])
    assert ".dwg" not in str(truncated["items"][0]["file"]).lower()
    assert len(truncated["long_text"]) < 2100


@pytest.mark.asyncio
async def test_pipeline_debug_mock_replay_bounded_retries_and_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)

    dingtalk_called = {"count": 0}

    async def _forbid_dingtalk(**_kwargs: Any) -> dict[str, Any]:
        dingtalk_called["count"] += 1
        raise AssertionError("内部调试严禁触发钉钉推送！")

    monkeypatch.setattr(action_dispatcher, "send_dingtalk_work_card", _forbid_dingtalk)

    created_sessions: list[str] = []
    created_cases: list[str] = []
    created_runs: list[str] = []
    created_plans: list[str] = []

    async with MainSessionLocal() as db:
        orig_emp = (
            await db.execute(
                text("SELECT skill_markdown, allowed_tools::text AS tools, allowed_kbs::text AS kbs, model_policy, active_revision_no FROM ai_digital_employees WHERE code = 'DE-PUR-01'")
            )
        ).mappings().one()
        orig_rev = int(orig_emp["active_revision_no"] or 1)
        runs_before = int((await db.execute(text("SELECT COUNT(*) FROM ai_agent_runs"))).scalar_one())

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 获取默认步骤蓝图 + 离线 Mock 注入跑通全链路（含规则过滤 + 结构化归纳 + 门禁）
            def_resp = await client.get("/api/digital-employees/DE-PUR-01/default-steps")
            assert def_resp.status_code == 200
            default_steps = def_resp.json()["steps"]
            assert len(default_steps) == 4

            mock_orders = {
                "items": [
                    {"order_no": "SO-1001", "project_code": "IM2601", "margin_pct": 8.5},
                    {"order_no": "SO-1002", "project_code": "IM2602", "margin_pct": 28.0},
                ]
            }
            dbg1 = await client.post(
                "/api/digital-employees/DE-PUR-01/debug-run",
                json={
                    "mode": "full_debug",
                    "input_payload": {"project_code": "IM2601"},
                    "params_override": {"min_margin_pct": 15, "top_n": 20},
                    "mock_step_outputs": {"fetch_margin": mock_orders},
                },
            )
            assert dbg1.status_code == 200, dbg1.text
            s1 = dbg1.json()
            created_sessions.append(s1["id"])
            assert s1["status"] == "completed"
            assert s1["step_traces_json"][0]["mocked"] is True
            assert s1["step_traces_json"][1]["output_snapshot"]["matched_count"] == 1
            assert s1["step_traces_json"][2]["rendered_prompt"] is not None
            assert s1["step_traces_json"][3]["output_snapshot"]["passed"] is True

            # 2) 断点重放（从第 2 步 llm_synthesize 重放）：验证前序工具绝不重复调用
            tool_calls_during_replay = {"count": 0}
            orig_exec_tool = pipeline_engine.execute_semantic_tool

            async def _spy_tool(*args: Any, **kwargs: Any) -> dict[str, Any]:
                tool_calls_during_replay["count"] += 1
                return await orig_exec_tool(*args, **kwargs)

            monkeypatch.setattr(pipeline_engine, "execute_semantic_tool", _spy_tool)

            rep1 = await client.post(
                f"/api/digital-employees/debug-sessions/{s1['id']}/replay",
                json={
                    "start_from_step_index": 2,
                    "step_prompt_override": "请用更简洁的采购主管口吻总结低毛利风险。",
                },
            )
            assert rep1.status_code == 200, rep1.text
            s2 = rep1.json()
            created_sessions.append(s2["id"])
            assert s2["mode"] == "replay_from_step"
            assert s2["replayed_from_session_id"] == s1["id"]
            assert s2["replayed_from_step_index"] == 2
            assert s2["step_traces_json"][0]["replayed_cached"] is True
            assert s2["step_traces_json"][1]["replayed_cached"] is True
            assert tool_calls_during_replay["count"] == 0  # 0 次重复调用前序工具

            # 3) 红区守卫拦截：local_only 岗位在 strict_block 下调试指定绿区通道 deepseek -> 403
            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "strict_block"})
            red_block = await client.post(
                "/api/digital-employees/DE-PUR-01/debug-run",
                json={
                    "mode": "full_debug",
                    "mock_step_outputs": {"fetch_margin": mock_orders},
                    "provider_override": "deepseek",
                },
            )
            assert red_block.status_code == 403

            # 4) 验证 Pydantic v2 模型自纠错最多 2 次有界退出（模拟 Live LLM 连续返回非法 JSON）
            llm_attempts = {"count": 0}

            async def _bad_llm(**_kwargs: Any) -> dict[str, Any]:
                llm_attempts["count"] += 1
                return {"content": '{"not_matching_schema": true}', "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}

            monkeypatch.setattr(pipeline_engine, "_call_upstream_sync", _bad_llm)
            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "fallback_green_live"})
            # 模拟将 deepseek 视为 live + 有 key 触发 _call_upstream_sync
            orig_load = pipeline_engine.load_all_llm_provider_records

            async def _fake_load(db_sess: Any) -> list[dict[str, Any]]:
                recs = await orig_load(db_sess)
                for r in recs:
                    if r["item"].provider_key == "deepseek":
                        r["item"] = r["item"].model_copy(update={"mode": "live"})
                        r["api_key"] = "mock-key-for-unit-test"
                return recs

            monkeypatch.setattr(pipeline_engine, "load_all_llm_provider_records", _fake_load)

            dbg_retry = await client.post(
                "/api/digital-employees/DE-PUR-01/debug-run",
                json={
                    "mode": "full_debug",
                    "mock_step_outputs": {"fetch_margin": mock_orders},
                    "provider_override": "deepseek",
                },
            )
            assert dbg_retry.status_code == 200, dbg_retry.text
            sr = dbg_retry.json()
            created_sessions.append(sr["id"])
            assert llm_attempts["count"] == 3  # 初始 1 次 + 最多 2 次自纠错重试 = 3 次有界退出
            assert sr["step_traces_json"][2]["status"] == "retried_fallback"
            assert sr["step_traces_json"][2]["retry_count"] == 2
            assert len(sr["step_traces_json"][2]["validation_errors"]) == 3

            monkeypatch.setattr(pipeline_engine, "load_all_llm_provider_records", orig_load)
            await client.put("/api/fde/routing-policy", json={"red_zone_offline_policy": "strict_block"})

            # 5) 绝对隔离验证：整个调试 + 重放过程零写 ai_agent_runs、零调钉钉
            async with MainSessionLocal() as db:
                runs_after = int((await db.execute(text("SELECT COUNT(*) FROM ai_agent_runs"))).scalar_one())
            assert runs_after == runs_before
            assert dingtalk_called["count"] == 0

            # 6) 计划步骤保存 + 空步骤回退 + 加固点 #3：回滚到 plan_steps_snapshot 为空 {} 的 v1 不得清空现有步骤
            cp = await client.post(
                "/api/digital-employees/DE-PUR-01/plans",
                json={
                    "plan_name": "A4步骤编排测试计划",
                    "workflow_key": "pur_kitting_margin_alert",
                    "trigger_mode": "manual",
                },
            )
            assert cp.status_code == 200
            pid = cp.json()["id"]
            created_plans.append(pid)

            # 空步骤 [] 时运行 -> 100% 回退到既有 workflow_key
            r_empty = await client.post(f"/api/digital-employees/plans/{pid}/run", json={"force_draft": True})
            assert r_empty.status_code == 200
            created_runs.append(r_empty.json()["id"])
            assert r_empty.json()["draft_action_type"] == "purchase_kitting_margin_alert"

            # 保存非空 steps_json -> 运行自动走声明式步骤编排引擎
            save_st = await client.put(
                f"/api/digital-employees/plans/{pid}/steps",
                json={"steps": default_steps, "change_note": "配置4步编排"},
            )
            assert save_st.status_code == 200
            assert len(save_st.json()["steps_json"]) == 4

            r_pipe = await client.post(f"/api/digital-employees/plans/{pid}/run", json={"force_draft": True})
            assert r_pipe.status_code == 200
            created_runs.append(r_pipe.json()["id"])
            assert r_pipe.json()["structured_output"]["pipeline_executed"] is True

            # 回滚到 plan_steps_snapshot == {} 的 v1 -> 不得清空 pid 的 steps_json！
            rb_v1 = await client.post("/api/digital-employees/DE-PUR-01/revisions/1/rollback")
            assert rb_v1.status_code == 200
            plans_check = await client.get("/api/digital-employees/DE-PUR-01/plans")
            p_after = next(p for p in plans_check.json()["items"] if p["id"] == pid)
            assert len(p_after["steps_json"]) == 4

            # 7) 一键追加纠偏规则到 SKILL.md + 驳回记录一键转黄金用例（含 must_call_tools 轨迹断言）并跑通评测
            corr = await client.post(
                "/api/digital-employees/DE-PUR-01/corrections/append-skill",
                json={"correction_rule": "毛利低于 15% 时必须标注对应项目号。"},
            )
            assert corr.status_code == 200
            assert "## 运维纠偏规则" in corr.json()["skill_markdown"]

            # 将已跑的运行记录驳回并转为黄金回归用例
            rej_id = created_runs[0]
            await client.post(
                f"/api/digital-employees/runs/{rej_id}/review",
                json={"decision": "rejected", "feedback_tag": "threshold_too_sensitive", "comment": "转回归集"},
            )
            promo_case = await client.post(
                "/api/digital-employees/eval-cases/from-source",
                json={"source_type": "agent_run", "source_id": rej_id},
            )
            assert promo_case.status_code == 200
            case_obj = promo_case.json()
            created_cases.append(case_obj["id"])
            assert "query_mrp_kitting" in case_obj["expected_assertions"]["must_call_tools"]

            # 跑黄金评测验证轨迹断言 must_call_tools 生效并通过
            ev_res = await client.post("/api/digital-employees/DE-PUR-01/eval-runs", json={})
            assert ev_res.status_code == 200
            assert ev_res.json()["pass_rate_pct"] == 100.0
    finally:
        async with MainSessionLocal() as db:
            for sid in created_sessions:
                await db.execute(text("DELETE FROM ai_employee_debug_sessions WHERE id = :id"), {"id": sid})
            for cid in created_cases:
                await db.execute(text("DELETE FROM ai_employee_eval_cases WHERE id = :id"), {"id": cid})
            for rid in created_runs:
                await db.execute(text("DELETE FROM ai_agent_runs WHERE id = :id"), {"id": rid})
            for pid in created_plans:
                await db.execute(text("DELETE FROM ai_employee_plans WHERE id = :id"), {"id": pid})
            await db.execute(
                text("DELETE FROM ai_employee_revisions WHERE employee_code = 'DE-PUR-01' AND version_no > :v"),
                {"v": orig_rev},
            )
            await db.execute(
                text(
                    """
                    UPDATE ai_digital_employees
                    SET skill_markdown = :sk,
                        allowed_tools = CAST(:tools AS jsonb),
                        allowed_kbs = CAST(:kbs AS jsonb),
                        model_policy = :mp,
                        active_revision_no = :v
                    WHERE code = 'DE-PUR-01'
                    """
                ),
                {
                    "sk": orig_emp["skill_markdown"],
                    "tools": orig_emp["tools"],
                    "kbs": orig_emp["kbs"],
                    "mp": orig_emp["model_policy"],
                    "v": orig_rev,
                },
            )
            await db.execute(
                text("UPDATE ai_routing_policies SET red_zone_offline_policy = 'strict_block' WHERE policy_key = 'default'")
            )
            await db.commit()


@pytest.mark.asyncio
async def test_phase_a4_admin_guard_forbids_member(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO sys_users (id, auth_type, username, password_hash, name, is_active)
                VALUES ('a4-test-member', 'local', 'a4_member', 'hash-a4', 'A4普通员工', true)
                ON CONFLICT (id) DO NOTHING
                """
            )
        )
        await db.execute(
            text("INSERT INTO sys_user_roles (user_id, role_code) VALUES ('a4-test-member', 'member') ON CONFLICT DO NOTHING")
        )
        await db.commit()

    tok, _ = create_access_token(user_id="a4-test-member", auth_type="local", name="A4普通员工")
    h = {"Authorization": f"Bearer {tok}"}
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.post("/api/digital-employees/DE-ENG-01/debug-run", json={}, headers=h)).status_code == 403
            assert (await client.get("/api/digital-employees/DE-ENG-01/debug-sessions", headers=h)).status_code == 403
            assert (await client.post("/api/digital-employees/DE-ENG-01/corrections/append-skill", json={"correction_rule": "test"}, headers=h)).status_code == 403
            assert (await client.post("/api/digital-employees/eval-cases/from-source", json={"source_type": "agent_run", "source_id": "x"}, headers=h)).status_code == 403
    finally:
        async with MainSessionLocal() as db:
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id = 'a4-test-member'"))
            await db.execute(text("DELETE FROM sys_users WHERE id = 'a4-test-member'"))
            await db.commit()
