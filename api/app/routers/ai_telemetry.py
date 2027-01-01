"""远端算力观测与扩容决策路由（节点心跳上报 + 7 日聚合观测汇总）。"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import settings
from app.db.database import get_main_db
from app.schemas.ai_telemetry import (
    ComputeNodeHeartbeatRequest,
    ComputeNodeHeartbeatResponse,
    TelemetrySummaryResponse,
)
from app.services.ai_runtime.telemetry_service import (
    get_telemetry_summary,
    record_compute_node_heartbeat,
)

router = APIRouter(prefix="/api/ai-runtime/telemetry", tags=["ai-telemetry"])


@router.post(
    "/nodes/heartbeat",
    response_model=ComputeNodeHeartbeatResponse,
    summary="远端算力节点心跳上报（校验 X-Telemetry-Secret）",
)
async def post_node_heartbeat(
    body: ComputeNodeHeartbeatRequest,
    request: Request,
    x_telemetry_secret: str | None = Header(default=None, alias="X-Telemetry-Secret"),
    db: AsyncSession = Depends(get_main_db),
) -> ComputeNodeHeartbeatResponse:
    expected = (settings.AI_TELEMETRY_SECRET or "").strip()
    if expected:
        provided = (x_telemetry_secret or "").strip()
        if not provided or not secrets.compare_digest(provided, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="无效的远端算力遥测密钥 (X-Telemetry-Secret)",
            )
    elif not settings.auth_dev_bypass_active:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="服务端尚未配置 AI_TELEMETRY_SECRET，已拒绝未鉴权心跳上报",
        )

    remote_ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "")
    )
    return await record_compute_node_heartbeat(db, body=body, remote_ip=remote_ip)


@router.get(
    "/summary",
    response_model=TelemetrySummaryResponse,
    summary="查询软件性能、估算月费、远端算力水位与定量扩容告警灯",
)
async def get_ai_telemetry_summary(
    days: int = Query(default=7, ge=1, le=90),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> TelemetrySummaryResponse:
    return await get_telemetry_summary(db, days=days)
