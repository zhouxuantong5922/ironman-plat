import asyncio
import time
from typing import Any

import httpx

from app.core.config import settings


class YsMirrorSyncRunner:
    """用友 YonSuite -> DB_YS_MIRROR 同步模板（带并发限流、分页熔断与 Mock/Live 双模式）"""

    def __init__(self) -> None:
        self.mode = settings.YS_SYNC_MODE
        self.qps_limit = max(1, settings.YS_SYNC_QPS_LIMIT)
        self.max_pages = settings.YS_SYNC_MAX_PAGES
        self._semaphore = asyncio.Semaphore(self.qps_limit)

    async def fetch_page(self, client: httpx.AsyncClient, endpoint: str, page: int) -> dict[str, Any]:
        if self.mode == "mock":
            await asyncio.sleep(0.05)
            return {"page": page, "records": [], "has_more": False, "mode": "mock"}

        async with self._semaphore:
            start = time.monotonic()
            resp = await client.get(endpoint, params={"pageIndex": page, "pageSize": 100})
            resp.raise_for_status()
            elapsed = time.monotonic() - start
            min_interval = 1.0 / self.qps_limit
            if elapsed < min_interval:
                await asyncio.sleep(min_interval - elapsed)
            return resp.json()

    async def run(self, domain: str) -> dict[str, Any]:
        synced_pages = 0
        async with httpx.AsyncClient(timeout=30.0) as client:
            for page in range(1, self.max_pages + 1):
                data = await self.fetch_page(client, f"/mock/{domain}", page)
                synced_pages += 1
                if not data.get("has_more"):
                    break
        return {
            "domain": domain,
            "mode": self.mode,
            "synced_pages": synced_pages,
            "status": "completed",
        }
