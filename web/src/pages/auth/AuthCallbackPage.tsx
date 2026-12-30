import { AlertCircle, CheckCircle2, KeyRound, Loader2, QrCode } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { exchangeDingTalkCallback } from "../../api/auth";
import {
  AUTH_RETURN_TO_STORAGE_KEY,
  DINGTALK_STATE_STORAGE_KEY,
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
  const { completeLogin } = useAuth();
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
      setErrorMessage(`钉钉扫码授权被取消或失败：${desc}`);
      return;
    }

    // 兼容钉钉新版 OAuth2 回调参数 authCode 以及标准 OAuth2 参数 code
    const authCode =
      searchParams.get("authCode") || searchParams.get("code") || "";
    const state = searchParams.get("state") || "";

    if (!authCode) {
      setStatus("error");
      setErrorMessage("回调地址缺少钉钉授权码 (authCode)，请返回登录页重新扫码。");
      return;
    }

    if (!state) {
      setStatus("error");
      setErrorMessage("回调地址缺少防 CSRF 校验参数 (state)，请重新发起扫码登录。");
      return;
    }

    let expectedState: string | null = null;
    let returnTo = "/";
    try {
      expectedState = window.sessionStorage.getItem(DINGTALK_STATE_STORAGE_KEY);
      const savedReturn = window.sessionStorage.getItem(
        AUTH_RETURN_TO_STORAGE_KEY,
      );
      if (
        savedReturn &&
        savedReturn.startsWith("/") &&
        !savedReturn.startsWith("//") &&
        !savedReturn.startsWith("/login") &&
        !savedReturn.startsWith("/auth/callback")
      ) {
        returnTo = savedReturn;
      }
      window.sessionStorage.removeItem(DINGTALK_STATE_STORAGE_KEY);
      window.sessionStorage.removeItem(AUTH_RETURN_TO_STORAGE_KEY);
    } catch {
      // ignore sessionStorage errors
    }

    if (expectedState && state !== expectedState) {
      setStatus("error");
      setErrorMessage("安全校验未通过（state 会话不匹配），请返回登录页重新扫码。");
      return;
    }

    void (async () => {
      try {
        const res = await exchangeDingTalkCallback({
          authCode,
          state,
        });
        completeLogin(res.user);
        setStatus("success");
        if (returnTo.startsWith("/api/oidc/") || returnTo.startsWith("/oidc/")) {
          window.location.assign(returnTo);
        } else {
          navigate(returnTo, { replace: true });
        }
      } catch (err) {
        setStatus("error");
        setErrorMessage(
          err instanceof Error ? err.message : "钉钉身份核验失败，请重试。",
        );
      }
    })();
  }, [searchParams, completeLogin, navigate]);

  return (
    <div className="flex min-h-svh items-center justify-center bg-[#f4f6f9] p-6 dark:bg-background">
      <Card className="w-full max-w-md border-slate-200/90 shadow-md dark:border-border">
        <CardHeader>
          <CardTitle className="text-lg">钉钉统一身份认证回调</CardTitle>
          <CardDescription>
            正在核验您的企业钉钉在职档案并签发安全会话 Cookie
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {status === "loading" && (
            <div className="flex items-center gap-2.5 py-4 text-sm text-muted-foreground">
              <Loader2 className="size-5 animate-spin text-primary" />
              <span>正在通过钉钉授权码核验在职员工身份...</span>
            </div>
          )}

          {status === "success" && (
            <div className="flex items-center gap-2.5 py-4 text-sm text-emerald-600">
              <CheckCircle2 className="size-5" />
              <span>身份核验通过，正在进入平台工作台...</span>
            </div>
          )}

          {status === "error" && (
            <>
              <Alert variant="destructive">
                <AlertCircle className="size-4" />
                <AlertTitle>钉钉登录未能完成</AlertTitle>
                <AlertDescription className="text-xs leading-relaxed">
                  {errorMessage}
                </AlertDescription>
              </Alert>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Button render={<Link to="/login" />} className="flex-1">
                  <QrCode className="size-4" />
                  重新钉钉扫码
                </Button>
                <Button
                  variant="outline"
                  render={<Link to="/login?mode=local" />}
                  className="flex-1"
                >
                  <KeyRound className="size-4" />
                  本地管理员入口
                </Button>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
