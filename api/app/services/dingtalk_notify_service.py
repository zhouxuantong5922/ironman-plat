"""审批方案 A：钉钉个人工作通知卡片推送服务（asyncsend_v2，通知精准到人）。

遵循安全与限流规范：
- DINGTALK_SYNC_MODE=mock 或未配置 DINGTALK_AGENT_ID 时，仅返回结构化 mock 通知回执，绝不发起外网请求；
- Live 模式下通过全局 `dingtalk_rate_limiter`（默认最大并发 5 + QPS 5 + 429/88 退避重试）调用
  `topapi/message/corpconversation/asyncsend_v2` 发送个人 ActionCard；
- 内置每日发送预算软保护 `DINGTALK_NOTIFY_DAILY_CAP`（默认 300 条/天），防刷爆月度 1 万付费 API 额度，
  且通知异常绝不阻断平台主审批流；
- 若 token 失效（errcode 40001/40014/42001），自动清空缓存并刷新重试 1 次。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.core.security import utc_now_naive
from app.integrations.dingtalk_rate_limiter import dingtalk_rate_limiter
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
    """向指定钉钉员工发送个人工作通知卡片（asyncsend_v2），受全局并发/QPS 与日预算保护。"""
    clean_ids = sorted({uid.strip() for uid in dingtalk_userids if uid and uid.strip()})
    now_iso = utc_now_naive().isoformat()
    mode = (settings.DINGTALK_SYNC_MODE or "mock").strip().lower()
    agent_id = (settings.DINGTALK_AGENT_ID or "").strip()

    if not clean_ids:
        return {
            "channel": "dingtalk_work_card",
            "mode": mode,
            "status": "skipped_no_recipient",
            "error": "接收人账号缺少 dingtalk_userid（请确认其使用钉钉扫码账号且已同步通讯录）",
            "recipients": [],
            "title": title,
            "action_url": action_url,
            "sent_at": now_iso,
        }

    ok_budget, used_today, cap_today = dingtalk_rate_limiter.check_and_reserve_notify_budget()
    if not ok_budget:
        logger.warning(
            "钉钉工作通知已触及当日预算上限 (%d/%d)，跳过本次推送 title=%s",
            used_today,
            cap_today,
            title,
        )
        return {
            "channel": "dingtalk_work_card",
            "mode": mode,
            "status": "skipped_daily_cap",
            "error": f"已达当日工作通知预算上限 ({used_today}/{cap_today})",
            "recipients": clean_ids,
            "title": title,
            "action_url": action_url,
            "sent_at": now_iso,
        }

    if mode != "live" or not agent_id or not settings.dingtalk_oauth_configured:
        missing_reasons: list[str] = []
        if mode != "live":
            missing_reasons.append(f"DINGTALK_SYNC_MODE={mode}（需设为 live）")
        if not agent_id:
            missing_reasons.append("未配置 DINGTALK_AGENT_ID")
        if not settings.dingtalk_oauth_configured:
            missing_reasons.append("未配置 DINGTALK_CLIENT_ID / SECRET")
        dingtalk_rate_limiter.record_notify_sent()
        return {
            "channel": "dingtalk_work_card",
            "mode": "mock",
            "status": "mock_sent",
            "error": "未实际推送钉钉：" + "、".join(missing_reasons),
            "recipients": clean_ids,
            "title": title,
            "action_url": action_url,
            "sent_at": now_iso,
        }

    payload_body = {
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
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.DINGTALK_API_TIMEOUT_SECONDS,
            trust_env=False,
        ) as client:
            access_token = await dingtalk_token_cache.get_app_token(client)
            resp = await dingtalk_rate_limiter.execute_request(
                client,
                "POST",
                DINGTALK_WORK_NOTIFY_URL,
                is_paid_api=True,
                params={"access_token": access_token},
                json=payload_body,
            )
            resp.raise_for_status()
            body = resp.json()

            if dingtalk_rate_limiter.is_token_invalid_errcode(body.get("errcode")):
                dingtalk_token_cache.clear()
                access_token = await dingtalk_token_cache.get_app_token(client)
                resp = await dingtalk_rate_limiter.execute_request(
                    client,
                    "POST",
                    DINGTALK_WORK_NOTIFY_URL,
                    is_paid_api=True,
                    params={"access_token": access_token},
                    json=payload_body,
                )
                resp.raise_for_status()
                body = resp.json()

            if int(body.get("errcode") or 0) != 0:
                logger.warning("钉钉工作通知推送失败: %s", body)
                return {
                    "channel": "dingtalk_work_card",
                    "mode": "live",
                    "status": "failed",
                    "error": f"errcode={body.get('errcode')}: {body.get('errmsg') or body}"[:240],
                    "recipients": clean_ids,
                    "title": title,
                    "sent_at": now_iso,
                }

            dingtalk_rate_limiter.record_notify_sent()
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
