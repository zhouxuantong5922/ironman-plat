import { authFetch } from "../lib/auth-http";

export type DmsRootZone =
  | "PUB_公司制度与公共区"
  | "DEPT_部门受控区"
  | "PROJ_项目交付主库"
  | "LIB_研发标准件与通用库"
  | "SUB_摩世勒独立区"
  | "AI_知识语料库";

export type DmsActionType = "publish" | "upgrade" | "obsolete" | "to_ai";
export type DmsVersionBump = "initial" | "minor" | "major" | "obsolete" | "ai_copy";
export type DmsSecurityLevel = "public" | "internal" | "confidential";

export const DMS_PROJECT_SUBDIRS = [
  "正式发布图纸_PDF",
  "BOM与采购清单",
  "商务与合同",
  "质量与现场交付",
  "工程源图_CAD与SW",
] as const;

export const DMS_PUB_CATEGORIES = [
  "公司制度",
  "公文模板",
  "正版软件白名单下载",
] as const;

export const DMS_LIB_CATEGORIES = [
  "SolidWorks_Toolbox",
  "国标与外购件3D库",
  "图框与标准模板",
] as const;

export const DMS_SUB_DEPTS = ["外贸部", "工程技术中心", "财务部"] as const;

export const DMS_BUSINESS_LINES = [
  "储能_宁德项目",
  "储能_非宁德项目",
  "EPC工程项目",
  "标准产品项目",
] as const;

export const DMS_AI_CATEGORIES = [
  "国家与行业标准",
  "脱敏标书与方案",
  "3D装配SOP",
  "常见问题库",
] as const;

export interface DmsZoneCatalogItem {
  readonly key: DmsRootZone;
  readonly label: string;
  readonly description: string;
  readonly nas_root: string;
  readonly synology_open_url: string;
  readonly doc_count: number;
  readonly categories: readonly string[];
}

export interface DmsZoneBrowseResponse {
  readonly root_zone: string;
  readonly zone_root: string;
  readonly current_path: string;
  readonly parent_path: string | null;
  readonly relative_subpath: string;
  readonly synology_open_url: string;
  readonly synology_mode: string;
  readonly folders: readonly DmsHomeFileItem[];
}

export interface DmsZoneCategoriesResponse {
  readonly root_zone: string;
  readonly categories: readonly string[];
  readonly newly_added: readonly string[];
  readonly from_cache: boolean;
  readonly synced_at: string | null;
}

export type DmsYearFormat = "YYYYMM" | "YYMM" | "YYYY" | "YY";

export interface DmsCodingRuleItem {
  readonly root_zone: DmsRootZone;
  readonly label: string;
  readonly prefix: string;
  readonly include_year: boolean;
  readonly year_format: DmsYearFormat;
  readonly seq_digits: number;
  readonly formula: string;
  readonly example: string;
  readonly description: string;
  readonly code_map: Readonly<Record<string, string>>;
}

export interface DmsCodingRuleUpdateItem {
  readonly root_zone: DmsRootZone;
  readonly prefix: string;
  readonly include_year: boolean;
  readonly year_format: DmsYearFormat;
  readonly seq_digits: number;
  readonly description?: string;
  readonly code_map: Readonly<Record<string, string>>;
}

export interface DmsCodeSegment {
  readonly key: string;
  readonly label: string;
  readonly value: string;
  readonly editable: boolean;
}

export interface DmsGeneratedCodeEntry {
  readonly doc_code: string;
  readonly segments: readonly DmsCodeSegment[];
}

export interface DmsGenerateCodeResponse {
  readonly root_zone: string;
  readonly formula: string;
  readonly example: string;
  readonly description: string;
  readonly prefix: string;
  readonly items: readonly DmsGeneratedCodeEntry[];
}

export interface DmsCreateCodedCopyResponse {
  readonly source_nas_path: string;
  readonly copy_nas_path: string;
  readonly copy_file_name: string;
  readonly doc_code: string;
  readonly synology_open_url: string;
  readonly source_preserved: boolean;
  readonly message: string;
}

