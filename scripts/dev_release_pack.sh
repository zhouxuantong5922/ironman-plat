#!/usr/bin/env bash
# ==============================================================================
# [仅在开发机 WSL 执行] 静态扫描表结构台账 + 门禁检查 + 构建生产镜像 + 导出离线升级包
#
# 说明：
#   - 本脚本不会连接或修改任何数据库（[1/5] 仅静态扫描 alembic 迁移文件生成文档）。
#   - 默认强制优先使用本机已有的基础镜像（python:3.12-slim / node:24-alpine / nginx:alpine），
#     通过 DOCKER_BUILDKIT=0 跳过 Docker Hub 联网元数据检查，避免小版本更新触发慢速重拉。
#   - 仅当升级基础镜像大版本（如 Python 3.12 -> 3.13）时，才需显式传入 REFRESH_BASE_IMAGES=1。
#
# 用法（版本号建议统一使用语义化版本，如 v1.1.0、v1.2.0）：
#   bash scripts/dev_release_pack.sh v1.1.0
#   REFRESH_BASE_IMAGES=1 bash scripts/dev_release_pack.sh v2.0.0  # 大版本升级时强制拉取最新基础镜像
#   SKIP_CHECKS=1 bash scripts/dev_release_pack.sh v1.1.0          # 跳过 lint/build（不推荐）
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

IMAGE_TAG="${1:-}"
if [ -z "${IMAGE_TAG}" ]; then
    echo "用法: bash scripts/dev_release_pack.sh <版本号，统一建议如 v1.1.0>" >&2
    exit 1
fi

IMAGE_REGISTRY="${IMAGE_REGISTRY:-ironman}"
SKIP_CHECKS="${SKIP_CHECKS:-0}"
PUSH_IMAGES="${PUSH_IMAGES:-0}"
REFRESH_BASE_IMAGES="${REFRESH_BASE_IMAGES:-0}"

if docker info >/dev/null 2>&1; then
    DOCKER_PREFIX=()
else
    DOCKER_PREFIX=(sudo)
fi

run_docker() {
    "${DOCKER_PREFIX[@]}" docker "$@"
}

run_docker_build() {
    if [ "${REFRESH_BASE_IMAGES}" = "1" ]; then
        # 大版本升级模式：显式启用 BuildKit 并拉取最新基础镜像
        "${DOCKER_PREFIX[@]}" env DOCKER_BUILDKIT=1 docker build --pull "$@"
    else
        # 日常发版默认模式：经典构建器 + 显式透传 DOCKER_BUILDKIT=0（避免 sudo 清除环境变量）
        # 只要本地存在同名基础镜像，100% 离线复用且命中分层缓存，不联网查远端 digest
        "${DOCKER_PREFIX[@]}" env DOCKER_BUILDKIT=0 docker build "$@"
    fi
}

API_IMAGE="${IMAGE_REGISTRY}/ironman-api:${IMAGE_TAG}"
WEB_IMAGE="${IMAGE_REGISTRY}/ironman-web:${IMAGE_TAG}"
OUT_DIR="${REPO_ROOT}/dist-images"
OUT_FILE="${OUT_DIR}/ironman-images-${IMAGE_TAG}.tar.gz"
SHA_FILE="${OUT_FILE}.sha256"

echo "============================================================"
echo "[DEV] 铁人平台生产发版打包"
echo "  REPO_ROOT : ${REPO_ROOT}"
echo "  IMAGE_TAG : ${IMAGE_TAG}"
echo "  API_IMAGE : ${API_IMAGE}"
echo "  WEB_IMAGE : ${WEB_IMAGE}"
if [ "${REFRESH_BASE_IMAGES}" = "1" ]; then
    echo "  BASE_MODE : 强制拉取最新基础镜像 (REFRESH_BASE_IMAGES=1)"
else
    echo "  BASE_MODE : 优先使用本地基础镜像 (DOCKER_BUILDKIT=0，不联网检查更新)"
fi
echo "============================================================"

