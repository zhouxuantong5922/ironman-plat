import { Loader2, Save, Settings2, Shield, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  type CapabilityLevel,
  type DigitalEmployeeItem,
  type ModelPolicy,
  type ToolCatalogOption,
  updateDigitalEmployee,
} from "../../api/digitalEmployees";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

export function EmployeeConfigDrawer({
  employee,
  availableTools,
  canEdit,
  onClose,
  onSaved,
}: {
  readonly employee: DigitalEmployeeItem | null;
  readonly availableTools: readonly ToolCatalogOption[];
  readonly canEdit: boolean;
  readonly onClose: () => void;
  readonly onSaved: () => Promise<void>;
}) {
  const [skillMd, setSkillMd] = useState("");
  const [tools, setTools] = useState<string[]>([]);
  const [modelPolicy, setModelPolicy] = useState<ModelPolicy>("local_only");
  const [currentLevel, setCurrentLevel] = useState<CapabilityLevel>("L1");
  const [targetLevel, setTargetLevel] = useState<CapabilityLevel>("L3");
  const [cron, setCron] = useState("");
  const [maxSteps, setMaxSteps] = useState(6);
  const [maxTokens, setMaxTokens] = useState(4096);
  const [isEnabled, setIsEnabled] = useState(true);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!employee) return;
    setSkillMd(employee.skill_markdown);
    setTools([...employee.allowed_tools]);
    setModelPolicy(employee.model_policy);
    setCurrentLevel(employee.current_level);
    setTargetLevel(employee.target_level);
    setCron(employee.schedule_cron ?? "");
    setMaxSteps(employee.max_steps);
    setMaxTokens(employee.max_tokens);
    setIsEnabled(employee.is_enabled);
    setErr(null);
  }, [employee]);

  if (!employee) return null;

  const toggleTool = (name: string) => {
    if (!canEdit) return;
    setTools((prev) =>
      prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name],
    );
  };

  const handleSave = async () => {
    setSaving(true);
    setErr(null);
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
      });
      await onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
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
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="flex items-center gap-2">
            <Settings2 className="size-4 text-blue-600" />
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                {employee.code} · {employee.name}（档案与 SKILL.md 配置）
              </h3>
              <p className="text-[11px] text-muted-foreground">
                归属：{employee.department} · 汇报：{employee.report_to}
              </p>
            </div>
          </div>
          <Button size="icon-sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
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
              <label className="mb-1 block text-[11px] text-muted-foreground">巡检 Cron 表达式</label>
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

          {/* SKILL.md 编辑器 */}
          <div className="space-y-1.5">
            <label className="block font-bold text-slate-800 dark:text-foreground">
              SKILL.md / System Prompt（职责边界与安全红线）
            </label>
            <textarea
              disabled={!canEdit}
              rows={7}
              value={skillMd}
              onChange={(e) => setSkillMd(e.target.value)}
              className="w-full rounded-xl border border-input bg-background p-3 font-mono text-xs leading-relaxed focus:border-blue-500 focus:outline-none"
            />
          </div>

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
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3 dark:border-border dark:bg-muted/20">
          <Button size="sm" variant="outline" onClick={onClose}>
            关闭
          </Button>
          {canEdit && (
            <Button size="sm" disabled={saving} onClick={() => void handleSave()}>
              {saving ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Save className="size-3.5" />
              )}
              保存配置
            </Button>
          )}
        </div>
      </aside>
    </div>
  );
}
