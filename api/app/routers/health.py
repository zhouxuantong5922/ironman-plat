from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import settings
from app.db.database import main_engine, ys_mirror_engine

router = APIRouter(prefix="/api", tags=["system"])


class HealthDatabases(BaseModel):
    main: str
    ys_mirror: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    databases: HealthDatabases
    node_env: str
    ys_sync_enabled: bool
    ys_sync_mode: str


async def _check_engine(engine) -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    main_status = await _check_engine(main_engine)
    mirror_status = await _check_engine(ys_mirror_engine)
    return HealthResponse(
        status="ok" if main_status == "ok" and mirror_status == "ok" else "degraded",
        databases=HealthDatabases(
            main=main_status,
            ys_mirror=mirror_status,
        ),
        node_env=settings.NODE_ENV,
        ys_sync_enabled=settings.YS_SYNC_ENABLED,
        ys_sync_mode=settings.YS_SYNC_MODE,
    )
