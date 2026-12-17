import { ExternalLink } from "lucide-react";
import { useNavigate } from "react-router";
import type { GmQualityChecks, GmQualityFilter } from "../../api/gross-margin";
import { Button } from "#components/ui/button";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "./StatusToneBadge";

export function QualityChecksSection({
  qualityChecks,
  isLoading,
  qualityFilter,
  onSelectQualityFilter,
}: {
  readonly qualityChecks: GmQualityChecks | undefined;
  readonly isLoading: boolean;
  readonly qualityFilter: GmQualityFilter;
  readonly onSelectQualityFilter: (
    next: GmQualityFilter,
    breadcrumb: string | null,
  ) => void;
}) {
  const navigate = useNavigate();

  if (isLoading && !qualityChecks) {
    return (
      <div className="grid gap-2.5 md:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, idx) => (
          <div
            key={idx}
            className="flex flex-col gap-2 rounded-xl border bg-card p-3"
          >
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-6 w-28" />
          </div>
        ))}
      </div>
    );
  }

  if (!qualityChecks) return null;

  const qc = qualityChecks;

  return (
    <div className="grid gap-2.5 md:grid-cols-2 lg:grid-cols-4">
      {/* ① 收入成本时间配比校验 */}
      <div className="flex flex-col justify-between gap-2 rounded-xl border bg-card p-3 text-xs">
        <div>
          <div className="flex items-center justify-between gap-1">
            <span className="font-semibold text-foreground">
              ① 收入成本时间配比校验
            </span>
            <StatusToneBadge
              tone={qc.timeMatching.status === "ok" ? "success" : "warning"}
            >
              {qc.timeMatching.status === "ok" ? "正常" : "待核查"}
            </StatusToneBadge>
          </div>
          <p className="mt-1.5 leading-relaxed text-[11px] text-muted-foreground">
            {qc.timeMatching.summary}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button
            size="xs"
            variant={qualityFilter === "rev_zero_cost" ? "default" : "outline"}
            onClick={() => {
              const next =
                qualityFilter === "rev_zero_cost" ? "all" : "rev_zero_cost";
              onSelectQualityFilter(
                next,
                next === "all" ? null : "质量校验 ① › 已确认收入但成本为 0",
              );
            }}
          >
            钻取无成本 ({qc.timeMatching.revZeroCostCount})
          </Button>
          <Button
            size="xs"
            variant={qualityFilter === "cost_zero_rev" ? "default" : "outline"}
            onClick={() => {
              const next =
                qualityFilter === "cost_zero_rev" ? "all" : "cost_zero_rev";
              onSelectQualityFilter(
                next,
                next === "all" ? null : "质量校验 ① › 已领料但在建未确认收入",
              );
            }}
          >
            钻取在建履约 ({qc.timeMatching.costZeroRevCount})
          </Button>
        </div>
      </div>

      {/* ② 存货核算记账状态校验 */}
      <div className="flex flex-col justify-between gap-2 rounded-xl border bg-card p-3 text-xs">
        <div>
          <div className="flex items-center justify-between gap-1">
            <span className="font-semibold text-foreground">
              ② 存货核算记账状态校验
            </span>
            <StatusToneBadge
              tone={qc.inventoryPosting.status === "ok" ? "success" : "warning"}
            >
              {qc.inventoryPosting.status === "ok" ? "正常" : "未关账"}
            </StatusToneBadge>
          </div>
          <p className="mt-1.5 leading-relaxed text-[11px] text-muted-foreground">
            {qc.inventoryPosting.summary}
          </p>
        </div>
        <Button
          size="xs"
          variant="outline"
          className="w-fit"
          onClick={() =>
            void navigate("/governance/ys-sync?tab=records&unit=scm_material_out")
          }
        >
          <ExternalLink className="size-3" aria-hidden />
          查零金额材料出库单
        </Button>
      </div>

      {/* ③ 总账主营收入/成本勾稽 */}
      <div className="flex flex-col justify-between gap-2 rounded-xl border bg-card p-3 text-xs">
        <div>
          <div className="flex items-center justify-between gap-1">
            <span className="font-semibold text-foreground">
              ③ 总账主营收入/成本勾稽
            </span>
            <StatusToneBadge
              tone={
                qc.glReconciliation.status === "ok"
                  ? "success"
                  : qc.glReconciliation.status === "warning"
                    ? "warning"
                    : "info"
              }
            >
              {qc.glReconciliation.status === "ok"
                ? "勾稽通过"
                : qc.glReconciliation.status === "warning"
                  ? "存在差异"
                  : "月结核对"}
            </StatusToneBadge>
          </div>
          <p className="mt-1.5 leading-relaxed text-[11px] text-muted-foreground">
            {qc.glReconciliation.summary}
          </p>
        </div>
        <Button
          size="xs"
          variant="outline"
          className="w-fit"
          onClick={() =>
            void navigate("/governance/ys-sync?tab=records&unit=fin_subject_balance")
          }
        >
          <ExternalLink className="size-3" aria-hidden />
          查科目余额表 (6001/6401)
        </Button>
      </div>

      {/* ④ 无 BOM / FXM 备件覆盖率 */}
      <div className="flex flex-col justify-between gap-2 rounded-xl border bg-card p-3 text-xs">
        <div>
          <div className="flex items-center justify-between gap-1">
            <span className="font-semibold text-foreground">
              ④ 无 BOM / FXM 备件覆盖率
            </span>
            <StatusToneBadge
              tone={qc.fxmCoverage.status === "ok" ? "success" : "warning"}
            >
              {qc.fxmCoverage.status === "ok" ? "正常" : "待补录"}
            </StatusToneBadge>
          </div>
          <p className="mt-1.5 leading-relaxed text-[11px] text-muted-foreground">
            {qc.fxmCoverage.summary}
          </p>
        </div>
        <Button
          size="xs"
          variant={qualityFilter === "missing_cost" ? "default" : "outline"}
          className="w-fit"
          onClick={() => {
            const next =
              qualityFilter === "missing_cost" ? "all" : "missing_cost";
            onSelectQualityFilter(
              next,
              next === "all" ? null : "质量校验 ④ › 缺成本基准待补订单",
            );
          }}
        >
          钻取缺成本待补 ({qc.fxmCoverage.missingCostCount})
        </Button>
      </div>
    </div>
  );
}
