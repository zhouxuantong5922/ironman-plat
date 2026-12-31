#!/usr/bin/env bash
# ==============================================================================
# [仅在生产机 CentOS 9 执行] 标准化发布脚本（支持数据库与应用彻底解耦）
#
# 说明：
#   - 生产 PostgreSQL 16 为独立外部库，容器启动（docker compose up/restart）绝不会自动改库。
#   - 推荐将【数据库升级】与【应用镜像发布】拆成两步独立执行，完全可控：
#
# 用法：
#   bash scripts/deploy_prod.sh --db-preview v1.1.0  # [仅预览] 查看当前 DB 版本与待执行 DDL SQL（不改库、不重启容器）
#   bash scripts/deploy_prod.sh --db-only    v1.1.0  # [仅升级DB] 备份 schema + 执行 alembic upgrade head（不改 .env、不重启容器）
#   bash scripts/deploy_prod.sh --app-only   v1.1.0  # [仅发应用] 导入镜像 + 更新 .env IMAGE_TAG + 重启容器 + 健康检查（不触碰 DB）
#   bash scripts/deploy_prod.sh --all        v1.1.0  # [合并模式] 依次执行 导包 -> 备份+DB迁移 -> 应用重启+验收（等同直接传 v1.1.0）
#   bash scripts/deploy_prod.sh --rollback           # [一键回滚] 仅切回上一版应用镜像（绝不触碰数据库）
#
# 可选环境变量：
#   SKIP_DB_BACKUP=1   跳过迁移前 pg_dump 备份
#   PULL_IMAGES=1      从镜像仓库拉取（而非离线 tar.gz 导入）
# ==============================================================================
set -euo pipefail
trap 'rc=$?; echo "ERROR: deploy_prod.sh 在第 ${LINENO} 行异常退出 (exit=${rc})" >&2; exit "${rc}"' ERR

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
    DOCKER_PREFIX=()
else
    DOCKER_PREFIX=(sudo)
fi

run_docker() {
    "${DOCKER_PREFIX[@]}" docker "$@"
}

