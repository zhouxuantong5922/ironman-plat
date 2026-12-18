export const LEGACY_TOKEN_STORAGE_KEY = "ironman_access_token";
export const AUTH_UNAUTHORIZED_EVENT = "ironman:auth:unauthorized";

/**
 * 清理历史遗留的 localStorage 明文 Token（正式会话现已全面收口至后端签发的 HttpOnly Cookie）。
 */
export function clearLegacyStoredToken(): void {
  try {
    window.localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors in private / restricted mode
  }
}

export function notifyUnauthorized(): void {
  clearLegacyStoredToken();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(AUTH_UNAUTHORIZED_EVENT));
  }
}

export interface AuthFetchInit extends RequestInit {
  /** 设为 true 时（如应用启动静默探测 /api/auth/me），遇到 401 不广播全局登出事件。 */
  readonly suppressUnauthorizedEvent?: boolean;
}

/**
 * 统一认证 fetch 封装：
 * - 默认设置 `credentials: "include"`，由浏览器自动携带与接收后端 `HttpOnly; SameSite=Lax` JWT Cookie；
 * - 遇到 HTTP 401 时派发全局未认证事件，驱动前端会话失效收敛并跳转 `/login`。
 */
export async function authFetch(
  input: RequestInfo | URL,
  init?: AuthFetchInit,
): Promise<Response> {
  const { suppressUnauthorizedEvent = false, ...requestInit } = init ?? {};
  const response = await fetch(input, {
    ...requestInit,
    credentials: requestInit.credentials ?? "include",
  });

  if (response.status === 401 && !suppressUnauthorizedEvent) {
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
 * 支持 HttpOnly Cookie 鉴权的流式文件下载。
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
