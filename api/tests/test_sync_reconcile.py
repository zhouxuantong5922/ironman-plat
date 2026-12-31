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
            "bomComponentId": "9001",
        },
    )
    assert biz == "2001|1.03|C01|9001"
    biz_line2, _ = compute_record_keys(
        "mfg_bom",
        {
            "productId": 1001,
            "productCode": "imx-001",
            "bomId": 2001,
            "versionCode": "1.03",
            "bomComponent_productCode": " c01 ",
            "bomComponentId": "9002",
        },
    )
    assert biz_line2 == "2001|1.03|C01|9002"
    assert biz != biz_line2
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


@pytest.mark.asyncio
async def test_v160_nightly_sync_one_reconcile_one_and_batch_purge() -> None:
    """验证 v1.6.0：
    1) 全量 34 张非遗留业务表（含 scm_current_stock / scm_material_out）均已开启 deleted_remote + duplicate 对账；
    2) 夜间 run_unit_nightly_auto_reconcile 自动开启远端 API 复核并当场物理清理（purge_days=0，免人工确认）；
    3) 白天 create_batch_reconcile_job 支持跨多表异步预演与一键软删并物理清理。
    """
    import asyncio

    non_audit_business_units = [
        k
        for k in ys_sync.UNIT_API_CONFIG_MAP
        if not k.startswith("audit_") and get_table_meta(k).sync_category != "legacy"
    ]
    assert len(non_audit_business_units) == 34
    for uk in ("scm_current_stock", "scm_material_out", "mfg_bom", "sales_order"):
        m = get_table_meta(uk)
        assert m.reconcile.enabled is True
        assert "deleted_remote" in m.reconcile.categories
        assert "duplicate" in m.reconcile.categories

    u1 = "pytest_v160_night_u1"
    u2 = "pytest_v160_batch_u2"
    old_mode = settings.YS_SYNC_MODE
    old_fetch_univ = reconcile_service._fetch_remote_keys_universal
    ys_sync.UNIT_API_CONFIG_MAP[u1] = {"path": "/tmp/u1", "style": "paged"}
    ys_sync.UNIT_API_CONFIG_MAP[u2] = {"path": "/tmp/u2", "style": "paged"}
    for uk in (u1, u2):
        table_registry._OVERRIDES[uk] = TableSyncMeta(
            unit_key=uk,
            title=f"测试表_{uk}",
            sync_category="master_data",
            business_key_extract=KeyExtractRule(fields=["code"]),
            reconcile=ReconcileRule(
                enabled=True,
                categories=["deleted_remote", "duplicate"],
                allow_purge=True,
                purge_days_default=7,
            ),
        )
    settings.YS_SYNC_MODE = "live"

    async def fake_universal(db_arg, unit_key_arg, meta_arg, **kwargs):
        if unit_key_arg == u1:
            return "completed", {"KEEP1"}, {"keep1::1"}
        if unit_key_arg == u2:
            return "completed", {"KEEP2"}, {"keep2::1"}
        return "skipped", None, None

    reconcile_service._fetch_remote_keys_universal = fake_universal  # type: ignore[assignment]
    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await _cleanup(db, u1, u2)
            await db.execute(
                text("DELETE FROM sync_ys_reconcile_jobs WHERE unit_key = '_batch'")
            )
            now = utc_now_naive()
            for uk in (u1, u2):
                await db.execute(
                    text(
                        """
                        INSERT INTO sync_ys_unit_configs (
                            id, auto_sync_enabled, interval_minutes, backfill_next_page,
                            backfill_done, remote_total, updated_at
                        ) VALUES (:u, true, 60, 1, true, 1, :now)
                        """
                    ),
                    {"u": uk, "now": now},
                )
                await db.execute(
                    text(
                        """
                        INSERT INTO sync_ys_watermarks (
                            id, domain, domain_title, sync_mode, status,
                            record_count, created_at, updated_at
                        ) VALUES (:id, :u, :t, 'live', 'succeeded', 3, :now, :now)
                        """
                    ),
                    {"id": f"wm-{uk}", "u": uk, "t": f"测试_{uk}", "now": now},
                )

            # u1: 1 条保留最新行 + 1 条已冻结旧重复行 + 1 条远端已删行 + 1 条历史已软删池记录
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen, biz_key
                    ) VALUES
                    (:i1, 'master', :u, 'keep1::1', 'd1', '1', 'KEEP1', '2026-03-01 00:00:00', '1', 1, 10, false, '{"code":"KEEP1"}', :now, 'active', false, 'KEEP1'),
                    (:i2, 'master', :u, 'keep1::old', 'd0', '1', 'KEEP1', '2026-01-01 00:00:00', '1', 1, 10, false, '{"code":"KEEP1"}', :now, 'active', true, 'KEEP1'),
                    (:i3, 'master', :u, 'gone1::1', 'd2', '1', 'GONE1', '2026-02-01 00:00:00', '1', 1, 10, false, '{"code":"GONE1"}', :now, 'active', false, 'GONE1'),
                    (:i4, 'master', :u, 'pool1::1', 'd3', '1', 'POOL1', '2026-01-01 00:00:00', '1', 1, 10, false, '{"code":"POOL1"}', :now, 'orphan', false, 'POOL1')
                    """
                ),
                {
                    "i1": f"ysr-{u1}-1",
                    "i2": f"ysr-{u1}-2",
                    "i3": f"ysr-{u1}-3",
                    "i4": f"ysr-{u1}-4",
                    "u": u1,
                    "now": now,
                },
            )
            # u2: 1 条保留最新行 + 1 条远端已删行（供白天一键批量对账清理验证）
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen, biz_key
                    ) VALUES
                    (:i1, 'master', :u, 'keep2::1', 'd1', '1', 'KEEP2', '2026-03-01 00:00:00', '1', 1, 10, false, '{"code":"KEEP2"}', :now, 'active', false, 'KEEP2'),
                    (:i2, 'master', :u, 'gone2::1', 'd2', '1', 'GONE2', '2026-02-01 00:00:00', '1', 1, 10, false, '{"code":"GONE2"}', :now, 'active', false, 'GONE2')
                    """
                ),
                {
                    "i1": f"ysr-{u2}-1",
                    "i2": f"ysr-{u2}-2",
                    "u": u2,
                    "now": now,
                },
            )
            await db.commit()

            # A. 夜间单表同步完成后紧接着自动 API 对账并当场物理清理（无需人工确认）
            night_res = await reconcile_service.run_unit_nightly_auto_reconcile(db, u1)
            assert night_res["skipped"] is False
            assert night_res["remote_status"] == "completed"
            assert night_res["category_counts"] == {"deleted_remote": 1, "duplicate": 1}
            assert night_res["soft_deleted"] == 2
            # 新增 2 条异常 + 原隔离池 1 条 = 当场物理删除 3 条，池内 0 残留
            assert night_res["purged"] == 3
            u1_rows = (
                (
                    await db.execute(
                        text("SELECT row_uid, sync_status FROM sync_ys_records WHERE unit_key = :u"),
                        {"u": u1},
                    )
                )
                .mappings()
                .all()
            )
            assert [(r["row_uid"], r["sync_status"]) for r in u1_rows] == [("keep1::1", "active")]

            # B. 白天一键批量对账预演（验证 diff_only SQL + selected 异步预演） -> 一键软删并物理清理
            diff_targets = await reconcile_service._resolve_batch_target_units(
                db, scope="diff_only", unit_keys=None
            )
            diff_target_keys = {m.unit_key for m in diff_targets}
            assert u2 in diff_target_keys
            assert u1 not in diff_target_keys

            p_job = await reconcile_service.create_batch_reconcile_job(
                db,
                scope="selected",
                unit_keys=[u1, u2],
                job_type="preview",
                remote_verify=True,
                operator_id="admin",
            )
            for _ in range(50):
                cur = await reconcile_service.get_reconcile_job(db, p_job["id"])
                if cur["status"] in ("succeeded", "failed"):
                    break
                await asyncio.sleep(0.05)
            assert cur["status"] == "succeeded"
            assert cur["result_payload"]["total_units"] == 2
            assert cur["result_payload"]["anomaly_units_count"] == 1
            assert cur["result_payload"]["totals"]["deleted_remote"] == 1

            c_job = await reconcile_service.create_batch_reconcile_job(
                db,
                scope="selected",
                unit_keys=[u2],
                job_type="purge",
                remote_verify=True,
                purge_days=0,
                operator_id="admin",
            )
            for _ in range(50):
                cur2 = await reconcile_service.get_reconcile_job(db, c_job["id"])
                if cur2["status"] in ("succeeded", "failed"):
                    break
                await asyncio.sleep(0.05)
            assert cur2["status"] == "succeeded"
            assert cur2["result_payload"]["totals"]["affected_rows"] == 1
            assert cur2["result_payload"]["totals"]["purged_rows"] == 1
            u2_rows = (
                (
                    await db.execute(
                        text("SELECT row_uid, sync_status FROM sync_ys_records WHERE unit_key = :u"),
                        {"u": u2},
                    )
                )
                .mappings()
                .all()
            )
            assert [(r["row_uid"], r["sync_status"]) for r in u2_rows] == [("keep2::1", "active")]

            await db.execute(
                text("DELETE FROM sync_ys_reconcile_jobs WHERE id IN (:id1, :id2)"),
                {"id1": p_job["id"], "id2": c_job["id"]},
            )
            await _cleanup(db, u1, u2)
    finally:
        reconcile_service._fetch_remote_keys_universal = old_fetch_univ  # type: ignore[assignment]
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(u1, None)
        ys_sync.UNIT_API_CONFIG_MAP.pop(u2, None)
        table_registry._OVERRIDES.pop(u1, None)
        table_registry._OVERRIDES.pop(u2, None)
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_v170_weekday_180d_window_sentinel_and_closed_loop_units() -> None:
    """验证 v1.7.0 升级策略：
    1) 日间成套保鲜扩充为 15 张业务闭环表；
    2) 平日夜间大表启用可配置滑动窗口（默认 180 天）对称差集判删：窗口内已删单当晚清零，窗口外历史老底账 100% 保护不误删；
    3) _nightly_summary 的 auto_partial_failed 哨兵防死循环刷日志，且晨报告警准确、_hourly_summary 不双倍累加行数。
    """
    from datetime import timedelta

    assert len(ys_sync.DAYTIME_CORE_UNITS) == 15
    for required_uk in (
        "sales_invoice",
        "fin_ar_event",
        "mfg_production_order",
        "scm_product_in",
        "master_material",
        "master_project",
        "master_customer",
    ):
        assert required_uk in ys_sync.DAYTIME_CORE_UNITS

    u_heavy = "pytest_v170_heavy_po"
    old_mode = settings.YS_SYNC_MODE
    old_thresh = reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD
    old_is_weekly = reconcile_service._is_weekly_global_reconcile_night
    old_fetch_univ = reconcile_service._fetch_remote_keys_universal

    ys_sync.UNIT_API_CONFIG_MAP[u_heavy] = {"path": "/tmp/heavy_po", "style": "paged"}
    ys_sync.UNIT_INC_CONTRACT_MAP[u_heavy] = {
        "tier": "A",
        "filter_mode": "pubts_simplevo",
        "channel": "fast",
        "priority": 11,
    }
    table_registry._OVERRIDES[u_heavy] = TableSyncMeta(
        unit_key=u_heavy,
        title="测试大表_180天滑动窗",
        sync_category="anchor",
        business_key_extract=KeyExtractRule(fields=["code"]),
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            allow_purge=True,
            purge_days_default=0,
        ),
    )
    settings.YS_SYNC_MODE = "live"
    reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD = 2
    reconcile_service._is_weekly_global_reconcile_night = lambda _dt: False  # type: ignore[assignment]

    captured_fetch_kw: dict[str, object] = {}

    async def fake_window_universal(db_arg, unit_key_arg, meta_arg, **kwargs):
        captured_fetch_kw.update(kwargs)
        # 远端滑动窗口仅返回近 180 天内存活的 RECENT_KEEP（历史 >180 天的 HIST_OLD_KEEP 自然不在窗口返回集内）
        return "completed_windowed", {"RECENT_KEEP"}, {"recent_keep::1"}

    reconcile_service._fetch_remote_keys_universal = fake_window_universal  # type: ignore[assignment]
    try:
        await main_engine.dispose()
        async with MainSessionLocal() as db:
            await _cleanup(db, u_heavy)
            now = utc_now_naive()
            now_cst = now + timedelta(hours=8)
            pubts_recent_keep = (now_cst - timedelta(days=10)).strftime("%Y-%m-%d 10:00:00")
            pubts_recent_gone = (now_cst - timedelta(days=30)).strftime("%Y-%m-%d 10:00:00")
            pubts_old_history = (now_cst - timedelta(days=240)).strftime("%Y-%m-%d 10:00:00")

            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_watermarks (
                        id, domain, domain_title, sync_mode, status,
                        record_count, created_at, updated_at
                    ) VALUES (:id, :u, '测试大表', 'live', 'succeeded', 3, :now, :now)
                    """
                ),
                {"id": f"wm-{u_heavy}", "u": u_heavy, "now": now},
            )
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        pubts, status, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen, biz_key
                    ) VALUES
                    (:i1, 'scm', :u, 'recent_keep::1', 'd1', '1', 'RK', :p1, '1', 1, 10, false, '{"code":"RECENT_KEEP"}', :now, 'active', false, 'RECENT_KEEP'),
                    (:i2, 'scm', :u, 'recent_gone::1', 'd2', '1', 'RG', :p2, '1', 1, 10, false, '{"code":"RECENT_GONE"}', :now, 'active', false, 'RECENT_GONE'),
                    (:i3, 'scm', :u, 'hist_old::1', 'd3', '1', 'HO', :p3, '1', 1, 10, false, '{"code":"HIST_OLD_KEEP"}', :now, 'active', false, 'HIST_OLD_KEEP')
                    """
                ),
                {
                    "i1": f"ysr-{u_heavy}-1",
                    "i2": f"ysr-{u_heavy}-2",
                    "i3": f"ysr-{u_heavy}-3",
                    "u": u_heavy,
                    "p1": pubts_recent_keep,
                    "p2": pubts_recent_gone,
                    "p3": pubts_old_history,
                    "now": now,
                },
            )
            await db.commit()

            res = await reconcile_service.run_unit_nightly_auto_reconcile(
                db, u_heavy, window_days=180
            )
            assert res["skipped"] is False
            assert res["remote_status"] == "completed_windowed"
            assert res["window_days"] == 180
            assert captured_fetch_kw.get("pubts_fetch_start") is not None
            # 近 30 天的远端已删行被精准物理清理，240 天前的历史老底账被完整保护保留！
            assert res["category_counts"]["deleted_remote"] == 1
            assert res["purged"] == 1
            surviving = set(
                (
                    await db.execute(
                        text("SELECT biz_key FROM sync_ys_records WHERE unit_key = :u"),
                        {"u": u_heavy},
                    )
                )
                .scalars()
                .all()
            )
            assert surviving == {"RECENT_KEEP", "HIST_OLD_KEEP"}

            # 验证 _hourly_summary 不双倍累加 & auto_partial_failed 触发晨报告警
            rec_h_id = f"rec-test-h-{u_heavy[:8]}"
            rec_n_id = f"rec-test-n-{u_heavy[:8]}"
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_reconcile_logs (
                        id, unit_key, action, category_counts, affected_rows, purged_rows,
                        sampled_rows, sql_summary, operator_id, created_at
                    ) VALUES
                    (:hid, '_hourly_summary', 'auto_purge', '{}'::jsonb, 99, 99, '[]'::jsonb, 'L1汇总行不应重复计入', 'auto_hourly', :now),
                    (:nid, '_nightly_summary', 'auto_partial_failed', '{}'::jsonb, 0, 0, '[]'::jsonb, '测试表重试3次仍失败', 'auto_nightly', :now)
                    """
                ),
                {"hid": rec_h_id, "nid": rec_n_id, "now": now},
            )
            await db.commit()

            report = await reconcile_service.get_overnight_sync_report(db)
            assert report["needs_manual_action"] is True
            assert any("重试3次仍失败" in a for a in report["reconcile_24h"]["manual_review_alerts"])
            # 确认 _hourly_summary 的 99 行未被重复计入 24h 物理清理总数
            assert report["reconcile_24h"]["purged_rows"] < 99

            await db.execute(
                text("DELETE FROM sync_ys_reconcile_logs WHERE id IN (:hid, :nid)"),
                {"hid": rec_h_id, "nid": rec_n_id},
            )
            await _cleanup(db, u_heavy)
    finally:
        reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD = old_thresh
        reconcile_service._is_weekly_global_reconcile_night = old_is_weekly  # type: ignore[assignment]
        reconcile_service._fetch_remote_keys_universal = old_fetch_univ  # type: ignore[assignment]
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(u_heavy, None)
        ys_sync.UNIT_INC_CONTRACT_MAP.pop(u_heavy, None)
        table_registry._OVERRIDES.pop(u_heavy, None)
        await main_engine.dispose()


def test_stock_and_plan_order_qty_extraction() -> None:
    """回归：scm_current_stock 取 currentqty/availableqty，mfg_plan_order 取 suggestPlanQuantity。"""
    _, _, stock_qty, _ = ys_sync._extract_normalized_fields(
        "scm_current_stock",
        "paged",
        {"currentqty": 125.5, "availableqty": 120.0},
    )
    assert stock_qty == 125.5

    _, _, stock_avail, _ = ys_sync._extract_normalized_fields(
        "scm_current_stock",
        "paged",
        {"availableqty": 48},
    )
    assert stock_avail == 48.0

    _, _, plan_qty, _ = ys_sync._extract_normalized_fields(
        "mfg_plan_order",
        "data_paged",
        {"suggestPlanQuantity": 320.25, "originQuantity": 300},
    )
    assert plan_qty == 320.25


@pytest.mark.asyncio
async def test_bom_multiline_upgrade_and_stock_snapshot_fallback() -> None:
    """回归：
    1) mfg_bom 同料多行（不同 bomComponentId）旧 3 段 biz_key 自动升级为 4 段，零误判重复；
    2) sync_stock_daily_snapshot 在历史 scm_current_stock.qty=0 时正确读取 raw_payload.currentqty；
    3) 易失快照域（_VOLATILE_SNAPSHOT_UNITS）在远端完整返回时允许 >50% 幽灵行清理。
    """
    from datetime import date

    from app.sync.ys_audit_sync import snapshot_current_stock_daily

    test_bom_ids = ["ysr-bom-ml-1", "ysr-bom-ml-2"]
    test_stock_id = "ysr-stk-fallback-1"
    test_snap_dt = date(2099, 12, 31)
    now = utc_now_naive()
    try:
        async with MainSessionLocal() as db:
            await db.execute(
                text("DELETE FROM sync_ys_records WHERE id IN (:a, :b, :c)"),
                {"a": test_bom_ids[0], "b": test_bom_ids[1], "c": test_stock_id},
            )
            await db.execute(
                text(
                    "DELETE FROM ods_ys.inv_current_stock_daily_snapshot "
                    "WHERE snapshot_date = :dt AND row_uid = :uid"
                ),
                {"dt": test_snap_dt, "uid": "wh1::mat-fb-1"},
            )
            # 插入 2 条旧 3 段 biz_key 冲突的同料多行 BOM（实际 bomComponentId 不同）
            for idx, (rid, comp_id) in enumerate(
                [(test_bom_ids[0], "C-LINE-1"), (test_bom_ids[1], "C-LINE-2")], start=1
            ):
                raw = (
                    f'{{"bomId":"BOM999","versionCode":"1.0","bomComponent_productCode":"MAT-DUP",'
                    f'"bomComponentId":"{comp_id}","productId":"PID999","productCode":"P-999"}}'
                )
                await db.execute(
                    text(
                        """
                        INSERT INTO sync_ys_records (
                            id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                            material_code, qty, amount, is_mock, raw_payload, synced_at,
                            sync_status, is_frozen, biz_key, anchor_key
                        ) VALUES (
                            :id, 'mfg', 'mfg_bom', :uid, 'BOM999', :lid, 'P-999',
                            'MAT-DUP', :qty, 0, false, :raw, :now,
                            'active', false, 'BOM999|1.0|MAT-DUP', 'PID999|P-999'
                        )
                        """
                    ),
                    {
                        "id": rid,
                        "uid": f"BOM999::{comp_id}",
                        "lid": comp_id,
                        "qty": idx * 5,
                        "raw": raw,
                        "now": now,
                    },
                )
            # 插入 1 条 qty=0 但 raw_payload.currentqty=88.5 的历史现存量
            await db.execute(
                text(
                    """
                    INSERT INTO sync_ys_records (
                        id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                        material_code, qty, amount, is_mock, raw_payload, synced_at,
                        sync_status, is_frozen
                    ) VALUES (
                        :id, 'scm', 'scm_current_stock', 'wh1::mat-fb-1', 'wh1', 'mat-fb-1', 'MAT-FB-1',
                        'MAT-FB-1', 0, 0, false, :raw, :now,
                        'active', false
                    )
                    """
                ),
                {
                    "id": test_stock_id,
                    "raw": '{"currentqty":88.5,"availableqty":80.0}',
                    "now": now,
                },
            )
            await db.commit()

            upgraded = await table_registry.ensure_keys_backfilled(db, "mfg_bom")
            assert upgraded >= 2
            keys = set(
                (
                    await db.execute(
                        text("SELECT biz_key FROM sync_ys_records WHERE id IN (:a, :b)"),
                        {"a": test_bom_ids[0], "b": test_bom_ids[1]},
                    )
                )
                .scalars()
                .all()
            )
            assert keys == {
                "BOM999|1.0|MAT-DUP|C-LINE-1",
                "BOM999|1.0|MAT-DUP|C-LINE-2",
            }

            await snapshot_current_stock_daily(db, snapshot_date=test_snap_dt)
            snap = (
                await db.execute(
                    text(
                        """
                        SELECT current_qty, available_qty
                        FROM ods_ys.inv_current_stock_daily_snapshot
                        WHERE snapshot_date = :dt AND row_uid = 'wh1::mat-fb-1'
                        """
                    ),
                    {"dt": test_snap_dt},
                )
            ).mappings().one()
            assert float(snap["current_qty"]) == 88.5
            assert float(snap["available_qty"]) == 80.0

            await db.execute(
                text("DELETE FROM sync_ys_records WHERE id IN (:a, :b, :c)"),
                {"a": test_bom_ids[0], "b": test_bom_ids[1], "c": test_stock_id},
            )
            await db.execute(
                text(
                    "DELETE FROM ods_ys.inv_current_stock_daily_snapshot "
                    "WHERE snapshot_date = :dt AND row_uid = 'wh1::mat-fb-1'"
                ),
                {"dt": test_snap_dt},
            )
            await db.commit()
    finally:
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_volatile_snapshot_prune_over_50_percent() -> None:
    """回归：mfg_plan_order 等易失快照域在远端完整返回时，允许平日清理 >50% 幽灵堆积行。"""
    assert "mfg_plan_order" in reconcile_service._VOLATILE_SNAPSHOT_UNITS
    assert "scm_current_stock" in reconcile_service._VOLATILE_SNAPSHOT_UNITS
    old_fetch_univ = reconcile_service._fetch_remote_keys_universal
    old_mode = settings.YS_SYNC_MODE
    old_thresh = reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD
    old_is_weekly = reconcile_service._is_weekly_global_reconcile_night
    old_vol = reconcile_service._VOLATILE_SNAPSHOT_UNITS

    u_snap = "pytest_volatile_snap"
    table_registry._OVERRIDES[u_snap] = TableSyncMeta(
        unit_key=u_snap,
        title="易失快照测试",
        domain_group="mfg",
        sync_category="anchor_driven",
        reconcile=ReconcileRule(
            enabled=True,
            categories=["deleted_remote", "duplicate"],
            duplicate_keep="latest_pubts",
            purge_days_default=0,
            allow_purge=True,
        ),
    )
    ys_sync.UNIT_API_CONFIG_MAP[u_snap] = {"path": "/mock/snap", "style": "data_paged"}
    ys_sync.UNIT_INC_CONTRACT_MAP[u_snap] = {"tier": "B", "filter_mode": "date_window"}
    reconcile_service._VOLATILE_SNAPSHOT_UNITS = old_vol | {u_snap}
    reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD = 1
    reconcile_service._is_weekly_global_reconcile_night = lambda _dt=None: False  # type: ignore[assignment]
    settings.YS_SYNC_MODE = "live"

    async def fake_universal(db, unit_key, meta, **kwargs):
        return "completed", set(), {"KEEP_UID_1"}

    reconcile_service._fetch_remote_keys_universal = fake_universal  # type: ignore[assignment]
    try:
        async with MainSessionLocal() as db:
            await _cleanup(db, u_snap)
            now = utc_now_naive()
            # 1 条保留 + 3 条幽灵行（75% 判删）
            for uid in ("KEEP_UID_1", "GHOST_1", "GHOST_2", "GHOST_3"):
                await db.execute(
                    text(
                        """
                        INSERT INTO sync_ys_records (
                            id, domain_group, unit_key, row_uid, doc_id, line_id, doc_code,
                            qty, amount, is_mock, raw_payload, synced_at, sync_status, is_frozen
                        ) VALUES (
                            :id, 'mfg', :u, :uid, :uid, '', :uid,
                            1, 0, false, '{}', :now, 'active', false
                        )
                        """
                    ),
                    {"id": f"ysr-vs-{uid}", "u": u_snap, "uid": uid, "now": now},
                )
            await db.commit()

            res = await reconcile_service.run_unit_nightly_auto_reconcile(
                db, u_snap, force_remote=False
            )
            assert res["remote_status"] == "completed"
            assert res["purged"] == 3

            left = set(
                (
                    await db.execute(
                        text("SELECT row_uid FROM sync_ys_records WHERE unit_key = :u"),
                        {"u": u_snap},
                    )
                )
                .scalars()
                .all()
            )
            assert left == {"KEEP_UID_1"}
            await _cleanup(db, u_snap)
    finally:
        reconcile_service._VOLATILE_SNAPSHOT_UNITS = old_vol
        reconcile_service._WEEKDAY_HEAVY_TABLE_ROW_THRESHOLD = old_thresh
        reconcile_service._is_weekly_global_reconcile_night = old_is_weekly  # type: ignore[assignment]
        reconcile_service._fetch_remote_keys_universal = old_fetch_univ  # type: ignore[assignment]
        settings.YS_SYNC_MODE = old_mode
        ys_sync.UNIT_API_CONFIG_MAP.pop(u_snap, None)
        ys_sync.UNIT_INC_CONTRACT_MAP.pop(u_snap, None)
        table_registry._OVERRIDES.pop(u_snap, None)
        await main_engine.dispose()
