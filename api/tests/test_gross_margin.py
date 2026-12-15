import unittest

import httpx

from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine
from app.main import app


class GrossMarginApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()

    async def test_auth_required_when_dev_bypass_disabled(self) -> None:
        orig_bypass = settings.AUTH_DEV_BYPASS
        settings.AUTH_DEV_BYPASS = False
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                for path in (
                    "/api/gross-margin/overview",
                    "/api/gross-margin/filter-options",
                    "/api/gross-margin/status",
                    "/api/gross-margin/drilldown?order_no=TEST",
                    "/api/gross-margin/export",
                ):
                    resp = await client.get(path)
                    self.assertEqual(resp.status_code, 401, f"Expected 401 for GET {path}")

                post_resp = await client.post(
                    "/api/gross-margin/selection-summary",
                    json={"orderNos": ["XSDD20251118000004"]},
                )
                self.assertEqual(post_resp.status_code, 401)
        finally:
            settings.AUTH_DEV_BYPASS = orig_bypass

    async def test_openapi_schema_contract(self) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/openapi.json")
            self.assertEqual(resp.status_code, 200)
            spec = resp.json()
            paths = spec["paths"]
            for expected in (
                "/api/gross-margin/overview",
                "/api/gross-margin/filter-options",
                "/api/gross-margin/status",
                "/api/gross-margin/selection-summary",
                "/api/gross-margin/drilldown",
                "/api/gross-margin/export",
            ):
                self.assertIn(expected, paths)
            schemas = spec["components"]["schemas"]
            self.assertIn("GmOverviewResponse", schemas)
            self.assertIn("GmOrderRow", schemas)
            self.assertIn("GmDrilldownResponse", schemas)

    async def test_overview_pagination_filters_and_injection_safety(self) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. snake_case pagination & filter
            r1 = await client.get(
                "/api/gross-margin/overview",
                params={
                    "basis": "order",
                    "page": 1,
                    "page_size": 5,
                    "sales_type": "EPC项目",
                    "time_granularity": "quarter",
                },
            )
            self.assertEqual(r1.status_code, 200)
            d1 = r1.json()["data"]
            self.assertEqual(d1["page"], 1)
            self.assertEqual(d1["pageSize"], 5)
            self.assertGreater(d1["total"], 0)
            self.assertLessEqual(len(d1["rows"]), 5)
            self.assertTrue(all(row["salesType"] == "EPC项目" for row in d1["rows"]))
            self.assertGreater(d1["scopeMetadata"]["totalWideRowCount"], 4000)

            # 2. legacy camelCase query compatibility & parameterized SQL injection defense
            r2 = await client.get(
                "/api/gross-margin/overview",
                params={
                    "basis": "realized",
                    "pageSize": 10,
                    "qualityFilter": "missing_cost",
                    "search": "' OR '1'='1",
                },
            )
            self.assertEqual(r2.status_code, 200)
            d2 = r2.json()["data"]
            self.assertEqual(d2["total"], 0)
            self.assertEqual(d2["rows"], [])

    async def test_status_filter_options_selection_drilldown_and_export(self) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            st = await client.get("/api/gross-margin/status")
            self.assertEqual(st.status_code, 200)
            self.assertGreater(st.json()["data"]["total"], 4000)

            fo = await client.get("/api/gross-margin/filter-options")
            self.assertEqual(fo.status_code, 200)
            self.assertIn("EPC项目", fo.json()["data"]["salesTypes"])

            # Fetch 2 real order numbers for selection & drilldown
            ov = await client.get(
                "/api/gross-margin/overview",
                params={"cost_basis": "bom", "page_size": 2},
            )
            rows = ov.json()["data"]["rows"]
            self.assertGreaterEqual(len(rows), 1)
            order_nos = [r["orderNo"] for r in rows]

            sel = await client.post(
                "/api/gross-margin/selection-summary",
                json={"orderNos": order_nos, "laborOverheadPct": 8.0},
            )
            self.assertEqual(sel.status_code, 200)
            sel_data = sel.json()["data"]
            self.assertGreaterEqual(sel_data["orderCount"], 1)
            self.assertGreaterEqual(sel_data["lineCount"], 1)

            dd = await client.get(
                "/api/gross-margin/drilldown",
                params={"orderNo": order_nos[0], "laborOverheadPct": 8},
            )
            self.assertEqual(dd.status_code, 200)
            dd_data = dd.json()["data"]
            self.assertEqual(dd_data["orderNo"], order_nos[0])
            self.assertIn("materialVariances", dd_data["attribution"])

            dd_404 = await client.get(
                "/api/gross-margin/drilldown",
                params={"order_no": "NON_EXISTENT_ORDER_999999"},
            )
            self.assertEqual(dd_404.status_code, 404)

            csv_resp = await client.get(
                "/api/gross-margin/export",
                params={"sales_type": "现代服务"},
            )
            self.assertEqual(csv_resp.status_code, 200)
            self.assertIn("text/csv", csv_resp.headers["content-type"])
            text_body = csv_resp.content.decode("utf-8")
            self.assertTrue(text_body.startswith("\ufeff订单号,订单日期,"))


if __name__ == "__main__":
    unittest.main()
