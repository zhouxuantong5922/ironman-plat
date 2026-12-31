from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

DmsRootZone = Literal[
    "PUB_公司制度与公共区",
    "DEPT_部门受控区",
    "PROJ_项目交付主库",
    "LIB_研发标准件与通用库",
    "SUB_摩世勒独立区",
    "AI_知识语料库",
]

DmsActionType = Literal["publish", "upgrade", "obsolete", "to_ai"]
DmsVersionBump = Literal["initial", "minor", "major", "obsolete", "ai_copy"]
DmsSecurityLevel = Literal["public", "internal", "confidential"]
DmsAiCategory = Literal[
    "国家与行业标准",
    "脱敏标书与方案",
    "3D装配SOP",
    "常见问题库",
]


class DmsHomeFileItem(BaseModel):
    name: str
    path: str
    isdir: bool
    size: int = 0
    mtime: int = 0
    synology_open_url: str


class DmsHomeBrowseResponse(BaseModel):
    nas_username: str
    home_root: str
    current_path: str
    parent_path: str | None = None
    synology_home_url: str
    synology_mode: str
    items: list[DmsHomeFileItem]


class DmsZoneCatalogItem(BaseModel):
    key: str
    label: str
    description: str
    nas_root: str
    synology_open_url: str
    doc_count: int
    categories: list[str] = Field(default_factory=list)


class DmsZoneBrowseResponse(BaseModel):
    root_zone: str
    zone_root: str
    current_path: str
    parent_path: str | None = None
    relative_subpath: str = ""
    synology_open_url: str
    synology_mode: str
    folders: list[DmsHomeFileItem]


class DmsZoneCategoriesResponse(BaseModel):
    root_zone: str
    categories: list[str] = Field(default_factory=list)
    newly_added: list[str] = Field(default_factory=list)
    from_cache: bool = True
    synced_at: str | None = None


class DmsCodingRuleItem(BaseModel):
    root_zone: str
    label: str
    prefix: str = ""
    include_year: bool = True
    year_format: Literal["YYYYMM", "YYMM", "YYYY", "YY"] = "YYYYMM"
    seq_digits: int = Field(default=3, ge=2, le=5)
    formula: str
    example: str
    description: str
    code_map: dict[str, str] = Field(default_factory=dict)


class DmsCodingRuleUpdateItem(BaseModel):
    root_zone: DmsRootZone
    prefix: str = Field(default="", max_length=24)
    include_year: bool = True
    year_format: Literal["YYYYMM", "YYMM", "YYYY", "YY"] = "YYYYMM"
    seq_digits: int = Field(default=3, ge=2, le=5)
    description: str | None = Field(default=None, max_length=400)
    code_map: dict[str, str] = Field(default_factory=dict)


class DmsCodingRulesUpdateRequest(BaseModel):
    rules: list[DmsCodingRuleUpdateItem] = Field(..., min_length=1, max_length=12)


class DmsCodeSegment(BaseModel):
    key: str
    label: str
    value: str
    editable: bool = True


class DmsGenerateCodeRequest(BaseModel):
    root_zone: DmsRootZone
    dept_name: str | None = None
    project_code: str | None = None
    project_subdir: str | None = None
    category: str | None = None
    ai_category: str | None = None
    custom_type_code: str | None = Field(default=None, max_length=24)
    custom_prefix: str | None = Field(default=None, max_length=48)
    count: int = Field(default=1, ge=1, le=50)
    exclude_codes: list[str] = Field(default_factory=list)


class DmsGeneratedCodeEntry(BaseModel):
    doc_code: str
    segments: list[DmsCodeSegment]


class DmsGenerateCodeResponse(BaseModel):
    root_zone: str
    formula: str
    example: str
    description: str
    prefix: str
    items: list[DmsGeneratedCodeEntry]


class DmsCreateCodedCopyRequest(BaseModel):
    source_nas_path: str = Field(..., min_length=1)
    doc_code: str = Field(..., min_length=3, max_length=64)
    title: str = Field(..., min_length=1, max_length=255)
    version: str = Field(default="V1.0", max_length=16)


class DmsCreateCodedCopyResponse(BaseModel):
    source_nas_path: str
    copy_nas_path: str
    copy_file_name: str
    doc_code: str
    synology_open_url: str
    source_preserved: bool = True
    message: str


