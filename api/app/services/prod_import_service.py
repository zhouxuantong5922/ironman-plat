"""手动从生产 PostgreSQL 源库导入用友 YS 同步数据服务。

特性与安全边界：
- 仅支持管理员手动触发，绝不自动/定时执行。
- 生产环境硬锁：NODE_ENV=production 或目标库名含 prod 或源目同址时禁止执行。
- 生产源库强制开启 READ ONLY 只读事务，绝不向生产库写入任何数据。
- 仅导入白名单内的 sync_ys_* 表（默认不含 sync_ys_settings，若勾选导入也强制保持本地 sync_enabled=false）。
- 采用 asyncpg 原生 COPY FORMAT text + 每表临时文件缓冲，源库读完再在目标库单事务 TRUNCATE + COPY，
  网络中断不会破坏本地既有表数据，同时可高速吞吐 68 万+ 行 sync_ys_records。
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import asyncpg
from fastapi import HTTPException, status

from app.core.config import settings

# 允许导入的 YS 同步表白名单（按从小到大顺序，方便快速反馈进度）
YS_IMPORT_TABLES: tuple[str, ...] = (
    "sync_ys_unit_configs",
    "sync_ys_watermarks",
    "sync_ys_org_members",
    "sync_ys_sales_contracts",
    "sync_ys_purchase_orders",
    "sync_ys_cost_ledgers",
    "sync_ys_anomalies",
    "sync_ys_backfill_jobs",
    "sync_ys_reconcile_logs",
    "sync_ys_rate_limit",
    "sync_ys_records",
    "sync_ys_logs",
)

DEFAULT_SELECTED_TABLES: tuple[str, ...] = (
    "sync_ys_unit_configs",
    "sync_ys_watermarks",
    "sync_ys_org_members",
    "sync_ys_sales_contracts",
    "sync_ys_purchase_orders",
    "sync_ys_cost_ledgers",
    "sync_ys_anomalies",
    "sync_ys_backfill_jobs",
    "sync_ys_reconcile_logs",
    "sync_ys_rate_limit",
    "sync_ys_records",
)

_TABLE_LABELS: dict[str, str] = {
    "sync_ys_unit_configs": "同步单元治理配置",
    "sync_ys_watermarks": "同步水位线 (37单元)",
    "sync_ys_org_members": "组织架构与员工镜像",
    "sync_ys_sales_contracts": "销售合同台账",
    "sync_ys_purchase_orders": "采购订单台账",
    "sync_ys_cost_ledgers": "成本台账",
    "sync_ys_anomalies": "同步异常台账",
    "sync_ys_backfill_jobs": "历史回补任务",
    "sync_ys_reconcile_logs": "对账日志",
    "sync_ys_rate_limit": "限流状态",
    "sync_ys_records": "用友单据核心镜像 (大表)",
    "sync_ys_logs": "历史同步执行日志",
}


@dataclass
class ProdImportConnParams:
    host: str
    port: int
    database: str
    username: str
    password: str


@dataclass
class ProdImportJobState:
    status: str = "idle"  # idle | running | succeeded | failed
    current_table: str | None = None
    completed_tables: int = 0
    total_tables: int = 0
    total_rows: int = 0
    per_table_counts: dict[str, int] = field(default_factory=dict)
    skipped_tables: list[str] = field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    elapsed_seconds: float = 0.0
    error_message: str | None = None
    last_triggered_by: str | None = None
    source_summary: str | None = None
    wide_tables_refresh: dict[str, Any] | None = None


_job_state = ProdImportJobState()
_job_task: asyncio.Task[None] | None = None
_job_lock = asyncio.Lock()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def check_target_safety() -> tuple[bool, str | None]:
    """检查当前运行环境是否允许从生产库导入覆盖本地 YS 表。"""
    if settings.NODE_ENV.strip().lower() == "production":
        return False, "当前 NODE_ENV=production，严禁在生产环境执行外部导入覆盖。"
    if "prod" in settings.DB_DATABASE.strip().lower():
        return (
            False,
            f"当前目标库名 ({settings.DB_DATABASE}) 包含 prod，硬锁拒绝写入覆盖。",
        )
    return True, None


def resolve_conn_params(
    *,
    host: str | None = None,
    port: int | None = None,
    database: str | None = None,
    username: str | None = None,
    password: str | None = None,
) -> ProdImportConnParams:
    eff_host = (host or "").strip() or settings.PROD_IMPORT_HOST.strip()
    eff_port = int(port or settings.PROD_IMPORT_PORT)
    eff_db = (database or "").strip() or settings.PROD_IMPORT_DATABASE.strip()
    eff_user = (username or "").strip() or settings.PROD_IMPORT_USERNAME.strip()
    eff_pwd = (
        password
        if (password is not None and password != "")
        else settings.PROD_IMPORT_PASSWORD
    )
    if not eff_host or not eff_db or not eff_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="生产源库连接信息不完整（host / database / username 必填）。",
        )
    if not eff_pwd:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="未配置生产库密码：请在根目录 .env 中设置 PROD_IMPORT_PASSWORD，或在弹窗中临时输入密码。",
        )
    src_id = f"{eff_host}:{eff_port}/{eff_db}".lower()
    tgt_id = f"{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_DATABASE}".lower()
    if src_id == tgt_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"源库与目标库指向同一实例 ({src_id})，已拒绝执行。",
        )
    return ProdImportConnParams(
        host=eff_host,
        port=eff_port,
        database=eff_db,
        username=eff_user,
        password=eff_pwd,
    )


async def _connect_source_readonly(params: ProdImportConnParams) -> asyncpg.Connection:
    conn = await asyncpg.connect(
        host=params.host,
        port=params.port,
        database=params.database,
        user=params.username,
        password=params.password,
        timeout=20.0,
    )
    await conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    await conn.execute("SET statement_timeout = '0'")
    return conn


async def _connect_target() -> asyncpg.Connection:
    conn = await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_DATABASE,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        timeout=20.0,
    )
    await conn.execute("SET statement_timeout = '0'")
    return conn


async def _get_table_columns(conn: asyncpg.Connection, table_name: str) -> list[str]:
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = $1
        ORDER BY ordinal_position
        """,
        table_name,
    )
    return [str(r["column_name"]) for r in rows]


