import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  Plus,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { useState } from "react";
import {
  createMyPat,
  type PatScope,
  useInvalidateFdeQueries,
  useMyPatsQuery,
  useRevokePatMutation,
} from "../../api/fdeGateway";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

export function PatManagerDrawer({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}) {
  const { data: pats, isLoading } = useMyPatsQuery(open);
  const { invalidatePats } = useInvalidateFdeQueries();
  const revokeMutation = useRevokePatMutation();

  const [name, setName] = useState("");
  const [days, setDays] = useState(90);
  const [scopeMcp, setScopeMcp] = useState(true);
  const [scopeLlm, setScopeLlm] = useState(true);
  const [creating, setCreating] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [newPlaintext, setNewPlaintext] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const handleCreate = async () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setErrorMsg("请填写令牌用途名称（如 Cursor-开发机）");
      return;
    }
    const scopes: PatScope[] = [];
    if (scopeMcp) scopes.push("mcp:read");
    if (scopeLlm) scopes.push("llm:proxy");
    if (scopes.length === 0) {
      setErrorMsg("请至少勾选一个 Scope");
      return;
    }
    setCreating(true);
    setErrorMsg(null);
    try {
      const res = await createMyPat({
        name: trimmed,
        scopes,
        expires_in_days: days,
      });
      setNewPlaintext(res.plaintext_token);
      setName("");
      await invalidatePats();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "签发失败");
    } finally {
      setCreating(false);
    }
  };

  const copyToken = async () => {
    if (!newPlaintext) return;
    await navigator.clipboard.writeText(newPlaintext);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
        onClick={onClose}
      />
      <aside
        role="dialog"
        aria-label="个人受控令牌管理"
        className="relative z-10 flex h-full w-full max-w-xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="flex items-center gap-2">
            <KeyRound className="size-4 text-blue-600" />
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                个人受控 API 令牌（PAT）管理
              </h2>
              <p className="text-[11px] text-muted-foreground">
                仅存 SHA-256 哈希 · 自动继承本人行级 RBAC · 钉钉离职同步自动吊销
              </p>
            </div>
          </div>
          <Button size="icon-sm" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {/* 一次性明文展示警告框 */}
          {newPlaintext && (
            <div className="space-y-2 rounded-xl border border-emerald-300 bg-emerald-50 p-3.5 text-xs dark:border-emerald-800 dark:bg-emerald-950/35">
              <div className="flex items-center justify-between gap-2 font-bold text-emerald-900 dark:text-emerald-200">
                <span>新令牌已签发（明文仅展示这一次，关闭后无法再次查看）</span>
                <Button size="xs" variant="outline" onClick={() => void copyToken()}>
                  {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                  {copied ? "已复制" : "复制明文"}
                </Button>
              </div>
              <code className="block break-all rounded-lg border border-emerald-200 bg-white p-2 font-mono text-[11px] text-slate-900 dark:border-emerald-900 dark:bg-background dark:text-foreground">
                {newPlaintext}
              </code>
            </div>
          )}

          {/* 签发表单 */}
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs dark:border-border dark:bg-muted/20">
            <div className="font-bold text-slate-800 dark:text-foreground">
              签发新令牌
            </div>
            <div className="grid gap-2.5 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  令牌名称 / 设备说明
                </label>
                <Input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如：Claude-Code-办公本 / Cursor-工程机"
                  className="h-8 bg-background text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  有效期（天）
                </label>
                <Input
                  type="number"
                  min={1}
                  max={365}
                  value={days}
                  onChange={(e) => setDays(Number(e.target.value) || 90)}
                  className="h-8 bg-background text-xs"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-1.5 font-medium">
                <input
                  type="checkbox"
                  checked={scopeMcp}
                  onChange={(e) => setScopeMcp(e.target.checked)}
                />
                <span>mcp:read（只读企业文+数工具）</span>
              </label>
              <label className="inline-flex items-center gap-1.5 font-medium">
                <input
                  type="checkbox"
                  checked={scopeLlm}
                  onChange={(e) => setScopeLlm(e.target.checked)}
                />
                <span>llm:proxy（OpenAI / Anthropic 统一代理）</span>
              </label>
            </div>

            {errorMsg && (
              <div className="flex items-center gap-1.5 text-rose-600">
                <ShieldAlert className="size-3.5" />
                <span>{errorMsg}</span>
              </div>
            )}

            <Button size="sm" disabled={creating} onClick={() => void handleCreate()}>
              {creating ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Plus className="size-3.5" />
              )}
              立即签发个人 PAT
            </Button>
          </div>

          {/* 已有令牌列表 */}
          <div className="space-y-2">
            <div className="text-xs font-bold text-slate-800 dark:text-foreground">
              我的令牌列表（{pats?.length ?? 0}）
            </div>
            {isLoading ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                正在加载令牌列表...
              </div>
            ) : !pats || pats.length === 0 ? (
              <div className="rounded-xl border border-dashed py-8 text-center text-xs text-muted-foreground">
                尚未签发个人受控令牌，请在上方创建。
              </div>
            ) : (
              <div className="space-y-2">
                {pats.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 p-3 text-xs dark:border-border"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-bold text-foreground">{p.name}</span>
                        <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600 dark:bg-muted dark:text-muted-foreground">
                          {p.token_prefix}…
                        </code>
                        <Badge
                          variant={p.is_active ? "default" : "secondary"}
                          data-size="sm"
                        >
                          {p.is_active ? "生效中" : "已吊销/过期"}
                        </Badge>
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                        <span>Scope: {p.scopes.join(", ")}</span>
                        {p.expires_at && <span>· 到期: {p.expires_at.slice(0, 10)}</span>}
                        {p.last_used_at && (
                          <span>
                            · 最近调用: {p.last_used_at.slice(0, 16).replace("T", " ")}
                            {p.last_used_ip ? ` (${p.last_used_ip})` : ""}
                          </span>
                        )}
                      </div>
                    </div>

                    {p.is_active && (
                      <Button
                        size="xs"
                        variant="outline"
                        className="border-rose-200 text-rose-700 hover:bg-rose-50"
                        disabled={revokeMutation.isPending}
                        onClick={() => revokeMutation.mutate(p.id)}
                      >
                        <Trash2 className="size-3" />
                        吊销
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </aside>
    </div>
  );
}
