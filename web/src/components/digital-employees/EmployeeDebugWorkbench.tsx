import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bug,
  CheckCircle2,
  Loader2,
  Play,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Wrench,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  type DebugSessionItem,
  type DigitalEmployeeItem,
  type PipelineStepItem,
  type StepTraceItem,
  appendSkillCorrectionApi,
  fetchDebugSessionsApi,
  fetchDefaultStepsApi,
  promoteToEvalCaseApi,
  replayDebugSessionApi,
  runDebugSessionApi,
} from "../../api/digitalEmployees";
import { fetchLlmProviders } from "../../api/fdeGateway";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

const TRACE_STATUS_BADGE: Record<
  string,
  { label: string; className: string }
> = {
  ok: { label: "OK", className: "border-emerald-300 bg-emerald-50 text-emerald-700" },
  mocked: { label: "MOCKED", className: "border-purple-300 bg-purple-50 text-purple-700" },
  cached: { label: "CACHED", className: "border-sky-300 bg-sky-50 text-sky-700" },
  retried_fallback: { label: "RETRIED_FALLBACK", className: "border-amber-300 bg-amber-50 text-amber-800" },
  blocked: { label: "BLOCKED", className: "border-rose-300 bg-rose-50 text-rose-700" },
  skipped: { label: "SKIPPED", className: "border-slate-200 bg-slate-50 text-slate-500" },
  failed: { label: "FAILED", className: "border-rose-300 bg-rose-50 text-rose-700" },
};

