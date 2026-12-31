import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Ban,
  Bot,
  CheckCircle2,
  CheckSquare,
  CopyPlus,
  ExternalLink,
  FilePlus2,
  FileText,
  FileUp,
  Folder,
  Hash,
  Loader2,
  Lock,
  RefreshCw,
  Search,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
  checkoutDmsDraftApi,
  createDmsCodedCopyApi,
  DMS_AI_CATEGORIES,
  DMS_BUSINESS_LINES,
  DMS_LIB_CATEGORIES,
  DMS_PROJECT_SUBDIRS,
  DMS_PUB_CATEGORIES,
  DMS_SUB_DEPTS,
  type DmsActionType,
  type DmsCodeSegment,
  type DmsCodingRuleItem,
  type DmsDirectoryApprovalRouteItem,
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsEncryptionInspectItem,
  type DmsGovernanceSettingsItem,
  type DmsReviewerOption,
  type DmsRootZone,
  type DmsSecurityLevel,
  type DmsTransferValidateResponse,
  type DmsVersionBump,
  type DmsZoneCatalogItem,
  fetchDmsHomeFiles,
  fetchDmsZoneCategories,
  fetchDmsZoneFolders,
  generateDmsDocCodesApi,
  inspectDmsEncryptionApi,
  submitDmsTransferRequestApi,
  validateDmsTransferApi,
} from "../../api/dms";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

export interface DmsWizardProjectPreset {
  readonly business_line?: string;
  readonly project_code?: string;
  readonly project_name?: string;
  readonly project_subdir?: string;
}

interface SubmitRequestWizardDialogProps {
  readonly open: boolean;
  readonly initialAction?: DmsActionType;
  readonly initialRootZone?: DmsRootZone;
  readonly initialProjectPreset?: DmsWizardProjectPreset | null;
  readonly initialDocument?: DmsDocumentItem | null;
  readonly initialCheckout?: DmsDraftCheckoutItem | null;
  readonly activeDocuments: readonly DmsDocumentItem[];
  readonly myCheckouts: readonly DmsDraftCheckoutItem[];
  readonly controllers: readonly DmsReviewerOption[];
  readonly managers: readonly DmsReviewerOption[];
  readonly governance?: DmsGovernanceSettingsItem;
  readonly directoryRoutes?: readonly DmsDirectoryApprovalRouteItem[];
  readonly isAdmin?: boolean;
  readonly onOpenGovernance?: () => void;
  readonly onOpenCodingSettings?: () => void;
  readonly departments?: readonly string[];
  readonly zones?: readonly DmsZoneCatalogItem[];
  readonly codingRules?: readonly DmsCodingRuleItem[];
  readonly defaultDeptName?: string | null;
  readonly onClose: () => void;
  readonly onSubmitted: (message: string) => void;
}

interface SelectedHomeFileRow {
  readonly sourcePath: string;
  readonly fileName: string;
  readonly title: string;
  readonly docCode: string;
  readonly segments: readonly DmsCodeSegment[];
  readonly manuallyEdited: boolean;
  readonly showSegments: boolean;
  readonly copyBusy: boolean;
  readonly copyPath: string | null;
  readonly copyUrl: string | null;
  readonly copyError: string | null;
}

const ROOT_ZONE_OPTIONS: readonly {
  readonly value: DmsRootZone;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: "PUB_公司制度与公共区", label: "公司制度与公共区", hint: "全员可读的公司制度与公文模板" },
  { value: "DEPT_部门受控区", label: "本部门受控区", hint: "部门规章、作业指导书、台账" },
  { value: "PROJ_项目交付主库", label: "项目交付主库", hint: "项目图纸、BOM、合同、现场验收" },
  { value: "LIB_研发标准件与通用库", label: "研发标准件与通用库", hint: "通用标准图纸与图框模板" },
  { value: "SUB_摩世勒独立区", label: "摩世勒独立区", hint: "子公司独立受控文档" },
];

function extractTitleFromFileName(fileName: string): string {
  return fileName
    .replace(/\.[^.]+$/, "")
    .replace(/_V\d+\.\d+$/i, "")
    .replace(/^[A-Z0-9]+(?:-[A-Z0-9]+){1,4}_/, "");
}

function getFileExt(fileName: string): string {
  const m = fileName.match(/(\.[^.]+)$/);
  return m ? m[1].toLowerCase() : ".pdf";
}

function buildCodedPreviewName(row: SelectedHomeFileRow): string {
  const ext = getFileExt(row.fileName);
  const cleanTitle = (row.title || "受控文档").trim();
  const code = row.docCode.trim().toUpperCase();
  if (!code) return `${cleanTitle}_V1.0${ext}`;
  const stem = cleanTitle.toUpperCase().startsWith(`${code}_`)
    ? cleanTitle
    : `${code}_${cleanTitle}`;
  return `${stem}_V1.0${ext}`;
}

