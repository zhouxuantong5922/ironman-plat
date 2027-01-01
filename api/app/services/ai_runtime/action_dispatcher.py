"""数字员工审批通过后的受控钉钉工作通知派发器（严守总开关默认关闭 + 脱敏回执落库）。"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.ai_runtime.plan_service import _parse_dict, get_runtime_switches
from app.services.dingtalk_notify_service import send_dingtalk_work_card

logger = logging.getLogger("ironman.ai.dispatcher")

_SENSITIVE_SOURCE_RE = re.compile(r"[^\s'\"<>]+\.(?:dwg|dxf|sldprt|sldasm|slddrw)", re.IGNORECASE)


def _utc_now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _sanitize_text(raw: str) -> str:
    return _SENSITIVE_SOURCE_RE.sub("[受控工程源文件已脱敏]", raw or "")


async def _resolve_target_dingtalk_userids(
    db: AsyncSession,
    *,
    department: str,
    final_draft: dict[str, Any],
    delivery_policy: dict[str, Any],
    reviewer: dict[str, Any],
) -> list[str]:
    # 1) 优先取终稿中显式指定的收件人 dingtalk_userid 列表
    explicit = final_draft.get("recipient_userids") or delivery_policy.get("recipient_userids")
    if isinstance(explicit, list):
        clean = sorted({str(x).strip() for x in explicit if str(x).strip()})
        if clean:
            return clean

    # 2) 按所属部门解析在职员工的 dingtalk_userid（上限 20 人防误群发）
    dept_kw = (department or "").strip().split("·")[0]
    if dept_kw:
        try:
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT DISTINCT u.dingtalk_userid
                        FROM sys_users u
                        LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                        WHERE u.is_active = true
                          AND u.dingtalk_userid IS NOT NULL
                          AND u.dingtalk_userid <> ''
                          AND (d.name ILIKE :kw OR d.dept_path ILIKE :kw)
                        LIMIT 20
                        """
                    ),
                    {"kw": f"%{dept_kw}%"},
                )
            ).scalars().all()
            found = sorted({str(uid).strip() for uid in rows if uid and str(uid).strip()})
            if found:
                return found
        except Exception:
            logger.debug("按部门解析钉钉接收人跳过 dept=%s", dept_kw, exc_info=True)

    # 3) 兜底审批人自身的 dingtalk_userid
    direct_uid = str(reviewer.get("dingtalk_userid") or "").strip()
    if direct_uid:
        return [direct_uid]

    reviewer_id = str(reviewer.get("id") or "").strip()
    if reviewer_id:
        try:
            uid = (
                await db.execute(
                    text(
                        """
                        SELECT dingtalk_userid
                        FROM sys_users
                        WHERE id = :uid AND dingtalk_userid IS NOT NULL AND dingtalk_userid <> ''
                        """
                    ),
                    {"uid": reviewer_id},
                )
            ).scalar_one_or_none()
            if uid:
                return [str(uid).strip()]
        except Exception:
            logger.debug("查询审批人 dingtalk_userid 跳过", exc_info=True)

    return []


def _build_card_content(
    *,
    run_row: dict[str, Any],
    final_draft: dict[str, Any],
    reviewer_name: str,
) -> tuple[str, str, str]:
    emp_code = str(run_row.get("employee_code") or "")
    emp_name = str(run_row.get("employee_name") or emp_code)
    action_type = str(run_row.get("draft_action_type") or "digital_employee_draft")
    summary = _sanitize_text(str(run_row.get("output_summary") or ""))

    title = f"【{emp_code} 已审批通知】{emp_name}"[:64]
    custom_note = _sanitize_text(str(final_draft.get("dispatch_message") or final_draft.get("note") or ""))
    lines = [
        f"### {emp_code} · {emp_name}",
        f"- **审批确认人**：{reviewer_name}",
        f"- **草稿类型**：`{action_type}`",
        f"- **结论摘要**：{summary[:380]}",
    ]
    if custom_note:
        lines.append(f"- **终稿备注**：{custom_note[:240]}")

    base_url = (settings.PUBLIC_WEB_BASE_URL or "").strip().rstrip("/")
    action_url = f"{base_url}/digital-employees" if base_url else "http://localhost:5173/digital-employees"
    return title, "\n".join(lines)[:1200], action_url


