import {
  Cpu,
  ExternalLink,
  FlaskConical,
  Globe,
  KeyRound,
  Loader2,
  Plus,
  ShieldCheck,
  Terminal,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import {
  createLabTool,
  deleteLabTool,
  useInvalidateFdeQueries,
  useLabToolsQuery,
} from "../../api/fdeGateway";
import { CliSetupSnippetModal } from "../../components/fde/CliSetupSnippetModal";
import { ComputeTelemetryPanel } from "../../components/ai/ComputeTelemetryPanel";
import { UnifiedProviderConfigPanel } from "../../components/ai/UnifiedProviderConfigPanel";
import { PatManagerDrawer } from "../../components/fde/PatManagerDrawer";
import { useAuth } from "../../contexts/AuthContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";

type SandboxTab = "tools" | "llm";

export default function SandboxGalleryPage() {
  const { user } = useAuth();
  const canManage = Boolean(
    user?.is_admin ||
      user?.auth_mode === "dev_bypass" ||
      user?.roles?.includes("it_admin"),
  );

  const { data: tools, isLoading } = useLabToolsQuery();
  const { invalidateTools } = useInvalidateFdeQueries();

  const [activeTab, setActiveTab] = useState<SandboxTab>("tools");
  const [patDrawerOpen, setPatDrawerOpen] = useState(false);
  const [snippetToolKey, setSnippetToolKey] = useState<string | null>(null);

  // 登记新 Web / CLI 单体表单
  const [showAddForm, setShowAddForm] = useState(false);
  const [toolKey, setToolKey] = useState("");
  const [toolName, setToolName] = useState("");
  const [toolType, setToolType] = useState<"web" | "cli">("web");
  const [entryUrl, setEntryUrl] = useState("");
  const [oidcClientId, setOidcClientId] = useState("");
  const [deptsCsv, setDeptsCsv] = useState("数字化部, 工程技术中心");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const handleRegisterTool = async () => {
    setErrMsg(null);
    const cleanKey = toolKey.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{1,63}$/.test(cleanKey)) {
      setErrMsg("工具标识需为 2~64 位小写字母/数字/连字符");
      return;
    }
    if (!toolName.trim()) {
      setErrMsg("请填写工具名称");
      return;
    }
    setSubmitting(true);
    try {
      await createLabTool({
        tool_key: cleanKey,
        name: toolName.trim(),
        description: description.trim(),
        tool_type: toolType,
        entry_url: entryUrl.trim() || null,
        oidc_client_id: oidcClientId.trim() || null,
        allowed_departments: deptsCsv
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setToolKey("");
      setToolName("");
      setEntryUrl("");
      setOidcClientId("");
      setDescription("");
      setShowAddForm(false);
      await invalidateTools();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "登记失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteTool = async (tk: string) => {
    await deleteLabTool(tk);
    await invalidateTools();
  };

  const cliTools = (tools ?? []).filter((t) => t.tool_type === "cli");
  const webTools = (tools ?? []).filter((t) => t.tool_type === "web");

  return (
    <div className="space-y-5">
      {/* 顶部栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border bg-card p-5 shadow-2xs">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">
              FDE 扩展与实验单体收编中心
            </h1>
            <Badge className="bg-purple-600 text-white" data-size="sm">
              PAT · 只读 MCP · OpenAI / Anthropic 双代理
            </Badge>
          </div>
          <p className="max-w-3xl text-xs leading-relaxed text-muted-foreground">
            将个人研发终端（pi / Claude Code / Cursor）与独立 Web 实验原型统一收编为平台受控外设：统一走 OIDC 免密登录或个人 PAT 鉴权，100% 继承行级 RBAC 与红区密级路由，离职自动吊销令牌。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={() => setPatDrawerOpen(true)}>
            <KeyRound className="size-3.5" />
            个人受控令牌 (PAT)
          </Button>
          <Button size="sm" variant="outline" render={<Link to="/lab/fde-tasks" />}>
            FDE 研发任务台
          </Button>
        </div>
      </div>

      {/* Tab 切换 */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white p-1 text-xs dark:border-border dark:bg-card">
          <button
            type="button"
            onClick={() => setActiveTab("tools")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              activeTab === "tools"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
            }`}
          >
            <FlaskConical className="size-3.5" />
            <span>Web 单体与 CLI 接入（{tools?.length ?? 0}）</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("llm")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              activeTab === "llm"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
            }`}
          >
            <Cpu className="size-3.5" />
            <span>统一模型通道与算力观测（Ollama / Strata / OpenAI / Anthropic）</span>
          </button>
        </div>

        {activeTab === "tools" && canManage && (
          <Button size="sm" variant="outline" onClick={() => setShowAddForm((v) => !v)}>
            <Plus className="size-3.5" />
            {showAddForm ? "收起登记表单" : "登记新 Web / CLI 单体"}
          </Button>
        )}
      </div>

      {activeTab === "llm" ? (
        <div className="space-y-5">
          <UnifiedProviderConfigPanel canManage={canManage} />
          <ComputeTelemetryPanel />
        </div>
      ) : (
        <div className="space-y-5">
          {/* 管理员新增单体表单 */}
          {canManage && showAddForm && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">登记新的 FDE Web 实验单体或 CLI 扩展</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">
                      唯一标识 (tool_key)
                    </label>
                    <Input
                      value={toolKey}
                      onChange={(e) => setToolKey(e.target.value)}
                      placeholder="如 spare-parts-demo"
                      className="h-8 font-mono text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">名称</label>
                    <Input
                      value={toolName}
                      onChange={(e) => setToolName(e.target.value)}
                      placeholder="如 备件寿命预测原型"
                      className="h-8 text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">类型</label>
                    <select
                      value={toolType}
                      onChange={(e) => setToolType(e.target.value as "web" | "cli")}
                      className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                    >
                      <option value="web">Web 独立原型（OIDC 免密跳转）</option>
                      <option value="cli">CLI / IDE 终端（PAT + MCP + 代理）</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">
                      Web 入口 URL（CLI 可留空）
                    </label>
                    <Input
                      value={entryUrl}
                      onChange={(e) => setEntryUrl(e.target.value)}
                      placeholder="https://demo.ironman.local"
                      className="h-8 font-mono text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">
                      关联 OIDC Client ID（可选）
                    </label>
                    <Input
                      value={oidcClientId}
                      onChange={(e) => setOidcClientId(e.target.value)}
                      placeholder="oidc-client-id"
                      className="h-8 font-mono text-xs"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] text-muted-foreground">
                      授权部门（逗号分隔，空则全员可见）
                    </label>
                    <Input
                      value={deptsCsv}
                      onChange={(e) => setDeptsCsv(e.target.value)}
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2 lg:col-span-3">
                    <label className="mb-1 block text-[11px] text-muted-foreground">说明</label>
                    <Input
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="简要描述原型解决的业务痛点与验收口径"
                      className="h-8 text-xs"
                    />
                  </div>
                </div>
                {errMsg && <div className="text-rose-600">{errMsg}</div>}
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    disabled={submitting}
                    onClick={() => void handleRegisterTool()}
                  >
                    {submitting && <Loader2 className="size-3.5 animate-spin" />}
                    保存登记
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setShowAddForm(false)}
                  >
                    取消
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}

          {isLoading ? (
            <div className="py-10 text-center text-xs text-muted-foreground">
              正在加载 FDE 单体注册表...
            </div>
          ) : (
            <>
              {/* CLI / IDE 受控接入区 */}
              <section className="space-y-2.5">
                <div className="flex items-center gap-2">
                  <Terminal className="size-4 text-blue-600" />
                  <h2 className="text-sm font-bold">
                    CLI / IDE 受控接入向导（只读 MCP + OpenAI / Anthropic 统一代理）
                  </h2>
                </div>
                <div className="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-3">
                  {cliTools.map((t) => (
                    <Card key={t.id} size="sm">
                      <CardHeader className="pb-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <div className="flex size-8 items-center justify-center rounded-lg bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300">
                              <Terminal className="size-4" />
                            </div>
                            <div>
                              <CardTitle className="text-sm">{t.name}</CardTitle>
                              <div className="font-mono text-[10px] text-muted-foreground">
                                {t.tool_key}
                              </div>
                            </div>
                          </div>
                          <Badge variant="outline" data-size="sm">
                            CLI
                          </Badge>
                        </div>
                      </CardHeader>
                      <CardContent className="space-y-3 text-xs">
                        <p className="line-clamp-3 leading-relaxed text-muted-foreground">
                          {t.description || "受控 CLI 扩展接入"}
                        </p>
                        {t.allowed_departments.length > 0 && (
                          <div className="text-[11px] text-muted-foreground">
                            授权部门：{t.allowed_departments.join(" / ")}
                          </div>
                        )}
                        <div className="flex items-center justify-between border-t pt-2">
                          <Button
                            size="xs"
                            onClick={() => setSnippetToolKey(t.tool_key)}
                          >
                            一键复制配置
                          </Button>
                          {canManage &&
                            !["claude-code", "cursor", "pi"].includes(t.tool_key) && (
                              <Button
                                size="xs"
                                variant="ghost"
                                className="text-rose-600"
                                onClick={() => void handleDeleteTool(t.tool_key)}
                              >
                                <Trash2 className="size-3" />
                              </Button>
                            )}
                        </div>
                      </CardContent>
                    </Card>
                  ))}
                </div>
              </section>

              {/* Web 实验单体画廊 */}
              <section className="space-y-2.5">
                <div className="flex items-center gap-2">
                  <Globe className="size-4 text-purple-600" />
                  <h2 className="text-sm font-bold">
                    独立 Web 实验单体（复用平台 OIDC 1.0 免密登录）
                  </h2>
                </div>
                {webTools.length === 0 ? (
                  <div className="flex items-center gap-2 rounded-xl border border-dashed bg-slate-50/70 p-5 text-xs text-muted-foreground dark:bg-muted/20">
                    <ShieldCheck className="size-4 text-purple-600" />
                    <span>
                      当前暂无已登记的独立 Web 实验原型；管理员可点击上方「登记新 Web / CLI 单体」绑定 OIDC Client 并按部门开放试用（满 80 分再转正入主业务域）。
                    </span>
                  </div>
                ) : (
                  <div className="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-3">
                    {webTools.map((t) => (
                      <Card key={t.id} size="sm">
                        <CardHeader className="pb-2">
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <div className="flex size-8 items-center justify-center rounded-lg bg-purple-100 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300">
                                <FlaskConical className="size-4" />
                              </div>
                              <div>
                                <CardTitle className="text-sm">{t.name}</CardTitle>
                                <div className="font-mono text-[10px] text-muted-foreground">
                                  {t.tool_key}
                                  {t.oidc_client_id ? ` · OIDC: ${t.oidc_client_id}` : ""}
                                </div>
                              </div>
                            </div>
                            <Badge variant="secondary" data-size="sm">
                              Web OIDC
                            </Badge>
                          </div>
                        </CardHeader>
                        <CardContent className="space-y-2.5 text-xs">
                          <p className="line-clamp-3 text-muted-foreground">
                            {t.description || "独立 Web 实验原型"}
                          </p>
                          <div className="flex items-center justify-between border-t pt-2">
                            {t.entry_url ? (
                              <a
                                href={t.entry_url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 font-semibold text-blue-600 hover:underline dark:text-blue-400"
                              >
                                <span>OIDC 免密打开</span>
                                <ExternalLink className="size-3" />
                              </a>
                            ) : (
                              <span className="text-muted-foreground">待配置入口地址</span>
                            )}
                            {canManage && (
                              <Button
                                size="xs"
                                variant="ghost"
                                className="text-rose-600"
                                onClick={() => void handleDeleteTool(t.tool_key)}
                              >
                                <Trash2 className="size-3" />
                              </Button>
                            )}
                          </div>
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      )}

      <PatManagerDrawer
        open={patDrawerOpen}
        onClose={() => setPatDrawerOpen(false)}
      />
      <CliSetupSnippetModal
        toolKey={snippetToolKey}
        onClose={() => setSnippetToolKey(null)}
      />
    </div>
  );
}