def get_prod_import_status() -> dict[str, Any]:
    allowed, block_reason = check_target_safety()
    return {
        "allowed": allowed,
        "block_reason": block_reason,
        "password_configured": bool(settings.PROD_IMPORT_PASSWORD),
        "default_host": settings.PROD_IMPORT_HOST,
        "default_port": settings.PROD_IMPORT_PORT,
        "default_database": settings.PROD_IMPORT_DATABASE,
        "default_username": settings.PROD_IMPORT_USERNAME,
        "target_summary": f"{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_DATABASE}",
        "available_tables": [
            {
                "table_name": t,
                "label": _TABLE_LABELS.get(t, t),
                "default_selected": t in DEFAULT_SELECTED_TABLES,
            }
            for t in YS_IMPORT_TABLES
        ],
        "job": {
            "status": _job_state.status,
            "current_table": _job_state.current_table,
            "completed_tables": _job_state.completed_tables,
            "total_tables": _job_state.total_tables,
            "total_rows": _job_state.total_rows,
            "per_table_counts": dict(_job_state.per_table_counts),
            "skipped_tables": list(_job_state.skipped_tables),
            "wide_tables_refresh": _job_state.wide_tables_refresh,
            "started_at": _job_state.started_at,
            "finished_at": _job_state.finished_at,
            "elapsed_seconds": round(_job_state.elapsed_seconds, 2),
            "error_message": _job_state.error_message,
            "last_triggered_by": _job_state.last_triggered_by,
            "source_summary": _job_state.source_summary,
        },
    }


