import { authFetch } from "../lib/auth-http";

export interface AuthUserInfo {
  readonly sub: string;
  readonly name: string;
  readonly email: string | null;
  readonly owner: string | null;
  readonly roles: readonly string[];
  readonly is_admin: boolean;
  readonly auth_mode: "dev_bypass" | "oidc";
}

export interface AuthConfigResponse {
  readonly auth_enabled: boolean;
  readonly dev_bypass: boolean;
  readonly node_env: string;
  readonly oidc_issuer: string;
  readonly oidc_client_id: string;
  readonly authorize_url: string | null;
}

export interface AuthExchangeRequest {
  readonly code: string;
  readonly redirect_uri: string;
}

export interface AuthExchangeResponse {
  readonly access_token: string;
  readonly token_type: string;
  readonly expires_in: number | null;
  readonly user: AuthUserInfo;
}

export interface AuthLogoutResponse {
  readonly logged_out: boolean;
  readonly message: string;
  readonly logout_url: string | null;
}

async function readErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: string };
    if (body?.detail) return body.detail;
  } catch {
    // ignore non-JSON
  }
  return `${fallback} (${res.status})`;
}

export async function fetchAuthConfig(): Promise<AuthConfigResponse> {
  const res = await fetch("/api/auth/config", {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取认证配置失败"));
  }
  return (await res.json()) as AuthConfigResponse;
}

export async function exchangeOidcCode(
  payload: AuthExchangeRequest,
): Promise<AuthExchangeResponse> {
  const res = await fetch("/api/auth/exchange", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "OIDC 授权码换取令牌失败"));
  }
  return (await res.json()) as AuthExchangeResponse;
}

export async function fetchAuthMe(): Promise<AuthUserInfo> {
  const res = await authFetch("/api/auth/me", {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "获取当前用户信息失败"));
  }
  const body = (await res.json()) as { data: AuthUserInfo };
  return body.data;
}

export async function logoutAuthSession(): Promise<AuthLogoutResponse> {
  const res = await authFetch("/api/auth/logout", {
    method: "POST",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(await readErrorDetail(res, "退出登录请求失败"));
  }
  return (await res.json()) as AuthLogoutResponse;
}
