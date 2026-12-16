import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

SYNC_CIRCUIT_BREAKER_DETAIL = (
    "当前环境已熔断用友 API 同步，仅允许只读查询或从生产库回刷数据"
)

UNIT_DOMAIN_GROUP_MAP: dict[str, tuple[str, str]] = {
    "org_unit": ("org", "业务单元"),
    "org_dept": ("org", "部门档案"),
    "org_staff": ("org", "员工档案"),
    "org_role": ("org", "BIP 角色"),
    "master_project": ("master", "项目主档"),
    "master_material": ("master", "物料档案"),
    "master_customer": ("master", "客户档案"),
    "master_vendor": ("master", "供应商档案"),
    "master_warehouse": ("master", "仓库档案"),
    "sales_order": ("sales", "销售订单"),
    "sales_delivery": ("sales", "销售发货单"),
    "sales_out": ("sales", "销售出库单"),
    "sales_invoice": ("sales", "销售发票"),
    "scm_apply": ("scm", "请购单"),
    "scm_purchase_order": ("scm", "采购订单"),
    "scm_arrival": ("scm", "采购到货单"),
    "scm_pur_in": ("scm", "采购入库单"),
    "scm_material_out": ("scm", "材料出库单"),
    "scm_product_in": ("scm", "产品入库单"),
    "scm_current_stock": ("scm", "现存量"),
    "scm_pur_invoice": ("scm", "采购发票"),
    "mfg_bom": ("mfg", "BOM 清单"),
    "mfg_sales_forecast": ("mfg", "销售预测单"),
    "mfg_plan_order": ("mfg", "计划订单"),
    "mfg_production_order": ("mfg", "生产订单"),
    "mfg_subcontract_order": ("mfg", "委外订单"),
    "mfg_inspect_order": ("mfg", "质量检验单"),
    "fin_ar_event": ("fin", "应收事务"),
    "fin_collection": ("fin", "收款单"),
    "fin_ap_event": ("fin", "应付事务"),
    "fin_payment": ("fin", "付款单"),
    "fin_gl_voucher": ("fin", "总账凭证"),
    "fin_subject_balance": ("fin", "科目余额表"),
    "fin_inventory_cost": ("fin", "存货期间结存"),
}


def utc_now_naive() -> datetime:
    """PG timestamp(3) without time zone 统一写入 UTC 无时区时间戳。"""
    return datetime.now(UTC).replace(tzinfo=None)


def assert_sync_enabled() -> None:
    """环境级硬熔断守卫：优先级高于数据库 sync_ys_settings 任何配置。"""
    if not settings.YS_SYNC_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=SYNC_CIRCUIT_BREAKER_DETAIL,
        )


def resolve_unit_meta(domain: str) -> tuple[str, str]:
    if domain in UNIT_DOMAIN_GROUP_MAP:
        return UNIT_DOMAIN_GROUP_MAP[domain]
    prefix = domain.split("_", 1)[0] if "_" in domain else "misc"
    return (prefix, domain)


