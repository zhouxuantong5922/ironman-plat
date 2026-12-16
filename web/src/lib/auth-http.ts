export const AUTH_TOKEN_STORAGE_KEY = "ironman_access_token";
export const AUTH_UNAUTHORIZED_EVENT = "ironman:auth:unauthorized";

export function getAccessToken(): string | null {
  try {
    return window.localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string): void {
  try {
    window.localStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
  } catch {
    // ignore storage quota / private mode errors
  }
}

export function clearAccessToken(): void {
  try {
    window.localStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

export function notifyUnauthorized(): void {
  clearAccessToken();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(AUTH_UNAUTHORIZED_EVENT));
  }
}

/**
 * 统一认证 fetch 封装：
 * - 自动附带 Authorization: Bearer <token>；
 * - 遇到 HTTP 401 时清理本地无效 Token 并派发未认证事件，驱动前端跳转登录。
 */
export async function authFetch(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  const headers = new Headers(init?.headers);
  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(input, {
    ...init,
    headers,
  });

  if (response.status === 401) {
    notifyUnauthorized();
  }

  return response;
}

function extractDownloadFilename(
  disposition: string | null,
  fallbackName: string,
): string {
  if (!disposition) return fallbackName;
  const utf8Match = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      return utf8Match[1];
    }
  }
  const asciiMatch = /filename="?([^";]+)"?/i.exec(disposition);
  if (asciiMatch?.[1]) {
    return asciiMatch[1];
  }
  return fallbackName;
}

/**
 * 支持 Bearer Token 鉴权的流式文件下载（替代 window.open / <a href> 避免生产环境 401）。
 */
export async function downloadWithAuth(
  url: string,
  fallbackFilename = "export.csv",
): Promise<void> {
  const response = await authFetch(url, { method: "GET" });
  if (!response.ok) {
    let detail = `导出失败 (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody?.detail) {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }

  const blob = await response.blob();
  const filename = extractDownloadFilename(
    response.headers.get("Content-Disposition"),
    fallbackFilename,
  );
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}
