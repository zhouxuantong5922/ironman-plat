#!/usr/bin/env bash
# ironman-plat 开发/测试环境防僵尸启停与巡检脚本
# 专治非 24 小时开发机（WSL2/Linux）休眠、关机、强杀导致的残留 Worker 进程与僵尸锁问题。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_DIR="${REPO_ROOT}/api"
PID_DIR="${REPO_ROOT}/.run"
LOG_DIR="${REPO_ROOT}/.run/logs"
mkdir -p "${PID_DIR}" "${LOG_DIR}"

API_PID_FILE="${PID_DIR}/ironman-api.pid"
WORKER_PID_FILE="${PID_DIR}/ironman-worker.pid"

cleanup_db_zombies() {
  echo "[STEP] 清理数据库残留僵尸水位线 / 回补任务 / 过期限流冷却..."
  (cd "${API_DIR}" && uv run python - <<'PY'
import asyncio, json
from app.db.database import MainSessionLocal, main_engine
from app.sync.ys_sync import cleanup_sync_zombies

async def main():
    async with MainSessionLocal() as db:
        res = await cleanup_sync_zombies(db, force_all=True, stale_minutes=0, reason="dev_sync_ctl 启停自动清理僵尸状态")
        print(json.dumps(res, ensure_ascii=False, indent=2))
    await main_engine.dispose()

asyncio.run(main())
PY
  )
}

kill_orphan_procs() {
  echo "[STEP] 检查并优雅终止残留的 app.sync.worker / uvicorn 进程..."
  pkill -TERM -f "python.*app\.sync\.worker" 2>/dev/null || true
  pkill -TERM -f "uvicorn app\.main:app" 2>/dev/null || true
  sleep 2
  pkill -KILL -f "python.*app\.sync\.worker" 2>/dev/null || true
  rm -f "${API_PID_FILE}" "${WORKER_PID_FILE}"
}

cmd_start() {
  kill_orphan_procs
  cleanup_db_zombies
  echo "[STEP] 启动 FastAPI (127.0.0.1:8000)..."
  (cd "${API_DIR}" && nohup uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 > "${LOG_DIR}/api.log" 2>&1 & echo $! > "${API_PID_FILE}")
  sleep 2
  echo "[STEP] 启动 YonSuite Sync Worker (auto 快慢双通道)..."
  (cd "${API_DIR}" && nohup uv run python -m app.sync.worker --channel auto > "${LOG_DIR}/worker.log" 2>&1 & echo $! > "${WORKER_PID_FILE}")
  sleep 1
  cmd_status
}

cmd_stop() {
  echo "[STEP] 发送 SIGTERM 优雅停止 Worker 与 API..."
  for pf in "${WORKER_PID_FILE}" "${API_PID_FILE}"; do
    if [[ -f "${pf}" ]]; then
      pid="$(cat "${pf}")"
      if kill -0 "${pid}" 2>/dev/null; then
        kill -TERM "${pid}" 2>/dev/null || true
      fi
    fi
  done
  sleep 3
  kill_orphan_procs
  cleanup_db_zombies
  echo "[DONE] 已安全停止，零僵尸进程与残留运行态。"
}

cmd_status() {
  echo "=== 进程状态 ==="
  pgrep -af "uvicorn app\.main:app|app\.sync\.worker" || echo "(无运行中进程)"
  echo ""
  echo "=== 数据库同步健康状态 ==="
  (cd "${API_DIR}" && uv run python - <<'PY'
import asyncio
from sqlalchemy import text
from app.db.database import MainSessionLocal, main_engine

async def main():
    async with MainSessionLocal() as db:
        s_row = (
            await db.execute(
                text(
                    "SELECT worker_heartbeat_at, qps_limit, auto_sync_enabled, "
                    "worker_channel_mode, fast_channel_start_hour, fast_channel_end_hour, worker_poll_seconds "
                    "FROM sync_ys_settings WHERE id='default'"
                )
            )
        ).mappings().first()
        hb = s_row["worker_heartbeat_at"] if s_row else None
        inflight = (await db.execute(text("SELECT domain, status, updated_at FROM sync_ys_watermarks WHERE status IN ('running','queued')"))).mappings().all()
        locks = (await db.execute(text("SELECT COUNT(*) FROM pg_locks WHERE locktype='advisory' AND granted=true"))).scalar()
        latest = (await db.execute(text("SELECT domain, cursor, last_synced_at, status FROM sync_ys_watermarks WHERE domain IN ('sales_order','scm_purchase_order','mfg_bom','fin_payment') ORDER BY domain"))).mappings().all()
        print(f"Worker 心跳: {hb}")
        if s_row:
            print(
                f"统一控制面配置: mode={s_row.get('worker_channel_mode', 'auto')}, "
                f"fast_window={s_row.get('fast_channel_start_hour', 7):02d}:00-{s_row.get('fast_channel_end_hour', 22):02d}:00, "
                f"poll={s_row.get('worker_poll_seconds', 30)}s, qps={s_row.get('qps_limit')}, auto={s_row.get('auto_sync_enabled')}"
            )
        print(f"PG Advisory Locks: {locks}")
        print(f"当前 running/queued 数: {len(inflight)}")
        for r in inflight:
            print(f"  - {r['domain']}: {r['status']} (updated={r['updated_at']})")
        print("核心 A 类表最新水位:")
        for r in latest:
            print(f"  - {r['domain']:<20} status={r['status']:<10} cursor={r['cursor']} synced={r['last_synced_at']}")
    await main_engine.dispose()

asyncio.run(main())
PY
  )
}

case "${1:-status}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  restart) cmd_stop && cmd_start ;;
  cleanup) kill_orphan_procs && cleanup_db_zombies ;;
  status) cmd_status ;;
  *)
    echo "用法: $0 {start|stop|restart|status|cleanup}"
    exit 2
    ;;
esac