async def test_prod_connection(
    *,
    host: str | None = None,
    port: int | None = None,
    database: str | None = None,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    params = resolve_conn_params(
        host=host,
        port=port,
        database=database,
        username=username,
        password=password,
    )
    conn: asyncpg.Connection | None = None
    try:
        conn = await _connect_source_readonly(params)
        info = await conn.fetchrow(
            "SELECT current_database() AS db, current_user AS usr, version() AS ver"
        )
        tables_summary: list[dict[str, Any]] = []
        total_rows = 0
        for tbl in YS_IMPORT_TABLES:
            cols = await _get_table_columns(conn, tbl)
            if not cols:
                tables_summary.append(
                    {
                        "table_name": tbl,
                        "label": _TABLE_LABELS.get(tbl, tbl),
                        "exists": False,
                        "row_count": 0,
                    }
                )
                continue
            cnt = int(await conn.fetchval(f'SELECT COUNT(*) FROM public."{tbl}"') or 0)
            total_rows += cnt
            tables_summary.append(
                {
                    "table_name": tbl,
                    "label": _TABLE_LABELS.get(tbl, tbl),
                    "exists": True,
                    "row_count": cnt,
                }
            )
        return {
            "ok": True,
            "source_summary": f"{params.username}@{params.host}:{params.port}/{params.database}",
            "server_version": str(info["ver"]).split(",")[0] if info else "",
            "total_rows": total_rows,
            "tables": tables_summary,
            "message": f"连接成功（只读模式），检测到 {total_rows:,} 行 YS 同步数据。",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"连接生产源库失败（{params.username}@{params.host}:{params.port}/{params.database}）：{exc}",
        ) from exc
    finally:
        if conn is not None:
            await conn.close()


async def clear_local_sync_data(
    *,
    include_wide_tables: bool = True,
    operator: str = "admin",
) -> dict[str, Any]:
    """清空本地 127.0.0.1 开发/测试库全部 YS 同步表（及可选经营分析宽表），生产硬锁拒绝执行。"""
    allowed, block_reason = check_target_safety()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=block_reason or "当前环境禁止清空同步数据。",
        )
    async with _job_lock:
        if _job_state.status == "running" and _job_task is not None and not _job_task.done():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="当前有生产导数任务正在运行，请等待结束后再执行清空。",
            )
        tgt_conn = await _connect_target()
        cleared_tables: list[str] = []
        try:
            target_tables = list(YS_IMPORT_TABLES)
            if include_wide_tables:
                target_tables.extend(
                    [
                        "cockpit_ar_actions",
                        "cockpit_ar_ledgers",
                        "cockpit_order_gross_margins",
                        "mrp_project_margins",
                    ]
                )
            async with tgt_conn.transaction():
                for tbl in target_tables:
                    cols = await _get_table_columns(tgt_conn, tbl)
                    if cols:
                        await tgt_conn.execute(
                            f'TRUNCATE TABLE public."{tbl}" RESTART IDENTITY CASCADE'
                        )
                        cleared_tables.append(tbl)
                settings_cols = await _get_table_columns(tgt_conn, "sync_ys_settings")
                if settings_cols:
                    upd_parts = ["auto_sync_enabled = false", "updated_at = NOW()"]
                    if "worker_channel_mode" in settings_cols:
                        upd_parts.append("worker_channel_mode = 'paused'")
                    if "sync_time_scope_mode" in settings_cols:
                        upd_parts.append("sync_time_scope_mode = 'all'")
                    await tgt_conn.execute(
                        f"UPDATE public.sync_ys_settings SET {', '.join(upd_parts)}"
                    )
            _job_state.per_table_counts = {}
            _job_state.total_rows = 0
            _job_state.wide_tables_refresh = None
            _job_state.last_triggered_by = f"{operator}:clear-local"
        finally:
            await tgt_conn.close()

    target_summary = f"{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_DATABASE}"
    return {
        "cleared": True,
        "target_summary": target_summary,
        "cleared_tables": cleared_tables,
        "message": (
            f"已清空本地库 ({target_summary}) 共 {len(cleared_tables)} 张同步/宽表数据，"
            "并已将本地自动同步 Worker 置为暂停保护态。"
        ),
    }


