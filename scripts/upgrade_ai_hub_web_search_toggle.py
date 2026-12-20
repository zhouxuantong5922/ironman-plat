"""Clarify offline builtin fire-code KB label and add explicit allow_web_search toggle end-to-end."""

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
    print("升级 /ai-hub：明确离线内置库标识 + 增加显式「是否联网」控制开关...")

    # 1. 明确 builtin_fire_gb 为离线内置示例（不联网、非外建库）
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    {
        "key": "builtin_fire_gb",
        "label": "消防国标规范库",
        "engine": "builtin",
        "desc": "内置 GB 50974 / GB 50016 / 3C 认证核心条款（离线秒查）",
    },""",
        """    {
        "key": "builtin_fire_gb",
        "label": "离线消防国标摘要（内置示例）",
        "engine": "builtin",
        "desc": "纯本地静态内置 4 条核心条款，不联网；WeKnora 配通后可移除",
    },""",
        "明确 builtin_fire_gb 为纯本地离线内置示例",
    )

    # 2. _call_llm 增加 allow_web_search 参数（百炼千问透传 enable_search=True）
    patch_file(
        "api/app/services/ai_hub_service.py",
        """async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
    history_messages: list[dict[str, str]] | None = None,
) -> tuple[str, str, str]:""",
        """async def _call_llm(
    provider_row: Any,
    model_override: str | None,
    system_prompt: str,
    user_prompt: str,
    history_messages: list[dict[str, str]] | None = None,
    allow_web_search: bool = False,
) -> tuple[str, str, str]:""",
        "_call_llm 增加 allow_web_search 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """        try:
            async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.25,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            *(history_messages or []),
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )""",
        """        req_payload: dict[str, Any] = {
            "model": model,
            "temperature": 0.25,
            "messages": [
                {"role": "system", "content": system_prompt},
                *(history_messages or []),
                {"role": "user", "content": user_prompt},
            ],
        }
        if pkey == "qwen" and allow_web_search:
            req_payload["enable_search"] = True
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=req_payload,
                )""",
        "百炼千问在 allow_web_search=True 时启用原生 enable_search",
    )

    # 3. run_ai_chat 增加 allow_web_search 参数、红区拦截与 trace 记录
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
    selected_kbs: list[str] | None = None,
) -> dict[str, Any]:""",
        """    session_id: str | None = None,
    attachments: list[dict[str, str]] | None = None,
    selected_kbs: list[str] | None = None,
    allow_web_search: bool = False,
) -> dict[str, Any]:""",
        "run_ai_chat 增加 allow_web_search 参数",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
        history_messages=history_messages,
    )""",
        """    effective_web_search = bool(allow_web_search and data_zone != "red_internal")
    if allow_web_search and data_zone == "red_internal":
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "warn",
                "duration_ms": 0,
                "detail": "当前处于红区内部明细模式，防火墙已强制关闭联网搜索",
            }
        )
    elif effective_web_search:
        web_msg = (
            "已启用阿里云百炼原生联网搜索（enable_search=true）"
            if effective_provider == "qwen"
            else f"已开启联网开关（{effective_provider} 接口无内置搜索引擎，如需实时搜公网建议切百炼千问）"
        )
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok" if effective_provider == "qwen" else "warn",
                "duration_ms": 0,
                "detail": web_msg,
            }
        )
    else:
        trace.append(
            {
                "stage": "firewall",
                "label": "联网控制",
                "status": "ok",
                "duration_ms": 0,
                "detail": "联网搜索：已关闭（仅使用本地数据库 / 内网知识库 / 模型已有知识）",
            }
        )

    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
        history_messages=history_messages,
        allow_web_search=effective_web_search,
    )""",
        "run_ai_chat 增加联网状态红区校验与 trace 审计",
    )

    # 4. 路由 ai_hub.py 增加 allow_web_search
    patch_file(
        "api/app/routers/ai_hub.py",
        """    allow_external_summary: bool = False
    selected_tools: list[str] | None = None""",
        """    allow_external_summary: bool = False
    allow_web_search: bool = False
    selected_tools: list[str] | None = None""",
        "AiChatRequest 增加 allow_web_search",
    )

    patch_file(
        "api/app/routers/ai_hub.py",
        """        allow_external_summary=body.allow_external_summary,
        selected_tools=body.selected_tools,""",
        """        allow_external_summary=body.allow_external_summary,
        allow_web_search=body.allow_web_search,
        selected_tools=body.selected_tools,""",
        "ai_chat 透传 allow_web_search",
    )

    # 5. 前端 aiHub.ts 增加 allow_web_search
    patch_file(
        "web/src/api/aiHub.ts",
        """  allow_external_summary?: boolean;
  selected_tools?: string[];""",
        """  allow_external_summary?: boolean;
  allow_web_search?: boolean;
  selected_tools?: string[];""",
        "sendAiChatApi 增加 allow_web_search",
    )

    # 6. 前端 ai-hub/index.tsx：引入 Globe 图标 + allowWebSearch 状态 + 输入盒显式「联网：关/开」按钮
    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  FileSpreadsheet,
  FileText,
  Loader2,""",
        """  FileSpreadsheet,
  FileText,
  Globe,
  Loader2,""",
        "引入 Globe 联网图标",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const [allowExternalSummary, setAllowExternalSummary] = useState(true);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);""",
        """  const [allowExternalSummary, setAllowExternalSummary] = useState(true);
  const [allowWebSearch, setAllowWebSearch] = useState(false);
  const [selectedTools, setSelectedTools] = useState<string[]>([]);""",
        "增加 allowWebSearch 状态（默认关闭）",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """        allow_external_summary: allowExternalSummary,
        selected_tools:""",
        """        allow_external_summary: allowExternalSummary,
        allow_web_search: allowWebSearch,
        selected_tools:""",
        "handleSend 透传 allow_web_search",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                    <span className="hidden text-[11px] text-muted-foreground sm:inline">
                      上传文档 / 选知识库 / 挂业务表
                    </span>""",
        """                    <button
                      type="button"
                      title={
                        isRedBlocked
                          ? "当前为红区本地闭环，禁止联网"
                          : "控制本次对话是否允许模型联网检索公网（默认关闭）"
                      }
                      disabled={isRedBlocked}
                      onClick={() => setAllowWebSearch((v) => !v)}
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-45 ${
                        allowWebSearch && !isRedBlocked
                          ? "border-blue-500 bg-blue-50 text-blue-700"
                          : "border-border bg-muted/20 text-muted-foreground hover:bg-muted"
                      }`}
                    >
                      <Globe className="size-3.5" />
                      <span>
                        {allowWebSearch && !isRedBlocked ? "联网：开" : "联网：关"}
                      </span>
                    </button>""",
        "输入框左下角增加显式「联网：关 / 开」胶囊开关",
    )

    print("\n✅ 升级完成！请执行：")
    print("  cd api && uv run ruff check . && cd ../web && pnpm build")


if __name__ == "__main__":
    main()