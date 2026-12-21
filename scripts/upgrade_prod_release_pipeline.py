"""Install standardized Dev-pack (scripts/dev_release_pack.sh), auto schema changelog generator
(scripts/generate_schema_changelog.py), and Prod-deploy (scripts/deploy_prod.sh) release pipeline.
"""

from __future__ import annotations

import stat
from pathlib import Path

ROOT = Path.cwd()

SCHEMA_CHANGELOG_PY = r'''"""Auto-generate docs/SCHEMA_CHANGELOG.md from api/alembic/versions/*.py."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS_DIR = ROOT / "api" / "alembic" / "versions"
OUTPUT_FILE = ROOT / "docs" / "SCHEMA_CHANGELOG.md"


def _parse_migration(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    rev_m = re.search(r'revision(?::\s*str)?\s*=\s*"([^"]+)"', text)
    down_m = re.search(r'down_revision[^=]*=\s*"([^"]+)"', text)
    doc_m = re.match(r'\s*"""([^"]+)"""', text, re.S)

    # 1. SQLAlchemy op.create_table / raw SQL CREATE TABLE [IF NOT EXISTS]
    tables_op = re.findall(r'op\.create_table\(\s*"([^"]+)"', text)
    tables_sql = re.findall(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
        text,
        re.I,
    )
    created_tables = list(dict.fromkeys([*tables_op, *tables_sql]))

    # 2. op.add_column / raw SQL ALTER TABLE ... ADD COLUMN
    add_cols_op = [
        f"{tbl}.{col}"
        for tbl, col in re.findall(
            r'op\.add_column\(\s*"([^"]+)"\s*,\s*sa\.Column\(\s*"([^"]+)"',
            text,
        )
    ]
    add_cols_sql = [
        f"{tbl}.{col}"
        for tbl, col in re.findall(
            r"ALTER\s+TABLE\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
            text,
            re.I,
        )
    ]
    added_cols = list(dict.fromkeys([*add_cols_op, *add_cols_sql]))

    # 3. alter_column / drop_column / drop_table
    altered_cols = list(
        dict.fromkeys(
            f"{tbl}.{col}"
            for tbl, col in re.findall(
                r'op\.alter_column\(\s*"([^"]+)"\s*,\s*"([^"]+)"',
                text,
            )
        )
    )
    dropped_cols = list(
        dict.fromkeys(
            f"{tbl}.{col}"
            for tbl, col in re.findall(
                r'op\.drop_column\(\s*"([^"]+)"\s*,\s*"([^"]+)"',
                text,
            )
        )
    )
    dropped_tables = list(
        dict.fromkeys(re.findall(r'op\.drop_table\(\s*"([^"]+)"', text))
    )

    # Filter out downgrade() drops if upgrade() created the same table
    # (keep only genuine upgrade section drops)
    upgrade_part = text.split("def downgrade()", 1)[0]
    dropped_tables = [
        t for t in dropped_tables if f'op.drop_table("{t}"' in upgrade_part
    ]
    dropped_cols = [
        c
        for c in dropped_cols
        if f'op.drop_column("{c.split(".")[0]}", "{c.split(".")[1]}"' in upgrade_part
    ]

    summary = ""
    if doc_m:
        summary = doc_m.group(1).strip().splitlines()[0].strip()

    return {
        "file": path.name,
        "revision": rev_m.group(1) if rev_m else "unknown",
        "down_revision": down_m.group(1) if down_m else "None (Baseline)",
        "summary": summary or path.stem,
        "created_tables": created_tables,
        "added_cols": added_cols,
        "altered_cols": altered_cols,
        "dropped_cols": dropped_cols,
        "dropped_tables": dropped_tables,
    }


def main() -> None:
    files = sorted(VERSIONS_DIR.glob("*.py"))
    records = [_parse_migration(f) for f in files if f.name != "__init__.py"]
    now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    lines: list[str] = [
        "# 数据库表结构变更台账（SCHEMA_CHANGELOG）",
        "",
        f"> 本文档由 `scripts/generate_schema_changelog.py` 自动从 `api/alembic/versions/` 生成（更新时间：{now_str}）。",
        "> 每次运行 `scripts/dev_release_pack.sh` 时会自动刷新，作为发版审查与运维交接的唯一表结构演进清单。",
        "",
        "## 版本演进总览",
        "",
        "| 序号 | 版本号 (`revision`) | 上一版本 | 变更说明 | 新增表 | 新增/变更字段 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for idx, r in enumerate(records, 1):
        created = ", ".join(f"`{t}`" for t in r["created_tables"]) or "-"  # type: ignore[union-attr]
        col_items: list[str] = []
        for c in r["added_cols"]:  # type: ignore[union-attr]
            col_items.append(f"+`{c}`")
        for c in r["altered_cols"]:  # type: ignore[union-attr]
            col_items.append(f"~`{c}`")
        for c in r["dropped_cols"]:  # type: ignore[union-attr]
            col_items.append(f"-`{c}`")
        for t in r["dropped_tables"]:  # type: ignore[union-attr]
            col_items.append(f"-表`{t}`")
        cols_str = ", ".join(col_items) or "-"
        lines.append(
            f"| {idx} | `{r['revision']}` | `{r['down_revision']}` | "
            f"{r['summary']} | {created} | {cols_str} |"
        )

    lines.extend(
        [
            "",
            "## 发版前 DDL 干跑预览命令（不修改数据库）",
            "",
            "```bash",
            "# 1. 在生产机查看当前数据库所处版本",
            "docker compose run --rm --no-deps api alembic current",
            "",
            "# 2. 在开发机 api/ 目录打印从生产版本升级到最新 head 的完整 SQL（仅预览不执行）",
            "cd api && uv run alembic upgrade <生产当前revision>:head --sql",
            "```",
            "",
        ]
    )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"  [SCHEMA] 已生成 {OUTPUT_FILE.relative_to(ROOT)}（共扫描 {len(records)} 个迁移版本）")


if __name__ == "__main__":
    main()
'''

