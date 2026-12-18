#!/usr/bin/env bash
set -euo pipefail

# 在开发机执行：将当前已拉好的开发主业务库导出为跨主机可迁移格式（剥离 owner/acl）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env}"
OUT_DIR="${REPO_ROOT}/backups"
TS="$(date +%Y%m%d_%H%M%S)"
OUT_FILE="${1:-${OUT_DIR}/ironman_dev_init_${TS}.dump}"

mkdir -p "$(dirname "${OUT_FILE}")"

read_env() {
  grep -E "^[[:space:]]*$1=" "${ENV_FILE}" | tail -n 1 | cut -d '=' -f 2- | tr -d '\r' | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

DB_HOST="$(read_env DB_HOST)"
DB_PORT="$(read_env DB_PORT)"
DB_NAME="$(read_env DB_DATABASE)"
DB_USER="$(read_env DB_USERNAME)"
DB_PASS="$(read_env DB_PASSWORD)"

echo "==> 正在导出开发库 ${DB_USER}@${DB_HOST}:${DB_PORT}/${DB_NAME} -> ${OUT_FILE}"
PGPASSWORD="${DB_PASS}" pg_dump \
  -h "${DB_HOST}" \
  -p "${DB_PORT}" \
  -U "${DB_USER}" \
  -d "${DB_NAME}" \
  --format=custom \
  --no-owner \
  --no-privileges \
  --compress=6 \
  -f "${OUT_FILE}"

ls -lh "${OUT_FILE}"
echo "==> 导出完成。请使用 scp 传到生产服务器后执行 ./scripts/import_prod_db.sh"
