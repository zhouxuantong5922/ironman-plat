cd ~/ironman-platform/api
python3 -c 'from pathlib import Path; p = Path("tests/conftest.py"); t = p.read_text(encoding="utf-8"); p.write_text("from pathlib import Path\n" + t, encoding="utf-8") if "from pathlib import Path" not in t else None'
uv run ruff check --fix tests/conftest.py && uv run ruff check tests/conftest.py
