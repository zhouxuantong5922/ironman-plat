"""Fix SQL trailing comma 500 bug + add PostgreSQL SAVEPOINT isolation + stage-by-stage diagnostics UI."""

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
    print("修复 /ai-hub SQL 500 报错并上线分阶段耗时与诊断条...")

    # 1. 修复 _query_purchase_margin 中 COALESCE(..., 0,) 多余尾逗号导致的 PostgreSQL 语法报错
    patch_file(
        "api/app/services/ai_hub_service.py",
        """                    COALESCE(
                        SUM(order_excl_tax_amt::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0,
                    ) AS rev,
                    COALESCE(
                        SUM(dyn_mrp_mat_cost::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0,
                    ) AS dyn_mat,""",
        """                    COALESCE(
                        SUM(order_excl_tax_amt::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0
                    ) AS rev,
                    COALESCE(
                        SUM(dyn_mrp_mat_cost::double precision)
                        FILTER (WHERE cost_basis <> 'missing'),
                        0
                    ) AS dyn_mat,""",
        "修复 PostgreSQL COALESCE 尾逗号语法错误",
    )

    # 2. _collect_biz_tables 增加 SAVEPOINT (begin_nested) 隔离 + 逐表耗时与报错诊断 trace
    patch_file(
        "api/app/services/ai_hub_service.py",
        """async def _collect_biz_tables(
    db: AsyncSession,
    question: str,
    requested_tools: list[str] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    selected = _select_biz_tools(question, requested_tools)
    query_map = {
        "sales_orders": _query_sales_orders,
        "receivables": _query_receivables,
        "purchase_margin": _query_purchase_margin,
        "mrp_kitting": _query_mrp_kitting,
        "bom_audit": _query_bom_audit,
        "requirements": _query_requirements,
        "roadmap": _query_roadmap,
    }
    used: list[str] = []
    tables: list[dict[str, Any]] = []
    for key in selected:
        fn = query_map.get(key)
        if not fn:
            continue
        try:
            tbl = await fn(db)
            used.append(key)
            tables.append(tbl)
        except Exception as exc:  # noqa: BLE001
            logger.warning("只读业务工具 %s 查询跳过: %s", key, exc)
    return used, tables""",
        """async def _collect_biz_tables(
    db: AsyncSession,
    question: str,
    requested_tools: list[str] | None = None,
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    selected = _select_biz_tools(question, requested_tools)
    query_map = {
        "sales_orders": _query_sales_orders,
        "receivables": _query_receivables,
        "purchase_margin": _query_purchase_margin,
        "mrp_kitting": _query_mrp_kitting,
        "bom_audit": _query_bom_audit,
        "requirements": _query_requirements,
        "roadmap": _query_roadmap,
    }
    label_map = {t["key"]: t["label"] for t in BIZ_TOOL_CATALOG}
    used: list[str] = []
    tables: list[dict[str, Any]] = []
    traces: list[dict[str, Any]] = []
    for key in selected:
        fn = query_map.get(key)
        if not fn:
            continue
        t_q = time.monotonic()
        label = label_map.get(key, key)
        try:
            async with db.begin_nested():
                tbl = await fn(db)
            dur = int((time.monotonic() - t_q) * 1000)
            used.append(key)
            tables.append(tbl)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"数据源 · {label}",
                    "status": "ok",
                    "duration_ms": dur,
                    "detail": f"查询成功，返回 {len(tbl['rows'])} 行明细",
                }
            )
        except Exception as exc:  # noqa: BLE001
            dur = int((time.monotonic() - t_q) * 1000)
            err_msg = str(exc).splitlines()[0][:180]
            logger.warning("只读业务工具 %s 查询跳过: %s", key, err_msg)
            traces.append(
                {
                    "stage": "data_source",
                    "label": f"数据源 · {label}",
                    "status": "error",
                    "duration_ms": dur,
                    "detail": f"查表失败（已通过 SAVEPOINT 隔离跳过）：{err_msg}",
                }
            )
    return used, tables, traces""",
        "_collect_biz_tables 增加 SAVEPOINT 隔离与逐表诊断",
    )

    # 3. run_ai_chat 记录全链路 trace、db_ms / llm_ms / total_ms，并保护审计写库不炸主流程
    patch_file(
        "api/app/services/ai_hub_service.py",
        """    tools_used: list[str] = []
    citations: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    context_blocks: list[str] = []

    if scene == "kb_qa":
        kb_source, hits = await _search_kb(row_map["weknora"], question)
        tools_used.append(kb_source)
        citations = hits
        context_blocks.append(
            "检索到的消防标准与企业知识片段：\\n"
            + "\\n".join(f"- 【{h['doc']}】{h['summary']}" for h in hits)
        )
    elif scene in ("biz_data", "codex_analysis"):
        tools_used, tables = await _collect_biz_tables(db, question, selected_tools)
        anonymize = data_zone == "yellow_summary" and effective_provider in ("deepseek", "qwen")
        if tables:
            context_blocks.append(
                _build_llm_context_from_tables(tables, anonymize_for_external=anonymize)
            )

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\\n\\n".join(context_blocks) + f"\\n\\n用户问题：{question}"

    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
    )""",
        """    tools_used: list[str] = []
    citations: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    context_blocks: list[str] = []
    trace: list[dict[str, Any]] = [
        {
            "stage": "firewall",
            "label": "路由与密级校验",
            "status": "warn" if firewall_note else "ok",
            "duration_ms": 0,
            "detail": (
                firewall_note
                if firewall_note
                else f"密级={data_zone}，目标通道={effective_provider}"
            ),
        }
    ]

    t_db = time.monotonic()
    if scene == "kb_qa":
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
            )
    db_ms = int((time.monotonic() - t_db) * 1000)

    system_prompt = (
        "你是上海铁人消防成套设备有限公司的「铁人 AI 原生数据分析 Agent」。"
        "请基于下方真实数据库查询结果或知识片段，直接输出简洁、务实的管理结论、异常点与下一步行动建议，"
        "严禁编造数字。明细表格已在前端页面直接渲染，无需重复抄写整张表。"
    )
    user_prompt = question
    if context_blocks:
        user_prompt = "\\n\\n".join(context_blocks) + f"\\n\\n用户问题：{question}"

    t_llm = time.monotonic()
    reply_text, actual_model, exec_mode = await _call_llm(
        row_map[effective_provider],
        model_override,
        system_prompt,
        user_prompt,
    )
    llm_ms = int((time.monotonic() - t_llm) * 1000)
    llm_status = "ok" if exec_mode == "live" else "warn"
    llm_detail = (
        f"模型 {actual_model} 实时推理成功"
        if exec_mode == "live"
        else (reply_text[:140] if reply_text else f"通道 {effective_provider} 为 Mock 或未就绪，已走规则汇总")
    )
    trace.append(
        {
            "stage": "model",
            "label": f"大模型推理 · {effective_provider}/{actual_model}",
            "status": llm_status,
            "duration_ms": llm_ms,
            "detail": llm_detail,
        }
    )""",
        "run_ai_chat 注入分阶段 trace 与 db_ms/llm_ms 计时",
    )

    patch_file(
        "api/app/services/ai_hub_service.py",
        """    latency_ms = int((time.monotonic() - t0) * 1000)
    await db.execute(
        text(
            \"\"\"
            INSERT INTO sys_ai_audit_logs (
                id, user_id, user_name, department_name, scene, data_zone,
                provider_key, model_name, execution_mode, tools_used_json,
                prompt_preview, response_preview, latency_ms, status
            ) VALUES (
                :id, :user_id, :user_name, :department_name, :scene, :data_zone,
                :provider_key, :model_name, :execution_mode, :tools_used_json,
                :prompt_preview, :response_preview, :latency_ms, 'ok'
            )
            \"\"\"
        ),
        {
            "id": uuid.uuid4().hex,
            "user_id": str(user.get("sub") or "anonymous"),
            "user_name": str(user.get("display_name") or user.get("username") or "员工"),
            "department_name": str(user.get("department_name") or ""),
            "scene": scene,
            "data_zone": data_zone,
            "provider_key": effective_provider,
            "model_name": actual_model,
            "execution_mode": exec_mode,
            "tools_used_json": json.dumps(tools_used, ensure_ascii=False),
            "prompt_preview": question[:200],
            "response_preview": reply_text[:300],
            "latency_ms": latency_ms,
        },
    )
    await db.commit()

    return {
        "reply": reply_text,
        "scene": scene,
        "data_zone": data_zone,
        "provider_key": effective_provider,
        "model_name": actual_model,
        "execution_mode": exec_mode,
        "firewall_note": firewall_note,
        "tools_used": tools_used,
        "citations": citations,
        "tables": tables,
        "latency_ms": latency_ms,
    }""",
        """    latency_ms = int((time.monotonic() - t0) * 1000)
    try:
        async with db.begin_nested():
            await db.execute(
                text(
                    \"\"\"
                    INSERT INTO sys_ai_audit_logs (
                        id, user_id, user_name, department_name, scene, data_zone,
                        provider_key, model_name, execution_mode, tools_used_json,
                        prompt_preview, response_preview, latency_ms, status
                    ) VALUES (
                        :id, :user_id, :user_name, :department_name, :scene, :data_zone,
                        :provider_key, :model_name, :execution_mode, :tools_used_json,
                        :prompt_preview, :response_preview, :latency_ms, 'ok'
                    )
                    \"\"\"
                ),
                {
                    "id": uuid.uuid4().hex,
                    "user_id": str(user.get("sub") or "anonymous"),
                    "user_name": str(user.get("display_name") or user.get("username") or "员工"),
                    "department_name": str(user.get("department_name") or ""),
                    "scene": scene,
                    "data_zone": data_zone,
                    "provider_key": effective_provider,
                    "model_name": actual_model,
                    "execution_mode": exec_mode,
                    "tools_used_json": json.dumps(tools_used, ensure_ascii=False),
                    "prompt_preview": question[:200],
                    "response_preview": reply_text[:300],
                    "latency_ms": latency_ms,
                },
            )
        await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("AI 审计日志落库跳过: %s", exc)
        trace.append(
            {
                "stage": "audit",
                "label": "审计日志落库",
                "status": "warn",
                "duration_ms": 0,
                "detail": f"审计记录跳过：{str(exc).splitlines()[0][:120]}",
            }
        )

    return {
        "reply": reply_text,
        "scene": scene,
        "data_zone": data_zone,
        "provider_key": effective_provider,
        "model_name": actual_model,
        "execution_mode": exec_mode,
        "firewall_note": firewall_note,
        "tools_used": tools_used,
        "citations": citations,
        "tables": tables,
        "latency_ms": latency_ms,
        "timing_ms": {
            "db_ms": db_ms,
            "llm_ms": llm_ms,
            "total_ms": latency_ms,
        },
        "trace": trace,
    }""",
        "保护审计写库并返回 trace 与 timing_ms",
    )

    # 4. 更新 web/src/api/aiHub.ts 类型定义
    patch_file(
        "web/src/api/aiHub.ts",
        """export interface AiChatResponse {
  readonly reply: string;
  readonly scene: AiScene;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: "live" | "mock";
  readonly firewall_note: string | null;
  readonly tools_used: readonly string[];
  readonly citations: readonly { readonly doc: string; readonly summary: string }[];
  readonly tables: readonly BizDataTable[];
  readonly latency_ms: number;
}""",
        """export interface AiTraceStep {
  readonly stage: "firewall" | "data_source" | "model" | "audit";
  readonly label: string;
  readonly status: "ok" | "warn" | "error";
  readonly duration_ms: number;
  readonly detail: string;
}

export interface AiChatResponse {
  readonly reply: string;
  readonly scene: AiScene;
  readonly data_zone: string;
  readonly provider_key: string;
  readonly model_name: string;
  readonly execution_mode: "live" | "mock";
  readonly firewall_note: string | null;
  readonly tools_used: readonly string[];
  readonly citations: readonly { readonly doc: string; readonly summary: string }[];
  readonly tables: readonly BizDataTable[];
  readonly latency_ms: number;
  readonly timing_ms?: {
    readonly db_ms: number;
    readonly llm_ms: number;
    readonly total_ms: number;
  };
  readonly trace?: readonly AiTraceStep[];
}""",
        "AiChatResponse 增加 timing_ms 与 trace 字段",
    )

    # 5. 更新 web/src/pages/ai-hub/index.tsx：实时计时进度卡片 + 对话内报错气泡 + 分阶段耗时诊断条
    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """interface ChatMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly meta?: AiChatResponse;
}""",
        """interface ChatMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly meta?: AiChatResponse;
  readonly isError?: boolean;
}""",
        "ChatMessage 增加 isError 标记",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  const [sending, setSending] = useState(false);""",
        """  const [sending, setSending] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);""",
        "增加实时耗时计时状态 elapsedMs",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """  useEffect(() => {
    void loadOverview(true);
    void loadAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);""",
        """  useEffect(() => {
    void loadOverview(true);
    void loadAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!sending) {
      setElapsedMs(0);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsedMs(Date.now() - started);
    }, 200);
    return () => window.clearInterval(timer);
  }, [sending]);""",
        "增加发送中实时跳秒计时器",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {""",
        """    } catch (err) {
      const msgText = err instanceof Error ? err.message : String(err);
      setBanner(msgText);
      setMessages((prev) => [
        ...prev,
        {
          id: `e_${Date.now()}`,
          role: "assistant",
          text: `请求失败：${msgText}\\n请检查后端终端日志或右上角「模型配置、验证与审计」中的通道连通性。`,
          isError: true,
        },
      ]);
    } finally {""",
        "请求失败时直接在对话区输出错误气泡",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                      className={`rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                        msg.role === "user"
                          ? "max-w-[85%] bg-blue-600 text-white"
                          : "w-full border bg-muted/20 text-foreground"
                      }`}""",
        """                      className={`rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                        msg.role === "user"
                          ? "max-w-[85%] bg-blue-600 text-white"
                          : msg.isError
                            ? "w-full border border-red-200 bg-red-50 text-red-700"
                            : "w-full border bg-muted/20 text-foreground"
                      }`}""",
        "错误气泡红色高亮样式",
    )

    patch_file(
        "web/src/pages/ai-hub/index.tsx",
        """                      {msg.meta && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">
                          <Badge variant="outline" className="text-[10px]">
                            {msg.meta.provider_key} / {msg.meta.model_name}
                          </Badge>
                          <Badge variant="secondary" className="text-[10px]">
                            {msg.meta.execution_mode.toUpperCase()}
                          </Badge>
                          <span>耗时 {msg.meta.latency_ms}ms</span>
                          {msg.meta.tools_used.length > 0 && (
                            <span>
                              已查表：{msg.meta.tools_used.join(", ")}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>""",
        """                      {msg.meta && (
                        <div className="mt-2.5 space-y-1.5 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline" className="text-[10px]">
                              {msg.meta.provider_key} / {msg.meta.model_name}
                            </Badge>
                            <Badge variant="secondary" className="text-[10px]">
                              {msg.meta.execution_mode.toUpperCase()}
                            </Badge>
                            {msg.meta.timing_ms ? (
                              <span className="font-mono">
                                查表 {msg.meta.timing_ms.db_ms}ms · 模型{" "}
                                {(msg.meta.timing_ms.llm_ms / 1000).toFixed(2)}s · 总计{" "}
                                {(msg.meta.timing_ms.total_ms / 1000).toFixed(2)}s
                              </span>
                            ) : (
                              <span>耗时 {msg.meta.latency_ms}ms</span>
                            )}
                            {msg.meta.tools_used.length > 0 && (
                              <span>
                                已查表：{msg.meta.tools_used.join(", ")}
                              </span>
                            )}
                          </div>
                          {msg.meta.trace && msg.meta.trace.length > 0 && (
                            <details
                              open={msg.meta.trace.some((s) => s.status !== "ok")}
                              className="rounded-lg border bg-card/80 px-2.5 py-1.5"
                            >
                              <summary className="cursor-pointer select-none font-medium text-foreground">
                                执行诊断明细（{msg.meta.trace.length} 步
                                {msg.meta.trace.some((s) => s.status === "error")
                                  ? " · 存在异常"
                                  : ""}
                                ）
                              </summary>
                              <div className="mt-1.5 space-y-1">
                                {msg.meta.trace.map((step, sIdx) => (
                                  <div
                                    key={`${step.stage}_${sIdx}`}
                                    className="flex flex-wrap items-center justify-between gap-2 text-[11px]"
                                  >
                                    <span
                                      className={
                                        step.status === "error"
                                          ? "font-medium text-red-600"
                                          : step.status === "warn"
                                            ? "font-medium text-amber-700"
                                            : "text-foreground"
                                      }
                                    >
                                      {step.status === "error"
                                        ? "❌"
                                        : step.status === "warn"
                                          ? "⚠️"
                                          : "✅"}{" "}
                                      {step.label}：{step.detail}
                                    </span>
                                    <span className="font-mono text-[10px] text-muted-foreground">
                                      {step.duration_ms}ms
                                    </span>
                                  </div>
                                ))}
                              </div>
                            </details>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}

              {sending && (
                <div className="flex justify-start">
                  <div className="max-w-[92%] rounded-2xl border bg-blue-50/70 px-3.5 py-2.5 text-xs text-slate-700 dark:bg-blue-950/30 dark:text-slate-200">
                    <div className="flex items-center gap-2 font-medium">
                      <Loader2 className="size-3.5 animate-spin text-blue-600" />
                      <span>
                        正在分析中…（已耗时 {(elapsedMs / 1000).toFixed(1)}s）
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      {elapsedMs < 1500
                        ? "阶段 1/2：正在通过只读通道查询 PostgreSQL 业务台账…"
                        : "阶段 2/2：业务台账已拉取，正在等待大模型（DeepSeek / 千问 / Ollama）生成分析结论，通常需要 3~15 秒…"}
                    </div>
                  </div>
                </div>
              )}
            </div>""",
        "渲染分阶段耗时诊断条与实时执行进度卡片",
    )

    print("\n✅ 修复完成！请执行：")
    print("  cd api && uv run ruff check . && cd ../web && pnpm build")


if __name__ == "__main__":
    main()