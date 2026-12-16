#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEPLOY_DIR="${DEPLOY_DIR:-$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)}"
ENV_FILE="${DEPLOY_DIR}/.env"
COMPOSE_FILE="${DEPLOY_DIR}/docker-compose.yml"
PULL_IMAGES="${PULL_IMAGES:-0}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-60}"

if [ ! -f "${COMPOSE_FILE}" ]; then
    echo "ERROR: docker-compose.yml not found in ${DEPLOY_DIR}" >&2
    exit 1
fi

if [ ! -f "${ENV_FILE}" ]; then
    echo "ERROR: .env not found in ${DEPLOY_DIR}. Copy .env.prod.example to .env and fill in production secrets first." >&2
    exit 1
fi

read_env_value() {
    key="$1"
    grep -E "^[[:space:]]*${key}=" "${ENV_FILE}" | tail -n 1 | cut -d '=' -f 2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

NODE_ENV_VAL=$(read_env_value "NODE_ENV")
BYPASS_VAL=$(read_env_value "AUTH_DEV_BYPASS")
API_PORT_VAL=$(read_env_value "API_HOST_PORT")
API_PORT_VAL="${API_PORT_VAL:-18000}"

if [ "${NODE_ENV_VAL}" != "production" ]; then
    echo "ERROR: Production deploy requires NODE_ENV=production in .env (found: '${NODE_ENV_VAL}')." >&2
    exit 1
fi

if [ "${BYPASS_VAL}" != "false" ] && [ "${BYPASS_VAL}" != "False" ] && [ "${BYPASS_VAL}" != "0" ]; then
    echo "ERROR: Production deploy requires AUTH_DEV_BYPASS=false in .env (found: '${BYPASS_VAL}')." >&2
    exit 1
fi

if grep -vE '^[[:space:]]*#' "${ENV_FILE}" | grep -qE 'REPLACE_ME_|replace-with-'; then
    echo "ERROR: Unreplaced placeholder secrets (REPLACE_ME_* / replace-with-*) detected in ${ENV_FILE}." >&2
    exit 1
fi

cd "${DEPLOY_DIR}"

if [ "${PULL_IMAGES}" = "1" ]; then
    echo "==> [deploy_prod] Pulling latest configured images"
    docker compose pull
fi

echo "==> [deploy_prod] Running Alembic migrations (upgrade head)"
sudo docker compose run --rm --no-deps api alembic upgrade head

echo "==> [deploy_prod] Starting services (api, web, sync-worker)"
docker compose up -d

HEALTH_URL="http://127.0.0.1:${API_PORT_VAL}/api/health"
echo "==> [deploy_prod] Polling health endpoint: ${HEALTH_URL}"

ELAPSED=0
HEALTH_BODY=""
while [ "${ELAPSED}" -lt "${HEALTH_TIMEOUT_SECONDS}" ]; do
    if command -v curl >/dev/null 2>&1; then
        HEALTH_BODY=$(curl -fsS --max-time 3 "${HEALTH_URL}" 2>/dev/null || true)
    elif command -v wget >/dev/null 2>&1; then
        HEALTH_BODY=$(wget -q -T 3 -O - "${HEALTH_URL}" 2>/dev/null || true)
    else
        echo "ERROR: Neither curl nor wget is available for health polling." >&2
        exit 1
    fi

    if [ -n "${HEALTH_BODY}" ]; then
        break
    fi

    ELAPSED=$((ELAPSED + 2))
    sleep 2
done

if [ -z "${HEALTH_BODY}" ]; then
    echo "ERROR: API health check timed out after ${HEALTH_TIMEOUT_SECONDS}s." >&2
    docker compose ps
    exit 1
fi

echo "==> [deploy_prod] Health response: ${HEALTH_BODY}"

case "${HEALTH_BODY}" in
    *'"node_env":"production"'*)
        ;;
    *)
        echo "ERROR: Health response does not confirm node_env=production." >&2
        exit 1
        ;;
esac

case "${HEALTH_BODY}" in
    *'"ys_sync_enabled":false'*)
        echo "==> [deploy_prod] Confirmed ys_sync_enabled=false (safe standby mode)."
        ;;
    *'"ys_sync_enabled":true'*)
        echo "==> [deploy_prod] Confirmed ys_sync_enabled=true (live sync enabled)."
        ;;
    *)
        echo "ERROR: Health response missing ys_sync_enabled field." >&2
        exit 1
        ;;
esac

echo "==> [deploy_prod] Deployment succeeded."
docker compose ps