class DmsRecodeCopyRequest(BaseModel):
    new_doc_code: str = Field(..., min_length=3, max_length=64)
    new_title: str | None = Field(default=None, max_length=255)
    root_zone: DmsRootZone | None = None
    dept_name: str | None = None
    business_line: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    project_subdir: str | None = None
    category: str | None = None
    target_subpath: str | None = None
    ai_category: str | None = None
    security_level: DmsSecurityLevel | None = None
    change_reason: str = Field(..., min_length=1, max_length=500)
    manager_id: str | None = None
    controller_id: str | None = None
    suppress_notify: bool = Field(
        default=False,
        description="批量提交多份文件时，前 N-1 份置 true 仅由最后 1 份合并发送 1 条钉钉个人工作通知（节省付费 API 额度并避免弹窗轰炸）",
    )
    batch_total: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="批量提交总数（>1 时汇总展示在钉钉工作通知卡片中）",
    )


class DmsTransferValidateRequest(BaseModel):
    action_type: DmsActionType
    title: str = Field(..., min_length=1, max_length=255)
    doc_code: str | None = Field(default=None, max_length=64)
    root_zone: DmsRootZone
    dept_name: str | None = None
    business_line: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    project_subdir: str | None = None
    category: str | None = Field(
        default=None,
        description="非项目分区的二级标准分类（如 PUB 的公司制度/公文模板、LIB 的图框与标准模板）",
    )
    target_subpath: str | None = Field(
        default=None,
        description="可选：目标分类或部门下的细分子文件夹相对路径（如 行政人事制度 或 税务与内控）",
    )
    ai_category: str | None = None
    current_version: str | None = None
    version_bump: DmsVersionBump = "minor"
    source_nas_path: str | None = None
    original_file_name: str | None = None


class DmsTransferValidateResponse(BaseModel):
    doc_code: str | None = None
    proposed_version: str
    standardized_file_name: str
    inbox_nas_path: str
    target_nas_path: str
    archive_nas_path: str | None = None
    smb_source_hint: str | None = None
    folder_valid: bool
    folder_issues: list[str] = Field(default_factory=list)
    naming_compliant: bool
    naming_issues: list[str] = Field(default_factory=list)
    encryption_status: Literal["plaintext", "encrypted", "unverified", "skipped"] = "skipped"
    encryption_blocked: bool = False
    encryption_issue: str | None = None
    blocked_reason: str | None = None


class DmsEncryptionInspectRequest(BaseModel):
    nas_paths: list[str] = Field(
        ...,
        min_length=1,
        max_length=30,
        description="待执行 512B 头部快检的群晖文件路径列表（限个人 home 或受控区文件）",
    )


class DmsEncryptionInspectItem(BaseModel):
    path: str
    file_name: str
    checked: bool
    encrypted: bool
    status: Literal["plaintext", "encrypted", "unverified", "skipped"]
    detected_signature: str | None = None
    expected_magic: str | None = None
    actual_hex_prefix: str | None = None
    message: str


class DmsEncryptionInspectResponse(BaseModel):
    enabled: bool = True
    block_on_detect: bool = True
    has_encrypted: bool = False
    encrypted_count: int = 0
    items: list[DmsEncryptionInspectItem] = Field(default_factory=list)


class DmsCheckoutDraftRequest(BaseModel):
    version_bump: Literal["minor", "major"] = "minor"


class DmsDraftCheckoutItem(BaseModel):
    id: str
    document_id: str
    document_title: str = ""
    doc_code: str = ""
    base_version: str
    target_version: str
    version_bump: str
    user_id: str
    user_name: str
    nas_username: str
    source_formal_nas_path: str
    draft_nas_path: str
    draft_file_name: str
    synology_open_url: str
    status: str
    request_id: str | None = None
    created_at: str


class DmsDraftCheckoutListResponse(BaseModel):
    items: list[DmsDraftCheckoutItem]
    total: int


