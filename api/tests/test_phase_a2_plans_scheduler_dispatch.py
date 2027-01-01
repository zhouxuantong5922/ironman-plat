"""Phase A2 离线综合单测：1对N计划 CRUD、15分钟回溯错峰调度与熔断、原子三态审批、受控钉钉派发、DE-PUR-01/DE-MFG-01、worker隔离。"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import MainSessionLocal
from app.main import app
from app.services.ai_runtime import scheduler_service
from app.services.ai_runtime.scheduler_service import (
    cron_matches_cst,
    find_latest_due_trigger_utc,
    run_due_employee_plans,
)
from app.sync import worker as sync_worker

TEST_JWT_SECRET = "unit-test-strong-ironman-jwt-secret-key-2026-32bytes"


async def _cleanup_phase_a2_test_artifacts(plan_ids: list[str], run_ids: list[str]) -> None:
    async with MainSessionLocal() as db:
        for rid in run_ids:
            await db.execute(text("DELETE FROM ai_agent_runs WHERE id = :id"), {"id": rid})
        for pid in plan_ids:
            await db.execute(text("DELETE FROM ai_agent_runs WHERE plan_id = :pid"), {"pid": pid})
            await db.execute(text("DELETE FROM ai_employee_plans WHERE id = :pid"), {"pid": pid})
        await db.execute(
            text(
                """
                UPDATE ai_routing_policies
                SET ai_scheduler_enabled = false,
                    ai_dingtalk_dispatch_enabled = false
                WHERE policy_key = 'default'
                """
            )
        )
        await db.commit()


def test_cron_cst_matcher_and_15m_lookback_catchup() -> None:
    # 2027-01-04 是周一 (isoweekday=1)
    assert cron_matches_cst("30 8 * * 1-5", datetime(2027, 1, 4, 8, 30)) is True
    assert cron_matches_cst("30 8 * * 1-5", datetime(2027, 1, 4, 8, 31)) is False
    # 2027-01-02 是周六，skip_weekends=True 必须跳过
    assert cron_matches_cst("0 9 * * *", datetime(2027, 1, 2, 9, 0), skip_weekends=True) is False
    assert cron_matches_cst("0 9 * * *", datetime(2027, 1, 2, 9, 0), skip_weekends=False) is True

    # 15 分钟回溯补漏：CST 08:37 (UTC 00:37) 应能捕获 08:30 (UTC 00:30) 触发点
    now_utc_late = datetime(2027, 1, 4, 0, 37, 22)
    matched = find_latest_due_trigger_utc("30 8 * * 1-5", now_utc_late, skip_weekends=True, lookback_minutes=15)
    assert matched == datetime(2027, 1, 4, 0, 30)

    # 超过 15 分钟（CST 08:46 = UTC 00:46）不再回溯到 08:30
    now_utc_too_late = datetime(2027, 1, 4, 0, 46, 0)
    assert find_latest_due_trigger_utc("30 8 * * 1-5", now_utc_too_late, skip_weekends=True, lookback_minutes=15) is None


@pytest.mark.asyncio
async def test_switches_admin_guard_upsert_and_plan_crud_and_new_workflows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)

    created_plans: list[str] = []
    created_runs: list[str] = []

    async with MainSessionLocal() as db:
        await db.execute(
            text(
                """
                INSERT INTO sys_users (id, auth_type, username, password_hash, name, is_active)
                VALUES
                    ('a2-test-admin', 'local', 'a2_admin', 'test-hash-admin', 'A2管理员', true),
                    ('a2-test-member', 'local', 'a2_member', 'test-hash-member', 'A2普通员工', true)
                ON CONFLICT (id) DO NOTHING
                """
            )
        )
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                VALUES ('a2-test-admin', 'admin'), ('a2-test-member', 'member')
                ON CONFLICT DO NOTHING
                """
            )
        )
        await db.commit()

    admin_token, _ = create_access_token(user_id="a2-test-admin", auth_type="local", name="A2管理员")
    member_token, _ = create_access_token(user_id="a2-test-member", auth_type="local", name="A2普通员工")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    member_headers = {"Authorization": f"Bearer {member_token}"}

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 默认静默安全态验证 + 非管理员修改开关返回 403
            sw_res = await client.get("/api/digital-employees/runtime-switches", headers=member_headers)
            assert sw_res.status_code == 200
            assert sw_res.json()["ai_scheduler_enabled"] is False
            assert sw_res.json()["ai_dingtalk_dispatch_enabled"] is False

            forbid = await client.put(
                "/api/digital-employees/runtime-switches",
                json={"ai_scheduler_enabled": True},
                headers=member_headers,
            )
            assert forbid.status_code == 403

            # 2) 验证 UPSERT 防空行异常：删除 default 行后再由管理员 PUT 仍能正常写入
            async with MainSessionLocal() as db:
                await db.execute(text("DELETE FROM ai_routing_policies WHERE policy_key = 'default'"))
                await db.commit()

            upd_sw = await client.put(
                "/api/digital-employees/runtime-switches",
                json={"ai_scheduler_enabled": False, "ai_dingtalk_dispatch_enabled": False},
                headers=admin_headers,
            )
            assert upd_sw.status_code == 200
            assert upd_sw.json()["ai_scheduler_enabled"] is False

            # 3) 验证 8 个预置计划已幂等入库，且列表返回 plans + quality_7d
            emp_res = await client.get("/api/digital-employees", headers=admin_headers)
            assert emp_res.status_code == 200
            emps = {e["code"]: e for e in emp_res.json()["items"]}
            assert len(emps) >= 8
            assert emps["DE-PUR-01"]["has_deterministic_workflow"] is True
            assert emps["DE-MFG-01"]["has_deterministic_workflow"] is True
            assert any(p["plan_key"] == "plan_pur_kitting_margin_morning" for p in emps["DE-PUR-01"]["plans"])
            assert any(p["plan_key"] == "plan_mfg_cert_dossier_monday" for p in emps["DE-MFG-01"]["plans"])

            # 4) 1对N 计划新增 + 更新 + 带 params_json 试跑 DE-PUR-01 与 DE-MFG-01
            create_p = await client.post(
                "/api/digital-employees/DE-PUR-01/plans",
                json={
                    "plan_name": "测试用低毛利专项预警计划",
                    "workflow_key": "pur_kitting_margin_alert",
                    "trigger_mode": "cron",
                    "schedule_cron": "20 9 * * 1-5",
                    "params_json": {"min_margin_pct": 18, "top_n": 15},
                    "delivery_policy_json": {"require_approval": True, "channel": "dingtalk"},
                },
                headers=admin_headers,
            )
            assert create_p.status_code == 200
            pid = create_p.json()["id"]
            created_plans.append(pid)

            run_pur = await client.post(
                f"/api/digital-employees/plans/{pid}/run",
                json={"force_draft": True},
                headers=admin_headers,
            )
            assert run_pur.status_code == 200
            pur_body = run_pur.json()
            created_runs.append(pur_body["id"])
            assert pur_body["plan_id"] == pid
            assert pur_body["status"] == "draft_pending_review"
            assert pur_body["draft_action_type"] == "purchase_kitting_margin_alert"
            assert pur_body["structured_output"]["params_applied"]["min_margin_pct"] == 18.0

            run_mfg = await client.post(
                "/api/digital-employees/DE-MFG-01/run",
                json={"force_draft": True, "params_override": {"project_limit": 8, "cert_warn_days": 45}},
                headers=admin_headers,
            )
            assert run_mfg.status_code == 200
            mfg_body = run_mfg.json()
            created_runs.append(mfg_body["id"])
            assert mfg_body["status"] == "draft_pending_review"
            assert mfg_body["draft_action_type"] == "mfg_cert_dossier_rectify"
            assert mfg_body["structured_output"]["params_applied"]["cert_warn_days"] == 45
            assert mfg_body["structured_output"]["source_download_blocked"] is True
    finally:
        await _cleanup_phase_a2_test_artifacts(created_plans, created_runs)
        async with MainSessionLocal() as db:
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id IN ('a2-test-admin', 'a2-test-member')"))
            await db.execute(text("DELETE FROM sys_users WHERE id IN ('a2-test-admin', 'a2-test-member')"))
            await db.commit()


