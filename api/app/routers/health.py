from functools import lru_cache
from pathlib import Path
from typing import Literal

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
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
    db_revision: str | None = None
    db_head: str | None = None
    db_schema_synced: bool = True


@lru_cache(maxsize=1)
def get_code_alembic_head() -> str | None:
    """静态解析镜像内置 Alembic 迁移链的唯一 head 版本（进程生命周期内仅解析一次）。"""
    api_root = Path(__file__).resolve().parents[2]
    ini_path = api_root / "alembic.ini"
    if not ini_path.exists():
        return None
    try:
        cfg = AlembicConfig(str(ini_path))
        cfg.set_main_option("script_location", str(api_root / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        heads = script.get_heads()
        return ",".join(heads) if heads else None
    except Exception:  # noqa: BLE001
        return None


async def _check_main_engine_and_revision() -> tuple[str, str | None]:
    try:
        async with main_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            try:
                rev_rows = (
                    await conn.execute(text("SELECT version_num FROM alembic_version"))
                ).scalars().all()
                db_rev = ",".join(str(r) for r in rev_rows if r) or None
            except Exception:  # noqa: BLE001
                db_rev = None
        return "ok", db_rev
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}", None


async def _check_engine(engine) -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"error: {type(exc).__name__}"


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    main_status, db_rev = await _check_main_engine_and_revision()
    mirror_status = await _check_engine(ys_mirror_engine)
    db_head = get_code_alembic_head()
    # 仅当成功解析到代码 head 且主库连通时，强校验 db_rev == db_head
    schema_synced = (
        True
        if (main_status != "ok" or not db_head)
        else (db_rev == db_head)
    )
    overall_ok = main_status == "ok" and mirror_status == "ok" and schema_synced
    return HealthResponse(
        status="ok" if overall_ok else "degraded",
        databases=HealthDatabases(
            main=main_status if schema_synced else f"schema_mismatch({db_rev or 'none'}!={db_head})",
            ys_mirror=mirror_status,
        ),
        node_env=settings.NODE_ENV,
        ys_sync_enabled=settings.YS_SYNC_ENABLED,
        ys_sync_mode=settings.YS_SYNC_MODE,
        db_revision=db_rev,
        db_head=db_head,
        db_schema_synced=schema_synced,
    )
