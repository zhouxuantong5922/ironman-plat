import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  FolderPlus,
  KeyRound,
  Plus,
  RefreshCw,
  RotateCw,
  Server,
  ShieldCheck,
  Trash2,
  Users,
} from "lucide-react";
import { useState } from "react";
import {
  backfillNasUsernamesApi,
  createOidcClient,
  deleteOidcClient,
  fetchNasSyncLogs,
  fetchNasUsers,
  fetchOidcAudits,
  fetchOidcClients,
  fetchOidcOverview,
  initNasProjectDirsApi,
  type OidcAppCategory,
  type OidcClientItem,
  type OidcClientSecretResponse,
  rotateOidcClientSecret,
  syncNasAccountsApi,
  updateOidcClient,
  type UsernameClaimStrategy,
} from "../../api/oidc";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Switch } from "#components/ui/switch";

const STRATEGY_LABELS: Record<string, string> = {
  nas_username: "姓名全拼 (群晖默认)",
  job_number: "员工工号",
  username: "平台用户名",
  union_id: "钉钉 UnionID",
};

const CATEGORY_LABELS: Record<string, string> = {
  nas: "群晖 NAS",
  ai: "AI / 知识库",
  devops: "研发运维",
  bi: "报表 / BI",
  general: "通用系统",
};

const EVENT_LABELS: Record<string, string> = {
  authorize_issued: "签发授权码",
  token_exchanged: "登录成功 (换取令牌)",
  userinfo_fetched: "拉取用户信息",
  denied_inactive: "拦截 (离职/停用)",
  denied_invalid: "拦截 (密钥/码无效)",
};

