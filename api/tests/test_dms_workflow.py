"""Phase 2 群晖 NAS 文控零流量控制面端到端集成测试：
1. 个人 home 目录浏览、源图防错拦截、标准编码自动生成、另存副本（不覆盖原文件）与改编码另存新份；
2. 全域 6 大受控区（公司公共/部门/项目/标准件库/摩世勒独立区/AI 语料库）规则与目录浏览；
3. 文控角色隔离与差异化审批：
   - 新增 dms_controller（文控专员）与 dms_manager（部门主管）角色过滤；
   - 默认日常发布/修订升版/转 AI 免主管审（文控直审），历史作废强制部门主管必审；
   - 严格权责隔离：非指派文控（含其他文控及管理员）直接越权审核拦截 403；
   - 明确转委派机制：文控选错转派其他文控、管理员明确转委派给自己代审留痕后再审核；
   - 发起人待审前撤回申请（升版自动恢复草稿检出态）与审批开关动态切换。
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.auth import get_current_user
from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.main import app


def _make_user(uid: str, name: str, username: str, roles: list[str], *, is_admin: bool = False) -> dict:
    return {
        "id": uid,
        "username": username,
        "name": name,
        "dept_name": "工程技术中心",
        "roles": roles,
        "effective_role_codes": roles,
        "is_admin": is_admin,
        "is_active": True,
    }


async def _seed_test_users() -> dict[str, dict]:
    users = {
        "emp": _make_user("pytest-dms-emp", "测试员工", "ceshiyuangong", ["eng_tech"]),
        "ctrl_a": _make_user("pytest-dms-ctrl-a", "测试文控甲", "ceshiwenkongjia", ["eng_tech", "dms_controller"]),
        "ctrl_b": _make_user("pytest-dms-ctrl-b", "测试文控乙", "ceshiwenkongyi", ["finance", "dms_controller"]),
        "mgr_a": _make_user("pytest-dms-mgr-a", "测试主管甲", "ceshizhuguanjia", ["eng_tech", "dms_manager"]),
        "admin": _make_user("pytest-dms-admin", "测试管理员", "ceshiguanliyuan", ["admin", "it_admin"], is_admin=True),
    }
    async with MainSessionLocal() as db:
        for u in users.values():
            await db.execute(
                text(
                    """
                    INSERT INTO sys_users (
                        id, auth_type, username, password_hash, name, nas_username, is_active
                    ) VALUES (
                        :id, 'local', :uname, 'pytest-placeholder-hash', :name, :nas, true
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        name = EXCLUDED.name,
                        nas_username = EXCLUDED.nas_username,
                        is_active = true
                    """
                ),
                {"id": u["id"], "uname": u["username"], "name": u["name"], "nas": u["username"]},
            )
            await db.execute(text("DELETE FROM sys_user_roles WHERE user_id = :id"), {"id": u["id"]})
            for rc in u["roles"]:
                await db.execute(
                    text(
                        "INSERT INTO sys_user_roles (user_id, role_code) VALUES (:id, :rc) ON CONFLICT DO NOTHING"
                    ),
                    {"id": u["id"], "rc": rc},
                )
        # 确保治理开关处于默认状态（发布/升版/转AI默认文控直审，作废强制主管必审）
        await db.execute(
            text(
                """
                UPDATE dms_governance_settings
                SET require_manager_for_publish = false,
                    require_manager_for_upgrade = false,
                    require_manager_for_to_ai = false,
                    require_manager_for_obsolete = true,
                    allow_self_approve = true
                WHERE id = 'default'
                """
            )
        )
        await db.commit()
    return users


async def _cleanup_test_data(
    *,
    doc_ids: list[str],
    req_ids: list[str],
    checkout_ids: list[str],
    user_ids: list[str],
) -> None:
    async with MainSessionLocal() as db:
        if checkout_ids:
            await db.execute(
                text("DELETE FROM dms_draft_checkouts WHERE id = ANY(:ids)"),
                {"ids": checkout_ids},
            )
        if doc_ids:
            await db.execute(
                text("DELETE FROM dms_audit_logs WHERE document_id = ANY(:ids)"),
                {"ids": doc_ids},
            )
            await db.execute(
                text("DELETE FROM dms_documents WHERE id = ANY(:ids)"),
                {"ids": doc_ids},
            )
        if req_ids:
            await db.execute(
                text("DELETE FROM dms_audit_logs WHERE request_id = ANY(:ids)"),
                {"ids": req_ids},
            )
            await db.execute(
                text("DELETE FROM dms_change_requests WHERE id = ANY(:ids)"),
                {"ids": req_ids},
            )
        if user_ids:
            await db.execute(
                text("DELETE FROM dms_audit_logs WHERE actor_id = ANY(:ids)"),
                {"ids": user_ids},
            )
            await db.execute(
                text("DELETE FROM sys_users WHERE id = ANY(:ids)"),
                {"ids": user_ids},
            )
        await db.execute(
            text(
                """
                UPDATE dms_governance_settings
                SET require_manager_for_publish = false,
                    require_manager_for_upgrade = false,
                    require_manager_for_to_ai = false,
                    require_manager_for_obsolete = true,
                    allow_self_approve = true
                WHERE id = 'default'
                """
            )
        )
        await db.commit()


@pytest.mark.asyncio
async def test_dms_nas_native_control_plane_full_lifecycle() -> None:
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    old_web_url = settings.SYNOLOGY_WEB_URL
    test_project_code = "PYTESTDMS2026"
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []
    created_checkout_ids: list[str] = []
    users: dict[str, dict] = {}
    active_actor: dict = {}

    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"
    settings.SYNOLOGY_WEB_URL = "http://192.168.60.205:5000"

    try:
        await main_engine.dispose()
        users = await _seed_test_users()
        active_actor.update(users["emp"])
        app.dependency_overrides[get_current_user] = lambda: dict(active_actor)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            # 1) 浏览个人 /homes/<nas_username>/ 目录，校验跳转 URL
            home_resp = await ac.get("/api/dms/home-files")
            assert home_resp.status_code == 200
            home_data = home_resp.json()
            home_root = home_data["home_root"]
            assert home_root == "/homes/ceshiyuangong"
            assert home_data["synology_home_url"].startswith("http://192.168.60.205:5000/")
            assert "openfile%3D%2Fhome%2F" in home_data["synology_home_url"]
            assert "/homes/" not in home_data["synology_home_url"]

            # 2) 移交前实时校验：源图 .SLDPRT 拦截 + 非规范文件名警告 + 规范文件名通过
            bad_cad = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "高压细水雾泵组总图",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": test_project_code,
                    "project_name": "测试储能站",
                    "project_subdir": "正式发布图纸_PDF",
                    "source_nas_path": f"{home_root}/pump_assembly_source.SLDPRT",
                    "original_file_name": "pump_assembly_source.SLDPRT",
                },
            )
            assert bad_cad.status_code == 200
            assert bad_cad.json()["blocked_reason"] is not None

            # 3) 首次发布默认跳过部门主管（文控直审），但必须指定具 dms_controller 角色的人员
            no_ctrl = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "高压细水雾泵组总图",
                    "root_zone": "PROJ_项目交付主库",
                    "dept_name": "工程技术中心",
                    "business_line": "储能_宁德项目",
                    "project_code": test_project_code,
                    "project_name": "测试储能站",
                    "project_subdir": "正式发布图纸_PDF",
                    "version_bump": "initial",
                    "change_reason": "未选文控拦截测试",
                    "source_nas_path": f"{home_root}/未规范命名的测试草稿.pdf",
                    "auto_rename_to_standard": True,
                },
            )
            assert no_ctrl.status_code == 400

            pub_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "高压细水雾泵组总图",
                    "root_zone": "PROJ_项目交付主库",
                    "dept_name": "工程技术中心",
                    "business_line": "储能_宁德项目",
                    "project_code": test_project_code,
                    "project_name": "测试储能站",
                    "project_subdir": "正式发布图纸_PDF",
                    "security_level": "internal",
                    "version_bump": "initial",
                    "change_reason": "首次定版发布",
                    "source_nas_path": f"{home_root}/未规范命名的测试草稿.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert pub_resp.status_code == 200
            pub_req = pub_resp.json()
            created_req_ids.append(pub_req["id"])
            # 默认免主管审，直达文控核验阶段
            assert pub_req["status"] == "pending_controller"
            assert pub_req["manager_status"] == "skipped"
            assert pub_req["controller_id"] == users["ctrl_a"]["id"]
            assert pub_req["standardized_file_name"] == f"{test_project_code}_高压细水雾泵组总图_V1.0.pdf"

            # 3b) 严格权责隔离：非指派文控（ctrl_b）与管理员（admin）直接越权审核必须报 403！
            active_actor.clear()
            active_actor.update(users["ctrl_b"])
            other_ctrl_try = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert other_ctrl_try.status_code == 403

            active_actor.clear()
            active_actor.update(users["admin"])
            admin_direct_try = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert admin_direct_try.status_code == 403

            # 3c) 选错文控转委派：ctrl_a 转委派给 ctrl_b，之后 ctrl_b 合法审核通过上架
            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            reassign_resp = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/reassign",
                json={
                    "target_role": "controller",
                    "target_user_id": users["ctrl_b"]["id"],
                    "reason": "归口部门选错，转委派给文控乙处理",
                },
            )
            assert reassign_resp.status_code == 200
            assert reassign_resp.json()["request"]["controller_id"] == users["ctrl_b"]["id"]
            assert len(reassign_resp.json()["request"]["delegation_log"]) == 1

            active_actor.clear()
            active_actor.update(users["ctrl_b"])
            ctrl_block = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": False, "security_ok": True},
            )
            assert ctrl_block.status_code == 400

            ctrl_resp = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={
                    "decision": "approve",
                    "comment": "三项核验通过正式上架",
                    "naming_ok": True,
                    "version_ok": True,
                    "security_ok": True,
                },
            )
            assert ctrl_resp.status_code == 200
            doc_id = ctrl_resp.json()["document_id"]
            assert doc_id
            created_doc_ids.append(doc_id)

            # 4) 升版闭环（方案 A：检出草稿 -> 提交修订申请，仅需文控审批）+ 发起人撤回恢复草稿态
            active_actor.clear()
            active_actor.update(users["emp"])
            co_resp = await ac.post(
                f"/api/dms/documents/{doc_id}/checkout-draft",
                json={"version_bump": "minor"},
            )
            assert co_resp.status_code == 200
            co_item = co_resp.json()
            created_checkout_ids.append(co_item["id"])
            assert co_item["target_version"] == "V1.1"

            # 首次提交后由发起人撤回，草稿自动恢复 checked_out 状态
            upg_w = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "upgrade",
                    "document_id": doc_id,
                    "checkout_id": co_item["id"],
                    "version_bump": "minor",
                    "change_reason": "准备撤回测试",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert upg_w.status_code == 200
            created_req_ids.append(upg_w.json()["id"])
            wd_resp = await ac.post(f"/api/dms/requests/{upg_w.json()['id']}/withdraw")
            assert wd_resp.status_code == 200
            assert wd_resp.json()["request"]["status"] == "withdrawn"

            # 重新提交升版 -> 默认直达文控审批
            upg_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "upgrade",
                    "document_id": doc_id,
                    "checkout_id": co_item["id"],
                    "version_bump": "minor",
                    "change_reason": "优化法兰孔距 180mm",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert upg_resp.status_code == 200
            upg_req = upg_resp.json()
            created_req_ids.append(upg_req["id"])
            assert upg_req["status"] == "pending_controller"

            # 管理员明确转委派给自己代审，留痕后再执行审核通过！
            active_actor.clear()
            active_actor.update(users["admin"])
            takeover = await ac.post(
                f"/api/dms/requests/{upg_req['id']}/reassign",
                json={
                    "target_role": "controller",
                    "target_user_id": users["admin"]["id"],
                    "reason": "文控甲今日休假，管理员明确转委派代审",
                },
            )
            assert takeover.status_code == 200
            assert takeover.json()["request"]["delegation_log"][-1]["is_admin_takeover"] is True

            upg_exec = await ac.post(
                f"/api/dms/requests/{upg_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert upg_exec.status_code == 200

            detail = (await ac.get(f"/api/dms/documents/{doc_id}")).json()
            assert detail["document"]["current_version"] == "V1.1"
            old_v = next(v for v in detail["versions"] if v["status"] == "superseded")
            assert "/ARC_历史归档冷库/历史替代版/" in old_v["nas_path"]

            # 5) 移交 AI 语料库（默认文控直审）
            active_actor.clear()
            active_actor.update(users["emp"])
            ai_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "to_ai",
                    "document_id": doc_id,
                    "root_zone": "AI_知识语料库",
                    "ai_category": "脱敏标书与方案",
                    "security_level": "internal",
                    "version_bump": "ai_copy",
                    "change_reason": "已脱敏移交 WeKnora",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert ai_resp.status_code == 200
            ai_req = ai_resp.json()
            created_req_ids.append(ai_req["id"])
            assert ai_req["status"] == "pending_controller"

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            ai_exec = await ac.post(
                f"/api/dms/requests/{ai_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert ai_exec.status_code == 200
            created_doc_ids.append(ai_exec.json()["document_id"])

            # 6) 受控外发链接创建与吊销
            share_resp = await ac.post(
                f"/api/dms/documents/{doc_id}/share-links",
                json={"recipient_org": "宁德新能源测试客户", "expires_days": 7},
            )
            assert share_resp.status_code == 200
            assert (await ac.post(f"/api/dms/share-links/{share_resp.json()['id']}/revoke")).status_code == 200

            # 7) 历史作废：强制必须经部门主管审批！（不填 manager_id 必拦 400）
            obs_no_mgr = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "obsolete",
                    "document_id": doc_id,
                    "version_bump": "obsolete",
                    "change_reason": "缺少部门主管拦截测试",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert obs_no_mgr.status_code == 400

            obs_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "obsolete",
                    "document_id": doc_id,
                    "version_bump": "obsolete",
                    "change_reason": "型号停产作废封存",
                    "manager_id": users["mgr_a"]["id"],
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert obs_resp.status_code == 200
            obs_req = obs_resp.json()
            created_req_ids.append(obs_req["id"])
            assert obs_req["status"] == "pending_manager"

            # 非指定主管直接点主管同意必拦 403
            wrong_mgr = await ac.post(
                f"/api/dms/requests/{obs_req['id']}/manager-decide",
                json={"decision": "approve"},
            )
            assert wrong_mgr.status_code == 403

            # 指定部门主管同意 -> 转回文控执行封存
            active_actor.clear()
            active_actor.update(users["mgr_a"])
            assert (
                await ac.post(
                    f"/api/dms/requests/{obs_req['id']}/manager-decide",
                    json={"decision": "approve", "comment": "同意停产作废"},
                )
            ).status_code == 200

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            obs_exec = await ac.post(
                f"/api/dms/requests/{obs_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert obs_exec.status_code == 200
            detail_after = (await ac.get(f"/api/dms/documents/{doc_id}")).json()
            assert detail_after["document"]["status"] == "obsolete"
            assert "/ARC_历史归档冷库/已作废文件/" in detail_after["document"]["nas_path"]
            assert "_已作废_" in detail_after["document"]["file_name"]

            # 作废后禁止再次外发
            forbid_share = await ac.post(
                f"/api/dms/documents/{doc_id}/share-links",
                json={"recipient_org": "非法外发测试", "expires_days": 3},
            )
            assert forbid_share.status_code == 400
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        settings.SYNOLOGY_WEB_URL = old_web_url
        await _cleanup_test_data(
            doc_ids=created_doc_ids,
            req_ids=created_req_ids,
            checkout_ids=created_checkout_ids,
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_global_zones_public_dept_lib_and_subsidiary_isolation() -> None:
    """验证公司公共区、部门受控区、标准件库与摩世勒独立区（含独立待审箱/归档、细分子目录浏览与审批开关）。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []
    users: dict[str, dict] = {}
    active_actor: dict = {}

    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    try:
        await main_engine.dispose()
        users = await _seed_test_users()
        active_actor.update(users["admin"])
        app.dependency_overrides[get_current_user] = lambda: dict(active_actor)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            # 1) 概览接口返回全部 6 大正式区 + 角色隔离后的 controllers / managers + governance 开关
            ov = (await ac.get("/api/dms/overview")).json()
            assert [z["key"] for z in ov["zones"]] == [
                "PUB_公司制度与公共区",
                "DEPT_部门受控区",
                "PROJ_项目交付主库",
                "LIB_研发标准件与通用库",
                "SUB_摩世勒独立区",
                "AI_知识语料库",
            ]
            assert any(c["id"] == users["ctrl_a"]["id"] for c in ov["controllers"])
            assert all(c["id"] != users["emp"]["id"] for c in ov["controllers"])
            assert any(m["id"] == users["mgr_a"]["id"] for m in ov["managers"])
            assert ov["governance"]["require_manager_for_publish"] is False
            assert ov["governance"]["require_manager_for_obsolete"] is True

            # 2) 浏览正式区子目录 + 路径穿越拦截
            pub_browse = await ac.get("/api/dms/zone-folders", params={"root_zone": "PUB_公司制度与公共区"})
            assert pub_browse.status_code == 200
            assert {f["name"] for f in pub_browse.json()["folders"]} >= {"公司制度", "公文模板"}
            assert (
                await ac.get(
                    "/api/dms/zone-folders",
                    params={"root_zone": "PUB_公司制度与公共区", "subpath": "../SYS_IT运维与备份"},
                )
            ).status_code == 400

            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]

            # 3) 公司公共区发布（文控直审）
            pub_ok = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "考勤与休假管理制度",
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "target_subpath": "行政人事制度",
                    "dept_name": "行政人事部",
                    "security_level": "public",
                    "version_bump": "initial",
                    "change_reason": "2026 公司考勤制度正式发布",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert pub_ok.status_code == 200
            pub_req = pub_ok.json()
            created_req_ids.append(pub_req["id"])
            assert pub_req["status"] == "pending_controller"
            assert pub_req["target_nas_path"] == "/PUB_公司制度与公共区/公司制度/行政人事制度/考勤与休假管理制度_V1.0.pdf"

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            pub_exec = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert pub_exec.status_code == 200
            created_doc_ids.append(pub_exec.json()["document_id"])

            # 4) 摩世勒独立区发布 + 强制主管审批后作废（验证独立待审箱 & 独立历史归档）
            active_actor.clear()
            active_actor.update(users["admin"])
            sub_ok = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "摩世勒外贸报关流程",
                    "root_zone": "SUB_摩世勒独立区",
                    "dept_name": "外贸部",
                    "version_bump": "initial",
                    "change_reason": "子公司独立区发布",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_ok.status_code == 200
            sub_req = sub_ok.json()
            created_req_ids.append(sub_req["id"])
            assert sub_req["inbox_nas_path"] == "/SUB_摩世勒独立区/待审交稿箱/外贸部/摩世勒外贸报关流程_V1.0.pdf"

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            sub_exec = await ac.post(
                f"/api/dms/requests/{sub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert sub_exec.status_code == 200
            sub_doc_id = sub_exec.json()["document_id"]
            created_doc_ids.append(sub_doc_id)

            sub_obs = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "obsolete",
                    "document_id": sub_doc_id,
                    "version_bump": "obsolete",
                    "change_reason": "子公司旧流程废止",
                    "manager_id": users["mgr_a"]["id"],
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_obs.status_code == 200
            sub_obs_req = sub_obs.json()
            created_req_ids.append(sub_obs_req["id"])
            assert sub_obs_req["status"] == "pending_manager"

            active_actor.clear()
            active_actor.update(users["mgr_a"])
            assert (
                await ac.post(
                    f"/api/dms/requests/{sub_obs_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            assert (
                await ac.post(
                    f"/api/dms/requests/{sub_obs_req['id']}/controller-decide",
                    json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
                )
            ).status_code == 200
            sub_after = (await ac.get(f"/api/dms/documents/{sub_doc_id}")).json()["document"]
            assert sub_after["status"] == "obsolete"
            assert sub_after["nas_path"].startswith("/SUB_摩世勒独立区/历史归档/已作废文件/")

            # 5) 管理员动态开启「首次发布需部门主管审批」开关验证
            active_actor.clear()
            active_actor.update(users["admin"])
            sw = await ac.put(
                "/api/dms/governance/settings",
                json={
                    "require_manager_for_publish": True,
                    "require_manager_for_upgrade": False,
                    "require_manager_for_to_ai": False,
                    "allow_self_approve": True,
                },
            )
            assert sw.status_code == 200
            assert sw.json()["require_manager_for_publish"] is True
            assert sw.json()["require_manager_for_obsolete"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        await _cleanup_test_data(
            doc_ids=created_doc_ids,
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_standard_coding_auto_generate_home_copy_and_recode_non_destructive() -> None:
    """验证标准编码规则、批量自动生成、逐一改码另存副本（不覆盖原稿）与已发布文档改编码另存新份（不覆盖原版）。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []
    users: dict[str, dict] = {}
    active_actor: dict = {}

    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    try:
        await main_engine.dispose()
        users = await _seed_test_users()
        active_actor.update(users["emp"])
        app.dependency_overrides[get_current_user] = lambda: dict(active_actor)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            rules_resp = await ac.get("/api/dms/coding-rules")
            assert rules_resp.status_code == 200
            assert len(rules_resp.json()) == 6

            gen_resp = await ac.post(
                "/api/dms/generate-doc-code",
                json={"root_zone": "DEPT_部门受控区", "dept_name": "财务部", "count": 2},
            )
            assert gen_resp.status_code == 200
            code_1 = gen_resp.json()["items"][0]["doc_code"]
            code_2 = gen_resp.json()["items"][1]["doc_code"]
            assert code_1.startswith("TR-DEPT-FIN-") and code_1 != code_2

            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]
            copy_resp = await ac.post(
                "/api/dms/home-files/create-coded-copy",
                json={
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "doc_code": code_1,
                    "title": "费用报销管理办法",
                    "version": "V1.0",
                },
            )
            assert copy_resp.status_code == 200
            assert copy_resp.json()["source_preserved"] is True
            assert copy_resp.json()["copy_file_name"] == f"{code_1}_费用报销管理办法_V1.0.pdf"

            pub_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "费用报销管理办法",
                    "doc_code": code_1,
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "财务部",
                    "version_bump": "initial",
                    "change_reason": "按标准编码首次发布",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert pub_resp.status_code == 200
            pub_req = pub_resp.json()
            created_req_ids.append(pub_req["id"])
            assert pub_req["doc_code"] == code_1
            assert pub_req["inbox_nas_path"] == f"/INBOX_待审交稿箱/财务部/{code_1}_费用报销管理办法_V1.0.pdf"

            dup_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "重复编码测试",
                    "doc_code": code_1,
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "财务部",
                    "change_reason": "重复编码拦截验证",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert dup_resp.status_code == 409

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            exec_1 = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_1.status_code == 200
            doc_id_1 = exec_1.json()["document_id"]
            created_doc_ids.append(doc_id_1)

            # 改编码另存新份（原文档完整保留）
            active_actor.clear()
            active_actor.update(users["emp"])
            recode_resp = await ac.post(
                f"/api/dms/documents/{doc_id_1}/recode-copy",
                json={
                    "new_doc_code": code_2,
                    "new_title": "费用报销管理办法_专项版",
                    "change_reason": "调整编码另存独立版本，原文档保留",
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert recode_resp.status_code == 200
            recode_req = recode_resp.json()
            created_req_ids.append(recode_req["id"])
            assert recode_req["status"] == "pending_controller"

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            exec_2 = await ac.post(
                f"/api/dms/requests/{recode_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_2.status_code == 200
            doc_id_2 = exec_2.json()["document_id"]
            assert doc_id_2 and doc_id_2 != doc_id_1
            created_doc_ids.append(doc_id_2)

            orig_after = (await ac.get(f"/api/dms/documents/{doc_id_1}")).json()["document"]
            new_after = (await ac.get(f"/api/dms/documents/{doc_id_2}")).json()["document"]
            assert orig_after["status"] == "active" and orig_after["doc_code"] == code_1
            assert new_after["status"] == "active" and new_after["doc_code"] == code_2
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        await _cleanup_test_data(
            doc_ids=created_doc_ids,
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


def test_dms_greenshield_512b_header_inspector_rules() -> None:
    """单元测试：覆盖标准明文魔数、ERP 伪装 .xls 兼容、绿盾私有头、魔数破坏及自定义十六进制头。"""
    from app.services.dms_encryption_guard import inspect_file_header

    # 1. 标准明文放行
    assert inspect_file_header(path="/homes/u/a.pdf", file_name="a.pdf", header=b"%PDF-1.7\n...")["encrypted"] is False
    assert inspect_file_header(path="/homes/u/b.xlsx", file_name="b.xlsx", header=b"PK\x03\x04\x14\x00")["encrypted"] is False
    assert inspect_file_header(path="/homes/u/c.xls", file_name="c.xls", header=b"<html><table><tr></tr></table>")["encrypted"] is False
    assert inspect_file_header(path="/homes/u/d.dwg", file_name="d.dwg", header=b"AC1032\x00\x00")["encrypted"] is False
    assert inspect_file_header(path="/homes/u/e.stp", file_name="e.stp", header=b"ISO-10303-21;\nHEADER;")["encrypted"] is False

    # 2. 绿盾私有头与魔数不匹配拦截
    enc_pdf = inspect_file_header(
        path="/homes/u/sec.pdf",
        file_name="sec.pdf",
        header=b"TRLD\x01\x00\xfe\xff\x88\x99\xaa\xbb",
    )
    assert enc_pdf["encrypted"] is True
    assert enc_pdf["status"] == "encrypted"
    assert "绿盾" in enc_pdf["message"]

    bad_xlsx = inspect_file_header(
        path="/homes/u/sec.xlsx",
        file_name="sec.xlsx",
        header=b"\x91\x4f\x22\x7e\x00\x11\x22\x33\x44\x55\x66\x77",
    )
    assert bad_xlsx["encrypted"] is True
    assert bad_xlsx["status"] == "encrypted"

    # 3. 管理员自定义十六进制特征头匹配
    custom = inspect_file_header(
        path="/homes/u/custom.bin",
        file_name="custom.bin",
        header=b"\xde\xad\xbe\xef\x01\x02\x03\x04",
        extra_signatures_hex="DEADBEEF",
    )
    assert custom["encrypted"] is True
    assert "DEADBEEF" in (custom["detected_signature"] or "")


@pytest.mark.asyncio
async def test_dms_greenshield_512b_inspection_and_transfer_blocking() -> None:
    """集成测试：512B 加密头快检接口、跨用户越权拦截、移交前校验与提交硬拦截。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    old_enc_enabled = settings.DMS_ENCRYPTION_CHECK_ENABLED
    old_enc_block = settings.DMS_ENCRYPTION_BLOCK_ON_DETECT
    users: dict[str, dict] = {}

    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"
    settings.DMS_ENCRYPTION_CHECK_ENABLED = True
    settings.DMS_ENCRYPTION_BLOCK_ON_DETECT = True

    try:
        users = await _seed_test_users()
        app.dependency_overrides[get_current_user] = lambda: users["emp"]

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            plain_path = "/homes/ceshiyuangong/考勤与休假管理制度_V1.0.pdf"
            enc_path = "/homes/ceshiyuangong/未解密_绿盾加密测试图纸_V1.0.pdf"

            # 1. 批量 512B 快检：1 份明文通过 + 1 份绿盾加密拦截
            insp = await ac.post(
                "/api/dms/inspect-encryption",
                json={"nas_paths": [plain_path, enc_path]},
            )
            assert insp.status_code == 200
            body = insp.json()
            assert body["has_encrypted"] is True
            assert body["encrypted_count"] == 1
            by_path = {it["path"]: it for it in body["items"]}
            assert by_path[plain_path]["status"] == "plaintext"
            assert by_path[enc_path]["status"] == "encrypted"
            assert by_path[enc_path]["encrypted"] is True

            # 2. 严禁跨人检测其他员工 home 文件（403）
            cross = await ac.post(
                "/api/dms/inspect-encryption",
                json={"nas_paths": ["/homes/otherperson/secret.pdf"]},
            )
            assert cross.status_code == 403

            # 3. validate-transfer 实时返回加密拦截
            val = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "未解密测试图纸",
                    "doc_code": "TR-PUB-ZD-2026-888",
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "version_bump": "initial",
                    "source_nas_path": enc_path,
                    "original_file_name": "未解密_绿盾加密测试图纸_V1.0.pdf",
                },
            )
            assert val.status_code == 200
            vdata = val.json()
            assert vdata["encryption_status"] == "encrypted"
            assert vdata["encryption_blocked"] is True
            assert vdata["blocked_reason"] and "绿盾" in vdata["blocked_reason"]

            # 4. 强行提交加密文件移交待审 -> 后端硬门禁拦截 400
            sub = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "未解密测试图纸",
                    "doc_code": "TR-PUB-ZD-2026-888",
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "version_bump": "initial",
                    "change_reason": "测试加密文件硬拦截",
                    "source_nas_path": enc_path,
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub.status_code == 400
            assert "绿盾" in sub.json()["detail"]

            # 5. 强行对加密文件在 home 另存编码副本 -> 同样拦截 400
            copy_bad = await ac.post(
                "/api/dms/home-files/create-coded-copy",
                json={
                    "source_nas_path": enc_path,
                    "doc_code": "TR-PUB-ZD-2026-888",
                    "title": "未解密测试图纸",
                    "version": "V1.0",
                },
            )
            assert copy_bad.status_code == 400
            assert "绿盾" in copy_bad.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        settings.DMS_ENCRYPTION_CHECK_ENABLED = old_enc_enabled
        settings.DMS_ENCRYPTION_BLOCK_ON_DETECT = old_enc_block
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=[],
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_cad_source_review_pdf_share_guard_and_project_completeness() -> None:
    """端到端测试：
    1. 工程原图（.DWG）允许经评审移交至「工程源图_CAD与SW」，但严禁错放入「正式发布图纸_PDF」；
    2. 已归档工程原图严禁直接对外转发（400，提示仅限 PDF），并支持触发自动转 PDF 挂钩/手动移交兜底；
    3. 项目文档完备性检查默认预置 8 项规则，管理员可自定义修改并恢复初始值；
    4. 归档工程原图后 COMP_CAD_SRC 自动变为已齐，补交 PDF 后 COMP_PDF_PUB 同步变为已齐且允许对外转发。
    """
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    old_hook = settings.DMS_CAD_TO_PDF_HOOK_URL
    users: dict[str, dict] = {}
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []
    proj_code = "IMCOMP2026"

    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"
    settings.DMS_CAD_TO_PDF_HOOK_URL = ""

    try:
        users = await _seed_test_users()
        active_actor = dict(users["emp"])
        app.dependency_overrides[get_current_user] = lambda: active_actor

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            # 1. 工程原图 (.dwg) 选择「工程源图_CAD与SW」校验放行（不再被硬拦截）
            val_ok = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "高压泵组总装原图",
                    "doc_code": f"{proj_code}-CAD-001",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": proj_code,
                    "project_name": "完备性测试项目",
                    "project_subdir": "工程源图_CAD与SW",
                    "version_bump": "initial",
                    "source_nas_path": "/homes/ceshiyuangong/高压泵组总装原图.dwg",
                    "original_file_name": "高压泵组总装原图.dwg",
                },
            )
            assert val_ok.status_code == 200
            assert val_ok.json()["blocked_reason"] is None
            assert val_ok.json()["folder_valid"] is True

            # 2. 工程原图提交评审并由文控审核上架
            sub_cad = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "高压泵组总装原图",
                    "doc_code": f"{proj_code}-CAD-001",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": proj_code,
                    "project_name": "完备性测试项目",
                    "project_subdir": "工程源图_CAD与SW",
                    "version_bump": "initial",
                    "change_reason": "工程原图评审归档",
                    "source_nas_path": "/homes/ceshiyuangong/高压泵组总装原图.dwg",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_cad.status_code == 200
            cad_req = sub_cad.json()
            created_req_ids.append(cad_req["id"])

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            exec_cad = await ac.post(
                f"/api/dms/requests/{cad_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_cad.status_code == 200
            cad_doc_id = exec_cad.json()["document_id"]
            created_doc_ids.append(cad_doc_id)

            # 3. 工程原图严禁直接创建外部转发链接（400）
            share_cad = await ac.post(
                f"/api/dms/documents/{cad_doc_id}/share-links",
                json={"recipient_org": "外部供应商A", "expires_days": 7},
            )
            assert share_cad.status_code == 400
            assert "PDF" in share_cad.json()["detail"]

            # 4. 触发自动转 PDF 挂钩（未配置渲染节点时返回 manual_transfer_fallback）
            render_resp = await ac.post(f"/api/dms/documents/{cad_doc_id}/request-pdf-render")
            assert render_resp.status_code == 200
            assert render_resp.json()["mode"] == "manual_transfer_fallback"

            # 5. 检查项目完备性：初始 8 项规则生效，COMP_CAD_SRC=已齐，COMP_PDF_PUB=缺失
            rules_resp = await ac.get("/api/dms/governance/completeness-rules")
            assert rules_resp.status_code == 200
            assert rules_resp.json()["total"] >= 8

            comp_1 = await ac.get(f"/api/dms/projects/{proj_code}/completeness")
            assert comp_1.status_code == 200
            c1 = comp_1.json()
            by_code_1 = {it["rule_code"]: it for it in c1["items"]}
            assert by_code_1["COMP_CAD_SRC"]["satisfied"] is True
            assert by_code_1["COMP_PDF_PUB"]["satisfied"] is False
            assert c1["is_complete"] is False

            # 6. 移交正式发布图纸 PDF 并上架 -> COMP_PDF_PUB 变已齐 + 允许外部转发
            active_actor.clear()
            active_actor.update(users["emp"])
            sub_pdf = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "高压泵组总装图",
                    "doc_code": f"{proj_code}-PDF-001",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": proj_code,
                    "project_name": "完备性测试项目",
                    "project_subdir": "正式发布图纸_PDF",
                    "version_bump": "initial",
                    "change_reason": "补交 PDF 正式交付图",
                    "source_nas_path": "/homes/ceshiyuangong/IMA202601_高压细水雾泵组总图_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_pdf.status_code == 200
            pdf_req = sub_pdf.json()
            created_req_ids.append(pdf_req["id"])

            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            exec_pdf = await ac.post(
                f"/api/dms/requests/{pdf_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_pdf.status_code == 200
            pdf_doc_id = exec_pdf.json()["document_id"]
            created_doc_ids.append(pdf_doc_id)

            # PDF 发布版允许对外受控转发
            share_pdf = await ac.post(
                f"/api/dms/documents/{pdf_doc_id}/share-links",
                json={"recipient_org": "外部供应商A", "expires_days": 7},
            )
            assert share_pdf.status_code == 200

            comp_2 = await ac.get(f"/api/dms/projects/{proj_code}/completeness")
            assert comp_2.status_code == 200
            by_code_2 = {it["rule_code"]: it for it in comp_2.json()["items"]}
            assert by_code_2["COMP_PDF_PUB"]["satisfied"] is True

            # 7. 管理员自定义完备性标准并一键恢复初始 8 项
            active_actor.clear()
            active_actor.update(users["admin"])
            upd_rules = await ac.put(
                "/api/dms/governance/completeness-rules",
                json={
                    "items": [
                        {
                            "rule_code": "COMP_ONLY_PDF",
                            "name": "仅检查 PDF 图纸",
                            "business_line": "ALL",
                            "project_subdir": "正式发布图纸_PDF",
                            "keyword_patterns": [],
                            "file_exts": [".pdf"],
                            "min_count": 1,
                            "is_required": True,
                            "sort_order": 10,
                            "is_active": True,
                        }
                    ]
                },
            )
            assert upd_rules.status_code == 200
            assert upd_rules.json()["total"] == 1

            comp_3 = await ac.get(f"/api/dms/projects/{proj_code}/completeness")
            assert comp_3.status_code == 200
            assert comp_3.json()["is_complete"] is True
            assert comp_3.json()["completion_rate"] == 100

            reset_resp = await ac.post("/api/dms/governance/completeness-rules/reset-defaults")
            assert reset_resp.status_code == 200
            assert reset_resp.json()["total"] == 8
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        settings.DMS_CAD_TO_PDF_HOOK_URL = old_hook
        await _cleanup_test_data(
            doc_ids=created_doc_ids,
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_custom_coding_rules_and_level_adjustments() -> None:
    """集成测试：自定义编码类型与逐级规则配置、非管理员 403 鉴权、自定义类型码/逐级前缀重算流水号与恢复默认。"""
    users = await _seed_test_users()
    active_actor: dict[str, object] = dict(users["emp"])

    def _override_user() -> dict[str, object]:
        return dict(active_actor)

    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. 普通员工不可修改全局编码规则（403）
            forb = await ac.put(
                "/api/dms/governance/coding-rules",
                json={
                    "rules": [
                        {
                            "root_zone": "PROJ_项目交付主库",
                            "prefix": "",
                            "include_year": False,
                            "year_format": "YYYY",
                            "seq_digits": 3,
                            "code_map": {"正式发布图纸_PDF": "DRAW"},
                        }
                    ]
                },
            )
            assert forb.status_code == 403

            # 2. 管理员修改编码类型与逐级结构（修改项目区类型码、关闭公共区年份并设 4 位流水号、新增自定义类型）
            active_actor.clear()
            active_actor.update(users["admin"])
            upd = await ac.put(
                "/api/dms/governance/coding-rules",
                json={
                    "rules": [
                        {
                            "root_zone": "PROJ_项目交付主库",
                            "prefix": "TR",
                            "include_year": True,
                            "year_format": "YY",
                            "seq_digits": 3,
                            "code_map": {
                                "正式发布图纸_PDF": "PUBPDF",
                                "工程源图_CAD与SW": "SRC3D",
                                "操作规程": "SOP",
                            },
                        },
                        {
                            "root_zone": "PUB_公司制度与公共区",
                            "prefix": "IR-PUB",
                            "include_year": False,
                            "year_format": "YYYY",
                            "seq_digits": 4,
                            "code_map": {
                                "公司制度": "SYS",
                                "质量手册": "QM",
                            },
                        },
                    ]
                },
            )
            assert upd.status_code == 200
            by_zone = {r["root_zone"]: r for r in upd.json()}
            assert by_zone["PROJ_项目交付主库"]["prefix"] == "TR"
            assert by_zone["PROJ_项目交付主库"]["year_format"] == "YY"
            assert by_zone["PROJ_项目交付主库"]["code_map"]["正式发布图纸_PDF"] == "PUBPDF"
            assert by_zone["PUB_公司制度与公共区"]["include_year"] is False
            assert by_zone["PUB_公司制度与公共区"]["seq_digits"] == 4
            assert by_zone["PUB_公司制度与公共区"]["formula"] == "IR-PUB-{分类码}-{NNNN}"

            # 3. 按修改后的规则自动生成编码
            gen_pub = await ac.post(
                "/api/dms/generate-doc-code",
                json={
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "质量手册",
                    "count": 2,
                },
            )
            assert gen_pub.status_code == 200
            pub_items = gen_pub.json()["items"]
            assert pub_items[0]["doc_code"] == "IR-PUB-QM-0001"
            assert pub_items[1]["doc_code"] == "IR-PUB-QM-0002"

            # 4. 员工提交时支持临时覆盖编码类型（custom_type_code）与按逐级前缀重算流水号（custom_prefix）
            active_actor.clear()
            active_actor.update(users["emp"])
            gen_custom_type = await ac.post(
                "/api/dms/generate-doc-code",
                json={
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "custom_type_code": "SOP",
                    "count": 1,
                },
            )
            assert gen_custom_type.status_code == 200
            assert gen_custom_type.json()["items"][0]["doc_code"] == "IR-PUB-SOP-0001"

            gen_custom_prefix = await ac.post(
                "/api/dms/generate-doc-code",
                json={
                    "root_zone": "PROJ_项目交付主库",
                    "project_code": "IMA202699",
                    "custom_prefix": "IMA202699-ELEC-26",
                    "count": 1,
                },
            )
            assert gen_custom_prefix.status_code == 200
            assert gen_custom_prefix.json()["items"][0]["doc_code"] == "IMA202699-ELEC-26-001"

            # 5. 管理员一键恢复默认规则
            active_actor.clear()
            active_actor.update(users["admin"])
            rst = await ac.post("/api/dms/governance/coding-rules/reset-defaults")
            assert rst.status_code == 200
            rst_by_zone = {r["root_zone"]: r for r in rst.json()}
            assert rst_by_zone["PROJ_项目交付主库"]["prefix"] == ""
            assert rst_by_zone["PROJ_项目交付主库"]["code_map"]["正式发布图纸_PDF"] == "PDF"
            assert rst_by_zone["PUB_公司制度与公共区"]["prefix"] == "TR-PUB"
            assert rst_by_zone["PUB_公司制度与公共区"]["include_year"] is True
            assert rst_by_zone["PUB_公司制度与公共区"]["seq_digits"] == 3
    finally:
        # 确保无论断言成败都恢复默认编码规则，避免污染其它测试
        active_actor.clear()
        active_actor.update(users["admin"])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac_cleanup:
            await ac_cleanup.post("/api/dms/governance/coding-rules/reset-defaults")
        app.dependency_overrides.pop(get_current_user, None)
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=[],
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_request_list_visibility_scope_isolation() -> None:
    """集成测试：审批工单列表严格行级隔离（仅被指定审核人、发起人本人与管理员可见，无关人员不可见）。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    users = await _seed_test_users()
    active_actor: dict[str, object] = dict(users["emp"])
    created_req_ids: list[str] = []

    def _override_user() -> dict[str, object]:
        return dict(active_actor)

    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]
            sub_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "行级可见隔离测试文件",
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "工程技术中心",
                    "version_bump": "initial",
                    "change_reason": "测试非指定人员不可见",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_resp.status_code == 200
            req = sub_resp.json()
            created_req_ids.append(req["id"])
            req_no = req["req_no"]

            # 1. 发起人本人可见
            r_emp = (await ac.get("/api/dms/requests", params={"q": req_no})).json()
            assert any(i["id"] == req["id"] for i in r_emp["items"])

            # 2. 被指定的文控 ctrl_a 可见
            active_actor.clear()
            active_actor.update(users["ctrl_a"])
            r_ctrl_a = (await ac.get("/api/dms/requests", params={"q": req_no})).json()
            assert any(i["id"] == req["id"] for i in r_ctrl_a["items"])

            # 3. 管理员可见
            active_actor.clear()
            active_actor.update(users["admin"])
            r_admin = (await ac.get("/api/dms/requests", params={"q": req_no})).json()
            assert any(i["id"] == req["id"] for i in r_admin["items"])

            # 4. 未被指派的其他文控 ctrl_b 不可见，且 overview 不泄露该单待审计数
            active_actor.clear()
            active_actor.update(users["ctrl_b"])
            r_ctrl_b = (await ac.get("/api/dms/requests", params={"q": req_no})).json()
            assert r_ctrl_b["total"] == 0
            assert r_ctrl_b["items"] == []

            # 5. 未被指派的部门主管 mgr_a 也不可见
            active_actor.clear()
            active_actor.update(users["mgr_a"])
            r_mgr_a = (await ac.get("/api/dms/requests", params={"q": req_no})).json()
            assert r_mgr_a["total"] == 0
            assert r_mgr_a["items"] == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_directory_approval_routes_matching_and_locking() -> None:
    """集成测试：NAS 目录与部门主管/文控直接审核关系配置、最长前缀匹配、强制主管审覆盖与锁定审批人。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    users = await _seed_test_users()
    active_actor: dict[str, object] = dict(users["emp"])
    created_req_ids: list[str] = []

    def _override_user() -> dict[str, object]:
        return dict(active_actor)

    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. 非管理员不可配置目录审核关系（403）
            forb = await ac.put(
                "/api/dms/governance/directory-routes",
                json={
                    "items": [
                        {
                            "nas_path_prefix": "/DEPT_部门受控区/工程技术中心",
                            "label": "工程技术中心",
                            "manager_id": users["mgr_a"]["id"],
                            "controller_id": users["ctrl_a"]["id"],
                            "require_manager": True,
                            "lock_approvers": True,
                            "is_active": True,
                        }
                    ]
                },
            )
            assert forb.status_code == 403

            # 2. 管理员配置 NAS 目录审核关系（并确认全局发布免主管审仍为 False）
            active_actor.clear()
            active_actor.update(users["admin"])
            upd = await ac.put(
                "/api/dms/governance/directory-routes",
                json={
                    "items": [
                        {
                            "nas_path_prefix": "/DEPT_部门受控区/工程技术中心",
                            "label": "工程技术中心目录",
                            "manager_id": users["mgr_a"]["id"],
                            "controller_id": users["ctrl_a"]["id"],
                            "require_manager": True,
                            "lock_approvers": True,
                            "is_active": True,
                        }
                    ]
                },
            )
            assert upd.status_code == 200
            assert upd.json()["total"] == 1
            assert upd.json()["items"][0]["manager_name"] == users["mgr_a"]["name"]

            # 3. 员工向命中该 NAS 目录的路径提交发布（故意不传 manager_id，且传入另一个文控 ctrl_b）
            #    系统必须强制命中目录规则：进入 pending_manager + 绑定 mgr_a + 锁定文控为 ctrl_a！
            active_actor.clear()
            active_actor.update(users["emp"])
            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]
            hit_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "工程目录路由命中测试",
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "工程技术中心",
                    "version_bump": "initial",
                    "change_reason": "测试 NAS 目录与主管直接审核关系",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_b"]["id"],
                },
            )
            assert hit_resp.status_code == 200
            hit_req = hit_resp.json()
            created_req_ids.append(hit_req["id"])
            assert hit_req["status"] == "pending_manager"
            assert hit_req["manager_id"] == users["mgr_a"]["id"]
            assert hit_req["controller_id"] == users["ctrl_a"]["id"]

            # 4. 员工向未配置目录规则的公共区提交发布 -> 仍按全局策略走文控直审（pending_controller）
            miss_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "公共目录未命中路由测试",
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "version_bump": "initial",
                    "change_reason": "测试未命中目录路由沿用全局开关",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_b"]["id"],
                },
            )
            assert miss_resp.status_code == 200
            miss_req = miss_resp.json()
            created_req_ids.append(miss_req["id"])
            assert miss_req["status"] == "pending_controller"
            assert miss_req["controller_id"] == users["ctrl_b"]["id"]
    finally:
        # 清理目录审核路由配置，避免影响其它测试
        active_actor.clear()
        active_actor.update(users["admin"])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac_cleanup:
            await ac_cleanup.put("/api/dms/governance/directory-routes", json={"items": []})
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_admin_visibility_and_24h_overdue_reminders() -> None:
    """集成测试：管理员始终可见他人待审工单 + pending_summary 展示待审人 + 手动催办 + 24h 超时自动再次通知防重复刷屏。"""
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    users = await _seed_test_users()
    active_actor: dict[str, object] = dict(users["emp"])
    created_req_ids: list[str] = []

    def _override_user() -> dict[str, object]:
        return dict(active_actor)

    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. 普通员工 emp 提交给 ctrl_a（与 admin 无关）
            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]
            sub_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "24小时超时催办测试文件",
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "公司制度",
                    "version_bump": "initial",
                    "change_reason": "验证管理员可见性及 24h 超时催办",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                    "controller_id": users["ctrl_a"]["id"],
                },
            )
            assert sub_resp.status_code == 200
            req = sub_resp.json()
            created_req_ids.append(req["id"])

            # 2. 模拟该待审单已等待 26 小时（超过 24h 阈值，与服务端 utc_now_naive 口径一致）
            from datetime import timedelta

            from app.core.security import utc_now_naive

            async with MainSessionLocal() as db:
                await db.execute(
                    text("UPDATE dms_change_requests SET created_at = :ts WHERE id = :id"),
                    {"id": req["id"], "ts": utc_now_naive() - timedelta(hours=26)},
                )
                await db.commit()

            # 3. 管理员查看 overview（含 pending_summary 直接点名待审人）与 requests 列表均能看到该单
            active_actor.clear()
            active_actor.update(users["admin"])
            ov = (await ac.get("/api/dms/overview")).json()
            assert ov["is_dms_admin"] is True
            assert ov["pending_controller_count"] >= 1
            hit_summary = [s for s in ov["pending_summary"] if s["id"] == req["id"]]
            assert len(hit_summary) == 1
            assert hit_summary[0]["assignee_name"] == users["ctrl_a"]["name"]
            assert hit_summary[0]["is_overdue_24h"] is True

            rq = (
                await ac.get(
                    "/api/dms/requests",
                    params={"status": "pending_controller", "page": 1, "page_size": 20},
                )
            ).json()
            hit_rows = [i for i in rq["items"] if i["id"] == req["id"]]
            assert len(hit_rows) == 1
            assert hit_rows[0]["is_overdue_24h"] is True
            assert hit_rows[0]["waiting_hours"] >= 25.0

            # 4. 首次触发 24h 超时自动催办 -> 命中并发送 1 次再次通知
            scan1 = await ac.post("/api/dms/governance/run-overdue-reminders")
            assert scan1.status_code == 200
            assert scan1.json()["reminded_count"] >= 1

            # 5. 紧接着再次触发 24h 超时扫描 -> 距上次催办不足 24h，必须跳过不重复刷屏
            scan2 = await ac.post("/api/dms/governance/run-overdue-reminders")
            assert scan2.status_code == 200
            assert scan2.json()["reminded_count"] == 0
            assert scan2.json()["skipped_recent"] >= 1

            # 6. 管理员点击单条手动「催办」按钮 -> 立即发出并记录 reminder_count 递增
            rem = await ac.post(f"/api/dms/requests/{req['id']}/remind")
            assert rem.status_code == 200
            assert rem.json()["recipient_name"] == users["ctrl_a"]["name"]
            assert rem.json()["reminder_count"] >= 2
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=created_req_ids,
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()


