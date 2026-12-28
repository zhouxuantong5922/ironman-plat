import {
  AlertCircle,
  Check,
  Loader2,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  fetchUserMenuOverride,
  resetUserMenuOverride,
  saveUserMenuOverride,
  type UserMenuOverrideDetailResponse,
} from "../../api/rbac";
import { MENU_DOMAINS, STATUS_META } from "../../config/menuManifest";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";

export interface UserMenuOverrideDialogProps {
  readonly open: boolean;
  readonly userId: string | null;
  readonly userName: string;
  readonly onOpenChange: (open: boolean) => void;
  readonly onSaved: (msg: string) => void;
}

export function UserMenuOverrideDialog({
  open,
  userId,
  userName,
  onOpenChange,
  onSaved,
}: UserMenuOverrideDialogProps) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<UserMenuOverrideDetailResponse | null>(
    null,
  );
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set());
  const [remark, setRemark] = useState("");
  const [showPlanned, setShowPlanned] = useState(false);

  useEffect(() => {
    if (!open || !userId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchUserMenuOverride(userId)
      .then((res) => {
        if (cancelled) return;
        setDetail(res);
        setCheckedIds(new Set(res.effective_menu_ids));
        setRemark(res.remark || "");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "加载个人菜单配置失败");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, userId]);

  const baseSet = useMemo(
    () => new Set(detail?.base_menu_ids ?? []),
    [detail?.base_menu_ids],
  );

  const computedGrants = useMemo(
    () => Array.from(checkedIds).filter((id) => !baseSet.has(id)),
    [checkedIds, baseSet],
  );
  const computedRevokes = useMemo(
    () =>
      Array.from(baseSet).filter(
        (id) => id !== "role_home" && !checkedIds.has(id),
      ),
    [checkedIds, baseSet],
  );

  const toggleMenu = (menuId: string) => {
    if (menuId === "role_home") return;
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(menuId)) next.delete(menuId);
      else next.add(menuId);
      return next;
    });
  };

  const handleSave = async () => {
    if (!userId) return;
    setSaving(true);
    setError(null);
    try {
      const res = await saveUserMenuOverride(userId, {
        grantMenuIds: computedGrants,
        revokeMenuIds: computedRevokes,
        remark,
      });
      onSaved(
        `已保存「${res.user_name}」的个人菜单配置（当前可见 ${res.effective_menu_ids.length} 项：特批开放 +${res.grant_menu_ids.length} / 单独屏蔽 -${res.revoke_menu_ids.length}）`,
      );
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存个人菜单特批失败");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    if (!userId) return;
    setSaving(true);
    setError(null);
    try {
      const res = await resetUserMenuOverride(userId);
      onSaved(
        `已清除「${res.user_name}」的个人菜单特批，恢复纯部门默认菜单（${res.effective_menu_ids.length} 项）`,
      );
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "清除个人菜单特批失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <SlidersHorizontal className="size-4 text-blue-600" />
            个人菜单单独配置 · {userName}
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            {detail
              ? `所属钉钉部门：${detail.dept_path || detail.dept_name || "本地账号"}。蓝色为部门默认菜单；勾选其他部门菜单即为该员工「特批开放」，取消勾选部门默认项即为该员工「单独屏蔽」（不影响同部门其他人）。`
              : "正在读取该员工所属部门继承菜单..."}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs">
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>操作失败</AlertTitle>
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          {loading ? (
            <div className="flex items-center justify-center py-12 text-muted-foreground">
              <Loader2 className="mr-2 size-4 animate-spin" />
              正在加载菜单明细...
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/30 px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span>
                    最终可见：<strong>{checkedIds.size}</strong> 项
                  </span>
                  <Badge
                    variant="outline"
                    className="border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300"
                  >
                    特批开放 +{computedGrants.length}
                  </Badge>
                  <Badge
                    variant="outline"
                    className="border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300"
                  >
                    单独屏蔽 -{computedRevokes.length}
                  </Badge>
                </div>
                <label className="flex cursor-pointer items-center gap-1.5 select-none">
                  <input
                    type="checkbox"
                    checked={showPlanned}
                    onChange={(e) => setShowPlanned(e.target.checked)}
                    className="size-3.5 accent-primary"
                  />
                  <span>显示待建设/沙盒菜单</span>
                </label>
              </div>

              <div className="max-h-[48vh] space-y-3 overflow-y-auto pr-1">
                {MENU_DOMAINS.map((dom) => {
                  const items = dom.items.filter(
                    (it) =>
                      showPlanned ||
                      it.status === "LIVE" ||
                      it.status === "SPLIT" ||
                      checkedIds.has(it.id) ||
                      baseSet.has(it.id),
                  );
                  if (items.length === 0) return null;
                  return (
                    <div key={dom.id} className="rounded-xl border p-2.5">
                      <div className="mb-2 flex items-center justify-between">
                        <span className="font-bold text-foreground">
                          {dom.title}
                        </span>
                        <span className="text-[11px] text-muted-foreground">
                          {dom.ysBadge}
                        </span>
                      </div>
                      <div className="grid gap-1.5 sm:grid-cols-2">
                        {items.map((it) => {
                          const checked = checkedIds.has(it.id);
                          const isBase = baseSet.has(it.id);
                          const isGranted = checked && !isBase;
                          const isRevoked = !checked && isBase;
                          const st = STATUS_META[it.status];
                          const locked = it.id === "role_home";

                          return (
                            <button
                              key={it.id}
                              type="button"
                              disabled={saving || locked}
                              onClick={() => toggleMenu(it.id)}
                              className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left transition ${
                                isGranted
                                  ? "border-emerald-400 bg-emerald-50/70 dark:border-emerald-700 dark:bg-emerald-950/30"
                                  : isRevoked
                                    ? "border-rose-300 bg-rose-50/50 opacity-80 dark:border-rose-800 dark:bg-rose-950/20"
                                    : checked
                                      ? "border-blue-300 bg-blue-50/60 dark:border-blue-800 dark:bg-blue-950/25"
                                      : "border-slate-200 bg-background hover:bg-muted/40 dark:border-border"
                              }`}
                            >
                              <span className="flex min-w-0 items-center gap-2">
                                <span
                                  className={`inline-flex size-4 shrink-0 items-center justify-center rounded border ${
                                    checked
                                      ? isGranted
                                        ? "border-emerald-600 bg-emerald-600 text-white"
                                        : "border-blue-600 bg-blue-600 text-white"
                                      : "border-slate-300 bg-white dark:border-slate-600 dark:bg-slate-900"
                                  }`}
                                >
                                  {checked && <Check className="size-3" />}
                                </span>
                                <span className="truncate font-medium">
                                  {it.title}
                                </span>
                              </span>
                              <span className="flex shrink-0 items-center gap-1">
                                {isGranted && (
                                  <span className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                    +特批
                                  </span>
                                )}
                                {isRevoked && (
                                  <span className="rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                    -屏蔽
                                  </span>
                                )}
                                {!isGranted && !isRevoked && isBase && (
                                  <span className="rounded bg-blue-100 px-1.5 py-0.5 text-[10px] text-blue-700 dark:bg-blue-950 dark:text-blue-300">
                                    默认
                                  </span>
                                )}
                                {st.isPlannedGrey && (
                                  <span className="text-[10px] text-slate-400">
                                    待建设
                                  </span>
                                )}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="flex items-center gap-2">
                <span className="shrink-0 text-muted-foreground">特批备注：</span>
                <Input
                  value={remark}
                  onChange={(e) => setRemark(e.target.value)}
                  placeholder="可选，如：跨部门兼管 BOM 审校 / 普通采购员屏蔽毛利看板..."
                  className="h-8 text-xs"
                />
              </div>
            </>
          )}
        </div>

        <DialogFooter className="flex flex-wrap items-center justify-between gap-2 sm:justify-between">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={saving || loading}
            onClick={() => void handleReset()}
          >
            <RotateCcw className="size-3.5" />
            恢复纯部门默认
          </Button>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={saving}
              onClick={() => onOpenChange(false)}
            >
              取消
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={saving || loading}
              onClick={() => void handleSave()}
            >
              {saving ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" />
                  保存中...
                </>
              ) : (
                "保存个人菜单配置"
              )}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
