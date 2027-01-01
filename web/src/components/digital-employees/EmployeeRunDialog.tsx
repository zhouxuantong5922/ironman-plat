import { CheckCircle2, Clock, Loader2, Play, Sparkles, X } from "lucide-react";
import { useState } from "react";
import {
  type AgentRunItem,
  type DigitalEmployeeItem,
  runDigitalEmployee,
} from "../../api/digitalEmployees";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

export function EmployeeRunDialog({
  employee,
  onClose,
  onCompleted,
}: {
  readonly employee: DigitalEmployeeItem | null;
  readonly onClose: () => void;
  readonly onCompleted: () => Promise<void>;
}) {
  const [projectCode, setProjectCode] = useState("");
  const [prompt, setPrompt] = useState("");
  const [forceDraft, setForceDraft] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AgentRunItem | null>(null);
  const [err, setErr] = useState<string | null>(null);

  if (!employee) return null;

  const handleRun = async () => {
    setRunning(true);
    setErr(null);
    setResult(null);
    try {
      const res = await runDigitalEmployee(employee.code, {
        project_code: projectCode.trim() || undefined,
        prompt: prompt.trim() || undefined,
        force_draft: forceDraft,
      });
      setResult(res);
      await onCompleted();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "试跑失败");
    } finally {
      setRunning(false);
    }
  };

  const highlights = Array.isArray(result?.structured_output?.highlights)
    ? (result?.structured_output?.highlights as string[])
    : [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div
        className="fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-label="数字员工试跑弹窗"
        className="relative z-10 flex max-h-[88vh] w-full max-w-2xl flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="flex items-center gap-2">
            <Sparkles className="size-4 text-blue-600" />
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                一键试跑：{employee.code} · {employee.name}
              </h3>
              <p className="text-[11px] text-muted-foreground">
                {employee.has_deterministic_workflow
                  ? "已激活确定性巡检流 · 留空任务指令即执行标准岗位巡检"
                  : "通用多步只读语义工具引擎 · 严格遵守白名单与行级 RBAC"}
              </p>
            </div>
          </div>
          <Button size="icon-sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">
                目标项目号（可选，如 IM2601；留空自动巡检）
              </label>
              <Input
                value={projectCode}
                onChange={(e) => setProjectCode(e.target.value)}
                placeholder="IM2601"
                className="h-8 font-mono text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-muted-foreground">
                自定义任务指令（可选，留空走标准巡检流）
              </label>
              <Input
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="例如：核查控制柜物料与规范要求"
                className="h-8 text-xs"
              />
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-[11px] text-muted-foreground">
            <input
              type="checkbox"
              checked={forceDraft}
              onChange={(e) => setForceDraft(e.target.checked)}
            />
            <span>无异常时也生成演练草稿（用于测试「生成草稿 → 人工审批确认」闭环）</span>
          </label>

          <div className="flex items-center gap-2">
            <Button size="sm" disabled={running} onClick={() => void handleRun()}>
              {running ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Play className="size-3.5" />
              )}
              {running ? "正在执行只读巡检..." : "立即试跑"}
            </Button>
            {result && (
              <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                <Clock className="size-3" />
                耗时 {result.duration_ms} ms
              </span>
            )}
          </div>

          {err && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-700">
              {err}
            </div>
          )}

          {result && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-border dark:bg-muted/20">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
                  <CheckCircle2 className="size-4 text-emerald-600" />
                  <span>执行完成 · {result.id}</span>
                </div>
                <Badge
                  variant={
                    result.status === "draft_pending_review"
                      ? "default"
                      : "secondary"
                  }
                  data-size="sm"
                >
                  {result.status === "draft_pending_review"
                    ? "已产出草稿 · 待人工审批"
                    : result.status}
                </Badge>
              </div>

              <p className="leading-relaxed text-slate-800 dark:text-foreground">
                {result.output_summary}
              </p>

              {highlights.length > 0 && (
                <ul className="list-disc space-y-1 pl-4 text-[11px] text-slate-700 dark:text-slate-300">
                  {highlights.map((h) => (
                    <li key={h}>{h}</li>
                  ))}
                </ul>
              )}

              <details className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-border dark:bg-background">
                <summary className="cursor-pointer font-semibold text-slate-700 dark:text-foreground">
                  查看结构化 JSON 输出与草稿载荷
                </summary>
                <pre className="mt-2 max-h-60 overflow-auto font-mono text-[10px] leading-relaxed text-slate-700 dark:text-slate-300">
                  {JSON.stringify(
                    {
                      structured_output: result.structured_output,
                      draft_action_type: result.draft_action_type,
                      draft_payload: result.draft_payload,
                    },
                    null,
                    2,
                  )}
                </pre>
              </details>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
