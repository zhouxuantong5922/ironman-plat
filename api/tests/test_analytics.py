import httpx
import pytest

from app.db.database import main_engine, ys_mirror_engine
from app.main import app


@pytest.mark.asyncio
async def test_analytics_overview_filter_options_and_export() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            overview = await client.get("/api/analytics/overview")
            assert overview.status_code == 200
            data = overview.json()["data"]
            assert "kpis" in data
            assert "monthly_trend" in data
            assert "by_department" in data
            assert "by_sales_type" in data
            assert "top_customers" in data
            assert "top_vendors" in data
            assert data["kpis"]["order_count"] >= 0
            assert data["kpis"]["mrp_project_count"] >= 0
            assert data["kpis"]["ar_unpaid_total"] >= 0

            # 带筛选条件 + SQL 注入字符安全过滤
            filtered = await client.get(
                "/api/analytics/overview",
                params={
                    "domain": "sales",
                    "customer": "' OR '1'='1; DROP TABLE cockpit_order_gross_margins; --",
                },
            )
            assert filtered.status_code == 200
            assert filtered.json()["data"]["kpis"]["order_count"] == 0

            fo = await client.get("/api/analytics/filter-options")
            assert fo.status_code == 200
            fo_data = fo.json()["data"]
            assert isinstance(fo_data["sales_depts"], list)
            assert isinstance(fo_data["customers"], list)
            assert isinstance(fo_data["sales_types"], list)
            assert isinstance(fo_data["available_years"], list)
            assert len(fo_data["domains"]) >= 4

            export_resp = await client.get("/api/analytics/export")
            assert export_resp.status_code == 200
            assert "text/csv" in export_resp.headers.get("content-type", "")
            assert export_resp.text.startswith("\ufeff")
            assert "账期" in export_resp.text or "维度" in export_resp.text
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


@pytest.mark.asyncio
async def test_analytics_supplier_prices_pagination_injection_drilldown_and_export() -> None:
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 分页上限与排序白名单校验
            too_large = await client.get(
                "/api/analytics/supplier-prices",
                params={"page": 1, "pageSize": 500},
            )
            assert too_large.status_code == 422

            bad_sort = await client.get(
                "/api/analytics/supplier-prices",
                params={"sortBy": "id; DROP TABLE sync_ys_records; --"},
            )
            assert bad_sort.status_code == 422

            # 正常查询
            resp = await client.get(
                "/api/analytics/supplier-prices",
                params={
                    "sourceUnit": "scm_purchase_order",
                    "priceMode": "tax_included",
                    "page": 1,
                    "pageSize": 10,
                },
            )
            assert resp.status_code == 200
            payload = resp.json()["data"]
            assert "kpis" in payload
            assert "rows" in payload
            assert payload["page"] == 1
            assert payload["pageSize"] == 10
            assert payload["total"] >= 0
            assert payload["totalPages"] >= 0
            assert len(payload["rows"]) <= 10

            # 防 SQL 注入搜索
            inj = await client.get(
                "/api/analytics/supplier-prices",
                params={"search": "' UNION SELECT 1,2,3 --", "page": 1, "pageSize": 10},
            )
            assert inj.status_code == 200
            assert inj.json()["data"]["rows"] == []

            # 钻取测试（若有数据则用真实供应商+物料，否则用占位值检验结构）
            if payload["rows"]:
                first = payload["rows"][0]
                v_code = first["vendorCode"]
                m_code = first["materialCode"]
            else:
                v_code = "UNKNOWN_VENDOR"
                m_code = "UNKNOWN_MAT"

            drill = await client.get(
                "/api/analytics/supplier-prices/drilldown",
                params={
                    "vendorCode": v_code,
                    "materialCode": m_code,
                    "sourceUnit": "scm_purchase_order",
                    "priceMode": "tax_included",
                },
            )
            assert drill.status_code == 200
            drill_data = drill.json()["data"]
            assert "orders" in drill_data
            assert "peerVendors" in drill_data

            # CSV 流式导出
            exp = await client.get(
                "/api/analytics/supplier-prices/export",
                params={"sourceUnit": "scm_purchase_order", "priceMode": "tax_excluded"},
            )
            assert exp.status_code == 200
            assert "text/csv" in exp.headers.get("content-type", "")
            assert exp.text.startswith("\ufeff")
            assert "供应商,物料编码" in exp.text
    finally:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
