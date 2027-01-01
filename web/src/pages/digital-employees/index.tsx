import {
  AlertTriangle,
  ArrowRight,
  Bell,
  Bot,
  Building2,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FlaskConical,
  History,
  Loader2,
  MessageSquarePlus,
  Play,
  Power,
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
  updateRuntimeSwitches,
  useAgentRunsQuery,
  useDigitalEmployeesQuery,
  useInvalidateDigitalEmployees,
  useRuntimeSwitchesQuery,
} from "../../api/digitalEmployees";
import { AgentRunsAndDraftsPanel } from "../../components/digital-employees/AgentRunsAndDraftsPanel";
import {
  EmployeeConfigDrawer,
  type EmployeeDrawerTab,
} from "../../components/digital-employees/EmployeeConfigDrawer";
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

function formatCronShort(cron: string | null): string {
  if (!cron) return "按需";
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return cron;
  const [m, h, , , dow] = parts;
  const hh = h.padStart(2, "0");
  const mm = m.padStart(2, "0");
  if (dow === "1") return `周一 ${hh}:${mm}`;
  if (dow === "1-5") return `工作日 ${hh}:${mm}`;
  return `${hh}:${mm} (${dow})`;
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
  const { data: switchesResp } = useRuntimeSwitchesQuery();
  const { data: runsResp, isLoading: runsLoading } = useAgentRunsQuery({
    limit: 80,
  });
  const invalidateAll = useInvalidateDigitalEmployees();

  const [activeTab, setActiveTab] = useState<ConsoleTab>("roster");
  const [selectedDept, setSelectedDept] = useState<string>("ALL");
  const [selectedLevel, setSelectedLevel] = useState<string>("ALL");
  const [configEmployeeCode, setConfigEmployeeCode] = useState<string | null>(null);
  const [configInitialTab, setConfigInitialTab] = useState<EmployeeDrawerTab>("profile");
  const [runEmployee, setRunEmployee] =
    useState<DigitalEmployeeItem | null>(null);
  const [switchSaving, setSwitchSaving] = useState(false);
  const [switchErr, setSwitchErr] = useState<string | null>(null);

  const employees = empResp?.items ?? [];
  const availableTools = empResp?.available_tools ?? [];
  const runs = runsResp?.items ?? [];

  const configEmployee = useMemo(
    () => employees.find((e) => e.code === configEmployeeCode) ?? null,
    [employees, configEmployeeCode],
  );

  const pendingDraftsCount = useMemo(
    () => runs.filter((r) => r.status === "draft_pending_review").length,
    [runs],
  );
  const activatedCount = useMemo(
    () => employees.filter((e) => e.has_deterministic_workflow).length,
    [employees],
  );

  const cronScheduleSlots = useMemo(() => {
    const slots: Array<{
      planId: string;
      empCode: string;
      empName: string;
      planName: string;
      cronLabel: string;
      rawCron: string;
      isEnabled: boolean;
      isPaused: boolean;
    }> = [];
    for (const emp of employees) {
      for (const p of emp.plans) {
        if (p.trigger_mode === "cron" && p.schedule_cron) {
          slots.push({
            planId: p.id,
            empCode: emp.code,
            empName: emp.name,
            planName: p.plan_name,
            cronLabel: formatCronShort(p.schedule_cron),
            rawCron: p.schedule_cron,
            isEnabled: p.is_enabled,
            isPaused: Boolean(p.paused_reason),
          });
        }
      }
    }
    return slots.sort((a, b) => a.cronLabel.localeCompare(b.cronLabel));
  }, [employees]);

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

  const handleToggleSwitch = async (
    key: "ai_scheduler_enabled" | "ai_dingtalk_dispatch_enabled",
    nextVal: boolean,
  ) => {
    if (!canEdit) return;
    setSwitchSaving(true);
    setSwitchErr(null);
    try {
      await updateRuntimeSwitches({ [key]: nextVal });
      await invalidateAll();
    } catch (e) {
      setSwitchErr(e instanceof Error ? e.message : "切换总开关失败");
    } finally {
      setSwitchSaving(false);
    }
  };

  const schedEnabled = switchesResp?.ai_scheduler_enabled ?? false;
  const dingtalkEnabled = switchesResp?.ai_dingtalk_dispatch_enabled ?? false;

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
              数字员工运行控制台（1对N计划 · 错峰调度 · 三态审批与受控钉钉闭环）
            </h1>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              已激活 5 大岗位确定性巡检流（营销应收、采购缺料/毛利、工程齐套/BOM、财务业财晨报、质量出厂资料包），
              支持按岗位独立维护多计划与业务阈值，所有外部触达均须人工三态审批并受生产安全总开关控制。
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

        {/* 全局运行总开关安全条 */}
        <div className="mt-4 grid grid-cols-1 gap-2.5 lg:grid-cols-2">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/90 bg-white/95 px-3.5 py-2.5 text-xs dark:border-border dark:bg-card">
            <div className="flex items-center gap-2.5">
              <Power
                className={`size-4 ${schedEnabled ? "text-emerald-600" : "text-slate-400"}`}
              />
              <div>
                <div className="flex items-center gap-1.5 font-semibold text-foreground">
                  <span>后台定时错峰巡检总开关</span>
                  <Badge
                    variant={schedEnabled ? "default" : "secondary"}
                    data-size="sm"
                  >
                    {schedEnabled ? "已开启" : "默认关闭 · 静默安全态"}
                  </Badge>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  关闭时后台 Worker 零触发；待生产验证完模型通道连通性后由管理员开启
                </div>
              </div>
            </div>
            {canEdit && (
              <Button
                size="xs"
                variant={schedEnabled ? "outline" : "default"}
                disabled={switchSaving}
                onClick={() =>
                  void handleToggleSwitch("ai_scheduler_enabled", !schedEnabled)
                }
              >
                {schedEnabled ? "停用调度" : "开启调度"}
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/90 bg-white/95 px-3.5 py-2.5 text-xs dark:border-border dark:bg-card">
            <div className="flex items-center gap-2.5">
              <Bell
                className={`size-4 ${dingtalkEnabled ? "text-emerald-600" : "text-slate-400"}`}
              />
              <div>
                <div className="flex items-center gap-1.5 font-semibold text-foreground">
                  <span>审批通过后钉钉推送总开关</span>
                  <Badge
                    variant={dingtalkEnabled ? "default" : "secondary"}
                    data-size="sm"
                  >
                    {dingtalkEnabled ? "已开启" : "默认关闭 · 仅落库审批"}
                  </Badge>
                </div>
                <div className="text-[11px] text-muted-foreground">
                  关闭时批准草稿仅记录回执（不发钉钉）；开启后按限流配额推送个人卡片
                </div>
              </div>
            </div>
            {canEdit && (
              <Button
                size="xs"
                variant={dingtalkEnabled ? "outline" : "default"}
                disabled={switchSaving}
                onClick={() =>
                  void handleToggleSwitch(
                    "ai_dingtalk_dispatch_enabled",
                    !dingtalkEnabled,
                  )
                }
              >
                {dingtalkEnabled ? "关闭推送" : "开启推送"}
              </Button>
            )}
          </div>
        </div>

        {switchErr && (
          <div className="mt-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs text-rose-700">
            {switchErr}
          </div>
        )}

        {/* 早间错峰排班时间轴概览 */}
        {cronScheduleSlots.length > 0 && (
          <div className="mt-3 rounded-xl border border-slate-200/80 bg-white/85 px-3.5 py-2.5 text-xs dark:border-border dark:bg-card">
            <div className="mb-2 flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 font-semibold text-slate-700 dark:text-foreground">
                <CalendarClock className="size-3.5 text-blue-600" />
                早间错峰排班时间轴（15 分钟错峰间隔，避免并发打爆局域网算力机）
              </span>
              <span className="text-[11px] text-muted-foreground">
                CST 15 分钟回溯补漏 · 3 次失败自动熔断
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {cronScheduleSlots.map((slot) => (
                <button
                  key={slot.planId}
                  type="button"
                  onClick={() => {
                    setConfigEmployeeCode(slot.empCode);
                    setConfigInitialTab("plans");
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] transition hover:border-blue-400 ${
                    slot.isPaused
                      ? "border-rose-300 bg-rose-50 text-rose-800"
                      : slot.isEnabled
                        ? "border-blue-200/80 bg-blue-50/50 text-slate-800 dark:border-blue-900 dark:bg-blue-950/30 dark:text-foreground"
                        : "border-slate-200 bg-slate-50 text-slate-400 line-through"
                  }`}
                >
                  <span className="font-mono font-bold text-blue-700 dark:text-blue-300">
                    {slot.cronLabel}
                  </span>
                  <span className="font-mono text-[10px]">{slot.empCode}</span>
                  <span className="max-w-[140px] truncate">{slot.empName}</span>
                  {slot.isPaused && <AlertTriangle className="size-3 text-rose-600" />}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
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
            <span>数字员工档案与计划 ({employees.length})</span>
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
          canPromote={canEdit}
          onReviewed={invalidateAll}
        />
      ) : activeTab === "runs" ? (
        <AgentRunsAndDraftsPanel
          runs={runs}
          isLoading={runsLoading}
          onlyDrafts={false}
          canPromote={canEdit}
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
            const pausedPlans = emp.plans.filter((p) => Boolean(p.paused_reason));
            const q = emp.quality_7d;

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
                      <Badge variant="outline" data-size="sm" className="font-mono text-[10px]">
                        v{emp.active_revision_no}
                      </Badge>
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
                      {pausedPlans.length > 0 && (
                        <Badge variant="destructive" data-size="sm" className="gap-1">
                          <AlertTriangle className="size-2.5" />
                          熔断计划 {pausedPlans.length}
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

                {/* 7 天审批质量微型指标条 */}
                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50/90 px-2.5 py-1.5 text-[11px] dark:bg-muted/25">
                  <span className="font-medium text-slate-600 dark:text-muted-foreground">
                    近 7 天草稿审批质量（{q.total_reviewed} 份）
                  </span>
                  {q.total_reviewed > 0 ? (
                    <div className="flex flex-wrap items-center gap-2 font-mono text-[10px]">
                      <span className="text-emerald-700">直接采纳 {q.approved_rate}%</span>
                      <span className="text-blue-700">改稿采纳 {q.edited_rate}%</span>
                      <span className="text-rose-700">驳回 {q.rejected_rate}%</span>
                    </div>
                  ) : (
                    <span className="text-[10px] text-muted-foreground">暂无已审批样本</span>
                  )}
                </div>

                {/* 工具白名单 + 部门材料 */}
                <div className="mt-2.5 space-y-2 text-xs">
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
                      onClick={() => {
                        setConfigEmployeeCode(emp.code);
                        setConfigInitialTab("plans");
                      }}
                    >
                      <CalendarClock className="size-3" />
                      管理计划 ({emp.plans.length})
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => {
                        setConfigEmployeeCode(emp.code);
                        setConfigInitialTab("tuning");
                      }}
                    >
                      <FlaskConical className="size-3" />
                      调优评测
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => {
                        setConfigEmployeeCode(emp.code);
                        setConfigInitialTab("profile");
                      }}
                    >
                      <Settings2 className="size-3" />
                      {canEdit ? "配置 SKILL" : "查看档案"}
                    </Button>
                    {emp.last_run_status && (
                      <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
                        <CheckCircle2 className="size-3 text-emerald-600" />
                        最近：{emp.last_run_status}（{emp.total_runs_count} 次）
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
        initialTab={configInitialTab}
        onClose={() => setConfigEmployeeCode(null)}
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
