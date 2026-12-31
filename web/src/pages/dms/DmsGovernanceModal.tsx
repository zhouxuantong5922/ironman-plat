import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BellRing,
  CheckCircle2,
  ClipboardList,
  FolderOpen,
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
  DMS_AI_CATEGORIES,
  DMS_BUSINESS_LINES,
  DMS_LIB_CATEGORIES,
  DMS_PROJECT_SUBDIRS,
  DMS_PUB_CATEGORIES,
  DMS_SUB_DEPTS,
  type DmsCodingRuleItem,
  type DmsCompletenessRuleItem,
  type DmsDirectoryApprovalRouteItem,
  type DmsRootZone,
  type DmsYearFormat,
  type DmsZoneCatalogItem,
  fetchDmsCodingRules,
  fetchDmsCompletenessRules,
  fetchDmsDirectoryRoutes,
  fetchDmsGovernanceSettings,
  fetchDmsRoleMembers,
  fetchDmsZoneFolders,
  resetDmsCodingRulesApi,
  resetDmsCompletenessRulesApi,
  testDmsDingtalkNotifyApi,
  updateDmsCodingRulesApi,
  updateDmsCompletenessRulesApi,
  updateDmsDirectoryRoutesApi,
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
  readonly year_format: DmsYearFormat;
  readonly seq_digits: number;
  readonly description: string;
  readonly entries: readonly { readonly id: string; readonly name: string; readonly code: string }[];
}

function normalizeYearFormat(raw: string | undefined): DmsYearFormat {
  if (raw === "YYYYMM" || raw === "YYMM" || raw === "YYYY" || raw === "YY") {
    return raw;
  }
  return "YYYYMM";
}

