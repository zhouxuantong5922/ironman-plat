#!/usr/bin/env python3
"""一键为 ironman-platform 增加「手动从生产库导入 YS 同步数据」后端接口与前端按钮。

使用方式（在 ~/ironman-platform 仓库根目录执行）：
    python3 add_prod_ys_import_button.py

安全设计：
1. 仅手动触发，不注册任何定时任务或自动同步。
2. 密码不硬编码进源码，通过根目录 .env 的 PROD_IMPORT_PASSWORD（单引号包裹）或前端一次性输入传入。
3. 生产源库连接强制 SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY（只读零写入风险）。
4. 目标库硬锁：NODE_ENV=production、目标库名含 prod 或源目同址时无条件拒绝执行。
5. 仅覆盖 sync_ys_* 同步表，不影响本地 sys_users / sys_requirement_intakes / mrp_audit_* 等表。
6. 使用 asyncpg 原生 COPY (FORMAT text) 按表流式导入，68 万行 sync_ys_records 可在数十秒内完成。
"""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path.cwd()
if not (ROOT / "api" / "app").exists() or not (ROOT / "web" / "src").exists():
    print("错误：请在 ~/ironman-platform 仓库根目录执行本脚本。", file=sys.stderr)
    sys.exit(1)


def write_file(rel_path: str, content: str) -> None:
    target = ROOT / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    print(f"  [WRITE] {rel_path}")


def patch_file(rel_path: str, marker: str, old: str, new: str, label: str) -> None:
    target = ROOT / rel_path
    text = target.read_text(encoding="utf-8")
    if marker in text:
        print(f"  [SKIP ] {rel_path} ({label})")
        return
    if old not in text:
        raise RuntimeError(f"未在 {rel_path} 中找到补丁锚点（{label}）：{old[:80]!r}")
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [PATCH] {rel_path} ({label})")


# ---------------------------------------------------------------------------
# 1. api/app/services/prod_import_service.py
# ---------------------------------------------------------------------------
PROD_IMPORT_SERVICE_PY = '''"""手动从生产 PostgreSQL 源库导入用友 YS 同步数据服务。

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
from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
import tempfile
import time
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


_job_state = ProdImportJobState()
_job_task: asyncio.Task[None] | None = None
_job_lock = asyncio.Lock()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
        timeout=15.0,
    )
    await conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    await conn.execute("SET statement_timeout = '300s'")
    return conn


async def _connect_target() -> asyncpg.Connection:
    return await asyncpg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        database=settings.DB_DATABASE,
        user=settings.DB_USERNAME,
        password=settings.DB_PASSWORD,
        timeout=15.0,
    )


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


async def _run_import_job(
    params: ProdImportConnParams,
    selected_tables: list[str],
    operator: str,
) -> None:
    t0 = time.monotonic()
    src_conn: asyncpg.Connection | None = None
    tgt_conn: asyncpg.Connection | None = None
    try:
        src_conn = await _connect_source_readonly(params)
        tgt_conn = await _connect_target()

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
            tmp_path: str | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    prefix=f"ys_import_{tbl}_",
                    suffix=".copy",
                    delete=False,
                ) as tmp_f:
                    tmp_path = tmp_f.name

                # 1. 从生产源库（只读）流式导出到本地临时文件
                with open(tmp_path, "wb") as out_f:
                    await src_conn.copy_from_query(
                        f'SELECT {cols_sql} FROM public."{tbl}"',
                        output=out_f,
                        format="text",
                    )

                # 2. 导出完整后再单事务替换本地目标表，中途断网不破坏本地表
                async with tgt_conn.transaction():
                    await tgt_conn.execute(
                        f'TRUNCATE TABLE public."{tbl}" RESTART IDENTITY'
                    )
                    with open(tmp_path, "rb") as in_f:
                        await tgt_conn.copy_to_table(
                            tbl,
                            schema_name="public",
                            source=in_f,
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

        _job_state.current_table = None
        _job_state.status = "succeeded"
        _job_state.finished_at = _utc_now_iso()
        _job_state.elapsed_seconds = time.monotonic() - t0
    except Exception as exc:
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
        _job_state.started_at = _utc_now_iso()
        _job_state.finished_at = None
        _job_state.elapsed_seconds = 0.0
        _job_state.error_message = None
        _job_state.last_triggered_by = operator
        _job_state.source_summary = (
            f"{params.username}@{params.host}:{params.port}/{params.database}"
        )

        _job_task = asyncio.create_task(
            _run_import_job(params, selected, operator),
            name="prod-ys-manual-import",
        )

    return {
        "started": True,
        "selected_tables": selected,
        "source_summary": _job_state.source_summary,
        "message": f"已启动手动导入任务（共 {len(selected)} 张 YS 同步表），请保持页面查看实时进度。",
    }
'''

