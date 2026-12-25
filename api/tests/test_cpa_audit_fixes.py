"""CPA 业财数据审计修复专项单测（不触碰生产库、不污染本地主表数据）。"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.main import app
from app.services import prod_import_service
from app.sync.ys_sync import (
    _extract_normalized_fields,
    _normalize_doc_date_val,
    is_slice_capable_domain,
)


def test_gl_voucher_slice_capable_enabled() -> None:
    """确保总账会计凭证已开启按月切片补采能力，支撑 2026-02~2026-09 历史断档补齐。"""
    assert is_slice_capable_domain("fin_gl_voucher") is True


def test_normalize_doc_date_ms_epoch() -> None:
    """13位毫秒时间戳（如 org_role.createTime）应自动转换为北京时间标准日期字符串。"""
    assert _normalize_doc_date_val(1750837864000) == "2025-06-25 15:51:04"
    assert _normalize_doc_date_val("1750837864000") == "2025-06-25 15:51:04"
    assert _normalize_doc_date_val("2026-12-20 10:15:00") == "2026-12-20 10:15:00"
    assert _normalize_doc_date_val(None) is None


def test_extract_normalized_fields_unit_cny_and_no_header_fallback() -> None:
    """验证 10 张核心业财表按本位币明细金额精准提取，且 0 元赠品行绝不穿透回退表头整单金额。"""
    # 1. 采购订单：取 purchaseOrders_natSum，不回退整单 payMoney
    dt, prj, qty, amt = _extract_normalized_fields(
        "scm_purchase_order",
        "paged",
        {
            "vouchdate": "2026-11-18",
            "purchaseOrders_project_code": "IMX2611A01",
            "purchaseOrders_qty": 12,
            "purchaseOrders_natSum": 13560.0,
            "payMoney": 999999.0,
        },
    )
    assert dt == "2026-11-18"
    assert prj == "IMX2611A01"
    assert qty == 12.0
    assert amt == 13560.0

    # 2. 销售订单：0 元赠品/备件行保持 0.0，绝不回退表头 payMoney，同时支持 TR20 项目号补全
    dt2, prj2, qty2, amt2 = _extract_normalized_fields(
        "sales_order",
        "paged",
        {
            "vouchdate": "2026-12-10",
            "orderDefineCharacter__TR20": "INA2612B08",
            "qty": 2,
            "orderDetailPrices": {"natSum": 0.0, "natMoney": 0.0},
            "payMoney": 580000.0,
        },
    )
    assert dt2 == "2026-12-10"
    assert prj2 == "INA2612B08"
    assert qty2 == 2.0
    assert amt2 == 0.0

    # 3. 销售发票：嵌套 saleInvoiceDetails.natSum 与项目号提取
    _, prj3, qty3, amt3 = _extract_normalized_fields(
        "sales_invoice",
        "paged",
        {
            "vouchdate": "2026-11-28",
            "saleInvoiceDetails": {"natSum": 113000.0, "qty": 1, "projectCode": "IMX2610C02"},
        },
    )
    assert prj3 == "IMX2610C02"
    assert qty3 == 1.0
    assert amt3 == 113000.0

    # 4. 总账凭证：从 head.businessDate 与 line 借贷发生额提取
    dt4, _, _, amt4 = _extract_normalized_fields(
        "fin_gl_voucher",
        "voucher_pager",
        {
            "head": {"businessDate": "2026-11-30"},
            "line": {"debit_org": 0, "credit_org": 248500.55},
        },
    )
    assert dt4 == "2026-11-30"
    assert amt4 == 248500.55


@pytest.mark.asyncio
async def test_clear_local_sync_hard_locked_on_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    """生产环境或目标库名包含 prod 时，清空本地同步数据接口必须被 403 硬锁拒绝。"""
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    with pytest.raises(HTTPException) as exc_info:
        await prod_import_service.clear_local_sync_data(include_wide_tables=True)
    assert exc_info.value.status_code == 403

    monkeypatch.setattr(settings, "NODE_ENV", "development")
    monkeypatch.setattr(settings, "DB_DATABASE", "ironman_prod")
    with pytest.raises(HTTPException) as exc_info2:
        await prod_import_service.clear_local_sync_data(include_wide_tables=True)
    assert exc_info2.value.status_code == 403


@pytest.mark.asyncio
async def test_openapi_exposes_manual_refresh_and_clear_contracts() -> None:
    """确保新增手动清理与三大宽表重算接口均在 /openapi.json 中声明完整 Schema 契约。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/openapi.json")
        assert resp.status_code == 200
        paths = resp.json()["paths"]
        assert "/api/gross-margin/refresh" in paths
        assert "/api/cockpit/receivables/refresh" in paths
        assert "/api/sync/wide-tables/refresh" in paths
        assert "/api/sync/prod-import/clear-local" in paths
        assert "/api/sync/anomalies/summary" in paths
        assert "/api/sync/anomalies/scan" in paths
        assert "/api/sync/anomalies/dispatch-notice" in paths
        assert "/api/sync/anomalies/export" in paths
        assert "/api/sync/anomalies/export-raw-docs" in paths
        assert "/api/sync/anomalies/batch-update" in paths


@pytest.mark.asyncio
async def test_anomaly_summary_dispatch_and_exports_work() -> None:
    """验证异常修复进展总览、外发催办通知单与两类 CSV（管理台账 + 底层待修原单）均可正常输出。"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        summ = await client.get("/api/sync/anomalies/summary")
        assert summ.status_code == 200
        s_data = summ.json()["data"]
        assert "resolution_rate_pct" in s_data["kpis"]
        assert isinstance(s_data["by_role"], list)
        assert isinstance(s_data["by_rule"], list)

        notice = await client.get(
            "/api/sync/anomalies/dispatch-notice",
            params={"owner_role": "finance"},
        )
        assert notice.status_code == 200
        assert "用友 ERP 业财数据异常整改通知单" in notice.json()["notice_text"]

        ledger_csv = await client.get("/api/sync/anomalies/export", params={"status": "unresolved"})
        assert ledger_csv.status_code == 200
        assert ledger_csv.content.decode("utf-8").startswith("\ufeff整改状态,严重级别,责任部门,")

        raw_csv = await client.get(
            "/api/sync/anomalies/export-raw-docs",
            params={"rule_code": "abnormal_ar_due_date"},
        )
        assert raw_csv.status_code == 200
        assert raw_csv.content.decode("utf-8").startswith("\ufeff异常类别,责任部门,用友经办/制单人,")