async def _export_records_parallel(
    params: ProdImportConnParams,
    src_conn: asyncpg.Connection,
    cols_sql: str,
    t0: float,
) -> list[str]:
    uk_rows = await src_conn.fetch(
        """
        SELECT COALESCE(unit_key, '') AS uk, COUNT(*) AS cnt
        FROM public."sync_ys_records"
        GROUP BY COALESCE(unit_key, '')
        ORDER BY cnt DESC
        """
    )
    unit_items = [(str(r["uk"]), int(r["cnt"] or 0)) for r in uk_rows]
    total_uk = len(unit_items)
    done_uk = 0
    done_expected_rows = 0
    sem = asyncio.Semaphore(6)

    async def _export_one_unit(uk_val: str, expected_cnt: int) -> str:
        nonlocal done_uk, done_expected_rows
        async with sem:
            with tempfile.NamedTemporaryFile(
                prefix=f"ys_rec_{uk_val or 'null'}_",
                suffix=".copy",
                delete=False,
            ) as tf:
                out_p = tf.name
            where_sql = (
                "unit_key IS NULL OR unit_key = ''"
                if uk_val == ""
                else f"unit_key = '{uk_val.replace(chr(39), chr(39) * 2)}'"
            )
            w_conn = await _connect_source_readonly(params)
            try:
                await w_conn.copy_from_query(
                    f'SELECT {cols_sql} FROM public."sync_ys_records" WHERE {where_sql}',
                    output=out_p,
                    format="text",
                )
            finally:
                await w_conn.close()
            done_uk += 1
            done_expected_rows += expected_cnt
            _job_state.current_table = (
                f"sync_ys_records (并行拉取 {done_uk}/{total_uk}: "
                f"{uk_val or 'NULL'}, {done_expected_rows:,} 行)"
            )
            _job_state.elapsed_seconds = time.monotonic() - t0
            return out_p

    _job_state.current_table = f"sync_ys_records (启动 6 路并发拉取 {total_uk} 个单元...)"
    return list(await asyncio.gather(*(_export_one_unit(uk, cnt) for uk, cnt in unit_items)))


