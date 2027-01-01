import {
  AlertTriangle,
  CheckCircle2,
  FileCheck2,
  FolderLock,
  Loader2,
  Lock,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router";
import { useProjectFederatedQuery } from "../../api/workspace";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "-";
  return `¥${v.toLocaleString("zh-CN", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

export function ProjectFederatedDrawer({
  projectCode,
  onClose,
}: {
  readonly projectCode: string | null;
  readonly onClose: () => void;
}) {
  const open = Boolean(projectCode && projectCode.trim().length > 0);
  const { data, isLoading, isError, error, refetch } =
    useProjectFederatedQuery(projectCode);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
        onClick={onClose}
      />

      <aside
        role="dialog"
        aria-label="项目文数联邦一页通"
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-slate-200 bg-white shadow-2xl dark:border-border dark:bg-card"
      >
        {/* 顶部标题栏 */}
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4 dark:border-border">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-blue-600 px-2 py-0.5 font-mono text-xs font-bold text-white">
                {projectCode}
              </span>
              <span className="text-sm font-bold text-slate-900 dark:text-foreground">
                项目「文 + 数」联邦一页通
              </span>
            </div>
            {data && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span className="truncate font-medium text-foreground">
                  {data.project_name}
                </span>
                {data.customer_name && <span>· 客户：{data.customer_name}</span>}
                {data.business_line && (
                  <Badge variant="outline" data-size="sm">
                    {data.business_line}
                  </Badge>
                )}
              </div>
            )}
          </div>
          <Button
            size="icon-sm"
            variant="ghost"
            onClick={onClose}
            aria-label="关闭项目联邦面板"
          >
            <X className="size-4" />
          </Button>
        </div>

        {/* 内容区 */}
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {isLoading && (
            <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin text-blue-600" />
              <span>正在联邦聚合该项目 ERP 经营数据、BOM 门禁与 DMS 8 项齐套...</span>
            </div>
          )}

          {isError && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200">
              <div className="font-semibold">
                查询失败：{error instanceof Error ? error.message : "未知错误"}
              </div>
              <Button
                size="xs"
                variant="outline"
                className="mt-2"
                onClick={() => void refetch()}
              >
                重试
              </Button>
            </div>
          )}

          {data && (
            <>
              {!data.found_in_erp && !data.found_in_dms && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
                  未在当前 ERP 宽表或 DMS 受控库中命中项目号{" "}
                  <code className="font-mono font-semibold">{data.project_code}</code>
                  ，请核对项目编码拼写（如 <code>IM26xx</code>）。
                </div>
              )}

              {/* 1. 毛利与交付概览 */}
              <section className="rounded-xl border border-slate-200 p-4 dark:border-border">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    1. 销售、毛利与交付进度
                  </h3>
                  <div className="flex items-center gap-1.5">
                    {data.margin.has_bom !== null && (
                      <Badge
                        variant={data.margin.has_bom ? "default" : "destructive"}
                        data-size="sm"
                      >
                        {data.margin.has_bom ? "BOM 已建" : "缺失 BOM"}
                      </Badge>
                    )}
                    {data.margin.cost_masked && (
                      <Badge variant="outline" data-size="sm" className="gap-1">
                        <Lock className="size-3" />
                        底价/毛利已按权限脱敏
                      </Badge>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">订单数 / 行数</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {data.margin.order_count} 单 / {data.margin.line_count} 行
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">未税合同额</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {fmtMoney(data.margin.order_excl_tax_amt)}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">材料毛利率</div>
                    <div className="mt-0.5 text-sm font-bold text-blue-700 dark:text-blue-400">
                      {data.margin.cost_masked
                        ? "已脱敏"
                        : data.margin.gross_margin_pct !== null
                          ? `${data.margin.gross_margin_pct.toFixed(1)}%`
                          : "-"}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">交付进度</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {data.margin.delivery_progress_pct !== null
                        ? `${data.margin.delivery_progress_pct.toFixed(0)}%`
                        : "-"}
                    </div>
                  </div>
                </div>

                {!data.margin.cost_masked && (
                  <div className="mt-2.5 flex flex-wrap gap-4 text-xs text-muted-foreground">
                    <span>动态 MRP 材料成本：{fmtMoney(data.margin.dyn_mrp_mat_cost)}</span>
                    <span>MOQ 呆滞风险：{fmtMoney(data.margin.idle_risk_cost)}</span>
                    {data.margin.latest_order_date && (
                      <span>最新单期：{data.margin.latest_order_date}</span>
                    )}
                  </div>
                )}
              </section>

              {/* 2. 应收与逾期 */}
              <section className="rounded-xl border border-slate-200 p-4 dark:border-border">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    2. 应收账龄与逾期敞口
                  </h3>
                  {data.receivables.ar_masked && (
                    <Badge variant="outline" data-size="sm" className="gap-1">
                      <Lock className="size-3" />
                      应收金额已按权限脱敏
                    </Badge>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">应收笔数</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {data.receivables.ledger_count} 笔
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">未回款总额</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {data.receivables.ar_masked
                        ? "已脱敏"
                        : fmtMoney(data.receivables.unpaid_total_amt)}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">逾期笔数 / 金额</div>
                    <div
                      className={`mt-0.5 text-sm font-bold ${
                        data.receivables.overdue_count > 0
                          ? "text-rose-600 dark:text-rose-400"
                          : ""
                      }`}
                    >
                      {data.receivables.overdue_count} 笔
                      {!data.receivables.ar_masked &&
                      data.receivables.overdue_unpaid_amt
                        ? ` (${fmtMoney(data.receivables.overdue_unpaid_amt)})`
                        : ""}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-muted/40">
                    <div className="text-[11px] text-muted-foreground">最长逾期 / 争议</div>
                    <div className="mt-0.5 text-sm font-bold">
                      {data.receivables.max_overdue_days} 天 / {data.receivables.disputed_count} 争议
                    </div>
                  </div>
                </div>
              </section>

              {/* 3. BOM 门禁与业财异常 */}
              <section className="rounded-xl border border-slate-200 p-4 dark:border-border">
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                    <ShieldAlert className="size-4 text-amber-600" />
                    3. BOM 门禁与业财异常
                  </h3>
                  <div className="flex items-center gap-1.5 text-xs">
                    <Badge
                      variant={
                        data.bom_and_anomalies.open_bom_issues > 0
                          ? "destructive"
                          : "secondary"
                      }
                      data-size="sm"
                    >
                      BOM 红灯 {data.bom_and_anomalies.open_bom_issues}
                    </Badge>
                    <Badge
                      variant={
                        data.bom_and_anomalies.open_ys_anomalies > 0
                          ? "destructive"
                          : "secondary"
                      }
                      data-size="sm"
                    >
                      业财异常 {data.bom_and_anomalies.open_ys_anomalies}
                    </Badge>
                  </div>
                </div>

                {data.bom_and_anomalies.items.length === 0 ? (
                  <div className="flex items-center gap-2 rounded-lg bg-emerald-50/80 px-3 py-2 text-xs text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300">
                    <CheckCircle2 className="size-4 shrink-0" />
                    <span>当前项目未检测到未闭环的 BOM 门禁或业财单据异常。</span>
                  </div>
                ) : (
                  <ul className="max-h-44 space-y-1.5 overflow-y-auto text-xs">
                    {data.bom_and_anomalies.items.map((it) => (
                      <li
                        key={`${it.source}-${it.id}`}
                        className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2 dark:border-border dark:bg-muted/30"
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-slate-900 dark:text-foreground">
                            {it.title}
                          </div>
                          <div className="mt-0.5 text-[11px] text-muted-foreground">
                            规则：{it.rule_code}
                            {it.doc_code ? ` · 单号：${it.doc_code}` : ""}
                            {it.owner_name ? ` · 责任人：${it.owner_name}` : ""}
                          </div>
                        </div>
                        <Badge variant="outline" data-size="sm" className="shrink-0 uppercase">
                          {it.severity}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              {/* 4. DMS 8 项齐套状态 */}
              <section className="rounded-xl border border-slate-200 p-4 dark:border-border">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                    <FolderLock className="size-4 text-violet-600" />
                    4. DMS 受控文档 8 项齐套检查
                  </h3>
                  <div className="flex items-center gap-1.5">
                    <Badge
                      variant={
                        data.dms_completeness.is_complete ? "default" : "secondary"
                      }
                      data-size="sm"
                    >
                      必交 {data.dms_completeness.required_met}/
                      {data.dms_completeness.required_total}（
                      {data.dms_completeness.completion_rate}%）
                    </Badge>
                    <Badge variant="outline" data-size="sm" className="gap-1">
                      <ShieldCheck className="size-3 text-emerald-600" />
                      源图禁直链下载
                    </Badge>
                  </div>
                </div>

                <div className="space-y-2">
                  {data.dms_completeness.items.map((item) => (
                    <div
                      key={item.rule_code}
                      className={`rounded-lg border px-3 py-2 text-xs ${
                        item.satisfied
                          ? "border-emerald-200/80 bg-emerald-50/40 dark:border-emerald-900/50 dark:bg-emerald-950/20"
                          : item.is_required
                            ? "border-amber-200 bg-amber-50/50 dark:border-amber-900/50 dark:bg-amber-950/20"
                            : "border-slate-200 bg-slate-50/60 dark:border-border dark:bg-muted/20"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-foreground">
                          {item.satisfied ? (
                            <FileCheck2 className="size-3.5 text-emerald-600" />
                          ) : (
                            <AlertTriangle className="size-3.5 text-amber-600" />
                          )}
                          <span>{item.name}</span>
                          {item.is_required ? (
                            <span className="rounded bg-rose-100 px-1 py-0.2 text-[10px] text-rose-700 dark:bg-rose-950 dark:text-rose-300">
                              必交
                            </span>
                          ) : (
                            <span className="rounded bg-slate-200 px-1 py-0.2 text-[10px] text-slate-600 dark:bg-slate-800 dark:text-slate-400">
                              建议
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] text-muted-foreground">
                          已归档 {item.matched_count} / 需 {item.min_count}
                        </span>
                      </div>
                      {item.matched_docs.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {item.matched_docs.map((doc) => (
                            <span
                              key={doc.id}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700 dark:border-border dark:bg-background dark:text-slate-200"
                            >
                              <span className="font-mono text-[10px] text-blue-700 dark:text-blue-400">
                                {doc.doc_code}
                              </span>
                              <span className="max-w-[180px] truncate">{doc.title}</span>
                              <span className="text-[10px] text-muted-foreground">
                                {doc.current_version}
                              </span>
                              {doc.is_protected_source && (
                                <span className="rounded bg-slate-100 px-1 text-[10px] text-slate-500">
                                  源图受控
                                </span>
                              )}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </div>

        {/* 底部快捷入口 */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3 text-xs dark:border-border dark:bg-muted/20">
          <span className="text-muted-foreground">
            数据严格只读隔离，工程源图下载权限仅在群晖受控文控审计链路内开放。
          </span>
          <div className="flex items-center gap-2">
            <Button size="xs" variant="outline" render={<Link to="/assets/nas" />} onClick={onClose}>
              进入文控中心
            </Button>
            <Button size="xs" variant="outline" render={<Link to="/purchase/mrp" />} onClick={onClose}>
              查看 MRP 齐套
            </Button>
          </div>
        </div>
      </aside>
    </div>
  );
}
