import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileWarning,
  GitCompare,
  History,
  Mail,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { useState } from "react";
import {
  ACK_STATUS_LABELS,
  downloadMrpAuditIssuesCsv,
  fmtAuditDateTime,
  fmtAuditDuration,
  useMrpAuditOverviewQuery,
  useTriggerMrpAuditMutation,
  type MrpAuditAckStatus,
} from "../../api/mrp-audit";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { BomDiffTab } from "./BomDiffTab";
import { CodeMismatchTab } from "./CodeMismatchTab";
import { EmailPreviewDialog } from "./EmailPreviewDialog";
import { MissingBomTab } from "./MissingBomTab";
import { RunsTab } from "./RunsTab";
import {
  AckIssueDialog,
  RunStatusBadge,
  type AckDialogState,
} from "./shared";

type TabKey = "missing-bom" | "code-mismatch" | "bom-diff" | "runs";

const ACK_FILTERS: readonly { value: MrpAuditAckStatus; label: string }[] = [
  { value: "OPEN", label: ACK_STATUS_LABELS.OPEN },
  { value: "ACKNOWLEDGED", label: ACK_STATUS_LABELS.ACKNOWLEDGED },
  { value: "IGNORED_WHITELIST", label: ACK_STATUS_LABELS.IGNORED_WHITELIST },
  { value: "RESOLVED", label: ACK_STATUS_LABELS.RESOLVED },
];

const TAB_RULE_MAP: Record<Exclude<TabKey, "runs">, string> = {
  "missing-bom": "MISSING_BOM",
  "code-mismatch": "CODE_MISMATCH",
  "bom-diff": "BOM_DIFF",
};