export function OidcAppsTab() {
  const queryClient = useQueryClient();
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    readonly tone: "success" | "error";
    readonly text: string;
  } | null>(null);
  const [freshSecret, setFreshSecret] =
    useState<OidcClientSecretResponse | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // 新建 OIDC 应用表单
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [appName, setAppName] = useState("");
  const [clientId, setClientId] = useState("");
  const [appCategory, setAppCategory] = useState<OidcAppCategory>("general");
  const [redirectUrisText, setRedirectUrisText] = useState("");
  const [strategy, setStrategy] =
    useState<UsernameClaimStrategy>("nas_username");
  const [description, setDescription] = useState("");

  // 按需创建项目 5 大标准子目录表单
  const [bizLine, setBizLine] = useState<
    "储能_宁德项目" | "储能_非宁德项目" | "EPC工程项目" | "标准产品项目"
  >("储能_宁德项目");
  const [projectCode, setProjectCode] = useState("");
  const [projectName, setProjectName] = useState("");

  const overviewQuery = useQuery({
    queryKey: ["oidc-admin", "overview"],
    queryFn: fetchOidcOverview,
  });
  const clientsQuery = useQuery({
    queryKey: ["oidc-admin", "clients"],
    queryFn: fetchOidcClients,
  });
  const auditsQuery = useQuery({
    queryKey: ["oidc-admin", "audits"],
    queryFn: () => fetchOidcAudits(30),
  });
  const nasUsersQuery = useQuery({
    queryKey: ["oidc-admin", "nas-users"],
    queryFn: fetchNasUsers,
  });
  const nasLogsQuery = useQuery({
    queryKey: ["oidc-admin", "nas-logs"],
    queryFn: () => fetchNasSyncLogs(15),
  });

  const ov = overviewQuery.data;
  const clients = clientsQuery.data?.items ?? [];
  const audits = auditsQuery.data?.items ?? [];
  const nasUsers = nasUsersQuery.data?.items ?? [];
  const nasLogs = nasLogsQuery.data?.items ?? [];

  const copyText = async (key: string, val: string) => {
    try {
      await navigator.clipboard.writeText(val);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === key ? null : prev));
      }, 1800);
    } catch {
      setFeedback({ tone: "error", text: "复制失败，请手动选中复制" });
    }
  };

  const invalidateAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["oidc-admin"] });
  };

  const openSynologyPreset = () => {
    const rawBase = (ov?.synology_base_url || "http://192.168.60.205:5000").replace(
      /\/+$/,
      "",
    );
    let host = "192.168.60.205";
    try {
      host = new URL(rawBase).hostname || host;
    } catch {
      // fallback
    }
    const candidates = Array.from(
      new Set([
        `https://${host}:5001`,
        `http://${host}:5000`,
        rawBase,
        `https://${host}:5001/webman/sso/SSOOauthCallback.cgi`,
        `http://${host}:5000/webman/sso/SSOOauthCallback.cgi`,
      ]),
    );
    setAppName("群晖 NAS (DSM 7.x)");
    setClientId("synology-nas");
    setAppCategory("nas");
    setStrategy("nas_username");
    setRedirectUrisText(candidates.join("\n"));
    setDescription("铁人消防群晖文控底座钉钉扫码单点登录（全拼账号直连）");
    setShowCreateForm(true);
    setFeedback(null);
  };

  const handleCreateClient = async () => {
    const uris = redirectUrisText
      .split(/[\n,]/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!appName.trim() || uris.length === 0) {
      setFeedback({
        tone: "error",
        text: "请填写应用名称和至少一条回调地址 (Redirect URI)",
      });
      return;
    }
    setBusyAction("create-client");
    setFeedback(null);
    try {
      const res = await createOidcClient({
        app_name: appName.trim(),
        client_id: clientId.trim() || undefined,
        app_category: appCategory,
        description: description.trim() || undefined,
        redirect_uris: uris,
        username_claim_strategy: strategy,
      });
      setFreshSecret(res);
      setShowCreateForm(false);
      setAppName("");
      setClientId("");
      setRedirectUrisText("");
      setDescription("");
      setFeedback({ tone: "success", text: res.message });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "创建 OIDC 应用失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleToggleClient = async (item: OidcClientItem) => {
    setBusyAction(`toggle:${item.id}`);
    setFeedback(null);
    try {
      await updateOidcClient(item.id, { is_enabled: !item.is_enabled });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "切换应用状态失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRotateSecret = async (item: OidcClientItem) => {
    setBusyAction(`rotate:${item.id}`);
    setFeedback(null);
    try {
      const res = await rotateOidcClientSecret(item.id);
      setFreshSecret(res);
      setFeedback({ tone: "success", text: res.message });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "轮换密钥失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDeleteClient = async (item: OidcClientItem) => {
    setBusyAction(`delete:${item.id}`);
    setFeedback(null);
    try {
      await deleteOidcClient(item.id);
      setFeedback({ tone: "success", text: `已删除 OIDC 应用「${item.app_name}」` });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "删除应用失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleBackfillNasUsernames = async () => {
    setBusyAction("backfill-nas");
    setFeedback(null);
    try {
      const res = await backfillNasUsernamesApi();
      setFeedback({ tone: "success", text: res.message });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "补齐全拼账号失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSyncNas = async (dryRun: boolean) => {
    setBusyAction(dryRun ? "sync-dry" : "sync-exec");
    setFeedback(null);
    try {
      const res = await syncNasAccountsApi(dryRun);
      setFeedback({ tone: "success", text: res.summary });
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "执行群晖账号同步失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleInitProjectDirs = async () => {
    if (!projectCode.trim() || !projectName.trim()) {
      setFeedback({ tone: "error", text: "请填写项目编号与项目简称" });
      return;
    }
    setBusyAction("init-proj");
    setFeedback(null);
    try {
      const res = await initNasProjectDirsApi({
        business_line: bizLine,
        project_code: projectCode.trim(),
        project_name: projectName.trim(),
      });
      setFeedback({ tone: "success", text: res.message });
      setProjectCode("");
      setProjectName("");
      await invalidateAll();
    } catch (err) {
      setFeedback({
        tone: "error",
        text: err instanceof Error ? err.message : "创建项目目录失败",
      });
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="space-y-4">
      {feedback && (
        <Alert variant={feedback.tone === "error" ? "destructive" : "default"}>
          {feedback.tone === "error" ? (
            <AlertCircle className="size-4" />
          ) : (
            <CheckCircle2 className="size-4 text-emerald-600" />
          )}
          <AlertTitle>
            {feedback.tone === "error" ? "操作提示" : "执行成功"}
          </AlertTitle>
          <AlertDescription className="text-xs">{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 一次性明文 Secret 弹窗提醒卡片 */}
      {freshSecret && (
        <Card className="border-amber-300 bg-amber-50/80 dark:border-amber-800 dark:bg-amber-950/30">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-sm text-amber-900 dark:text-amber-200">
              <span className="flex items-center gap-1.5">
                <KeyRound className="size-4" />
                请立即复制保存密钥（{freshSecret.client.app_name}）— 关闭后不再明文展示
              </span>
              <Button
                size="xs"
                variant="outline"
                onClick={() => setFreshSecret(null)}
              >
                我已保存
              </Button>
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-xs sm:grid-cols-2">
            {[
              { k: "cid", label: "应用程序 ID (Client ID)", v: freshSecret.client.client_id },
              { k: "csec", label: "应用程序机密 (Client Secret)", v: freshSecret.client_secret },
              { k: "disc", label: "已知 URL (Discovery URL)", v: freshSecret.discovery_url },
              { k: "claim", label: "用户名声明 (Username Claim)", v: "preferred_username" },
            ].map((row) => (
              <div
                key={row.k}
                className="flex items-center justify-between gap-2 rounded-lg border bg-background px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="text-[11px] text-muted-foreground">
                    {row.label}
                  </div>
                  <code className="block truncate font-mono text-xs font-semibold">
                    {row.v}
                  </code>
                </div>
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => void copyText(row.k, row.v)}
                >
                  {copiedKey === row.k ? (
                    <Check className="size-3.5 text-emerald-600" />
                  ) : (
                    <Copy className="size-3.5" />
                  )}
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* 1. 公共 OIDC 身份中台标准端点 + 群晖 4 步对接图文速查 */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card size="sm" className="lg:col-span-2">
          <CardHeader className="pb-2">
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="flex items-center gap-1.5">
                <ShieldCheck className="size-4 text-primary" />
                企业公共 OIDC 1.0 身份中台（钉钉主源 → 标准 OIDC 协议）
              </span>
              <div className="flex items-center gap-1.5 text-[11px] font-normal">
                <Badge variant="outline">RS256 · kid: {ov?.rsa_kid || "—"}</Badge>
                <Badge variant="secondary">
                  已启用 {ov?.enabled_clients ?? 0}/{ov?.total_clients ?? 0} 个应用
                </Badge>
                <Badge variant="outline">24h 登录 {ov?.total_logins_24h ?? 0} 次</Badge>
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <p className="text-muted-foreground">
              任何支持标准 OpenID Connect 的内网系统（群晖 DSM 7.x、WeKnora、Grafana、GitLab、Wiki 等）均可直接接入以下公共端点，统一复用钉钉扫码登录与 15 分钟离职停权。
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {[
                { k: "ov-disc", label: "自动发现地址 (Well-Known Discovery URL)", v: ov?.discovery_url || "" },
                { k: "ov-iss", label: "Issuer (签发者标识)", v: ov?.issuer || "" },
                { k: "ov-auth", label: "授权端点 (Authorization)", v: ov?.authorization_endpoint || "" },
                { k: "ov-tok", label: "令牌端点 (Token)", v: ov?.token_endpoint || "" },
              ].map((ep) => (
                <div
                  key={ep.k}
                  className="flex items-center justify-between gap-2 rounded-lg border bg-muted/20 px-2.5 py-1.5"
                >
                  <div className="min-w-0">
                    <div className="text-[10px] text-muted-foreground">
                      {ep.label}
                    </div>
                    <code className="block truncate font-mono text-[11px]">
                      {ep.v || "加载中..."}
                    </code>
                  </div>
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={!ep.v}
                    onClick={() => void copyText(ep.k, ep.v)}
                  >
                    {copiedKey === ep.k ? (
                      <Check className="size-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="size-3.5" />
                    )}
                  </Button>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card size="sm" className="border-sky-200 bg-sky-50/50 dark:border-sky-900 dark:bg-sky-950/20">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm text-sky-900 dark:text-sky-200">
              <Server className="size-4" />
              群晖 DSM 7.x 接入 4 步速查
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-xs leading-relaxed text-slate-700 dark:text-slate-300">
            <div>
              <strong>① 平台建应用</strong>：点下方「一键预设群晖 NAS」生成并复制 Client ID 与 Secret。
            </div>
            <div>
              <strong>② 打开群晖控制面板</strong>：进入 <code>域/LDAP › SSO 客户端 › OpenID Connect SSO 服务</code>，勾选启用。
            </div>
            <div>
              <strong>③ 逐项填入 DSM 设置</strong>：<strong>帐户类型选「本地」</strong>（不要选域/LDAP）；Well-known URL 填左侧地址；重定向 URI 填 <code>https://192.168.60.205:5001</code>（与下方白名单一致）；授权范围填 <code>openid profile email</code>；用户名声明填 <code>preferred_username</code>（或保持默认 <code>username</code>，后端已双兼容）。
            </div>
            <div>
              <strong>④ 账号自动匹配</strong>：点击下方「全拼账号同步」确保群晖存在同名全拼本地账号（如 <code>zhaoyinhong</code>），员工扫码秒登。
            </div>
          </CardContent>
        </Card>
      </div>

      {/* 2. 已注册 OIDC 应用列表 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
          <CardTitle className="flex items-center gap-1.5 text-sm">
            <KeyRound className="size-4 text-primary" />
            已注册 OIDC 接入应用（多系统公共复用）
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="xs" variant="outline" onClick={openSynologyPreset}>
              <Server className="size-3.5" />
              一键预设群晖 NAS
            </Button>
            <Button
              size="xs"
              onClick={() => {
                setShowCreateForm((v) => !v);
                setFeedback(null);
              }}
            >
              <Plus className="size-3.5" />
              新增 OIDC 应用
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-3 text-xs">
          {showCreateForm && (
            <div className="space-y-3 rounded-xl border bg-muted/25 p-3.5">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <label className="space-y-1">
                  <span className="text-muted-foreground">应用名称 *</span>
                  <Input
                    className="h-8 text-xs"
                    placeholder="如：群晖 NAS / WeKnora / Grafana"
                    value={appName}
                    onChange={(e) => setAppName(e.target.value)}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">
                    Client ID（留空自动生成）
                  </span>
                  <Input
                    className="h-8 font-mono text-xs"
                    placeholder="如：synology-nas"
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">应用分类</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                    value={appCategory}
                    onChange={(e) =>
                      setAppCategory(e.target.value as OidcAppCategory)
                    }
                  >
                    <option value="nas">群晖 NAS</option>
                    <option value="ai">AI / 知识库</option>
                    <option value="devops">研发运维</option>
                    <option value="bi">报表 / BI</option>
                    <option value="general">通用系统</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">
                    preferred_username 映射规则
                  </span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                    value={strategy}
                    onChange={(e) =>
                      setStrategy(e.target.value as UsernameClaimStrategy)
                    }
                  >
                    <option value="nas_username">姓名纯小写全拼（群晖推荐）</option>
                    <option value="job_number">员工工号</option>
                    <option value="username">平台用户名</option>
                    <option value="union_id">钉钉 UnionID</option>
                  </select>
                </label>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">
                    回调地址白名单 Redirect URIs *（多条逗号或换行分隔）
                  </span>
                  <Input
                    className="h-8 font-mono text-xs"
                    placeholder="http://192.168.60.205:5000/webman/sso/SSOOauthCallback.cgi"
                    value={redirectUrisText}
                    onChange={(e) => setRedirectUrisText(e.target.value)}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">用途备注</span>
                  <Input
                    className="h-8 text-xs"
                    placeholder="可选：标注接入环境与负责人"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </label>
              </div>
              <div className="flex justify-end gap-2">
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => setShowCreateForm(false)}
                >
                  取消
                </Button>
                <Button
                  size="xs"
                  disabled={busyAction === "create-client"}
                  onClick={() => void handleCreateClient()}
                >
                  生成应用与密钥
                </Button>
              </div>
            </div>
          )}

          {clients.length === 0 ? (
            <div className="rounded-xl border border-dashed py-8 text-center text-muted-foreground">
              暂无已注册的 OIDC 应用。点击右上角「一键预设群晖 NAS」即可 10 秒完成首个应用接入。
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b bg-muted/40 text-[11px] text-muted-foreground">
                    <th className="px-3 py-2">应用名称 / Client ID</th>
                    <th className="px-3 py-2">分类与账号映射</th>
                    <th className="px-3 py-2">回调地址 (Redirect URIs)</th>
                    <th className="px-3 py-2 text-center">启用</th>
                    <th className="px-3 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {clients.map((c) => (
                    <tr key={c.id} className="hover:bg-muted/20">
                      <td className="px-3 py-2">
                        <div className="font-medium text-foreground">
                          {c.app_name}
                        </div>
                        <code className="text-[11px] text-muted-foreground">
                          {c.client_id}
                        </code>
                      </td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap gap-1">
                          <Badge variant="outline">
                            {CATEGORY_LABELS[c.app_category] ?? c.app_category}
                          </Badge>
                          <Badge variant="secondary">
                            {STRATEGY_LABELS[c.username_claim_strategy] ??
                              c.username_claim_strategy}
                          </Badge>
                        </div>
                      </td>
                      <td className="max-w-xs px-3 py-2">
                        {c.redirect_uris.map((u) => (
                          <code
                            key={u}
                            className="block truncate font-mono text-[11px] text-muted-foreground"
                            title={u}
                          >
                            {u}
                          </code>
                        ))}
                      </td>
                      <td className="px-3 py-2 text-center">
                        <Switch
                          checked={c.is_enabled}
                          disabled={busyAction === `toggle:${c.id}`}
                          onCheckedChange={() => void handleToggleClient(c)}
                        />
                      </td>
                      <td className="px-3 py-2 text-right">
                        <div className="inline-flex items-center gap-1">
                          <Button
                            size="xs"
                            variant="outline"
                            disabled={busyAction === `rotate:${c.id}`}
                            onClick={() => void handleRotateSecret(c)}
                            title="轮换并重新展示明文密钥"
                          >
                            <RotateCw className="size-3" />
                            轮换密钥
                          </Button>
                          <Button
                            size="xs"
                            variant="ghost"
                            disabled={busyAction === `delete:${c.id}`}
                            onClick={() => void handleDeleteClient(c)}
                            title="删除应用"
                          >
                            <Trash2 className="size-3.5 text-rose-600" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 3. 群晖全拼账号同步 & 按需创建项目 5 大标准子目录 */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card size="sm">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm">
              <Users className="size-4 text-primary" />
              钉钉 → 群晖全拼账号与部门组同步
            </CardTitle>
            <Badge
              variant={ov?.synology_mode === "live" ? "default" : "outline"}
            >
              SYNOLOGY_MODE={ov?.synology_mode || "mock"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/20 px-3 py-2">
              <div>
                <div>
                  全拼账号就绪：
                  <strong>
                    {ov?.users_with_nas_username ?? 0}/{ov?.users_total ?? 0}
                  </strong>
                  （在职 {ov?.users_active ?? 0} 人）
                </div>
                <div className="text-[11px] text-muted-foreground">
                  群晖地址：{ov?.synology_base_url || "未配置"} · 离职仅停用移组，严禁删账号与 home 数据
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Button
                  size="xs"
                  variant="outline"
                  disabled={busyAction !== null}
                  onClick={() => void handleBackfillNasUsernames()}
                >
                  补齐全拼账号
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={busyAction !== null}
                  onClick={() => void handleSyncNas(true)}
                >
                  <RefreshCw className="size-3" />
                  预演同步
                </Button>
                <Button
                  size="xs"
                  disabled={busyAction !== null}
                  onClick={() => void handleSyncNas(false)}
                >
                  执行同步
                </Button>
              </div>
            </div>

            <div className="max-h-56 overflow-y-auto rounded-lg border">
              <table className="w-full border-collapse text-left text-[11px]">
                <thead>
                  <tr className="border-b bg-muted/40 text-muted-foreground">
                    <th className="px-2.5 py-1.5">姓名</th>
                    <th className="px-2.5 py-1.5">群晖全拼账号</th>
                    <th className="px-2.5 py-1.5">映射部门组</th>
                    <th className="px-2.5 py-1.5">状态</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {nasUsers.slice(0, 30).map((u) => (
                    <tr key={u.id}>
                      <td className="px-2.5 py-1.5 font-medium">{u.name}</td>
                      <td className="px-2.5 py-1.5 font-mono">
                        {u.nas_username || (
                          <span className="text-amber-600">待补齐</span>
                        )}
                      </td>
                      <td className="px-2.5 py-1.5 text-muted-foreground">
                        {u.nas_group_name || "—"}
                      </td>
                      <td className="px-2.5 py-1.5">
                        <Badge
                          variant={u.is_active ? "secondary" : "outline"}
                          className="text-[10px]"
                        >
                          {u.is_active ? "在职启用" : "已停用"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm">
              <FolderPlus className="size-4 text-primary" />
              按需为新项目创建标准 5 大子目录
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <p className="text-muted-foreground">
              存量项目目录已由脚本完成建设；后续新立项可在此一键在{" "}
              <code>{ov?.synology_project_root || "/PROJ_项目交付主库"}</code>{" "}
              下创建规范 5 大子目录（工程源图 / 正式发布图纸_PDF / 商务与合同 / BOM与采购清单 / 质量与现场交付）。
            </p>
            <div className="grid gap-2.5 sm:grid-cols-3">
              <label className="space-y-1">
                <span className="text-muted-foreground">业务线目录</span>
                <select
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  value={bizLine}
                  onChange={(e) =>
                    setBizLine(
                      e.target.value as
                        | "储能_宁德项目"
                        | "储能_非宁德项目"
                        | "EPC工程项目"
                        | "标准产品项目",
                    )
                  }
                >
                  <option value="储能_宁德项目">储能_宁德项目</option>
                  <option value="储能_非宁德项目">储能_非宁德项目</option>
                  <option value="EPC工程项目">EPC工程项目</option>
                  <option value="标准产品项目">标准产品项目</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">项目编号 *</span>
                <Input
                  className="h-8 font-mono text-xs"
                  placeholder="如：IMA202609"
                  value={projectCode}
                  onChange={(e) => setProjectCode(e.target.value)}
                />
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">项目简称 *</span>
                <Input
                  className="h-8 text-xs"
                  placeholder="如：宁德二期储能站"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                />
              </label>
            </div>
            <div className="flex justify-end">
              <Button
                size="xs"
                disabled={busyAction === "init-proj"}
                onClick={() => void handleInitProjectDirs()}
              >
                <FolderPlus className="size-3.5" />
                一键创建项目 5 大标准目录
              </Button>
            </div>

            {nasLogs.length > 0 && (
              <div className="space-y-1 border-t pt-2">
                <div className="text-[11px] font-medium text-muted-foreground">
                  最近同步与建档日志
                </div>
                <div className="max-h-32 space-y-1 overflow-y-auto">
                  {nasLogs.slice(0, 6).map((lg) => (
                    <div
                      key={lg.id}
                      className="flex items-center justify-between gap-2 rounded border bg-muted/20 px-2.5 py-1 text-[11px]"
                    >
                      <span className="truncate">{lg.summary}</span>
                      <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                        {lg.created_at.replace("T", " ").slice(0, 16)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* 4. 最近 OIDC 单点登录审计日志 */}
      {audits.length > 0 && (
        <Card size="sm">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              公共 OIDC 单点登录审计流水（最近 {audits.length} 条）
            </CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto text-xs">
            <table className="w-full border-collapse text-left text-[11px]">
              <thead>
                <tr className="border-b bg-muted/40 text-muted-foreground">
                  <th className="px-2.5 py-1.5">时间</th>
                  <th className="px-2.5 py-1.5">接入应用</th>
                  <th className="px-2.5 py-1.5">员工 / 映射账号</th>
                  <th className="px-2.5 py-1.5">事件</th>
                  <th className="px-2.5 py-1.5">来源 IP / 说明</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {audits.map((a) => (
                  <tr key={a.id}>
                    <td className="px-2.5 py-1.5 font-mono text-muted-foreground">
                      {a.created_at.replace("T", " ").slice(0, 19)}
                    </td>
                    <td className="px-2.5 py-1.5 font-medium">
                      {a.app_name || a.client_id}
                    </td>
                    <td className="px-2.5 py-1.5">
                      {a.user_name || "—"}{" "}
                      {a.username_claim && (
                        <code className="text-muted-foreground">
                          ({a.username_claim})
                        </code>
                      )}
                    </td>
                    <td className="px-2.5 py-1.5">
                      <Badge
                        variant={
                          a.event_type.startsWith("denied")
                            ? "destructive"
                            : "outline"
                        }
                        className="text-[10px]"
                      >
                        {EVENT_LABELS[a.event_type] ?? a.event_type}
                      </Badge>
                    </td>
                    <td className="max-w-xs truncate px-2.5 py-1.5 text-muted-foreground">
                      {a.client_ip} {a.detail ? `· ${a.detail}` : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