class DmsTransferRequestCreate(BaseModel):
    action_type: DmsActionType
    title: str = Field(default="", max_length=255)
    doc_code: str | None = Field(default=None, max_length=64)
    root_zone: DmsRootZone = "PROJ_项目交付主库"
    dept_name: str | None = None
    business_line: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    project_subdir: str | None = None
    category: str | None = None
    target_subpath: str | None = None
    ai_category: str | None = None
    security_level: DmsSecurityLevel = "internal"
    version_bump: DmsVersionBump = "minor"
    change_reason: str = Field(..., min_length=1, max_length=500)
    document_id: str | None = None
    checkout_id: str | None = None
    source_nas_path: str | None = None
    auto_rename_to_standard: bool = Field(
        default=False,
        description="当源文件名不符合规范时，是否允许移交至 INBOX 时由 NAS 自动按标准名重命名（false 则严格拦截要求先规范改名）",
    )
    manager_id: str | None = None
    controller_id: str | None = None
    suppress_notify: bool = Field(
        default=False,
        description="批量提交多份文件时，前 N-1 份置 true 仅由最后 1 份合并发送 1 条钉钉个人工作通知（节省付费 API 额度并避免弹窗轰炸）",
    )
    batch_total: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="批量提交总数（>1 时汇总展示在钉钉工作通知卡片中）",
    )


class DmsDocumentItem(BaseModel):
    id: str
    doc_code: str
    title: str
    root_zone: str
    dept_name: str | None = None
    business_line: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    project_subdir: str | None = None
    current_version: str
    status: str
    security_level: str
    file_name: str
    file_ext: str
    file_size: int
    mime_type: str | None = None
    sha256: str | None = None
    nas_path: str
    synology_open_url: str
    smb_source_hint: str | None = None
    owner_user_id: str | None = None
    owner_name: str | None = None
    controller_user_id: str | None = None
    controller_name: str | None = None
    effective_at: str
    obsoleted_at: str | None = None
    obsolete_reason: str | None = None
    version_count: int = 1
    updated_at: str


class DmsDocumentListResponse(BaseModel):
    items: list[DmsDocumentItem]
    total: int
    page: int = 1
    page_size: int = 20


class DmsDocumentVersionItem(BaseModel):
    id: str
    document_id: str
    version_no: str
    version_type: str
    change_summary: str | None = None
    file_name: str
    file_size: int
    mime_type: str | None = None
    sha256: str | None = None
    nas_path: str
    synology_open_url: str
    status: str
    author_name: str | None = None
    manager_name: str | None = None
    controller_name: str | None = None
    request_id: str | None = None
    published_at: str
    archived_at: str | None = None


class DmsShareLinkItem(BaseModel):
    id: str
    document_id: str
    version_no: str
    recipient_org: str
    share_url: str
    share_password: str
    expires_at: str
    remark: str | None = None
    created_by_name: str | None = None
    revoked_at: str | None = None
    is_active: bool
    created_at: str


class DmsAuditLogItem(BaseModel):
    id: str
    document_id: str | None = None
    request_id: str | None = None
    actor_id: str | None = None
    actor_name: str | None = None
    action: str
    summary: str | None = None
    client_ip: str | None = None
    created_at: str


class DmsDocumentDetailResponse(BaseModel):
    document: DmsDocumentItem
    versions: list[DmsDocumentVersionItem]
    share_links: list[DmsShareLinkItem]
    audits: list[DmsAuditLogItem]


class DmsGovernanceSettingsItem(BaseModel):
    require_manager_for_publish: bool = False
    require_manager_for_upgrade: bool = False
    require_manager_for_to_ai: bool = False
    require_manager_for_obsolete: bool = True
    allow_self_approve: bool = True
    updated_by: str | None = None
    updated_at: str | None = None


class DmsGovernanceSettingsUpdateRequest(BaseModel):
    require_manager_for_publish: bool = False
    require_manager_for_upgrade: bool = False
    require_manager_for_to_ai: bool = False
    allow_self_approve: bool = True


class DmsRoleMemberItem(BaseModel):
    id: str
    name: str
    nas_username: str | None = None
    pinyin: str | None = None
    pinyin_initials: str | None = None
    dept_name: str | None = None
    title: str | None = None
    is_controller: bool = False
    is_manager: bool = False
    is_admin: bool = False


class DmsRoleMembersResponse(BaseModel):
    items: list[DmsRoleMemberItem]
    total: int


