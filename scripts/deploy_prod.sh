#!/usr/bin/env bash
# ==============================================================================
# [仅在生产机 CentOS 9 执行] 标准化增量发布与一键回滚脚本
#
# 用法：
#   bash scripts/deploy_prod.sh v1.1.0        # 自动导包 -> 备份 -> 增量迁移 -> 启动 -> 健康验收
#   bash scripts/deploy_prod.sh               # 按当前 .env 中的 IMAGE_TAG 发布
#   bash scripts/deploy_prod.sh --rollback    # 一键回滚到上一次成功发布的镜像版本
#
# 可选环境变量：
#   SKIP_DB_BACKUP=1   跳过迁移前 pg_dump 备份
#   PULL_IMAGES=1      从镜像仓库拉取（而非离线 tar.gz 导入）
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="${DEPLOY_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
ENV_FILE="${DEPLOY_DIR}/.env"
COMPOSE_FILE="${DEPLOY_DIR}/docker-compose.yml"
BACKUP_DIR="${DEPLOY_DIR}/backups"
LAST_TAG_FILE="${BACKUP_DIR}/.last_image_tag"
HISTORY_LOG="${BACKUP_DIR}/release_history.log"

PULL_IMAGES="${PULL_IMAGES:-0}"
SKIP_DB_BACKUP="${SKIP_DB_BACKUP:-0}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-60}"

if docker info >/dev/null 2>&1; then
    DOCKER="docker"
else
    DOCKER="sudo docker"
fi

if [ ! -f "${COMPOSE_FILE}" ]; then
    echo "ERROR: 未找到 ${COMPOSE_FILE}" >&2
    exit 1
fi
if [ ! -f "${ENV_FILE}" ]; then
    echo "ERROR: 未找到 ${ENV_FILE}，请先准备好生产 .env" >&2
    exit 1
fi

