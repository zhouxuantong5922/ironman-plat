"""群晖 DSM Web API 异步集成客户端（Phase 1 账号/组同步与项目目录按需建档 + Phase 2 文控文件流转基础）。

安全铁律：
1. 严格通过 SYNOLOGY_MODE=mock|live 控制，本地开发默认 mock 零外网依赖；
2. 严禁封装或调用 SYNO.FileStation.Delete，代码级贯彻“只移不删、不可变封存”规范；
3. 支持内网 HTTP 或自签 HTTPS（由 SYNOLOGY_VERIFY_SSL 控制）。
"""

from __future__ import annotations

import logging
import secrets
from typing import Any, Self

import httpx
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger("ironman.integrations.synology")

STANDARD_PROJECT_SUBDIRS: tuple[str, ...] = (
    "工程源图_CAD与SW",
    "正式发布图纸_PDF",
    "商务与合同",
    "BOM与采购清单",
    "质量与现场交付",
)


class SynologyClient:
    """群晖 DSM Web API 客户端（自动处理 Session 登录、续期与 mock 隔离）。"""

    def __init__(
        self,
        *,
        mode: str | None = None,
        base_url: str | None = None,
        account: str | None = None,
        password: str | None = None,
    ) -> None:
        self.mode = (mode or settings.SYNOLOGY_MODE or "mock").strip().lower()
        self.base_url = (base_url or settings.SYNOLOGY_BASE_URL or "").strip().rstrip("/")
        self.account = (account if account is not None else settings.SYNOLOGY_API_ACCOUNT).strip()
        self.password = password if password is not None else settings.SYNOLOGY_API_PASSWORD
        self._sid: str | None = None
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> Self:
        if self.mode == "live":
            self._client = httpx.AsyncClient(
                timeout=settings.SYNOLOGY_TIMEOUT_SECONDS,
                verify=settings.SYNOLOGY_VERIFY_SSL,
                trust_env=False,
            )
            await self.login()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        if self._client is not None:
            try:
                if self._sid:
                    await self.logout()
            except Exception:
                logger.debug("群晖 Session 登出忽略异常", exc_info=True)
            await self._client.aclose()
            self._client = None
            self._sid = None

    async def _call(
        self,
        api: str,
        method: str,
        *,
        version: int = 1,
        params: dict[str, Any] | None = None,
        http_method: str = "GET",
    ) -> dict[str, Any]:
        if self._client is None or not self.base_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="群晖 NAS Live 客户端未初始化或缺少 SYNOLOGY_BASE_URL",
            )
        req_params: dict[str, Any] = {
            "api": api,
            "version": str(version),
            "method": method,
        }
        if self._sid:
            req_params["_sid"] = self._sid
        if params:
            for k, v in params.items():
                if v is not None:
                    req_params[k] = v

        url = f"{self.base_url}/webapi/entry.cgi"
        if http_method.upper() == "POST":
            resp = await self._client.post(url, data=req_params)
        else:
            resp = await self._client.get(url, params=req_params)
        resp.raise_for_status()
        body = resp.json()
        if not body.get("success"):
            err_code = (body.get("error") or {}).get("code", "unknown")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"群晖 API 调用失败 ({api}.{method}, code={err_code})",
            )
        return dict(body.get("data") or {})

    async def login(self) -> str:
        if self.mode != "live":
            self._sid = "mock-syno-sid"
            return self._sid
        if not self.account or not self.password:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Live 模式下未配置 SYNOLOGY_API_ACCOUNT / SYNOLOGY_API_PASSWORD",
            )
        data = await self._call(
            "SYNO.API.Auth",
            "login",
            version=6,
            params={
                "account": self.account,
                "passwd": self.password,
                "session": "IronmanPlatform",
                "format": "sid",
            },
            http_method="POST",
        )
        sid = str(data.get("sid") or "").strip()
        if not sid:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="群晖登录响应未返回 sid",
            )
        self._sid = sid
        return sid

    async def logout(self) -> None:
        if self.mode != "live" or not self._sid:
            return
        await self._call(
            "SYNO.API.Auth",
            "logout",
            version=6,
            params={"session": "IronmanPlatform"},
        )

    async def list_users(self) -> dict[str, dict[str, Any]]:
        if self.mode != "live":
            return {}
        data = await self._call(
            "SYNO.Core.User",
            "list",
            version=1,
            params={"type": "local", "additional": '["email","description","expired"]'},
        )
        users: dict[str, dict[str, Any]] = {}
        for item in data.get("users") or []:
            uname = str(item.get("name") or "").strip().lower()
            if uname:
                users[uname] = dict(item)
        return users

    async def list_groups(self) -> set[str]:
        if self.mode != "live":
            return set()
        data = await self._call(
            "SYNO.Core.Group",
            "list",
            version=1,
            params={"type": "local"},
        )
        return {
            str(item.get("name") or "").strip()
            for item in (data.get("groups") or [])
            if str(item.get("name") or "").strip()
        }

    async def create_user(
        self,
        *,
        username: str,
        description: str,
        email: str,
    ) -> None:
        if self.mode != "live":
            return
        # 初始随机强密码（日常 Web 走 OIDC 免密；SMB 密码由 IT/用户后续重置）
        init_pwd = f"Im!{secrets.token_urlsafe(12)}9a"
        await self._call(
            "SYNO.Core.User",
            "create",
            version=1,
            params={
                "name": username,
                "password": init_pwd,
                "description": description[:64],
                "email": email,
                "cannot_chg_passwd": "false",
                "notify_by_email": "false",
            },
            http_method="POST",
        )

    async def set_user_expired(self, *, username: str, expired: bool) -> None:
        """停用或恢复群晖账号（严禁删除账号与个人 home 数据）。"""
        if self.mode != "live":
            return
        await self._call(
            "SYNO.Core.User",
            "set",
            version=1,
            params={
                "name": username,
                "expired": "now" if expired else "normal",
            },
            http_method="POST",
        )

    async def ensure_group_exists(self, *, group_name: str, description: str = "") -> bool:
        if self.mode != "live":
            return True
        await self._call(
            "SYNO.Core.Group",
            "create",
            version=1,
            params={"name": group_name, "description": description[:64]},
            http_method="POST",
        )
        return True

    async def set_group_members(
        self,
        *,
        group_name: str,
        add_users: list[str] | None = None,
        remove_users: list[str] | None = None,
    ) -> None:
        if self.mode != "live":
            return
        if add_users:
            await self._call(
                "SYNO.Core.Group.Member",
                "change",
                version=1,
                params={
                    "group": group_name,
                    "name": json_list_param(add_users),
                    "change_type": "add",
                },
                http_method="POST",
            )
        if remove_users:
            await self._call(
                "SYNO.Core.Group.Member",
                "change",
                version=1,
                params={
                    "group": group_name,
                    "name": json_list_param(remove_users),
                    "change_type": "remove",
                },
                http_method="POST",
            )

    async def create_folder(self, *, folder_path: str, name: str, force_parent: bool = True) -> None:
        if self.mode != "live":
            return
        await self._call(
            "SYNO.FileStation.CreateFolder",
            "create",
            version=2,
            params={
                "folder_path": json_list_param([folder_path]),
                "name": json_list_param([name]),
                "force_parent": "true" if force_parent else "false",
            },
            http_method="POST",
        )

    async def list_folder(
        self,
        *,
        folder_path: str,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """列出群晖指定目录内容（供浏览个人 /homes/<全拼>/ 选稿或浏览正式区目标子目录，零流量中转）。"""
        norm = "/" + folder_path.strip("/")
        if self.mode != "live":
            # Mock 模式提供与手册 §2.2 一致的 9+1 目录结构，便于本地完整验证全域选稿与目标目录浏览
            if norm.endswith("/待修订草稿"):
                return []
            if norm == "/PUB_公司制度与公共区" or norm.endswith("公司制度与公共区"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("公司制度", "公文模板", "正版软件白名单下载")
                ]
            if norm.endswith("/公司制度"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("行政人事制度", "财务报销制度", "质量与安全制度")
                ]
            if norm == "/DEPT_部门受控区" or norm.endswith("部门受控区"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in (
                        "工程技术中心",
                        "研发中心",
                        "采购部",
                        "质量管理部",
                        "财务部",
                        "营销部",
                        "项目部",
                        "行政人事部",
                        "数字化部",
                    )
                ]
            if norm.startswith("/DEPT_部门受控区/") and norm.count("/") == 2:
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("部门规章与SOP", "工作台账与模板", "专项业务档案")
                ]
            if norm == "/LIB_研发标准件与通用库" or norm.endswith("研发标准件与通用库"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("SolidWorks_Toolbox", "国标与外购件3D库", "图框与标准模板")
                ]
            if norm == "/SUB_摩世勒独立区" or norm.endswith("摩世勒独立区"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("外贸部", "工程技术中心", "财务部")
                ]
            if norm == "/AI_知识语料库" or norm.endswith("知识语料库"):
                return [
                    {"name": d, "path": f"{norm}/{d}", "isdir": True, "size": 0, "mtime": 1767060000}
                    for d in ("国家与行业标准", "脱敏标书与方案", "3D装配SOP", "常见问题库")
                ]
            if norm.startswith(("/PROJ_", "/PUB_", "/DEPT_", "/LIB_", "/SUB_", "/AI_")):
                return []
            return [
                {
                    "name": "待修订草稿",
                    "path": f"{norm}/待修订草稿",
                    "isdir": True,
                    "size": 0,
                    "mtime": 1767060000,
                },
                {
                    "name": "IMA202601_高压细水雾泵组总图_V1.0.pdf",
                    "path": f"{norm}/IMA202601_高压细水雾泵组总图_V1.0.pdf",
                    "isdir": False,
                    "size": 2457600,
                    "mtime": 1767060100,
                },
                {
                    "name": "仓库收发与呆滞料管理制度_V1.0.pdf",
                    "path": f"{norm}/仓库收发与呆滞料管理制度_V1.0.pdf",
                    "isdir": False,
                    "size": 842100,
                    "mtime": 1767060200,
                },
                {
                    "name": "考勤与休假管理制度_V1.0.pdf",
                    "path": f"{norm}/考勤与休假管理制度_V1.0.pdf",
                    "isdir": False,
                    "size": 612000,
                    "mtime": 1767060250,
                },
                {
                    "name": "未规范命名的测试草稿.pdf",
                    "path": f"{norm}/未规范命名的测试草稿.pdf",
                    "isdir": False,
                    "size": 512000,
                    "mtime": 1767060300,
                },
                {
                    "name": "pump_assembly_source.SLDPRT",
                    "path": f"{norm}/pump_assembly_source.SLDPRT",
                    "isdir": False,
                    "size": 15800000,
                    "mtime": 1767060400,
                },
            ]

        data = await self._call(
            "SYNO.FileStation.List",
            "list",
            version=2,
            params={
                "folder_path": norm,
                "limit": str(max(1, min(500, limit))),
                "sort_by": "mtime",
                "sort_direction": "desc",
                "additional": '["size","time"]',
            },
        )
        items: list[dict[str, Any]] = []
        for f in data.get("files") or []:
            fname = str(f.get("name") or "")
            # 过滤群晖系统隐藏目录与索引元数据
            if not fname or fname.startswith(("#", "@", ".")) or fname in ("Thumbs.db",):
                continue
            add = f.get("additional") or {}
            t_obj = add.get("time") or {}
            items.append(
                {
                    "name": fname,
                    "path": str(f.get("path") or ""),
                    "isdir": bool(f.get("isdir")),
                    "size": int(add.get("size") or 0),
                    "mtime": int(t_obj.get("mtime") or 0),
                }
            )
        # 文件夹永远置顶（Backup / 待修订草稿优先），文件按修改时间倒序，避免子文件夹被新文件顶出可视区
        items.sort(
            key=lambda it: (
                0 if it["isdir"] else 1,
                0
                if it["isdir"] and it["name"].lower() == "backup"
                else (1 if it["isdir"] and it["name"] == "待修订草稿" else 2),
                it["name"].lower() if it["isdir"] else "",
                -int(it["mtime"]) if not it["isdir"] else 0,
            )
        )
        return items

    async def get_file_info(self, *, path: str) -> dict[str, Any] | None:
        """核验群晖目标路径文件是否存在并读取元信息（大小/修改时间，不下载文件内容）。"""
        norm = "/" + path.strip("/")
        if self.mode != "live":
            fname = norm.rsplit("/", 1)[-1]
            return {"name": fname, "path": norm, "isdir": False, "size": 1048576, "mtime": 1767060500}
        data = await self._call(
            "SYNO.FileStation.List",
            "getinfo",
            version=2,
            params={
                "path": json_list_param([norm]),
                "additional": '["size","time"]',
            },
        )
        files = data.get("files") or []
        if not files:
            return None
        f = files[0]
        if f.get("code"):
            return None
        add = f.get("additional") or {}
        t_obj = add.get("time") or {}
        return {
            "name": str(f.get("name") or ""),
            "path": str(f.get("path") or norm),
            "isdir": bool(f.get("isdir")),
            "size": int(add.get("size") or 0),
            "mtime": int(t_obj.get("mtime") or 0),
        }

    async def read_file_head(self, *, path: str, max_bytes: int = 512) -> bytes | None:
        """零流量读取群晖文件前 max_bytes 字节（默认 512B），仅用于绿盾加密文件头快检。

        采用 Range + 流式截断双保护：即便群晖未响应 Range，也在读满 max_bytes 后立即断开流，绝不中转大文件。
        """
        norm = "/" + path.strip("/")
        limit = max(32, min(4096, int(max_bytes)))
        if self.mode != "live":
            from app.services.dms_encryption_guard import build_mock_file_head

            return build_mock_file_head(norm)[:limit]

        if self._client is None or not self.base_url:
            return None

        req_params: dict[str, Any] = {
            "api": "SYNO.FileStation.Download",
            "version": "2",
            "method": "download",
            "path": json_list_param([norm]),
            "mode": "download",
        }
        if self._sid:
            req_params["_sid"] = self._sid

        url = f"{self.base_url}/webapi/entry.cgi"
        buf = bytearray()
        try:
            async with self._client.stream(
                "GET",
                url,
                params=req_params,
                headers={"Range": f"bytes=0-{limit - 1}"},
            ) as resp:
                if resp.status_code not in (200, 206):
                    logger.warning(
                        "群晖文件头快检状态异常 path=%s status=%s", norm, resp.status_code
                    )
                    return None
                ctype = (resp.headers.get("content-type") or "").lower()
                async for chunk in resp.aiter_bytes(chunk_size=limit):
                    if not chunk:
                        continue
                    buf.extend(chunk)
                    if len(buf) >= limit:
                        break
                raw = bytes(buf[:limit])
                # 若群晖返回了 JSON 错误体（如权限不足/路径不存在），不要误判为加密文件
                if "application/json" in ctype and raw.lstrip().startswith(b'{"error"') or raw.lstrip().startswith(b'{"success":false'):
                    logger.warning("群晖文件头快检返回 API 错误体 path=%s", norm)
                    return None
                return raw
        except Exception:
            logger.warning("群晖文件头快检异常 path=%s", norm, exc_info=True)
            return None

    async def _copy_or_move(
        self,
        *,
        src_path: str,
        dest_folder_path: str,
        remove_src: bool,
        overwrite: bool = True,
    ) -> None:
        """NAS 内部直接 Copy / Move（Btrfs 零流量搬运；严禁调用 Delete）。"""
        if self.mode != "live":
            return
        import asyncio

        parts = [p for p in dest_folder_path.strip("/").split("/") if p]
        if len(parts) >= 2:
            parent = "/" + "/".join(parts[:-1])
            await self.create_folder(folder_path=parent, name=parts[-1], force_parent=True)

        start_data = await self._call(
            "SYNO.FileStation.CopyMove",
            "start",
            version=3,
            params={
                "path": json_list_param([src_path]),
                "dest_folder_path": dest_folder_path,
                "overwrite": "true" if overwrite else "false",
                "remove_src": "true" if remove_src else "false",
            },
            http_method="POST",
        )
        task_id = str(start_data.get("taskid") or "").strip()
        if not task_id:
            return
        for _ in range(60):
            st = await self._call(
                "SYNO.FileStation.CopyMove",
                "status",
                version=3,
                params={"taskid": task_id},
            )
            if st.get("finished"):
                return
            await asyncio.sleep(0.25)

    async def copy_file(
        self,
        *,
        src_path: str,
        dest_folder_path: str,
        overwrite: bool = True,
    ) -> None:
        """NAS 内部拷贝（用于 home->INBOX 保留个人备份、正式区->home 检出修订草稿、正式区->AI 语料库）。"""
        await self._copy_or_move(
            src_path=src_path,
            dest_folder_path=dest_folder_path,
            remove_src=False,
            overwrite=overwrite,
        )

    async def move_file(
        self,
        *,
        src_path: str,
        dest_folder_path: str,
        overwrite: bool = True,
    ) -> None:
        """NAS 内部原子移动（用于 INBOX->正式区上架、旧版/作废->历史归档冷库；严禁调用 Delete）。"""
        await self._copy_or_move(
            src_path=src_path,
            dest_folder_path=dest_folder_path,
            remove_src=True,
            overwrite=overwrite,
        )

    async def rename_file(self, *, path: str, new_name: str) -> None:
        """重命名群晖文件（用于规范重命名及归档追加 _已替代_YYYYMMDD / _已作废_YYYYMMDD 后缀）。"""
        if self.mode != "live":
            return
        await self._call(
            "SYNO.FileStation.Rename",
            "rename",
            version=2,
            params={
                "path": json_list_param([path]),
                "name": json_list_param([new_name]),
            },
            http_method="POST",
        )

    async def create_share_link(
        self,
        *,
        path: str,
        password: str,
        date_expired: str,
    ) -> str:
        """生成群晖受控外发链接（强制绑定密码 + 有效期，下载流量直走群晖）。"""
        if self.mode != "live":
            token = secrets.token_hex(8)
            base = (settings.SYNOLOGY_WEB_URL or self.base_url or "http://192.168.60.205:5000").rstrip("/")
            return f"{base}/sharing/mock_{token}"
        data = await self._call(
            "SYNO.FileStation.Sharing",
            "create",
            version=3,
            params={
                "path": path,
                "password": password,
                "date_expired": date_expired,
            },
            http_method="POST",
        )
        links = data.get("links") or []
        if links and isinstance(links[0], dict) and links[0].get("url"):
            return str(links[0]["url"])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="群晖创建外发分享链接成功但未返回 URL",
        )


