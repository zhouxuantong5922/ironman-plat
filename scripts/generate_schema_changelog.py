"""Auto-generate docs/SCHEMA_CHANGELOG.md from api/alembic/versions/*.py."""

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