function toCodingDrafts(items: readonly DmsCodingRuleItem[]): readonly CodingRuleDraft[] {
  return items.map((r) => ({
    root_zone: r.root_zone,
    label: r.label,
    prefix: r.prefix ?? "",
    include_year: Boolean(r.include_year),
    year_format: normalizeYearFormat(r.year_format),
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
  const now = new Date();
  const nowYear = String(now.getFullYear());
  const nowMonth = String(now.getMonth() + 1).padStart(2, "0");
  const yVal =
    draft.year_format === "YYYYMM"
      ? `${nowYear}${nowMonth}`
      : draft.year_format === "YYMM"
        ? `${nowYear.slice(-2)}${nowMonth}`
        : draft.year_format === "YY"
          ? nowYear.slice(-2)
          : nowYear;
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

const PRESET_NAS_DIRECTORY_SUGGESTIONS: readonly string[] = [
  "/PUB_公司制度与公共区",
  ...DMS_PUB_CATEGORIES.map((c) => `/PUB_公司制度与公共区/${c}`),
  "/DEPT_部门受控区",
  "/DEPT_部门受控区/工程技术中心",
  "/DEPT_部门受控区/研发中心",
  "/DEPT_部门受控区/采购部",
  "/DEPT_部门受控区/质量管理部",
  "/DEPT_部门受控区/生产车间",
  "/DEPT_部门受控区/营销部",
  "/DEPT_部门受控区/外贸部",
  "/DEPT_部门受控区/客服部",
  "/DEPT_部门受控区/项目部",
  "/DEPT_部门受控区/财务部",
  "/DEPT_部门受控区/行政人事部",
  "/DEPT_部门受控区/数字化部",
  "/DEPT_部门受控区/总经办",
  "/PROJ_项目交付主库",
  ...DMS_BUSINESS_LINES.map((b) => `/PROJ_项目交付主库/${b}`),
  "/LIB_研发标准件与通用库",
  ...DMS_LIB_CATEGORIES.map((c) => `/LIB_研发标准件与通用库/${c}`),
  "/SUB_摩世勒独立区",
  ...DMS_SUB_DEPTS.map((d) => `/SUB_摩世勒独立区/${d}`),
  "/AI_知识语料库",
  ...DMS_AI_CATEGORIES.map((c) => `/AI_知识语料库/${c}`),
];

const BROWSE_ZONE_OPTIONS: readonly { readonly value: DmsRootZone; readonly label: string }[] = [
  { value: "DEPT_部门受控区", label: "部门受控区" },
  { value: "PUB_公司制度与公共区", label: "公司制度与公共区" },
  { value: "PROJ_项目交付主库", label: "项目交付主库" },
  { value: "LIB_研发标准件与通用库", label: "研发标准件与通用库" },
  { value: "SUB_摩世勒独立区", label: "摩世勒独立区" },
  { value: "AI_知识语料库", label: "AI 知识语料库" },
];

interface DmsGovernanceModalProps {
  readonly open: boolean;
  readonly initialTab?: "roles" | "switches" | "dir_routes" | "completeness" | "coding";
  readonly zones?: readonly DmsZoneCatalogItem[];
  readonly onClose: () => void;
  readonly onSaved: (message: string) => void;
}

export function DmsGovernanceModal({
  open,
  initialTab = "roles",
  zones = [],
  onClose,
  onSaved,
}: DmsGovernanceModalProps) {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<
    "roles" | "switches" | "dir_routes" | "completeness" | "coding"
  >(initialTab);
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
  const [dirRoutesDraft, setDirRoutesDraft] = useState<
    readonly DmsDirectoryApprovalRouteItem[]
  >([]);
  const [dirRoutesLoaded, setDirRoutesLoaded] = useState(false);
  const [showNasPicker, setShowNasPicker] = useState(false);
  const [pickerZone, setPickerZone] = useState<DmsRootZone>("DEPT_部门受控区");
  const [pickerSubpath, setPickerSubpath] = useState("");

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

  const directoryRoutesQuery = useQuery({
    queryKey: ["dms", "directory-routes"],
    queryFn: fetchDmsDirectoryRoutes,
    enabled: open,
  });

  const nasPickerQuery = useQuery({
    queryKey: ["dms", "governance-nas-picker", pickerZone, pickerSubpath],
    queryFn: () => fetchDmsZoneFolders(pickerZone, pickerSubpath || undefined),
    enabled: open && tab === "dir_routes" && showNasPicker,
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
    if (!directoryRoutesQuery.data) return;
    setDirRoutesDraft(directoryRoutesQuery.data.items);
    setDirRoutesLoaded(true);
  }, [directoryRoutesQuery.data]);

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

  const dynamicNasDirSuggestions = useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    const pushUnique = (p: string) => {
      const clean = p.trim();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        out.push(clean);
      }
    };
    for (const z of zones) {
      const root = "/" + (z.nas_root || z.key).replace(/^\/+|\/+$/g, "");
      pushUnique(root);
      for (const c of z.categories || []) {
        const cn = String(c || "").trim();
        if (cn) pushUnique(`${root}/${cn}`);
      }
    }
    for (const p of PRESET_NAS_DIRECTORY_SUGGESTIONS) {
      pushUnique(p);
    }
    return out;
  }, [zones]);

  const dynamicBusinessLines = useMemo(() => {
    const projCats =
      zones.find((z) => z.key === "PROJ_项目交付主库")?.categories ?? [];
    const out: string[] = [];
    const seen = new Set<string>();
    for (const b of [...projCats, ...DMS_BUSINESS_LINES]) {
      const s = String(b || "").trim();
      if (s && !seen.has(s)) {
        seen.add(s);
        out.push(s);
      }
    }
    return out;
  }, [zones]);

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
      if (dirRoutesLoaded) {
        await updateDmsDirectoryRoutesApi(dirRoutesDraft);
      }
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
        `已保存文控治理配置：文控 ${controllerIds.length} 人、主管 ${managerIds.length} 人、NAS 目录审核路由 ${dirRoutesDraft.length} 条、项目完备性 ${rulesDraft.length} 项与编码规则均已生效。`,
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
            variant={tab === "dir_routes" ? "default" : "outline"}
            onClick={() => setTab("dir_routes")}
          >
            <FolderOpen className="size-3.5" />
            NAS 目录审核关系 ({dirRoutesDraft.filter((r) => r.is_active).length})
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
                            {dynamicBusinessLines.map((b) => (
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

          {tab === "dir_routes" && (() => {
            const mgrCandidates = members.filter((m) => managerIds.includes(m.id));
            const ctrlCandidates = members.filter((m) => controllerIds.includes(m.id));
            const appendRoute = (prefillPath = "") => {
              const cleanPath = prefillPath.trim();
              const defaultLabel = cleanPath
                ? cleanPath.replace(/^\/+|\/+$/g, "").split("/").slice(-1)[0] || ""
                : "";
              setDirRoutesDraft((prev) => [
                ...prev,
                {
                  id: `dirroute-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
                  nas_path_prefix: cleanPath || "/DEPT_部门受控区/",
                  label: defaultLabel,
                  manager_id: mgrCandidates[0]?.id || null,
                  manager_name: mgrCandidates[0]?.name || null,
                  controller_id: ctrlCandidates[0]?.id || null,
                  controller_name: ctrlCandidates[0]?.name || null,
                  require_manager: true,
                  lock_approvers: false,
                  is_active: true,
                  remark: null,
                },
              ]);
            };
            return (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/50 p-3 text-[11px] text-slate-700 dark:border-sky-900 dark:bg-sky-950/20 dark:text-slate-300">
                  <div className="leading-relaxed">
                    <strong>NAS 目录 ↔ 部门主管 / 文控直接审核关系：</strong>
                    按 NAS 目录前缀<strong>最长匹配</strong>自动命中。员工向对应目录移交、升版、改码或作废时，自动带出此处绑定的部门主管与归口文控；开启「强制主管审」后即使全局日常免主管审，该目录仍强制须经绑定主管审核把关。
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      type="button"
                      size="xs"
                      variant={showNasPicker ? "secondary" : "outline"}
                      onClick={() => setShowNasPicker((v) => !v)}
                    >
                      <FolderOpen className="size-3 text-sky-600" />
                      {showNasPicker ? "收起群晖目录浏览器" : "从群晖真实目录选取"}
                    </Button>
                    <Button
                      type="button"
                      size="xs"
                      onClick={() => appendRoute()}
                    >
                      <Plus className="size-3" />
                      新增目录审核规则
                    </Button>
                  </div>
                </div>

                {mgrCandidates.length === 0 && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-950 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                    <span>
                      提示：尚未在「文控专员 &amp; 部门主管」页签授权任何「部门主管 (dms_manager)」，请先勾选部门主管后再绑定目录。
                    </span>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() => setTab("roles")}
                    >
                      去授权部门主管 →
                    </Button>
                  </div>
                )}

                {/* 可选：直接浏览群晖真实受控区子目录并一键添加规则 */}
                {showNasPicker && (
                  <div className="space-y-2 rounded-xl border border-sky-200 bg-muted/15 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {BROWSE_ZONE_OPTIONS.map((z) => (
                          <Button
                            key={z.value}
                            type="button"
                            size="xs"
                            variant={pickerZone === z.value ? "default" : "outline"}
                            onClick={() => {
                              setPickerZone(z.value);
                              setPickerSubpath("");
                            }}
                          >
                            {z.label}
                          </Button>
                        ))}
                      </div>
                      <Button
                        type="button"
                        size="xs"
                        className="bg-emerald-600 text-white hover:bg-emerald-700"
                        onClick={() => {
                          const cur = nasPickerQuery.data?.current_path || `/${pickerZone}`;
                          appendRoute(cur);
                        }}
                      >
                        <Plus className="size-3" />
                        绑定当前目录：{nasPickerQuery.data?.current_path || `/${pickerZone}`}
                      </Button>
                    </div>

                    <div className="flex flex-wrap items-center gap-1 text-[11px] text-muted-foreground">
                      <span>当前位置：</span>
                      <code className="rounded bg-background px-1.5 py-0.5 font-mono text-foreground">
                        {nasPickerQuery.data?.current_path || `/${pickerZone}`}
                      </code>
                      {pickerSubpath && (
                        <Button
                          type="button"
                          size="xs"
                          variant="ghost"
                          onClick={() => {
                            const parts = pickerSubpath.split("/").filter(Boolean);
                            parts.pop();
                            setPickerSubpath(parts.join("/"));
                          }}
                        >
                          ↑ 返回上一级
                        </Button>
                      )}
                    </div>

                    {nasPickerQuery.isLoading ? (
                      <div className="flex items-center gap-1.5 py-3 text-[11px] text-muted-foreground">
                        <Loader2 className="size-3.5 animate-spin" />
                        正在读取群晖目录...
                      </div>
                    ) : (nasPickerQuery.data?.folders ?? []).length === 0 ? (
                      <div className="py-2 text-[11px] text-muted-foreground">
                        当前目录下无更深层子目录，可直接点击右上角「绑定当前目录」。
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-1.5">
                        {(nasPickerQuery.data?.folders ?? []).map((f) => (
                          <div
                            key={f.path}
                            className="inline-flex items-center gap-1 rounded-lg border bg-background px-2 py-1 text-[11px]"
                          >
                            <button
                              type="button"
                              className="inline-flex items-center gap-1 font-medium hover:text-primary"
                              onClick={() =>
                                setPickerSubpath(
                                  pickerSubpath ? `${pickerSubpath}/${f.name}` : f.name,
                                )
                              }
                              title="进入此子目录"
                            >
                              <FolderOpen className="size-3 text-amber-600" />
                              {f.name}
                            </button>
                            <button
                              type="button"
                              className="ml-1 rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-semibold text-primary hover:bg-primary/20"
                              onClick={() => appendRoute(f.path)}
                              title={`为 ${f.path} 新增一条审核关系规则`}
                            >
                              +绑定
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <datalist id="dms-nas-dir-presets">
                  {dynamicNasDirSuggestions.map((p) => (
                    <option key={p} value={p} />
                  ))}
                </datalist>

                {directoryRoutesQuery.isLoading ? (
                  <div className="flex items-center justify-center gap-2 py-8 text-muted-foreground">
                    <Loader2 className="size-4 animate-spin" />
                    加载目录审核关系...
                  </div>
                ) : dirRoutesDraft.length === 0 ? (
                  <div className="space-y-2 rounded-xl border border-dashed py-8 text-center text-muted-foreground">
                    <div>暂未配置「NAS 目录 ↔ 部门主管」审核绑定规则（当前走全局审批开关与手工选人）。</div>
                    <Button type="button" size="xs" onClick={() => appendRoute("/DEPT_部门受控区/工程技术中心")}>
                      <Plus className="size-3" />
                      添加第一条目录审核规则
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {dirRoutesDraft.map((route, idx) => {
                      const updateRoute = (patch: Partial<DmsDirectoryApprovalRouteItem>) => {
                        setDirRoutesDraft((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, ...patch } : item)),
                        );
                      };
                      return (
                        <div
                          key={route.id || `dr-${idx}`}
                          className={`space-y-2 rounded-xl border p-3 ${
                            route.is_active ? "bg-background" : "bg-muted/20 opacity-70"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                              <Badge variant="secondary" className="font-mono text-[10px]">
                                #{idx + 1}
                              </Badge>
                              <Input
                                list="dms-nas-dir-presets"
                                className="h-7 min-w-[260px] flex-1 font-mono text-xs font-semibold"
                                placeholder="如：/DEPT_部门受控区/工程技术中心"
                                value={route.nas_path_prefix}
                                onChange={(e) =>
                                  updateRoute({ nas_path_prefix: e.target.value })
                                }
                              />
                              <Input
                                className="h-7 w-40 text-xs"
                                placeholder="规则简称（选填）"
                                value={route.label}
                                onChange={(e) => updateRoute({ label: e.target.value })}
                              />
                            </div>
                            <div className="flex items-center gap-2">
                              <label className="flex items-center gap-1 text-[11px]">
                                <Switch
                                  checked={route.is_active}
                                  onCheckedChange={(v) => updateRoute({ is_active: v })}
                                />
                                启用
                              </label>
                              <Button
                                type="button"
                                size="xs"
                                variant="ghost"
                                className="text-muted-foreground hover:text-rose-600"
                                onClick={() =>
                                  setDirRoutesDraft((prev) =>
                                    prev.filter((_, i) => i !== idx),
                                  )
                                }
                                title="删除此目录审核规则"
                              >
                                <Trash2 className="size-3.5" />
                              </Button>
                            </div>
                          </div>

                          <div className="grid gap-2 sm:grid-cols-2">
                            <label className="space-y-0.5">
                              <span className="block text-[10px] font-medium text-muted-foreground">
                                绑定审核部门主管（dms_manager）
                              </span>
                              <select
                                className="h-7 w-full rounded-md border border-input bg-background px-2 text-xs"
                                value={route.manager_id || ""}
                                onChange={(e) => {
                                  const picked = mgrCandidates.find((m) => m.id === e.target.value);
                                  updateRoute({
                                    manager_id: e.target.value || null,
                                    manager_name: picked?.name || null,
                                  });
                                }}
                              >
                                <option value="">不绑定主管（按提交人手选）</option>
                                {mgrCandidates.map((m) => (
                                  <option key={m.id} value={m.id}>
                                    {m.name}
                                    {m.dept_name ? ` · ${m.dept_name}` : ""}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <label className="space-y-0.5">
                              <span className="block text-[10px] font-medium text-muted-foreground">
                                绑定默认归口文控（dms_controller，选填）
                              </span>
                              <select
                                className="h-7 w-full rounded-md border border-input bg-background px-2 text-xs"
                                value={route.controller_id || ""}
                                onChange={(e) => {
                                  const picked = ctrlCandidates.find((c) => c.id === e.target.value);
                                  updateRoute({
                                    controller_id: e.target.value || null,
                                    controller_name: picked?.name || null,
                                  });
                                }}
                              >
                                <option value="">不绑定文控（按提交人手选）</option>
                                {ctrlCandidates.map((c) => (
                                  <option key={c.id} value={c.id}>
                                    {c.name}
                                    {c.dept_name ? ` · ${c.dept_name}` : ""}
                                  </option>
                                ))}
                              </select>
                            </label>
                          </div>

                          <div className="flex flex-wrap items-center gap-4 pt-0.5 text-[11px]">
                            <label className="flex items-center gap-1.5">
                              <Switch
                                checked={route.require_manager}
                                onCheckedChange={(v) =>
                                  updateRoute({ require_manager: v })
                                }
                              />
                              <span className="font-medium text-foreground">
                                本目录强制须经部门主管审核
                              </span>
                              <span className="text-[10px] text-muted-foreground">
                                （覆盖全局免主管审开关）
                              </span>
                            </label>
                            <label className="flex items-center gap-1.5">
                              <Switch
                                checked={route.lock_approvers}
                                onCheckedChange={(v) =>
                                  updateRoute({ lock_approvers: v })
                                }
                              />
                              <span>锁定审批人防选错</span>
                            </label>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })()}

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
                          第 3 级 · 年月 / 年份段开关与格式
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
                                year_format: normalizeYearFormat(e.target.value),
                              })
                            }
                          >
                            <option value="YYYYMM">年月 YYYYMM（如 202612，推荐）</option>
                            <option value="YYMM">短年月 YYMM（如 2612，精简）</option>
                            <option value="YYYY">仅 4 位年份 YYYY（如 2026）</option>
                            <option value="YY">仅 2 位短年 YY（如 26）</option>
                          </select>
                        </div>
                        <span className="block text-[10px] text-muted-foreground">
                          默认按「年份+月份+流水号」递增，也可按需切换或关闭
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
