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
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "../lib/auth-http";

export const OIDC_STATE_STORAGE_KEY = "ironman_oidc_state";
export const OIDC_RETURN_TO_STORAGE_KEY = "ironman_oidc_return_to";

interface AuthContextValue {
  readonly config: AuthConfigResponse | null;
  readonly user: AuthUserInfo | null;
  readonly isLoading: boolean;
  readonly error: string | null;
  readonly completeOidcLogin: (token: string, user: AuthUserInfo) => void;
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
    try {
      const cfg = await fetchAuthConfig();
      setConfig(cfg);

      if (cfg.dev_bypass) {
        const me = await fetchAuthMe();
        setUser(me);
        return;
      }

      const token = getAccessToken();
      if (!token) {
        setUser(null);
        return;
      }

      try {
        const me = await fetchAuthMe();
        setUser(me);
      } catch {
        clearAccessToken();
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

  const completeOidcLogin = useCallback(
    (token: string, nextUser: AuthUserInfo) => {
      setAccessToken(token);
      setUser(nextUser);
      setError(null);
    },
    [],
  );

  const logout = useCallback(async () => {
    try {
      await logoutAuthSession();
    } catch {
      // 即使后端登出接口异常，本地也必须清理凭证
    } finally {
      clearAccessToken();
      setUser(null);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      config,
      user,
      isLoading,
      error,
      completeOidcLogin,
      logout,
      refreshSession: bootstrap,
    }),
    [config, user, isLoading, error, completeOidcLogin, logout, bootstrap],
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
