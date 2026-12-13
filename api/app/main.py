from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db.database import main_engine, ys_mirror_engine
from app.routers import health, sync


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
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
app.include_router(sync.router)
