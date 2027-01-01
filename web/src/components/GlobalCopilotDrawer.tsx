import {
  ArrowRight,
  Bot,
  Boxes,
  FolderLock,
  Layers,
  Loader2,
  Percent,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { type FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router";
import {
  askGlobalCopilot,
  type CopilotActionType,
  type CopilotAskResponse,
} from "../api/workspace";
import { findMenuItemByPathname } from "../config/menuManifest";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface CopilotMessage {
  readonly id: string;
  readonly role: "user" | "assistant";
  readonly text: string;
  readonly response?: CopilotAskResponse;
}

const QUICK_ACTIONS: readonly {
  readonly action: CopilotActionType;
  readonly label: string;
  readonly icon: typeof Layers;
  readonly needsProject?: boolean;
}[] = [
  { action: "project_federated", label: "项目文数一页通", icon: Layers, needsProject: true },
  { action: "dms_completeness", label: "查 DMS 8项齐套", icon: FolderLock, needsProject: true },
  { action: "margin_attribution", label: "毛利与成本归因", icon: Percent },
  { action: "bom_check", label: "BOM 门禁红灯", icon: ShieldAlert },
  { action: "material_lookup", label: "工程物料查重", icon: Boxes },
];

export function GlobalCopilotDrawer({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}) {
  const location = useLocation();
  const currentMenu = useMemo(
    () => findMenuItemByPathname(location.pathname),
    [location.pathname],
  );

  const detectedContext = useMemo(() => {
    const sp = new URLSearchParams(location.search);
    const pc =
      sp.get("project_code") ||
      sp.get("project") ||
      sp.get("projectCode") ||
      "";
    const mc =
      sp.get("material_code") ||
      sp.get("material") ||
      sp.get("materialCode") ||
      "";
    return {
      projectCode: pc.trim().toUpperCase(),
      materialCode: mc.trim(),
    };
  }, [location.search]);

  const [projectCode, setProjectCode] = useState(detectedContext.projectCode);
  const [materialCode, setMaterialCode] = useState(detectedContext.materialCode);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<readonly CopilotMessage[]>([]);

  useEffect(() => {
    if (detectedContext.projectCode) {
      setProjectCode(detectedContext.projectCode);
    }
    if (detectedContext.materialCode) {
      setMaterialCode(detectedContext.materialCode);
    }
  }, [detectedContext.projectCode, detectedContext.materialCode]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const runAction = async (
    action: CopilotActionType,
    displayPrompt: string,
    questionText = "",
  ) => {
    setLoading(true);
    const uid = `u-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: uid, role: "user", text: displayPrompt },
    ]);
    try {
      const res = await askGlobalCopilot({
        action,
        question: questionText,
        pathname: location.pathname,
        domain_title: currentMenu?.domainTitle ?? currentMenu?.title ?? "当前页面",
        project_code: projectCode.trim() || undefined,
        material_code: materialCode.trim() || undefined,
      });
      if (res.resolved_project_code && !projectCode.trim()) {
        setProjectCode(res.resolved_project_code);
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res.answer,
          response: res,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: err instanceof Error ? err.message : "副驾驶请求失败，请重试",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const q = input.trim();
    if (!q || loading) return;
    setInput("");
    void runAction("ask", q, q);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-900/35 backdrop-blur-[1px]"
        onClick={onClose}
      />

      <aside
        role="dialog"
        aria-label="全局 AI 副驾驶"
        className="relative z-10 flex h-full w-full max-w-xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        {/* 顶栏 */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-gradient-to-r from-blue-50/80 via-white to-indigo-50/70 px-4 py-3.5 dark:border-border dark:from-blue-950/30 dark:via-card dark:to-indigo-950/20">
          <div className="flex items-center gap-2">
            <div className="flex size-8 items-center justify-center rounded-lg bg-blue-600 text-white shadow-xs">
              <Sparkles className="size-4" />
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                  铁人全局 AI 副驾驶
                </h2>
                <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                  Alt+K
                </Badge>
              </div>
              <p className="text-[11px] text-muted-foreground">
                自动感知当前页面 · 统一只读语义层 · 行级 RBAC 与源图防泄露
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1">
            {messages.length > 0 && (
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={() => setMessages([])}
                title="清空本次会话"
              >
                <Trash2 className="size-3.5 text-muted-foreground" />
              </Button>
            )}
            <Button size="icon-sm" variant="ghost" onClick={onClose} aria-label="关闭副驾驶">
              <X className="size-4" />
            </Button>
          </div>
        </div>

        {/* 自动注入页面上下文区 */}
        <div className="space-y-2 border-b border-slate-100 bg-slate-50/80 px-4 py-2.5 text-xs dark:border-border dark:bg-muted/20">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
            <span className="font-semibold text-slate-700 dark:text-foreground">当前页面上下文：</span>
            <Badge variant="secondary" data-size="sm">
              {currentMenu?.title ?? location.pathname}
            </Badge>
            <span className="font-mono text-[10px]">{location.pathname}</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Input
              value={projectCode}
              onChange={(e) => setProjectCode(e.target.value)}
              placeholder="注入项目号（如 IM2601）"
              className="h-7 bg-background font-mono text-[11px]"
            />
            <Input
              value={materialCode}
              onChange={(e) => setMaterialCode(e.target.value)}
              placeholder="注入物料号/关键词（可选）"
              className="h-7 bg-background font-mono text-[11px]"
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {QUICK_ACTIONS.map((qa) => {
              const Icon = qa.icon;
              return (
                <button
                  key={qa.action}
                  type="button"
                  disabled={loading}
                  onClick={() =>
                    void runAction(
                      qa.action,
                      `${qa.label}${projectCode.trim() ? `（${projectCode.trim()}）` : ""}`,
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-blue-200/80 bg-white px-2 py-1 text-[11px] font-medium text-blue-700 transition hover:bg-blue-50 disabled:opacity-50 dark:border-blue-900 dark:bg-background dark:text-blue-300 dark:hover:bg-blue-950/40"
                >
                  <Icon className="size-3" />
                  <span>{qa.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* 对话与结构化结果流 */}
        <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4 text-xs">
          {messages.length === 0 ? (
            <div className="space-y-3 rounded-2xl border border-dashed border-slate-200 bg-slate-50/50 p-5 text-center dark:border-border dark:bg-muted/15">
              <Bot className="mx-auto size-7 text-blue-600" />
              <div className="font-bold text-slate-800 dark:text-foreground">
                随时随地问数、查齐套、做毛利归因
              </div>
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                点击上方任意快捷动作，或直接输入问题（如「查 IM2601 齐套缺口」「看高危 BOM 红灯」「查控制柜物料现存量」）。所有查询自动遵循您的岗位行级 RBAC。
              </p>
              <div className="flex flex-wrap justify-center gap-2 pt-1">
                <Button size="xs" variant="outline" render={<Link to="/ai-hub" />} onClick={onClose}>
                  打开完整 AI 工作台
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  render={<Link to="/digital-employees" />}
                  onClick={onClose}
                >
                  数字员工生成草稿
                </Button>
              </div>
            </div>
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`flex flex-col gap-2 ${
                  m.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 leading-relaxed whitespace-pre-wrap ${
                    m.role === "user"
                      ? "bg-blue-600 text-white"
                      : "border border-slate-200 bg-slate-50/80 text-slate-800 dark:border-border dark:bg-muted/30 dark:text-foreground"
                  }`}
                >
                  {m.text}
                </div>

                {m.response && m.response.tables.length > 0 && (
                  <div className="w-full space-y-2.5">
                    {m.response.tables.map((tbl) => (
                      <div
                        key={tbl.key}
                        className="overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-border dark:bg-background"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/80 px-3 py-2 dark:border-border dark:bg-muted/30">
                          <span className="font-bold text-slate-800 dark:text-foreground">
                            {tbl.title}
                          </span>
                          <Link
                            to={tbl.route_path}
                            onClick={onClose}
                            className="inline-flex items-center gap-0.5 text-[11px] font-medium text-blue-600 hover:underline dark:text-blue-400"
                          >
                            <span>查看详情</span>
                            <ArrowRight className="size-3" />
                          </Link>
                        </div>

                        {tbl.summary_kpis.length > 0 && (
                          <div className="grid grid-cols-2 gap-1.5 border-b border-slate-100 p-2 sm:grid-cols-4 dark:border-border">
                            {tbl.summary_kpis.map((k) => (
                              <div
                                key={k.label}
                                className="rounded-lg bg-slate-50 px-2 py-1 dark:bg-muted/40"
                              >
                                <div className="text-[10px] text-muted-foreground">
                                  {k.label}
                                </div>
                                <div className="truncate font-bold text-foreground">
                                  {k.value}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}

                        {tbl.rows.length > 0 && (
                          <div className="max-h-48 overflow-auto">
                            <table className="w-full border-collapse text-[11px]">
                              <thead>
                                <tr className="border-b border-slate-100 bg-slate-50/60 text-left text-muted-foreground dark:border-border dark:bg-muted/20">
                                  {tbl.columns.map((c) => (
                                    <th key={c} className="px-2.5 py-1.5 font-semibold whitespace-nowrap">
                                      {c}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-100 dark:divide-border">
                                {tbl.rows.slice(0, 8).map((row, idx) => (
                                  <tr key={`${tbl.key}-${idx}`}>
                                    {row.map((cell, ci) => (
                                      <td
                                        key={`${tbl.key}-${idx}-${ci}`}
                                        className="px-2.5 py-1.5 whitespace-nowrap text-slate-700 dark:text-slate-300"
                                      >
                                        {cell}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {m.response && m.response.suggested_links.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {m.response.suggested_links.map((lk) => (
                      <Link
                        key={lk.route + lk.label}
                        to={lk.route}
                        onClick={onClose}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600 hover:border-blue-300 hover:text-blue-700 dark:border-border dark:bg-background dark:text-muted-foreground"
                      >
                        <span>{lk.label}</span>
                        <ArrowRight className="size-2.5" />
                      </Link>
                    ))}
                    <span className="text-[10px] text-muted-foreground">
                      · {m.response.latency_ms}ms
                    </span>
                  </div>
                )}
              </div>
            ))
          )}

          {loading && (
            <div className="flex items-center gap-2 text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin text-blue-600" />
              <span>正在通过统一只读语义层检索实时数据...</span>
            </div>
          )}
        </div>

        {/* 底部输入框 */}
        <form
          onSubmit={handleSubmit}
          className="flex items-center gap-2 border-t border-slate-200 bg-slate-50/70 px-4 py-3 dark:border-border dark:bg-muted/20"
        >
          <Input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="输入问题，如：查 IM2601 齐套缺口与 BOM 异常..."
            className="h-9 flex-1 bg-background text-xs"
            disabled={loading}
          />
          <Button type="submit" size="sm" disabled={loading || !input.trim()}>
            <Send className="size-3.5" />
            发送
          </Button>
        </form>
      </aside>
    </div>
  );
}
