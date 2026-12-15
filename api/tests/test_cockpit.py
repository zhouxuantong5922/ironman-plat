import unittest

import httpx

from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine
from app.main import app


class CockpitApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self) -> None:
        await main_engine.dispose()
        await ys_mirror_engine.dispose()

    async def test_cockpit_summary_auth_and_data(self) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            orig_bypass = settings.AUTH_DEV_BYPASS
            settings.AUTH_DEV_BYPASS = False
            try:
                unauth = await client.get("/api/cockpit/summary")
                self.assertEqual(unauth.status_code, 401)
            finally:
                settings.AUTH_DEV_BYPASS = orig_bypass

            spec_resp = await client.get("/openapi.json")
            self.assertEqual(spec_resp.status_code, 200)
            spec = spec_resp.json()
            self.assertIn("/api/cockpit/summary", spec["paths"])
            self.assertIn("CockpitSummaryResponse", spec["components"]["schemas"])

            resp = await client.get("/api/cockpit/summary")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()["data"]
            self.assertGreater(data["sync"]["contracts"], 0)
            self.assertGreater(data["sync"]["purchaseOrders"], 0)
            self.assertGreater(data["grossMargin"]["lineCount"], 4000)
            self.assertGreater(data["receivables"]["ledgerCount"], 0)


if __name__ == "__main__":
    unittest.main()
