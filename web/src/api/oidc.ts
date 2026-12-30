import { authFetch } from "../lib/auth-http";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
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
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export type UsernameClaimStrategy =
  | "nas_username"
  | "job_number"
  | "username"
  | "union_id";

export type OidcAppCategory = "nas" | "ai" | "devops" | "bi" | "general";

export interface OidcClientItem {
  readonly id: string;
  readonly client_id: string;
  readonly app_name: string;
  readonly app_category: OidcAppCategory | string;
  readonly description: string | null;
  readonly redirect_uris: readonly string[];
  readonly allowed_scopes: readonly string[];
  readonly username_claim_strategy: UsernameClaimStrategy | string;
  readonly email_domain: string;
  readonly require_pkce: boolean;
  readonly auto_consent: boolean;
  readonly is_enabled: boolean;
  readonly created_by: string | null;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface OidcClientCreatePayload {
  readonly app_name: string;
  readonly client_id?: string;
  readonly app_category?: OidcAppCategory;
  readonly description?: string;
  readonly redirect_uris: readonly string[];
  readonly allowed_scopes?: readonly string[];
  readonly username_claim_strategy?: UsernameClaimStrategy;
  readonly email_domain?: string;
  readonly require_pkce?: boolean;
  readonly auto_consent?: boolean;
  readonly is_enabled?: boolean;
}

export interface OidcClientUpdatePayload {
  readonly app_name?: string;
  readonly app_category?: OidcAppCategory;
  readonly description?: string;
  readonly redirect_uris?: readonly string[];
  readonly allowed_scopes?: readonly string[];
  readonly username_claim_strategy?: UsernameClaimStrategy;
  readonly email_domain?: string;
  readonly require_pkce?: boolean;
  readonly auto_consent?: boolean;
  readonly is_enabled?: boolean;
}

export interface OidcClientSecretResponse {
  readonly client: OidcClientItem;
  readonly client_secret: string;
  readonly discovery_url: string;
  readonly issuer: string;
  readonly message: string;
}

export interface OidcOverviewResponse {
  readonly issuer: string;
  readonly discovery_url: string;
  readonly jwks_url: string;
  readonly authorization_endpoint: string;
  readonly token_endpoint: string;
  readonly userinfo_endpoint: string;
  readonly rsa_kid: string;
  readonly total_clients: number;
  readonly enabled_clients: number;
  readonly total_logins_24h: number;
  readonly synology_mode: string;
  readonly synology_base_url: string;
  readonly synology_configured: boolean;
  readonly synology_project_root: string;
  readonly users_total: number;
  readonly users_active: number;
  readonly users_with_nas_username: number;
}

export interface OidcAuditLogItem {
  readonly id: string;
  readonly client_id: string;
  readonly app_name: string;
  readonly user_id: string | null;
  readonly username_claim: string | null;
  readonly user_name: string | null;
  readonly event_type: string;
  readonly client_ip: string | null;
  readonly detail: string | null;
  readonly created_at: string;
}

export interface NasUserMappingItem {
  readonly id: string;
  readonly name: string;
  readonly auth_type: string;
  readonly nas_username: string | null;
  readonly job_number: string | null;
  readonly dept_name: string | null;
  readonly dept_path: string | null;
  readonly title: string | null;
  readonly is_active: boolean;
  readonly nas_group_name: string | null;
}

export interface NasAccountSyncResponse {
  readonly sync_log_id: string;
  readonly sync_mode: string;
  readonly dry_run: boolean;
  readonly status: string;
  readonly users_checked: number;
  readonly users_created: number;
  readonly users_updated: number;
  readonly users_disabled: number;
  readonly groups_synced: number;
  readonly summary: string;
  readonly planned_actions: readonly Record<string, unknown>[];
}

export interface NasProjectInitDirsResponse {
  readonly sync_mode: string;
  readonly project_folder_path: string;
  readonly created_subdirs: readonly string[];
  readonly message: string;
}

export interface NasSyncLogItem {
  readonly id: string;
  readonly sync_mode: string;
  readonly trigger_type: string;
  readonly status: string;
  readonly users_checked: number;
  readonly users_created: number;
  readonly users_updated: number;
  readonly users_disabled: number;
  readonly groups_synced: number;
  readonly summary: string | null;
  readonly operator_id: string | null;
  readonly created_at: string;
}

export const fetchOidcOverview = () =>
  apiFetch<OidcOverviewResponse>("/api/oidc-admin/overview");

export const fetchOidcClients = () =>
  apiFetch<{ readonly items: readonly OidcClientItem[]; readonly total: number }>(
    "/api/oidc-admin/clients",
  );

export const createOidcClient = (payload: OidcClientCreatePayload) =>
  apiFetch<OidcClientSecretResponse>("/api/oidc-admin/clients", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const updateOidcClient = (
  recordId: string,
  payload: OidcClientUpdatePayload,
) =>
  apiFetch<OidcClientItem>(`/api/oidc-admin/clients/${encodeURIComponent(recordId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const rotateOidcClientSecret = (recordId: string) =>
  apiFetch<OidcClientSecretResponse>(
    `/api/oidc-admin/clients/${encodeURIComponent(recordId)}/rotate-secret`,
    { method: "POST" },
  );

export const deleteOidcClient = (recordId: string) =>
  apiFetch<{ readonly ok: boolean; readonly message: string }>(
    `/api/oidc-admin/clients/${encodeURIComponent(recordId)}`,
    { method: "DELETE" },
  );

export const fetchOidcAudits = (limit = 40) =>
  apiFetch<{ readonly items: readonly OidcAuditLogItem[]; readonly total: number }>(
    `/api/oidc-admin/audits?limit=${limit}`,
  );

export const fetchNasUsers = () =>
  apiFetch<{
    readonly items: readonly NasUserMappingItem[];
    readonly total: number;
    readonly missing_nas_username_count: number;
  }>("/api/oidc-admin/nas/users");

export const backfillNasUsernamesApi = () =>
  apiFetch<{
    readonly total_users: number;
    readonly updated_count: number;
    readonly samples: readonly Record<string, string>[];
    readonly message: string;
  }>("/api/oidc-admin/nas/backfill-usernames", { method: "POST" });

export const syncNasAccountsApi = (dryRun: boolean) =>
  apiFetch<NasAccountSyncResponse>("/api/oidc-admin/nas/sync-accounts", {
    method: "POST",
    body: JSON.stringify({ dry_run: dryRun }),
  });

export const initNasProjectDirsApi = (payload: {
  readonly business_line:
    | "储能_宁德项目"
    | "储能_非宁德项目"
    | "EPC工程项目"
    | "标准产品项目";
  readonly project_code: string;
  readonly project_name: string;
}) =>
  apiFetch<NasProjectInitDirsResponse>("/api/oidc-admin/nas/projects/init-dirs", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const fetchNasSyncLogs = (limit = 20) =>
  apiFetch<{ readonly items: readonly NasSyncLogItem[]; readonly total: number }>(
    `/api/oidc-admin/nas/sync-logs?limit=${limit}`,
  );
