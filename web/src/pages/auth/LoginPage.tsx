import {
  AlertCircle,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  QrCode,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { fetchDingTalkAuthUrl, loginWithLocalAdmin } from "../../api/auth";
import {
  AUTH_RETURN_TO_STORAGE_KEY,
  DINGTALK_STATE_STORAGE_KEY,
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
import { Input } from "#components/ui/input";
import { Label } from "#components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";

type LoginTabMode = "dingtalk" | "local";

export default function LoginPage() {
  const { config, user, isLoading, error, completeLogin, refreshSession } =
    useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const stateFrom = (location.state as { from?: string } | null)?.from;
  const queryNext = searchParams.get("next");
  const rawCandidate = queryNext || stateFrom || "";
  const returnTo =
    rawCandidate &&
    rawCandidate.startsWith("/") &&
    !rawCandidate.startsWith("//") &&
    !rawCandidate.startsWith("/login") &&
    !rawCandidate.startsWith("/auth/callback")
      ? rawCandidate
      : "/";
  const isOidcReturn =
    returnTo.startsWith("/api/oidc/") || returnTo.startsWith("/oidc/");

  const requestedMode = searchParams.get("mode");
  const dingtalkReady = Boolean(config?.dingtalk_configured);

  const [tab, setTab] = useState<LoginTabMode>(() =>
    requestedMode === "local" ? "local" : "dingtalk",
  );
  const [tabInitialized, setTabInitialized] = useState(
    requestedMode === "local" || requestedMode === "dingtalk",
  );

  // 当配置加载完且 URL 未显式指定 mode 时：钉钉未配置则自动切到本地管理员直登通道
  useEffect(() => {
    if (!config || tabInitialized) return;
    setTab(config.dingtalk_configured ? "dingtalk" : "local");
    setTabInitialized(true);
  }, [config, tabInitialized]);

  const [dtRedirecting, setDtRedirecting] = useState(false);
  const [dtError, setDtError] = useState<string | null>(null);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [localSubmitting, setLocalSubmitting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (user && isOidcReturn) {
      window.location.assign(returnTo);
    }
  }, [user, isOidcReturn, returnTo]);

  if (isLoading || (user && isOidcReturn)) {
    return (
      <div className="flex min-h-svh items-center justify-center bg-background">
        <Loader2 className="size-6 animate-spin text-primary" />
      </div>
    );
  }

  if (user) {
    return <Navigate to={returnTo} replace />;
  }

  const handleDingTalkLogin = async () => {
    setDtError(null);
    setDtRedirecting(true);
    try {
      const res = await fetchDingTalkAuthUrl();
      try {
        window.sessionStorage.setItem(DINGTALK_STATE_STORAGE_KEY, res.state);
        window.sessionStorage.setItem(AUTH_RETURN_TO_STORAGE_KEY, returnTo);
      } catch {
        // ignore sessionStorage restrictions
      }
      window.location.assign(res.authorize_url);
    } catch (err) {
      setDtError(
        err instanceof Error ? err.message : "发起钉钉扫码授权失败，请重试",
      );
      setDtRedirecting(false);
    }
  };

  const handleLocalSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const cleanUser = username.trim();
    if (!cleanUser || !password) {
      setLocalError("请输入本地管理员用户名与密码");
      return;
    }

    setLocalError(null);
    setLocalSubmitting(true);
    try {
      const res = await loginWithLocalAdmin({
        username: cleanUser,
        password,
      });
      completeLogin(res.user);
      if (isOidcReturn) {
        window.location.assign(returnTo);
      } else {
        navigate(returnTo, { replace: true });
      }
    } catch (err) {
      setLocalError(
        err instanceof Error ? err.message : "本地管理员登录失败，请检查账号密码",
      );
    } finally {
      setLocalSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-svh items-center justify-center bg-[#f4f6f9] p-4 sm:p-6 dark:bg-background">
      <Card className="w-full max-w-md border-slate-200/90 shadow-md dark:border-border">
        <CardHeader className="space-y-1.5 text-center">
          <div className="mx-auto mb-2 flex size-12 items-center justify-center rounded-xl border border-slate-200 bg-white p-2 shadow-sm dark:border-border dark:bg-slate-900">
            <img src="/ironman-logo.svg" alt="铁人LOGO" className="size-full object-contain" />
          </div>
          <CardTitle className="text-xl font-bold tracking-tight">
            铁人统一数智平台
          </CardTitle>
          <CardDescription className="text-xs sm:text-sm">
            钉钉全员主身份源 · 本地管理员运维直登通道
          </CardDescription>
          {isOidcReturn && (
            <div className="pt-1">
              <Badge variant="secondary" className="text-[11px]">
                统一 OIDC 单点登录授权中 · 登录后将自动跳回原应用
              </Badge>
            </div>
          )}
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

          <Tabs
            value={tab}
            onValueChange={(val) => setTab(val as LoginTabMode)}
            className="w-full gap-4"
          >
            <TabsList className="grid h-9 w-full grid-cols-2">
              <TabsTrigger value="dingtalk" className="gap-1.5 text-xs sm:text-sm">
                <QrCode className="size-3.5" />
                钉钉扫码登录
              </TabsTrigger>
              <TabsTrigger value="local" className="gap-1.5 text-xs sm:text-sm">
                <KeyRound className="size-3.5" />
                本地管理员登录
              </TabsTrigger>
            </TabsList>

            {/* 通道一：钉钉全员扫码登录 */}
            <TabsContent value="dingtalk" className="flex flex-col gap-4">
              {dtError && (
                <Alert variant="destructive">
                  <AlertCircle className="size-4" />
                  <AlertTitle>无法发起钉钉扫码</AlertTitle>
                  <AlertDescription>{dtError}</AlertDescription>
                </Alert>
              )}

              {dingtalkReady ? (
                <div className="flex flex-col items-center gap-3 rounded-xl border border-blue-100 bg-blue-50/50 px-4 py-5 text-center dark:border-blue-900/60 dark:bg-blue-950/20">
                  <div className="flex size-12 items-center justify-center rounded-full bg-blue-600/10 text-blue-700 dark:text-blue-300">
                    <QrCode className="size-6" />
                  </div>
                  <div className="space-y-1">
                    <div className="text-sm font-semibold text-slate-900 dark:text-foreground">
                      使用企业钉钉扫码或一键授权
                    </div>
                    <p className="text-xs leading-relaxed text-slate-500 dark:text-muted-foreground">
                      仅限已同步至平台通讯录的在职员工登录；会话通过安全{" "}
                      <code>HttpOnly Cookie</code> 自动托管。
                    </p>
                  </div>
                  {config?.dingtalk_corp_id && (
                    <Badge variant="outline" data-size="sm" className="bg-white/80 dark:bg-background">
                      CorpId: {config.dingtalk_corp_id}
                    </Badge>
                  )}
                </div>
              ) : (
                <Alert>
                  <ShieldAlert className="size-4" />
                  <AlertTitle>钉钉扫码尚未就绪</AlertTitle>
                  <AlertDescription className="space-y-2 text-xs leading-relaxed">
                    <p>
                      后端暂未配置 <code>DINGTALK_CLIENT_ID</code> /{" "}
                      <code>DINGTALK_CLIENT_SECRET</code>。您可先切换到上方
                      <strong>「本地管理员登录」</strong>通道直登进入系统。
                    </p>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => setTab("local")}
                    >
                      切换到本地管理员登录
                    </Button>
                  </AlertDescription>
                </Alert>
              )}

              <Button
                size="lg"
                className="w-full bg-blue-700 text-white hover:bg-blue-800"
                disabled={!dingtalkReady || dtRedirecting}
                onClick={() => void handleDingTalkLogin()}
              >
                {dtRedirecting ? (
                  <>
                    <Loader2 className="size-4 animate-spin" />
                    正在跳转钉钉安全授权...
                  </>
                ) : (
                  <>
                    <QrCode className="size-4" />
                    前往钉钉扫码登录
                  </>
                )}
              </Button>
            </TabsContent>

            {/* 通道二：本地超级管理员账号密码直登 */}
            <TabsContent value="local">
              <form
                onSubmit={(e) => void handleLocalSubmit(e)}
                className="flex flex-col gap-3.5"
              >
                {localError && (
                  <Alert variant="destructive">
                    <AlertCircle className="size-4" />
                    <AlertTitle>登录验证未通过</AlertTitle>
                    <AlertDescription className="text-xs leading-relaxed">
                      {localError}
                    </AlertDescription>
                  </Alert>
                )}

                <div className="space-y-1.5">
                  <Label htmlFor="local-admin-username">本地管理员账号</Label>
                  <Input
                    id="local-admin-username"
                    type="text"
                    autoComplete="username"
                    placeholder="如 admin"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    disabled={localSubmitting}
                    required
                  />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="local-admin-password">管理员密码</Label>
                  <div className="relative">
                    <Input
                      id="local-admin-password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="current-password"
                      placeholder="请输入本地管理员密码"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      disabled={localSubmitting}
                      className="pr-9"
                      required
                    />
                    <button
                      type="button"
                      tabIndex={-1}
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      aria-label={showPassword ? "隐藏密码" : "显示密码"}
                    >
                      {showPassword ? (
                        <EyeOff className="size-4" />
                      ) : (
                        <Eye className="size-4" />
                      )}
                    </button>
                  </div>
                </div>

                <Button
                  type="submit"
                  size="lg"
                  className="mt-1 w-full"
                  disabled={localSubmitting}
                >
                  {localSubmitting ? (
                    <>
                      <Loader2 className="size-4 animate-spin" />
                      正在校验本地管理员凭证...
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="size-4" />
                      本地管理员直登
                    </>
                  )}
                </Button>

                <div className="rounded-lg border border-slate-200/80 bg-slate-50 px-3 py-2 text-[11px] leading-relaxed text-slate-500 dark:border-border dark:bg-muted/30 dark:text-muted-foreground">
                  仅限 <code>auth_type=&apos;local&apos;</code>{" "}
                  的运维管理员直登（连续错密 5 次锁定 15 分钟）。首次建号或重置密码请执行：
                  <code className="mt-0.5 block truncate font-mono text-[10.5px] text-slate-700 dark:text-slate-300">
                    cd api &amp;&amp; uv run python -m app.scripts.init_admin
                  </code>
                </div>
              </form>
            </TabsContent>
          </Tabs>
        </CardContent>

        <CardFooter className="justify-between border-t border-slate-100 pt-3 text-xs text-muted-foreground dark:border-border">
          <span>安全会话 · HttpOnly Cookie</span>
          <Badge variant="outline" data-size="sm">
            {config?.node_env ?? "ready"}
          </Badge>
        </CardFooter>
      </Card>
    </div>
  );
}
