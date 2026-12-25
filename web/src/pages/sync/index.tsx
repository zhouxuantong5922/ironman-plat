import {
  AlertCircle,
  Calculator,
  Database,
  DatabaseBackup,
  FileSpreadsheet,
  GitFork,
  History,
  ListChecks,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  ScrollText,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  Zap,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
// [YS_SYNC_UPGRADE_V2] [YS_SYNC_V4_GOVERNANCE]
import {
  cleanupSyncZombiesApi,
  pauseSyncWorkerApi,
  refreshAllWideTablesApi,
  resumeSyncWorkerApi,
  triggerFastChannelApi,
  useSyncSettingsQuery,
  useSyncStatusQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { DownstreamImpactBanner } from "./DownstreamImpactBanner";
import { JoinExportDialog } from "./JoinExportDialog";
import { ProdImportDialog } from "./ProdImportDialog";
import { SyncAnomaliesTab } from "./SyncAnomaliesTab";
import { SyncBackfillTab } from "./SyncBackfillTab";
import { SyncConfigTab } from "./SyncConfigTab";
import { SyncLogsTab } from "./SyncLogsTab";
import { SyncRecordsTab } from "./SyncRecordsTab";
import { SyncTopologyView } from "./SyncTopologyView";
import { SyncAuditMirrorTab } from "./SyncAuditMirrorTab";
import { SyncWatermarksTab } from "./SyncWatermarksTab";

type SyncTabKey = "overview" | "governance" | "records" | "strategy";
type GovernanceSubTab = "anomalies" | "audit_rules" | "topology";
type StrategySubTab = "config" | "backfill" | "logs";

function parseTab(raw: string | null): SyncTabKey {
  switch (raw) {
    case "overview":
    case "watermarks":
      return "overview";
    case "audit":
      return "governance";
    case "governance":
    case "anomalies":
    case "topology":
      return "governance";
    case "records":
      return "records";
    case "strategy":
    case "config":
    case "backfill":
    case "logs":
      return "strategy";
    default:
      return "overview";
  }
}

export default function SyncPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab");
  const activeTab = parseTab(rawTab);
  const initialUnit = searchParams.get("unit") ?? undefined;
  const initialGroup = searchParams.get("group") ?? undefined;
  const initialAnomalyUnit = searchParams.get("anomalyUnit") ?? undefined;
  const initialAnomalyStatus = searchParams.get("anomalyStatus") ?? undefined;

  const [govSubTab, setGovSubTab] = useState<GovernanceSubTab>(
    rawTab === "topology" ? "topology" : rawTab === "audit" ? "audit_rules" : "anomalies",
  );
  const [strategySubTab, setStrategySubTab] = useState<StrategySubTab>(
    rawTab === "backfill" ? "backfill" : rawTab === "logs" ? "logs" : "config",
  );

  const queryClient = useQueryClient();
  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [prodImportOpen, setProdImportOpen] = useState(false);
  const [opsBusy, setOpsBusy] = useState<
    "fast" | "zombie" | "pause" | "wide" | null
  >(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);

  const settingsQuery = useSyncSettingsQuery();
  const statusQuery = useSyncStatusQuery();
  const statusData = statusQuery.data;
  const isWorkerPaused = settingsQuery.data?.worker_channel_mode === "paused";
  const isProd = statusData?.node_env === "production";

  const nightStart = String(settingsQuery.data?.fast_channel_start_hour ?? 18).padStart(2, "0");
  const nightEnd = String(settingsQuery.data?.fast_channel_end_hour ?? 8).padStart(2, "0");
  const graceDays = settingsQuery.data?.freeze_grace_days ?? 7;

  const setTab = (next: SyncTabKey, extra?: Record<string, string>) => {
    const sp = new URLSearchParams({ tab: next });
    if (extra) {
      for (const [k, v] of Object.entries(extra)) {
        if (v) sp.set(k, v);
      }
    }
    setSearchParams(sp);
  };

  const handleQueueCoreTables = async () => {
    setOpsBusy("fast");
    setOpsBanner(null);
    try {
      const res = await triggerFastChannelApi();
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`核心表入队失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleCleanupZombies = async () => {
    setOpsBusy("zombie");
    setOpsBanner(null);
    try {
      const res = await cleanupSyncZombiesApi(false);
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`僵尸锁清理失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleToggleWorkerPause = async () => {
    setOpsBusy("pause");
    setOpsBanner(null);
    try {
      const res = isWorkerPaused
        ? await resumeSyncWorkerApi()
        : await pauseSyncWorkerApi();
      setOpsBanner(res.message);
      void settingsQuery.refetch();
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`调度控制失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setOpsBusy(null);
    }
  };

  const handleRefreshWideTables = async () => {
    setOpsBusy("wide");
    setOpsBanner(null);
    try {
      const res = await refreshAllWideTablesApi();
      setOpsBanner(res.message);
      void queryClient.invalidateQueries({ queryKey: ["gross-margin"] });
      void queryClient.invalidateQueries({ queryKey: ["cockpit"] });
      void queryClient.invalidateQueries({ queryKey: ["mrp"] });
    } catch (err) {
      setOpsBanner(
        `三大经营宽表重算失败：${err instanceof Error ? err.message : String(err)}`,
      );
    } finally {
      setOpsBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部标题与精简操作栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            L2 数据连接底座 › 用友 YonSuite 同步与业财数据治理
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            用友 YonSuite 数据同步中心
          </h1>
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            纳管 {statusData?.summary.unit_configs_count ?? 41} 个活跃同步单元（L0 主数据 / L1 源头锚点 / L2 执行单 / L3 财务账与审计专表），
            共{" "}
            {statusData
              ? `${statusData.summary.records_count.toLocaleString("zh-CN")} 行`
              : "68 万+ 行"}{" "}
            镜像数据。夜间 {nightStart}:00–{nightEnd}:00 加速同步与终态冻结（缓冲期 {graceDays} 天），
            白天慢速保鲜 8 张核心活跃表。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="default"
            size="sm"
            disabled={!statusData?.enabled || opsBusy !== null}
            onClick={() => void handleQueueCoreTables()}
            title="将 8 张白天核心活跃表加入独立 Sync Worker 串行优先队列（不阻塞 API）"
          >
            <Zap className="size-3.5" />
            {opsBusy === "fast" ? "入队中..." : "立即同步核心表 (8张)"}
          </Button>
          <Button
            variant={isWorkerPaused ? "default" : "outline"}
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleToggleWorkerPause()}
          >
            {isWorkerPaused ? (
              <PlayCircle className="size-3.5" />
            ) : (
              <PauseCircle className="size-3.5" />
            )}
            {opsBusy === "pause"
              ? "处理中..."
              : isWorkerPaused
                ? "恢复 Worker"
                : "暂停 Worker"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleCleanupZombies()}
            title="清理异常中断残留的僵尸同步锁"
          >
            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸锁"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            render={<Link to="/platform/data-quality" />}
            title="进入 ERP 数据校验与异常修复协同中心：查看各部门修复闭环率、生成催办通知单、导出底层待修单据 CSV"
          >
            <ShieldAlert className="size-3.5 text-red-600" />
            异常修复与派单 ({statusData?.summary.open_anomalies_count ?? 0})
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleRefreshWideTables()}
            title="手动重算订单毛利宽表、应收催收台账与 MRP 项目毛利三大经营宽表"
          >
            <Calculator
              className={`size-3.5 ${opsBusy === "wide" ? "animate-spin" : ""}`}
            />
            {opsBusy === "wide" ? "重算宽表中..." : "重算三大宽表"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void statusQuery.refetch()}
            disabled={statusQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${statusQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
          {!isProd && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => setProdImportOpen(true)}
              title="仅开发/测试环境可见：清空本地同步表或从生产 PostgreSQL 只读同步 YS 净数据"
            >
              <DatabaseBackup className="size-3.5 text-blue-600" />
              清理 / 同步生产数据
            </Button>
          )}
        </div>
      </div>

      {opsBanner && (
        <Alert>
          <ShieldCheck className="size-4" />
          <AlertTitle>同步运维操作结果</AlertTitle>
          <AlertDescription>{opsBanner}</AlertDescription>
        </Alert>
      )}

      <DownstreamImpactBanner statusData={statusData} />

      {/* 运行状态横幅 */}
      <div
        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
          statusData?.enabled
            ? "border-emerald-500/30 bg-emerald-500/5"
            : "border-amber-500/40 bg-amber-500/10"
        }`}
      >
        <div className="flex flex-wrap items-center gap-2">
          {statusData?.enabled ? (
            <ShieldCheck className="size-4 text-emerald-600" />
          ) : (
            <ShieldAlert className="size-4 text-amber-600" />
          )}
          <span className="font-semibold text-foreground">
            {statusData?.enabled ? "用友 API 同步已启用" : "当前环境已熔断用友 API 同步"}
          </span>
          <Badge variant="outline" className="font-mono text-[11px]">
            {statusData?.node_env ?? "—"} / {statusData?.mode ?? "mock"}
          </Badge>
          <Badge
            variant="outline"
            className={`font-mono text-[11px] ${
              statusData?.summary.worker_online
                ? "border-emerald-400 text-emerald-700 dark:text-emerald-400"
                : "border-amber-400 text-amber-700 dark:text-amber-400"
            }`}
            title={
              statusData?.summary.worker_heartbeat_at
                ? `Sync Worker 最近心跳：${statusData.summary.worker_heartbeat_at}`
                : "Sync Worker 尚未上报心跳"
            }
          >
            Sync Worker: {statusData?.summary.worker_online ? "在线" : "离线"}
          </Badge>
          <Badge
            variant="outline"
            className={`font-mono text-[11px] ${
              isWorkerPaused
                ? "border-amber-400 text-amber-700 dark:text-amber-400"
                : "border-sky-400 text-sky-700 dark:text-sky-400"
            }`}
          >
            {isWorkerPaused
              ? "调度已暂停"
              : `双时段: 夜间加速 ${nightStart}:00-${nightEnd}:00 / 白天核心慢速 | 冻结缓冲 ${graceDays} 天`}
          </Badge>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {statusData?.guard_message ?? "所有后台同步统一由独立 Sync Worker 串行执行"}
        </span>
      </div>

      {statusQuery.isError && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>同步状态接口请求失败</AlertTitle>
          <AlertDescription>
            {statusQuery.error instanceof Error
              ? statusQuery.error.message
              : "无法连接 /api/sync/status"}
          </AlertDescription>
        </Alert>
      )}

      {/* 精简为 4 个职责清晰的顶层视图 */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              {
                key: "overview",
                label: `同步总览与血缘调度 (${statusData?.summary.unit_configs_count ?? 41})`,
                icon: ListChecks,
              },
              {
                key: "governance",
                label: `异常、对账与拓扑 (${statusData?.summary.open_anomalies_count ?? 0})`,
                icon: GitFork,
              },
              {
                key: "records",
                label: `单据镜像与导出 (${(statusData?.summary.records_count ?? 0).toLocaleString("zh-CN")})`,
                icon: Database,
              },
              {
                key: "strategy",
                label: "双时段策略、回补与日志",
                icon: Settings2,
              },
            ] as const
          ).map((tab) => {
            const Icon = tab.icon;
            return (
              <Button
                key={tab.key}
                size="sm"
                variant={activeTab === tab.key ? "default" : "ghost"}
                onClick={() => setTab(tab.key)}
              >
                <Icon className="size-3.5" aria-hidden />
                {tab.label}
              </Button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          {activeTab === "records" && (
            <Button variant="outline" size="sm" onClick={() => setJoinExportOpen(true)}>
              <FileSpreadsheet className="size-3.5" />
              组合关联导出
            </Button>
          )}
          {activeTab === "governance" && (
            <Button
              variant="outline"
              size="sm"
              render={<Link to="/platform/ys-sync/topology" />}
            >
              <GitFork className="size-3.5" />
              全屏拓扑
            </Button>
          )}
        </div>
      </div>

      {/* 视图 1：同步总览与血缘调度 */}
      {activeTab === "overview" && (
        <SyncWatermarksTab
          statusData={statusData}
          onOpenUnitRecords={(unitKey) => setTab("records", { unit: unitKey })}
        />
      )}

      {/* 视图 2：异常、对账与拓扑 */}
      {activeTab === "governance" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="xs"
              variant={govSubTab === "anomalies" ? "secondary" : "ghost"}
              onClick={() => setGovSubTab("anomalies")}
            >
              异常台账与闭环 ({statusData?.summary.open_anomalies_count ?? 0})
            </Button>
            <Button
              size="xs"
              variant={govSubTab === "audit_rules" ? "secondary" : "ghost"}
              onClick={() => setGovSubTab("audit_rules")}
            >
              业财自动勾稽 (ads_audit)
            </Button>
            <Button
              size="xs"
              variant={govSubTab === "topology" ? "secondary" : "ghost"}
              onClick={() => setGovSubTab("topology")}
            >
              业财血缘拓扑视图
            </Button>
          </div>
          {govSubTab === "anomalies" ? (
            <SyncAnomaliesTab
              initialUnitKey={initialAnomalyUnit}
              initialStatus={initialAnomalyStatus}
            />
          ) : govSubTab === "audit_rules" ? (
            <SyncAuditMirrorTab />
          ) : (
            <SyncTopologyView
              onOpenUnitRecords={(unitKey, domainGroup) =>
                setTab("records", {
                  unit: unitKey,
                  ...(domainGroup ? { group: domainGroup } : {}),
                })
              }
              onOpenUnitAnomalies={(unitKey) => {
                setGovSubTab("anomalies");
                setTab("governance", {
                  anomalyUnit: unitKey,
                  anomalyStatus: "open",
                });
              }}
            />
          )}
        </div>
      )}

      {/* 视图 3：单据镜像与关联导出 */}
      {activeTab === "records" && (
        <SyncRecordsTab
          initialUnitKey={initialUnit}
          initialDomainGroup={initialGroup}
        />
      )}

      {/* 视图 4：双时段策略、回补与日志 */}
      {activeTab === "strategy" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            <Button
              size="xs"
              variant={strategySubTab === "config" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("config")}
            >
              <Settings2 className="size-3" />
              双时段与单元配置
            </Button>
            <Button
              size="xs"
              variant={strategySubTab === "backfill" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("backfill")}
            >
              <History className="size-3" />
              历史区间回补 ({statusData?.summary.backfill_jobs_count ?? 0})
            </Button>
            <Button
              size="xs"
              variant={strategySubTab === "logs" ? "secondary" : "ghost"}
              onClick={() => setStrategySubTab("logs")}
            >
              <ScrollText className="size-3" />
              同步运行日志
            </Button>
          </div>
          {strategySubTab === "config" && <SyncConfigTab />}
          {strategySubTab === "backfill" && <SyncBackfillTab statusData={statusData} />}
          {strategySubTab === "logs" && <SyncLogsTab />}
        </div>
      )}

      <JoinExportDialog
        open={joinExportOpen}
        onClose={() => setJoinExportOpen(false)}
      />
      <ProdImportDialog
        open={prodImportOpen}
        onOpenChange={setProdImportOpen}
        onImportCompleted={() => {
          setOpsBanner("已从生产库完成 YS 同步数据手动导入，正在刷新最新统计。");
          void statusQuery.refetch();
        }}
      />
    </div>
  );
}
