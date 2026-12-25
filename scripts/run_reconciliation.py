#!/usr/bin/env python3
"""Phase 3 自动勾稽 CLI 便捷入口（转发至 app.audit.run_reconciliation）。"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.audit.run_reconciliation import main

if __name__ == "__main__":
    raise SystemExit(main())
