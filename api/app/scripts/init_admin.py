"""幂等初始化或重置本地超级管理员脚本（严禁硬编码默认密码）。

用法：
  方式 A（环境变量注入，适合自动化运维）：
    LOCAL_ADMIN_USERNAME=admin LOCAL_ADMIN_PASSWORD='YourStrongPassword!' uv run python -m app.scripts.init_admin
  方式 B（交互式安全输入）：
    cd api && uv run python -m app.scripts.init_admin
"""

import argparse
import asyncio
import getpass
import os
import sys
import uuid

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, utc_now_naive
from app.db.database import MainSessionLocal, main_engine

MIN_PASSWORD_LEN = 8


async def upsert_local_admin(
    db: AsyncSession,
    *,
    username: str,
    plain_password: str,
    display_name: str = "本地超级管理员",
    must_change_password: bool = False,
) -> dict[str, str]:
    clean_username = username.strip()
    if not clean_username:
        raise ValueError("本地管理员用户名不能为空")
    if len(plain_password) < MIN_PASSWORD_LEN:
        raise ValueError(f"本地管理员密码长度不得少于 {MIN_PASSWORD_LEN} 位")

    pwd_hash = hash_password(plain_password)
    now = utc_now_naive()

    existing = (
        await db.execute(
            text("SELECT id, auth_type FROM sys_users WHERE username = :username"),
            {"username": clean_username},
        )
    ).mappings().first()

    if existing is not None:
        if str(existing["auth_type"]) != "local":
            raise ValueError(
                f"用户名 '{clean_username}' 已被非本地账号 (auth_type={existing['auth_type']}) 占用"
            )
        user_id = str(existing["id"])
        action = "updated"
        await db.execute(
            text(
                """
                UPDATE sys_users
                SET password_hash = :password_hash,
                    name = COALESCE(NULLIF(:name, ''), name),
                    is_active = true,
                    must_change_password = :must_change,
                    synced_at = :now
                WHERE id = :id AND auth_type = 'local'
                """
            ),
            {
                "id": user_id,
                "password_hash": pwd_hash,
                "name": display_name.strip(),
                "must_change": must_change_password,
                "now": now,
            },
        )
    else:
        user_id = f"usr-local-{uuid.uuid4().hex[:16]}"
        action = "created"
        await db.execute(
            text(
                """
                INSERT INTO sys_users (
                    id, auth_type, username, password_hash, union_id, dingtalk_userid,
                    name, is_active, must_change_password, synced_at
                ) VALUES (
                    :id, 'local', :username, :password_hash, NULL, NULL,
                    :name, true, :must_change, :now
                )
                """
            ),
            {
                "id": user_id,
                "username": clean_username,
                "password_hash": pwd_hash,
                "name": display_name.strip() or clean_username,
                "must_change": must_change_password,
                "now": now,
            },
        )

    await db.execute(
        text(
            """
            INSERT INTO sys_user_roles (user_id, role_code)
            VALUES (:user_id, 'admin')
            ON CONFLICT (user_id, role_code) DO NOTHING
            """
        ),
        {"user_id": user_id},
    )
    await db.commit()
    return {"user_id": user_id, "username": clean_username, "action": action}


def _resolve_credentials(args: argparse.Namespace) -> tuple[str, str]:
    username = (args.username or os.environ.get("LOCAL_ADMIN_USERNAME") or "").strip()
    password = args.password or os.environ.get("LOCAL_ADMIN_PASSWORD") or ""

    if not username:
        if not sys.stdin.isatty():
            raise RuntimeError("非交互终端必须通过 LOCAL_ADMIN_USERNAME 提供管理员用户名")
        username = input("请输入本地管理员用户名: ").strip()

    if not password:
        if not sys.stdin.isatty():
            raise RuntimeError("非交互终端必须通过 LOCAL_ADMIN_PASSWORD 提供管理员密码")
        first = getpass.getpass(f"请输入管理员密码 (至少 {MIN_PASSWORD_LEN} 位): ")
        second = getpass.getpass("请再次输入密码确认: ")
        if first != second:
            raise RuntimeError("两次输入的密码不一致，已取消操作")
        password = first

    return username, password


async def _async_main(args: argparse.Namespace) -> int:
    try:
        username, password = _resolve_credentials(args)
        async with MainSessionLocal() as db:
            res = await upsert_local_admin(
                db,
                username=username,
                plain_password=password,
                display_name=args.name,
                must_change_password=bool(args.must_change_password),
            )
        verb = "新建" if res["action"] == "created" else "重置并激活"
        print(
            f"[OK] 已成功{verb}本地超级管理员: username='{res['username']}', "
            f"id='{res['user_id']}', role='admin'"
        )
        return 0
    except (ValueError, RuntimeError, OSError, SQLAlchemyError) as exc:
        print(f"[ERROR] 本地管理员初始化失败: {exc}", file=sys.stderr)
        return 1
    finally:
        await main_engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化或重置平台本地超级管理员账号")
    parser.add_argument("--username", default="", help="管理员用户名（未传时读取 LOCAL_ADMIN_USERNAME 或交互输入）")
    parser.add_argument("--password", default="", help="管理员密码（推荐改用环境变量 LOCAL_ADMIN_PASSWORD 或交互输入）")
    parser.add_argument("--name", default="本地超级管理员", help="管理员显示名称")
    parser.add_argument(
        "--must-change-password",
        action="store_true",
        help="标记首次登录后提示修改密码",
    )
    sys.exit(asyncio.run(_async_main(parser.parse_args())))


if __name__ == "__main__":
    main()
