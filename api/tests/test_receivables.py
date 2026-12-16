import httpx
import pytest
from sqlalchemy import text

from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app


@pytest.mark.asyncio
async def test_receivables_overview_and_aging_consistency() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/cockpit/receivables/overview")
            assert resp.status_code == 200
            data = resp.json()["data"]

            kpis = data["kpis"]
            assert kpis["total_count"] > 0
            assert kpis["unpaid_amt"] >= 0
            assert kpis["overdue_unpaid_amt"] >= 0
            assert kpis["warranty_unpaid_amt"] >= 0
            assert kpis["disputed_unpaid_amt"] >= 0

            # 5 档逾期账龄笔数合计必须等于总台账数，金额合计与总未收额一致（允许浮点舍入误差）
            buckets = data["aging_buckets"]
            assert len(buckets) == 5
            assert sum(b["count"] for b in buckets) == kpis["total_count"]
            assert sum(b["unpaid_amt"] for b in buckets) == pytest.approx(
                kpis["unpaid_amt"], abs=1.0
            )

            assert len(data["by_risk_pool"]) > 0
            assert len(data["by_sales_dept"]) > 0
            assert len(data["top_overdue_customers"]) <= 10
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_receivables_filters_pagination_sort_injection_and_404() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            fo = await client.get("/api/cockpit/receivables/filter-options")
            assert fo.status_code == 200
            fo_data = fo.json()["data"]
            assert len(fo_data["risk_pools"]) > 0
            assert len(fo_data["stage_labels"]) > 0

            # 1. 分页上限保护 & 排序白名单校验
            too_large = await client.get(
                "/api/cockpit/receivables/ledgers",
                params={"page": 1, "page_size": 500},
            )
            assert too_large.status_code == 422

            bad_sort = await client.get(
                "/api/cockpit/receivables/ledgers",
                params={"sort_by": "id; DROP TABLE cockpit_ar_ledgers; --"},
            )
            assert bad_sort.status_code == 422

            # 2. 正常筛选 + 排序 + 防 SQL 注入
            valid = await client.get(
                "/api/cockpit/receivables/ledgers",
                params={
                    "page": 1,
                    "page_size": 5,
                    "aging_bucket": "over_180",
                    "sort_by": "overdue_days",
                    "sort_order": "desc",
                },
            )
            assert valid.status_code == 200
            body = valid.json()
            assert len(body["data"]) <= 5
            assert all(row["overdue_days"] > 180 for row in body["data"])
            if len(body["data"]) >= 2:
                assert body["data"][0]["overdue_days"] >= body["data"][1]["overdue_days"]

            inj = await client.get(
                "/api/cockpit/receivables/ledgers",
                params={"keyword": "' OR '1'='1"},
            )
            assert inj.status_code == 200
            assert inj.json()["meta"]["total"] == 0

            # 3. 详情与话术 404 处理
            not_found = await client.get("/api/cockpit/receivables/ledgers/NON_EXISTENT_ID_999")
            assert not_found.status_code == 404

            tpl_404 = await client.get(
                "/api/cockpit/receivables/ledgers/NON_EXISTENT_ID_999/remind-template"
            )
            assert tpl_404.status_code == 404
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_receivables_remind_template_and_csv_export() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            listed = await client.get(
                "/api/cockpit/receivables/ledgers",
                params={"page": 1, "page_size": 1, "min_overdue_days": 1},
            )
            assert listed.status_code == 200
            first_ledger = listed.json()["data"][0]

            tpl_resp = await client.get(
                f"/api/cockpit/receivables/ledgers/{first_ledger['id']}/remind-template"
            )
            assert tpl_resp.status_code == 200
            tpl_data = tpl_resp.json()["data"]
            assert tpl_data["ledger_id"] == first_ledger["id"]
            channels = {t["channel"] for t in tpl_data["templates"]}
            assert channels == {"dingtalk", "email", "wechat"}
            assert all(first_ledger["customer_name"] in t["content"] for t in tpl_data["templates"])

            csv_resp = await client.get(
                "/api/cockpit/receivables/export",
                params={"risk_pool": "overdue_mild"},
            )
            assert csv_resp.status_code == 200
            assert "text/csv" in csv_resp.headers["content-type"]
            csv_text = csv_resp.content.decode("utf-8")
            assert csv_text.startswith("\ufeff应收单号,订单号,发票号,")
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_receivables_actions_and_flags_write_and_cleanup() -> None:
    transport = httpx.ASGITransport(app=app)
    orig_row: dict | None = None
    created_action_ids: list[str] = []

    try:
        async with MainSessionLocal() as db:
            orig_map = (
                await db.execute(text("SELECT * FROM cockpit_ar_ledgers ORDER BY id ASC LIMIT 1"))
            ).mappings().one()
            orig_row = dict(orig_map)

        ledger_id = str(orig_row["id"])
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. POST /actions (remind + promised_date)
            act_resp = await client.post(
                f"/api/cockpit/receivables/ledgers/{ledger_id}/actions",
                json={
                    "action_type": "remind",
                    "promised_date": "2026-12-31",
                    "note": "pytest 自动化催收测试",
                },
            )
            assert act_resp.status_code == 200
            act_data = act_resp.json()["data"]
            created_action_ids.append(act_data["action"]["id"])
            assert act_data["action"]["action_type"] == "remind"
            assert act_data["action"]["operator_id"] == "dev-admin"
            assert act_data["ledger"]["remind_count"] == int(orig_row["remind_count"]) + 1
            assert act_data["ledger"]["promised_date"] == "2026-12-31"
            assert act_data["ledger"]["last_reminded_at"] is not None

            # 2. PATCH /flags + 自动留痕 note
            new_warranty = not bool(orig_row["is_warranty"])
            new_disputed = not bool(orig_row["is_disputed"])
            flag_resp = await client.patch(
                f"/api/cockpit/receivables/ledgers/{ledger_id}/flags",
                json={
                    "is_warranty": new_warranty,
                    "is_disputed": new_disputed,
                    "note": "pytest 状态标记变更留痕",
                },
            )
            assert flag_resp.status_code == 200
            flag_data = flag_resp.json()["data"]
            assert flag_data["ledger"]["is_warranty"] is new_warranty
            assert flag_data["ledger"]["is_disputed"] is new_disputed
            assert flag_data["action"] is not None
            created_action_ids.append(flag_data["action"]["id"])

            # 3. GET /ledgers/{ledger_id} 应能查到刚写入的 2 条跟进记录
            detail_resp = await client.get(f"/api/cockpit/receivables/ledgers/{ledger_id}")
            assert detail_resp.status_code == 200
            detail_actions = detail_resp.json()["data"]["actions"]
            assert len(detail_actions) >= 2
    finally:
        # 严格还原测试库，确保 cockpit_ar_actions 恢复为 0 行且 cockpit_ar_ledgers 恢复原值
        if orig_row is not None:
            async with MainSessionLocal() as db:
                for act_id in created_action_ids:
                    await db.execute(
                        text("DELETE FROM cockpit_ar_actions WHERE id = :id"),
                        {"id": act_id},
                    )
                await db.execute(
                    text(
                        """
                        UPDATE cockpit_ar_ledgers
                        SET is_warranty = :is_warranty,
                            is_disputed = :is_disputed,
                            risk_pool = :risk_pool,
                            promised_date = :promised_date,
                            assignee_user_id = :assignee_user_id,
                            remind_count = :remind_count,
                            last_reminded_at = :last_reminded_at,
                            updated_at = :updated_at
                        WHERE id = :id
                        """
                    ),
                    {
                        "id": orig_row["id"],
                        "is_warranty": orig_row["is_warranty"],
                        "is_disputed": orig_row["is_disputed"],
                        "risk_pool": orig_row["risk_pool"],
                        "promised_date": orig_row["promised_date"],
                        "assignee_user_id": orig_row["assignee_user_id"],
                        "remind_count": orig_row["remind_count"],
                        "last_reminded_at": orig_row["last_reminded_at"],
                        "updated_at": orig_row["updated_at"],
                    },
                )
                await db.commit()
                remaining_actions = (
                    await db.execute(text("SELECT COUNT(*) FROM cockpit_ar_actions"))
                ).scalar()
                assert remaining_actions == 0
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
