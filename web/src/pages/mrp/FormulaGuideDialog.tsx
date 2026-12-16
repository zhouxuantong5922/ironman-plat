import { BookOpen } from "lucide-react";
import { fmtMoney } from "../../api/gross-margin";
import type { ProjectMarginRow } from "../../api/mrp";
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
import { MRP_FORMULA_SECTIONS } from "./formulaGuideData";

export function FormulaGuideDialog({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <DialogContent
        showCloseButton={false}
        className="flex max-h-[85vh] w-[92vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-3xl"
      >
        <DialogHeader className="shrink-0">
          <DialogTitle className="flex items-center gap-2">
            <BookOpen className="size-4 text-primary" />
            MRP 净需求与三阶段毛利核算公式说明
          </DialogTitle>
          <DialogDescription>
            统一对齐财务不含税收入、BOM 标准成本、MOQ 呆滞风险及阶段 3 实际领料/委外核算口径。
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 space-y-3 overflow-auto pr-1 text-xs">
          {MRP_FORMULA_SECTIONS.map((sec) => (
            <div key={sec.id} className="space-y-2 rounded-xl border p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-foreground">
                  {sec.title}
                </span>
                <Badge variant="outline">{sec.badge}</Badge>
              </div>
              <div className="rounded-lg bg-muted/50 px-3 py-2 font-mono text-[11px] text-primary">
                {sec.formula}
              </div>
              <p className="text-muted-foreground">{sec.description}</p>
              <ul className="list-disc space-y-1 pl-4 text-[11px] text-muted-foreground">
                {sec.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <DialogFooter className="shrink-0">
          <Button onClick={onClose}>已了解</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ProjectFormulaAuditDialog({
  project,
  onClose,
}: {
  readonly project: ProjectMarginRow | null;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={Boolean(project)}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {project && (
        <DialogContent className="max-w-2xl text-xs">
          <DialogHeader>
            <DialogTitle>
              三阶段毛利算式审计：{project.projectCode || project.targetKey}
            </DialogTitle>
            <DialogDescription>
              客户：{project.customerName} ｜ 状态：{project.projectStatusLabel}
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-2.5">
            <div className="grid grid-cols-2 gap-2 rounded-lg border bg-muted/30 p-2.5">
              <div>含税收入：{fmtMoney(project.formulaTrace.revenueWithTax)}</div>
              <div>不含税收入：{fmtMoney(project.formulaTrace.revenueExTax)}</div>
              <div>工费分摊：{fmtMoney(project.formulaTrace.overheadCost)}</div>
              <div>
                MOQ 呆滞风险：
                {fmtMoney(project.formulaTrace.stage2ObsolescenceCost)}
              </div>
            </div>

            <div className="space-y-1.5 font-mono text-[11px]">
              <div className="rounded border p-2">
                <div className="font-sans font-semibold text-primary">
                  阶段 1 预估算式
                </div>
                {project.formulaTrace.stage1Equation}
              </div>
              <div className="rounded border p-2">
                <div className="font-sans font-semibold text-foreground">
                  阶段 2 账面动态算式
                </div>
                {project.formulaTrace.stage2BookEquation}
              </div>
              <div className="rounded border p-2">
                <div className="font-sans font-semibold text-amber-600">
                  阶段 2 含呆滞风险算式
                </div>
                {project.formulaTrace.stage2RiskEquation}
              </div>
              <div className="rounded border p-2">
                <div className="font-sans font-semibold text-emerald-600">
                  阶段 3 财务实际算式
                </div>
                {project.formulaTrace.stage3Equation}
              </div>
            </div>
          </div>

          <DialogFooter>
            <Button onClick={onClose}>关闭</Button>
          </DialogFooter>
        </DialogContent>
      )}
    </Dialog>
  );
}
