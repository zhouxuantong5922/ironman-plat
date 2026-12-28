"""三大经营分析宽表统一重算编排服务（毛利宽表 + 应收催收台账 + MRP 项目毛利缓存）。"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import (
    anomaly_governance_service,
    engineering_materials_service,
    gross_margin_service,
    receivables_service,
)
from app.services.mrp import margins as mrp_margins_service

logger = logging.getLogger(__name__)


async def refresh_all_wide_tables(db: AsyncSession) -> dict[str, Any]:
    """顺序重算四大经营与工程治理宽表并联动复核业财数据异常闭环进展。"""
    t0 = time.monotonic()
    gm_res = await gross_margin_service.refresh_gross_margin_wide_table(db)
    ar_res = await receivables_service.refresh_receivables_ledgers(db)
    mrp_res = await mrp_margins_service.refresh_margins_cache(db, dry_run=False)
    anom_res = await anomaly_governance_service.scan_and_sync_anomalies(db)
    mat_total = 0
    try:
        mat_res = await engineering_materials_service.refresh_material_catalog(db)
        mat_total = int(mat_res.get("total_materials") or 0)
    except Exception:
        logger.debug("跳过工程物料治理宽表刷新（表可能尚未迁移）", exc_info=True)
    elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))
    now_iso = datetime.now(UTC).isoformat()
    mat_note = f"、工程物料台账 {mat_total:,} 项" if mat_total > 0 else ""
    return {
        "ok": True,
        "gross_margin_rows": gm_res.upsertedRows,
        "receivables_rows": ar_res.upserted_rows,
        "mrp_project_rows": mrp_res.upsertedRows,
        "material_catalog_rows": mat_total,
        "duration_ms": elapsed_ms,
        "refreshed_at": now_iso,
        "message": (
            f"经营与工程宽表重算完成：订单毛利 {gm_res.upsertedRows:,} 行、"
            f"应收台账 {ar_res.upserted_rows:,} 笔（净未收 ¥{ar_res.total_unpaid_amt:,.2f}）、"
            f"MRP 项目毛利 {mrp_res.upsertedRows:,} 项{mat_note}；"
            f"待修复异常 {anom_res['active_anomalies']} 项（自动核销已修复 {anom_res['auto_resolved']} 项，耗时 {elapsed_ms / 1000:.2f}s）。"
        ),
    }
