import {
  AlertCircle,
  CheckCircle2,
  Save,
  Settings2,
  ShieldAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  confirmUnitBackfillApi,
  fmtDateTime,
  type SyncUnitConfigItem,
  useSyncSettingsQuery,
  useUnitConfigsQuery,
  useUpdateSyncSettingsMutation,
  useUpdateUnitConfigMutation,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { Switch } from "#components/ui/switch";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function SyncConfigTab() {
  const settingsQuery = useSyncSettingsQuery();
  const unitConfigsQuery = useUnitConfigsQuery();
  const updateSettings = useUpdateSyncSettingsMutation();
  const updateUnitConfig = useUpdateUnitConfigMutation();
  const queryClient = useQueryClient();
  const [confirmingUnit, setConfirmingUnit] = useState<string | null>(null);

  const s = settingsQuery.data;
  const [devOpenApi, setDevOpenApi] = useState(false);
  const [syncSource, setSyncSource] = useState<"mock" | "openapi">("mock");
  const [qpsLimit, setQpsLimit] = useState("2");
  const [maxPages, setMaxPages] = useState("3");
  const [pageSize, setPageSize] = useState("50");
  const [autoNotify, setAutoNotify] = useState(true);
  const [autoSync, setAutoSync] = useState(false);
  const [defaultInterval, setDefaultInterval] = useState("60");
  // [YS_SYNC_CONTROL_PLANE_V3]
  const [workerChannelMode, setWorkerChannelMode] = useState<
    "auto" | "fast" | "slow" | "paused"
  >("auto");
  const [fastStartHour, setFastStartHour] = useState("18");
  const [fastEndHour, setFastEndHour] = useState("8");
  const [workerPollSeconds, setWorkerPollSeconds] = useState("30");
  // [YS_SYNC_V4_CONFIG]
  const [freezeGraceDays, setFreezeGraceDays] = useState("7");
  const [weekdayReconcileWindowDays, setWeekdayReconcileWindowDays] = useState("180");
  const [daytimeQpsLimit, setDaytimeQpsLimit] = useState("2");
  const [nightQpsLimit, setNightQpsLimit] = useState("5");
  const [nightReconcileEnabled, setNightReconcileEnabled] = useState(true);
  const [syncTimeScopeMode, setSyncTimeScopeMode] = useState<"all" | "since_year" | "recent_months">("all");
  const [syncTimeScopeValue, setSyncTimeScopeValue] = useState("2026");
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const [unitDrafts, setUnitDrafts] = useState<
    Record<string, { auto_sync_enabled: boolean; interval_minutes: number }>
  >({});

  useEffect(() => {
    if (!s) return;
    setDevOpenApi(s.dev_open_api_enabled);
    setSyncSource(s.sync_source === "openapi" ? "openapi" : "mock");
    setQpsLimit(String(s.qps_limit));
    setMaxPages(String(s.max_pages_per_run));
    setPageSize(String(s.page_size));
    setAutoNotify(s.auto_notify_on_anomaly);
    setAutoSync(s.auto_sync_enabled);
    setDefaultInterval(String(s.default_interval_minutes));
    const mode = s.worker_channel_mode;
    setWorkerChannelMode(
      mode === "fast" || mode === "slow" || mode === "paused" ? mode : "auto",
    );
    setFastStartHour(String(s.fast_channel_start_hour ?? 18));
    setFastEndHour(String(s.fast_channel_end_hour ?? 8));
    setWorkerPollSeconds(String(s.worker_poll_seconds ?? 30));
    setFreezeGraceDays(String(s.freeze_grace_days ?? 7));
    setWeekdayReconcileWindowDays(String(s.weekday_reconcile_window_days ?? 180));
    setDaytimeQpsLimit(String(s.daytime_qps_limit ?? 2));
    setNightQpsLimit(String(s.night_qps_limit ?? 5));
    setNightReconcileEnabled(s.night_reconcile_enabled ?? true);
    const sm = s.sync_time_scope_mode;
    setSyncTimeScopeMode(sm === "since_year" || sm === "recent_months" ? sm : "all");
    setSyncTimeScopeValue(String(s.sync_time_scope_value ?? 2026));
  }, [s]);

  const handleSaveSettings = async () => {
    setFeedback(null);
    try {
      await updateSettings.mutateAsync({
        dev_open_api_enabled: devOpenApi,
        sync_source: syncSource,
        qps_limit: Math.min(10, Math.max(1, Number(qpsLimit) || 2)),
        max_pages_per_run: Math.min(200, Math.max(1, Number(maxPages) || 3)),
        page_size: Math.min(200, Math.max(10, Number(pageSize) || 50)),
        auto_notify_on_anomaly: autoNotify,
        auto_sync_enabled: autoSync,
        default_interval_minutes: Math.min(
          10080,
          Math.max(5, Number(defaultInterval) || 60),
        ),
        worker_channel_mode: workerChannelMode,
        fast_channel_start_hour: Math.min(23, Math.max(0, Number(fastStartHour) || 0)),
        fast_channel_end_hour: Math.min(24, Math.max(0, Number(fastEndHour) || 0)),
        worker_poll_seconds: Math.min(600, Math.max(10, Number(workerPollSeconds) || 30)),
        freeze_grace_days: Math.min(90, Math.max(0, Number(freezeGraceDays) || 0)),
        weekday_reconcile_window_days: Math.min(
          730,
          Math.max(15, Number(weekdayReconcileWindowDays) || 180),
        ),
        daytime_qps_limit: Math.min(10, Math.max(1, Number(daytimeQpsLimit) || 2)),
        night_qps_limit: Math.min(10, Math.max(1, Number(nightQpsLimit) || 5)),
        night_reconcile_enabled: nightReconcileEnabled,
        sync_time_scope_mode: syncTimeScopeMode,
        sync_time_scope_value: Math.max(1, Number(syncTimeScopeValue) || (syncTimeScopeMode === "recent_months" ? 12 : 2026)),
      });
      setFeedback({
        type: "success",
        text: "全局同步设置与 Worker 控制面已保存（Worker 下个周期即时生效，无需重启）。",
      });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "保存全局设置失败",
      });
    }
  };

  const getDraft = (u: SyncUnitConfigItem) =>
    unitDrafts[u.id] ?? {
      auto_sync_enabled: u.auto_sync_enabled,
      interval_minutes: u.interval_minutes,
    };

  const handleConfirmUnit = async (u: SyncUnitConfigItem) => {
    if (confirmingUnit) return;
    setConfirmingUnit(u.id);
    setFeedback(null);
    try {
      const res = await confirmUnitBackfillApi(u.id);
      setFeedback({ type: "success", text: res.message });
      await queryClient.invalidateQueries({ queryKey: ["sync"] });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "确认首次同步完成失败",
      });
    } finally {
      setConfirmingUnit(null);
    }
  };

  const handleSaveUnit = async (u: SyncUnitConfigItem) => {
    setFeedback(null);
    const d = getDraft(u);
    try {
      await updateUnitConfig.mutateAsync({
        unitKey: u.id,
        payload: {
          auto_sync_enabled: d.auto_sync_enabled,
          interval_minutes: Math.min(10080, Math.max(5, d.interval_minutes)),
        },
      });
      setFeedback({ type: "success", text: `同步单元 ${u.id} 配置已更新。` });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "更新单元配置失败",
      });
    }
  };

  return (
    <div className="space-y-4">
      {feedback && (
        <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "保存失败" : "配置已生效"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 全局同步设置 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <Settings2 className="size-4 text-primary" />
            全局同步设置（sync_ys_settings）
          </CardTitle>
          <Button
            size="sm"
            onClick={() => void handleSaveSettings()}
            disabled={updateSettings.isPending || settingsQuery.isLoading}
          >
            <Save className="size-3.5" />
            {updateSettings.isPending ? "保存中…" : "保存全局设置"}
          </Button>
        </CardHeader>

        <CardContent className="space-y-4 text-xs">
          {s && !s.env_sync_enabled && (
            <Alert>
              <ShieldAlert />
              <AlertTitle>环境变量级硬熔断优先生效</AlertTitle>
              <AlertDescription>
                当前容器环境变量 <code>YS_SYNC_ENABLED=false</code>（模式：
                <code>{s.env_sync_mode}</code>
                ）。即使此处将数据库自动同步开关置为开启，API 触发与 Worker 调度仍会被强制熔断拦截。
              </AlertDescription>
            </Alert>
          )}

          {settingsQuery.isLoading ? (
            <Skeleton className="h-24 w-full" />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="space-y-1">
                <span className="text-muted-foreground">数据源偏好</span>
                <select
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  value={syncSource}
                  onChange={(e) =>
                    setSyncSource(
                      e.target.value === "openapi" ? "openapi" : "mock",
                    )
                  }
                >
                  <option value="mock">mock（本地模拟）</option>
                  <option value="openapi">openapi（用友直连）</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">QPS 限流 (1~10)</span>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  className="h-8 text-xs"
                  value={qpsLimit}
                  onChange={(e) => setQpsLimit(e.target.value)}
                />
                <span className="block text-[10px] text-muted-foreground">
                  全局跨任务/worker 串行生效；实际生效值取本设置与 .env
                  YS_SYNC_QPS_LIMIT 的较小值
                </span>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  单次最大页数 (1~200)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={200}
                  className="h-8 text-xs"
                  value={maxPages}
                  onChange={(e) => setMaxPages(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">单页条数 (10~200)</span>
                <Input
                  type="number"
                  min={10}
                  max={200}
                  className="h-8 text-xs"
                  value={pageSize}
                  onChange={(e) => setPageSize(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  默认调度间隔（分钟）
                </span>
                <Input
                  type="number"
                  min={5}
                  max={10080}
                  className="h-8 text-xs"
                  value={defaultInterval}
                  onChange={(e) => setDefaultInterval(e.target.value)}
                />
              </label>

              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>开发期 OpenAPI 开关</span>
                <Switch
                  checked={devOpenApi}
                  onCheckedChange={setDevOpenApi}
                />
              </div>

              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>库表自动同步开关</span>
                <Switch checked={autoSync} onCheckedChange={setAutoSync} />
              </div>

              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>异常自动通知责任人</span>
                <Switch checked={autoNotify} onCheckedChange={setAutoNotify} />
              </div>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  Worker 调度通道模式（实时同步命令行）
                </span>
                <select
                  className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                  value={workerChannelMode}
                  onChange={(e) => {
                    const v = e.target.value;
                    setWorkerChannelMode(
                      v === "fast" || v === "slow" || v === "paused" ? v : "auto",
                    );
                  }}
                >
                  <option value="auto">auto（夜间18-08加速+对账 / 白天08-18核心慢速）</option>
                  <option value="fast">fast（强制全量拓扑加速模式）</option>
                  <option value="slow">slow（强制仅 15 张业务闭环核心表慢速保鲜）</option>
                  <option value="paused">paused（安全暂停自动调度）</option>
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速开始小时 (CST 0~23，默认 18)
                </span>
                <Input
                  type="number"
                  min={0}
                  max={23}
                  className="h-8 text-xs"
                  value={fastStartHour}
                  onChange={(e) => setFastStartHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速结束小时 (CST 0~24，默认 8，支持跨零点)
                </span>
                <Input
                  type="number"
                  min={0}
                  max={24}
                  className="h-8 text-xs"
                  value={fastEndHour}
                  onChange={(e) => setFastEndHour(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  Worker 轮询周期（秒 10~600）
                </span>
                <Input
                  type="number"
                  min={10}
                  max={600}
                  className="h-8 text-xs"
                  value={workerPollSeconds}
                  onChange={(e) => setWorkerPollSeconds(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  终态冻结缓冲观察期（天 0~90，默认 7）
                </span>
                <Input
                  type="number"
                  min={0}
                  max={90}
                  className="h-8 text-xs"
                  value={freezeGraceDays}
                  onChange={(e) => setFreezeGraceDays(e.target.value)}
                />
                <span className="block text-[10px] text-muted-foreground">
                  单据结案/关闭满该天数后自动冻结，不再重复扫描
                </span>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  平日大表滑动对账窗口（天 15~730，默认 180）
                </span>
                <Input
                  type="number"
                  min={15}
                  max={730}
                  className="h-8 text-xs"
                  value={weekdayReconcileWindowDays}
                  onChange={(e) => setWeekdayReconcileWindowDays(e.target.value)}
                />
                <span className="block text-[10px] text-muted-foreground">
                  &gt;3 万行大表平日每晚核对该天数内删单，周六晚执行全历史深扫
                </span>
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  白天核心慢速 QPS 上限 (1~10)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  className="h-8 text-xs"
                  value={daytimeQpsLimit}
                  onChange={(e) => setDaytimeQpsLimit(e.target.value)}
                />
              </label>

              <label className="space-y-1">
                <span className="text-muted-foreground">
                  夜间加速同步 QPS 上限 (1~10)
                </span>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  className="h-8 text-xs"
                  value={nightQpsLimit}
                  onChange={(e) => setNightQpsLimit(e.target.value)}
                />
              </label>

              <div className="flex items-center justify-between rounded-lg border px-3 py-2">
                <span>夜间自动冻结与对账</span>
                <Switch
                  checked={nightReconcileEnabled}
                  onCheckedChange={setNightReconcileEnabled}
                />
              </div>

              <label className="flex flex-col gap-1">
                <span className="text-muted-foreground">
                  单据同步时间范围（主数据自动豁免）
                </span>
                <select
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  value={syncTimeScopeMode}
                  onChange={(e) => {
                    const next = e.target.value as "all" | "since_year" | "recent_months";
                    setSyncTimeScopeMode(next);
                    if (next === "since_year" && Number(syncTimeScopeValue) < 2000) {
                      setSyncTimeScopeValue("2026");
                    } else if (next === "recent_months" && Number(syncTimeScopeValue) > 120) {
                      setSyncTimeScopeValue("12");
                    }
                  }}
                >
                  <option value="all">全量历史（不限年份/月份）</option>
                  <option value="since_year">按起始年份（如仅同步 2026 年及以后）</option>
                  <option value="recent_months">按滚动近 N 个月（如近 6 / 12 个月）</option>
                </select>
              </label>

              {syncTimeScopeMode !== "all" && (
                <label className="flex flex-col gap-1">
                  <span className="text-muted-foreground">
                    {syncTimeScopeMode === "since_year"
                      ? "同步起始年份（更早年份不再拉取更新）"
                      : "同步近 N 个月（常用：6 或 12）"}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Input
                      type="number"
                      min={syncTimeScopeMode === "since_year" ? 2020 : 1}
                      max={syncTimeScopeMode === "since_year" ? 2035 : 60}
                      className="h-8 text-xs"
                      value={syncTimeScopeValue}
                      onChange={(e) => setSyncTimeScopeValue(e.target.value)}
                    />
                    {syncTimeScopeMode === "since_year" ? (
                      <>
                        <Button type="button" size="xs" variant="outline" onClick={() => setSyncTimeScopeValue("2026")}>2026+</Button>
                        <Button type="button" size="xs" variant="outline" onClick={() => setSyncTimeScopeValue("2025")}>2025+</Button>
                      </>
                    ) : (
                      <>
                        <Button type="button" size="xs" variant="outline" onClick={() => setSyncTimeScopeValue("6")}>近6月</Button>
                        <Button type="button" size="xs" variant="outline" onClick={() => setSyncTimeScopeValue("12")}>近12月</Button>
                      </>
                    )}
                  </div>
                </label>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* 同步单元配置表 */}
      <Card size="sm">
        <CardHeader>
          <CardTitle className="text-sm">
            同步单元调度配置（sync_ys_unit_configs · 共{" "}
            {unitConfigsQuery.data?.length ?? 0} 项）
          </CardTitle>
        </CardHeader>
        <CardContent>
          {unitConfigsQuery.isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-9 w-full" />
              ))}
            </div>
          ) : (
            <div className="max-h-[55vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[900px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-2.5 py-2">单元编码</th>
                    <th className="px-2.5 py-2">自动同步</th>
                    <th className="px-2.5 py-2">调度间隔(分)</th>
                    <th className="px-2.5 py-2">回补状态</th>
                    <th className="px-2.5 py-2 text-right">远端总数</th>
                    <th className="px-2.5 py-2">最近运行</th>
                    <th className="px-2.5 py-2">最近摘要</th>
                    <th className="px-2.5 py-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(unitConfigsQuery.data ?? []).map((u) => {
                    const draft = getDraft(u);
                    const saving =
                      updateUnitConfig.isPending &&
                      updateUnitConfig.variables?.unitKey === u.id;
                    return (
                      <tr key={u.id} className="hover:bg-muted/30">
                        <td className="px-2.5 py-2 font-mono font-medium">
                          {u.id}
                        </td>
                        <td className="px-2.5 py-2">
                          <Switch
                            size="sm"
                            checked={draft.auto_sync_enabled}
                            onCheckedChange={(checked) =>
                              setUnitDrafts((prev) => ({
                                ...prev,
                                [u.id]: { ...draft, auto_sync_enabled: checked },
                              }))
                            }
                          />
                        </td>
                        <td className="px-2.5 py-2">
                          <Input
                            type="number"
                            min={5}
                            max={10080}
                            className="h-7 w-20 text-xs"
                            value={draft.interval_minutes}
                            onChange={(e) =>
                              setUnitDrafts((prev) => ({
                                ...prev,
                                [u.id]: {
                                  ...draft,
                                  interval_minutes:
                                    Number(e.target.value) || 60,
                                },
                              }))
                            }
                          />
                        </td>
                        <td className="px-2.5 py-2">
                          <StatusToneBadge
                            tone={u.backfill_done ? "success" : "info"}
                          >
                            {u.backfill_done
                              ? "已完成"
                              : `待续拉 P${u.backfill_next_page}`}
                          </StatusToneBadge>
                        </td>
                        <td className="px-2.5 py-2 text-right font-mono">
                          {u.remote_total !== null
                            ? u.remote_total.toLocaleString("zh-CN")
                            : "—"}
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-muted-foreground">
                          {fmtDateTime(u.last_run_at)}
                        </td>
                        <td
                          className="max-w-[220px] truncate px-2.5 py-2 text-muted-foreground"
                          title={u.last_run_message ?? ""}
                        >
                          {u.last_run_message || "—"}
                        </td>
                        <td className="px-2.5 py-2 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            {!u.backfill_done && (
                              <Button
                                size="xs"
                                variant="secondary"
                                disabled={confirmingUnit === u.id}
                                title="确认首次同步已完成：后续仅按水位增量，不再参与全量/按月切片"
                                onClick={() => void handleConfirmUnit(u)}
                              >
                                {confirmingUnit === u.id
                                  ? "确认中…"
                                  : "确认首同步完成"}
                              </Button>
                            )}
                            <Button
                              size="xs"
                              variant="outline"
                              disabled={saving}
                              onClick={() => void handleSaveUnit(u)}
                            >
                              {saving ? "保存中…" : "保存"}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
