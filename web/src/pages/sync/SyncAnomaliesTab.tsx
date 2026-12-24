import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ClipboardCopy,
  Download,
  FileSpreadsheet,
  FilterX,
  Loader2,
  RefreshCw,
  RotateCcw,
  ScanSearch,
  Send,
  UserCheck,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import {
  buildAnomaliesExportUrl,
  buildAnomalyRawDocsExportUrl,
  fetchAnomalyDispatchNoticeApi,
  fmtDateTime,
  type SyncAnomalyItem,
  useAnomalySummaryQuery,
  useBatchUpdateAnomaliesMutation,
  useScanAnomaliesMutation,
  useSyncAnomaliesQuery,
  useUpdateAnomalyMutation,
} from "../../api/sync";
import { downloadWithAuth } from "../../lib/auth-http";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

const ROLE_NAME_MAP: Record<string, string> = {
  finance: "财务部",
  sales: "营销中心",
  buyer: "采购部",
  warehouse: "仓储物流组",
  engineering: "工程技术中心",
  mfg: "生产制造部",
  admin: "数字化部",
};

const STATUS_LABEL_MAP: Record<string, string> = {
  open: "待修复",
  in_progress: "整改跟进中",
  resolved: "已修复闭环",
};

export function SyncAnomaliesTab({
  initialUnitKey,
  initialStatus,
}: {
  readonly initialUnitKey?: string;
  readonly initialStatus?: string;
}) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [statusFilter, setStatusFilter] = useState(
    initialStatus || "unresolved",
  );
  const [severity, setSeverity] = useState("all");
  const [ownerRole, setOwnerRole] = useState("all");
  const [ruleCode, setRuleCode] = useState("all");
  const [ownerName, setOwnerName] = useState("");
  const [unitKey, setUnitKey] = useState(initialUnitKey || "");
  const [search, setSearch] = useState("");

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  // 派单催办通知弹窗状态
  const [noticeOpen, setNoticeOpen] = useState(false);
  const [noticeLoading, setNoticeLoading] = useState(false);
  const [noticeText, setNoticeText] = useState("");
  const [noticeIds, setNoticeIds] = useState<readonly string[]>([]);
  const [copiedOk, setCopiedOk] = useState(false);

  // 指派责任人弹窗状态
  const [assignTarget, setAssignTarget] = useState<SyncAnomalyItem | null>(
    null,
  );
  const [assignRole, setAssignRole] = useState("sales");
  const [assignName, setAssignName] = useState("");

  useEffect(() => {
    if (initialUnitKey !== undefined) {
      setUnitKey(initialUnitKey);
      setPage(1);
    }
  }, [initialUnitKey]);

  useEffect(() => {
    if (initialStatus !== undefined) {
      setStatusFilter(initialStatus);
      setPage(1);
    }
  }, [initialStatus]);

  const summaryQuery = useAnomalySummaryQuery();
  const anomaliesQuery = useSyncAnomaliesQuery({
    page,
    page_size: pageSize,
    status: statusFilter,
    severity,
    owner_role: ownerRole,
    rule_code: ruleCode,
    owner_name: ownerName.trim() || undefined,
    unit_key: unitKey.trim() || undefined,
    search: search.trim() || undefined,
  });

  const scanMutation = useScanAnomaliesMutation();
  const updateMutation = useUpdateAnomalyMutation();
  const batchMutation = useBatchUpdateAnomaliesMutation();

  const summary = summaryQuery.data;
  const kpis = summary?.kpis;
  const rows = anomaliesQuery.data?.data ?? [];
  const meta = anomaliesQuery.data?.meta;

  const hasActiveFilter =
    ownerRole !== "all" ||
    ruleCode !== "all" ||
    severity !== "all" ||
    Boolean(ownerName.trim()) ||
    Boolean(unitKey.trim()) ||
    Boolean(search.trim());

  const resetFilters = () => {
    setStatusFilter("unresolved");
    setSeverity("all");
    setOwnerRole("all");
    setRuleCode("all");
    setOwnerName("");
    setUnitKey("");
    setSearch("");
    setSelectedIds([]);
    setPage(1);
  };

  const handleScan = async () => {
    setFeedback(null);
    try {
      const res = await scanMutation.mutateAsync();
      setFeedback({ type: "success", text: res.message });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "扫描复核失败",
      });
    }
  };

  const handleOpenDispatchNotice = async (override?: {
    owner_role?: string;
    owner_name?: string;
    rule_code?: string;
  }) => {
    setNoticeOpen(true);
    setNoticeLoading(true);
    setCopiedOk(false);
    try {
      const res = await fetchAnomalyDispatchNoticeApi({
        owner_role: override?.owner_role ?? ownerRole,
        owner_name: override?.owner_name ?? (ownerName.trim() || undefined),
        rule_code: override?.rule_code ?? ruleCode,
      });
      setNoticeText(res.notice_text);
      setNoticeIds(res.matched_ids);
    } catch (err) {
      setNoticeText(
        `生成催办通知单失败：${err instanceof Error ? err.message : String(err)}`,
      );
      setNoticeIds([]);
    } finally {
      setNoticeLoading(false);
    }
  };

  const handleCopyNotice = async (markDispatched: boolean) => {
    try {
      await navigator.clipboard.writeText(noticeText);
      setCopiedOk(true);
    } catch {
      // fallback ignore clipboard permission error
    }
    if (markDispatched && noticeIds.length > 0) {
      try {
        const res = await batchMutation.mutateAsync({
          ids: noticeIds,
          mark_notified: true,
        });
        setFeedback({
          type: "success",
          text: `已复制催办通知单并同步将 ${res.updated_count} 项异常标记为「整改跟进中 · 已派单」。`,
        });
        setNoticeOpen(false);
      } catch (err) {
        setFeedback({
          type: "error",
          text: err instanceof Error ? err.message : "标记已派单失败",
        });
      }
    }
  };

  const handleBatchStatus = async (
    nextStatus: "open" | "in_progress" | "resolved",
    markNotified = false,
  ) => {
    if (selectedIds.length === 0) return;
    setFeedback(null);
    try {
      const res = await batchMutation.mutateAsync({
        ids: selectedIds,
        status: nextStatus,
        mark_notified: markNotified,
      });
      setSelectedIds([]);
      setFeedback({ type: "success", text: res.message });
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "批量更新失败",
      });
    }
  };

  const handleSaveAssign = async () => {
    if (!assignTarget) return;
    try {
      await updateMutation.mutateAsync({
        id: assignTarget.id,
        payload: {
          owner_role: assignRole,
          assignee_user_name: assignName.trim(),
          status:
            assignTarget.status === "open"
              ? "in_progress"
              : (assignTarget.status as "open" | "in_progress" | "resolved"),
          mark_notified: true,
        },
      });
      setFeedback({
        type: "success",
        text: `已将【${assignTarget.title}】指派给 ${ROLE_NAME_MAP[assignRole] ?? assignRole} · ${assignName.trim() || "待认领"}，并切为整改跟进中。`,
      });
      setAssignTarget(null);
    } catch (err) {
      setFeedback({
        type: "error",
        text: err instanceof Error ? err.message : "指派责任人失败",
      });
    }
  };

  const handleExportLedgerCsv = () => {
    const url = buildAnomaliesExportUrl({
      status: statusFilter,
      severity,
      owner_role: ownerRole,
      rule_code: ruleCode,
      owner_name: ownerName,
      unit_key: unitKey,
      search,
    });
    void downloadWithAuth(url, "erp_anomaly_governance.csv");
  };

  const handleExportRawDocsCsv = (targetRule?: string) => {
    const effRule = targetRule ?? ruleCode;
    const url = buildAnomalyRawDocsExportUrl({
      rule_code: effRule,
      owner_name: ownerName,
      unit_key: unitKey,
    });
    const suffix = effRule && effRule !== "all" ? effRule : "all";
    void downloadWithAuth(url, `erp_repair_raw_docs_${suffix}.csv`);
  };

  const pageIds = rows.map((r) => r.id);
  const allPageChecked =
    pageIds.length > 0 && pageIds.every((id) => selectedIds.includes(id));

  const toggleAllPage = () => {
    if (allPageChecked) {
      setSelectedIds((prev) => prev.filter((id) => !pageIds.includes(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageIds])));
    }
  };

  return (
    <div className="space-y-4">
      {/* 顶部全局扫描复核与一键外发工具条 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card p-3">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            <span>全链路业财数据异常治理、修复进展与外发派单</span>
            {kpis?.last_updated_at && (
              <Badge variant="outline" className="font-normal text-[11px]">
                最近扫描复核：{fmtDateTime(kpis.last_updated_at)}
              </Badge>
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            支持一键全库扫描（源头在用友修改并同步后自动核销闭环）、按部门/责任人追踪修复率，并可直接导出底层问题单据明细 CSV 或生成钉钉/企微催办通知单发给经办人照单修复。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="default"
            disabled={scanMutation.isPending}
            onClick={() => void handleScan()}
            title="重新扫描全库 8 类业财异常，并自动将用友源头已修好的记录核销为已闭环"
          >
            <ScanSearch
              className={`size-3.5 ${scanMutation.isPending ? "animate-spin" : ""}`}
            />
            {scanMutation.isPending ? "扫描复核中…" : "一键扫描复核修复进展"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void handleOpenDispatchNotice()}
            title="按当前筛选部门/责任人自动生成可一键复制的钉钉/企业微信/邮件整改催办单"
          >
            <Send className="size-3.5 text-blue-600" />
            生成外发催办通知单
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => handleExportRawDocsCsv()}
            title="导出底层每一张需要经办人在用友 ERP 中修改的原始单据明细（含单据号、物料、经办人、用友修复菜单路径）"
          >
            <FileSpreadsheet className="size-3.5 text-emerald-600" />
            导出底层待修单据 CSV（发用户修单）
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={handleExportLedgerCsv}
          >
            <Download className="size-3.5" />
            导出管理台账 CSV
          </Button>
        </div>
      </div>

      {feedback && (
        <Alert
          variant={feedback.type === "error" ? "destructive" : "default"}
        >
          {feedback.type === "error" ? <AlertCircle /> : <CheckCircle2 />}
          <AlertTitle>
            {feedback.type === "error" ? "操作失败" : "操作已完成"}
          </AlertTitle>
          <AlertDescription>{feedback.text}</AlertDescription>
        </Alert>
      )}

      {/* 核心修复进展 4 大指标卡 */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div
          onClick={() => {
            setStatusFilter("unresolved");
            setPage(1);
          }}
          className="cursor-pointer rounded-xl border border-red-500/30 bg-red-500/[0.03] p-3.5 transition hover:border-red-500/60"
        >
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>待闭环业财异常工单</span>
            <span className="font-mono text-[11px] text-red-600">
              高危 {kpis?.high_active_count ?? 0} 项
            </span>
          </div>
          <div className="mt-1.5 text-2xl font-semibold tracking-tight">
            {(kpis?.active_count ?? 0).toLocaleString("zh-CN")}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            待修复 {kpis?.open_count ?? 0} 项 · 整改跟进中{" "}
            {kpis?.in_progress_count ?? 0} 项
          </div>
        </div>

        <div
          onClick={() => {
            setStatusFilter("resolved");
            setPage(1);
          }}
          className="cursor-pointer rounded-xl border bg-card p-3.5 transition hover:border-emerald-500/60"
        >
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>已修复闭环率（自动复核+人工确认）</span>
            <span className="font-mono font-semibold text-emerald-600">
              {kpis?.resolution_rate_pct ?? 0}%
            </span>
          </div>
          <div className="mt-1.5 text-2xl font-semibold tracking-tight text-emerald-700 dark:text-emerald-400">
            {(kpis?.resolved_count ?? 0).toLocaleString("zh-CN")}{" "}
            <span className="text-sm font-normal text-muted-foreground">
              / {(kpis?.total_count ?? 0).toLocaleString("zh-CN")}
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full bg-emerald-500 transition-all"
              style={{ width: `${Math.min(100, kpis?.resolution_rate_pct ?? 0)}%` }}
            />
          </div>
        </div>

        <div className="rounded-xl border bg-card p-3.5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>外发催办派单覆盖率</span>
            <span className="font-mono font-semibold text-blue-600">
              {kpis?.notify_coverage_pct ?? 0}%
            </span>
          </div>
          <div className="mt-1.5 text-2xl font-semibold tracking-tight">
            {(kpis?.notified_active_count ?? 0).toLocaleString("zh-CN")}{" "}
            <span className="text-sm font-normal text-muted-foreground">
              / {(kpis?.active_count ?? 0).toLocaleString("zh-CN")} 已派单
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full bg-blue-600 transition-all"
              style={{ width: `${Math.min(100, kpis?.notify_coverage_pct ?? 0)}%` }}
            />
          </div>
        </div>

        <div className="rounded-xl border border-amber-500/30 bg-amber-500/[0.04] p-3.5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>联动：BOM 与项目编码门禁</span>
            <Link
              to="/purchase/bom-gate"
              className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline"
            >
              进入专项导出 <ArrowRight className="size-3" />
            </Link>
          </div>
          <div className="mt-1.5 text-2xl font-semibold tracking-tight">
            {(summary?.mrp_gate?.total_issues ?? 0).toLocaleString("zh-CN")}
          </div>
          <div className="mt-1 text-[11px] text-muted-foreground">
            缺 BOM {(summary?.mrp_gate?.missing_bom_count ?? 0).toLocaleString("zh-CN")}{" "}
            项 · 编码错配{" "}
            {(summary?.mrp_gate?.code_mismatch_count ?? 0).toLocaleString("zh-CN")} 项
          </div>
        </div>
      </div>

      {/* 各责任部门修复进展排行榜 + 8 类异常规则一键导单面板 */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        {/* 左侧：各部门修复进展排行榜 */}
        <Card size="sm" className="lg:col-span-5">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-xs font-semibold">
              <span>各责任部门整改闭环进展（点击筛选部门 + 一键催办）</span>
              {ownerRole !== "all" && (
                <button
                  type="button"
                  onClick={() => {
                    setOwnerRole("all");
                    setPage(1);
                  }}
                  className="text-[11px] font-normal text-blue-600 hover:underline"
                >
                  清除部门筛选
                </button>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {(summary?.by_role ?? []).map((dept) => {
              const active = dept.open + dept.in_progress;
              const isSelected = ownerRole === dept.owner_role;
              return (
                <div
                  key={dept.owner_role}
                  onClick={() => {
                    setOwnerRole(isSelected ? "all" : dept.owner_role);
                    setPage(1);
                  }}
                  className={`cursor-pointer rounded-lg border p-2.5 text-xs transition ${
                    isSelected
                      ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/20"
                      : "hover:bg-muted/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{dept.role_label}</span>
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-[11px] text-muted-foreground">
                        待办 <strong className="text-red-600">{active}</strong>{" "}
                        / 已闭环{" "}
                        <strong className="text-emerald-600">
                          {dept.resolved}
                        </strong>{" "}
                        ({dept.resolution_rate_pct}%)
                      </span>
                      {active > 0 && (
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleOpenDispatchNotice({
                              owner_role: dept.owner_role,
                            });
                          }}
                          title={`生成【${dept.role_label}】专属催办通知单`}
                        >
                          <Send className="size-3 text-blue-600" />
                          催办
                        </Button>
                      )}
                    </div>
                  </div>
                  <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full bg-emerald-500"
                      style={{ width: `${Math.min(100, dept.resolution_rate_pct)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>

        {/* 右侧：异常规则分类与一键导出待修底层原单 */}
        <Card size="sm" className="lg:col-span-7">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center justify-between text-xs font-semibold">
              <span>异常规则分布与底层待修单据直出（点击规则联动筛选）</span>
              {ruleCode !== "all" && (
                <button
                  type="button"
                  onClick={() => {
                    setRuleCode("all");
                    setPage(1);
                  }}
                  className="text-[11px] font-normal text-blue-600 hover:underline"
                >
                  显示全部规则
                </button>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="max-h-72 space-y-2 overflow-y-auto">
            {(summary?.by_rule ?? []).map((rl) => {
              const active = rl.open + rl.in_progress;
              const isSelected = ruleCode === rl.rule_code;
              return (
                <div
                  key={rl.rule_code}
                  onClick={() => {
                    setRuleCode(isSelected ? "all" : rl.rule_code);
                    setPage(1);
                  }}
                  className={`cursor-pointer rounded-lg border p-2.5 text-xs transition ${
                    isSelected
                      ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/20"
                      : "hover:bg-muted/40"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-medium">
                      <StatusToneBadge
                        tone={rl.severity === "high" ? "danger" : "warning"}
                      >
                        {rl.severity === "high" ? "高危" : "中危"}
                      </StatusToneBadge>
                      <span>{rl.rule_label}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-muted-foreground">
                        待办 <strong className="text-foreground">{active}</strong>{" "}
                        · 闭环率 {rl.resolution_rate_pct}%
                      </span>
                      {rl.raw_export_supported && active > 0 && (
                        <Button
                          size="xs"
                          variant="outline"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleExportRawDocsCsv(rl.rule_code);
                          }}
                          title="导出该规则命中的全部用友原始问题单据明细 CSV，直接发给经办人照单修复"
                        >
                          <Download className="size-3 text-emerald-600" />
                          导出待修原单
                        </Button>
                      )}
                    </div>
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    修复路径：{rl.repair_guide}
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>

      {/* 高频待整改责任人快捷标签条（直定位到个人） */}
      {(summary?.by_owner ?? []).length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border bg-muted/20 px-3 py-2 text-xs">
          <span className="font-medium text-muted-foreground">
            按责任人快速筛选派单：
          </span>
          {(summary?.by_owner ?? [])
            .filter((o) => o.open + o.in_progress > 0)
            .slice(0, 14)
            .map((o) => {
              const active = o.open + o.in_progress;
              const isSel = ownerName.trim() === o.owner_name;
              return (
                <button
                  key={o.owner_name}
                  type="button"
                  onClick={() => {
                    setOwnerName(isSel ? "" : o.owner_name);
                    setPage(1);
                  }}
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] transition ${
                    isSel
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "bg-background hover:border-blue-400"
                  }`}
                >
                  <span>{o.owner_name}</span>
                  <span className="font-mono font-semibold">({active})</span>
                </button>
              );
            })}
          {ownerName && (
            <button
              type="button"
              onClick={() => {
                void handleOpenDispatchNotice({ owner_name: ownerName });
              }}
              className="ml-1 inline-flex items-center gap-1 rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
            >
              <Send className="size-3" />
              生成【{ownerName}】个人整改单
            </button>
          )}
        </div>
      )}

      {/* 业财校验异常整改工单主表 */}
      <Card size="sm">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm">
            异常整改工单明细（当前匹配 {(meta?.total ?? 0).toLocaleString("zh-CN")}{" "}
            条）
          </CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="unresolved">全部未闭环（待修+整改中）</option>
              <option value="open">待修复 (open)</option>
              <option value="in_progress">整改跟进中 (in_progress)</option>
              <option value="resolved">已修复闭环 (resolved)</option>
              <option value="all">全部状态</option>
            </select>

            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={ownerRole}
              onChange={(e) => {
                setOwnerRole(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">全部责任部门</option>
              <option value="finance">财务部</option>
              <option value="sales">营销中心</option>
              <option value="buyer">采购部</option>
              <option value="warehouse">仓储物流组</option>
              <option value="engineering">工程技术中心</option>
              <option value="mfg">生产制造部</option>
              <option value="admin">数字化部</option>
            </select>

            <select
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
              value={severity}
              onChange={(e) => {
                setSeverity(e.target.value);
                setPage(1);
              }}
            >
              <option value="all">全部级别</option>
              <option value="high">高危 (high)</option>
              <option value="medium">中危 (medium)</option>
              <option value="low">提示 (low)</option>
            </select>

            <Input
              className="h-8 w-32 text-xs"
              placeholder="按责任人姓名…"
              value={ownerName}
              onChange={(e) => {
                setOwnerName(e.target.value);
                setPage(1);
              }}
            />
            <Input
              className="h-8 w-44 text-xs"
              placeholder="搜标题 / 单号 / 项目号…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            {hasActiveFilter && (
              <Button size="sm" variant="ghost" onClick={resetFilters}>
                <FilterX className="size-3.5" />
                重置筛选
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                void anomaliesQuery.refetch();
                void summaryQuery.refetch();
              }}
              disabled={anomaliesQuery.isFetching}
            >
              <RefreshCw
                className={`size-3.5 ${anomaliesQuery.isFetching ? "animate-spin" : ""}`}
              />
              刷新
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-3">
          {/* 批量勾选操作栏 */}
          {selectedIds.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-2 text-xs dark:border-blue-900 dark:bg-blue-950/30">
              <span className="font-medium">
                已勾选 <strong>{selectedIds.length}</strong> 条异常工单
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="xs"
                  variant="outline"
                  disabled={batchMutation.isPending}
                  onClick={() => void handleBatchStatus("in_progress", true)}
                >
                  <Send className="size-3 text-blue-600" />
                  批量标记已派单跟进中
                </Button>
                <Button
                  size="xs"
                  variant="default"
                  disabled={batchMutation.isPending}
                  onClick={() => void handleBatchStatus("resolved", false)}
                >
                  <CheckCircle2 className="size-3" />
                  批量确认已修复闭环
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={batchMutation.isPending}
                  onClick={() => void handleBatchStatus("open", false)}
                >
                  <RotateCcw className="size-3" />
                  退回待修复
                </Button>
                <Button
                  size="xs"
                  variant="ghost"
                  onClick={() => setSelectedIds([])}
                >
                  取消选择
                </Button>
              </div>
            </div>
          )}

          {anomaliesQuery.isLoading && rows.length === 0 ? (
            <div className="space-y-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : anomaliesQuery.isError ? (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertTitle>异常记录加载失败</AlertTitle>
              <AlertDescription>
                {anomaliesQuery.error instanceof Error
                  ? anomaliesQuery.error.message
                  : "请求异常"}
              </AlertDescription>
            </Alert>
          ) : (
            <div className="max-h-[62vh] overflow-auto rounded-lg border">
              <table className="w-full min-w-[1080px] text-left text-xs">
                <thead className="sticky top-0 z-10 border-b bg-muted text-muted-foreground">
                  <tr>
                    <th className="w-8 px-2.5 py-2">
                      <input
                        type="checkbox"
                        checked={allPageChecked}
                        onChange={toggleAllPage}
                        className="size-3.5 accent-blue-600"
                        aria-label="全选本页"
                      />
                    </th>
                    <th className="px-2.5 py-2">进展状态 / 级别</th>
                    <th className="px-2.5 py-2">模块 / 代表单号</th>
                    <th className="px-2.5 py-2">异常标题与诊断详情</th>
                    <th className="px-2.5 py-2">用友源头修复要求与影响</th>
                    <th className="px-2.5 py-2">责任部门 / 责任人</th>
                    <th className="px-2.5 py-2 text-right">管理与派单操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((item) => {
                    const checked = selectedIds.includes(item.id);
                    const person =
                      item.assignee_user_name || item.owner_name || "待指派";
                    return (
                      <tr key={item.id} className="hover:bg-muted/30">
                        <td className="px-2.5 py-2 align-top">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setSelectedIds((prev) =>
                                prev.includes(item.id)
                                  ? prev.filter((x) => x !== item.id)
                                  : [...prev, item.id],
                              )
                            }
                            className="mt-1 size-3.5 accent-blue-600"
                          />
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 align-top">
                          <div className="flex flex-col gap-1">
                            <StatusToneBadge
                              tone={
                                item.status === "resolved"
                                  ? "success"
                                  : item.status === "in_progress"
                                    ? "info"
                                    : "warning"
                              }
                            >
                              {STATUS_LABEL_MAP[item.status] ?? item.status}
                            </StatusToneBadge>
                            <StatusToneBadge
                              tone={
                                item.severity === "high"
                                  ? "danger"
                                  : item.severity === "medium"
                                    ? "warning"
                                    : "info"
                              }
                            >
                              {item.severity === "high"
                                ? "高危"
                                : item.severity === "medium"
                                  ? "中危"
                                  : "提示"}
                            </StatusToneBadge>
                            {item.notification_status === "notified" && (
                              <span className="text-[10px] font-medium text-blue-600">
                                ✓ 已派单通知
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 align-top">
                          <div className="font-medium">{item.unit_title}</div>
                          <div className="font-mono text-[11px] text-muted-foreground">
                            {item.doc_code || "—"}
                          </div>
                          {item.project_code && (
                            <div className="font-mono text-[11px] text-blue-600">
                              项目: {item.project_code}
                            </div>
                          )}
                        </td>
                        <td className="max-w-[300px] px-2.5 py-2 align-top">
                          <div className="font-medium leading-snug">
                            {item.title}
                          </div>
                          <div className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                            {item.detail}
                          </div>
                        </td>
                        <td className="max-w-[290px] px-2.5 py-2 align-top text-[11px]">
                          <div className="font-medium text-emerald-800 dark:text-emerald-300">
                            {item.upstream_impact}
                          </div>
                          <div className="mt-1 text-muted-foreground">
                            影响：{item.downstream_impact}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 align-top">
                          <div className="font-medium">
                            {ROLE_NAME_MAP[item.owner_role] ?? item.owner_role}
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            责任人：{person}
                          </div>
                          <div className="mt-0.5 text-[10px] text-muted-foreground">
                            更新：{fmtDateTime(item.updated_at)}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-2.5 py-2 text-right align-top">
                          <div className="flex flex-col items-end gap-1">
                            <div className="flex items-center gap-1">
                              <Button
                                size="xs"
                                variant="outline"
                                onClick={() => {
                                  setAssignTarget(item);
                                  setAssignRole(item.owner_role || "sales");
                                  setAssignName(
                                    item.assignee_user_name ||
                                      item.owner_name ||
                                      "",
                                  );
                                }}
                              >
                                <UserCheck className="size-3" />
                                指派/派单
                              </Button>
                              {item.status !== "resolved" ? (
                                <Button
                                  size="xs"
                                  variant="default"
                                  disabled={updateMutation.isPending}
                                  onClick={() =>
                                    void updateMutation.mutate({
                                      id: item.id,
                                      payload: { status: "resolved" },
                                    })
                                  }
                                >
                                  <CheckCircle2 className="size-3" />
                                  已修复
                                </Button>
                              ) : (
                                <Button
                                  size="xs"
                                  variant="ghost"
                                  disabled={updateMutation.isPending}
                                  onClick={() =>
                                    void updateMutation.mutate({
                                      id: item.id,
                                      payload: { status: "open" },
                                    })
                                  }
                                >
                                  <RotateCcw className="size-3" />
                                  重开
                                </Button>
                              )}
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                handleExportRawDocsCsv(item.rule_code)
                              }
                              className="text-[11px] text-emerald-700 hover:underline dark:text-emerald-400"
                            >
                              下载该类待修原单 CSV
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
            <span>
              第 <strong>{meta?.page ?? page}</strong> /{" "}
              <strong>{meta?.total_pages ?? 1}</strong> 页（共{" "}
              {(meta?.total ?? 0).toLocaleString("zh-CN")} 条）
            </span>
            <div className="flex items-center gap-2">
              <select
                className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value) || 20);
                  setPage(1);
                }}
              >
                <option value={20}>20 条/页</option>
                <option value={50}>50 条/页</option>
                <option value={100}>100 条/页</option>
              </select>
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                上一页
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page >= (meta?.total_pages ?? 1)}
                onClick={() =>
                  setPage((p) => Math.min(meta?.total_pages ?? 1, p + 1))
                }
              >
                下一页
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* 外发催办通知单预览与一键复制弹窗 */}
      <Dialog open={noticeOpen} onOpenChange={setNoticeOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle className="text-base">
              外发整改催办通知单（可直接复制发钉钉群 / 企业微信 / 邮件）
            </DialogTitle>
            <DialogDescription className="text-xs">
              已按责任部门与具体经办人自动归集待修事项及用友端操作指引（本次匹配{" "}
              <strong>{noticeIds.length}</strong>{" "}
              项未闭环工单）。建议配合「导出底层待修单据 CSV」一并发送给对应责任人。
            </DialogDescription>
          </DialogHeader>

          {noticeLoading ? (
            <div className="flex items-center justify-center py-10 text-xs text-muted-foreground">
              <Loader2 className="mr-2 size-4 animate-spin" />
              正在汇总待整改清单…
            </div>
          ) : (
            <textarea
              readOnly
              value={noticeText}
              rows={15}
              className="w-full rounded-lg border bg-muted/30 p-3 font-mono text-xs leading-relaxed focus:outline-none"
            />
          )}

          <DialogFooter className="flex flex-wrap items-center justify-between gap-2 sm:justify-between">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => handleExportRawDocsCsv()}
            >
              <FileSpreadsheet className="size-3.5 text-emerald-600" />
              同步下载配套《待修原始单据明细.csv》
            </Button>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={noticeLoading || !noticeText}
                onClick={() => void handleCopyNotice(false)}
              >
                <ClipboardCopy className="size-3.5" />
                {copiedOk ? "已复制文本 ✓" : "仅复制文本"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="default"
                disabled={
                  noticeLoading ||
                  noticeIds.length === 0 ||
                  batchMutation.isPending
                }
                onClick={() => void handleCopyNotice(true)}
              >
                <Send className="size-3.5" />
                复制并全部标记为「已派单跟进中」
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* 单条指派责任人与派单弹窗 */}
      <Dialog
        open={Boolean(assignTarget)}
        onOpenChange={(v) => {
          if (!v) setAssignTarget(null);
        }}
      >
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="text-base">指派整改责任人与派单</DialogTitle>
            <DialogDescription className="text-xs">
              {assignTarget?.title}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="text-muted-foreground">责任部门</span>
              <select
                className="h-9 w-full rounded-lg border border-input bg-background px-2.5 text-xs"
                value={assignRole}
                onChange={(e) => setAssignRole(e.target.value)}
              >
                <option value="finance">财务部</option>
                <option value="sales">营销中心</option>
                <option value="buyer">采购部</option>
                <option value="warehouse">仓储物流组</option>
                <option value="engineering">工程技术中心</option>
                <option value="mfg">生产制造部</option>
                <option value="admin">数字化部</option>
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-muted-foreground">
                具体责任人姓名（用于按人追踪闭环率与定向导出）
              </span>
              <Input
                value={assignName}
                onChange={(e) => setAssignName(e.target.value)}
                placeholder="例如：王美红 / 存货核算会计"
                className="h-9 text-xs"
              />
            </label>
          </div>
          <DialogFooter>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => setAssignTarget(null)}
            >
              取消
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={updateMutation.isPending}
              onClick={() => void handleSaveAssign()}
            >
              确认指派并标记跟进中
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
