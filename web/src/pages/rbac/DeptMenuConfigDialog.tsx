import {
  AlertCircle,
  Building2,
  Check,
  Loader2,
  RotateCcw,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  type DepartmentTreeItem,
  resetDeptMenuPermissions,
  ROLE_SHORT_LABELS,
  saveDeptMenuPermissions,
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

export interface DeptMenuConfigDialogProps {
  readonly open: boolean;
  readonly dept: DepartmentTreeItem | null;
  readonly initialMenuIds: readonly string[];
  readonly onOpenChange: (open: boolean) => void;
  readonly onSaved: (msg: string) => void;
}

export function DeptMenuConfigDialog({
  open,
  dept,
  initialMenuIds,
  onOpenChange,
  onSaved,
}: DeptMenuConfigDialogProps) {
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set());
  const [showPlanned, setShowPlanned] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setCheckedIds(new Set([...initialMenuIds, "role_home"]));
    setError(null);
    setShowPlanned(false);
  }, [open, initialMenuIds]);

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
    if (!dept) return;
    setSaving(true);
    setError(null);
    try {
      const res = await saveDeptMenuPermissions(
        dept.id,
        Array.from(checkedIds),
      );
      onSaved(res.message);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存钉钉部门菜单失败");
    } finally {
      setSaving(false);
    }
  };

  const handleReset = async () => {
    if (!dept) return;
    setSaving(true);
    setError(null);
    try {
      const res = await resetDeptMenuPermissions(dept.id);
      onSaved(res.message);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "恢复部门继承菜单失败");
    } finally {
      setSaving(false);
    }
  };

  if (!dept) return null;

  const inferredLabel = dept.inferred_role_code
    ? (ROLE_SHORT_LABELS[dept.inferred_role_code] ?? dept.inferred_role_code)
    : "基础公共";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Building2 className="size-4 text-blue-600" />
            配置钉钉部门默认菜单 · {dept.name}
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            钉钉路径：<code>{dept.dept_path}</code>（自动对应部门角色：
            <strong>{inferredLabel}</strong>）。可为该部门（含未单独覆盖的下级小组）精细勾选可见菜单，落库后实时生效。
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs">
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>保存失败</AlertTitle>
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/30 px-3 py-2">
            <div className="flex items-center gap-2">
              <span>
                已勾选可见菜单：<strong>{checkedIds.size}</strong> 项
              </span>
              {dept.has_custom_menus ? (
                <Badge className="bg-blue-600 text-white" data-size="sm">
                  当前为部门单独定制
                </Badge>
              ) : (
                <Badge variant="outline" data-size="sm">
                  当前继承「{inferredLabel}」极简基线
                </Badge>
              )}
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

          <div className="max-h-[50vh] space-y-3 overflow-y-auto pr-1">
            {MENU_DOMAINS.map((dom) => {
              const items = dom.items.filter(
                (it) =>
                  showPlanned ||
                  it.status === "LIVE" ||
                  it.status === "SPLIT" ||
                  checkedIds.has(it.id),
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
                      const st = STATUS_META[it.status];
                      const locked = it.id === "role_home";
                      return (
                        <button
                          key={it.id}
                          type="button"
                          disabled={saving || locked}
                          onClick={() => toggleMenu(it.id)}
                          className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left transition ${
                            checked
                              ? "border-blue-400 bg-blue-50/70 dark:border-blue-700 dark:bg-blue-950/30"
                              : "border-slate-200 bg-background hover:bg-muted/40 dark:border-border"
                          }`}
                        >
                          <span className="flex min-w-0 items-center gap-2">
                            <span
                              className={`inline-flex size-4 shrink-0 items-center justify-center rounded border ${
                                checked
                                  ? "border-blue-600 bg-blue-600 text-white"
                                  : "border-slate-300 bg-white dark:border-slate-600 dark:bg-slate-900"
                              }`}
                            >
                              {checked && <Check className="size-3" />}
                            </span>
                            <span className="truncate font-medium">
                              {it.title}
                            </span>
                          </span>
                          {st.isPlannedGrey && (
                            <span className="shrink-0 text-[10px] text-slate-400">
                              待建设
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <DialogFooter className="flex flex-wrap items-center justify-between gap-2 sm:justify-between">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={saving || !dept.has_custom_menus}
            onClick={() => void handleReset()}
          >
            <RotateCcw className="size-3.5" />
            清除定制（恢复继承）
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
              disabled={saving}
              onClick={() => void handleSave()}
            >
              {saving ? (
                <>
                  <Loader2 className="size-3.5 animate-spin" />
                  保存中...
                </>
              ) : (
                `保存部门菜单 (${checkedIds.size} 项)`
              )}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