# ---------------------------------------------------------------------------
# 2. web/src/pages/sync/ProdImportDialog.tsx
# ---------------------------------------------------------------------------
PROD_IMPORT_DIALOG_TSX = '''import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  DatabaseBackup,
  Loader2,
  Play,
  PlugZap,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  fetchProdImportStatusApi,
  type ProdImportStatusResponse,
  type ProdImportTestResponse,
  startProdImportApi,
  testProdImportConnectionApi,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";

interface ProdImportDialogProps {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly onImportCompleted?: () => void;
}

export function ProdImportDialog({
  open,
  onOpenChange,
  onImportCompleted,
}: ProdImportDialogProps) {
  const [statusData, setStatusData] = useState<ProdImportStatusResponse | null>(
    null,
  );
  const [loadingStatus, setLoadingStatus] = useState(false);
  const [selectedTables, setSelectedTables] = useState<string[]>([]);
  const [showConnEdit, setShowConnEdit] = useState(false);

  const [host, setHost] = useState("");
  const [port, setPort] = useState("15432");
  const [database, setDatabase] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ProdImportTestResponse | null>(
    null,
  );
  const [starting, setStarting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [wasRunning, setWasRunning] = useState(false);

  const loadStatus = async (initDefaults = false) => {
    setLoadingStatus(true);
    try {
      const res = await fetchProdImportStatusApi();
      setStatusData(res);
      if (initDefaults) {
        setHost(res.default_host);
        setPort(String(res.default_port));
        setDatabase(res.default_database);
        setUsername(res.default_username);
        setSelectedTables(
          res.available_tables
            .filter((t) => t.default_selected)
            .map((t) => t.table_name),
        );
        if (!res.password_configured) {
          setShowConnEdit(true);
        }
      }
      if (res.job.status === "running") {
        setWasRunning(true);
      } else if (wasRunning && res.job.status === "succeeded") {
        setWasRunning(false);
        onImportCompleted?.();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingStatus(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setTestResult(null);
    void loadStatus(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const isRunning = statusData?.job.status === "running";

  useEffect(() => {
    if (!open || !isRunning) return;
    const timer = window.setInterval(() => {
      void loadStatus(false);
    }, 1500);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, isRunning, wasRunning]);

  const connPayload = () => ({
    host: host.trim() || undefined,
    port: Number(port) || undefined,
    database: database.trim() || undefined,
    username: username.trim() || undefined,
    password: password || undefined,
  });

  const handleTest = async () => {
    setTesting(true);
    setErrorMsg(null);
    setTestResult(null);
    try {
      const res = await testProdImportConnectionApi(connPayload());
      setTestResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(false);
    }
  };

  const handleStart = async () => {
    if (selectedTables.length === 0) {
      setErrorMsg("请至少勾选一张 sync_ys_* 表。");
      return;
    }
    setStarting(true);
    setErrorMsg(null);
    try {
      await startProdImportApi({
        tables: selectedTables,
        ...connPayload(),
      });
      setWasRunning(true);
      await loadStatus(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setStarting(false);
    }
  };

  const toggleTable = (name: string) => {
    setSelectedTables((prev) =>
      prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name],
    );
  };

  const job = statusData?.job;
  const progressPct =
    job && job.total_tables > 0
      ? Math.round((job.completed_tables / job.total_tables) * 100)
      : 0;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            <DatabaseBackup className="size-4 text-blue-600" />
            从生产数据库手动导入 YS 同步数据
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            仅在您手动点击后执行一次，绝不自动定时拉取；源库强制只读事务，仅覆盖本地{" "}
            <code>sync_ys_*</code> 同步表，不影响本地账号、全员需求台账等其他表。
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs">
          {/* 安全检查状态 */}
          {statusData && !statusData.allowed && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>安全硬锁已阻止导入</AlertTitle>
              <AlertDescription>{statusData.block_reason}</AlertDescription>
            </Alert>
          )}

          {/* 源库 -> 目标库摘要 */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 dark:border-border dark:bg-muted/30">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-1">
                <div>
                  <span className="font-semibold text-slate-500">生产源库（只读）：</span>
                  <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-900 dark:bg-card dark:text-foreground">
                    {username || statusData?.default_username}@
                    {host || statusData?.default_host}:
                    {port || statusData?.default_port}/
                    {database || statusData?.default_database}
                  </code>
                </div>
                <div>
                  <span className="font-semibold text-slate-500">本地目标库：</span>
                  <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-emerald-700 dark:bg-card">
                    {statusData?.target_summary ?? "加载中..."}
                  </code>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Badge
                  variant={
                    statusData?.password_configured ? "secondary" : "outline"
                  }
                >
                  {statusData?.password_configured
                    ? ".env 已配置密码"
                    : "需填写临时密码"}
                </Badge>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowConnEdit((v) => !v)}
                >
                  {showConnEdit ? (
                    <>
                      收起连接参数 <ChevronUp className="size-3.5" />
                    </>
                  ) : (
                    <>
                      修改连接参数 <ChevronDown className="size-3.5" />
                    </>
                  )}
                </Button>
              </div>
            </div>

            {showConnEdit && (
              <div className="mt-3 grid grid-cols-1 gap-2 border-t border-slate-200 pt-3 sm:grid-cols-2 dark:border-border">
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">生产库 IP / Host</span>
                  <Input
                    value={host}
                    onChange={(e) => setHost(e.target.value)}
                    placeholder="192.168.60.206"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">端口</span>
                  <Input
                    value={port}
                    onChange={(e) => setPort(e.target.value)}
                    placeholder="15432"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">数据库名</span>
                  <Input
                    value={database}
                    onChange={(e) => setDatabase(e.target.value)}
                    placeholder="ironman_prod"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">账号</span>
                  <Input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="ironman-app"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1 sm:col-span-2">
                  <span className="text-[11px] text-slate-500">
                    密码（留空则使用后端 .env 的 PROD_IMPORT_PASSWORD；仅本次请求内存使用，不落盘）
                  </span>
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={
                      statusData?.password_configured
                        ? "已从 .env 读取，如需临时覆盖可在此输入"
                        : "请输入生产源库密码"
                    }
                    className="h-8 text-xs"
                  />
                </label>
              </div>
            )}
          </div>

          {/* 连通性测试结果 */}
          {testResult && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 dark:border-emerald-900/50 dark:bg-emerald-950/20">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-800 dark:text-emerald-300">
                <ShieldCheck className="size-4" />
                {testResult.message}
              </div>
              <div className="mt-1 text-[11px] text-emerald-700/80">
                {testResult.source_summary} · {testResult.server_version}
              </div>
            </div>
          )}

          {/* 表选择列表 */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700 dark:text-foreground">
                选择要导入的 YS 同步表（已选 {selectedTables.length}/
                {statusData?.available_tables.length ?? 0}）
              </span>
              <div className="flex items-center gap-2 text-[11px]">
                <button
                  type="button"
                  className="text-blue-600 hover:underline"
                  onClick={() =>
                    setSelectedTables(
                      statusData?.available_tables.map((t) => t.table_name) ??
                        [],
                    )
                  }
                >
                  全选
                </button>
                <button
                  type="button"
                  className="text-slate-500 hover:underline"
                  onClick={() =>
                    setSelectedTables(
                      statusData?.available_tables
                        .filter((t) => t.default_selected)
                        .map((t) => t.table_name) ?? [],
                    )
                  }
                >
                  仅核心表(不含日志)
                </button>
              </div>
            </div>

            <div className="grid max-h-52 grid-cols-1 gap-1.5 overflow-y-auto rounded-xl border border-slate-200 p-2 sm:grid-cols-2 dark:border-border">
              {(statusData?.available_tables ?? []).map((tbl) => {
                const checked = selectedTables.includes(tbl.table_name);
                const testedRow = testResult?.tables.find(
                  (x) => x.table_name === tbl.table_name,
                );
                const importedCnt = job?.per_table_counts[tbl.table_name];
                return (
                  <label
                    key={tbl.table_name}
                    className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 transition ${
                      checked
                        ? "border-blue-200 bg-blue-50/60 dark:border-blue-900/50 dark:bg-blue-950/20"
                        : "border-transparent bg-slate-50/70 dark:bg-muted/20"
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={isRunning}
                        onChange={() => toggleTable(tbl.table_name)}
                        className="size-3.5 accent-blue-600"
                      />
                      <div className="min-w-0">
                        <div className="truncate font-medium text-slate-800 dark:text-foreground">
                          {tbl.label}
                        </div>
                        <div className="truncate font-mono text-[10px] text-slate-400">
                          {tbl.table_name}
                        </div>
                      </div>
                    </div>
                    <div className="shrink-0 text-right font-mono text-[11px]">
                      {importedCnt !== undefined ? (
                        <span className="font-semibold text-emerald-700">
                          ✓ {importedCnt.toLocaleString("zh-CN")}
                        </span>
                      ) : testedRow ? (
                        <span className="text-slate-600">
                          {testedRow.exists
                            ? testedRow.row_count.toLocaleString("zh-CN")
                            : "源库无此表"}
                        </span>
                      ) : null}
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          {/* 实时导入进度 / 上次执行结果 */}
          {job && job.status !== "idle" && (
            <div
              className={`rounded-xl border p-3 ${
                job.status === "running"
                  ? "border-blue-200 bg-blue-50/60"
                  : job.status === "succeeded"
                    ? "border-emerald-200 bg-emerald-50/60"
                    : "border-red-200 bg-red-50/60"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold">
                  {job.status === "running" && (
                    <>
                      <Loader2 className="size-4 animate-spin text-blue-600" />
                      <span className="text-blue-900">
                        正在导入：{job.current_table ?? "准备中..."}（
                        {job.completed_tables}/{job.total_tables}）
                      </span>
                    </>
                  )}
                  {job.status === "succeeded" && (
                    <>
                      <CheckCircle2 className="size-4 text-emerald-600" />
                      <span className="text-emerald-900">
                        导入完成：共 {job.total_rows.toLocaleString("zh-CN")} 行，耗时{" "}
                        {job.elapsed_seconds}s
                      </span>
                    </>
                  )}
                  {job.status === "failed" && (
                    <>
                      <AlertTriangle className="size-4 text-red-600" />
                      <span className="text-red-900">导入失败</span>
                    </>
                  )}
                </div>
                <span className="font-mono text-[11px] text-slate-600">
                  {progressPct}%
                </span>
              </div>

              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-white/80">
                <div
                  className={`h-full transition-all duration-300 ${
                    job.status === "failed"
                      ? "bg-red-500"
                      : job.status === "succeeded"
                        ? "bg-emerald-500"
                        : "bg-blue-600"
                  }`}
                  style={{ width: `${Math.max(progressPct, isRunning ? 8 : 0)}%` }}
                />
              </div>

              {job.error_message && (
                <div className="mt-2 text-[11px] text-red-700">
                  {job.error_message}
                </div>
              )}
            </div>
          )}

          {errorMsg && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>操作提示</AlertTitle>
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          )}
        </div>

        <DialogFooter className="flex flex-wrap items-center justify-between gap-2 sm:justify-between">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={testing || isRunning || loadingStatus}
            onClick={() => void handleTest()}
          >
            {testing ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <PlugZap className="size-3.5" />
            )}
            {testing ? "测试连接中..." : "测试连接并查源库行数"}
          </Button>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onOpenChange(false)}
            >
              关闭
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                !statusData?.allowed ||
                starting ||
                isRunning ||
                selectedTables.length === 0
              }
              onClick={() => void handleStart()}
            >
              {starting || isRunning ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Play className="size-3.5" />
              )}
              {isRunning ? "正在导入..." : "开始手动导入 YS 数据"}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
'''