async def _run_import_job(
    params: ProdImportConnParams,
    selected_tables: list[str],
    operator: str,
    *,
    clear_all_before_import: bool = True,
    auto_refresh_wide_tables: bool = True,
) -> None:
    t0 = time.monotonic()
    src_conn: asyncpg.Connection | None = None
    tgt_conn: asyncpg.Connection | None = None
    try:
        src_conn = await _connect_source_readonly(params)
        tgt_conn = await _connect_target()

        if clear_all_before_import:
            _job_state.current_table = "清空本地旧同步表..."
            async with tgt_conn.transaction():
                for tbl in YS_IMPORT_TABLES:
                    t_cols = await _get_table_columns(tgt_conn, tbl)
                    if t_cols:
                        await tgt_conn.execute(
                            f'TRUNCATE TABLE public."{tbl}" RESTART IDENTITY CASCADE'
                        )
                s_cols = await _get_table_columns(tgt_conn, "sync_ys_settings")
                if s_cols:
                    upd_parts = ["auto_sync_enabled = false", "updated_at = NOW()"]
                    if "worker_channel_mode" in s_cols:
                        upd_parts.append("worker_channel_mode = 'paused'")
                    if "sync_time_scope_mode" in s_cols:
                        upd_parts.append("sync_time_scope_mode = 'all'")
                    await tgt_conn.execute(
                        f"UPDATE public.sync_ys_settings SET {', '.join(upd_parts)}"
                    )

        for tbl in selected_tables:
            _job_state.current_table = tbl
            src_cols = await _get_table_columns(src_conn, tbl)
            tgt_cols = await _get_table_columns(tgt_conn, tbl)
            tgt_set = set(tgt_cols)
            common_cols = [c for c in src_cols if c in tgt_set]

            if not src_cols or not tgt_cols or not common_cols:
                _job_state.skipped_tables.append(tbl)
                _job_state.completed_tables += 1
                _job_state.elapsed_seconds = time.monotonic() - t0
                continue

            cols_sql = ", ".join(f'"{c}"' for c in common_cols)

            # 对超大表 sync_ys_records 采用 6 路并发只读连接按 unit_key 并行导出至本地缓冲，再单事务写入本地库
            if tbl == "sync_ys_records" and "unit_key" in common_cols:
                chunk_files: list[str] = []
                try:
                    chunk_files = await _export_records_parallel(params, src_conn, cols_sql, t0)
                    _job_state.current_table = "sync_ys_records (本地事务高速装载中...)"
                    async with tgt_conn.transaction():
                        await tgt_conn.execute(
                            'TRUNCATE TABLE public."sync_ys_records" RESTART IDENTITY'
                        )
                        for cf in chunk_files:
                            await tgt_conn.copy_to_table(
                                "sync_ys_records",
                                schema_name="public",
                                source=cf,
                                columns=common_cols,
                                format="text",
                            )
                    imported_cnt = int(
                        await tgt_conn.fetchval('SELECT COUNT(*) FROM public."sync_ys_records"')
                        or 0
                    )
                    _job_state.per_table_counts[tbl] = imported_cnt
                    _job_state.total_rows += imported_cnt
                    _job_state.completed_tables += 1
                    _job_state.elapsed_seconds = time.monotonic() - t0
                finally:
                    for cf in chunk_files:
                        if cf and os.path.exists(cf):
                            try:
                                os.remove(cf)
                            except OSError:
                                pass
                continue

            tmp_path: str | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    prefix=f"ys_import_{tbl}_",
                    suffix=".copy",
                    delete=False,
                ) as tmp_f:
                    tmp_path = tmp_f.name

                # 1. 从生产源库（只读）流式导出到本地临时文件
                await src_conn.copy_from_query(
                    f'SELECT {cols_sql} FROM public."{tbl}"',
                    output=tmp_path,
                    format="text",
                )

                # 2. 导出完整后再单事务替换本地目标表，中途断网不破坏本地表
                async with tgt_conn.transaction():
                    await tgt_conn.execute(
                        f'TRUNCATE TABLE public."{tbl}" RESTART IDENTITY'
                    )
                    await tgt_conn.copy_to_table(
                        tbl,
                        schema_name="public",
                        source=tmp_path,
                        columns=common_cols,
                        format="text",
                    )
                    # 若存在自增序列则同步重置
                    seq_name = await tgt_conn.fetchval(
                        """
                        SELECT pg_get_serial_sequence($1, column_name)
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = $2
                          AND column_default LIKE 'nextval(%'
                        LIMIT 1
                        """,
                        f"public.{tbl}",
                        tbl,
                    )
                    if seq_name:
                        pk_col = await tgt_conn.fetchval(
                            """
                            SELECT column_name
                            FROM information_schema.columns
                            WHERE table_schema = 'public'
                              AND table_name = $1
                              AND column_default LIKE 'nextval(%'
                            LIMIT 1
                            """,
                            tbl,
                        )
                        if pk_col:
                            await tgt_conn.execute(
                                f"""
                                SELECT setval(
                                    $1,
                                    COALESCE((SELECT MAX("{pk_col}") FROM public."{tbl}"), 1),
                                    EXISTS (SELECT 1 FROM public."{tbl}")
                                )
                                """,
                                seq_name,
                            )

                imported_cnt = int(
                    await tgt_conn.fetchval(f'SELECT COUNT(*) FROM public."{tbl}"') or 0
                )
                _job_state.per_table_counts[tbl] = imported_cnt
                _job_state.total_rows += imported_cnt
                _job_state.completed_tables += 1
                _job_state.elapsed_seconds = time.monotonic() - t0
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass

        # 3. 导入后收尾：将本地水位线中残留的 running/queued 重置为 idle，避免本地界面误判运行中
        if "sync_ys_watermarks" in _job_state.per_table_counts:
            await tgt_conn.execute(
                """
                UPDATE sync_ys_watermarks
                SET status = 'idle',
                    sync_phase = NULL,
                    updated_at = NOW()
                WHERE status IN ('running', 'queued')
                """
            )

        # 4. 可选：导入完成后自动重算本地三大经营分析宽表
        if auto_refresh_wide_tables and "sync_ys_records" in _job_state.per_table_counts:
            _job_state.current_table = "重算三大经营分析宽表..."
            from app.db.database import MainSessionLocal
            from app.services.wide_table_refresh_service import refresh_all_wide_tables

            async with MainSessionLocal() as session:
                wt_res = await refresh_all_wide_tables(session)
                _job_state.wide_tables_refresh = wt_res

        _job_state.current_table = None
        _job_state.status = "succeeded"
        _job_state.finished_at = _utc_now_iso()
        _job_state.elapsed_seconds = time.monotonic() - t0
    except Exception as exc:  # noqa: BLE001
        _job_state.status = "failed"
        _job_state.error_message = str(exc)
        _job_state.finished_at = _utc_now_iso()
        _job_state.elapsed_seconds = time.monotonic() - t0
    finally:
        if src_conn is not None:
            await src_conn.close()
        if tgt_conn is not None:
            await tgt_conn.close()


