from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.core.config import settings
from app.sync.ys_sync import YsMirrorSyncRunner

router = APIRouter(prefix="/api/sync", tags=["ys-sync"])


@router.get("/status")
async def get_sync_status(_user: dict = Depends(get_current_user)):
    return {
        "enabled": settings.YS_SYNC_ENABLED,
        "mode": settings.YS_SYNC_MODE,
        "qps_limit": settings.YS_SYNC_QPS_LIMIT,
        "max_pages": settings.YS_SYNC_MAX_PAGES,
    }


@router.post("/trigger/{domain}")
async def trigger_sync(domain: str, _user: dict = Depends(get_current_user)):
    runner = YsMirrorSyncRunner()
    return await runner.run(domain=domain)
