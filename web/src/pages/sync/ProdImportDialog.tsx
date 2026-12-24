import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  DatabaseBackup,
  Loader2,
  Play,
  PlugZap,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  clearLocalSyncDataApi,
  fetchProdImportStatusApi,
  type ProdImportStatusResponse,
  type ProdImportTestResponse,
  startProdImportApi,
  testProdImportConnectionApi,
} from "../../api/sync";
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
import { Input } from "#components/ui/input";

interface ProdImportDialogProps {
  readonly open: boolean;
  readonly onOpenChange: (open: boolean) => void;
  readonly onImportCompleted?: () => void;
}

export function ProdImportDialog({
  open,
  onOpenChange,
  onImportCompleted,
}: ProdImportDialogProps) {
  const [statusData, setStatusData] = useState<ProdImportStatusResponse | null>(
    null,
  );
  const [loadingStatus, setLoadingStatus] = useState(false);
  const [selectedTables, setSelectedTables] = useState<string[]>([]);
  const [showConnEdit, setShowConnEdit] = useState(false);

  const [host, setHost] = useState("");
  const [port, setPort] = useState("15432");
  const [database, setDatabase] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ProdImportTestResponse | null>(
    null,
  );
  const [starting, setStarting] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearNotice, setClearNotice] = useState<string | null>(null);
  const [clearAllBefore, setClearAllBefore] = useState(true);
  const [autoRefreshWide, setAutoRefreshWide] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [wasRunning, setWasRunning] = useState(false);

  const loadStatus = async (initDefaults = false) => {
    setLoadingStatus(true);
    try {
      const res = await fetchProdImportStatusApi();
      setStatusData(res);
      if (initDefaults) {
        setHost(res.default_host);
        setPort(String(res.default_port));
        setDatabase(res.default_database);
        setUsername(res.default_username);
        setSelectedTables(
          res.available_tables
            .filter((t) => t.default_selected)
            .map((t) => t.table_name),
        );
        if (!res.password_configured) {
          setShowConnEdit(true);
        }
      }
      if (res.job.status === "running") {
        setWasRunning(true);
      } else if (wasRunning && res.job.status === "succeeded") {
        setWasRunning(false);
        onImportCompleted?.();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingStatus(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setClearNotice(null);
    setTestResult(null);
    void loadStatus(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const isRunning = statusData?.job.status === "running";

  useEffect(() => {
    if (!open || !isRunning) return;
    const timer = window.setInterval(() => {
      void loadStatus(false);
    }, 1500);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, isRunning, wasRunning]);

  const connPayload = () => ({
    host: host.trim() || undefined,
    port: Number(port) || undefined,
    database: database.trim() || undefined,
    username: username.trim() || undefined,
    password: password || undefined,
  });

  const handleTest = async () => {
    setTesting(true);
    setErrorMsg(null);
    setTestResult(null);
    try {
      const res = await testProdImportConnectionApi(connPayload());
      setTestResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(false);
    }
  };

  const handleStart = async () => {
    if (selectedTables.length === 0) {
      setErrorMsg("请至少勾选一张 sync_ys_* 表。");
      return;
    }
    setStarting(true);
    setErrorMsg(null);
    setClearNotice(null);
    try {
      await startProdImportApi({
        tables: selectedTables,
        clear_all_before_import: clearAllBefore,
        auto_refresh_wide_tables: autoRefreshWide,
        ...connPayload(),
      });
      setWasRunning(true);
      await loadStatus(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setStarting(false);
    }
  };

  const handleClearLocalOnly = async () => {
    const tgt = statusData?.target_summary ?? "本地开发库";
    const ok = window.confirm(
      `确认彻底清空本地目标库 (${tgt}) 的全部 YS 同步表与三大经营分析宽表吗？\n\n（仅作用于本地 127.0.0.1 测试库，绝不触碰生产源库）`,
    );
    if (!ok) return;
    setClearing(true);
    setErrorMsg(null);
    setClearNotice(null);
    try {
      const res = await clearLocalSyncDataApi(true);
      setClearNotice(res.message);
      onImportCompleted?.();
      await loadStatus(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setClearing(false);
    }
  };

  const toggleTable = (name: string) => {
    setSelectedTables((prev) =>
      prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name],
    );
  };

  const job = statusData?.job;
  const progressPct =
    job && job.total_tables > 0
      ? Math.round((job.completed_tables / job.total_tables) * 100)
      : 0;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[88vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            <DatabaseBackup className="size-4 text-blue-600" />
            从生产数据库手动导入 YS 同步数据
          </DialogTitle>
          <DialogDescription className="text-xs leading-relaxed">
            仅在您手动点击后执行一次，绝不自动定时拉取；源库强制只读事务，仅覆盖本地{" "}
            <code>sync_ys_*</code> 同步表，不影响本地账号、全员需求台账等其他表。
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs">
          {/* 安全检查状态 */}
          {statusData && !statusData.allowed && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>安全硬锁已阻止导入</AlertTitle>
              <AlertDescription>{statusData.block_reason}</AlertDescription>
            </Alert>
          )}

          {/* 源库 -> 目标库摘要 */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 dark:border-border dark:bg-muted/30">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-1">
                <div>
                  <span className="font-semibold text-slate-500">生产源库（只读）：</span>
                  <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-900 dark:bg-card dark:text-foreground">
                    {username || statusData?.default_username}@
                    {host || statusData?.default_host}:
                    {port || statusData?.default_port}/
                    {database || statusData?.default_database}
                  </code>
                </div>
                <div>
                  <span className="font-semibold text-slate-500">本地目标库：</span>
                  <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-emerald-700 dark:bg-card">
                    {statusData?.target_summary ?? "加载中..."}
                  </code>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <Badge
                  variant={
                    statusData?.password_configured ? "secondary" : "outline"
                  }
                >
                  {statusData?.password_configured
                    ? ".env 已配置密码"
                    : "需填写临时密码"}
                </Badge>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowConnEdit((v) => !v)}
                >
                  {showConnEdit ? (
                    <>
                      收起连接参数 <ChevronUp className="size-3.5" />
                    </>
                  ) : (
                    <>
                      修改连接参数 <ChevronDown className="size-3.5" />
                    </>
                  )}
                </Button>
              </div>
            </div>

            {showConnEdit && (
              <div className="mt-3 grid grid-cols-1 gap-2 border-t border-slate-200 pt-3 sm:grid-cols-2 dark:border-border">
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">生产库 IP / Host</span>
                  <Input
                    value={host}
                    onChange={(e) => setHost(e.target.value)}
                    placeholder="192.168.60.206"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">端口</span>
                  <Input
                    value={port}
                    onChange={(e) => setPort(e.target.value)}
                    placeholder="15432"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">数据库名</span>
                  <Input
                    value={database}
                    onChange={(e) => setDatabase(e.target.value)}
                    placeholder="ironman_prod"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-500">账号</span>
                  <Input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="ironman-app"
                    className="h-8 text-xs"
                  />
                </label>
                <label className="space-y-1 sm:col-span-2">
                  <span className="text-[11px] text-slate-500">
                    密码（留空则使用后端 .env 的 PROD_IMPORT_PASSWORD；仅本次请求内存使用，不落盘）
                  </span>
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder={
                      statusData?.password_configured
                        ? "已从 .env 读取，如需临时覆盖可在此输入"
                        : "请输入生产源库密码"
                    }
                    className="h-8 text-xs"
                  />
                </label>
              </div>
            )}
          </div>

          {/* 连通性测试结果 */}
          {testResult && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 dark:border-emerald-900/50 dark:bg-emerald-950/20">
              <div className="flex items-center gap-1.5 font-semibold text-emerald-800 dark:text-emerald-300">
                <ShieldCheck className="size-4" />
                {testResult.message}
              </div>
              <div className="mt-1 text-[11px] text-emerald-700/80">
                {testResult.source_summary} · {testResult.server_version}
              </div>
            </div>
          )}

          {/* 表选择列表 */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700 dark:text-foreground">
                选择要导入的 YS 同步表（已选 {selectedTables.length}/
                {statusData?.available_tables.length ?? 0}）
              </span>
              <div className="flex items-center gap-2 text-[11px]">
                <button
                  type="button"
                  className="text-blue-600 hover:underline"
                  onClick={() =>
                    setSelectedTables(
                      statusData?.available_tables.map((t) => t.table_name) ??
                        [],
                    )
                  }
                >
                  全选
                </button>
                <button
                  type="button"
                  className="text-slate-500 hover:underline"
                  onClick={() =>
                    setSelectedTables(
                      statusData?.available_tables
                        .filter((t) => t.default_selected)
                        .map((t) => t.table_name) ?? [],
                    )
                  }
                >
                  仅核心表(不含日志)
                </button>
              </div>
            </div>

            <div className="grid max-h-52 grid-cols-1 gap-1.5 overflow-y-auto rounded-xl border border-slate-200 p-2 sm:grid-cols-2 dark:border-border">
              {(statusData?.available_tables ?? []).map((tbl) => {
                const checked = selectedTables.includes(tbl.table_name);
                const testedRow = testResult?.tables.find(
                  (x) => x.table_name === tbl.table_name,
                );
                const importedCnt = job?.per_table_counts[tbl.table_name];
                return (
                  <label
                    key={tbl.table_name}
                    className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 transition ${
                      checked
                        ? "border-blue-200 bg-blue-50/60 dark:border-blue-900/50 dark:bg-blue-950/20"
                        : "border-transparent bg-slate-50/70 dark:bg-muted/20"
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={isRunning}
                        onChange={() => toggleTable(tbl.table_name)}
                        className="size-3.5 accent-blue-600"
                      />
                      <div className="min-w-0">
                        <div className="truncate font-medium text-slate-800 dark:text-foreground">
                          {tbl.label}
                        </div>
                        <div className="truncate font-mono text-[10px] text-slate-400">
                          {tbl.table_name}
                        </div>
                      </div>
                    </div>
                    <div className="shrink-0 text-right font-mono text-[11px]">
                      {importedCnt !== undefined ? (
                        <span className="font-semibold text-emerald-700">
                          ✓ {importedCnt.toLocaleString("zh-CN")}
                        </span>
                      ) : testedRow ? (
                        <span className="text-slate-600">
                          {testedRow.exists
                            ? testedRow.row_count.toLocaleString("zh-CN")
                            : "源库无此表"}
                        </span>
                      ) : null}
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          {/* 导入前清理与导入后重算选项 */}
          <div className="space-y-1.5 rounded-xl border border-slate-200 bg-slate-50/70 p-2.5 dark:border-border dark:bg-muted/20">
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={clearAllBefore}
                disabled={isRunning}
                onChange={(e) => setClearAllBefore(e.target.checked)}
                className="size-3.5 accent-blue-600"
              />
              <span className="font-medium text-slate-800 dark:text-foreground">
                同步前先彻底清空本地 127.0.0.1 全部旧同步表（推荐，确保零残留脏数据）
              </span>
            </label>
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={autoRefreshWide}
                disabled={isRunning}
                onChange={(e) => setAutoRefreshWide(e.target.checked)}
                className="size-3.5 accent-blue-600"
              />
              <span className="font-medium text-slate-800 dark:text-foreground">
                同步完成后自动重算本地三大经营宽表（订单毛利 / 应收台账 / MRP 项目毛利）
              </span>
            </label>
          </div>

          {clearNotice && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/20 dark:text-emerald-300">
              <div className="flex items-center gap-1.5 font-semibold">
                <CheckCircle2 className="size-4" />
                {clearNotice}
              </div>
            </div>
          )}

          {/* 实时导入进度 / 上次执行结果 */}
          {job && job.status !== "idle" && (
            <div
              className={`rounded-xl border p-3 ${
                job.status === "running"
                  ? "border-blue-200 bg-blue-50/60"
                  : job.status === "succeeded"
                    ? "border-emerald-200 bg-emerald-50/60"
                    : "border-red-200 bg-red-50/60"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold">
                  {job.status === "running" && (
                    <>
                      <Loader2 className="size-4 animate-spin text-blue-600" />
                      <span className="text-blue-900">
                        正在导入：{job.current_table ?? "准备中..."}（
                        {job.completed_tables}/{job.total_tables}）
                      </span>
                    </>
                  )}
                  {job.status === "succeeded" && (
                    <>
                      <CheckCircle2 className="size-4 text-emerald-600" />
                      <span className="text-emerald-900">
                        导入完成：共 {job.total_rows.toLocaleString("zh-CN")} 行，耗时{" "}
                        {job.elapsed_seconds}s
                      </span>
                    </>
                  )}
                  {job.status === "failed" && (
                    <>
                      <AlertTriangle className="size-4 text-red-600" />
                      <span className="text-red-900">导入失败</span>
                    </>
                  )}
                </div>
                <span className="font-mono text-[11px] text-slate-600">
                  {progressPct}%
                </span>
              </div>

              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-white/80">
                <div
                  className={`h-full transition-all duration-300 ${
                    job.status === "failed"
                      ? "bg-red-500"
                      : job.status === "succeeded"
                        ? "bg-emerald-500"
                        : "bg-blue-600"
                  }`}
                  style={{ width: `${Math.max(progressPct, isRunning ? 8 : 0)}%` }}
                />
              </div>

              {job.wide_tables_refresh && (
                <div className="mt-2 text-[11px] font-medium text-emerald-800">
                  ✓ {job.wide_tables_refresh.message}
                </div>
              )}

              {job.error_message && (
                <div className="mt-2 text-[11px] text-red-700">
                  {job.error_message}
                </div>
              )}
            </div>
          )}

          {errorMsg && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>操作提示</AlertTitle>
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          )}
        </div>

        <DialogFooter className="flex flex-wrap items-center justify-between gap-2 sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={testing || isRunning || clearing || loadingStatus}
              onClick={() => void handleTest()}
            >
              {testing ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <PlugZap className="size-3.5" />
              )}
              {testing ? "测试连接中..." : "测试连接"}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={!statusData?.allowed || clearing || isRunning || starting}
              onClick={() => void handleClearLocalOnly()}
              title="仅清空本地 127.0.0.1 测试库同步数据与三大宽表"
            >
              {clearing ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Trash2 className="size-3.5" />
              )}
              {clearing ? "清空中..." : "仅清空本地同步数据"}
            </Button>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onOpenChange(false)}
            >
              关闭
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={
                !statusData?.allowed ||
                starting ||
                clearing ||
                isRunning ||
                selectedTables.length === 0
              }
              onClick={() => void handleStart()}
            >
              {starting || isRunning ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Play className="size-3.5" />
              )}
              {isRunning
                ? "正在同步生产数据..."
                : clearAllBefore
                  ? "清空并同步生产数据"
                  : "开始同步生产数据"}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
