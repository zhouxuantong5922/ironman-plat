import copy
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app
from app.modules.mrp_audit import service
from app.modules.mrp_audit.adapters.base import (
    BomRecord,
    SalesOrderLine,
    SourceDataset,
)
from app.modules.mrp_audit.adapters.ys_adapter import YonSuiteFixtureAdapter
from app.modules.mrp_audit.notifier import (
    render_email_html,
    resolve_recipients,
    select_alert_issues,
)
from app.modules.mrp_audit.rules.base import AuditContext
from app.modules.mrp_audit.rules.bom_diff import compute_bom_diff
from app.modules.mrp_audit.rules.code_mismatch import (
    CodeMismatchRule,
    compute_char_diffs,
    levenshtein_distance,
)
from app.modules.mrp_audit.rules.missing_bom import MissingBomRule
from app.modules.mrp_audit.scheduler import compute_next_run

NOW = datetime(2026, 12, 17, 2, 0, tzinfo=UTC)


def _fixture_raw() -> dict:
    return copy.deepcopy(YonSuiteFixtureAdapter()._load_json())


async def _cleanup_audit_tables() -> None:
    async with MainSessionLocal() as db:
        await db.execute(text("DELETE FROM mrp_audit_bom_snapshots"))
        await db.execute(text("DELETE FROM mrp_audit_runs"))
        await db.execute(text("DELETE FROM mrp_audit_notify_logs"))
        await db.execute(text("DELETE FROM mrp_audit_issues"))
        await db.commit()


def _dataset(raw: dict) -> SourceDataset:
    return YonSuiteFixtureAdapter.dataset_from_raw(raw)


# ==================== Rule unit tests ====================


def test_missing_bom_rule_hits_and_whitelist_ignore() -> None:
    raw = _fixture_raw()
    dataset = _dataset(raw)
    rule = MissingBomRule()
    ctx = AuditContext(dataset=dataset, now=NOW)
    findings = rule.evaluate(ctx)
    by_doc = {f.doc_no: f for f in findings}
    assert by_doc["SO-2026-0002"].severity == "CRITICAL"
    assert by_doc["YCD20261217000002"].severity == "CRITICAL"
    assert by_doc["YCD20261217000001"].severity == "WARNING"
    assert "未审核" in by_doc["YCD20261217000001"].detail_json["severity_reason"]
    assert by_doc["SO-2026-0003"].severity == "CRITICAL"
    # 已关闭订单不出现在巡检范围
    assert "SO-CLOSED" not in by_doc

    # 白名单分类忽略纯外购；白名单物料编码忽略指定物料
    ctx_exempt = AuditContext(
        dataset=dataset,
        now=NOW,
        exempt_categories={"纯外购"},
        exempt_material_codes={"MAT-NO-BOM"},
    )
    exempt_findings = rule.evaluate(ctx_exempt)
    docs = {f.doc_no for f in exempt_findings}
    assert "SO-2026-0003" not in docs
    assert "SO-2026-0002" not in docs
    assert "YCD20261217000002" in docs

    # 有效 BOM 子件行数为 0 -> CRITICAL
    empty_bom_ds = SourceDataset(
        boms=[
            BomRecord(
                bom_id="bomb",
                parent_code="MAT-EMPTY",
                parent_name="空BOM",
                version="1.00",
                status="1",
                verifystate="2",
                use_type="自制",
                effective_date=NOW - timedelta(days=1),
                expiry_date=NOW + timedelta(days=365),
                modified_at=NOW,
                components=[],
            )
        ],
        sales_lines=[
            SalesOrderLine(
                doc_no="SO-EMPTY",
                line_no="10",
                material_code="MAT-EMPTY",
                material_name="空BOM物料",
                qty=1,
                plan_date="2027-01-01",
                project_code="",
                owner_name="测试",
                department="工程部",
                customer="客户",
                creator="测试",
            )
        ],
        bom_parent_codes={"MAT-EMPTY"},
    )
    empty_findings = rule.evaluate(AuditContext(dataset=empty_bom_ds, now=NOW))
    assert len(empty_findings) == 1
    assert empty_findings[0].severity == "CRITICAL"
    assert "子件行数为 0" in empty_findings[0].detail_json["severity_reason"]


