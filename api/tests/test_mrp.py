import httpx
import pytest
from sqlalchemy import text

from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app

_MRP_TABLES = (
    "mrp_bom_snapshots",
    "mrp_material_policies",
    "mrp_project_margins",
    "mrp_simulation_runs",
    "mrp_soft_reservations",
)


async def _snapshot_mrp_table_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    async with MainSessionLocal() as db:
        for table in _MRP_TABLES:
            counts[table] = int(
                (await db.execute(text(f"SELECT COUNT(*) FROM {table}"))).scalar() or 0
            )
    return counts


async def _assert_mrp_table_counts_clean(expected: dict[str, int]) -> None:
    async with MainSessionLocal() as db:
        for table, exp_cnt in expected.items():
            actual = int((await db.execute(text(f"SELECT COUNT(*) FROM {table}"))).scalar() or 0)
            assert actual == exp_cnt, f"Table {table} polluted: expected {exp_cnt}, got {actual}"


@pytest.mark.asyncio
async def test_mrp_overview_drilldown_bom_runs_and_exports() -> None:
    baseline = await _snapshot_mrp_table_counts()
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. overview（视角切换、分页、搜索防注入、排序白名单）
            ov = await client.get(
                "/api/mrp/overview",
                params={"perspective": "executive", "page": 1, "page_size": 5},
            )
            assert ov.status_code == 200
            ov_data = ov.json()["data"]
            assert ov_data["totalMatched"] > 0
            assert len(ov_data["rows"]) <= 5
            assert len(ov_data["recentRuns"]) > 0
            assert "executive" in ov_data["perspectiveCounts"]

            ov_sales = await client.get(
                "/api/mrp/overview",
                params={"perspective": "sales", "page": 1, "page_size": 5},
            )
            assert ov_sales.status_code == 200

            inj = await client.get(
                "/api/mrp/overview",
                params={"search": "' OR '1'='1"},
            )
            assert inj.status_code == 200
            assert inj.json()["data"]["totalMatched"] == 0

            bad_sort = await client.get(
                "/api/mrp/overview",
                params={"sort_by": "id; DROP TABLE mrp_project_margins;--"},
            )
            assert bad_sort.status_code == 422

            # 2. drilldown & 404
            first_key = ov_data["rows"][0]["targetKey"]
            dd = await client.get("/api/mrp/drilldown", params={"target_key": first_key})
            assert dd.status_code == 200
            assert dd.json()["data"]["project"]["targetKey"] == first_key

            dd_404 = await client.get(
                "/api/mrp/drilldown",
                params={"target_key": "NON_EXISTENT_PRJ_999999"},
            )
            assert dd_404.status_code == 404

            # 3. margins/export 流式 CSV
            exp = await client.get(
                "/api/mrp/margins/export",
                params={"search": first_key},
            )
            assert exp.status_code == 200
            assert "text/csv" in exp.headers["content-type"]
            assert exp.content.decode("utf-8").startswith("\ufeff项目标识,项目编码,")

            # 4. cache/refresh dry_run（只读校验不改库）
            ref = await client.post("/api/mrp/cache/refresh", json={"dry_run": True})
            assert ref.status_code == 200
            assert ref.json()["data"]["dryRun"] is True
            assert ref.json()["data"]["upsertedRows"] == 0

            # 5. bom-relations 分页与上限保护
            br_bad = await client.get("/api/mrp/bom-relations", params={"page_size": 500})
            assert br_bad.status_code == 422
            br = await client.get("/api/mrp/bom-relations", params={"page": 1, "page_size": 5})
            assert br.status_code == 200
            assert len(br.json()["data"]) <= 5

            # 6. bom-snapshots & diff
            snaps = await client.get("/api/mrp/bom-snapshots")
            assert snaps.status_code == 200
            snap_list = snaps.json()["data"]
            assert len(snap_list) == 1
            snap_id = snap_list[0]["id"]

            diff_resp = await client.get(
                "/api/mrp/bom-snapshots/diff",
                params={"base_snapshot_id": snap_id},
            )
            assert diff_resp.status_code == 200
            assert diff_resp.json()["data"]["baseSnapshotId"] == snap_id

            # 7. runs 列表、详情、404 及两类 CSV 导出
            runs_resp = await client.get("/api/mrp/runs")
            assert runs_resp.status_code == 200
            run_id = runs_resp.json()["data"][0]["id"]

            run_404 = await client.get("/api/mrp/runs/NON_EXISTENT_RUN_999")
            assert run_404.status_code == 404

            run_detail = await client.get(f"/api/mrp/runs/{run_id}")
            assert run_detail.status_code == 200
            ps_list = run_detail.json()["data"]["purchaseSuggestions"]
            assert len(ps_list) > 0

            run_csv = await client.get(f"/api/mrp/runs/{run_id}/export")
            assert run_csv.status_code == 200
            assert run_csv.content.decode("utf-8").startswith("\ufeff模拟编号,物料编码,")

            first_mat = ps_list[0]["materialCode"]
            src_csv = await client.get(
                f"/api/mrp/runs/{run_id}/materials/{first_mat}/sources/export"
            )
            assert src_csv.status_code == 200
            assert src_csv.content.decode("utf-8").startswith("\ufeff模拟编号,物料编码,")
    finally:
        await _assert_mrp_table_counts_clean(baseline)
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_mrp_write_lifecycles_with_zero_pollution() -> None:
    baseline = await _snapshot_mrp_table_counts()
    transport = httpx.ASGITransport(app=app)
    created_policy_id: str | None = None
    created_res_id: str | None = None
    created_snap_id: str | None = None
    created_run_id: str | None = None
    orig_archive_row: dict | None = None

    try:
        async with MainSessionLocal() as db:
            orig_pm = (
                await db.execute(
                    text(
                        "SELECT target_key, is_archived, archived_at, archive_note "
                        "FROM mrp_project_margins ORDER BY id ASC LIMIT 1"
                    )
                )
            ).mappings().one()
            orig_archive_row = dict(orig_pm)

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Policies CRUD + infer (dry_run)
            p_infer = await client.post(
                "/api/mrp/policies/infer",
                json={"dry_run": True, "limit": 5},
            )
            assert p_infer.status_code == 200
            assert p_infer.json()["data"]["dryRun"] is True
            assert p_infer.json()["data"]["appliedCount"] == 0

            p_create = await client.post(
                "/api/mrp/policies",
                json={
                    "materialCode": "PYTEST_MAT_001",
                    "materialName": "测试物料",
                    "isDedicated": True,
                    "moq": 10,
                    "mpq": 5,
                    "defaultUnitPrice": 25.5,
                },
            )
            assert p_create.status_code == 200
            created_policy_id = p_create.json()["data"]["id"]

            p_upd = await client.patch(
                f"/api/mrp/policies/{created_policy_id}",
                json={"moq": 20, "notes": "updated"},
            )
            assert p_upd.status_code == 200
            assert p_upd.json()["data"]["moq"] == 20.0

            p_del = await client.delete(f"/api/mrp/policies/{created_policy_id}")
            assert p_del.status_code == 200
            created_policy_id = None

            # 2. Soft Reservations CRUD
            r_create = await client.post(
                "/api/mrp/reservations",
                json={
                    "projectCode": "PYTEST_PRJ",
                    "materialCode": "PYTEST_MAT_001",
                    "reservedQty": 12.5,
                    "priority": 10,
                },
            )
            assert r_create.status_code == 200
            created_res_id = r_create.json()["data"]["id"]

            r_upd = await client.patch(
                f"/api/mrp/reservations/{created_res_id}",
                json={"reservedQty": 15.0, "status": "released"},
            )
            assert r_upd.status_code == 200
            assert r_upd.json()["data"]["status"] == "released"

            r_del = await client.delete(f"/api/mrp/reservations/{created_res_id}")
            assert r_del.status_code == 200
            created_res_id = None

            # 3. Project Archive & Restore
            tk = str(orig_archive_row["target_key"])
            arch = await client.post(
                f"/api/mrp/projects/{tk}/archive",
                json={"archived": True, "archive_note": "pytest归档测试"},
            )
            assert arch.status_code == 200
            assert arch.json()["data"]["isArchived"] is True

            batch_unarch = await client.post(
                "/api/mrp/projects/archive-batch",
                json={"target_keys": [tk], "archived": False},
            )
            assert batch_unarch.status_code == 200
            assert batch_unarch.json()["data"]["updatedCount"] == 1

            # 4. BOM Snapshot Create & Diff
            s_create = await client.post(
                "/api/mrp/bom-snapshots",
                json={
                    "parentMaterialCode": "PYTEST_PARENT_001",
                    "versionLabel": "V-TEST",
                    "lines": [
                        {
                            "componentCode": "C001",
                            "componentName": "测试子件",
                            "unitQty": 3,
                            "unitPrice": 10.0,
                        }
                    ],
                },
            )
            assert s_create.status_code == 200
            created_snap_id = s_create.json()["data"]["id"]
            assert s_create.json()["data"]["totalEstimatedCost"] == 30.0

            # 5. MRP Simulation Run
            sim = await client.post(
                "/api/mrp/simulate",
                json={
                    "title": "pytest模拟测试",
                    "demandScope": "project",
                    "targetCode": "IMX2601AHPN-M5XM2",
                    "marginRedlinePct": 18.0,
                    "laborOverheadPct": 8.0,
                    "freightAmount": 100.0,
                },
            )
            assert sim.status_code == 200
            created_run_id = sim.json()["data"]["run"]["id"]
            assert sim.json()["data"]["run"]["demandScope"] == "project"
    finally:
        async with MainSessionLocal() as db:
            if created_policy_id:
                await db.execute(
                    text("DELETE FROM mrp_material_policies WHERE id = :id"),
                    {"id": created_policy_id},
                )
            if created_res_id:
                await db.execute(
                    text("DELETE FROM mrp_soft_reservations WHERE id = :id"),
                    {"id": created_res_id},
                )
            if created_snap_id:
                await db.execute(
                    text("DELETE FROM mrp_bom_snapshots WHERE id = :id"),
                    {"id": created_snap_id},
                )
            if created_run_id:
                await db.execute(
                    text("DELETE FROM mrp_simulation_runs WHERE id = :id"),
                    {"id": created_run_id},
                )
            if orig_archive_row is not None:
                await db.execute(
                    text(
                        """
                        UPDATE mrp_project_margins
                        SET is_archived = :is_archived,
                            archived_at = :archived_at,
                            archive_note = :archive_note
                        WHERE target_key = :target_key
                        """
                    ),
                    orig_archive_row,
                )
            await db.commit()
        await _assert_mrp_table_counts_clean(baseline)
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
