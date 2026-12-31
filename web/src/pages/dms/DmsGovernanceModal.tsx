import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BellRing,
  CheckCircle2,
  ClipboardList,
  Hash,
  Loader2,
  Lock,
  Plus,
  RotateCcw,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  DMS_BUSINESS_LINES,
  DMS_PROJECT_SUBDIRS,
  type DmsCodingRuleItem,
  type DmsCompletenessRuleItem,
  type DmsRootZone,
  fetchDmsCodingRules,
  fetchDmsCompletenessRules,
  fetchDmsGovernanceSettings,
  fetchDmsRoleMembers,
  resetDmsCodingRulesApi,
  resetDmsCompletenessRulesApi,
  testDmsDingtalkNotifyApi,
  updateDmsCodingRulesApi,
  updateDmsCompletenessRulesApi,
  updateDmsGovernanceSettingsApi,
  updateDmsRoleMembersApi,
} from "../../api/dms";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";
import { Switch } from "#components/ui/switch";

interface CodingRuleDraft {
  readonly root_zone: DmsRootZone;
  readonly label: string;
  readonly prefix: string;
  readonly include_year: boolean;
  readonly year_format: "YYYY" | "YY";
  readonly seq_digits: number;
  readonly description: string;
  readonly entries: readonly { readonly id: string; readonly name: string; readonly code: string }[];
}

function toCodingDrafts(items: readonly DmsCodingRuleItem[]): readonly CodingRuleDraft[] {
  return items.map((r) => ({
    root_zone: r.root_zone,
    label: r.label,
    prefix: r.prefix ?? "",
    include_year: Boolean(r.include_year),
    year_format: r.year_format === "YY" ? "YY" : "YYYY",
    seq_digits: r.seq_digits || 3,
    description: r.description || "",
    entries: Object.entries(r.code_map || {}).map(([name, code], idx) => ({
      id: `${r.root_zone}-${idx}-${name}`,
      name,
      code,
    })),
  }));
}

function previewCodingRule(draft: CodingRuleDraft): { formula: string; example: string } {
  const nowYear = String(new Date().getFullYear());
  const yVal = draft.year_format === "YY" ? nowYear.slice(-2) : nowYear;
  const seqMask = "N".repeat(Math.max(2, Math.min(5, draft.seq_digits || 3)));
  const seqSample = "1".padStart(Math.max(2, Math.min(5, draft.seq_digits || 3)), "0");
  const typePlaceholder =
    draft.root_zone === "PROJ_项目交付主库"
      ? "{分区类型码}"
      : draft.root_zone === "DEPT_部门受控区" || draft.root_zone === "SUB_摩世勒独立区"
        ? "{部门类型码}"
        : "{分类类型码}";
  const firstCode = draft.entries.find((e) => e.code.trim())?.code.trim().toUpperCase() || "TYPE";
  const prefix = draft.prefix.trim().toUpperCase();
  const fParts: string[] = [];
  const eParts: string[] = [];
  if (prefix) {
    fParts.push(prefix);
    eParts.push(prefix);
  }
  if (draft.root_zone === "PROJ_项目交付主库") {
    fParts.push("{项目号}");
    eParts.push(`IMA${nowYear}01`);
  }
  fParts.push(typePlaceholder);
  eParts.push(firstCode);
  if (draft.include_year) {
    fParts.push(`{${draft.year_format}}`);
    eParts.push(yVal);
  }
  fParts.push(`{${seqMask}}`);
  eParts.push(seqSample);
  return { formula: fParts.join("-"), example: eParts.join("-") };
}

interface DmsGovernanceModalProps {
  readonly open: boolean;
  readonly initialTab?: "roles" | "switches" | "completeness" | "coding";
  readonly onClose: () => void;
  readonly onSaved: (message: string) => void;
}

