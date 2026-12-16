import { AlertCircle, CheckCircle2, Loader2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { exchangeOidcCode } from "../../api/auth";
import {
  OIDC_RETURN_TO_STORAGE_KEY,
  OIDC_STATE_STORAGE_KEY,
  useAuth,
} from "../../contexts/AuthContext";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "#components/ui/card";

export default function AuthCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { completeOidcLogin } = useAuth();
  const exchangedRef = useRef(false);

  const [status, setStatus] = useState<"loading" | "success" | "error">(
    "loading",
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    if (exchangedRef.current) return;
    exchangedRef.current = true;

    const oauthError = searchParams.get("error");
    if (oauthError) {
      const desc = searchParams.get("error_description") || oauthError;
      setStatus("error");
      setErrorMessage(`Casdoor 授权被拒绝或失败：${desc}`);
      return;
    }

    const code = searchParams.get("code");
    const state = searchParams.get("state");
    if (!code) {
      setStatus("error");
      setErrorMessage("回调 URL 缺少授权码 (code)，请重新发起登录。");
      return;
    }

    let expectedState: string | null = null;
    let returnTo = "/";
    try {
      expectedState = window.sessionStorage.getItem(OIDC_STATE_STORAGE_KEY);
      const savedReturn = window.sessionStorage.getItem(
        OIDC_RETURN_TO_STORAGE_KEY,
      );
      if (savedReturn && savedReturn.startsWith("/")) {
        returnTo = savedReturn;
      }
      window.sessionStorage.removeItem(OIDC_STATE_STORAGE_KEY);
      window.sessionStorage.removeItem(OIDC_RETURN_TO_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }

    if (expectedState && state !== expectedState) {
      setStatus("error");
      setErrorMessage("安全校验失败（OIDC state 不匹配），请重新登录。");
      return;
    }

    const redirectUri = `${window.location.origin}/auth/callback`;
    void (async () => {
      try {
        const res = await exchangeOidcCode({
          code,
          redirect_uri: redirectUri,
        });
        completeOidcLogin(res.access_token, res.user);
        setStatus("success");
        navigate(returnTo, { replace: true });
      } catch (err) {
        setStatus("error");
        setErrorMessage(
          err instanceof Error ? err.message : "换取访问令牌失败，请重试。",
        );
      }
    })();
  }, [searchParams, completeOidcLogin, navigate]);

  return (
    <div className="flex min-h-svh items-center justify-center bg-muted/30 p-6">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="text-lg">统一身份认证回调</CardTitle>
          <CardDescription>
            正在通过 Casdoor OIDC 校验您的登录凭证
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {status === "loading" && (
            <div className="flex items-center gap-2.5 py-4 text-sm text-muted-foreground">
              <Loader2 className="size-5 animate-spin text-primary" />
              <span>正在换取并验签访问令牌...</span>
            </div>
          )}

          {status === "success" && (
            <div className="flex items-center gap-2.5 py-4 text-sm text-emerald-600">
              <CheckCircle2 className="size-5" />
              <span>认证成功，正在进入平台...</span>
            </div>
          )}

          {status === "error" && (
            <>
              <Alert variant="destructive">
                <AlertCircle className="size-4" />
                <AlertTitle>登录未能完成</AlertTitle>
                <AlertDescription>{errorMessage}</AlertDescription>
              </Alert>
              <Button render={<Link to="/login" />} className="w-full">
                返回登录页重试
              </Button>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