async def dispatch_approved_run(
    db: AsyncSession,
    *,
    run_row: dict[str, Any],
    final_draft: dict[str, Any],
    reviewer: dict[str, Any],
) -> dict[str, Any]:
    """在审批状态原子落库之后执行受控钉钉派发，并落库 dispatch_status 与脱敏回执。"""
    run_id = str(run_row["id"])
    now = _utc_now_naive()

    # 若关联计划明确配置仅工作台内呈现，无需推送钉钉
    delivery_policy: dict[str, Any] = {}
    if run_row.get("plan_id"):
        p_row = (
            await db.execute(
                text("SELECT delivery_policy_json FROM ai_employee_plans WHERE id = :pid"),
                {"pid": str(run_row["plan_id"])},
            )
        ).mappings().first()
        if p_row:
            delivery_policy = _parse_dict(p_row.get("delivery_policy_json"))

    channel = str(delivery_policy.get("channel") or "dingtalk").strip().lower()
    if channel in ("workspace_only", "workspace_brief", "none"):
        receipt = {
            "status": "not_required",
            "channel": channel,
            "checked_at": now.isoformat(),
        }
        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET dispatch_status = 'not_required',
                    dispatch_receipt = CAST(:rcpt AS jsonb),
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"id": run_id, "rcpt": json.dumps(receipt, ensure_ascii=False), "now": now},
        )
        await db.commit()
        return receipt

    # 检查全局钉钉推送总开关（默认关闭安全态）
    switches = await get_runtime_switches(db)
    if not switches.ai_dingtalk_dispatch_enabled:
        receipt = {
            "status": "skipped_disabled",
            "reason": "全局钉钉派发总开关 ai_dingtalk_dispatch_enabled=false（生产验证后由管理员开启）",
            "checked_at": now.isoformat(),
        }
        await db.execute(
            text(
                """
                UPDATE ai_agent_runs
                SET dispatch_status = 'skipped_disabled',
                    dispatch_receipt = CAST(:rcpt AS jsonb),
                    updated_at = :now
                WHERE id = :id
                """
            ),
            {"id": run_id, "rcpt": json.dumps(receipt, ensure_ascii=False), "now": now},
        )
        await db.commit()
        return receipt

    reviewer_name = str(reviewer.get("name") or reviewer.get("username") or "审批人")
    userids = await _resolve_target_dingtalk_userids(
        db,
        department=str(run_row.get("department") or ""),
        final_draft=final_draft,
        delivery_policy=delivery_policy,
        reviewer=reviewer,
    )
    title, markdown_body, action_url = _build_card_content(
        run_row=run_row,
        final_draft=final_draft,
        reviewer_name=reviewer_name,
    )

    raw_receipt = await send_dingtalk_work_card(
        dingtalk_userids=userids,
        title=title,
        markdown_body=markdown_body,
        action_title="进入数字员工台查看",
        action_url=action_url,
    )
    card_status = str(raw_receipt.get("status") or "failed")
    if card_status in ("sent", "mock_sent"):
        dispatch_status = "dispatched"
        dispatched_at: datetime | None = now
    else:
        dispatch_status = "failed"
        dispatched_at = None

    sanitized_receipt = {
        "channel": raw_receipt.get("channel", "dingtalk_work_card"),
        "mode": raw_receipt.get("mode", "mock"),
        "card_status": card_status,
        "recipient_count": len(raw_receipt.get("recipients") or []),
        "task_id": raw_receipt.get("task_id"),
        "error": str(raw_receipt.get("error") or "")[:240] or None,
        "sent_at": raw_receipt.get("sent_at") or now.isoformat(),
    }
    await db.execute(
        text(
            """
            UPDATE ai_agent_runs
            SET dispatch_status = :ds,
                dispatched_at = :dat,
                dispatch_receipt = CAST(:rcpt AS jsonb),
                updated_at = :now
            WHERE id = :id
            """
        ),
        {
            "id": run_id,
            "ds": dispatch_status,
            "dat": dispatched_at,
            "rcpt": json.dumps(sanitized_receipt, ensure_ascii=False),
            "now": now,
        },
    )
    await db.commit()
    return sanitized_receipt
