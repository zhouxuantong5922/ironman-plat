"""远端算力节点遥测收集、软件性能/月费汇总与定量扩容决策灯服务。"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.ai_telemetry import (
    ComputeNodeHeartbeatRequest,
    ComputeNodeHeartbeatResponse,
    ComputeNodeStatusItem,
    ProviderTelemetryRow,
    ScalingSignalItem,
    TelemetrySummaryResponse,
)

# 节点离线判定阈值（超过 5 分钟未收到心跳标为离线）
NODE_ONLINE_WINDOW_SEC = 300


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _parse_reported_at(raw: str | None) -> datetime:
    if not raw:
        return _utc_now_naive()
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is not None:
            dt = dt.astimezone(UTC).replace(tzinfo=None)
        return dt
    except ValueError:
        return _utc_now_naive()


async def record_compute_node_heartbeat(
    db: AsyncSession,
    *,
    body: ComputeNodeHeartbeatRequest,
    remote_ip: str | None = None,
) -> ComputeNodeHeartbeatResponse:
    row_id = f"node-{uuid.uuid4().hex[:16]}"
    now = _utc_now_naive()
    reported_dt = _parse_reported_at(body.reported_at)
    host_ip = (body.host_ip or "").strip() or (remote_ip or "")

    await db.execute(
        text(
            """
            INSERT INTO ai_compute_node_metrics (
                id, node_key, node_role, host_ip, gpu_name,
                gpu_util_pct, vram_used_mb, vram_total_mb,
                ram_used_gb, ram_total_gb, cpu_load_1m,
                active_models_json, reported_at, created_at
            ) VALUES (
                :id, :node_key, :node_role, :host_ip, :gpu_name,
                :gpu_util_pct, :vram_used_mb, :vram_total_mb,
                :ram_used_gb, :ram_total_gb, :cpu_load_1m,
                CAST(:active_models AS jsonb), :reported_at, :now
            )
            """
        ),
        {
            "id": row_id,
            "node_key": body.node_key.strip(),
            "node_role": body.node_role,
            "host_ip": host_ip[:64],
            "gpu_name": body.gpu_name.strip()[:128],
            "gpu_util_pct": round(float(body.gpu_util_pct), 2),
            "vram_used_mb": int(body.vram_used_mb),
            "vram_total_mb": int(body.vram_total_mb),
            "ram_used_gb": round(float(body.ram_used_gb), 2),
            "ram_total_gb": round(float(body.ram_total_gb), 2),
            "cpu_load_1m": round(float(body.cpu_load_1m), 2),
            "active_models": json.dumps([str(m) for m in body.active_models[:30]], ensure_ascii=False),
            "reported_at": reported_dt,
            "now": now,
        },
    )
    await db.commit()
    return ComputeNodeHeartbeatResponse(
        ok=True,
        id=row_id,
        node_key=body.node_key.strip(),
        reported_at=reported_dt.isoformat(),
    )


async def get_telemetry_summary(
    db: AsyncSession,
    *,
    days: int = 7,
) -> TelemetrySummaryResponse:
    eff_days = max(1, min(90, int(days)))
    now_naive = _utc_now_naive()
    since_dt = now_naive - timedelta(days=eff_days)

    # 1. 软件侧指标汇总（sys_ai_audit_logs）
    overall = (
        await db.execute(
            text(
                """
                SELECT
                    COUNT(*) AS total_calls,
                    COUNT(*) FILTER (WHERE execution_mode IN ('live', 'dev_cloud_fallback')) AS live_calls,
                    COUNT(*) FILTER (WHERE execution_mode = 'dev_cloud_fallback') AS fallback_calls,
                    COUNT(*) FILTER (WHERE status NOT IN ('ok', 'completed', 'draft_pending_review')) AS error_calls,
                    COALESCE(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ttft_ms) FILTER (WHERE ttft_ms > 0), 0) AS p50_ttft_ms,
                    COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ttft_ms) FILTER (WHERE ttft_ms > 0), 0) AS p95_ttft_ms,
                    COALESCE(AVG(tps::double precision) FILTER (WHERE tps > 0), 0) AS avg_tps,
                    COUNT(*) FILTER (WHERE queue_wait_ms > 500) AS queued_calls,
                    COALESCE(SUM(prompt_tokens), 0) AS total_prompt_tokens,
                    COALESCE(SUM(completion_tokens), 0) AS total_completion_tokens,
                    COALESCE(SUM(estimated_cost_cny::double precision), 0) AS period_cost_cny
                FROM sys_ai_audit_logs
                WHERE created_at >= :since_dt
                """
            ),
            {"since_dt": since_dt},
        )
    ).mappings().one()

    total_calls = int(overall["total_calls"] or 0)
    live_calls = int(overall["live_calls"] or 0)
    fallback_calls = int(overall["fallback_calls"] or 0)
    error_calls = int(overall["error_calls"] or 0)
    p50_ttft_ms = round(float(overall["p50_ttft_ms"] or 0.0))
    p95_ttft_ms = round(float(overall["p95_ttft_ms"] or 0.0))
    avg_tps = round(float(overall["avg_tps"] or 0.0), 2)
    queued_calls = int(overall["queued_calls"] or 0)
    queue_rate_pct = round((queued_calls / total_calls) * 100.0, 2) if total_calls > 0 else 0.0
    total_prompt_tokens = int(overall["total_prompt_tokens"] or 0)
    total_completion_tokens = int(overall["total_completion_tokens"] or 0)
    period_cost_cny = round(float(overall["period_cost_cny"] or 0.0), 4)
    projected_monthly_cost_cny = round((period_cost_cny / eff_days) * 30.0, 2)

    # 2. 按通道明细汇总
    prov_rows = (
        await db.execute(
            text(
                """
                SELECT
                    provider_key,
                    COUNT(*) AS calls,
                    COUNT(*) FILTER (WHERE status NOT IN ('ok', 'completed', 'draft_pending_review')) AS error_calls,
                    COUNT(*) FILTER (WHERE execution_mode = 'dev_cloud_fallback') AS fallback_calls,
                    COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                    COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY ttft_ms) FILTER (WHERE ttft_ms > 0), 0) AS p95_ttft_ms,
                    COALESCE(AVG(tps::double precision) FILTER (WHERE tps > 0), 0) AS avg_tps,
                    COUNT(*) FILTER (WHERE queue_wait_ms > 500) AS queued_calls,
                    COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                    COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                    COALESCE(SUM(estimated_cost_cny::double precision), 0) AS estimated_cost_cny
                FROM sys_ai_audit_logs
                WHERE created_at >= :since_dt
                GROUP BY provider_key
                ORDER BY calls DESC
                LIMIT 30
                """
            ),
            {"since_dt": since_dt},
        )
    ).mappings().all()

    providers: list[ProviderTelemetryRow] = []
    for r in prov_rows:
        c = int(r["calls"] or 0)
        q = int(r["queued_calls"] or 0)
        providers.append(
            ProviderTelemetryRow(
                provider_key=str(r["provider_key"] or ""),
                calls=c,
                error_calls=int(r["error_calls"] or 0),
                fallback_calls=int(r["fallback_calls"] or 0),
                avg_latency_ms=round(float(r["avg_latency_ms"] or 0)),
                p95_ttft_ms=round(float(r["p95_ttft_ms"] or 0)),
                avg_tps=round(float(r["avg_tps"] or 0.0), 2),
                queue_rate_pct=round((q / c) * 100.0, 2) if c > 0 else 0.0,
                prompt_tokens=int(r["prompt_tokens"] or 0),
                completion_tokens=int(r["completion_tokens"] or 0),
                estimated_cost_cny=round(float(r["estimated_cost_cny"] or 0.0), 4),
            )
        )

    # 3. 远端独立算力节点最新水位（按 node_key 取最新一条）
    node_rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (node_key)
                    node_key, node_role, host_ip, gpu_name,
                    gpu_util_pct, vram_used_mb, vram_total_mb,
                    ram_used_gb, ram_total_gb, cpu_load_1m,
                    active_models_json, reported_at
                FROM ai_compute_node_metrics
                ORDER BY node_key ASC, reported_at DESC
                """
            )
        )
    ).mappings().all()

    nodes: list[ComputeNodeStatusItem] = []
    for nr in node_rows:
        rep_at = nr.get("reported_at")
        is_online = False
        if isinstance(rep_at, datetime):
            age_sec = (now_naive - rep_at).total_seconds()
            is_online = age_sec <= NODE_ONLINE_WINDOW_SEC
        v_used = int(nr.get("vram_used_mb") or 0)
        v_total = int(nr.get("vram_total_mb") or 0)
        v_pct = round((v_used / v_total) * 100.0, 1) if v_total > 0 else 0.0
        raw_models = nr.get("active_models_json") or []
        if isinstance(raw_models, str):
            try:
                raw_models = json.loads(raw_models)
            except ValueError:
                raw_models = []
        nodes.append(
            ComputeNodeStatusItem(
                node_key=str(nr["node_key"]),
                node_role=str(nr["node_role"]),
                host_ip=str(nr.get("host_ip") or ""),
                gpu_name=str(nr.get("gpu_name") or ""),
                gpu_util_pct=round(float(nr.get("gpu_util_pct") or 0.0), 1),
                vram_used_mb=v_used,
                vram_total_mb=v_total,
                vram_util_pct=v_pct,
                ram_used_gb=round(float(nr.get("ram_used_gb") or 0.0), 1),
                ram_total_gb=round(float(nr.get("ram_total_gb") or 0.0), 1),
                cpu_load_1m=round(float(nr.get("cpu_load_1m") or 0.0), 2),
                active_models=[str(m) for m in raw_models],
                reported_at=rep_at.isoformat() if isinstance(rep_at, datetime) else str(rep_at or ""),
                is_online=is_online,
            )
        )

    # 4. 四项定量扩容告警灯（P95 TTFT > 12s / 并发 TPS < 8 / 排队率 > 20% / 估算月费 > ¥3,000）
    ttft_triggered = p95_ttft_ms > 12_000
    tps_triggered = avg_tps > 0 and avg_tps < 8.0
    queue_triggered = queue_rate_pct > 20.0
    cost_triggered = projected_monthly_cost_cny > 3000.0

    scaling_signals: list[ScalingSignalItem] = [
        ScalingSignalItem(
            key="p95_ttft",
            label="P95 首字延迟 (TTFT)",
            current_value=f"{p95_ttft_ms / 1000:.2f}s" if p95_ttft_ms > 0 else "0.00s",
            threshold_label="> 12.0s 触发扩容",
            triggered=ttft_triggered,
            severity="critical" if ttft_triggered else "ok",
            recommendation="首字延迟偏高，建议关闭慢思考（think:false）或为算力机扩容显存/独立节点。"
            if ttft_triggered
            else "首字响应处于健康区间。",
        ),
        ScalingSignalItem(
            key="avg_tps",
            label="并发生成速率 (TPS)",
            current_value=f"{avg_tps:.1f} tok/s",
            threshold_label="< 8.0 tok/s 触发扩容",
            triggered=tps_triggered,
            severity="warning" if tps_triggered else "ok",
            recommendation="生成速率低于 8 tok/s，建议降低单卡并发闸门或更换更高带宽 GPU。"
            if tps_triggered
            else "当前生成速率正常（或暂无实时样本）。",
        ),
        ScalingSignalItem(
            key="queue_rate",
            label="并发排队等待率 (>500ms)",
            current_value=f"{queue_rate_pct:.1f}%",
            threshold_label="> 20.0% 触发扩容",
            triggered=queue_triggered,
            severity="warning" if queue_triggered else "ok",
            recommendation="并发排队率超 20%，建议新增第二台 Ollama/Strata 实例分担请求。"
            if queue_triggered
            else "并发闸门排队率正常。",
        ),
        ScalingSignalItem(
            key="monthly_cost",
            label="推算外部 API 月度费用",
            current_value=f"¥{projected_monthly_cost_cny:,.2f}/月",
            threshold_label="> ¥3,000/月 建议本地化扩容",
            triggered=cost_triggered,
            severity="warning" if cost_triggered else "ok",
            recommendation="推算外部云端月费超过 ¥3,000，已达自购内网算力卡回本阈值。"
            if cost_triggered
            else "云端费用处于可控范围。",
        ),
    ]

    return TelemetrySummaryResponse(
        days=eff_days,
        generated_at=datetime.now(UTC).isoformat(),
        total_calls=total_calls,
        live_calls=live_calls,
        fallback_calls=fallback_calls,
        error_calls=error_calls,
        p50_ttft_ms=p50_ttft_ms,
        p95_ttft_ms=p95_ttft_ms,
        avg_tps=avg_tps,
        queue_rate_pct=queue_rate_pct,
        total_prompt_tokens=total_prompt_tokens,
        total_completion_tokens=total_completion_tokens,
        period_cost_cny=period_cost_cny,
        projected_monthly_cost_cny=projected_monthly_cost_cny,
        providers=providers,
        nodes=nodes,
        scaling_signals=scaling_signals,
    )
