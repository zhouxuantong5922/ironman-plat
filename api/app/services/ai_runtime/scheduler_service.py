"""数字员工后台错峰调度器（纯 Python CST 5 段 Cron + 15 分钟回溯补漏 + 防重锁 + 连续失败熔断）。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.digital_employees import DigitalEmployeeRunRequest
from app.services.ai_runtime.plan_service import (
    _parse_dict,
    get_runtime_switches,
)

logger = logging.getLogger("ironman.ai.scheduler")

CST_OFFSET = timedelta(hours=8)
DEFAULT_LOOKBACK_MINUTES = 15
FAILURE_CIRCUIT_THRESHOLD = 3


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _parse_cron_field(
    raw: str,
    *,
    min_val: int,
    max_val: int,
    is_dow: bool = False,
) -> set[int]:
    """解析单个 Cron 字段，支持 *、单值、逗号列表、范围 a-b、步长 */n 与 a-b/n。

    星期字段采用 ISO 1..7（1=周一 .. 7=周日），同时兼容标准 Cron 0=周日。
    """
    expr = raw.strip()
    if not expr:
        raise ValueError("Cron 字段不能为空")

    values: set[int] = set()
    for part in expr.split(","):
        token = part.strip()
        if not token:
            raise ValueError(f"非法 Cron 片段：{raw}")

        step = 1
        if "/" in token:
            base_part, step_part = token.split("/", 1)
            if not step_part.isdigit() or int(step_part) <= 0:
                raise ValueError(f"非法步长：{token}")
            step = int(step_part)
        else:
            base_part = token

        if base_part == "*":
            lo, hi = (0 if is_dow else min_val), max_val
        elif "-" in base_part:
            lo_s, hi_s = base_part.split("-", 1)
            if not (lo_s.isdigit() and hi_s.isdigit()):
                raise ValueError(f"非法范围：{token}")
            lo, hi = int(lo_s), int(hi_s)
        else:
            if not base_part.isdigit():
                raise ValueError(f"非法数值：{token}")
            lo = hi = int(base_part)

        allowed_min = 0 if is_dow else min_val
        if lo < allowed_min or hi > max_val or lo > hi:
            raise ValueError(f"取值越界：{token}（允许 {allowed_min}..{max_val}）")

        for val in range(lo, hi + 1, step):
            if is_dow:
                values.add(7 if val == 0 else val)
            else:
                values.add(val)

    return values


def parse_cron_expression(expr: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    parts = [p for p in (expr or "").strip().split() if p]
    if len(parts) != 5:
        raise ValueError("Cron 表达式必须为标准 5 段（分 时 日 月 周），如 '30 8 * * 1-5'")
    minutes = _parse_cron_field(parts[0], min_val=0, max_val=59)
    hours = _parse_cron_field(parts[1], min_val=0, max_val=23)
    days = _parse_cron_field(parts[2], min_val=1, max_val=31)
    months = _parse_cron_field(parts[3], min_val=1, max_val=12)
    dows = _parse_cron_field(parts[4], min_val=1, max_val=7, is_dow=True)
    return minutes, hours, days, months, dows


def validate_cron_expression(expr: str) -> None:
    try:
        parse_cron_expression(expr)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cron 表达式格式无效：{exc}",
        ) from exc


def cron_matches_cst(
    expr: str,
    dt_cst: datetime,
    *,
    skip_weekends: bool = True,
) -> bool:
    """判断指定 CST 时间（按分钟）是否命中 5 段 Cron 表达式。"""
    if skip_weekends and dt_cst.isoweekday() >= 6:
        return False
    minutes, hours, days, months, dows = parse_cron_expression(expr)
    return (
        dt_cst.minute in minutes
        and dt_cst.hour in hours
        and dt_cst.day in days
        and dt_cst.month in months
        and dt_cst.isoweekday() in dows
    )


def find_latest_due_trigger_utc(
    expr: str | None,
    now_utc: datetime,
    *,
    skip_weekends: bool = True,
    lookback_minutes: int = DEFAULT_LOOKBACK_MINUTES,
) -> datetime | None:
    """在最近 lookback_minutes 分钟回溯窗口内查找最近一次应触发的 CST 分钟点，并转换为 naive UTC。

    避免因 run_worker_once() 耗时超过 1 分钟错过整点分钟导致整天漏跑。
    """
    if not expr or not expr.strip():
        return None
    try:
        parse_cron_expression(expr)
    except ValueError:
        return None

    now_naive = now_utc.replace(tzinfo=None) if now_utc.tzinfo else now_utc
    base_cst = (now_naive + CST_OFFSET).replace(second=0, microsecond=0)
    window = max(1, min(60, int(lookback_minutes)))
    for offset in range(window):
        cand_cst = base_cst - timedelta(minutes=offset)
        if cron_matches_cst(expr, cand_cst, skip_weekends=skip_weekends):
            return cand_cst - CST_OFFSET
    return None


def _build_scheduler_actor(service_user_id: str | None) -> dict[str, Any]:
    return {
        "id": service_user_id or "system-ai-scheduler",
        "name": "数字员工后台调度器",
        "username": "system-ai-scheduler",
        "roles": ["admin"],
        "is_admin": True,
        "dept_name": "数字化部",
        "auth_mode": "scheduler",
    }


async def run_due_employee_plans(
    db: AsyncSession,
    now_utc: datetime | None = None,
    *,
    lookback_minutes: int = DEFAULT_LOOKBACK_MINUTES,
) -> dict[str, Any]:
    """扫描并执行到期的数字员工定时计划（受总开关、15 分钟回溯补漏、防重锁与 3 次连续失败熔断保护）。"""
    from app.services.ai_runtime.agent_runner import run_digital_employee

    switches = await get_runtime_switches(db)
    if not switches.ai_scheduler_enabled:
        return {
            "skipped": True,
            "reason": "skipped_disabled",
            "triggered": [],
            "failed": [],
            "skipped_plans": [],
        }

    now = (now_utc or _utc_now_naive()).replace(tzinfo=None)
    rows = (
        await db.execute(
            text(
                """
                SELECT p.*, e.service_user_id
                FROM ai_employee_plans p
                JOIN ai_digital_employees e ON e.code = p.employee_code
                WHERE p.trigger_mode = 'cron'
                  AND p.is_enabled = true
                  AND e.is_enabled = true
                ORDER BY p.schedule_cron ASC NULLS LAST, p.plan_key ASC
                """
            )
        )
    ).mappings().all()

    triggered: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    skipped_plans: list[dict[str, Any]] = []

    for row in rows:
        plan_id = str(row["id"])
        plan_key = str(row["plan_key"])
        emp_code = str(row["employee_code"])
        matched_trigger_utc = find_latest_due_trigger_utc(
            row.get("schedule_cron"),
            now,
            skip_weekends=bool(row.get("skip_weekends", True)),
            lookback_minutes=lookback_minutes,
        )
        if matched_trigger_utc is None:
            continue

        # 1) 计划水位防重：last_run_at 已覆盖该触发时间点则不重复跑
        last_run_at = row.get("last_run_at")
        if isinstance(last_run_at, datetime) and last_run_at >= matched_trigger_utc:
            skipped_plans.append({"plan_id": plan_id, "plan_key": plan_key, "reason": "already_ran_window"})
            continue

        # 2) 运行记录表防重锁：检查该触发点以来是否已产生定时运行记录（防 worker 重启或并发重叠）
        existing_run = (
            await db.execute(
                text(
                    """
                    SELECT id
                    FROM ai_agent_runs
                    WHERE plan_id = :pid
                      AND trigger_type = 'schedule'
                      AND created_at >= :trig
                    LIMIT 1
                    """
                ),
                {"pid": plan_id, "trig": matched_trigger_utc},
            )
        ).scalar_one_or_none()
        if existing_run is not None:
            skipped_plans.append({"plan_id": plan_id, "plan_key": plan_key, "reason": "dedup_existing_run"})
            continue

        plan_params = _parse_dict(row.get("params_json"))
        actor = _build_scheduler_actor(str(row["service_user_id"]) if row.get("service_user_id") else None)
        run_req = DigitalEmployeeRunRequest(
            trigger_type="schedule",
            plan_id=plan_id,
            workflow_key=str(row["workflow_key"]),
            project_code=str(plan_params.get("project_code") or "").strip() or None,
            min_overdue_days=int(plan_params.get("min_overdue_days") or 1),
            params_override=plan_params,
            force_draft=False,
        )

        try:
            run_item = await run_digital_employee(
                db,
                code=emp_code,
                body=run_req,
                current_user=actor,
            )
            await db.execute(
                text(
                    """
                    UPDATE ai_employee_plans
                    SET last_run_at = :now,
                        last_run_status = :st,
                        consecutive_failures = 0,
                        paused_reason = NULL,
                        updated_at = :now
                    WHERE id = :pid
                    """
                ),
                {"pid": plan_id, "st": run_item.status, "now": now},
            )
            await db.commit()
            triggered.append(
                {
                    "plan_id": plan_id,
                    "plan_key": plan_key,
                    "employee_code": emp_code,
                    "run_id": run_item.id,
                    "status": run_item.status,
                    "matched_trigger_utc": matched_trigger_utc.isoformat(),
                }
            )
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            err_msg = str(getattr(exc, "detail", None) or exc)[:300]
            next_failures = int(row.get("consecutive_failures") or 0) + 1
            should_pause = next_failures >= FAILURE_CIRCUIT_THRESHOLD
            paused_reason = (
                f"连续失败 {next_failures} 次自动熔断暂停（最近错误：{err_msg[:180]}）"
                if should_pause
                else None
            )
            await db.execute(
                text(
                    """
                    UPDATE ai_employee_plans
                    SET last_run_at = :now,
                        last_run_status = 'failed',
                        consecutive_failures = :cf,
                        is_enabled = CASE WHEN :pause THEN false ELSE is_enabled END,
                        paused_reason = CASE WHEN :pause THEN :reason ELSE paused_reason END,
                        updated_at = :now
                    WHERE id = :pid
                    """
                ),
                {
                    "pid": plan_id,
                    "cf": next_failures,
                    "pause": should_pause,
                    "reason": paused_reason,
                    "now": now,
                },
            )
            await db.commit()
            logger.warning(
                "数字员工定时计划执行失败 plan=%s emp=%s failures=%d paused=%s err=%s",
                plan_key,
                emp_code,
                next_failures,
                should_pause,
                err_msg,
            )
            failed.append(
                {
                    "plan_id": plan_id,
                    "plan_key": plan_key,
                    "employee_code": emp_code,
                    "consecutive_failures": next_failures,
                    "paused": should_pause,
                    "error": err_msg,
                }
            )

    return {
        "skipped": False,
        "checked_at": now.isoformat(),
        "triggered": triggered,
        "failed": failed,
        "skipped_plans": skipped_plans,
    }
