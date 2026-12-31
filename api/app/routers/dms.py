"""群晖 NAS 文控治理控制面 API（零上传/下载流量中转 · 纯 NAS 内部移交/检出/审核编排）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.database import get_main_db
from app.schemas.dms import (
    DmsApproveActionRequest,
    DmsApproveActionResponse,
    DmsAuditLogItem,
    DmsChangeRequestItem,
    DmsChangeRequestListResponse,
    DmsCheckoutDraftRequest,
    DmsCodingRuleItem,
    DmsCodingRulesUpdateRequest,
    DmsCompletenessRuleItem,
    DmsCompletenessRuleListResponse,
    DmsCompletenessRulesUpdateRequest,
    DmsCreateCodedCopyRequest,
    DmsCreateCodedCopyResponse,
    DmsDirectoryApprovalRouteItem,
    DmsDirectoryApprovalRoutesResponse,
    DmsDirectoryApprovalRoutesUpdateRequest,
    DmsDocumentDetailResponse,
    DmsDocumentItem,
    DmsDocumentListResponse,
    DmsDraftCheckoutItem,
    DmsDraftCheckoutListResponse,
    DmsEncryptionInspectItem,
    DmsEncryptionInspectRequest,
    DmsEncryptionInspectResponse,
    DmsGenerateCodeRequest,
    DmsGenerateCodeResponse,
    DmsGovernanceSettingsItem,
    DmsGovernanceSettingsUpdateRequest,
    DmsHomeBrowseResponse,
    DmsOverdueScanResponse,
    DmsOverviewResponse,
    DmsPdfRenderTriggerResponse,
    DmsProjectCompletenessCheckItem,
    DmsProjectCompletenessResponse,
    DmsProjectListResponse,
    DmsProjectSummaryItem,
    DmsReassignRequest,
    DmsRecodeCopyRequest,
    DmsRemindRequestResponse,
    DmsRoleMemberItem,
    DmsRoleMembersResponse,
    DmsRoleMembersUpdateRequest,
    DmsShareLinkCreateRequest,
    DmsShareLinkItem,
    DmsTransferRequestCreate,
    DmsTransferValidateRequest,
    DmsTransferValidateResponse,
    DmsZoneBrowseResponse,
    DmsZoneCategoriesResponse,
)
from app.services import dms_service

router = APIRouter(prefix="/api/dms", tags=["dms"])


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _request_base_url(request: Request) -> str:
    fwd_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
    fwd_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    if fwd_host:
        return f"{fwd_proto or request.url.scheme or 'http'}://{fwd_host}"
    host = (request.headers.get("host") or "").strip()
    if host:
        return f"{fwd_proto or request.url.scheme or 'http'}://{host}"
    return str(request.base_url).rstrip("/")


@router.get(
    "/overview",
    response_model=DmsOverviewResponse,
    summary="获取文控工作台统计、群晖跳转 URL、文控/主管专属名单与审批开关",
)
async def dms_overview_endpoint(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsOverviewResponse:
    data = await dms_service.get_dms_overview(db, user=user)
    return DmsOverviewResponse(**data)


@router.get(
    "/governance/settings",
    response_model=DmsGovernanceSettingsItem,
    summary="获取文控审批流程开关配置（日常文控直审 / 废弃强制主管必审）",
)
async def get_dms_governance_settings_endpoint(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsGovernanceSettingsItem:
    return DmsGovernanceSettingsItem(**(await dms_service.get_governance_settings(db)))


@router.put(
    "/governance/settings",
    response_model=DmsGovernanceSettingsItem,
    summary="管理员更新文控审批开关配置（废弃强制主管审批锁定不可关闭）",
)
async def update_dms_governance_settings_endpoint(
    payload: DmsGovernanceSettingsUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsGovernanceSettingsItem:
    data = await dms_service.update_governance_settings(
        db,
        require_manager_for_publish=payload.require_manager_for_publish,
        require_manager_for_upgrade=payload.require_manager_for_upgrade,
        require_manager_for_to_ai=payload.require_manager_for_to_ai,
        allow_self_approve=payload.allow_self_approve,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsGovernanceSettingsItem(**data)


@router.get(
    "/governance/role-members",
    response_model=DmsRoleMembersResponse,
    summary="管理员查看可配置的文控专员 (dms_controller) 与部门审批主管 (dms_manager) 人员名单",
)
async def list_dms_role_members_endpoint(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsRoleMembersResponse:
    items = await dms_service.list_dms_role_members(db, actor=user)
    return DmsRoleMembersResponse(
        items=[DmsRoleMemberItem(**i) for i in items],
        total=len(items),
    )


@router.put(
    "/governance/role-members",
    response_model=DmsRoleMembersResponse,
    summary="管理员批量设置文控专员与部门审批主管人员（直接同步 RBAC sys_user_roles）",
)
async def update_dms_role_members_endpoint(
    payload: DmsRoleMembersUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsRoleMembersResponse:
    items = await dms_service.update_dms_role_members(
        db,
        controller_user_ids=payload.controller_user_ids,
        manager_user_ids=payload.manager_user_ids,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsRoleMembersResponse(
        items=[DmsRoleMemberItem(**i) for i in items],
        total=len(items),
    )


@router.post(
    "/governance/test-notify",
    summary="管理员一键测试钉钉个人工作通知卡片（asyncsend_v2）并诊断配置状态",
)
async def test_dms_dingtalk_notify_endpoint(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    from app.core.config import settings
    from app.integrations.dingtalk_rate_limiter import dingtalk_rate_limiter
    from app.services.dingtalk_notify_service import send_dingtalk_work_card

    if not dms_service.is_platform_admin(user):
        raise HTTPException(
            status_code=403,
            detail="仅平台管理员可触发钉钉工作通知连通性测试",
        )
    my_info = await dms_service._lookup_user_info(db, str(user.get("id") or ""))
    dt_uid = my_info.get("dingtalk_userid")
    base_url = _request_base_url(request)
    receipt = await send_dingtalk_work_card(
        dingtalk_userids=[dt_uid] if dt_uid else [],
        title="[测试] 铁人平台文控钉钉工作通知连通测试",
        markdown_body=(
            f"### 钉钉个人工作通知测试成功\n"
            f"- **接收人**：{my_info.get('name') or user.get('name')}\n"
            f"- **接口**：`asyncsend_v2`（最大并发 {settings.DINGTALK_MAX_CONCURRENCY} / QPS {settings.DINGTALK_QPS_LIMIT}）\n"
            f"- **说明**：文控提交待审、主管/文控退回、转委派与上架完成均通过此通道精准通知到人。\n"
        ),
        action_title="打开文控中心",
        action_url=f"{(settings.PLATFORM_PUBLIC_URL.strip() or base_url).rstrip('/')}/assets/nas?tab=approvals",
    )
    return {
        "diagnostics": {
            "dingtalk_sync_mode": (settings.DINGTALK_SYNC_MODE or "mock").strip().lower(),
            "agent_id_configured": bool((settings.DINGTALK_AGENT_ID or "").strip()),
            "oauth_configured": bool(settings.dingtalk_oauth_configured),
            "platform_public_url": settings.PLATFORM_PUBLIC_URL.strip() or base_url,
            "my_dingtalk_userid": dt_uid,
            "rate_limiter": dingtalk_rate_limiter.snapshot(),
        },
        "receipt": receipt,
    }


@router.get(
    "/home-files",
    response_model=DmsHomeBrowseResponse,
    summary="浏览当前员工自己的群晖 /homes/<全拼>/ 目录（用于选稿移交，零流量中转）",
)
async def browse_home_files_endpoint(
    subpath: str | None = Query(default=None, description="相对个人 home 的子路径"),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsHomeBrowseResponse:
    data = await dms_service.browse_user_home_files(db, user=user, subpath=subpath)
    return DmsHomeBrowseResponse(**data)


@router.get(
    "/zone-folders",
    response_model=DmsZoneBrowseResponse,
    summary="浏览 6 大正式受控区（公共/部门/项目/标准件库/摩世勒/AI）在群晖上的真实子目录，用于精准选定移交目标文件夹",
)
async def browse_zone_folders_endpoint(
    root_zone: str = Query(..., description="顶层正式受控区，如 PUB_公司制度与公共区 / DEPT_部门受控区"),
    subpath: str | None = Query(default=None, description="相对该分区的子路径"),
    _user: dict[str, Any] = Depends(get_current_user),
) -> DmsZoneBrowseResponse:
    data = await dms_service.browse_zone_folders(root_zone=root_zone, subpath=subpath)
    return DmsZoneBrowseResponse(**data)


@router.get(
    "/zone-categories",
    response_model=DmsZoneCategoriesResponse,
    summary="获取受控区二级目录列表（支持先读缓存秒开 + 传 refresh=true 实时同步群晖并补充新增二级目录）",
)
async def list_zone_categories_endpoint(
    root_zone: str = Query(..., description="顶层正式受控区"),
    refresh: bool = Query(default=False, description="是否强制实时同步群晖最新二级目录"),
    _user: dict[str, Any] = Depends(get_current_user),
) -> DmsZoneCategoriesResponse:
    data = await dms_service.get_zone_categories_swr(root_zone, refresh=refresh)
    return DmsZoneCategoriesResponse(**data)


@router.get(
    "/coding-rules",
    response_model=list[DmsCodingRuleItem],
    summary="获取全域 6 大受控区标准文档编码规范（规则公式、示例与可自定义分类/部门缩写表）",
)
async def list_coding_rules_endpoint(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> list[DmsCodingRuleItem]:
    rules = await dms_service.get_effective_coding_rules_catalog(db)
    return [DmsCodingRuleItem(**r) for r in rules]


@router.put(
    "/governance/coding-rules",
    response_model=list[DmsCodingRuleItem],
    summary="保存全域 6 大受控区自定义编码类型与逐级规则（仅管理员）",
)
async def update_coding_rules_endpoint(
    payload: DmsCodingRulesUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> list[DmsCodingRuleItem]:
    rules = await dms_service.update_coding_rules(
        db,
        rules=[item.model_dump() for item in payload.rules],
        actor=user,
        client_ip=_client_ip(request),
    )
    return [DmsCodingRuleItem(**r) for r in rules]


@router.post(
    "/governance/coding-rules/reset-defaults",
    response_model=list[DmsCodingRuleItem],
    summary="一键恢复全域 6 大受控区默认编码类型与规则（仅管理员）",
)
async def reset_coding_rules_endpoint(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> list[DmsCodingRuleItem]:
    rules = await dms_service.reset_coding_rules(
        db,
        actor=user,
        client_ip=_client_ip(request),
    )
    return [DmsCodingRuleItem(**r) for r in rules]


@router.get(
    "/governance/directory-routes",
    response_model=DmsDirectoryApprovalRoutesResponse,
    summary="获取 NAS 目录与部门主管/文控专员审核路由配置列表",
)
async def list_directory_routes_endpoint(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDirectoryApprovalRoutesResponse:
    items = await dms_service.list_directory_approval_routes(db)
    return DmsDirectoryApprovalRoutesResponse(
        items=[DmsDirectoryApprovalRouteItem(**it) for it in items],
        total=len(items),
    )


@router.put(
    "/governance/directory-routes",
    response_model=DmsDirectoryApprovalRoutesResponse,
    summary="保存 NAS 目录与部门主管/文控专员直接审核关系配置（仅管理员）",
)
async def update_directory_routes_endpoint(
    payload: DmsDirectoryApprovalRoutesUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDirectoryApprovalRoutesResponse:
    items = await dms_service.update_directory_approval_routes(
        db,
        items=[it.model_dump() for it in payload.items],
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsDirectoryApprovalRoutesResponse(
        items=[DmsDirectoryApprovalRouteItem(**it) for it in items],
        total=len(items),
    )


@router.post(
    "/generate-doc-code",
    response_model=DmsGenerateCodeResponse,
    summary="按全域可配置编码规则自动分配 1~50 个不冲突的标准文档编码（支持自定义类型码与逐级调整）",
)
async def generate_doc_code_endpoint(
    payload: DmsGenerateCodeRequest,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsGenerateCodeResponse:
    data = await dms_service.generate_next_doc_codes(
        db,
        root_zone=payload.root_zone,
        dept_name=payload.dept_name,
        project_code=payload.project_code,
        project_subdir=payload.project_subdir,
        category=payload.category,
        ai_category=payload.ai_category,
        custom_type_code=payload.custom_type_code,
        custom_prefix=payload.custom_prefix,
        count=payload.count,
        exclude_codes=payload.exclude_codes,
    )
    return DmsGenerateCodeResponse(**data)


@router.post(
    "/home-files/create-coded-copy",
    response_model=DmsCreateCodedCopyResponse,
    summary="按新编码在员工个人 home/已编码规范副本/ 另存一份规范副本（绝不覆盖或修改用户原文件）",
)
async def create_coded_copy_endpoint(
    payload: DmsCreateCodedCopyRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsCreateCodedCopyResponse:
    data = await dms_service.create_coded_copy_in_home(
        db,
        source_nas_path=payload.source_nas_path,
        doc_code=payload.doc_code,
        title=payload.title,
        version=payload.version,
        user=user,
        client_ip=_client_ip(request),
    )
    return DmsCreateCodedCopyResponse(**data)


@router.post(
    "/documents/{doc_id}/recode-copy",
    response_model=DmsChangeRequestItem,
    summary="对已发布受控文档改编码另存新份送审（原正式文档 100% 保留不动，绝不覆盖）",
)
async def recode_document_copy_endpoint(
    doc_id: str,
    payload: DmsRecodeCopyRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsChangeRequestItem:
    item = await dms_service.recode_document_as_new_copy(
        db,
        doc_id=doc_id,
        new_doc_code=payload.new_doc_code,
        new_title=payload.new_title,
        root_zone=payload.root_zone,
        dept_name=payload.dept_name,
        business_line=payload.business_line,
        project_code=payload.project_code,
        project_name=payload.project_name,
        project_subdir=payload.project_subdir,
        category=payload.category,
        target_subpath=payload.target_subpath,
        ai_category=payload.ai_category,
        security_level=payload.security_level,
        change_reason=payload.change_reason,
        manager_id=payload.manager_id,
        controller_id=payload.controller_id,
        applicant=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsChangeRequestItem(**item)


@router.post(
    "/inspect-encryption",
    response_model=DmsEncryptionInspectResponse,
    summary="移交前 512B 零流量快检：自动识别天锐/新锐绿盾等透明加密文件并提示先解密",
)
async def inspect_encryption_endpoint(
    payload: DmsEncryptionInspectRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsEncryptionInspectResponse:
    data = await dms_service.inspect_nas_files_encryption(
        db,
        nas_paths=payload.nas_paths,
        user=user,
    )
    return DmsEncryptionInspectResponse(
        enabled=bool(data["enabled"]),
        block_on_detect=bool(data["block_on_detect"]),
        has_encrypted=bool(data["has_encrypted"]),
        encrypted_count=int(data["encrypted_count"]),
        items=[DmsEncryptionInspectItem(**it) for it in data["items"]],
    )


@router.post(
    "/validate-transfer",
    response_model=DmsTransferValidateResponse,
    summary="移交前实时校验全域目标文件夹、源图禁传红线、512B 绿盾加密头与文件名管理标准",
)
async def validate_transfer_endpoint(
    payload: DmsTransferValidateRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsTransferValidateResponse:
    res = dms_service.validate_transfer_and_build_paths(
        action_type=payload.action_type,
        title=payload.title,
        doc_code=payload.doc_code,
        root_zone=payload.root_zone,
        dept_name=payload.dept_name,
        business_line=payload.business_line,
        project_code=payload.project_code,
        project_name=payload.project_name,
        project_subdir=payload.project_subdir,
        category=payload.category,
        target_subpath=payload.target_subpath,
        ai_category=payload.ai_category,
        current_version=payload.current_version,
        version_bump=payload.version_bump,
        source_nas_path=payload.source_nas_path,
        original_file_name=payload.original_file_name,
    )
    if (
        payload.source_nas_path
        and payload.action_type in ("publish", "upgrade", "to_ai")
        and not res.get("blocked_reason")
    ):
        try:
            enc = await dms_service.inspect_nas_files_encryption(
                db,
                nas_paths=[payload.source_nas_path],
                user=user,
            )
            first = (enc.get("items") or [None])[0]
            if first:
                res["encryption_status"] = first["status"]
                if first.get("encrypted"):
                    res["encryption_issue"] = first["message"]
                    if enc.get("block_on_detect"):
                        res["encryption_blocked"] = True
                        res["blocked_reason"] = first["message"]
        except (HTTPException, OSError, ValueError):
            res["encryption_status"] = "unverified"
    return DmsTransferValidateResponse(**res)


@router.post(
    "/documents/{doc_id}/checkout-draft",
    response_model=DmsDraftCheckoutItem,
    summary="升版前置检出：保留正式区原版不断供，NAS 内部拷贝一份规范新版草稿到员工个人 home/待修订草稿/",
)
async def checkout_draft_endpoint(
    doc_id: str,
    payload: DmsCheckoutDraftRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDraftCheckoutItem:
    item = await dms_service.checkout_revision_draft(
        db,
        doc_id=doc_id,
        version_bump=payload.version_bump,
        user=user,
        client_ip=_client_ip(request),
    )
    return DmsDraftCheckoutItem(**item)


@router.get(
    "/checkouts",
    response_model=DmsDraftCheckoutListResponse,
    summary="获取当前用户从正式区检出到个人 home 的待修订草稿清单",
)
async def list_checkouts_endpoint(
    include_all: bool = Query(default=False),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDraftCheckoutListResponse:
    items = await dms_service.list_user_checkouts(
        db, user=user, include_all_status=include_all
    )
    return DmsDraftCheckoutListResponse(
        items=[DmsDraftCheckoutItem(**i) for i in items],
        total=len(items),
    )


@router.post(
    "/checkouts/{checkout_id}/cancel",
    summary="取消待修订草稿绑定（不删除个人 home 备份文件）",
)
async def cancel_checkout_endpoint(
    checkout_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    return await dms_service.cancel_checkout_draft(db, checkout_id=checkout_id, user=user)


@router.get(
    "/documents",
    response_model=DmsDocumentListResponse,
    summary="检索受控文档（默认时间倒序 + 分页；仅返现行唯一有效版及群晖跳转 URL）",
)
async def list_dms_documents_endpoint(
    q: str | None = Query(default=None),
    root_zone: str | None = Query(default=None),
    status: str = Query(default="active"),
    project_code: str | None = Query(default=None),
    project_subdir: str | None = Query(default=None),
    dept_name: str | None = Query(default=None),
    sort_by: str = Query(default="updated_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=300),
    limit: int = Query(default=100, ge=1, le=300),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDocumentListResponse:
    data = await dms_service.list_documents(
        db,
        q=q,
        root_zone=root_zone,
        status_filter=status,
        project_code=project_code,
        project_subdir=project_subdir,
        dept_name=dept_name,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
        limit=limit,
    )
    return DmsDocumentListResponse(
        items=[DmsDocumentItem(**i) for i in data["items"]],
        total=int(data["total"]),
        page=int(data["page"]),
        page_size=int(data["page_size"]),
    )


@router.get(
    "/documents/{doc_id}",
    response_model=DmsDocumentDetailResponse,
    summary="查看受控文档详情、全生命周期版本时间轴（含冷库历史版跳转 URL）、受控外发与审计流水",
)
async def get_dms_document_detail_endpoint(
    doc_id: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsDocumentDetailResponse:
    detail = await dms_service.get_document_detail(db, doc_id)
    return DmsDocumentDetailResponse(**detail)


@router.get(
    "/governance/completeness-rules",
    response_model=DmsCompletenessRuleListResponse,
    summary="获取项目文档完备性检查标准（含 8 项铁人消防初始清单，支持自定义增删改）",
)
async def list_completeness_rules_endpoint(
    active_only: bool = Query(default=False),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsCompletenessRuleListResponse:
    items = await dms_service.list_project_completeness_rules(db, active_only=active_only)
    return DmsCompletenessRuleListResponse(
        items=[DmsCompletenessRuleItem(**i) for i in items],
        total=len(items),
    )


@router.put(
    "/governance/completeness-rules",
    response_model=DmsCompletenessRuleListResponse,
    summary="管理员批量维护项目文档完备性检查标准（必齐/建议、目标分区、关键词与格式）",
)
async def update_completeness_rules_endpoint(
    payload: DmsCompletenessRulesUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsCompletenessRuleListResponse:
    items = await dms_service.update_project_completeness_rules(
        db,
        items=[i.model_dump() for i in payload.items],
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsCompletenessRuleListResponse(
        items=[DmsCompletenessRuleItem(**i) for i in items],
        total=len(items),
    )


@router.post(
    "/governance/completeness-rules/reset-defaults",
    response_model=DmsCompletenessRuleListResponse,
    summary="管理员一键恢复项目文档完备性 8 项初始标准",
)
async def reset_completeness_rules_endpoint(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsCompletenessRuleListResponse:
    items = await dms_service.reset_project_completeness_rules(
        db,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsCompletenessRuleListResponse(
        items=[DmsCompletenessRuleItem(**i) for i in items],
        total=len(items),
    )


@router.get(
    "/projects/{project_code}/completeness",
    response_model=DmsProjectCompletenessResponse,
    summary="实时检查单个项目文档完备性（逐项列出已齐/缺失及一键补交目标分区）",
)
async def get_project_completeness_endpoint(
    project_code: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsProjectCompletenessResponse:
    data = await dms_service.get_project_completeness_report(db, project_code=project_code)
    return DmsProjectCompletenessResponse(
        **{
            **data,
            "items": [DmsProjectCompletenessCheckItem(**i) for i in data["items"]],
        }
    )


@router.post(
    "/documents/{doc_id}/request-pdf-render",
    response_model=DmsPdfRenderTriggerResponse,
    summary="工程原图自动转 PDF 发布版触发接口（配置内网渲染节点则自动派发，否则引导手动移交 PDF）",
)
async def request_pdf_render_endpoint(
    doc_id: str,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsPdfRenderTriggerResponse:
    data = await dms_service.trigger_cad_pdf_render(
        db,
        doc_id=doc_id,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsPdfRenderTriggerResponse(**data)


@router.get(
    "/projects",
    response_model=DmsProjectListResponse,
    summary="按项目聚合 5 大标准子目录受控文档卡片",
)
async def list_dms_projects_endpoint(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsProjectListResponse:
    items = await dms_service.list_project_summaries(db)
    return DmsProjectListResponse(
        items=[DmsProjectSummaryItem(**i) for i in items],
        total=len(items),
    )


@router.get(
    "/requests",
    response_model=DmsChangeRequestListResponse,
    summary="获取文控移交审批工单队列（支持关键词搜索、仅看转给我的待办与分页）",
)
async def list_dms_requests_endpoint(
    status: str | None = Query(default=None),
    mine_only: bool = Query(default=False),
    assigned_to_me: bool = Query(default=False),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=200),
    limit: int = Query(default=80, ge=1, le=200),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsChangeRequestListResponse:
    data = await dms_service.list_change_requests(
        db,
        viewer=user,
        status_filter=status,
        applicant_id=str(user.get("id")) if mine_only else None,
        assigned_user_id=str(user.get("id")) if assigned_to_me else None,
        q=q,
        page=page,
        page_size=page_size,
        limit=limit,
    )
    return DmsChangeRequestListResponse(
        items=[DmsChangeRequestItem(**i) for i in data["items"]],
        total=int(data["total"]),
        page=int(data["page"]),
        page_size=int(data["page_size"]),
    )


@router.post(
    "/requests",
    response_model=DmsChangeRequestItem,
    summary="提交纯 NAS 内部移交审批单（发布 / 检出升版 / 作废封存 / 移交 AI 语料库；零流量过平台）",
)
async def submit_dms_request_endpoint(
    payload: DmsTransferRequestCreate,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsChangeRequestItem:
    item = await dms_service.submit_transfer_request(
        db,
        action_type=payload.action_type,
        title=payload.title,
        doc_code=payload.doc_code,
        root_zone=payload.root_zone,
        dept_name=payload.dept_name,
        business_line=payload.business_line,
        project_code=payload.project_code,
        project_name=payload.project_name,
        project_subdir=payload.project_subdir,
        category=payload.category,
        target_subpath=payload.target_subpath,
        ai_category=payload.ai_category,
        security_level=payload.security_level,
        version_bump=payload.version_bump,
        change_reason=payload.change_reason,
        document_id=payload.document_id,
        checkout_id=payload.checkout_id,
        source_nas_path=payload.source_nas_path,
        auto_rename_to_standard=payload.auto_rename_to_standard,
        manager_id=payload.manager_id,
        controller_id=payload.controller_id,
        suppress_notify=payload.suppress_notify,
        batch_total=payload.batch_total,
        applicant=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsChangeRequestItem(**item)


@router.post(
    "/requests/{req_id}/manager-decide",
    response_model=DmsApproveActionResponse,
    summary="部门主管审批（同意流转至文控核验台 / 退回修改）",
)
async def manager_decide_endpoint(
    req_id: str,
    payload: DmsApproveActionRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsApproveActionResponse:
    res = await dms_service.manager_decide_request(
        db,
        req_id=req_id,
        decision=payload.decision,
        comment=payload.comment,
        actor=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsApproveActionResponse(
        request=DmsChangeRequestItem(**res["request"]),
        document_id=res["document_id"],
        message=res["message"],
    )


@router.post(
    "/requests/{req_id}/controller-decide",
    response_model=DmsApproveActionResponse,
    summary="文控专员三项合规核验并触发 NAS 内部原子移交 / 升版归档 / 作废封存 / 移交 AI",
)
async def controller_decide_endpoint(
    req_id: str,
    payload: DmsApproveActionRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsApproveActionResponse:
    res = await dms_service.controller_decide_and_execute(
        db,
        req_id=req_id,
        decision=payload.decision,
        comment=payload.comment,
        naming_ok=payload.naming_ok,
        version_ok=payload.version_ok,
        security_ok=payload.security_ok,
        actor=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsApproveActionResponse(
        request=DmsChangeRequestItem(**res["request"]),
        document_id=res["document_id"],
        message=res["message"],
    )


@router.post(
    "/requests/{req_id}/reassign",
    response_model=DmsApproveActionResponse,
    summary="明确转委派文控专员或部门主管（选错文控改派 / 请假转交 / 管理员明确转委派代审）",
)
async def reassign_dms_request_endpoint(
    req_id: str,
    payload: DmsReassignRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsApproveActionResponse:
    res = await dms_service.reassign_request_approver(
        db,
        req_id=req_id,
        target_role=payload.target_role,
        target_user_id=payload.target_user_id,
        reason=payload.reason,
        actor=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsApproveActionResponse(
        request=DmsChangeRequestItem(**res["request"]),
        document_id=res["document_id"],
        message=res["message"],
    )


@router.post(
    "/requests/{req_id}/withdraw",
    response_model=DmsApproveActionResponse,
    summary="发起人或管理员在待审前撤回申请（升版自动恢复草稿检出态）",
)
async def withdraw_dms_request_endpoint(
    req_id: str,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsApproveActionResponse:
    res = await dms_service.withdraw_request(
        db,
        req_id=req_id,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsApproveActionResponse(
        request=DmsChangeRequestItem(**res["request"]),
        document_id=res["document_id"],
        message=res["message"],
    )


@router.post(
    "/requests/{req_id}/remind",
    response_model=DmsRemindRequestResponse,
    summary="发起人或管理员手动一键催办当前待审人（发送钉钉个人工作通知卡片）",
)
async def remind_dms_request_endpoint(
    req_id: str,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsRemindRequestResponse:
    res = await dms_service.remind_pending_request(
        db,
        req_id=req_id,
        actor=user,
        base_url=_request_base_url(request),
        client_ip=_client_ip(request),
    )
    return DmsRemindRequestResponse(**res)


@router.post(
    "/governance/run-overdue-reminders",
    response_model=DmsOverdueScanResponse,
    summary="管理员立即触发一次 24 小时超时未审自动催办扫描（仅管理员）",
)
async def run_overdue_reminders_endpoint(
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsOverdueScanResponse:
    if not dms_service.is_platform_admin(user):
        raise HTTPException(
            status_code=403,
            detail="仅平台管理员 / 数字化部可手动触发超时催办扫描",
        )
    res = await dms_service.run_overdue_approval_reminders(
        db,
        base_url=_request_base_url(request),
    )
    return DmsOverdueScanResponse(**res)


@router.post(
    "/documents/{doc_id}/share-links",
    response_model=DmsShareLinkItem,
    summary="为现行受控文档生成群晖受控外发链接（强制密码 + 有效期，下载直走群晖）",
)
async def create_share_link_endpoint(
    doc_id: str,
    payload: DmsShareLinkCreateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> DmsShareLinkItem:
    item = await dms_service.create_controlled_share_link(
        db,
        doc_id=doc_id,
        recipient_org=payload.recipient_org,
        expires_days=payload.expires_days,
        password=payload.password,
        remark=payload.remark,
        actor=user,
        client_ip=_client_ip(request),
    )
    return DmsShareLinkItem(**item)


@router.post(
    "/share-links/{link_id}/revoke",
    summary="提前吊销受控外发链接",
)
async def revoke_share_link_endpoint(
    link_id: str,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> dict[str, Any]:
    return await dms_service.revoke_share_link(
        db,
        link_id=link_id,
        actor=user,
        client_ip=_client_ip(request),
    )


@router.get(
    "/audits",
    response_model=list[DmsAuditLogItem],
    summary="查询最近文控全生命周期移交与审批审计流水",
)
async def list_dms_audits_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_main_db),
) -> list[DmsAuditLogItem]:
    items = await dms_service.list_recent_audits(db, limit=limit)
    return [DmsAuditLogItem(**i) for i in items]