run_compose_with_tag() {
    local tag="$1"
    shift
    "${DOCKER_PREFIX[@]}" env IMAGE_TAG="${tag}" docker compose "$@"
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    sed -n '2,20p' "$0"
    exit 0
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
    local line
    line="$(grep -E "^[[:space:]]*${key}=" "${ENV_FILE}" 2>/dev/null | tail -n 1 || true)"
    if [ -z "${line}" ]; then
        return 0
    fi
    printf '%s\n' "${line}" | cut -d '=' -f 2- \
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

load_images_if_needed() {
    local tag="$1"
    local registry
    registry="$(read_env_value "IMAGE_REGISTRY")"
    registry="${registry:-ironman}"
    if [ "${FORCE_RELOAD_IMAGES:-0}" != "1" ] \
        && run_docker image inspect "${registry}/ironman-api:${tag}" >/dev/null 2>&1 \
        && run_docker image inspect "${registry}/ironman-web:${tag}" >/dev/null 2>&1; then
        echo "==> 本机已加载目标镜像 ${tag}，跳过重复导入离线包（如需强制重导可加 FORCE_RELOAD_IMAGES=1）"
        return 0
    fi
    local tar_file="${DEPLOY_DIR}/dist-images/ironman-images-${tag}.tar.gz"
    local sha_file="${tar_file}.sha256"
    if [ -f "${tar_file}" ]; then
        if [ -f "${sha_file}" ]; then
            echo "==> 校验镜像包 SHA256: $(basename "${tar_file}")"
            (cd "${DEPLOY_DIR}/dist-images" && sha256sum -c "$(basename "${sha_file}")")
        fi
        echo "==> 导入离线 Docker 镜像: $(basename "${tar_file}")"
        run_docker load < "${tar_file}"
    elif [ "${PULL_IMAGES}" = "1" ]; then
        echo "==> 从镜像仓库拉取镜像 (${tag})"
        run_compose_with_tag "${tag}" pull
    else
        echo "==> 未发现离线包 ${tar_file}，将直接使用本机已加载的 ${tag} 镜像"
    fi
}

backup_db_schema() {
    local tag="$1"
    if [ "${SKIP_DB_BACKUP}" = "1" ]; then
        echo "==> 已按 SKIP_DB_BACKUP=1 跳过迁移前 schema 备份"
        return 0
    fi
    if ! command -v pg_dump >/dev/null 2>&1; then
        echo "==> 宿主机未安装 pg_dump，跳过自动 schema 备份（建议定期在 PG 主机留存备份）"
        return 0
    fi
    local db_url_raw db_host db_port db_name db_user db_pass
    db_url_raw="$(read_env_value "DATABASE_URL")"
    local bk_file="${BACKUP_DIR}/pre-release-${tag}-$(date +%Y%m%d_%H%M%S).sql.gz"
    if [ -n "${db_url_raw}" ]; then
        local db_url_pg="${db_url_raw/postgresql+asyncpg:\/\//postgresql://}"
        echo "==> 迁移前自动备份表结构 -> $(basename "${bk_file}")"
        if pg_dump --schema-only "${db_url_pg}" | gzip -c > "${bk_file}"; then
            ls -lh "${bk_file}"
        else
            echo "WARN: pg_dump 备份失败，将继续执行迁移（如需跳过可加 SKIP_DB_BACKUP=1）" >&2
            rm -f "${bk_file}"
        fi
        return 0
    fi
    db_host="$(read_env_value "DB_HOST")"
    db_port="$(read_env_value "DB_PORT")"
    db_name="$(read_env_value "DB_DATABASE")"
    db_user="$(read_env_value "DB_USERNAME")"
    db_pass="$(read_env_value "DB_PASSWORD")"
    if [ -n "${db_host}" ] && [ -n "${db_name}" ] && [ -n "${db_user}" ]; then
        echo "==> 迁移前自动备份表结构 (${db_user}@${db_host}:${db_port:-5432}/${db_name}) -> $(basename "${bk_file}")"
        if PGPASSWORD="${db_pass}" pg_dump --schema-only -h "${db_host}" -p "${db_port:-5432}" -U "${db_user}" -d "${db_name}" | gzip -c > "${bk_file}"; then
            ls -lh "${bk_file}"
        else
            echo "WARN: pg_dump 备份失败，将继续执行迁移（如需跳过可加 SKIP_DB_BACKUP=1）" >&2
            rm -f "${bk_file}"
        fi
    else
        echo "==> 未检测到完整 pg_dump 连接信息，跳过自动 schema 备份"
    fi
}

verify_db_at_head() {
    local tag="$1"
    echo "==> 核验生产库 Alembic 版本是否已对齐镜像 ${tag} 的 head"
    local curr_rev head_rev
    curr_rev="$(run_compose_with_tag "${tag}" run --rm --no-deps api alembic current 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    head_rev="$(run_compose_with_tag "${tag}" run --rm --no-deps api alembic heads 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    echo "    alembic current: ${curr_rev:-<空>}"
    echo "    alembic heads  : ${head_rev:-<空>}"
    if [ -z "${curr_rev}" ] || [ -z "${head_rev}" ] || [ "${curr_rev}" != "${head_rev}" ]; then
        echo "ERROR: 数据库迁移校验未通过！current(${curr_rev:-空}) != head(${head_rev:-空})，已阻断后续发布。" >&2
        echo "请先执行数据库升级后再发布应用：" >&2
        echo "  bash scripts/deploy_prod.sh --db-preview ${tag}" >&2
        echo "  bash scripts/deploy_prod.sh --db-only ${tag}" >&2
        exit 1
    fi
    echo "    ✓ 数据库版本校验通过 (current == head == ${head_rev})"
}

mkdir -p "${BACKUP_DIR}" "${DEPLOY_DIR}/dist-images"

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

MODE="all"
TARGET_TAG=""
case "${1:-}" in
    --db-preview)
        MODE="db-preview"
        TARGET_TAG="${2:-${CURRENT_TAG}}"
        ;;
    --db-only)
        MODE="db-only"
        TARGET_TAG="${2:-${CURRENT_TAG}}"
        ;;
    --app-only)
        MODE="app-only"
        TARGET_TAG="${2:-${CURRENT_TAG}}"
        ;;
    --all)
        MODE="all"
        TARGET_TAG="${2:-${CURRENT_TAG}}"
        ;;
    --rollback)
        MODE="rollback"
        if [ ! -f "${LAST_TAG_FILE}" ]; then
            echo "ERROR: 未找到上一版本记录 (${LAST_TAG_FILE})，无法自动回滚" >&2
            exit 1
        fi
        TARGET_TAG="$(cat "${LAST_TAG_FILE}")"
        ;;
    -h|--help)
        sed -n '2,20p' "$0"
        exit 0
        ;;
    "")
        MODE="all"
        TARGET_TAG="${CURRENT_TAG}"
        ;;
    *)
        MODE="all"
        TARGET_TAG="$1"
        ;;
