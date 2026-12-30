import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Ban,
  Bot,
  CheckCircle2,
  ExternalLink,
  FilePlus2,
  FileText,
  FileUp,
  Folder,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  DMS_AI_CATEGORIES,
  DMS_BUSINESS_LINES,
  DMS_LIB_CATEGORIES,
  DMS_PROJECT_SUBDIRS,
  DMS_PUB_CATEGORIES,
  DMS_SUB_DEPTS,
  type DmsActionType,
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsReviewerOption,
  type DmsRootZone,
  type DmsSecurityLevel,
  type DmsTransferValidateResponse,
  type DmsVersionBump,
  fetchDmsHomeFiles,
  fetchDmsZoneFolders,
  submitDmsTransferRequestApi,
  validateDmsTransferApi,
} from "../../api/dms";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface SubmitRequestWizardDialogProps {
  readonly open: boolean;
  readonly initialAction?: DmsActionType;
  readonly initialRootZone?: DmsRootZone;
  readonly initialDocument?: DmsDocumentItem | null;
  readonly initialCheckout?: DmsDraftCheckoutItem | null;
  readonly activeDocuments: readonly DmsDocumentItem[];
  readonly myCheckouts: readonly DmsDraftCheckoutItem[];
  readonly reviewers: readonly DmsReviewerOption[];
  readonly departments?: readonly string[];
  readonly defaultDeptName?: string | null;
  readonly onClose: () => void;
  readonly onSubmitted: (message: string) => void;
}

const ROOT_ZONE_OPTIONS: readonly {
  readonly value: DmsRootZone;
  readonly label: string;
  readonly hint: string;
}[] = [
  { value: "PROJ_项目交付主库", label: "项目交付主库", hint: "项目图纸、BOM、合同、现场验收" },
  { value: "DEPT_部门受控区", label: "本部门受控区", hint: "部门规章、作业指导书、台账" },
  { value: "PUB_公司制度与公共区", label: "公司制度与公共区", hint: "全员可读的公司制度与公文模板" },
  { value: "LIB_研发标准件与通用库", label: "研发标准件与通用库", hint: "通用标准图纸与图框模板" },
  { value: "SUB_摩世勒独立区", label: "摩世勒独立区", hint: "子公司独立受控文档" },
];

