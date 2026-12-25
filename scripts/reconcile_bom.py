#!/usr/bin/env python3
"""红线 4 专用 CLI：BOM 锚点防膨胀一键对账清理（复用现有 reconcile_service）。

用法（在开发机 WSL ~/ironman-platform/api 执行）：
    uv run python ../scripts/reconcile_bom.py --mode preview
    uv run python ../scripts/reconcile_bom.py --mode soft
    uv run python ../scripts/reconcile_bom.py --mode purge --purge-days 7
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.db.database import MainSessionLocal  # noqa: E402
from app.services.reconcile_service import execute_reconcile, preview_reconcile  # noqa: E402


async def main_async(args: argparse.Namespace) -> int:
    async with MainSessionLocal() as db:
        if args.mode == "preview":
            res = await preview_reconcile(db, "mfg_bom", remote_verify=args.remote_verify)
        else:
            res = await execute_reconcile(
                db,
                "mfg_bom",
                mode=args.mode,
                purge_days=args.purge_days,
                remote_verify=args.remote_verify,
                operator_id="cli_reconcile_bom",
            )
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="BOM 锚点防膨胀一键对账清理 CLI")
    parser.add_argument("--mode", default="preview", choices=["preview", "soft", "purge"])
    parser.add_argument("--purge-days", type=int, default=7)
    parser.add_argument("--remote-verify", action="store_true", help="调用远端 API 核验远端已删单")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
