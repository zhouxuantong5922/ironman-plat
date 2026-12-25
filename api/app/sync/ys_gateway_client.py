"""用友 YonSuite / YonBIP 严格只读网关客户端（Phase 1 统一底座）。

实现全部 6 条红线中的网关与安全要求：
1. 严格只读拦截：任何包含写入/删除/审核/提交语义的 URL 路径在发包前直接抛出 ReadOnlyGuardrailError；
2. 动态网关发现：通过 getGatewayAddress(tenantId) 获取 tokenUrl 与 gatewayUrl，禁止 /yonsuite/ 废弃前缀；
3. 签名与 Token 缓存：appKey{K}timestamp{ms} -> HmacSHA256 -> Base64 -> 单次 URL 编码，默认提前 300s 刷新；
4. Query 传参：access_token 仅作为 URL Query 参数传递并单次编码，不放入 Authorization 头；
5. 业务码拦截与重试：显式校验 code == "200"（Token 为 "00000"），拦截 HTTP 200 下的 310001/310036 自动刷新 Token 重试，
   并对 429/5xx/310504/网络抖动执行 QPS 限流与指数退避重试；
6. WSL2 代理避坑：强制 trust_env=False。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import random
import re
import time
import types
from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import quote, urlencode

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_FORBIDDEN_WRITE_SEGMENTS = frozenset(
    {
        "save",
        "batchsave",
        "insert",
        "create",
        "add",
        "update",
        "modify",
        "edit",
        "delete",
        "batchdelete",
        "remove",
        "del",
        "audit",
        "unaudit",
        "batchaudit",
        "submit",
        "unsubmit",
        "batchsubmit",
        "approve",
        "unapprove",
        "reject",
        "close",
        "open",
        "abandon",
        "cancel",
        "write",
        "push",
        "import",
        "settle",
        "tally",
        "untally",
    }
)
_SEGMENT_SPLIT_RE = re.compile(r"[/._-]+")
_AUTH_ERROR_CODES = frozenset({"310001", "310036"})
_TRANSIENT_BIZ_CODES = frozenset({"310504", "429", "500", "502", "503", "504"})


class ReadOnlyGuardrailError(ValueError):
    """触发只读安全红线或废弃网关前缀红线时抛出。"""


class YonSuiteApiError(RuntimeError):
    """用友业务响应 code != '200' 或鉴权异常时抛出。"""

    def __init__(self, message: str, *, code: str | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.payload = payload


def assert_readonly_path(path: str) -> str:
    """校验 API 路径符合只读与网关红线，返回规范化路径。"""
    clean = (path or "").strip()
    if not clean:
        raise ReadOnlyGuardrailError("API 路径不能为空")
    if "/yonsuite/" in clean.lower():
        raise ReadOnlyGuardrailError(f"禁止使用废弃 /yonsuite/ 前缀: {clean}")
    if not clean.startswith("/"):
        clean = f"/{clean}"
    lower_path = clean.split("?", 1)[0].lower()
    # 逐段检查，排除明确只读动词前缀/后缀的误判（如 query/list/get/detail/page）
    for raw_seg in lower_path.strip("/").split("/"):
        tokens = [t for t in _SEGMENT_SPLIT_RE.split(raw_seg) if t]
        if raw_seg in _FORBIDDEN_WRITE_SEGMENTS:
            raise ReadOnlyGuardrailError(f"严格只读红线拦截：禁止调用变更类接口路径 {clean}")
        for tok in tokens:
            if tok in _FORBIDDEN_WRITE_SEGMENTS and not any(
                ro in raw_seg for ro in ("query", "list", "get", "detail", "page", "status", "check")
            ):
                raise ReadOnlyGuardrailError(
                    f"严格只读红线拦截：路径片段 '{raw_seg}' 含写操作词 '{tok}' ({clean})"
                )
    return clean


@dataclass(slots=True)
class GatewayAddresses:
    token_url: str
    gateway_url: str
    fetched_at: float


class AsyncTokenBucket:
    """轻量级异步 QPS 令牌桶限流器（支持 PG 全局跨进程时间槽与 429 自适应降速）。"""

    def __init__(self, rate_per_sec: float, *, use_global_slot: bool = True) -> None:
        self._rate = max(0.1, float(rate_per_sec))
        self._interval = 1.0 / self._rate
        self._use_global_slot = bool(use_global_slot)
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def acquire(self) -> None:
        if self._use_global_slot:
            try:
                from app.sync.ys_sync import _reserve_global_rate_slot

                wait_sec = await _reserve_global_rate_slot(self._interval)
                if wait_sec > 0.0:
                    await asyncio.sleep(wait_sec)
                return
            except Exception:
                logger.debug("PG 全局速率槽不可用，降级为本地限流器", exc_info=True)
        async with self._lock:
            now = time.monotonic()
            if now < self._next_allowed:
                await asyncio.sleep(self._next_allowed - now)
                now = time.monotonic()
            self._next_allowed = now + self._interval

    async def penalize(
        self,
        cooldown_seconds: float,
        *,
        factor: float = 0.7,
        min_rate: float = 0.4,
    ) -> float:
        """命中 429 时全局推迟下一次放行时间，并自适应下调 QPS。"""
        async with self._lock:
            self._rate = max(min_rate, self._rate * factor)
            self._interval = 1.0 / self._rate
            self._next_allowed = max(
                self._next_allowed,
                time.monotonic() + max(0.0, cooldown_seconds),
            )
            new_rate = self._rate
        if self._use_global_slot:
            try:
                from app.sync.ys_sync import _penalize_global_rate_slot

                await _penalize_global_rate_slot(cooldown_seconds)
            except Exception:
                logger.debug("PG 全局速率槽不可用，降级为本地限流器", exc_info=True)
        return new_rate


class YonSuiteClient:
    """用友 YonSuite / YonBIP 异步只读网关客户端。"""

    def __init__(
        self,
        *,
        app_key: str | None = None,
        app_secret: str | None = None,
        tenant_id: str | None = None,
        base_url: str | None = None,
        discovery_url: str | None = None,
        discovery_enabled: bool | None = None,
        qps_limit: float | None = None,
        timeout_seconds: float | None = None,
        token_refresh_margin_seconds: float | None = None,
        max_retries: int = 3,
        max_429_retries: int = 6,
        use_global_slot: bool = True,
    ) -> None:
        self.app_key = (app_key if app_key is not None else settings.YS_APP_KEY).strip()
        self.app_secret = (app_secret if app_secret is not None else settings.YS_APP_SECRET).strip()
        self.tenant_id = (tenant_id if tenant_id is not None else settings.YS_TENANT_ID).strip()
        self.fallback_base_url = (
            base_url if base_url is not None else settings.YS_BASE_URL
        ).strip().rstrip("/")
        self.discovery_url = (
            discovery_url
            if discovery_url is not None
            else settings.YS_GATEWAY_DISCOVERY_URL
        ).strip()
        self.discovery_enabled = (
            discovery_enabled
            if discovery_enabled is not None
            else bool(settings.YS_GATEWAY_DISCOVERY_ENABLED)
        )
        self.timeout_seconds = float(
            timeout_seconds if timeout_seconds is not None else settings.YS_TIMEOUT_SECONDS
        )
        self.token_refresh_margin = float(
            token_refresh_margin_seconds
            if token_refresh_margin_seconds is not None
            else settings.YS_TOKEN_REFRESH_MARGIN_SECONDS
        )
        self.max_retries = max(0, int(max_retries))
        self.max_429_retries = max(0, int(max_429_retries))
        default_qps = min(float(settings.YS_SYNC_QPS_LIMIT or 1.5), 2.0)
        self._limiter = AsyncTokenBucket(
            qps_limit if qps_limit is not None else default_qps,
            use_global_slot=use_global_slot,
        )
        self._client: httpx.AsyncClient | None = None
        self._gateway: GatewayAddresses | None = None
        self._gateway_lock = asyncio.Lock()
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._token_lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        self._ensure_client()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: types.TracebackType | None,
    ) -> None:
        await self.aclose()

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            # 强制 trust_env=False，规避 WSL2 / 本机 HTTP/SOCKS 代理环境变量干扰
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_seconds),
                trust_env=False,
                follow_redirects=False,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    @staticmethod
    def build_signature(app_key: str, app_secret: str, timestamp_ms: str) -> str:
        """签名原串 appKey{K}timestamp{ms} -> HmacSHA256 -> Base64（未 URL 编码）。"""
        raw = f"appKey{app_key}timestamp{timestamp_ms}".encode()
        digest = hmac.new(app_secret.encode(), raw, hashlib.sha256).digest()
        return base64.b64encode(digest).decode()

    async def discover_gateway(self, *, force_refresh: bool = False) -> GatewayAddresses:
        """动态获取租户数据中心 tokenUrl 与 gatewayUrl（缓存 12 小时）。"""
        now = time.monotonic()
        if (
            not force_refresh
            and self._gateway is not None
            and (now - self._gateway.fetched_at) < 43200.0
        ):
            return self._gateway

        async with self._gateway_lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._gateway is not None
                and (now - self._gateway.fetched_at) < 43200.0
            ):
                return self._gateway

            if self.discovery_enabled and self.tenant_id:
                client = self._ensure_client()
                await self._limiter.acquire()
                resp = await client.get(
                    self.discovery_url,
                    params={"tenantId": self.tenant_id},
                )
                if 400 <= resp.status_code < 500:
                    raise YonSuiteApiError(f"HTTP {resp.status_code} (url={self.discovery_url}): {resp.text[:300]}", code=str(resp.status_code))
                resp.raise_for_status()
                body = resp.json()
                code = str(body.get("code") or "")
                if code not in ("00000", "200"):
                    raise YonSuiteApiError(
                        f"动态网关地址获取失败: code={code}, msg={body.get('message')}",
                        code=code,
                        payload=body,
                    )
                data = body.get("data") or {}
                token_url = str(data.get("tokenUrl") or "").strip().rstrip("/")
                gateway_url = str(data.get("gatewayUrl") or "").strip().rstrip("/")
                if not token_url or not gateway_url:
                    raise YonSuiteApiError(
                        f"动态网关返回缺少 tokenUrl/gatewayUrl: {body}",
                        code=code,
                        payload=body,
                    )
                self._gateway = GatewayAddresses(
                    token_url=token_url,
                    gateway_url=gateway_url,
                    fetched_at=time.monotonic(),
                )
                return self._gateway

            if not self.fallback_base_url:
                raise RuntimeError(
                    "缺少用友网关配置：请提供 YS_TENANT_ID（启用动态发现）或 YS_BASE_URL"
                )
            self._gateway = GatewayAddresses(
                token_url=self.fallback_base_url,
                gateway_url=self.fallback_base_url,
                fetched_at=time.monotonic(),
            )
            return self._gateway

    async def get_access_token(self, *, force_refresh: bool = False) -> str:
        """获取并缓存 access_token，到期前 300s 自动续期。"""
        now = time.monotonic()
        if (
            not force_refresh
            and self._token
            and now < (self._token_expires_at - self.token_refresh_margin)
        ):
            return self._token

        async with self._token_lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._token
                and now < (self._token_expires_at - self.token_refresh_margin)
            ):
                return self._token

            if not (self.app_key and self.app_secret):
                raise RuntimeError("缺少用友凭证：YS_APP_KEY 或 YS_APP_SECRET 未配置")

            gw = await self.discover_gateway(force_refresh=force_refresh)
            ts = str(int(time.time() * 1000))
            sign = self.build_signature(self.app_key, self.app_secret, ts)
            # 显式单次 URL 编码，杜绝二次编码
            encoded_qs = (
                f"appKey={quote(self.app_key, safe='')}"
                f"&timestamp={quote(ts, safe='')}"
                f"&signature={quote(sign, safe='')}"
            )
            token_path = (
                "/open-auth/selfAppAuth/base/v1/getAccessToken"
                if self.discovery_enabled and self.tenant_id
                else "/iuap-api-auth/open-auth/selfAppAuth/getAccessToken"
            )
            url = f"{gw.token_url}{token_path}?{encoded_qs}"

            client = self._ensure_client()
            await self._limiter.acquire()
            resp = await client.get(url)
            resp.raise_for_status()
            body = resp.json()
            code = str(body.get("code") or "")
            if code != "00000":
                raise YonSuiteApiError(
                    f"获取用友 access_token 失败: code={code}, msg={body.get('message')}",
                    code=code,
                    payload=body,
                )
            data = body.get("data") or {}
            token = str(data.get("access_token") or "").strip()
            if not token:
                raise YonSuiteApiError(
                    f"获取用友 access_token 返回空值: {body}",
                    code=code,
                    payload=body,
                )
            expire_sec = float(data.get("expire") or 7200)
            self._token = token
            self._token_expires_at = time.monotonic() + expire_sec
            return token

    async def invalidate_token(self) -> None:
        async with self._token_lock:
            self._token = None
            self._token_expires_at = 0.0

    def _compose_url(
        self,
        gateway_url: str,
        path: str,
        access_token: str,
        params: dict[str, Any] | None = None,
    ) -> str:
        clean_path = assert_readonly_path(path)
        # 兼容动态网关（/yonbip/...）与旧版直连网关（/iuap-api-gateway/yonbip/...）
        if (
            self.discovery_enabled
            and self.tenant_id
            and clean_path.startswith("/iuap-api-gateway/")
        ):
            clean_path = clean_path.removeprefix("/iuap-api-gateway")
        query_items: list[tuple[str, str]] = [("access_token", access_token)]
        if params:
            for k, v in params.items():
                if v is not None and k != "access_token":
                    query_items.append((str(k), str(v)))
        encoded_qs = urlencode(query_items, quote_via=quote)
        return f"{gateway_url}{clean_path}?{encoded_qs}"

    async def request_readonly(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """执行严格只读 YonSuite API 调用，返回完整 JSON 响应字典（保证 code == '200'）。"""
        verb = method.strip().upper()
        if verb not in ("GET", "POST"):
            raise ReadOnlyGuardrailError(f"严格只读红线拦截：不支持 HTTP 方法 {verb}")
        clean_path = assert_readonly_path(path)

        client = self._ensure_client()
        token_refreshed = False
        last_exc: Exception | None = None
        attempt = 0
        rate_limit_hits = 0

        while True:
            try:
                gw = await self.discover_gateway()
                token = await self.get_access_token()
                url = self._compose_url(gw.gateway_url, clean_path, token, params=params)
                await self._limiter.acquire()
                if verb == "GET":
                    resp = await client.get(url)
                else:
                    resp = await client.post(url, json=json_body or {})

                if resp.status_code == 429:
                    rate_limit_hits += 1
                    if rate_limit_hits > self.max_429_retries:
                        raise YonSuiteApiError(
                            f"用友接口持续触发 429 限流（已重试 {self.max_429_retries} 次, path={clean_path}）",
                            code="429",
                        )
                    retry_after_raw = resp.headers.get("Retry-After")
                    try:
                        delay = float(retry_after_raw) if retry_after_raw else 0.0
                    except ValueError:
                        delay = 0.0
                    if delay <= 0.0:
                        delay = min(30.0, 2.0 * (2 ** (rate_limit_hits - 1))) + random.uniform(0.3, 1.0)
                    new_rate = await self._limiter.penalize(delay)
                    logger.warning(
                        "YonSuite 触发 429 限流 (%d/%d) path=%s，冷却 %.1fs 并降速至 %.2f QPS",
                        rate_limit_hits,
                        self.max_429_retries,
                        clean_path,
                        delay,
                        new_rate,
                    )
                    continue

                if resp.status_code in (500, 502, 503, 504):
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}",
                        request=resp.request,
                        response=resp,
                    )
                if 400 <= resp.status_code < 500:
                    raise YonSuiteApiError(
                        f"HTTP {resp.status_code} (path={clean_path}): {resp.text[:300]}",
                        code=str(resp.status_code),
                    )
                resp.raise_for_status()
                body = resp.json()
                if not isinstance(body, dict):
                    raise YonSuiteApiError(
                        f"非 JSON 对象响应: {type(body).__name__}",
                        payload=body,
                    )
                code = str(body.get("code") or "")
                if code in _AUTH_ERROR_CODES:
                    if not token_refreshed:
                        logger.warning(
                            "YonSuite 鉴权失效 (code=%s, path=%s)，正在强制刷新 Token 重试",
                            code,
                            clean_path,
                        )
                        await self.invalidate_token()
                        token_refreshed = True
                        continue
                    raise YonSuiteApiError(
                        f"用友网关鉴权失败 (code={code}): {body.get('message')}",
                        code=code,
                        payload=body,
                    )
                if code in _TRANSIENT_BIZ_CODES and attempt < self.max_retries:
                    attempt += 1
                    delay = (0.6 * (2 ** (attempt - 1))) + random.uniform(0.0, 0.25)
                    await asyncio.sleep(delay)
                    continue
                if code != "200":
                    raise YonSuiteApiError(
                        f"用友业务返回异常 (code={code}, path={clean_path}): {body.get('message')}",
                        code=code,
                        payload=body,
                    )
                return body
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                attempt += 1
                delay = (0.6 * (2 ** (attempt - 1))) + random.uniform(0.0, 0.3)
                logger.warning(
                    "YonSuite 请求重试 (%d/%d) path=%s err=%s",
                    attempt,
                    self.max_retries,
                    clean_path,
                    exc,
                )
                await asyncio.sleep(delay)

        raise YonSuiteApiError(
            f"用友请求在重试 {self.max_retries} 次后失败 (path={clean_path}): {last_exc}"
        ) from last_exc