export function SubmitRequestWizardDialog({
  open,
  initialAction = "publish",
  initialRootZone,
  initialDocument = null,
  initialCheckout = null,
  activeDocuments,
  myCheckouts,
  reviewers,
  departments = [],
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

  // 群晖 home 目录浏览器状态
  const [homeSubpath, setHomeSubpath] = useState("");
  const [sourceNasPath, setSourceNasPath] = useState("");
  const [sourceFileName, setSourceFileName] = useState("");

  // 目标文件夹与元数据
  const [title, setTitle] = useState("");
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
  const [autoRename, setAutoRename] = useState(false);
  const [changeReason, setChangeReason] = useState("");

  const [managerId, setManagerId] = useState("");
  const [controllerId, setControllerId] = useState("");
  const [validation, setValidation] =
    useState<DmsTransferValidateResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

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
    queryKey: ["dms", "home-files", homeSubpath],
    queryFn: () => fetchDmsHomeFiles(homeSubpath || undefined),
    enabled:
      open &&
      (actionType === "publish" ||
        (actionType === "to_ai" && aiSourceMode === "home")),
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
    setHomeSubpath("");
    setTargetSubpath("");
    setShowZoneBrowser(false);
    setAutoRename(false);
    setChangeReason("");

    if (initialCheckout) {
      setActionType("upgrade");
      setSelectedCheckoutId(initialCheckout.id);
      setSelectedDocId(initialCheckout.document_id);
      setSourceNasPath(initialCheckout.draft_nas_path);
      setSourceFileName(initialCheckout.draft_file_name);
      setTitle(initialCheckout.document_title);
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
      setSourceNasPath(initialDocument.nas_path);
      setSourceFileName(initialDocument.file_name);
      setTitle(initialDocument.title);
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
      setSourceNasPath("");
      setSourceFileName("");
      setTitle("");
      setRootZone(
        initialAction === "to_ai"
          ? "AI_知识语料库"
          : initialRootZone || "PUB_公司制度与公共区",
      );
      setDeptName(defaultDeptName || "工程技术中心");
      setSubDeptName(DMS_SUB_DEPTS[0]);
      setPubCategory(DMS_PUB_CATEGORIES[0]);
      setLibCategory(DMS_LIB_CATEGORIES[0]);
      setProjectCode("");
      setProjectName("");
      setProjectSubdir("正式发布图纸_PDF");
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
      setStep(1);
    }
  }, [
    open,
    initialAction,
    initialRootZone,
    initialDocument,
    initialCheckout,
    activeDocuments,
    defaultDeptName,
  ]);

  const selectedCheckout =
    myCheckouts.find((c) => c.id === selectedCheckoutId) ?? initialCheckout ?? null;
  const selectedDoc =
    activeDocuments.find(
      (d) => d.id === (selectedDocId || selectedCheckout?.document_id || ""),
    ) ??
    initialDocument ??
    null;

  // 实时校验目标目录、源图红线与文件名管理标准
  useEffect(() => {
    if (!open) return;
    const effTitle = (title || selectedDoc?.title || "").trim();
    if (!effTitle) {
      setValidation(null);
      return;
    }
    const effZone = (
      actionType === "to_ai"
        ? "AI_知识语料库"
        : selectedDoc && actionType !== "publish"
          ? selectedDoc.root_zone
          : rootZone
    ) as DmsRootZone;
    const effDept =
      effZone === "SUB_摩世勒独立区"
        ? subDeptName
        : deptName;
    const effCategory =
      effZone === "PUB_公司制度与公共区"
        ? pubCategory
        : effZone === "LIB_研发标准件与通用库"
          ? libCategory
          : undefined;
    const timer = window.setTimeout(() => {
      void validateDmsTransferApi({
        action_type: actionType,
        title: effTitle,
        root_zone: effZone,
        dept_name: effDept,
        business_line: businessLine,
        project_code: projectCode || selectedDoc?.project_code || undefined,
        project_name: projectName || selectedDoc?.project_name || undefined,
        project_subdir:
          effZone === "PROJ_项目交付主库"
            ? projectSubdir || selectedDoc?.project_subdir || undefined
            : effCategory || selectedDoc?.project_subdir || undefined,
        category: effCategory,
        target_subpath:
          actionType === "publish" && effZone !== "PROJ_项目交付主库"
            ? targetSubpath.trim() || undefined
            : undefined,
        ai_category: aiCategory,
        current_version: selectedDoc?.current_version || selectedCheckout?.base_version,
        version_bump: versionBump,
        source_nas_path: sourceNasPath || selectedCheckout?.draft_nas_path || selectedDoc?.nas_path,
        original_file_name:
          sourceFileName || selectedCheckout?.draft_file_name || selectedDoc?.file_name,
      })
        .then(setValidation)
        .catch(() => setValidation(null));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [
    open,
    actionType,
    title,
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
    sourceNasPath,
    sourceFileName,
    selectedDoc,
    selectedCheckout,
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

  const canGoStep2 =
    actionType === "publish" ||
    (actionType === "upgrade" && Boolean(selectedCheckout)) ||
    (actionType === "obsolete" && Boolean(selectedDoc)) ||
    (actionType === "to_ai" && (aiSourceMode === "home" || Boolean(selectedDoc)));

  const namingBlocked =
    actionType !== "obsolete" &&
    validation !== null &&
    !validation.naming_compliant &&
    !autoRename;

  const canGoStep3 =
    !validation?.blocked_reason &&
    (validation ? validation.folder_valid : true) &&
    !namingBlocked &&
    Boolean((title || selectedDoc?.title || "").trim()) &&
    Boolean(changeReason.trim()) &&
    (actionType === "obsolete" ||
      (actionType === "to_ai" && aiSourceMode === "formal" && Boolean(selectedDoc)) ||
      Boolean(sourceNasPath || selectedCheckout?.draft_nas_path));

  const pickHomeFile = (filePath: string, fileName: string) => {
    setSourceNasPath(filePath);
    setSourceFileName(fileName);
    if (!title.trim()) {
      const stem = fileName.replace(/\.[^.]+$/, "").replace(/_V\d+\.\d+$/i, "");
      setTitle(stem);
    }
  };

  const enterHomeFolder = (folderPath: string) => {
    const root = homeQuery.data?.home_root || "";
    const rel = folderPath.startsWith(root)
      ? folderPath.slice(root.length).replace(/^\/+/, "")
      : "";
    setHomeSubpath(rel);
  };

  const goParentHomeFolder = () => {
    const parts = homeSubpath.split("/").filter(Boolean);
    parts.pop();
    setHomeSubpath(parts.join("/"));
  };

  const handleSubmit = async () => {
    if (!canGoStep3 || submitting) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const effZone = (
        actionType === "to_ai"
          ? "AI_知识语料库"
          : selectedDoc && actionType !== "publish"
            ? selectedDoc.root_zone
            : rootZone
      ) as DmsRootZone;
      const effDept =
        effZone === "SUB_摩世勒独立区"
          ? subDeptName
          : deptName.trim() || undefined;
      const effCategory =
        effZone === "PUB_公司制度与公共区"
          ? pubCategory
          : effZone === "LIB_研发标准件与通用库"
            ? libCategory
            : undefined;
      const created = await submitDmsTransferRequestApi({
        action_type: actionType,
        title: (title || selectedDoc?.title || "").trim(),
        root_zone: effZone,
        dept_name: effDept,
        business_line: effZone === "PROJ_项目交付主库" ? businessLine || undefined : undefined,
        project_code:
          effZone === "PROJ_项目交付主库"
            ? (projectCode || selectedDoc?.project_code || "").trim() || undefined
            : undefined,
        project_name:
          effZone === "PROJ_项目交付主库"
            ? (projectName || selectedDoc?.project_name || "").trim() || undefined
            : undefined,
        project_subdir:
          effZone === "PROJ_项目交付主库"
            ? projectSubdir || selectedDoc?.project_subdir || undefined
            : effCategory || selectedDoc?.project_subdir || undefined,
        category: effCategory,
        target_subpath:
          actionType === "publish" && effZone !== "PROJ_项目交付主库"
            ? targetSubpath.trim() || undefined
            : undefined,
        ai_category: actionType === "to_ai" ? aiCategory : undefined,
        security_level: securityLevel,
        version_bump: versionBump,
        change_reason: changeReason.trim(),
        document_id:
          actionType !== "publish" &&
          !(actionType === "to_ai" && aiSourceMode === "home")
            ? selectedDoc?.id
            : undefined,
        checkout_id: actionType === "upgrade" ? selectedCheckout?.id : undefined,
        source_nas_path:
          actionType === "upgrade"
            ? selectedCheckout?.draft_nas_path
            : actionType === "obsolete" || (actionType === "to_ai" && aiSourceMode === "formal")
              ? selectedDoc?.nas_path
              : sourceNasPath,
        auto_rename_to_standard: autoRename,
        manager_id: managerId || undefined,
        controller_id: controllerId || undefined,
      });
      onSubmitted(
        `已提交 NAS 移交审核单 ${created.req_no}（零流量中转，个人 home 备份已保留），已推送钉钉工作通知给主管！`,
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
                纯 NAS 内部移交向导（零上传下载流量 · 保留个人 home 备份）
              </h3>
            </div>
            <Button size="icon" variant="ghost" onClick={onClose}>
              <X className="size-4" />
            </Button>
          </div>
          <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
            {[
              { n: 1 as const, label: "① 选移交类型" },
              { n: 2 as const, label: "② 选 NAS 文件 & 校验目标/命名" },
              { n: 3 as const, label: "③ 选审批人触发 NAS 移交" },
            ].map((it) => (
              <button
                key={it.n}
                type="button"
                onClick={() => {
                  if (it.n === 1 || (it.n === 2 && canGoStep2) || (it.n === 3 && canGoStep2 && canGoStep3)) {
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
                    desc: "从自己 home 选文件，NAS 内拷贝入待审箱（保留个人备份）",
                    tone: "text-blue-600",
                  },
                  {
                    key: "upgrade" as const,
                    icon: FileUp,
                    title: "升版修订移交",
                    desc: "提交已从正式区检出到 home 修改完成的新版草稿",
                    tone: "text-emerald-600",
                  },
                  {
                    key: "to_ai" as const,
                    icon: Bot,
                    title: "移交 AI 语料库",
                    desc: "将脱敏文档审批后拷贝入 AI_知识语料库 供 WeKnora 检索",
                    tone: "text-violet-600",
                  },
                  {
                    key: "obsolete" as const,
                    icon: Ban,
                    title: "申请历史作废",
                    desc: "审批后由 NAS 直接移入冷库并加 _已作废 后缀（不删文件）",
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
                  {myCheckouts.length === 0 ? (
                    <Alert>
                      <AlertTriangle className="size-4 text-amber-600" />
                      <AlertTitle>您当前暂无检出的修订草稿</AlertTitle>
                      <AlertDescription className="text-xs">
                        升版规范：请先在「找正式文件」中点开目标正式文件，点击「检出修订草稿到我的 home」（NAS 会保留正式版并自动拷贝一份新版到您的{" "}
                        <code>/homes/您的全拼/待修订草稿/</code>），在群晖改完后再来此处一键移交。
                      </AlertDescription>
                    </Alert>
                  ) : (
                    <div className="space-y-1.5">
                      {myCheckouts.map((co) => {
                        const picked = selectedCheckoutId === co.id;
                        return (
                          <button
                            key={co.id}
                            type="button"
                            onClick={() => {
                              setSelectedCheckoutId(co.id);
                              setSelectedDocId(co.document_id);
                              setSourceNasPath(co.draft_nas_path);
                              setSourceFileName(co.draft_file_name);
                              setTitle(co.document_title);
                              setVersionBump(co.version_bump === "major" ? "major" : "minor");
                              const docMatch = activeDocuments.find(
                                (d) => d.id === co.document_id,
                              );
                              if (docMatch) {
                                setRootZone(docMatch.root_zone as DmsRootZone);
                                setDeptName(docMatch.dept_name || defaultDeptName || "工程技术中心");
                                setBusinessLine(docMatch.business_line || "储能_宁德项目");
                                setProjectCode(docMatch.project_code || "");
                                setProjectName(docMatch.project_name || "");
                                setProjectSubdir(docMatch.project_subdir || "正式发布图纸_PDF");
                              }
                            }}
                            className={`flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left ${
                              picked
                                ? "border-primary bg-primary/10"
                                : "bg-background hover:bg-muted/30"
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="font-medium">{co.document_title}</div>
                              <div className="truncate font-mono text-[11px] text-muted-foreground">
                                草稿路径：{co.draft_nas_path}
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
                    从我的 home 选择脱敏文档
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
                      placeholder="搜文件名 / 编号 / 项目号..."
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
                            setSourceNasPath(d.nas_path);
                            setSourceFileName(d.file_name);
                            setTitle(d.title);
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
                            <div className="truncate font-medium">{d.title}</div>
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

          {/* Step 2: 浏览个人 home 选文件 + 明确目标目录 + 实时标准校验 */}
          {step === 2 && (
            <div className="space-y-3.5">
              {/* 浏览个人 home 文件选择器（publish 或 to_ai from home） */}
              {(actionType === "publish" ||
                (actionType === "to_ai" && aiSourceMode === "home")) && (
                <div className="space-y-2 rounded-xl border bg-muted/15 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <Folder className="size-4 text-amber-500" />
                      <span>
                        我的群晖 home 目录：
                        <code className="ml-1 font-mono text-[11px]">
                          {homeQuery.data?.current_path || "/homes/..."}
                        </code>
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {homeSubpath && (
                        <Button
                          size="xs"
                          variant="outline"
                          onClick={goParentHomeFolder}
                        >
                          <ArrowLeft className="size-3" />
                          返回上级
                        </Button>
                      )}
                      <Button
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
                          去群晖上传/改名
                        </a>
                      )}
                    </div>
                  </div>

                  <div className="max-h-44 divide-y overflow-y-auto rounded-lg border bg-background">
                    {homeQuery.isLoading ? (
                      <div className="flex items-center justify-center gap-2 py-6 text-muted-foreground">
                        <Loader2 className="size-4 animate-spin" />
                        正在读取您的群晖 home 目录...
                      </div>
                    ) : (homeQuery.data?.items ?? []).length === 0 ? (
                      <div className="py-6 text-center text-muted-foreground">
                        该目录为空。请先点右上角「去群晖上传/改名」将文件放入您的 home 目录。
                      </div>
                    ) : (
                      (homeQuery.data?.items ?? []).map((it) => {
                        const selected = !it.isdir && sourceNasPath === it.path;
                        return (
                          <button
                            key={it.path}
                            type="button"
                            onClick={() =>
                              it.isdir
                                ? enterHomeFolder(it.path)
                                : pickHomeFile(it.path, it.name)
                            }
                            className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs ${
                              selected
                                ? "bg-primary/10 font-semibold text-primary"
                                : "hover:bg-muted/30"
                            }`}
                          >
                            <span className="flex min-w-0 items-center gap-2">
                              {it.isdir ? (
                                <Folder className="size-3.5 shrink-0 text-amber-500" />
                              ) : (
                                <FileText className="size-3.5 shrink-0 text-sky-600" />
                              )}
                              <span className="truncate font-mono">{it.name}</span>
                            </span>
                            <span className="shrink-0 text-[11px] text-muted-foreground">
                              {it.isdir
                                ? "进入目录 →"
                                : `${(it.size / 1024).toFixed(0)} KB`}
                            </span>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              )}

              {/* 目标文件夹与文档属性（全面覆盖公司公共 / 部门受控 / 项目交付 / 标准件库 / 摩世勒） */}
              {actionType === "publish" && (
                <div className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="space-y-1">
                      <span className="font-medium">文档名称（无需写版本号）*</span>
                      <Input
                        className="h-8 text-xs"
                        placeholder="如：考勤与休假管理制度 / 高压细水雾泵组总图"
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="font-medium">明确移交目标受控区 *</span>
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

                    {/* PUB_公司制度与公共区：标准二级分类 */}
                    {rootZone === "PUB_公司制度与公共区" && (
                      <label className="space-y-1">
                        <span className="font-medium">公共区标准分类目录 *</span>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={pubCategory}
                          onChange={(e) => {
                            setPubCategory(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {DMS_PUB_CATEGORIES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                    {/* LIB_研发标准件与通用库：标准二级分类 */}
                    {rootZone === "LIB_研发标准件与通用库" && (
                      <label className="space-y-1">
                        <span className="font-medium">标准件与通用库分类 *</span>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={libCategory}
                          onChange={(e) => {
                            setLibCategory(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {DMS_LIB_CATEGORIES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                    {/* SUB_摩世勒独立区：限定 3 部门 + 独立待审归档说明 */}
                    {rootZone === "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <span className="font-medium">
                          摩世勒子公司归口部门 *（独立待审与归档隔离）
                        </span>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={subDeptName}
                          onChange={(e) => {
                            setSubDeptName(e.target.value);
                            setTargetSubpath("");
                          }}
                        >
                          {DMS_SUB_DEPTS.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                    {/* DEPT_部门受控区 / 公共区归口部门下拉 */}
                    {rootZone !== "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <span className="font-medium">
                          {rootZone === "DEPT_部门受控区"
                            ? "归口铁人一级部门目录 *"
                            : "起草 / 归口管理部门"}
                        </span>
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
                          {!deptOptions.includes(deptName) && deptName && (
                            <option value={deptName}>{deptName}</option>
                          )}
                          {deptOptions.map((d) => (
                            <option key={d} value={d}>
                              {d}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}

                    {/* PROJ_项目交付主库：4 业务线 + 项目号 + 5 子目录 */}
                    {rootZone === "PROJ_项目交付主库" && (
                      <>
                        <label className="space-y-1">
                          <span className="font-medium">业务线目录 *</span>
                          <select
                            className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                            value={businessLine}
                            onChange={(e) => setBusinessLine(e.target.value)}
                          >
                            {DMS_BUSINESS_LINES.map((b) => (
                              <option key={b} value={b}>
                                {b}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium">项目标准子目录 *</span>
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
                          <span className="font-medium">项目编号 *</span>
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

                    {/* 非项目区：可选细分子目录 + 直接浏览群晖正式区目录 */}
                    {rootZone !== "PROJ_项目交付主库" && (
                      <div className="space-y-1">
                        <span className="font-medium">
                          细分子文件夹（选填，可浏览群晖点选）
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Input
                            className="h-8 flex-1 text-xs"
                            placeholder="留空直接放该分类/部门根目录，如：行政人事制度"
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
                    <div className="space-y-2 rounded-xl border bg-muted/15 p-3">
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
                            当前目录暂无更深层子文件夹（文件将直接放入当前目录，也可手动输入新子文件夹名由 NAS 自动创建）。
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
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="space-y-1">
                    <span className="font-medium">AI 语料文档标题 *</span>
                    <Input
                      className="h-8 text-xs"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="font-medium">AI_知识语料库 目标分类目录 *</span>
                    <select
                      className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                      value={aiCategory}
                      onChange={(e) => setAiCategory(e.target.value)}
                    >
                      {DMS_AI_CATEGORIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}

              {/* 实时源图拦截 / 目标目录 / 文件名管理标准校验面板 */}
              {validation?.blocked_reason && (
                <Alert variant="destructive">
                  <ShieldAlert className="size-4" />
                  <AlertTitle>硬红线拦截</AlertTitle>
                  <AlertDescription>{validation.blocked_reason}</AlertDescription>
                </Alert>
              )}

              {validation && !validation.blocked_reason && (
                <div className="space-y-2 rounded-xl border bg-muted/15 p-3 text-[11px]">
                  <div className="flex flex-wrap items-center gap-2 font-semibold">
                    <Badge variant={validation.folder_valid ? "default" : "destructive"}>
                      {validation.folder_valid ? "✓ 目标目录已明确" : "✗ 目标目录缺失"}
                    </Badge>
                    {actionType !== "obsolete" && (
                      <Badge
                        variant={
                          validation.naming_compliant ? "default" : "outline"
                        }
                        className={
                          !validation.naming_compliant
                            ? "border-amber-400 text-amber-700 dark:text-amber-300"
                            : ""
                        }
                      >
                        {validation.naming_compliant
                          ? "✓ 文件名完全符合文控标准"
                          : "⚠ 文件名不符合命名规范"}
                      </Badge>
                    )}
                  </div>

                  {validation.folder_issues.map((iss) => (
                    <div key={iss} className="text-rose-600">
                      • {iss}
                    </div>
                  ))}

                  {!validation.naming_compliant && actionType !== "obsolete" && (
                    <div className="space-y-1.5 rounded-lg border border-amber-300 bg-amber-50/70 p-2.5 dark:border-amber-800 dark:bg-amber-950/30">
                      {validation.naming_issues.map((iss) => (
                        <div key={iss} className="text-amber-900 dark:text-amber-200">
                          • {iss}
                        </div>
                      ))}
                      <div className="text-foreground">
                        标准文件名应为：
                        <code className="ml-1 rounded bg-background px-1.5 py-0.5 font-mono font-semibold">
                          {validation.standardized_file_name}
                        </code>
                      </div>
                      <label className="flex cursor-pointer items-center gap-2 pt-1 font-medium text-primary select-none">
                        <input
                          type="checkbox"
                          className="size-3.5 accent-primary"
                          checked={autoRename}
                          onChange={(e) => setAutoRename(e.target.checked)}
                        />
                        <span>
                          允许移交至待审箱时由 NAS 自动按标准名重命名副本（我的 home 原文件保持不动）
                        </span>
                      </label>
                    </div>
                  )}

                  <div className="space-y-0.5 text-muted-foreground">
                    <div>
                      NAS 源文件：<code>{sourceNasPath || selectedDoc?.nas_path || "未选择"}</code>
                    </div>
                    <div>
                      审核通过目标路径：<code>{validation.target_nas_path}</code>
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
                  纯 NAS 内部零流量移交路线（个人 home 备份永久保留）
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <Badge variant="secondary">
                    ① NAS 内部 Copy → INBOX（home 保留备份）
                  </Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge variant="outline">② 主管审批（钉钉直达卡片）</Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge variant="outline">③ 文控三项核验</Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge className="bg-emerald-600 text-white">
                    ④ NAS 内部原子 Move 上架 / 归档冷库 / 移交 AI
                  </Badge>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="font-medium">审核部门主管（推钉钉待办）</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                    value={managerId}
                    onChange={(e) => setManagerId(e.target.value)}
                  >
                    <option value="">不限定（部门主管/管理员均可审核）</option>
                    {reviewers.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                        {r.dept_name ? ` · ${r.dept_name}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="font-medium">归口文控专员（三项核验执行）</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                    value={controllerId}
                    onChange={(e) => setControllerId(e.target.value)}
                  >
                    <option value="">不限定（本部门文控/管理员均可处理）</option>
                    {reviewers.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name}
                        {r.dept_name ? ` · ${r.dept_name}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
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
                下一步：选 NAS 文件与规范校验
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
                disabled={submitting}
                onClick={() => void handleSubmit()}
              >
                {submitting && <Loader2 className="size-3.5 animate-spin" />}
                <CheckCircle2 className="size-3.5" />
                确认触发 NAS 移交并送审
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
