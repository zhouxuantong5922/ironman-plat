#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)

IMAGE_REGISTRY="${IMAGE_REGISTRY:-ironman}"
if [ -z "${IMAGE_TAG:-}" ]; then
    if command -v git >/dev/null 2>&1 && git -C "${REPO_ROOT}" rev-parse --short HEAD >/dev/null 2>&1; then
        IMAGE_TAG=$(git -C "${REPO_ROOT}" rev-parse --short HEAD)
    else
        IMAGE_TAG="latest"
    fi
fi
PUSH_IMAGES="${PUSH_IMAGES:-0}"
EXPORT_TAR="${EXPORT_TAR:-0}"

API_IMAGE="${IMAGE_REGISTRY}/ironman-api:${IMAGE_TAG}"
WEB_IMAGE="${IMAGE_REGISTRY}/ironman-web:${IMAGE_TAG}"

echo "==> [build_images] Building production images"
echo "    REPO_ROOT      : ${REPO_ROOT}"
echo "    API_IMAGE      : ${API_IMAGE}"
echo "    WEB_IMAGE      : ${WEB_IMAGE}"
echo "    PUSH_IMAGES    : ${PUSH_IMAGES}"
echo "    EXPORT_TAR     : ${EXPORT_TAR}"

sudo docker build -t "${API_IMAGE}" "${REPO_ROOT}/api"
sudo docker build -t "${WEB_IMAGE}" "${REPO_ROOT}/web"

if [ "${PUSH_IMAGES}" = "1" ]; then
    echo "==> [build_images] Pushing images to registry ${IMAGE_REGISTRY}"
    docker push "${API_IMAGE}"
    docker push "${WEB_IMAGE}"
fi

if [ "${EXPORT_TAR}" = "1" ]; then
    OUT_DIR="${REPO_ROOT}/dist-images"
    OUT_FILE="${OUT_DIR}/ironman-images-${IMAGE_TAG}.tar.gz"
    mkdir -p "${OUT_DIR}"
    echo "==> [build_images] Exporting offline archive to ${OUT_FILE}"
    sudo docker save "${API_IMAGE}" "${WEB_IMAGE}" | gzip -c > "${OUT_FILE}"
    ls -lh "${OUT_FILE}"
fi

echo "==> [build_images] Done."
