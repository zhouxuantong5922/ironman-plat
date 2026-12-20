#!/usr/bin/env bash
# ==============================================================================
# [仅在开发机 WSL 执行] 一键门禁检查 + 构建生产镜像 + 导出离线升级包
#
# 用法：
#   bash scripts/dev_release_pack.sh v1.1.0
#   SKIP_CHECKS=1 bash scripts/dev_release_pack.sh v1.1.0   # 跳过 lint/build（不推荐）
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

IMAGE_TAG="${1:-}"
if [ -z "${IMAGE_TAG}" ]; then
    echo "用法: bash scripts/dev_release_pack.sh <版本号，如 v1.1.0>" >&2
    exit 1
fi

IMAGE_REGISTRY="${IMAGE_REGISTRY:-ironman}"
SKIP_CHECKS="${SKIP_CHECKS:-0}"
PUSH_IMAGES="${PUSH_IMAGES:-0}"

if docker info >/dev/null 2>&1; then
    DOCKER="docker"
else
    DOCKER="sudo docker"
fi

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
echo "============================================================"

if [ "${SKIP_CHECKS}" != "1" ]; then
    echo "==> [1/4] 后端 ruff 代码质量门禁"
    (cd "${REPO_ROOT}/api" && uv run ruff check .)

    echo "==> [2/4] 前端 TypeScript + Vite 构建验证"
    (cd "${REPO_ROOT}/web" && pnpm build)
else
    echo "==> [1-2/4] 已按 SKIP_CHECKS=1 跳过门禁检查"
fi

echo "==> [3/4] 构建生产 Docker 镜像"
${DOCKER} build -t "${API_IMAGE}" "${REPO_ROOT}/api"
${DOCKER} build -t "${WEB_IMAGE}" "${REPO_ROOT}/web"

if [ "${PUSH_IMAGES}" = "1" ]; then
    echo "==> 推送镜像到仓库 ${IMAGE_REGISTRY}"
    ${DOCKER} push "${API_IMAGE}"
    ${DOCKER} push "${WEB_IMAGE}"
fi

echo "==> [4/4] 导出离线镜像包与 SHA256 校验文件"
mkdir -p "${OUT_DIR}"
${DOCKER} save "${API_IMAGE}" "${WEB_IMAGE}" | gzip -c > "${OUT_FILE}"
(cd "${OUT_DIR}" && sha256sum "$(basename "${OUT_FILE}")" > "$(basename "${SHA_FILE}")")

ls -lh "${OUT_FILE}" "${SHA_FILE}"

echo ""
echo "✅ [DEV] 打包完成！下一步请把镜像包传到生产服务器："
echo "  scp ${OUT_FILE} ${SHA_FILE} <运维账号>@<生产IP>:/opt/ironman-platform/dist-images/"
echo "  （若生产机尚未同步最新 deploy_prod.sh，首次请顺带传一次：）"
echo "  scp ${REPO_ROOT}/scripts/deploy_prod.sh <运维账号>@<生产IP>:/opt/ironman-platform/scripts/"
echo ""
echo "然后在生产服务器执行："
echo "  cd /opt/ironman-platform && bash scripts/deploy_prod.sh ${IMAGE_TAG}"
