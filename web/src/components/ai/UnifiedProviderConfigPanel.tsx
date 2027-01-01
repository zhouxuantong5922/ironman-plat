import {
  CheckCircle2,
  Cpu,
  Globe,
  Layers,
  Loader2,
  PlugZap,
  Plus,
  RefreshCw,
  Save,
  Search,
  Settings2,
  Shield,
  ShieldAlert,
  Sparkles,
  Star,
  Trash2,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  createLlmProvider,
  deleteLlmProvider,
  type LlmProviderItem,
  type LlmProviderPreset,
  type ProviderDataZone,
  type ProviderProtocol,
  type ProviderServiceType,
  type RedZoneOfflinePolicy,
  setDefaultLlmProvider,
  testLlmProvider,
  updateLlmProvider,
  updateRoutingPolicy,
  useInvalidateFdeQueries,
  useLlmProvidersQuery,
  useRoutingPolicyQuery,
} from "../../api/fdeGateway";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";

const SERVICE_TABS: readonly {
  readonly key: ProviderServiceType;
  readonly label: string;
  readonly icon: typeof Cpu;
}[] = [
  { key: "llm_chat", label: "对话模型 (LLM)", icon: Cpu },
  { key: "embedding", label: "向量模型 (Embedding)", icon: Layers },
  { key: "rerank", label: "重排模型 (Rerank)", icon: Sparkles },
  { key: "knowledge_base", label: "知识库 (WeKnora)", icon: Globe },
  { key: "web_search", label: "搜索引擎 (SearXNG)", icon: Search },
];

const PROTOCOL_LABELS: Record<ProviderProtocol, string> = {
  openai_compatible: "OpenAI 兼容",
  anthropic: "Anthropic 兼容",
  ollama: "Ollama 原生",
  openai_embeddings: "OpenAI Embeddings",
  ollama_embed: "Ollama Embed",
  rerank_http: "Rerank HTTP",
  weknora: "WeKnora API",
  searxng: "SearXNG JSON",
};

