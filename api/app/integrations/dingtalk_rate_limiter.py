"""钉钉开放平台全局并发与 QPS 限流保护模块。

对照企业钉钉开发资源配额硬约束：
- 企业 API 最大并发上限通常为 20（与宜搭/连接流/其他应用共用）：本平台默认硬压在
  `DINGTALK_MAX_CONCURRENCY=5`（仅占 25%，留足 15 并发安全余量）；
- 付费 API 月度基础额度 10,000 次：本平台默认 `DINGTALK_QPS_LIMIT=5.0` 平滑控速，
  通讯录自动同步默认每天 1 次（1440 分钟），工作通知卡片提供每日预算软上限 `DINGTALK_NOTIFY_DAILY_CAP`；
- 自动识别 HTTP 429 / 503 与钉钉限流错误码（88 / 90002 / 90018 / 90019），指数退避重试，绝不雪崩。
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

import httpx

from app.core.config import settings
from app.core.security import utc_now_naive

logger = logging.getLogger("ironman.integrations.dingtalk_limiter")

# 钉钉开放平台常见限流/频控错误码
_DINGTALK_RATE_LIMIT_ERRCODES: frozenset[int] = frozenset({88, 90002, 90018, 90019})
_DINGTALK_TOKEN_INVALID_ERRCODES: frozenset[int] = frozenset({40001, 40014, 42001})


class DingTalkRateLimiter:
    """事件循环安全的全局并发信号量 + QPS 平滑节流器 + 日调用预算计数器。"""

    def __init__(
        self,
        *,
        max_concurrency: int | None = None,
        qps_limit: float | None = None,
    ) -> None:
        self._fixed_max_concurrency = max_concurrency
        self._fixed_qps_limit = qps_limit
        self._loop: asyncio.AbstractEventLoop | None = None
        self._semaphore: asyncio.Semaphore | None = None
        self._sem_limit: int = 0
        self._pace_lock: asyncio.Lock | None = None
        self._next_slot_at: float = 0.0

        self._day_key: str = ""
        self._daily_paid_calls: int = 0
        self._daily_notify_sent: int = 0
        self._rate_limit_retries: int = 0
        self._in_flight: int = 0
        self._peak_in_flight: int = 0

    @property
    def effective_max_concurrency(self) -> int:
        raw = (
            self._fixed_max_concurrency
            if self._fixed_max_concurrency is not None
            else int(settings.DINGTALK_MAX_CONCURRENCY)
        )
        return max(1, min(15, int(raw)))

    @property
    def effective_qps_limit(self) -> float:
        raw = (
            self._fixed_qps_limit
            if self._fixed_qps_limit is not None
            else float(settings.DINGTALK_QPS_LIMIT)
        )
        return max(0.5, min(15.0, float(raw)))

    def _ensure_loop_primitives(self) -> tuple[asyncio.Semaphore, asyncio.Lock]:
        loop = asyncio.get_running_loop()
        limit = self.effective_max_concurrency
        if self._loop is not loop or self._semaphore is None or self._sem_limit != limit:
            self._loop = loop
            self._semaphore = asyncio.Semaphore(limit)
            self._sem_limit = limit
            self._pace_lock = asyncio.Lock()
            self._next_slot_at = 0.0
        assert self._pace_lock is not None
        return self._semaphore, self._pace_lock

    def _rollover_day_if_needed(self) -> str:
        day = (utc_now_naive() + timedelta(hours=8)).strftime("%Y-%m-%d")
        if self._day_key != day:
            self._day_key = day
            self._daily_paid_calls = 0
            self._daily_notify_sent = 0
            self._rate_limit_retries = 0
        return day

    async def _acquire_qps_slot(self, pace_lock: asyncio.Lock) -> None:
        min_interval = 1.0 / self.effective_qps_limit
        async with pace_lock:
            now = time.monotonic()
            wait_sec = self._next_slot_at - now
            if wait_sec > 0:
                self._next_slot_at += min_interval
            else:
                self._next_slot_at = now + min_interval
                wait_sec = 0.0
        if wait_sec > 0:
            await asyncio.sleep(wait_sec)

    def check_and_reserve_notify_budget(self, *, daily_cap: int | None = None) -> tuple[bool, int, int]:
        """检查当日工作通知预算（0 表示不限）；通过时返回 (True, 当前计数, 上限)。"""
        self._rollover_day_if_needed()
        cap = (
            int(daily_cap)
            if daily_cap is not None
            else max(0, int(settings.DINGTALK_NOTIFY_DAILY_CAP))
        )
        if cap > 0 and self._daily_notify_sent >= cap:
            return False, self._daily_notify_sent, cap
        return True, self._daily_notify_sent, cap

    def record_notify_sent(self) -> None:
        self._rollover_day_if_needed()
        self._daily_notify_sent += 1

    async def execute_request(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        *,
        is_paid_api: bool = True,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.6,
        **kwargs: Any,
    ) -> httpx.Response:
        """在并发与 QPS 限流保护下发起钉钉 HTTP 请求，遇 429 / 限流错误码自动退避重试。"""
        sem, pace_lock = self._ensure_loop_primitives()
        attempt = 0
        while True:
            await self._acquire_qps_slot(pace_lock)
            async with sem:
                self._in_flight += 1
                self._peak_in_flight = max(self._peak_in_flight, self._in_flight)
                try:
                    self._rollover_day_if_needed()
                    if is_paid_api:
                        self._daily_paid_calls += 1
                    upper_method = method.upper()
                    if upper_method == "POST":
                        resp = await client.post(url, **kwargs)
                    elif upper_method == "GET":
                        resp = await client.get(url, **kwargs)
                    else:
                        resp = await client.request(upper_method, url, **kwargs)
                finally:
                    self._in_flight -= 1

            is_http_limited = resp.status_code in (429, 503)
            is_body_limited = False
            if not is_http_limited and resp.status_code < 400:
                try:
                    body = resp.json()
                    if isinstance(body, dict):
                        errcode = int(body.get("errcode") or 0)
                        code_str = str(body.get("code") or "")
                        if errcode in _DINGTALK_RATE_LIMIT_ERRCODES or code_str in (
                            "ApiLimitExceed",
                            "QpsLimitExceed",
                        ):
                            is_body_limited = True
                except (ValueError, TypeError):
                    logger.debug("非 JSON 响应体，跳过钉钉限流错误码解析")

            if (is_http_limited or is_body_limited) and attempt < max_retries:
                attempt += 1
                self._rollover_day_if_needed()
                self._rate_limit_retries += 1
                resp_headers = getattr(resp, "headers", None) or {}
                retry_after_hdr = resp_headers.get("Retry-After")
                try:
                    delay = float(retry_after_hdr) if retry_after_hdr else 0.0
                except ValueError:
                    delay = 0.0
                if delay <= 0:
                    delay = backoff_base_seconds * (2 ** (attempt - 1))
                delay = min(5.0, max(0.2, delay))
                logger.warning(
                    "钉钉 API 触发限流/频控，%.2fs 后第 %d/%d 次重试 url=%s status=%s",
                    delay,
                    attempt,
                    max_retries,
                    url,
                    resp.status_code,
                )
                await asyncio.sleep(delay)
                continue

            return resp

    @staticmethod
    def is_token_invalid_errcode(errcode: Any) -> bool:
        try:
            return int(errcode or 0) in _DINGTALK_TOKEN_INVALID_ERRCODES
        except (TypeError, ValueError):
            return False

    def snapshot(self) -> dict[str, Any]:
        self._rollover_day_if_needed()
        return {
            "day": self._day_key,
            "max_concurrency": self.effective_max_concurrency,
            "qps_limit": self.effective_qps_limit,
            "sync_interval_minutes": int(settings.DINGTALK_SYNC_INTERVAL_MINUTES),
            "daily_notify_cap": max(0, int(settings.DINGTALK_NOTIFY_DAILY_CAP)),
            "daily_paid_calls": self._daily_paid_calls,
            "daily_notify_sent": self._daily_notify_sent,
            "rate_limit_retries": self._rate_limit_retries,
            "in_flight": self._in_flight,
            "peak_in_flight": self._peak_in_flight,
        }


dingtalk_rate_limiter = DingTalkRateLimiter()
