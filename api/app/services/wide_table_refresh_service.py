"""三大经营分析宽表统一重算编排服务（毛利宽表 + 应收催收台账 + MRP 项目毛利缓存）。"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import (
    anomaly_governance_service,
    gross_margin_service,
    receivables_service,
)
from app.services.mrp import margins as mrp_margins_service


async def refresh_all_wide_tables(db: AsyncSession) -> dict[str, Any]:
    """顺序重算三大经营宽表并联动复核业财数据异常闭环进展，供手动按钮、生产导数后与夜间 Worker 调用。"""
    t0 = time.monotonic()
    gm_res = await gross_margin_service.refresh_gross_margin_wide_table(db)
    ar_res = await receivables_service.refresh_receivables_ledgers(db)
    mrp_res = await mrp_margins_service.refresh_margins_cache(db, dry_run=False)
    anom_res = await anomaly_governance_service.scan_and_sync_anomalies(db)
    elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
    now_iso = datetime.now(UTC).isoformat()
    return {
        "ok": True,
        "gross_margin_rows": gm_res.upsertedRows,
        "receivables_rows": ar_res.upserted_rows,
        "mrp_project_rows": mrp_res.upsertedRows,
        "duration_ms": elapsed_ms,
        "refreshed_at": now_iso,
        "message": (
            f"三大经营宽表与异常复核完成：订单毛利 {gm_res.upsertedRows:,} 行、"
            f"应收台账 {ar_res.upserted_rows:,} 笔（净未收 ¥{ar_res.total_unpaid_amt:,.2f}）、"
            f"MRP 项目毛利 {mrp_res.upsertedRows:,} 项；"
            f"待修复异常 {anom_res['active_anomalies']} 项（自动核销已修复 {anom_res['auto_resolved']} 项，耗时 {elapsed_ms / 1000:.2f}s）。"
        ),
    }
