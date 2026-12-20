"""Fix popover click-outside/ESC auto-close and add extensible multi-KB registry in + menu & backend."""

from __future__ import annotations

from pathlib import Path

ROOT = Path.cwd()


def patch_file(rel_path: str, old: str, new: str, label: str) -> None:
    p = ROOT / rel_path
    text = p.read_text(encoding="utf-8")
    if new in text:
        print(f"  [SKIP] {rel_path} ({label} 已应用)")
        return
    if old not in text:
        msg = f"未在 {rel_path} 找到目标片段：{label}"
        raise RuntimeError(msg)
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"  [PATCH] {rel_path} ({label})")


def main() -> None:
    print("升级 /ai-hub：弹框点击外部自动关闭 + 可扩展多知识库选择与芯片展示...")

    # 1. 后端 ai_hub_service.py：增加可扩展知识库注册表 KB_SOURCE_CATALOG
    patch_file(
        "api/app/services/ai_hub_service.py",
        """BIZ_TOOL_CATALOG: list[dict[str, str]] = [""",
        """# 可扩展知识库注册表：后续新增 WeKnora 分库 / Docmost / NAS 文档库只需在此追加或读库
KB_SOURCE_CATALOG: list[dict[str, str]] = [
    {
        "key": "weknora_main",
        "label": "WeKnora 企业知识库",
        "engine": "weknora",
        "desc": "内网 WeKnora 主库（未配 Key 时自动降级消防国标库）",
    },
    {
        "key": "builtin_fire_gb",
        "label": "消防国标规范库",
        "engine": "builtin",
        "desc": "内置 GB 50974 / GB 50016 / 3C 认证核心条款（离线秒查）",
    },
    {
        "key": "docmost_sop",
        "label": "Docmost 制度与 SOP 库",
        "engine": "docmost",
        "desc": "预留扩展接口：后续接入内网 Docmost 制度/工艺文档检索",
    },
]

BIZ_TOOL_CATALOG: list[dict[str, str]] = [""",
        "新增可扩展 KB_SOURCE_CATALOG 知识库注册表",
    )

    # 2. overview 返回 kb_sources（含 live/ready/planned 状态）
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    return {
        "providers": providers,
        "ollama_online": ollama_online,
        "ollama_models": ollama_models,
        "biz_tools": BIZ_TOOL_CATALOG,
    }""",
        """    wk_row = next((p for p in providers if p["provider_key"] == "weknora"), None)
    wk_live = bool(wk_row and wk_row["mode"] == "live" and wk_row["api_key_configured"])
    kb_sources = [
        {
            **kb,
            "status": (
                "live"
                if (kb["engine"] == "weknora" and wk_live) or kb["engine"] == "builtin"
                else ("fallback" if kb["engine"] == "weknora" else "planned")
            ),
        }
        for kb in KB_SOURCE_CATALOG
    ]
    return {
        "providers": providers,
        "ollama_online": ollama_online,
        "ollama_models": ollama_models,
        "biz_tools": BIZ_TOOL_CATALOG,
        "kb_sources": kb_sources,
    }""",
        "overview 返回数据驱动的 kb_sources 清单",
    )

    # 3. _search_kb 支持按 selected_kbs 检索多个知识库
    patch_file(
        "api/app/services/ai_hub_service.py",
        """async def _search_kb(
    weknora_row: Any,
    question: str,
) -> tuple[str, list[dict[str, Any]]]:""",
        """async def _search_kb(
    weknora_row: Any,
    question: str,
    selected_kbs: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    kb_keys = selected_kbs or ["weknora_main"]
    use_weknora = "weknora_main" in kb_keys
    if not use_weknora and "builtin_fire_gb" in kb_keys:
        q_lower = question.lower()
        matched = [
            {"doc": item["doc"], "summary": item["summary"]}
            for item in BUILTIN_FIRE_KB
            if any(t.lower() in q_lower for t in item["tags"])
        ]
        if not matched:
            matched = [
                {"doc": item["doc"], "summary": item["summary"]}
                for item in BUILTIN_FIRE_KB[:3]
            ]
        return "builtin_fire_gb", matched""",
        "_search_kb 支持按 selected_kbs 路由知识库",
    )

    # 4. run_ai_chat 支持 selected_kbs（任意场景勾选知识库均可联合检索）
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
) -> dict[str, Any]:""",
        """    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
    selected_kbs: list[str] | None = None,
) -> dict[str, Any]:""",
        "run_ai_chat 增加 selected_kbs 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    if scene == "kb_qa":
        kb_source, hits = await _search_kb(row_map["weknora"], question)
        tools_used.append(kb_source)
        citations = hits
        trace.append(
            {
                "stage": "data_source",
                "label": f"知识库检索 · {kb_source}",
                "status": "ok",
                "duration_ms": int((time.monotonic() - t_db) * 1000),
                "detail": f"命中 {len(hits)} 条消防国标/企业知识片段",
            }
        )
        context_blocks.append(
            "检索到的消防标准与企业知识片段：\\n"
            + "\\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    elif scene in ("biz_data", "codex_analysis"):
        tools_used, tables, db_traces = await _collect_biz_tables(db, question, selected_tools)
        trace.extend(db_traces)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )""",
        """    if scene == "kb_qa" or (selected_kbs and len(selected_kbs) > 0):
        t_kb = time.monotonic()
        kb_source, hits = await _search_kb(
            row_map["weknora"],
            question,
            selected_kbs=selected_kbs,
        )
        tools_used.append(kb_source)
        citations = hits
        kb_label_map = {k["key"]: k["label"] for k in KB_SOURCE_CATALOG}
        kb_names = "、".join(
            kb_label_map.get(k, k) for k in (selected_kbs or ["weknora_main"])
        )
        trace.append(
            {
                "stage": "data_source",
                "label": f"知识库检索 · {kb_names}",
                "status": "ok",
                "duration_ms": int((time.monotonic() - t_kb) * 1000),
                "detail": f"实际通道 {kb_source}，命中 {len(hits)} 条知识片段",
            }
        )
        context_blocks.append(
            f"检索到的知识库（{kb_names}）片段：\\n"
            + "\\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    if scene in ("biz_data", "codex_analysis"):
        tools_used_biz, tables, db_traces = await _collect_biz_tables(
            db,
            question,
            selected_tools,
        )
        tools_used.extend(tools_used_biz)
        trace.extend(db_traces)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )""",
        "run_ai_chat 支持跨场景联合检索所选知识库与业务表",
    )

    # 5. 路由 ai_hub.py 透传 selected_kbs
    patch_file(
        "api/app/routers/ai_hub.py",
        """    selected_tools: list[str] | None = None
    session_id: str | None = Field(default=None, max_length=64)
    attachments: list[AttachmentPayload] | None = None""",
        """    selected_tools: list[str] | None = None
    selected_kbs: list[str] | None = None
    session_id: str | None = Field(default=None, max_length=64)
    attachments: list[AttachmentPayload] | None = None""",
        "AiChatRequest 增加 selected_kbs",
    )

    patch_file(
        "api/app/routers/ai_hub.py",
        """        selected_tools=body.selected_tools,
        session_id=body.session_id,""",
        """        selected_tools=body.selected_tools,
        selected_kbs=body.selected_kbs,
        session_id=body.session_id,""",
        "ai_chat 透传 selected_kbs",
    )

    # 6. 前端 web/src/api/aiHub.ts 增加 KbSourceItem 与 selected_kbs
    patch_file(
        "web/src/api/aiHub.ts",
        """export interface AiHubOverviewResponse {
  readonly providers: readonly AiProviderStatus[];
  readonly ollama_online: boolean;
  readonly ollama_models: readonly string[];
  readonly biz_tools: readonly {
    readonly key: string;
    readonly label: string;
    readonly route?: string;
  }[];
}""",
        """export interface KbSourceItem {
  readonly key: string;
  readonly label: string;
  readonly engine: string;
  readonly desc: string;
  readonly status: "live" | "fallback" | "planned";
}

export interface AiHubOverviewResponse {
  readonly providers: readonly AiProviderStatus[];
  readonly ollama_online: boolean;
  readonly ollama_models: readonly string[];
  readonly biz_tools: readonly {
    readonly key: string;
    readonly label: string;
    readonly route?: string;
  }[];
  readonly kb_sources?: readonly KbSourceItem[];
}""",
        "AiHubOverviewResponse 增加 kb_sources",
    )

    patch_file(
        "web/src/api/aiHub.ts",
        """  selected_tools?: string[];
  session_id?: string | null;
  attachments?: AiAttachmentPayload[];""",
        """  selected_tools?: string[];
  selected_kbs?: string[];
  session_id?: string | null;
  attachments?: AiAttachmentPayload[];""",
        "sendAiChatApi 增加 selected_kbs",
    )

    # 7. 前端 web/src/pages/ai-hub/index.tsx：
    #    (a) 点击外部 + ESC + textarea focus 自动关闭两个弹框
    #    (b) + 弹框内新增可扩展的知识库多选区 + 输入框上方绿色知识库芯片显示
    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const [allowExternalSummary, setAllowExternalSummary] = useState(true);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);""",
        """  const [allowExternalSummary, setAllowExternalSummary] = useState(true);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);
  const [selectedKbs, setSelectedKbs] = useState<string[]>([]);""",
        "增加 selectedKbs 状态",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);""",
        """  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const plusMenuRef = useRef<HTMLDivElement | null>(null);
  const modelMenuRef = useRef<HTMLDivElement | null>(null);""",
        "增加弹框外点关闭所需 refs",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  // Auto-resize textarea height based on content
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);""",
        """  // Auto-resize textarea height based on content
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  // 点击弹框外部或按 ESC 自动关闭 + / 模型 弹框
  useEffect(() => {
    if (!plusMenuOpen && !modelMenuOpen) return;
    const handlePointerDown = (ev: globalThis.MouseEvent) => {
      const target = ev.target as Node | null;
      if (plusMenuOpen && plusMenuRef.current && target && !plusMenuRef.current.contains(target)) {
        setPlusMenuOpen(false);
      }
      if (
        modelMenuOpen &&
        modelMenuRef.current &&
        target &&
        !modelMenuRef.current.contains(target)
      ) {
        setModelMenuOpen(false);
      }
    };
    const handleKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setPlusMenuOpen(false);
        setModelMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [plusMenuOpen, modelMenuOpen]);

  // 切到消防国标知识库场景时，若未选知识库则默认挂上 WeKnora 主库，让用户明确可见
  useEffect(() => {
    if (scene === "kb_qa" && selectedKbs.length === 0) {
      setSelectedKbs(["weknora_main"]);
    }
  }, [scene, selectedKbs.length]);""",
        "添加点击外部与 ESC 自动关闭弹框及知识库默认显式挂载",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const toggleBizTool = (key: string) => {
    setSelectedTools((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };""",
        """  const toggleBizTool = (key: string) => {
    setSelectedTools((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const toggleKbSource = (key: string) => {
    setSelectedKbs((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };""",
        "增加 toggleKbSource 方法",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """        selected_tools:
          useScene === "codex_analysis" || useScene === "biz_data"
            ? useTools.length > 0
              ? useTools
              : undefined
            : undefined,
        session_id: activeSessionId,""",
        """        selected_tools:
          useScene === "codex_analysis" || useScene === "biz_data"
            ? useTools.length > 0
              ? useTools
              : undefined
            : undefined,
        selected_kbs: selectedKbs.length > 0 ? selectedKbs : undefined,
        session_id: activeSessionId,""",
        "handleSend 携带 selected_kbs",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const toolLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const t of overview?.biz_tools ?? []) {
      map[t.key] = t.label;
    }
    return map;
  }, [overview]);""",
        """  const toolLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const t of overview?.biz_tools ?? []) {
      map[t.key] = t.label;
    }
    return map;
  }, [overview]);

  const kbLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const k of overview?.kb_sources ?? []) {
      map[k.key] = k.label;
    }
    return map;
  }, [overview]);""",
        "增加 kbLabelMap 映射",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                {/* 附件与已挂载业务表芯片 */}
                {(attachments.length > 0 || selectedTools.length > 0) && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">""",
        """                {/* 附件、已挂载知识库与业务表芯片 */}
                {(attachments.length > 0 ||
                  selectedTools.length > 0 ||
                  selectedKbs.length > 0) && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    {selectedKbs.map((key) => (
                      <span
                        key={`kb_${key}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] text-emerald-800"
                      >
                        <BookOpen className="size-3 shrink-0" />
                        <span>知识库：{kbLabelMap[key] || key}</span>
                        <button
                          type="button"
                          onClick={() => toggleKbSource(key)}
                          className="rounded p-0.5 hover:bg-emerald-100"
                        >
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}""",
        "输入框上方明确显示已选知识库绿色芯片",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                <textarea
                  ref={textareaRef}
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}""",
        """                <textarea
                  ref={textareaRef}
                  rows={1}
                  value={input}
                  onFocus={() => {
                    setPlusMenuOpen(false);
                    setModelMenuOpen(false);
                  }}
                  onChange={(e) => setInput(e.target.value)}""",
        "点击输入框时自动关闭两个弹出框",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                <div className="mt-2 flex items-center justify-between gap-2">
                  <div className="relative flex items-center gap-1.5">
                    <button
                      type="button"
                      title="上传文件或挂载平台业务表"
                      onClick={() => {
                        setPlusMenuOpen((v) => !v);
                        setModelMenuOpen(false);
                      }}
                      className="inline-flex size-8 items-center justify-center rounded-full border bg-muted/30 text-foreground transition hover:bg-muted"
                    >
                      {uploadingFile ? (
                        <Loader2 className="size-4 animate-spin text-blue-600" />
                      ) : (
                        <Plus className="size-4" />
                      )}
                    </button>
                    <span className="hidden text-[11px] text-muted-foreground sm:inline">
                      上传文档 / 挂载业务表
                    </span>

                    {/* + 号向上弹出菜单 */}
                    {plusMenuOpen && (
                      <div className="absolute bottom-10 left-0 z-30 w-72 rounded-xl border bg-card p-2.5 shadow-lg">
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                        >
                          <Paperclip className="size-4 text-blue-600" />
                          <div>
                            <div>上传本地文件（Word / Excel / CSV / TXT）</div>
                            <div className="text-[10px] font-normal text-muted-foreground">
                              自动提取文本与表格内容随问题一起分析
                            </div>
                          </div>
                        </button>

                        <div className="my-2 border-t pt-2">
                          <div className="mb-1.5 px-1 text-[11px] font-semibold text-muted-foreground">
                            挂载平台真实业务表（不选则自动识别）
                          </div>
                          <div className="flex flex-wrap gap-1.5 px-1">
                            {(overview?.biz_tools ?? []).map((t) => {
                              const checked = selectedTools.includes(t.key);
                              return (
                                <button
                                  key={t.key}
                                  type="button"
                                  onClick={() => toggleBizTool(t.key)}
                                  className={`rounded-md border px-2 py-1 text-[11px] transition ${
                                    checked
                                      ? "border-indigo-500 bg-indigo-50 font-medium text-indigo-700"
                                      : "hover:bg-muted"
                                  }`}
                                >
                                  {checked ? "✓ " : "+ "}
                                  {t.label}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="relative flex items-center gap-2">""",
        """                <div className="mt-2 flex items-center justify-between gap-2">
                  <div ref={plusMenuRef} className="relative flex items-center gap-1.5">
                    <button
                      type="button"
                      title="上传文件、挂载知识库或平台业务表"
                      onClick={() => {
                        setPlusMenuOpen((v) => !v);
                        setModelMenuOpen(false);
                      }}
                      className="inline-flex size-8 items-center justify-center rounded-full border bg-muted/30 text-foreground transition hover:bg-muted"
                    >
                      {uploadingFile ? (
                        <Loader2 className="size-4 animate-spin text-blue-600" />
                      ) : (
                        <Plus className="size-4" />
                      )}
                    </button>
                    <span className="hidden text-[11px] text-muted-foreground sm:inline">
                      上传文档 / 选知识库 / 挂业务表
                    </span>

                    {/* + 号向上弹出菜单 */}
                    {plusMenuOpen && (
                      <div className="absolute bottom-10 left-0 z-30 w-80 rounded-xl border bg-card p-2.5 shadow-lg">
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                        >
                          <Paperclip className="size-4 text-blue-600" />
                          <div>
                            <div>上传本地文件（Word / Excel / CSV / TXT）</div>
                            <div className="text-[10px] font-normal text-muted-foreground">
                              自动提取文本与表格内容随问题一起分析
                            </div>
                          </div>
                        </button>

                        <div className="my-2 border-t pt-2">
                          <div className="mb-1.5 px-1 text-[11px] font-semibold text-muted-foreground">
                            选择挂载知识库（支持多选，后端可扩展）
                          </div>
                          <div className="space-y-1 px-0.5">
                            {(overview?.kb_sources ?? []).map((kb) => {
                              const checked = selectedKbs.includes(kb.key);
                              return (
                                <button
                                  key={kb.key}
                                  type="button"
                                  onClick={() => toggleKbSource(kb.key)}
                                  className={`flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left text-[11px] transition ${
                                    checked
                                      ? "border-emerald-500 bg-emerald-50 font-medium text-emerald-800"
                                      : "hover:bg-muted/50"
                                  }`}
                                >
                                  <div className="min-w-0">
                                    <div className="flex items-center gap-1.5">
                                      <BookOpen className="size-3 shrink-0 text-emerald-600" />
                                      <span className="truncate">
                                        {checked ? "✓ " : ""}
                                        {kb.label}
                                      </span>
                                    </div>
                                    <div className="truncate text-[10px] font-normal text-muted-foreground">
                                      {kb.desc}
                                    </div>
                                  </div>
                                  <Badge
                                    variant={
                                      kb.status === "live"
                                        ? "default"
                                        : "secondary"
                                    }
                                    className="shrink-0 text-[9px]"
                                  >
                                    {kb.status === "live"
                                      ? "已就绪"
                                      : kb.status === "fallback"
                                        ? "待配Key"
                                        : "预留"}
                                  </Badge>
                                </button>
                              );
                            })}
                          </div>
                        </div>

                        <div className="my-2 border-t pt-2">
                          <div className="mb-1.5 px-1 text-[11px] font-semibold text-muted-foreground">
                            挂载平台真实业务表（不选则自动识别）
                          </div>
                          <div className="flex flex-wrap gap-1.5 px-1">
                            {(overview?.biz_tools ?? []).map((t) => {
                              const checked = selectedTools.includes(t.key);
                              return (
                                <button
                                  key={t.key}
                                  type="button"
                                  onClick={() => toggleBizTool(t.key)}
                                  className={`rounded-md border px-2 py-1 text-[11px] transition ${
                                    checked
                                      ? "border-indigo-500 bg-indigo-50 font-medium text-indigo-700"
                                      : "hover:bg-muted"
                                  }`}
                                >
                                  {checked ? "✓ " : "+ "}
                                  {t.label}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  <div ref={modelMenuRef} className="relative flex items-center gap-2">""",
        "+ 弹框加入可扩展知识库选择区并绑定 refs",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                                onClick={() => setProvider(k)}""",
        """                                onClick={() => {
                                  setProvider(k);
                                  if (k !== "ollama") setModelMenuOpen(false);
                                }}""",
        "选中模型后自动收起模型弹框",
    )

    print("\n✅ 升级完成！请执行：")
    print("  cd api && uv run ruff check . && cd ../web && pnpm build")


if __name__ == "__main__":
    main()