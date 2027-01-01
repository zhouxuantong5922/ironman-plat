import asyncio
import logging
import time
import uuid
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import utc_now_naive
from app.db.database import MainSessionLocal
from app.integrations.dingtalk_rate_limiter import dingtalk_rate_limiter

logger = logging.getLogger("ironman.sync.dingtalk")

DINGTALK_OAUTH_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/accessToken"
DINGTALK_USER_TOKEN_URL = "https://api.dingtalk.com/v1.0/oauth2/userAccessToken"
DINGTALK_CURRENT_USER_URL = "https://api.dingtalk.com/v1.0/contact/users/me"
DINGTALK_OAPI_DEPT_LISTSUB_URL = "https://oapi.dingtalk.com/topapi/v2/department/listsub"
DINGTALK_OAPI_USER_LIST_URL = "https://oapi.dingtalk.com/topapi/v2/user/list"

DEFAULT_MOCK_DEPARTMENTS: tuple[dict[str, Any], ...] = (
    {"dept_id": 1, "parent_id": None, "name": "上海铁人"},
    {"dept_id": 101, "parent_id": 1, "name": "数字化部"},
    {"dept_id": 102, "parent_id": 1, "name": "营销中心"},
    {"dept_id": 103, "parent_id": 1, "name": "采购部"},
    {"dept_id": 104, "parent_id": 1, "name": "工程技术中心"},
    {"dept_id": 105, "parent_id": 1, "name": "财务部"},
)

DEFAULT_MOCK_USERS: tuple[dict[str, Any], ...] = (
    {
        "unionid": "mock_union_dt_001",
        "userid": "dt_zhangsan",
        "name": "张三",
        "job_number": "IM001",
        "mobile": "13800000001",
        "dept_id": 101,
        "title": "数字化工程师",
    },
    {
        "unionid": "mock_union_dt_002",
        "userid": "dt_lisi",
        "name": "李四",
        "job_number": "IM002",
        "mobile": "13800000002",
        "dept_id": 103,
        "title": "采购主管",
    },
    {
        "unionid": "mock_union_dt_003",
        "userid": "dt_wangwu",
        "name": "王五",
        "job_number": "IM003",
        "mobile": "13800000003",
        "dept_id": 105,
        "title": "财务会计",
    },
)


class DingTalkTokenCache:
    """钉钉企业内部应用 access_token 内存缓存与提前续期。"""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires_at: float = 0.0
        self._lock: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None

    def _get_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    async def get_app_token(self, client: httpx.AsyncClient) -> str:
        now = time.monotonic()
        if self._token and now < (self._expires_at - 120.0):
            return self._token

        async with self._get_lock():
            now = time.monotonic()
            if self._token and now < (self._expires_at - 120.0):
                return self._token

            app_key = settings.effective_dingtalk_client_id
            app_secret = settings.effective_dingtalk_client_secret
            if not app_key or not app_secret:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="钉钉应用凭证未配置（缺少 DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET）",
                )

            resp = await dingtalk_rate_limiter.execute_request(
                client,
                "POST",
                DINGTALK_OAUTH_TOKEN_URL,
                is_paid_api=False,
                json={"appKey": app_key, "appSecret": app_secret},
            )
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"获取钉钉企业 access_token 失败 (HTTP {resp.status_code})",
                )
            body = resp.json()
            token = str(body.get("accessToken") or "").strip()
            if not token:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"钉钉 accessToken 响应异常: {body.get('message') or body}",
                )
            expire_in = float(body.get("expireIn") or 7200)
            self._token = token
            self._expires_at = time.monotonic() + expire_in
            return token

    def clear(self) -> None:
        self._token = None
        self._expires_at = 0.0


dingtalk_token_cache = DingTalkTokenCache()


def _dept_pk(dt_dept_id: int) -> str:
    return f"dept-{dt_dept_id}"