DEV_RELEASE_PACK_SH = r"""#!/usr/bin/env bash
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

echo "==> [1/5] 静态扫描 Alembic 迁移文件，更新表结构台账 (docs/SCHEMA_CHANGELOG.md，不触碰数据库)"
python3 "${REPO_ROOT}/scripts/generate_schema_changelog.py"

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
echo "  scp ${OUT_FILE} ${SHA_FILE} <运维账号>@<生产IP>:/opt/ironman-platform/dist-images/"
echo "  （若生产机尚未同步最新 deploy_prod.sh，请顺带同步一次：）"
echo "  scp ${REPO_ROOT}/scripts/deploy_prod.sh <运维账号>@<生产IP>:/opt/ironman-platform/scripts/"
echo ""
echo "然后在生产服务器按【数据库与应用分离】两步发布（推荐）："
echo "  # 1. （如有表结构变更）先预览/执行独立数据库升级（不重启业务容器）："
echo "  cd /opt/ironman-platform && bash scripts/deploy_prod.sh --db-preview ${IMAGE_TAG}"
echo "  cd /opt/ironman-platform && bash scripts/deploy_prod.sh --db-only ${IMAGE_TAG}"
echo "  # 2. 独立发布应用镜像并重启容器（绝不触碰数据库）："
echo "  cd /opt/ironman-platform && bash scripts/deploy_prod.sh --app-only ${IMAGE_TAG}"
"""

DEPLOY_PROD_SH = r"""#!/usr/bin/env bash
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

load_images_if_needed() {
    local tag="$1"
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
    local db_url_raw
    db_url_raw="$(read_env_value "DATABASE_URL")"
    local db_url_pg="${db_url_raw/postgresql+asyncpg:\/\//postgresql://}"
    if command -v pg_dump >/dev/null 2>&1 && [ -n "${db_url_pg}" ]; then
        local bk_file="${BACKUP_DIR}/pre-release-${tag}-$(date +%Y%m%d_%H%M%S).sql.gz"
        echo "==> 迁移前自动备份表结构 -> $(basename "${bk_file}")"
        if pg_dump --schema-only "${db_url_pg}" | gzip -c > "${bk_file}"; then
            ls -lh "${bk_file}"
        else
            echo "WARN: pg_dump 备份失败，请确认数据库连通性（如需跳过可加 SKIP_DB_BACKUP=1）" >&2
            rm -f "${bk_file}"
        fi
    else
        echo "==> 宿主机未安装 pg_dump，跳过自动 schema 备份（建议定期在 PG 主机留存备份）"
    fi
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
    echo "    当前生产库 revision: ${CURR_REV:-<空库/未初始化>}"
    echo "==> 目标镜像 ${TARGET_TAG} 的最新 head 版本："
    run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic heads
    if [ -n "${CURR_REV}" ]; then
        echo "==> 待执行增量 DDL SQL 预览 (${CURR_REV} -> head，仅打印不执行)："
        run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic upgrade "${CURR_REV}:head" --sql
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
    backup_db_schema "${TARGET_TAG}"
    echo "==> 执行 Alembic 增量迁移 (alembic upgrade head)"
    run_compose_with_tag "${TARGET_TAG}" run --rm --no-deps api alembic upgrade head
elif [ "${MODE}" = "app-only" ]; then
    echo "==> [APP-ONLY] 跳过数据库迁移（仅更新并重启应用容器）"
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

echo "$(date -Iseconds) | mode=${MODE} | from=${CURRENT_TAG} | to=${TARGET_TAG} | status=OK" >> "${HISTORY_LOG}"
echo ""
echo "✅ [PROD] 发布成功！mode=${MODE}，当前运行版本: ${TARGET_TAG}"
run_docker compose ps
"""

def write_exec(rel_path: str, content: str) -> None:
    p = ROOT / rel_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"  [WRITE +x] {rel_path}")


def main() -> None:
    print("安装标准化发版流水线（含自动生成 docs/SCHEMA_CHANGELOG.md）...")
    write_exec("scripts/generate_schema_changelog.py", SCHEMA_CHANGELOG_PY)
    write_exec("scripts/dev_release_pack.sh", DEV_RELEASE_PACK_SH)
    write_exec("scripts/deploy_prod.sh", DEPLOY_PROD_SH)
    print("\n✅ 安装完成！以后每次发版推荐按【开发打包 → 生产DB升级 → 生产应用发布】解耦执行：")
    print("  [开发机 WSL]  bash scripts/dev_release_pack.sh v1.1.0")
    print("  [生产机 C9 ]  bash scripts/deploy_prod.sh --db-preview v1.1.0  # 可选：先预览待执行SQL")
    print("  [生产机 C9 ]  bash scripts/deploy_prod.sh --db-only    v1.1.0  # 仅升级表结构（不重启容器）")
    print("  [生产机 C9 ]  bash scripts/deploy_prod.sh --app-only   v1.1.0  # 仅发布应用镜像（不触碰库）")


if __name__ == "__main__":
    main()