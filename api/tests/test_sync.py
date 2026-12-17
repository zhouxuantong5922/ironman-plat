import asyncio

import httpx
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app
from app.sync.worker import run_worker_once
from app.sync.ys_sync import (
    SYNC_CIRCUIT_BREAKER_DETAIL,
    AsyncQpsLimiter,
    YonSuiteTokenManager,
    request_with_retry,
)


@pytest.mark.asyncio
async def test_circuit_breaker_blocks_writes_and_allows_readonly_governance() -> None:
    orig_enabled = settings.YS_SYNC_ENABLED
    settings.YS_SYNC_ENABLED = False
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. 所有外部拉取/触发接口必须返回 HTTP 403
            for method, path, body in (
                ("POST", "/api/sync/trigger/sales_order", {"mode": "incremental"}),
                ("POST", "/api/sync/units/sales_order/trigger", {"mode": "incremental"}),
                ("POST", "/api/sync/backfill-jobs/start", {"unit_key": "sales_order"}),
                ("POST", "/api/sync/backfill-jobs/nonexistent-job/retry", None),
            ):
                resp = await client.request(method, path, json=body)
                assert resp.status_code == 403, f"Expected 403 for {path}, got {resp.status_code}"
                assert SYNC_CIRCUIT_BREAKER_DETAIL in resp.json()["detail"]

            # 2. Worker 调度在 YS_SYNC_ENABLED=False 时必须直接跳过
            worker_res = await run_worker_once()
            assert worker_res["skipped"] is True
            assert worker_res["processed_units"] == []

            # 3. 只读治理接口在 YS_SYNC_ENABLED=False 时必须全部返回 HTTP 200
            st = await client.get("/api/sync/status")
            assert st.status_code == 200
            st_body = st.json()
            assert st_body["enabled"] is False
            assert st_body["node_env"] == settings.NODE_ENV
            assert st_body["summary"]["records_count"] > 0

            for ro_path in (
                "/api/sync/watermarks",
                "/api/sync/unit-configs",
                "/api/sync/settings",
                "/api/sync/logs?page=1&page_size=5",
                "/api/sync/anomalies?page=1&page_size=5",
                "/api/sync/backfill-jobs?limit=5",
                "/api/sync/records?unit_key=sales_order&page=1&page_size=5",
                "/api/sync/org-members?page=1&page_size=5",
                "/api/sync/topology",
                "/api/sync/join-export/presets",
            ):
                r = await client.get(ro_path)
                assert r.status_code == 200, f"Expected 200 for GET {ro_path}, got {r.status_code}"

            # 4. 流式 CSV 联表导出（限定单项目快速验证）
            preview_resp = await client.post(
                "/api/sync/join-export/preview",
                json={
                    "preset": "sales_order_bom",
                    "projectCode": "IMX2511SHHC-SLML",
                    "partSize": 1000,
                },
            )
            assert preview_resp.status_code == 200
            assert "total_rows" in preview_resp.json()["data"]

            dl_resp = await client.get(
                "/api/sync/join-export/download",
                params={
                    "preset": "sales_order_bom",
                    "projectCode": "IMX2511SHHC-SLML",
                    "part": 1,
                    "partSize": 100,
                },
            )
            assert dl_resp.status_code == 200
            assert "text/csv" in dl_resp.headers["content-type"]
            csv_text = dl_resp.content.decode("utf-8")
            assert csv_text.startswith("\ufeff累计预收款开票金额,订单状态,单据日期,")
            assert ",单据编号," in csv_text
            assert ",BOM匹配方式," in csv_text

            # 5. 多卷生成任务与关联差异核对文件下载测试
            job_resp = await client.post(
                "/api/sync/join-export/jobs",
                json={
                    "preset": "sales_order_bom",
                    "dateFrom": "2026-12-01",
                    "dateTo": "2026-12-10",
                    "partSize": 500,
                },
            )
            assert job_resp.status_code == 200
            job_id = job_resp.json()["data"]["job_id"]

            job_data = None
            for _ in range(40):
                poll_resp = await client.get(f"/api/sync/join-export/jobs/{job_id}")
                assert poll_resp.status_code == 200
                job_data = poll_resp.json()["data"]
                if job_data["status"] in ("completed", "failed"):
                    break
                await asyncio.sleep(0.1)

            assert job_data is not None
            assert job_data["status"] == "completed"
            assert job_data["column_count"] == 71
            assert job_data["reconciliation"]["unique_order_count"] >= 0
            vol_files = [f for f in job_data["files"] if f["kind"] == "volume"]
            if job_data["total_rows"] > 0:
                assert len(vol_files) >= 1
                f_resp = await client.get(
                    f"/api/sync/join-export/jobs/{job_id}/files/{vol_files[0]['file_key']}"
                )
                assert f_resp.status_code == 200
                assert f_resp.content.decode("utf-8").startswith(
                    "\ufeff累计预收款开票金额,订单状态,单据日期,"
                )
    finally:
        settings.YS_SYNC_ENABLED = orig_enabled
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_records_pagination_cap_protection() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            too_large = await client.get("/api/sync/records", params={"page": 1, "page_size": 500})
            assert too_large.status_code == 422

            invalid_page = await client.get("/api/sync/records", params={"page": 0, "page_size": 10})
            assert invalid_page.status_code == 422

            valid = await client.get(
                "/api/sync/records",
                params={"unit_key": "sales_order", "page": 1, "page_size": 5},
            )
            assert valid.status_code == 200
            body = valid.json()
            assert body["meta"]["page"] == 1
            assert body["meta"]["page_size"] == 5
            assert len(body["data"]) <= 5
            assert all(item["raw_payload"] is None for item in body["data"])
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_mock_mode_trigger_and_backfill_end_to_end() -> None:
    orig_enabled = settings.YS_SYNC_ENABLED
    orig_mode = settings.YS_SYNC_MODE
    test_domain = "pytest_mock_unit"
    created_job_id: str | None = None

    settings.YS_SYNC_ENABLED = True
    settings.YS_SYNC_MODE = "mock"
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            trig = await client.post(
                f"/api/sync/trigger/{test_domain}",
                json={"mode": "incremental", "maxPages": 1},
            )
            assert trig.status_code == 200
            trig_body = trig.json()
            assert trig_body["domain"] == test_domain
            assert trig_body["mode"] == "mock"
            assert trig_body["upserted_rows"] >= 1
            assert trig_body["status"] == "succeeded"

            bf = await client.post(
                "/api/sync/backfill-jobs/start",
                json={
                    "unit_key": test_domain,
                    "start_time": "2026-12-01",
                    "end_time": "2026-12-15",
                    "pages_per_cycle": 1,
                },
            )
            assert bf.status_code == 200
            bf_data = bf.json()["data"]
            created_job_id = bf_data["id"]
            assert bf_data["status"] == "completed"
            assert bf_data["current_unit_key"] == test_domain
            assert bf_data["total_fetched"] >= 1
    finally:
        settings.YS_SYNC_ENABLED = orig_enabled
        settings.YS_SYNC_MODE = orig_mode
        # 清理本用例写入的 mock 临时记录，保持测试库干净
        async with MainSessionLocal() as db:
            await db.execute(
                text("DELETE FROM sync_ys_records WHERE unit_key = :u"),
                {"u": test_domain},
            )
            await db.execute(
                text("DELETE FROM sync_ys_watermarks WHERE domain = :u"),
                {"u": test_domain},
            )
            await db.execute(
                text("DELETE FROM sync_ys_logs WHERE domain = :u"),
                {"u": test_domain},
            )
            if created_job_id:
                await db.execute(
                    text("DELETE FROM sync_ys_backfill_jobs WHERE id = :id"),
                    {"id": created_job_id},
                )
            await db.commit()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_qps_limiter_and_retry_backoff_and_token_cache() -> None:
    # 1. QPS 限流器间隔验证（qps=2 => min_interval=0.5s）
    clock = [10.0]

    async def fake_sleep(sec: float) -> None:
        clock[0] += sec

    limiter = AsyncQpsLimiter(2, clock_fn=lambda: clock[0], sleep_fn=fake_sleep)
    await limiter.acquire()
    clock[0] += 0.1  # 仅经过 0.1s，小于 0.5s
    await limiter.acquire()
    assert len(limiter.sleep_calls) == 1
    assert pytest.approx(limiter.sleep_calls[0], abs=1e-6) == 0.4

    # 2. HTTP 429 + 503 指数退避重试验证
    attempts = {"count": 0}
    sleeps: list[float] = []

    async def record_sleep(sec: float) -> None:
        sleeps.append(sec)

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        if attempts["count"] == 2:
            return httpx.Response(503, json={"message": "temporary unavailable"})
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        resp = await request_with_retry(
            client,
            "GET",
            "https://mock.yonyou.local/test",
            max_retries=3,
            base_backoff=0.25,
            sleep_fn=record_sleep,
        )
        assert resp.status_code == 200
        assert attempts["count"] == 3
        assert sleeps == [1.0, 0.5]

    # 3. 400 非重试状态码快速失败
    bad_attempts = {"count": 0}

    def bad_handler(request: httpx.Request) -> httpx.Response:
        bad_attempts["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_handler)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await request_with_retry(
                client,
                "GET",
                "https://mock.yonyou.local/bad",
                max_retries=3,
                sleep_fn=record_sleep,
            )
        assert bad_attempts["count"] == 1

    # 4. Token 缓存与到期前自动续期验证
    orig_base = settings.YS_BASE_URL
    orig_key = settings.YS_APP_KEY
    orig_secret = settings.YS_APP_SECRET
    settings.YS_BASE_URL = "https://mock.yonyou.local"
    settings.YS_APP_KEY = "test-key"
    settings.YS_APP_SECRET = "test-secret"
    token_calls = {"count": 0}
    t_clock = [1000.0]

    def token_handler(request: httpx.Request) -> httpx.Response:
        token_calls["count"] += 1
        return httpx.Response(
            200,
            json={"data": {"access_token": f"tok-{token_calls['count']}", "expire": 300}},
        )

    try:
        mgr = YonSuiteTokenManager(clock_fn=lambda: t_clock[0], refresh_margin_seconds=60.0)
        async with httpx.AsyncClient(transport=httpx.MockTransport(token_handler)) as client:
            t1 = await mgr.get_token(client, mode="live")
            t2 = await mgr.get_token(client, mode="live")
            assert t1 == "tok-1" and t2 == "tok-1" and token_calls["count"] == 1
            t_clock[0] += 250.0  # 进入到期前 60s 缓冲窗口，触发续期
            t3 = await mgr.get_token(client, mode="live")
            assert t3 == "tok-2" and token_calls["count"] == 2
    finally:
        settings.YS_BASE_URL = orig_base
        settings.YS_APP_KEY = orig_key
        settings.YS_APP_SECRET = orig_secret