export function EmployeeDebugWorkbench({
  employee,
  onCorrected,
}: {
  readonly employee: DigitalEmployeeItem;
  readonly onCorrected: () => Promise<void>;
}) {
  const qc = useQueryClient();

  const { data: sessionsResp } = useQuery({
    queryKey: ["digital-employees", "debug-sessions", employee.code],
    queryFn: () => fetchDebugSessionsApi(employee.code, 10),
  });
  const { data: defaultStepsResp } = useQuery({
    queryKey: ["digital-employees", "default-steps", employee.code],
    queryFn: () => fetchDefaultStepsApi(employee.code),
  });
  const { data: providersResp } = useQuery({
    queryKey: ["fde-gateway", "llm-providers", "llm_chat"],
    queryFn: () => fetchLlmProviders("llm_chat"),
  });

  const [selectedPlanId, setSelectedPlanId] = useState<string>(
    employee.plans[0]?.id ?? "",
  );
  const [projectCode, setProjectCode] = useState("");
  const [providerOverride, setProviderOverride] = useState("");
  const [mockEnabledMap, setMockEnabledMap] = useState<Record<string, boolean>>({});
  const [mockJsonMap, setMockJsonMap] = useState<Record<string, string>>({});

  const [activeSession, setActiveSession] = useState<DebugSessionItem | null>(null);
  const [selectedStepIdx, setSelectedStepIdx] = useState<number>(0);
  const [replayPromptOverride, setReplayPromptOverride] = useState("");
  const [running, setRunning] = useState(false);
  const [replaying, setReplaying] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  // 底部一键矫正状态
  const [correctionRule, setCorrectionRule] = useState("");
  const [correctBusy, setCorrectBusy] = useState(false);
  const [correctMsg, setCorrectMsg] = useState<string | null>(null);

  const sessions = sessionsResp?.items ?? [];
  const chatProviders = (providersResp?.items ?? []).filter((p) => p.enabled);

  useEffect(() => {
    if (!activeSession && sessions.length > 0) {
      setActiveSession(sessions[0]);
      setSelectedStepIdx(0);
    }
  }, [sessions, activeSession]);

  const selectedPlan = employee.plans.find((p) => p.id === selectedPlanId) ?? null;
  const activeSteps: PipelineStepItem[] =
    (activeSession?.steps_config_json as PipelineStepItem[] | undefined) ??
    ((selectedPlan?.steps_json?.length ?? 0) > 0
      ? (selectedPlan!.steps_json as unknown as PipelineStepItem[])
      : (defaultStepsResp?.steps ?? []));

  const buildMockPayload = (): Record<string, unknown> | null => {
    const out: Record<string, unknown> = {};
    for (const [k, on] of Object.entries(mockEnabledMap)) {
      if (!on) continue;
      const raw = mockJsonMap[k] ?? '{"items": []}';
      try {
        out[k] = JSON.parse(raw);
      } catch {
        setErr(`步骤 ${k} 的 Mock JSON 格式不合法，请检查后再运行。`);
        return null;
      }
    }
    return out;
  };

  const handleRunDebug = async () => {
    const mocks = buildMockPayload();
    if (mocks === null) return;
    setRunning(true);
    setErr(null);
    setCorrectMsg(null);
    try {
      const res = await runDebugSessionApi(employee.code, {
        plan_id: selectedPlanId || undefined,
        mode: "full_debug",
        input_payload: projectCode.trim() ? { project_code: projectCode.trim() } : {},
        mock_step_outputs: mocks,
        provider_override: providerOverride || undefined,
      });
      setActiveSession(res);
      setSelectedStepIdx(0);
      await qc.invalidateQueries({
        queryKey: ["digital-employees", "debug-sessions", employee.code],
      });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "白盒调试失败");
    } finally {
      setRunning(false);
    }
  };

  const handleReplayFromSelected = async () => {
    if (!activeSession) return;
    const mocks = buildMockPayload();
    if (mocks === null) return;
    setReplaying(true);
    setErr(null);
    setCorrectMsg(null);
    try {
      const res = await replayDebugSessionApi(activeSession.id, {
        start_from_step_index: selectedStepIdx,
        mock_step_outputs: mocks,
        provider_override: providerOverride || undefined,
        step_prompt_override: replayPromptOverride.trim() || undefined,
      });
      setActiveSession(res);
      await qc.invalidateQueries({
        queryKey: ["digital-employees", "debug-sessions", employee.code],
      });
    } catch (e) {
      setErr(e instanceof Error ? e.message : "断点重放失败");
    } finally {
      setReplaying(false);
    }
  };

  const handleAppendSkillRule = async () => {
    if (!correctionRule.trim()) return;
    setCorrectBusy(true);
    setErr(null);
    setCorrectMsg(null);
    try {
      const res = await appendSkillCorrectionApi(employee.code, correctionRule.trim());
      setCorrectionRule("");
      await onCorrected();
      await qc.invalidateQueries({
        queryKey: ["digital-employees", "revisions", employee.code],
      });
      setCorrectMsg(
        `已追加纠偏规则到 ${res.employee_code} 的 SKILL.md，并自动生成快照 v${res.active_revision_no}。`,
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "追加纠偏规则失败");
    } finally {
      setCorrectBusy(false);
    }
  };

  const handlePromoteSessionToEval = async () => {
    if (!activeSession) return;
    setCorrectBusy(true);
    setErr(null);
    setCorrectMsg(null);
    try {
      const c = await promoteToEvalCaseApi({
        source_type: "debug_session",
        source_id: activeSession.id,
      });
      await qc.invalidateQueries({
        queryKey: ["digital-employees", "eval-cases", employee.code],
      });
      setCorrectMsg(
        `已将调试会话转为永久黄金回归用例「${c.title}」（自动带入工具轨迹断言）。`,
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "转为黄金用例失败");
    } finally {
      setCorrectBusy(false);
    }
  };

  const traces: readonly StepTraceItem[] = activeSession?.step_traces_json ?? [];
  const selectedTrace: StepTraceItem | null =
    traces.find((t) => t.step_index === selectedStepIdx) ?? traces[0] ?? null;

  return (
    <div className="space-y-3.5 text-xs">
      {/* 顶部调试控制栏 */}
      <div className="space-y-2.5 rounded-xl border border-purple-200/80 bg-purple-50/40 p-3 dark:border-purple-900/60 dark:bg-purple-950/20">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
              <Bug className="size-3.5 text-purple-600" />
              <span>内部白盒断点调试器（物理隔离 · 零写草稿队列 · 零发钉钉）</span>
            </div>
            <div className="text-[11px] text-muted-foreground">
              支持离线 Mock 注入、查看每步入参/渲染 Prompt/校验报错，并可从任意步骤断点重放（0 次重复查库）。
            </div>
          </div>
          <Button
            size="xs"
            disabled={running}
            className="bg-purple-600 text-white hover:bg-purple-700"
            onClick={() => void handleRunDebug()}
          >
            {running ? <Loader2 className="size-3 animate-spin" /> : <Play className="size-3" />}
            全链路白盒调试
          </Button>
        </div>

        <div className="grid gap-2 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-[10px] text-muted-foreground">关联计划（可选）</label>
            <select
              value={selectedPlanId}
              onChange={(e) => setSelectedPlanId(e.target.value)}
              className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="">默认 4 步步骤蓝图</option>
              {employee.plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.plan_name} ({p.steps_json.length > 0 ? `${p.steps_json.length} 步` : "默认蓝图"})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[10px] text-muted-foreground">指定项目号（可选）</label>
            <Input
              value={projectCode}
              onChange={(e) => setProjectCode(e.target.value)}
              placeholder="如 IM2601"
              className="h-8 font-mono text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[10px] text-muted-foreground">覆盖模型通道（严守红区路由）</label>
            <select
              value={providerOverride}
              onChange={(e) => setProviderOverride(e.target.value)}
              className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="">沿用默认/步骤配置</option>
              {chatProviders.map((p) => (
                <option key={p.provider_key} value={p.provider_key}>
                  {p.display_name} ({p.data_zone === "red_internal" ? "红区" : "绿区"})
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {err && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          <span>{err}</span>
        </div>
      )}
      {correctMsg && (
        <div className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" />
          <span>{correctMsg}</span>
        </div>
      )}

      {/* 历史会话快切条 */}
      {sessions.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="text-muted-foreground">最近会话：</span>
          {sessions.slice(0, 5).map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => {
                setActiveSession(s);
                setSelectedStepIdx(0);
              }}
              className={`rounded-md border px-2 py-0.5 font-mono text-[10px] transition ${
                activeSession?.id === s.id
                  ? "border-purple-500 bg-purple-600 text-white"
                  : "border-slate-200 bg-white text-slate-600 hover:border-purple-300"
              }`}
            >
              {s.mode === "replay_from_step" ? `重放@S${s.replayed_from_step_index}` : "全链路"}{" "}
              · {s.duration_ms}ms
            </button>
          ))}
        </div>
      )}

      {/* 主白盒透视区域：左步骤时间轴 + 右详情与断点重放 */}
      <div className="grid gap-3 md:grid-cols-12">
        {/* 左列：步骤时间轴 + Mock 注入开关 */}
        <div className="space-y-2 md:col-span-5">
          <div className="font-bold text-slate-700 dark:text-foreground">
            步骤时间轴（点击查看透视 / 勾选注入 Mock）
          </div>
          {activeSteps.map((step, idx) => {
            const tr = traces.find((t) => t.step_index === idx);
            const badge = tr
              ? TRACE_STATUS_BADGE[tr.status] ?? TRACE_STATUS_BADGE.ok
              : null;
            const isSelected = selectedStepIdx === idx;
            const isMockOn = Boolean(mockEnabledMap[step.step_key]);

            return (
              <div
                key={`${step.step_key}-${idx}`}
                className={`rounded-xl border p-2.5 transition ${
                  isSelected
                    ? "border-purple-400 bg-purple-50/50 dark:border-purple-700 dark:bg-purple-950/30"
                    : "border-slate-200 bg-white hover:border-slate-300 dark:border-border dark:bg-card"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setSelectedStepIdx(idx)}
                  className="w-full text-left"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-mono text-[10px] font-bold text-purple-700">
                      S{idx} · {step.step_type}
                    </span>
                    {badge && (
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[9px] font-semibold ${badge.className}`}
                      >
                        {badge.label}
                      </span>
                    )}
                  </div>
                  <div className="mt-0.5 font-semibold text-foreground">{step.title}</div>
                  <div className="mt-0.5 flex items-center justify-between text-[10px] text-muted-foreground">
                    <span className="font-mono">{step.step_key}</span>
                    {tr && <span>{tr.duration_ms}ms</span>}
                  </div>
                </button>

                <div className="mt-2 border-t border-slate-100 pt-1.5 dark:border-border">
                  <label className="inline-flex cursor-pointer items-center gap-1.5 text-[10px] text-slate-600">
                    <input
                      type="checkbox"
                      checked={isMockOn}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setMockEnabledMap((prev) => ({ ...prev, [step.step_key]: checked }));
                        if (checked && !mockJsonMap[step.step_key]) {
                          setMockJsonMap((prev) => ({
                            ...prev,
                            [step.step_key]: JSON.stringify(
                              { items: [{ project_code: "IM2601", margin_pct: 9.5, title: "离线Mock条目" }] },
                              null,
                              2,
                            ),
                          }));
                        }
                      }}
                    />
                    <span>Mock 注入（离线免查库）</span>
                  </label>
                  {isMockOn && (
                    <textarea
                      rows={3}
                      value={mockJsonMap[step.step_key] ?? ""}
                      onChange={(e) =>
                        setMockJsonMap((prev) => ({ ...prev, [step.step_key]: e.target.value }))
                      }
                      className="mt-1 w-full rounded border border-purple-200 bg-white p-1.5 font-mono text-[10px]"
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* 右列：选中步骤白盒透视 + 断点重放 */}
        <div className="space-y-3 md:col-span-7">
          {selectedTrace ? (
            <div className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-3 dark:border-border dark:bg-card">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
                <div>
                  <div className="font-bold text-foreground">
                    步骤 S{selectedTrace.step_index} · {selectedTrace.title}
                  </div>
                  <div className="font-mono text-[10px] text-muted-foreground">
                    key={selectedTrace.step_key} · type={selectedTrace.step_type} · 耗时 {selectedTrace.duration_ms}ms
                    {selectedTrace.retry_count > 0 ? ` · 自纠错重试 ${selectedTrace.retry_count} 次` : ""}
                  </div>
                </div>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={replaying || !activeSession}
                  className="border-purple-300 text-purple-700 hover:bg-purple-50"
                  onClick={() => void handleReplayFromSelected()}
                >
                  {replaying ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <RotateCcw className="size-3" />
                  )}
                  从 S{selectedTrace.step_index} 断点重放
                </Button>
              </div>

              {selectedTrace.step_type === "llm_synthesize" && (
                <div>
                  <label className="mb-1 block text-[10px] text-muted-foreground">
                    断点重放临时覆盖本步指令（不改线上配置，仅验证效果）
                  </label>
                  <Input
                    value={replayPromptOverride}
                    onChange={(e) => setReplayPromptOverride(e.target.value)}
                    placeholder="输入临时的归纳指令后点击上方「断点重放」..."
                    className="h-7 text-xs"
                  />
                </div>
              )}

              {selectedTrace.validation_errors.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-900">
                  <div className="flex items-center gap-1 font-semibold">
                    <ShieldAlert className="size-3.5" />
                    校验/门禁明细：
                  </div>
                  <ul className="mt-1 list-disc pl-4">
                    {selectedTrace.validation_errors.map((ve, i) => (
                      <li key={i}>{ve}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <div className="mb-1 text-[10px] font-semibold text-muted-foreground">
                  入参快照（已脱敏）
                </div>
                <pre className="max-h-28 overflow-auto rounded-lg bg-slate-50 p-2 font-mono text-[10px] dark:bg-muted/30">
                  {JSON.stringify(selectedTrace.input_snapshot, null, 2)}
                </pre>
              </div>

              {selectedTrace.rendered_prompt && (
                <details className="rounded-lg border border-slate-200/80 bg-slate-50/70 p-2">
                  <summary className="cursor-pointer text-[11px] font-semibold text-slate-700">
                    查看完整渲染 Prompt（含 SKILL.md 与 Few-Shot 注入）
                  </summary>
                  <pre className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[10px] leading-relaxed">
                    {selectedTrace.rendered_prompt}
                  </pre>
                </details>
              )}

              <div>
                <div className="mb-1 text-[10px] font-semibold text-muted-foreground">
                  输出快照（超 30 行已自动截断保护）
                </div>
                <pre className="max-h-56 overflow-auto rounded-lg bg-slate-50 p-2 font-mono text-[10px] dark:bg-muted/30">
                  {JSON.stringify(selectedTrace.output_snapshot, null, 2)}
                </pre>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed py-12 text-center text-muted-foreground">
              点击上方「全链路白盒调试」立即查看每步执行轨迹与 Prompt 透视。
            </div>
          )}
        </div>
      </div>

      {/* 底部一键矫正闭环条 */}
      <div className="space-y-2 rounded-xl border border-blue-200/80 bg-blue-50/40 p-3 dark:border-blue-900/60 dark:bg-blue-950/20">
        <div className="flex items-center gap-1.5 font-bold text-blue-900 dark:text-blue-200">
          <Wrench className="size-3.5" />
          <span>调试现场一键矫正闭环</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={correctionRule}
            onChange={(e) => setCorrectionRule(e.target.value)}
            placeholder="输入一条纠偏红线规则，如：输出毛利预警时必须按项目号分组并标注负责人..."
            className="h-8 min-w-[240px] flex-1 bg-white text-xs"
          />
          <Button
            size="xs"
            disabled={correctBusy || !correctionRule.trim()}
            onClick={() => void handleAppendSkillRule()}
          >
            追加规则到 SKILL.md
          </Button>
          <Button
            size="xs"
            variant="outline"
            disabled={correctBusy || !activeSession}
            onClick={() => void handlePromoteSessionToEval()}
          >
            <Sparkles className="size-3" />
            本次调试转为黄金用例
          </Button>
        </div>
      </div>
    </div>
  );
}
