"""钉钉全局并发/QPS 限流器与个人工作通知卡片（asyncsend_v2）单测。"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from app.core.config import Settings, settings
from app.integrations.dingtalk_rate_limiter import DingTalkRateLimiter, dingtalk_rate_limiter
from app.services.dingtalk_notify_service import send_dingtalk_work_card


def test_dingtalk_default_rate_limit_settings() -> None:
    """校验 Settings 模型默认值符合企业钉钉 20 并发 / 1 万付费额度保护水位（不受本地 .env 干扰）。"""
    assert Settings.model_fields["DINGTALK_MAX_CONCURRENCY"].default == 5
    assert Settings.model_fields["DINGTALK_QPS_LIMIT"].default == 5.0
    assert Settings.model_fields["DINGTALK_SYNC_INTERVAL_MINUTES"].default == 43200
    assert Settings.model_fields["DINGTALK_NOTIFY_DAILY_CAP"].default == 300


@pytest.mark.asyncio
async def test_dingtalk_rate_limiter_enforces_max_concurrency_and_qps() -> None:
    """验证并发严格 <= max_concurrency 且 QPS 节流平滑生效。"""
    limiter = DingTalkRateLimiter(max_concurrency=3, qps_limit=10.0)
    in_flight = 0
    max_observed = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_observed
        in_flight += 1
        max_observed = max(max_observed, in_flight)
        await asyncio.sleep(0.05)
        in_flight -= 1
        return httpx.Response(200, json={"errcode": 0, "ok": True})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        t0 = time.monotonic()
        responses = await asyncio.gather(
            *[
                limiter.execute_request(
                    client,
                    "POST",
                    "https://oapi.dingtalk.com/mock",
                    is_paid_api=True,
                )
                for _ in range(8)
            ]
        )
        elapsed = time.monotonic() - t0

    assert all(r.status_code == 200 for r in responses)
    assert max_observed <= 3
    # 8 次请求在 QPS=10 下至少耗时 ~0.6s（首请求 0s + 7 * 0.1s，扣掉些微调度误差 >= 0.55s）
    assert elapsed >= 0.55
    snap = limiter.snapshot()
    assert snap["daily_paid_calls"] == 8
    assert snap["peak_in_flight"] <= 3


@pytest.mark.asyncio
async def test_dingtalk_rate_limiter_retries_on_429_and_errcode_88() -> None:
    """验证命中 HTTP 429 或钉钉限流错误码 88 时自动退避重试成功。"""
    limiter = DingTalkRateLimiter(max_concurrency=5, qps_limit=15.0)
    calls = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.2"}, json={"message": "too many"})
        if calls["n"] == 2:
            return httpx.Response(200, json={"errcode": 88, "errmsg": "qps limit exceed"})
        return httpx.Response(200, json={"errcode": 0, "task_id": 998877})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        resp = await limiter.execute_request(
            client,
            "POST",
            "https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2",
            is_paid_api=True,
            max_retries=2,
            backoff_base_seconds=0.2,
        )

    assert resp.status_code == 200
    assert resp.json()["task_id"] == 998877
    assert calls["n"] == 3
    assert limiter.snapshot()["rate_limit_retries"] == 2


@pytest.mark.asyncio
async def test_dingtalk_work_card_daily_budget_cap() -> None:
    """验证个人工作通知卡片达到每日预算软上限后优雅跳过，不阻断主流程。"""
    old_cap = settings.DINGTALK_NOTIFY_DAILY_CAP
    old_mode = settings.DINGTALK_SYNC_MODE
    old_sent = dingtalk_rate_limiter._daily_notify_sent
    try:
        settings.DINGTALK_SYNC_MODE = "mock"
        settings.DINGTALK_NOTIFY_DAILY_CAP = 2
        dingtalk_rate_limiter._rollover_day_if_needed()
        dingtalk_rate_limiter._daily_notify_sent = 0

        r1 = await send_dingtalk_work_card(
            dingtalk_userids=["dt_ctrl_1"],
            title="测试卡片1",
            markdown_body="正文1",
            action_title="审批",
            action_url="http://192.168.60.206:18080/assets/nas",
        )
        r2 = await send_dingtalk_work_card(
            dingtalk_userids=["dt_ctrl_1"],
            title="测试卡片2",
            markdown_body="正文2",
            action_title="审批",
            action_url="http://192.168.60.206:18080/assets/nas",
        )
        r3 = await send_dingtalk_work_card(
            dingtalk_userids=["dt_ctrl_1"],
            title="测试卡片3",
            markdown_body="正文3",
            action_title="审批",
            action_url="http://192.168.60.206:18080/assets/nas",
        )
        assert r1["status"] == "mock_sent"
        assert r2["status"] == "mock_sent"
        assert r3["status"] == "skipped_daily_cap"
    finally:
        settings.DINGTALK_NOTIFY_DAILY_CAP = old_cap
        settings.DINGTALK_SYNC_MODE = old_mode
        dingtalk_rate_limiter._daily_notify_sent = old_sent
