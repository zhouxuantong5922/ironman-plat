"""Phase 2 群晖 NAS 文控零流量控制面端到端集成测试：
1. 个人 home 目录浏览（GET /api/dms/home-files）与可配置群晖跳转 URL；
2. 移交前实时校验（源图 .SLDPRT 禁传拦截 + 文件名管理标准校验 + 目标目录校验）；
3. 首次发布（home --Copy 保留个人备份--> INBOX -> 主管审批 -> 文控三项合规 -> NAS Move 上架正式区 V1.0）；
4. 升版闭环（无 checkout_id 强制拦截 -> 正式区 Copy 检出草稿至 home/待修订草稿/ 且原版不断供 -> 提交检出草稿升版 -> 原子归档旧版至冷库 _已替代_YYYYMMDD + 新版 V1.1 上架）；
5. 移交 AI 知识语料库（to_ai -> 审批通过 NAS Copy 至 /AI_知识语料库/<分类>/，原正式文档保持有效）；
6. 受控外发链接创建与吊销 + 历史作废封存（只移不删 -> /ARC_历史归档冷库/已作废文件 _已作废_YYYYMMDD，作废后禁止外发）。
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.database import MainSessionLocal, main_engine
from app.main import app


@pytest.mark.asyncio
async def test_dms_nas_native_control_plane_full_lifecycle() -> None:
    old_bypass = settings.AUTH_DEV_BYPASS
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    old_web_url = settings.SYNOLOGY_WEB_URL
    test_project_code = "PYTESTDMS2026"
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []
    created_checkout_ids: list[str] = []

    settings.AUTH_DEV_BYPASS = True
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"
    settings.SYNOLOGY_WEB_URL = "http://192.168.60.205:5000"

    try:
        await main_engine.dispose()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            # 1) 浏览个人 /homes/<nas_username>/ 目录，校验跳转 URL
            home_resp = await ac.get("/api/dms/home-files")
            assert home_resp.status_code == 200
            home_data = home_resp.json()
            nas_user = home_data["nas_username"]
            home_root = home_data["home_root"]
            assert home_root == f"/homes/{nas_user}"
            assert home_data["synology_home_url"].startswith("http://192.168.60.205:5000/")
            assert len(home_data["items"]) >= 3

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

            bad_name = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "高压细水雾泵组总图",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": test_project_code,
                    "project_name": "测试储能站",
                    "project_subdir": "正式发布图纸_PDF",
                    "source_nas_path": f"{home_root}/未规范命名的测试草稿.pdf",
                    "original_file_name": "未规范命名的测试草稿.pdf",
                },
            )
            assert bad_name.status_code == 200
            bad_name_body = bad_name.json()
            assert bad_name_body["blocked_reason"] is None
            assert bad_name_body["folder_valid"] is True
            assert bad_name_body["naming_compliant"] is False
            assert len(bad_name_body["naming_issues"]) >= 1

            good_name = await ac.post(
                "/api/dms/validate-transfer",
                json={
                    "action_type": "publish",
                    "title": "高压细水雾泵组总图",
                    "root_zone": "PROJ_项目交付主库",
                    "business_line": "储能_宁德项目",
                    "project_code": test_project_code,
                    "project_name": "测试储能站",
                    "project_subdir": "正式发布图纸_PDF",
                    "version_bump": "initial",
                    "source_nas_path": f"{home_root}/{test_project_code}_高压细水雾泵组总图_V1.0.pdf",
                    "original_file_name": f"{test_project_code}_高压细水雾泵组总图_V1.0.pdf",
                },
            )
            assert good_name.status_code == 200
            good_body = good_name.json()
            assert good_body["blocked_reason"] is None
            assert good_body["folder_valid"] is True
            assert good_body["naming_compliant"] is True
            assert good_body["standardized_file_name"] == f"{test_project_code}_高压细水雾泵组总图_V1.0.pdf"

            # 3) 首次发布拦截验证：
            # 3a) CAD 源图严禁提交 (400)
            cad_submit = await ac.post(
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
                    "change_reason": "测试源图拦截",
                    "source_nas_path": f"{home_root}/pump_assembly_source.SLDPRT",
                    "auto_rename_to_standard": True,
                },
            )
            assert cad_submit.status_code == 400

            # 3b) 非规范文件名且未勾选自动规范重命名 -> 严格拦截 (400)
            strict_submit = await ac.post(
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
                    "change_reason": "测试严格命名拦截",
                    "source_nas_path": f"{home_root}/未规范命名的测试草稿.pdf",
                    "auto_rename_to_standard": False,
                },
            )
            assert strict_submit.status_code == 400

            # 3c) 正常移交发布（home Copy 到 INBOX 保留个人备份 + 允许自动按标准名重命名）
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
                },
            )
            assert pub_resp.status_code == 200
            pub_req = pub_resp.json()
            created_req_ids.append(pub_req["id"])
            assert pub_req["proposed_version"] == "V1.0"
            assert pub_req["standardized_file_name"] == f"{test_project_code}_高压细水雾泵组总图_V1.0.pdf"
            assert pub_req["source_nas_path"] == f"{home_root}/未规范命名的测试草稿.pdf"
            assert pub_req["synology_inbox_url"].startswith("http://192.168.60.205:5000/")
            assert pub_req["status"] == "pending_manager"
            assert len(pub_req["dingtalk_notify_log"]) == 1

            # 主管审批通过 -> 流转文控专员
            mgr_resp = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/manager-decide",
                json={"decision": "approve", "comment": "技术参数核验无误"},
            )
            assert mgr_resp.status_code == 200
            assert mgr_resp.json()["request"]["status"] == "pending_controller"

            # 文控未勾选全部三项合规必须拦截 (400)
            ctrl_block = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={
                    "decision": "approve",
                    "naming_ok": True,
                    "version_ok": False,
                    "security_ok": True,
                },
            )
            assert ctrl_block.status_code == 400

            # 文控三项合规通过 -> NAS 内部 Move 上架正式区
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

            # 4) 升版必须先从正式区检出草稿：无 checkout_id 必须被拦截 (400)
            upg_no_co = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "upgrade",
                    "document_id": doc_id,
                    "version_bump": "minor",
                    "change_reason": "试图绕过检出直接升版",
                    "source_nas_path": f"{home_root}/未规范命名的测试草稿.pdf",
                },
            )
            assert upg_no_co.status_code == 400

            # 4a) 正式区检出修订草稿（正式区 V1.0 保持有效，NAS Copy 规范 V1.1 草稿至 home/待修订草稿/）
            co_resp = await ac.post(
                f"/api/dms/documents/{doc_id}/checkout-draft",
                json={"version_bump": "minor"},
            )
            assert co_resp.status_code == 200
            co_item = co_resp.json()
            created_checkout_ids.append(co_item["id"])
            assert co_item["base_version"] == "V1.0"
            assert co_item["target_version"] == "V1.1"
            assert f"{home_root}/待修订草稿/" in co_item["draft_nas_path"]
            assert co_item["draft_file_name"].endswith("_V1.1.pdf")
            assert co_item["synology_open_url"].startswith("http://192.168.60.205:5000/")

            # 校验检出列表与 home/待修订草稿 目录均可见该草稿，且正式区 V1.0 仍在 active 状态
            co_list = (await ac.get("/api/dms/checkouts")).json()
            assert any(i["id"] == co_item["id"] for i in co_list["items"])
            draft_dir = (await ac.get("/api/dms/home-files", params={"subpath": "待修订草稿"})).json()
            assert any(i["path"] == co_item["draft_nas_path"] for i in draft_dir["items"])
            doc_during_co = (await ac.get(f"/api/dms/documents/{doc_id}")).json()
            assert doc_during_co["document"]["status"] == "active"
            assert doc_during_co["document"]["current_version"] == "V1.0"

            # 4b) 使用检出草稿提交升版移交审批
            upg_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "upgrade",
                    "document_id": doc_id,
                    "checkout_id": co_item["id"],
                    "version_bump": "minor",
                    "change_reason": "优化法兰孔距 180mm",
                },
            )
            assert upg_resp.status_code == 200
            upg_req = upg_resp.json()
            created_req_ids.append(upg_req["id"])
            assert upg_req["current_version"] == "V1.0"
            assert upg_req["proposed_version"] == "V1.1"
            assert upg_req["checkout_id"] == co_item["id"]
            assert upg_req["source_nas_path"] == co_item["draft_nas_path"]

            assert (
                await ac.post(
                    f"/api/dms/requests/{upg_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            upg_exec = await ac.post(
                f"/api/dms/requests/{upg_req['id']}/controller-decide",
                json={
                    "decision": "approve",
                    "naming_ok": True,
                    "version_ok": True,
                    "security_ok": True,
                },
            )
            assert upg_exec.status_code == 200

            # 核对文档详情与版本时间轴（V1.1 current + V1.0 superseded 在冷库，均带群晖跳转 URL）
            detail_resp = await ac.get(f"/api/dms/documents/{doc_id}")
            assert detail_resp.status_code == 200
            detail = detail_resp.json()
            assert detail["document"]["current_version"] == "V1.1"
            assert detail["document"]["synology_open_url"].startswith("http://192.168.60.205:5000/")
            assert len(detail["versions"]) == 2
            cur_v = next(v for v in detail["versions"] if v["status"] == "current")
            old_v = next(v for v in detail["versions"] if v["status"] == "superseded")
            assert cur_v["version_no"] == "V1.1"
            assert old_v["version_no"] == "V1.0"
            assert "/ARC_历史归档冷库/历史替代版/" in old_v["nas_path"]
            assert "_已替代_" in old_v["file_name"]
            assert old_v["synology_open_url"].startswith("http://192.168.60.205:5000/")

            # 5) 移交 AI 知识语料库（to_ai）：正式区原版不动，NAS Copy 至 /AI_知识语料库/脱敏标书与方案/
            ai_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "to_ai",
                    "document_id": doc_id,
                    "root_zone": "AI_知识语料库",
                    "ai_category": "脱敏标书与方案",
                    "security_level": "internal",
                    "version_bump": "ai_copy",
                    "change_reason": "已脱敏，移交 WeKnora 语料库供研发问答",
                },
            )
            assert ai_resp.status_code == 200
            ai_req = ai_resp.json()
            created_req_ids.append(ai_req["id"])
            assert ai_req["root_zone"] == "AI_知识语料库"
            assert ai_req["ai_category"] == "脱敏标书与方案"

            assert (
                await ac.post(
                    f"/api/dms/requests/{ai_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            ai_exec = await ac.post(
                f"/api/dms/requests/{ai_req['id']}/controller-decide",
                json={
                    "decision": "approve",
                    "naming_ok": True,
                    "version_ok": True,
                    "security_ok": True,
                },
            )
            assert ai_exec.status_code == 200
            ai_doc_id = ai_exec.json()["document_id"]
            assert ai_doc_id and ai_doc_id != doc_id
            created_doc_ids.append(ai_doc_id)

            ai_detail = (await ac.get(f"/api/dms/documents/{ai_doc_id}")).json()
            assert ai_detail["document"]["root_zone"] == "AI_知识语料库"
            assert "/AI_知识语料库/脱敏标书与方案/" in ai_detail["document"]["nas_path"]
            # 原正式文档依旧有效
            orig_detail = (await ac.get(f"/api/dms/documents/{doc_id}")).json()
            assert orig_detail["document"]["status"] == "active"

            # 6) 受控外发链接创建与提前吊销（下载流量直走群晖）
            share_resp = await ac.post(
                f"/api/dms/documents/{doc_id}/share-links",
                json={"recipient_org": "宁德新能源测试客户", "expires_days": 7},
            )
            assert share_resp.status_code == 200
            share_item = share_resp.json()
            assert share_item["is_active"] is True
            assert len(share_item["share_password"]) >= 6
            assert share_item["share_url"].startswith("http://192.168.60.205:5000/")

            rev_resp = await ac.post(f"/api/dms/share-links/{share_item['id']}/revoke")
            assert rev_resp.status_code == 200

            # 7) 文件作废（只移不删 -> ARC_历史归档冷库/已作废文件 _已作废_YYYYMMDD）
            obs_resp = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "obsolete",
                    "document_id": doc_id,
                    "version_bump": "obsolete",
                    "change_reason": "型号停产作废封存",
                },
            )
            assert obs_resp.status_code == 200
            obs_req = obs_resp.json()
            created_req_ids.append(obs_req["id"])
            assert (
                await ac.post(
                    f"/api/dms/requests/{obs_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            obs_exec = await ac.post(
                f"/api/dms/requests/{obs_req['id']}/controller-decide",
                json={
                    "decision": "approve",
                    "naming_ok": True,
                    "version_ok": True,
                    "security_ok": True,
                },
            )
            assert obs_exec.status_code == 200

            detail_after = (await ac.get(f"/api/dms/documents/{doc_id}")).json()
            assert detail_after["document"]["status"] == "obsolete"
            assert "/ARC_历史归档冷库/已作废文件/" in detail_after["document"]["nas_path"]
            assert "_已作废_" in detail_after["document"]["file_name"]

            # 作废后严禁再次外发
            forbid_share = await ac.post(
                f"/api/dms/documents/{doc_id}/share-links",
                json={"recipient_org": "非法外发测试", "expires_days": 3},
            )
            assert forbid_share.status_code == 400
    finally:
        settings.AUTH_DEV_BYPASS = old_bypass
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        settings.SYNOLOGY_WEB_URL = old_web_url
        async with MainSessionLocal() as db:
            if created_checkout_ids:
                await db.execute(
                    text("DELETE FROM dms_draft_checkouts WHERE id = ANY(:ids)"),
                    {"ids": created_checkout_ids},
                )
            if created_doc_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE document_id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_documents WHERE id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
            if created_req_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE request_id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_change_requests WHERE id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
            await db.commit()
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_global_zones_public_dept_lib_and_subsidiary_isolation() -> None:
    """验证公司公共区、部门受控区、标准件库与摩世勒独立区（含独立待审箱/归档与细分子目录浏览）的全域治理闭环。"""
    old_bypass = settings.AUTH_DEV_BYPASS
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []

    settings.AUTH_DEV_BYPASS = True
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    try:
        await main_engine.dispose()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            # 1) 概览接口返回全部 6 大正式受控区目录配置 + 部门清单
            ov_resp = await ac.get("/api/dms/overview")
            assert ov_resp.status_code == 200
            ov = ov_resp.json()
            zone_keys = [z["key"] for z in ov["zones"]]
            assert zone_keys == [
                "PUB_公司制度与公共区",
                "DEPT_部门受控区",
                "PROJ_项目交付主库",
                "LIB_研发标准件与通用库",
                "SUB_摩世勒独立区",
                "AI_知识语料库",
            ]
            assert "财务部" in ov["departments"]
            assert "行政人事部" in ov["departments"]

            # 2) 浏览群晖正式区真实子目录（PUB / DEPT / SUB）+ 路径穿越拦截
            pub_browse = await ac.get(
                "/api/dms/zone-folders",
                params={"root_zone": "PUB_公司制度与公共区"},
            )
            assert pub_browse.status_code == 200
            assert {f["name"] for f in pub_browse.json()["folders"]} >= {"公司制度", "公文模板"}

            dept_browse = await ac.get(
                "/api/dms/zone-folders",
                params={"root_zone": "DEPT_部门受控区", "subpath": "财务部"},
            )
            assert dept_browse.status_code == 200
            assert dept_browse.json()["current_path"] == "/DEPT_部门受控区/财务部"
            assert len(dept_browse.json()["folders"]) >= 1

            bad_traverse = await ac.get(
                "/api/dms/zone-folders",
                params={"root_zone": "PUB_公司制度与公共区", "subpath": "../SYS_IT运维与备份"},
            )
            assert bad_traverse.status_code == 400

            home_root = (await ac.get("/api/dms/home-files")).json()["home_root"]

            # 3) 公司制度与公共区（PUB_）：必须选择二级分类，支持细分子目录
            pub_missing_cat = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "考勤与休假管理制度",
                    "root_zone": "PUB_公司制度与公共区",
                    "dept_name": "行政人事部",
                    "change_reason": "缺少公共区二级分类测试",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                },
            )
            assert pub_missing_cat.status_code == 400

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
                },
            )
            assert pub_ok.status_code == 200
            pub_req = pub_ok.json()
            created_req_ids.append(pub_req["id"])
            assert (
                pub_req["target_nas_path"]
                == "/PUB_公司制度与公共区/公司制度/行政人事制度/考勤与休假管理制度_V1.0.pdf"
            )
            assert (
                await ac.post(
                    f"/api/dms/requests/{pub_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            pub_exec = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert pub_exec.status_code == 200
            created_doc_ids.append(pub_exec.json()["document_id"])

            # 4) 部门受控区（DEPT_）：按标准部门 + 细分子目录发布，且支持按部门精准检索
            dept_ok = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "仓库收发与呆滞料管理制度",
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "财务部",
                    "target_subpath": "部门规章与SOP",
                    "version_bump": "initial",
                    "change_reason": "财务内控部门制度发布",
                    "source_nas_path": f"{home_root}/仓库收发与呆滞料管理制度_V1.0.pdf",
                },
            )
            assert dept_ok.status_code == 200
            dept_req = dept_ok.json()
            created_req_ids.append(dept_req["id"])
            assert (
                dept_req["target_nas_path"]
                == "/DEPT_部门受控区/财务部/部门规章与SOP/仓库收发与呆滞料管理制度_V1.0.pdf"
            )
            assert (
                await ac.post(
                    f"/api/dms/requests/{dept_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            dept_exec = await ac.post(
                f"/api/dms/requests/{dept_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert dept_exec.status_code == 200
            dept_doc_id = dept_exec.json()["document_id"]
            created_doc_ids.append(dept_doc_id)

            dept_docs = (
                await ac.get(
                    "/api/dms/documents",
                    params={"root_zone": "DEPT_部门受控区", "dept_name": "财务部"},
                )
            ).json()["items"]
            assert any(d["id"] == dept_doc_id for d in dept_docs)

            # 5) 摩世勒独立区（SUB_）：限定子公司 3 部门 + 独立待审交稿箱与独立历史归档隔离
            sub_bad_dept = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "publish",
                    "title": "外贸出货标准",
                    "root_zone": "SUB_摩世勒独立区",
                    "dept_name": "生产车间",
                    "change_reason": "非法母公司部门拦截测试",
                    "source_nas_path": f"{home_root}/考勤与休假管理制度_V1.0.pdf",
                    "auto_rename_to_standard": True,
                },
            )
            assert sub_bad_dept.status_code == 400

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
                },
            )
            assert sub_ok.status_code == 200
            sub_req = sub_ok.json()
            created_req_ids.append(sub_req["id"])
            # 待审箱落在子公司独立目录，不与母公司混用
            assert sub_req["inbox_nas_path"].startswith("/SUB_摩世勒独立区/待审交稿箱/外贸部/")
            assert sub_req["target_nas_path"] == "/SUB_摩世勒独立区/外贸部/摩世勒外贸报关流程_V1.0.pdf"

            assert (
                await ac.post(
                    f"/api/dms/requests/{sub_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            sub_exec = await ac.post(
                f"/api/dms/requests/{sub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert sub_exec.status_code == 200
            sub_doc_id = sub_exec.json()["document_id"]
            created_doc_ids.append(sub_doc_id)

            # 子公司文档作废时，自动归档至 /SUB_摩世勒独立区/历史归档/已作废文件/（不混入母公司冷库）
            sub_obs = await ac.post(
                "/api/dms/requests",
                json={
                    "action_type": "obsolete",
                    "document_id": sub_doc_id,
                    "version_bump": "obsolete",
                    "change_reason": "子公司旧流程废止",
                },
            )
            assert sub_obs.status_code == 200
            sub_obs_req = sub_obs.json()
            created_req_ids.append(sub_obs_req["id"])
            assert (
                await ac.post(
                    f"/api/dms/requests/{sub_obs_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            assert (
                await ac.post(
                    f"/api/dms/requests/{sub_obs_req['id']}/controller-decide",
                    json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
                )
            ).status_code == 200
            sub_after = (await ac.get(f"/api/dms/documents/{sub_doc_id}")).json()["document"]
            assert sub_after["status"] == "obsolete"
            assert sub_after["nas_path"].startswith("/SUB_摩世勒独立区/历史归档/已作废文件/")
    finally:
        settings.AUTH_DEV_BYPASS = old_bypass
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        async with MainSessionLocal() as db:
            if created_doc_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE document_id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_documents WHERE id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
            if created_req_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE request_id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_change_requests WHERE id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
            await db.commit()
        await main_engine.dispose()


@pytest.mark.asyncio
async def test_dms_standard_coding_auto_generate_home_copy_and_recode_non_destructive() -> None:
    """验证标准编码规则、批量自动生成、逐一改码另存副本（不覆盖原稿）与已发布文档改编码另存新份（不覆盖原版）。"""
    old_bypass = settings.AUTH_DEV_BYPASS
    old_syno_mode = settings.SYNOLOGY_MODE
    old_dt_mode = settings.DINGTALK_SYNC_MODE
    created_doc_ids: list[str] = []
    created_req_ids: list[str] = []

    settings.AUTH_DEV_BYPASS = True
    settings.SYNOLOGY_MODE = "mock"
    settings.DINGTALK_SYNC_MODE = "mock"

    try:
        await main_engine.dispose()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as ac:
            # 1) 查询编码规则清单
            rules_resp = await ac.get("/api/dms/coding-rules")
            assert rules_resp.status_code == 200
            rules = rules_resp.json()
            assert len(rules) == 6
            assert any(r["root_zone"] == "PUB_公司制度与公共区" and "TR-PUB-" in r["formula"] for r in rules)

            # 2) 自动连续生成 2 个不冲突的部门编码（含可分段编辑明细）
            gen_resp = await ac.post(
                "/api/dms/generate-doc-code",
                json={
                    "root_zone": "DEPT_部门受控区",
                    "dept_name": "财务部",
                    "count": 2,
                },
            )
            assert gen_resp.status_code == 200
            gen_data = gen_resp.json()
            assert len(gen_data["items"]) == 2
            code_1 = gen_data["items"][0]["doc_code"]
            code_2 = gen_data["items"][1]["doc_code"]
            assert code_1.startswith("TR-DEPT-FIN-")
            assert code_1 != code_2
            assert len(gen_data["items"][0]["segments"]) == 4

            # 3) 按新编码在个人 home 另存一份规范副本（原文件保留不动）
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
            copy_body = copy_resp.json()
            assert copy_body["source_preserved"] is True
            assert f"{home_root}/已编码规范副本/" in copy_body["copy_nas_path"]
            assert copy_body["copy_file_name"] == f"{code_1}_费用报销管理办法_V1.0.pdf"

            # 4) 使用自定义编码提交发布 -> 审批通过后正式文档使用该精确编码且文件名以编码开头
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
                },
            )
            assert pub_resp.status_code == 200
            pub_req = pub_resp.json()
            created_req_ids.append(pub_req["id"])
            assert pub_req["doc_code"] == code_1
            assert pub_req["standardized_file_name"] == f"{code_1}_费用报销管理办法_V1.0.pdf"

            # 重复编码提交必须拦截 (409)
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
                },
            )
            assert dup_resp.status_code == 409

            assert (
                await ac.post(
                    f"/api/dms/requests/{pub_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            exec_1 = await ac.post(
                f"/api/dms/requests/{pub_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_1.status_code == 200
            doc_id_1 = exec_1.json()["document_id"]
            created_doc_ids.append(doc_id_1)

            doc_1 = (await ac.get(f"/api/dms/documents/{doc_id_1}")).json()["document"]
            assert doc_1["doc_code"] == code_1
            assert doc_1["file_name"] == f"{code_1}_费用报销管理办法_V1.0.pdf"

            # 5) 对已发布正式文档「改编码另存新份」：绝不覆盖原文档，而是生成独立新文档
            recode_resp = await ac.post(
                f"/api/dms/documents/{doc_id_1}/recode-copy",
                json={
                    "new_doc_code": code_2,
                    "new_title": "费用报销管理办法_专项版",
                    "change_reason": "调整编码另存独立版本，原文档保留",
                },
            )
            assert recode_resp.status_code == 200
            recode_req = recode_resp.json()
            created_req_ids.append(recode_req["id"])
            assert recode_req["doc_code"] == code_2
            assert recode_req["standardized_file_name"] == f"{code_2}_费用报销管理办法_专项版_V1.0.pdf"

            assert (
                await ac.post(
                    f"/api/dms/requests/{recode_req['id']}/manager-decide",
                    json={"decision": "approve"},
                )
            ).status_code == 200
            exec_2 = await ac.post(
                f"/api/dms/requests/{recode_req['id']}/controller-decide",
                json={"decision": "approve", "naming_ok": True, "version_ok": True, "security_ok": True},
            )
            assert exec_2.status_code == 200
            doc_id_2 = exec_2.json()["document_id"]
            assert doc_id_2 and doc_id_2 != doc_id_1
            created_doc_ids.append(doc_id_2)

            # 确认原文档依旧有效且编码/路径完全未被覆盖，新文档独立存在
            orig_after = (await ac.get(f"/api/dms/documents/{doc_id_1}")).json()["document"]
            new_after = (await ac.get(f"/api/dms/documents/{doc_id_2}")).json()["document"]
            assert orig_after["status"] == "active"
            assert orig_after["doc_code"] == code_1
            assert new_after["status"] == "active"
            assert new_after["doc_code"] == code_2
    finally:
        settings.AUTH_DEV_BYPASS = old_bypass
        settings.SYNOLOGY_MODE = old_syno_mode
        settings.DINGTALK_SYNC_MODE = old_dt_mode
        async with MainSessionLocal() as db:
            if created_doc_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE document_id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_documents WHERE id = ANY(:ids)"),
                    {"ids": created_doc_ids},
                )
            if created_req_ids:
                await db.execute(
                    text("DELETE FROM dms_audit_logs WHERE request_id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
                await db.execute(
                    text("DELETE FROM dms_change_requests WHERE id = ANY(:ids)"),
                    {"ids": created_req_ids},
                )
            await db.commit()
        await main_engine.dispose()
