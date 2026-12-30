"""审批方案 A：钉钉工作通知卡片推送服务（平台内一键审批 + 钉钉直达卡片提醒）。

遵循安全规范：
- DINGTALK_SYNC_MODE=mock 或未配置 DINGTALK_AGENT_ID 时，仅返回结构化 mock 通知回执，绝不发起外网请求；
- Live 模式下通过钉钉企业内部应用 asyncsend_v2 发送 ActionCard，点击卡片直达平台审批待办。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.core.security import utc_now_naive
from app.sync.dingtalk_sync import dingtalk_token_cache

logger = logging.getLogger("ironman.notify.dingtalk")

DINGTALK_WORK_NOTIFY_URL = (
    "https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2"
)


async def send_dingtalk_work_card(
    *,
    dingtalk_userids: list[str],
    title: str,
    markdown_body: str,
    action_title: str,
    action_url: str,
) -> dict[str, Any]:
    """向指定钉钉员工发送文控审批/发布工作通知卡片，返回审计回执。"""
    clean_ids = sorted({uid.strip() for uid in dingtalk_userids if uid and uid.strip()})
    now_iso = utc_now_naive().isoformat()
    mode = (settings.DINGTALK_SYNC_MODE or "mock").strip().lower()
    agent_id = (settings.DINGTALK_AGENT_ID or "").strip()

    if not clean_ids:
        return {
            "channel": "dingtalk_work_card",
            "mode": mode,
            "status": "skipped_no_recipient",
            "recipients": [],
            "title": title,
            "action_url": action_url,
            "sent_at": now_iso,
        }

    if mode != "live" or not agent_id or not settings.dingtalk_oauth_configured:
        return {
            "channel": "dingtalk_work_card",
            "mode": "mock",
            "status": "mock_sent",
            "recipients": clean_ids,
            "title": title,
            "action_url": action_url,
            "sent_at": now_iso,
        }

    try:
        async with httpx.AsyncClient(
            timeout=settings.DINGTALK_API_TIMEOUT_SECONDS,
            trust_env=False,
        ) as client:
            access_token = await dingtalk_token_cache.get_app_token(client)
            resp = await client.post(
                DINGTALK_WORK_NOTIFY_URL,
                params={"access_token": access_token},
                json={
                    "agent_id": int(agent_id) if agent_id.isdigit() else agent_id,
                    "userid_list": ",".join(clean_ids[:100]),
                    "msg": {
                        "msgtype": "action_card",
                        "action_card": {
                            "title": title[:64],
                            "markdown": markdown_body[:1200],
                            "single_title": action_title[:24],
                            "single_url": action_url,
                        },
                    },
                },
            )
            resp.raise_for_status()
            body = resp.json()
            if int(body.get("errcode") or 0) != 0:
                logger.warning("钉钉工作通知推送失败: %s", body)
                return {
                    "channel": "dingtalk_work_card",
                    "mode": "live",
                    "status": "failed",
                    "error": str(body.get("errmsg") or body)[:200],
                    "recipients": clean_ids,
                    "title": title,
                    "sent_at": now_iso,
                }
            return {
                "channel": "dingtalk_work_card",
                "mode": "live",
                "status": "sent",
                "task_id": body.get("task_id"),
                "recipients": clean_ids,
                "title": title,
                "action_url": action_url,
                "sent_at": now_iso,
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("钉钉工作通知推送异常（不影响审批流）: %s", exc)
        return {
            "channel": "dingtalk_work_card",
            "mode": "live",
            "status": "failed",
            "error": str(exc)[:200],
            "recipients": clean_ids,
            "title": title,
            "sent_at": now_iso,
        }