def main() -> None:
    print("开始为 ironman-platform 增加「手动从生产库导入 YS 同步数据」能力...")

    # 1. 写入新后端服务
    write_file("api/app/services/prod_import_service.py", PROD_IMPORT_SERVICE_PY)

    # 2. 更新 api/app/core/config.py 增加 PROD_IMPORT_* 配置
    patch_file(
        "api/app/core/config.py",
        "PROD_IMPORT_HOST",
        """    # 用友 YonSuite 独立镜像库 (只读查询 / 独立同步写入)
    DB_YS_MIRROR_HOST: str = "127.0.0.1"
    DB_YS_MIRROR_PORT: int = 5432
    DB_YS_MIRROR_DATABASE: str = "ys_mirror"
    DB_YS_MIRROR_USERNAME: str = "postgres"
    DB_YS_MIRROR_PASSWORD: str = \"\"""",
        """    # 用友 YonSuite 独立镜像库 (只读查询 / 独立同步写入)
    DB_YS_MIRROR_HOST: str = "127.0.0.1"
    DB_YS_MIRROR_PORT: int = 5432
    DB_YS_MIRROR_DATABASE: str = "ys_mirror"
    DB_YS_MIRROR_USERNAME: str = "postgres"
    DB_YS_MIRROR_PASSWORD: str = ""

    # 手动从生产源库导入 YS 同步数据（仅开发/测试环境手动点击触发，密码存 .env 不入库）
    PROD_IMPORT_HOST: str = "192.168.60.206"
    PROD_IMPORT_PORT: int = 15432
    PROD_IMPORT_DATABASE: str = "ironman_prod"
    PROD_IMPORT_USERNAME: str = "ironman-app"
    PROD_IMPORT_PASSWORD: str = \"\"""",
        "增加 PROD_IMPORT_* 环境变量配置",
    )

    # 3. 更新 api/app/schemas/sync.py 增加响应/请求模型
    schema_path = ROOT / "api/app/schemas/sync.py"
    schema_text = schema_path.read_text(encoding="utf-8")
    if "class ProdImportStatusResponse" not in schema_text:
        schema_addition = '''

# [PROD_YS_MANUAL_IMPORT_V1]
class ProdImportConnRequest(SyncBaseModel):
    host: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password: str | None = None


class ProdImportStartRequest(ProdImportConnRequest):
    tables: list[str] | None = None


class ProdImportTableMeta(SyncBaseModel):
    table_name: str
    label: str
    default_selected: bool = True


class ProdImportJobInfo(SyncBaseModel):
    status: str = "idle"
    current_table: str | None = None
    completed_tables: int = 0
    total_tables: int = 0
    total_rows: int = 0
    per_table_counts: dict[str, int] = Field(default_factory=dict)
    skipped_tables: list[str] = Field(default_factory=list)
    started_at: str | None = None
    finished_at: str | None = None
    elapsed_seconds: float = 0.0
    error_message: str | None = None
    last_triggered_by: str | None = None
    source_summary: str | None = None


class ProdImportStatusResponse(SyncBaseModel):
    allowed: bool
    block_reason: str | None = None
    password_configured: bool = False
    default_host: str
    default_port: int
    default_database: str
    default_username: str
    target_summary: str
    available_tables: list[ProdImportTableMeta] = Field(default_factory=list)
    job: ProdImportJobInfo


class ProdImportTestTableRow(SyncBaseModel):
    table_name: str
    label: str
    exists: bool
    row_count: int = 0


class ProdImportTestResponse(SyncBaseModel):
    ok: bool
    source_summary: str
    server_version: str = ""
    total_rows: int = 0
    tables: list[ProdImportTestTableRow] = Field(default_factory=list)
    message: str


class ProdImportStartResponse(SyncBaseModel):
    started: bool
    selected_tables: list[str] = Field(default_factory=list)
    source_summary: str | None = None
    message: str
'''
        schema_path.write_text(schema_text + schema_addition, encoding="utf-8")
        print("  [PATCH] api/app/schemas/sync.py (追加生产库导入 Schema)")
    else:
        print("  [SKIP ] api/app/schemas/sync.py (已包含 ProdImportStatusResponse)")

    # 4. 更新 api/app/routers/sync.py 注册 3 个接口
    patch_file(
        "api/app/routers/sync.py",
        "ProdImportStatusResponse",
        """    SyncWorkerPauseResponse,
    SyncZombieCleanupResponse,
)
from app.services import join_export_service, reconcile_service, sync_service""",
        """    ProdImportConnRequest,
    ProdImportStartRequest,
    ProdImportStartResponse,
    ProdImportStatusResponse,
    ProdImportTestResponse,
    SyncWorkerPauseResponse,
    SyncZombieCleanupResponse,
)
from app.services import (
    join_export_service,
    prod_import_service,
    reconcile_service,
    sync_service,
)""",
        "导入 prod_import_service 与 Schema",
    )

    router_path = ROOT / "api/app/routers/sync.py"
    router_text = router_path.read_text(encoding="utf-8")
    if "/prod-import/status" not in router_text:
        router_addition = '''

# [PROD_YS_MANUAL_IMPORT_V1]
@router.get(
    "/prod-import/status",
    response_model=ProdImportStatusResponse,
    summary="查询手动从生产库导入 YS 同步数据的配置状态与当前进度",
)
async def get_prod_import_status_endpoint(
    _user: dict = Depends(get_current_user),
) -> ProdImportStatusResponse:
    return ProdImportStatusResponse(**prod_import_service.get_prod_import_status())


@router.post(
    "/prod-import/test",
    response_model=ProdImportTestResponse,
    summary="测试连接生产源库（只读）并统计 YS 同步表行数",
)
async def test_prod_import_connection_endpoint(
    payload: ProdImportConnRequest,
    _user: dict = Depends(require_roles("admin")),
) -> ProdImportTestResponse:
    data = await prod_import_service.test_prod_connection(
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=payload.password,
    )
    return ProdImportTestResponse(**data)


@router.post(
    "/prod-import/start",
    response_model=ProdImportStartResponse,
    summary="手动触发从生产源库导入 YS 同步表到本地（仅开发/测试环境可用）",
)
async def start_prod_import_endpoint(
    payload: ProdImportStartRequest,
    user: dict = Depends(require_roles("admin")),
) -> ProdImportStartResponse:
    operator = str(user.get("sub") or "admin")
    data = await prod_import_service.start_prod_import(
        tables=payload.tables,
        host=payload.host,
        port=payload.port,
        database=payload.database,
        username=payload.username,
        password=payload.password,
        operator=operator,
    )
    return ProdImportStartResponse(**data)
'''
        router_path.write_text(router_text + router_addition, encoding="utf-8")
        print("  [PATCH] api/app/routers/sync.py (追加 /prod-import/* 接口)")
    else:
        print("  [SKIP ] api/app/routers/sync.py (已包含 /prod-import/status)")

    # 5. 更新 .env.example 文档
    env_ex = ROOT / ".env.example"
    if env_ex.exists():
        env_text = env_ex.read_text(encoding="utf-8")
        if "PROD_IMPORT_HOST" not in env_text:
            env_ex.write_text(
                env_text
                + """
# --- 7. 手动从生产库导入 YS 同步数据（仅开发/测试环境手动点击，密码含 $ 必须用单引号包裹） ---
PROD_IMPORT_HOST=192.168.60.206
PROD_IMPORT_PORT=15432
PROD_IMPORT_DATABASE=ironman_prod
PROD_IMPORT_USERNAME=ironman-app
PROD_IMPORT_PASSWORD=''
""",
                encoding="utf-8",
            )
            print("  [PATCH] .env.example (补充 PROD_IMPORT_* 模板)")
        else:
            print("  [SKIP ] .env.example (已包含 PROD_IMPORT_HOST)")

    # 6. 更新 web/src/api/sync.ts
    api_sync_path = ROOT / "web/src/api/sync.ts"
    api_sync_text = api_sync_path.read_text(encoding="utf-8")
    if "fetchProdImportStatusApi" not in api_sync_text:
        api_sync_addition = '''

// [PROD_YS_MANUAL_IMPORT_V1]
export interface ProdImportConnPayload {
  readonly host?: string;
  readonly port?: number;
  readonly database?: string;
  readonly username?: string;
  readonly password?: string;
}

export interface ProdImportStartPayload extends ProdImportConnPayload {
  readonly tables?: readonly string[];
}

export interface ProdImportTableMeta {
  readonly table_name: string;
  readonly label: string;
  readonly default_selected: boolean;
}

export interface ProdImportJobInfo {
  readonly status: "idle" | "running" | "succeeded" | "failed";
  readonly current_table: string | null;
  readonly completed_tables: number;
  readonly total_tables: number;
  readonly total_rows: number;
  readonly per_table_counts: Readonly<Record<string, number>>;
  readonly skipped_tables: readonly string[];
  readonly started_at: string | null;
  readonly finished_at: string | null;
  readonly elapsed_seconds: number;
  readonly error_message: string | null;
  readonly last_triggered_by: string | null;
  readonly source_summary: string | null;
}

export interface ProdImportStatusResponse {
  readonly allowed: boolean;
  readonly block_reason: string | null;
  readonly password_configured: boolean;
  readonly default_host: string;
  readonly default_port: number;
  readonly default_database: string;
  readonly default_username: string;
  readonly target_summary: string;
  readonly available_tables: readonly ProdImportTableMeta[];
  readonly job: ProdImportJobInfo;
}

export interface ProdImportTestTableRow {
  readonly table_name: string;
  readonly label: string;
  readonly exists: boolean;
  readonly row_count: number;
}

export interface ProdImportTestResponse {
  readonly ok: boolean;
  readonly source_summary: string;
  readonly server_version: string;
  readonly total_rows: number;
  readonly tables: readonly ProdImportTestTableRow[];
  readonly message: string;
}

export interface ProdImportStartResponse {
  readonly started: boolean;
  readonly selected_tables: readonly string[];
  readonly source_summary: string | null;
  readonly message: string;
}

export async function fetchProdImportStatusApi(): Promise<ProdImportStatusResponse> {
  const res = await authFetch("/api/sync/prod-import/status");
  return parseJsonOrThrow<ProdImportStatusResponse>(res);
}

export async function testProdImportConnectionApi(
  payload: ProdImportConnPayload,
): Promise<ProdImportTestResponse> {
  const res = await authFetch("/api/sync/prod-import/test", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProdImportTestResponse>(res);
}

export async function startProdImportApi(
  payload: ProdImportStartPayload,
): Promise<ProdImportStartResponse> {
  const res = await authFetch("/api/sync/prod-import/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<ProdImportStartResponse>(res);
}
'''
        api_sync_path.write_text(api_sync_text + api_sync_addition, encoding="utf-8")
        print("  [PATCH] web/src/api/sync.ts (追加生产库导入 API 方法)")
    else:
        print("  [SKIP ] web/src/api/sync.ts (已包含 fetchProdImportStatusApi)")

    # 7. 写入新弹窗组件 web/src/pages/sync/ProdImportDialog.tsx
    write_file("web/src/pages/sync/ProdImportDialog.tsx", PROD_IMPORT_DIALOG_TSX)

    # 8. 更新 web/src/pages/sync/index.tsx 添加按钮与弹窗
    patch_file(
        "web/src/pages/sync/index.tsx",
        "DatabaseBackup",
        """  AlertTriangle,
  Database,
  FileSpreadsheet,""",
        """  AlertTriangle,
  Database,
  DatabaseBackup,
  FileSpreadsheet,""",
        "引入 DatabaseBackup 图标",
    )

    patch_file(
        "web/src/pages/sync/index.tsx",
        "ProdImportDialog",
        """import { JoinExportDialog } from "./JoinExportDialog";""",
        """import { JoinExportDialog } from "./JoinExportDialog";
import { ProdImportDialog } from "./ProdImportDialog";""",
        "引入 ProdImportDialog 组件",
    )

    patch_file(
        "web/src/pages/sync/index.tsx",
        "prodImportOpen",
        """  const [joinExportOpen, setJoinExportOpen] = useState(false);""",
        """  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [prodImportOpen, setProdImportOpen] = useState(false);""",
        "增加 prodImportOpen 弹窗状态",
    )

    patch_file(
        "web/src/pages/sync/index.tsx",
        "从生产库导入 YS 数据",
        """          <Button
            variant="outline"
            size="sm"
            onClick={() => setJoinExportOpen(true)}
          >
            <FileSpreadsheet className="size-3.5" />
            组合关联导出
          </Button>""",
        """          <Button
            variant="outline"
            size="sm"
            onClick={() => setProdImportOpen(true)}
            title="手动从生产 PostgreSQL 库（只读）导入 sync_ys_* 同步数据到本地"
          >
            <DatabaseBackup className="size-3.5 text-blue-600" />
            从生产库导入 YS 数据
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setJoinExportOpen(true)}
          >
            <FileSpreadsheet className="size-3.5" />
            组合关联导出
          </Button>""",
        "在同步中心顶部操作栏增加手动导入按钮",
    )

    patch_file(
        "web/src/pages/sync/index.tsx",
        "<ProdImportDialog",
        """      <JoinExportDialog
        open={joinExportOpen}
        onClose={() => setJoinExportOpen(false)}
      />""",
        """      <JoinExportDialog
        open={joinExportOpen}
        onClose={() => setJoinExportOpen(false)}
      />
      <ProdImportDialog
        open={prodImportOpen}
        onOpenChange={setProdImportOpen}
        onImportCompleted={() => {
          setOpsBanner("已从生产库完成 YS 同步数据手动导入，正在刷新最新统计。");
          void statusQuery.refetch();
        }}
      />""",
        "挂载 ProdImportDialog 弹窗",
    )

    print("\n✅ 手动从生产库导入 YS 同步数据能力已就绪！")
    print("请先将生产库配置写入根目录 .env（注意密码含 $ 必须用单引号）：")
    print("  PROD_IMPORT_HOST=192.168.60.206")
    print("  PROD_IMPORT_PORT=15432")
    print("  PROD_IMPORT_DATABASE=ironman_prod")
    print("  PROD_IMPORT_USERNAME=ironman-app")
    print("  PROD_IMPORT_PASSWORD='<你的密码>'")
    print("\n然后执行验证：")
    print("  cd api && uv run ruff check .")
    print("  cd ../web && pnpm build")


if __name__ == "__main__":
    main()