def test_code_mismatch_levenshtein_inx_vs_imx_and_warning_distance() -> None:
    assert levenshtein_distance("INX2612SHSS-ZBQ", "IMX2612SHSS-ZBQ") == 1
    assert levenshtein_distance("IMX2601SHSS-ZBQ", "IMX2611SHSS-ZBQ") == 1
    diffs = compute_char_diffs("INX2612SHSS-ZBQ", "IMX2612SHSS-ZBQ")
    assert diffs == [
        {
            "op": "substitute",
            "soIndex": 1,
            "materialIndex": 1,
            "soChar": "N",
            "materialChar": "M",
        }
    ]

    raw = _fixture_raw()
    dataset = _dataset(raw)
    findings = CodeMismatchRule().evaluate(AuditContext(dataset=dataset, now=NOW))
    critical = [f for f in findings if f.doc_no == "INX2612SHSS-ZBQ"]
    assert len(critical) == 1
    assert critical[0].severity == "CRITICAL"
    assert critical[0].detail_json["edit_distance"] == 1
    assert critical[0].detail_json["char_diffs"][0]["soChar"] == "N"
    assert critical[0].detail_json["char_diffs"][0]["materialChar"] == "M"

    far_line = SalesOrderLine(
        doc_no="IMX2611AAAA-001",
        line_no="10",
        material_code="IMX2612BBBB-002",
        material_name="远距离差异物料",
        qty=1,
        plan_date="2027-01-01",
        project_code="IMX2611AAAA",
        owner_name="测试",
        department="储能组",
        customer="客户",
        creator="测试",
    )
    far_findings = CodeMismatchRule().evaluate(
        AuditContext(dataset=SourceDataset(sales_lines=[far_line]), now=NOW)
    )
    assert len(far_findings) == 1
    assert far_findings[0].severity == "WARNING"
    assert far_findings[0].detail_json["edit_distance"] >= 3


def test_bom_diff_structured_changes() -> None:
    old_components = [
        {"child_code": "COMP-A", "child_name": "A", "dosage": 2, "scrap_rate": 0, "is_virtual": False},
        {"child_code": "COMP-B", "child_name": "B", "dosage": 1, "scrap_rate": 0, "is_virtual": False},
    ]
    new_components = [
        {"child_code": "COMP-A", "child_name": "A", "dosage": 3, "scrap_rate": 0.02, "is_virtual": True},
        {"child_code": "COMP-C", "child_name": "C", "dosage": 1, "scrap_rate": 0, "is_virtual": False},
    ]
    diff = compute_bom_diff(old_components, new_components)
    assert diff["counts"] == {
        "added": 1,
        "removed": 1,
        "dosage_changed": 1,
        "attr_changed": 1,
        "total": 4,
    }
    assert diff["added"][0]["child_code"] == "COMP-C"
    assert diff["removed"][0]["child_code"] == "COMP-B"
    assert diff["dosage_changed"][0]["old_dosage"] == 2
    assert diff["dosage_changed"][0]["new_dosage"] == 3
    assert diff["attr_changed"][0]["new_is_virtual"] is True


def test_levenshtein_helpers_symmetric() -> None:
    assert levenshtein_distance("abc", "abc") == 0
    assert levenshtein_distance("abc", "ab") == 1
    assert levenshtein_distance("", "abc") == 3
    ops = compute_char_diffs("IMX2601", "IMX2611")
    assert len(ops) == 1 and ops[0]["op"] == "substitute"