esac

cd "${DEPLOY_DIR}"

echo "============================================================"
echo "[PROD] 铁人平台生产发布 (mode=${MODE})"
echo "  CURRENT_TAG : ${CURRENT_TAG}"
echo "  TARGET_TAG  : ${TARGET_TAG}"
echo "============================================================"

# ---------- 模式 1：仅预览数据库待执行 DDL（不改库、不改 .env、不重启容器） ----------
if [ "${MODE}" = "db-preview" ]; then
    load_images_if_needed "${TARGET_TAG}"
    echo "==> 查询生产库当前 Alembic 版本"
    CURR_REV="$(run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic current 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    HEAD_REV="$(run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic heads 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    echo "    当前生产库 revision: ${CURR_REV:-<空库/未初始化>}"
    echo "    目标镜像 ${TARGET_TAG} head: ${HEAD_REV:-<未知>}"
    if [ -n "${CURR_REV}" ] && [ -n "${HEAD_REV}" ] && [ "${CURR_REV}" = "${HEAD_REV}" ]; then
        echo "    ✓ 生产库已对齐最新 head (${HEAD_REV})，无需执行 --db-only，可直接执行 --app-only ${TARGET_TAG}！"
    elif [ -n "${CURR_REV}" ]; then
        echo "==> ⚠️ 检测到增量迁移，待执行 DDL SQL 预览 (${CURR_REV} -> ${HEAD_REV:-head}，仅打印不执行)："
        run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic upgrade "${CURR_REV}:head" --sql
        echo ""
        echo "==> 下一步请先执行 --db-only 再执行 --app-only："
        echo "  bash scripts/deploy_prod.sh --db-only ${TARGET_TAG}"
        echo "  bash scripts/deploy_prod.sh --app-only ${TARGET_TAG}"
    fi
    echo "✅ [PROD][DB-PREVIEW] 预览完成（未修改数据库，未重启任何业务容器）。"
    exit 0
fi

# ---------- 模式 2：仅执行数据库表结构升级（不改 .env、绝不重启业务容器） ----------
if [ "${MODE}" = "db-only" ]; then
    load_images_if_needed "${TARGET_TAG}"
    backup_db_schema "${TARGET_TAG}"
    echo "==> 执行 Alembic 增量迁移 (alembic upgrade head，使用镜像 ${TARGET_TAG})"
    run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic upgrade head
    verify_db_at_head "${TARGET_TAG}"
    echo "$(date -Iseconds) | mode=db-only | from=${CURRENT_TAG} | to=${TARGET_TAG} | status=OK" >> "${HISTORY_LOG}"
    echo "✅ [PROD][DB-ONLY] 数据库迁移完成！业务容器与 .env IMAGE_TAG 均保持不变。"
    echo "下一步可独立发布应用镜像："
    echo "  bash scripts/deploy_prod.sh --app-only ${TARGET_TAG}"
    exit 0
fi

# ---------- 模式 3/4/5：app-only / all / rollback ----------
if [ "${MODE}" != "rollback" ]; then
    load_images_if_needed "${TARGET_TAG}"
fi

if [ "${MODE}" = "all" ]; then
    echo "==> [智能对齐] 检查生产库 Alembic 版本是否落后于新镜像 ${TARGET_TAG}"
    PRE_CURR="$(run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic current 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    PRE_HEAD="$(run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic heads 2>/dev/null | grep -oE '[0-9a-f]{12}' | head -n 1 || true)"
    echo "    生产库当前版本 : ${PRE_CURR:-<未初始化>}"
    echo "    镜像要求 head  : ${PRE_HEAD:-<未知>}"
    if [ -n "${PRE_CURR}" ] && [ -n "${PRE_HEAD}" ] && [ "${PRE_CURR}" = "${PRE_HEAD}" ]; then
        echo "    ✓ 数据库已是最新 (${PRE_HEAD})，自动跳过 DDL 迁移（零改库风险）"
    else
        backup_db_schema "${TARGET_TAG}"
        echo "==> 检测到库版本落后，自动执行 Alembic 增量迁移 (alembic upgrade head)"
        run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic upgrade head
        verify_db_at_head "${TARGET_TAG}"
    fi
elif [ "${MODE}" = "app-only" ]; then
    echo "==> [APP-ONLY] 跳过改库操作，但执行强制只读版本门禁（防止新版代码连旧库线上 500）"
    if [ "${ALLOW_DB_MISMATCH:-0}" = "1" ]; then
        echo "WARN: 已显式设置 ALLOW_DB_MISMATCH=1，跳过 DB 版本门禁检查" >&2
    else
        verify_db_at_head "${TARGET_TAG}"
    fi
elif [ "${MODE}" = "rollback" ]; then
    echo "==> [ROLLBACK] 跳过数据库迁移（保留当前数据库表结构，避免数据丢失）"
fi

if [ "${TARGET_TAG}" != "${CURRENT_TAG}" ]; then
    if [ "${MODE}" != "rollback" ]; then
        echo "${CURRENT_TAG}" > "${LAST_TAG_FILE}"
    fi
    set_env_image_tag "${TARGET_TAG}"
    echo "    已更新 .env IMAGE_TAG=${TARGET_TAG}（旧版本 ${CURRENT_TAG} 已记入 .last_image_tag）"
fi

echo "==> 启动/滚动更新业务容器 (api, web, sync-worker)"
run_docker compose up -d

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
    echo "ERROR: 健康检查超时 (${HEALTH_TIMEOUT_SECONDS}s)，请检查日志：docker compose logs --tail=80 api" >&2
    run_docker compose ps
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
if [ "${MODE}" != "rollback" ] && [ "${ALLOW_DB_MISMATCH:-0}" != "1" ]; then
    case "${HEALTH_BODY}" in
        *'"db_schema_synced":true'*)
            echo "    ✓ 健康检查确认数据库与代码迁移版本完全一致 (db_schema_synced=true)"
            ;;
        *'"db_schema_synced":false'*)
            echo "ERROR: 健康检查检测到数据库版本落后于新镜像 (db_schema_synced=false)！请立即执行 alembic upgrade head！" >&2
            exit 1
            ;;
    esac
fi

echo "$(date -Iseconds) | mode=${MODE} | from=${CURRENT_TAG} | to=${TARGET_TAG} | status=OK" >> "${HISTORY_LOG}"
echo ""
echo "✅ [PROD] 发布成功！mode=${MODE}，当前运行版本: ${TARGET_TAG}"
run_docker compose ps
