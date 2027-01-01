import { useQuery } from "@tanstack/react-query";
import { Check, Copy, Loader2, Terminal, X } from "lucide-react";
import { useState } from "react";
import { fetchToolSetupSnippet } from "../../api/fdeGateway";
import { Button } from "#components/ui/button";

export function CliSetupSnippetModal({
  toolKey,
  onClose,
}: {
  readonly toolKey: string | null;
  readonly onClose: () => void;
}) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["fde", "tool-snippet", toolKey],
    queryFn: () => fetchToolSetupSnippet(toolKey!),
    enabled: Boolean(toolKey),
  });

  if (!toolKey) return null;

  const copyText = async (key: string, value: string) => {
    await navigator.clipboard.writeText(value);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div
        className="fixed inset-0 bg-slate-900/45 backdrop-blur-[1px]"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-label="CLI 一键配置向导"
        className="relative z-10 flex max-h-[88vh] w-full max-w-2xl flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="flex items-center gap-2">
            <Terminal className="size-4 text-blue-600" />
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                {data?.tool_name ?? toolKey} · 一键受控接入配置
              </h3>
              <p className="text-[11px] text-muted-foreground">
                通过个人 PAT 同时挂载平台只读 MCP 网关与 OpenAI/Anthropic 模型代理
              </p>
            </div>
          </div>
          <Button size="icon-sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
          {isLoading && (
            <div className="flex items-center justify-center gap-2 py-12 text-muted-foreground">
              <Loader2 className="size-4 animate-spin text-blue-600" />
              <span>正在生成配置模板...</span>
            </div>
          )}

          {isError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-700">
              生成失败：{error instanceof Error ? error.message : "未知错误"}
            </div>
          )}

          {data && (
            <>
              <div className="grid gap-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3 sm:grid-cols-3 dark:border-border dark:bg-muted/20">
                <div>
                  <div className="text-[10px] text-muted-foreground">只读 MCP 端点</div>
                  <div className="truncate font-mono text-[11px] font-semibold">
                    {data.mcp_endpoint}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">OpenAI 代理 Base URL</div>
                  <div className="truncate font-mono text-[11px] font-semibold">
                    {data.openai_base_url}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-muted-foreground">Anthropic 代理 Base URL</div>
                  <div className="truncate font-mono text-[11px] font-semibold">
                    {data.anthropic_base_url}
                  </div>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800 dark:text-foreground">
                    1. mcp.json 配置（只读企业“文+数”工具）
                  </span>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => void copyText("mcp", data.mcp_json)}
                  >
                    {copiedKey === "mcp" ? (
                      <Check className="size-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="size-3.5" />
                    )}
                    {copiedKey === "mcp" ? "已复制" : "复制 mcp.json"}
                  </Button>
                </div>
                <pre className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
                  {data.mcp_json}
                </pre>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800 dark:text-foreground">
                    2. 环境变量 / 模型代理配置（.env / Shell）
                  </span>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => void copyText("env", data.env_snippet)}
                  >
                    {copiedKey === "env" ? (
                      <Check className="size-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="size-3.5" />
                    )}
                    {copiedKey === "env" ? "已复制" : "复制环境变量"}
                  </Button>
                </div>
                <pre className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
                  {data.env_snippet}
                </pre>
              </div>

              <div className="space-y-1 rounded-xl border border-blue-100 bg-blue-50/60 p-3 text-[11px] text-slate-700 dark:border-blue-900/50 dark:bg-blue-950/20 dark:text-slate-300">
                <div className="font-bold text-blue-900 dark:text-blue-200">使用说明与安全红线</div>
                <ul className="list-disc space-y-1 pl-4">
                  {data.usage_notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
