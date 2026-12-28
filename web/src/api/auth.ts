import { authFetch } from "../lib/auth-http";

export interface AuthUserInfo {
  readonly id: string;
  readonly sub: string;
  readonly auth_type: "dingtalk" | "local";
  readonly auth_mode: "dev_bypass" | "dingtalk" | "local";
  readonly username: string | null;
  readonly name: string;
  readonly primary_dept_id?: string | null;
  readonly dept_name: string | null;
  readonly dept_path?: string | null;
  readonly title: string | null;
  readonly roles: readonly string[];
  readonly effective_role_codes?: readonly string[];
  readonly allowed_menu_ids?: readonly string[] | null;
  readonly has_custom_menu_override?: boolean;
  readonly is_admin: boolean;
  readonly must_change_password: boolean;
}

export interface AuthConfigResponse {
  readonly auth_enabled: boolean;
  readonly dev_bypass: boolean;
  readonly node_env: string;
  readonly local_login_enabled: boolean;
  readonly dingtalk_configured: boolean;
  readonly dingtalk_corp_id: string;
}

export interface LocalLoginRequest {
  readonly username: string;
  readonly password: string;
}

export interface LocalChangePasswordRequest {
  readonly oldPassword: string;
  readonly newPassword: string;
}

export interface LocalChangePasswordResponse {
  readonly changed: boolean;
  readonly message: string;
}

export interface DingTalkAuthUrlResponse {
  readonly authorize_url: string;
  readonly state: string;
  readonly redirect_uri: string;
}

export interface DingTalkCallbackRequest {
  readonly authCode: string;
  readonly state: string;
}

export interface AuthLoginResponse {
  readonly access_token: string;
  readonly token_type: string;
  readonly expires_in: number;
  readonly user: AuthUserInfo;
}

export interface AuthMeResponse {
  readonly id: string;
  readonly sub: string;
  readonly auth_type: "dingtalk" | "local";
  readonly name: string;
  readonly dept_name: string | null;
  readonly roles: readonly string[];
  readonly is_admin: boolean;
  readonly must_change_password: boolean;
  readonly data: AuthUserInfo;
}

export interface AuthLogoutResponse {
  readonly logged_out: boolean;
  readonly message: string;
}

export interface DingTalkSyncResponse {
  readonly mode: "mock" | "live";
  readonly departments_upserted: number;
  readonly users_upserted: number;
  readonly users_deactivated: number;
  readonly synced_at: string;
}

async function readErrorDetail(
  res: Response,
  fallback: string,
): Promise<string> {
  try {
    const body = (await res.json()) as {
      detail?: string | Array<{ msg?: string }>;
    };
    if (typeof body?.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
    if (Array.isArray(body?.detail) && body.detail.length > 0) {
      const msgs = body.detail
        .map((it) => it?.msg)
        .filter((m): m is string => Boolean(m));
      if (msgs.length > 0) return msgs.join("；");
    }
  } catch {
    // ignore non-JSON
  }
  return `${fallback} (${res.status})`;
}

export async function fetchAuthConfig(): Promise<AuthConfigResponse> {
  const res = await fetch("/api/auth/config", {
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取认证配置失败"));
  }
  return (await res.json()) as AuthConfigResponse;
}

export async function loginWithLocalAdmin(
  payload: LocalLoginRequest,
): Promise<AuthLoginResponse> {
  const res = await fetch("/api/auth/local/login", {
    method: "POST",
    credentials: "include",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "本地管理员登录失败"));
  }
  return (await res.json()) as AuthLoginResponse;
}

export async function changeLocalAdminPassword(
  payload: LocalChangePasswordRequest,
): Promise<LocalChangePasswordResponse> {
  const res = await authFetch("/api/auth/local/change-password", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "修改密码失败"));
  }
  return (await res.json()) as LocalChangePasswordResponse;
}

export async function fetchDingTalkAuthUrl(): Promise<DingTalkAuthUrlResponse> {
  const res = await fetch("/api/auth/dingtalk/url", {
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "生成钉钉扫码登录地址失败"));
  }
  return (await res.json()) as DingTalkAuthUrlResponse;
}

export async function exchangeDingTalkCallback(
  payload: DingTalkCallbackRequest,
): Promise<AuthLoginResponse> {
  const res = await fetch("/api/auth/dingtalk/callback", {
    method: "POST",
    credentials: "include",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "钉钉扫码登录校验失败"));
  }
  return (await res.json()) as AuthLoginResponse;
}

export async function fetchAuthMe(options?: {
  readonly silentUnauthorized?: boolean;
}): Promise<AuthUserInfo> {
  const res = await authFetch("/api/auth/me", {
    headers: { Accept: "application/json" },
    suppressUnauthorizedEvent: options?.silentUnauthorized ?? false,
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取当前用户信息失败"));
  }
  const body = (await res.json()) as AuthMeResponse;
  return body.data;
}

export async function logoutAuthSession(): Promise<AuthLogoutResponse> {
  const res = await authFetch("/api/auth/logout", {
    method: "POST",
    headers: { Accept: "application/json" },
    suppressUnauthorizedEvent: true,
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "退出登录请求失败"));
  }
  return (await res.json()) as AuthLogoutResponse;
}

export async function triggerDingTalkDirectorySync(): Promise<DingTalkSyncResponse> {
  const res = await authFetch("/api/auth/dingtalk/sync", {
    method: "POST",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "钉钉通讯录同步失败"));
  }
  return (await res.json()) as DingTalkSyncResponse;
}