@pytest.mark.asyncio
async def test_atomic_three_state_review_and_controlled_dingtalk_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
    monkeypatch.setattr(settings, "DINGTALK_SYNC_MODE", "mock")

    dispatch_calls: list[dict[str, Any]] = []

    async def _fake_send_card(**kwargs: Any) -> dict[str, Any]:
        dispatch_calls.append(kwargs)
        return {
            "channel": "dingtalk_work_card",
            "mode": "mock",
            "status": "mock_sent",
            "recipients": kwargs.get("dingtalk_userids") or [],
            "title": kwargs.get("title", ""),
            "sent_at": "2027-01-01T12:30:00",
        }

    from app.services.ai_runtime import action_dispatcher

    monkeypatch.setattr(action_dispatcher, "send_dingtalk_work_card", _fake_send_card)

    created_runs: list[str] = []
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 总开关关闭时批准草稿 -> dispatch_status='skipped_disabled'，严禁调钉钉
            r1 = await client.post("/api/digital-employees/DE-MKT-01/run", json={"force_draft": True})
            assert r1.status_code == 200
            run1_id = r1.json()["id"]
            created_runs.append(run1_id)

            rev1 = await client.post(
                f"/api/digital-employees/runs/{run1_id}/review",
                json={"decision": "approved", "comment": "确认无误"},
            )
            assert rev1.status_code == 200
            assert rev1.json()["status"] == "approved"
            assert rev1.json()["dispatch_status"] == "skipped_disabled"
            assert len(dispatch_calls) == 0

            # 2) 开启钉钉派发总开关后测试「编辑终稿后批准 + 并发双击原子防重」
            await client.put(
                "/api/digital-employees/runtime-switches",
                json={"ai_dingtalk_dispatch_enabled": True},
            )
            r2 = await client.post("/api/digital-employees/DE-ENG-01/run", json={"force_draft": True})
            assert r2.status_code == 200
            run2_id = r2.json()["id"]
            created_runs.append(run2_id)
            orig_draft = r2.json()["draft_payload"]

            edited_payload = {
                "recipient_userids": ["dt_user_001"],
                "dispatch_message": "请工程团队今日 17:00 前补齐 PDF 受控交付图纸。",
            }

            async def _do_review() -> httpx.Response:
                return await client.post(
                    f"/api/digital-employees/runs/{run2_id}/review",
                    json={
                        "decision": "approved_with_edit",
                        "comment": "微调了截止时间",
                        "edited_draft_payload": edited_payload,
                    },
                )

            res_a, res_b = await asyncio.gather(_do_review(), _do_review())
            codes = sorted([res_a.status_code, res_b.status_code])
            assert codes[0] == 200 and codes[1] in (400, 409)
            assert len(dispatch_calls) == 1  # 原子更新确保并发双击只发送 1 次

            winner = res_a.json() if res_a.status_code == 200 else res_b.json()
            assert winner["status"] == "approved_with_edit"
            assert winner["dispatch_status"] == "dispatched"
            assert winner["edited_draft_payload"] == edited_payload
            assert winner["draft_payload"] == orig_draft  # 原稿保留供 Phase A3 做 diff

            # 3) 测试驳回并打标签 -> 计入 7 天质量统计
            r3 = await client.post("/api/digital-employees/DE-ENG-01/run", json={"force_draft": True})
            run3_id = r3.json()["id"]
            created_runs.append(run3_id)
            rev3 = await client.post(
                f"/api/digital-employees/runs/{run3_id}/review",
                json={
                    "decision": "rejected",
                    "feedback_tag": "threshold_too_sensitive",
                    "comment": "预警阈值偏严",
                },
            )
            assert rev3.status_code == 200
            assert rev3.json()["status"] == "rejected"
            assert rev3.json()["review_feedback_tag"] == "threshold_too_sensitive"
            assert rev3.json()["dispatch_status"] == "not_required"

            emp_list = await client.get("/api/digital-employees")
            eng = next(e for e in emp_list.json()["items"] if e["code"] == "DE-ENG-01")
            assert eng["quality_7d"]["total_reviewed"] >= 2
            assert "threshold_too_sensitive" in eng["quality_7d"]["top_reject_tags"]
    finally:
        await _cleanup_phase_a2_test_artifacts([], created_runs)


