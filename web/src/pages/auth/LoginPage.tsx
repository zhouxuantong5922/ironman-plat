import { AlertCircle, Cpu, KeyRound, Loader2, RefreshCw } from "lucide-react";
import { Navigate, useLocation } from "react-router";
import {
  OIDC_RETURN_TO_STORAGE_KEY,
  OIDC_STATE_STORAGE_KEY,
  useAuth,
} from "../../contexts/AuthContext";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "#components/ui/card";

function generateOidcState(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `st-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function LoginPage() {
  const { config, user, isLoading, error, refreshSession } = useAuth();
  const location = useLocation();

  const stateFrom = (location.state as { from?: string } | null)?.from;
  const returnTo =
    stateFrom && stateFrom.startsWith("/") && !stateFrom.startsWith("/login")
      ? stateFrom
      : "/";

  if (isLoading) {
    return (
      <div className="flex min-h-svh items-center justify-center bg-background">
        <Loader2 className="size-6 animate-spin text-primary" />
      </div>
    );
  }

  if (user) {
    return <Navigate to={returnTo} replace />;
  }

  const oidcConfigured = Boolean(
    config?.oidc_issuer && config?.oidc_client_id && config?.authorize_url,
  );

  const handleCasdoorLogin = () => {
    if (!config?.oidc_issuer || !config?.oidc_client_id) return;
    const state = generateOidcState();
    try {
      window.sessionStorage.setItem(OIDC_STATE_STORAGE_KEY, state);
      window.sessionStorage.setItem(OIDC_RETURN_TO_STORAGE_KEY, returnTo);
    } catch {
      // ignore storage restriction
    }

    const redirectUri = `${window.location.origin}/auth/callback`;
    const params = new URLSearchParams({
      client_id: config.oidc_client_id,
      response_type: "code",
      redirect_uri: redirectUri,
      scope: "openid profile email",
      state,
    });
    const base = config.oidc_issuer.replace(/\/+$/, "");
    window.location.assign(`${base}/login/oauth/authorize?${params.toString()}`);
  };

  return (
    <div className="flex min-h-svh items-center justify-center bg-muted/30 p-6">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-3 flex size-12 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm">
            <Cpu className="size-6" />
          </div>
          <CardTitle className="text-xl">企业统一数智平台</CardTitle>
          <CardDescription>
            Ironman Enterprise Platform · Casdoor / 钉钉统一身份认证
          </CardDescription>
        </CardHeader>

        <CardContent className="flex flex-col gap-4">
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>认证服务连接异常</AlertTitle>
              <AlertDescription className="flex items-center justify-between gap-2">
                <span>{error}</span>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => void refreshSession()}
                >
                  <RefreshCw className="size-3" />
                  重试
                </Button>
              </AlertDescription>
            </Alert>
          )}

          {!oidcConfigured && !error && (
            <Alert>
              <AlertCircle className="size-4" />
              <AlertTitle>尚未配置 Casdoor OIDC 参数</AlertTitle>
              <AlertDescription className="text-xs leading-relaxed">
                当前环境已关闭免登（<code>node_env={config?.node_env ?? "unknown"}</code>
                ），但服务端尚未配置 <code>OIDC_ISSUER</code> 与{" "}
                <code>OIDC_CLIENT_ID</code>。请在后端 <code>.env</code> 中补充
                Casdoor 配置并重启 API，或在本地开发环境中开启{" "}
                <code>AUTH_DEV_BYPASS=true</code>。
              </AlertDescription>
            </Alert>
          )}

          <Button
            size="lg"
            className="w-full"
            disabled={!oidcConfigured}
            onClick={handleCasdoorLogin}
          >
            <KeyRound className="size-4" />
            使用 Casdoor / 钉钉统一登录
          </Button>
        </CardContent>

        <CardFooter className="justify-between text-xs text-muted-foreground">
          <span>统一认证入口 (/api/auth)</span>
          <Badge variant="outline" data-size="sm">
            {config?.node_env ?? "loading"}
          </Badge>
        </CardFooter>
      </Card>
    </div>
  );
}