function KpiCard({
  icon,
  label,
  value,
  sub,
  highlight,
  extra,
  onClick,
}: {
  readonly icon: React.ReactNode;
  readonly label: string;
  readonly value: string;
  readonly sub: string;
  readonly highlight?: boolean;
  readonly extra?: React.ReactNode;
  readonly onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-xl border p-3 text-left transition hover:border-primary/60 hover:bg-muted/30 ${
        highlight
          ? "border-red-500/30 bg-red-500/[0.04]"
          : "border-border bg-card"
      }`}
    >
      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5 font-medium">{icon}{label}</span>
        <span className="text-[10px]">点击联动筛选 →</span>
      </div>
      <div className="mt-1.5 text-2xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 text-[11px] text-muted-foreground">{sub}</div>
      {extra && <div className="mt-1.5 flex flex-wrap items-center gap-1">{extra}</div>}
    </button>
  );
}

export default function MrpAuditPage() {
  const [activeTab, setActiveTab] = useState<TabKey>("missing-bom");
  const [ackStatus, setAckStatus] = useState<MrpAuditAckStatus>("OPEN");
  const [severity, setSeverity] = useState("");
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [page, setPage] = useState(1);
  const [ackState, setAckState] = useState<AckDialogState | null>(null);
  const [previewRunId, setPreviewRunId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const overviewQuery = useMrpAuditOverviewQuery();
  const triggerMutation = useTriggerMrpAuditMutation();
  const overview = overviewQuery.data;
  const latestRun = overview?.latestRun ?? null;
  const kpis = overview?.kpis;
  const scheduler = overview?.scheduler;

  // RESOLVED 仅存在于历史批次，查询时不限定 run_id；其余状态默认聚焦最新批次
  const effectiveRunId =
    activeTab === "runs" || ackStatus === "RESOLVED"
      ? undefined
      : latestRun?.id;

  const resetPage = () => setPage(1);

  const switchTab = (tab: TabKey) => {
    setActiveTab(tab);
    resetPage();
  };

  const handleTrigger = async () => {
    setFeedback(null);
    try {
      const run = await triggerMutation.mutateAsync();
      const summary = run.summary as {
        totals?: { total?: number; critical?: number };
      };
      setFeedback({
        type: run.status === "SUCCESS" ? "success" : "error",
        text:
          run.status === "SUCCESS"
            ? `只读巡检已完成：批次 ${run.runNo}，发现 ${summary.totals?.total ?? 0} 项异常（高危 ${summary.totals?.critical ?? 0} 项），耗时 ${fmtAuditDuration(run.durationMs)}。`
            : `巡检批次 ${run.runNo} 状态：${run.status}${run.errorMessage ? `（${run.errorMessage}）` : ""}`,
      });
      setPage(1);
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "触发巡检失败",
      });
    }
  };

  const handleExport = async () => {
    if (activeTab === "runs") return;
    setFeedback(null);
    try {
      await downloadMrpAuditIssuesCsv({
        run_id: effectiveRunId,
        rule_code: TAB_RULE_MAP[activeTab],
        ack_status: ackStatus || undefined,
        severity: severity || undefined,
        keyword: keyword || undefined,
      });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "CSV 导出失败",
      });
    }
  };

  const handlePreviewLatest = () => {
    if (!latestRun) {
      setFeedback({
        type: "error",
        text: "暂无巡检批次，请先点击「立即只读巡检」生成首批评次后再预览邮件。",
      });
      return;
    }
    setPreviewRunId(latestRun.id);
  };

  const handleKpiPending = () => {
    if (activeTab === "runs") setActiveTab("missing-bom");
    setAckStatus("OPEN");
    setSeverity("");
    setKeyword("");
    setKeywordInput("");
    resetPage();
  };

  const trend = overview?.trend ?? [];
  const maxTrend = Math.max(1, ...trend.map((p) => p.total));
  const tabs: readonly { key: TabKey; label: string; icon: React.ReactNode; count?: number }[] = [
    {
      key: "missing-bom",
      label: "① 无 BOM 订单清单",
      icon: <FileWarning className="size-3.5" />,
      count: kpis?.missingBomIssueCount,
    },
    {
      key: "code-mismatch",
      label: "② 编码错位清单",
      icon: <AlertCircle className="size-3.5" />,
      count: kpis?.codeMismatchTotal,
    },
    {
      key: "bom-diff",
      label: "③ BOM 变更 Diff 监控",
      icon: <GitCompare className="size-3.5" />,
      count: kpis?.bomDiffTotal,
    },
    {
      key: "runs",
      label: "④ 巡检历史与邮件日志",
      icon: <History className="size-3.5" />,
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            L4 经营与供应链决策 › MRP 数据门禁只读巡检
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            MRP 数据门禁只读巡检
          </h1>
          <p className="max-w-4xl text-xs leading-relaxed text-muted-foreground">
            严格只读巡检用友 YonSuite 与本地镜像：无有效 BOM 拦截、销售订单号与成品料号错位识别、已关联在制单据的 BOM 变更 Diff 高危告警；支持确认/白名单闭环与可配置 HTML 邮件摘要通知。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            disabled={triggerMutation.isPending || scheduler?.enabled === false}
            onClick={() => void handleTrigger()}
            title={
              scheduler?.enabled === false
                ? "MRP_AUDIT_ENABLED / MRP_AUDIT_SCHEDULER_ENABLED 已关闭"
                : "复用 YonSuite 只读客户端执行一次巡检"
            }
          >
            {triggerMutation.isPending ? (
              <RefreshCw className="size-3.5 animate-spin" />
            ) : (
              <Play className="size-3.5" />
            )}
            {triggerMutation.isPending ? "只读巡检中…" : "立即只读巡检"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={activeTab === "runs"}
            onClick={() => void handleExport()}
          >
            <Download className="size-3.5" />
            导出 CSV
          </Button>
          <Button size="sm" variant="outline" onClick={handlePreviewLatest}>
            <Mail className="size-3.5" />
            预览告警邮件
          </Button>
        </div>
      </div>

      {feedback && (
        <Alert variant={feedback.type === "error" ? "destructive" : "default"}>
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "操作未完成" : "操作成功"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 顶部状态条 */}
      <Card size="sm">
        <CardContent className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-muted-foreground">最新巡检</span>
            {latestRun ? (
              <>
                <RunStatusBadge status={latestRun.status} />
                <span className="font-mono">{latestRun.runNo}</span>
                <span className="text-muted-foreground">
                  {fmtAuditDateTime(latestRun.startedAt)}
                  {latestRun.durationMs !== null
                    ? ` · 耗时 ${fmtAuditDuration(latestRun.durationMs)}`
                    : ""}
                </span>
                {latestRun.triggerType === "SCHEDULED" && (
                  <Badge variant="outline" className="font-normal">定时任务</Badge>
                )}
              </>
            ) : (
              <span className="text-muted-foreground">
                {overviewQuery.isLoading ? "加载中…" : "尚未执行巡检，请点击右上角「立即只读巡检」"}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <span>
              定时策略：每日{" "}
              {(scheduler?.cronTimes ?? ["08:00", "21:30"]).join(" / ")}（北京时间）
            </span>
            <span>·</span>
            <span>
              只读数据源：{scheduler?.dataSource ?? "mirror"}
              {scheduler?.dataSource === "mirror" ? "（本地同步镜像）" : ""}
            </span>
            <span>·</span>
            <span
              className={
                scheduler?.emailEnabled
                  ? "text-emerald-600 dark:text-emerald-400"
                  : ""
              }
            >
              邮件通知：{scheduler?.emailEnabled ? "已启用" : "未启用（仅预览/记日志）"}
            </span>
          </div>
        </CardContent>
      </Card>

      {/* KPI 卡片 */}
      {overviewQuery.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((k) => (
            <Skeleton key={k} className="h-28 w-full rounded-xl" />
          ))}
        </div>
      ) : overviewQuery.isError ? (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>巡检概览加载失败</AlertTitle>
          <AlertDescription>
            {overviewQuery.error instanceof Error
              ? overviewQuery.error.message
              : "无法连接后端服务"}
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard
              icon={<ShieldAlert className="size-3.5 text-red-500" />}
              label="无有效 BOM 异常"
              value={`${kpis?.missingBomIssueCount ?? 0}`}
              sub={`涉及 ${kpis?.missingBomDocCount ?? 0} 单 / ${kpis?.missingBomQty ?? 0} 套`}
              highlight={(kpis?.missingBomCritical ?? 0) > 0}
              extra={
                <>
                  <Badge variant="outline" className="border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300">
                    高危 {kpis?.missingBomCritical ?? 0}
                  </Badge>
                  <Badge variant="outline" className="border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300">
                    警告 {kpis?.missingBomWarning ?? 0}
                  </Badge>
                </>
              }
              onClick={() => switchTab("missing-bom")}
            />
            <KpiCard
              icon={<AlertCircle className="size-3.5 text-amber-500" />}
              label="编码错位"
              value={`${kpis?.codeMismatchTotal ?? 0}`}
              sub={`高危 ${kpis?.codeMismatchCritical ?? 0} / 警告 ${kpis?.codeMismatchWarning ?? 0}`}
              highlight={(kpis?.codeMismatchCritical ?? 0) > 0}
              onClick={() => switchTab("code-mismatch")}
            />
            <KpiCard
              icon={<GitCompare className="size-3.5 text-primary" />}
              label="BOM 变更 Diff"
              value={`${kpis?.bomDiffCritical ?? 0}`}
              sub={`命中在制单高危 / 共 ${kpis?.bomDiffTotal ?? 0} 项变更（留痕 ${kpis?.bomDiffInfo ?? 0}）`}
              highlight={(kpis?.bomDiffCritical ?? 0) > 0}
              onClick={() => switchTab("bom-diff")}
            />
            <KpiCard
              icon={<ShieldAlert className="size-3.5 text-primary" />}
              label="总待处理数"
              value={`${kpis?.pendingTotal ?? 0}`}
              sub={`累计异常 ${kpis?.totalIssues ?? 0} · 已确认 ${kpis?.acknowledgedCount ?? 0} · 白名单 ${kpis?.ignoredWhitelistCount ?? 0}`}
              highlight={(kpis?.pendingTotal ?? 0) > 0}
              onClick={handleKpiPending}
            />
          </div>

          {/* 14 天趋势迷你图 */}
          <Card size="sm">
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-0">
              <CardTitle className="text-xs font-medium text-muted-foreground">
                最近 14 天异常趋势
              </CardTitle>
              <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                <span className="flex items-center gap-1">
                  <span className="inline-block size-2 rounded-sm bg-red-500" /> 无BOM
                </span>
                <span className="flex items-center gap-1">
                  <span className="inline-block size-2 rounded-sm bg-amber-500" /> 编码错位
                </span>
                <span className="flex items-center gap-1">
                  <span className="inline-block size-2 rounded-sm bg-sky-500" /> BOM Diff
                </span>
              </div>
            </CardHeader>
            <CardContent>
              <div className="flex h-16 items-end gap-1.5">
                {trend.map((point) => {
                  const total = point.total;
                  const heightPct = total === 0 ? 4 : Math.max(10, (total / maxTrend) * 100);
                  const seg = (count: number) =>
                    total > 0 ? `${(count / total) * 100}%` : "0%";
                  return (
                    <div
                      key={point.date}
                      className="group flex min-w-0 flex-1 flex-col items-center gap-1"
                      title={`${point.date} 共 ${point.total} 项（高危 ${point.critical}）｜无BOM ${point.missingBom} / 错位 ${point.codeMismatch} / BOM ${point.bomDiff}`}
                    >
                      <div className="flex h-12 w-full items-end justify-center">
                        <div
                          className="flex w-full max-w-5 flex-col justify-end overflow-hidden rounded-sm bg-muted"
                          style={{ height: `${heightPct}%` }}
                        >
                          {total > 0 && point.bomDiff > 0 && (
                            <div className="bg-sky-500" style={{ height: seg(point.bomDiff) }} />
                          )}
                          {total > 0 && point.codeMismatch > 0 && (
                            <div className="bg-amber-500" style={{ height: seg(point.codeMismatch) }} />
                          )}
                          {total > 0 && point.missingBom > 0 && (
                            <div className="bg-red-500" style={{ height: seg(point.missingBom) }} />
                          )}
                        </div>
                      </div>
                      <span className="hidden text-[9px] text-muted-foreground sm:inline">
                        {point.date.slice(5)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </>
      )}

      {/* Tab 栏 */}
      <div className="flex flex-wrap gap-1.5 border-b pb-2">
        {tabs.map((tab) => {
          const active = activeTab === tab.key;
          return (
            <Button
              key={tab.key}
              size="sm"
              variant={active ? "default" : "outline"}
              onClick={() => switchTab(tab.key)}
            >
              {tab.icon}
              {tab.label}
              {tab.count !== undefined && (
                <span
                  className={`ml-1 rounded-full px-1.5 py-0.5 text-[10px] ${
                    active
                      ? "bg-primary-foreground/20"
                      : "bg-muted text-muted-foreground"
                  }`}
                >
                  {tab.count}
                </span>
              )}
            </Button>
          );
        })}
      </div>

      {/* 通用筛选条（前 3 个 Tab） */}
      {activeTab !== "runs" && (
        <Card size="sm">
          <CardContent className="flex flex-wrap items-center gap-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-1">
              <span className="mr-1 text-muted-foreground">处置状态：</span>
              {ACK_FILTERS.map((item) => (
                <Button
                  key={item.value}
                  size="xs"
                  variant={ackStatus === item.value ? "default" : "outline"}
                  onClick={() => {
                    setAckStatus(item.value);
                    resetPage();
                  }}
                >
                  {item.label}
                </Button>
              ))}
            </div>
            <div className="flex items-center gap-1.5">
              <span className="text-muted-foreground">等级：</span>
              <select
                className="h-7 rounded-lg border border-input bg-background px-2 text-xs"
                value={severity}
                onChange={(e) => {
                  setSeverity(e.target.value);
                  resetPage();
                }}
              >
                <option value="">全部</option>
                <option value="CRITICAL">高危</option>
                <option value="WARNING">警告</option>
                <option value="INFO">提示</option>
              </select>
            </div>
            <form
              className="flex flex-1 flex-wrap items-center justify-end gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                setKeyword(keywordInput.trim());
                resetPage();
              }}
            >
              <Input
                className="h-7 w-56 text-xs"
                placeholder="搜索单据号 / 物料编码 / 项目号"
                value={keywordInput}
                onChange={(e) => setKeywordInput(e.target.value)}
              />
              <Button size="xs" type="submit" variant="outline">
                <Search className="size-3" />
                查询
              </Button>
              <Button
                size="xs"
                type="button"
                variant="ghost"
                onClick={() => {
                  setKeywordInput("");
                  setKeyword("");
                  setSeverity("");
                  setAckStatus("OPEN");
                  resetPage();
                }}
              >
                重置
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {/* 主内容区 */}
      {activeTab === "missing-bom" && (
        <MissingBomTab
          runId={effectiveRunId}
          ackStatus={ackStatus}
          severity={severity}
          keyword={keyword}
          page={page}
          onPageChange={setPage}
          onAck={setAckState}
        />
      )}
      {activeTab === "code-mismatch" && (
        <CodeMismatchTab
          runId={effectiveRunId}
          ackStatus={ackStatus}
          severity={severity}
          keyword={keyword}
          page={page}
          onPageChange={setPage}
          onAck={setAckState}
        />
      )}
      {activeTab === "bom-diff" && (
        <BomDiffTab
          runId={effectiveRunId}
          ackStatus={ackStatus}
          severity={severity}
          keyword={keyword}
          page={page}
          onPageChange={setPage}
          onAck={setAckState}
        />
      )}
      {activeTab === "runs" && (
        <RunsTab page={page} onPageChange={setPage} onPreviewEmail={setPreviewRunId} />
      )}

      <AckIssueDialog
        state={ackState}
        onClose={() => setAckState(null)}
        onDone={(status) => {
          setFeedback({
            type: "success",
            text: `异常处置状态已更新为「${ACK_STATUS_LABELS[status] ?? status}」。`,
          });
          resetPage();
        }}
      />
      <EmailPreviewDialog
        runId={previewRunId}
        onClose={() => setPreviewRunId(null)}
      />
    </div>
  );
}