read_env_value() {
    local key="$1"
    grep -E "^[[:space:]]*${key}=" "${ENV_FILE}" | tail -n 1 | cut -d '=' -f 2- \
        | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

set_env_image_tag() {
    local new_tag="$1"
    if grep -qE "^[[:space:]]*IMAGE_TAG=" "${ENV_FILE}"; then
        sed -i "s|^[[:space:]]*IMAGE_TAG=.*|IMAGE_TAG=${new_tag}|" "${ENV_FILE}"
    else
        printf '\nIMAGE_TAG=%s\n' "${new_tag}" >> "${ENV_FILE}"
    fi
}

mkdir -p "${BACKUP_DIR}" "${DEPLOY_DIR}/dist-images"

# 1. 安全门禁校验
NODE_ENV_VAL="$(read_env_value "NODE_ENV")"
BYPASS_VAL="$(read_env_value "AUTH_DEV_BYPASS")"
API_PORT_VAL="$(read_env_value "API_HOST_PORT")"
API_PORT_VAL="${API_PORT_VAL:-18000}"
CURRENT_TAG="$(read_env_value "IMAGE_TAG")"
CURRENT_TAG="${CURRENT_TAG:-latest}"

if [ "${NODE_ENV_VAL}" != "production" ]; then
    echo "ERROR: 生产发布要求 .env 中 NODE_ENV=production（当前: '${NODE_ENV_VAL}'）" >&2
    exit 1
fi
if [ "${BYPASS_VAL}" != "false" ] && [ "${BYPASS_VAL}" != "False" ] && [ "${BYPASS_VAL}" != "0" ]; then
    echo "ERROR: 生产发布要求 .env 中 AUTH_DEV_BYPASS=false（当前: '${BYPASS_VAL}'）" >&2
    exit 1
fi
if grep -vE '^[[:space:]]*#' "${ENV_FILE}" | grep -qE 'REPLACE_ME_|replace-with-'; then
    echo "ERROR: 检测到 .env 中仍存在未替换的占位密钥 (REPLACE_ME_ / replace-with-)" >&2
    exit 1
fi

# 2. 解析目标版本或回滚指令
MODE="release"
TARGET_TAG="${1:-}"
if [ "${TARGET_TAG}" = "--rollback" ]; then
    MODE="rollback"
    if [ ! -f "${LAST_TAG_FILE}" ]; then
        echo "ERROR: 未找到上一版本记录 (${LAST_TAG_FILE})，无法自动回滚" >&2
        exit 1
    fi
    TARGET_TAG="$(cat "${LAST_TAG_FILE}")"
    echo "==> [PROD][ROLLBACK] 准备回滚：${CURRENT_TAG} -> ${TARGET_TAG}"
elif [ -n "${TARGET_TAG}" ]; then
    echo "==> [PROD][RELEASE] 准备增量发布：${CURRENT_TAG} -> ${TARGET_TAG}"
else
    TARGET_TAG="${CURRENT_TAG}"
    echo "==> [PROD][RELEASE] 按当前 .env IMAGE_TAG=${TARGET_TAG} 发布"
fi

cd "${DEPLOY_DIR}"

# 3. 离线包校验与导入（若 dist-images 中存在对应版本的 tar.gz）
TAR_FILE="${DEPLOY_DIR}/dist-images/ironman-images-${TARGET_TAG}.tar.gz"
SHA_FILE="${TAR_FILE}.sha256"
if [ "${MODE}" = "release" ] && [ -f "${TAR_FILE}" ]; then
    if [ -f "${SHA_FILE}" ]; then
        echo "==> [1/5] 校验镜像包 SHA256: $(basename "${TAR_FILE}")"
        (cd "${DEPLOY_DIR}/dist-images" && sha256sum -c "$(basename "${SHA_FILE}")")
    fi
    echo "==> [2/5] 导入离线 Docker 镜像: $(basename "${TAR_FILE}")"
    ${DOCKER} load < "${TAR_FILE}"
elif [ "${PULL_IMAGES}" = "1" ]; then
    echo "==> [1-2/5] 从镜像仓库拉取镜像"
    ${DOCKER} compose pull
else
    echo "==> [1-2/5] 未发现离线包 ${TAR_FILE}，将直接使用本机已存在的 ${TARGET_TAG} 镜像"
fi

# 4. 更新 .env 中的 IMAGE_TAG（并记录上一版本供回滚）
if [ "${TARGET_TAG}" != "${CURRENT_TAG}" ]; then
    if [ "${MODE}" = "release" ]; then
        echo "${CURRENT_TAG}" > "${LAST_TAG_FILE}"
    fi
    set_env_image_tag "${TARGET_TAG}"
    echo "    已更新 .env IMAGE_TAG=${TARGET_TAG}（旧版本 ${CURRENT_TAG} 已记入 .last_image_tag）"
fi

# 5. 迁移前自动轻量备份数据库（仅正常发版且宿主机有 pg_dump 时执行）
if [ "${MODE}" = "release" ] && [ "${SKIP_DB_BACKUP}" != "1" ]; then
    DB_URL_RAW="$(read_env_value "DATABASE_URL")"
    DB_URL_PG="${DB_URL_RAW/postgresql+asyncpg:\/\//postgresql://}"
    if command -v pg_dump >/dev/null 2>&1 && [ -n "${DB_URL_PG}" ]; then
        BK_FILE="${BACKUP_DIR}/pre-release-${TARGET_TAG}-$(date +%Y%m%d_%H%M%S).sql.gz"
        echo "==> [3/5] 迁移前自动备份表结构与配置表 -> $(basename "${BK_FILE}")"
        if pg_dump --schema-only "${DB_URL_PG}" | gzip -c > "${BK_FILE}"; then
            ls -lh "${BK_FILE}"
        else
            echo "WARN: pg_dump 备份失败，请确认数据库连通性（如需跳过可加 SKIP_DB_BACKUP=1）" >&2
            rm -f "${BK_FILE}"
        fi
    else
        echo "==> [3/5] 宿主机未安装 pg_dump，跳过自动 schema 备份（建议定期在 PG 主机留存备份）"
    fi
fi

# 6. 数据库增量迁移（回滚模式不降级表结构，确保数据安全）
if [ "${MODE}" = "release" ]; then
    echo "==> [4/5] 执行 Alembic 增量迁移 (alembic upgrade head)"
    ${DOCKER} compose run --rm --no-deps api alembic upgrade head
else
    echo "==> [4/5] 回滚模式跳过 Alembic 迁移（保留当前数据库表结构，避免数据丢失）"
fi

# 7. 启动/平滑重建容器
echo "==> [5/5] 启动服务 (api, web, sync-worker)"
${DOCKER} compose up -d

# 8. 健康检查验收
HEALTH_URL="http://127.0.0.1:${API_PORT_VAL}/api/health"
echo "==> 轮询健康检查接口: ${HEALTH_URL}"

ELAPSED=0
HEALTH_BODY=""
while [ "${ELAPSED}" -lt "${HEALTH_TIMEOUT_SECONDS}" ]; do
    if command -v curl >/dev/null 2>&1; then
        HEALTH_BODY="$(curl -fsS --max-time 3 "${HEALTH_URL}" 2>/dev/null || true)"
    elif command -v wget >/dev/null 2>&1; then
        HEALTH_BODY="$(wget -q -T 3 -O - "${HEALTH_URL}" 2>/dev/null || true)"
    else
        echo "ERROR: 宿主机缺少 curl 或 wget" >&2
        exit 1
    fi
    if [ -n "${HEALTH_BODY}" ]; then
        break
    fi
    ELAPSED=$((ELAPSED + 2))
    sleep 2
done

if [ -z "${HEALTH_BODY}" ]; then
    echo "ERROR: 健康检查超时 (${HEALTH_TIMEOUT_SECONDS}s)，请检查日志：${DOCKER} compose logs --tail=80 api" >&2
    ${DOCKER} compose ps
    exit 1
fi

echo "==> 健康检查返回: ${HEALTH_BODY}"
case "${HEALTH_BODY}" in
    *'"node_env":"production"'*) ;;
    *)
        echo "ERROR: 健康检查未确认 node_env=production" >&2
        exit 1
        ;;
esac

echo "$(date -Iseconds) | mode=${MODE} | from=${CURRENT_TAG} | to=${TARGET_TAG} | status=OK" >> "${HISTORY_LOG}"
echo ""
echo "✅ [PROD] 发布成功！当前运行版本: ${TARGET_TAG}"
${DOCKER} compose ps
