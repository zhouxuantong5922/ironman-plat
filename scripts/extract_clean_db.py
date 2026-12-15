import argparse
import asyncio
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
DUMP_DIR = REPO_ROOT / "scripts" / ".dumps"

# 切到 api/ 目录确保 Settings(env_file="../.env") 准确读取根目录 .env
os.chdir(API_DIR)
sys.path.insert(0, str(API_DIR))

import asyncpg  # noqa: E402
from app.core.config import settings  # noqa: E402

# 沿用 NocoBase 业务命名规则的 21 张核心表（剔除 113 张系统表及旧认证表 device_code）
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


def run_pg_cmd(cmd: list[str], desc: str) -> None:
    print(f"[INFO] {desc}...")
    env = os.environ.copy()
    env["PGPASSWORD"] = settings.DB_PASSWORD
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[FAIL] {desc} 失败:\n{result.stderr}", file=sys.stderr)
        sys.exit(result.returncode)


async def ensure_databases(src_db: str, target_db: str, mirror_db: str, recreate: bool) -> None:
    if target_db in (src_db, "nocobase_app", "postgres"):
        print(f"[FAIL] 目标库名 '{target_db}' 与源库或受保护库冲突，已阻断！", file=sys.stderr)
        sys.exit(1)

    conn = await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        database="postgres",
    )
    try:
        dbs = {
            r["datname"]
            for r in await conn.fetch("SELECT datname FROM pg_database WHERE datistemplate = false;")
        }
        if src_db not in dbs:
            print(f"[FAIL] 源库 '{src_db}' 不存在！", file=sys.stderr)
            sys.exit(1)

        # 确保双引擎配置的镜像库存在（空库占位，避免 /api/health 降级）
        if mirror_db and mirror_db not in dbs and mirror_db not in (src_db, target_db):
            await conn.execute(f'CREATE DATABASE "{mirror_db}";')
            print(f"[PASS] 已创建镜像占位库: {mirror_db}")

        if target_db in dbs:
            t_conn = await asyncpg.connect(
                host=settings.DB_HOST,
                port=settings.DB_PORT,
                user=settings.DB_USERNAME,
                password=settings.DB_PASSWORD,
                database=target_db,
            )
            existing_cnt = await t_conn.fetchval(
                "SELECT count(*) FROM pg_tables WHERE schemaname = 'public';"
            )
            await t_conn.close()

            if existing_cnt > 0 and not recreate:
                print(
                    f"[FAIL] 目标库 '{target_db}' 已存在且包含 {existing_cnt} 张表。"
                    "如需重建覆盖请追加 --recreate 参数。",
                    file=sys.stderr,
                )
                sys.exit(1)
            if recreate:
                await conn.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = $1 AND pid <> pg_backend_pid();",
                    target_db,
                )
                await conn.execute(f'DROP DATABASE "{target_db}";')
                await conn.execute(f'CREATE DATABASE "{target_db}";')
                print(f"[PASS] 已重建纯净目标库: {target_db}")
        else:
            await conn.execute(f'CREATE DATABASE "{target_db}";')
            print(f"[PASS] 已创建纯净目标库: {target_db}")
    finally:
        await conn.close()


async def verify_extraction(src_db: str, target_db: str) -> None:
    src = await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        database=src_db,
    )
    dst = await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        database=target_db,
    )
    try:
        dst_tables = [
            r["tablename"]
            for r in await dst.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
            )
        ]
        if dst_tables != sorted(CLEAN_TABLES):
            print(
                f"[FAIL] 目标库表清单与预期 21 张表不一致！实际={len(dst_tables)} 张",
                file=sys.stderr,
            )
            sys.exit(1)

        mismatch = False
        print(f"\n=== 开始逐表精确对账 ({src_db} -> {target_db}) ===")
        for tbl in CLEAN_TABLES:
            src_cnt = await src.fetchval(f'SELECT count(*) FROM public."{tbl}";')
            dst_cnt = await dst.fetchval(f'SELECT count(*) FROM public."{tbl}";')
            if src_cnt != dst_cnt:
                print(f"  [FAIL] {tbl}: 源库={src_cnt}, 新库={dst_cnt}", file=sys.stderr)
                mismatch = True
            else:
                print(f"  [PASS] {tbl:<32} rows={dst_cnt}")

        if mismatch:
            print("[FAIL] 存在行数不一致，已中止！", file=sys.stderr)
            sys.exit(1)

        print(f"\n=== [PASS] 全部 {len(CLEAN_TABLES)} 张纯净业务表抽取与对账通过 ===")
    finally:
        await src.close()
        await dst.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description="从源库抽取纯净业务表到新测试库并自动对账")
    parser.add_argument("--source-db", default=settings.DB_DATABASE, help="源库名，默认取 .env DB_DATABASE")
    parser.add_argument("--target-db", default="ironman_test", help="纯净目标库名，默认 ironman_test")
    parser.add_argument("--recreate", action="store_true", help="目标库已存在时强制重建")
    args = parser.parse_args()

    await ensure_databases(
        src_db=args.source_db,
        target_db=args.target_db,
        mirror_db=settings.DB_YS_MIRROR_DATABASE,
        recreate=args.recreate,
    )

    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dump_file = DUMP_DIR / f"extract_{args.target_db}_{ts}.dump"

    dump_cmd = [
        "pg_dump",
        "-Fc",
        "--no-owner",
        "--no-privileges",
        "-h", settings.DB_HOST,
        "-p", str(settings.DB_PORT),
        "-U", settings.DB_USERNAME,
        "-d", args.source_db,
    ]
    for tbl in CLEAN_TABLES:
        dump_cmd.extend(["-t", f'public."{tbl}"'])
    dump_cmd.extend(["-f", str(dump_file)])

    run_pg_cmd(dump_cmd, f"从 {args.source_db} 导出 21 张业务表（含 62 万行同步明细，预计耗时 5–20 秒）")
    run_pg_cmd(["pg_restore", "-l", str(dump_file)], "校验归档快照完整性")
    run_pg_cmd(
        [
            "pg_restore",
            "--no-owner",
            "--no-privileges",
            "--single-transaction",
            "-h", settings.DB_HOST,
            "-p", str(settings.DB_PORT),
            "-U", settings.DB_USERNAME,
            "-d", args.target_db,
            str(dump_file),
        ],
        f"单事务导入纯净新库 {args.target_db}",
    )

    await verify_extraction(args.source_db, args.target_db)


if __name__ == "__main__":
    asyncio.run(main())
