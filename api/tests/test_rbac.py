import httpx
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import MainSessionLocal, main_engine, ys_mirror_engine
from app.main import app
from app.scripts.init_admin import upsert_local_admin
from app.sync.dingtalk_sync import run_dingtalk_directory_sync

TEST_JWT_SECRET = "unit-test-strong-ironman-jwt-secret-key-2026-32bytes"


async def _cleanup_auth_tables() -> None:
    async with MainSessionLocal() as db:
        await db.execute(text("DELETE FROM sys_user_roles"))
        await db.execute(text("DELETE FROM sys_users"))
        await db.execute(text("DELETE FROM sys_departments"))
        await db.commit()


@pytest.mark.asyncio
async def test_rbac_directory_single_and_batch_role_assignment_and_sync_preservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "NODE_ENV", "production")
    monkeypatch.setattr(settings, "AUTH_DEV_BYPASS", False)
    monkeypatch.setattr(settings, "AUTH_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setattr(settings, "DINGTALK_SYNC_MODE", "mock")
    monkeypatch.setattr(settings, "DINGTALK_ADMIN_UNION_ID", "")

    transport = httpx.ASGITransport(app=app)
    try:
        await _cleanup_auth_tables()

        async with MainSessionLocal() as db:
            admin_info = await upsert_local_admin(
                db,
                username="rbac_root",
                plain_password="RbacRootPassword#2026",
                display_name="权限治理管理员",
            )
            await run_dingtalk_directory_sync(db, mode="mock")

        admin_token, _ = create_access_token(
            user_id=admin_info["user_id"],
            auth_type="local",
            name="权限治理管理员",
        )
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1) 查询角色字典与部门树统计
            roles_resp = await client.get("/api/auth/rbac/roles", headers=admin_headers)
            assert roles_resp.status_code == 200
            role_codes = {r["code"] for r in roles_resp.json()["items"]}
            assert {"admin", "it_admin", "exec", "purchase", "finance", "sales"}.issubset(
                role_codes
            )

            depts_resp = await client.get("/api/auth/rbac/departments", headers=admin_headers)
            assert depts_resp.status_code == 200
            depts_body = depts_resp.json()
            assert depts_body["summary"]["total_departments"] == 6
            assert depts_body["summary"]["active_dingtalk_users"] == 3
            assert depts_body["summary"]["unassigned_dingtalk_users"] == 3
            assert depts_body["summary"]["local_admin_users"] == 1

            # 根部门 total_active_users 应聚合全部下级子部门在职人数 (3 人)
            root_dept = next(d for d in depts_body["items"] if d["dingtalk_dept_id"] == 1)
            assert root_dept["total_active_users"] == 3

            # 2) 分页查询与防注入搜索
            users_resp = await client.get(
                "/api/auth/rbac/users",
                params={"keyword": "张三"},
                headers=admin_headers,
            )
            assert users_resp.status_code == 200
            users_list = users_resp.json()["items"]
            assert len(users_list) == 1
            zhangsan = users_list[0]
            assert zhangsan["dept_name"] == "数字化部"
            assert zhangsan["roles"] == ["member"]

            inj_resp = await client.get(
                "/api/auth/rbac/users",
                params={"keyword": "' OR 1=1; DROP TABLE sys_users; --"},
                headers=admin_headers,
            )
            assert inj_resp.status_code == 200
            assert inj_resp.json()["total"] == 0

            # 3) 普通员工调用人员管理或单独赋权必须返回 HTTP 403
            emp_token, _ = create_access_token(
                user_id=zhangsan["id"],
                auth_type="dingtalk",
                name=zhangsan["name"],
            )
            emp_headers = {"Authorization": f"Bearer {emp_token}"}
            assert (
                await client.get("/api/auth/rbac/users", headers=emp_headers)
            ).status_code == 403
            assert (
                await client.put(
                    f"/api/auth/rbac/users/{zhangsan['id']}/roles",
                    json={"roles": ["admin"]},
                    headers=emp_headers,
                )
            ).status_code == 403

            # 4) 单独为张三赋权多角色组合（purchase + finance），并验证再次同步钉钉通讯录不会覆盖手工赋权
            assign_resp = await client.put(
                f"/api/auth/rbac/users/{zhangsan['id']}/roles",
                json={"roles": ["finance", "purchase"]},
                headers=admin_headers,
            )
            assert assign_resp.status_code == 200
            assert assign_resp.json()["roles"] == ["purchase", "finance"]

            async with MainSessionLocal() as db:
                await run_dingtalk_directory_sync(db, mode="mock")

            emp_me = await client.get("/api/auth/me", headers=emp_headers)
            assert emp_me.status_code == 200
            assert set(emp_me.json()["roles"]) == {"purchase", "finance"}

            # 5) 一键按部门路径智能分配默认角色（onlyUnassigned=true 不会覆盖张三的手工角色，但会将李四/王五自动分配至采购/财务）
            auto_resp = await client.post(
                "/api/auth/rbac/auto-map-dept-roles",
                json={"onlyUnassigned": True},
                headers=admin_headers,
            )
            assert auto_resp.status_code == 200
            assert auto_resp.json()["mapped_users"] == 2

            all_dt_users = (
                await client.get(
                    "/api/auth/rbac/users",
                    params={"authType": "dingtalk"},
                    headers=admin_headers,
                )
            ).json()["items"]
            by_name = {u["name"]: u for u in all_dt_users}
            assert set(by_name["张三"]["roles"]) == {"purchase", "finance"}
            assert by_name["李四"]["roles"] == ["purchase"]
            assert by_name["王五"]["roles"] == ["finance"]

            # 6) 按部门批量赋权（给采购部 dept-103 追加 sales 角色）
            batch_resp = await client.post(
                "/api/auth/rbac/users/batch-roles",
                json={
                    "deptId": "dept-103",
                    "includeSubdepts": True,
                    "roles": ["sales"],
                    "mode": "add",
                },
                headers=admin_headers,
            )
            assert batch_resp.status_code == 200
            assert batch_resp.json()["affected_users"] == 1

            # 7) 防自锁保护：禁止管理员摘除自己的 admin 角色或停用自己账号
            self_strip = await client.put(
                f"/api/auth/rbac/users/{admin_info['user_id']}/roles",
                json={"roles": ["sales"]},
                headers=admin_headers,
            )
            assert self_strip.status_code == 400

            self_disable = await client.patch(
                f"/api/auth/rbac/users/{admin_info['user_id']}/status",
                json={"isActive": False},
                headers=admin_headers,
            )
            assert self_disable.status_code == 400

            # 8) 手动停用与恢复员工账号状态
            disable_emp = await client.patch(
                f"/api/auth/rbac/users/{zhangsan['id']}/status",
                json={"isActive": False},
                headers=admin_headers,
            )
            assert disable_emp.status_code == 200
            assert (await client.get("/api/auth/me", headers=emp_headers)).status_code == 401

            enable_emp = await client.patch(
                f"/api/auth/rbac/users/{zhangsan['id']}/status",
                json={"isActive": True},
                headers=admin_headers,
            )
            assert enable_emp.status_code == 200
            assert (await client.get("/api/auth/me", headers=emp_headers)).status_code == 200
    finally:
        await _cleanup_auth_tables()
        await main_engine.dispose()
        await ys_mirror_engine.dispose()
