import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
WEB_DIR = REPO_ROOT / "web"
ALEMBIC_DIR = API_DIR / "alembic"
SQL_DIR = ALEMBIC_DIR / "sql"
VERSIONS_DIR = ALEMBIC_DIR / "versions"
BASELINE_SQL_FILE = SQL_DIR / "baseline_legacy.sql"
VERIFY_DB = "ironman_alembic_verify"

os.chdir(API_DIR)
sys.path.insert(0, str(API_DIR))

import asyncpg  # noqa: E402
from app.core.config import settings  # noqa: E402

CLEAN_TABLES = [
    "cockpit_ar_actions",
    "cockpit_ar_ledgers",
    "cockpit_order_gross_margins",
    "fde_dev_tasks",
    "mrp_bom_snapshots",
    "mrp_material_policies",
    "mrp_project_margins",
    "mrp_simulation_runs",
    "mrp_soft_reservations",
    "mutation_receipts",
    "sync_ys_anomalies",
    "sync_ys_backfill_jobs",
    "sync_ys_cost_ledgers",
    "sync_ys_logs",
    "sync_ys_org_members",
    "sync_ys_purchase_orders",
    "sync_ys_records",
    "sync_ys_sales_contracts",
    "sync_ys_settings",
    "sync_ys_unit_configs",
    "sync_ys_watermarks",
]


def run_cmd(
    cmd: list[str],
    desc: str,
    cwd: Path = API_DIR,
    extra_env: dict[str, str] | None = None,
) -> str:
    print(f"[INFO] {desc}...")
    env = os.environ.copy()
    env["PGPASSWORD"] = settings.DB_PASSWORD
    if extra_env:
        env.update(extra_env)
    res = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[FAIL] {desc} 失败 (exit={res.returncode}):", file=sys.stderr)
        if res.stdout.strip():
            print(res.stdout, file=sys.stderr)
        if res.stderr.strip():
            print(res.stderr, file=sys.stderr)
        sys.exit(res.returncode)
    return res.stdout


def export_baseline_sql() -> None:
    SQL_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        "pg_dump",
        "--schema-only",
        "--no-owner",
        "--no-privileges",
        "-h", settings.DB_HOST,
        "-p", str(settings.DB_PORT),
        "-U", settings.DB_USERNAME,
        "-d", settings.DB_DATABASE,
    ]
    for tbl in CLEAN_TABLES:
        cmd.extend(["-t", f'public."{tbl}"'])

    raw_sql = run_cmd(cmd, f"从 {settings.DB_DATABASE} 导出 21 张表纯结构 DDL")

    # 过滤 PG 16.10+ pg_dump 附加的 \restrict / \unrestrict 客户端元命令
    cleaned_lines = []
    stripped_meta = 0
    for line in raw_sql.splitlines():
        if line.startswith("\\"):
            stripped_meta += 1
            continue
        cleaned_lines.append(line)

    cleaned_lines.append("")
    cleaned_lines.append("-- 恢复默认 search_path，确保 Alembic 写入 alembic_version 正常")
    cleaned_lines.append("SELECT pg_catalog.set_config('search_path', 'public', false);")
    BASELINE_SQL_FILE.write_text("\n".join(cleaned_lines) + "\n", encoding="utf-8")
    print(
        f"[PASS] 已生成基线 SQL: {BASELINE_SQL_FILE.relative_to(REPO_ROOT)}"
        f"（已过滤 {stripped_meta} 条 psql 元命令）"
    )


def ensure_baseline_revision() -> str:
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted(VERSIONS_DIR.glob("*baseline_legacy_tables*.py"))
    if existing:
        rev_file = existing[0]
        print(f"[INFO] 检测到已有基线迁移文件，复用并同步内容: {rev_file.name}")
    else:
        before = set(VERSIONS_DIR.glob("*.py"))
        run_cmd(
            ["uv", "run", "alembic", "revision", "-m", "baseline_legacy_tables"],
            "生成 Alembic 基线迁移脚本",
        )
        after = set(VERSIONS_DIR.glob("*.py")) - before
        if len(after) != 1:
            print(f"[FAIL] 预期生成 1 个迁移文件，实际检测到 {len(after)} 个", file=sys.stderr)
            sys.exit(1)
        rev_file = next(iter(after))

    content = rev_file.read_text(encoding="utf-8")
    match = re.search(r'^revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', content, re.M)
    if not match:
        print(f"[FAIL] 无法从 {rev_file.name} 解析 revision ID", file=sys.stderr)
        sys.exit(1)
    rev_id = match.group(1)

    migration_code = f'''"""baseline_legacy_tables

Revision ID: {rev_id}
Revises:
"""

import inspect
from pathlib import Path

from sqlalchemy.util import await_only

from alembic import context, op

revision: str = "{rev_id}"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

BASELINE_SQL = Path(__file__).resolve().parents[1] / "sql" / "baseline_legacy.sql"


def upgrade() -> None:
    sql_text = BASELINE_SQL.read_text(encoding="utf-8")
    if context.is_offline_mode():
        op.execute(sql_text)
        return

    raw_conn = op.get_bind().connection
    driver_conn = getattr(raw_conn, "driver_connection", None)
    is_asyncpg = driver_conn is not None and (
        inspect.iscoroutinefunction(getattr(driver_conn, "execute", None))
        or type(driver_conn).__module__.startswith("asyncpg")
    )
    if is_asyncpg:
        await_only(driver_conn.execute(sql_text))
    else:
        with raw_conn.cursor() as cur:
            cur.execute(sql_text)


def downgrade() -> None:
    raise RuntimeError("Baseline migration does not support automatic downgrade.")
'''
    rev_file.write_text(migration_code, encoding="utf-8")
    print(f"[PASS] 基线迁移脚本就绪: {rev_file.relative_to(REPO_ROOT)} (rev={rev_id})")
    return rev_id