class DmsRoleMembersUpdateRequest(BaseModel):
    controller_user_ids: list[str] = Field(default_factory=list)
    manager_user_ids: list[str] = Field(default_factory=list)


class DmsReassignRequest(BaseModel):
    target_role: Literal["controller", "manager"]
    target_user_id: str = Field(..., min_length=1, max_length=64)
    reason: str = Field(..., min_length=1, max_length=300)


class DmsChangeRequestItem(BaseModel):
    id: str
    req_no: str
    doc_code: str | None = None
    action_type: str
    document_id: str | None = None
    checkout_id: str | None = None
    title: str
    root_zone: str
    dept_name: str | None = None
    business_line: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    project_subdir: str | None = None
    ai_category: str | None = None
    security_level: str
    current_version: str | None = None
    proposed_version: str
    version_bump: str
    change_reason: str
    source_nas_path: str | None = None
    original_file_name: str | None = None
    standardized_file_name: str | None = None
    file_size: int
    mime_type: str | None = None
    inbox_nas_path: str | None = None
    target_nas_path: str | None = None
    synology_inbox_url: str | None = None
    synology_target_url: str | None = None
    applicant_id: str
    applicant_name: str
    manager_id: str | None = None
    manager_name: str | None = None
    manager_status: str
    manager_comment: str | None = None
    manager_decided_at: str | None = None
    controller_id: str | None = None
    controller_name: str | None = None
    controller_status: str
    controller_comment: str | None = None
    checklist_json: dict[str, Any] = Field(default_factory=dict)
    controller_decided_at: str | None = None
    dingtalk_notify_log: list[dict[str, Any]] = Field(default_factory=list)
    delegation_log: list[dict[str, Any]] = Field(default_factory=list)
    status: str
    execution_summary: str | None = None
    waiting_hours: float = 0.0
    is_overdue_24h: bool = False
    reminder_count: int = 0
    last_reminded_at: str | None = None
    created_at: str
    updated_at: str


class DmsPendingSummaryItem(BaseModel):
    id: str
    req_no: str
    title: str
    status: str
    assignee_name: str
    applicant_name: str
    waiting_hours: float = 0.0
    is_overdue_24h: bool = False


class DmsRemindRequestResponse(BaseModel):
    req_id: str
    req_no: str
    recipient_name: str
    waiting_hours: float
    reminder_count: int
    receipt: dict[str, Any] = Field(default_factory=dict)
    message: str


class DmsOverdueScanResponse(BaseModel):
    threshold_hours: int
    scanned_pending: int
    overdue_found: int
    reminded_count: int
    skipped_recent: int
    details: list[dict[str, Any]] = Field(default_factory=list)


class DmsChangeRequestListResponse(BaseModel):
    items: list[DmsChangeRequestItem]
    total: int
    page: int = 1
    page_size: int = 20


class DmsApproveActionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=500)
    naming_ok: bool = True
    version_ok: bool = True
    security_ok: bool = True


class DmsApproveActionResponse(BaseModel):
    request: DmsChangeRequestItem
    document_id: str | None = None
    message: str


class DmsShareLinkCreateRequest(BaseModel):
    recipient_org: str = Field(..., min_length=1, max_length=128, description="外部接收单位（客户/供应商）")
    expires_days: int = Field(default=7, ge=1, le=30, description="外发有效期（1~30 天）")
    password: str | None = Field(default=None, max_length=32, description="留空自动生成 6 位提取码")
    remark: str | None = Field(default=None, max_length=300)


class DmsProjectSummaryItem(BaseModel):
    project_code: str
    project_name: str
    business_line: str
    smb_source_hint: str
    synology_folder_url: str
    total_active_docs: int
    subdir_counts: dict[str, int]
    required_total: int = 0
    required_met: int = 0
    optional_total: int = 0
    optional_met: int = 0
    completion_rate: int = 100
    missing_required_names: list[str] = Field(default_factory=list)


class DmsProjectListResponse(BaseModel):
    items: list[DmsProjectSummaryItem]
    total: int