async def _fetch_live_departments_and_users() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """从钉钉开放平台通讯录 v2 接口拉取完整部门树与全量在职员工（仅 live 模式调用）。"""
    async with httpx.AsyncClient(
        timeout=settings.DINGTALK_API_TIMEOUT_SECONDS,
        trust_env=False,
    ) as client:
        access_token = await dingtalk_token_cache.get_app_token(client)

        departments: list[dict[str, Any]] = [
            {"dept_id": 1, "parent_id": None, "name": "企业根部门"}
        ]
        queue: list[int] = [1]
        visited: set[int] = {1}

        while queue:
            parent_dt_id = queue.pop(0)
            resp = await dingtalk_rate_limiter.execute_request(
                client,
                "POST",
                DINGTALK_OAPI_DEPT_LISTSUB_URL,
                is_paid_api=True,
                params={"access_token": access_token},
                json={"dept_id": parent_dt_id, "language": "zh_CN"},
            )
            resp.raise_for_status()
            payload = resp.json()
            if dingtalk_rate_limiter.is_token_invalid_errcode(payload.get("errcode")):
                dingtalk_token_cache.clear()
                access_token = await dingtalk_token_cache.get_app_token(client)
                resp = await dingtalk_rate_limiter.execute_request(
                    client,
                    "POST",
                    DINGTALK_OAPI_DEPT_LISTSUB_URL,
                    is_paid_api=True,
                    params={"access_token": access_token},
                    json={"dept_id": parent_dt_id, "language": "zh_CN"},
                )
                resp.raise_for_status()
                payload = resp.json()
            if int(payload.get("errcode") or 0) != 0:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"拉取钉钉子部门失败 (dept={parent_dt_id}): {payload.get('errmsg')}",
                )
            for item in payload.get("result") or []:
                dt_id = int(item["dept_id"])
                if dt_id in visited:
                    continue
                visited.add(dt_id)
                departments.append(
                    {
                        "dept_id": dt_id,
                        "parent_id": parent_dt_id,
                        "name": str(item.get("name") or f"部门-{dt_id}").strip(),
                    }
                )
                queue.append(dt_id)

        users_by_union: dict[str, dict[str, Any]] = {}
        for dept in departments:
            dt_id = int(dept["dept_id"])
            cursor = 0
            for _ in range(100):  # 单部门最多 10,000 人分页上限保护
                u_resp = await dingtalk_rate_limiter.execute_request(
                    client,
                    "POST",
                    DINGTALK_OAPI_USER_LIST_URL,
                    is_paid_api=True,
                    params={"access_token": access_token},
                    json={
                        "dept_id": dt_id,
                        "cursor": cursor,
                        "size": 100,
                        "contain_access_limit": False,
                        "language": "zh_CN",
                    },
                )
                u_resp.raise_for_status()
                u_payload = u_resp.json()
                if dingtalk_rate_limiter.is_token_invalid_errcode(u_payload.get("errcode")):
                    dingtalk_token_cache.clear()
                    access_token = await dingtalk_token_cache.get_app_token(client)
                    u_resp = await dingtalk_rate_limiter.execute_request(
                        client,
                        "POST",
                        DINGTALK_OAPI_USER_LIST_URL,
                        is_paid_api=True,
                        params={"access_token": access_token},
                        json={
                            "dept_id": dt_id,
                            "cursor": cursor,
                            "size": 100,
                            "contain_access_limit": False,
                            "language": "zh_CN",
                        },
                    )
                    u_resp.raise_for_status()
                    u_payload = u_resp.json()
                if int(u_payload.get("errcode") or 0) != 0:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=f"拉取钉钉部门成员失败 (dept={dt_id}): {u_payload.get('errmsg')}",
                    )
                res_obj = u_payload.get("result") or {}
                for u in res_obj.get("list") or []:
                    if u.get("active") is False:
                        continue
                    union_id = str(u.get("unionid") or "").strip()
                    if not union_id:
                        continue
                    if union_id not in users_by_union:
                        dept_list = u.get("dept_id_list") or [dt_id]
                        primary_dt_dept = int(dept_list[0]) if dept_list else dt_id
                        users_by_union[union_id] = {
                            "unionid": union_id,
                            "userid": str(u.get("userid") or "").strip() or None,
                            "name": str(u.get("name") or union_id).strip(),
                            "job_number": str(u.get("job_number") or "").strip() or None,
                            "mobile": str(u.get("mobile") or "").strip() or None,
                            "dept_id": primary_dt_dept,
                            "title": str(u.get("title") or "").strip() or None,
                        }
                if not res_obj.get("has_more"):
                    break
                cursor = int(res_obj.get("next_cursor") or 0)

        return departments, list(users_by_union.values())


