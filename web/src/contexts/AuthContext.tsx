import { Loader2 } from "lucide-react";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import {
  type AuthConfigResponse,
  type AuthUserInfo,
  fetchAuthConfig,
  fetchAuthMe,
  logoutAuthSession,
} from "../api/auth";
import {
  AUTH_UNAUTHORIZED_EVENT,
  clearLegacyStoredToken,
} from "../lib/auth-http";

export const DINGTALK_STATE_STORAGE_KEY = "ironman_dt_oauth_state";
export const AUTH_RETURN_TO_STORAGE_KEY = "ironman_auth_return_to";

interface AuthContextValue {
  readonly config: AuthConfigResponse | null;
  readonly user: AuthUserInfo | null;
  readonly isLoading: boolean;
  readonly error: string | null;
  readonly completeLogin: (user: AuthUserInfo) => void;
  readonly markPasswordChanged: () => void;
  readonly logout: () => Promise<void>;
  readonly refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { readonly children: ReactNode }) {
  const [config, setConfig] = useState<AuthConfigResponse | null>(null);
  const [user, setUser] = useState<AuthUserInfo | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const bootstrap = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    clearLegacyStoredToken();
    try {
      const cfg = await fetchAuthConfig();
      setConfig(cfg);

      // HttpOnly Cookie 无法通过 document.cookie 读取，统一通过 /api/auth/me（credentials: include）探测当前会话
      try {
        const me = await fetchAuthMe({ silentUnauthorized: true });
        setUser(me);
      } catch {
        setUser(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "认证服务初始化失败");
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
    };
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    return () => {
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    };
  }, []);

  const completeLogin = useCallback((nextUser: AuthUserInfo) => {
    clearLegacyStoredToken();
    setUser(nextUser);
    setError(null);
  }, []);

  const markPasswordChanged = useCallback(() => {
    setUser((prev) =>
      prev ? { ...prev, must_change_password: false } : prev,
    );
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutAuthSession();
    } catch {
      // 即使网络异常，前端也立即清空用户态
    } finally {
      clearLegacyStoredToken();
      setUser(null);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      config,
      user,
      isLoading,
      error,
      completeLogin,
      markPasswordChanged,
      logout,
      refreshSession: bootstrap,
    }),
    [
      config,
      user,
      isLoading,
      error,
      completeLogin,
      markPasswordChanged,
      logout,
      bootstrap,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth 必须在 AuthProvider 内部使用");
  }
  return ctx;
}

export function RequireAuth() {
  const { user, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-svh flex-col items-center justify-center gap-3 bg-background text-muted-foreground">
        <Loader2 className="size-6 animate-spin text-primary" />
        <span className="text-sm">正在校验统一身份会话...</span>
      </div>
    );
  }

  if (!user) {
    const returnTo = `${location.pathname}${location.search}${location.hash}`;
    return <Navigate to="/login" state={{ from: returnTo }} replace />;
  }

  return <Outlet />;
}