def test_build_synology_web_url_dir_trailing_slash_and_encoding() -> None:
    """单元测试：群晖 DSM 7 FileStation3 跳转 URL 必须为目录补齐尾斜杠并编码 %2F，文件路径不加尾斜杠。"""
    from urllib.parse import unquote

    from app.integrations.synology_client import build_synology_web_url

    # 1. 顶层共享目录（如 /PUB_公司制度与公共区）必须带尾斜杠且 `/` 编码为 `%2F`
    u_pub = build_synology_web_url(nas_path="/PUB_公司制度与公共区", is_dir=True)
    assert "launchParam=openfile%3D%2FPUB_" in u_pub
    assert u_pub.endswith("%2F")
    assert unquote(u_pub).endswith("openfile=/PUB_公司制度与公共区/")

    # 2. 个人 home 目录（自动映射 /homes/<user> -> /home/）带尾斜杠
    u_home = build_synology_web_url(nas_path="/homes/zhaoyinhong/Backup/ZHAOYINHONG", is_dir=True)
    assert unquote(u_home).endswith("openfile=/home/Backup/ZHAOYINHONG/")
    assert "/homes/" not in unquote(u_home)

    # 3. 文件路径不加尾斜杠，让 FileStation 打开其父目录并定位文件
    u_file = build_synology_web_url(
        nas_path="/PUB_公司制度与公共区/公司制度/TR-PUB-ZD-2026-001_通讯录_V1.0.xlsx",
        is_dir=False,
    )
    assert not u_file.endswith("%2F")
    assert unquote(u_file).endswith(
        "openfile=/PUB_公司制度与公共区/公司制度/TR-PUB-ZD-2026-001_通讯录_V1.0.xlsx"
    )