export interface DmsRecodeCopyPayload {
  readonly new_doc_code: string;
  readonly new_title?: string;
  readonly root_zone?: DmsRootZone;
  readonly dept_name?: string;
  readonly business_line?: string;
  readonly project_code?: string;
  readonly project_name?: string;
  readonly project_subdir?: string;
  readonly category?: string;
  readonly target_subpath?: string;
  readonly ai_category?: string;
  readonly security_level?: DmsSecurityLevel;
  readonly change_reason: string;
  readonly manager_id?: string;
  readonly controller_id?: string;
  readonly suppress_notify?: boolean;
  readonly batch_total?: number;
}

export interface DmsReviewerOption {
  readonly id: string;
  readonly name: string;
  readonly nas_username?: string | null;
  readonly pinyin?: string | null;
  readonly pinyin_initials?: string | null;
  readonly dept_name: string | null;
  readonly title: string | null;
  readonly roles: readonly string[];
}

export interface DmsGovernanceSettingsItem {
  readonly require_manager_for_publish: boolean;
  readonly require_manager_for_upgrade: boolean;
  readonly require_manager_for_to_ai: boolean;
  readonly require_manager_for_obsolete: boolean;
  readonly allow_self_approve: boolean;
  readonly updated_by: string | null;
  readonly updated_at: string | null;
}

export interface DmsRoleMemberItem {
  readonly id: string;
  readonly name: string;
  readonly nas_username?: string | null;
  readonly pinyin?: string | null;
  readonly pinyin_initials?: string | null;
  readonly dept_name: string | null;
  readonly title: string | null;
  readonly is_controller: boolean;
  readonly is_manager: boolean;
  readonly is_admin: boolean;
}

export interface DmsDelegationEntry {
  readonly at: string;
  readonly role: "controller" | "manager" | string;
  readonly from_id: string;
  readonly from_name: string;
  readonly to_id: string;
  readonly to_name: string;
  readonly by_id: string;
  readonly by_name: string;
  readonly is_admin_takeover?: boolean;
  readonly reason: string;
}

export interface DmsDirectoryApprovalRouteItem {
  readonly id?: string | null;
  readonly nas_path_prefix: string;
  readonly label: string;
  readonly manager_id?: string | null;
  readonly manager_name?: string | null;
  readonly controller_id?: string | null;
  readonly controller_name?: string | null;
  readonly require_manager: boolean;
  readonly lock_approvers: boolean;
  readonly is_active: boolean;
  readonly remark?: string | null;
}

export interface DmsPendingSummaryItem {
  readonly id: string;
  readonly req_no: string;
  readonly title: string;
  readonly status: string;
  readonly assignee_name: string;
  readonly applicant_name: string;
  readonly waiting_hours: number;
  readonly is_overdue_24h: boolean;
}

export interface DmsOverviewResponse {
  readonly active_documents: number;
  readonly obsolete_documents: number;
  readonly archived_versions: number;
  readonly pending_manager_count: number;
  readonly pending_controller_count: number;
  readonly my_pending_manager_count: number;
  readonly my_pending_controller_count: number;
  readonly pending_summary?: readonly DmsPendingSummaryItem[];
  readonly overdue_reminder_hours?: number;
  readonly is_dms_controller: boolean;
  readonly is_dms_manager: boolean;
  readonly is_dms_admin: boolean;
  readonly active_share_links: number;
  readonly my_checked_out_count: number;
  readonly synology_mode: string;
  readonly synology_base_url: string;
  readonly synology_web_url: string;
  readonly synology_home_url: string;
  readonly my_nas_username: string;
  readonly dingtalk_notify_mode: string;
  readonly can_view_smb_source: boolean;
  readonly zone_counts: Readonly<Record<string, number>>;
  readonly zones: readonly DmsZoneCatalogItem[];
  readonly coding_rules: readonly DmsCodingRuleItem[];
  readonly departments: readonly string[];
  readonly governance: DmsGovernanceSettingsItem;
  readonly directory_routes?: readonly DmsDirectoryApprovalRouteItem[];
  readonly controllers: readonly DmsReviewerOption[];
  readonly managers: readonly DmsReviewerOption[];
  readonly reviewers: readonly DmsReviewerOption[];
}

export interface DmsHomeFileItem {
  readonly name: string;
  readonly path: string;
  readonly isdir: boolean;
  readonly size: number;
  readonly mtime: number;
  readonly synology_open_url: string;
}

