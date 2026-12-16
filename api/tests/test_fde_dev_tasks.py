import uuid

import httpx
import pytest
from sqlalchemy import text

from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app


@pytest.mark.asyncio
async def test_fde_dev_tasks_crud_dispatch_idempotency_and_zero_pollution() -> None:
    transport = httpx.ASGITransport(app=app)
    created_task_ids: list[str] = []
    idem_key = f"pytest-dispatch-{uuid.uuid4().hex[:12]}"

    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. 分页上限 & 排序白名单校验
            too_large = await client.get("/api/fde/dev-tasks", params={"page_size": 500})
            assert too_large.status_code == 422

            bad_sort = await client.get(
                "/api/fde/dev-tasks",
                params={"sort_by": "id; DROP TABLE fde_dev_tasks; --"},
            )
            assert bad_sort.status_code == 422

            # 2. 创建任务（自动生成 code 与 branch_name）
            create_resp = await client.post(
                "/api/fde/dev-tasks",
                json={
                    "title": "Pytest 验证 FDE 研发任务闭环",
                    "target_domain": "analytics",
                    "spec_summary": "验证 CRUD 与幂等派发",
                    "base_branch": "main",
                },
            )
            assert create_resp.status_code == 200
            task = create_resp.json()["data"]
            task_id = task["id"]
            created_task_ids.append(task_id)

            assert task["code"].startswith("FDE-")
            assert task["branch_name"].startswith("feat/fde-")
            assert task["status"] == "draft"
            assert task["created_by_id"] == "dev-admin"
            assert task["owner_id"] == "dev-admin"

            # 3. 列表查询（关键词筛选 + SQL 注入字符安全）
            list_resp = await client.get(
                "/api/fde/dev-tasks",
                params={"keyword": "Pytest 验证", "target_domain": "analytics"},
            )
            assert list_resp.status_code == 200
            list_body = list_resp.json()
            assert any(item["id"] == task_id for item in list_body["data"])

            inj_resp = await client.get(
                "/api/fde/dev-tasks",
                params={"keyword": "' OR '1'='1"},
            )
            assert inj_resp.status_code == 200
            assert inj_resp.json()["data"] == []

            # 4. 单任务查询 & 404
            get_resp = await client.get(f"/api/fde/dev-tasks/{task_id}")
            assert get_resp.status_code == 200
            assert get_resp.json()["data"]["id"] == task_id

            not_found = await client.get("/api/fde/dev-tasks/non-existent-task-id")
            assert not_found.status_code == 404

            # 5. 更新任务 & 404
            patch_resp = await client.patch(
                f"/api/fde/dev-tasks/{task_id}",
                json={
                    "assigned_agent_id": "agent-fde-01",
                    "report_summary": "阶段一计划已确认",
                },
            )
            assert patch_resp.status_code == 200
            patched = patch_resp.json()["data"]
            assert patched["assigned_agent_id"] == "agent-fde-01"
            assert patched["report_summary"] == "阶段一计划已确认"

            patch_404 = await client.patch(
                "/api/fde/dev-tasks/non-existent-task-id",
                json={"status": "failed"},
            )
            assert patch_404.status_code == 404

            # 6. 派发任务 + mutation_receipts 幂等重放 + 409 冲突检测
            dispatch_payload = {
                "assigned_agent_id": "agent-fde-01",
                "prompt": "执行 Phase 4 单元测试并生成报告",
            }
            d1 = await client.post(
                f"/api/fde/dev-tasks/{task_id}/dispatch",
                json=dispatch_payload,
                headers={"Idempotency-Key": idem_key},
            )
            assert d1.status_code == 200
            d1_data = d1.json()["data"]
            assert d1_data["idempotent_replay"] is False
            assert d1_data["dispatch_mode"] == "simulated"
            assert d1_data["run_id"]
            assert d1_data["task"]["status"] == "queued"
            assert d1_data["task"]["latest_run_id"] == d1_data["run_id"]

            # 相同 key + 相同摘要 -> 直接幂等重放，返回完全一致的 run_id
            d2 = await client.post(
                f"/api/fde/dev-tasks/{task_id}/dispatch",
                json=dispatch_payload,
                headers={"Idempotency-Key": idem_key},
            )
            assert d2.status_code == 200
            d2_data = d2.json()["data"]
            assert d2_data["idempotent_replay"] is True
            assert d2_data["run_id"] == d1_data["run_id"]

            # 相同 key + 不同摘要 -> HTTP 409 冲突
            d3 = await client.post(
                f"/api/fde/dev-tasks/{task_id}/dispatch",
                json={
                    "assigned_agent_id": "agent-fde-01",
                    "prompt": "篡改后的不同派发参数",
                },
                headers={"Idempotency-Key": idem_key},
            )
            assert d3.status_code == 409

            # 7. 删除任务 & 再次删除返回 404
            del_resp = await client.delete(f"/api/fde/dev-tasks/{task_id}")
            assert del_resp.status_code == 200
            assert del_resp.json()["data"]["deleted"] is True

            del_again = await client.delete(f"/api/fde/dev-tasks/{task_id}")
            assert del_again.status_code == 404

            # 8. Devlogs 只读检索
            devlogs = await client.get("/api/fde/devlogs")
            assert devlogs.status_code == 200
            assert isinstance(devlogs.json()["data"], list)
    finally:
        # 严格清理并断言两张表均恢复为 0 行（零污染红线）
        async with MainSessionLocal() as session:
            for tid in created_task_ids:
                await session.execute(
                    text("DELETE FROM fde_dev_tasks WHERE id = :tid"),
                    {"tid": tid},
                )
            await session.execute(
                text("DELETE FROM mutation_receipts WHERE id = :key"),
                {"key": idem_key},
            )
            await session.commit()

            task_cnt = (
                await session.execute(text("SELECT COUNT(*) FROM fde_dev_tasks"))
            ).scalar_one()
            receipt_cnt = (
                await session.execute(text("SELECT COUNT(*) FROM mutation_receipts"))
            ).scalar_one()
            assert int(task_cnt) == 0
            assert int(receipt_cnt) == 0

        await main_engine.dispose()
        await ys_mirror_engine.dispose()