def build_synology_web_url(
    *,
    nas_path: str | None = None,
    is_dir: bool | None = None,
) -> str:
    """构造可配置的群晖 Web 端跳转 URL（上传/查看/下载流量全部转出到群晖自身）。

    重要（群晖 DSM 7 FileStation3 协议要点）：
    1. 个人目录映射：后端服务账号调 API 用 `/homes/<全拼>/...`，浏览器跳转前自动映射为
       员工自己的 `/home(/<子路径>)?`；
    2. 目录尾斜杠铁律：FileStation3 的 `openfile=<path>` 会把最后一个 `/` 之后视为文件名并打开
       其父目录；若打开的是目录（尤其是顶级共享目录 `/PUB_公司制度与公共区` 或 `/home`），
       缺少尾斜杠 `/` 会被截成空路径并弹出「指定的目的地文件夹已不存在」。因此目录路径必须以 `/`
       结尾，文件路径则不加尾斜杠，并对 `launchParam` 整体做 URL 编码（含 `%2F`）。
    """
    import re
    from urllib.parse import quote

    base = (
        settings.SYNOLOGY_WEB_URL.strip()
        or settings.SYNOLOGY_BASE_URL.strip()
        or "http://192.168.60.205:5000"
    ).rstrip("/")
    if not nas_path:
        return base

    raw_ends_slash = nas_path.strip().endswith("/")
    norm = "/" + nas_path.strip("/")
    homes_root = "/" + (settings.SYNOLOGY_HOMES_ROOT or "/homes").strip("/")
    if norm == homes_root:
        browser_path = "/home"
    elif norm.startswith(f"{homes_root}/"):
        # 去掉 /homes/<username>，映射为当前登录员工自己的 /home[/<subpath>]
        rel_after_homes = norm[len(homes_root) + 1 :]
        parts = rel_after_homes.split("/", 1)
        browser_path = f"/home/{parts[1]}" if len(parts) > 1 and parts[1] else "/home"
    else:
        browser_path = norm

    # 判定目录还是文件：显式 is_dir 优先；未指定时按尾斜杠或末段无扩展名自动识别目录
    if is_dir is None:
        last_seg = browser_path.rstrip("/").rsplit("/", 1)[-1]
        has_file_ext = bool(re.search(r"\.[A-Za-z0-9]{1,8}$", last_seg))
        treat_as_dir = raw_ends_slash or not has_file_ext
    else:
        treat_as_dir = bool(is_dir)

    if treat_as_dir:
        browser_path = browser_path.rstrip("/") + "/"
    else:
        browser_path = browser_path.rstrip("/")

    encoded_param = quote(f"openfile={browser_path}", safe="")
    return f"{base}/?launchApp=SYNO.SDS.App.FileStation3.Instance&launchParam={encoded_param}"


def json_list_param(items: list[str]) -> str:
    import json

    return json.dumps(items, ensure_ascii=False)
