import {
  CheckCircle2,
  Cpu,
  Loader2,
  PlugZap,
  Plus,
  Shield,
  Trash2,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import {
  createLlmProvider,
  deleteLlmProvider,
  type LlmProviderItem,
  type LlmProviderPreset,
  type LlmProviderTestResponse,
  type ProviderDataZone,
  type ProviderProtocol,
  testLlmProvider,
  updateLlmProvider,
  useInvalidateFdeQueries,
  useLlmProvidersQuery,
} from "../../api/fdeGateway";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";

const PROTOCOL_LABELS: Record<ProviderProtocol, string> = {
  openai_compatible: "OpenAI 兼容",
  anthropic: "Anthropic 原生",
  ollama: "Ollama 内网",
};

export function LlmProvidersPanel({
  canManage,
}: {
  readonly canManage: boolean;
}) {
  const { data, isLoading } = useLlmProvidersQuery();
  const { invalidateProviders } = useInvalidateFdeQueries();

  const [showCreate, setShowCreate] = useState(false);
  const [selectedPreset, setSelectedPreset] = useState("openai");
  const [providerKey, setProviderKey] = useState("openai-main");
  const [displayName, setDisplayName] = useState("OpenAI 官方通道");
  const [protocol, setProtocol] = useState<ProviderProtocol>("openai_compatible");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [defaultModel, setDefaultModel] = useState("gpt-4.1");
  const [modelsCsv, setModelsCsv] = useState("gpt-4.1, gpt-4.1-mini, gpt-4o");
  const [apiKey, setApiKey] = useState("");
  const [dataZone, setDataZone] = useState<ProviderDataZone>("green_public");
  const [mode, setMode] = useState<"live" | "mock">("live");
  const [priority, setPriority] = useState(50);

  const [saving, setSaving] = useState(false);
  const [formErr, setFormErr] = useState<string | null>(null);
  const [testingKey, setTestingKey] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<
    Record<string, LlmProviderTestResponse>
  >({});

  const applyPreset = (preset: LlmProviderPreset) => {
    setSelectedPreset(preset.preset_key);
    setProtocol(preset.protocol);
    setBaseUrl(preset.default_base_url);
    setDefaultModel(preset.suggested_models[0] ?? "");
    setModelsCsv(preset.suggested_models.join(", "));
    setDataZone(preset.default_data_zone);
    setDisplayName(preset.label);
    const suffix = Math.floor(Math.random() * 90 + 10);
    setProviderKey(`${preset.preset_key.replace(/[^a-z0-9]/g, "")}-${suffix}`);
  };

  const handleCreate = async () => {
    setFormErr(null);
    const keyClean = providerKey.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{1,31}$/.test(keyClean)) {
      setFormErr("通道标识需为 2~32 位小写字母/数字/连字符（如 openai-team1、anthropic-claude）");
      return;
    }
    const models = modelsCsv
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    setSaving(true);
    try {
      await createLlmProvider({
        provider_key: keyClean,
        display_name: displayName.trim() || keyClean,
        protocol,
        vendor_preset: selectedPreset,
        mode,
        base_url: baseUrl.trim(),
        default_model: defaultModel.trim() || models[0] || "default",
        available_models: models,
        api_key: apiKey.trim() || undefined,
        data_zone: dataZone,
        priority,
        enabled: true,
      });
      setApiKey("");
      setShowCreate(false);
      await invalidateProviders();
    } catch (err) {
      setFormErr(err instanceof Error ? err.message : "创建通道失败");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleEnabled = async (item: LlmProviderItem) => {
    await updateLlmProvider(item.provider_key, { enabled: !item.enabled });
    await invalidateProviders();
  };

  const handleDelete = async (pkey: string) => {
    await deleteLlmProvider(pkey);
    await invalidateProviders();
  };

  const handleTest = async (pkey: string) => {
    setTestingKey(pkey);
    try {
      const res = await testLlmProvider(pkey);
      setTestResults((prev) => ({ ...prev, [pkey]: res }));
    } finally {
      setTestingKey(null);
    }
  };

  const presets = data?.presets ?? [];
  const items = data?.items ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 text-xs dark:border-indigo-900 dark:bg-indigo-950/25">
        <div className="space-y-0.5">
          <div className="flex items-center gap-1.5 font-bold text-indigo-900 dark:text-indigo-200">
            <Cpu className="size-4" />
            <span>多协议 / 多实例统一模型通道底座（OpenAI 兼容 · Anthropic 原生 · Ollama 多节点）</span>
          </div>
          <p className="text-[11px] text-muted-foreground">
            支持按需添加任意多个同类实例（如多个 OpenAI / Anthropic / Gemini / 内网 Ollama / vLLM 节点），所有外部 IDE/CLI 通过统一代理{" "}
            <code className="font-mono">/api/ai-hub/v1/chat/completions</code> 与{" "}
            <code className="font-mono">/api/ai-hub/v1/messages</code> 调用并自动执行红区密级路由与审计。
          </p>
        </div>
        {canManage && (
          <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
            <Plus className="size-3.5" />
            {showCreate ? "收起新增面板" : "新增模型通道实例"}
          </Button>
        )}
      </div>

      {/* 新增多实例通道面板 */}
      {canManage && showCreate && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">新增大模型通道实例（选择厂商预设或自定义同类多实例）</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {presets.map((pr) => (
                <button
                  key={pr.preset_key}
                  type="button"
                  onClick={() => applyPreset(pr)}
                  className={`rounded-lg border px-2.5 py-1.5 text-left transition ${
                    selectedPreset === pr.preset_key
                      ? "border-blue-600 bg-blue-50 font-semibold text-blue-800 dark:bg-blue-950/40 dark:text-blue-200"
                      : "border-slate-200 bg-white hover:bg-slate-50 dark:border-border dark:bg-background"
                  }`}
                >
                  {pr.label}
                </button>
              ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  唯一通道标识（provider_key，如 openai-team2 / anthropic-prod）
                </label>
                <Input
                  value={providerKey}
                  onChange={(e) => setProviderKey(e.target.value)}
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">显示名称</label>
                <Input
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="h-8 text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">底层协议</label>
                <select
                  value={protocol}
                  onChange={(e) => setProtocol(e.target.value as ProviderProtocol)}
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                >
                  <option value="openai_compatible">OpenAI 兼容（OpenAI / Gemini / DeepSeek / Qwen / vLLM / OpenRouter）</option>
                  <option value="anthropic">Anthropic 原生（Claude / Messages API）</option>
                  <option value="ollama">Ollama 原生（内网 GPU 节点）</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-[11px] text-muted-foreground">Base URL</label>
                <Input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">数据密级区</label>
                <select
                  value={dataZone}
                  onChange={(e) => setDataZone(e.target.value as ProviderDataZone)}
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                >
                  <option value="green_public">绿区公网（脱敏/通用）</option>
                  <option value="red_internal">红区内网（允许承载涉密业务数据）</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">默认模型 ID</label>
                <Input
                  value={defaultModel}
                  onChange={(e) => setDefaultModel(e.target.value)}
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  可用模型列表（逗号分隔，将统一暴露至 /api/ai-hub/v1/models）
                </label>
                <Input
                  value={modelsCsv}
                  onChange={(e) => setModelsCsv(e.target.value)}
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  API Key（Ollama 内网可留空）
                </label>
                <Input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="sk-..."
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">运行模式</label>
                <select
                  value={mode}
                  onChange={(e) => setMode(e.target.value as "live" | "mock")}
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                >
                  <option value="live">live（直连上游）</option>
                  <option value="mock">mock（模拟联调）</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  路由优先级（越小越优先）
                </label>
                <Input
                  type="number"
                  min={1}
                  max={999}
                  value={priority}
                  onChange={(e) => setPriority(Number(e.target.value) || 50)}
                  className="h-8 text-xs"
                />
              </div>
            </div>

            {formErr && <div className="text-rose-600">{formErr}</div>}

            <div className="flex items-center gap-2">
              <Button size="sm" disabled={saving} onClick={() => void handleCreate()}>
                {saving && <Loader2 className="size-3.5 animate-spin" />}
                保存通道实例
              </Button>
              <Button size="sm" variant="outline" onClick={() => setShowCreate(false)}>
                取消
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* 已有通道卡片网格 */}
      {isLoading ? (
        <div className="py-10 text-center text-xs text-muted-foreground">
          正在加载模型通道配置...
        </div>
      ) : (
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((p) => {
            const testRes = testResults[p.provider_key];
            return (
              <Card key={p.provider_key} size="sm" className={!p.enabled ? "opacity-65" : ""}>
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <CardTitle className="truncate text-sm">{p.display_name}</CardTitle>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
                        <span>{p.provider_key}</span>
                        <span>·</span>
                        <span>{PROTOCOL_LABELS[p.protocol]}</span>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <Badge
                        variant={p.data_zone === "red_internal" ? "default" : "outline"}
                        data-size="sm"
                        className="gap-1"
                      >
                        <Shield className="size-2.5" />
                        {p.data_zone === "red_internal" ? "红区内网" : "绿区公网"}
                      </Badge>
                      <Badge variant="secondary" data-size="sm">
                        {p.mode}
                      </Badge>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  <div className="truncate font-mono text-[11px] text-muted-foreground">
                    {p.base_url}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {p.available_models.slice(0, 5).map((m) => (
                      <span
                        key={m}
                        className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] dark:border-border dark:bg-muted"
                      >
                        {p.provider_key}/{m}
                      </span>
                    ))}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    密钥：{p.api_key_configured ? p.api_key_masked || "已就绪" : "未配置"} · 优先级 {p.priority}
                  </div>

                  {testRes && (
                    <div
                      className={`flex items-start gap-1.5 rounded-lg p-2 text-[11px] ${
                        testRes.ok
                          ? "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200"
                          : "bg-rose-50 text-rose-800 dark:bg-rose-950/30 dark:text-rose-200"
                      }`}
                    >
                      {testRes.ok ? (
                        <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
                      ) : (
                        <XCircle className="mt-0.5 size-3.5 shrink-0" />
                      )}
                      <span>{testRes.message}</span>
                    </div>
                  )}

                  {canManage && (
                    <div className="flex flex-wrap items-center justify-between gap-1.5 border-t pt-2">
                      <div className="flex items-center gap-1.5">
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={testingKey === p.provider_key}
                          onClick={() => void handleTest(p.provider_key)}
                        >
                          {testingKey === p.provider_key ? (
                            <Loader2 className="size-3 animate-spin" />
                          ) : (
                            <PlugZap className="size-3" />
                          )}
                          测通
                        </Button>
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => void handleToggleEnabled(p)}
                        >
                          {p.enabled ? "停用" : "启用"}
                        </Button>
                      </div>
                      {!p.is_builtin && (
                        <Button
                          size="xs"
                          variant="ghost"
                          className="text-rose-600 hover:bg-rose-50"
                          onClick={() => void handleDelete(p.provider_key)}
                        >
                          <Trash2 className="size-3" />
                          删除
                        </Button>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