class DmsCompletenessRuleItem(BaseModel):
    id: str | None = None
    rule_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    business_line: str = Field(default="ALL", max_length=64)
    project_subdir: str = Field(..., min_length=1, max_length=64)
    keyword_patterns: list[str] = Field(default_factory=list)
    file_exts: list[str] = Field(default_factory=list)
    min_count: int = Field(default=1, ge=1, le=50)
    is_required: bool = True
    sort_order: int = Field(default=10, ge=0, le=9999)
    is_active: bool = True
    description: str | None = Field(default=None, max_length=500)
    updated_by: str | None = None
    updated_at: str | None = None


class DmsCompletenessRuleListResponse(BaseModel):
    items: list[DmsCompletenessRuleItem]
    total: int


class DmsCompletenessRulesUpdateRequest(BaseModel):
    items: list[DmsCompletenessRuleItem] = Field(..., min_length=1, max_length=50)


class DmsProjectCompletenessCheckItem(BaseModel):
    rule_code: str
    name: str
    project_subdir: str
    keyword_patterns: list[str] = Field(default_factory=list)
    file_exts: list[str] = Field(default_factory=list)
    min_count: int
    matched_count: int
    is_required: bool
    satisfied: bool
    description: str | None = None
    matched_docs: list[dict[str, Any]] = Field(default_factory=list)


class DmsProjectCompletenessResponse(BaseModel):
    project_code: str
    project_name: str
    business_line: str
    required_total: int
    required_met: int
    optional_total: int
    optional_met: int
    completion_rate: int
    is_complete: bool
    items: list[DmsProjectCompletenessCheckItem]


class DmsPdfRenderTriggerResponse(BaseModel):
    mode: Literal["hook_dispatched", "manual_transfer_fallback"]
    document_id: str
    doc_code: str
    source_file_name: str
    target_pdf_subdir: str = "正式发布图纸_PDF"
    message: str


class DmsReviewerOption(BaseModel):
    id: str
    name: str
    nas_username: str | None = None
    pinyin: str | None = None
    pinyin_initials: str | None = None
    dept_name: str | None = None
    title: str | None = None
    roles: list[str] = Field(default_factory=list)


class DmsDirectoryApprovalRouteItem(BaseModel):
    id: str | None = None
    nas_path_prefix: str = Field(..., min_length=1, max_length=255)
    label: str = Field(default="", max_length=128)
    manager_id: str | None = None
    manager_name: str | None = None
    controller_id: str | None = None
    controller_name: str | None = None
    require_manager: bool = True
    lock_approvers: bool = False
    is_active: bool = True
    remark: str | None = Field(default=None, max_length=300)


class DmsDirectoryApprovalRoutesResponse(BaseModel):
    items: list[DmsDirectoryApprovalRouteItem]
    total: int


class DmsDirectoryApprovalRoutesUpdateRequest(BaseModel):
    items: list[DmsDirectoryApprovalRouteItem] = Field(default_factory=list, max_length=200)


class DmsOverviewResponse(BaseModel):
    active_documents: int
    obsolete_documents: int
    archived_versions: int
    pending_manager_count: int
    pending_controller_count: int
    my_pending_manager_count: int = 0
    my_pending_controller_count: int = 0
    pending_summary: list[DmsPendingSummaryItem] = Field(default_factory=list)
    overdue_reminder_hours: int = 24
    is_dms_controller: bool = False
    is_dms_manager: bool = False
    is_dms_admin: bool = False
    active_share_links: int
    my_checked_out_count: int
    synology_mode: str
    synology_base_url: str
    synology_web_url: str
    synology_home_url: str
    my_nas_username: str
    dingtalk_notify_mode: str
    can_view_smb_source: bool
    zone_counts: dict[str, int]
    zones: list[DmsZoneCatalogItem] = Field(default_factory=list)
    coding_rules: list[DmsCodingRuleItem] = Field(default_factory=list)
    departments: list[str] = Field(default_factory=list)
    governance: DmsGovernanceSettingsItem = Field(default_factory=DmsGovernanceSettingsItem)
    directory_routes: list[DmsDirectoryApprovalRouteItem] = Field(default_factory=list)
    controllers: list[DmsReviewerOption] = Field(default_factory=list)
    managers: list[DmsReviewerOption] = Field(default_factory=list)
    reviewers: list[DmsReviewerOption]
