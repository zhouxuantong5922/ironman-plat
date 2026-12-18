from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.database import main_engine, ys_mirror_engine
from app.modules.mrp_audit.router import router as mrp_audit_router
from app.modules.mrp_audit.scheduler import start_scheduler, stop_scheduler
from app.routers import (
    analytics,
    auth,
    cockpit,
    fde,
    gross_margin,
    health,
    mrp,
    rbac,
    receivables,
    sync,
)
from app.sync.dingtalk_sync import (
    start_dingtalk_sync_scheduler,
    stop_dingtalk_sync_scheduler,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scheduler_handle = start_scheduler()
    dt_sync_task = start_dingtalk_sync_scheduler()
    try:
        yield
    finally:
        await stop_dingtalk_sync_scheduler(dt_sync_task)
        await stop_scheduler(scheduler_handle)
        await main_engine.dispose()
        await ys_mirror_engine.dispose()


app = FastAPI(
    title="Ironman Enterprise Unified Platform API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(rbac.router)
app.include_router(sync.router)
app.include_router(gross_margin.router)
app.include_router(cockpit.router)
app.include_router(receivables.router)
app.include_router(mrp.router)
app.include_router(analytics.router)
app.include_router(fde.router)
app.include_router(mrp_audit_router)