def _build_dept_paths(departments: list[dict[str, Any]]) -> dict[int, str]:
    by_id = {int(d["dept_id"]): d for d in departments}
    paths: dict[int, str] = {}

    def _resolve(dt_id: int, guard: set[int]) -> str:
        if dt_id in paths:
            return paths[dt_id]
        node = by_id.get(dt_id)
        if node is None:
            return f"/{dt_id}"
        name = str(node["name"]).strip()
        parent = node.get("parent_id")
        if parent is None or int(parent) not in by_id or int(parent) in guard:
            p = f"/{name}"
        else:
            p = f"{_resolve(int(parent), guard | {dt_id})}/{name}"
        paths[dt_id] = p[:512]
        return paths[dt_id]

    for dt_id in by_id:
        _resolve(dt_id, set())
    return paths


_sync_singleflight_lock: asyncio.Lock | None = None
_sync_singleflight_loop: asyncio.AbstractEventLoop | None = None


def _get_sync_singleflight_lock() -> asyncio.Lock:
    global _sync_singleflight_lock, _sync_singleflight_loop
    loop = asyncio.get_running_loop()
    if _sync_singleflight_lock is None or _sync_singleflight_loop is not loop:
        _sync_singleflight_lock = asyncio.Lock()
        _sync_singleflight_loop = loop
    return _sync_singleflight_lock


async def run_dingtalk_directory_sync(
    db: AsyncSession,
    *,
    mode: str | None = None,
    mock_departments: list[dict[str, Any]] | None = None,
    mock_users: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """同步钉钉部门树与成员档案（严格隔离 auth_type='dingtalk'，绝不影响本地管理员账号；内置单飞锁防重复扣额）。"""
    lock = _get_sync_singleflight_lock()
    if lock.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="钉钉通讯录同步正在进行中，已触发单飞防重保护，请稍后重试",
        )
    async with lock:
        return await _run_dingtalk_directory_sync_impl(
            db,
            mode=mode,
            mock_departments=mock_departments,
            mock_users=mock_users,
        )