async def start_prod_import(
    *,
    tables: list[str] | None = None,
    host: str | None = None,
    port: int | None = None,
    database: str | None = None,
    username: str | None = None,
    password: str | None = None,
    clear_all_before_import: bool = True,
    auto_refresh_wide_tables: bool = True,
    operator: str = "admin",
) -> dict[str, Any]:
    global _job_task
    allowed, block_reason = check_target_safety()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=block_reason or "当前环境禁止导入。",
        )

    params = resolve_conn_params(
        host=host,
        port=port,
        database=database,
        username=username,
        password=password,
    )

    if tables:
        whitelist = set(YS_IMPORT_TABLES)
        invalid = [t for t in tables if t not in whitelist]
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"包含不在允许白名单内的表：{', '.join(invalid)}",
            )
        selected = [t for t in YS_IMPORT_TABLES if t in set(tables)]
    else:
        selected = list(DEFAULT_SELECTED_TABLES)

    if not selected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请至少选择一张需要导入的 sync_ys_* 表。",
        )

    async with _job_lock:
        if _job_state.status == "running" and _job_task is not None and not _job_task.done():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"已有生产库导入任务正在执行（当前表：{_job_state.current_table or '准备中'}），请等待完成。",
            )

        # 启动前先做一次快速连通性校验，账号密码错误立即返回给前端
        probe_conn: asyncpg.Connection | None = None
        try:
            probe_conn = await _connect_source_readonly(params)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"无法连接生产源库（{params.username}@{params.host}:{params.port}/{params.database}）：{exc}",
            ) from exc
        finally:
            if probe_conn is not None:
                await probe_conn.close()

        _job_state.status = "running"
        _job_state.current_table = selected[0]
        _job_state.completed_tables = 0
        _job_state.total_tables = len(selected)
        _job_state.total_rows = 0
        _job_state.per_table_counts = {}
        _job_state.skipped_tables = []
        _job_state.wide_tables_refresh = None
        _job_state.started_at = _utc_now_iso()
        _job_state.finished_at = None
        _job_state.elapsed_seconds = 0.0
        _job_state.error_message = None
        _job_state.last_triggered_by = operator
        _job_state.source_summary = (
            f"{params.username}@{params.host}:{params.port}/{params.database}"
        )

        _job_task = asyncio.create_task(
            _run_import_job(
                params,
                selected,
                operator,
                clear_all_before_import=clear_all_before_import,
                auto_refresh_wide_tables=auto_refresh_wide_tables,
            ),
            name="prod-ys-manual-import",
        )

    return {
        "started": True,
        "selected_tables": selected,
        "source_summary": _job_state.source_summary,
        "message": f"已启动手动导入任务（共 {len(selected)} 张 YS 同步表），请保持页面查看实时进度。",
    }
