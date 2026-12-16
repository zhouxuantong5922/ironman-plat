#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env}"

read_env_value() {
    file="$1"
    key="$2"
    if [ ! -f "${file}" ]; then
        return 0
    fi
    grep -E "^[[:space:]]*${key}=" "${file}" | tail -n 1 | cut -d '=' -f 2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

# --- 1. 解析源库（默认读取项目根目录 .env 的 DB_*，支持 SRC_DB_* 覆盖） ---
SRC_DB_HOST="${SRC_DB_HOST:-$(read_env_value "${ENV_FILE}" "DB_HOST")}"
SRC_DB_PORT="${SRC_DB_PORT:-$(read_env_value "${ENV_FILE}" "DB_PORT")}"
SRC_DB_DATABASE="${SRC_DB_DATABASE:-$(read_env_value "${ENV_FILE}" "DB_DATABASE")}"
SRC_DB_USERNAME="${SRC_DB_USERNAME:-$(read_env_value "${ENV_FILE}" "DB_USERNAME")}"
SRC_DB_PASSWORD="${SRC_DB_PASSWORD:-$(read_env_value "${ENV_FILE}" "DB_PASSWORD")}"

SRC_DB_HOST="${SRC_DB_HOST:-127.0.0.1}"
SRC_DB_PORT="${SRC_DB_PORT:-5432}"
SRC_DB_USERNAME="${SRC_DB_USERNAME:-postgres}"

# --- 2. 解析目标生产库（必须显式指定 TGT_DB_HOST 与 TGT_DB_PASSWORD） ---
TGT_DB_HOST="${TGT_DB_HOST:-}"
TGT_DB_PORT="${TGT_DB_PORT:-15432}"
TGT_DB_DATABASE="${TGT_DB_DATABASE:-ironman_prod}"
TGT_DB_USERNAME="${TGT_DB_USERNAME:-ironman_app}"
TGT_DB_PASSWORD="${TGT_DB_PASSWORD:-}"

ALLOW_NON_EMPTY_TARGET="${ALLOW_NON_EMPTY_TARGET:-}"
KEEP_DUMP="${KEEP_DUMP:-0}"
DUMP_OUT_DIR="${DUMP_OUT_DIR:-/tmp}"

# --- 硬锁 1：工具链与必填参数校验 + 禁止源目同库 ---
for bin in pg_dump pg_restore psql uv; do
    if ! command -v "${bin}" >/dev/null 2>&1; then
        echo "ERROR: Required command '${bin}' not found in PATH." >&2
        exit 1
    fi
done

if [ -z "${SRC_DB_DATABASE}" ] || [ -z "${TGT_DB_HOST}" ] || [ -z "${TGT_DB_DATABASE}" ] || [ -z "${TGT_DB_PASSWORD}" ]; then
    echo "ERROR: Missing required parameters. Ensure SRC_DB_DATABASE (or .env DB_DATABASE), TGT_DB_HOST, TGT_DB_DATABASE, and TGT_DB_PASSWORD are set." >&2
    exit 1
fi

if [ "${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}" = "${TGT_DB_HOST}:${TGT_DB_PORT}/${TGT_DB_DATABASE}" ]; then
    echo "ERROR: Source and target database point to the exact same instance (${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}). Aborted." >&2
    exit 1
fi

echo "==> [promote_test_to_prod] Source: ${SRC_DB_USERNAME}@${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}"
echo "==> [promote_test_to_prod] Target: ${TGT_DB_USERNAME}@${TGT_DB_HOST}:${TGT_DB_PORT}/${TGT_DB_DATABASE}"

# --- 硬锁 2：目标库非空防误覆硬锁 ---
NON_EMPTY_TABLES=$(
    PGPASSWORD="${TGT_DB_PASSWORD}" psql \
        -h "${TGT_DB_HOST}" \
        -p "${TGT_DB_PORT}" \
        -U "${TGT_DB_USERNAME}" \
        -d "${TGT_DB_DATABASE}" \
        -v ON_ERROR_STOP=1 \
        -t -A -c "
DO \$\$
DECLARE
    r RECORD;
    cnt BIGINT;
    non_empty INT := 0;
BEGIN
    FOR r IN
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'public' AND tablename <> 'alembic_version'
    LOOP
        EXECUTE format('SELECT count(*) FROM public.%I', r.tablename) INTO cnt;
        IF cnt > 0 THEN
            non_empty := non_empty + 1;
        END IF;
    END LOOP;
    PERFORM set_config('ironman.non_empty_tables', non_empty::text, true);
END
\$\$;
SELECT current_setting('ironman.non_empty_tables', true);
" | tail -n 1 | tr -d '[:space:]'
)

NON_EMPTY_TABLES="${NON_EMPTY_TABLES:-0}"
if [ "${NON_EMPTY_TABLES}" != "0" ]; then
    if [ "${ALLOW_NON_EMPTY_TARGET}" != "YES_OVERWRITE_PROD" ]; then
        echo "ERROR: Target database '${TGT_DB_DATABASE}' is NOT empty (${NON_EMPTY_TABLES} business tables contain rows)." >&2
        echo "       To protect production data, this script aborted automatically." >&2
        echo "       If you explicitly intend to overwrite it after taking a pgBackRest backup, re-run with:" >&2
        echo "       ALLOW_NON_EMPTY_TARGET=YES_OVERWRITE_PROD" >&2
        exit 1
    fi
    echo "WARNING: Target database has ${NON_EMPTY_TABLES} non-empty tables; proceeding due to ALLOW_NON_EMPTY_TARGET=YES_OVERWRITE_PROD."
fi

# --- 硬锁 3：受控导出与事务安全恢复（仅 public schema） ---
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DUMP_FILE="/tmp/ironman_promote_${SRC_DB_DATABASE}_to_${TGT_DB_DATABASE}_${TIMESTAMP}.dump"

cleanup() {
    if [ "${KEEP_DUMP}" = "1" ]; then
        if [ -f "${DUMP_FILE}" ]; then
            if [ "${DUMP_OUT_DIR}" != "/tmp" ]; then
                mkdir -p "${DUMP_OUT_DIR}"
                mv "${DUMP_FILE}" "${DUMP_OUT_DIR}/"
                echo "==> [promote_test_to_prod] Retained dump file at: ${DUMP_OUT_DIR}/$(basename "${DUMP_FILE}")"
            else
                echo "==> [promote_test_to_prod] Retained dump file at: ${DUMP_FILE}"
            fi
        fi
    else
        rm -f "${DUMP_FILE}"
    fi
}
trap cleanup EXIT INT TERM

echo "==> [promote_test_to_prod] Dumping source public schema to ${DUMP_FILE}..."
PGPASSWORD="${SRC_DB_PASSWORD}" pg_dump \
    -h "${SRC_DB_HOST}" \
    -p "${SRC_DB_PORT}" \
    -U "${SRC_DB_USERNAME}" \
    -d "${SRC_DB_DATABASE}" \
    --format=custom \
    --schema=public \
    --no-owner \
    --no-privileges \
    --file="${DUMP_FILE}"

echo "==> [promote_test_to_prod] Restoring dump into target ${TGT_DB_DATABASE}..."
PGPASSWORD="${TGT_DB_PASSWORD}" pg_restore \
    -h "${TGT_DB_HOST}" \
    -p "${TGT_DB_PORT}" \
    -U "${TGT_DB_USERNAME}" \
    -d "${TGT_DB_DATABASE}" \
    --schema=public \
    --clean \
    --if-exists \
    --no-owner \
    --no-privileges \
    --exit-on-error \
    "${DUMP_FILE}"

echo "==> [promote_test_to_prod] Running 22-table & alembic_version reconciliation..."
(
    cd "${REPO_ROOT}/api"
    SRC_DB_HOST="${SRC_DB_HOST}" \
    SRC_DB_PORT="${SRC_DB_PORT}" \
    SRC_DB_DATABASE="${SRC_DB_DATABASE}" \
    SRC_DB_USERNAME="${SRC_DB_USERNAME}" \
    SRC_DB_PASSWORD="${SRC_DB_PASSWORD}" \
    TGT_DB_HOST="${TGT_DB_HOST}" \
    TGT_DB_PORT="${TGT_DB_PORT}" \
    TGT_DB_DATABASE="${TGT_DB_DATABASE}" \
    TGT_DB_USERNAME="${TGT_DB_USERNAME}" \
    TGT_DB_PASSWORD="${TGT_DB_PASSWORD}" \
    uv run python ../scripts/db_reconcile.py
)

echo ""
echo "================================================================================"
echo " [NEXT STEPS BEFORE PRODUCTION CUTOVER]"
echo " 1. Confirm CentOS 9 pgBackRest baseline backup has been taken for ${TGT_DB_DATABASE}."
echo " 2. Keep YS_SYNC_ENABLED=false in production .env during initial deploy_prod.sh"
echo "    health check (/api/health) and Casdoor OIDC login smoke verification."
echo " 3. After smoke acceptance passes, set YS_SYNC_ENABLED=true in .env, run:"
echo "    docker compose up -d api sync-worker"
echo "    and trigger a post-cutover pgBackRest backup."
echo "================================================================================"