export function DmsGovernanceModal({
  open,
  initialTab = "roles",
  onClose,
  onSaved,
}: DmsGovernanceModalProps) {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"roles" | "switches" | "completeness" | "coding">(initialTab);
  const [kw, setKw] = useState("");
  const [roleFilter, setRoleFilter] = useState<"all" | "controllers" | "managers">("all");
  const [controllerIds, setControllerIds] = useState<readonly string[]>([]);
  const [managerIds, setManagerIds] = useState<readonly string[]>([]);

  const [pubMgr, setPubMgr] = useState(false);
  const [upgMgr, setUpgMgr] = useState(false);
  const [aiMgr, setAiMgr] = useState(false);
  const [allowSelf, setAllowSelf] = useState(true);
  const [rulesDraft, setRulesDraft] = useState<readonly DmsCompletenessRuleItem[]>([]);
  const [resettingRules, setResettingRules] = useState(false);
  const [codingDrafts, setCodingDrafts] = useState<readonly CodingRuleDraft[]>([]);
  const [activeCodingZone, setActiveCodingZone] = useState<DmsRootZone>("PROJ_项目交付主库");
  const [resettingCoding, setResettingCoding] = useState(false);

  const [saving, setSaving] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [testingNotify, setTestingNotify] = useState(false);
  const [notifyTestRes, setNotifyTestRes] = useState<{
    readonly ok: boolean;
    readonly text: string;
  } | null>(null);

  const settingsQuery = useQuery({
    queryKey: ["dms", "governance-settings"],
    queryFn: fetchDmsGovernanceSettings,
    enabled: open,
  });

  const membersQuery = useQuery({
    queryKey: ["dms", "governance-role-members"],
    queryFn: fetchDmsRoleMembers,
    enabled: open,
  });

  const completenessRulesQuery = useQuery({
    queryKey: ["dms", "completeness-rules"],
    queryFn: () => fetchDmsCompletenessRules(false),
    enabled: open,
  });

  const codingRulesQuery = useQuery({
    queryKey: ["dms", "coding-rules"],
    queryFn: fetchDmsCodingRules,
    enabled: open,
  });

  useEffect(() => {
    if (open) setTab(initialTab);
  }, [open, initialTab]);

  useEffect(() => {
    if (!completenessRulesQuery.data) return;
    setRulesDraft(completenessRulesQuery.data.items);
  }, [completenessRulesQuery.data]);

  useEffect(() => {
    if (!codingRulesQuery.data) return;
    setCodingDrafts(toCodingDrafts(codingRulesQuery.data));
  }, [codingRulesQuery.data]);

  useEffect(() => {
    if (!settingsQuery.data) return;
    setPubMgr(settingsQuery.data.require_manager_for_publish);
    setUpgMgr(settingsQuery.data.require_manager_for_upgrade);
    setAiMgr(settingsQuery.data.require_manager_for_to_ai);
    setAllowSelf(settingsQuery.data.allow_self_approve);
  }, [settingsQuery.data]);

  useEffect(() => {
    if (!membersQuery.data) return;
    setControllerIds(
      membersQuery.data.items.filter((i) => i.is_controller).map((i) => i.id),
    );
    setManagerIds(
      membersQuery.data.items.filter((i) => i.is_manager).map((i) => i.id),
    );
  }, [membersQuery.data]);

  const members = membersQuery.data?.items ?? [];
  const filteredMembers = useMemo(() => {
    const q = kw.trim().toLowerCase();
    const qCompact = q.replace(/\s+/g, "");
    const ctrlSet = new Set(controllerIds);
    const mgrSet = new Set(managerIds);
    return members.filter((m) => {
      if (roleFilter === "controllers" && !ctrlSet.has(m.id)) return false;
      if (roleFilter === "managers" && !mgrSet.has(m.id)) return false;
      if (!q) return true;
      return (
        m.name.toLowerCase().includes(q) ||
        (m.pinyin || "").toLowerCase().includes(qCompact) ||
        (m.pinyin_initials || "").toLowerCase().includes(qCompact) ||
        (m.nas_username || "").toLowerCase().includes(qCompact) ||
        (m.dept_name || "").toLowerCase().includes(q) ||
        (m.title || "").toLowerCase().includes(q)
      );
    });
  }, [members, kw, roleFilter, controllerIds, managerIds]);

  if (!open) return null;

  const toggleId = (
    list: readonly string[],
    setter: (next: readonly string[]) => void,
    id: string,
  ) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  };

  const handleSave = async () => {
    setSaving(true);
    setErrMsg(null);
    try {
      await updateDmsRoleMembersApi({
        controller_user_ids: controllerIds,
        manager_user_ids: managerIds,
      });
      await updateDmsGovernanceSettingsApi({
        require_manager_for_publish: pubMgr,
        require_manager_for_upgrade: upgMgr,
        require_manager_for_to_ai: aiMgr,
        allow_self_approve: allowSelf,
      });
      if (rulesDraft.length > 0) {
        await updateDmsCompletenessRulesApi(rulesDraft);
      }
      if (codingDrafts.length > 0) {
        const codingPayload = codingDrafts.map((d) => {
          const codeMap: Record<string, string> = {};
          for (const e of d.entries) {
            const k = e.name.trim();
            const v = e.code.trim().toUpperCase();
            if (k && v) {
              codeMap[k] = v;
            }
          }
          return {
            root_zone: d.root_zone,
            prefix: d.prefix.trim().toUpperCase(),
            include_year: d.include_year,
            year_format: d.year_format,
            seq_digits: d.seq_digits,
            description: d.description.trim() || undefined,
            code_map: codeMap,
          };
        });
        await updateDmsCodingRulesApi(codingPayload);
      }
      await queryClient.invalidateQueries({ queryKey: ["dms"] });
      onSaved(
        `已保存文控治理配置：文控专员 ${controllerIds.length} 人、部门主管 ${managerIds.length} 人、项目完备性 ${rulesDraft.length} 项、6 大区编码规则已生效。`,
      );
      onClose();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "保存配置失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-3 sm:p-4">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border bg-background shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Settings2 className="size-4 text-primary" />
            <h3 className="text-base font-semibold">
              文控角色授权与审批流程开关（管理员专属）
            </h3>
          </div>
          <Button size="icon" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        {/* Tabs */}
        <div className="flex flex-wrap gap-2 border-b bg-muted/20 px-5 py-2 text-xs">
          <Button
            size="xs"
            variant={tab === "roles" ? "default" : "outline"}
            onClick={() => setTab("roles")}
          >
            <Users className="size-3.5" />
            文控专员 ({controllerIds.length}) & 部门主管 ({managerIds.length})
          </Button>
          <Button
            size="xs"
            variant={tab === "switches" ? "default" : "outline"}
            onClick={() => setTab("switches")}
          >
            <ShieldCheck className="size-3.5" />
            审批流程开关 & 钉钉测试
          </Button>
          <Button
            size="xs"
            variant={tab === "coding" ? "default" : "outline"}
            onClick={() => setTab("coding")}
          >
            <Hash className="size-3.5" />
            编码类型与逐级规则
          </Button>
          <Button
            size="xs"
            variant={tab === "completeness" ? "default" : "outline"}
            onClick={() => setTab("completeness")}
          >
            <ClipboardList className="size-3.5" />
            项目完备性标准 ({rulesDraft.filter((r) => r.is_active).length})
          </Button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4 text-xs">
          {errMsg && (
            <div className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-200">
              {errMsg}
            </div>
          )}

          {tab === "roles" && (
            <div className="space-y-3">
              <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-3 text-[11px] text-slate-700 dark:border-sky-900 dark:bg-sky-950/20 dark:text-slate-300">
                此处勾选将直接同步至 RBAC 权限表（可叠加在员工原有部门角色之上，不影响菜单权限）。
                提交文控单时，「归口文控专员」与「审核部门主管」列表<strong>仅展示此处勾选的人员</strong>，彻底告别全员 137 人大海捞针。
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="relative min-w-[220px] flex-1">
                  <Search className="pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
                  <Input
                    className="h-8 pl-8 pr-7 text-xs"
                    placeholder="搜姓名 / 全拼 / 首字母 / 部门（如：刘、liu、lbt）..."
                    value={kw}
                    onChange={(e) => setKw(e.target.value)}
                  />
                  {kw && (
                    <button
                      type="button"
                      onClick={() => setKw("")}
                      className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
                      title="清空搜索"
                    >
                      <X className="size-3.5" />
                    </button>
                  )}
                </div>
                <div className="flex gap-1">
                  {[
                    { k: "all" as const, l: `全员 (${members.length})` },
                    { k: "controllers" as const, l: `已选文控 (${controllerIds.length})` },
                    { k: "managers" as const, l: `已选主管 (${managerIds.length})` },
                  ].map((f) => (
                    <Button
                      key={f.k}
                      size="xs"
                      variant={roleFilter === f.k ? "default" : "outline"}
                      onClick={() => setRoleFilter(f.k)}
                    >
                      {f.l}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="max-h-80 overflow-y-auto rounded-xl border">
                {membersQuery.isLoading ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" />
                    加载员工列表...
                  </div>
                ) : (
                  <table className="w-full border-collapse text-left text-xs">
                    <thead className="sticky top-0 bg-muted/90 text-[11px] text-muted-foreground">
                      <tr className="border-b">
                        <th className="px-3 py-2">员工姓名 / 部门 / 职位</th>
                        <th className="px-3 py-2 text-center">文控专员 (dms_controller)</th>
                        <th className="px-3 py-2 text-center">部门主管 (dms_manager)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {filteredMembers.length === 0 ? (
                        <tr>
                          <td colSpan={3} className="px-3 py-6 text-center text-muted-foreground">
                            <div>
                              未找到匹配「{kw || "当前条件"}」的人员
                            </div>
                            {roleFilter !== "all" && kw.trim() && (
                              <Button
                                type="button"
                                size="xs"
                                variant="outline"
                                className="mt-2"
                                onClick={() => setRoleFilter("all")}
                              >
                                当前仅在「{roleFilter === "controllers" ? "已选文控" : "已选主管"}」中筛选 · 点此切回「全员」查找
                              </Button>
                            )}
                          </td>
                        </tr>
                      ) : (
                        filteredMembers.map((m) => {
                        const isCtrl = controllerIds.includes(m.id);
                        const isMgr = managerIds.includes(m.id);
                        return (
                          <tr key={m.id} className="hover:bg-muted/20">
                            <td className="px-3 py-2">
                              <div className="flex items-center gap-1.5 font-medium">
                                <span>{m.name}</span>
                                {m.pinyin && (
                                  <span className="font-mono text-[10px] font-normal text-muted-foreground">
                                    {m.pinyin}
                                  </span>
                                )}
                                {m.is_admin && (
                                  <Badge variant="outline" className="px-1 py-0 text-[9px]">
                                    管理员
                                  </Badge>
                                )}
                              </div>
                              <div className="text-[11px] text-muted-foreground">
                                {m.dept_name || "未分部门"}
                                {m.title ? ` · ${m.title}` : ""}
                              </div>
                            </td>
                            <td className="px-3 py-2 text-center">
                              <label className="inline-flex cursor-pointer items-center gap-1.5 select-none">
                                <input
                                  type="checkbox"
                                  className="size-4 accent-primary"
                                  checked={isCtrl}
                                  onChange={() =>
                                    toggleId(controllerIds, setControllerIds, m.id)
                                  }
                                />
                                <span className={isCtrl ? "font-semibold text-primary" : "text-muted-foreground"}>
                                  {isCtrl ? "文控" : "—"}
                                </span>
                              </label>
                            </td>
                            <td className="px-3 py-2 text-center">
                              <label className="inline-flex cursor-pointer items-center gap-1.5 select-none">
                                <input
                                  type="checkbox"
                                  className="size-4 accent-amber-600"
                                  checked={isMgr}
                                  onChange={() =>
                                    toggleId(managerIds, setManagerIds, m.id)
                                  }
                                />
                                <span className={isMgr ? "font-semibold text-amber-700 dark:text-amber-300" : "text-muted-foreground"}>
                                  {isMgr ? "主管" : "—"}
                                </span>
                              </label>
                            </td>
                          </tr>
                        );
                      })
                      )}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          )}

          {tab === "switches" && (
            <div className="space-y-3">
              <div className="space-y-2.5">
                {[
                  {
                    title: "首次发布（含改编码另存）需要部门主管审批",
                    desc: "默认关闭（灰态）：小企业快响应，由归口文控专员直审直上；后续按需随时开启。",
                    checked: pubMgr,
                    onChange: setPubMgr,
                    locked: false,
                  },
                  {
                    title: "修订版本升版（V1.0 → V1.1 / V2.0）需要部门主管审批",
                    desc: "默认关闭（灰态）：员工检出改完提交修订申请，仅需归口文控专员核验上架。",
                    checked: upgMgr,
                    onChange: setUpgMgr,
                    locked: false,
                  },
                  {
                    title: "移交 AI 知识语料库需要部门主管审批",
                    desc: "默认关闭（灰态）：由归口文控专员核验脱敏合规后直接拷贝入 AI 语料库。",
                    checked: aiMgr,
                    onChange: setAiMgr,
                    locked: false,
                  },
                  {
                    title: "历史作废封存（移入废弃冷库）必须经部门主管审批",
                    desc: "高风险资产下架，系统强制锁定开启（不可关闭）：即使文控本人发起作废也必须经部门主管同意。",
                    checked: true,
                    onChange: () => {},
                    locked: true,
                  },
                  {
                    title: "允许单人部门文控自审（审计日志自动追加 [自审标记]）",
                    desc: "开启可避免只有 1 名文控的小部门卡死；关闭则严格执行提交人与审批人回避。",
                    checked: allowSelf,
                    onChange: setAllowSelf,
                    locked: false,
                  },
                ].map((item) => (
                  <div
                    key={item.title}
                    className={`flex items-center justify-between gap-4 rounded-xl border p-3.5 ${
                      item.locked ? "border-amber-300 bg-amber-50/50 dark:border-amber-800 dark:bg-amber-950/20" : "bg-muted/15"
                    }`}
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-1.5 font-semibold">
                        <span>{item.title}</span>
                        {item.locked && (
                          <Badge variant="outline" className="gap-1 border-amber-400 text-[10px] text-amber-800 dark:text-amber-300">
                            <Lock className="size-2.5" />
                            强制锁定
                          </Badge>
                        )}
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        {item.desc}
                      </p>
                    </div>
                    <Switch
                      checked={item.checked}
                      disabled={item.locked}
                      onCheckedChange={item.onChange}
                    />
                  </div>
                ))}
              </div>

              {/* 一键测试钉钉个人工作通知（asyncsend_v2） */}
              <div className="space-y-2 rounded-xl border border-sky-200 bg-sky-50/40 p-3.5 dark:border-sky-900 dark:bg-sky-950/20">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5 font-semibold text-sky-900 dark:text-sky-200">
                      <BellRing className="size-3.5" />
                      钉钉个人工作通知（asyncsend_v2）连通性自检
                    </div>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      用于验证生产 `.env` 中 <code>DINGTALK_SYNC_MODE=live</code>、<code>DINGTALK_AGENT_ID</code> 与钉钉应用「发送工作通知」权限是否全部就绪（提交待审、退回给发起人、转委派均走此接口）。
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    disabled={testingNotify}
                    onClick={async () => {
                      setTestingNotify(true);
                      setNotifyTestRes(null);
                      try {
                        const res = await testDmsDingtalkNotifyApi();
                        const st = String(res.receipt.status || "");
                        const err = res.receipt.error ? String(res.receipt.error) : "";
                        const ok = st === "sent";
                        setNotifyTestRes({
                          ok,
                          text: ok
                            ? `✅ 发送成功！已向您的钉钉 (${res.diagnostics.my_dingtalk_userid}) 推送测试卡片（task_id=${String(res.receipt.task_id || "")}）。`
                            : `⚠️ 未实际送达（status=${st}）：${err || "请检查配置"} | SYNC_MODE=${res.diagnostics.dingtalk_sync_mode}, AGENT_ID=${res.diagnostics.agent_id_configured ? "已配" : "未配"}, 我的dingtalk_userid=${res.diagnostics.my_dingtalk_userid || "空"}`,
                        });
                      } catch (e) {
                        setNotifyTestRes({
                          ok: false,
                          text: e instanceof Error ? e.message : "测试接口调用失败",
                        });
                      } finally {
                        setTestingNotify(false);
                      }
                    }}
                  >
                    {testingNotify ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <BellRing className="size-3 text-sky-600" />
                    )}
                    给自己发一条测试卡片
                  </Button>
                </div>
                {notifyTestRes && (
                  <div
                    className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                      notifyTestRes.ok
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200"
                        : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200"
                    }`}
                  >
                    {notifyTestRes.text}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === "completeness" && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/50 p-3 text-[11px] text-slate-700 dark:border-sky-900 dark:bg-sky-950/20 dark:text-slate-300">
                <span>
                  用于「按项目找图」中自动核验每个项目的文档是否齐套（已预置铁人消防 8 项交付初始值，支持自由增删改、切换必齐/建议与匹配关键词）。
                </span>
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    disabled={resettingRules}
                    onClick={async () => {
                      setResettingRules(true);
                      setErrMsg(null);
                      try {
                        const res = await resetDmsCompletenessRulesApi();
                        setRulesDraft(res.items);
                        await queryClient.invalidateQueries({ queryKey: ["dms"] });
                      } catch (e) {
                        setErrMsg(e instanceof Error ? e.message : "恢复初始值失败");
                      } finally {
                        setResettingRules(false);
                      }
                    }}
                  >
                    {resettingRules ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <RotateCcw className="size-3" />
                    )}
                    恢复 8 项初始值
                  </Button>
                  <Button
                    type="button"
                    size="xs"
                    onClick={() =>
                      setRulesDraft((prev) => [
                        ...prev,
                        {
                          rule_code: `COMP_CUSTOM_${prev.length + 1}`,
                          name: `自定义检查项 ${prev.length + 1}`,
                          business_line: "ALL",
                          project_subdir: "正式发布图纸_PDF",
                          keyword_patterns: [],
                          file_exts: [],
                          min_count: 1,
                          is_required: true,
                          sort_order: (prev.length + 1) * 10,
                          is_active: true,
                          description: "",
                        },
                      ])
                    }
                  >
                    <Plus className="size-3" />
                    新增检查项
                  </Button>
                </div>
              </div>

              <div className="space-y-2">
                {rulesDraft.map((rule, idx) => {
                  const updateRule = (patch: Partial<DmsCompletenessRuleItem>) =>
                    setRulesDraft((prev) =>
                      prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)),
                    );
                  return (
                    <div
                      key={`${rule.rule_code}-${idx}`}
                      className={`space-y-2 rounded-xl border p-3 ${
                        rule.is_active ? "bg-background" : "bg-muted/30 opacity-70"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="secondary" className="font-mono text-[10px]">
                            #{idx + 1}
                          </Badge>
                          <Input
                            className="h-7 w-48 text-xs font-semibold"
                            placeholder="检查项名称 *"
                            value={rule.name}
                            onChange={(e) => updateRule({ name: e.target.value })}
                          />
                          <Input
                            className="h-7 w-32 font-mono text-[11px]"
                            placeholder="规则编码"
                            value={rule.rule_code}
                            onChange={(e) =>
                              updateRule({
                                rule_code: e.target.value
                                  .toUpperCase()
                                  .replace(/[^A-Z0-9_-]/g, ""),
                              })
                            }
                          />
                        </div>
                        <div className="flex items-center gap-2">
                          <label className="inline-flex cursor-pointer items-center gap-1 text-[11px]">
                            <input
                              type="checkbox"
                              className="size-3.5 accent-rose-600"
                              checked={rule.is_required}
                              onChange={(e) =>
                                updateRule({ is_required: e.target.checked })
                              }
                            />
                            <span className={rule.is_required ? "font-semibold text-rose-600" : "text-muted-foreground"}>
                              必齐项
                            </span>
                          </label>
                          <label className="inline-flex cursor-pointer items-center gap-1 text-[11px]">
                            <input
                              type="checkbox"
                              className="size-3.5 accent-primary"
                              checked={rule.is_active}
                              onChange={(e) =>
                                updateRule({ is_active: e.target.checked })
                              }
                            />
                            <span>启用</span>
                          </label>
                          <Button
                            type="button"
                            size="xs"
                            variant="ghost"
                            className="text-muted-foreground hover:text-rose-600"
                            disabled={rulesDraft.length <= 1}
                            onClick={() =>
                              setRulesDraft((prev) => prev.filter((_, i) => i !== idx))
                            }
                            title="删除此检查项"
                          >
                            <Trash2 className="size-3.5" />
                          </Button>
                        </div>
                      </div>

                      <div className="grid gap-2 sm:grid-cols-4">
                        <label className="space-y-0.5">
                          <span className="text-[10px] text-muted-foreground">对应项目分区 *</span>
                          <select
                            className="h-7 w-full rounded-md border border-input bg-background px-1.5 text-[11px]"
                            value={rule.project_subdir}
                            onChange={(e) =>
                              updateRule({ project_subdir: e.target.value })
                            }
                          >
                            {DMS_PROJECT_SUBDIRS.map((s) => (
                              <option key={s} value={s}>
                                {s}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-[10px] text-muted-foreground">适用业务线</span>
                          <select
                            className="h-7 w-full rounded-md border border-input bg-background px-1.5 text-[11px]"
                            value={rule.business_line || "ALL"}
                            onChange={(e) =>
                              updateRule({ business_line: e.target.value })
                            }
                          >
                            <option value="ALL">全部业务线通用</option>
                            {DMS_BUSINESS_LINES.map((b) => (
                              <option key={b} value={b}>
                                {b}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-[10px] text-muted-foreground">
                            标题/文件名关键词（逗号分隔，留空不限）
                          </span>
                          <Input
                            className="h-7 text-[11px]"
                            placeholder="如：合同,协议,标书"
                            value={rule.keyword_patterns.join(",")}
                            onChange={(e) =>
                              updateRule({
                                keyword_patterns: e.target.value
                                  .split(/[,，]/)
                                  .map((x) => x.trim())
                                  .filter(Boolean),
                              })
                            }
                          />
                        </label>
                        <label className="space-y-0.5">
                          <span className="text-[10px] text-muted-foreground">
                            限定格式（如 .pdf,.dwg，留空不限）
                          </span>
                          <Input
                            className="h-7 font-mono text-[11px]"
                            placeholder=".pdf"
                            value={rule.file_exts.join(",")}
                            onChange={(e) =>
                              updateRule({
                                file_exts: e.target.value
                                  .split(/[,，]/)
                                  .map((x) => x.trim().toLowerCase())
                                  .filter(Boolean),
                              })
                            }
                          />
                        </label>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {tab === "coding" && (() => {
            const activeDraft =
              codingDrafts.find((d) => d.root_zone === activeCodingZone) ||
              codingDrafts[0];
            const updateActiveDraft = (patch: Partial<CodingRuleDraft>) => {
              if (!activeDraft) return;
              setCodingDrafts((prev) =>
                prev.map((item) =>
                  item.root_zone === activeDraft.root_zone
                    ? { ...item, ...patch }
                    : item,
                ),
              );
            };
            const preview = activeDraft ? previewCodingRule(activeDraft) : null;
            return (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/50 p-3 text-[11px] text-slate-700 dark:border-sky-900 dark:bg-sky-950/20 dark:text-slate-300">
                  <div className="leading-relaxed">
                    <strong>可自定义编码类型 &amp; 逐级规则：</strong>
                    支持按 6 大受控区分别修改「第 1 级前缀」「第 2 级编码类型映射表（可修改/新增/删除）」「第 3 级年份开关与 2/4 位格式」「第 4 级流水号位数」；保存后全员自动生成编码即时生效。
                  </div>
                  <Button
                    type="button"
                    size="xs"
                    variant="outline"
                    disabled={resettingCoding}
                    onClick={async () => {
                      setResettingCoding(true);
                      setErrMsg(null);
                      try {
                        const restored = await resetDmsCodingRulesApi();
                        setCodingDrafts(toCodingDrafts(restored));
                        await queryClient.invalidateQueries({ queryKey: ["dms"] });
                      } catch (err) {
                        setErrMsg(
                          err instanceof Error ? err.message : "恢复默认编码规则失败",
                        );
                      } finally {
                        setResettingCoding(false);
                      }
                    }}
                  >
                    {resettingCoding ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      <RotateCcw className="size-3" />
                    )}
                    恢复 6 区默认规则
                  </Button>
                </div>

                {/* 6 大受控区切换 */}
                <div className="flex flex-wrap gap-1.5">
                  {codingDrafts.map((d) => (
                    <Button
                      key={d.root_zone}
                      type="button"
                      size="xs"
                      variant={
                        activeDraft?.root_zone === d.root_zone
                          ? "default"
                          : "outline"
                      }
                      onClick={() => setActiveCodingZone(d.root_zone)}
                    >
                      {d.label}
                    </Button>
                  ))}
                </div>

                {codingRulesQuery.isLoading || !activeDraft ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" />
                    加载编码规则...
                  </div>
                ) : (
                  <div className="space-y-3 rounded-xl border bg-background p-3.5">
                    {/* 实时预览条 */}
                    {preview && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50/60 px-3 py-2 dark:border-emerald-900 dark:bg-emerald-950/20">
                        <div className="space-y-0.5">
                          <div className="text-[11px] font-semibold text-emerald-900 dark:text-emerald-200">
                            {activeDraft.label} · 当前实时编码公式：
                            <code className="ml-1 rounded bg-white px-1.5 py-0.5 font-mono text-primary dark:bg-background">
                              {preview.formula}
                            </code>
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            自动生成示例：
                            <code className="ml-1 font-mono font-bold text-foreground">
                              {preview.example}
                            </code>
                          </div>
                        </div>
                        <Badge variant="outline" className="font-mono text-[10px]">
                          共 {activeDraft.entries.length} 个编码类型
                        </Badge>
                      </div>
                    )}

                    {/* 逐级结构参数：第1级前缀 / 第3级年份 / 第4级流水号 */}
                    <div className="grid gap-3 rounded-xl border bg-muted/15 p-3 sm:grid-cols-3">
                      <label className="space-y-1">
                        <span className="block text-[11px] font-semibold">
                          第 1 级 · 企业 / 分区前缀
                        </span>
                        <Input
                          className="h-8 font-mono text-xs uppercase"
                          placeholder={
                            activeDraft.root_zone === "PROJ_项目交付主库"
                              ? "留空则直接以项目号打头（可选填如 TR）"
                              : "如 TR-PUB / TR-DEPT / MSL"
                          }
                          value={activeDraft.prefix}
                          onChange={(e) =>
                            updateActiveDraft({
                              prefix: e.target.value.toUpperCase(),
                            })
                          }
                        />
                        <span className="block text-[10px] text-muted-foreground">
                          {activeDraft.root_zone === "PROJ_项目交付主库"
                            ? "项目主库建议留空以精简长度（直接用 ERP 项目号开头）"
                            : "支持大写字母、数字与连字符 -"}
                        </span>
                      </label>

                      <div className="space-y-1">
                        <span className="block text-[11px] font-semibold">
                          第 3 级 · 年份段开关与格式
                        </span>
                        <div className="flex items-center gap-2 pt-0.5">
                          <Switch
                            checked={activeDraft.include_year}
                            onCheckedChange={(v) =>
                              updateActiveDraft({ include_year: v })
                            }
                          />
                          <select
                            className="h-8 flex-1 rounded-md border border-input bg-background px-2 text-xs disabled:opacity-50"
                            disabled={!activeDraft.include_year}
                            value={activeDraft.year_format}
                            onChange={(e) =>
                              updateActiveDraft({
                                year_format:
                                  e.target.value === "YY" ? "YY" : "YYYY",
                              })
                            }
                          >
                            <option value="YYYY">4 位年份（如 2026）</option>
                            <option value="YY">2 位短年（如 26，更精简）</option>
                          </select>
                        </div>
                        <span className="block text-[10px] text-muted-foreground">
                          关闭年份可进一步缩短编码总长度
                        </span>
                      </div>

                      <label className="space-y-1">
                        <span className="block text-[11px] font-semibold">
                          第 4 级 · 顺序流水号位数
                        </span>
                        <select
                          className="h-8 w-full rounded-md border border-input bg-background px-2 text-xs"
                          value={activeDraft.seq_digits}
                          onChange={(e) =>
                            updateActiveDraft({
                              seq_digits: Number(e.target.value) || 3,
                            })
                          }
                        >
                          <option value={2}>2 位流水号（01 ~ 99）</option>
                          <option value={3}>3 位流水号（001 ~ 999，推荐）</option>
                          <option value={4}>4 位流水号（0001 ~ 9999）</option>
                          <option value={5}>5 位流水号（00001 ~ 99999）</option>
                        </select>
                        <span className="block text-[10px] text-muted-foreground">
                          自动顺延并全局查重不冲突
                        </span>
                      </label>
                    </div>

                    {/* 第 2 级：编码类型映射表（增删改） */}
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="text-xs font-semibold">
                            第 2 级 · 编码类型映射表（目录 / 分类 / 部门 ↔ 类型编码）
                          </div>
                          <p className="text-[10px] text-muted-foreground">
                            可自由修改右侧大写编码（如 PDF/CAD/ZD/SOP），也可新增自定义编码类型供员工在移交时直接选用。
                          </p>
                        </div>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={() =>
                            updateActiveDraft({
                              entries: [
                                ...activeDraft.entries,
                                {
                                  id: `custom-${Date.now()}`,
                                  name: "",
                                  code: "",
                                },
                              ],
                            })
                          }
                        >
                          <Plus className="size-3" />
                          新增编码类型
                        </Button>
                      </div>

                      <div className="max-h-56 overflow-y-auto rounded-lg border">
                        <table className="w-full text-left text-xs">
                          <thead className="sticky top-0 bg-muted/90 text-[11px] text-muted-foreground">
                            <tr className="border-b">
                              <th className="px-2.5 py-1.5">
                                目录 / 分类 / 类型名称
                              </th>
                              <th className="w-40 px-2.5 py-1.5">
                                编码类型码（大写）
                              </th>
                              <th className="w-14 px-2 py-1.5 text-center">操作</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y">
                            {activeDraft.entries.map((entry, eIdx) => (
                              <tr key={entry.id}>
                                <td className="px-2 py-1.5">
                                  <Input
                                    className="h-7 text-xs"
                                    placeholder="如：正式发布图纸_PDF / 操作规程"
                                    value={entry.name}
                                    onChange={(e) =>
                                      updateActiveDraft({
                                        entries: activeDraft.entries.map((row, i) =>
                                          i === eIdx
                                            ? { ...row, name: e.target.value }
                                            : row,
                                        ),
                                      })
                                    }
                                  />
                                </td>
                                <td className="px-2 py-1.5">
                                  <Input
                                    className="h-7 font-mono text-xs font-semibold uppercase"
                                    placeholder="如 PDF / CAD / SOP"
                                    value={entry.code}
                                    onChange={(e) =>
                                      updateActiveDraft({
                                        entries: activeDraft.entries.map((row, i) =>
                                          i === eIdx
                                            ? {
                                                ...row,
                                                code: e.target.value.toUpperCase(),
                                              }
                                            : row,
                                        ),
                                      })
                                    }
                                  />
                                </td>
                                <td className="px-2 py-1.5 text-center">
                                  <Button
                                    type="button"
                                    size="xs"
                                    variant="ghost"
                                    className="text-muted-foreground hover:text-rose-600"
                                    disabled={activeDraft.entries.length <= 1}
                                    onClick={() =>
                                      updateActiveDraft({
                                        entries: activeDraft.entries.filter(
                                          (_, i) => i !== eIdx,
                                        ),
                                      })
                                    }
                                    title="删除该编码类型"
                                  >
                                    <Trash2 className="size-3.5" />
                                  </Button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })()}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t bg-muted/20 px-5 py-3 text-xs">
          <span className="text-muted-foreground">
            提示：管理员如需临时作为文控审核他人名下的单，需先在审批台执行「转委派」留痕。
          </span>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" disabled={saving} onClick={onClose}>
              取消
            </Button>
            <Button size="sm" disabled={saving} onClick={() => void handleSave()}>
              {saving && <Loader2 className="size-3.5 animate-spin" />}
              <CheckCircle2 className="size-3.5" />
              保存配置
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
