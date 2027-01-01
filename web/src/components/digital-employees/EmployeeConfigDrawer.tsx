import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookmarkCheck,
  Bug,
  CalendarClock,
  FlaskConical,
  History,
  Loader2,
  RotateCcw,
  Save,
  Settings2,
  Shield,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  type CapabilityLevel,
  type DigitalEmployeeItem,
  type ModelPolicy,
  type ToolCatalogOption,
  deleteFewShotExampleApi,
  fetchEmployeeRevisions,
  rollbackEmployeeRevisionApi,
  updateDigitalEmployee,
} from "../../api/digitalEmployees";
import { EmployeeDebugWorkbench } from "./EmployeeDebugWorkbench";
import { EmployeePlansPanel } from "./EmployeePlansPanel";
import { EmployeeTuningStudioPanel } from "./EmployeeTuningStudioPanel";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

export type EmployeeDrawerTab = "profile" | "plans" | "tuning" | "debug";

export function EmployeeConfigDrawer({
  employee,
  availableTools,
  canEdit,
  initialTab = "profile",
  onClose,
  onSaved,
}: {
  readonly employee: DigitalEmployeeItem | null;
  readonly availableTools: readonly ToolCatalogOption[];
  readonly canEdit: boolean;
  readonly initialTab?: EmployeeDrawerTab;
  readonly onClose: () => void;
  readonly onSaved: () => Promise<void>;
}) {
  const qc = useQueryClient();
  const [drawerTab, setDrawerTab] = useState<EmployeeDrawerTab>(initialTab);
  const [skillMd, setSkillMd] = useState("");
  const [tools, setTools] = useState<string[]>([]);
  const [modelPolicy, setModelPolicy] = useState<ModelPolicy>("local_only");
  const [currentLevel, setCurrentLevel] = useState<CapabilityLevel>("L1");
  const [targetLevel, setTargetLevel] = useState<CapabilityLevel>("L3");
  const [cron, setCron] = useState("");
  const [maxSteps, setMaxSteps] = useState(6);
  const [maxTokens, setMaxTokens] = useState(4096);
  const [isEnabled, setIsEnabled] = useState(true);
  const [changeNote, setChangeNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [revBusy, setRevBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const { data: revResp } = useQuery({
    queryKey: ["digital-employees", "revisions", employee?.code ?? ""],
    queryFn: () => fetchEmployeeRevisions(employee!.code),
    enabled: Boolean(employee?.code),
  });

  useEffect(() => {
    if (!employee) return;
    setDrawerTab(initialTab);
    setSkillMd(employee.skill_markdown);
    setTools([...employee.allowed_tools]);
    setModelPolicy(employee.model_policy);
    setCurrentLevel(employee.current_level);
    setTargetLevel(employee.target_level);
    setCron(employee.schedule_cron ?? "");
    setMaxSteps(employee.max_steps);
    setMaxTokens(employee.max_tokens);
    setIsEnabled(employee.is_enabled);
    setChangeNote("");
    setErr(null);
    setNotice(null);
  }, [employee, initialTab]);

  if (!employee) return null;

  const revisions = revResp?.items ?? [];

  const toggleTool = (name: string) => {
    if (!canEdit) return;
    setTools((prev) =>
      prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name],
    );
  };

  const handleSave = async () => {
    setSaving(true);
    setErr(null);
    setNotice(null);
    try {
      await updateDigitalEmployee(employee.code, {
        skill_markdown: skillMd,
        allowed_tools: tools,
        model_policy: modelPolicy,
        current_level: currentLevel,
        target_level: targetLevel,
        schedule_cron: cron.trim() || null,
        max_steps: maxSteps,
        max_tokens: maxTokens,
        is_enabled: isEnabled,
        change_note: changeNote.trim() || undefined,
      });
      await qc.invalidateQueries({ queryKey: ["digital-employees", "revisions", employee.code] });
      await onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const handleRollback = async (versionNo: number) => {
    if (!window.confirm(`确定将 ${employee.code} 回滚至历史版本 v${versionNo} 吗？（系统会自动保留新审计快照）`)) {
      return;
    }
    setRevBusy(true);
    setErr(null);
    setNotice(null);
    try {
      const updated = await rollbackEmployeeRevisionApi(employee.code, versionNo);
      await qc.invalidateQueries({ queryKey: ["digital-employees", "revisions", employee.code] });
      await onSaved();
      setNotice(`已回滚至 v${versionNo}，当前生效版本更新为 v${updated.active_revision_no}。`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "版本回滚失败");
    } finally {
      setRevBusy(false);
    }
  };

  const handleDeleteFewShot = async (exampleId: string) => {
    setRevBusy(true);
    setErr(null);
    setNotice(null);
    try {
      await deleteFewShotExampleApi(employee.code, exampleId);
      await qc.invalidateQueries({ queryKey: ["digital-employees", "revisions", employee.code] });
      await onSaved();
      setNotice("已移除该 Few-Shot 范例并生成新版本快照。");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "移除范例失败");
    } finally {
      setRevBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-label="数字员工配置抽屉"
        className="relative z-10 flex h-full w-full max-w-3xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="flex items-center gap-2">
            <Settings2 className="size-4 text-blue-600" />
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                  {employee.code} · {employee.name}
                </h3>
                <Badge variant="outline" data-size="sm" className="font-mono">
                  v{employee.active_revision_no}
                </Badge>
              </div>
              <p className="text-[11px] text-muted-foreground">
                归属：{employee.department} · 汇报：{employee.report_to}
              </p>
            </div>
          </div>
          <Button size="icon-sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        {/* 3 Tab 切换 */}
        <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 bg-slate-50/70 px-5 py-2 text-xs dark:border-border dark:bg-muted/20">
          <button
            type="button"
            onClick={() => setDrawerTab("profile")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              drawerTab === "profile"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-muted-foreground"
            }`}
          >
            <Settings2 className="size-3.5" />
            <span>档案与版本 (v{employee.active_revision_no})</span>
          </button>
          <button
            type="button"
            onClick={() => setDrawerTab("plans")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              drawerTab === "plans"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-muted-foreground"
            }`}
          >
            <CalendarClock className="size-3.5" />
            <span>独立计划与阈值 ({employee.plans.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setDrawerTab("tuning")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              drawerTab === "tuning"
                ? "bg-indigo-600 text-white"
                : "text-slate-600 hover:bg-slate-200/60 dark:text-muted-foreground"
            }`}
          >
            <FlaskConical className="size-3.5" />
            <span>调优与评测台</span>
          </button>
          {canEdit && (
            <button
              type="button"
              onClick={() => setDrawerTab("debug")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                drawerTab === "debug"
                  ? "bg-purple-600 text-white"
                  : "text-slate-600 hover:bg-slate-200/60 dark:text-muted-foreground"
              }`}
            >
              <Bug className="size-3.5" />
              <span>内部调试与矫正</span>
            </button>
          )}
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
          {drawerTab === "plans" ? (
            <EmployeePlansPanel
              employee={employee}
              canEdit={canEdit}
              onChanged={onSaved}
            />
          ) : drawerTab === "tuning" ? (
            <EmployeeTuningStudioPanel employee={employee} canEdit={canEdit} />
          ) : drawerTab === "debug" && canEdit ? (
            <EmployeeDebugWorkbench employee={employee} onCorrected={onSaved} />
          ) : (
            <>
              {notice && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                  {notice}
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">当前能力等级</label>
                  <select
                    disabled={!canEdit}
                    value={currentLevel}
                    onChange={(e) => setCurrentLevel(e.target.value as CapabilityLevel)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="L1">L1 知识检索</option>
                    <option value="L2">L2 草稿生成</option>
                    <option value="L3">L3 异常预警防呆</option>
                    <option value="L4">L4 人工确认半自动</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">目标能力等级</label>
                  <select
                    disabled={!canEdit}
                    value={targetLevel}
                    onChange={(e) => setTargetLevel(e.target.value as CapabilityLevel)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="L1">L1</option>
                    <option value="L2">L2</option>
                    <option value="L3">L3</option>
                    <option value="L4">L4</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">模型密级路由策略</label>
                  <select
                    disabled={!canEdit}
                    value={modelPolicy}
                    onChange={(e) => setModelPolicy(e.target.value as ModelPolicy)}
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  >
                    <option value="local_only">local_only（强制红区内网不出网）</option>
                    <option value="masked_cloud">masked_cloud（脱敏后可用云端）</option>
                    <option value="auto">auto（按数据域自动路由）</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">兼容默认 Cron</label>
                  <Input
                    disabled={!canEdit}
                    value={cron}
                    onChange={(e) => setCron(e.target.value)}
                    placeholder="如 30 8 * * 1-5"
                    className="h-8 font-mono text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">最大步数 (max_steps)</label>
                  <Input
                    disabled={!canEdit}
                    type="number"
                    min={1}
                    max={30}
                    value={maxSteps}
                    onChange={(e) => setMaxSteps(Number(e.target.value) || 6)}
                    className="h-8 text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">Token 预算上限</label>
                  <Input
                    disabled={!canEdit}
                    type="number"
                    min={256}
                    max={128000}
                    value={maxTokens}
                    onChange={(e) => setMaxTokens(Number(e.target.value) || 4096)}
                    className="h-8 text-xs"
                  />
                </div>
              </div>

              <label className="inline-flex items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  disabled={!canEdit}
                  checked={isEnabled}
                  onChange={(e) => setIsEnabled(e.target.checked)}
                />
                <span>启用该数字员工（停用后无法触发巡检与试跑）</span>
              </label>

              <div className="space-y-1.5">
                <label className="block font-bold text-slate-800 dark:text-foreground">
                  SKILL.md / System Prompt（职责边界与安全红线）
                </label>
                <textarea
                  disabled={!canEdit}
                  rows={6}
                  value={skillMd}
                  onChange={(e) => setSkillMd(e.target.value)}
                  className="w-full rounded-xl border border-input bg-background p-3 font-mono text-xs leading-relaxed focus:border-blue-500 focus:outline-none"
                />
              </div>

              {canEdit && (
                <div>
                  <label className="mb-1 block text-[11px] text-muted-foreground">
                    本次保存版本说明（保存时自动生成 v{employee.active_revision_no + 1} 快照）
                  </label>
                  <Input
                    value={changeNote}
                    onChange={(e) => setChangeNote(e.target.value)}
                    placeholder="例如：补充了毛利红线话术要求"
                    className="h-8 text-xs"
                  />
                </div>
              )}

              {/* Few-Shot 人工沉淀范例管理 */}
              <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50/60 p-3 dark:border-border dark:bg-muted/20">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-bold text-slate-800 dark:text-foreground">
                    <BookmarkCheck className="size-3.5 text-indigo-600" />
                    已沉淀 Few-Shot 范例（{employee.few_shot_examples.length} / 10，运行时自动注入最近 3 条）
                  </span>
                </div>
                {employee.few_shot_examples.length === 0 ? (
                  <div className="text-[11px] text-muted-foreground">
                    暂无人工定稿范例，可在「全部执行与晨报历史」中对已批准记录点击「沉淀为范例」。
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {employee.few_shot_examples.map((ex, idx) => {
                      const exId = String(ex.id ?? idx);
                      return (
                        <div
                          key={exId}
                          className="flex items-start justify-between gap-2 rounded-lg border bg-white p-2 dark:bg-card"
                        >
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground">
                              {String(ex.title ?? "人工定稿范例")}
                            </div>
                            <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                              {String(ex.approved_output_summary ?? ex.approved_snippet ?? "")}
                            </div>
                          </div>
                          {canEdit && (
                            <Button
                              size="xs"
                              variant="ghost"
                              className="shrink-0 text-rose-600 hover:bg-rose-50"
                              disabled={revBusy}
                              onClick={() => void handleDeleteFewShot(exId)}
                            >
                              <Trash2 className="size-3" />
                            </Button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* 版本历史与一键回滚 */}
              <details className="rounded-xl border border-slate-200 bg-slate-50/50 p-3 dark:border-border dark:bg-muted/20">
                <summary className="flex cursor-pointer items-center gap-1.5 font-bold text-slate-800 dark:text-foreground">
                  <History className="size-3.5 text-blue-600" />
                  <span>配置版本快照历史（共 {revisions.length} 版 · 支持一键回滚）</span>
                </summary>
                <div className="mt-2.5 space-y-1.5">
                  {revisions.map((r) => (
                    <div
                      key={r.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-white px-2.5 py-2 dark:bg-card"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <Badge
                            variant={r.version_no === employee.active_revision_no ? "default" : "outline"}
                            data-size="sm"
                            className="font-mono"
                          >
                            v{r.version_no}
                          </Badge>
                          <span className="font-medium text-foreground">
                            {r.change_note || "配置快照"}
                          </span>
                        </div>
                        <div className="mt-0.5 text-[10px] text-muted-foreground">
                          {r.created_at.slice(0, 19).replace("T", " ")} · 策略 {r.model_policy} · 工具 {r.allowed_tools.length} 个 · 范例 {r.few_shot_examples.length} 条
                        </div>
                      </div>
                      {canEdit && r.version_no !== employee.active_revision_no && (
                        <Button
                          size="xs"
                          variant="outline"
                          disabled={revBusy}
                          onClick={() => void handleRollback(r.version_no)}
                        >
                          <RotateCcw className="size-3" />
                          回滚到此版
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              </details>

              {/* 只读语义工具白名单 */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 font-bold text-slate-800 dark:text-foreground">
                    <Shield className="size-3.5 text-emerald-600" />
                    只读语义工具白名单（已选 {tools.length} / {availableTools.length}）
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    运行时取「工具白名单 ∩ 当前用户 RBAC」交集
                  </span>
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  {availableTools.map((t) => {
                    const checked = tools.includes(t.name);
                    return (
                      <label
                        key={t.name}
                        className={`flex cursor-pointer items-start gap-2 rounded-xl border p-2.5 transition ${
                          checked
                            ? "border-blue-300 bg-blue-50/70 dark:border-blue-800 dark:bg-blue-950/30"
                            : "border-slate-200 hover:bg-slate-50 dark:border-border dark:hover:bg-muted/30"
                        }`}
                      >
                        <input
                          type="checkbox"
                          disabled={!canEdit}
                          checked={checked}
                          onChange={() => toggleTool(t.name)}
                          className="mt-0.5"
                        />
                        <div className="min-w-0">
                          <div className="font-semibold text-foreground">{t.title}</div>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            {t.name}
                          </div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>

              {err && <div className="text-rose-600">{err}</div>}
            </>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3 dark:border-border dark:bg-muted/20">
          <Button size="sm" variant="outline" onClick={onClose}>
            关闭
          </Button>
          {canEdit && drawerTab === "profile" && (
            <Button size="sm" disabled={saving} onClick={() => void handleSave()}>
              {saving ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Save className="size-3.5" />
              )}
              保存档案并生成快照
            </Button>
          )}
        </div>
      </aside>
    </div>
  );
}
