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

# --- 1. 解析源生产库（显式通过 SRC_DB_* 传入） ---
SRC_DB_HOST="${SRC_DB_HOST:-}"
SRC_DB_PORT="${SRC_DB_PORT:-15432}"
SRC_DB_DATABASE="${SRC_DB_DATABASE:-ironman_prod}"
SRC_DB_USERNAME="${SRC_DB_USERNAME:-ironman_app}"
SRC_DB_PASSWORD="${SRC_DB_PASSWORD:-}"

# --- 2. 解析目标测试库（默认读取项目根目录 .env 的 DB_*，支持 TGT_DB_* 覆盖） ---
TGT_DB_HOST="${TGT_DB_HOST:-$(read_env_value "${ENV_FILE}" "DB_HOST")}"
TGT_DB_PORT="${TGT_DB_PORT:-$(read_env_value "${ENV_FILE}" "DB_PORT")}"
TGT_DB_DATABASE="${TGT_DB_DATABASE:-$(read_env_value "${ENV_FILE}" "DB_DATABASE")}"
TGT_DB_USERNAME="${TGT_DB_USERNAME:-$(read_env_value "${ENV_FILE}" "DB_USERNAME")}"
TGT_DB_PASSWORD="${TGT_DB_PASSWORD:-$(read_env_value "${ENV_FILE}" "DB_PASSWORD")}"

TGT_DB_HOST="${TGT_DB_HOST:-127.0.0.1}"
TGT_DB_PORT="${TGT_DB_PORT:-5432}"
TGT_DB_USERNAME="${TGT_DB_USERNAME:-postgres}"

KEEP_DUMP="${KEEP_DUMP:-0}"
DUMP_OUT_DIR="${DUMP_OUT_DIR:-/tmp}"

# --- 工具链与必填参数校验 ---
for bin in pg_dump pg_restore psql uv; do
    if ! command -v "${bin}" >/dev/null 2>&1; then
        echo "ERROR: Required command '${bin}' not found in PATH." >&2
        exit 1
    fi
done

if [ -z "${SRC_DB_HOST}" ] || [ -z "${SRC_DB_DATABASE}" ] || [ -z "${SRC_DB_PASSWORD}" ] || [ -z "${TGT_DB_DATABASE}" ]; then
    echo "ERROR: Missing required parameters. Set SRC_DB_HOST, SRC_DB_PASSWORD, and ensure TGT_DB_DATABASE (or .env DB_DATABASE) is present." >&2
    exit 1
fi

# --- 硬锁 1：严禁反向误刷生产（目标库名含 prod 或与源库同址无条件阻断） ---
TGT_DB_LOWER=$(printf '%s' "${TGT_DB_DATABASE}" | tr '[:upper:]' '[:lower:]')
case "${TGT_DB_LOWER}" in
    *prod*)
        echo "ERROR: Refusing to refresh into target database '${TGT_DB_DATABASE}' because its name contains 'prod'." >&2
        exit 1
        ;;
esac

if [ "${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}" = "${TGT_DB_HOST}:${TGT_DB_PORT}/${TGT_DB_DATABASE}" ]; then
    echo "ERROR: Source and target database point to the exact same instance (${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}). Aborted." >&2
    exit 1
fi

# --- 硬锁 2：强制校验本地 .env 已开启测试熔断（YS_SYNC_ENABLED=false） ---
if [ ! -f "${ENV_FILE}" ]; then
    echo "ERROR: Local env file '${ENV_FILE}' not found; cannot verify YS_SYNC_ENABLED=false safety lock." >&2
    exit 1
fi

YS_SYNC_VAL=$(read_env_value "${ENV_FILE}" "YS_SYNC_ENABLED" | tr '[:upper:]' '[:lower:]')
if [ "${YS_SYNC_VAL}" != "false" ]; then
    echo "ERROR: Refusing to refresh test DB because YS_SYNC_ENABLED in ${ENV_FILE} is '${YS_SYNC_VAL:-<unset>}' (must be 'false')." >&2
    echo "       Set YS_SYNC_ENABLED=false in ${ENV_FILE} first to prevent test environment from calling YonSuite API." >&2
    exit 1
fi

echo "==> [refresh_test_from_prod] Source (prod): ${SRC_DB_USERNAME}@${SRC_DB_HOST}:${SRC_DB_PORT}/${SRC_DB_DATABASE}"
echo "==> [refresh_test_from_prod] Target (test): ${TGT_DB_USERNAME}@${TGT_DB_HOST}:${TGT_DB_PORT}/${TGT_DB_DATABASE}"

# --- 硬锁 3：受控导出、恢复、逐表对账与测试库自动同步开关纵深防御 ---
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DUMP_FILE="/tmp/ironman_refresh_${SRC_DB_DATABASE}_to_${TGT_DB_DATABASE}_${TIMESTAMP}.dump"

cleanup() {
    if [ "${KEEP_DUMP}" = "1" ]; then
        if [ -f "${DUMP_FILE}" ]; then
            if [ "${DUMP_OUT_DIR}" != "/tmp" ]; then
                mkdir -p "${DUMP_OUT_DIR}"
                mv "${DUMP_FILE}" "${DUMP_OUT_DIR}/"
                echo "==> [refresh_test_from_prod] Retained dump file at: ${DUMP_OUT_DIR}/$(basename "${DUMP_FILE}")"
            else
                echo "==> [refresh_test_from_prod] Retained dump file at: ${DUMP_FILE}"
            fi
        fi
    else
        rm -f "${DUMP_FILE}"
    fi
}
trap cleanup EXIT INT TERM

echo "==> [refresh_test_from_prod] Dumping production public schema to ${DUMP_FILE}..."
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

echo "==> [refresh_test_from_prod] Restoring dump into test database ${TGT_DB_DATABASE}..."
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

echo "==> [refresh_test_from_prod] Running 22-table & alembic_version reconciliation..."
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

echo "==> [refresh_test_from_prod] Applying defense-in-depth: disabling auto_sync_enabled in test sync_ys_settings..."
PGPASSWORD="${TGT_DB_PASSWORD}" psql \
    -h "${TGT_DB_HOST}" \
    -p "${TGT_DB_PORT}" \
    -U "${TGT_DB_USERNAME}" \
    -d "${TGT_DB_DATABASE}" \
    -v ON_ERROR_STOP=1 \
    -c "
DO \$\$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'sync_ys_settings' AND column_name = 'auto_sync_enabled'
    ) THEN
        UPDATE public.sync_ys_settings SET auto_sync_enabled = false;
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'sync_ys_settings' AND column_name = 'dev_open_api_enabled'
    ) THEN
        UPDATE public.sync_ys_settings SET dev_open_api_enabled = false;
    END IF;
END
\$\$;
"

echo "==> [refresh_test_from_prod] Completed successfully. Test DB is reconciled and sync-safe."