@pytest.mark.asyncio
async def test_scheduler_catchup_dedup_circuit_breaker_and_worker_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", True)
    monkeypatch.setattr(settings, "YS_SYNC_ENABLED", False)

    created_plans: list[str] = []
    created_runs: list[str] = []

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 总开关关闭时调度器必须直接返回 skipped_disabled
            async with MainSessionLocal() as db:
                res_off = await run_due_employee_plans(db, now_utc=datetime(2027, 1, 4, 0, 35))
                assert res_off["skipped"] is True
                assert res_off["reason"] == "skipped_disabled"

            # 2) 创建测试计划（工作日 06:00 CST = UTC 22:00 前一日）测试 15 分钟回溯补漏 + 防重
            cp = await client.post(
                "/api/digital-employees/DE-FIN-01/plans",
                json={
                    "plan_name": "测试回溯补漏与防重计划",
                    "workflow_key": "fin_daily_brief",
                    "trigger_mode": "cron",
                    "schedule_cron": "0 6 * * 1-5",
                },
            )
            assert cp.status_code == 200
            test_pid = cp.json()["id"]
            created_plans.append(test_pid)

            await client.put("/api/digital-employees/runtime-switches", json={"ai_scheduler_enabled": True})

            # CST 2027-01-04 06:08 (UTC 2027-01-03 22:08) -> 应补漏触发 06:00 窗口
            t_catchup = datetime(2027, 1, 3, 22, 8)
            async with MainSessionLocal() as db:
                r1 = await run_due_employee_plans(db, now_utc=t_catchup)
                trig_ids = [t["plan_id"] for t in r1["triggered"]]
                assert test_pid in trig_ids
                for t in r1["triggered"]:
                    if t["plan_id"] == test_pid:
                        created_runs.append(t["run_id"])

                # 2 分钟后再次轮询同一窗口 -> 必须被防重锁拦截
                r2 = await run_due_employee_plans(db, now_utc=datetime(2027, 1, 3, 22, 10))
                assert test_pid not in [t["plan_id"] for t in r2["triggered"]]
                assert any(s["plan_id"] == test_pid for s in r2["skipped_plans"])

            # 3) 连续失败 3 次自动熔断 + reset-pause 恢复
            cp_fail = await client.post(
                "/api/digital-employees/DE-FIN-01/plans",
                json={
                    "plan_name": "测试3次失败自动熔断计划",
                    "workflow_key": "fin_daily_brief",
                    "trigger_mode": "cron",
                    "schedule_cron": "10 6 * * 1-5",
                },
            )
            fail_pid = cp_fail.json()["id"]
            created_plans.append(fail_pid)

            async def _boom(*_args: Any, **_kwargs: Any) -> Any:
                raise RuntimeError("simulated transient upstream failure")

            from app.services.ai_runtime import agent_runner

            monkeypatch.setattr(agent_runner, "run_digital_employee", _boom)

            for day_idx in (4, 5, 6):
                # 连续 3 个工作日触发（CST 06:12）
                async with MainSessionLocal() as db:
                    await run_due_employee_plans(db, now_utc=datetime(2027, 1, day_idx - 1, 22, 12))

            plans_after = await client.get("/api/digital-employees/DE-FIN-01/plans")
            fail_plan = next(p for p in plans_after.json()["items"] if p["id"] == fail_pid)
            assert fail_plan["consecutive_failures"] == 3
            assert fail_plan["is_enabled"] is False
            assert fail_plan["paused_reason"] is not None

            reset_res = await client.post(f"/api/digital-employees/plans/{fail_pid}/reset-pause")
            assert reset_res.status_code == 200
            assert reset_res.json()["is_enabled"] is True
            assert reset_res.json()["consecutive_failures"] == 0
            assert reset_res.json()["paused_reason"] is None

            # 4) 验证 worker.run_worker_loop(once=True) 在 YS_SYNC_ENABLED=false 时不会跳过数字员工调度挂载
            called_scheduler = {"count": 0}

            async def _fake_sched(_db: Any) -> dict[str, Any]:
                called_scheduler["count"] += 1
                return {"skipped": True, "reason": "test_probe", "triggered": [], "failed": []}

            async def _noop_shutdown(**_kwargs: Any) -> None:
                return None

            class _DummyEngine:
                async def dispose(self) -> None:
                    return None

            monkeypatch.setattr(scheduler_service, "run_due_employee_plans", _fake_sched)
            monkeypatch.setattr(sync_worker, "graceful_shutdown_sync_tasks", _noop_shutdown)
            monkeypatch.setattr(sync_worker, "main_engine", _DummyEngine())
            sync_worker._STOP_EVENT.clear()

            await sync_worker.run_worker_loop(once=True, channel="auto")
            assert called_scheduler["count"] == 1
    finally:
        await _cleanup_phase_a2_test_artifacts(created_plans, created_runs)
