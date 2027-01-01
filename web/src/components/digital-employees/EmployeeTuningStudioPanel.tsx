import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Loader2,
  Play,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import {
  type DigitalEmployeeItem,
  type EvalCaseItem,
  type EvalRunItem,
  createEvalCaseApi,
  deleteEvalCaseApi,
  fetchEmployeeDiagnostics,
  fetchEvalCases,
  fetchEvalRuns,
  runGoldenEvalSuiteApi,
  runShadowAbApi,
  updateEvalCaseApi,
} from "../../api/digitalEmployees";
import { fetchLlmProviders } from "../../api/fdeGateway";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

const FEEDBACK_LABEL: Record<string, string> = {
  threshold_too_sensitive: "阈值过敏感",
  data_mismatch: "数据口径偏差",
  missing_item: "关键项遗漏",
  tone_format: "措辞格式需调整",
  hallucination: "疑似不准确",
  other: "其他",
};

const DEFAULT_WF_BY_EMP: Record<string, string> = {
  "DE-ENG-01": "eng_bom_dms_patrol",
  "DE-MKT-01": "mkt_receivables_dunning",
  "DE-FIN-01": "fin_daily_brief",
  "DE-PUR-01": "pur_kitting_margin_alert",
  "DE-MFG-01": "mfg_cert_dossier_check",
};

function safeJsonObj(raw: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(raw || "{}");
    if (v && typeof v === "object" && !Array.isArray(v)) {
      return v as Record<string, unknown>;
    }
  } catch {
    // ignore
  }
  return null;
}

