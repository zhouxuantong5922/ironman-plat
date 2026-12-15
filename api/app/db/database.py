from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

# 1. 主业务库引擎
main_engine = create_async_engine(
    settings.main_db_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)
MainSessionLocal = async_sessionmaker(main_engine, expire_on_commit=False)

# 2. 用友镜像库引擎（独立连接池，隔离大查询与主业务）
ys_mirror_engine = create_async_engine(
    settings.ys_mirror_db_url,
    pool_size=10,
    max_overflow=10,
    pool_pre_ping=True,
)
YsMirrorSessionLocal = async_sessionmaker(ys_mirror_engine, expire_on_commit=False)


async def get_main_db() -> AsyncGenerator[AsyncSession, None]:
    async with MainSessionLocal() as session:
        yield session


async def get_ys_mirror_db() -> AsyncGenerator[AsyncSession, None]:
    async with YsMirrorSessionLocal() as session:
        yield session
