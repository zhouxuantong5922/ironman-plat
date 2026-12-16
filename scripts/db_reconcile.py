"""逐表结构、Alembic 版本与精确行数对账工具（基于 asyncpg）。

用法示例：
  cd api && uv run python ../scripts/db_reconcile.py \
      --src-host 127.0.0.1 --src-port 5432 --src-db ironman_test --src-user postgres --src-password '***' \
      --tgt-host 10.0.10.20 --tgt-port 15432 --tgt-db ironman_prod --tgt-user ironman_app --tgt-password '***'

所有参数均支持通过环境变量 SRC_DB_* / TGT_DB_* 传入。
"""

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass

import asyncpg


@dataclass(frozen=True)
class DbConnConfig:
    host: str
    port: int
    database: str
    user: str
    password: str


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _parse_args() -> tuple[DbConnConfig, DbConnConfig]:
    parser = argparse.ArgumentParser(
        description="Reconcile public schema tables, alembic_version, and exact row counts between two PostgreSQL databases."
    )
    parser.add_argument("--src-host", default=_env("SRC_DB_HOST", "127.0.0.1"))
    parser.add_argument("--src-port", type=int, default=int(_env("SRC_DB_PORT", "5432") or "5432"))
    parser.add_argument("--src-db", default=_env("SRC_DB_DATABASE"))
    parser.add_argument("--src-user", default=_env("SRC_DB_USERNAME", "postgres"))
    parser.add_argument("--src-password", default=_env("SRC_DB_PASSWORD"))

    parser.add_argument("--tgt-host", default=_env("TGT_DB_HOST", "127.0.0.1"))
    parser.add_argument("--tgt-port", type=int, default=int(_env("TGT_DB_PORT", "15432") or "15432"))
    parser.add_argument("--tgt-db", default=_env("TGT_DB_DATABASE"))
    parser.add_argument("--tgt-user", default=_env("TGT_DB_USERNAME", "postgres"))
    parser.add_argument("--tgt-password", default=_env("TGT_DB_PASSWORD"))

    args = parser.parse_args()

    missing: list[str] = []
    if not args.src_db:
        missing.append("--src-db / SRC_DB_DATABASE")
    if not args.tgt_db:
        missing.append("--tgt-db / TGT_DB_DATABASE")
    if missing:
        parser.error(f"Missing required database parameters: {', '.join(missing)}")

    src = DbConnConfig(
        host=args.src_host,
        port=args.src_port,
        database=args.src_db,
        user=args.src_user,
        password=args.src_password,
    )
    tgt = DbConnConfig(
        host=args.tgt_host,
        port=args.tgt_port,
        database=args.tgt_db,
        user=args.tgt_user,
        password=args.tgt_password,
    )
    return src, tgt


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def _fetch_public_tables(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
    )
    return {str(r["tablename"]) for r in rows}


async def _fetch_alembic_versions(conn: asyncpg.Connection, tables: set[str]) -> list[str]:
    if "alembic_version" not in tables:
        return []
    rows = await conn.fetch("SELECT version_num FROM public.alembic_version ORDER BY version_num;")
    return [str(r["version_num"]) for r in rows]


async def _reconcile(src_cfg: DbConnConfig, tgt_cfg: DbConnConfig) -> int:
    src_conn = await asyncpg.connect(
        host=src_cfg.host,
        port=src_cfg.port,
        user=src_cfg.user,
        password=src_cfg.password,
        database=src_cfg.database,
    )
    tgt_conn = await asyncpg.connect(
        host=tgt_cfg.host,
        port=tgt_cfg.port,
        user=tgt_cfg.user,
        password=tgt_cfg.password,
        database=tgt_cfg.database,
    )

    try:
        src_tables = await _fetch_public_tables(src_conn)
        tgt_tables = await _fetch_public_tables(tgt_conn)

        src_alembic = await _fetch_alembic_versions(src_conn, src_tables)
        tgt_alembic = await _fetch_alembic_versions(tgt_conn, tgt_tables)

        all_tables = sorted(src_tables | tgt_tables)
        col_w = max([len(t) for t in all_tables] + [28])

        print(
            f"==> Reconciling public schema\n"
            f"    Source : {src_cfg.user}@{src_cfg.host}:{src_cfg.port}/{src_cfg.database} ({len(src_tables)} tables)\n"
            f"    Target : {tgt_cfg.user}@{tgt_cfg.host}:{tgt_cfg.port}/{tgt_cfg.database} ({len(tgt_tables)} tables)\n"
        )

        header = f"{'Table':<{col_w}} | {'Source':>10} | {'Target':>10} | {'Diff':>10} | Status"
        sep = "-" * len(header)
        print(header)
        print(sep)

        has_mismatch = False
        src_total = 0
        tgt_total = 0

        for tbl in all_tables:
            in_src = tbl in src_tables
            in_tgt = tbl in tgt_tables
            q_tbl = _quote_ident(tbl)

            s_cnt: int | None = None
            t_cnt: int | None = None
            if in_src:
                s_cnt = int(await src_conn.fetchval(f"SELECT count(*) FROM public.{q_tbl};"))
                src_total += s_cnt
            if in_tgt:
                t_cnt = int(await tgt_conn.fetchval(f"SELECT count(*) FROM public.{q_tbl};"))
                tgt_total += t_cnt

            if not in_tgt:
                status_str = "MISSING_IN_TARGET"
                diff_str = "N/A"
                has_mismatch = True
            elif not in_src:
                status_str = "EXTRA_IN_TARGET"
                diff_str = "N/A"
                has_mismatch = True
            else:
                assert s_cnt is not None and t_cnt is not None
                diff = t_cnt - s_cnt
                diff_str = f"{diff:+d}" if diff != 0 else "0"
                if diff == 0:
                    status_str = "OK"
                else:
                    status_str = "ROW_MISMATCH"
                    has_mismatch = True

            s_display = str(s_cnt) if s_cnt is not None else "-"
            t_display = str(t_cnt) if t_cnt is not None else "-"
            print(f"{tbl:<{col_w}} | {s_display:>10} | {t_display:>10} | {diff_str:>10} | {status_str}")

        print(sep)
        print(
            f"{'TOTAL':<{col_w}} | {src_total:>10} | {tgt_total:>10} | {tgt_total - src_total:>+10} |"
        )
        print()

        alembic_ok = bool(src_alembic) and (src_alembic == tgt_alembic)
        print(f"Alembic version (source): {src_alembic or ['<MISSING>']}")
        print(f"Alembic version (target): {tgt_alembic or ['<MISSING>']}")
        if not alembic_ok:
            print("[FAIL] alembic_version mismatch or missing!", file=sys.stderr)
            has_mismatch = True
        else:
            print("[OK]   alembic_version matched exactly.")

        if has_mismatch:
            print("[FAIL] Reconciliation FAILED: schema, alembic_version, or row counts differ.", file=sys.stderr)
            return 1

        print(f"[PASS] Reconciliation PASSED: all {len(all_tables)} tables and alembic_version match 100%.")
        return 0
    finally:
        await src_conn.close()
        await tgt_conn.close()


def main() -> None:
    src_cfg, tgt_cfg = _parse_args()
    exit_code = asyncio.run(_reconcile(src_cfg, tgt_cfg))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
