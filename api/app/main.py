import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# [YS_SYNC_UPGRADE_V2]
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.modules.mrp_audit.router import router as mrp_audit_router
from app.modules.mrp_audit.scheduler import start_scheduler, stop_scheduler
from app.routers import (
    ai_hub,
    ai_telemetry,
    analytics,
    auth,
    cockpit,
    digital_employees,
    dms,
    engineering,
    engineering_materials,
    fde,
    fde_gateway,
    gross_margin,
    health,
    mcp_gateway,
    mrp,
    oidc,
    rbac,
    receivables,
    requirements,
    roadmap,
    sync,
    workspace,
)
from app.services.dms_service import (
    start_dms_overdue_reminder_scheduler,
    stop_dms_overdue_reminder_scheduler,
)
from app.services.engineering_service import seed_engineering_defaults
from app.sync.dingtalk_sync import (
    start_dingtalk_sync_scheduler,
    stop_dingtalk_sync_scheduler,
)
from app.sync.ys_sync import cleanup_sync_zombies, graceful_shutdown_sync_tasks

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        async with MainSessionLocal() as db:
            await cleanup_sync_zombies(
                db,
                force_all=False,
                stale_minutes=2,
                reason="API 服务启动自动清理残留僵尸同步状态",
            )
    except Exception:
        logger.warning("API 启动清理僵尸同步状态跳过", exc_info=True)
    try:
        async with MainSessionLocal() as db:
            seed_res = await seed_engineering_defaults(db, actor="api_startup_seed")
            if seed_res.get("rules_inserted") or seed_res.get("mappings_inserted"):
                logger.info("API 启动已自动幂等初始化工程技术域默认配置: %s", seed_res)
    except Exception:
        logger.warning("API 启动初始化工程技术域默认配置跳过（可能尚未执行迁移）", exc_info=True)
    scheduler_handle = start_scheduler()
    dt_sync_task = start_dingtalk_sync_scheduler()
    dms_reminder_task = start_dms_overdue_reminder_scheduler()
    try:
        yield
    finally:
        await graceful_shutdown_sync_tasks(wait_seconds=6.0)
        await stop_dms_overdue_reminder_scheduler(dms_reminder_task)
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
app.include_router(oidc.oidc_api_router)
app.include_router(oidc.oidc_short_router)
app.include_router(oidc.oidc_admin_router)
app.include_router(dms.router)
app.include_router(rbac.router)
app.include_router(sync.router)
app.include_router(gross_margin.router)
app.include_router(cockpit.router)
app.include_router(receivables.router)
app.include_router(mrp.router)
app.include_router(analytics.router)
app.include_router(fde.router)
app.include_router(requirements.router)
app.include_router(roadmap.router)
app.include_router(ai_hub.router)
app.include_router(mrp_audit_router)
app.include_router(engineering.router)
app.include_router(engineering_materials.router)
app.include_router(workspace.router)
app.include_router(fde_gateway.router)
app.include_router(fde_gateway.llm_proxy_router)
app.include_router(mcp_gateway.router)
app.include_router(digital_employees.router)
app.include_router(ai_telemetry.router)
