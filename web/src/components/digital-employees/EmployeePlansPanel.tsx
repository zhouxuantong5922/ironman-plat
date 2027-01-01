import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CalendarClock,
  Layers,
  Loader2,
  Play,
  Plus,
  RotateCcw,
  Save,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import {
  type DigitalEmployeeItem,
  type EmployeePlanItem,
  type PipelineStepItem,
  type PipelineStepType,
  type PlanTriggerMode,
  createEmployeePlan,
  deleteEmployeePlan,
  fetchDefaultStepsApi,
  resetPlanPauseApi,
  runEmployeePlanApi,
  savePlanStepsApi,
  updateEmployeePlan,
} from "../../api/digitalEmployees";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

const WORKFLOW_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "eng_bom_dms_patrol", label: "工程：DMS 8 项齐套 + BOM 门禁巡检" },
  { value: "mkt_receivables_dunning", label: "营销：逾期应收三档催收草稿" },
  { value: "fin_daily_brief", label: "财务：每日业财异常与同步晨报" },
  { value: "pur_kitting_margin_alert", label: "采购：MRP 缺料与低毛利采购预警" },
  { value: "mfg_cert_dossier_check", label: "质量：出厂随行 8 项资料与 3C 核查" },
  { value: "generic_tool_loop", label: "通用：只读工具按需多步分析" },
];

const DEFAULT_WORKFLOW_BY_EMP: Record<string, string> = {
  "DE-ENG-01": "eng_bom_dms_patrol",
  "DE-MKT-01": "mkt_receivables_dunning",
  "DE-FIN-01": "fin_daily_brief",
  "DE-PUR-01": "pur_kitting_margin_alert",
  "DE-MFG-01": "mfg_cert_dossier_check",
};

interface ParamFieldMeta {
  readonly key: string;
  readonly label: string;
  readonly defaultVal: number;
  readonly min: number;
  readonly max: number;
}

const VISUAL_PARAMS_BY_WORKFLOW: Record<string, readonly ParamFieldMeta[]> = {
  mkt_receivables_dunning: [
    { key: "min_overdue_days", label: "最小逾期天数", defaultVal: 1, min: 1, max: 3650 },
    { key: "tier_l2_days", label: "L2 正式催款天数", defaultVal: 30, min: 7, max: 365 },
    { key: "tier_l3_days", label: "L3 升级督办天数", defaultVal: 90, min: 15, max: 730 },
    { key: "top_n", label: "单次草稿上限", defaultVal: 10, min: 1, max: 50 },
  ],
  pur_kitting_margin_alert: [
    { key: "min_margin_pct", label: "低毛利红线 (%)", defaultVal: 15, min: -20, max: 80 },
    { key: "top_n", label: "扫描项目/订单上限", defaultVal: 20, min: 5, max: 100 },
  ],
  eng_bom_dms_patrol: [
    { key: "project_limit", label: "核验项目数上限", defaultVal: 5, min: 1, max: 30 },
    { key: "bom_limit", label: "BOM 红灯采样数", defaultVal: 30, min: 5, max: 100 },
  ],
  fin_daily_brief: [
    { key: "bom_limit", label: "BOM 采样数", defaultVal: 20, min: 5, max: 100 },
    { key: "req_limit", label: "需求池采样数", defaultVal: 10, min: 5, max: 50 },
    { key: "ar_limit", label: "应收采样数", defaultVal: 10, min: 5, max: 50 },
  ],
  mfg_cert_dossier_check: [
    { key: "project_limit", label: "出厂核查项目数", defaultVal: 15, min: 1, max: 50 },
    { key: "cert_warn_days", label: "证书到期预警天数", defaultVal: 60, min: 7, max: 365 },
  ],
};

interface PlanDraftForm {
  plan_name: string;
  workflow_key: string;
  trigger_mode: PlanTriggerMode;
  schedule_cron: string;
  skip_weekends: boolean;
  is_enabled: boolean;
  delivery_channel: string;
  params_text: string;
}

function buildFormFromPlan(plan: EmployeePlanItem): PlanDraftForm {
  const ch = String(plan.delivery_policy_json.channel || "dingtalk");
  return {
    plan_name: plan.plan_name,
    workflow_key: plan.workflow_key,
    trigger_mode: plan.trigger_mode,
    schedule_cron: plan.schedule_cron ?? "",
    skip_weekends: plan.skip_weekends,
    is_enabled: plan.is_enabled,
    delivery_channel: ch,
    params_text: JSON.stringify(plan.params_json ?? {}, null, 2),
  };
}

