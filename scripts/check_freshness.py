#!/usr/bin/env python3
"""全量镜像 <24h 新鲜度巡检 CLI 快捷入口。"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.audit.freshness_check import main

if __name__ == "__main__":
    raise SystemExit(main())