export interface DmsHomeBrowseResponse {
  readonly nas_username: string;
  readonly home_root: string;
  readonly current_path: string;
  readonly parent_path: string | null;
  readonly synology_home_url: string;
  readonly synology_mode: string;
  readonly items: readonly DmsHomeFileItem[];
}

export interface DmsTransferValidateResponse {
  readonly doc_code: string | null;
  readonly proposed_version: string;
  readonly standardized_file_name: string;
  readonly inbox_nas_path: string;
  readonly target_nas_path: string;
  readonly archive_nas_path: string | null;
  readonly smb_source_hint: string | null;
  readonly folder_valid: boolean;
  readonly folder_issues: readonly string[];
  readonly naming_compliant: boolean;
  readonly naming_issues: readonly string[];
  readonly encryption_status?: "plaintext" | "encrypted" | "unverified" | "skipped";
  readonly encryption_blocked?: boolean;
  readonly encryption_issue?: string | null;
  readonly blocked_reason: string | null;
}

export interface DmsEncryptionInspectItem {
  readonly path: string;
  readonly file_name: string;
  readonly checked: boolean;
  readonly encrypted: boolean;
  readonly status: "plaintext" | "encrypted" | "unverified" | "skipped";
  readonly detected_signature: string | null;
  readonly expected_magic: string | null;
  readonly actual_hex_prefix: string | null;
  readonly message: string;
}

export interface DmsEncryptionInspectResponse {
  readonly enabled: boolean;
  readonly block_on_detect: boolean;
  readonly has_encrypted: boolean;
  readonly encrypted_count: number;
  readonly items: readonly DmsEncryptionInspectItem[];
}

export interface DmsDraftCheckoutItem {
  readonly id: string;
  readonly document_id: string;
  readonly document_title: string;
  readonly doc_code: string;
  readonly base_version: string;
  readonly target_version: string;
  readonly version_bump: string;
  readonly user_id: string;
  readonly user_name: string;
  readonly nas_username: string;
  readonly source_formal_nas_path: string;
  readonly draft_nas_path: string;
  readonly draft_file_name: string;
  readonly synology_open_url: string;
  readonly status: string;
  readonly request_id: string | null;
  readonly created_at: string;
}

export interface DmsDocumentItem {
  readonly id: string;
  readonly doc_code: string;
  readonly title: string;
  readonly root_zone: string;
  readonly dept_name: string | null;
  readonly business_line: string | null;
  readonly project_code: string | null;
  readonly project_name: string | null;
  readonly project_subdir: string | null;
  readonly current_version: string;
  readonly status: "active" | "obsolete" | string;
  readonly security_level: DmsSecurityLevel | string;
  readonly file_name: string;
  readonly file_ext: string;
  readonly file_size: number;
  readonly mime_type: string | null;
  readonly sha256: string | null;
  readonly nas_path: string;
  readonly synology_open_url: string;
  readonly smb_source_hint: string | null;
  readonly owner_user_id: string | null;
  readonly owner_name: string | null;
  readonly controller_user_id: string | null;
  readonly controller_name: string | null;
  readonly effective_at: string;
  readonly obsoleted_at: string | null;
  readonly obsolete_reason: string | null;
  readonly version_count: number;
  readonly updated_at: string;
}

export interface DmsDocumentVersionItem {
  readonly id: string;
  readonly document_id: string;
  readonly version_no: string;
  readonly version_type: string;
  readonly change_summary: string | null;
  readonly file_name: string;
  readonly file_size: number;
  readonly mime_type: string | null;
  readonly sha256: string | null;
  readonly nas_path: string;
  readonly synology_open_url: string;
  readonly status: "current" | "superseded" | "obsolete" | string;
  readonly author_name: string | null;
  readonly manager_name: string | null;
  readonly controller_name: string | null;
  readonly request_id: string | null;
  readonly published_at: string;
  readonly archived_at: string | null;
}

export interface DmsShareLinkItem {
  readonly id: string;
  readonly document_id: string;
  readonly version_no: string;
  readonly recipient_org: string;
  readonly share_url: string;
  readonly share_password: string;
  readonly expires_at: string;
  readonly remark: string | null;
  readonly created_by_name: string | null;
  readonly revoked_at: string | null;
  readonly is_active: boolean;
  readonly created_at: string;
}

