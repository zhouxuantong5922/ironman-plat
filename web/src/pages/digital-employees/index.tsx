import {
  ArrowRight,
  Bot,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Database,
  History,
  Loader2,
  MessageSquarePlus,
  Play,
  RefreshCw,
  Settings2,
  Shield,
  Sparkles,
  Workflow,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import {
  type CapabilityLevel,
  type DigitalEmployeeItem,
  useAgentRunsQuery,
  useDigitalEmployeesQuery,
  useInvalidateDigitalEmployees,
} from "../../api/digitalEmployees";
import { AgentRunsAndDraftsPanel } from "../../components/digital-employees/AgentRunsAndDraftsPanel";
import { EmployeeConfigDrawer } from "../../components/digital-employees/EmployeeConfigDrawer";
import { EmployeeRunDialog } from "../../components/digital-employees/EmployeeRunDialog";
import { useAuth } from "../../contexts/AuthContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";

type ConsoleTab = "roster" | "drafts" | "runs";

const LEVEL_META: Record<
  CapabilityLevel,
  { label: string; desc: string; badgeClass: string }
> = {
  L1: {
    label: "L1 知识检索",
    desc: "基于部门受控文档/台账精准问答，不改业务数据",
    badgeClass: "bg-slate-100 text-slate-700 border-slate-200",
  },
  L2: {
    label: "L2 草稿生成",
    desc: "自动起草催收函、整改通知、晨报，人工复核发出",
    badgeClass: "bg-blue-50 text-blue-700 border-blue-200",
  },
  L3: {
    label: "L3 异常预警防呆",
    desc: "持续巡检镜像与受控文档，触发风险预警与门禁拦截",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200",
  },
  L4: {
    label: "L4 人工确认半自动",
    desc: "强制「生成草稿 → 人工审批确认 → 平台执行」闭环",
    badgeClass: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
};

function readStringArray(meta: Readonly<Record<string, unknown>>, key: string): string[] {
  const v = meta[key];
  return Array.isArray(v) ? v.map((x) => String(x)) : [];
}

export default function DigitalEmployeesOrgPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const canEdit = Boolean(
    user?.is_admin ||
      user?.auth_mode === "dev_bypass" ||
      user?.roles?.includes("it_admin"),
  );

  const { data: empResp, isLoading: empLoading, isFetching, refetch } =
    useDigitalEmployeesQuery();
  const { data: runsResp, isLoading: runsLoading } = useAgentRunsQuery({
    limit: 80,
  });
  const invalidateAll = useInvalidateDigitalEmployees();

  const [activeTab, setActiveTab] = useState<ConsoleTab>("roster");
  const [selectedDept, setSelectedDept] = useState<string>("ALL");
  const [selectedLevel, setSelectedLevel] = useState<string>("ALL");
  const [configEmployee, setConfigEmployee] =
    useState<DigitalEmployeeItem | null>(null);
  const [runEmployee, setRunEmployee] =
    useState<DigitalEmployeeItem | null>(null);

  const employees = empResp?.items ?? [];
  const availableTools = empResp?.available_tools ?? [];
  const runs = runsResp?.items ?? [];

  const pendingDraftsCount = useMemo(
    () => runs.filter((r) => r.status === "draft_pending_review").length,
    [runs],
  );
  const activatedCount = useMemo(
    () => employees.filter((e) => e.has_deterministic_workflow).length,
    [employees],
  );

  const departments = useMemo(
    () => Array.from(new Set(employees.map((d) => d.department))),
    [employees],
  );

  const filtered = useMemo(
    () =>
      employees.filter((emp) => {
        if (selectedDept !== "ALL" && emp.department !== selectedDept) return false;
        if (selectedLevel !== "ALL" && emp.current_level !== selectedLevel)
          return false;
        return true;
      }),
    [employees, selectedDept, selectedLevel],
  );

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部控制台概览 */}
      <div className="rounded-2xl border border-blue-200/80 bg-gradient-to-r from-blue-50 via-white to-indigo-50/60 p-5 dark:border-blue-900/50 dark:from-blue-950/30 dark:via-card dark:to-indigo-950/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-white px-2.5 py-0.5 text-xs font-semibold text-blue-700">
              <Bot className="size-3.5" />
              <span>数据库驱动 · Python 原生数字员工运行时</span>
            </div>
            <h1 className="mt-2 text-lg font-bold text-slate-900 dark:text-foreground">
              数字员工运行控制台（配置 · 试跑 · 草稿人工审批闭环）
            </h1>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              已激活首批 3 大岗位确定性巡检流（<strong>DE-ENG-01 齐套/BOM 巡检</strong>、
              <strong>DE-MKT-01 逾期应收催收草稿</strong>、<strong>DE-FIN-01 每日业财晨报</strong>），
              支持在线维护 <code>SKILL.md</code> 与只读工具白名单，所有 L2/L4 动作强制经人工审批确认。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={isFetching}
              onClick={() => void refetch()}
            >
              <RefreshCw
                className={`size-3.5 ${isFetching ? "animate-spin" : ""}`}
              />
              刷新状态
            </Button>
            <Button
              size="sm"
              onClick={() => navigate("/requirements?mode=submit")}
            >
              <MessageSquarePlus className="size-3.5" />
              提报新岗位能力
            </Button>
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200/80 bg-white/90 px-3 py-2 text-xs dark:border-border dark:bg-card">
            <div className="text-[11px] text-muted-foreground">数据库托管数字员工</div>
            <div className="mt-0.5 text-base font-bold text-foreground">
              {employees.length} 名
            </div>
          </div>
          <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/70 px-3 py-2 text-xs dark:border-emerald-900/50 dark:bg-emerald-950/20">
            <div className="text-[11px] text-emerald-700 dark:text-emerald-300">已激活确定性巡检流</div>
            <div className="mt-0.5 text-base font-bold text-emerald-800 dark:text-emerald-200">
              {activatedCount} 岗位（实时可试跑）
            </div>
          </div>
          <div className="rounded-xl border border-amber-200/80 bg-amber-50/70 px-3 py-2 text-xs dark:border-amber-900/50 dark:bg-amber-950/20">
            <div className="text-[11px] text-amber-800 dark:text-amber-300">待人工确认草稿</div>
            <div className="mt-0.5 text-base font-bold text-amber-900 dark:text-amber-200">
              {pendingDraftsCount} 份
            </div>
          </div>
          <div className="rounded-xl border border-slate-200/80 bg-white/90 px-3 py-2 text-xs dark:border-border dark:bg-card">
            <div className="text-[11px] text-muted-foreground">累计执行与巡检记录</div>
            <div className="mt-0.5 text-base font-bold text-foreground">
              {runs.length} 次
            </div>
          </div>
        </div>
      </div>

      {/* 主 Tab 栏 */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs dark:border-border dark:bg-card">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setActiveTab("roster")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              activeTab === "roster"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
            }`}
          >
            <Bot className="size-3.5" />
            <span>数字员工档案与试跑 ({employees.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("drafts")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              activeTab === "drafts"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
            }`}
          >
            <ClipboardCheck className="size-3.5" />
            <span>待确认草稿审批 ({pendingDraftsCount})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("runs")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
              activeTab === "runs"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100 dark:text-muted-foreground"
            }`}
          >
            <History className="size-3.5" />
            <span>全部执行与晨报历史 ({runs.length})</span>
          </button>
        </div>

        {activeTab === "roster" && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedDept}
              onChange={(e) => setSelectedDept(e.target.value)}
              className="rounded-lg border border-slate-200 px-2 py-1 text-xs dark:border-border dark:bg-background"
            >
              <option value="ALL">全部部门</option>
              {departments.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              value={selectedLevel}
              onChange={(e) => setSelectedLevel(e.target.value)}
              className="rounded-lg border border-slate-200 px-2 py-1 text-xs dark:border-border dark:bg-background"
            >
              <option value="ALL">全部等级</option>
              <option value="L1">L1</option>
              <option value="L2">L2</option>
              <option value="L3">L3</option>
              <option value="L4">L4</option>
            </select>
          </div>
        )}
      </div>

      {activeTab === "drafts" ? (
        <AgentRunsAndDraftsPanel
          runs={runs}
          isLoading={runsLoading}
          onlyDrafts={true}
          onReviewed={invalidateAll}
        />
      ) : activeTab === "runs" ? (
        <AgentRunsAndDraftsPanel
          runs={runs}
          isLoading={runsLoading}
          onlyDrafts={false}
          onReviewed={invalidateAll}
        />
      ) : empLoading ? (
        <div className="flex items-center justify-center gap-2 py-16 text-xs text-muted-foreground">
          <Loader2 className="size-4 animate-spin text-blue-600" />
          <span>正在加载数据库驱动的数字员工档案...</span>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {filtered.map((emp) => {
            const dataMaterials = readStringArray(emp.metadata_json, "dataMaterials");
            const workflowTouchpoints = readStringArray(
              emp.metadata_json,
              "workflowTouchpoints",
            );
            const relatedLabel =
              String(emp.metadata_json.relatedRouteLabel || "") ||
              emp.related_route ||
              "业务工作台";

            return (
              <div
                key={emp.id}
                className={`flex flex-col rounded-2xl border bg-white p-4 shadow-2xs transition hover:border-blue-300 dark:bg-card ${
                  emp.has_deterministic_workflow
                    ? "border-blue-200/90 dark:border-blue-900/60"
                    : "border-slate-200 dark:border-border"
                } ${!emp.is_enabled ? "opacity-65" : ""}`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 dark:border-border">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-700 dark:bg-muted dark:text-foreground">
                        {emp.code}
                      </span>
                      <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                        {emp.name}
                      </h2>
                      {emp.has_deterministic_workflow && (
                        <Badge
                          variant="default"
                          data-size="sm"
                          className="gap-1 bg-emerald-600 text-white"
                        >
                          <Sparkles className="size-2.5" />
                          已激活巡检流
                        </Badge>
                      )}
                      {emp.pending_drafts_count > 0 && (
                        <Badge variant="destructive" data-size="sm">
                          待审草稿 {emp.pending_drafts_count}
                        </Badge>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <Building2 className="size-3.5 text-blue-600" />
                        归属：{emp.department}
                      </span>
                      <span>汇报：{emp.report_to}</span>
                      <span className="inline-flex items-center gap-1">
                        <Shield className="size-3 text-emerald-600" />
                        {emp.model_policy}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 text-[11px]">
                    <span
                      className={`rounded-md border px-2 py-0.5 font-bold ${LEVEL_META[emp.current_level].badgeClass}`}
                    >
                      当前 {emp.current_level}
                    </span>
                    <ArrowRight className="size-3 text-slate-400" />
                    <span
                      className={`rounded-md border px-2 py-0.5 font-semibold ${LEVEL_META[emp.target_level].badgeClass}`}
                    >
                      目标 {emp.target_level}
                    </span>
                  </div>
                </div>

                {/* SKILL 摘要 + 已授权只读工具 */}
                <div className="mt-3 space-y-2 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-semibold text-slate-600">
                      工具白名单：
                    </span>
                    {emp.allowed_tools.map((t) => (
                      <span
                        key={t}
                        className="rounded border border-blue-200/80 bg-blue-50/70 px-1.5 py-0.5 font-mono text-[10px] text-blue-800 dark:border-blue-900 dark:bg-blue-950/30 dark:text-blue-200"
                      >
                        {t}
                      </span>
                    ))}
                  </div>

                  {(dataMaterials.length > 0 || workflowTouchpoints.length > 0) && (
                    <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                      {dataMaterials.length > 0 && (
                        <div className="rounded-xl bg-slate-50/80 p-2.5 dark:bg-muted/30">
                          <div className="mb-1 flex items-center gap-1 font-semibold text-slate-700 dark:text-foreground">
                            <Database className="size-3 text-blue-600" />
                            <span>喂入的部门数据材料</span>
                          </div>
                          <ul className="space-y-0.5 text-[11px] text-slate-600 dark:text-muted-foreground">
                            {dataMaterials.slice(0, 3).map((m) => (
                              <li key={m}>· {m}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {workflowTouchpoints.length > 0 && (
                        <div className="rounded-xl bg-amber-50/50 p-2.5 dark:bg-amber-950/20">
                          <div className="mb-1 flex items-center gap-1 font-semibold text-slate-700 dark:text-foreground">
                            <Workflow className="size-3 text-amber-600" />
                            <span>切入工作环节</span>
                          </div>
                          <ul className="space-y-0.5 text-[11px] text-slate-600 dark:text-muted-foreground">
                            {workflowTouchpoints.slice(0, 2).map((w) => (
                              <li key={w}>· {w}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* 操作栏 */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs dark:border-border">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="xs"
                      disabled={!emp.is_enabled}
                      onClick={() => setRunEmployee(emp)}
                    >
                      <Play className="size-3" />
                      一键试跑
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => setConfigEmployee(emp)}
                    >
                      <Settings2 className="size-3" />
                      {canEdit ? "配置 SKILL / 工具" : "查看配置"}
                    </Button>
                    {emp.last_run_status && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                        <CheckCircle2 className="size-3 text-emerald-600" />
                        最近：{emp.last_run_status}（累计 {emp.total_runs_count} 次）
                      </span>
                    )}
                  </div>

                  {emp.related_route && (
                    <button
                      type="button"
                      onClick={() => navigate(emp.related_route!)}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-600 hover:text-blue-600"
                    >
                      <span>{relatedLabel}</span>
                      <ArrowRight className="size-3" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <EmployeeConfigDrawer
        employee={configEmployee}
        availableTools={availableTools}
        canEdit={canEdit}
        onClose={() => setConfigEmployee(null)}
        onSaved={invalidateAll}
      />

      <EmployeeRunDialog
        employee={runEmployee}
        onClose={() => setRunEmployee(null)}
        onCompleted={invalidateAll}
      />
    </div>
  );
}