echo "==> [1/5] 静态扫描 Alembic 迁移文件，校验唯一单头并更新表结构台账 (docs/SCHEMA_CHANGELOG.md)"
python3 "${REPO_ROOT}/scripts/generate_schema_changelog.py"
ALEMBIC_HEADS_RAW="$(cd "${REPO_ROOT}/api" && uv run alembic heads | awk '{print $1}' | grep -E '^[0-9a-f]{12}$' || true)"
ALEMBIC_HEAD_COUNT="$(printf '%s\n' "${ALEMBIC_HEADS_RAW}" | sed '/^$/d' | wc -l | tr -d ' ')"
if [ "${ALEMBIC_HEAD_COUNT}" != "1" ]; then
    echo "ERROR: Alembic 迁移链存在多个或 0 个 head（count=${ALEMBIC_HEAD_COUNT}），禁止打包！请先合并迁移链。" >&2
    printf '%s\n' "${ALEMBIC_HEADS_RAW}" >&2
    exit 1
fi
ALEMBIC_HEAD_REV="$(printf '%s\n' "${ALEMBIC_HEADS_RAW}" | head -n 1)"
echo "    ✓ Alembic 单头门禁通过，本镜像要求数据库版本 head = ${ALEMBIC_HEAD_REV}"

if [ "${SKIP_CHECKS}" != "1" ]; then
    echo "==> [2/5] 后端 ruff 代码质量门禁"
    (cd "${REPO_ROOT}/api" && uv run ruff check .)

    echo "==> [3/5] 前端 TypeScript + Vite 构建验证"
    (cd "${REPO_ROOT}/web" && pnpm build)
else
    echo "==> [2-3/5] 已按 SKIP_CHECKS=1 跳过门禁检查"
fi

echo "==> [4/5] 构建生产 Docker 镜像"
run_docker_build -t "${API_IMAGE}" "${REPO_ROOT}/api"
run_docker_build -t "${WEB_IMAGE}" "${REPO_ROOT}/web"

if [ "${PUSH_IMAGES}" = "1" ]; then
    echo "==> 推送镜像到仓库 ${IMAGE_REGISTRY}"
    run_docker push "${API_IMAGE}"
    run_docker push "${WEB_IMAGE}"
fi

echo "==> [5/5] 导出离线镜像包与 SHA256 校验文件"
mkdir -p "${OUT_DIR}"
run_docker save "${API_IMAGE}" "${WEB_IMAGE}" | gzip -c > "${OUT_FILE}"
(cd "${OUT_DIR}" && sha256sum "$(basename "${OUT_FILE}")" > "$(basename "${SHA_FILE}")")

ls -lh "${OUT_FILE}" "${SHA_FILE}"

echo ""
echo "✅ [DEV] 打包完成！如 docs/SCHEMA_CHANGELOG.md 有更新，建议提交并同步 GitHub："
echo "  git add docs/SCHEMA_CHANGELOG.md && git commit -m 'docs: update schema changelog for ${IMAGE_TAG}'"
echo "  git push origin main && git tag -a ${IMAGE_TAG} -m 'Release ${IMAGE_TAG}' && git push origin ${IMAGE_TAG}"
echo ""
echo "下一步请把镜像包传到生产服务器："
echo "  scp ${OUT_FILE} ${SHA_FILE} <运维账号>@<生产IP>:/opt/ironman-plat/dist-images/"
echo "  （若生产机尚未同步最新 deploy_prod.sh，请顺带同步一次：）"
echo "  scp ${REPO_ROOT}/scripts/deploy_prod.sh <运维账号>@<生产IP>:/opt/ironman-plat/scripts/"
echo ""
echo "然后在生产服务器继续按固定【数据库与应用分离】步骤发布（镜像头版本 head=${ALEMBIC_HEAD_REV}）："
echo "  # 1. 先预览生产库当前版本与待执行 DDL（不改库、不重启容器）："
echo "  cd /opt/ironman-plat && bash scripts/deploy_prod.sh --db-preview ${IMAGE_TAG}"
echo "  # 2. 若有增量表变更，先独立执行数据库升级（不重启业务容器；若已是最新自动跳过）："
echo "  cd /opt/ironman-plat && bash scripts/deploy_prod.sh --db-only ${IMAGE_TAG}"
echo "  # 3. 独立发布应用镜像（内置版本门禁：若漏跑 --db-only 会直接拦截，绝不带病上线）："
echo "  cd /opt/ironman-plat && bash scripts/deploy_prod.sh --app-only ${IMAGE_TAG}"