function SearchableReviewerPicker({
  label,
  emptyRoleHint,
  value,
  reviewers,
  preferredDept,
  badgeText,
  disabled = false,
  disabledHint,
  isAdmin = false,
  onOpenGovernance,
  onChange,
}: {
  readonly label: string;
  readonly emptyRoleHint: string;
  readonly value: string;
  readonly reviewers: readonly DmsReviewerOption[];
  readonly preferredDept?: string | null;
  readonly badgeText?: string;
  readonly disabled?: boolean;
  readonly disabledHint?: string;
  readonly isAdmin?: boolean;
  readonly onOpenGovernance?: () => void;
  readonly onChange: (nextId: string) => void;
}) {
  const [kw, setKw] = useState("");
  const selected = reviewers.find((r) => r.id === value) ?? null;

  const filtered = useMemo(() => {
    const q = kw.trim().toLowerCase();
    const qCompact = q.replace(/\s+/g, "");
    const pref = (preferredDept || "").trim();
    const matched = reviewers.filter((r) => {
      if (!q) return true;
      return (
        r.name.toLowerCase().includes(q) ||
        (r.pinyin || "").toLowerCase().includes(qCompact) ||
        (r.pinyin_initials || "").toLowerCase().includes(qCompact) ||
        (r.nas_username || "").toLowerCase().includes(qCompact) ||
        (r.dept_name || "").toLowerCase().includes(q) ||
        (r.title || "").toLowerCase().includes(q)
      );
    });
    if (!pref) return matched;
    return [...matched].sort((a, b) => {
      const aMatch = (a.dept_name || "").includes(pref) ? 0 : 1;
      const bMatch = (b.dept_name || "").includes(pref) ? 0 : 1;
      if (aMatch !== bMatch) return aMatch - bMatch;
      return a.name.localeCompare(b.name, "zh-CN");
    });
  }, [reviewers, kw, preferredDept]);

  if (disabled) {
    return (
      <div className="space-y-2 rounded-xl border border-dashed bg-muted/35 p-3 opacity-75">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="font-medium text-muted-foreground">{label}</span>
          <Badge variant="outline" className="text-[10px] text-muted-foreground">
            默认关闭（文控直审）
          </Badge>
        </div>
        <p className="text-[11px] leading-relaxed text-muted-foreground">
          {disabledHint ||
            "当前流程已精简为由归口文控专员直接审批，无需部门主管介入，提升小企业响应速度；管理员可随时按需开启。"}
        </p>
        {isAdmin && onOpenGovernance && (
          <Button
            type="button"
            size="xs"
            variant="outline"
            onClick={onOpenGovernance}
          >
            <Settings2 className="size-3" />
            管理员按需开启主管审批
          </Button>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-1.5 rounded-xl border bg-muted/10 p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-medium text-foreground">{label} *</span>
          {badgeText && (
            <Badge
              variant="outline"
              className="border-amber-400 px-1.5 py-0 text-[10px] text-amber-800 dark:text-amber-300"
            >
              {badgeText}
            </Badge>
          )}
        </div>
        {selected ? (
          <Badge variant="default" className="gap-1 font-normal text-[10px]">
            <span>
              已选：{selected.name}
              {selected.dept_name ? ` · ${selected.dept_name}` : ""}
            </span>
            <button
              type="button"
              onClick={() => onChange("")}
              className="ml-0.5 rounded-full hover:bg-white/20"
              title="清除选择"
            >
              <X className="size-3" />
            </button>
          </Badge>
        ) : (
          <span className="text-[10px] font-medium text-rose-600">必须指定具体人员</span>
        )}
      </div>

      {reviewers.length === 0 ? (
        <div className="space-y-2 rounded-lg border border-dashed border-amber-400 bg-amber-50/60 p-3 text-center text-[11px] text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
          <div>{emptyRoleHint}</div>
          {isAdmin && onOpenGovernance && (
            <Button
              type="button"
              size="xs"
              variant="outline"
              onClick={onOpenGovernance}
            >
              <Settings2 className="size-3" />
              立即前往「文控治理与人员设置」勾选角色
            </Button>
          )}
        </div>
      ) : (
        <>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-2 size-3.5 text-muted-foreground" />
            <Input
              className="h-7.5 pl-7 pr-7 text-xs"
              placeholder={`搜姓名 / 拼音 / 首字母 / 部门（共 ${reviewers.length} 位）...`}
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

          <div className="max-h-44 divide-y overflow-y-auto rounded-lg border bg-background">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-center text-[11px] text-muted-foreground">
                未找到匹配「{kw}」的人员
              </div>
            ) : (
              filtered.map((r) => {
                const isPicked = r.id === value;
                const isSameDept = Boolean(
                  preferredDept && (r.dept_name || "").includes(preferredDept),
                );
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => onChange(r.id)}
                    className={`flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left text-xs ${
                      isPicked
                        ? "bg-primary/10 font-semibold text-primary"
                        : "hover:bg-muted/30"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate font-medium">{r.name}</span>
                      {r.dept_name && (
                        <span className="truncate text-[11px] text-muted-foreground">
                          · {r.dept_name}
                        </span>
                      )}
                      {r.title && (
                        <span className="hidden truncate text-[10px] text-muted-foreground sm:inline">
                          ({r.title})
                        </span>
                      )}
                    </span>
                    <span className="flex shrink-0 items-center gap-1">
                      {isSameDept && (
                        <Badge
                          variant="outline"
                          className="border-emerald-300 px-1 py-0 text-[9px] text-emerald-700 dark:border-emerald-800 dark:text-emerald-300"
                        >
                          本部门
                        </Badge>
                      )}
                      {isPicked && <CheckCircle2 className="size-3.5 text-primary" />}
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </>
      )}
    </div>
  );
}

export function SubmitRequestWizardDialog({
  open,
  initialAction = "publish",
  initialRootZone,
  initialProjectPreset = null,
  initialDocument = null,
  initialCheckout = null,
  activeDocuments,
  myCheckouts,
  controllers,
  managers,
  governance,
  directoryRoutes = [],
  isAdmin = false,
  onOpenGovernance,
  onOpenCodingSettings,
  departments = [],
  zones = [],
  codingRules = [],
  defaultDeptName,
  onClose,
  onSubmitted,
}: SubmitRequestWizardDialogProps) {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [actionType, setActionType] = useState<DmsActionType>(initialAction);
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [selectedCheckoutId, setSelectedCheckoutId] = useState<string>("");
  const [aiSourceMode, setAiSourceMode] = useState<"formal" | "home">("formal");
  const [docSearch, setDocSearch] = useState("");

  // 群晖 home 目录浏览器 + 支持单选/多选文件逐一编码（null 表示首次打开由后端自动定位 Backup 同步目录）
  const [homeSubpath, setHomeSubpath] = useState<string | null>(null);
  const [homeSearch, setHomeSearch] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<readonly SelectedHomeFileRow[]>([]);
  const [generatingCodes, setGeneratingCodes] = useState(false);
  const [customTypeCode, setCustomTypeCode] = useState("");
  const [recalcRowIdx, setRecalcRowIdx] = useState<number | null>(null);

  // 非 home 模式（升版 / 作废 / 正式区转 AI）单文档元数据
  const [title, setTitle] = useState("");
  const [singleDocCode, setSingleDocCode] = useState("");
  const [singleSegments, setSingleSegments] = useState<readonly DmsCodeSegment[]>([]);
  const [rootZone, setRootZone] = useState<DmsRootZone>(
    initialRootZone || "PUB_公司制度与公共区",
  );
  const [deptName, setDeptName] = useState(defaultDeptName || "工程技术中心");
  const [subDeptName, setSubDeptName] = useState<string>(DMS_SUB_DEPTS[0]);
  const [pubCategory, setPubCategory] = useState<string>(DMS_PUB_CATEGORIES[0]);
  const [libCategory, setLibCategory] = useState<string>(DMS_LIB_CATEGORIES[0]);
  const [targetSubpath, setTargetSubpath] = useState("");
  const [showZoneBrowser, setShowZoneBrowser] = useState(false);
  const [businessLine, setBusinessLine] = useState<string>("储能_宁德项目");
  const [projectCode, setProjectCode] = useState("");
  const [projectName, setProjectName] = useState("");
  const [projectSubdir, setProjectSubdir] = useState<string>("正式发布图纸_PDF");
  const [aiCategory, setAiCategory] = useState<string>("脱敏标书与方案");
  const [securityLevel, setSecurityLevel] = useState<DmsSecurityLevel>("internal");
  const [versionBump, setVersionBump] = useState<DmsVersionBump>("initial");
  const [changeReason, setChangeReason] = useState("");

  const [managerId, setManagerId] = useState("");
  const [controllerId, setControllerId] = useState("");
  const [validation, setValidation] =
    useState<DmsTransferValidateResponse | null>(null);
  const [encryptionMap, setEncryptionMap] = useState<
    Readonly<Record<string, DmsEncryptionInspectItem>>
  >({});
  const [encryptionBlockOnDetect, setEncryptionBlockOnDetect] = useState(true);
  const [encryptionChecking, setEncryptionChecking] = useState(false);
  const [encryptionRecheckNonce, setEncryptionRecheckNonce] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [quickCheckoutBusyId, setQuickCheckoutBusyId] = useState<string | null>(null);
  const [quickCheckouts, setQuickCheckouts] = useState<readonly DmsDraftCheckoutItem[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // 6 大受控区二级目录 SWR 缓存（先读本地 localStorage + overview 缓存秒开，后台静默同步群晖有新增自动补充）
  const ZONE_CAT_CACHE_KEY = "ironman.dms.zoneCategories.v1";
  const [zoneCategoriesCache, setZoneCategoriesCache] = useState<
    Readonly<Record<string, readonly string[]>>
  >(() => {
    try {
      const raw = window.localStorage.getItem(ZONE_CAT_CACHE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Record<string, unknown>;
        if (parsed && typeof parsed === "object") {
          const clean: Record<string, readonly string[]> = {};
          for (const [k, v] of Object.entries(parsed)) {
            if (Array.isArray(v)) {
              clean[k] = v.map((x) => String(x || "").trim()).filter(Boolean);
            }
          }
          return clean;
        }
      }
    } catch {
      // ignore storage errors
    }
    return {};
  });
  const [syncingZoneCats, setSyncingZoneCats] = useState(false);
  const [newlyAddedZoneCats, setNewlyAddedZoneCats] = useState<readonly string[]>([]);
  const [zoneCatSyncNonce, setZoneCatSyncNonce] = useState(0);

  const isHomePickerMode =
    actionType === "publish" || (actionType === "to_ai" && aiSourceMode === "home");

  const deptOptions =
    departments.length > 0
      ? departments
      : [
          "工程技术中心",
          "研发中心",
          "采购部",
          "质量管理部",
          "生产车间",
          "营销部",
          "外贸部",
          "客服部",
          "项目部",
          "财务部",
          "行政人事部",
          "数字化部",
          "董事办",
          "总经办",
        ];

  const effZone: DmsRootZone =
    actionType === "to_ai" ? "AI_知识语料库" : rootZone;

  const mergeUniqueNames = (
    ...lists: readonly (readonly string[] | undefined)[]
  ): readonly string[] => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const list of lists) {
      for (const item of list ?? []) {
        const s = String(item || "").trim();
        if (s && !seen.has(s)) {
          seen.add(s);
          out.push(s);
        }
      }
    }
    return out;
  };

  const getZoneDynamicCategories = (
    zoneKey: DmsRootZone,
    fallbackList: readonly string[],
  ): readonly string[] => {
    const fromOverview = zones.find((z) => z.key === zoneKey)?.categories;
    const fromLocal = zoneCategoriesCache[zoneKey];
    return mergeUniqueNames(fromLocal, fromOverview, fallbackList);
  };

  const pubCategoryOptions = useMemo(
    () => getZoneDynamicCategories("PUB_公司制度与公共区", DMS_PUB_CATEGORIES),
    [zoneCategoriesCache, zones],
  );
  const libCategoryOptions = useMemo(
    () => getZoneDynamicCategories("LIB_研发标准件与通用库", DMS_LIB_CATEGORIES),
    [zoneCategoriesCache, zones],
  );
  const subDeptOptions = useMemo(
    () => getZoneDynamicCategories("SUB_摩世勒独立区", DMS_SUB_DEPTS),
    [zoneCategoriesCache, zones],
  );
  const deptZoneFolderOptions = useMemo(
    () => getZoneDynamicCategories("DEPT_部门受控区", deptOptions),
    [zoneCategoriesCache, zones, deptOptions],
  );
  const businessLineOptions = useMemo(
    () => getZoneDynamicCategories("PROJ_项目交付主库", DMS_BUSINESS_LINES),
    [zoneCategoriesCache, zones],
  );
  const aiCategoryOptions = useMemo(
    () => getZoneDynamicCategories("AI_知识语料库", DMS_AI_CATEGORIES),
    [zoneCategoriesCache, zones],
  );

  // 打开向导或切换目标受控区时：先显示本地/概览缓存，同时后台静默同步群晖真实二级目录，有新增自动补充
  useEffect(() => {
    if (!open || (actionType !== "publish" && actionType !== "to_ai")) return;
    let cancelled = false;
    setSyncingZoneCats(true);
    setNewlyAddedZoneCats([]);
    void fetchDmsZoneCategories(effZone, true)
      .then((res) => {
        if (cancelled) return;
        const fresh = res.categories ?? [];
        if (fresh.length === 0) return;
        setZoneCategoriesCache((prev) => {
          const prevList = prev[effZone] ?? [];
          const prevSet = new Set(prevList);
          const merged = mergeUniqueNames(prevList, fresh);
          const addedLocal = fresh.filter((x) => !prevSet.has(x));
          const addedDisplay =
            (res.newly_added?.length ?? 0) > 0
              ? res.newly_added
              : prevList.length > 0
                ? addedLocal
                : [];
          if (addedDisplay.length > 0) {
            setNewlyAddedZoneCats(addedDisplay);
          }
          const next = { ...prev, [effZone]: merged };
          try {
            window.localStorage.setItem(ZONE_CAT_CACHE_KEY, JSON.stringify(next));
          } catch {
            // ignore quota errors
          }
          return next;
        });
      })
      .catch(() => {
        // 同步失败保持缓存展示，不打断操作
      })
      .finally(() => {
        if (!cancelled) setSyncingZoneCats(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, actionType, effZone, zoneCatSyncNonce]);

  const currentRule = useMemo(
    () => codingRules.find((r) => r.root_zone === effZone) ?? null,
    [codingRules, effZone],
  );

  const effZoneBaseSubpath =
    rootZone === "PUB_公司制度与公共区"
      ? pubCategory
      : rootZone === "DEPT_部门受控区"
        ? deptName
        : rootZone === "LIB_研发标准件与通用库"
          ? libCategory
          : rootZone === "SUB_摩世勒独立区"
            ? subDeptName
            : "";

  const zoneBrowseSubpath = [effZoneBaseSubpath, targetSubpath.trim()]
    .filter(Boolean)
    .join("/");

  const homeQuery = useQuery({
    queryKey: ["dms", "home-files", homeSubpath ?? "__default__"],
    queryFn: () => fetchDmsHomeFiles(homeSubpath),
    enabled: open && isHomePickerMode,
  });

  const zoneFoldersQuery = useQuery({
    queryKey: ["dms", "zone-folders", rootZone, zoneBrowseSubpath],
    queryFn: () => fetchDmsZoneFolders(rootZone, zoneBrowseSubpath || undefined),
    enabled:
      open &&
      actionType === "publish" &&
      showZoneBrowser &&
      rootZone !== "PROJ_项目交付主库",
  });

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setActionType(initialAction);
    setHomeSubpath(null);
    setHomeSearch("");
    setTargetSubpath("");
    setShowZoneBrowser(false);
    setSelectedFiles([]);
    setChangeReason("");
    setSingleDocCode("");
    setSingleSegments([]);

    if (initialCheckout) {
      setActionType("upgrade");
      setSelectedCheckoutId(initialCheckout.id);
      setSelectedDocId(initialCheckout.document_id);
      setTitle(initialCheckout.document_title);
      setSingleDocCode(initialCheckout.doc_code || "");
      setVersionBump(initialCheckout.version_bump === "major" ? "major" : "minor");
      const docMatch = activeDocuments.find((d) => d.id === initialCheckout.document_id);
      if (docMatch) {
        setRootZone(docMatch.root_zone as DmsRootZone);
        setDeptName(docMatch.dept_name || defaultDeptName || "工程技术中心");
        setBusinessLine(docMatch.business_line || "储能_宁德项目");
        setProjectCode(docMatch.project_code || "");
        setProjectName(docMatch.project_name || "");
        setProjectSubdir(docMatch.project_subdir || "正式发布图纸_PDF");
      }
      setStep(2);
    } else if (initialDocument) {
      setSelectedCheckoutId("");
      setSelectedDocId(initialDocument.id);
      setTitle(initialDocument.title);
      setSingleDocCode(initialAction === "to_ai" ? "" : initialDocument.doc_code);
      setRootZone(
        initialAction === "to_ai"
          ? "AI_知识语料库"
          : (initialDocument.root_zone as DmsRootZone),
      );
      setDeptName(initialDocument.dept_name || defaultDeptName || "工程技术中心");
      setBusinessLine(initialDocument.business_line || "储能_宁德项目");
      setProjectCode(initialDocument.project_code || "");
      setProjectName(initialDocument.project_name || "");
      setProjectSubdir(initialDocument.project_subdir || "正式发布图纸_PDF");
      setVersionBump(initialAction === "obsolete" ? "obsolete" : "ai_copy");
      setAiSourceMode("formal");
      setStep(2);
    } else {
      setSelectedDocId("");
      setSelectedCheckoutId("");
      setTitle("");
      setRootZone(
        initialAction === "to_ai"
          ? "AI_知识语料库"
          : initialProjectPreset?.project_code
            ? "PROJ_项目交付主库"
            : initialRootZone || "PUB_公司制度与公共区",
      );
      setDeptName(defaultDeptName || "工程技术中心");
      setSubDeptName(DMS_SUB_DEPTS[0]);
      setPubCategory(DMS_PUB_CATEGORIES[0]);
      setLibCategory(DMS_LIB_CATEGORIES[0]);
      setBusinessLine(initialProjectPreset?.business_line || "储能_宁德项目");
      setProjectCode(initialProjectPreset?.project_code || "");
      setProjectName(initialProjectPreset?.project_name || "");
      setProjectSubdir(initialProjectPreset?.project_subdir || "正式发布图纸_PDF");
      setAiCategory("脱敏标书与方案");
      setSecurityLevel("internal");
      setVersionBump(
        initialAction === "publish"
          ? "initial"
          : initialAction === "obsolete"
            ? "obsolete"
            : initialAction === "to_ai"
              ? "ai_copy"
              : "minor",
      );
      setStep(initialProjectPreset?.project_code ? 2 : 1);
    }
  }, [
    open,
    initialAction,
    initialRootZone,
    initialProjectPreset,
    initialDocument,
    initialCheckout,
    activeDocuments,
    defaultDeptName,
  ]);

  const mergedCheckouts = useMemo(() => {
    const map = new Map<string, DmsDraftCheckoutItem>();
    for (const c of quickCheckouts) map.set(c.id, c);
    for (const c of myCheckouts) map.set(c.id, c);
    return Array.from(map.values());
  }, [myCheckouts, quickCheckouts]);

  const selectedCheckout =
    mergedCheckouts.find((c) => c.id === selectedCheckoutId) ?? initialCheckout ?? null;
  const selectedDoc =
    activeDocuments.find(
      (d) => d.id === (selectedDocId || selectedCheckout?.document_id || ""),
    ) ??
    initialDocument ??
    null;

  const firstFile = selectedFiles[0] ?? null;

  // 实时校验（对首份选中文件或当前受控文档进行目标目录与源图红线实时校验）
  useEffect(() => {
    if (!open) return;
    const sampleTitle = isHomePickerMode
      ? firstFile?.title || ""
      : title || selectedDoc?.title || "";
    if (!sampleTitle.trim()) {
      setValidation(null);
      return;
    }
    const sampleZone = (
      actionType === "to_ai"
        ? "AI_知识语料库"
        : selectedDoc && actionType !== "publish"
          ? selectedDoc.root_zone
          : rootZone
    ) as DmsRootZone;
    const effDept =
      sampleZone === "SUB_摩世勒独立区" ? subDeptName : deptName;
    const effCategory =
      sampleZone === "PUB_公司制度与公共区"
        ? pubCategory
        : sampleZone === "LIB_研发标准件与通用库"
          ? libCategory
          : undefined;
    const sampleDocCode = isHomePickerMode
      ? firstFile?.docCode || undefined
      : singleDocCode || undefined;

    const timer = window.setTimeout(() => {
      void validateDmsTransferApi({
        action_type: actionType,
        title: sampleTitle.trim(),
        doc_code: sampleDocCode,
        root_zone: sampleZone,
        dept_name: effDept,
        business_line: businessLine,
        project_code: projectCode || selectedDoc?.project_code || undefined,
        project_name: projectName || selectedDoc?.project_name || undefined,
        project_subdir:
          sampleZone === "PROJ_项目交付主库"
            ? projectSubdir || selectedDoc?.project_subdir || undefined
            : effCategory || selectedDoc?.project_subdir || undefined,
        category: effCategory,
        target_subpath:
          actionType === "publish" && sampleZone !== "PROJ_项目交付主库"
            ? targetSubpath.trim() || undefined
            : undefined,
        ai_category: aiCategory,
        current_version: selectedDoc?.current_version || selectedCheckout?.base_version,
        version_bump: versionBump,
        source_nas_path: isHomePickerMode
          ? firstFile?.sourcePath
          : selectedCheckout?.draft_nas_path || selectedDoc?.nas_path,
        original_file_name: isHomePickerMode
          ? firstFile?.fileName
          : selectedCheckout?.draft_file_name || selectedDoc?.file_name,
      })
        .then(setValidation)
        .catch(() => setValidation(null));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [
    open,
    actionType,
    isHomePickerMode,
    firstFile,
    title,
    singleDocCode,
    rootZone,
    deptName,
    subDeptName,
    pubCategory,
    libCategory,
    targetSubpath,
    businessLine,
    projectCode,
    projectName,
    projectSubdir,
    aiCategory,
    versionBump,
    selectedDoc,
    selectedCheckout,
  ]);

  // 检验多选编码是否有重复或为空（必须放在早退 return null 之前，严格遵守 React Hooks 调用顺序）
  const duplicateCodes = useMemo(() => {
    const seen = new Set<string>();
    const dups = new Set<string>();
    for (const f of selectedFiles) {
      const c = f.docCode.trim().toUpperCase();
      if (!c) continue;
      if (seen.has(c)) dups.add(c);
      seen.add(c);
    }
    return Array.from(dups);
  }, [selectedFiles]);

  // 当「目标受控区 / 目标分类 / 部门 / 项目号 / 自定义编码类型」切换时，自动按目标文件夹重算所有未手工改过的编码
  const selectedFileCount = selectedFiles.length;
  useEffect(() => {
    if (!open || !isHomePickerMode || selectedFileCount === 0) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void generateDmsDocCodesApi({
        root_zone: effZone,
        dept_name: effZone === "SUB_摩世勒独立区" ? subDeptName : deptName,
        project_code: projectCode || undefined,
        project_subdir:
          effZone === "PROJ_项目交付主库"
            ? projectSubdir
            : effZone === "PUB_公司制度与公共区"
              ? pubCategory
              : effZone === "LIB_研发标准件与通用库"
                ? libCategory
                : undefined,
        category:
          effZone === "PUB_公司制度与公共区"
            ? pubCategory
            : effZone === "LIB_研发标准件与通用库"
              ? libCategory
              : undefined,
        ai_category: effZone === "AI_知识语料库" ? aiCategory : undefined,
        custom_type_code: customTypeCode.trim() || undefined,
        count: selectedFileCount,
      })
        .then((gen) => {
          if (cancelled) return;
          setSelectedFiles((prev) =>
            prev.map((row, idx) => {
              if (row.manuallyEdited) return row;
              const item = gen.items[idx];
              if (!item) return row;
              return {
                ...row,
                docCode: item.doc_code,
                segments: item.segments,
              };
            }),
          );
        })
        .catch(() => {
          // 静默忽略网络抖动，用户仍可手填或点按钮重试
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [
    open,
    isHomePickerMode,
    selectedFileCount,
    effZone,
    deptName,
    subDeptName,
    pubCategory,
    libCategory,
    projectCode,
    projectSubdir,
    aiCategory,
    customTypeCode,
  ]);

  const selectedPathsKey = useMemo(
    () => selectedFiles.map((f) => f.sourcePath).join("|"),
    [selectedFiles],
  );

  // 提交移交前 512B 绿盾透明加密文件头自动快检（仅读前 512 字节，零流量）
  useEffect(() => {
    if (!open || !isHomePickerMode) {
      setEncryptionMap({});
      setEncryptionChecking(false);
      return;
    }
    const paths = selectedPathsKey ? selectedPathsKey.split("|").filter(Boolean) : [];
    if (paths.length === 0) {
      setEncryptionMap({});
      setEncryptionChecking(false);
      return;
    }
    let cancelled = false;
    setEncryptionChecking(true);
    void inspectDmsEncryptionApi(paths)
      .then((res) => {
        if (cancelled) return;
        const next: Record<string, DmsEncryptionInspectItem> = {};
        for (const it of res.items) {
          next[it.path] = it;
        }
        setEncryptionMap(next);
        setEncryptionBlockOnDetect(res.block_on_detect);
      })
      .catch(() => {
        if (!cancelled) setEncryptionMap({});
      })
      .finally(() => {
        if (!cancelled) setEncryptionChecking(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, isHomePickerMode, selectedPathsKey, encryptionRecheckNonce]);

  const blockedEncryptedFiles = useMemo(() => {
    if (!isHomePickerMode || !encryptionBlockOnDetect) return [];
    return selectedFiles
      .map((f) => encryptionMap[f.sourcePath])
      .filter((it): it is DmsEncryptionInspectItem => Boolean(it?.encrypted));
  }, [isHomePickerMode, encryptionBlockOnDetect, selectedFiles, encryptionMap]);

  const routeMatchPath = useMemo(() => {
    if (actionType === "obsolete" && selectedDoc?.nas_path) {
      return selectedDoc.nas_path;
    }
    if (validation?.target_nas_path) {
      return validation.target_nas_path;
    }
    const parts: string[] = [effZone];
    if (effZone === "PROJ_项目交付主库") {
      if (businessLine) parts.push(businessLine);
      if (projectCode) parts.push(projectCode);
      if (projectSubdir) parts.push(projectSubdir);
    } else if (effZone === "AI_知识语料库") {
      if (aiCategory) parts.push(aiCategory);
    } else if (zoneBrowseSubpath) {
      parts.push(zoneBrowseSubpath);
    }
    return "/" + parts.map((p) => p.replace(/^\/+|\/+$/g, "")).filter(Boolean).join("/");
  }, [
    actionType,
    selectedDoc?.nas_path,
    validation?.target_nas_path,
    effZone,
    businessLine,
    projectCode,
    projectSubdir,
    aiCategory,
    zoneBrowseSubpath,
  ]);

  const matchedDirectoryRoute = useMemo(() => {
    const normTarget = "/" + routeMatchPath.replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
    if (normTarget === "/") return null;
    let best: DmsDirectoryApprovalRouteItem | null = null;
    let bestLen = -1;
    for (const r of directoryRoutes) {
      if (!r.is_active) continue;
      const prefix =
        "/" + (r.nas_path_prefix || "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
      if (prefix === "/") continue;
      if (
        (normTarget === prefix || normTarget.startsWith(prefix + "/")) &&
        prefix.length > bestLen
      ) {
        best = r;
        bestLen = prefix.length;
      }
    }
    return best;
  }, [directoryRoutes, routeMatchPath]);

  // 命中「NAS 目录审核关系」时，自动带出该目录绑定的部门主管与归口文控（严格置于早退 return null 之前）
  useEffect(() => {
    if (!open || !matchedDirectoryRoute) return;
    if (matchedDirectoryRoute.manager_id) {
      setManagerId(matchedDirectoryRoute.manager_id);
    }
    if (matchedDirectoryRoute.controller_id) {
      setControllerId(matchedDirectoryRoute.controller_id);
    }
  }, [
    open,
    matchedDirectoryRoute?.id,
    matchedDirectoryRoute?.manager_id,
    matchedDirectoryRoute?.controller_id,
  ]);

  if (!open) return null;

  const filteredActiveDocs = activeDocuments.filter((d) => {
    const kw = docSearch.trim().toLowerCase();
    if (!kw) return true;
    return (
      d.title.toLowerCase().includes(kw) ||
      d.doc_code.toLowerCase().includes(kw) ||
      (d.project_code || "").toLowerCase().includes(kw)
    );
  });

  const buildCodeGenParams = (count: number, excludeCodes: readonly string[] = []) => ({
    root_zone: effZone,
    dept_name: effZone === "SUB_摩世勒独立区" ? subDeptName : deptName,
    project_code: projectCode || undefined,
    project_subdir:
      effZone === "PROJ_项目交付主库"
        ? projectSubdir
        : effZone === "PUB_公司制度与公共区"
          ? pubCategory
          : effZone === "LIB_研发标准件与通用库"
            ? libCategory
            : undefined,
    category:
      effZone === "PUB_公司制度与公共区"
        ? pubCategory
        : effZone === "LIB_研发标准件与通用库"
          ? libCategory
          : undefined,
    ai_category: effZone === "AI_知识语料库" ? aiCategory : undefined,
    custom_type_code: customTypeCode.trim() || undefined,
    count,
    exclude_codes: excludeCodes,
  });

  const recalcRowSeqBySegments = async (rowIdx: number) => {
    const row = selectedFiles[rowIdx];
    if (!row) return;
    const prefixParts = row.segments
      .filter((s) => s.key !== "seq")
      .map((s) => s.value.trim().toUpperCase())
      .filter(Boolean);
    const customPrefix = prefixParts.join("-");
    if (!customPrefix) return;
    setRecalcRowIdx(rowIdx);
    try {
      const otherCodes = selectedFiles
        .filter((_, i) => i !== rowIdx)
        .map((f) => f.docCode)
        .filter(Boolean);
      const gen = await generateDmsDocCodesApi({
        ...buildCodeGenParams(1, otherCodes),
        custom_prefix: customPrefix,
      });
      const item = gen.items[0];
      if (item) {
        setSelectedFiles((prev) =>
          prev.map((r, i) => {
            if (i !== rowIdx) return r;
            const seqSeg = item.segments.find((s) => s.key === "seq");
            const nextSegs = r.segments.map((s) =>
              s.key === "seq" && seqSeg ? { ...s, value: seqSeg.value } : s,
            );
            return {
              ...r,
              docCode: item.doc_code,
              segments: nextSegs,
              manuallyEdited: true,
            };
          }),
        );
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "按逐级前缀重算流水号失败");
    } finally {
      setRecalcRowIdx(null);
    }
  };

  const toggleHomeFile = async (filePath: string, fileName: string) => {
    const exists = selectedFiles.some((f) => f.sourcePath === filePath);
    if (exists) {
      setSelectedFiles((prev) => prev.filter((f) => f.sourcePath !== filePath));
      return;
    }
    const existingCodes = selectedFiles.map((f) => f.docCode).filter(Boolean);
    let autoCode = "";
    let autoSegs: readonly DmsCodeSegment[] = [];
    try {
      const gen = await generateDmsDocCodesApi(buildCodeGenParams(1, existingCodes));
      if (gen.items[0]) {
        autoCode = gen.items[0].doc_code;
        autoSegs = gen.items[0].segments;
      }
    } catch {
      // allow manual entry
    }
    const newRow: SelectedHomeFileRow = {
      sourcePath: filePath,
      fileName,
      title: extractTitleFromFileName(fileName),
      docCode: autoCode,
      segments: autoSegs,
      manuallyEdited: false,
      showSegments: true,
      copyBusy: false,
      copyPath: null,
      copyUrl: null,
      copyError: null,
    };
    setSelectedFiles((prev) => [...prev, newRow]);
  };

  const selectAllInCurrentHomeFolder = async () => {
    const filesInFolder = (homeQuery.data?.items ?? []).filter((it) => !it.isdir);
    if (filesInFolder.length === 0) return;
    const toAdd = filesInFolder.filter(
      (it) => !selectedFiles.some((f) => f.sourcePath === it.path),
    );
    if (toAdd.length === 0) {
      // 若本目录文件已全选，则取消选中本目录文件
      const inFolderPaths = new Set(filesInFolder.map((it) => it.path));
      setSelectedFiles((prev) => prev.filter((f) => !inFolderPaths.has(f.sourcePath)));
      return;
    }
    const existingCodes = selectedFiles.map((f) => f.docCode).filter(Boolean);
    let genItems: readonly { readonly doc_code: string; readonly segments: readonly DmsCodeSegment[] }[] = [];
    try {
      const gen = await generateDmsDocCodesApi(
        buildCodeGenParams(toAdd.length, existingCodes),
      );
      genItems = gen.items;
    } catch {
      // allow manual entry
    }
    const appended: SelectedHomeFileRow[] = toAdd.map((it, idx) => ({
      sourcePath: it.path,
      fileName: it.name,
      title: extractTitleFromFileName(it.name),
      docCode: genItems[idx]?.doc_code || "",
      segments: genItems[idx]?.segments || [],
      manuallyEdited: false,
      showSegments: true,
      copyBusy: false,
      copyPath: null,
      copyUrl: null,
      copyError: null,
    }));
    setSelectedFiles((prev) => [...prev, ...appended]);
  };

  const regenerateAllCodes = async () => {
    setGeneratingCodes(true);
    setErrorMsg(null);
    try {
      if (isHomePickerMode) {
        if (selectedFiles.length === 0) return;
        const gen = await generateDmsDocCodesApi(
          buildCodeGenParams(selectedFiles.length),
        );
        setSelectedFiles((prev) =>
          prev.map((row, idx) => {
            const item = gen.items[idx];
            if (!item) return row;
            return {
              ...row,
              docCode: item.doc_code,
              segments: item.segments,
              manuallyEdited: false,
              copyPath: null,
              copyUrl: null,
              copyError: null,
            };
          }),
        );
      } else {
        const gen = await generateDmsDocCodesApi(buildCodeGenParams(1));
        if (gen.items[0]) {
          setSingleDocCode(gen.items[0].doc_code);
          setSingleSegments(gen.items[0].segments);
        }
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "自动生成编码失败");
    } finally {
      setGeneratingCodes(false);
    }
  };

  const updateRowField = (
    idx: number,
    patch: Partial<SelectedHomeFileRow>,
  ) => {
    setSelectedFiles((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, ...patch } : row)),
    );
  };

  const updateRowSegment = (rowIdx: number, segIdx: number, val: string) => {
    setSelectedFiles((prev) =>
      prev.map((row, i) => {
        if (i !== rowIdx) return row;
        const nextSegs = row.segments.map((s, si) =>
          si === segIdx
            ? { ...s, value: val.toUpperCase().replace(/[^A-Z0-9-]/g, "") }
            : s,
        );
        return {
          ...row,
          segments: nextSegs,
          docCode: nextSegs.map((s) => s.value).filter(Boolean).join("-"),
          manuallyEdited: true,
        };
      }),
    );
  };

  const handleCreateCodedCopyInHome = async (rowIdx: number) => {
    const row = selectedFiles[rowIdx];
    if (!row || !row.docCode.trim() || !row.title.trim()) return;
    updateRowField(rowIdx, { copyBusy: true, copyError: null });
    try {
      const res = await createDmsCodedCopyApi({
        source_nas_path: row.sourcePath,
        doc_code: row.docCode.trim(),
        title: row.title.trim(),
        version: "V1.0",
      });
      updateRowField(rowIdx, {
        copyBusy: false,
        copyPath: res.copy_nas_path,
        copyUrl: res.synology_open_url,
        copyError: null,
      });
    } catch (err) {
      updateRowField(rowIdx, {
        copyBusy: false,
        copyError: err instanceof Error ? err.message : "另存编码副本失败",
      });
    }
  };

  const enterHomeFolder = (folderPath: string) => {
    const root = homeQuery.data?.home_root || "";
    const rel = folderPath.startsWith(root)
      ? folderPath.slice(root.length).replace(/^\/+/, "")
      : "";
    setHomeSearch("");
    setHomeSubpath(rel);
  };

  const goParentHomeFolder = () => {
    const parent = homeQuery.data?.parent_path;
    const root = homeQuery.data?.home_root || "";
    setHomeSearch("");
    if (!parent) {
      setHomeSubpath("");
      return;
    }
    const rel = parent.startsWith(root)
      ? parent.slice(root.length).replace(/^\/+/, "")
      : "";
    setHomeSubpath(rel);
  };

  const homeItemsRaw = homeQuery.data?.items ?? [];
  const homeDirCount = homeItemsRaw.filter((i) => i.isdir).length;
  const homeFileCount = homeItemsRaw.filter((i) => !i.isdir).length;
  const homeItemsFiltered = homeItemsRaw.filter((it) => {
    const q = homeSearch.trim().toLowerCase();
    if (!q) return true;
    return it.name.toLowerCase().includes(q);
  });
  const homeCurrentRel = (() => {
    const cur = homeQuery.data?.current_path || "";
    const root = homeQuery.data?.home_root || "";
    if (!cur || !root || !cur.startsWith(root)) return "";
    return cur.slice(root.length).replace(/^\/+/, "");
  })();
  const homeBreadcrumbs = homeCurrentRel ? homeCurrentRel.split("/").filter(Boolean) : [];

  const canGoStep2 =
    actionType === "publish" ||
    (actionType === "upgrade" && Boolean(selectedCheckout)) ||
    (actionType === "obsolete" && Boolean(selectedDoc)) ||
    (actionType === "to_ai" && (aiSourceMode === "home" || Boolean(selectedDoc)));

  const homeRowsValid =
    selectedFiles.length > 0 &&
    selectedFiles.every((f) => Boolean(f.title.trim()) && Boolean(f.docCode.trim())) &&
    duplicateCodes.length === 0 &&
    blockedEncryptedFiles.length === 0 &&
    !encryptionChecking;

  const canGoStep3 =
    !validation?.blocked_reason &&
    !validation?.encryption_blocked &&
    (validation ? validation.folder_valid : true) &&
    Boolean(changeReason.trim()) &&
    (isHomePickerMode
      ? homeRowsValid
      : Boolean((title || selectedDoc?.title || "").trim()) &&
        (actionType === "obsolete" ||
          (actionType === "to_ai" && aiSourceMode === "formal" && Boolean(selectedDoc)) ||
          Boolean(selectedCheckout?.draft_nas_path)));

  const needsManager =
    actionType === "obsolete" ||
    Boolean(matchedDirectoryRoute?.require_manager) ||
    (actionType === "publish" && Boolean(governance?.require_manager_for_publish)) ||
    (actionType === "upgrade" && Boolean(governance?.require_manager_for_upgrade)) ||
    (actionType === "to_ai" && Boolean(governance?.require_manager_for_to_ai));

  const controllerLockedByRoute = Boolean(
    matchedDirectoryRoute?.lock_approvers && matchedDirectoryRoute?.controller_id,
  );
  const managerLockedByRoute = Boolean(
    matchedDirectoryRoute?.lock_approvers && matchedDirectoryRoute?.manager_id,
  );

  const canSubmitStep3 =
    canGoStep3 &&
    Boolean(controllerId) &&
    (!needsManager || Boolean(managerId));

  const handleSubmit = async () => {
    if (!canSubmitStep3 || submitting) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const targetZone = (
        actionType === "to_ai"
          ? "AI_知识语料库"
          : selectedDoc && actionType !== "publish"
            ? selectedDoc.root_zone
            : rootZone
      ) as DmsRootZone;
      const effDept =
        targetZone === "SUB_摩世勒独立区"
          ? subDeptName
          : deptName.trim() || undefined;
      const effCategory =
        targetZone === "PUB_公司制度与公共区"
          ? pubCategory
          : targetZone === "LIB_研发标准件与通用库"
            ? libCategory
            : undefined;

      if (isHomePickerMode) {
        const reqNos: string[] = [];
        const totalFiles = selectedFiles.length;
        for (let idx = 0; idx < totalFiles; idx += 1) {
          const row = selectedFiles[idx];
          const isLastInBatch = idx === totalFiles - 1;
          const created = await submitDmsTransferRequestApi({
            action_type: actionType,
            title: row.title.trim(),
            doc_code: row.docCode.trim(),
            root_zone: targetZone,
            dept_name: effDept,
            business_line:
              targetZone === "PROJ_项目交付主库" ? businessLine || undefined : undefined,
            project_code:
              targetZone === "PROJ_项目交付主库"
                ? projectCode.trim() || undefined
                : undefined,
            project_name:
              targetZone === "PROJ_项目交付主库"
                ? projectName.trim() || undefined
                : undefined,
            project_subdir:
              targetZone === "PROJ_项目交付主库"
                ? projectSubdir || undefined
                : effCategory,
            category: effCategory,
            target_subpath:
              actionType === "publish" && targetZone !== "PROJ_项目交付主库"
                ? targetSubpath.trim() || undefined
                : undefined,
            ai_category: actionType === "to_ai" ? aiCategory : undefined,
            security_level: securityLevel,
            version_bump: versionBump,
            change_reason: changeReason.trim(),
            source_nas_path: row.sourcePath,
            // 始终在 NAS 内部按新编码另拷规范副本进入 INBOX，绝不覆盖用户 home 原文件
            auto_rename_to_standard: true,
            manager_id: managerId || undefined,
            controller_id: controllerId || undefined,
            // 批量提交合并为 1 条钉钉个人工作通知，节省付费 API 额度且防刷屏
            suppress_notify: totalFiles > 1 && !isLastInBatch,
            batch_total: totalFiles > 1 && isLastInBatch ? totalFiles : undefined,
          });
          reqNos.push(`${created.req_no} (${created.doc_code || row.docCode})`);
        }
        onSubmitted(
          `已提交 ${reqNos.length} 份 NAS 移交审核单：${reqNos.join("、")}（均已按新编码另存副本进入待审箱，您的 home 原文件 100% 保留未被覆盖，已合并推送 1 条钉钉个人工作通知）！`,
        );
        onClose();
        return;
      }

      const created = await submitDmsTransferRequestApi({
        action_type: actionType,
        title: (title || selectedDoc?.title || "").trim(),
        doc_code:
          actionType === "to_ai"
            ? singleDocCode.trim() || undefined
            : selectedDoc?.doc_code || undefined,
        root_zone: targetZone,
        dept_name: effDept,
        business_line:
          targetZone === "PROJ_项目交付主库" ? businessLine || undefined : undefined,
        project_code:
          targetZone === "PROJ_项目交付主库"
            ? (projectCode || selectedDoc?.project_code || "").trim() || undefined
            : undefined,
        project_name:
          targetZone === "PROJ_项目交付主库"
            ? (projectName || selectedDoc?.project_name || "").trim() || undefined
            : undefined,
        project_subdir:
          targetZone === "PROJ_项目交付主库"
            ? projectSubdir || selectedDoc?.project_subdir || undefined
            : effCategory || selectedDoc?.project_subdir || undefined,
        category: effCategory,
        ai_category: actionType === "to_ai" ? aiCategory : undefined,
        security_level: securityLevel,
        version_bump: versionBump,
        change_reason: changeReason.trim(),
        document_id: selectedDoc?.id,
        checkout_id: actionType === "upgrade" ? selectedCheckout?.id : undefined,
        source_nas_path:
          actionType === "upgrade"
            ? selectedCheckout?.draft_nas_path
            : selectedDoc?.nas_path,
        auto_rename_to_standard: true,
        manager_id: managerId || undefined,
        controller_id: controllerId || undefined,
      });
      onSubmitted(
        `已提交 NAS 移交审核单 ${created.req_no}（编码 ${created.doc_code || "已自动分配"}，原文件完整保留），已推送钉钉个人工作通知给审批人！`,
      );
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "提交移交审核单失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-3 sm:p-4">
      <div className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border bg-background shadow-2xl">
        {/* Header */}
        <div className="border-b px-5 py-3.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="size-4 text-primary" />
              <h3 className="text-base font-semibold">
                纯 NAS 内部移交向导（自动标准编码 · 逐一微调 · 另存副本绝不覆盖原文件）
              </h3>
            </div>
            <Button size="icon" variant="ghost" onClick={onClose}>
              <X className="size-4" />
            </Button>
          </div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
            {[
              { n: 1 as const, label: "① 选移交类型" },
              { n: 2 as const, label: "② 选来源目录/文件 → 定目标目录 → 编排编码" },
              { n: 3 as const, label: "③ 选审批人触发 NAS 另存移交" },
            ].map((it) => (
              <button
                key={it.n}
                type="button"
                onClick={() => {
                  if (
                    it.n === 1 ||
                    (it.n === 2 && canGoStep2) ||
                    (it.n === 3 && canGoStep2 && canGoStep3)
                  ) {
                    setStep(it.n);
                  }
                }}
                className={`rounded-lg border px-3 py-1.5 text-left font-medium transition ${
                  step === it.n
                    ? "border-primary bg-primary/10 text-primary"
                    : step > it.n
                      ? "border-emerald-300 bg-emerald-50/70 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300"
                      : "bg-muted/30 text-muted-foreground"
                }`}
              >
                {it.label}
              </button>
            ))}
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4 text-xs">
          {errorMsg && (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle>校验或移交拦截</AlertTitle>
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          )}

          {/* Step 1: 4 大移交动作卡片 */}
          {step === 1 && (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  {
                    key: "publish" as const,
                    icon: FilePlus2,
                    title: "首次发布移交",
                    desc: "从自己 home 单选/多选文件，自动编排编码并另存副本送审（原文件绝不覆盖）",
                    tone: "text-blue-600",
                  },
                  {
                    key: "upgrade" as const,
                    icon: FileUp,
                    title: "升版修订移交",
                    desc: "提交已从正式区检出到 home 修改完成的新版草稿（沿用原文档编码）",
                    tone: "text-emerald-600",
                  },
                  {
                    key: "to_ai" as const,
                    icon: Bot,
                    title: "移交 AI 语料库",
                    desc: "将脱敏文档编排 AI 编码后拷贝入 AI_知识语料库 供 WeKnora 检索",
                    tone: "text-violet-600",
                  },
                  {
                    key: "obsolete" as const,
                    icon: Ban,
                    title: "申请历史作废",
                    desc: "审批后由 NAS 直接移入冷库并加 _已作废 后缀（只移不删）",
                    tone: "text-rose-600",
                  },
                ].map((card) => {
                  const Icon = card.icon;
                  const active = actionType === card.key;
                  return (
                    <button
                      key={card.key}
                      type="button"
                      onClick={() => {
                        setActionType(card.key);
                        setVersionBump(
                          card.key === "publish"
                            ? "initial"
                            : card.key === "obsolete"
                              ? "obsolete"
                              : card.key === "to_ai"
                                ? "ai_copy"
                                : "minor",
                        );
                        if (card.key === "to_ai") setRootZone("AI_知识语料库");
                      }}
                      className={`flex flex-col items-start gap-1.5 rounded-xl border p-3.5 text-left transition ${
                        active
                          ? "border-primary bg-primary/5 ring-2 ring-primary/20"
                          : "hover:bg-muted/30"
                      }`}
                    >
                      <Icon className={`size-5 ${card.tone}`} />
                      <div className="text-sm font-semibold">{card.title}</div>
                      <p className="text-[11px] leading-relaxed text-muted-foreground">
                        {card.desc}
                      </p>
                    </button>
                  );
                })}
              </div>

              {/* 升版：必须选择已从正式区检出到 home 的修订草稿 */}
              {actionType === "upgrade" && (
                <div className="space-y-2 rounded-xl border bg-muted/20 p-3.5">
                  <div className="font-semibold">
                    选择您已从正式区检出并修改完成的草稿（强制使用检出版本，确保正式区不断供）*
                  </div>
                  {mergedCheckouts.length === 0 ? (
                    <div className="space-y-2.5">
                      <Alert>
                        <AlertTriangle className="size-4 text-amber-600" />
                        <AlertTitle>您当前暂无检出的修订草稿 — 可直接在下方选一份正式文档一键检出</AlertTitle>
                        <AlertDescription className="text-xs">
                          点「检出小修订(V+0.1)」或「检出大改版(V+1.0)」后，NAS 会拷贝一份新版本草稿到您的 home/待修订草稿/（正式区原版保留不断供），改完后继续点下一步传递送审。
                        </AlertDescription>
                      </Alert>
                      <Input
                        className="h-8 text-xs"
                        placeholder="搜索要修改的正式文档名称 / 编码 / 项目号..."
                        value={docSearch}
                        onChange={(e) => setDocSearch(e.target.value)}
                      />
                      <div className="max-h-44 divide-y overflow-y-auto rounded-lg border bg-background">
                        {filteredActiveDocs.slice(0, 15).map((d) => (
                          <div
                            key={d.id}
                            className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                          >
                            <div className="min-w-0">
                              <div className="truncate font-medium">
                                <code className="mr-1.5 text-[11px] text-primary">{d.doc_code}</code>
                                {d.title}
                              </div>
                              <div className="truncate text-[10px] text-muted-foreground">
                                {d.root_zone} · 当前 {d.current_version}
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-1">
                              {(["minor", "major"] as const).map((bump) => (
                                <Button
                                  key={bump}
                                  type="button"
                                  size="xs"
                                  variant={bump === "minor" ? "default" : "outline"}
                                  disabled={quickCheckoutBusyId === d.id}
                                  onClick={async () => {
                                    setQuickCheckoutBusyId(d.id);
                                    setErrorMsg(null);
                                    try {
                                      const co = await checkoutDmsDraftApi(d.id, bump);
                                      setQuickCheckouts((prev) => [co, ...prev]);
                                      setSelectedCheckoutId(co.id);
                                      setSelectedDocId(co.document_id);
                                      setTitle(co.document_title);
                                      setSingleDocCode(co.doc_code || "");
                                      setVersionBump(bump);
                                    } catch (e) {
                                      setErrorMsg(
                                        e instanceof Error ? e.message : "检出修订草稿失败",
                                      );
                                    } finally {
                                      setQuickCheckoutBusyId(null);
                                    }
                                  }}
                                >
                                  {quickCheckoutBusyId === d.id && (
                                    <Loader2 className="size-3 animate-spin" />
                                  )}
                                  {bump === "minor" ? "检出小修订" : "检出大改版"}
                                </Button>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-1.5">
                      {mergedCheckouts.map((co) => {
                        const picked = selectedCheckoutId === co.id;
                        return (
                          <button
                            key={co.id}
                            type="button"
                            onClick={() => {
                              setSelectedCheckoutId(co.id);
                              setSelectedDocId(co.document_id);
                              setTitle(co.document_title);
                              setSingleDocCode(co.doc_code || "");
                              setVersionBump(
                                co.version_bump === "major" ? "major" : "minor",
                              );
                            }}
                            className={`flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left ${
                              picked
                                ? "border-primary bg-primary/10"
                                : "bg-background hover:bg-muted/30"
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="truncate font-medium">
                                {co.doc_code && (
                                  <code className="mr-1.5 text-[11px] text-primary">
                                    {co.doc_code}
                                  </code>
                                )}
                                {co.document_title}
                              </div>
                              <div className="truncate font-mono text-[11px] text-muted-foreground">
                                {co.draft_nas_path}
                              </div>
                            </div>
                            <Badge variant="secondary" className="shrink-0 font-mono">
                              {co.base_version} → {co.target_version}
                            </Badge>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* 移交 AI：支持从正式区选或从 home 选 */}
              {actionType === "to_ai" && (
                <div className="flex gap-2">
                  <Button
                    size="xs"
                    variant={aiSourceMode === "formal" ? "default" : "outline"}
                    onClick={() => setAiSourceMode("formal")}
                  >
                    从现有正式区选择脱敏文档
                  </Button>
                  <Button
                    size="xs"
                    variant={aiSourceMode === "home" ? "default" : "outline"}
                    onClick={() => {
                      setAiSourceMode("home");
                      setSelectedDocId("");
                    }}
                  >
                    从我的 home 选脱敏文档（支持多选）
                  </Button>
                </div>
              )}

              {/* 作废或从正式区移交 AI：选择正式文档 */}
              {(actionType === "obsolete" ||
                (actionType === "to_ai" && aiSourceMode === "formal")) && (
                <div className="space-y-2 rounded-xl border bg-muted/20 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      选择目标正式受控文档 *
                    </span>
                    <Input
                      className="h-7 w-56 text-xs"
                      placeholder="搜文件名 / 编码 / 项目号..."
                      value={docSearch}
                      onChange={(e) => setDocSearch(e.target.value)}
                    />
                  </div>
                  <div className="max-h-52 space-y-1.5 overflow-y-auto">
                    {filteredActiveDocs.map((d) => {
                      const picked = selectedDocId === d.id;
                      return (
                        <button
                          key={d.id}
                          type="button"
                          onClick={() => {
                            setSelectedDocId(d.id);
                            setTitle(d.title);
                            setSingleDocCode(actionType === "to_ai" ? "" : d.doc_code);
                            if (actionType !== "to_ai") {
                              setRootZone(d.root_zone as DmsRootZone);
                            }
                            setDeptName(d.dept_name || defaultDeptName || "工程技术中心");
                            setBusinessLine(d.business_line || "储能_宁德项目");
                            setProjectCode(d.project_code || "");
                            setProjectName(d.project_name || "");
                            setProjectSubdir(d.project_subdir || "正式发布图纸_PDF");
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left ${
                            picked
                              ? "border-primary bg-primary/10"
                              : "bg-background hover:bg-muted/30"
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="truncate font-medium">
                              <code className="mr-1.5 text-[11px] text-primary">
                                {d.doc_code}
                              </code>
                              {d.title}
                            </div>
                            <div className="truncate text-[11px] text-muted-foreground">
                              {d.nas_path}
                            </div>
                          </div>
                          <Badge variant="secondary" className="shrink-0 font-mono">
                            {d.current_version}
                          </Badge>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Step 2: ① 选本地(home)来源文件夹与文件 -> ② 明确目标文件夹(自动决定编码规则) -> ③ 逐一核对/微调编码 */}
          {step === 2 && (
            <div className="space-y-3.5">
              {/* ① 先选我的群晖 home 来源文件夹，再选文件（支持全选本文件夹与多选） */}
              {isHomePickerMode && (
                <div className="space-y-2 rounded-xl border bg-muted/15 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                      <span className="flex size-5 items-center justify-center rounded-full bg-primary text-[11px] text-primary-foreground">
                        1
                      </span>
                      <Folder className="size-4 text-amber-500" />
                      <span>选择来源文件夹与文件（默认直达 Backup 同步目录，文件夹置顶）：</span>
                      <Badge variant="outline" className="font-normal text-[10px]">
                        {homeDirCount} 个子文件夹 · {homeFileCount} 个文件
                      </Badge>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {homeQuery.data?.parent_path && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={goParentHomeFolder}
                        >
                          <ArrowLeft className="size-3" />
                          返回上级目录
                        </Button>
                      )}
                      {homeFileCount > 0 && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={() => void selectAllInCurrentHomeFolder()}
                        >
                          <CheckSquare className="size-3 text-primary" />
                          全选 / 取消本目录文件
                        </Button>
                      )}
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        onClick={() => void homeQuery.refetch()}
                      >
                        <RefreshCw className="size-3" />
                        刷新
                      </Button>
                      {homeQuery.data?.synology_home_url && (
                        <a
                          href={homeQuery.data.synology_home_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                        >
                          <ExternalLink className="size-3" />
                          去群晖打开当前目录
                        </a>
                      )}
                    </div>
                  </div>

                  {/* 可点击的多级目录面包屑 + 当前目录快捷搜索 */}
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-background/80 px-2.5 py-1.5 text-[11px]">
                    <div className="flex flex-wrap items-center gap-1 font-mono">
                      <button
                        type="button"
                        onClick={() => {
                          setHomeSearch("");
                          setHomeSubpath("");
                        }}
                        className={`rounded px-1.5 py-0.5 hover:bg-muted ${
                          homeBreadcrumbs.length === 0
                            ? "bg-primary/10 font-semibold text-primary"
                            : "text-muted-foreground"
                        }`}
                      >
                        /home
                      </button>
                      {homeBreadcrumbs.map((seg, segIdx) => {
                        const segPath = homeBreadcrumbs.slice(0, segIdx + 1).join("/");
                        const isLast = segIdx === homeBreadcrumbs.length - 1;
                        return (
                          <span key={segPath} className="inline-flex items-center gap-1">
                            <span className="text-muted-foreground">/</span>
                            <button
                              type="button"
                              onClick={() => {
                                setHomeSearch("");
                                setHomeSubpath(segPath);
                              }}
                              className={`rounded px-1.5 py-0.5 hover:bg-muted ${
                                isLast
                                  ? "bg-primary/10 font-semibold text-primary"
                                  : "text-muted-foreground"
                              }`}
                            >
                              {seg}
                            </button>
                          </span>
                        );
                      })}
                    </div>
                    <div className="relative w-48">
                      <Search className="pointer-events-none absolute left-2 top-1.5 size-3 text-muted-foreground" />
                      <Input
                        className="h-6.5 pl-6 pr-6 text-[11px]"
                        placeholder="筛选当前目录文件夹/文件..."
                        value={homeSearch}
                        onChange={(e) => setHomeSearch(e.target.value)}
                      />
                      {homeSearch && (
                        <button
                          type="button"
                          onClick={() => setHomeSearch("")}
                          className="absolute right-1.5 top-1.5 text-muted-foreground hover:text-foreground"
                        >
                          <X className="size-3" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="max-h-64 divide-y overflow-y-auto rounded-lg border bg-background">
                    {homeQuery.isLoading ? (
                      <div className="flex items-center justify-center gap-2 py-5 text-muted-foreground">
                        <Loader2 className="size-4 animate-spin" />
                        正在读取您的群晖 home 目录...
                      </div>
                    ) : homeQuery.isError ? (
                      <div className="px-3 py-4 text-center text-rose-600">
                        读取群晖 home 目录失败：
                        {homeQuery.error instanceof Error
                          ? homeQuery.error.message
                          : "请检查群晖 API 账号配置与网络连通性"}
                      </div>
                    ) : homeItemsFiltered.length === 0 ? (
                      <div className="py-5 text-center text-muted-foreground">
                        {homeSearch
                          ? `当前目录未找到匹配「${homeSearch}」的文件夹或文件`
                          : "该目录为空。可点上方「/home」或「返回上级目录」切换文件夹，或去群晖上传文件。"}
                      </div>
                    ) : (
                      homeItemsFiltered.map((it) => {
                        const checked =
                          !it.isdir &&
                          selectedFiles.some((f) => f.sourcePath === it.path);
                        return (
                          <button
                            key={it.path}
                            type="button"
                            onClick={() =>
                              it.isdir
                                ? enterHomeFolder(it.path)
                                : void toggleHomeFile(it.path, it.name)
                            }
                            className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs ${
                              it.isdir
                                ? "bg-amber-50/35 font-medium hover:bg-amber-50/80 dark:bg-amber-950/15 dark:hover:bg-amber-950/30"
                                : checked
                                  ? "bg-primary/10 font-semibold text-primary"
                                  : "hover:bg-muted/30"
                            }`}
                          >
                            <span className="flex min-w-0 items-center gap-2">
                              {it.isdir ? (
                                <Folder className="size-3.5 shrink-0 text-amber-500" />
                              ) : checked ? (
                                <CheckSquare className="size-3.5 shrink-0 text-primary" />
                              ) : (
                                <Square className="size-3.5 shrink-0 text-muted-foreground" />
                              )}
                              <FileText
                                className={`size-3.5 shrink-0 ${
                                  it.isdir ? "hidden" : "text-sky-600"
                                }`}
                              />
                              <span className="truncate font-mono">{it.name}</span>
                            </span>
                            <span className="shrink-0 text-[11px] text-muted-foreground">
                              {it.isdir
                                ? "进入子文件夹 →"
                                : `${(it.size / 1024).toFixed(0)} KB`}
                            </span>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              )}

              {/* ② 明确移交目标文件夹（目标类型与目标目录决定标准编码规则，切换后下方编码自动联动重算） */}
              {actionType === "publish" && (
                <div className="space-y-3 rounded-xl border bg-muted/10 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <span className="flex size-5 items-center justify-center rounded-full bg-primary text-[11px] text-primary-foreground">
                        2
                      </span>
                      <span>
                        明确移交目标文件夹（由目标类型 / 目标目录自动决定编码规则）
                      </span>
                    </div>
                    {validation?.target_nas_path && (
                      <Badge variant="outline" className="font-mono text-[10px]">
                        目标目录：
                        {validation.target_nas_path.slice(
                          0,
                          validation.target_nas_path.lastIndexOf("/"),
                        )}
                      </Badge>
                    )}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="space-y-1">
                      <span className="font-medium">目标受控区（决定一级编码前缀）*</span>
                      <select
                        className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                        value={rootZone}
                        onChange={(e) => {
                          setRootZone(e.target.value as DmsRootZone);
                          setTargetSubpath("");
                        }}
                      >
                        {ROOT_ZONE_OPTIONS.map((z) => (
                          <option key={z.value} value={z.value}>
                            {z.label}（{z.hint}）
                          </option>
                        ))}
                      </select>
                    </label>

                    {rootZone === "PUB_公司制度与公共区" && (
                      <label className="space-y-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium">公共区目标分类文件夹（决定分类码）*</span>
                          <button
                            type="button"
                            onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                            disabled={syncingZoneCats}
                            className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                            title="立即同步群晖最新二级目录（先显缓存，有新增自动补充）"
                          >
                            <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                            {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                          </button>
                        </div>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={pubCategory}
                          onChange={(e) => {
                            setPubCategory(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {pubCategoryOptions.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                        {newlyAddedZoneCats.length > 0 && (
                          <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                            ✓ 已同步群晖新增目录：{newlyAddedZoneCats.join("、")}
                          </div>
                        )}
                      </label>
                    )}

                    {rootZone === "LIB_研发标准件与通用库" && (
                      <label className="space-y-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium">标准件库目标分类文件夹（决定分类码）*</span>
                          <button
                            type="button"
                            onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                            disabled={syncingZoneCats}
                            className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                          >
                            <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                            {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                          </button>
                        </div>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={libCategory}
                          onChange={(e) => {
                            setLibCategory(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {libCategoryOptions.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                        {newlyAddedZoneCats.length > 0 && (
                          <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                            ✓ 已同步群晖新增目录：{newlyAddedZoneCats.join("、")}
                          </div>
                        )}
                      </label>
                    )}

                    {rootZone === "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium">
                            摩世勒目标部门文件夹 *（决定 MSL 部门码 + 独立归档）
                          </span>
                          <button
                            type="button"
                            onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                            disabled={syncingZoneCats}
                            className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                          >
                            <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                            {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                          </button>
                        </div>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={subDeptName}
                          onChange={(e) => {
                            setSubDeptName(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {subDeptOptions.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                        {newlyAddedZoneCats.length > 0 && (
                          <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                            ✓ 已同步群晖新增目录：{newlyAddedZoneCats.join("、")}
                          </div>
                        )}
                      </label>
                    )}

                    {rootZone !== "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-medium">
                            {rootZone === "DEPT_部门受控区"
                              ? "目标部门文件夹（决定部门码）*"
                              : "起草 / 归口管理部门"}
                          </span>
                          {rootZone === "DEPT_部门受控区" && (
                            <button
                              type="button"
                              onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                              disabled={syncingZoneCats}
                              className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                            >
                              <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                              {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                            </button>
                          )}
                        </div>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={deptName}
                          onChange={(e) => {
                            setDeptName(e.target.value);
                            if (rootZone === "DEPT_部门受控区") {
                              setTargetSubpath("");
                            }
                          }}
                        >
                          {!(rootZone === "DEPT_部门受控区"
                            ? deptZoneFolderOptions
                            : deptOptions
                          ).includes(deptName) &&
                            deptName && <option value={deptName}>{deptName}</option>}
                          {(rootZone === "DEPT_部门受控区"
                            ? deptZoneFolderOptions
                            : deptOptions
                          ).map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                        {rootZone === "DEPT_部门受控区" && newlyAddedZoneCats.length > 0 && (
                          <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                            ✓ 已同步群晖新增目录：{newlyAddedZoneCats.join("、")}
                          </div>
                        )}
                      </label>
                    )}

                    {rootZone === "PROJ_项目交付主库" && (
                      <>
                        <label className="space-y-1">
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-medium">业务线目录 *</span>
                            <button
                              type="button"
                              onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                              disabled={syncingZoneCats}
                              className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                            >
                              <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                              {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                            </button>
                          </div>
                          <select
                            className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                            value={businessLine}
                            onChange={(e) => setBusinessLine(e.target.value)}
                          >
                            {businessLineOptions.map((b) => (
                              <option key={b} value={b}>
                                {b}
                              </option>
                            ))}
                          </select>
                          {newlyAddedZoneCats.length > 0 && (
                            <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                              ✓ 已同步群晖新增业务线：{newlyAddedZoneCats.join("、")}
                            </div>
                          )}
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium">项目目标子文件夹（决定分区码）*</span>
                          <select
                            className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                            value={projectSubdir}
                            onChange={(e) => setProjectSubdir(e.target.value)}
                          >
                            {DMS_PROJECT_SUBDIRS.map((s) => (
                              <option key={s} value={s}>
                                {s}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium">项目编号（决定项目编码前缀）*</span>
                          <Input
                            className="h-8 font-mono text-xs"
                            placeholder="如：IMA202601"
                            value={projectCode}
                            onChange={(e) => setProjectCode(e.target.value)}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium">项目简称</span>
                          <Input
                            className="h-8 text-xs"
                            placeholder="如：宁德二期储能站"
                            value={projectName}
                            onChange={(e) => setProjectName(e.target.value)}
                          />
                        </label>
                      </>
                    )}

                    {rootZone !== "PROJ_项目交付主库" && (
                      <div className="space-y-1">
                        <span className="font-medium">
                          细分子文件夹（选填，可浏览群晖点选目标目录）
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Input
                            className="h-8 flex-1 text-xs"
                            placeholder="留空放该分类/部门根目录，如：行政人事制度"
                            value={targetSubpath}
                            onChange={(e) => setTargetSubpath(e.target.value)}
                          />
                          <Button
                            type="button"
                            size="xs"
                            variant={showZoneBrowser ? "default" : "outline"}
                            className="h-8 shrink-0"
                            onClick={() => setShowZoneBrowser((v) => !v)}
                          >
                            <Folder className="size-3.5" />
                            {showZoneBrowser ? "收起目录" : "浏览群晖目录"}
                          </Button>
                        </div>
                      </div>
                    )}

                    <label className="space-y-1">
                      <span className="font-medium">密级属性</span>
                      <select
                        className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                        value={securityLevel}
                        onChange={(e) =>
                          setSecurityLevel(e.target.value as DmsSecurityLevel)
                        }
                      >
                        <option value="internal">内部受控（默认）</option>
                        <option value="public">公司公开</option>
                        <option value="confidential">核心机密</option>
                      </select>
                    </label>
                  </div>

                  {/* 内嵌群晖正式区目标子目录浏览器 */}
                  {showZoneBrowser && rootZone !== "PROJ_项目交付主库" && (
                    <div className="space-y-2 rounded-xl border bg-background p-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium">
                          群晖目标区实时子目录：
                          <code className="ml-1 font-mono text-[11px]">
                            {zoneFoldersQuery.data?.current_path || "..."}
                          </code>
                        </span>
                        <div className="flex items-center gap-1.5">
                          {targetSubpath && (
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              onClick={() => {
                                const parts = targetSubpath
                                  .split("/")
                                  .filter(Boolean);
                                parts.pop();
                                setTargetSubpath(parts.join("/"));
                              }}
                            >
                              <ArrowLeft className="size-3" />
                              返回上级
                            </Button>
                          )}
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            onClick={() => void zoneFoldersQuery.refetch()}
                          >
                            <RefreshCw className="size-3" />
                            刷新
                          </Button>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {zoneFoldersQuery.isLoading ? (
                          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
                            <Loader2 className="size-3.5 animate-spin" />
                            正在读取群晖目录...
                          </span>
                        ) : (zoneFoldersQuery.data?.folders ?? []).length === 0 ? (
                          <span className="text-muted-foreground">
                            当前目录暂无更深层子文件夹（文件将直接放入当前目录）。
                          </span>
                        ) : (
                          (zoneFoldersQuery.data?.folders ?? []).map((f) => (
                            <Button
                              key={f.path}
                              type="button"
                              size="xs"
                              variant="outline"
                              className="bg-background"
                              onClick={() =>
                                setTargetSubpath((cur) =>
                                  cur ? `${cur}/${f.name}` : f.name,
                                )
                              }
                            >
                              <Folder className="size-3 text-amber-500" />
                              {f.name}
                            </Button>
                          ))
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {actionType === "to_ai" && (
                <div className="grid gap-3 rounded-xl border bg-muted/10 p-3 sm:grid-cols-2">
                  {aiSourceMode === "formal" && (
                    <label className="space-y-1">
                      <span className="font-medium">AI 语料文档标题 *</span>
                      <Input
                        className="h-8 text-xs"
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                      />
                    </label>
                  )}
                  <label className="space-y-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-medium">AI_知识语料库 目标分类目录（决定编码）*</span>
                      <button
                        type="button"
                        onClick={() => setZoneCatSyncNonce((n) => n + 1)}
                        disabled={syncingZoneCats}
                        className="inline-flex items-center gap-0.5 text-[10px] font-medium text-sky-600 hover:underline disabled:opacity-50"
                      >
                        <RefreshCw className={`size-2.5 ${syncingZoneCats ? "animate-spin" : ""}`} />
                        {syncingZoneCats ? "同步中..." : "同步群晖目录"}
                      </button>
                    </div>
                    <select
                      className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                      value={aiCategory}
                      onChange={(e) => setAiCategory(e.target.value)}
                    >
                      {aiCategoryOptions.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                    {newlyAddedZoneCats.length > 0 && (
                      <div className="text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                        ✓ 已同步群晖新增目录：{newlyAddedZoneCats.join("、")}
                      </div>
                    )}
                  </label>
                  {aiSourceMode === "formal" && (
                    <div className="space-y-1 sm:col-span-2">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">AI 语料文档编码（自动生成 / 可修改）</span>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={generatingCodes}
                          onClick={() => void regenerateAllCodes()}
                        >
                          <Sparkles className="size-3 text-amber-500" />
                          自动生成 AI 编码
                        </Button>
                      </div>
                      <Input
                        className="h-8 font-mono text-xs font-semibold"
                        placeholder="如：TR-AI-BID-202612-001"
                        value={singleDocCode}
                        onChange={(e) => setSingleDocCode(e.target.value.toUpperCase())}
                      />
                      {singleSegments.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {singleSegments.map((s, idx) => (
                            <label key={s.key} className="space-y-0.5">
                              <span className="block text-[10px] text-muted-foreground">
                                {s.label}
                              </span>
                              <Input
                                className="h-7 w-24 font-mono text-xs"
                                value={s.value}
                                onChange={(e) => {
                                  const next = singleSegments.map((seg, si) =>
                                    si === idx
                                      ? { ...seg, value: e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, "") }
                                      : seg,
                                  );
                                  setSingleSegments(next);
                                  setSingleDocCode(next.map((x) => x.value).filter(Boolean).join("-"));
                                }}
                              />
                            </label>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* 目标文件夹对应的编码规则指引卡 + 编码类型快速切换 / 全局编辑入口 */}
              {currentRule && (actionType === "publish" || actionType === "to_ai") && (
                <div className="space-y-2 rounded-xl border border-sky-200 bg-sky-50/60 p-3 dark:border-sky-900 dark:bg-sky-950/25">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5 font-semibold text-sky-900 dark:text-sky-200">
                      <Hash className="size-3.5" />
                      <span>当前目标区编码规则（支持修改编码类型与逐级调整）：</span>
                      <code className="rounded bg-background px-1.5 py-0.5 font-mono text-[11px]">
                        {currentRule.formula}
                      </code>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="outline" className="font-mono text-[10px]">
                        示例：{currentRule.example}
                      </Badge>
                      {isAdmin && onOpenCodingSettings && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          onClick={onOpenCodingSettings}
                        >
                          <SlidersHorizontal className="size-3 text-primary" />
                          修改编码类型与规则
                        </Button>
                      )}
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-700 dark:text-slate-300">
                    {currentRule.description}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 rounded-lg border border-sky-200/70 bg-background/85 px-2.5 py-1.5 text-[11px]">
                    <span className="font-medium text-sky-900 dark:text-sky-200">
                      本次编码类型覆盖（可选）：
                    </span>
                    <select
                      className="h-7 rounded-md border border-input bg-background px-2 font-mono text-[11px]"
                      value={
                        Object.values(currentRule.code_map || {}).includes(
                          customTypeCode.trim().toUpperCase(),
                        )
                          ? customTypeCode.trim().toUpperCase()
                          : ""
                      }
                      onChange={(e) => setCustomTypeCode(e.target.value)}
                    >
                      <option value="">按目标目录自动匹配（默认）</option>
                      {Object.entries(currentRule.code_map || {}).map(([name, code]) => (
                        <option key={`${name}-${code}`} value={code}>
                          {code}（{name}）
                        </option>
                      ))}
                    </select>
                    <Input
                      className="h-7 w-36 font-mono text-[11px] uppercase"
                      placeholder="或手输类型如 SOP/DWG"
                      value={customTypeCode}
                      onChange={(e) =>
                        setCustomTypeCode(
                          e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ""),
                        )
                      }
                    />
                    {customTypeCode && (
                      <Button
                        type="button"
                        size="xs"
                        variant="ghost"
                        onClick={() => setCustomTypeCode("")}
                      >
                        恢复目录默认
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {/* ③ 待移交文件与逐一编码清单（自动随目标目录联动，支持逐一修改与另存副本不覆盖原文件） */}
              {isHomePickerMode && selectedFiles.length > 0 && (
                <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-emerald-50/35 p-3 dark:border-emerald-900 dark:bg-emerald-950/15">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold text-emerald-900 dark:text-emerald-200">
                      <span className="flex size-5 items-center justify-center rounded-full bg-emerald-600 text-[11px] text-white">
                        3
                      </span>
                      <span>
                        核对或逐一修改编码（共 {selectedFiles.length} 份 · 均另存规范副本，绝不覆盖您的 home 原文件）
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        disabled={encryptionChecking}
                        onClick={() => setEncryptionRecheckNonce((n) => n + 1)}
                        title="仅读取文件前 512 字节复检是否已解密（零流量）"
                      >
                        {encryptionChecking ? (
                          <Loader2 className="size-3 animate-spin" />
                        ) : (
                          <RefreshCw className="size-3 text-emerald-600" />
                        )}
                        重新检测绿盾加密
                      </Button>
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        disabled={generatingCodes}
                        onClick={() => void regenerateAllCodes()}
                      >
                        {generatingCodes ? (
                          <Loader2 className="size-3 animate-spin" />
                        ) : (
                          <Sparkles className="size-3 text-amber-500" />
                        )}
                        一键按当前目标目录重算全部编码
                      </Button>
                    </div>
                  </div>

                  {blockedEncryptedFiles.length > 0 && (
                    <div className="space-y-1 rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-rose-800 dark:border-rose-800 dark:bg-rose-950/35 dark:text-rose-200">
                      <div className="flex items-center gap-1.5 font-semibold">
                        <ShieldAlert className="size-4 shrink-0 text-rose-600" />
                        <span>
                          已拦截 {blockedEncryptedFiles.length} 份疑似天锐/新锐绿盾加密文件，禁止移交待审！
                        </span>
                      </div>
                      <p className="text-[11px] leading-relaxed">
                        请先在本地电脑绿盾客户端右键解密后，重新上传替换群晖 home 中的对应文件，再点击上方「重新检测绿盾加密」放行。
                      </p>
                    </div>
                  )}

                  {duplicateCodes.length > 0 && (
                    <div className="rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-200">
                      检测到重复编码：{duplicateCodes.join("、")}，请逐一修改流水号确保每份文件编码唯一。
                    </div>
                  )}

                  <div className="space-y-2">
                    {selectedFiles.map((row, idx) => {
                      const encInfo = encryptionMap[row.sourcePath];
                      const isRowEncrypted = Boolean(encInfo?.encrypted);
                      return (
                      <div
                        key={row.sourcePath}
                        className={`space-y-2 rounded-lg border bg-background p-2.5 ${
                          isRowEncrypted
                            ? "border-rose-400 bg-rose-50/30 dark:border-rose-800 dark:bg-rose-950/20"
                            : ""
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                            <Badge variant="secondary" className="font-mono text-[10px]">
                              #{idx + 1}
                            </Badge>
                            <span className="truncate font-mono text-[11px] text-muted-foreground">
                              原文件：{row.fileName}
                            </span>
                            {encryptionChecking && !encInfo ? (
                              <Badge variant="outline" className="gap-1 text-[10px]">
                                <Loader2 className="size-2.5 animate-spin" />
                                512B 加密检测中
                              </Badge>
                            ) : isRowEncrypted ? (
                              <Badge variant="destructive" className="gap-1 text-[10px]">
                                <ShieldAlert className="size-2.5" />
                                疑似绿盾加密（已拦截）
                              </Badge>
                            ) : encInfo?.status === "plaintext" ? (
                              <Badge
                                variant="outline"
                                className="gap-1 border-emerald-300 bg-emerald-50 text-[10px] text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300"
                              >
                                <ShieldCheck className="size-2.5" />
                                明文已通过
                              </Badge>
                            ) : null}
                            <Badge
                              variant="outline"
                              className="border-emerald-300 text-[10px] text-emerald-700 dark:border-emerald-800 dark:text-emerald-300"
                            >
                              home 原稿保留不动
                            </Badge>
                          </div>
                          <div className="flex items-center gap-1">
                            {row.segments.length > 0 && (
                              <Button
                                type="button"
                                size="xs"
                                variant="ghost"
                                onClick={() =>
                                  updateRowField(idx, {
                                    showSegments: !row.showSegments,
                                  })
                                }
                              >
                                <SlidersHorizontal className="size-3" />
                                {row.showSegments ? "收起逐级调整" : "逐级调整编码"}
                              </Button>
                            )}
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              disabled={
                                row.copyBusy ||
                                isRowEncrypted ||
                                !row.docCode.trim() ||
                                !row.title.trim()
                              }
                              onClick={() => void handleCreateCodedCopyInHome(idx)}
                              title="在您的 home/已编码规范副本/ 下另存一份带新编码的独立副本，不覆盖原文件"
                            >
                              {row.copyBusy ? (
                                <Loader2 className="size-3 animate-spin" />
                              ) : (
                                <CopyPlus className="size-3 text-primary" />
                              )}
                              另存编码副本到 home
                            </Button>
                            <Button
                              type="button"
                              size="xs"
                              variant="ghost"
                              onClick={() =>
                                setSelectedFiles((prev) =>
                                  prev.filter((_, i) => i !== idx),
                                )
                              }
                            >
                              <X className="size-3.5 text-muted-foreground" />
                            </Button>
                          </div>
                        </div>

                        <div className="grid gap-2 sm:grid-cols-2">
                          <label className="space-y-0.5">
                            <span className="text-[11px] text-muted-foreground">
                              文档编码 *（自动生成，可直接手工修改）
                            </span>
                            <Input
                              className="h-8 font-mono text-xs font-semibold"
                              placeholder="如：TR-PUB-ZD-202612-001"
                              value={row.docCode}
                              onChange={(e) =>
                                updateRowField(idx, {
                                  docCode: e.target.value.toUpperCase(),
                                  manuallyEdited: true,
                                })
                              }
                            />
                          </label>
                          <label className="space-y-0.5">
                            <span className="text-[11px] text-muted-foreground">
                              文档名称 *（无需写编码与版本号）
                            </span>
                            <Input
                              className="h-8 text-xs"
                              value={row.title}
                              onChange={(e) =>
                                updateRowField(idx, { title: e.target.value })
                              }
                            />
                          </label>
                        </div>

                        {/* 默认展开的逐级编码编辑器（支持修改编码类型 + 逐级调整每一段 + 按当前前缀自动重算流水号） */}
                        {row.showSegments && row.segments.length > 0 && (
                          <div className="space-y-1.5 rounded-lg border border-sky-200/70 bg-muted/20 p-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-muted-foreground">
                              <span className="font-medium text-foreground">
                                逐级编码调整（修改任意一级自动拼装完整编码，类型段支持下拉切换或自由手输）：
                              </span>
                              <Button
                                type="button"
                                size="xs"
                                variant="outline"
                                disabled={recalcRowIdx === idx}
                                onClick={() => void recalcRowSeqBySegments(idx)}
                                title="按你刚刚逐级调整好的前缀，向数据库申请下一个不冲突的顺延流水号"
                              >
                                {recalcRowIdx === idx ? (
                                  <Loader2 className="size-3 animate-spin" />
                                ) : (
                                  <RefreshCw className="size-3 text-primary" />
                                )}
                                按此逐级重算流水号
                              </Button>
                            </div>
                            <div className="flex flex-wrap items-end gap-2">
                              {row.segments.map((seg, sIdx) => {
                                const isTypeSeg =
                                  seg.key === "cat" ||
                                  seg.key === "sub" ||
                                  seg.key === "dept";
                                const typeOptions = isTypeSeg
                                  ? Object.entries(currentRule?.code_map || {})
                                  : [];
                                const listId = `dms-type-opts-${idx}-${sIdx}`;
                                return (
                                  <div key={`${seg.key}-${sIdx}`} className="space-y-0.5">
                                    <span className="block text-[10px] text-muted-foreground">
                                      第{sIdx + 1}级 · {seg.label}
                                    </span>
                                    <div className="flex items-center gap-1">
                                      <Input
                                        list={isTypeSeg ? listId : undefined}
                                        className={`h-7 font-mono text-xs uppercase ${
                                          isTypeSeg
                                            ? "w-28 border-sky-300 font-semibold"
                                            : "w-24"
                                        }`}
                                        value={seg.value}
                                        onChange={(e) =>
                                          updateRowSegment(idx, sIdx, e.target.value)
                                        }
                                      />
                                      {isTypeSeg && typeOptions.length > 0 && (
                                        <>
                                          <datalist id={listId}>
                                            {typeOptions.map(([name, code]) => (
                                              <option
                                                key={`${name}-${code}`}
                                                value={code}
                                              >
                                                {name}
                                              </option>
                                            ))}
                                          </datalist>
                                          <select
                                            className="h-7 max-w-[110px] rounded-md border border-input bg-background px-1 text-[10px]"
                                            value={
                                              typeOptions.some(([, c]) => c === seg.value)
                                                ? seg.value
                                                : ""
                                            }
                                            onChange={(e) => {
                                              if (e.target.value) {
                                                updateRowSegment(idx, sIdx, e.target.value);
                                              }
                                            }}
                                            title="快速切换预设编码类型"
                                          >
                                            <option value="">切换类型...</option>
                                            {typeOptions.map(([name, code]) => (
                                              <option
                                                key={`${name}-${code}`}
                                                value={code}
                                              >
                                                {code} · {name}
                                              </option>
                                            ))}
                                          </select>
                                        </>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        )}

                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                          <span>
                            移交另存标准文件名：
                            <code className="ml-1 rounded bg-muted px-1.5 py-0.5 font-mono font-semibold text-foreground">
                              {buildCodedPreviewName(row)}
                            </code>
                          </span>
                          {row.copyPath && row.copyUrl && (
                            <a
                              href={row.copyUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline dark:text-emerald-300"
                            >
                              <CheckCircle2 className="size-3" />
                              已在 home 另存副本（点此去群晖查看）
                            </a>
                          )}
                          {row.copyError && (
                            <span className="text-rose-600">{row.copyError}</span>
                          )}
                        </div>

                        {isRowEncrypted && encInfo && (
                          <div className="rounded-md border border-rose-300 bg-rose-50/90 px-2.5 py-1.5 text-[11px] leading-relaxed text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200">
                            <span className="font-semibold">解密提示：</span>
                            {encInfo.message}
                          </div>
                        )}
                      </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* 实时源图拦截 & 目标路径预览 */}
              {validation?.blocked_reason && (
                <Alert variant="destructive">
                  <ShieldAlert className="size-4" />
                  <AlertTitle>硬红线拦截</AlertTitle>
                  <AlertDescription>{validation.blocked_reason}</AlertDescription>
                </Alert>
              )}

              {validation && !validation.blocked_reason && (
                <div className="space-y-1.5 rounded-xl border bg-muted/15 p-3 text-[11px]">
                  <div className="flex flex-wrap items-center gap-2 font-semibold">
                    <Badge variant={validation.folder_valid ? "default" : "destructive"}>
                      {validation.folder_valid ? "✓ 目标目录已明确" : "✗ 目标目录缺失"}
                    </Badge>
                    <Badge variant="outline" className="border-emerald-400 text-emerald-700 dark:text-emerald-300">
                      ✓ 移交时由 NAS 另存新编码副本进入待审箱（不覆盖您的原文件）
                    </Badge>
                  </div>
                  {validation.folder_issues.map((iss) => (
                    <div key={iss} className="text-rose-600">
                      • {iss}
                    </div>
                  ))}
                  <div className="space-y-0.5 text-muted-foreground">
                    <div>
                      审核通过目标路径示例：<code>{validation.target_nas_path}</code>
                    </div>
                    {validation.archive_nas_path && (
                      <div className="text-amber-700 dark:text-amber-300">
                        冷库自动封存路径（只移不删）：
                        <code>{validation.archive_nas_path}</code>
                      </div>
                    )}
                  </div>
                </div>
              )}

              <label className="block space-y-1">
                <span className="font-medium">移交 / 变更 / 脱敏说明 *</span>
                <Input
                  className="h-9 text-xs"
                  placeholder="一句话说明本次移交、修订、作废或脱敏入库原因"
                  value={changeReason}
                  onChange={(e) => setChangeReason(e.target.value)}
                />
              </label>
            </div>
          )}

          {/* Step 3: 确认审批人与 NAS 内部移交链路 */}
          {step === 3 && (
            <div className="space-y-4">
              <div className="rounded-xl border bg-muted/20 p-3.5">
                <div className="mb-2 font-semibold">
                  纯 NAS 内部零流量移交路线（按编码另存副本，个人 home 原文件永久保留）
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <Badge variant="secondary">
                    ① NAS 内部按编码 Copy → INBOX（home 原文件不动）
                  </Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  {needsManager ? (
                    <>
                      <Badge className="bg-amber-600 text-white">
                        ② 部门主管审批（
                        {actionType === "obsolete"
                          ? "废弃必审"
                          : matchedDirectoryRoute?.require_manager
                            ? "命中目录审核规则"
                            : "已开启"}
                        ）
                      </Badge>
                      <ArrowRight className="size-3.5 text-muted-foreground" />
                    </>
                  ) : (
                    <>
                      <Badge variant="outline" className="text-muted-foreground line-through">
                        部门主管免审（默认关闭）
                      </Badge>
                      <ArrowRight className="size-3.5 text-muted-foreground" />
                    </>
                  )}
                  <Badge variant="outline">
                    {needsManager ? "③" : "②"} 归口文控专员核验（仅指派本人可审 · 可转委派）
                  </Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge className="bg-emerald-600 text-white">
                    {needsManager ? "④" : "③"} NAS 内部原子上架 / 冷库封存 / 移交 AI
                  </Badge>
                </div>
                {isHomePickerMode && selectedFiles.length > 0 && (
                  <div className="mt-3 space-y-1 border-t pt-2.5 text-[11px]">
                    <div className="font-medium">
                      本次将提交 {selectedFiles.length} 份移交单：
                    </div>
                    {selectedFiles.map((row) => (
                      <div key={row.sourcePath} className="font-mono text-muted-foreground">
                        • <strong className="text-foreground">{row.docCode}</strong> →{" "}
                        {buildCodedPreviewName(row)}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {matchedDirectoryRoute && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-300 bg-emerald-50/70 px-3.5 py-2.5 text-xs text-emerald-950 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200">
                  <div className="space-y-0.5">
                    <div className="font-semibold">
                      已自动命中 NAS 目录审核关系：
                      <code className="ml-1 rounded bg-background px-1.5 py-0.5 font-mono text-[11px] text-primary">
                        {matchedDirectoryRoute.nas_path_prefix}
                      </code>
                    </div>
                    <div className="text-[11px] opacity-90">
                      {matchedDirectoryRoute.manager_name
                        ? `绑定部门主管：${matchedDirectoryRoute.manager_name}`
                        : "未绑定固定主管"}
                      {" · "}
                      {matchedDirectoryRoute.controller_name
                        ? `绑定归口文控：${matchedDirectoryRoute.controller_name}`
                        : "未绑定固定文控"}
                      {matchedDirectoryRoute.require_manager
                        ? " · 本目录强制须经部门主管审批"
                        : ""}
                      {matchedDirectoryRoute.lock_approvers
                        ? " · 已锁定审批人防选错"
                        : " · 已自动预选（可按需微调）"}
                    </div>
                  </div>
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <SearchableReviewerPicker
                  label="归口文控专员（三项核验执行）"
                  emptyRoleHint="系统尚未指定「文控专员 (dms_controller)」人员，请联系管理员先授权。"
                  badgeText={
                    controllerLockedByRoute
                      ? "目录规则已锁定 · 必选"
                      : "仅文控角色可选 · 必选"
                  }
                  disabled={controllerLockedByRoute}
                  disabledHint={`已由 NAS 目录审核规则（${matchedDirectoryRoute?.nas_path_prefix}）锁定为「${matchedDirectoryRoute?.controller_name || "归口文控"}」，提交后如遇特殊情况可通过「明确转委派」改派。`}
                  value={controllerId}
                  reviewers={controllers}
                  preferredDept={
                    effZone === "SUB_摩世勒独立区" ? subDeptName : deptName
                  }
                  isAdmin={isAdmin}
                  onOpenGovernance={onOpenGovernance}
                  onChange={setControllerId}
                />
                <SearchableReviewerPicker
                  label={
                    actionType === "obsolete"
                      ? "审核部门主管（废弃强制必审）"
                      : matchedDirectoryRoute?.require_manager
                        ? "审核部门主管（目录规则强制必审）"
                        : "审核部门主管（推钉钉待办）"
                  }
                  emptyRoleHint="系统尚未指定「部门主管 (dms_manager)」人员，请联系管理员先授权。"
                  badgeText={
                    actionType === "obsolete"
                      ? "废弃高风险 · 强制主管必审"
                      : managerLockedByRoute
                        ? "目录规则已锁定 · 必选"
                        : matchedDirectoryRoute?.require_manager
                          ? "目录规则必审 · 必选"
                          : "已开启主管审批 · 必选"
                  }
                  disabled={!needsManager || managerLockedByRoute}
                  disabledHint={
                    managerLockedByRoute
                      ? `已由 NAS 目录审核规则（${matchedDirectoryRoute?.nas_path_prefix}）锁定为部门主管「${matchedDirectoryRoute?.manager_name || "指定主管"}」，提交后如有特殊情况可走「明确转委派」。`
                      : "当前发布 / 修订升版 / 转 AI 默认由归口文控直审（灰色免选），减少小企业审批链路；文件作废或命中「NAS 目录审核关系」时将自动亮起并强制部门主管审批。"
                  }
                  value={managerId}
                  reviewers={managers}
                  preferredDept={
                    effZone === "SUB_摩世勒独立区" ? subDeptName : deptName
                  }
                  isAdmin={isAdmin}
                  onOpenGovernance={onOpenGovernance}
                  onChange={setManagerId}
                />
              </div>
              {actionType === "obsolete" && (
                <div className="flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                  <Lock className="size-3.5 shrink-0" />
                  <span>
                    安全红线：即使由文控本人发起废弃，也必须经「部门主管」审批同意后，再由文控执行 NAS 移入废弃冷库（只移不删）。
                  </span>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t bg-muted/20 px-5 py-3">
          <div>
            {step > 1 && (
              <Button
                size="sm"
                variant="outline"
                disabled={submitting}
                onClick={() => setStep((s) => (s === 3 ? 2 : 1))}
              >
                上一步
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" disabled={submitting} onClick={onClose}>
              取消
            </Button>
            {step === 1 && (
              <Button size="sm" disabled={!canGoStep2} onClick={() => setStep(2)}>
                下一步：选目录与逐一编排编码
              </Button>
            )}
            {step === 2 && (
              <Button size="sm" disabled={!canGoStep3} onClick={() => setStep(3)}>
                下一步：确认审批人
              </Button>
            )}
            {step === 3 && (
              <Button
                size="sm"
                disabled={submitting || !canSubmitStep3}
                onClick={() => void handleSubmit()}
              >
                {submitting && <Loader2 className="size-3.5 animate-spin" />}
                <CheckCircle2 className="size-3.5" />
                确认触发 NAS 另存移交并送审
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