export interface DmsAuditLogItem {
  readonly id: string;
  readonly document_id: string | null;
  readonly request_id: string | null;
  readonly actor_id: string | null;
  readonly actor_name: string | null;
  readonly action: string;
  readonly summary: string | null;
  readonly client_ip: string | null;
  readonly created_at: string;
}

export interface DmsDocumentDetailResponse {
  readonly document: DmsDocumentItem;
  readonly versions: readonly DmsDocumentVersionItem[];
  readonly share_links: readonly DmsShareLinkItem[];
  readonly audits: readonly DmsAuditLogItem[];
}

export interface DmsChangeRequestItem {
  readonly id: string;
  readonly req_no: string;
  readonly doc_code: string | null;
  readonly action_type: DmsActionType | string;
  readonly document_id: string | null;
  readonly checkout_id: string | null;
  readonly title: string;
  readonly root_zone: string;
  readonly dept_name: string | null;
  readonly business_line: string | null;
  readonly project_code: string | null;
  readonly project_name: string | null;
  readonly project_subdir: string | null;
  readonly ai_category: string | null;
  readonly security_level: string;
  readonly current_version: string | null;
  readonly proposed_version: string;
  readonly version_bump: string;
  readonly change_reason: string;
  readonly source_nas_path: string | null;
  readonly original_file_name: string | null;
  readonly standardized_file_name: string | null;
  readonly file_size: number;
  readonly mime_type: string | null;
  readonly inbox_nas_path: string | null;
  readonly target_nas_path: string | null;
  readonly synology_inbox_url: string | null;
  readonly synology_target_url: string | null;
  readonly applicant_id: string;
  readonly applicant_name: string;
  readonly manager_id: string | null;
  readonly manager_name: string | null;
  readonly manager_status: string;
  readonly manager_comment: string | null;
  readonly manager_decided_at: string | null;
  readonly controller_id: string | null;
  readonly controller_name: string | null;
  readonly controller_status: string;
  readonly controller_comment: string | null;
  readonly checklist_json: Readonly<Record<string, boolean>>;
  readonly controller_decided_at: string | null;
  readonly dingtalk_notify_log: readonly Readonly<Record<string, unknown>>[];
  readonly delegation_log: readonly DmsDelegationEntry[];
  readonly status:
    | "pending_manager"
    | "pending_controller"
    | "executed"
    | "rejected"
    | "withdrawn"
    | string;
  readonly execution_summary: string | null;
  readonly waiting_hours?: number;
  readonly is_overdue_24h?: boolean;
  readonly reminder_count?: number;
  readonly last_reminded_at?: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface DmsProjectSummaryItem {
  readonly project_code: string;
  readonly project_name: string;
  readonly business_line: string;
  readonly smb_source_hint: string;
  readonly synology_folder_url: string;
  readonly total_active_docs: number;
  readonly subdir_counts: Readonly<Record<string, number>>;
  readonly required_total?: number;
  readonly required_met?: number;
  readonly optional_total?: number;
  readonly optional_met?: number;
  readonly completion_rate?: number;
  readonly missing_required_names?: readonly string[];
}

export interface DmsCompletenessRuleItem {
  readonly id?: string | null;
  readonly rule_code: string;
  readonly name: string;
  readonly business_line: string;
  readonly project_subdir: string;
  readonly keyword_patterns: readonly string[];
  readonly file_exts: readonly string[];
  readonly min_count: number;
  readonly is_required: boolean;
  readonly sort_order: number;
  readonly is_active: boolean;
  readonly description?: string | null;
  readonly updated_by?: string | null;
  readonly updated_at?: string | null;
}

export interface DmsProjectCompletenessCheckItem {
  readonly rule_code: string;
  readonly name: string;
  readonly project_subdir: string;
  readonly keyword_patterns: readonly string[];
  readonly file_exts: readonly string[];
  readonly min_count: number;
  readonly matched_count: number;
  readonly is_required: boolean;
  readonly satisfied: boolean;
  readonly description?: string | null;
  readonly matched_docs: readonly {
    readonly id: string;
    readonly doc_code: string;
    readonly title: string;
    readonly current_version: string;
    readonly file_name: string;
    readonly synology_open_url: string;
  }[];
}

export interface DmsProjectCompletenessResponse {
  readonly project_code: string;
  readonly project_name: string;
  readonly business_line: string;
  readonly required_total: number;
  readonly required_met: number;
  readonly optional_total: number;
  readonly optional_met: number;
  readonly completion_rate: number;
  readonly is_complete: boolean;
  readonly items: readonly DmsProjectCompletenessCheckItem[];
}

export interface DmsPdfRenderTriggerResponse {
  readonly mode: "hook_dispatched" | "manual_transfer_fallback";
  readonly document_id: string;
  readonly doc_code: string;
  readonly source_file_name: string;
  readonly target_pdf_subdir: string;
  readonly message: string;
}

export interface DmsTransferRequestCreatePayload {
  readonly action_type: DmsActionType;
  readonly title?: string;
  readonly doc_code?: string;
  readonly root_zone?: DmsRootZone;
  readonly dept_name?: string;
  readonly business_line?: string;
  readonly project_code?: string;
  readonly project_name?: string;
  readonly project_subdir?: string;
  readonly category?: string;
  readonly target_subpath?: string;
  readonly ai_category?: string;
  readonly security_level?: DmsSecurityLevel;
  readonly version_bump?: DmsVersionBump;
  readonly change_reason: string;
  readonly document_id?: string;
  readonly checkout_id?: string;
  readonly source_nas_path?: string;
  readonly auto_rename_to_standard?: boolean;
  readonly manager_id?: string;
  readonly controller_id?: string;
  readonly suppress_notify?: boolean;
  readonly batch_total?: number;
}

async function dmsFetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init?.body) {
    headers["Content-Type"] = "application/json";
  }
  const res = await authFetch(url, {
    ...init,
    headers: {
      ...headers,
      ...(init?.headers as Record<string, string> | undefined),
    },
  });
  if (!res.ok) {
    let detail = `请求失败 (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const fetchDmsOverview = () =>
  dmsFetchJson<DmsOverviewResponse>("/api/dms/overview");

export const fetchDmsGovernanceSettings = () =>
  dmsFetchJson<DmsGovernanceSettingsItem>("/api/dms/governance/settings");

export const updateDmsGovernanceSettingsApi = (payload: {
  readonly require_manager_for_publish: boolean;
  readonly require_manager_for_upgrade: boolean;
  readonly require_manager_for_to_ai: boolean;
  readonly allow_self_approve: boolean;
}) =>
  dmsFetchJson<DmsGovernanceSettingsItem>("/api/dms/governance/settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const fetchDmsRoleMembers = () =>
  dmsFetchJson<{
    readonly items: readonly DmsRoleMemberItem[];
    readonly total: number;
  }>("/api/dms/governance/role-members");

export const updateDmsRoleMembersApi = (payload: {
  readonly controller_user_ids: readonly string[];
  readonly manager_user_ids: readonly string[];
}) =>
  dmsFetchJson<{
    readonly items: readonly DmsRoleMemberItem[];
    readonly total: number;
  }>("/api/dms/governance/role-members", {
    method: "PUT",
    body: JSON.stringify(payload),
  });

export const testDmsDingtalkNotifyApi = () =>
  dmsFetchJson<{
    readonly diagnostics: {
      readonly dingtalk_sync_mode: string;
      readonly agent_id_configured: boolean;
      readonly oauth_configured: boolean;
      readonly platform_public_url: string;
      readonly my_dingtalk_userid: string | null;
    };
    readonly receipt: Readonly<Record<string, unknown>>;
  }>("/api/dms/governance/test-notify", {
    method: "POST",
  });

export const fetchDmsHomeFiles = (subpath?: string | null) => {
  const sp = new URLSearchParams();
  // subpath 为 null/undefined 时不传参（由后端自动定位默认同步目录 Backup[/<电脑名>]）；
  // subpath 为 "" 时显式传 subpath= 回到 /home 根目录
  if (subpath !== undefined && subpath !== null) {
    sp.set("subpath", subpath);
  }
  const qs = sp.toString();
  return dmsFetchJson<DmsHomeBrowseResponse>(
    `/api/dms/home-files${qs ? `?${qs}` : ""}`,
  );
};

export const fetchDmsZoneFolders = (rootZone: DmsRootZone, subpath?: string) => {
  const sp = new URLSearchParams();
  sp.set("root_zone", rootZone);
  if (subpath) sp.set("subpath", subpath);
  return dmsFetchJson<DmsZoneBrowseResponse>(
    `/api/dms/zone-folders?${sp.toString()}`,
  );
};

export const fetchDmsZoneCategories = (
  rootZone: DmsRootZone,
  refresh = false,
) => {
  const sp = new URLSearchParams();
  sp.set("root_zone", rootZone);
  if (refresh) sp.set("refresh", "true");
  return dmsFetchJson<DmsZoneCategoriesResponse>(
    `/api/dms/zone-categories?${sp.toString()}`,
  );
};

export const fetchDmsCodingRules = () =>
  dmsFetchJson<readonly DmsCodingRuleItem[]>("/api/dms/coding-rules");

export const fetchDmsDirectoryRoutes = () =>
  dmsFetchJson<{
    readonly items: readonly DmsDirectoryApprovalRouteItem[];
    readonly total: number;
  }>("/api/dms/governance/directory-routes");

export const updateDmsDirectoryRoutesApi = (
  items: readonly DmsDirectoryApprovalRouteItem[],
) =>
  dmsFetchJson<{
    readonly items: readonly DmsDirectoryApprovalRouteItem[];
    readonly total: number;
  }>("/api/dms/governance/directory-routes", {
    method: "PUT",
    body: JSON.stringify({ items }),
  });

export const updateDmsCodingRulesApi = (
  rules: readonly DmsCodingRuleUpdateItem[],
) =>
  dmsFetchJson<readonly DmsCodingRuleItem[]>("/api/dms/governance/coding-rules", {
    method: "PUT",
    body: JSON.stringify({ rules }),
  });

export const resetDmsCodingRulesApi = () =>
  dmsFetchJson<readonly DmsCodingRuleItem[]>(
    "/api/dms/governance/coding-rules/reset-defaults",
    { method: "POST" },
  );

export const generateDmsDocCodesApi = (payload: {
  readonly root_zone: DmsRootZone;
  readonly dept_name?: string;
  readonly project_code?: string;
  readonly project_subdir?: string;
  readonly category?: string;
  readonly ai_category?: string;
  readonly custom_type_code?: string;
  readonly custom_prefix?: string;
  readonly count?: number;
  readonly exclude_codes?: readonly string[];
}) =>
  dmsFetchJson<DmsGenerateCodeResponse>("/api/dms/generate-doc-code", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const createDmsCodedCopyApi = (payload: {
  readonly source_nas_path: string;
  readonly doc_code: string;
  readonly title: string;
  readonly version?: string;
}) =>
  dmsFetchJson<DmsCreateCodedCopyResponse>(
    "/api/dms/home-files/create-coded-copy",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );

export const recodeDmsDocumentCopyApi = (
  docId: string,
  payload: DmsRecodeCopyPayload,
) =>
  dmsFetchJson<DmsChangeRequestItem>(
    `/api/dms/documents/${encodeURIComponent(docId)}/recode-copy`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );

export const inspectDmsEncryptionApi = (nasPaths: readonly string[]) =>
  dmsFetchJson<DmsEncryptionInspectResponse>("/api/dms/inspect-encryption", {
    method: "POST",
    body: JSON.stringify({ nas_paths: nasPaths }),
  });

export const validateDmsTransferApi = (payload: {
  readonly action_type: DmsActionType;
  readonly title: string;
  readonly doc_code?: string;
  readonly root_zone: DmsRootZone;
  readonly dept_name?: string;
  readonly business_line?: string;
  readonly project_code?: string;
  readonly project_name?: string;
  readonly project_subdir?: string;
  readonly category?: string;
  readonly target_subpath?: string;
  readonly ai_category?: string;
  readonly current_version?: string;
  readonly version_bump?: DmsVersionBump;
  readonly source_nas_path?: string;
  readonly original_file_name?: string;
}) =>
  dmsFetchJson<DmsTransferValidateResponse>("/api/dms/validate-transfer", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const checkoutDmsDraftApi = (
  docId: string,
  versionBump: "minor" | "major",
) =>
  dmsFetchJson<DmsDraftCheckoutItem>(
    `/api/dms/documents/${encodeURIComponent(docId)}/checkout-draft`,
    {
      method: "POST",
      body: JSON.stringify({ version_bump: versionBump }),
    },
  );

export const fetchDmsCheckouts = (includeAll = false) =>
  dmsFetchJson<{
    readonly items: readonly DmsDraftCheckoutItem[];
    readonly total: number;
  }>(`/api/dms/checkouts${includeAll ? "?include_all=true" : ""}`);

export const cancelDmsCheckoutApi = (checkoutId: string) =>
  dmsFetchJson<{ readonly ok: boolean; readonly message: string }>(
    `/api/dms/checkouts/${encodeURIComponent(checkoutId)}/cancel`,
    { method: "POST" },
  );

export type DmsDocSortBy =
  | "updated_desc"
  | "effective_desc"
  | "updated_asc"
  | "doc_code_asc";

export const fetchDmsDocuments = (params?: {
  readonly q?: string;
  readonly root_zone?: string;
  readonly status?: string;
  readonly project_code?: string;
  readonly project_subdir?: string;
  readonly dept_name?: string;
  readonly sort_by?: DmsDocSortBy;
  readonly page?: number;
  readonly page_size?: number;
}) => {
  const sp = new URLSearchParams();
  if (params?.q) sp.set("q", params.q);
  if (params?.root_zone) sp.set("root_zone", params.root_zone);
  if (params?.status) sp.set("status", params.status);
  if (params?.project_code) sp.set("project_code", params.project_code);
  if (params?.project_subdir) sp.set("project_subdir", params.project_subdir);
  if (params?.dept_name) sp.set("dept_name", params.dept_name);
  if (params?.sort_by) sp.set("sort_by", params.sort_by);
  if (params?.page) sp.set("page", String(params.page));
  if (params?.page_size) sp.set("page_size", String(params.page_size));
  const qs = sp.toString();
  return dmsFetchJson<{
    readonly items: readonly DmsDocumentItem[];
    readonly total: number;
    readonly page: number;
    readonly page_size: number;
  }>(`/api/dms/documents${qs ? `?${qs}` : ""}`);
};

export const fetchDmsDocumentDetail = (docId: string) =>
  dmsFetchJson<DmsDocumentDetailResponse>(
    `/api/dms/documents/${encodeURIComponent(docId)}`,
  );

export const fetchDmsProjects = () =>
  dmsFetchJson<{
    readonly items: readonly DmsProjectSummaryItem[];
    readonly total: number;
  }>("/api/dms/projects");

export const fetchDmsProjectCompleteness = (projectCode: string) =>
  dmsFetchJson<DmsProjectCompletenessResponse>(
    `/api/dms/projects/${encodeURIComponent(projectCode)}/completeness`,
  );

export const fetchDmsCompletenessRules = (activeOnly = false) =>
  dmsFetchJson<{
    readonly items: readonly DmsCompletenessRuleItem[];
    readonly total: number;
  }>(`/api/dms/governance/completeness-rules${activeOnly ? "?active_only=true" : ""}`);

export const updateDmsCompletenessRulesApi = (
  items: readonly DmsCompletenessRuleItem[],
) =>
  dmsFetchJson<{
    readonly items: readonly DmsCompletenessRuleItem[];
    readonly total: number;
  }>("/api/dms/governance/completeness-rules", {
    method: "PUT",
    body: JSON.stringify({ items }),
  });

export const resetDmsCompletenessRulesApi = () =>
  dmsFetchJson<{
    readonly items: readonly DmsCompletenessRuleItem[];
    readonly total: number;
  }>("/api/dms/governance/completeness-rules/reset-defaults", {
    method: "POST",
  });

export const triggerDmsPdfRenderApi = (docId: string) =>
  dmsFetchJson<DmsPdfRenderTriggerResponse>(
    `/api/dms/documents/${encodeURIComponent(docId)}/request-pdf-render`,
    { method: "POST" },
  );

export const fetchDmsRequests = (params?: {
  readonly status?: string;
  readonly mine_only?: boolean;
  readonly assigned_to_me?: boolean;
  readonly q?: string;
  readonly page?: number;
  readonly page_size?: number;
}) => {
  const sp = new URLSearchParams();
  if (params?.status && params.status !== "all") sp.set("status", params.status);
  if (params?.mine_only) sp.set("mine_only", "true");
  if (params?.assigned_to_me) sp.set("assigned_to_me", "true");
  if (params?.q) sp.set("q", params.q);
  if (params?.page) sp.set("page", String(params.page));
  if (params?.page_size) sp.set("page_size", String(params.page_size));
  const qs = sp.toString();
  return dmsFetchJson<{
    readonly items: readonly DmsChangeRequestItem[];
    readonly total: number;
    readonly page: number;
    readonly page_size: number;
  }>(`/api/dms/requests${qs ? `?${qs}` : ""}`);
};

export const submitDmsTransferRequestApi = (
  payload: DmsTransferRequestCreatePayload,
) =>
  dmsFetchJson<DmsChangeRequestItem>("/api/dms/requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const managerDecideDmsRequestApi = (
  reqId: string,
  payload: { readonly decision: "approve" | "reject"; readonly comment?: string },
) =>
  dmsFetchJson<{
    readonly request: DmsChangeRequestItem;
    readonly document_id: string | null;
    readonly message: string;
  }>(`/api/dms/requests/${encodeURIComponent(reqId)}/manager-decide`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const controllerDecideDmsRequestApi = (
  reqId: string,
  payload: {
    readonly decision: "approve" | "reject";
    readonly comment?: string;
    readonly naming_ok: boolean;
    readonly version_ok: boolean;
    readonly security_ok: boolean;
  },
) =>
  dmsFetchJson<{
    readonly request: DmsChangeRequestItem;
    readonly document_id: string | null;
    readonly message: string;
  }>(`/api/dms/requests/${encodeURIComponent(reqId)}/controller-decide`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const reassignDmsRequestApi = (
  reqId: string,
  payload: {
    readonly target_role: "controller" | "manager";
    readonly target_user_id: string;
    readonly reason: string;
  },
) =>
  dmsFetchJson<{
    readonly request: DmsChangeRequestItem;
    readonly document_id: string | null;
    readonly message: string;
  }>(`/api/dms/requests/${encodeURIComponent(reqId)}/reassign`, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const withdrawDmsRequestApi = (reqId: string) =>
  dmsFetchJson<{
    readonly request: DmsChangeRequestItem;
    readonly document_id: string | null;
    readonly message: string;
  }>(`/api/dms/requests/${encodeURIComponent(reqId)}/withdraw`, {
    method: "POST",
  });

export const remindDmsRequestApi = (reqId: string) =>
  dmsFetchJson<{
    readonly req_id: string;
    readonly req_no: string;
    readonly recipient_name: string;
    readonly waiting_hours: number;
    readonly reminder_count: number;
    readonly receipt: Readonly<Record<string, unknown>>;
    readonly message: string;
  }>(`/api/dms/requests/${encodeURIComponent(reqId)}/remind`, {
    method: "POST",
  });

export const runDmsOverdueRemindersApi = () =>
  dmsFetchJson<{
    readonly threshold_hours: number;
    readonly scanned_pending: number;
    readonly overdue_found: number;
    readonly reminded_count: number;
    readonly skipped_recent: number;
    readonly details: readonly Readonly<Record<string, unknown>>[];
  }>("/api/dms/governance/run-overdue-reminders", {
    method: "POST",
  });

export const createDmsShareLinkApi = (
  docId: string,
  payload: {
    readonly recipient_org: string;
    readonly expires_days: number;
    readonly password?: string;
    readonly remark?: string;
  },
) =>
  dmsFetchJson<DmsShareLinkItem>(
    `/api/dms/documents/${encodeURIComponent(docId)}/share-links`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );

export const revokeDmsShareLinkApi = (linkId: string) =>
  dmsFetchJson<{ readonly ok: boolean; readonly message: string }>(
    `/api/dms/share-links/${encodeURIComponent(linkId)}/revoke`,
    { method: "POST" },
  );
