import { AlertCircle, CheckCircle2, KeyRound, Loader2, LogOut } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { changeLocalAdminPassword } from "../../api/auth";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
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
import { Label } from "#components/ui/label";

export interface ChangePasswordDialogProps {
  readonly open: boolean;
  /** forced=true 时（首次登录 must_change_password=true），禁止直接关闭弹窗，必须完成改密或退出登录 */
  readonly forced?: boolean;
  readonly username?: string | null;
  readonly onOpenChange: (nextOpen: boolean) => void;
  readonly onPasswordChanged: () => void;
  readonly onLogout?: () => void;
}

export function ChangePasswordDialog({
  open,
  forced = false,
  username,
  onOpenChange,
  onPasswordChanged,
  onLogout,
}: ChangePasswordDialogProps) {
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setError(null);
      setSuccessMsg(null);
    }
  }, [open]);

  const handleOpenChange = (nextOpen: boolean) => {
    if (forced && !nextOpen) {
      // 强制改密状态下阻止点击遮罩或按 ESC 关闭
      return;
    }
    onOpenChange(nextOpen);
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);

    if (!oldPassword) {
      setError("请输入当前密码");
      return;
    }
    if (newPassword.length < 8) {
      setError("新密码长度不得少于 8 位");
      return;
    }
    if (newPassword === oldPassword) {
      setError("新密码不能与当前密码相同");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("两次输入的新密码不一致，请重新核对");
      return;
    }

    setSubmitting(true);
    try {
      const res = await changeLocalAdminPassword({
        oldPassword,
        newPassword,
      });
      setSuccessMsg(res.message || "密码已成功更新");
      onPasswordChanged();
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "密码修改失败，请重试");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent showCloseButton={!forced} className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <KeyRound className="size-4 text-blue-600" />
            {forced ? "首次登录安全改密（必填）" : "修改本地管理员密码"}
          </DialogTitle>
          <DialogDescription>
            {forced ? (
              <>
                当前本地管理员账号{" "}
                <strong className="text-foreground">
                  {username ?? "admin"}
                </strong>{" "}
                已被标记为需修改初始/重置密码，请设置至少 8 位的新密码后继续使用系统。
              </>
            ) : (
              <>
                更新本地管理员{" "}
                <strong className="text-foreground">
                  {username ?? "admin"}
                </strong>{" "}
                的登录密码（仅影响本地运维通道，不影响钉钉账号）。
              </>
            )}
          </DialogDescription>
        </DialogHeader>

        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="flex flex-col gap-4"
        >
          {error && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertTitle>无法更新密码</AlertTitle>
              <AlertDescription className="text-xs">{error}</AlertDescription>
            </Alert>
          )}

          {successMsg && (
            <Alert>
              <CheckCircle2 className="size-4 text-emerald-600" />
              <AlertTitle>更新成功</AlertTitle>
              <AlertDescription className="text-xs">
                {successMsg}
              </AlertDescription>
            </Alert>
          )}

          <div className="space-y-1.5">
            <Label htmlFor="chg-old-password">当前密码</Label>
            <Input
              id="chg-old-password"
              type="password"
              autoComplete="current-password"
              placeholder="请输入当前正在使用的密码"
              value={oldPassword}
              onChange={(e) => setOldPassword(e.target.value)}
              disabled={submitting}
              required
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="chg-new-password">新密码（至少 8 位）</Label>
            <Input
              id="chg-new-password"
              type="password"
              autoComplete="new-password"
              placeholder="建议包含大小写字母、数字与符号"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              disabled={submitting}
              minLength={8}
              required
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="chg-confirm-password">确认新密码</Label>
            <Input
              id="chg-confirm-password"
              type="password"
              autoComplete="new-password"
              placeholder="请再次输入新密码"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              disabled={submitting}
              minLength={8}
              required
            />
          </div>

          <DialogFooter className="mt-1">
            {forced ? (
              onLogout && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={onLogout}
                  disabled={submitting}
                >
                  <LogOut className="size-3.5" />
                  退出登录
                </Button>
              )
            ) : (
              <Button
                type="button"
                variant="outline"
                onClick={() => onOpenChange(false)}
                disabled={submitting}
              >
                取消
              </Button>
            )}
            <Button type="submit" disabled={submitting}>
              {submitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" />
                  正在保存...
                </>
              ) : (
                "确认更新密码"
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
