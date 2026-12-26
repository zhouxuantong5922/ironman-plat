import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.services import reconcile_service
from app.sync import table_registry, ys_sync
from app.sync.table_registry import (
    FreezeCondition,
    KeyExtractRule,
    ReconcileRule,
    TableSyncMeta,
    TerminalCondition,
    compute_record_keys,
    get_table_meta,
)
from app.sync.ys_sync import YsMirrorSyncRunner, utc_now_naive


def test_registry_bom_metadata_and_keys() -> None:
    meta = get_table_meta("mfg_bom")
    assert meta.sync_category == "anchor_driven"
    assert meta.upstream_anchor_table == "sales_order"
    assert meta.anchor_filter_enabled is True
    assert meta.freeze_condition is not None
    assert meta.freeze_condition.upstream_unit == "sales_order"
    assert meta.freeze_condition.terminal_when[0].field == "statusCode"
    assert "ENDORDER" in meta.freeze_condition.terminal_when[0].values
    assert meta.reconcile.enabled is True
    biz, anchor = compute_record_keys(
        "mfg_bom",
        {
            "productId": 1001,
            "productCode": "imx-001",
            "bomId": 2001,
            "versionCode": "1.03",
            "bomComponent_productCode": " c01 ",
        },
    )
    assert biz == "2001|1.03|C01"
    assert anchor == "1001|IMX-001"
    so_biz, so_anchor = compute_record_keys(
        "sales_order",
        {"productId": 1001, "productCode": "imx-001", "orderId": 7, "orderDetailId": 8},
    )
    assert so_biz == "7|8"
    assert so_anchor == anchor


async def _cleanup(db, *unit_keys: str) -> None:
    for unit in unit_keys:
        await db.execute(text("DELETE FROM sync_ys_records WHERE unit_key = :u"), {"u": unit})
        await db.execute(text("DELETE FROM sync_ys_watermarks WHERE domain = :u"), {"u": unit})
        await db.execute(text("DELETE FROM sync_ys_logs WHERE domain = :u"), {"u": unit})
        await db.execute(text("DELETE FROM sync_ys_unit_configs WHERE id = :u"), {"u": unit})
        await db.execute(
            text("DELETE FROM sync_ys_reconcile_logs WHERE unit_key = :u"), {"u": unit}
        )
    await db.commit()


