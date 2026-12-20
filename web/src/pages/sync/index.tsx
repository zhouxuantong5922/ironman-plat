import {
  AlertCircle,
  AlertTriangle,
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
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
// [YS_SYNC_UPGRADE_V2]
import {
  cleanupSyncZombiesApi,
  pauseSyncWorkerApi,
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
import { SyncWatermarksTab } from "./SyncWatermarksTab";

type SyncTabKey =
  | "watermarks"
  | "records"
  | "topology"
  | "anomalies"
  | "backfill"
  | "logs"
  | "config";

const VALID_TABS: readonly SyncTabKey[] = [
  "watermarks",
  "records",
  "topology",
  "anomalies",
  "backfill",
  "logs",
  "config",
];

function parseTab(raw: string | null): SyncTabKey {
  if (raw && (VALID_TABS as readonly string[]).includes(raw)) {
    return raw as SyncTabKey;
  }
  return "watermarks";
}

export default function SyncPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = parseTab(searchParams.get("tab"));
  const initialUnit = searchParams.get("unit") ?? undefined;
  const initialGroup = searchParams.get("group") ?? undefined;
  const initialAnomalyUnit = searchParams.get("anomalyUnit") ?? undefined;
  const initialAnomalyStatus = searchParams.get("anomalyStatus") ?? undefined;

  const [joinExportOpen, setJoinExportOpen] = useState(false);
  const [prodImportOpen, setProdImportOpen] = useState(false);
  const [opsBusy, setOpsBusy] = useState<"fast" | "zombie" | "pause" | null>(null);
  const [opsBanner, setOpsBanner] = useState<string | null>(null);
  const settingsQuery = useSyncSettingsQuery();
  const isWorkerPaused = settingsQuery.data?.worker_channel_mode === "paused";

  const handleFastChannel = async () => {
    setOpsBusy("fast");
    setOpsBanner(null);
    try {
      const res = await triggerFastChannelApi();
      setOpsBanner(res.message);
      void statusQuery.refetch();
    } catch (err) {
      setOpsBanner(`快通道触发失败：${err instanceof Error ? err.message : String(err)}`);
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
      setOpsBanner(`僵尸清理失败：${err instanceof Error ? err.message : String(err)}`);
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
  const statusQuery = useSyncStatusQuery();
  const statusData = statusQuery.data;

  const setTab = (next: SyncTabKey, extra?: Record<string, string>) => {
    const sp = new URLSearchParams({ tab: next });
    if (extra) {
      for (const [k, v] of Object.entries(extra)) {
        if (v) sp.set(k, v);
      }
    }
    setSearchParams(sp);
  };

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部标题与操作栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            L2 数据连接底座 › 用友 YonSuite 同步与业财数据治理
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            用友 YonSuite 数据同步中心
          </h1>
          <p className="text-[13px] leading-relaxed text-muted-foreground">
            统一纳管 11 张 <code>sync_ys_*</code> 核心治理表：覆盖 37 水位线监控、单单元调度配置、
            {statusData
              ? `${statusData.summary.records_count.toLocaleString("zh-CN")} 行`
              : "68 万+ 行"}
            单据镜像分页穿透、异常台账闭环、历史区间回补、6 泳道业财拓扑、同步日志与全局限流配置及流式 CSV 联表导出。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="default"
            size="sm"
            disabled={!statusData?.enabled || opsBusy !== null}
            onClick={() => void handleFastChannel()}
            title="按锚点优先顺序触发全部快通道单元（近 72h 热增量，跳过慢表）"
          >
            <Zap className="size-3.5" />
            {opsBusy === "fast" ? "快通道入队中..." : "一键快通道 (近72h)"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleCleanupZombies()}
            title="清理开发环境休眠/重启残留的僵尸 running/queued 任务与过期限流冷却"
          >
            <Wrench className="size-3.5" />
            {opsBusy === "zombie" ? "清理中..." : "清理僵尸任务"}
          </Button>
          <Button
            variant={isWorkerPaused ? "default" : "outline"}
            size="sm"
            disabled={opsBusy !== null}
            onClick={() => void handleToggleWorkerPause()}
            title={
              isWorkerPaused
                ? "恢复 Worker 自动双通道调度（auto）"
                : "下班或关机前一键安全暂停 Worker、保存当前页断点并释放运行态"
            }
          >
            {isWorkerPaused ? (
              <PlayCircle className="size-3.5" />
            ) : (
              <PauseCircle className="size-3.5" />
            )}
            {opsBusy === "pause"
              ? "处理中..."
              : isWorkerPaused
                ? "恢复自动调度"
                : "安全暂停 (关机前)"}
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
            刷新状态
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setProdImportOpen(true)}
            title="手动从生产 PostgreSQL 库（只读）导入 sync_ys_* 同步数据到本地"
          >
            <DatabaseBackup className="size-3.5 text-blue-600" />
            从生产库导入 YS 数据
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setJoinExportOpen(true)}
          >
            <FileSpreadsheet className="size-3.5" />
            组合关联导出
          </Button>
          <Button
            variant="outline"
            size="sm"
            render={<Link to="/platform/ys-sync/topology" />}
          >
            <GitFork className="size-3.5" />
            全屏拓扑视图
          </Button>
        </div>
      </div>

      {opsBanner && (
        <Alert>
          <ShieldCheck className="size-4" />
          <AlertTitle>同步运维操作结果</AlertTitle>
          <AlertDescription>{opsBanner}</AlertDescription>
        </Alert>
      )}

      {/* 下游消费影响提示（待同步/口径差异时自动提示受影响看板与 MRP 模块） */}
      <DownstreamImpactBanner statusData={statusData} />

      {/* 环境与硬熔断状态横幅 */}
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
            {statusData?.enabled
              ? "外部用友 API 同步已启用"
              : "当前环境已熔断用友 API 同步"}
          </span>
          <Badge variant="outline" className="font-mono text-[11px]">
            NODE_ENV: {statusData?.node_env ?? "—"}
          </Badge>
          <Badge variant="outline" className="font-mono text-[11px]">
            YS_SYNC_MODE: {statusData?.mode ?? "mock"}
          </Badge>
          <Badge
            variant={statusData?.enabled ? "default" : "secondary"}
            className="font-mono text-[11px]"
          >
            YS_SYNC_ENABLED: {String(statusData?.enabled ?? false)}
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
                ? `同步 Worker 最近心跳：${statusData.summary.worker_heartbeat_at}`
                : "同步 Worker 尚未上报心跳"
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
            调度模式:{" "}
            {isWorkerPaused
              ? "已暂停（可安全关机）"
              : `${settingsQuery.data?.worker_channel_mode ?? "auto"} (${String(
                  settingsQuery.data?.fast_channel_start_hour ?? 7,
                ).padStart(2, "0")}:00-${String(
                  settingsQuery.data?.fast_channel_end_hour ?? 22,
                ).padStart(2, "0")}:00)`}
          </Badge>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {statusData?.guard_message ??
            "正在校验环境级硬熔断状态（环境变量优先级高于库表配置）"}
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

      {/* 模块化标签页切换栏 */}
      <div className="flex flex-wrap gap-1.5 border-b pb-2">
        {(
          [
            {
              key: "watermarks",
              label: `概览与水位线 (${statusData?.summary.watermarks_count ?? 0})`,
              icon: ListChecks,
            },
            {
              key: "records",
              label: `单据镜像明细 (${(statusData?.summary.records_count ?? 0).toLocaleString("zh-CN")})`,
              icon: Database,
            },
            {
              key: "topology",
              label: "业财工程拓扑",
              icon: GitFork,
            },
            {
              key: "anomalies",
              label: `异常台账 (${statusData?.summary.open_anomalies_count ?? 0})`,
              icon: AlertTriangle,
            },
            {
              key: "backfill",
              label: `历史回补 (${statusData?.summary.backfill_jobs_count ?? 0})`,
              icon: History,
            },
            {
              key: "logs",
              label: "同步日志",
              icon: ScrollText,
            },
            {
              key: "config",
              label: "单元配置与全局设置",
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

      {/* 各业务子视图 */}
      {activeTab === "watermarks" && (
        <SyncWatermarksTab
          statusData={statusData}
          onOpenUnitRecords={(unitKey) => setTab("records", { unit: unitKey })}
        />
      )}

      {activeTab === "records" && (
        <SyncRecordsTab
          initialUnitKey={initialUnit}
          initialDomainGroup={initialGroup}
        />
      )}

      {activeTab === "topology" && (
        <SyncTopologyView
          onOpenUnitRecords={(unitKey, domainGroup) =>
            setTab("records", {
              unit: unitKey,
              ...(domainGroup ? { group: domainGroup } : {}),
            })
          }
          onOpenUnitAnomalies={(unitKey) =>
            setTab("anomalies", {
              anomalyUnit: unitKey,
              anomalyStatus: "open",
            })
          }
        />
      )}

      {activeTab === "anomalies" && (
        <SyncAnomaliesTab
          initialUnitKey={initialAnomalyUnit}
          initialStatus={initialAnomalyStatus}
        />
      )}

      {activeTab === "backfill" && <SyncBackfillTab statusData={statusData} />}

      {activeTab === "logs" && <SyncLogsTab />}

      {activeTab === "config" && <SyncConfigTab />}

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
