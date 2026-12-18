import { AlertCircle, Check, Loader2, Lock, ShieldCheck, UserCog } from "lucide-react";
import { useEffect, useState } from "react";
import type { RoleDefinitionItem } from "../../api/rbac";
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

export interface RoleAssignDialogProps {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly title: string;
  readonly subtitle: string;
  readonly roleCatalog: readonly RoleDefinitionItem[];
  readonly initialRoles: readonly string[];
  /** isBatch=true 时展示「覆盖角色」与「追加角色」模式切换 */
  readonly isBatch?: boolean;
  readonly isSelf?: boolean;
  readonly submitting: boolean;
  readonly error: string | null;
  readonly onConfirm: (
    roles: readonly string[],
    mode: "replace" | "add",
  ) => void;
}

export function RoleAssignDialog({
  open,
  onOpenChange,
  title,
  subtitle,
  roleCatalog,
  initialRoles,
  isBatch = false,
  isSelf = false,
  submitting,
  error,
  onConfirm,
}: RoleAssignDialogProps) {
  const [selected, setSelected] = useState<string[]>([]);
  const [batchMode, setBatchMode] = useState<"replace" | "add">("replace");

  useEffect(() => {
    if (open) {
      setSelected(initialRoles.length > 0 ? [...initialRoles] : ["member"]);
      setBatchMode("replace");
    }
  }, [open, initialRoles]);

  const toggleRole = (code: string) => {
    // 防自锁：管理员编辑自己时不允许取消 admin
    if (isSelf && code === "admin" && selected.includes("admin")) {
      return;
    }

    setSelected((prev) => {
      if (prev.includes(code)) {
        const next = prev.filter((r) => r !== code);
        return next.length > 0 ? next : ["member"];
      }
      // 勾选具体业务或管理角色时，自动移除仅作初始占位的 member
      if (code !== "member") {
        return [...prev.filter((r) => r !== "member"), code];
      }
      return ["member"];
    });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <UserCog className="size-4 text-blue-600" />
            {title}
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            {subtitle}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>赋权保存失败</AlertTitle>
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          {isBatch && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs dark:border-border dark:bg-muted/30">
              <span className="font-medium text-slate-700 dark:text-foreground">
                批量写入方式：
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setBatchMode("replace")}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    batchMode === "replace"
                      ? "bg-blue-600 text-white"
                      : "border bg-white text-slate-600 dark:bg-background dark:text-muted-foreground"
                  }`}
                >
                  替换为所选角色
                </button>
                <button
                  type="button"
                  onClick={() => setBatchMode("add")}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    batchMode === "add"
                      ? "bg-blue-600 text-white"
                      : "border bg-white text-slate-600 dark:bg-background dark:text-muted-foreground"
                  }`}
                >
                  在现有角色上追加
                </button>
              </div>
            </div>
          )}

          <div className="grid max-h-[52vh] gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
            {roleCatalog.map((role) => {
              const checked = selected.includes(role.code);
              const lockedSelfAdmin = isSelf && role.code === "admin" && checked;

              return (
                <button
                  key={role.code}
                  type="button"
                  disabled={submitting || lockedSelfAdmin}
                  onClick={() => toggleRole(role.code)}
                  className={`flex flex-col items-start gap-1.5 rounded-xl border p-3 text-left transition ${
                    checked
                      ? "border-blue-500 bg-blue-50/70 ring-1 ring-blue-500/30 dark:border-blue-500 dark:bg-blue-950/35"
                      : "border-slate-200 bg-white hover:bg-slate-50 dark:border-border dark:bg-background dark:hover:bg-muted/40"
                  } ${lockedSelfAdmin ? "cursor-not-allowed opacity-85" : ""}`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-flex size-4 shrink-0 items-center justify-center rounded border ${
                          checked
                            ? "border-blue-600 bg-blue-600 text-white"
                            : "border-slate-300 bg-white dark:border-slate-600 dark:bg-slate-900"
                        }`}
                      >
                        {checked && <Check className="size-3" />}
                      </span>
                      <span className="text-xs font-bold text-slate-900 dark:text-foreground">
                        {role.name}
                      </span>
                    </div>
                    <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                      {role.code}
                    </Badge>
                  </div>

                  <p className="pl-5.5 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                    {role.description}
                  </p>

                  <div className="flex w-full items-center justify-between pl-5.5 pt-0.5 text-[10px]">
                    {role.sensitive_price_access ? (
                      <span className="inline-flex items-center gap-1 font-medium text-emerald-700 dark:text-emerald-400">
                        <ShieldCheck className="size-3" />
                        含毛利 / 敏感底价可见权
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-slate-500">
                        <Lock className="size-3 text-amber-600" />
                        自动隔离采购底价
                      </span>
                    )}
                    <span className="text-slate-400">
                      当前 {role.user_count} 人
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="rounded-lg border border-blue-100 bg-blue-50/50 px-3 py-2 text-[11px] text-slate-600 dark:border-blue-900/50 dark:bg-blue-950/20 dark:text-muted-foreground">
            支持<strong>一人多角色</strong>组合赋权（员工登录后自动合并所拥有角色的全部可见菜单）；单独修改后的角色在后续钉钉通讯录定时同步时<strong>永久保留，不会被覆盖</strong>。
          </div>
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={submitting}
          >
            取消
          </Button>
          <Button
            type="button"
            disabled={submitting || selected.length === 0}
            onClick={() => onConfirm(selected, batchMode)}
          >
            {submitting ? (
              <>
                <Loader2 className="size-4 animate-spin" />
                正在保存权限...
              </>
            ) : (
              `确认保存 (${selected.length} 项角色)`
            )}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
