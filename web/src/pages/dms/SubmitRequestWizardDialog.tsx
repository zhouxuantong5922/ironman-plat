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
  RefreshCw,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import {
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
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsReviewerOption,
  type DmsRootZone,
  type DmsSecurityLevel,
  type DmsTransferValidateResponse,
  type DmsVersionBump,
  fetchDmsHomeFiles,
  fetchDmsZoneFolders,
  generateDmsDocCodesApi,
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

  // 群晖 home 目录浏览器 + 支持单选/多选文件逐一编码
  const [homeSubpath, setHomeSubpath] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<readonly SelectedHomeFileRow[]>([]);
  const [generatingCodes, setGeneratingCodes] = useState(false);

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
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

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
    queryKey: ["dms", "home-files", homeSubpath],
    queryFn: () => fetchDmsHomeFiles(homeSubpath || undefined),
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
    setHomeSubpath("");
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

  // 当「目标受控区 / 目标分类 / 部门 / 项目号」切换时，自动按目标文件夹重算所有未手工改过的编码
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
    count,
    exclude_codes: excludeCodes,
  });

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
      showSegments: false,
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
      showSegments: false,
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
    setHomeSubpath(rel);
  };

  const goParentHomeFolder = () => {
    const parts = homeSubpath.split("/").filter(Boolean);
    parts.pop();
    setHomeSubpath(parts.join("/"));
  };

  const canGoStep2 =
    actionType === "publish" ||
    (actionType === "upgrade" && Boolean(selectedCheckout)) ||
    (actionType === "obsolete" && Boolean(selectedDoc)) ||
    (actionType === "to_ai" && (aiSourceMode === "home" || Boolean(selectedDoc)));

  const homeRowsValid =
    selectedFiles.length > 0 &&
    selectedFiles.every((f) => Boolean(f.title.trim()) && Boolean(f.docCode.trim())) &&
    duplicateCodes.length === 0;

  const canGoStep3 =
    !validation?.blocked_reason &&
    (validation ? validation.folder_valid : true) &&
    Boolean(changeReason.trim()) &&
    (isHomePickerMode
      ? homeRowsValid
      : Boolean((title || selectedDoc?.title || "").trim()) &&
        (actionType === "obsolete" ||
          (actionType === "to_ai" && aiSourceMode === "formal" && Boolean(selectedDoc)) ||
          Boolean(selectedCheckout?.draft_nas_path)));

  const handleSubmit = async () => {
    if (!canGoStep3 || submitting) return;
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
        for (const row of selectedFiles) {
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
          });
          reqNos.push(`${created.req_no} (${created.doc_code || row.docCode})`);
        }
        onSubmitted(
          `已提交 ${reqNos.length} 份 NAS 移交审核单：${reqNos.join("、")}（均已按新编码另存副本进入待审箱，您的 home 原文件 100% 保留未被覆盖）！`,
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
        `已提交 NAS 移交审核单 ${created.req_no}（编码 ${created.doc_code || "已自动分配"}，原文件完整保留），已推送钉钉工作通知给主管！`,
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
                  {myCheckouts.length === 0 ? (
                    <Alert>
                      <AlertTriangle className="size-4 text-amber-600" />
                      <AlertTitle>您当前暂无检出的修订草稿</AlertTitle>
                      <AlertDescription className="text-xs">
                        升版必须先点开目标正式文档 → 点击「检出修订草稿 (升版)」，让 NAS 自动拷贝一份新版草稿到您的 home 修改后再移交。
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
                    <div className="flex items-center gap-1.5 font-semibold">
                      <span className="flex size-5 items-center justify-center rounded-full bg-primary text-[11px] text-primary-foreground">
                        1
                      </span>
                      <Folder className="size-4 text-amber-500" />
                      <span>
                        选择来源文件夹与文件（我的群晖 home）：
                        <code className="ml-1 font-mono text-[11px]">
                          {homeQuery.data?.current_path || "/homes/..."}
                        </code>
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {homeSubpath && (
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
                      {(homeQuery.data?.items ?? []).some((i) => !i.isdir) && (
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
                          去群晖上传文件
                        </a>
                      )}
                    </div>
                  </div>

                  <div className="max-h-44 divide-y overflow-y-auto rounded-lg border bg-background">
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
                    ) : (homeQuery.data?.items ?? []).length === 0 ? (
                      <div className="py-5 text-center text-muted-foreground">
                        该目录为空。请先点右上角「去群晖上传文件」将文件放入您的 home 目录。
                      </div>
                    ) : (
                      (homeQuery.data?.items ?? []).map((it) => {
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
                              checked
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
                                ? "进入文件夹 →"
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
                        <span className="font-medium">公共区目标分类文件夹（决定分类码）*</span>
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

                    {rootZone === "LIB_研发标准件与通用库" && (
                      <label className="space-y-1">
                        <span className="font-medium">标准件库目标分类文件夹（决定分类码）*</span>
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

                    {rootZone === "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <span className="font-medium">
                          摩世勒目标部门文件夹 *（决定 MSL 部门码 + 独立归档）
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

                    {rootZone !== "SUB_摩世勒独立区" && (
                      <label className="space-y-1">
                        <span className="font-medium">
                          {rootZone === "DEPT_部门受控区"
                            ? "目标部门文件夹（决定部门码）*"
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
                    <span className="font-medium">AI_知识语料库 目标分类目录（决定编码）*</span>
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
                        placeholder="如：TR-AI-BID-2026-001"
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

              {/* 目标文件夹对应的编码规则指引卡 */}
              {currentRule && (actionType === "publish" || actionType === "to_ai") && (
                <div className="rounded-xl border border-sky-200 bg-sky-50/60 p-3 dark:border-sky-900 dark:bg-sky-950/25">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold text-sky-900 dark:text-sky-200">
                      <Hash className="size-3.5" />
                      <span>当前目标区编码规则（切换目标目录自动联动）：</span>
                      <code className="rounded bg-background px-1.5 py-0.5 font-mono text-[11px]">
                        {currentRule.formula}
                      </code>
                    </div>
                    <Badge variant="outline" className="font-mono text-[10px]">
                      示例：{currentRule.example}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-700 dark:text-slate-300">
                    {currentRule.description}
                  </p>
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

                  {duplicateCodes.length > 0 && (
                    <div className="rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-rose-700 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-200">
                      检测到重复编码：{duplicateCodes.join("、")}，请逐一修改流水号确保每份文件编码唯一。
                    </div>
                  )}

                  <div className="space-y-2">
                    {selectedFiles.map((row, idx) => (
                      <div
                        key={row.sourcePath}
                        className="space-y-2 rounded-lg border bg-background p-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex min-w-0 items-center gap-1.5">
                            <Badge variant="secondary" className="font-mono text-[10px]">
                              #{idx + 1}
                            </Badge>
                            <span className="truncate font-mono text-[11px] text-muted-foreground">
                              原文件：{row.fileName}
                            </span>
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
                                {row.showSegments ? "收起分段" : "分段修改编码"}
                              </Button>
                            )}
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              disabled={
                                row.copyBusy ||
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
                              placeholder="如：TR-PUB-ZD-2026-001"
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

                        {/* 可展开的逐段编码编辑器 */}
                        {row.showSegments && row.segments.length > 0 && (
                          <div className="flex flex-wrap items-end gap-1.5 rounded-lg border bg-muted/20 p-2">
                            {row.segments.map((seg, sIdx) => (
                              <label key={seg.key} className="space-y-0.5">
                                <span className="block text-[10px] text-muted-foreground">
                                  {seg.label}
                                </span>
                                <Input
                                  className="h-7 w-24 font-mono text-xs"
                                  value={seg.value}
                                  onChange={(e) =>
                                    updateRowSegment(idx, sIdx, e.target.value)
                                  }
                                />
                              </label>
                            ))}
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
                      </div>
                    ))}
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
                  <Badge variant="outline">② 主管审批（钉钉直达卡片）</Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge variant="outline">③ 文控三项核验</Badge>
                  <ArrowRight className="size-3.5 text-muted-foreground" />
                  <Badge className="bg-emerald-600 text-white">
                    ④ NAS 内部原子上架 / 冷库封存 / 移交 AI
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
                disabled={submitting}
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
