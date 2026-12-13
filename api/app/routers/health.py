from fastapi import APIRouter
from sqlalchemy import text
from app.db.database import main_engine, ys_mirror_engine

router = APIRouter(prefix="/api", tags=["system"])


async def _check_engine(engine) -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:
        return f"error: {type(exc).__name__}"


@router.get("/health")
async def health_check():
    main_status = await _check_engine(main_engine)
    mirror_status = await _check_engine(ys_mirror_engine)
    return {
        "status": "ok" if main_status == "ok" and mirror_status == "ok" else "degraded",
        "databases": {
            "main": main_status,
            "ys_mirror": mirror_status,
        },
    }