async def _run_dingtalk_directory_sync_impl(
    db: AsyncSession,
    *,
    mode: str | None = None,
    mock_departments: list[dict[str, Any]] | None = None,
    mock_users: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    eff_mode = (mode or settings.DINGTALK_SYNC_MODE or "mock").strip().lower()
    if eff_mode not in ("mock", "live"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的 DINGTALK_SYNC_MODE: {eff_mode}（仅允许 mock | live）",
        )

    if eff_mode == "mock":
        departments = list(
            mock_departments if mock_departments is not None else DEFAULT_MOCK_DEPARTMENTS
        )
        users = list(mock_users if mock_users is not None else DEFAULT_MOCK_USERS)
    else:
        departments, users = await _fetch_live_departments_and_users()

    if not users:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="钉钉通讯录同步获取到 0 名在职成员，已触发空列表熔断保护，中止离职停用操作",
        )

    now = utc_now_naive()
    dept_paths = _build_dept_paths(departments)
    active_dt_dept_ids: list[int] = []

    # 第一遍：先插入/更新部门基本信息（parent_id 暂置空以避免父子顺序外键约束报错）
    for d in departments:
        dt_id = int(d["dept_id"])
        active_dt_dept_ids.append(dt_id)
        await db.execute(
            text(
                """
                INSERT INTO sys_departments (
                    id, dingtalk_dept_id, parent_id, name, dept_path, is_active, synced_at
                ) VALUES (
                    :id, :dt_id, NULL, :name, :dept_path, true, :now
                )
                ON CONFLICT (dingtalk_dept_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    dept_path = EXCLUDED.dept_path,
                    is_active = true,
                    synced_at = EXCLUDED.synced_at
                """
            ),
            {
                "id": _dept_pk(dt_id),
                "dt_id": dt_id,
                "name": str(d["name"])[:128],
                "dept_path": dept_paths.get(dt_id, "")[:512],
                "now": now,
            },
        )

    # 查回 dingtalk_dept_id -> 实际主库 id 映射，更新 parent_id
    dept_rows = (
        await db.execute(text("SELECT id, dingtalk_dept_id FROM sys_departments"))
    ).mappings().all()
    dt_to_pk = {int(r["dingtalk_dept_id"]): str(r["id"]) for r in dept_rows}

    for d in departments:
        dt_id = int(d["dept_id"])
        parent_dt = d.get("parent_id")
        parent_pk = dt_to_pk.get(int(parent_dt)) if parent_dt is not None else None
        await db.execute(
            text("UPDATE sys_departments SET parent_id = :parent_id WHERE dingtalk_dept_id = :dt_id"),
            {"parent_id": parent_pk, "dt_id": dt_id},
        )

    if active_dt_dept_ids:
        await db.execute(
            text(
                """
                UPDATE sys_departments
                SET is_active = false,
                    synced_at = :now
                WHERE is_active = true
                  AND NOT (dingtalk_dept_id = ANY(:active_ids))
                """
            ),
            {"now": now, "active_ids": active_dt_dept_ids},
        )

    # 第二遍：按 union_id 幂等 UPSERT 钉钉员工，并确保默认拥有 member 角色
    active_union_ids: list[str] = []
    upserted_users = 0
    for u in users:
        union_id = str(u.get("unionid") or "").strip()
        if not union_id:
            continue
        active_union_ids.append(union_id)
        dept_pk = dt_to_pk.get(int(u["dept_id"])) if u.get("dept_id") is not None else None
        new_id = f"usr-dt-{uuid.uuid4().hex[:16]}"
        dt_userid = str(u.get("userid") or "").strip() or None

        user_row = (
            await db.execute(
                text(
                    """
                    INSERT INTO sys_users (
                        id, auth_type, username, password_hash,
                        union_id, dingtalk_userid, name, job_number, mobile,
                        primary_dept_id, title, is_active, must_change_password, synced_at
                    ) VALUES (
                        :id, 'dingtalk', NULL, NULL,
                        :union_id, :dingtalk_userid, :name, :job_number, :mobile,
                        :primary_dept_id, :title, true, false, :now
                    )
                    ON CONFLICT (union_id) DO UPDATE SET
                        auth_type = 'dingtalk',
                        dingtalk_userid = EXCLUDED.dingtalk_userid,
                        name = EXCLUDED.name,
                        job_number = EXCLUDED.job_number,
                        mobile = EXCLUDED.mobile,
                        primary_dept_id = EXCLUDED.primary_dept_id,
                        title = EXCLUDED.title,
                        is_active = true,
                        synced_at = EXCLUDED.synced_at
                    RETURNING id
                    """
                ),
                {
                    "id": new_id,
                    "union_id": union_id,
                    "dingtalk_userid": dt_userid,
                    "name": str(u.get("name") or union_id)[:128],
                    "job_number": (str(u["job_number"])[:64] if u.get("job_number") else None),
                    "mobile": (str(u["mobile"])[:32] if u.get("mobile") else None),
                    "primary_dept_id": dept_pk,
                    "title": (str(u["title"])[:128] if u.get("title") else None),
                    "now": now,
                },
            )
        ).mappings().one()

        actual_user_id = str(user_row["id"])
        # 仅当新员工尚无任何已分配角色时赋予初始默认角色 member，绝不覆盖或污染管理员手工单独赋权的结果
        await db.execute(
            text(
                """
                INSERT INTO sys_user_roles (user_id, role_code)
                SELECT CAST(:user_id AS VARCHAR), 'member'
                WHERE NOT EXISTS (
                    SELECT 1 FROM sys_user_roles WHERE user_id = :user_id
                )
                """
            ),
            {"user_id": actual_user_id},
        )
        if union_id in settings.dingtalk_admin_union_ids:
            await db.execute(
                text(
                    """
                    INSERT INTO sys_user_roles (user_id, role_code)
                    VALUES (:user_id, 'admin')
                    ON CONFLICT (user_id, role_code) DO NOTHING
                    """
                ),
                {"user_id": actual_user_id},
            )
        upserted_users += 1

    # 第三遍（防误杀核心红线）：仅停用 auth_type = 'dingtalk' 且不在本轮在职名单中的钉钉员工，
    # 严禁影响任何 auth_type = 'local' 的本地管理员账号！
    deact_res = await db.execute(
        text(
            """
            UPDATE sys_users
            SET is_active = false,
                synced_at = :now
            WHERE auth_type = 'dingtalk'
              AND is_active = true
              AND NOT (union_id = ANY(:active_union_ids))
            """
        ),
        {"now": now, "active_union_ids": active_union_ids},
    )
    deactivated_users = int(deact_res.rowcount or 0)
    # 员工离职停用同步自动吊销名下所有活跃个人 PAT，杜绝离职后外部 CLI/IDE 残留访问权限
    pats_revoked = 0
    try:
        from app.services.fde_gateway.pat_service import revoke_tokens_for_inactive_users

        pats_revoked = await revoke_tokens_for_inactive_users(db)
    except Exception:
        logger.warning("钉钉离职同步自动吊销 PAT 跳过（表可能尚未迁移）", exc_info=True)
    await db.commit()

    # 钉钉通讯录同步后自动补齐新入职员工的群晖全拼账号（nas_username）
    try:
        from app.services.nas_username_service import backfill_nas_usernames

        await backfill_nas_usernames(db, overwrite_existing=False)
    except Exception:
        logger.warning("钉钉同步后自动补齐 nas_username 跳过", exc_info=True)

    return {
        "mode": eff_mode,
        "departments_upserted": len(active_dt_dept_ids),
        "users_upserted": upserted_users,
        "users_deactivated": deactivated_users,
        "pats_revoked": pats_revoked,
        "synced_at": now.isoformat(),
    }