function safeParseJsonObj(raw: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(raw || "{}");
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
  } catch {
    // ignore
  }
  return null;
}

export function EmployeePlansPanel({
  employee,
  canEdit,
  onChanged,
}: {
  readonly employee: DigitalEmployeeItem;
  readonly canEdit: boolean;
  readonly onChanged: () => Promise<void>;
}) {
  const [editingId, setEditingId] = useState<string | "NEW" | null>(null);
  const [form, setForm] = useState<PlanDraftForm | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(
    null,
  );
  const [stepsPlanId, setStepsPlanId] = useState<string | null>(null);
  const [draftSteps, setDraftSteps] = useState<PipelineStepItem[]>([]);

  const openStepsEditor = (plan: EmployeePlanItem) => {
    if (stepsPlanId === plan.id) {
      setStepsPlanId(null);
      return;
    }
    setStepsPlanId(plan.id);
    setDraftSteps(
      (plan.steps_json as unknown as PipelineStepItem[]).map((s) => ({ ...s })),
    );
    setFeedback(null);
  };

  const handleLoadDefaultBlueprint = async () => {
    setBusyId("load-default-steps");
    setFeedback(null);
    try {
      const resp = await fetchDefaultStepsApi(employee.code);
      setDraftSteps(resp.steps);
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "加载默认步骤蓝图失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleAddStep = (stepType: PipelineStepType) => {
    const idx = draftSteps.length + 1;
    const base: PipelineStepItem =
      stepType === "tool_call"
        ? {
            step_type: "tool_call",
            step_key: `tool_${idx}`,
            title: "调用只读语义工具",
            tool_name: employee.allowed_tools[0] ?? "query_bom_audit",
            args_template: { project_code: "{{input.project_code}}", limit: 20 },
            timeout_sec: 5,
            enabled: true,
          }
        : stepType === "rule_filter"
          ? {
              step_type: "rule_filter",
              step_key: `filter_${idx}`,
              title: "确定性规则过滤",
              source_step_key: draftSteps[draftSteps.length - 1]?.step_key ?? "tool_1",
              items_path: "items",
              rules: [{ field: "title", op: "not_empty" }],
              max_items: 50,
              enabled: true,
            }
          : stepType === "kb_retrieve"
            ? {
                step_type: "kb_retrieve",
                step_key: `kb_${idx}`,
                title: "受控规范库检索",
                query_template: "{{input.project_code}}",
                top_k: 5,
                only_controlled: true,
                enabled: true,
              }
            : stepType === "llm_synthesize"
              ? {
                  step_type: "llm_synthesize",
                  step_key: `synth_${idx}`,
                  title: "结构化归纳与草稿生成",
                  prompt_instruction: "基于上游数据输出结构化结论，严禁编造数据。",
                  output_schema_key: "generic_summary",
                  max_validation_retries: 2,
                  enabled: true,
                }
              : {
                  step_type: "guardrail_check",
                  step_key: `guard_${idx}`,
                  title: "合规与防泄露门禁",
                  forbid_cad_links: true,
                  forbid_secrets: true,
                  forbid_sensitive_price_when_restricted: true,
                  required_fields: ["summary"],
                  enabled: true,
                };
    setDraftSteps((prev) => [...prev, base]);
  };

  const moveStep = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= draftSteps.length) return;
    setDraftSteps((prev) => {
      const next = [...prev];
      const [moved] = next.splice(index, 1);
      next.splice(target, 0, moved);
      return next;
    });
  };

  const handleSaveSteps = async (planId: string) => {
    setBusyId(`save-steps-${planId}`);
    setFeedback(null);
    try {
      await savePlanStepsApi(planId, draftSteps);
      await onChanged();
      setFeedback({
        ok: true,
        msg:
          draftSteps.length === 0
            ? "已清空自定义步骤（该计划将回退使用默认 workflow_key）。"
            : `已保存 ${draftSteps.length} 个声明式步骤并自动生成版本快照。`,
      });
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "保存步骤编排失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const openNew = () => {
    const defaultWf = DEFAULT_WORKFLOW_BY_EMP[employee.code] ?? "generic_tool_loop";
    const meta = VISUAL_PARAMS_BY_WORKFLOW[defaultWf] ?? [];
    const defaultParams: Record<string, number> = {};
    for (const f of meta) defaultParams[f.key] = f.defaultVal;
    setEditingId("NEW");
    setForm({
      plan_name: `${employee.name}专项巡检计划`,
      workflow_key: defaultWf,
      trigger_mode: "cron",
      schedule_cron: "30 9 * * 1-5",
      skip_weekends: true,
      is_enabled: true,
      delivery_channel: "dingtalk",
      params_text: JSON.stringify(defaultParams, null, 2),
    });
    setFeedback(null);
  };

  const openEdit = (plan: EmployeePlanItem) => {
    setEditingId(plan.id);
    setForm(buildFormFromPlan(plan));
    setFeedback(null);
  };

  const updateVisualParam = (key: string, val: number) => {
    if (!form) return;
    const obj = safeParseJsonObj(form.params_text) ?? {};
    obj[key] = val;
    setForm({ ...form, params_text: JSON.stringify(obj, null, 2) });
  };

  const handleSave = async () => {
    if (!form) return;
    const parsedParams = safeParseJsonObj(form.params_text);
    if (!parsedParams) {
      setFeedback({ ok: false, msg: "params_json 必须是合法的 JSON 对象" });
      return;
    }
    setBusyId(editingId ?? "SAVE");
    setFeedback(null);
    try {
      const deliveryPolicy = {
        require_approval: form.delivery_channel !== "workspace_brief",
        channel: form.delivery_channel,
        target_mode: "dept_owner",
      };
      if (editingId === "NEW") {
        await createEmployeePlan(employee.code, {
          plan_name: form.plan_name.trim(),
          workflow_key: form.workflow_key,
          trigger_mode: form.trigger_mode,
          schedule_cron: form.trigger_mode === "cron" ? form.schedule_cron.trim() : null,
          skip_weekends: form.skip_weekends,
          params_json: parsedParams,
          delivery_policy_json: deliveryPolicy,
          is_enabled: form.is_enabled,
        });
      } else if (editingId) {
        await updateEmployeePlan(editingId, {
          plan_name: form.plan_name.trim(),
          workflow_key: form.workflow_key,
          trigger_mode: form.trigger_mode,
          schedule_cron: form.trigger_mode === "cron" ? form.schedule_cron.trim() : null,
          skip_weekends: form.skip_weekends,
          params_json: parsedParams,
          delivery_policy_json: deliveryPolicy,
          is_enabled: form.is_enabled,
        });
      }
      await onChanged();
      setEditingId(null);
      setForm(null);
      setFeedback({ ok: true, msg: "计划配置已保存生效。" });
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "保存计划失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleEnabled = async (plan: EmployeePlanItem) => {
    setBusyId(plan.id);
    setFeedback(null);
    try {
      await updateEmployeePlan(plan.id, { is_enabled: !plan.is_enabled });
      await onChanged();
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "切换状态失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleRunPlan = async (plan: EmployeePlanItem, forceDraft: boolean) => {
    setBusyId(`run-${plan.id}`);
    setFeedback(null);
    try {
      const res = await runEmployeePlanApi(plan.id, { force_draft: forceDraft });
      await onChanged();
      setFeedback({
        ok: true,
        msg: `计划「${plan.plan_name}」已执行完成（状态：${res.status}，耗时 ${res.duration_ms}ms）。`,
      });
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "执行计划失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleResetPause = async (plan: EmployeePlanItem) => {
    setBusyId(plan.id);
    setFeedback(null);
    try {
      await resetPlanPauseApi(plan.id);
      await onChanged();
      setFeedback({ ok: true, msg: `计划「${plan.plan_name}」已解除熔断并重新启用。` });
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "解除熔断失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (plan: EmployeePlanItem) => {
    if (!window.confirm(`确定删除计划「${plan.plan_name}」吗？（历史运行记录会保留）`)) {
      return;
    }
    setBusyId(plan.id);
    setFeedback(null);
    try {
      await deleteEmployeePlan(plan.id);
      await onChanged();
      setFeedback({ ok: true, msg: `已删除计划「${plan.plan_name}」。` });
    } catch (e) {
      setFeedback({
        ok: false,
        msg: e instanceof Error ? e.message : "删除失败",
      });
    } finally {
      setBusyId(null);
    }
  };

  const parsedCurrentParams = form ? safeParseJsonObj(form.params_text) ?? {} : {};
  const visualFields = form ? VISUAL_PARAMS_BY_WORKFLOW[form.workflow_key] ?? [] : [];

  return (
    <div className="space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-bold text-slate-900 dark:text-foreground">
            1 对 N 独立运行计划与可调业务阈值（共 {employee.plans.length} 条）
          </div>
          <div className="text-[11px] text-muted-foreground">
            后台按 CST 15 分钟回溯窗口防漏执行，连续失败 3 次自动熔断暂停，零阻塞用友同步。
          </div>
        </div>
        {canEdit && (
          <Button size="xs" onClick={openNew}>
            <Plus className="size-3" />
            新增计划
          </Button>
        )}
      </div>

      {feedback && (
        <div
          className={`rounded-xl border px-3 py-2 text-xs ${
            feedback.ok
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-700"
          }`}
        >
          {feedback.msg}
        </div>
      )}

      {/* 新增/编辑表单 */}
      {form && (
        <div className="space-y-3 rounded-xl border border-blue-200 bg-blue-50/40 p-3.5 dark:border-blue-900 dark:bg-blue-950/20">
          <div className="font-bold text-blue-900 dark:text-blue-200">
            {editingId === "NEW" ? "新增数字员工独立计划" : "编辑独立计划"}
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">计划名称</label>
              <Input
                value={form.plan_name}
                onChange={(e) => setForm({ ...form, plan_name: e.target.value })}
                className="h-8 text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">绑定工作流</label>
              <select
                value={form.workflow_key}
                onChange={(e) => setForm({ ...form, workflow_key: e.target.value })}
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
              >
                {WORKFLOW_OPTIONS.map((w) => (
                  <option key={w.value} value={w.value}>
                    {w.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">触发模式</label>
              <select
                value={form.trigger_mode}
                onChange={(e) =>
                  setForm({ ...form, trigger_mode: e.target.value as PlanTriggerMode })
                }
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
              >
                <option value="cron">cron（定时错峰巡检）</option>
                <option value="manual">manual（按需手动触发）</option>
                <option value="event">event（事件触发预留）</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">
                CST 5 段 Cron（如 30 8 * * 1-5）
              </label>
              <Input
                disabled={form.trigger_mode !== "cron"}
                value={form.schedule_cron}
                onChange={(e) => setForm({ ...form, schedule_cron: e.target.value })}
                placeholder="30 8 * * 1-5"
                className="h-8 font-mono text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">审批后派发通道</label>
              <select
                value={form.delivery_channel}
                onChange={(e) => setForm({ ...form, delivery_channel: e.target.value })}
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
              >
                <option value="dingtalk">dingtalk（审批通过后按总开关推钉钉卡片）</option>
                <option value="workspace_brief">workspace_brief（仅写入个人工作台晨报卡）</option>
                <option value="workspace_only">workspace_only（仅留存平台草稿记录）</option>
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-4 pt-4">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={form.skip_weekends}
                  onChange={(e) => setForm({ ...form, skip_weekends: e.target.checked })}
                />
                <span>跳过周末</span>
              </label>
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={form.is_enabled}
                  onChange={(e) => setForm({ ...form, is_enabled: e.target.checked })}
                />
                <span>启用计划</span>
              </label>
            </div>
          </div>

          {visualFields.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-border dark:bg-card">
              <div className="mb-2 text-[11px] font-semibold text-slate-700 dark:text-foreground">
                常用业务阈值快捷调节（自动同步至下方 params_json）
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {visualFields.map((f) => {
                  const curVal = Number(parsedCurrentParams[f.key] ?? f.defaultVal);
                  return (
                    <div key={f.key}>
                      <label className="mb-0.5 block text-[10px] text-muted-foreground">
                        {f.label} ({f.key})
                      </label>
                      <Input
                        type="number"
                        min={f.min}
                        max={f.max}
                        value={Number.isFinite(curVal) ? curVal : f.defaultVal}
                        onChange={(e) =>
                          updateVisualParam(f.key, Number(e.target.value) || f.defaultVal)
                        }
                        className="h-7 font-mono text-xs"
                      />
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-[11px] text-muted-foreground">
              params_json（业务阈值高级 JSON）
            </label>
            <textarea
              rows={4}
              value={form.params_text}
              onChange={(e) => setForm({ ...form, params_text: e.target.value })}
              className="w-full rounded-lg border border-input bg-background p-2 font-mono text-[11px]"
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <Button
              size="xs"
              variant="outline"
              onClick={() => {
                setEditingId(null);
                setForm(null);
              }}
            >
              取消
            </Button>
            <Button size="xs" disabled={busyId !== null} onClick={() => void handleSave()}>
              {busyId !== null ? (
                <Loader2 className="size-3 animate-spin" />
              ) : (
                <Save className="size-3" />
              )}
              保存计划
            </Button>
          </div>
        </div>
      )}

      {/* 计划列表 */}
      <div className="space-y-2.5">
        {employee.plans.map((plan) => {
          const isPaused = Boolean(plan.paused_reason);
          const isRunning = busyId === `run-${plan.id}`;
          return (
            <div
              key={plan.id}
              className={`rounded-xl border p-3 ${
                isPaused
                  ? "border-rose-300 bg-rose-50/40 dark:border-rose-900 dark:bg-rose-950/20"
                  : "border-slate-200 bg-white dark:border-border dark:bg-card"
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-bold text-foreground">{plan.plan_name}</span>
                    <Badge
                      variant={plan.is_enabled ? "default" : "secondary"}
                      data-size="sm"
                    >
                      {plan.is_enabled ? "已启用" : "已停用"}
                    </Badge>
                    <Badge variant="outline" data-size="sm" className="font-mono">
                      {plan.trigger_mode === "cron"
                        ? `CRON: ${plan.schedule_cron}`
                        : plan.trigger_mode.toUpperCase()}
                    </Badge>
                    <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                      {plan.workflow_key}
                    </Badge>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted-foreground">
                    <span className="inline-flex items-center gap-1">
                      <CalendarClock className="size-3" />
                      {plan.timezone} · {plan.skip_weekends ? "工作日" : "含周末"}
                    </span>
                    <span>
                      最近执行：{plan.last_run_at ? plan.last_run_at.slice(0, 16).replace("T", " ") : "尚未运行"}
                      {plan.last_run_status ? ` (${plan.last_run_status})` : ""}
                    </span>
                  </div>
                </div>
              </div>

              {isPaused && (
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-800">
                  <span className="inline-flex items-center gap-1.5">
                    <AlertTriangle className="size-3.5 shrink-0" />
                    <span>
                      熔断暂停（连续失败 {plan.consecutive_failures} 次）：{plan.paused_reason}
                    </span>
                  </span>
                  {canEdit && (
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={busyId === plan.id}
                      onClick={() => void handleResetPause(plan)}
                    >
                      <RotateCcw className="size-3" />
                      解除熔断并启用
                    </Button>
                  )}
                </div>
              )}

              {Object.keys(plan.params_json ?? {}).length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                  <span className="text-muted-foreground">业务阈值：</span>
                  {Object.entries(plan.params_json).map(([k, v]) => (
                    <span
                      key={k}
                      className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-slate-700 dark:bg-muted dark:text-foreground"
                    >
                      {k}={String(v)}
                    </span>
                  ))}
                </div>
              )}

              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2 dark:border-border">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    size="xs"
                    disabled={isRunning || !employee.is_enabled}
                    onClick={() => void handleRunPlan(plan, false)}
                  >
                    {isRunning ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <Play className="size-3" />
                    )}
                    按计划试跑
                  </Button>
                  <Button
                    size="xs"
                    variant="outline"
                    disabled={isRunning || !employee.is_enabled}
                    onClick={() => void handleRunPlan(plan, true)}
                  >
                    演练草稿
                  </Button>
                </div>

                {canEdit && (
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="xs"
                      variant={stepsPlanId === plan.id ? "default" : "outline"}
                      onClick={() => openStepsEditor(plan)}
                    >
                      <Layers className="size-3" />
                      步骤编排 ({plan.steps_json.length})
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={busyId === plan.id}
                      onClick={() => void handleToggleEnabled(plan)}
                    >
                      {plan.is_enabled ? "停用" : "启用"}
                    </Button>
                    <Button size="xs" variant="outline" onClick={() => openEdit(plan)}>
                      编辑
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                      disabled={busyId === plan.id}
                      onClick={() => void handleDelete(plan)}
                    >
                      <Trash2 className="size-3" />
                    </Button>
                  </div>
                )}
              </div>

              {/* 声明式步骤编排折叠区 */}
              {stepsPlanId === plan.id && canEdit && (
                <div className="mt-3 space-y-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3 dark:border-indigo-900 dark:bg-indigo-950/20">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-indigo-900 dark:text-indigo-200">
                      声明式步骤编排（为空数组时自动回退默认 workflow_key）
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Button
                        size="xs"
                        variant="outline"
                        disabled={busyId === "load-default-steps"}
                        onClick={() => void handleLoadDefaultBlueprint()}
                      >
                        载入默认蓝图
                      </Button>
                      <Button
                        size="xs"
                        disabled={busyId === `save-steps-${plan.id}`}
                        onClick={() => void handleSaveSteps(plan.id)}
                      >
                        <Save className="size-3" />
                        保存步骤
                      </Button>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1">
                    {(
                      [
                        ["tool_call", "+ 查数工具"],
                        ["rule_filter", "+ 规则过滤"],
                        ["kb_retrieve", "+ 规范检索"],
                        ["llm_synthesize", "+ 模型归纳"],
                        ["guardrail_check", "+ 合规门禁"],
                      ] as const
                    ).map(([st, lbl]) => (
                      <Button
                        key={st}
                        size="xs"
                        variant="outline"
                        className="h-6 px-2 text-[10px]"
                        onClick={() => handleAddStep(st)}
                      >
                        {lbl}
                      </Button>
                    ))}
                  </div>

                  <div className="space-y-1.5">
                    {draftSteps.map((s, idx) => (
                      <div
                        key={`${s.step_key}-${idx}`}
                        className="space-y-1.5 rounded-lg border bg-white p-2 text-[11px] dark:bg-card"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-1.5">
                          <div className="flex items-center gap-1.5">
                            <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                              S{idx} · {s.step_type}
                            </Badge>
                            <Input
                              value={s.title}
                              onChange={(e) =>
                                setDraftSteps((prev) =>
                                  prev.map((item, i) =>
                                    i === idx ? { ...item, title: e.target.value } : item,
                                  ),
                                )
                              }
                              className="h-6 w-44 text-[11px]"
                            />
                            <label className="inline-flex items-center gap-1 text-[10px]">
                              <input
                                type="checkbox"
                                checked={s.enabled}
                                onChange={(e) =>
                                  setDraftSteps((prev) =>
                                    prev.map((item, i) =>
                                      i === idx ? { ...item, enabled: e.target.checked } : item,
                                    ),
                                  )
                                }
                              />
                              <span>启用</span>
                            </label>
                          </div>
                          <div className="flex items-center gap-1">
                            <Button
                              size="xs"
                              variant="ghost"
                              className="h-6 px-1"
                              disabled={idx === 0}
                              onClick={() => moveStep(idx, -1)}
                            >
                              <ArrowUp className="size-3" />
                            </Button>
                            <Button
                              size="xs"
                              variant="ghost"
                              className="h-6 px-1"
                              disabled={idx === draftSteps.length - 1}
                              onClick={() => moveStep(idx, 1)}
                            >
                              <ArrowDown className="size-3" />
                            </Button>
                            <Button
                              size="xs"
                              variant="ghost"
                              className="h-6 px-1 text-rose-600"
                              onClick={() =>
                                setDraftSteps((prev) => prev.filter((_, i) => i !== idx))
                              }
                            >
                              <Trash2 className="size-3" />
                            </Button>
                          </div>
                        </div>
                        {s.step_type === "tool_call" && (
                          <div className="flex items-center gap-2 text-[10px]">
                            <span className="text-muted-foreground">工具：</span>
                            <select
                              value={s.tool_name ?? ""}
                              onChange={(e) =>
                                setDraftSteps((prev) =>
                                  prev.map((item, i) =>
                                    i === idx ? { ...item, tool_name: e.target.value } : item,
                                  ),
                                )
                              }
                              className="h-6 rounded border bg-background px-1.5 font-mono text-[10px]"
                            >
                              {employee.allowed_tools.map((t) => (
                                <option key={t} value={t}>
                                  {t}
                                </option>
                              ))}
                            </select>
                          </div>
                        )}
                        {s.step_type === "llm_synthesize" && (
                          <Input
                            value={s.prompt_instruction ?? ""}
                            onChange={(e) =>
                              setDraftSteps((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? { ...item, prompt_instruction: e.target.value }
                                    : item,
                                ),
                              )
                            }
                            placeholder="本步提示词指令..."
                            className="h-6 text-[10px]"
                          />
                        )}
                      </div>
                    ))}
                    {draftSteps.length === 0 && (
                      <div className="rounded border border-dashed py-3 text-center text-[11px] text-muted-foreground">
                        当前无自定义步骤（将沿用默认确定性工作流），点击「载入默认蓝图」开始可视化编排。
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}

        {employee.plans.length === 0 && (
          <div className="rounded-xl border border-dashed py-8 text-center text-muted-foreground">
            该数字员工尚未配置独立计划，点击右上角「新增计划」创建。
          </div>
        )}
      </div>
    </div>
  );
}
