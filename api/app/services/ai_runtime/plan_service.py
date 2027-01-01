"""数字员工 1 对 N 独立计划 CRUD、运行总开关与 7 天审批质量聚合服务。"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.digital_employees import (
    EmployeePlanCreateRequest,
    EmployeePlanItem,
    EmployeePlanListResponse,
    EmployeePlanUpdateRequest,
    EmployeeQuality7dStats,
    RuntimeSwitchesResponse,
    RuntimeSwitchesUpdateRequest,
)

KNOWN_WORKFLOW_KEYS: frozenset[str] = frozenset(
    {
        "eng_bom_dms_patrol",
        "mkt_receivables_dunning",
        "fin_daily_brief",
        "pur_kitting_margin_alert",
        "mfg_cert_dossier_check",
        "generic_tool_loop",
    }
)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _parse_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, dict):
                return v
        except ValueError:
            pass
    return {}


def _parse_list_dicts(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        except ValueError:
            pass
    return []


def serialize_plan_row(row: Any) -> EmployeePlanItem:
    return EmployeePlanItem(
        id=str(row["id"]),
        employee_code=str(row["employee_code"]),
        plan_key=str(row["plan_key"]),
        plan_name=str(row["plan_name"]),
        workflow_key=str(row["workflow_key"]),
        trigger_mode=row.get("trigger_mode") or "cron",
        schedule_cron=str(row["schedule_cron"]) if row.get("schedule_cron") else None,
        timezone=str(row.get("timezone") or "Asia/Shanghai"),
        skip_weekends=bool(row.get("skip_weekends", True)),
        params_json=_parse_dict(row.get("params_json")),
        delivery_policy_json=_parse_dict(row.get("delivery_policy_json")),
        steps_json=_parse_list_dicts(row.get("steps_json")),
        is_enabled=bool(row.get("is_enabled", True)),
        last_run_at=_iso(row.get("last_run_at")) or None,
        last_run_status=str(row["last_run_status"]) if row.get("last_run_status") else None,
        consecutive_failures=int(row.get("consecutive_failures") or 0),
        paused_reason=str(row["paused_reason"]) if row.get("paused_reason") else None,
        created_at=_iso(row.get("created_at")),
        updated_at=_iso(row.get("updated_at")),
    )


def _normalize_plan_key(employee_code: str, raw_key: str | None) -> str:
    if raw_key and raw_key.strip():
        clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_key.strip()).strip("_").lower()
        if clean:
            return clean[:64]
    prefix = employee_code.lower().replace("-", "_")
    return f"plan_{prefix}_{uuid.uuid4().hex[:8]}"[:64]


async def _ensure_employee_exists(db: AsyncSession, code: str) -> str:
    clean_code = code.strip().upper()
    exists = (
        await db.execute(
            text("SELECT code FROM ai_digital_employees WHERE UPPER(code) = :c"),
            {"c": clean_code},
        )
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到数字员工：{code}",
        )
    return str(exists)


async def list_employee_plans(
    db: AsyncSession,
    *,
    employee_code: str | None = None,
) -> EmployeePlanListResponse:
    if employee_code and employee_code.strip():
        canonical_code = await _ensure_employee_exists(db, employee_code)
        rows = (
            await db.execute(
                text(
                    """
                    SELECT *
                    FROM ai_employee_plans
                    WHERE employee_code = :c
                    ORDER BY
                        CASE trigger_mode WHEN 'cron' THEN 0 WHEN 'event' THEN 1 ELSE 2 END,
                        schedule_cron ASC NULLS LAST,
                        created_at ASC
                    """
                ),
                {"c": canonical_code},
            )
        ).mappings().all()
    else:
        rows = (
            await db.execute(
                text(
                    """
                    SELECT *
                    FROM ai_employee_plans
                    ORDER BY employee_code ASC,
                        CASE trigger_mode WHEN 'cron' THEN 0 WHEN 'event' THEN 1 ELSE 2 END,
                        schedule_cron ASC NULLS LAST,
                        created_at ASC
                    """
                )
            )
        ).mappings().all()
    return EmployeePlanListResponse(items=[serialize_plan_row(r) for r in rows])


async def get_employee_plan_row(db: AsyncSession, plan_id: str) -> dict[str, Any]:
    row = (
        await db.execute(
            text("SELECT * FROM ai_employee_plans WHERE id = :pid"),
            {"pid": plan_id.strip()},
        )
    ).mappings().first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到数字员工计划：{plan_id}",
        )
    return dict(row)


async def create_employee_plan(
    db: AsyncSession,
    *,
    employee_code: str,
    body: EmployeePlanCreateRequest,
) -> EmployeePlanItem:
    from app.services.ai_runtime.scheduler_service import validate_cron_expression

    canonical_code = await _ensure_employee_exists(db, employee_code)
    wf_key = body.workflow_key.strip()
    if wf_key not in KNOWN_WORKFLOW_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的工作流标识 '{wf_key}'，允许值：{', '.join(sorted(KNOWN_WORKFLOW_KEYS))}",
        )

    cron_expr = (body.schedule_cron or "").strip() or None
    if body.trigger_mode == "cron":
        if not cron_expr:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="定时触发模式 (cron) 必须填写 5 段 Cron 表达式（如 30 8 * * 1-5）",
            )
        validate_cron_expression(cron_expr)
    elif cron_expr:
        validate_cron_expression(cron_expr)

    plan_key = _normalize_plan_key(canonical_code, body.plan_key)
    dup = (
        await db.execute(
            text("SELECT id FROM ai_employee_plans WHERE plan_key = :pk"),
            {"pk": plan_key},
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"计划标识 plan_key='{plan_key}' 已存在",
        )

    plan_id = f"plan-{uuid.uuid4().hex[:12]}"
    now = _utc_now_naive()
    await db.execute(
        text(
            """
            INSERT INTO ai_employee_plans (
                id, employee_code, plan_key, plan_name, workflow_key,
                trigger_mode, schedule_cron, timezone, skip_weekends,
                params_json, delivery_policy_json, is_enabled,
                created_at, updated_at
            ) VALUES (
                :id, :ec, :pk, :pn, :wf,
                :tm, :sc, :tz, :sw,
                CAST(:pj AS jsonb), CAST(:dp AS jsonb), :en,
                :now, :now
            )
            """
        ),
        {
            "id": plan_id,
            "ec": canonical_code,
            "pk": plan_key,
            "pn": body.plan_name.strip(),
            "wf": wf_key,
            "tm": body.trigger_mode,
            "sc": cron_expr,
            "tz": body.timezone.strip() or "Asia/Shanghai",
            "sw": body.skip_weekends,
            "pj": json.dumps(body.params_json or {}, ensure_ascii=False),
            "dp": json.dumps(body.delivery_policy_json or {}, ensure_ascii=False),
            "en": body.is_enabled,
            "now": now,
        },
    )
    await db.commit()
    return serialize_plan_row(await get_employee_plan_row(db, plan_id))


async def update_employee_plan(
    db: AsyncSession,
    *,
    plan_id: str,
    body: EmployeePlanUpdateRequest,
) -> EmployeePlanItem:
    from app.services.ai_runtime.scheduler_service import validate_cron_expression

    existing = await get_employee_plan_row(db, plan_id)
    payload = body.model_dump(exclude_unset=True)

    target_mode = payload.get("trigger_mode", existing["trigger_mode"])
    target_cron = payload["schedule_cron"] if "schedule_cron" in payload else existing["schedule_cron"]
    clean_cron = (target_cron or "").strip() or None

    if "workflow_key" in payload and payload["workflow_key"] is not None:
        wf = str(payload["workflow_key"]).strip()
        if wf not in KNOWN_WORKFLOW_KEYS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的工作流标识 '{wf}'",
            )
        payload["workflow_key"] = wf

    if target_mode == "cron":
        if not clean_cron:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="定时触发模式 (cron) 必须填写有效的 5 段 Cron 表达式",
            )
        validate_cron_expression(clean_cron)
    elif clean_cron:
        validate_cron_expression(clean_cron)

    if "schedule_cron" in payload:
        payload["schedule_cron"] = clean_cron

    sets = ["updated_at = :now"]
    params: dict[str, Any] = {"pid": existing["id"], "now": _utc_now_naive()}
    for col in ("plan_name", "workflow_key", "trigger_mode", "schedule_cron", "timezone", "skip_weekends", "is_enabled"):
        if col in payload:
            sets.append(f"{col} = :{col}")
            params[col] = payload[col]
    for jcol in ("params_json", "delivery_policy_json"):
        if jcol in payload and payload[jcol] is not None:
            sets.append(f"{jcol} = CAST(:{jcol} AS jsonb)")
            params[jcol] = json.dumps(payload[jcol], ensure_ascii=False)

    # 人工显式重新启用已熔断计划时同步清除熔断原因
    if payload.get("is_enabled") is True and existing.get("paused_reason"):
        sets.append("consecutive_failures = 0")
        sets.append("paused_reason = NULL")

    await db.execute(
        text(f"UPDATE ai_employee_plans SET {', '.join(sets)} WHERE id = :pid"),
        params,
    )
    await db.commit()
    return serialize_plan_row(await get_employee_plan_row(db, existing["id"]))


async def delete_employee_plan(db: AsyncSession, *, plan_id: str) -> dict[str, Any]:
    existing = await get_employee_plan_row(db, plan_id)
    await db.execute(text("DELETE FROM ai_employee_plans WHERE id = :pid"), {"pid": existing["id"]})
    await db.commit()
    return {"deleted": True, "plan_id": existing["id"], "plan_key": existing["plan_key"]}


async def reset_plan_pause(db: AsyncSession, *, plan_id: str) -> EmployeePlanItem:
    existing = await get_employee_plan_row(db, plan_id)
    await db.execute(
        text(
            """
            UPDATE ai_employee_plans
            SET is_enabled = true,
                consecutive_failures = 0,
                paused_reason = NULL,
                updated_at = :now
            WHERE id = :pid
            """
        ),
        {"pid": existing["id"], "now": _utc_now_naive()},
    )
    await db.commit()
    return serialize_plan_row(await get_employee_plan_row(db, existing["id"]))


async def get_runtime_switches(db: AsyncSession) -> RuntimeSwitchesResponse:
    try:
        row = (
            await db.execute(
                text(
                    """
                    SELECT ai_scheduler_enabled, ai_dingtalk_dispatch_enabled,
                           updated_by, updated_at
                    FROM ai_routing_policies
                    WHERE policy_key = 'default'
                    LIMIT 1
                    """
                )
            )
        ).mappings().first()
    except Exception:  # noqa: BLE001
        row = None

    if row is None:
        return RuntimeSwitchesResponse(
            ai_scheduler_enabled=False,
            ai_dingtalk_dispatch_enabled=False,
            updated_by="system_default",
            updated_at="",
        )
    return RuntimeSwitchesResponse(
        ai_scheduler_enabled=bool(row.get("ai_scheduler_enabled", False)),
        ai_dingtalk_dispatch_enabled=bool(row.get("ai_dingtalk_dispatch_enabled", False)),
        updated_by=str(row.get("updated_by") or "system"),
        updated_at=_iso(row.get("updated_at")),
    )


async def update_runtime_switches(
    db: AsyncSession,
    *,
    body: RuntimeSwitchesUpdateRequest,
    updated_by: str,
) -> RuntimeSwitchesResponse:
    """使用 PostgreSQL UPSERT 安全读写全局总开关，防止空行异常。"""
    current = await get_runtime_switches(db)
    next_sched = (
        body.ai_scheduler_enabled
        if body.ai_scheduler_enabled is not None
        else current.ai_scheduler_enabled
    )
    next_dt = (
        body.ai_dingtalk_dispatch_enabled
        if body.ai_dingtalk_dispatch_enabled is not None
        else current.ai_dingtalk_dispatch_enabled
    )
    now = _utc_now_naive()
    actor = (updated_by or "admin").strip()[:80]
    await db.execute(
        text(
            """
            INSERT INTO ai_routing_policies (
                policy_key, red_zone_offline_policy,
                ai_scheduler_enabled, ai_dingtalk_dispatch_enabled,
                updated_by, updated_at
            ) VALUES (
                'default', 'strict_block', :sched, :dt, :ub, :now
            )
            ON CONFLICT (policy_key) DO UPDATE SET
                ai_scheduler_enabled = EXCLUDED.ai_scheduler_enabled,
                ai_dingtalk_dispatch_enabled = EXCLUDED.ai_dingtalk_dispatch_enabled,
                updated_by = EXCLUDED.updated_by,
                updated_at = EXCLUDED.updated_at
            """
        ),
        {
            "sched": next_sched,
            "dt": next_dt,
            "ub": actor,
            "now": now,
        },
    )
    await db.commit()
    return await get_runtime_switches(db)


async def compute_employee_quality_7d(db: AsyncSession) -> dict[str, EmployeeQuality7dStats]:
    """按近 7 天已审批草稿统计各数字员工采纳率、修改后批准率、驳回率与高频驳回标签。"""
    since = _utc_now_naive() - timedelta(days=7)
    rows = (
        await db.execute(
            text(
                """
                SELECT
                    employee_code,
                    COUNT(*) FILTER (WHERE status = 'approved') AS approved_cnt,
                    COUNT(*) FILTER (WHERE status = 'approved_with_edit') AS edited_cnt,
                    COUNT(*) FILTER (WHERE status = 'rejected') AS rejected_cnt
                FROM ai_agent_runs
                WHERE created_at >= :since
                  AND status IN ('approved', 'approved_with_edit', 'rejected')
                GROUP BY employee_code
                """
            ),
            {"since": since},
        )
    ).mappings().all()

    tag_rows = (
        await db.execute(
            text(
                """
                SELECT employee_code, review_feedback_tag, COUNT(*) AS cnt
                FROM ai_agent_runs
                WHERE created_at >= :since
                  AND status = 'rejected'
                  AND review_feedback_tag IS NOT NULL
                  AND review_feedback_tag <> ''
                GROUP BY employee_code, review_feedback_tag
                ORDER BY employee_code ASC, cnt DESC, review_feedback_tag ASC
                """
            ),
            {"since": since},
        )
    ).mappings().all()

    tags_map: dict[str, list[str]] = {}
    for tr in tag_rows:
        ec = str(tr["employee_code"])
        bucket = tags_map.setdefault(ec, [])
        if len(bucket) < 3:
            bucket.append(str(tr["review_feedback_tag"]))

    result: dict[str, EmployeeQuality7dStats] = {}
    for r in rows:
        ec = str(r["employee_code"])
        app_c = int(r["approved_cnt"] or 0)
        edt_c = int(r["edited_cnt"] or 0)
        rej_c = int(r["rejected_cnt"] or 0)
        total = app_c + edt_c + rej_c
        result[ec] = EmployeeQuality7dStats(
            total_reviewed=total,
            approved_count=app_c,
            edited_count=edt_c,
            rejected_count=rej_c,
            approved_rate=round((app_c / total) * 100.0, 1) if total > 0 else 0.0,
            edited_rate=round((edt_c / total) * 100.0, 1) if total > 0 else 0.0,
            rejected_rate=round((rej_c / total) * 100.0, 1) if total > 0 else 0.0,
            top_reject_tags=tags_map.get(ec, []),
        )
    return result