export function UnifiedProviderConfigPanel({
  canManage,
  onProvidersChanged,
}: {
  readonly canManage: boolean;
  readonly onProvidersChanged?: () => void;
}) {
  const { data, isLoading, isFetching, refetch } = useLlmProvidersQuery();
  const { data: policyData } = useRoutingPolicyQuery();
  const { invalidateProviders } = useInvalidateFdeQueries();

  const [activeService, setActiveService] = useState<ProviderServiceType>("llm_chat");
  const [policyBusy, setPolicyBusy] = useState(false);

  // 新增通道弹窗
  const [createOpen, setCreateOpen] = useState(false);
  const [selectedPreset, setSelectedPreset] = useState("strata_openai");
  const [cKey, setCKey] = useState("strata-oa-01");
  const [cName, setCName] = useState("Strata OpenAI 兼容（内网）");
  const [cServiceType, setCServiceType] = useState<ProviderServiceType>("llm_chat");
  const [cProtocol, setCProtocol] = useState<ProviderProtocol>("openai_compatible");
  const [cBaseUrl, setCBaseUrl] = useState("http://192.168.1.200:8080/v1");
  const [cModel, setCModel] = useState("strata-default");
  const [cModelsCsv, setCModelsCsv] = useState("strata-default, qwen3-235b");
  const [cApiKey, setCApiKey] = useState("");
  const [cZone, setCZone] = useState<ProviderDataZone>("red_internal");
  const [cMode, setCMode] = useState<"live" | "mock">("live");
  const [cPriority, setCPriority] = useState(20);
  const [cConcurrency, setCConcurrency] = useState(2);
  const [cTimeout, setCTimeout] = useState(180);
  const [cExtraParamsJson, setCExtraParamsJson] = useState("{}");
  const [cInPrice, setCInPrice] = useState(0);
  const [cOutPrice, setCOutPrice] = useState(0);
  const [cIsDefault, setCIsDefault] = useState(false);
  const [cErr, setCErr] = useState<string | null>(null);
  const [cSaving, setCSaving] = useState(false);

  // 编辑通道抽屉
  const [editing, setEditing] = useState<LlmProviderItem | null>(null);
  const [eName, setEName] = useState("");
  const [eProtocol, setEProtocol] = useState<ProviderProtocol>("openai_compatible");
  const [eBaseUrl, setEBaseUrl] = useState("");
  const [eModel, setEModel] = useState("");
  const [eModelsCsv, setEModelsCsv] = useState("");
  const [eApiKey, setEApiKey] = useState("");
  const [eZone, setEZone] = useState<ProviderDataZone>("green_public");
  const [eMode, setEMode] = useState<"live" | "mock">("live");
  const [ePriority, setEPriority] = useState(50);
  const [eConcurrency, setEConcurrency] = useState(4);
  const [eTimeout, setETimeout] = useState(90);
  const [eExtraParamsJson, setEExtraParamsJson] = useState("{}");
  const [eInPrice, setEInPrice] = useState(0);
  const [eOutPrice, setEOutPrice] = useState(0);
  const [eSaving, setESaving] = useState(false);
  const [eErr, setEErr] = useState<string | null>(null);

  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [testingKey, setTestingKey] = useState<string | null>(null);

  const items = data?.items ?? [];
  const presets = data?.presets ?? [];

  const filteredItems = useMemo(
    () => items.filter((it) => it.service_type === activeService),
    [items, activeService],
  );

  const countByService = useMemo(() => {
    const map: Record<ProviderServiceType, number> = {
      llm_chat: 0,
      embedding: 0,
      rerank: 0,
      knowledge_base: 0,
      web_search: 0,
    };
    for (const it of items) {
      map[it.service_type] = (map[it.service_type] ?? 0) + 1;
    }
    return map;
  }, [items]);

  const refreshAll = async () => {
    await invalidateProviders();
    onProvidersChanged?.();
  };

  const handlePolicyChange = async (next: RedZoneOfflinePolicy) => {
    if (!canManage) return;
    setPolicyBusy(true);
    try {
      await updateRoutingPolicy(next);
      await refreshAll();
    } finally {
      setPolicyBusy(false);
    }
  };

  const applyPreset = (pr: LlmProviderPreset) => {
    setSelectedPreset(pr.preset_key);
    setCServiceType(pr.service_type);
    setCProtocol(pr.protocol);
    setCBaseUrl(pr.default_base_url);
    setCModel(pr.suggested_models[0] ?? "");
    setCModelsCsv(pr.suggested_models.join(", "));
    setCZone(pr.default_data_zone);
    setCConcurrency(pr.default_max_concurrency);
    setCTimeout(pr.default_timeout_sec);
    setCExtraParamsJson(JSON.stringify(pr.default_extra_request_params ?? {}));
    setCInPrice(pr.default_input_price_per_1m);
    setCOutPrice(pr.default_output_price_per_1m);
    setCName(pr.label);
    const suffix = Math.floor(Math.random() * 90 + 10);
    setCKey(`${pr.preset_key.replace(/[^a-z0-9]/g, "").slice(0, 20)}-${suffix}`);
  };

  const openCreateModal = () => {
    const firstMatch = presets.find((p) => p.service_type === activeService) ?? presets[0];
    if (firstMatch) applyPreset(firstMatch);
    setCApiKey("");
    setCIsDefault(false);
    setCErr(null);
    setCreateOpen(true);
  };

  const openEditDrawer = (item: LlmProviderItem) => {
    setEditing(item);
    setEName(item.display_name);
    setEProtocol(item.protocol);
    setEBaseUrl(item.base_url);
    setEModel(item.default_model);
    setEModelsCsv(item.available_models.join(", "));
    setEApiKey("");
    setEZone(item.data_zone);
    setEMode(item.mode === "live" ? "live" : "mock");
    setEPriority(item.priority);
    setEConcurrency(item.max_concurrency);
    setETimeout(item.request_timeout_sec);
    setEExtraParamsJson(JSON.stringify(item.extra_request_params ?? {}, null, 2));
    setEInPrice(item.input_price_per_1m);
    setEOutPrice(item.output_price_per_1m);
    setEErr(null);
  };

  const handleCreateSubmit = async () => {
    setCErr(null);
    const cleanKey = cKey.trim().toLowerCase();
    if (!/^[a-z0-9][a-z0-9_-]{1,31}$/.test(cleanKey)) {
      setCErr("通道标识需为 2~32 位小写字母/数字/连字符");
      return;
    }
    let extraParams: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(cExtraParamsJson.trim() || "{}");
      if (parsed && typeof parsed === "object") extraParams = parsed;
    } catch {
      setCErr("附加请求参数 JSON 格式不正确（如 {\"think\": false}）");
      return;
    }
    const models = cModelsCsv.split(",").map((s) => s.trim()).filter(Boolean);
    setCSaving(true);
    try {
      await createLlmProvider({
        provider_key: cleanKey,
        display_name: cName.trim() || cleanKey,
        service_type: cServiceType,
        protocol: cProtocol,
        vendor_preset: selectedPreset,
        mode: cMode,
        base_url: cBaseUrl.trim(),
        default_model: cModel.trim() || models[0] || "",
        available_models: models,
        api_key: cApiKey.trim() || undefined,
        data_zone: cZone,
        is_default: cIsDefault,
        priority: cPriority,
        max_concurrency: cConcurrency,
        request_timeout_sec: cTimeout,
        extra_request_params: extraParams,
        input_price_per_1m: cInPrice,
        output_price_per_1m: cOutPrice,
        enabled: true,
      });
      setActiveService(cServiceType);
      setCreateOpen(false);
      await refreshAll();
    } catch (err) {
      setCErr(err instanceof Error ? err.message : "新增失败");
    } finally {
      setCSaving(false);
    }
  };

  const handleEditSave = async () => {
    if (!editing) return;
    setEErr(null);
    let extraParams: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(eExtraParamsJson.trim() || "{}");
      if (parsed && typeof parsed === "object") extraParams = parsed;
    } catch {
      setEErr("附加请求参数 JSON 格式不正确");
      return;
    }
    const models = eModelsCsv.split(",").map((s) => s.trim()).filter(Boolean);
    setESaving(true);
    try {
      await updateLlmProvider(editing.provider_key, {
        display_name: eName.trim(),
        protocol: eProtocol,
        mode: eMode,
        base_url: eBaseUrl.trim(),
        default_model: eModel.trim(),
        available_models: models,
        ...(eApiKey.trim() ? { api_key: eApiKey.trim() } : {}),
        data_zone: eZone,
        priority: ePriority,
        max_concurrency: eConcurrency,
        request_timeout_sec: eTimeout,
        extra_request_params: extraParams,
        input_price_per_1m: eInPrice,
        output_price_per_1m: eOutPrice,
      });
      setEditing(null);
      await refreshAll();
    } catch (err) {
      setEErr(err instanceof Error ? err.message : "保存失败");
    } finally {
      setESaving(false);
    }
  };

  const handleQuickPatch = async (
    key: string,
    patch: Parameters<typeof updateLlmProvider>[1],
  ) => {
    setBusyKey(key);
    try {
      await updateLlmProvider(key, patch);
      await refreshAll();
    } finally {
      setBusyKey(null);
    }
  };

  const handleSetDefault = async (key: string) => {
    setBusyKey(key);
    try {
      await setDefaultLlmProvider(key);
      await refreshAll();
    } finally {
      setBusyKey(null);
    }
  };

  const handleTest = async (key: string) => {
    setTestingKey(key);
    try {
      await testLlmProvider(key);
      await refreshAll();
    } finally {
      setTestingKey(null);
    }
  };

  const handleDelete = async (key: string) => {
    setBusyKey(key);
    try {
      await deleteLlmProvider(key);
      await refreshAll();
    } finally {
      setBusyKey(null);
    }
  };

  const curPolicy = policyData?.red_zone_offline_policy ?? "strict_block";

  return (
    <div className="space-y-4">
      {/* 1. 顶部全局路由策略条（页面化切换生产红区严拦 vs 开发/外出降级绿区） */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-indigo-200 bg-indigo-50/70 p-4 text-xs dark:border-indigo-900 dark:bg-indigo-950/25">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 font-bold text-indigo-950 dark:text-indigo-200">
            <Shield className="size-4 text-indigo-600" />
            <span>全局红区离线路由策略（纯页面即时生效，严禁靠改 .env 切模型）</span>
            <Badge
              variant={curPolicy === "strict_block" ? "default" : "destructive"}
              data-size="sm"
            >
              {curPolicy === "strict_block"
                ? "生产模式 · 严格红区拦截"
                : "开发/外出模式 · 红区离线降级绿区 LIVE"}
            </Badge>
          </div>
          <p className="text-[11px] text-muted-foreground">
            选路顺序：显式指定 &gt; 同服务类型+密级区默认 LIVE 通道 &gt; 优先级(数字小优先)首个 LIVE。红区内网算力机（Ollama/Strata）离线时按此策略决策。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canManage && (
            <div className="flex items-center rounded-lg border border-indigo-200 bg-white p-0.5 dark:border-indigo-800 dark:bg-background">
              <button
                type="button"
                disabled={policyBusy}
                onClick={() => void handlePolicyChange("strict_block")}
                className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                  curPolicy === "strict_block"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
                }`}
              >
                严格红区拦截 (生产)
              </button>
              <button
                type="button"
                disabled={policyBusy}
                onClick={() => void handlePolicyChange("fallback_green_live")}
                className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                  curPolicy === "fallback_green_live"
                    ? "bg-amber-600 text-white"
                    : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
                }`}
              >
                离线降级绿区 LIVE (开发联调)
              </button>
            </div>
          )}
          <Button size="xs" variant="outline" disabled={isFetching} onClick={() => void refetch()}>
            <RefreshCw className={`size-3.5 ${isFetching ? "animate-spin" : ""}`} />
            刷新
          </Button>
          {canManage && (
            <Button size="xs" onClick={openCreateModal}>
              <Plus className="size-3.5" />
              新增通道
            </Button>
          )}
        </div>
      </div>

      {/* 2. 5 大 service_type 分组 Tab */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-slate-200 bg-white p-1.5 text-xs dark:border-border dark:bg-card">
        {SERVICE_TABS.map((tab) => {
          const Icon = tab.icon;
          const active = activeService === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveService(tab.key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                active
                  ? "bg-blue-600 text-white shadow-2xs"
                  : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground dark:hover:bg-muted"
              }`}
            >
              <Icon className="size-3.5" />
              <span>{tab.label}</span>
              <span className="rounded-full bg-black/10 px-1.5 py-0.2 text-[10px]">
                {countByService[tab.key]}
              </span>
            </button>
          );
        })}
      </div>

      {/* 3. 通道卡片网格 */}
      {isLoading ? (
        <div className="py-10 text-center text-xs text-muted-foreground">
          正在加载统一 AI 服务通道...
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="rounded-xl border border-dashed py-10 text-center text-xs text-muted-foreground">
          当前服务分组暂无已配置通道，点击右上角「+ 新增通道」即可从预设一键创建。
        </div>
      ) : (
        <div className="grid gap-3.5 md:grid-cols-2 xl:grid-cols-3">
          {filteredItems.map((p) => {
            const tr = p.last_test_result;
            const isBusy = busyKey === p.provider_key;
            const isTesting = testingKey === p.provider_key;
            return (
              <Card
                key={p.provider_key}
                size="sm"
                className={`${!p.enabled ? "opacity-60" : ""} ${
                  p.is_default ? "border-blue-400 ring-1 ring-blue-200 dark:ring-blue-900" : ""
                }`}
              >
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <CardTitle className="truncate text-sm">{p.display_name}</CardTitle>
                        {p.is_default && (
                          <Badge className="gap-0.5 bg-blue-600 text-white" data-size="sm">
                            <Star className="size-2.5 fill-current" />
                            默认
                          </Badge>
                        )}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
                        <span>{p.provider_key}</span>
                        <span>·</span>
                        <span>{PROTOCOL_LABELS[p.protocol]}</span>
                        <span>·</span>
                        <span>P{p.priority}</span>
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-col items-end gap-1">
                      <Badge
                        variant={p.data_zone === "red_internal" ? "default" : "outline"}
                        data-size="sm"
                      >
                        {p.data_zone === "red_internal" ? "红区内网" : "绿区公网"}
                      </Badge>
                      <Badge
                        variant={p.mode === "live" ? "default" : "secondary"}
                        data-size="sm"
                        className={p.mode === "live" ? "bg-emerald-600 text-white" : ""}
                      >
                        {p.mode.toUpperCase()}
                      </Badge>
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="space-y-2.5 text-xs">
                  <div className="truncate font-mono text-[11px] text-muted-foreground">
                    {p.base_url}
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                    <span>
                      模型：<strong className="font-mono text-foreground">{p.default_model || "-"}</strong>
                    </span>
                    <span>· 并发≤{p.max_concurrency}</span>
                    <span>· 超时 {p.request_timeout_sec}s</span>
                  </div>
                  {(p.input_price_per_1m > 0 || p.output_price_per_1m > 0) && (
                    <div className="text-[10px] text-muted-foreground">
                      单价：输入 ¥{p.input_price_per_1m}/1M · 输出 ¥{p.output_price_per_1m}/1M
                    </div>
                  )}

                  {/* 持久化最近一次测试结果与差异化徽章 */}
                  {tr && (
                    <div
                      className={`space-y-1.5 rounded-lg p-2 text-[11px] ${
                        tr.ok
                          ? "bg-emerald-50 text-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200"
                          : "bg-rose-50 text-rose-800 dark:bg-rose-950/30 dark:text-rose-200"
                      }`}
                    >
                      <div className="flex items-start gap-1.5">
                        {tr.ok ? (
                          <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
                        ) : (
                          <XCircle className="mt-0.5 size-3.5 shrink-0" />
                        )}
                        <span className="line-clamp-2">{tr.message}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1">
                        <span className="rounded bg-white/80 px-1.5 py-0.2 font-mono text-[10px] text-slate-700 dark:bg-black/30 dark:text-slate-200">
                          {tr.latency_ms}ms
                        </span>
                        {tr.supports_tools && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-blue-100 px-1.5 py-0.2 text-[10px] font-semibold text-blue-800">
                            <Wrench className="size-2.5" />
                            Tool Calls
                          </span>
                        )}
                        {tr.supports_stream && (
                          <span className="rounded bg-emerald-100 px-1.5 py-0.2 text-[10px] font-semibold text-emerald-800">
                            SSE 流式
                          </span>
                        )}
                        {tr.embedding_dim !== null && tr.embedding_dim > 0 && (
                          <span className="rounded bg-purple-100 px-1.5 py-0.2 font-mono text-[10px] font-semibold text-purple-800">
                            向量维度 {tr.embedding_dim}
                          </span>
                        )}
                        {tr.kb_count !== null && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.2 text-[10px] font-semibold text-amber-800">
                            探测 {tr.kb_count} 项
                          </span>
                        )}
                      </div>
                      {canManage && tr.detected_models.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1 pt-0.5">
                          <span className="text-[10px] opacity-75">快选模型:</span>
                          {tr.detected_models.slice(0, 4).map((m) => (
                            <button
                              key={m}
                              type="button"
                              onClick={() =>
                                void handleQuickPatch(p.provider_key, { default_model: m })
                              }
                              className={`rounded border px-1.5 py-0.2 font-mono text-[10px] transition ${
                                p.default_model === m
                                  ? "border-blue-600 bg-blue-600 text-white"
                                  : "border-slate-300 bg-white text-slate-700 hover:border-blue-400"
                              }`}
                            >
                              {m}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {/* 卡片操作栏 */}
                  {canManage && (
                    <div className="flex flex-wrap items-center justify-between gap-1.5 border-t pt-2">
                      <div className="flex flex-wrap items-center gap-1">
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={isTesting}
                          onClick={() => void handleTest(p.provider_key)}
                        >
                          {isTesting ? (
                            <Loader2 className="size-3 animate-spin" />
                          ) : (
                            <PlugZap className="size-3" />
                          )}
                          一键测试
                        </Button>
                        <Button
                          size="xs"
                          variant="outline"
                          onClick={() => openEditDrawer(p)}
                        >
                          <Settings2 className="size-3" />
                          配置
                        </Button>
                        {!p.is_default && (
                          <Button
                            size="xs"
                            variant="ghost"
                            disabled={isBusy}
                            onClick={() => void handleSetDefault(p.provider_key)}
                          >
                            <Star className="size-3" />
                            设为默认
                          </Button>
                        )}
                      </div>

                      <div className="flex items-center gap-1">
                        <Button
                          size="xs"
                          variant="ghost"
                          disabled={isBusy}
                          onClick={() =>
                            void handleQuickPatch(p.provider_key, {
                              mode: p.mode === "live" ? "mock" : "live",
                            })
                          }
                        >
                          切 {p.mode === "live" ? "Mock" : "Live"}
                        </Button>
                        <Button
                          size="xs"
                          variant="ghost"
                          disabled={isBusy}
                          onClick={() =>
                            void handleQuickPatch(p.provider_key, {
                              enabled: !p.enabled,
                            })
                          }
                        >
                          {p.enabled ? "停用" : "启用"}
                        </Button>
                        {!p.is_builtin && (
                          <Button
                            size="xs"
                            variant="ghost"
                            className="text-rose-600 hover:bg-rose-50"
                            disabled={isBusy}
                            onClick={() => void handleDelete(p.provider_key)}
                          >
                            <Trash2 className="size-3" />
                          </Button>
                        )}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      {/* 新增通道弹窗 */}
      {canManage && createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-slate-900/45" onClick={() => setCreateOpen(false)} />
          <div className="relative z-10 flex max-h-[90vh] w-full max-w-3xl flex-col rounded-2xl border bg-white shadow-2xl dark:border-border dark:bg-card">
            <div className="flex items-center justify-between border-b px-5 py-3.5">
              <div className="font-bold text-sm">新增 AI 服务通道（支持 Ollama / Strata 双协议与多实例）</div>
              <Button size="icon-sm" variant="ghost" onClick={() => setCreateOpen(false)}>
                <X className="size-4" />
              </Button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
              <div className="space-y-1.5">
                <div className="font-semibold text-muted-foreground">快速预设模板（点击一键填充）</div>
                <div className="flex flex-wrap gap-1.5">
                  {presets.map((pr) => (
                    <button
                      key={pr.preset_key}
                      type="button"
                      onClick={() => applyPreset(pr)}
                      className={`rounded-lg border px-2 py-1 text-[11px] transition ${
                        selectedPreset === pr.preset_key
                          ? "border-blue-600 bg-blue-50 font-semibold text-blue-800 dark:bg-blue-950/40 dark:text-blue-200"
                          : "border-slate-200 hover:bg-slate-50 dark:border-border"
                      }`}
                    >
                      {pr.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">通道标识 (provider_key)</label>
                  <Input value={cKey} onChange={(e) => setCKey(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">显示名称</label>
                  <Input value={cName} onChange={(e) => setCName(e.target.value)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">服务类型</label>
                  <select
                    value={cServiceType}
                    onChange={(e) => setCServiceType(e.target.value as ProviderServiceType)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    {SERVICE_TABS.map((t) => (
                      <option key={t.key} value={t.key}>{t.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">协议类型</label>
                  <select
                    value={cProtocol}
                    onChange={(e) => setCProtocol(e.target.value as ProviderProtocol)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    {(Object.keys(PROTOCOL_LABELS) as ProviderProtocol[]).map((pk) => (
                      <option key={pk} value={pk}>{PROTOCOL_LABELS[pk]}</option>
                    ))}
                  </select>
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] text-muted-foreground">Base URL</label>
                  <Input value={cBaseUrl} onChange={(e) => setCBaseUrl(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">默认模型</label>
                  <Input value={cModel} onChange={(e) => setCModel(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] text-muted-foreground">模型列表（逗号分隔）</label>
                  <Input value={cModelsCsv} onChange={(e) => setCModelsCsv(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">API Key（内网可留空）</label>
                  <Input type="password" value={cApiKey} onChange={(e) => setCApiKey(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">密级区</label>
                  <select
                    value={cZone}
                    onChange={(e) => setCZone(e.target.value as ProviderDataZone)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="red_internal">红区内网 (red_internal)</option>
                    <option value="green_public">绿区公网 (green_public)</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">运行模式</label>
                  <select
                    value={cMode}
                    onChange={(e) => setCMode(e.target.value as "live" | "mock")}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="live">LIVE（实时直连）</option>
                    <option value="mock">MOCK（离线联调）</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">优先级 (1..999)</label>
                  <Input type="number" value={cPriority} onChange={(e) => setCPriority(Number(e.target.value) || 50)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">最大并发闸门</label>
                  <Input type="number" value={cConcurrency} onChange={(e) => setCConcurrency(Number(e.target.value) || 4)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">请求超时 (秒)</label>
                  <Input type="number" value={cTimeout} onChange={(e) => setCTimeout(Number(e.target.value) || 90)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">输入单价 (¥/1M tok)</label>
                  <Input type="number" step="0.1" value={cInPrice} onChange={(e) => setCInPrice(Number(e.target.value) || 0)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">输出单价 (¥/1M tok)</label>
                  <Input type="number" step="0.1" value={cOutPrice} onChange={(e) => setCOutPrice(Number(e.target.value) || 0)} className="h-8 text-xs" />
                </div>
                <div className="sm:col-span-2 lg:col-span-3">
                  <label className="mb-1 block text-[11px] text-muted-foreground">
                    附加请求参数 JSON（如 Ollama 关闭思考：{"{\"think\": false}"}）
                  </label>
                  <Input value={cExtraParamsJson} onChange={(e) => setCExtraParamsJson(e.target.value)} className="h-8 font-mono text-xs" />
                </div>
              </div>

              <label className="inline-flex items-center gap-2 font-medium">
                <input type="checkbox" checked={cIsDefault} onChange={(e) => setCIsDefault(e.target.checked)} />
                <span>同时设为同服务类型 + 同密级区的唯一默认通道</span>
              </label>

              {cErr && (
                <div className="flex items-center gap-1.5 text-rose-600">
                  <ShieldAlert className="size-3.5" />
                  <span>{cErr}</span>
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 border-t px-5 py-3">
              <Button size="sm" variant="outline" onClick={() => setCreateOpen(false)}>取消</Button>
              <Button size="sm" disabled={cSaving} onClick={() => void handleCreateSubmit()}>
                {cSaving && <Loader2 className="size-3.5 animate-spin" />}
                创建并生效
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 编辑通道抽屉 */}
      {canManage && editing && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setEditing(null)} />
          <aside className="relative z-10 flex h-full w-full max-w-lg flex-col border-l bg-white shadow-2xl dark:border-border dark:bg-card">
            <div className="flex items-center justify-between border-b px-5 py-4">
              <div className="font-bold text-sm">
                编辑通道：{editing.provider_key}
              </div>
              <Button size="icon-sm" variant="ghost" onClick={() => setEditing(null)}>
                <X className="size-4" />
              </Button>
            </div>
            <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4 text-xs">
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">显示名称</label>
                <Input value={eName} onChange={(e) => setEName(e.target.value)} className="h-8 text-xs" />
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">协议类型</label>
                  <select
                    value={eProtocol}
                    onChange={(e) => setEProtocol(e.target.value as ProviderProtocol)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    {(Object.keys(PROTOCOL_LABELS) as ProviderProtocol[]).map((pk) => (
                      <option key={pk} value={pk}>{PROTOCOL_LABELS[pk]}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">密级区</label>
                  <select
                    value={eZone}
                    onChange={(e) => setEZone(e.target.value as ProviderDataZone)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="red_internal">红区内网</option>
                    <option value="green_public">绿区公网</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">Base URL</label>
                <Input value={eBaseUrl} onChange={(e) => setEBaseUrl(e.target.value)} className="h-8 font-mono text-xs" />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">默认模型</label>
                <Input value={eModel} onChange={(e) => setEModel(e.target.value)} className="h-8 font-mono text-xs" />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">可用模型列表（逗号分隔）</label>
                <Input value={eModelsCsv} onChange={(e) => setEModelsCsv(e.target.value)} className="h-8 font-mono text-xs" />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  更新 API Key（留空保持原值 {editing.api_key_masked || "未设"}）
                </label>
                <Input type="password" value={eApiKey} onChange={(e) => setEApiKey(e.target.value)} placeholder="留空不修改" className="h-8 font-mono text-xs" />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">模式</label>
                  <select
                    value={eMode}
                    onChange={(e) => setEMode(e.target.value as "live" | "mock")}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="live">LIVE</option>
                    <option value="mock">MOCK</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">优先级</label>
                  <Input type="number" value={ePriority} onChange={(e) => setEPriority(Number(e.target.value) || 50)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">并发闸门</label>
                  <Input type="number" value={eConcurrency} onChange={(e) => setEConcurrency(Number(e.target.value) || 4)} className="h-8 text-xs" />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">超时 (秒)</label>
                  <Input type="number" value={eTimeout} onChange={(e) => setETimeout(Number(e.target.value) || 90)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">输入 ¥/1M</label>
                  <Input type="number" step="0.1" value={eInPrice} onChange={(e) => setEInPrice(Number(e.target.value) || 0)} className="h-8 text-xs" />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">输出 ¥/1M</label>
                  <Input type="number" step="0.1" value={eOutPrice} onChange={(e) => setEOutPrice(Number(e.target.value) || 0)} className="h-8 text-xs" />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">附加请求参数 JSON</label>
                <textarea
                  rows={3}
                  value={eExtraParamsJson}
                  onChange={(e) => setEExtraParamsJson(e.target.value)}
                  className="w-full rounded-lg border border-input bg-background p-2 font-mono text-xs"
                />
              </div>
              {eErr && <div className="text-rose-600">{eErr}</div>}
            </div>
            <div className="flex justify-end gap-2 border-t px-5 py-3">
              <Button size="sm" variant="outline" onClick={() => setEditing(null)}>取消</Button>
              <Button size="sm" disabled={eSaving} onClick={() => void handleEditSave()}>
                {eSaving ? <Loader2 className="size-3.5 animate-spin" /> : <Save className="size-3.5" />}
                保存配置
              </Button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