def test_email_html_render_and_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "MRP_AUDIT_RECIPIENTS_ENGINEERING", "eng@example.com")
    monkeypatch.setattr(settings, "MRP_AUDIT_RECIPIENTS_PLANNING", "plan@example.com")
    monkeypatch.setattr(settings, "MRP_AUDIT_RECIPIENTS_PURCHASING", "buy@example.com")
    run = {
        "id": "run-1",
        "run_no": "MRP-TEST-001",
        "started_at": datetime(2026, 12, 17, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
        "finished_at": datetime(2026, 12, 17, 8, 1, tzinfo=ZoneInfo("Asia/Shanghai")),
        "summary_json": {"missing_bom": {"doc_count": 1, "total_qty": 2}},
    }
    issues = [
        {
            "id": "i1",
            "run_id": "run-1",
            "rule_code": "MISSING_BOM",
            "severity": "CRITICAL",
            "doc_type": "SALES_ORDER",
            "doc_no": "SO<1>",
            "material_code": "MAT-1",
            "material_name": "物料<A>",
            "project_code": "PRJ-1",
            "owner_name": "张三",
            "detail_json": {
                "source_label": "销售订单",
                "line_no": "10",
                "qty": 2,
                "plan_date": "2027-01-01",
                "severity_reason": "未找到有效已审核 BOM",
            },
            "ack_status": "OPEN",
        },
        {
            "id": "i2",
            "run_id": "run-1",
            "rule_code": "BOM_DIFF",
            "severity": "INFO",
            "doc_type": "BOM",
            "doc_no": "IMX-PARENT",
            "material_code": "IMX-PARENT",
            "material_name": "设计阶段变更",
            "detail_json": {"counts": {"added": 1, "removed": 0, "dosage_changed": 0, "attr_changed": 0}},
            "ack_status": "OPEN",
        },
    ]
    alerts = select_alert_issues(issues)
    assert [i["id"] for i in alerts] == ["i1"]
    recipients, groups = resolve_recipients(alerts)
    assert "eng@example.com" in recipients and "plan@example.com" in recipients
    assert "buy@example.com" not in recipients
    assert groups["purchasing"] == ["buy@example.com"]
    subject, html_doc, _ = render_email_html(run, issues)
    assert "MRP数据门禁巡检告警" in subject and "1 项" in subject
    assert "MRP 数据门禁只读巡检日报" in html_doc
    assert "SO&lt;1&gt;" in html_doc
    assert "物料&lt;A&gt;" in html_doc
    assert "设计阶段变更" not in html_doc


def test_scheduler_next_run_calculation() -> None:
    cst = ZoneInfo("Asia/Shanghai")
    now = datetime(2026, 12, 17, 8, 30, tzinfo=cst)
    nxt = compute_next_run(now, ["08:00", "21:30"])
    assert nxt == datetime(2026, 12, 17, 21, 30, tzinfo=cst)
    now2 = datetime(2026, 12, 17, 21, 31, tzinfo=cst)
    nxt2 = compute_next_run(now2, ["08:00", "21:30"])
    assert nxt2 == datetime(2026, 12, 18, 8, 0, tzinfo=cst)


# ==================== Service & API integration tests ====================


@pytest.mark.asyncio
async def test_audit_baseline_diff_downstream_resolved_and_whitelist() -> None:
    await _cleanup_audit_tables()
    orig_enabled = settings.MRP_AUDIT_EMAIL_ENABLED
    orig_exempt = settings.MRP_AUDIT_EXEMPT_CATEGORIES
    settings.MRP_AUDIT_EMAIL_ENABLED = False
    settings.MRP_AUDIT_EXEMPT_CATEGORIES = "纯外购"
    try:
        async with MainSessionLocal() as db:
            # 1) 首次巡检：BOM 基线入库，不产生 BOM_DIFF 告警
            raw1 = _fixture_raw()
            run1 = await service.run_audit(
                db, trigger_type="MANUAL", provider=YonSuiteFixtureAdapter(raw1)
            )
            assert run1["status"] == "SUCCESS"
            assert run1["summary"]["bom_diff"]["baseline_count"] == 1
            assert run1["summary"]["bom_diff"]["count"] == 0
            assert run1["summary"]["missing_bom"]["count"] == 3
            assert run1["summary"]["missing_bom"]["critical"] == 2
            assert run1["summary"]["missing_bom"]["warning"] == 1
            assert run1["summary"]["missing_bom"]["doc_count"] == 3
            assert run1["summary"]["missing_bom"]["total_qty"] == 19.0
            assert run1["summary"]["code_mismatch"]["count"] == 1
            assert run1["notifyLogs"][0]["status"] == "SKIPPED_DISABLED"

            snap_count = int(
                (
                    await db.execute(
                        text("SELECT COUNT(*) FROM mrp_audit_bom_snapshots WHERE is_latest")
                    )
                ).scalar()
                or 0
            )
            assert snap_count == 1

            # 2) 重复跑批幂等：无变化不新增快照、不重复异常、不重复通知日志
            run2 = await service.run_audit(
                db, trigger_type="MANUAL", provider=YonSuiteFixtureAdapter(raw1)
            )
            assert run2["status"] == "SUCCESS"
            assert run2["summary"]["bom_diff"]["unchanged_count"] == 1
            assert run2["summary"]["bom_diff"]["count"] == 0
            total_snaps = int(
                (await db.execute(text("SELECT COUNT(*) FROM mrp_audit_bom_snapshots"))).scalar()
                or 0
            )
            assert total_snaps == 1
            run2_issues, meta2 = await service.list_issues(db, run_id=run2["id"])
            assert meta2["total"] == 4
            log_cnt = int(
                (
                    await db.execute(
                        text(
                            "SELECT COUNT(*) FROM mrp_audit_notify_logs WHERE run_id = :r"
                        ),
                        {"r": run2["id"]},
                    )
                ).scalar()
                or 0
            )
            assert log_cnt == 1
            fingerprints = [i["fingerprint"] for i in run2_issues]
            assert len(fingerprints) == len(set(fingerprints))

            # 3) 白名单处置：将某指纹标记 IGNORED_WHITELIST，后续批次继承且不重复标红
            missing_issue = next(i for i in run2_issues if i["docNo"] == "SO-2026-0002")
            acked = await service.ack_issue(
                db,
                missing_issue["id"],
                ack_status="IGNORED_WHITELIST",
                ack_note="纯外购子项确认忽略",
                user={"sub": "dev-admin", "name": "Dev Admin"},
            )
            assert acked["ackStatus"] == "IGNORED_WHITELIST"

            # 4) 二次变更 BOM + 下游在制单据 -> CRITICAL，且指纹继承白名单状态
            raw3 = _fixture_raw()
            bom_rows = raw3["mfg_bom"]
            for row in bom_rows:
                if row["bomId"] == "BOM-DEMO-001" and row["bomComponent_productCode"] == "COMP-A":
                    row["versionCode"] = "1.01"
                    row["BomComponent_quantity"] = 3
                    row["BomComponent_scrap"] = 0.02
                    row["bomComponent_isVirtual"] = 1
            bom_rows = [r for r in bom_rows if not (
                r["bomId"] == "BOM-DEMO-001" and r["bomComponent_productCode"] == "COMP-B"
            )]
            new_comp = copy.deepcopy(bom_rows[0])
            new_comp.update(
                {
                    "versionCode": "1.01",
                    "bomComponent_productCode": "COMP-C",
                    "bomComponent_productName": "新增子件C",
                    "BomComponent_quantity": 4,
                    "BomComponent_scrap": 0.0,
                    "bomComponent_isVirtual": 0,
                    "bomComponent_lineNo": 30,
                }
            )
            bom_rows.append(new_comp)
            raw3["mfg_bom"] = bom_rows

            run3 = await service.run_audit(
                db, trigger_type="MANUAL", provider=YonSuiteFixtureAdapter(raw3)
            )
            assert run3["summary"]["bom_diff"]["changed_count"] == 1
            run3_issues, _ = await service.list_issues(db, run_id=run3["id"], page_size=50)
            diff_issue = next(i for i in run3_issues if i["ruleCode"] == "BOM_DIFF")
            assert diff_issue["severity"] == "CRITICAL"
            detail = diff_issue["detail"]
            assert detail["counts"] == {
                "added": 1,
                "removed": 1,
                "dosage_changed": 1,
                "attr_changed": 1,
                "total": 4,
            }
            downstream_types = {d["doc_type"] for d in detail["downstream_docs"]}
            assert "PURCHASE_REQUISITION" in downstream_types
            assert "PURCHASE_ORDER" in downstream_types
            assert "PRODUCTION_ORDER" in downstream_types
            assert "SUBCONTRACT_ORDER" in downstream_types
            # 已关闭下游单据不在受影响列表中
            assert all(d["doc_no"] not in ("QG20261101000009", "CG20261101000009")
                       for d in detail["downstream_docs"])
            inherited_issue = next(
                i for i in run3_issues if i["docNo"] == "SO-2026-0002" and i["ruleCode"] == "MISSING_BOM"
            )
            assert inherited_issue["ackStatus"] == "IGNORED_WHITELIST"

            # 5) 历史问题自动 RESOLVED：新批次移除编码错位订单，上一批次 OPEN 指纹自动关闭
            raw4 = copy.deepcopy(raw3)
            raw4["sales_order"] = [
                o for o in raw4["sales_order"] if o["code"] != "INX2612SHSS-ZBQ"
            ]
            run4 = await service.run_audit(
                db, trigger_type="MANUAL", provider=YonSuiteFixtureAdapter(raw4)
            )
            assert run4["status"] == "SUCCESS"
            prev_issue = next(i for i in run3_issues if i["ruleCode"] == "CODE_MISMATCH")
            resolved_row = (
                await db.execute(
                    text("SELECT ack_status, ack_by FROM mrp_audit_issues WHERE id = :id"),
                    {"id": prev_issue["id"]},
                )
            ).mappings().first()
            assert resolved_row["ack_status"] == "RESOLVED"
            assert resolved_row["ack_by"] == "SYSTEM"
            run4_issues, _ = await service.list_issues(db, run_id=run4["id"], page_size=50)
            assert all(i["ruleCode"] != "CODE_MISMATCH" for i in run4_issues)

            # 6) 概览 KPI 与最近 14 天趋势
            overview = await service.get_overview(db)
            assert overview["latestRun"]["id"] == run4["id"]
            assert len(overview["trend"]) == 14
            assert overview["kpis"]["pendingTotal"] >= 1
    finally:
        settings.MRP_AUDIT_EMAIL_ENABLED = orig_enabled
        settings.MRP_AUDIT_EXEMPT_CATEGORIES = orig_exempt
        await _cleanup_audit_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_audit_api_endpoints_and_csv_export(monkeypatch: pytest.MonkeyPatch) -> None:
    await _cleanup_audit_tables()
    monkeypatch.setattr(settings, "MRP_AUDIT_DATA_SOURCE", "fixtures")
    monkeypatch.setattr(settings, "MRP_AUDIT_EMAIL_ENABLED", False)
    monkeypatch.setattr(settings, "MRP_AUDIT_EXEMPT_CATEGORIES", "纯外购")
    monkeypatch.setattr(settings, "MRP_AUDIT_RECIPIENTS_ENGINEERING", "eng@example.com")
    monkeypatch.setattr(settings, "MRP_AUDIT_RECIPIENTS_PLANNING", "plan@example.com")
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            trig = await client.post("/api/v1/mrp-audit/runs/trigger")
            assert trig.status_code == 200
            run = trig.json()["data"]
            run_id = run["id"]
            assert run["status"] == "SUCCESS"

            # 列表筛选与关键字
            issues_resp = await client.get(
                "/api/v1/mrp-audit/issues",
                params={"run_id": run_id, "ack_status": "OPEN", "page": 1, "page_size": 10},
            )
            assert issues_resp.status_code == 200
            body = issues_resp.json()
            assert body["meta"]["total"] == 4
            first_issue = body["data"][0]

            kw_resp = await client.get(
                "/api/v1/mrp-audit/issues",
                params={"run_id": run_id, "keyword": "INX2612SHSS"},
            )
            assert kw_resp.status_code == 200
            assert kw_resp.json()["meta"]["total"] == 1
            assert kw_resp.json()["data"][0]["ruleCode"] == "CODE_MISMATCH"

            # 处置
            ack_resp = await client.patch(
                f"/api/v1/mrp-audit/issues/{first_issue['id']}/ack",
                json={"ackStatus": "ACKNOWLEDGED", "ackNote": "已通知工程补建 BOM"},
            )
            assert ack_resp.status_code == 200
            assert ack_resp.json()["data"]["ackStatus"] == "ACKNOWLEDGED"
            assert ack_resp.json()["data"]["ackNote"] == "已通知工程补建 BOM"

            # 非法筛选参数 422
            bad = await client.get(
                "/api/v1/mrp-audit/issues", params={"rule_code": "INVALID"}
            )
            assert bad.status_code == 422

            # CSV 导出（UTF-8 BOM 且含中文表头）
            csv_resp = await client.get(
                "/api/v1/mrp-audit/issues/export", params={"run_id": run_id}
            )
            assert csv_resp.status_code == 200
            assert "text/csv" in csv_resp.headers["content-type"]
            csv_text = csv_resp.content.decode("utf-8")
            assert csv_text.startswith("﻿规则,等级,处置状态")
            assert "无有效BOM" in csv_text

            # 邮件预览
            prev = await client.get(f"/api/v1/mrp-audit/runs/{run_id}/email-preview")
            assert prev.status_code == 200
            prev_body = prev.json()
            assert prev_body["runId"] == run_id
            assert "MRP 数据门禁只读巡检日报" in prev_body["html"]
            assert "eng@example.com" in prev_body["recipients"]
            assert prev_body["emailEnabled"] is False

            # 概览与历史批次
            ov = await client.get("/api/v1/mrp-audit/overview")
            assert ov.status_code == 200
            ov_body = ov.json()
            assert ov_body["latestRun"]["id"] == run_id
            assert ov_body["kpis"]["missingBomDocCount"] == 3
            assert len(ov_body["trend"]) == 14
            runs = await client.get("/api/v1/mrp-audit/runs", params={"page": 1, "page_size": 5})
            assert runs.status_code == 200
            assert runs.json()["meta"]["total"] == 1
            assert runs.json()["data"][0]["notifyLogs"][0]["status"] == "SKIPPED_DISABLED"

            prev_404 = await client.get("/api/v1/mrp-audit/runs/nope/email-preview")
            assert prev_404.status_code == 404
    finally:
        await _cleanup_audit_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_audit_returns_409() -> None:
    await _cleanup_audit_tables()
    await service._PROCESS_LOCK.acquire()
    try:
        async with MainSessionLocal() as db:
            with pytest.raises(HTTPException) as exc_info:
                await service.run_audit(db, trigger_type="MANUAL")
            assert exc_info.value.status_code == 409
    finally:
        service._PROCESS_LOCK.release()
        await _cleanup_audit_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
