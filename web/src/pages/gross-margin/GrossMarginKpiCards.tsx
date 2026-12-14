import { AlertTriangle, ShieldCheck, TrendingUp, Wallet } from "lucide-react";
import {
  fmtMoney,
  fmtPct,
  type GmSummaryMetrics,
} from "../../api/gross-margin";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Skeleton } from "#components/ui/skeleton";

export function GrossMarginKpiCards({
  kpis,
  isLoading,
}: {
  readonly kpis: GmSummaryMetrics | undefined;
  readonly isLoading: boolean;
}) {
  if (isLoading && !kpis) {
    return (
      <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Card key={i} size="sm">
            <CardHeader>
              <Skeleton className="h-4 w-36" />
            </CardHeader>
            <CardContent className="space-y-2">
              <Skeleton className="h-7 w-40" />
              <Skeleton className="h-3.5 w-48" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  return (
    <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <Wallet className="size-3.5 text-primary" aria-hidden />
            不含税总收入（合同 / 已确认）
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <div className="text-2xl font-bold tracking-tight">
            {fmtMoney(kpis?.orderExclTaxAmt)}
          </div>
          <p className="text-xs text-muted-foreground">
            已确认收入 {fmtMoney(kpis?.realizedExclTaxAmt)} ·{" "}
            {kpis?.orderCount ?? 0} 单 / {kpis?.lineCount ?? 0} 行
          </p>
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <TrendingUp className="size-3.5 text-primary" aria-hidden />
            T0 · 接单/报价预估毛利率
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <div className="text-2xl font-bold tracking-tight text-primary">
            {fmtPct(kpis?.t0GmPct)}
          </div>
          <p className="text-xs text-muted-foreground">
            预估毛利额 {fmtMoney(kpis?.t0ProfitAmt)}（含 FXM 兜底价）
          </p>
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <AlertTriangle className="size-3.5 text-amber-600" aria-hidden />
            T1 · 采购动态毛利率（账面 / 含呆滞）
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <div className="text-2xl font-bold tracking-tight">
            {fmtPct(kpis?.t1BookGmPct)} /{" "}
            <span className="text-amber-600">{fmtPct(kpis?.t1RiskGmPct)}</span>
          </div>
          <p className="text-xs text-muted-foreground">
            专用件 MOQ 呆滞折算 {fmtMoney(kpis?.moqIdleRiskCost)}
          </p>
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <ShieldCheck className="size-3.5 text-emerald-600" aria-hidden />
            T2 · 交付与财务实际毛利率
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1">
          <div className="text-2xl font-bold tracking-tight text-emerald-600">
            {fmtPct(kpis?.t2ActualGmPct)}
          </div>
          <p className="text-xs text-muted-foreground">
            已实现实际毛利额 {fmtMoney(kpis?.t2ProfitAmt)}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
