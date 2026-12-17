import zlib
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.services import sync_service
from app.sync import ys_sync
from app.sync.ys_sync import (
    YsMirrorSyncRunner,
    compute_watermark_diff,
    encode_slice_marker,
    parse_full_marker,
    parse_slice_marker,
    redact_sensitive,
    utc_now_naive,
)


def test_slice_marker_and_token_redaction_helpers() -> None:
    legacy = parse_slice_marker("2026-12-10 11:38:51|2026-05|0")
    assert legacy is not None
    assert legacy["month"] == "2026-05"
    assert legacy["legacy"] is True

    encoded = encode_slice_marker("2026-12-17 11:00:00", "2026-05", 2)
    assert len(encoded) <= 32
    assert encoded.startswith("S|")
    parsed = parse_slice_marker(encoded)
    assert parsed is not None and parsed["legacy"] is False
    assert parsed["empty_streak"] == 2

    assert parse_full_marker("F|2026-12-17 01:02:03") is not None
    assert parse_full_marker("inc|2026-12-17 01:02:03|2") is None
    assert "access_token=***" in redact_sensitive("https://host/api?access_token=secret123&x=1")
    assert "secret123" not in redact_sensitive("https://host/api?access_token=secret123&x=1")


def test_compute_watermark_diff_states() -> None:
    backfilling = compute_watermark_diff(
        domain="mfg_bom",
        mode="live",
        record_count=171066,
        remote_total=181182,
        doc_count=2290,
        backfill_done=False,
        backfill_next_page=541,
        backfill_started_at="2026-12-10 11:38:51|2026-05|0",
        api_style="paged",
        status="running",
    )
    assert backfilling["diff_state"] == "backfilling"
    pending = compute_watermark_diff(
        domain="mfg_bom",
        mode="live",
        record_count=171066,
        remote_total=181182,
        doc_count=2290,
        backfill_done=False,
        backfill_next_page=541,
        backfill_started_at="2026-12-10 11:38:51|2026-05|0",
        api_style="paged",
        status="failed",
        last_error="boom",
    )
    assert pending["diff_state"] == "backfill_pending"
    assert pending["recommended_mode"] == "diff"
    assert "未运行" in pending["sync_hint"]
    over_reconciled = compute_watermark_diff(
        domain="mfg_bom",
        mode="live",
        record_count=217546,
        remote_total=181855,
        doc_count=2290,
        backfill_done=True,
        backfill_next_page=1,
        backfill_started_at="R|20261217060000|181855",
        api_style="paged",
        slice_capable=True,
    )
    assert over_reconciled["diff_state"] == "count_mismatch"
    assert over_reconciled["recommended_mode"] == "none"
    assert backfilling["current_slice_month"] == "2026-05"
    assert backfilling["recommended_mode"] == "none"

    missing = compute_watermark_diff(
        domain="sales_order",
        mode="live",
        record_count=100,
        remote_total=120,
        doc_count=100,
        backfill_done=True,
        backfill_next_page=1,
        backfill_started_at=None,
        api_style="paged",
    )
    assert missing["diff_state"] == "missing"
    assert missing["diff_rows"] == 20

    extra = compute_watermark_diff(
        domain="sales_order",
        mode="live",
        record_count=120,
        remote_total=100,
        doc_count=110,
        backfill_done=True,
        backfill_next_page=1,
        backfill_started_at=None,
        api_style="paged",
    )
    assert extra["diff_state"] == "extra"
    assert extra["diff_rows"] == -20

    doc_expanded = compute_watermark_diff(
        domain="fin_gl_voucher",
        mode="live",
        record_count=599,
        remote_total=271,
        doc_count=271,
        backfill_done=True,
        backfill_next_page=1,
        backfill_started_at=None,
        api_style="voucher_pager",
    )
    assert doc_expanded["diff_state"] == "aligned"

    unsupported = compute_watermark_diff(
        domain="unknown_unit",
        mode="live",
        record_count=1,
        remote_total=None,
        doc_count=1,
        backfill_done=True,
        backfill_next_page=1,
        backfill_started_at=None,
        api_style="",
    )
    assert unsupported["diff_state"] == "unsupported"
    assert unsupported["recommended_mode"] == "none"