class AsyncQpsLimiter:
    """异步 QPS 限流器（并发信号量 + 最小请求时间间隔控制）。"""

    def __init__(
        self,
        qps_limit: int,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.qps_limit = max(1, int(qps_limit))
        self._min_interval = 1.0 / self.qps_limit
        self._semaphore = asyncio.Semaphore(self.qps_limit)
        self._lock = asyncio.Lock()
        self._last_acquire = 0.0
        self._clock = clock_fn
        self._sleep = sleep_fn
        self.sleep_calls: list[float] = []

    async def acquire(self) -> None:
        async with self._lock:
            now = self._clock()
            if self._last_acquire > 0:
                elapsed = now - self._last_acquire
                if elapsed < self._min_interval:
                    wait_sec = self._min_interval - elapsed
                    self.sleep_calls.append(wait_sec)
                    await self._sleep(wait_sec)
                    now = self._clock()
            self._last_acquire = now

    async def run(self, coro_factory: Callable[[], Awaitable[Any]]) -> Any:
        async with self._semaphore:
            await self.acquire()
            return await coro_factory()


class YonSuiteTokenManager:
    """YonSuite OpenAPI Token 缓存与到期前自动续期。"""

    def __init__(
        self,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        refresh_margin_seconds: float = 120.0,
    ) -> None:
        self._token: str | None = None
        self._expires_at: float = 0.0
        self._lock = asyncio.Lock()
        self._clock = clock_fn
        self._margin = refresh_margin_seconds

    def _build_signature(self, app_key: str, app_secret: str, timestamp_ms: str) -> str:
        payload = f"appKey{app_key}timestamp{timestamp_ms}".encode()
        digest = hmac.new(app_secret.encode("utf-8"), payload, hashlib.sha256).digest()
        return base64.b64encode(digest).decode("utf-8")

    async def get_token(self, client: httpx.AsyncClient, *, mode: str) -> str:
        if mode == "mock":
            return "mock-yonsuite-access-token"

        now = self._clock()
        if self._token and now < (self._expires_at - self._margin):
            return self._token

        async with self._lock:
            now = self._clock()
            if self._token and now < (self._expires_at - self._margin):
                return self._token

            if not (settings.YS_BASE_URL and settings.YS_APP_KEY and settings.YS_APP_SECRET):
                raise RuntimeError(
                    "Live 模式缺少用友凭证配置（YS_BASE_URL / YS_APP_KEY / YS_APP_SECRET）"
                )

            ts = str(int(time.time() * 1000))
            sign = self._build_signature(settings.YS_APP_KEY, settings.YS_APP_SECRET, ts)
            url = f"{settings.YS_BASE_URL.rstrip('/')}/open-auth/selfAppAuth/getAccessToken"
            resp = await client.get(
                url,
                params={
                    "appKey": settings.YS_APP_KEY,
                    "timestamp": ts,
                    "signature": sign,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            token_data = data.get("data") or {}
            token = token_data.get("access_token")
            if not token:
                raise RuntimeError(f"用友 Token 获取失败: {data.get('message', 'unknown error')}")
            expire_sec = float(token_data.get("expire", 7200))
            self._token = str(token)
            self._expires_at = self._clock() + expire_sec
            return self._token


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    limiter: AsyncQpsLimiter | None = None,
    max_retries: int = 3,
    base_backoff: float = 0.5,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    **kwargs: Any,
) -> httpx.Response:
    """带 QPS 限流与 HTTP 429/5xx/网络异常指数退避重试的只读请求封装。"""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            if limiter is not None:
                resp: httpx.Response = await limiter.run(
                    lambda: client.request(method, url, **kwargs)
                )
            else:
                resp = await client.request(method, url, **kwargs)

            if (resp.status_code == 429 or 500 <= resp.status_code < 600) and attempt < max_retries:
                retry_after = resp.headers.get("Retry-After")
                delay = (
                    float(retry_after)
                    if retry_after and retry_after.replace(".", "", 1).isdigit()
                    else base_backoff * (2**attempt)
                )
                await sleep_fn(delay)
                continue
            resp.raise_for_status()
            return resp
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_exc = exc
            if attempt < max_retries:
                await sleep_fn(base_backoff * (2**attempt))
                continue
            raise
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Unexpected retry exit")


class YsMirrorSyncRunner:
    """用友 YonSuite 同步引擎（支持 mock/live 双模式、Token 续期、QPS 限流、429/5xx 退避重试与幂等 Upsert）。"""

    def __init__(
        self,
        *,
        mode: str | None = None,
        qps_limit: int | None = None,
        max_pages: int | None = None,
        token_manager: YonSuiteTokenManager | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.mode = (mode or settings.YS_SYNC_MODE or "mock").lower()
        self.qps_limit = max(1, int(qps_limit or settings.YS_SYNC_QPS_LIMIT or 2))
        self.max_pages = max(1, int(max_pages or settings.YS_SYNC_MAX_PAGES or 3))
        self.limiter = AsyncQpsLimiter(self.qps_limit, sleep_fn=sleep_fn)
        self.token_manager = token_manager or YonSuiteTokenManager()
        self._sleep = sleep_fn

    async def fetch_page(
        self,
        client: httpx.AsyncClient | None,
        domain: str,
        page: int,
        *,
        page_size: int = 50,
        cursor: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> dict[str, Any]:
        if self.mode == "mock":
            # Mock 模式严禁发起任何外网请求
            now_str = utc_now_naive().strftime("%Y-%m-%d %H:%M:%S")
            doc_date = (start_time or now_str)[:10]
            records = [
                {
                    "row_uid": f"mock::{domain}::p{page}::1",
                    "doc_id": f"mock-doc-{domain}-{page}-1",
                    "line_id": f"mock-line-{domain}-{page}-1",
                    "doc_code": f"MOCK-{domain.upper()}-P{page:02d}-001",
                    "doc_date": doc_date,
                    "pubts": now_str,
                    "status": "MOCK_SYNCED",
                    "org_name": "模拟主组织",
                    "partner_name": "模拟往来单位",
                    "project_code": f"MOCK-PRJ-{page:02d}",
                    "owner_name": "mock-runner",
                    "material_code": f"MOCK-MAT-{page:02d}",
                    "material_name": f"模拟物料-{domain}",
                    "qty": 1.0,
                    "amount": 100.0,
                    "raw_payload": json.dumps(
                        {
                            "mock": True,
                            "domain": domain,
                            "page": page,
                            "cursor": cursor,
                            "startTime": start_time,
                            "endTime": end_time,
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
            return {
                "page": page,
                "records": records,
                "has_more": False,
                "cursor": now_str,
                "mode": "mock",
            }

        if client is None:
            raise RuntimeError("Live 模式必须提供有效的 httpx.AsyncClient")
        token = await self.token_manager.get_token(client, mode=self.mode)
        base = settings.YS_BASE_URL.rstrip("/")
        url = f"{base}/iuap-api-gateway/yonbip/digitalModel/{domain}/list"
        payload: dict[str, Any] = {
            "pageIndex": page,
            "pageSize": page_size,
        }
        if cursor:
            payload["pubts"] = cursor
        if start_time:
            payload["startTime"] = start_time
        if end_time:
            payload["endTime"] = end_time

        resp = await request_with_retry(
            client,
            "POST",
            url,
            limiter=self.limiter,
            sleep_fn=self._sleep,
            params={"access_token": token},
            json=payload,
        )
        body = resp.json()
        data_obj = body.get("data") or {}
        raw_list = data_obj.get("recordList") or data_obj.get("list") or []
        total_pages = int(data_obj.get("pageCount") or 1)
        normalized: list[dict[str, Any]] = []
        now_str = utc_now_naive().strftime("%Y-%m-%d %H:%M:%S")
        for idx, item in enumerate(raw_list):
            row_id = str(item.get("id") or f"{domain}-{page}-{idx}")
            normalized.append(
                {
                    "row_uid": row_id,
                    "doc_id": str(item.get("id") or ""),
                    "line_id": str(item.get("lineId") or item.get("detailId") or ""),
                    "doc_code": str(item.get("code") or row_id),
                    "doc_date": str(item.get("vouchdate") or item.get("docDate") or "")[:32]
                    or None,
                    "pubts": str(item.get("pubts") or now_str)[:32],
                    "status": str(item.get("status") or item.get("verifystate") or "")[:64] or None,
                    "org_name": str(item.get("org_name") or item.get("orgName") or "")[:200]
                    or None,
                    "partner_name": str(
                        item.get("agentId_name")
                        or item.get("vendor_name")
                        or item.get("partnerName")
                        or ""
                    )[:200]
                    or None,
                    "project_code": str(item.get("project_code") or item.get("projectCode") or "")[
                        :128
                    ]
                    or None,
                    "owner_name": str(item.get("corpContact_name") or item.get("ownerName") or "")[
                        :100
                    ]
                    or None,
                    "material_code": str(item.get("product_cCode") or item.get("materialCode") or "")[
                        :128
                    ]
                    or None,
                    "material_name": str(item.get("product_cName") or item.get("materialName") or "")[
                        :255
                    ]
                    or None,
                    "qty": float(item.get("qty") or item.get("subQty") or 0.0),
                    "amount": float(item.get("natMoney") or item.get("amount") or 0.0),
                    "raw_payload": json.dumps(item, ensure_ascii=False),
                }
            )
        next_cursor = normalized[-1]["pubts"] if normalized else (cursor or now_str)
        return {
            "page": page,
            "records": normalized,
            "has_more": page < total_pages and len(normalized) > 0,
            "cursor": next_cursor,
            "mode": "live",
        }

    async def run_unit_sync(
        self,
        db: AsyncSession,
        *,
        domain: str,
        sync_strategy: str = "incremental",
        start_time: str | None = None,
        end_time: str | None = None,
        max_pages: int | None = None,
        operator_id: str | None = None,
    ) -> dict[str, Any]:
        """执行单域同步（带环境级硬熔断、水位线幂等 Upsert 与日志落库）。"""
        assert_sync_enabled()

        started = time.monotonic()
        now = utc_now_naive()
        domain_group, domain_title = resolve_unit_meta(domain)
        page_limit = min(max_pages or self.max_pages, max(1, settings.YS_SYNC_MAX_PAGES))

        # 读取已有水位游标
        wm_res = await db.execute(
            text("SELECT cursor FROM sync_ys_watermarks WHERE domain = :domain"),
            {"domain": domain},
        )
        wm_row = wm_res.mappings().first()
        current_cursor: str | None = wm_row["cursor"] if wm_row else None

        synced_pages = 0
        fetched_rows = 0
        upserted_rows = 0
        latest_cursor = current_cursor

        client_cm = (
            None
            if self.mode == "mock"
            else httpx.AsyncClient(timeout=settings.YS_TIMEOUT_SECONDS, trust_env=False)
        )
        client = await client_cm.__aenter__() if client_cm is not None else None
        try:
            for page in range(1, page_limit + 1):
                page_data = await self.fetch_page(
                    client,
                    domain,
                    page,
                    cursor=current_cursor if sync_strategy == "incremental" else None,
                    start_time=start_time,
                    end_time=end_time,
                )
                synced_pages += 1
                records: list[dict[str, Any]] = page_data.get("records") or []
                fetched_rows += len(records)
                if page_data.get("cursor"):
                    latest_cursor = str(page_data["cursor"])

                for rec in records:
                    rec_id = f"ysr-{uuid.uuid4().hex[:24]}"
                    await db.execute(
                        text(
                            """
                            INSERT INTO sync_ys_records (
                                id, domain_group, unit_key, row_uid, doc_id, line_id,
                                doc_code, doc_date, pubts, status, org_name, partner_name,
                                project_code, owner_name, material_code, material_name,
                                qty, amount, is_mock, raw_payload, synced_at
                            ) VALUES (
                                :id, :domain_group, :unit_key, :row_uid, :doc_id, :line_id,
                                :doc_code, :doc_date, :pubts, :status, :org_name, :partner_name,
                                :project_code, :owner_name, :material_code, :material_name,
                                :qty, :amount, :is_mock, :raw_payload, :synced_at
                            )
                            ON CONFLICT (unit_key, row_uid) DO UPDATE SET
                                doc_code = EXCLUDED.doc_code,
                                doc_date = EXCLUDED.doc_date,
                                pubts = EXCLUDED.pubts,
                                status = EXCLUDED.status,
                                org_name = EXCLUDED.org_name,
                                partner_name = EXCLUDED.partner_name,
                                project_code = EXCLUDED.project_code,
                                owner_name = EXCLUDED.owner_name,
                                material_code = EXCLUDED.material_code,
                                material_name = EXCLUDED.material_name,
                                qty = EXCLUDED.qty,
                                amount = EXCLUDED.amount,
                                is_mock = EXCLUDED.is_mock,
                                raw_payload = EXCLUDED.raw_payload,
                                synced_at = EXCLUDED.synced_at
                            """
                        ),
                        {
                            "id": rec_id,
                            "domain_group": domain_group,
                            "unit_key": domain,
                            "row_uid": rec["row_uid"],
                            "doc_id": rec.get("doc_id"),
                            "line_id": rec.get("line_id"),
                            "doc_code": rec["doc_code"],
                            "doc_date": rec.get("doc_date"),
                            "pubts": rec.get("pubts"),
                            "status": rec.get("status"),
                            "org_name": rec.get("org_name"),
                            "partner_name": rec.get("partner_name"),
                            "project_code": rec.get("project_code"),
                            "owner_name": rec.get("owner_name"),
                            "material_code": rec.get("material_code"),
                            "material_name": rec.get("material_name"),
                            "qty": rec.get("qty", 0.0),
                            "amount": rec.get("amount", 0.0),
                            "is_mock": self.mode == "mock",
                            "raw_payload": rec.get("raw_payload"),
                            "synced_at": now,
                        },
                    )
                    upserted_rows += 1

                if not page_data.get("has_more"):
                    break
        finally:
            if client_cm is not None:
                await client_cm.__aexit__(None, None, None)

        total_unit_rows = int(
            (
                await db.execute(
                    text("SELECT COUNT(*) FROM sync_ys_records WHERE unit_key = :domain"),
                    {"domain": domain},
                )
            ).scalar()
            or 0
        )

        # 幂等更新水位线表 sync_ys_watermarks
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_watermarks (
                    id, domain, domain_title, sync_mode, cursor, last_synced_at,
                    status, record_count, last_error, created_at, updated_at
                ) VALUES (
                    :id, :domain, :domain_title, :sync_mode, :cursor, :last_synced_at,
                    :status, :record_count, NULL, :created_at, :updated_at
                )
                ON CONFLICT (domain) DO UPDATE SET
                    sync_mode = EXCLUDED.sync_mode,
                    cursor = COALESCE(EXCLUDED.cursor, sync_ys_watermarks.cursor),
                    last_synced_at = EXCLUDED.last_synced_at,
                    status = EXCLUDED.status,
                    record_count = EXCLUDED.record_count,
                    last_error = NULL,
                    updated_at = EXCLUDED.updated_at
                """
            ),
            {
                "id": f"wm-{domain}"[:64],
                "domain": domain,
                "domain_title": domain_title,
                "sync_mode": self.mode,
                "cursor": latest_cursor,
                "last_synced_at": now,
                "status": "succeeded",
                "record_count": total_unit_rows,
                "created_at": now,
                "updated_at": now,
            },
        )

        duration_ms = max(1, int((time.monotonic() - started) * 1000))
        batch_no = f"YS-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        idem_key = f"{domain}:{sync_strategy}:{batch_no}"
        msg = (
            f"[{self.mode}] {domain} ({sync_strategy}) 同步完成："
            f"{synced_pages} 页，拉取 {fetched_rows} 条，幂等写入 {upserted_rows} 条"
        )
        await db.execute(
            text(
                """
                INSERT INTO sync_ys_logs (
                    id, batch_no, domain, mode, idempotency_key,
                    record_count, duration_ms, status, message, operator_id, created_at
                ) VALUES (
                    :id, :batch_no, :domain, :mode, :idempotency_key,
                    :record_count, :duration_ms, :status, :message, :operator_id, :created_at
                )
                """
            ),
            {
                "id": f"log-{uuid.uuid4().hex[:24]}",
                "batch_no": batch_no,
                "domain": domain,
                "mode": self.mode,
                "idempotency_key": idem_key,
                "record_count": upserted_rows,
                "duration_ms": duration_ms,
                "status": "succeeded",
                "message": msg,
                "operator_id": operator_id,
                "created_at": now,
            },
        )
        await db.commit()

        return {
            "domain": domain,
            "mode": self.mode,
            "sync_strategy": sync_strategy,
            "synced_pages": synced_pages,
            "fetched_rows": fetched_rows,
            "upserted_rows": upserted_rows,
            "batch_no": batch_no,
            "status": "succeeded",
            "message": msg,
        }

    async def start_and_run_backfill_job(
        self,
        db: AsyncSession,
        *,
        unit_key: str,
        start_time: str | None = None,
        end_time: str | None = None,
        pages_per_cycle: int = 5,
        mode: str = "single_pass",
        scope: str = "unit",
        operator_id: str | None = None,
    ) -> dict[str, Any]:
        """创建并执行历史区间回补任务（受 YS_SYNC_ENABLED 环境变量硬熔断保护）。"""
        assert_sync_enabled()

        now = utc_now_naive()
        _, unit_title = resolve_unit_meta(unit_key)
        job_id = f"bf-{uuid.uuid4().hex[:20]}"
        snapshot = {
            "unit_key": unit_key,
            "start_time": start_time,
            "end_time": end_time,
            "mode": self.mode,
        }

        await db.execute(
            text(
                """
                INSERT INTO sync_ys_backfill_jobs (
                    id, status, mode, scope, round, pages_per_cycle,
                    current_unit_key, current_unit_title,
                    total_fetched, total_inserted, total_updated, total_skipped_rows,
                    message, snapshot_json, heartbeat_at, started_at, finished_at, updated_at
                ) VALUES (
                    :id, 'running', :mode, :scope, 1, :pages_per_cycle,
                    :unit_key, :unit_title,
                    0, 0, 0, 0,
                    :message, :snapshot_json, :now, :now, NULL, :now
                )
                """
            ),
            {
                "id": job_id,
                "mode": mode,
                "scope": scope,
                "pages_per_cycle": pages_per_cycle,
                "unit_key": unit_key,
                "unit_title": unit_title,
                "message": f"正在回补 {unit_title} ({unit_key})...",
                "snapshot_json": json.dumps(snapshot, ensure_ascii=False),
                "now": now,
            },
        )
        await db.commit()

        result = await self.run_unit_sync(
            db,
            domain=unit_key,
            sync_strategy="range" if (start_time or end_time) else "full",
            start_time=start_time,
            end_time=end_time,
            max_pages=pages_per_cycle,
            operator_id=operator_id,
        )

        finished_at = utc_now_naive()
        done_msg = result["message"]
        snapshot["result"] = result
        await db.execute(
            text(
                """
                UPDATE sync_ys_backfill_jobs
                SET status = 'completed',
                    total_fetched = :fetched,
                    total_inserted = :upserted,
                    message = :message,
                    snapshot_json = :snapshot_json,
                    heartbeat_at = :finished_at,
                    finished_at = :finished_at,
                    updated_at = :finished_at
                WHERE id = :id
                """
            ),
            {
                "id": job_id,
                "fetched": result["fetched_rows"],
                "upserted": result["upserted_rows"],
                "message": done_msg,
                "snapshot_json": json.dumps(snapshot, ensure_ascii=False),
                "finished_at": finished_at,
            },
        )

        # 若存在对应 unit_config，同步刷新其最近运行信息
        await db.execute(
            text(
                """
                UPDATE sync_ys_unit_configs
                SET backfill_next_page = backfill_next_page + :pages,
                    last_run_message = :msg,
                    last_run_at = :finished_at,
                    next_run_at = :next_run_at,
                    updated_at = :finished_at
                WHERE id = :unit_key
                """
            ),
            {
                "pages": result["synced_pages"],
                "msg": done_msg,
                "finished_at": finished_at,
                "next_run_at": finished_at + timedelta(minutes=60),
                "unit_key": unit_key,
            },
        )
        await db.commit()

        job_row = (
            await db.execute(
                text("SELECT * FROM sync_ys_backfill_jobs WHERE id = :id"),
                {"id": job_id},
            )
        ).mappings().one()
        return dict(job_row)