async def exchange_dingtalk_code_for_union_id(auth_code: str) -> dict[str, str]:
    """使用钉钉扫码回调 authCode 换取用户 unionId（mock 模式支持本地免外网联调）。"""
    clean_code = auth_code.strip()
    if not clean_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="缺少钉钉授权码 authCode",
        )

    sync_mode = (settings.DINGTALK_SYNC_MODE or "mock").strip().lower()
    if sync_mode == "mock" and clean_code.startswith("mock_code:"):
        mock_union = clean_code.split(":", 1)[1].strip()
        if not mock_union:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="无效的 mock 授权码格式（应为 mock_code:<union_id>）",
            )
        return {"union_id": mock_union, "nick": mock_union}

    client_id = settings.effective_dingtalk_client_id
    client_secret = settings.effective_dingtalk_client_secret
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="钉钉扫码登录尚未配置（缺少 DINGTALK_CLIENT_ID 或 DINGTALK_CLIENT_SECRET）",
        )

    try:
        async with httpx.AsyncClient(
            timeout=settings.DINGTALK_API_TIMEOUT_SECONDS,
            trust_env=False,
        ) as client:
            tok_resp = await dingtalk_rate_limiter.execute_request(
                client,
                "POST",
                DINGTALK_USER_TOKEN_URL,
                is_paid_api=False,
                json={
                    "clientId": client_id,
                    "clientSecret": client_secret,
                    "code": clean_code,
                    "grantType": "authorization_code",
                },
            )
            if tok_resp.status_code >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"钉钉 userAccessToken 换取失败 (HTTP {tok_resp.status_code}): {tok_resp.text[:200]}",
                )
            tok_body = tok_resp.json()
            user_access_token = str(tok_body.get("accessToken") or "").strip()
            if not user_access_token:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="钉钉未返回有效的用户 accessToken",
                )

            me_resp = await dingtalk_rate_limiter.execute_request(
                client,
                "GET",
                DINGTALK_CURRENT_USER_URL,
                is_paid_api=False,
                headers={"x-acs-dingtalk-access-token": user_access_token},
            )
            if me_resp.status_code >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"拉取钉钉扫码用户身份失败 (HTTP {me_resp.status_code})",
                )
            me_body = me_resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"连接钉钉开放平台失败: {exc}",
        ) from exc

    union_id = str(me_body.get("unionId") or "").strip()
    if not union_id:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="钉钉用户信息中缺少 unionId（请确认已开通通讯录个人手机号/基本信息读权限）",
        )
    return {
        "union_id": union_id,
        "nick": str(me_body.get("nick") or union_id),
    }


async def _periodic_dingtalk_sync_loop() -> None:
    interval_sec = max(60, int(settings.DINGTALK_SYNC_INTERVAL_MINUTES) * 60)
    while True:
        await asyncio.sleep(interval_sec)
        if not settings.DINGTALK_SYNC_ENABLED:
            continue
        try:
            async with MainSessionLocal() as db:
                stats = await run_dingtalk_directory_sync(db)
                logger.info("Scheduled DingTalk directory sync finished: %s", stats)
        except Exception:
            logger.exception("Scheduled DingTalk directory sync failed")


def start_dingtalk_sync_scheduler() -> asyncio.Task[None] | None:
    if not settings.DINGTALK_SYNC_ENABLED:
        return None
    return asyncio.create_task(_periodic_dingtalk_sync_loop(), name="dingtalk-directory-sync")


async def stop_dingtalk_sync_scheduler(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
