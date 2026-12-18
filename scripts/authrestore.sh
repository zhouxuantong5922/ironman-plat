cd ~/ironman-platform/api
python3 - << 'EOF'
from pathlib import Path

p = Path("tests/conftest.py")
text = p.read_text(encoding="utf-8")
if "DESTRUCTIVE_TEST_FILES" not in text:
    guard = '''
from urllib.parse import urlparse

DESTRUCTIVE_TEST_FILES = {"test_auth.py", "test_rbac.py", "test_mrp_audit.py"}


def _is_isolated_test_db() -> bool:
    db_name = (urlparse(settings.DATABASE_URL).path or "").lstrip("/").lower()
    return db_name.endswith("_test") or db_name.startswith("test_")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """防误删护栏：未连接独立 *_test 测试库时，自动跳过全表清库类单测，保护开发库 admin 与钉钉通讯录。"""
    if _is_isolated_test_db():
        return
    skip_marker = pytest.mark.skip(
        reason="当前 DATABASE_URL 指向非 *_test 库，已跳过全表清空类测试以保护 admin 账号与钉钉通讯录",
    )
    for item in items:
        if Path(str(item.fspath)).name in DESTRUCTIVE_TEST_FILES:
            item.add_marker(skip_marker)
'''
    p.write_text(text.rstrip() + "\n" + guard, encoding="utf-8")
    print("FIXED: tests/conftest.py 防误删护栏已生效")
else:
    print("SKIP: 护栏已存在")
EOF
uv run ruff check --fix tests/conftest.py