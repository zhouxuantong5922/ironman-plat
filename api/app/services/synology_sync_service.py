"""群晖 NAS 账号/部门组同步与项目标准 5 子目录按需建档服务。

遵循《群晖 NAS 文控治理与权限管理操作手册》：
- 仅对授权组赋 Allow，严禁全局 Deny（防多岗兼职锁死）；
- 员工离职仅执行「停用账号 + 移出所有业务组」，严禁删除账号与个人 home 数据；
- 已有项目目录不重复扫描初始化，提供按需一键建档接口供界面触发。
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import utc_now_naive
from app.integrations.synology_client import STANDARD_PROJECT_SUBDIRS, SynologyClient
from app.services.nas_username_service import backfill_nas_usernames

_INVALID_FOLDER_CHARS_RE = re.compile(r"[\\/:*?\"<>|]+")


def _dept_group_name(dept_name: str | None) -> str | None:
    clean = (dept_name or "").strip()
    if not clean:
        return None
    safe = _INVALID_FOLDER_CHARS_RE.sub("_", clean)
    return f"GRP_Dept_{safe}"


async def list_nas_user_mappings(db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.execute(
            text(
                """
                SELECT u.id, u.name, u.auth_type, u.nas_username, u.job_number,
                       u.title, u.is_active, d.name AS dept_name, d.dept_path
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                ORDER BY
                    CASE WHEN u.is_active THEN 0 ELSE 1 END ASC,
                    COALESCE(d.dept_path, '') ASC,
                    u.name ASC
                """
            )
        )
    ).mappings().all()

    items: list[dict[str, Any]] = []
    missing_cnt = 0
    for r in rows:
        nu = str(r["nas_username"] or "").strip() or None
        if not nu:
            missing_cnt += 1
        items.append(
            {
                "id": str(r["id"]),
                "name": str(r["name"] or ""),
                "auth_type": str(r["auth_type"] or ""),
                "nas_username": nu,
                "job_number": str(r["job_number"]) if r["job_number"] else None,
                "dept_name": str(r["dept_name"]) if r["dept_name"] else None,
                "dept_path": str(r["dept_path"]) if r["dept_path"] else None,
                "title": str(r["title"]) if r["title"] else None,
                "is_active": bool(r["is_active"]),
                "nas_group_name": _dept_group_name(r["dept_name"]) if r["is_active"] else None,
            }
        )
    return {
        "items": items,
        "total": len(items),
        "missing_nas_username_count": missing_cnt,
    }


async def sync_dingtalk_users_to_synology(
    db: AsyncSession,
    *,
    dry_run: bool = True,
    operator_id: str | None = None,
) -> dict[str, Any]:
    """按钉钉通讯录同步群晖本地全拼账号与部门组（支持 dry_run 预演与 mock/live 隔离）。"""
    await backfill_nas_usernames(db, overwrite_existing=False)

    rows = (
        await db.execute(
            text(
                """
                SELECT u.id, u.name, u.auth_type, u.nas_username, u.job_number,
                       u.title, u.is_active, d.name AS dept_name
                FROM sys_users u
                LEFT JOIN sys_departments d ON d.id = u.primary_dept_id
                WHERE u.auth_type = 'dingtalk'
                  AND u.nas_username IS NOT NULL
                  AND u.nas_username <> ''
                ORDER BY u.is_active DESC, u.nas_username ASC
                """
            )
        )
    ).mappings().all()

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    email_domain = (settings.OIDC_EMAIL_DOMAIN or "ironman.local").strip()

    users_checked = len(rows)
    users_created = 0
    users_updated = 0
    users_disabled = 0
    planned_actions: list[dict[str, Any]] = []
    dept_groups: dict[str, list[str]] = {}
    offboard_accounts: list[str] = []

    for r in rows:
        uname = str(r["nas_username"]).strip().lower()
        display_name = str(r["name"] or uname)
        dept_name = str(r["dept_name"] or "").strip() or None
        grp = _dept_group_name(dept_name)
        if bool(r["is_active"]):
            if grp:
                dept_groups.setdefault(grp, []).append(uname)
        else:
            offboard_accounts.append(uname)

    if eff_mode == "live" and not dry_run:
        async with SynologyClient(mode="live") as client:
            remote_users = await client.list_users()
            remote_groups = await client.list_groups()

            # 1. 确保全部部门组存在（只建组赋 Allow，严禁全局 Deny）
            for grp in sorted(dept_groups.keys()):
                if grp not in remote_groups:
                    await client.ensure_group_exists(group_name=grp, description=f"钉钉部门同步组: {grp}")
                    remote_groups.add(grp)

            # 2. 在职员工：建号/恢复启用 + 归属部门组
            for r in rows:
                uname = str(r["nas_username"]).strip().lower()
                display_name = str(r["name"] or uname)
                dept_name = str(r["dept_name"] or "").strip() or ""
                is_active = bool(r["is_active"])
                existing = remote_users.get(uname)

                if is_active:
                    if existing is None:
                        await client.create_user(
                            username=uname,
                            description=f"{display_name} ({dept_name})" if dept_name else display_name,
                            email=f"{uname}@{email_domain}",
                        )
                        users_created += 1
                        planned_actions.append(
                            {"action": "create_user", "nas_username": uname, "name": display_name, "group": _dept_group_name(dept_name)}
                        )
                    else:
                        if str(existing.get("expired") or "normal") == "now":
                            await client.set_user_expired(username=uname, expired=False)
                        users_updated += 1
                else:
                    if existing is not None and str(existing.get("expired") or "normal") != "now":
                        await client.set_user_expired(username=uname, expired=True)
                        users_disabled += 1
                        planned_actions.append(
                            {"action": "disable_offboard_user", "nas_username": uname, "name": display_name, "note": "仅停用移组，保留home资产"}
                        )

            # 3. 部门组成员增量对齐 + 离职账号移出全部业务部门组
            for grp, members in dept_groups.items():
                await client.set_group_members(group_name=grp, add_users=members)
            if offboard_accounts:
                for grp in sorted(remote_groups):
                    if grp.startswith("GRP_Dept_") or grp == "GRP_Doc_Controllers":
                        await client.set_group_members(
                            group_name=grp, remove_users=offboard_accounts
                        )
    else:
        # mock 模式或 dry_run 预演：生成确定性变更预览（绝不触碰外部网络）
        for r in rows:
            uname = str(r["nas_username"]).strip().lower()
            display_name = str(r["name"] or uname)
            dept_name = str(r["dept_name"] or "").strip() or None
            grp = _dept_group_name(dept_name)
            if bool(r["is_active"]):
                users_created += 1
                planned_actions.append(
                    {
                        "action": "ensure_active_user",
                        "nas_username": uname,
                        "name": display_name,
                        "group": grp,
                    }
                )
            else:
                users_disabled += 1
                planned_actions.append(
                    {
                        "action": "disable_offboard_user",
                        "nas_username": uname,
                        "name": display_name,
                        "note": "停用账号并移出业务组（保留home数据）",
                    }
                )

    groups_synced = len(dept_groups)
    mode_tag = "预演(dry-run)" if dry_run else f"{eff_mode.upper()}执行"
    summary = (
        f"[{mode_tag}] 核对 {users_checked} 名钉钉员工：建号/纳管 {users_created}、更新 {users_updated}、"
        f"离职停权 {users_disabled}、部门组 {groups_synced} 个"
    )
    log_id = f"naslog-{uuid.uuid4().hex[:20]}"
    await db.execute(
        text(
            """
            INSERT INTO dms_nas_sync_logs (
                id, sync_mode, trigger_type, status,
                users_checked, users_created, users_updated, users_disabled, groups_synced,
                summary, details_json, operator_id, created_at
            ) VALUES (
                :id, :sync_mode, :trigger_type, 'succeeded',
                :checked, :created, :updated, :disabled, :groups,
                :summary, CAST(:details AS jsonb), :operator_id, :now
            )
            """
        ),
        {
            "id": log_id,
            "sync_mode": eff_mode,
            "trigger_type": "dry_run" if dry_run else "manual",
            "checked": users_checked,
            "created": users_created,
            "updated": users_updated,
            "disabled": users_disabled,
            "groups": groups_synced,
            "summary": summary,
            "details": json.dumps({"sample_actions": planned_actions[:50]}, ensure_ascii=False),
            "operator_id": operator_id,
            "now": utc_now_naive(),
        },
    )
    await db.commit()

    return {
        "sync_log_id": log_id,
        "sync_mode": eff_mode,
        "dry_run": dry_run,
        "status": "succeeded",
        "users_checked": users_checked,
        "users_created": users_created,
        "users_updated": users_updated,
        "users_disabled": users_disabled,
        "groups_synced": groups_synced,
        "summary": summary,
        "planned_actions": planned_actions[:80],
    }


async def init_synology_project_dirs(
    db: AsyncSession,
    *,
    business_line: str,
    project_code: str,
    project_name: str,
    operator_id: str | None = None,
) -> dict[str, Any]:
    """按需为单个新项目在群晖 PROJ_项目交付主库 下创建标准 5 大子目录（对齐手册 2.3 节）。"""
    safe_code = _INVALID_FOLDER_CHARS_RE.sub("", project_code.strip())
    safe_name = _INVALID_FOLDER_CHARS_RE.sub("_", project_name.strip())
    folder_name = f"{safe_code}_{safe_name}"
    root = (settings.SYNOLOGY_PROJECT_ROOT or "/PROJ_项目交付主库").rstrip("/")
    parent_path = f"{root}/{business_line}"
    project_folder_path = f"{parent_path}/{folder_name}"

    eff_mode = (settings.SYNOLOGY_MODE or "mock").strip().lower()
    created_subdirs: list[str] = []
    if eff_mode == "live":
        async with SynologyClient(mode="live") as client:
            await client.create_folder(folder_path=parent_path, name=folder_name, force_parent=True)
            for sub in STANDARD_PROJECT_SUBDIRS:
                await client.create_folder(
                    folder_path=project_folder_path, name=sub, force_parent=True
                )
                created_subdirs.append(f"{project_folder_path}/{sub}")
    else:
        for sub in STANDARD_PROJECT_SUBDIRS:
            created_subdirs.append(f"{project_folder_path}/{sub}")

    summary = f"[{eff_mode.upper()}] 项目建档 {project_folder_path}（5 大标准子目录）"
    await db.execute(
        text(
            """
            INSERT INTO dms_nas_sync_logs (
                id, sync_mode, trigger_type, status,
                users_checked, users_created, users_updated, users_disabled, groups_synced,
                summary, details_json, operator_id, created_at
            ) VALUES (
                :id, :sync_mode, 'project_init', 'succeeded',
                0, 0, 0, 0, 0,
                :summary, CAST(:details AS jsonb), :operator_id, :now
            )
            """
        ),
        {
            "id": f"naslog-{uuid.uuid4().hex[:20]}",
            "sync_mode": eff_mode,
            "summary": summary,
            "details": json.dumps(
                {"project_folder_path": project_folder_path, "subdirs": created_subdirs},
                ensure_ascii=False,
            ),
            "operator_id": operator_id,
            "now": utc_now_naive(),
        },
    )
    await db.commit()

    return {
        "sync_mode": eff_mode,
        "project_folder_path": project_folder_path,
        "created_subdirs": created_subdirs,
        "message": (
            f"已在群晖创建项目标准 5 大子目录：{project_folder_path}"
            if eff_mode == "live"
            else f"[Mock 模式演练] 已生成项目标准 5 大子目录规划：{project_folder_path}（切换 SYNOLOGY_MODE=live 后直连群晖创建）"
        ),
    }


async def list_nas_sync_logs(db: AsyncSession, *, limit: int = 30) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT id, sync_mode, trigger_type, status,
                       users_checked, users_created, users_updated, users_disabled, groups_synced,
                       summary, operator_id, created_at
                FROM dms_nas_sync_logs
                ORDER BY created_at DESC
                LIMIT :lim
                """
            ),
            {"lim": max(1, min(100, int(limit)))},
        )
    ).mappings().all()
    return [
        {
            "id": str(r["id"]),
            "sync_mode": str(r["sync_mode"]),
            "trigger_type": str(r["trigger_type"]),
            "status": str(r["status"]),
            "users_checked": int(r["users_checked"] or 0),
            "users_created": int(r["users_created"] or 0),
            "users_updated": int(r["users_updated"] or 0),
            "users_disabled": int(r["users_disabled"] or 0),
            "groups_synced": int(r["groups_synced"] or 0),
            "summary": r["summary"],
            "operator_id": r["operator_id"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else "",
        }
        for r in rows
    ]