export function EmployeeTuningStudioPanel({
  employee,
  canEdit,
}: {
  readonly employee: DigitalEmployeeItem;
  readonly canEdit: boolean;
}) {
  const qc = useQueryClient();

  const { data: diag, isLoading: diagLoading } = useQuery({
    queryKey: ["digital-employees", "diagnostics", employee.code],
    queryFn: () => fetchEmployeeDiagnostics(employee.code, 30),
  });
  const { data: casesResp, isLoading: casesLoading } = useQuery({
    queryKey: ["digital-employees", "eval-cases", employee.code],
    queryFn: () => fetchEvalCases(employee.code),
  });
  const { data: evalRunsResp } = useQuery({
    queryKey: ["digital-employees", "eval-runs", employee.code],
    queryFn: () => fetchEvalRuns(employee.code, 10),
  });
  const { data: providersResp } = useQuery({
    queryKey: ["fde-gateway", "llm-providers", "llm_chat"],
    queryFn: () => fetchLlmProviders("llm_chat"),
  });

  // Shadow A/B 状态
  const [abProject, setAbProject] = useState("");
  const [abProviderKey, setAbProviderKey] = useState("");
  const [abCandidateSkill, setAbCandidateSkill] = useState("");
  const [abCandidateParams, setAbCandidateParams] = useState("{}");
  const [abForceDraft, setAbForceDraft] = useState(true);
  const [abRunning, setAbRunning] = useState(false);
  const [abResult, setAbResult] = useState<EvalRunItem | null>(null);
  const [abErr, setAbErr] = useState<string | null>(null);

  // Golden Eval 状态
  const [suiteRunning, setSuiteRunning] = useState(false);
  const [suiteResult, setSuiteResult] = useState<EvalRunItem | null>(null);
  const [suiteErr, setSuiteErr] = useState<string | null>(null);
  const [showAddCase, setShowAddCase] = useState(false);
  const [newCaseTitle, setNewCaseTitle] = useState("");
  const [newCaseMustKw, setNewCaseMustKw] = useState("");
  const [newCaseForceDraft, setNewCaseForceDraft] = useState(true);
  const [caseBusyId, setCaseBusyId] = useState<string | null>(null);

  const chatProviders = (providersResp?.items ?? []).filter((p) => p.enabled);
  const evalCases = casesResp?.items ?? [];
  const evalRuns = evalRunsResp?.items ?? [];

  const refreshEvalData = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["digital-employees", "eval-cases", employee.code] }),
      qc.invalidateQueries({ queryKey: ["digital-employees", "eval-runs", employee.code] }),
      qc.invalidateQueries({ queryKey: ["digital-employees", "diagnostics", employee.code] }),
    ]);
  };

  const handleRunShadowAb = async () => {
    const parsedParams = safeJsonObj(abCandidateParams);
    if (!parsedParams) {
      setAbErr("候选 params_json 必须是合法的 JSON 对象");
      return;
    }
    setAbRunning(true);
    setAbErr(null);
    try {
      const res = await runShadowAbApi(employee.code, {
        project_code: abProject.trim() || undefined,
        force_draft: abForceDraft,
        candidate_provider_key: abProviderKey || undefined,
        candidate_skill_markdown: abCandidateSkill.trim() || undefined,
        candidate_params_override: parsedParams,
      });
      setAbResult(res);
      await refreshEvalData();
    } catch (e) {
      setAbErr(e instanceof Error ? e.message : "影子 A/B 试跑失败");
    } finally {
      setAbRunning(false);
    }
  };

  const handleRunGoldenSuite = async () => {
    setSuiteRunning(true);
    setSuiteErr(null);
    try {
      const res = await runGoldenEvalSuiteApi(employee.code, {
        candidate_provider_key: abProviderKey || undefined,
        candidate_skill_markdown: abCandidateSkill.trim() || undefined,
      });
      setSuiteResult(res);
      await refreshEvalData();
    } catch (e) {
      setSuiteErr(e instanceof Error ? e.message : "运行黄金回归评测失败");
    } finally {
      setSuiteRunning(false);
    }
  };

  const handleCreateCase = async () => {
    if (!newCaseTitle.trim()) return;
    setCaseBusyId("NEW");
    setSuiteErr(null);
    try {
      const kws = newCaseMustKw
        .split(/[,，\s]+/)
        .map((x) => x.trim())
        .filter(Boolean);
      await createEvalCaseApi(employee.code, {
        title: newCaseTitle.trim(),
        workflow_key: DEFAULT_WF_BY_EMP[employee.code] ?? "generic_tool_loop",
        input_payload: { force_draft: newCaseForceDraft },
        expected_assertions: {
          expected_status_in: newCaseForceDraft
            ? ["draft_pending_review"]
            : ["completed", "draft_pending_review"],
          ...(kws.length > 0 ? { must_contain_keywords: kws } : {}),
          forbid_cad_links: true,
          must_not_contain_keywords: ["sk-", "BEGIN PRIVATE KEY"],
          max_duration_ms: 15000,
        },
        is_enabled: true,
      });
      setNewCaseTitle("");
      setNewCaseMustKw("");
      setShowAddCase(false);
      await refreshEvalData();
    } catch (e) {
      setSuiteErr(e instanceof Error ? e.message : "新增评测用例失败");
    } finally {
      setCaseBusyId(null);
    }
  };

  const handleToggleCase = async (c: EvalCaseItem) => {
    setCaseBusyId(c.id);
    try {
      await updateEvalCaseApi(c.id, { is_enabled: !c.is_enabled });
      await refreshEvalData();
    } catch (e) {
      setSuiteErr(e instanceof Error ? e.message : "切换用例状态失败");
    } finally {
      setCaseBusyId(null);
    }
  };

  const handleDeleteCase = async (c: EvalCaseItem) => {
    if (!window.confirm(`确定删除评测用例「${c.title}」吗？`)) return;
    setCaseBusyId(c.id);
    try {
      await deleteEvalCaseApi(c.id);
      await refreshEvalData();
    } catch (e) {
      setSuiteErr(e instanceof Error ? e.message : "删除用例失败");
    } finally {
      setCaseBusyId(null);
    }
  };

  const suiteCasesDetail = Array.isArray(suiteResult?.candidate_result_json?.cases)
    ? (suiteResult.candidate_result_json.cases as Array<Record<string, unknown>>)
    : [];

  return (
    <div className="space-y-4 text-xs">
      {/* 1. 30 天岗位质量诊断卡 */}
      <div className="space-y-2.5 rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 dark:border-border dark:bg-muted/20">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
            <Activity className="size-3.5 text-blue-600" />
            <span>近 30 天岗位质量诊断与调优建议</span>
          </div>
          {diag && (
            <span className="font-mono text-[11px] text-muted-foreground">
              运行 {diag.total_runs} 次 · 平均耗时 {diag.avg_duration_ms}ms
            </span>
          )}
        </div>

        {diagLoading ? (
          <div className="flex items-center gap-1.5 py-2 text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" />
            <span>正在聚合近 30 天审批反馈...</span>
          </div>
        ) : diag ? (
          <>
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-lg border bg-white p-2 dark:bg-card">
                <div className="text-[10px] text-muted-foreground">首次直接采纳</div>
                <div className="font-mono text-sm font-bold text-emerald-700">
                  {diag.approved_rate}% ({diag.approved_count})
                </div>
              </div>
              <div className="rounded-lg border bg-white p-2 dark:bg-card">
                <div className="text-[10px] text-muted-foreground">改稿后采纳</div>
                <div className="font-mono text-sm font-bold text-blue-700">
                  {diag.edited_rate}% ({diag.edited_count})
                </div>
              </div>
              <div className="rounded-lg border bg-white p-2 dark:bg-card">
                <div className="text-[10px] text-muted-foreground">驳回率</div>
                <div className="font-mono text-sm font-bold text-rose-700">
                  {diag.rejected_rate}% ({diag.rejected_count})
                </div>
              </div>
            </div>

            {Object.keys(diag.feedback_tag_counts).length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="text-muted-foreground">驳回原因分布：</span>
                {Object.entries(diag.feedback_tag_counts).map(([tag, cnt]) => (
                  <Badge key={tag} variant="secondary" data-size="sm">
                    {FEEDBACK_LABEL[tag] ?? tag}: {cnt}
                  </Badge>
                ))}
              </div>
            )}

            <div className="space-y-1.5">
              {diag.recommendations.map((rec) => (
                <div
                  key={rec.code}
                  className={`rounded-lg border px-2.5 py-2 text-[11px] ${
                    rec.level === "action"
                      ? "border-amber-200 bg-amber-50/80 text-amber-900"
                      : rec.level === "warn"
                        ? "border-rose-200 bg-rose-50/70 text-rose-900"
                        : "border-emerald-200 bg-emerald-50/60 text-emerald-900"
                  }`}
                >
                  <div className="font-semibold">{rec.title}</div>
                  <div className="mt-0.5 opacity-90">{rec.detail}</div>
                </div>
              ))}
            </div>
          </>
        ) : null}
      </div>

      {/* 2. 影子 A/B 对比试跑（纯内存隔离） */}
      <div className="space-y-3 rounded-xl border border-indigo-200/80 bg-white p-3.5 dark:border-indigo-900/60 dark:bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
              <FlaskConical className="size-3.5 text-indigo-600" />
              <span>影子 A/B 对比试跑（隔离演练 · 零写草稿队列 · 零发钉钉）</span>
            </div>
            <div className="text-[11px] text-muted-foreground">
              同输入对比「线上基线 v{employee.active_revision_no}」与「候选提示词 / 阈值 / 候选模型通道」，严守红区路由策略。
            </div>
          </div>
          {canEdit && (
            <Button size="xs" disabled={abRunning} onClick={() => void handleRunShadowAb()}>
              {abRunning ? (
                <Loader2 className="size-3 animate-spin" />
              ) : (
                <Play className="size-3" />
              )}
              运行影子 A/B
            </Button>
          )}
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">
              候选模型通道（留空沿用默认路由；支持对比 DeepSeek / 局域网 Ollama / Strata）
            </label>
            <select
              disabled={!canEdit}
              value={abProviderKey}
              onChange={(e) => setAbProviderKey(e.target.value)}
              className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="">默认按岗位密级策略自动选路</option>
              {chatProviders.map((p) => (
                <option key={p.provider_key} value={p.provider_key}>
                  {p.display_name} ({p.provider_key} · {p.data_zone === "red_internal" ? "红区内网" : "绿区外网"} · {p.mode.toUpperCase()})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">
              指定项目号（可选，如 IM2601）
            </label>
            <div className="flex items-center gap-2">
              <Input
                disabled={!canEdit}
                value={abProject}
                onChange={(e) => setAbProject(e.target.value)}
                placeholder="留空扫描默认活跃项目"
                className="h-8 font-mono text-xs"
              />
              <label className="inline-flex shrink-0 items-center gap-1 text-[11px]">
                <input
                  type="checkbox"
                  disabled={!canEdit}
                  checked={abForceDraft}
                  onChange={(e) => setAbForceDraft(e.target.checked)}
                />
                <span>强制出草稿</span>
              </label>
            </div>
          </div>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">
              候选 SKILL.md 草稿（留空复用线上版本）
            </label>
            <textarea
              disabled={!canEdit}
              rows={3}
              value={abCandidateSkill}
              onChange={(e) => setAbCandidateSkill(e.target.value)}
              placeholder="在此粘贴临时候选提示词，验证满意后再保存上线..."
              className="w-full rounded-lg border border-input bg-background p-2 font-mono text-[11px]"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">
              候选 params_json 覆盖（如 {"{\"min_margin_pct\": 12}"}）
            </label>
            <textarea
              disabled={!canEdit}
              rows={3}
              value={abCandidateParams}
              onChange={(e) => setAbCandidateParams(e.target.value)}
              className="w-full rounded-lg border border-input bg-background p-2 font-mono text-[11px]"
            />
          </div>
        </div>

        {abErr && (
          <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
            <span>{abErr}</span>
          </div>
        )}

        {abResult && (
          <div className="grid gap-2.5 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-2.5 dark:border-border dark:bg-muted/20">
              <div className="mb-1 flex items-center justify-between">
                <span className="font-bold text-slate-700 dark:text-foreground">
                  A · 线上基线 (v{String(abResult.baseline_config_json.active_revision_no ?? employee.active_revision_no)})
                </span>
                <Badge variant="outline" data-size="sm">
                  {String(abResult.baseline_result_json.provider_key ?? "deterministic")} ·{" "}
                  {String(abResult.baseline_result_json.duration_ms ?? 0)}ms
                </Badge>
              </div>
              <p className="text-[11px] leading-relaxed text-slate-700 dark:text-slate-200">
                {String(abResult.baseline_result_json.output_summary ?? "")}
              </p>
            </div>
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-2.5 dark:border-indigo-900 dark:bg-indigo-950/20">
              <div className="mb-1 flex items-center justify-between">
                <span className="font-bold text-indigo-900 dark:text-indigo-200">
                  B · 候选配置
                  {abResult.candidate_result_json.execution_mode === "dev_cloud_fallback"
                    ? " (dev_cloud_fallback)"
                    : ""}
                </span>
                <Badge variant="default" data-size="sm">
                  {String(abResult.candidate_result_json.provider_key ?? "deterministic")} ·{" "}
                  {String(abResult.candidate_result_json.duration_ms ?? 0)}ms
                </Badge>
              </div>
              <p className="text-[11px] leading-relaxed text-slate-800 dark:text-slate-100">
                {String(abResult.candidate_result_json.output_summary ?? "")}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* 3. 岗位黄金回归评测套件 */}
      <div className="space-y-3 rounded-xl border border-emerald-200/80 bg-white p-3.5 dark:border-emerald-900/60 dark:bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
              <ShieldCheck className="size-3.5 text-emerald-600" />
              <span>岗位黄金回归评测用例（共 {evalCases.length} 条）</span>
            </div>
            <div className="text-[11px] text-muted-foreground">
              确定性校验状态、关键词口径、禁 .DWG/.SLDPRT 泄露与响应耗时，改提示词或切模型前一键回归验证。
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            {canEdit && (
              <>
                <Button size="xs" variant="outline" onClick={() => setShowAddCase((v) => !v)}>
                  <Plus className="size-3" />
                  新增用例
                </Button>
                <Button
                  size="xs"
                  disabled={suiteRunning || evalCases.filter((c) => c.is_enabled).length === 0}
                  className="bg-emerald-600 text-white hover:bg-emerald-700"
                  onClick={() => void handleRunGoldenSuite()}
                >
                  {suiteRunning ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <Sparkles className="size-3" />
                  )}
                  跑回归评测
                </Button>
              </>
            )}
          </div>
        </div>

        {showAddCase && canEdit && (
          <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50/40 p-2.5">
            <div className="grid gap-2 sm:grid-cols-2">
              <Input
                value={newCaseTitle}
                onChange={(e) => setNewCaseTitle(e.target.value)}
                placeholder="用例标题，如：工程整改草稿关键词回归"
                className="h-8 text-xs"
              />
              <Input
                value={newCaseMustKw}
                onChange={(e) => setNewCaseMustKw(e.target.value)}
                placeholder="必含关键词（逗号分隔，可选）"
                className="h-8 text-xs"
              />
            </div>
            <div className="flex items-center justify-between">
              <label className="inline-flex items-center gap-1.5 text-[11px]">
                <input
                  type="checkbox"
                  checked={newCaseForceDraft}
                  onChange={(e) => setNewCaseForceDraft(e.target.checked)}
                />
                <span>force_draft=true（确保空库可校验草稿结构）</span>
              </label>
              <div className="flex gap-1.5">
                <Button size="xs" variant="outline" onClick={() => setShowAddCase(false)}>
                  取消
                </Button>
                <Button
                  size="xs"
                  disabled={!newCaseTitle.trim() || caseBusyId === "NEW"}
                  onClick={() => void handleCreateCase()}
                >
                  保存用例
                </Button>
              </div>
            </div>
          </div>
        )}

        {suiteErr && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            {suiteErr}
          </div>
        )}

        {suiteResult && (
          <div className="space-y-2 rounded-xl border border-emerald-300 bg-emerald-50/60 p-3 dark:border-emerald-900 dark:bg-emerald-950/20">
            <div className="flex items-center justify-between">
              <span className="font-bold text-emerald-900 dark:text-emerald-200">
                本次回归通过率：{suiteResult.pass_rate_pct}%（{suiteResult.passed_count} / {suiteResult.total_count}）
              </span>
              <span className="font-mono text-[11px] text-emerald-800 dark:text-emerald-300">
                总耗时 {suiteResult.duration_ms}ms
              </span>
            </div>
            <div className="space-y-1.5">
              {suiteCasesDetail.map((item) => {
                const passed = Boolean(item.passed);
                const checks = Array.isArray(item.checks)
                  ? (item.checks as Array<Record<string, unknown>>)
                  : [];
                return (
                  <div
                    key={String(item.case_id)}
                    className="rounded-lg border bg-white/90 p-2 text-[11px] dark:bg-card"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold">
                        {passed ? (
                          <CheckCircle2 className="size-3.5 text-emerald-600" />
                        ) : (
                          <XCircle className="size-3.5 text-rose-600" />
                        )}
                        {String(item.title)}
                      </span>
                      <Badge variant={passed ? "default" : "destructive"} data-size="sm">
                        {String(item.score ?? 0)} 分
                      </Badge>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {checks.map((ck, idx) => (
                        <span
                          key={`${String(ck.rule)}-${idx}`}
                          className={`rounded px-1.5 py-0.5 text-[10px] ${
                            ck.passed
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-rose-50 text-rose-700"
                          }`}
                        >
                          {ck.passed ? "✓" : "✗"} {String(ck.detail)}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {casesLoading ? (
          <div className="py-3 text-muted-foreground">正在加载评测用例...</div>
        ) : (
          <div className="space-y-1.5">
            {evalCases.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-2.5 py-2 dark:border-border"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-foreground">{c.title}</span>
                    <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                      {c.workflow_key}
                    </Badge>
                    {c.last_eval_passed !== null && (
                      <Badge
                        variant={c.last_eval_passed ? "default" : "destructive"}
                        data-size="sm"
                      >
                        {c.last_eval_passed ? `上次通过 (${c.last_eval_score}%)` : `上次失败 (${c.last_eval_score}%)`}
                      </Badge>
                    )}
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                    {c.case_key}
                  </div>
                </div>
                {canEdit && (
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={caseBusyId === c.id}
                      onClick={() => void handleToggleCase(c)}
                    >
                      {c.is_enabled ? "停用" : "启用"}
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      className="text-rose-600 hover:bg-rose-50"
                      disabled={caseBusyId === c.id}
                      onClick={() => void handleDeleteCase(c)}
                    >
                      <Trash2 className="size-3" />
                    </Button>
                  </div>
                )}
              </div>
            ))}
            {evalCases.length === 0 && (
              <div className="rounded-lg border border-dashed py-4 text-center text-muted-foreground">
                该岗位暂无黄金评测用例，点击「新增用例」创建。
              </div>
            )}
          </div>
        )}

        {evalRuns.length > 0 && (
          <details className="rounded-lg border border-slate-200/80 bg-slate-50/60 p-2 text-[11px] dark:border-border dark:bg-muted/20">
            <summary className="cursor-pointer font-semibold text-slate-700 dark:text-foreground">
              最近影子 A/B 与黄金评测历史（{evalRuns.length} 条）
            </summary>
            <div className="mt-2 space-y-1">
              {evalRuns.map((er) => (
                <div
                  key={er.id}
                  className="flex items-center justify-between gap-2 rounded bg-white px-2 py-1 dark:bg-card"
                >
                  <div className="flex items-center gap-1.5">
                    <Badge variant="outline" data-size="sm">
                      {er.run_mode === "shadow_ab" ? "Shadow A/B" : "黄金评测"}
                    </Badge>
                    <span className="font-mono">
                      通过 {er.passed_count}/{er.total_count} ({er.pass_rate_pct}%)
                    </span>
                  </div>
                  <span className="font-mono text-[10px] text-muted-foreground">
                    {er.duration_ms}ms · {er.created_at.slice(0, 16).replace("T", " ")}
                  </span>
                </div>
              ))}
            </div>
          </details>
        )}
      </div>
    </div>
  );
}