async def pg_connect(db: str) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        database=db,
    )


async def drop_db_if_exists(db_name: str) -> None:
    conn = await pg_connect("postgres")
    try:
        await conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid();",
            db_name,
        )
        await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}";')
    finally:
        await conn.close()


async def create_empty_db(db_name: str) -> None:
    await drop_db_if_exists(db_name)
    conn = await pg_connect("postgres")
    try:
        await conn.execute(f'CREATE DATABASE "{db_name}";')
    finally:
        await conn.close()


async def list_public_tables(db_name: str) -> list[str]:
    conn = await pg_connect(db_name)
    try:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
        )
        return [r["tablename"] for r in rows]
    finally:
        await conn.close()


async def get_row_count(db_name: str, table: str) -> int:
    conn = await pg_connect(db_name)
    try:
        return int(await conn.fetchval(f'SELECT count(*) FROM public."{table}";'))
    finally:
        await conn.close()


async def main() -> None:
    print("=== 1. 安全预检 ===")
    if settings.DB_DATABASE in ("nocobase_app", "ironman_dev", "postgres"):
        print(f"[FAIL] 当前 DB_DATABASE={settings.DB_DATABASE} 为受保护旧库，已阻断！", file=sys.stderr)
        sys.exit(1)
    if settings.YS_SYNC_ENABLED:
        print("[FAIL] 当前 YS_SYNC_ENABLED=True，请先保持关闭状态再做 Phase 0 基线收口！", file=sys.stderr)
        sys.exit(1)

    target_tables_before = await list_public_tables(settings.DB_DATABASE)
    biz_tables_before = [t for t in target_tables_before if t != "alembic_version"]
    if biz_tables_before != sorted(CLEAN_TABLES):
        print(
            f"[FAIL] {settings.DB_DATABASE} 业务表清单与预期 21 张表不一致 (实际={len(biz_tables_before)})",
            file=sys.stderr,
        )
        sys.exit(1)
    records_before = await get_row_count(settings.DB_DATABASE, "sync_ys_records")
    print(
        f"[PASS] 目标库 {settings.DB_DATABASE} 预检通过"
        f"（21 张业务表，sync_ys_records={records_before}，YS_SYNC_ENABLED=False）"
    )

    print("\n=== 2. 导出基线 DDL 并生成 Alembic 基线版本 ===")
    export_baseline_sql()
    rev_id = ensure_baseline_revision()

    print(f"\n=== 3. 本地临时空库 ({VERIFY_DB}) 全量建表演练 ===")
    await create_empty_db(VERIFY_DB)
    try:
        run_cmd(
            ["uv", "run", "alembic", "upgrade", "head"],
            f"在临时空库 {VERIFY_DB} 执行 alembic upgrade head",
            extra_env={"DB_DATABASE": VERIFY_DB},
        )
        verify_tables = await list_public_tables(VERIFY_DB)
        expected_tables = sorted(CLEAN_TABLES + ["alembic_version"])
        if verify_tables != expected_tables:
            print(
                f"[FAIL] 空库建表结果不匹配！预期 {len(expected_tables)} 张，实际 {len(verify_tables)} 张",
                file=sys.stderr,
            )
            sys.exit(1)
        print(f"[PASS] 空库全量建表演练通过（完整建出 21 张业务表 + alembic_version）")
    finally:
        await drop_db_if_exists(VERIFY_DB)
        print(f"[PASS] 已自动销毁临时演练库 {VERIFY_DB}")

    print(f"\n=== 4. 对 {settings.DB_DATABASE} 执行无损打标 (stamp head) ===")
    current_out = run_cmd(["uv", "run", "alembic", "current"], "检查当前测试库 Alembic 版本").strip()
    if not current_out:
        run_cmd(["uv", "run", "alembic", "stamp", "head"], f"无损打标 {settings.DB_DATABASE}")
    else:
        print(f"[INFO] 测试库已存在版本标记: {current_out}")

    after_current = run_cmd(["uv", "run", "alembic", "current"], "复核测试库版本标记").strip()
    if f"{rev_id} (head)" not in after_current:
        print(f"[FAIL] 预期版本为 {rev_id} (head)，实际为: {after_current}", file=sys.stderr)
        sys.exit(1)

    records_after = await get_row_count(settings.DB_DATABASE, "sync_ys_records")
    if records_after != records_before:
        print(
            f"[FAIL] 打标前后 sync_ys_records 行数变化 ({records_before} -> {records_after})！",
            file=sys.stderr,
        )
        sys.exit(1)
    print(f"[PASS] {settings.DB_DATABASE} 已无损接管 ({after_current})，业务数据行数无变动")

    print("\n=== 5. Phase 0 前后端质量门禁 ===")
    run_cmd(["uv", "run", "ruff", "check", "."], "后端 Ruff 静态检查", cwd=API_DIR)
    pytest_out = run_cmd(["uv", "run", "pytest", "-q"], "后端 Pytest 自动化测试", cwd=API_DIR)
    print(pytest_out.strip())
    run_cmd(["pnpm", "build"], "前端 TypeScript 与 Vite 生产构建", cwd=WEB_DIR)
    print("[PASS] 前端 pnpm build 构建通过")

    print("\n========================================================")
    print("  [PASS] Phase 0 第 5 步全部验证通过，可以执行 Git 提交")
    print("========================================================")


if __name__ == "__main__":
    asyncio.run(main())
