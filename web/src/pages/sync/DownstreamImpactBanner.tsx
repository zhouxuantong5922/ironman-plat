import { AlertTriangle, ExternalLink, Loader2, Play, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import {
  triggerSyncDomainApi,
  type SyncStatusResponse,
  useWatermarksQuery,
} from "../../api/sync";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  ACTIONABLE_DIFF_STATES,
  IMPACT_DIFF_STATES,
  findAffectedModules,
} from "./downstream-impact";

export function DownstreamImpactBanner({
  statusData,
}: {
  readonly statusData: SyncStatusResponse | undefined;
}) {
  const queryClient = useQueryClient();
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [failedDomains, setFailedDomains] = useState<readonly string[]>([]);
  const watermarksQuery = useWatermarksQuery(undefined, {
    polling: submitting,
  });
  const allItems = watermarksQuery.data?.data ?? [];
  const syncEnabled = statusData?.enabled ?? false;

  const impactedItems = allItems.filter((item) =>
    IMPACT_DIFF_STATES.has(item.diff_state ?? ""),
  );
  if (impactedItems.length === 0) {
    return null;
  }

  const actionableItems = impactedItems.filter((item) =>
    ACTIONABLE_DIFF_STATES.has(item.diff_state ?? ""),
  );
  const activeCount = impactedItems.filter(
    (item) => item.status === "running" || item.status === "queued",
  ).length;
  const discrepancyCount = impactedItems.filter(
    (item) => item.diff_state === "count_mismatch",
  ).length;
  const pendingCount = Math.max(0, impactedItems.length - activeCount - discrepancyCount);
  const impactedUnitKeys = new Set(impactedItems.map((item) => item.domain));
  const affectedModules = findAffectedModules(impactedUnitKeys);
  const titleByDomain = new Map(
    allItems.map((item) => [item.domain, item.domain_title]),
  );
  const impactedTitles = impactedItems
    .map((item) => item.domain_title || titleByDomain.get(item.domain) || item.domain)
    .join("、");

  const handleSyncDiff = async () => {
    if (!syncEnabled || actionableItems.length === 0 || submitting) return;
    setSubmitting(true);
    setFeedback(null);
    setFailedDomains([]);
    let ok = 0;
    const failed: string[] = [];
    for (const item of actionableItems) {
      try {
        await triggerSyncDomainApi(item.domain, {
          mode: "diff",
          background: true,
        });
        ok += 1;
      } catch {
        failed.push(item.domain);
      }
    }
    setSubmitting(false);
    setFailedDomains(failed);
    setFeedback(
      `已提交 ${ok} 个差异表进入后台断点续拉${
        failed.length > 0 ? `，${failed.length} 个提交失败（${failed.join("、")}）` : ""
      }；下方水位线每 2.5s 刷新进度与预计剩余时间。`,
    );
    await queryClient.invalidateQueries({ queryKey: ["sync"] });
  };

  return (
    <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50/70 px-3.5 py-2.5 text-xs dark:border-amber-800 dark:bg-amber-950/25">
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <AlertTriangle className="size-4 text-amber-600" />
          <span className="font-semibold text-foreground">
            下游消费影响提示：当前 {impactedItems.length} 张同步表待同步或存在口径差异
          </span>
          {pendingCount > 0 && (
            <Badge
              variant="outline"
              data-size="sm"
              className="border-amber-400 bg-amber-100/80 text-amber-800 dark:border-amber-700 dark:bg-amber-950/60 dark:text-amber-300"
            >
              待续拉 {pendingCount}
            </Badge>
          )}
          {activeCount > 0 && (
            <Badge
              variant="outline"
              data-size="sm"
              className="border-sky-400 bg-sky-100/80 text-sky-800 dark:border-sky-700 dark:bg-sky-950/60 dark:text-sky-300"
            >
              后台处理中 {activeCount}
            </Badge>
          )}
          {discrepancyCount > 0 && (
            <Badge
              variant="outline"
              data-size="sm"
              className="border-muted-foreground/40 bg-muted text-muted-foreground"
            >
              口径差异 {discrepancyCount}
            </Badge>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
          <span>受影响下游模块：</span>
          {affectedModules.map(({ module, matchedUnits }) => (
            <Link
              key={module.key}
              to={module.path}
              title={`${module.description}｜受影响表：${matchedUnits
                .map((u) => titleByDomain.get(u) ?? u)
                .join("、")}`}
              className="inline-flex items-center gap-1 rounded-md border border-amber-300/70 bg-background/70 px-1.5 py-0.5 font-medium text-amber-800 transition-colors hover:border-amber-500 hover:bg-amber-100 dark:border-amber-800 dark:text-amber-300 dark:hover:bg-amber-950/50"
            >
              {module.label}
              <span className="font-mono text-[10px] opacity-80">
                {matchedUnits.length} 表
              </span>
              <ExternalLink className="size-2.5 opacity-60" />
            </Link>
          ))}
        </div>

        <p className="text-[11px] leading-relaxed text-muted-foreground">
          涉及同步单元：{impactedTitles}
          {discrepancyCount > 0
            ? "；其中口径差异表已完成全量扫描但远端统计口径不同，无需重复全扫。"
            : "。断点续拉期间看板统计可能滞后，追平后自动恢复完整口径。"}
        </p>
        {feedback && (
          <p
            className={`text-[11px] ${
              failedDomains.length > 0
                ? "text-amber-700 dark:text-amber-400"
                : "text-emerald-700 dark:text-emerald-400"
            }`}
          >
            {feedback}
          </p>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={watermarksQuery.isFetching || submitting}
          onClick={() => void watermarksQuery.refetch()}
          title="刷新差异状态"
        >
          <RefreshCw
            className={`size-3.5 ${watermarksQuery.isFetching ? "animate-spin" : ""}`}
          />
          刷新差异
        </Button>
        <Button
          size="sm"
          disabled={!syncEnabled || actionableItems.length === 0 || submitting}
          title={
            !syncEnabled
              ? "当前环境已熔断用友 API 同步（YS_SYNC_ENABLED=false）"
              : actionableItems.length === 0
                ? "当前待同步项已在后台执行，或仅剩无需重复扫描的口径差异"
                : `一键提交 ${actionableItems.length} 个差异表后台断点续拉`
          }
          onClick={() => void handleSyncDiff()}
        >
          {submitting ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Play className="size-3.5" />
          )}
          仅同步差异 ({actionableItems.length})
        </Button>
      </div>
    </div>
  );
}
