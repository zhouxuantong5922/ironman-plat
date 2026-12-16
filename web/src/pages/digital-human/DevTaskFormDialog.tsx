import { AlertCircle, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  type FdeDevTaskItem,
  type FdeTaskStatus,
  useCreateFdeDevTaskMutation,
  useUpdateFdeDevTaskMutation,
} from "../../api/fde";
import { Alert, AlertDescription } from "#components/ui/alert";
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
import { Textarea } from "#components/ui/textarea";

const DOMAIN_OPTIONS = [
  "cockpit",
  "gross-margin",
  "mrp",
  "sync",
  "analytics",
  "digital-human",
  "platform",
];

const STATUS_OPTIONS: ReadonlyArray<{ value: FdeTaskStatus; label: string }> = [
  { value: "draft", label: "草稿 (draft)" },
  { value: "queued", label: "排队中 (queued)" },
  { value: "running", label: "执行中 (running)" },
  { value: "review", label: "待验收 (review)" },
  { value: "merged", label: "已合入 (merged)" },
  { value: "failed", label: "失败 (failed)" },
];

export function DevTaskFormDialog({
  open,
  editingTask,
  onClose,
}: {
  readonly open: boolean;
  readonly editingTask: FdeDevTaskItem | null;
  readonly onClose: () => void;
}) {
  const isEdit = Boolean(editingTask);
  const createMut = useCreateFdeDevTaskMutation();
  const updateMut = useUpdateFdeDevTaskMutation();

  const [title, setTitle] = useState("");
  const [targetDomain, setTargetDomain] = useState("cockpit");
  const [specSummary, setSpecSummary] = useState("");
  const [baseBranch, setBaseBranch] = useState("main");
  const [branchName, setBranchName] = useState("");
  const [repoUrl, setRepoUrl] = useState("");
  const [assignedAgentId, setAssignedAgentId] = useState("");
  const [status, setStatus] = useState<FdeTaskStatus>("draft");
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setFormError(null);
    if (editingTask) {
      setTitle(editingTask.title);
      setTargetDomain(editingTask.target_domain || "cockpit");
      setSpecSummary(editingTask.spec_summary);
      setBaseBranch(editingTask.base_branch || "main");
      setBranchName(editingTask.branch_name || "");
      setRepoUrl(editingTask.repo_url ?? "");
      setAssignedAgentId(editingTask.assigned_agent_id ?? "");
      setStatus((editingTask.status as FdeTaskStatus) || "draft");
    } else {
      setTitle("");
      setTargetDomain("cockpit");
      setSpecSummary("");
      setBaseBranch("main");
      setBranchName("");
      setRepoUrl("");
      setAssignedAgentId("");
      setStatus("draft");
    }
  }, [open, editingTask]);

  const isPending = createMut.isPending || updateMut.isPending;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!title.trim()) {
      setFormError("请填写任务标题");
      return;
    }
    if (!specSummary.trim()) {
      setFormError("请填写需求规格摘要");
      return;
    }

    try {
      if (editingTask) {
        await updateMut.mutateAsync({
          taskId: editingTask.id,
          payload: {
            title: title.trim(),
            target_domain: targetDomain,
            spec_summary: specSummary.trim(),
            base_branch: baseBranch.trim() || "main",
            branch_name: branchName.trim() || undefined,
            repo_url: repoUrl.trim() || null,
            assigned_agent_id: assignedAgentId.trim() || null,
            status,
          },
        });
      } else {
        await createMut.mutateAsync({
          title: title.trim(),
          target_domain: targetDomain,
          spec_summary: specSummary.trim(),
          base_branch: baseBranch.trim() || "main",
          branch_name: branchName.trim() || undefined,
          repo_url: repoUrl.trim() || null,
          assigned_agent_id: assignedAgentId.trim() || null,
        });
      }
      onClose();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "提交失败");
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen && !isPending) onClose();
      }}
    >
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>
            {isEdit ? `编辑研发任务 (${editingTask?.code})` : "新建数字员工研发任务"}
          </DialogTitle>
          <DialogDescription>
            {isEdit
              ? "修改任务规格、分支信息或指派数字员工。"
              : "提交后将自动生成规范任务编码（FDE-*）与特性分支名。"}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3">
          {formError && (
            <Alert variant="destructive">
              <AlertCircle className="size-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="fde-title">任务标题 *</Label>
            <Input
              id="fde-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="例：采购比价看板增加历史价格趋势预警"
              maxLength={200}
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="fde-domain">所属业务域</Label>
              <select
                id="fde-domain"
                value={targetDomain}
                onChange={(e) => setTargetDomain(e.target.value)}
                className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
              >
                {DOMAIN_OPTIONS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="fde-agent">指派数字员工 / Agent</Label>
              <Input
                id="fde-agent"
                value={assignedAgentId}
                onChange={(e) => setAssignedAgentId(e.target.value)}
                placeholder="如 agent-fde-01（选填）"
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="fde-base-branch">基线分支</Label>
              <Input
                id="fde-base-branch"
                value={baseBranch}
                onChange={(e) => setBaseBranch(e.target.value)}
                placeholder="main"
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="fde-branch">特性分支（留空自动生成）</Label>
              <Input
                id="fde-branch"
                value={branchName}
                onChange={(e) => setBranchName(e.target.value)}
                placeholder="feat/fde-..."
              />
            </div>
          </div>

          {isEdit && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="fde-status">任务状态</Label>
              <select
                id="fde-status"
                value={status}
                onChange={(e) => setStatus(e.target.value as FdeTaskStatus)}
                className="h-9 rounded-md border border-input bg-background px-2.5 text-sm"
              >
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="fde-repo">仓库地址（选填）</Label>
            <Input
              id="fde-repo"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              placeholder="https://github.com/..."
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="fde-spec">需求规格摘要 *</Label>
            <Textarea
              id="fde-spec"
              value={specSummary}
              onChange={(e) => setSpecSummary(e.target.value)}
              placeholder="描述改动目标、涉及接口/页面与验收口径..."
              rows={4}
            />
          </div>

          <DialogFooter className="mt-2">
            <Button
              type="button"
              variant="outline"
              disabled={isPending}
              onClick={onClose}
            >
              取消
            </Button>
            <Button type="submit" disabled={isPending}>
              {isPending && <Loader2 className="size-3.5 animate-spin" />}
              {isEdit ? "保存修改" : "创建任务"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
