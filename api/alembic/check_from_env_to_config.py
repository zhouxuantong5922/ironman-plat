import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context

# 确保可导入 api/app
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings  # 按实际 config.py 中的对象名核对

# 若后续引入 SQLAlchemy Base，替换为: from app.db.base import Base; target_metadata = Base.metadata
target_metadata = None

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 注入主业务库连接串（若为 async 驱动但用同步 Alembic，替换为 psycopg 同步协议）
config.set_main_option("sqlalchemy.url", str(settings.DATABASE_URL))

# 仅纳管 ironman-plat 业务前缀表，彻底跳过 NocoBase 系统表与其他 schema
MANAGED_PREFIXES = (
    "sync_",
    "ys_",
    "fde_",
    "mrp_",
    "cockpit_",
    "device_code",
    "mutation_receipts",
)


def include_object(object_, name, type_, reflected, compare_to):
    if type_ == "table":
        if name == "alembic_version":
            return False
        return name.startswith(MANAGED_PREFIXES)
    return True


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