@pytest.mark.asyncio
async def test_live_partial_backfill_and_resume_not_fooled_by_local_count() -> None:
    domain = "pytest_live_control"
    old_enabled, old_mode = settings.YS_SYNC_ENABLED, settings.YS_SYNC_MODE
    ys_sync.UNIT_API_CONFIG_MAP[domain] = {"path": "/tmp", "style": "paged"}
    settings.YS_SYNC_ENABLED = True
    settings.YS_SYNC_MODE = "live"
    marker_start = (utc_now_naive() - timedelta(seconds=120)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        async with MainSessionLocal() as db:
            await _cleanup_domain(db, domain)
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_unit_configs (
                        id, auto_sync_enabled, interval_minutes, backfill_next_page,
                        backfill_done, backfill_started_at, updated_at
                    ) VALUES (:d, false, 60, 1, false, :marker, :now)
                    """
                ),
                {"d": domain, "marker": f"F|{marker_start}", "now": utc_now_naive()},
            )
            # 预留两条本地数据，其中一条属于已删单（旧 synced_at 应被全量对账软删）
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, synced_at
                    ) VALUES
                    (:id1, 'misc', :d, 'page1::L1', 'page1', 'L1', 'DOC1', '2026-12-17 01:00:00', '1', 1, 2, false, :now),
                    (:id2, 'misc', :d, 'stale::L1', 'stale', 'L1', 'OLD', '2026-12-01 01:00:00', '1', 1, 2, false, :old)
                    """
                ),
                {
                    "id1": f"ysr-test-{domain}-1",
                    "id2": f"ysr-test-{domain}-2",
                    "d": domain,
                    "now": utc_now_naive(),
                    "old": utc_now_naive() - timedelta(days=1),
                },
            )
            await db.commit()

            runner = YsMirrorSyncRunner(mode="live", qps_limit=10)
            calls: list[int] = []

            async def fake_fetch(client, domain_arg, page, **kwargs):
                calls.append(page)
                if page == 1:
                    return {
                        "page": 1,
                        "records": [
                            {
                                "row_uid": "page1::L1",
                                "doc_id": "page1",
                                "line_id": "L1",
                                "doc_code": "DOC1",
                                "pubts": "2026-12-17 01:00:00",
                                "qty": 1,
                                "amount": 2,
                            }
                        ],
                        "has_more": True,
                        "cursor": "2026-12-17 01:00:00",
                        "remote_total": 2,
                        "page_count": 2,
                        "remote_page_size": 100,
                        "mode": "live",
                    }
                return {
                    "page": 2,
                    "records": [
                        {
                            "row_uid": "page2::L1",
                            "doc_id": "page2",
                            "line_id": "L1",
                            "doc_code": "DOC2",
                            "pubts": "2026-12-17 02:00:00",
                            "qty": 1,
                            "amount": 2,
                        }
                    ],
                    "has_more": False,
                    "cursor": "2026-12-17 02:00:00",
                    "remote_total": 2,
                    "page_count": 2,
                    "remote_page_size": 100,
                    "mode": "live",
                }

            runner.fetch_page = fake_fetch  # type: ignore[method-assign]

            # 第一轮仅允许 1 页：必须标记 partial 且保留断点，即使本地行数已多于远端也不能误判成功
            first = await runner.run_unit_sync(db, domain=domain, sync_strategy="diff", max_pages=1)
            assert first["has_more"] is True
            assert first["synced_pages"] == 1
            lock_k1 = zlib.crc32(f"ys-sync:{domain}".encode()) & 0x7FFFFFFF
            held_locks = int(
                (
                    await db.execute(
                        text(
                            "SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory' "
                            "AND classid = :k1 AND objid = :k2"
                        ),
                        {"k1": lock_k1, "k2": 0x5953},
                    )
                ).scalar()
                or 0
            )
            # 回归：会话级 advisory lock 必须在连接归还连接池前释放，否则后续周期会永久拿到 running 而卡死
            assert held_locks == 0
            wm_first = (
                await db.execute(
                    text("SELECT status FROM sync_ys_watermarks WHERE domain = :d"),
                    {"d": domain},
                )
            ).scalar()
            assert wm_first == "partial"
            uc_first = (
                (
                    await db.execute(
                        text(
                            "SELECT backfill_done, backfill_next_page FROM sync_ys_unit_configs WHERE id = :d"
                        ),
                        {"d": domain},
                    )
                )
                .mappings()
                .one()
            )
            assert uc_first["backfill_done"] is False
            assert uc_first["backfill_next_page"] == 2

            # 第二轮从第 2 页续拉完成：软删旧行、游标推进、回填完成
            second = await runner.run_unit_sync(
                db, domain=domain, sync_strategy="diff", max_pages=5
            )
            assert second["has_more"] is False
            assert second["local_total"] == 2
            assert calls == [1, 2]
            wm_second = (
                (
                    await db.execute(
                        text(
                            "SELECT status, record_count, cursor FROM sync_ys_watermarks WHERE domain = :d"
                        ),
                        {"d": domain},
                    )
                )
                .mappings()
                .one()
            )
            assert wm_second["status"] == "succeeded"
            assert wm_second["record_count"] == 2
            assert wm_second["cursor"]
            uc_second = (
                (
                    await db.execute(
                        text(
                            "SELECT backfill_done, backfill_next_page, backfill_started_at "
                            "FROM sync_ys_unit_configs WHERE id = :d"
                        ),
                        {"d": domain},
                    )
                )
                .mappings()
                .one()
            )
            assert uc_second["backfill_done"] is True
            assert uc_second["backfill_next_page"] == 1
            assert uc_second["backfill_started_at"] is None
            stale_status = (
                await db.execute(
                    text(
                        "SELECT status FROM sync_ys_records "
                        "WHERE unit_key = :d AND row_uid = 'stale::L1'"
                    ),
                    {"d": domain},
                )
            ).scalar()
            assert stale_status == "DELETED"
            await _cleanup_domain(db, domain)
    finally:
        ys_sync.UNIT_API_CONFIG_MAP.pop(domain, None)
        settings.YS_SYNC_ENABLED = old_enabled
        settings.YS_SYNC_MODE = old_mode
        await main_engine.dispose()