@pytest.mark.asyncio
async def test_dms_zone_categories_swr_cache_and_newly_added_merge() -> None:
    """集成测试：受控区二级目录 SWR 缓存（先用缓存秒开 + 同步群晖后补充新增目录 + 新增目录自动推导拼音编码）。"""
    from unittest.mock import AsyncMock, patch

    from app.services import dms_service

    dms_service._ZONE_CATEGORIES_CACHE.clear()
    users = await _seed_test_users()
    app.dependency_overrides[get_current_user] = lambda: dict(users["emp"])
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. 首次读取走缓存（瞬间返回，不阻塞，同时后台刷新 mock 默认列表）
            r_cached = await ac.get(
                "/api/dms/zone-categories",
                params={"root_zone": "PUB_公司制度与公共区", "refresh": "false"},
            )
            assert r_cached.status_code == 200
            d1 = r_cached.json()
            assert d1["from_cache"] is True
            assert "公司制度" in d1["categories"]
            if dms_service._ZONE_CATEGORIES_BG_TASKS:
                import asyncio

                await asyncio.gather(*list(dms_service._ZONE_CATEGORIES_BG_TASKS))

            # 2. 模拟群晖 NAS 在 PUB_公司制度与公共区 下新建了「培训资料文档与视频」二级目录
            with patch.object(
                dms_service,
                "_fetch_live_zone_top_folders",
                new=AsyncMock(
                    return_value=[
                        "公司制度",
                        "公文模板",
                        "培训资料文档与视频",
                        "正版软件白名单下载",
                    ]
                ),
            ):
                r_live = await ac.get(
                    "/api/dms/zone-categories",
                    params={"root_zone": "PUB_公司制度与公共区", "refresh": "true"},
                )
                assert r_live.status_code == 200
                d2 = r_live.json()
                assert d2["from_cache"] is False
                assert "培训资料文档与视频" in d2["categories"]
                assert d2["newly_added"] == ["培训资料文档与视频"]

            # 3. 再次读缓存已包含补充进来的「培训资料文档与视频」
            r_after = await ac.get(
                "/api/dms/zone-categories",
                params={"root_zone": "PUB_公司制度与公共区", "refresh": "false"},
            )
            assert r_after.status_code == 200
            assert "培训资料文档与视频" in r_after.json()["categories"]

            # 4. 为新建二级目录自动生成编码时，自动按拼音首字母生成分类码（而非错落成 ZD）
            gen = await ac.post(
                "/api/dms/generate-doc-code",
                json={
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "培训资料文档与视频",
                    "count": 1,
                },
            )
            assert gen.status_code == 200
            doc_code = gen.json()["items"][0]["doc_code"]
            assert "-PXZL-" in doc_code

            # 5. 全生态联动验证：编码规范目录自动包含新目录、移交前目录校验自动放行（不再报目标目录缺失）
            rules_resp = await ac.get("/api/dms/coding-rules")
            assert rules_resp.status_code == 200
            pub_rule = next(r for r in rules_resp.json() if r["root_zone"] == "PUB_公司制度与公共区")
            assert pub_rule["code_map"].get("培训资料文档与视频") == "PXZL"

            val_resp = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "群晖NAS受控文控中心_实操培训视频",
                    "doc_code": doc_code,
                    "root_zone": "PUB_公司制度与公共区",
                    "category": "培训资料文档与视频",
                    "original_file_name": "群晖NAS受控文控中心_实操培训视频.mp4",
                },
            )
            assert val_resp.status_code == 200
            val_data = val_resp.json()
            assert val_data["folder_valid"] is True
            assert val_data["folder_issues"] == []
            assert "/PUB_公司制度与公共区/培训资料文档与视频/" in val_data["target_nas_path"]
    finally:
        dms_service._ZONE_CATEGORIES_CACHE.clear()
        app.dependency_overrides.pop(get_current_user, None)
        await _cleanup_test_data(
            doc_ids=[],
            req_ids=[],
            checkout_ids=[],
            user_ids=[u["id"] for u in users.values()],
        )
        await main_engine.dispose()