@pytest.mark.asyncio
async def test_reconcile_dry_run_soft_delete_freeze_and_purge() -> None:
    unit = "pytest_reconcile_unit"
    anchor_unit = "pytest_anchor_unit"
    old_mode = settings.YS_SYNC_MODE
    old_map = ys_sync.UNIT_API_CONFIG_MAP.get(unit)
    old_unit_override = table_registry._OVERRIDES.get(unit)
    old_anchor_override = table_registry._OVERRIDES.get(anchor_unit)
    ys_sync.UNIT_API_CONFIG_MAP[unit] = {"path": "/tmp", "style": "paged"}
    table_registry._OVERRIDES[unit] = TableSyncMeta(
        unit_key=unit,
        sync_category="anchor_driven",
        upstream_anchor_table=anchor_unit,
        anchor_filter_enabled=False,
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["bomId", "versionCode", "componentCode"]),
        freeze_condition=FreezeCondition(
            upstream_unit=anchor_unit,
            terminal_when=[TerminalCondition(field="statusCode", values=["ENDORDER"])],
            require_all_related=True,
            grace_days=0,
        ),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["orphan", "deleted_remote", "duplicate"],
            remote_key_fields=["bomId", "versionCode", "componentCode"],
            allow_purge=True,
            purge_days_default=7,
        ),
    )
    table_registry._OVERRIDES[anchor_unit] = TableSyncMeta(
        unit_key=anchor_unit,
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["orderId", "detailId"]),
    )
    settings.YS_SYNC_MODE = "live"

    import json

    def payload(**kwargs):
        return json.dumps(kwargs, ensure_ascii=False)

    async def fake_remote_keys(unit_key, meta, product_ids):
        return {"2|1.0|DUP"}

    original_fetch_remote = reconcile_service._fetch_remote_keys_for_anchors
    reconcile_service._fetch_remote_keys_for_anchors = fake_remote_keys  # type: ignore[assignment]
    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await _cleanup(db, unit, anchor_unit)
            now = utc_now_naive()
            # 上游锚点：p1|C1 活跃；p2|C2 已终态 ENDORDER
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen
                    ) VALUES
                    (:id1, 'sales', :au, 'so1::L1', 'so1', 'L1', 'SO1', '2026-12-01 00:00:00', '1', 1, 2, false, :p1, :now, 'active', false),
                    (:id2, 'sales', :au, 'so2::L1', 'so2', 'L1', 'SO2', '2026-12-01 00:00:00', '1', 1, 2, false, :p2, :now, 'active', false)
                    """
                ),
                {
                    "id1": f"ysr-{anchor_unit}-1",
                    "id2": f"ysr-{anchor_unit}-2",
                    "au": anchor_unit,
                    "now": now,
                    "p1": payload(
                        productId=1,
                        productCode="C1",
                        orderId=10,
                        detailId=11,
                        statusCode="CONFIRMORDER",
                    ),
                    "p2": payload(
                        productId=2,
                        productCode="C2",
                        orderId=12,
                        detailId=13,
                        statusCode="ENDORDER",
                    ),
                },
            )
            rows = [
                (
                    "r1",
                    "p9|C9",
                    payload(
                        productId=9,
                        productCode="C9",
                        bomId=1,
                        versionCode="1.0",
                        componentCode="C1",
                    ),
                ),
                (
                    "r2",
                    "1|C1",
                    payload(
                        productId=1,
                        productCode="C1",
                        bomId=2,
                        versionCode="1.0",
                        componentCode="REMOTE_GONE",
                    ),
                ),
                (
                    "r3",
                    "1|C1",
                    payload(
                        productId=1,
                        productCode="C1",
                        bomId=2,
                        versionCode="1.0",
                        componentCode="DUP",
                    ),
                ),
                (
                    "r4",
                    "1|C1",
                    payload(
                        productId=1,
                        productCode="C1",
                        bomId=2,
                        versionCode="1.0",
                        componentCode="DUP",
                    ),
                ),
                (
                    "r5",
                    "2|C2",
                    payload(
                        productId=2,
                        productCode="C2",
                        bomId=3,
                        versionCode="1.0",
                        componentCode="FROZEN",
                    ),
                ),
            ]
            pubts = [
                "2026-01-01 00:00:00",
                "2026-01-01 00:00:00",
                "2026-01-01 00:00:00",
                "2026-02-01 00:00:00",
                "2026-01-01 00:00:00",
            ]
            for idx, ((rid, _anchor, raw), pub) in enumerate(zip(rows, pubts)):
                await db.execute(
                    text(
                        """
                        INSERT INTO sync_ys_records (
                            id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                            pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                            sync_status, is_frozen
                        ) VALUES (
                            :id, 'mfg', :u, :uid, :rid, 'L1', :rid,
                            :pubts, '1', 1, 2, false, :raw, :now,
                            'active', false
                        )
                        """
                    ),
                    {
                        "id": f"ysr-{unit}-{idx}",
                        "u": unit,
                        "uid": f"{rid}::L1",
                        "rid": rid,
                        "pubts": pub,
                        "raw": raw,
                        "now": now,
                    },
                )
            await db.commit()

            preview = await reconcile_service.preview_reconcile(db, unit, remote_verify=True)
            assert preview["total_active_rows"] == 5
            assert preview["categories"]["orphan"]["count"] == 1
            assert preview["categories"]["deleted_remote"]["count"] == 1
            assert preview["categories"]["duplicate"]["count"] == 1
            assert preview["would_freeze_count"] == 1
            assert preview["remote_check"]["status"] == "completed"
            # Dry-run 不修改数据
            assert (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM sync_ys_records WHERE unit_key=:u AND sync_status='active' AND is_frozen=false"
                    ),
                    {"u": unit},
                )
            ).scalar() == 5

            executed = await reconcile_service.execute_reconcile(
                db,
                unit,
                mode="soft",
                remote_verify=True,
                operator_id="tester",
            )
            assert executed["frozen_count"] == 1
            assert executed["category_counts"] == {"orphan": 1, "deleted_remote": 1, "duplicate": 1}
            assert executed["affected_rows"] == 3
            statuses = {
                str(r["row_uid"]): (str(r["sync_status"]), bool(r["is_frozen"]))
                for r in (
                    await db.execute(
                        text(
                            "SELECT row_uid, sync_status, is_frozen FROM sync_ys_records WHERE unit_key=:u"
                        ),
                        {"u": unit},
                    )
                )
                .mappings()
                .all()
            }
            assert statuses["r1::L1"] == ("orphan", False)
            assert statuses["r2::L1"] == ("deleted_remote", False)
            assert statuses["r3::L1"] == ("duplicate", False)
            assert statuses["r4::L1"] == ("active", False)
            assert statuses["r5::L1"] == ("active", True)
            audit = (
                (
                    await db.execute(
                        text(
                            "SELECT action, affected_rows, operator_id FROM sync_ys_reconcile_logs WHERE id=:id"
                        ),
                        {"id": executed["audit_id"]},
                    )
                )
                .mappings()
                .one()
            )
            assert audit["action"] == "soft_delete"
            assert audit["affected_rows"] == 3
            assert audit["operator_id"] == "tester"

            # 物理清理：明确勾选已隔离记录
            orphan_id = (
                await db.execute(
                    text("SELECT id FROM sync_ys_records WHERE unit_key=:u AND row_uid='r1::L1'"),
                    {"u": unit},
                )
            ).scalar()
            purged = await reconcile_service.execute_reconcile(
                db,
                unit,
                mode="purge",
                ids=[str(orphan_id)],
                remote_verify=False,
                operator_id="tester",
            )
            assert purged["purged_rows"] == 1
            remaining = (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM sync_ys_records WHERE unit_key=:u AND row_uid='r1::L1'"
                    ),
                    {"u": unit},
                )
            ).scalar()
            assert remaining == 0
            await _cleanup(db, unit, anchor_unit)
    finally:
        reconcile_service._fetch_remote_keys_for_anchors = original_fetch_remote  # type: ignore[assignment]
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(unit, None)
        if old_map is not None:
            ys_sync.UNIT_API_CONFIG_MAP[unit] = old_map
        if old_unit_override is not None:
            table_registry._OVERRIDES[unit] = old_unit_override
        else:
            table_registry._OVERRIDES.pop(unit, None)
        if old_anchor_override is not None:
            table_registry._OVERRIDES[anchor_unit] = old_anchor_override
        else:
            table_registry._OVERRIDES.pop(anchor_unit, None)
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_sync_anchor_filter_and_frozen_skip() -> None:
    unit = "pytest_anchor_sync_unit"
    anchor_unit = "pytest_anchor_source"
    old_enabled, old_mode = settings.YS_SYNC_ENABLED, settings.YS_SYNC_MODE
    old_map = ys_sync.UNIT_API_CONFIG_MAP.get(unit)
    old_override = table_registry._OVERRIDES.get(unit)
    old_anchor_override = table_registry._OVERRIDES.get(anchor_unit)
    ys_sync.UNIT_API_CONFIG_MAP[unit] = {"path": "/tmp", "style": "paged"}
    table_registry._OVERRIDES[unit] = TableSyncMeta(
        unit_key=unit,
        sync_category="anchor_driven",
        upstream_anchor_table=anchor_unit,
        anchor_filter_enabled=True,
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
        business_key_extract=KeyExtractRule(fields=["bomId", "versionCode"]),
    )
    table_registry._OVERRIDES[anchor_unit] = TableSyncMeta(
        unit_key=anchor_unit,
        sync_category="anchor",
        anchor_key_extract=KeyExtractRule(fields=["productId", "productCode"]),
    )
    settings.YS_SYNC_ENABLED = True
    settings.YS_SYNC_MODE = "live"
    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await _cleanup(db, unit, anchor_unit)
            now = utc_now_naive()
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen
                    ) VALUES
                    (:id1, 'sales', :au, 'soA::L1', 'soA', 'L1', 'SOA', '2026-12-01 00:00:00', '1', 1, 2, false, :p1, :now, 'active', false),
                    (:id2, 'mfg', :u, 'frozen::L1', 'frozen', 'L1', 'FROZEN', '2026-12-01 00:00:00', '1', 1, 2, false, :pf, :now, 'active', true)
                    """
                ),
                {
                    "id1": f"ysr-{anchor_unit}-1",
                    "id2": f"ysr-{unit}-frozen",
                    "au": anchor_unit,
                    "u": unit,
                    "now": now,
                    "p1": '{"productId": 1, "productCode": "C1"}',
                    "pf": '{"productId": 1, "productCode": "C1", "bomId": 1, "versionCode": "1"}',
                },
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_unit_configs (
                        id, auto_sync_enabled, interval_minutes, backfill_next_page,
                        backfill_done, updated_at
                    ) VALUES (:u, false, 60, 1, true, :now)
                    """
                ),
                {"u": unit, "now": now},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_watermarks (
                        id, domain, domain_title, sync_mode, status, record_count, created_at, updated_at
                    ) VALUES (:id, :u, 'tmp', 'live', 'succeeded', 1, :now, :now)
                    """
                ),
                {"id": f"wm-{unit}", "u": unit, "now": now},
            )
            await db.commit()

            runner = YsMirrorSyncRunner(mode="live", qps_limit=10)

            async def fake_fetch(client, domain_arg, page, **kwargs):
                return {
                    "page": page,
                    "records": [
                        {
                            "row_uid": "new::L1",
                            "doc_id": "new",
                            "line_id": "L1",
                            "doc_code": "NEW",
                            "pubts": "2026-12-17 00:00:00",
                            "qty": 1,
                            "amount": 2,
                            "biz_key": "2|1",
                            "anchor_key": "1|C1",
                            "raw_payload": "{}",
                        },
                        {
                            "row_uid": "orphan::L1",
                            "doc_id": "orphan",
                            "line_id": "L1",
                            "doc_code": "ORPHAN",
                            "pubts": "2026-12-17 00:00:00",
                            "qty": 1,
                            "amount": 2,
                            "biz_key": "3|1",
                            "anchor_key": "9|C9",
                            "raw_payload": "{}",
                        },
                        {
                            "row_uid": "frozen::L1",
                            "doc_id": "frozen",
                            "line_id": "L1",
                            "doc_code": "FROZEN",
                            "pubts": "2026-12-17 00:00:00",
                            "qty": 99,
                            "amount": 99,
                            "biz_key": "1|1",
                            "anchor_key": "1|C1",
                            "raw_payload": "{}",
                        },
                    ],
                    "has_more": False,
                    "cursor": "2026-12-17 00:00:00",
                    "remote_total": None,
                    "page_count": 1,
                    "remote_page_size": 100,
                    "mode": "live",
                }

            runner.fetch_page = fake_fetch  # type: ignore[method-assign]

            async def fake_probe(client, domain_arg):
                return None

            runner.probe_remote_total = fake_probe  # type: ignore[method-assign]
            result = await runner.run_unit_sync(db, domain=unit, sync_strategy="incremental")
            assert result["status"] == "succeeded"
            assert "跳过无有效锚点 1 条" in result["message"]
            rows = {
                str(r["row_uid"]): (str(r["sync_status"]), bool(r["is_frozen"]), float(r["qty"]))
                for r in (
                    await db.execute(
                        text(
                            "SELECT row_uid, sync_status, is_frozen, qty FROM sync_ys_records WHERE unit_key=:u"
                        ),
                        {"u": unit},
                    )
                )
                .mappings()
                .all()
            }
            assert set(rows) == {"new::L1", "frozen::L1"}
            assert rows["new::L1"][0] == "active"
            # [YS_MIRROR_RECONCILE_V1_4_0] 命中远端变更时自动解冻并直接覆盖最新值
            assert rows["frozen::L1"] == ("active", False, 99.0)
            await _cleanup(db, unit, anchor_unit)
    finally:
        settings.YS_SYNC_ENABLED = old_enabled
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(unit, None)
        if old_map is not None:
            ys_sync.UNIT_API_CONFIG_MAP[unit] = old_map
        if old_override is not None:
            table_registry._OVERRIDES[unit] = old_override
        else:
            table_registry._OVERRIDES.pop(unit, None)
        if old_anchor_override is not None:
            table_registry._OVERRIDES[anchor_unit] = old_anchor_override
        else:
            table_registry._OVERRIDES.pop(anchor_unit, None)
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_frozen_duplicate_cleanup_restore_and_period_guard() -> None:
    """验证 v1.5.1：已冻结重复行可去重、误软删可原地恢复、期间接口锁定禁止跨期判删。"""
    from app.services import sync_service
    from app.sync.ys_sync import is_slice_capable_domain

    assert is_slice_capable_domain("fin_gl_voucher") is True

    unit = "pytest_v151_frozen_dup"
    old_mode = settings.YS_SYNC_MODE
    ys_sync.UNIT_API_CONFIG_MAP[unit] = {"path": "/tmp", "style": "paged"}
    table_registry._OVERRIDES[unit] = TableSyncMeta(
        unit_key=unit,
        sync_category="master_data",
        business_key_extract=KeyExtractRule(fields=["code"]),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["duplicate", "deleted_remote"],
            allow_purge=True,
            purge_days_default=7,
        ),
    )
    settings.YS_SYNC_MODE = "live"
    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await _cleanup(db, unit)
            now = utc_now_naive()
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_watermarks (
                        id, domain, domain_title, sync_mode, status, record_count, created_at, updated_at
                    ) VALUES (:id, :u, '测试冻结去重', 'live', 'succeeded', 2, :now, :now)
                    """
                ),
                {"id": f"wm-{unit}", "u": unit, "now": now},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen, biz_key
                    ) VALUES
                    (:id1, 'master', :u, 'dup::old', 'd1', '1', 'P001', '2026-01-01 00:00:00', '1', 1, 10, false, '{"code":"P001"}', :now, 'active', true, 'P001'),
                    (:id2, 'master', :u, 'dup::new', 'd2', '1', 'P001', '2026-02-01 00:00:00', '1', 1, 10, false, '{"code":"P001"}', :now, 'active', true, 'P001')
                    """
                ),
                {
                    "id1": f"ysr-{unit}-old",
                    "id2": f"ysr-{unit}-new",
                    "u": unit,
                    "now": now,
                },
            )
            await db.commit()

            # 1) 已冻结重复行能够被识别并软删旧副本、保留最新 1 行
            prev = await reconcile_service.preview_reconcile(db, unit, remote_verify=False)
            assert prev["categories"]["duplicate"]["count"] == 1
            exec_res = await reconcile_service.execute_reconcile(
                db, unit, mode="soft", remote_verify=False, operator_id="tester"
            )
            assert exec_res["affected_rows"] == 1

            # 活跃统计只剩最新 1 行，被软删记录彻底不参与统计
            active_cnt = (
                await db.execute(
                    text(
                        """
                        SELECT COUNT(*) FROM sync_ys_records
                        WHERE unit_key = :u AND is_mock = false
                          AND COALESCE(status, '') <> 'DELETED'
                          AND COALESCE(sync_status, 'active') = 'active'
                        """
                    ),
                    {"u": unit},
                )
            ).scalar()
            assert active_cnt == 1

            # 2) 二次确认预览精确统计分表待删行数
            p_prev = await sync_service.preview_purge_deleted_sync_records(db, unit_key=unit)
            assert p_prev["total_rows"] == 1
            assert p_prev["units"][0]["unit_key"] == unit
            assert p_prev["units"][0]["duplicate_rows"] == 1

            # 3) 误软删一键原地恢复
            restored = await sync_service.restore_deleted_sync_records(
                db, unit_key=unit, operator_id="tester"
            )
            assert restored["restored_count"] == 1

            # 4) 按期间查询接口锁定跳过跨期全表远端判删
            gl_prev = await reconcile_service.preview_reconcile(
                db, "fin_gl_voucher", remote_verify=True
            )
            assert gl_prev["remote_check"]["status"] == "skipped_period_scoped"

            await _cleanup(db, unit)
    finally:
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(unit, None)
        table_registry._OVERRIDES.pop(unit, None)
        await main_engine.dispose()