async def _cleanup_domain(db, domain: str) -> None:
    for sql in (
        "DELETE FROM sync_ys_records WHERE unit_key = :d",
        "DELETE FROM sync_ys_watermarks WHERE domain = :d",
        "DELETE FROM sync_ys_logs WHERE domain = :d",
        "DELETE FROM sync_ys_unit_configs WHERE id = :d",
    ):
        await db.execute(text(sql), {"d": domain})
    await db.commit()


@pytest.mark.asyncio
async def test_slice_backfill_explicit_range_and_incremental_after_confirm() -> None:
    domain = "pytest_slice_control"
    old_enabled, old_mode = settings.YS_SYNC_ENABLED, settings.YS_SYNC_MODE
    ys_sync.UNIT_API_CONFIG_MAP[domain] = {
        "path": "/tmp",
        "style": "paged",
        "slice_backfill_by_month": True,
    }
    ys_sync.UNIT_UPSTREAM_DEPS[domain] = ("sales_order",)
    settings.YS_SYNC_ENABLED = True
    settings.YS_SYNC_MODE = "live"
    try:
        async with MainSessionLocal() as db:
            await _cleanup_domain(db, domain)
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_unit_configs (
                        id, auto_sync_enabled, interval_minutes, backfill_next_page,
                        backfill_done, remote_total, backfill_started_at, extra_params, updated_at
                    ) VALUES (:d, false, 60, 1, true, 2, 'R|20261217000000|2', NULL, :now)
                    """
                ),
                {"d": domain, "now": utc_now_naive()},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, synced_at
                    ) VALUES (
                        :id, 'misc', :d, 'm1::L1', 'm1', 'L1', 'M1',
                        '2026-05-15 00:00:00', '1', 1, 2, false, :now
                    )
                    """
                ),
                {"id": f"ysr-test-{domain}-1", "d": domain, "now": utc_now_naive()},
            )
            await db.commit()

            runner = YsMirrorSyncRunner(mode="live", qps_limit=10)
            calls: list[dict] = []

            async def fake_fetch(client, domain_arg, page, **kwargs):
                calls.append({"page": page, **kwargs})
                return {
                    "page": page,
                    "records": [
                        {
                            "row_uid": "m1::L1",
                            "doc_id": "m1",
                            "line_id": "L1",
                            "doc_code": "M1",
                            "pubts": "2026-05-15 00:00:00",
                            "qty": 1,
                            "amount": 2,
                        }
                    ],
                    "has_more": False,
                    "cursor": "2026-05-15 00:00:00",
                    "remote_total": None,
                    "page_count": 1,
                    "remote_page_size": 100,
                    "mode": "live",
                }

            runner.fetch_page = fake_fetch  # type: ignore[method-assign]

            async def fake_probe(client, domain_arg):
                return 2

            runner.probe_remote_total = fake_probe  # type: ignore[method-assign]

            result = await runner.run_unit_sync(
                db,
                domain=domain,
                sync_strategy="full",
                slice_start_month="2026-05",
                slice_end_month="2026-05",
            )
            assert result["status"] == "succeeded"
            assert len(calls) == 1
            assert calls[0]["pubts_start"] == "2026-05-01 00:00:00"
            assert calls[0]["pubts_end_lt"] == "2026-06-01 00:00:00"
            uc = (
                (
                    await db.execute(
                        text(
                            "SELECT backfill_done, extra_params, backfill_started_at "
                            "FROM sync_ys_unit_configs WHERE id = :d"
                        ),
                        {"d": domain},
                    )
                )
                .mappings()
                .one()
            )
            assert uc["backfill_done"] is True
            assert uc["extra_params"] is None or "slice_range" not in str(uc["extra_params"])

            calls.clear()
            result2 = await runner.run_unit_sync(db, domain=domain, sync_strategy="incremental")
            assert result2["status"] == "succeeded"
            assert len(calls) >= 1
            assert all(c.get("pubts_start") is None for c in calls)
            await _cleanup_domain(db, domain)
    finally:
        ys_sync.UNIT_API_CONFIG_MAP.pop(domain, None)
        ys_sync.UNIT_UPSTREAM_DEPS.pop(domain, None)
        settings.YS_SYNC_ENABLED = old_enabled
        settings.YS_SYNC_MODE = old_mode
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_auto_confirm_stops_full_slice_when_covered_and_upstream_done() -> None:
    domain = "pytest_slice_auto"
    old_enabled, old_mode = settings.YS_SYNC_ENABLED, settings.YS_SYNC_MODE
    ys_sync.UNIT_API_CONFIG_MAP[domain] = {
        "path": "/tmp",
        "style": "paged",
        "slice_backfill_by_month": True,
    }
    ys_sync.UNIT_UPSTREAM_DEPS[domain] = ("sales_order",)
    settings.YS_SYNC_ENABLED = True
    settings.YS_SYNC_MODE = "live"
    try:
        async with MainSessionLocal() as db:
            await _cleanup_domain(db, domain)
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_unit_configs (
                        id, auto_sync_enabled, interval_minutes, backfill_next_page,
                        backfill_done, remote_total, backfill_started_at,
                        extra_params, updated_at
                    ) VALUES (
                        :d, false, 60, 9, false, 1, 'S|2026-12-17 00:00:00|2026-05|0',
                        '{"slice_range": {"start": "2026-05", "end": "2026-05"}}', :now
                    )
                    """
                ),
                {"d": domain, "now": utc_now_naive()},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, synced_at
                    ) VALUES (
                        :id, 'misc', :d, 'auto1::L1', 'auto1', 'L1', 'AUTO1',
                        '2026-12-01 00:00:00', '1', 1, 2, false, :now
                    )
                    """
                ),
                {"id": f"ysr-test-{domain}-1", "d": domain, "now": utc_now_naive()},
            )
            await db.commit()

            runner = YsMirrorSyncRunner(mode="live", qps_limit=10)
            calls: list[dict] = []

            async def fake_fetch(client, domain_arg, page, **kwargs):
                calls.append({"page": page, **kwargs})
                return {
                    "page": page,
                    "records": [],
                    "has_more": False,
                    "cursor": "2026-12-17 00:00:00",
                    "remote_total": None,
                    "page_count": 1,
                    "remote_page_size": 100,
                    "mode": "live",
                }

            runner.fetch_page = fake_fetch  # type: ignore[method-assign]

            async def fake_probe(client, domain_arg):
                return 1

            runner.probe_remote_total = fake_probe  # type: ignore[method-assign]
            result = await runner.run_unit_sync(db, domain=domain, sync_strategy="diff")
            assert result["status"] == "succeeded"
            assert "自动确认完成" in result["message"]
            assert all(c.get("pubts_start") is None for c in calls)
            uc = (
                (
                    await db.execute(
                        text(
                            "SELECT backfill_done, backfill_started_at, extra_params "
                            "FROM sync_ys_unit_configs WHERE id = :d"
                        ),
                        {"d": domain},
                    )
                )
                .mappings()
                .one()
            )
            assert uc["backfill_done"] is True
            assert uc["extra_params"] is None or "slice_range" not in str(uc["extra_params"])
            await _cleanup_domain(db, domain)
    finally:
        ys_sync.UNIT_API_CONFIG_MAP.pop(domain, None)
        ys_sync.UNIT_UPSTREAM_DEPS.pop(domain, None)
        settings.YS_SYNC_ENABLED = old_enabled
        settings.YS_SYNC_MODE = old_mode
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_confirm_unit_backfill_marks_done_clears_slice_range() -> None:
    domain = "pytest_confirm_control"
    async with MainSessionLocal() as db:
        await _cleanup_domain(db, domain)
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_unit_configs (
                    id, auto_sync_enabled, interval_minutes, backfill_next_page,
                    backfill_done, remote_total, backfill_started_at,
                    extra_params, updated_at
                ) VALUES (
                    :d, false, 60, 9, false, 5, 'S|2026-12-17 00:00:00|2026-05|0',
                    '{"slice_range": {"start": "2026-05", "end": "2026-05"}, "note": "keep"}',
                    :now
                )
                """
            ),
            {"d": domain, "now": utc_now_naive()},
        )
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_watermarks (
                    id, domain, domain_title, sync_mode, status, record_count, created_at, updated_at
                ) VALUES (:id, :d, 'tmp', 'live', 'running', 1, :now, :now)
                """
            ),
            {"id": f"wm-{domain}", "d": domain, "now": utc_now_naive()},
        )
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_records (
                    id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                    pubts, status, qty, amount, is_mock, synced_at
                ) VALUES (
                    :id, 'misc', :d, 'c1::L1', 'c1', 'L1', 'C1',
                    '2026-12-01 00:00:00', '1', 1, 2, false, :now
                )
                """
            ),
            {"id": f"ysr-test-{domain}-1", "d": domain, "now": utc_now_naive()},
        )
        await db.commit()
        res = await sync_service.confirm_unit_backfill(db, domain, operator_id="tester")
        assert res["backfill_done"] is True
        assert res["local_total"] == 1
        assert res["remote_total"] == 5
        uc = (
            (
                await db.execute(
                    text(
                        "SELECT backfill_done, backfill_next_page, backfill_started_at, extra_params "
                        "FROM sync_ys_unit_configs WHERE id = :d"
                    ),
                    {"d": domain},
                )
            )
            .mappings()
            .one()
        )
        assert uc["backfill_done"] is True
        assert uc["backfill_next_page"] == 1
        assert str(uc["backfill_started_at"] or "").startswith("R|")
        assert "slice_range" not in str(uc["extra_params"] or "")
        assert "keep" in str(uc["extra_params"] or "")
        wm = (
            (
                await db.execute(
                    text("SELECT status, cursor FROM sync_ys_watermarks WHERE domain = :d"),
                    {"d": domain},
                )
            )
            .mappings()
            .one()
        )
        assert wm["status"] == "succeeded"
        assert wm["cursor"]
        await _cleanup_domain(db, domain)
