import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  ArrowRightLeft,
  BellRing,
  BookOpen,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  Copy,
  ExternalLink,
  FilePlus2,
  FileText,
  FileUp,
  FolderKanban,
  FolderOpen,
  Hash,
  History,
  LayoutGrid,
  List,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Undo2,
  X,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import {
  cancelDmsCheckoutApi,
  controllerDecideDmsRequestApi,
  DMS_PROJECT_SUBDIRS,
  type DmsActionType,
  type DmsChangeRequestItem,
  type DmsDocSortBy,
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsRootZone,
  fetchDmsCheckouts,
  fetchDmsDocuments,
  fetchDmsOverview,
  fetchDmsProjectCompleteness,
  fetchDmsProjects,
  fetchDmsRequests,
  managerDecideDmsRequestApi,
  reassignDmsRequestApi,
  remindDmsRequestApi,
  runDmsOverdueRemindersApi,
  withdrawDmsRequestApi,
} from "../../api/dms";
import { useAuth } from "../../contexts/AuthContext";
import { DmsGovernanceModal } from "./DmsGovernanceModal";
import { DmsProcessGuide } from "./DmsProcessGuide";
import { DocumentDetailDrawer } from "./DocumentDetailDrawer";
import {
  type DmsWizardProjectPreset,
  SubmitRequestWizardDialog,
} from "./SubmitRequestWizardDialog";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "#components/ui/tabs";

const ZONE_TILES = [
  { key: "", label: "全部正式区" },
  { key: "PROJ_项目交付主库", label: "项目交付主库" },
  { key: "PUB_公司制度与公共区", label: "公司制度与模板" },
  { key: "DEPT_部门受控区", label: "部门受控区" },
  { key: "LIB_研发标准件与通用库", label: "研发标准件" },
  { key: "SUB_摩世勒独立区", label: "摩世勒独立区" },
  { key: "AI_知识语料库", label: "AI 知识语料库" },
] as const;

const ACTION_BADGE: Record<string, { label: string; tone: string }> = {
  publish: { label: "首次发布", tone: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200" },
  upgrade: { label: "检出升版", tone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200" },
  to_ai: { label: "移交 AI 语料", tone: "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-200" },
  obsolete: { label: "作废封存", tone: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200" },
};

const REQ_STATUS_LABELS: Record<string, string> = {
  pending_manager: "待部门主管审批",
  pending_controller: "待文控核验并 NAS 移交",
  executed: "NAS 移交已完成",
  rejected: "已退回修改",
  withdrawn: "已撤回",
};

export default function DmsWorkspacePage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const currentTab =
    tabParam === "projects" || tabParam === "approvals" || tabParam === "archive"
      ? tabParam
      : "formal";

  const [showGuide, setShowGuide] = useState(true);
  const [showCodingRules, setShowCodingRules] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [selectedZone, setSelectedZone] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("");
  const [docViewMode, setDocViewMode] = useState<"table" | "card">("table");
  const [docSortBy, setDocSortBy] = useState<DmsDocSortBy>("updated_desc");
  const [docPage, setDocPage] = useState(1);
  const [docPageSize, setDocPageSize] = useState(20);
  const [selectedProjectCode, setSelectedProjectCode] = useState<string>("");
  const [projectSearch, setProjectSearch] = useState<string>("");
  const [showProjectCompleteness, setShowProjectCompleteness] = useState<boolean>(false);
  const [selectedSubdir, setSelectedSubdir] = useState<string>("正式发布图纸_PDF");
  const [reqFilter, setReqFilter] = useState<string>("all");
  const [reqSearch, setReqSearch] = useState<string>("");
  const [reqPage, setReqPage] = useState<number>(1);
  const [reqPageSize, setReqPageSize] = useState<number>(20);
  const [detailReqId, setDetailReqId] = useState<string | null>(null);
  const [workspaceFlash, setWorkspaceFlash] = useState(false);
  const workspaceTabsRef = useRef<HTMLDivElement | null>(null);
  const approvalsSectionRef = useRef<HTMLDivElement | null>(null);

  const scrollToWorkspace = () => {
    setWorkspaceFlash(true);
    window.setTimeout(() => {
      workspaceTabsRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }, 60);
    window.setTimeout(() => setWorkspaceFlash(false), 1800);
  };

  const openApprovalDrawerWithSelfDelegate = (req: DmsChangeRequestItem) => {
    const myUid = String(user?.id || "");
    const targetRole: "manager" | "controller" =
      req.status === "pending_manager" ? "manager" : "controller";
    setDetailReqId(req.id);
    setReassignReqId(req.id);
    setReassignTargetRole(targetRole);
    setReassignUserId(myUid);
    setReassignReason("管理员明确转委派由本人代审");
  };

  const openApprovalDrawerWithReassign = (req: DmsChangeRequestItem) => {
    const targetRole: "manager" | "controller" =
      req.status === "pending_manager" ? "manager" : "controller";
    setDetailReqId(req.id);
    setReassignReqId(req.id);
    setReassignTargetRole(targetRole);
    setReassignUserId("");
    setReassignReason("");
  };

  // 向导、抽屉与治理设置状态
  const [governanceOpen, setGovernanceOpen] = useState(false);
  const [governanceTab, setGovernanceTab] = useState<
    "roles" | "switches" | "dir_routes" | "completeness" | "coding"
  >("roles");
  const [wizardOpen, setWizardOpen] = useState(false);
  const [wizardAction, setWizardAction] = useState<DmsActionType>("publish");
  const [wizardRootZone, setWizardRootZone] = useState<DmsRootZone | undefined>(
    undefined,
  );
  const [wizardProjectPreset, setWizardProjectPreset] =
    useState<DmsWizardProjectPreset | null>(null);
  const [wizardDoc, setWizardDoc] = useState<DmsDocumentItem | null>(null);
  const [wizardCheckout, setWizardCheckout] =
    useState<DmsDraftCheckoutItem | null>(null);
  const [detailDocId, setDetailDocId] = useState<string | null>(null);

  // 转委派内联面板状态
  const [reassignReqId, setReassignReqId] = useState<string | null>(null);
  const [reassignTargetRole, setReassignTargetRole] = useState<"controller" | "manager">("controller");
  const [reassignUserId, setReassignUserId] = useState("");
  const [reassignReason, setReassignReason] = useState("");

  const [commentByReq, setCommentByReq] = useState<Record<string, string>>({});
  const [checksByReq, setChecksByReq] = useState<
    Record<string, { naming_ok: boolean; version_ok: boolean; security_ok: boolean }>
  >({});
  const [busyReqId, setBusyReqId] = useState<string | null>(null);
  const [banner, setBanner] = useState<{
    readonly tone: "success" | "error";
    readonly text: string;
  } | null>(null);
  const [copiedSmb, setCopiedSmb] = useState<string | null>(null);

  const overviewQuery = useQuery({
    queryKey: ["dms", "overview"],
    queryFn: fetchDmsOverview,
  });
  const checkoutsQuery = useQuery({
    queryKey: ["dms", "checkouts"],
    queryFn: () => fetchDmsCheckouts(false),
  });
  const isDeptBasedZone =
    selectedZone === "DEPT_部门受控区" || selectedZone === "SUB_摩世勒独立区";
  const activeDocsQuery = useQuery({
    queryKey: [
      "dms",
      "documents",
      "active",
      searchText,
      selectedZone,
      selectedCategory,
      docSortBy,
      docPage,
      docPageSize,
    ],
    queryFn: () =>
      fetchDmsDocuments({
        q: searchText.trim() || undefined,
        root_zone: selectedZone || undefined,
        dept_name:
          selectedCategory && isDeptBasedZone ? selectedCategory : undefined,
        project_subdir:
          selectedCategory && !isDeptBasedZone ? selectedCategory : undefined,
        status: "active",
        sort_by: docSortBy,
        page: docPage,
        page_size: docPageSize,
      }),
  });
  const allActiveDocsQuery = useQuery({
    queryKey: ["dms", "documents", "active-all"],
    queryFn: () => fetchDmsDocuments({ status: "active", page: 1, page_size: 200 }),
  });
  const obsoleteDocsQuery = useQuery({
    queryKey: ["dms", "documents", "obsolete", searchText],
    queryFn: () =>
      fetchDmsDocuments({
        q: searchText.trim() || undefined,
        status: "obsolete",
      }),
  });
  const projectsQuery = useQuery({
    queryKey: ["dms", "projects"],
    queryFn: fetchDmsProjects,
  });
  const projectDocsQuery = useQuery({
    queryKey: ["dms", "project-docs", selectedProjectCode, selectedSubdir],
    queryFn: () =>
      fetchDmsDocuments({
        root_zone: "PROJ_项目交付主库",
        project_code: selectedProjectCode,
        project_subdir: selectedSubdir,
        status: "active",
      }),
    enabled: Boolean(selectedProjectCode),
  });
  const projectCompletenessQuery = useQuery({
    queryKey: ["dms", "project-completeness", selectedProjectCode],
    queryFn: () => fetchDmsProjectCompleteness(selectedProjectCode),
    enabled: Boolean(selectedProjectCode),
  });
  const requestsQuery = useQuery({
    queryKey: ["dms", "requests", reqFilter, reqSearch, reqPage, reqPageSize],
    queryFn: () =>
      fetchDmsRequests(
        reqFilter === "assigned_to_me"
          ? {
              assigned_to_me: true,
              q: reqSearch.trim() || undefined,
              page: reqPage,
              page_size: reqPageSize,
            }
          : {
              status: reqFilter,
              q: reqSearch.trim() || undefined,
              page: reqPage,
              page_size: reqPageSize,
            },
      ),
  });

  const ov = overviewQuery.data;
  const myCheckouts = checkoutsQuery.data?.items ?? [];
  const activeDocs = activeDocsQuery.data?.items ?? [];
  const activeDocsTotal = activeDocsQuery.data?.total ?? activeDocs.length;
  const activeDocsTotalPages = Math.max(1, Math.ceil(activeDocsTotal / docPageSize));
  const allActiveDocs = allActiveDocsQuery.data?.items ?? activeDocs;
  const obsoleteDocs = obsoleteDocsQuery.data?.items ?? [];
  const projects = projectsQuery.data?.items ?? [];
  const requests = requestsQuery.data?.items ?? [];
  const requestsTotal = requestsQuery.data?.total ?? requests.length;
  const requestsTotalPages = Math.max(1, Math.ceil(requestsTotal / reqPageSize));
  const activeDetailReq = useMemo(
    () => (detailReqId ? requests.find((r) => r.id === detailReqId) ?? null : null),
    [detailReqId, requests],
  );

  const activeProject = useMemo(() => {
    if (!projects.length) return null;
    return (
      projects.find((p) => p.project_code === selectedProjectCode) ?? projects[0]
    );
  }, [projects, selectedProjectCode]);

  const effectiveProjectCode = activeProject?.project_code ?? "";
  if (effectiveProjectCode && !selectedProjectCode) {
    setSelectedProjectCode(effectiveProjectCode);
  }

  const pendingTotal =
    (ov?.pending_manager_count ?? 0) + (ov?.pending_controller_count ?? 0);
  const myPendingTotal =
    (ov?.my_pending_manager_count ?? 0) + (ov?.my_pending_controller_count ?? 0);

  const refreshAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["dms"] });
  };

  const openWizard = (
    action: DmsActionType,
    doc: DmsDocumentItem | null = null,
    checkout: DmsDraftCheckoutItem | null = null,
    rootZonePreset?: DmsRootZone,
    projectPreset: DmsWizardProjectPreset | null = null,
  ) => {
    setWizardAction(action);
    setWizardRootZone(rootZonePreset);
    setWizardProjectPreset(projectPreset);
    setWizardDoc(doc);
    setWizardCheckout(checkout);
    setWizardOpen(true);
  };

  const activeZoneMeta = useMemo(
    () => (ov?.zones ?? []).find((z) => z.key === selectedZone) ?? null,
    [ov?.zones, selectedZone],
  );

  const getChecks = (reqId: string) =>
    checksByReq[reqId] ?? {
      naming_ok: true,
      version_ok: true,
      security_ok: true,
    };

  const handleManagerDecide = async (
    req: DmsChangeRequestItem,
    decision: "approve" | "reject",
  ) => {
    setBusyReqId(req.id);
    setBanner(null);
    try {
      const res = await managerDecideDmsRequestApi(req.id, {
        decision,
        comment: commentByReq[req.id] || undefined,
      });
      setBanner({ tone: "success", text: res.message });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "主管审批操作失败",
      });
    } finally {
      setBusyReqId(null);
    }
  };

  const handleControllerDecide = async (
    req: DmsChangeRequestItem,
    decision: "approve" | "reject",
  ) => {
    setBusyReqId(req.id);
    setBanner(null);
    const chk = getChecks(req.id);
    try {
      const res = await controllerDecideDmsRequestApi(req.id, {
        decision,
        comment: commentByReq[req.id] || undefined,
        naming_ok: chk.naming_ok,
        version_ok: chk.version_ok,
        security_ok: chk.security_ok,
      });
      setBanner({ tone: "success", text: res.message });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "文控核验移交失败",
      });
    } finally {
      setBusyReqId(null);
    }
  };

  const handleCancelCheckout = async (coId: string) => {
    try {
      const res = await cancelDmsCheckoutApi(coId);
      setBanner({ tone: "success", text: res.message });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "取消草稿失败",
      });
    }
  };

  const openReassignPanel = (
    req: DmsChangeRequestItem,
    role: "controller" | "manager",
  ) => {
    if (reassignReqId === req.id && reassignTargetRole === role) {
      setReassignReqId(null);
      return;
    }
    setReassignReqId(req.id);
    setReassignTargetRole(role);
    setReassignUserId("");
    setReassignReason("");
  };

  const handleSubmitReassign = async (req: DmsChangeRequestItem) => {
    if (!reassignUserId.trim() || !reassignReason.trim()) return;
    setBusyReqId(req.id);
    setBanner(null);
    try {
      const res = await reassignDmsRequestApi(req.id, {
        target_role: reassignTargetRole,
        target_user_id: reassignUserId.trim(),
        reason: reassignReason.trim(),
      });
      setBanner({ tone: "success", text: res.message });
      setReassignReqId(null);
      setReassignUserId("");
      setReassignReason("");
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "转委派失败",
      });
    } finally {
      setBusyReqId(null);
    }
  };

  const handleWithdrawRequest = async (req: DmsChangeRequestItem) => {
    setBusyReqId(req.id);
    setBanner(null);
    try {
      const res = await withdrawDmsRequestApi(req.id);
      setBanner({ tone: "success", text: res.message });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "撤回申请失败",
      });
    } finally {
      setBusyReqId(null);
    }
  };

  const handleRemindRequest = async (req: DmsChangeRequestItem) => {
    setBusyReqId(req.id);
    setBanner(null);
    try {
      const res = await remindDmsRequestApi(req.id);
      setBanner({ tone: "success", text: res.message });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "发送催办通知失败",
      });
    } finally {
      setBusyReqId(null);
    }
  };

  const [scanningOverdue, setScanningOverdue] = useState(false);
  const handleRunOverdueScan = async () => {
    setScanningOverdue(true);
    setBanner(null);
    try {
      const res = await runDmsOverdueRemindersApi();
      setBanner({
        tone: "success",
        text: `24h 超时未审扫描完成：共检查待审 ${res.scanned_pending} 条，超时 ${res.overdue_found} 条，本次已再次推送钉钉通知 ${res.reminded_count} 条（近 24h 已催跳过 ${res.skipped_recent} 条）。`,
      });
      await refreshAll();
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "触发超时催办扫描失败",
      });
    } finally {
      setScanningOverdue(false);
    }
  };

  const copySmbPath = async (p: string) => {
    try {
      await navigator.clipboard.writeText(p);
      setCopiedSmb(p);
      window.setTimeout(() => setCopiedSmb((cur) => (cur === p ? null : cur)), 1600);
    } catch {
      // ignore
    }
  };

  return (
    <div className="space-y-2.5">
      {/* 第 1 层：单行紧凑顶栏（标题 + 精简状态胶囊 + 全部主操作按钮合并同行，释放首屏空间） */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-lg font-bold tracking-tight">
            群晖 NAS 文控移交与审核中心
          </h1>
          <Badge variant="outline" className="font-mono text-[10px]">
            NAS:{ov?.synology_mode || "mock"} · /home/{ov?.my_nas_username || "..."}
          </Badge>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            size="xs"
            variant="outline"
            onClick={() => navigate("/help?cat=dms")}
            title="打开文控中心完整图文总体使用手册（含全部 8 大流程、角色权限与安全防呆）"
          >
            <BookOpen className="size-3 text-emerald-600" />
            使用手册
          </Button>
          {ov?.is_dms_admin && (
            <Button
              size="xs"
              variant="outline"
              onClick={() => setGovernanceOpen(true)}
            >
              <Settings2 className="size-3 text-primary" />
              治理与人员
            </Button>
          )}
          <Button
            size="xs"
            variant={showCodingRules ? "secondary" : "outline"}
            onClick={() => setShowCodingRules((v) => !v)}
          >
            <Hash className="size-3 text-sky-600" />
            {showCodingRules ? "收起编码规范" : "编码规范"}
          </Button>
          <Button
            size="xs"
            variant={showGuide ? "secondary" : "outline"}
            onClick={() => setShowGuide((v) => !v)}
          >
            <Sparkles className="size-3 text-amber-500" />
            {showGuide ? "收起流程图" : "展开流程图"}
            {showGuide ? (
              <ChevronUp className="size-3" />
            ) : (
              <ChevronDown className="size-3" />
            )}
          </Button>
          {ov?.synology_home_url ? (
            <a
              href={ov.synology_home_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
            >
              <ExternalLink className="size-3 text-sky-600" />
              我的群晖 home
            </a>
          ) : (
            <Button
              size="xs"
              variant="outline"
              disabled
              title="正在读取群晖目录地址"
            >
              <ExternalLink className="size-3 text-muted-foreground" />
              我的群晖 home
            </Button>
          )}
          <Button size="xs" onClick={() => openWizard("publish")}>
            <FilePlus2 className="size-3.5" />
            发起 NAS 移交 / 审批
          </Button>
        </div>
      </div>

      {/* 概览接口异常醒目提示（避免静默白板、按钮无响应） */}
      {overviewQuery.isError && (
        <Alert variant="destructive">
          <AlertTriangle className="size-4" />
          <AlertTitle className="flex flex-wrap items-center justify-between gap-2">
            <span>文控中心初始化数据加载失败</span>
            <Button
              size="xs"
              variant="outline"
              onClick={() => void refreshAll()}
            >
              重新加载
            </Button>
          </AlertTitle>
          <AlertDescription className="text-xs">
            {overviewQuery.error instanceof Error
              ? overviewQuery.error.message
              : "请求 /api/dms/overview 异常"}
            。若刚刚发版升级，请确认生产环境已执行数据库迁移（
            <code>./deploy_prod.sh --db-only</code> 或{" "}
            <code>alembic upgrade head</code>）。
          </AlertDescription>
        </Alert>
      )}

      {/* 第 2 层：超紧凑单行 KPI 钻取条（左右排布消灭空白，总高仅 ~42px，点击直达对应明细） */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {[
          {
            label: "现行唯一有效文档",
            val: ov?.active_documents ?? 0,
            tone: "text-emerald-600",
            hint: "查看正式文件",
            active: currentTab === "formal",
            onClick: () => {
              setSelectedZone("");
              setSelectedCategory("");
              setSearchText("");
              setDocPage(1);
              setSearchParams({}, { replace: true });
              scrollToWorkspace();
            },
          },
          {
            label: "待部门主管审批",
            val: ov?.pending_manager_count ?? 0,
            tone: "text-amber-600",
            hint: "去主管审批",
            active: currentTab === "approvals" && reqFilter === "pending_manager",
            onClick: () => {
              setReqFilter("pending_manager");
              setReqPage(1);
              setSearchParams({ tab: "approvals" }, { replace: true });
              scrollToWorkspace();
            },
          },
          {
            label: "待文控 NAS 移交",
            val: ov?.pending_controller_count ?? 0,
            tone: "text-blue-600",
            hint: "去文控核验",
            active: currentTab === "approvals" && reqFilter === "pending_controller",
            onClick: () => {
              setReqFilter("pending_controller");
              setReqPage(1);
              setSearchParams({ tab: "approvals" }, { replace: true });
              scrollToWorkspace();
            },
          },
          {
            label: "冷库归档历史版",
            val: ov?.archived_versions ?? 0,
            tone: "text-slate-600 dark:text-slate-300",
            hint: "看冷库追溯",
            active: currentTab === "archive",
            onClick: () => {
              setSearchParams({ tab: "archive" }, { replace: true });
              scrollToWorkspace();
            },
          },
          {
            label: "我的待修订草稿",
            val: ov?.my_checked_out_count ?? 0,
            tone: "text-primary",
            hint: myCheckouts.length > 0 ? "传递送审" : "检出修改",
            active: false,
            onClick: () => {
              if (myCheckouts.length > 0) {
                openWizard("upgrade", null, myCheckouts[0]);
              } else {
                openWizard("upgrade");
              }
            },
          },
        ].map((k) => (
          <button
            key={k.label}
            type="button"
            onClick={k.onClick}
            title={`点击钻取：${k.hint}`}
            className={`group flex items-center justify-between gap-2 rounded-lg border bg-card px-3 py-1.5 text-left shadow-2xs transition hover:border-primary/60 hover:bg-primary/[0.02] ${
              k.active ? "border-primary bg-primary/5 ring-1 ring-primary/30" : ""
            }`}
          >
            <div className="min-w-0">
              <div className="truncate text-[11px] font-medium text-foreground">
                {k.label}
              </div>
              <div className="text-[10px] text-primary/75 group-hover:text-primary">
                {k.hint} →
              </div>
            </div>
            <div className={`shrink-0 font-mono text-xl font-bold leading-none ${k.tone}`}>
              {k.val}
            </div>
          </button>
        ))}
      </div>

      {/* 全域 6 大受控区标准编码规范速查表 */}
      {showCodingRules && (
        <Card size="sm" className="border-sky-200 bg-sky-50/40 dark:border-sky-900 dark:bg-sky-950/20">
          <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm text-sky-900 dark:text-sky-200">
              <Hash className="size-4" />
              全公司受控文档标准编码规范（支持自定义编码类型 + 逐级调整 + 一键自动生成 + 另存新份绝不覆盖原文件）
            </CardTitle>
            <div className="flex items-center gap-1.5">
              {ov?.is_dms_admin && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    setGovernanceTab("coding");
                    setGovernanceOpen(true);
                  }}
                >
                  <Settings2 className="size-3 text-primary" />
                  修改编码类型与逐级规则
                </Button>
              )}
              <Button
                size="xs"
                variant="ghost"
                onClick={() => setShowCodingRules(false)}
                title="收起编码规范"
              >
                <X className="size-3.5" />
                收起
              </Button>
            </div>
          </CardHeader>
          <CardContent className="grid gap-2 text-xs md:grid-cols-2 xl:grid-cols-3">
            {overviewQuery.isLoading ? (
              <div className="col-span-full py-4 text-center text-muted-foreground">
                正在加载 6 大受控区标准编码规范...
              </div>
            ) : (ov?.coding_rules ?? []).length === 0 ? (
              <div className="col-span-full py-4 text-center text-rose-600">
                暂未获取到编码规范数据（请确认后端接口与数据库迁移已就绪后点此刷新）。
              </div>
            ) : (
              (ov?.coding_rules ?? []).map((r) => (
                <div key={r.root_zone} className="rounded-lg border bg-background p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{r.label}</span>
                    <Badge variant="outline" className="font-mono text-[10px]">
                      {r.example}
                    </Badge>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-primary">
                    {r.formula}
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                    {r.description}
                  </p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}

      {/* 可视化交互式操作流程图（默认普通员工 Tab；文控/主管专属 Tab + 按本人待办精准提醒） */}
      {showGuide && (
        <DmsProcessGuide
          myNasUsername={ov?.my_nas_username || ""}
          synologyHomeUrl={ov?.synology_home_url}
          myCheckoutCount={myCheckouts.length}
          pendingManagerCount={ov?.my_pending_manager_count ?? 0}
          pendingControllerCount={ov?.my_pending_controller_count ?? 0}
          isControllerOrAdmin={Boolean(
            ov?.is_dms_controller || ov?.is_dms_manager || ov?.is_dms_admin,
          )}
          onStartAction={(act) => openWizard(act)}
          onToggleCodingRules={() => setShowCodingRules((v) => !v)}
          onJumpTab={(t, nextReqFilter) => {
            if (t === "approvals") {
              if (nextReqFilter) {
                setReqFilter(nextReqFilter);
                setReqPage(1);
              } else if (myPendingTotal > 0) {
                setReqFilter("assigned_to_me");
                setReqPage(1);
              }
            }
            // 保持流程图常驻不隐藏（避免用户找不到），通过平滑滚动与高亮外框引导聚焦到目标工作台
            setSearchParams(t === "formal" ? {} : { tab: t }, { replace: true });
            scrollToWorkspace();
          }}
        />
      )}

      {/* 我的待修订草稿条（从正式区检出到个人 home 的修订副本） */}
      {myCheckouts.length > 0 && (
        <Card size="sm" className="border-emerald-300 bg-emerald-50/50 dark:border-emerald-800 dark:bg-emerald-950/20">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm text-emerald-900 dark:text-emerald-200">
              <FileUp className="size-4" />
              我已从正式区检出的待修订草稿（{myCheckouts.length} 份 · 正式区原版照常保留）
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {myCheckouts.map((co) => (
              <div
                key={co.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-background px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">{co.document_title}</span>
                    <Badge variant="secondary" className="font-mono text-[10px]">
                      {co.base_version} → {co.target_version}
                    </Badge>
                  </div>
                  <div className="truncate font-mono text-[11px] text-muted-foreground">
                    我的 home 草稿：{co.draft_nas_path}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <a
                    href={co.synology_open_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                  >
                    <ExternalLink className="size-3" />
                    去群晖修改
                  </a>
                  <Button
                    size="xs"
                    onClick={() => openWizard("upgrade", null, co)}
                  >
                    改完了 · 传递送审
                  </Button>
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => void handleCancelCheckout(co.id)}
                    title="取消检出绑定"
                  >
                    <X className="size-3.5 text-muted-foreground" />
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {banner && (
        <Alert variant={banner.tone === "error" ? "destructive" : "default"} className="relative pr-9">
          {banner.tone === "error" ? (
            <AlertTriangle className="size-4" />
          ) : (
            <CheckCircle2 className="size-4 text-emerald-600" />
          )}
          <AlertTitle>
            {banner.tone === "error" ? "操作提示" : "执行成功"}
          </AlertTitle>
          <AlertDescription className="text-xs">{banner.text}</AlertDescription>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="absolute right-2.5 top-2.5 rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            title="关闭提示条"
          >
            <X className="size-3.5" />
          </button>
        </Alert>
      )}

      {/* 4 大工作台视角 */}
      <div
        ref={workspaceTabsRef}
        className={`scroll-mt-16 rounded-xl transition-all duration-300 ${
          workspaceFlash
            ? "ring-2 ring-amber-400/80 ring-offset-2 ring-offset-background"
            : ""
        }`}
      >
      <Tabs
        value={currentTab}
        onValueChange={(v) => {
          setSearchParams(v === "formal" ? {} : { tab: v }, { replace: true });
        }}
        className="w-full gap-2.5"
      >
        <TabsList className="flex h-auto flex-wrap justify-start gap-1">
          <TabsTrigger value="formal" className="gap-1.5 px-3 py-1.5 text-xs sm:text-sm">
            <ShieldCheck className="size-3.5 text-emerald-600" />
            找正式文件（唯一有效版）
          </TabsTrigger>
          <TabsTrigger value="projects" className="gap-1.5 px-3 py-1.5 text-xs sm:text-sm">
            <FolderKanban className="size-3.5 text-blue-600" />
            按项目找图（5 大标准分区）
          </TabsTrigger>
          <TabsTrigger value="approvals" className="gap-1.5 px-3 py-1.5 text-xs sm:text-sm">
            <ClipboardCheck className="size-3.5 text-amber-600" />
            审核与文控移交台
            {myPendingTotal > 0 ? (
              <Badge variant="destructive" className="ml-0.5 px-1.5 text-[10px]">
                转我 {myPendingTotal}
              </Badge>
            ) : pendingTotal > 0 ? (
              <Badge variant="secondary" className="ml-0.5 px-1.5 text-[10px]">
                {pendingTotal}
              </Badge>
            ) : null}
          </TabsTrigger>
          <TabsTrigger value="archive" className="gap-1.5 px-3 py-1.5 text-xs sm:text-sm">
            <Archive className="size-3.5 text-slate-500" />
            历史归档与作废冷库
          </TabsTrigger>
        </TabsList>

        {/* Tab 1: 找正式文件（全域 6 大受控区导航：窄版紧凑框，去群晖链接紧跟在名称右侧） */}
        <TabsContent value="formal" className="space-y-2">
          {/* 6 大受控区全域导航窄版卡片 */}
          {(ov?.zones ?? []).length > 0 && (
            <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
              {(ov?.zones ?? []).map((z) => {
                const picked = selectedZone === z.key;
                const togglePickZone = () => {
                  setSelectedZone(picked ? "" : z.key);
                  setSelectedCategory("");
                  setDocPage(1);
                };
                return (
                  <div
                    key={z.key}
                    className={`flex flex-col gap-0.5 rounded-lg border px-2.5 py-1.5 text-xs transition ${
                      picked
                        ? "border-primary bg-primary/5 shadow-2xs"
                        : "bg-background hover:border-primary/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={togglePickZone}
                          className="truncate text-left font-semibold text-foreground hover:text-primary"
                          title={`点击筛选「${z.label}」文档`}
                        >
                          {z.label}
                        </button>
                        <a
                          href={z.synology_open_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-sky-600 hover:underline dark:text-sky-400"
                          title={`直达群晖目录：${z.nas_root}`}
                        >
                          <span aria-hidden="true">→</span>
                          <span>去群晖打开目录</span>
                        </a>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          onClick={togglePickZone}
                          title={`查看该区 ${z.doc_count} 份正式文档`}
                        >
                          <Badge
                            variant={picked ? "default" : "secondary"}
                            className="h-5 px-1.5 font-mono text-[10px]"
                          >
                            {z.doc_count} 份
                          </Badge>
                        </button>
                        <Button
                          size="xs"
                          variant="outline"
                          className="h-5 px-1.5 text-[10px]"
                          onClick={() =>
                            openWizard(
                              z.key === "AI_知识语料库" ? "to_ai" : "publish",
                              null,
                              null,
                              z.key,
                            )
                          }
                          title={`向「${z.label}」发起移交`}
                        >
                          <FilePlus2 className="size-2.5" />
                          移交
                        </Button>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={togglePickZone}
                      className="truncate text-left text-[10px] text-muted-foreground hover:text-foreground"
                      title={`${z.description}（${z.nas_root}）`}
                    >
                      {z.description} · <span className="font-mono">{z.nas_root}</span>
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          {/* 搜索框 + 排序 + 表格/卡片视图切换 + 分区筛选条 */}
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="relative min-w-[260px] flex-1 max-w-md">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
                <Input
                  className="h-9 pl-8 text-xs"
                  placeholder="输入制度名 / 部门名 / 项目号 / 图号秒搜全域唯一最新版..."
                  value={searchText}
                  onChange={(e) => {
                    setSearchText(e.target.value);
                    setDocPage(1);
                  }}
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  value={docSortBy}
                  onChange={(e) => {
                    setDocSortBy(e.target.value as DmsDocSortBy);
                    setDocPage(1);
                  }}
                  title="排序方式"
                >
                  <option value="updated_desc">按更新时间倒序（最新在前）</option>
                  <option value="effective_desc">按生效日期倒序</option>
                  <option value="updated_asc">按更新时间正序（最早在前）</option>
                  <option value="doc_code_asc">按文档编码升序</option>
                </select>
                <div className="inline-flex rounded-lg border bg-background p-0.5">
                  <button
                    type="button"
                    onClick={() => setDocViewMode("table")}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                      docViewMode === "table"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <List className="size-3.5" />
                    表格
                  </button>
                  <button
                    type="button"
                    onClick={() => setDocViewMode("card")}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                      docViewMode === "card"
                        ? "bg-primary text-primary-foreground"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <LayoutGrid className="size-3.5" />
                    卡片
                  </button>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {ZONE_TILES.map((z) => {
                const cnt = z.key
                  ? ov?.zone_counts?.[z.key] ?? 0
                  : ov?.active_documents ?? 0;
                return (
                  <Button
                    key={z.key || "all"}
                    size="xs"
                    variant={selectedZone === z.key ? "default" : "outline"}
                    onClick={() => {
                      setSelectedZone(z.key);
                      setSelectedCategory("");
                      setDocPage(1);
                    }}
                  >
                    {z.label} ({cnt})
                  </Button>
                );
              })}
            </div>
          </div>

          {/* 选中某个分区时，展开该分区的标准二级分类 / 部门筛选条 */}
          {activeZoneMeta && activeZoneMeta.categories.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 rounded-xl border bg-muted/20 px-3 py-2 text-xs">
              <span className="font-semibold text-muted-foreground">
                {activeZoneMeta.label} ·{" "}
                {isDeptBasedZone ? "按部门筛选" : "按标准分类筛选"}：
              </span>
              <Button
                size="xs"
                variant={!selectedCategory ? "default" : "outline"}
                onClick={() => {
                  setSelectedCategory("");
                  setDocPage(1);
                }}
              >
                全部
              </Button>
              {activeZoneMeta.categories.map((cat) => (
                <Button
                  key={cat}
                  size="xs"
                  variant={selectedCategory === cat ? "default" : "outline"}
                  onClick={() => {
                    setSelectedCategory(selectedCategory === cat ? "" : cat);
                    setDocPage(1);
                  }}
                >
                  {cat}
                </Button>
              ))}
            </div>
          )}

          {activeDocs.length === 0 ? (
            <Card>
              <CardContent className="flex flex-col items-center justify-center gap-2 py-12 text-center text-xs text-muted-foreground">
                <FileText className="size-9 opacity-50" />
                <p className="text-sm font-medium text-foreground">
                  当前条件下暂无正式受控文档
                </p>
                <p>
                  点击右上角「发起 NAS 移交 / 审批」，从您的群晖 home 目录选文件校验后提交审批即可上架此处。
                </p>
                <Button
                  size="sm"
                  className="mt-1"
                  onClick={() => openWizard("publish")}
                >
                  <FilePlus2 className="size-4" />
                  从我的 home 选稿发起首份发布
                </Button>
              </CardContent>
            </Card>
          ) : docViewMode === "table" ? (
            <div className="overflow-x-auto rounded-xl border bg-background">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="border-b bg-muted/40 text-[11px] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5 font-semibold">文档编码 & 名称</th>
                    <th className="px-3 py-2.5 font-semibold">受控区 / 分类</th>
                    <th className="px-3 py-2.5 font-semibold">版本</th>
                    <th className="px-3 py-2.5 font-semibold">文控签发</th>
                    <th className="px-3 py-2.5 font-semibold">更新时间 / 生效日</th>
                    <th className="px-3 py-2.5 text-right font-semibold">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {activeDocs.map((doc) => (
                    <tr key={doc.id} className="hover:bg-muted/25">
                      <td className="max-w-[360px] px-3 py-2.5">
                        <button
                          type="button"
                          onClick={() => setDetailDocId(doc.id)}
                          className="block w-full text-left"
                        >
                          <div className="truncate font-semibold text-foreground hover:text-primary">
                            {doc.title}
                          </div>
                          <div className="mt-0.5 flex items-center gap-2 font-mono text-[11px]">
                            <span className="font-semibold text-primary">{doc.doc_code}</span>
                            <span className="truncate text-[10px] text-muted-foreground">
                              {doc.file_name}
                            </span>
                          </div>
                        </button>
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="flex flex-wrap gap-1">
                          <Badge variant="outline" className="text-[10px]">
                            {doc.root_zone.replace(/^[A-Z]+_/, "")}
                          </Badge>
                          {doc.dept_name &&
                            (doc.root_zone === "DEPT_部门受控区" ||
                              doc.root_zone === "SUB_摩世勒独立区") && (
                              <Badge variant="secondary" className="text-[10px]">
                                {doc.dept_name}
                              </Badge>
                            )}
                          {doc.project_code && (
                            <Badge variant="secondary" className="font-mono text-[10px]">
                              {doc.project_code}
                            </Badge>
                          )}
                          {doc.project_subdir && (
                            <Badge variant="outline" className="text-[10px]">
                              {doc.project_subdir}
                            </Badge>
                          )}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5">
                        <div className="flex items-center gap-1.5">
                          <Badge className="bg-emerald-600 font-mono text-[10px] text-white">
                            {doc.current_version}
                          </Badge>
                          {doc.version_count > 1 && (
                            <span className="text-[10px] text-sky-700 dark:text-sky-300">
                              共{doc.version_count}版
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-muted-foreground">
                        {doc.controller_name || "—"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-muted-foreground">
                        <div>{(doc.updated_at || doc.effective_at).replace("T", " ").slice(0, 16)}</div>
                        <div className="text-[10px] opacity-75">
                          生效 {doc.effective_at.slice(0, 10)}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right">
                        <div className="inline-flex items-center gap-1">
                          <a
                            href={doc.synology_open_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                          >
                            <ExternalLink className="size-3" />
                            去群晖查看
                          </a>
                          <Button
                            size="xs"
                            variant="outline"
                            onClick={() => setDetailDocId(doc.id)}
                            title="查看版本链、检出修订草稿、改编码或创建受控外发链接"
                          >
                            <History className="size-3 text-primary" />
                            升版 / 外发
                          </Button>
                          {doc.root_zone !== "AI_知识语料库" && (
                            <Button
                              size="xs"
                              variant="outline"
                              className="border-emerald-300 text-emerald-700 hover:bg-emerald-50 dark:border-emerald-800 dark:text-emerald-300"
                              onClick={() => openWizard("to_ai", doc)}
                              title="移交脱敏副本至 AI 知识语料库"
                            >
                              <Bot className="size-3" />
                              转 AI
                            </Button>
                          )}
                          <Button
                            size="xs"
                            variant="outline"
                            className="border-rose-300 text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-300"
                            onClick={() => openWizard("obsolete", doc)}
                            title="申请作废并移入历史归档冷库（部门主管必审）"
                          >
                            <Archive className="size-3" />
                            作废
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {activeDocs.map((doc) => (
                <Card
                  key={doc.id}
                  size="sm"
                  className="flex flex-col justify-between transition hover:border-primary/50"
                >
                  <CardHeader className="pb-2">
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => setDetailDocId(doc.id)}
                        className="min-w-0 text-left"
                      >
                        <div className="truncate text-sm font-semibold hover:text-primary">
                          {doc.title}
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[11px] text-primary">
                          {doc.doc_code}
                        </div>
                        <div className="truncate font-mono text-[10px] text-muted-foreground">
                          {doc.file_name}
                        </div>
                      </button>
                      <Badge className="shrink-0 bg-emerald-600 font-mono text-[11px] text-white">
                        {doc.current_version}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2.5 text-xs">
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      <Badge variant="outline">{doc.root_zone.replace(/^[A-Z]+_/, "")}</Badge>
                      {doc.dept_name &&
                        (doc.root_zone === "DEPT_部门受控区" ||
                          doc.root_zone === "SUB_摩世勒独立区") && (
                          <Badge variant="secondary">{doc.dept_name}</Badge>
                        )}
                      {doc.project_code && (
                        <Badge variant="secondary" className="font-mono">
                          {doc.project_code}
                        </Badge>
                      )}
                      {doc.project_subdir && (
                        <Badge variant="outline">{doc.project_subdir}</Badge>
                      )}
                      {doc.version_count > 1 && (
                        <Badge variant="outline" className="text-sky-700 dark:text-sky-300">
                          共 {doc.version_count} 版可追溯
                        </Badge>
                      )}
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span>文控签发：{doc.controller_name || "—"}</span>
                      <span>生效：{doc.effective_at.slice(0, 10)}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 border-t pt-2">
                      <a
                        href={doc.synology_open_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                      >
                        <ExternalLink className="size-3" />
                        去群晖查看
                      </a>
                      <Button
                        size="xs"
                        variant="outline"
                        onClick={() => setDetailDocId(doc.id)}
                      >
                        <History className="size-3 text-primary" />
                        升版 / 外发
                      </Button>
                      {doc.root_zone !== "AI_知识语料库" && (
                        <Button
                          size="xs"
                          variant="outline"
                          className="border-emerald-300 text-emerald-700 hover:bg-emerald-50 dark:border-emerald-800 dark:text-emerald-300"
                          onClick={() => openWizard("to_ai", doc)}
                          title="移交脱敏副本至 AI 知识语料库"
                        >
                          <Bot className="size-3" />
                          转 AI
                        </Button>
                      )}
                      <Button
                        size="xs"
                        variant="outline"
                        className="border-rose-300 text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-300"
                        onClick={() => openWizard("obsolete", doc)}
                        title="申请作废并移入历史归档冷库"
                      >
                        <Archive className="size-3" />
                        作废
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}

          {/* 服务端分页栏 */}
          {activeDocsTotal > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-muted/15 px-3 py-2 text-xs">
              <div className="text-muted-foreground">
                共 <strong className="font-mono text-foreground">{activeDocsTotal}</strong> 份正式受控文档 · 第{" "}
                <strong className="font-mono text-foreground">{docPage}</strong> / {activeDocsTotalPages} 页
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  className="h-7 rounded-md border border-input bg-background px-2 text-xs"
                  value={docPageSize}
                  onChange={(e) => {
                    setDocPageSize(Number(e.target.value));
                    setDocPage(1);
                  }}
                >
                  {[10, 20, 50, 100].map((sz) => (
                    <option key={sz} value={sz}>
                      每页 {sz} 条
                    </option>
                  ))}
                </select>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={docPage <= 1}
                  onClick={() => setDocPage((p) => Math.max(1, p - 1))}
                >
                  上一页
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={docPage >= activeDocsTotalPages}
                  onClick={() =>
                    setDocPage((p) => Math.min(activeDocsTotalPages, p + 1))
                  }
                >
                  下一页
                </Button>
              </div>
            </div>
          )}
        </TabsContent>

        {/* Tab 2: 按项目找图（5 大标准分区 · 按群晖实际目录与已归档项目展示） */}
        <TabsContent value="projects" className="space-y-3">
          {/* 极简 1 行本页使用指引 */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/60 px-3.5 py-2 text-xs text-sky-950 dark:border-sky-900 dark:bg-sky-950/25 dark:text-sky-200">
            <span>
              <strong>本页怎么用：</strong>
              ① 左侧搜/选群晖实际存在的项目 → ② 点下方 5 大分区直接找图或去群晖打开 → ③ 缺文件点 <strong>「向本分区发起移交」</strong> 即可补传。
            </span>
            <Button
              size="xs"
              onClick={() => openWizard("publish", null, null, "PROJ_项目交付主库")}
            >
              <FilePlus2 className="size-3.5" />
              向新/已有项目发起移交
            </Button>
          </div>

          {projects.length === 0 ? (
            <Card>
              <CardContent className="space-y-3 py-10 text-center text-xs">
                <div className="font-medium text-foreground">
                  当前群晖「项目交付主库」下暂未发现真实项目目录，也尚无已归档项目文档。
                </div>
                <p className="text-muted-foreground">
                  本列表已严格按<strong>群晖实际目录 + 已归档项目文档</strong>实时读取，不再展示无关占位项目。
                </p>
                <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                  <Button
                    size="sm"
                    onClick={() => openWizard("publish", null, null, "PROJ_项目交付主库")}
                  >
                    <FilePlus2 className="size-3.5" />
                    发起首个项目文件移交
                  </Button>
                  {ov?.zones.find((z) => z.key === "PROJ_项目交付主库")?.synology_open_url && (
                    <a
                      href={ov.zones.find((z) => z.key === "PROJ_项目交付主库")!.synology_open_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-8 items-center gap-1.5 rounded-md border bg-background px-3 text-xs font-medium hover:bg-muted"
                    >
                      <ExternalLink className="size-3.5" />
                      在群晖查看项目主库目录
                    </a>
                  )}
                </div>
              </CardContent>
            </Card>
          ) : (() => {
            const q = projectSearch.trim().toLowerCase();
            const filteredProjects = projects.filter((p) =>
              !q
                ? true
                : p.project_code.toLowerCase().includes(q) ||
                  p.project_name.toLowerCase().includes(q) ||
                  p.business_line.toLowerCase().includes(q),
            );
            return (
            <div className="grid gap-4 lg:grid-cols-4">
              <div className="space-y-2 lg:col-span-1">
                <div className="text-xs font-semibold text-muted-foreground">
                  真实项目列表 ({filteredProjects.length}/{projects.length})
                </div>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
                  <Input
                    className="h-8 pl-8 pr-7 text-xs"
                    placeholder="搜项目号 / 项目名 / 业务线..."
                    value={projectSearch}
                    onChange={(e) => setProjectSearch(e.target.value)}
                  />
                  {projectSearch && (
                    <button
                      type="button"
                      onClick={() => setProjectSearch("")}
                      className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
                    >
                      <X className="size-3.5" />
                    </button>
                  )}
                </div>
                <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-1">
                  {filteredProjects.length === 0 ? (
                    <div className="rounded-xl border border-dashed py-6 text-center text-[11px] text-muted-foreground">
                      未找到匹配「{projectSearch}」的项目
                    </div>
                  ) : filteredProjects.map((p) => {
                    const selected = p.project_code === effectiveProjectCode;
                    return (
                      <button
                        key={p.project_code}
                        type="button"
                        onClick={() => setSelectedProjectCode(p.project_code)}
                        className={`flex w-full items-center justify-between gap-2 rounded-xl border px-3 py-2.5 text-left text-xs transition ${
                          selected
                            ? "border-primary bg-primary/10"
                            : "bg-background hover:bg-muted/30"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="truncate font-mono font-semibold">
                            {p.project_code}
                          </div>
                          {p.project_name && p.project_name !== p.project_code && (
                            <div className="truncate text-[11px] text-muted-foreground">
                              {p.project_name}
                            </div>
                          )}
                          <div className="mt-1 flex flex-wrap items-center gap-1 text-[10px] text-muted-foreground">
                            <span className="rounded bg-muted px-1.5 py-0.5">
                              {p.business_line}
                            </span>
                            {(p.required_total ?? 0) > 0 && (
                              <span
                                className={`rounded px-1.5 py-0.5 font-medium ${
                                  (p.completion_rate ?? 0) >= 100
                                    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                                    : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                                }`}
                              >
                                齐套 {p.required_met ?? 0}/{p.required_total ?? 0}
                              </span>
                            )}
                          </div>
                        </div>
                        <Badge variant="secondary" title="已归档受控文件数">
                          {p.total_active_docs} 份
                        </Badge>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-3 lg:col-span-3">
                {activeProject && (
                  <Card size="sm">
                    <CardHeader className="pb-2">
                      <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-bold">
                            {activeProject.project_code}
                          </span>
                          {activeProject.project_name &&
                            activeProject.project_name !== activeProject.project_code && (
                              <span className="font-normal text-muted-foreground">
                                · {activeProject.project_name}
                              </span>
                            )}
                          <Badge variant="outline">{activeProject.business_line}</Badge>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            size="xs"
                            onClick={() =>
                              openWizard("publish", null, null, "PROJ_项目交付主库", {
                                business_line: activeProject.business_line,
                                project_code: activeProject.project_code,
                                project_name: activeProject.project_name,
                                project_subdir: selectedSubdir,
                              })
                            }
                          >
                            <FilePlus2 className="size-3.5" />
                            向本项目发起移交
                          </Button>
                          <a
                            href={activeProject.synology_folder_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                          >
                            <ExternalLink className="size-3" />
                            在群晖打开项目目录
                          </a>
                        </div>
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3 text-xs">
                      {/* 1. 主操作区优先：5 大标准分区找图标签 */}
                      <div className="space-y-1.5">
                        <div className="text-[11px] font-semibold text-muted-foreground">
                          点选下方 5 大标准分区查看已归档图纸与文件：
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {DMS_PROJECT_SUBDIRS.map((sub) => {
                            const cnt = activeProject.subdir_counts[sub] ?? 0;
                            return (
                              <Button
                                key={sub}
                                size="xs"
                                variant={selectedSubdir === sub ? "default" : "outline"}
                                onClick={() => setSelectedSubdir(sub)}
                              >
                                {sub} ({cnt})
                              </Button>
                            );
                          })}
                        </div>
                      </div>

                      {selectedSubdir === "工程源图_CAD与SW" && (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50/60 px-3 py-2 text-[11px] dark:border-amber-800 dark:bg-amber-950/25">
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-1.5 font-semibold text-amber-900 dark:text-amber-200">
                              <FolderOpen className="size-3.5" />
                              工程原图受控归档区（须经文控评审移交入库 · 严禁直接对外转发，外发请使用 PDF 发布版）
                            </div>
                            <div className="font-mono text-[10px] text-muted-foreground">
                              万兆 SMB 路径：{activeProject.smb_source_hint}
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Button
                              size="xs"
                              variant="outline"
                              onClick={() =>
                                void copySmbPath(activeProject.smb_source_hint)
                              }
                            >
                              {copiedSmb === activeProject.smb_source_hint ? (
                                <Check className="size-3 text-emerald-500" />
                              ) : (
                                <Copy className="size-3" />
                              )}
                              复制 SMB 路径
                            </Button>
                            <Button
                              size="xs"
                              onClick={() =>
                                openWizard("publish", null, null, "PROJ_项目交付主库", {
                                  business_line: activeProject.business_line,
                                  project_code: activeProject.project_code,
                                  project_name: activeProject.project_name,
                                  project_subdir: "工程源图_CAD与SW",
                                })
                              }
                            >
                              <FilePlus2 className="size-3" />
                              移交工程原图评审
                            </Button>
                          </div>
                        </div>
                      )}

                      {(projectDocsQuery.data?.items ?? []).length === 0 ? (
                        <div className="space-y-2.5 rounded-xl border border-dashed bg-muted/10 py-8 text-center">
                          <div className="text-xs font-medium text-muted-foreground">
                            项目 <strong className="font-mono text-foreground">{activeProject.project_code}</strong> 的「{selectedSubdir}」分区下暂无已通过文控归档的正式文件。
                          </div>
                          <div className="flex flex-wrap items-center justify-center gap-2">
                            <Button
                              size="xs"
                              onClick={() =>
                                openWizard("publish", null, null, "PROJ_项目交付主库", {
                                  business_line: activeProject.business_line,
                                  project_code: activeProject.project_code,
                                  project_name: activeProject.project_name,
                                  project_subdir: selectedSubdir,
                                })
                              }
                            >
                              <FilePlus2 className="size-3.5" />
                              向「{selectedSubdir}」发起移交
                            </Button>
                            <a
                              href={activeProject.synology_folder_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                            >
                              <ExternalLink className="size-3" />
                              直接去群晖查看该项目文件夹
                            </a>
                          </div>
                        </div>
                      ) : (
                        <div className="divide-y rounded-xl border">
                          {(projectDocsQuery.data?.items ?? []).map((doc) => (
                            <div
                              key={doc.id}
                              className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 hover:bg-muted/20"
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <span className="font-medium">{doc.title}</span>
                                  <Badge className="bg-emerald-600 font-mono text-[10px] text-white">
                                    {doc.current_version}
                                  </Badge>
                                  {selectedSubdir === "工程源图_CAD与SW" && (
                                    <Badge
                                      variant="outline"
                                      className="border-amber-400 text-[10px] text-amber-800 dark:text-amber-300"
                                    >
                                      原图禁外发 · 外发用 PDF
                                    </Badge>
                                  )}
                                </div>
                                <div className="font-mono text-[11px] text-muted-foreground">
                                  {doc.file_name} · 生效 {doc.effective_at.slice(0, 10)}
                                </div>
                              </div>
                              <div className="flex items-center gap-1.5">
                                <a
                                  href={doc.synology_open_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                                >
                                  <ExternalLink className="size-3" />
                                  去群晖查看
                                </a>
                                <Button
                                  size="xs"
                                  variant="outline"
                                  onClick={() => setDetailDocId(doc.id)}
                                >
                                  <History className="size-3 text-primary" />
                                  升版 / 外发
                                </Button>
                                <Button
                                  size="xs"
                                  variant="outline"
                                  className="border-rose-300 text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-300"
                                  onClick={() => openWizard("obsolete", doc)}
                                >
                                  <Archive className="size-3" />
                                  作废
                                </Button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {/* 2. 项目文档完备性检查：默认清爽收起为 1 行进度条，按需展开缺项清单补交，不再霸屏 */}
                      {projectCompletenessQuery.data && (() => {
                        const comp = projectCompletenessQuery.data;
                        const missingCount = comp.items.filter(
                          (it) => !it.satisfied && it.is_required,
                        ).length;
                        return (
                        <div className="space-y-2 rounded-xl border bg-muted/15 p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-semibold text-foreground">
                                项目资料齐套检查（辅助）
                              </span>
                              <Badge
                                variant={comp.is_complete ? "default" : "outline"}
                                className={
                                  comp.is_complete
                                    ? "bg-emerald-600 text-white"
                                    : "border-amber-400 text-amber-800 dark:text-amber-300"
                                }
                              >
                                必齐 {comp.required_met}/{comp.required_total}（{comp.completion_rate}%）
                              </Badge>
                              <div className="hidden h-2 w-24 overflow-hidden rounded-full bg-muted sm:block">
                                <div
                                  className={`h-full transition-all ${
                                    comp.is_complete ? "bg-emerald-600" : "bg-amber-500"
                                  }`}
                                  style={{ width: `${Math.min(100, comp.completion_rate)}%` }}
                                />
                              </div>
                              {missingCount > 0 && !showProjectCompleteness && (
                                <span className="text-[11px] text-muted-foreground">
                                  还缺 {missingCount} 项必齐资料
                                </span>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Button
                                size="xs"
                                variant="outline"
                                onClick={() => setShowProjectCompleteness((v) => !v)}
                              >
                                {showProjectCompleteness ? (
                                  <>
                                    <ChevronUp className="size-3.5" />
                                    收起齐套清单
                                  </>
                                ) : (
                                  <>
                                    <ChevronDown className="size-3.5" />
                                    展开齐套清单并补交 ({comp.items.length}项)
                                  </>
                                )}
                              </Button>
                              {ov?.is_dms_admin && (
                                <Button
                                  size="xs"
                                  variant="outline"
                                  onClick={() => {
                                    setGovernanceTab("completeness");
                                    setGovernanceOpen(true);
                                  }}
                                >
                                  <Settings2 className="size-3" />
                                  设定标准
                                </Button>
                              )}
                            </div>
                          </div>
                          {showProjectCompleteness && (
                            <div className="grid gap-1.5 pt-1 sm:grid-cols-2">
                              {comp.items.map((item) => (
                                <div
                                  key={item.rule_code}
                                  className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 ${
                                    item.satisfied
                                      ? "border-emerald-200 bg-emerald-50/50 dark:border-emerald-900 dark:bg-emerald-950/20"
                                      : item.is_required
                                        ? "border-amber-200 bg-amber-50/40 dark:border-amber-900 dark:bg-amber-950/20"
                                        : "bg-background"
                                  }`}
                                >
                                  <div className="min-w-0">
                                    <div className="flex items-center gap-1.5">
                                      <span
                                        className={`inline-block size-2 shrink-0 rounded-full ${
                                          item.satisfied
                                            ? "bg-emerald-600"
                                            : item.is_required
                                              ? "bg-amber-500"
                                              : "bg-slate-400"
                                        }`}
                                      />
                                      <span className="truncate font-medium">
                                        {item.name}
                                      </span>
                                      <Badge
                                        variant="outline"
                                        className="px-1 py-0 text-[9px]"
                                      >
                                        {item.is_required ? "必齐" : "建议"}
                                      </Badge>
                                    </div>
                                    <div className="mt-0.5 truncate text-[10px] text-muted-foreground">
                                      {item.project_subdir} · 已归档 {item.matched_count}/{item.min_count} 份
                                    </div>
                                  </div>
                                  {item.satisfied ? (
                                    <Badge
                                      variant="outline"
                                      className="shrink-0 border-emerald-300 text-[10px] text-emerald-700 dark:border-emerald-800 dark:text-emerald-300"
                                    >
                                      已齐
                                    </Badge>
                                  ) : (
                                    <Button
                                      size="xs"
                                      variant={item.is_required ? "default" : "outline"}
                                      className="shrink-0"
                                      onClick={() =>
                                        openWizard("publish", null, null, "PROJ_项目交付主库", {
                                          business_line: activeProject.business_line,
                                          project_code: activeProject.project_code,
                                          project_name: activeProject.project_name,
                                          project_subdir: item.project_subdir,
                                        })
                                      }
                                    >
                                      去补交 →
                                    </Button>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                        );
                      })()}
                    </CardContent>
                  </Card>
                )}
              </div>
            </div>
            );
          })()}
        </TabsContent>

        {/* Tab 3: 审核与文控移交台（紧凑表格只展示基本字段 + 明显明确的操作按钮 + 右侧审批抽屉） */}
        <TabsContent value="approvals" className="space-y-3">
          <div ref={approvalsSectionRef} className="scroll-mt-4 space-y-3">
            {/* 醒目审批操作指引横幅：让任何人一眼明白去哪点审核/转委派/撤回 */}
            {((ov?.pending_manager_count ?? 0) + (ov?.pending_controller_count ?? 0) > 0) && (
              <div
                className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
                  myPendingTotal > 0
                    ? "border-amber-300 bg-amber-50/80 text-amber-950 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200"
                    : "border-sky-200 bg-sky-50/70 text-sky-950 dark:border-sky-900 dark:bg-sky-950/25 dark:text-sky-200"
                }`}
              >
                <div className="flex items-center gap-2">
                  <ClipboardCheck className="size-4 shrink-0 text-amber-600" />
                  {myPendingTotal > 0 ? (
                    <span>
                      <strong>您有 {myPendingTotal} 条待本人审核工单：</strong>
                      请点击下方对应行右侧橙色 <strong>「去审核」</strong> 按钮，打开审批面板勾选核验并点击「通过」或「退回」。
                    </span>
                  ) : ov?.is_dms_admin ? (
                    <div className="space-y-0.5">
                      <div>
                        <strong>
                          当前有 {(ov?.pending_manager_count ?? 0) + (ov?.pending_controller_count ?? 0)} 条待审工单（指派给其他主管/文控，未直接转给您）：
                        </strong>
                        系统每 <strong>{ov?.overdue_reminder_hours ?? 24} 小时</strong>自动再次推送钉钉催办；管理员可点右侧 <strong>「催办」</strong> 或 <strong>「转委派 / 代审」</strong>。
                      </div>
                      {(ov?.pending_summary ?? []).length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="font-semibold text-foreground">当前卡在谁手里：</span>
                          {(ov?.pending_summary ?? []).map((ps) => (
                            <span
                              key={ps.id}
                              className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 ${
                                ps.is_overdue_24h
                                  ? "border-rose-300 bg-rose-50 font-semibold text-rose-800 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200"
                                  : "bg-background text-foreground"
                              }`}
                            >
                              <span>{ps.assignee_name}</span>
                              <span className="text-muted-foreground">
                                ({ps.status === "pending_manager" ? "待主管" : "待文控"} · 已等 {ps.waiting_hours.toFixed(1)}h)
                              </span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <span>
                      <strong>
                        当前有 {(ov?.pending_manager_count ?? 0) + (ov?.pending_controller_count ?? 0)} 条待审工单：
                      </strong>
                      正等待指定主管/文控审核；本人发起的待审单可直接点击右侧 <strong>「改派」</strong> 或 <strong>「撤回」</strong>。
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {ov?.is_dms_admin && (
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={scanningOverdue}
                      onClick={() => void handleRunOverdueScan()}
                      title="立即检查所有超过 24 小时未审核的工单并再次推送钉钉通知"
                    >
                      <BellRing className="size-3 text-amber-600" />
                      {scanningOverdue ? "扫描中..." : "立即催办 24h 超时单"}
                    </Button>
                  )}
                  {myPendingTotal > 0 && reqFilter !== "assigned_to_me" && (
                    <Button
                      size="xs"
                      className="bg-amber-600 text-white hover:bg-amber-700"
                      onClick={() => {
                        setReqFilter("assigned_to_me");
                        setReqPage(1);
                      }}
                    >
                      只看转给我的待办 ({myPendingTotal})
                    </Button>
                  )}
                </div>
              </div>
            )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {[
                {
                  key: "assigned_to_me",
                  label: `转给我的待办 (${myPendingTotal})`,
                },
                { key: "all", label: "全部工单" },
                {
                  key: "pending_controller",
                  label: `待文控核验 (${ov?.pending_controller_count ?? 0})`,
                },
                {
                  key: "pending_manager",
                  label: `待主管审批 (${ov?.pending_manager_count ?? 0})`,
                },
                { key: "executed", label: "NAS 移交已完成" },
                { key: "rejected", label: "已退回" },
                { key: "withdrawn", label: "已撤回" },
              ].map((f) => (
                <Button
                  key={f.key}
                  size="xs"
                  variant={reqFilter === f.key ? "default" : "outline"}
                  onClick={() => {
                    setReqFilter(f.key);
                    setReqPage(1);
                  }}
                >
                  {f.label}
                </Button>
              ))}
            </div>
            <div className="relative w-64">
              <Search className="pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
              <Input
                className="h-8 pl-8 pr-7 text-xs"
                placeholder="搜单号 / 编码 / 文档名 / 发起人..."
                value={reqSearch}
                onChange={(e) => {
                  setReqSearch(e.target.value);
                  setReqPage(1);
                }}
              />
              {reqSearch && (
                <button
                  type="button"
                  onClick={() => {
                    setReqSearch("");
                    setReqPage(1);
                  }}
                  className="absolute right-2 top-2 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>
          </div>

          {requestsQuery.isError ? (
            <Alert variant="destructive">
              <AlertTriangle className="size-4" />
              <AlertTitle className="flex flex-wrap items-center justify-between gap-2">
                <span>审批工单列表加载失败</span>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => void requestsQuery.refetch()}
                >
                  重新加载
                </Button>
              </AlertTitle>
              <AlertDescription className="text-xs">
                {requestsQuery.error instanceof Error
                  ? requestsQuery.error.message
                  : "请求 /api/dms/requests 异常，请检查后端服务状态或点击重新加载。"}
              </AlertDescription>
            </Alert>
          ) : requestsQuery.isLoading ? (
            <Card>
              <CardContent className="py-10 text-center text-xs text-muted-foreground">
                正在加载审批工单列表...
              </CardContent>
            </Card>
          ) : requests.length === 0 ? (
            <Card>
              <CardContent className="space-y-2.5 py-8 text-center text-xs text-muted-foreground">
                <div>当前筛选条件（{reqFilter}）下暂无文控移交审核单。</div>
                {((ov?.pending_manager_count ?? 0) + (ov?.pending_controller_count ?? 0) > 0) && (
                  <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                    <Button
                      size="xs"
                      onClick={() => {
                        setReqFilter("all");
                        setReqSearch("");
                        setReqPage(1);
                      }}
                    >
                      切换查看「全部工单」
                    </Button>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => void refreshAll()}
                    >
                      刷新最新数据
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : (
            <div className="overflow-x-auto rounded-xl border bg-background">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="border-b bg-muted/40 text-[11px] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5 font-semibold">单号 / 类型</th>
                    <th className="px-3 py-2.5 font-semibold">文档编码 & 名称 / 版本</th>
                    <th className="px-3 py-2.5 font-semibold">发起人</th>
                    <th className="px-3 py-2.5 font-semibold">审批人</th>
                    <th className="px-3 py-2.5 font-semibold">状态</th>
                    <th className="px-3 py-2.5 font-semibold">提交时间</th>
                    <th className="px-3 py-2.5 text-right font-semibold">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {requests.map((req) => {
                    const badgeMeta = ACTION_BADGE[req.action_type] ?? {
                      label: req.action_type,
                      tone: "bg-muted text-foreground",
                    };
                    const myUid = String(user?.id || "");
                    const isAdmin = Boolean(ov?.is_dms_admin);
                    const isApplicant = req.applicant_id === myUid;
                    const isPending =
                      req.status === "pending_manager" ||
                      req.status === "pending_controller";
                    const isMyTurn =
                      (req.status === "pending_manager" && req.manager_id === myUid) ||
                      (req.status === "pending_controller" && req.controller_id === myUid);
                    const openUrl =
                      req.status === "executed"
                        ? req.synology_target_url || req.synology_inbox_url
                        : req.synology_inbox_url || req.synology_target_url;
                    const currentApprover =
                      req.status === "pending_manager"
                        ? `主管：${req.manager_name || "未指定"}`
                        : `文控：${req.controller_name || "未指定"}`;
                    return (
                      <tr
                        key={req.id}
                        onClick={() => setDetailReqId(req.id)}
                        className={`cursor-pointer transition hover:bg-muted/30 ${
                          isMyTurn ? "bg-amber-50/40 dark:bg-amber-950/15" : ""
                        }`}
                      >
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <div className="flex items-center gap-1.5">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${badgeMeta.tone}`}
                            >
                              {badgeMeta.label}
                            </span>
                            <code className="font-mono text-[11px] text-muted-foreground">
                              {req.req_no}
                            </code>
                          </div>
                        </td>
                        <td className="max-w-[320px] px-3 py-2.5">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-semibold text-foreground">
                              {req.title}
                            </span>
                            <Badge variant="secondary" className="shrink-0 font-mono text-[10px]">
                              {req.current_version && req.action_type === "upgrade"
                                ? `${req.current_version}→${req.proposed_version}`
                                : req.proposed_version}
                            </Badge>
                          </div>
                          {req.doc_code && (
                            <div className="mt-0.5 font-mono text-[11px] text-primary">
                              {req.doc_code}
                            </div>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 text-foreground">
                          {req.applicant_name}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <div className="flex items-center gap-1">
                            <span>{currentApprover}</span>
                            {req.delegation_log.length > 0 && (
                              <Badge
                                variant="outline"
                                className="border-amber-400 px-1 py-0 text-[9px] text-amber-700 dark:text-amber-300"
                              >
                                已转派
                              </Badge>
                            )}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <div className="flex flex-wrap items-center gap-1">
                            <Badge
                              variant={
                                req.status === "executed"
                                  ? "default"
                                  : req.status === "rejected"
                                    ? "destructive"
                                    : "outline"
                              }
                              className="text-[10px]"
                            >
                              {REQ_STATUS_LABELS[req.status] ?? req.status}
                            </Badge>
                            {isMyTurn && (
                              <Badge className="bg-amber-600 px-1.5 py-0 text-[9px] text-white">
                                待我处理
                              </Badge>
                            )}
                            {isPending && typeof req.waiting_hours === "number" && (
                              <Badge
                                variant={req.is_overdue_24h ? "destructive" : "outline"}
                                className="px-1.5 py-0 font-mono text-[9px]"
                                title={
                                  req.is_overdue_24h
                                    ? "已超过 24 小时未审核，系统每 24h 自动再次推送钉钉提醒"
                                    : "当前待审环节已等待时长"
                                }
                              >
                                {req.is_overdue_24h
                                  ? `超时 ${req.waiting_hours.toFixed(1)}h`
                                  : `已等 ${req.waiting_hours.toFixed(1)}h`}
                              </Badge>
                            )}
                            {(req.reminder_count ?? 0) > 0 && (
                              <Badge
                                variant="secondary"
                                className="px-1 py-0 text-[9px]"
                              >
                                已催 {req.reminder_count} 次
                              </Badge>
                            )}
                          </div>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 font-mono text-[11px] text-muted-foreground">
                          {req.created_at.replace("T", " ").slice(0, 16)}
                        </td>
                        <td
                          className="whitespace-nowrap px-3 py-2.5 text-right"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                            {isMyTurn ? (
                              <Button
                                size="xs"
                                className="bg-amber-600 font-semibold text-white hover:bg-amber-700"
                                onClick={() => setDetailReqId(req.id)}
                              >
                                <ClipboardCheck className="size-3.5" />
                                去审核
                              </Button>
                            ) : isPending && isAdmin ? (
                              <>
                                <Button
                                  size="xs"
                                  className="bg-amber-600 font-semibold text-white hover:bg-amber-700"
                                  onClick={() => openApprovalDrawerWithSelfDelegate(req)}
                                  title="该单指派给了其他审批人，点击直接打开「管理员明确转委派代审」面板"
                                >
                                  <ArrowRightLeft className="size-3" />
                                  转委派 / 代审
                                </Button>
                                <Button
                                  size="xs"
                                  variant="outline"
                                  onClick={() => setDetailReqId(req.id)}
                                >
                                  查看详情
                                </Button>
                              </>
                            ) : isPending && isApplicant ? (
                              <>
                                <Button
                                  size="xs"
                                  variant="outline"
                                  className="border-amber-300 text-amber-800 hover:bg-amber-50 dark:border-amber-800 dark:text-amber-300"
                                  onClick={() => openApprovalDrawerWithReassign(req)}
                                >
                                  <ArrowRightLeft className="size-3" />
                                  改派审批人
                                </Button>
                                <Button
                                  size="xs"
                                  variant="outline"
                                  className="border-rose-300 text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:text-rose-300"
                                  disabled={busyReqId === req.id}
                                  onClick={() => void handleWithdrawRequest(req)}
                                >
                                  <Undo2 className="size-3" />
                                  撤回
                                </Button>
                              </>
                            ) : (
                              <Button
                                size="xs"
                                variant="outline"
                                onClick={() => setDetailReqId(req.id)}
                              >
                                {isPending ? "查看审批" : "查看详情"}
                              </Button>
                            )}
                            {isPending && (isAdmin || isApplicant) && (
                              <Button
                                size="xs"
                                variant="outline"
                                className="border-sky-300 text-sky-700 hover:bg-sky-50 dark:border-sky-800 dark:text-sky-300"
                                disabled={busyReqId === req.id}
                                onClick={() => void handleRemindRequest(req)}
                                title="立即向当前待审人发送一条钉钉个人工作通知催办卡片"
                              >
                                <BellRing className="size-3" />
                                催办
                              </Button>
                            )}
                            {openUrl && (
                              <a
                                href={openUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2 text-[11px] font-medium hover:bg-muted"
                                title={
                                  req.status === "executed"
                                    ? "去群晖查看已上架/冷库文件"
                                    : "去群晖核对待审文件"
                                }
                              >
                                <ExternalLink className="size-3" />
                                {req.status === "executed" ? "去群晖查看" : "去群晖核对"}
                              </a>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {requestsTotal > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-muted/15 px-3 py-2 text-xs">
              <div className="text-muted-foreground">
                共 <strong className="font-mono text-foreground">{requestsTotal}</strong> 条审批单 · 第{" "}
                <strong className="font-mono text-foreground">{reqPage}</strong> / {requestsTotalPages} 页
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  className="h-7 rounded-md border border-input bg-background px-2 text-xs"
                  value={reqPageSize}
                  onChange={(e) => {
                    setReqPageSize(Number(e.target.value));
                    setReqPage(1);
                  }}
                >
                  {[10, 20, 50, 100].map((sz) => (
                    <option key={sz} value={sz}>
                      每页 {sz} 条
                    </option>
                  ))}
                </select>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={reqPage <= 1}
                  onClick={() => setReqPage((p) => Math.max(1, p - 1))}
                >
                  上一页
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  disabled={reqPage >= requestsTotalPages}
                  onClick={() =>
                    setReqPage((p) => Math.min(requestsTotalPages, p + 1))
                  }
                >
                  下一页
                </Button>
              </div>
            </div>
          )}
          </div>
        </TabsContent>

        {/* Tab 4: 历史归档与作废冷库 */}
        <TabsContent value="archive" className="space-y-3">
          <Alert>
            <AlertTriangle className="size-4 text-amber-600" />
            <AlertTitle>历史归档与已作废冷库（只读追溯区）</AlertTitle>
            <AlertDescription className="text-xs">
              所有文件遵循「只移不删」铁律，旧替代版与已作废文件均由 NAS 内部移交封存于{" "}
              <code>ARC_历史归档冷库</code>（Btrfs 30 天不可变快照 + WORM 防篡改）。<strong>仅供追溯参考，严禁用于生产采购！</strong>
            </AlertDescription>
          </Alert>

          {obsoleteDocs.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center text-xs text-muted-foreground">
                暂无已作废封存文档；如需查看某份现行文档的「历史替代版」，可在「找正式文件」中点击【检出升版 / 版本历史】追溯冷库路径并跳群晖查看。
              </CardContent>
            </Card>
          ) : (
            <div className="divide-y rounded-xl border bg-muted/15">
              {obsoleteDocs.map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2">
                      <Badge variant="destructive" className="font-mono text-[10px]">
                        已作废 {doc.current_version}
                      </Badge>
                      <span className="font-medium line-through opacity-80">
                        {doc.title}
                      </span>
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      作废原因：{doc.obsolete_reason || "—"} · 冷库路径：
                      <code>{doc.nas_path}</code>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => setDetailDocId(doc.id)}
                    >
                      <History className="size-3" />
                      历史版本链 ({doc.version_count})
                    </Button>
                    <a
                      href={doc.synology_open_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                    >
                      <ExternalLink className="size-3" />
                      去群晖追溯
                    </a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>
      </div>

      {/* 右侧滑出：审批单详情、转委派留痕、钉钉通知回执与审批执行抽屉 */}
      {activeDetailReq && (() => {
        const req = activeDetailReq;
        const badgeMeta = ACTION_BADGE[req.action_type] ?? {
          label: req.action_type,
          tone: "bg-muted text-foreground",
        };
        const chk = getChecks(req.id);
        const isBusy = busyReqId === req.id;
        const openUrl =
          req.status === "executed"
            ? req.synology_target_url || req.synology_inbox_url
            : req.synology_inbox_url || req.synology_target_url;
        const openUrlLabel =
          req.status === "executed"
            ? req.action_type === "obsolete"
              ? "去群晖查看冷库文件"
              : "去群晖查看正式文件"
            : "去群晖核对待审文件";
        const myUid = String(user?.id || "");
        const isAdmin = Boolean(ov?.is_dms_admin);
        const isApplicant = myUid === req.applicant_id;
        const isPending =
          req.status === "pending_manager" ||
          req.status === "pending_controller";
        const canActAsManager =
          req.status === "pending_manager" && req.manager_id === myUid;
        const canActAsController =
          req.status === "pending_controller" && req.controller_id === myUid;
        const canReassignController =
          isPending &&
          (isAdmin || isApplicant || req.controller_id === myUid);
        const canReassignManager =
          req.status === "pending_manager" &&
          (isAdmin || isApplicant || req.manager_id === myUid);
        const canWithdraw = isPending && (isApplicant || isAdmin);
        const showReassignHere = reassignReqId === req.id;
        const reassignCandidates =
          reassignTargetRole === "manager"
            ? (ov?.managers ?? [])
            : (ov?.controllers ?? []);

        return (
          <div
            className="fixed inset-0 z-50 flex justify-end bg-black/45"
            onClick={() => setDetailReqId(null)}
          >
            <div
              className="flex h-full w-full max-w-2xl flex-col overflow-hidden border-l bg-background shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              {/* Header */}
              <div className="flex items-start justify-between gap-2 border-b px-5 py-3.5">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${badgeMeta.tone}`}
                    >
                      {badgeMeta.label}
                    </span>
                    {req.doc_code && (
                      <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-semibold text-primary">
                        {req.doc_code}
                      </code>
                    )}
                    <Badge variant="secondary" className="font-mono text-[11px]">
                      {req.current_version && req.action_type === "upgrade"
                        ? `${req.current_version} → ${req.proposed_version}`
                        : req.proposed_version}
                    </Badge>
                    <Badge
                      variant={
                        req.status === "executed"
                          ? "default"
                          : req.status === "rejected"
                            ? "destructive"
                            : "outline"
                      }
                    >
                      {REQ_STATUS_LABELS[req.status] ?? req.status}
                    </Badge>
                  </div>
                  <h3 className="truncate text-base font-semibold">{req.title}</h3>
                  <div className="text-[11px] text-muted-foreground">
                    单号 <code>{req.req_no}</code> · 提交于{" "}
                    {req.created_at.replace("T", " ").slice(0, 16)}
                  </div>
                </div>
                <Button
                  size="icon"
                  variant="ghost"
                  onClick={() => setDetailReqId(null)}
                >
                  <X className="size-4" />
                </Button>
              </div>

              {/* Body */}
              <div className="flex-1 space-y-3.5 overflow-y-auto px-5 py-4 text-xs">
                {/* 快捷操作条 */}
                <div className="flex flex-wrap items-center gap-2">
                  {openUrl && (
                    <a
                      href={openUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-7 items-center gap-1 rounded-md bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                    >
                      <ExternalLink className="size-3" />
                      {openUrlLabel}
                    </a>
                  )}
                  {canReassignManager && (
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => openReassignPanel(req, "manager")}
                    >
                      <ArrowRightLeft className="size-3" />
                      转委派主管
                    </Button>
                  )}
                  {canReassignController && (
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => openReassignPanel(req, "controller")}
                    >
                      <ArrowRightLeft className="size-3" />
                      {isAdmin && req.controller_id !== myUid
                        ? "转委派 / 管理员代审"
                        : "转委派文控"}
                    </Button>
                  )}
                  {canWithdraw && (
                    <Button
                      size="xs"
                      variant="ghost"
                      className="text-muted-foreground hover:text-rose-600"
                      disabled={isBusy}
                      onClick={() => void handleWithdrawRequest(req)}
                    >
                      <Undo2 className="size-3" />
                      撤回申请
                    </Button>
                  )}
                </div>

                {/* 核心元数据 */}
                <div className="grid gap-2 rounded-xl border bg-muted/15 p-3 sm:grid-cols-2">
                  <div>
                    <span className="text-muted-foreground">发起人：</span>
                    <strong>{req.applicant_name}</strong>
                  </div>
                  <div>
                    <span className="text-muted-foreground">归口文控：</span>
                    <strong>{req.controller_name || "未指定"}</strong>
                  </div>
                  <div>
                    <span className="text-muted-foreground">部门主管：</span>
                    {req.manager_status === "skipped" ? (
                      <span>免审（文控直审）</span>
                    ) : (
                      <strong>{req.manager_name || "未指定"}</strong>
                    )}
                  </div>
                  <div>
                    <span className="text-muted-foreground">目标受控区：</span>
                    <span>{req.root_zone}</span>
                  </div>
                </div>

                {/* 说明与 NAS 路径 */}
                <div className="space-y-1.5 rounded-xl border bg-muted/20 p-3 text-[11px]">
                  <div>
                    <strong>移交说明：</strong>
                    {req.change_reason}
                  </div>
                  {req.source_nas_path && (
                    <div className="break-all text-muted-foreground">
                      <strong>NAS 源路径：</strong>
                      <code>{req.source_nas_path}</code>
                    </div>
                  )}
                  {req.inbox_nas_path && (
                    <div className="break-all text-muted-foreground">
                      <strong>待审箱路径：</strong>
                      <code>{req.inbox_nas_path}</code>
                    </div>
                  )}
                  <div className="break-all text-muted-foreground">
                    <strong>NAS 目标路径：</strong>
                    <code>{req.target_nas_path}</code>
                  </div>
                  {req.execution_summary && (
                    <div className="font-medium text-emerald-700 dark:text-emerald-300">
                      <strong>NAS 执行回执：</strong>
                      {req.execution_summary}
                    </div>
                  )}
                  {req.manager_comment && (
                    <div className="text-amber-800 dark:text-amber-200">
                      <strong>主管意见：</strong>
                      {req.manager_comment}
                    </div>
                  )}
                  {req.controller_comment && (
                    <div className="text-sky-800 dark:text-sky-200">
                      <strong>文控意见：</strong>
                      {req.controller_comment}
                    </div>
                  )}
                </div>

                {/* 钉钉通知回执流水 */}
                {req.dingtalk_notify_log.length > 0 && (
                  <div className="space-y-1.5 rounded-xl border bg-muted/10 p-3 text-[11px]">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <BellRing className="size-3.5 text-primary" />
                      <span>钉钉个人工作通知记录（{req.dingtalk_notify_log.length}）</span>
                    </div>
                    {req.dingtalk_notify_log.map((item, idx) => {
                      const st = String(item?.status || "");
                      const err = item?.error ? String(item.error) : "";
                      const taskId = item?.task_id ? String(item.task_id) : "";
                      const sentAt = item?.sent_at
                        ? String(item.sent_at).replace("T", " ").slice(5, 16)
                        : "";
                      const tone =
                        st === "sent"
                          ? "text-emerald-700 dark:text-emerald-300"
                          : st === "failed"
                            ? "text-rose-600 dark:text-rose-400"
                            : "text-amber-700 dark:text-amber-300";
                      const detail =
                        st === "sent"
                          ? `已送达${taskId ? ` (task_id: ${taskId})` : ""}`
                          : st === "merged_into_batch"
                            ? "已合并至本批汇总通知"
                            : err || st;
                      return (
                        <div key={`${sentAt}-${idx}`} className={tone}>
                          • [{sentAt}] {String(item?.title || "工作通知")} → {detail}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* 转委派留痕记录 */}
                {req.delegation_log.length > 0 && (
                  <div className="space-y-1 rounded-xl border border-amber-200 bg-amber-50/50 px-3 py-2.5 text-[11px] dark:border-amber-900 dark:bg-amber-950/20">
                    <div className="font-semibold text-amber-900 dark:text-amber-200">
                      明确转委派留痕（{req.delegation_log.length}）
                    </div>
                    {req.delegation_log.map((d, di) => (
                      <div key={`${d.at}-${di}`} className="text-slate-700 dark:text-slate-300">
                        • [{d.at.replace("T", " ").slice(5, 16)}]{" "}
                        <strong>{d.by_name}</strong> 将
                        {d.role === "manager" ? "部门主管" : "文控专员"}由{" "}
                        <code>{d.from_name}</code> 转委派给{" "}
                        <strong>{d.to_name}</strong>
                        {d.is_admin_takeover ? "（管理员明确转委派代审）" : ""}
                        ：{d.reason}
                      </div>
                    ))}
                  </div>
                )}

                {/* 内联转委派面板 */}
                {showReassignHere && (
                  <div className="space-y-2.5 rounded-xl border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-800 dark:bg-amber-950/25">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-amber-950 dark:text-amber-200">
                        转委派
                        {reassignTargetRole === "manager" ? "部门主管" : "归口文控专员"}
                      </span>
                      {isAdmin &&
                        ((reassignTargetRole === "controller" &&
                          req.controller_id !== myUid) ||
                          (reassignTargetRole === "manager" &&
                            req.manager_id !== myUid)) && (
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            className="border-amber-400 bg-background"
                            onClick={() => {
                              setReassignUserId(myUid);
                              if (!reassignReason.trim()) {
                                setReassignReason("管理员明确转委派由本人代审");
                              }
                            }}
                          >
                            明确转委派给我本人代审（{user?.name || "管理员"}）
                          </Button>
                        )}
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <select
                        className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                        value={reassignUserId}
                        onChange={(e) => setReassignUserId(e.target.value)}
                      >
                        <option value="">
                          请选择新
                          {reassignTargetRole === "manager"
                            ? "部门主管 (dms_manager)"
                            : "文控专员 (dms_controller)"}
                          ...
                        </option>
                        {isAdmin && (
                          <option value={myUid}>
                            {user?.name || "当前管理员"}（管理员明确代审）
                          </option>
                        )}
                        {reassignCandidates.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                            {c.dept_name ? ` · ${c.dept_name}` : ""}
                          </option>
                        ))}
                      </select>
                      <Input
                        className="h-8 bg-background text-xs"
                        placeholder="填写转委派原因 *（如：归口部门选错 / 原文控休假）"
                        value={reassignReason}
                        onChange={(e) => setReassignReason(e.target.value)}
                      />
                    </div>
                    <div className="flex justify-end gap-2">
                      <Button
                        size="xs"
                        variant="ghost"
                        onClick={() => setReassignReqId(null)}
                      >
                        取消
                      </Button>
                      <Button
                        size="xs"
                        disabled={
                          isBusy || !reassignUserId.trim() || !reassignReason.trim()
                        }
                        onClick={() => void handleSubmitReassign(req)}
                      >
                        确认转委派并推送钉钉
                      </Button>
                    </div>
                  </div>
                )}

                {/* 主管审批操作区 */}
                {req.status === "pending_manager" &&
                  (canActAsManager ? (
                    <div className="space-y-2.5 rounded-xl border border-amber-300 bg-amber-50/40 p-3 dark:border-amber-800 dark:bg-amber-950/20">
                      <div className="font-semibold text-amber-900 dark:text-amber-200">
                        部门主管审批把关
                      </div>
                      <Input
                        className="h-8 bg-background text-xs"
                        placeholder="填写主管业务审查意见（退回时建议说明原因，将推送钉钉通知发起人）..."
                        value={commentByReq[req.id] || ""}
                        onChange={(e) =>
                          setCommentByReq((prev) => ({
                            ...prev,
                            [req.id]: e.target.value,
                          }))
                        }
                      />
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="xs"
                          className="bg-emerald-600 font-semibold text-white hover:bg-emerald-700"
                          disabled={isBusy}
                          onClick={() => void handleManagerDecide(req, "approve")}
                        >
                          <CheckCircle2 className="size-3.5" />
                          主管同意 · 转交文控
                        </Button>
                        <Button
                          size="xs"
                          variant="destructive"
                          disabled={isBusy}
                          onClick={() => void handleManagerDecide(req, "reject")}
                        >
                          退回修改（通知发起人）
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/40 p-3 text-xs dark:border-amber-900 dark:bg-amber-950/20">
                      <div className="text-slate-700 dark:text-slate-300">
                        当前等待指定部门主管 <strong>{req.manager_name || "未指定"}</strong> 审批（按权责到人原则，仅被指派主管本人可直接点通过）。
                      </div>
                      {(isAdmin || isApplicant) && (
                        <div className="flex flex-wrap gap-2">
                          {isAdmin && (
                            <Button
                              size="xs"
                              className="bg-amber-600 font-semibold text-white hover:bg-amber-700"
                              onClick={() => openApprovalDrawerWithSelfDelegate(req)}
                            >
                              <ArrowRightLeft className="size-3" />
                              管理员明确转委派给我本人代审
                            </Button>
                          )}
                          <Button
                            size="xs"
                            variant="outline"
                            onClick={() => openApprovalDrawerWithReassign(req)}
                          >
                            <ArrowRightLeft className="size-3" />
                            转委派给其他部门主管
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}

                {/* 文控审批操作区 */}
                {req.status === "pending_controller" &&
                  (canActAsController ? (
                    <div className="space-y-2.5 rounded-xl border border-primary/30 bg-primary/5 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-primary">
                          文控专员三项合规核验（通过后由 NAS 自动原子移交）
                        </span>
                        {isApplicant && (
                          <Badge
                            variant="outline"
                            className="border-amber-400 text-[10px] text-amber-800 dark:text-amber-300"
                          >
                            自审将记 [自审标记]
                          </Badge>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        {[
                          { key: "naming_ok" as const, label: "① 编码命名与目标文件夹准确" },
                          { key: "version_ok" as const, label: "② 版本号连续 / 检出基线一致" },
                          {
                            key: "security_ok" as const,
                            label:
                              req.action_type === "to_ai"
                                ? "③ 已脱敏确认无涉密内容"
                                : "③ 密级归属与非源图合规",
                          },
                        ].map((item) => (
                          <label
                            key={item.key}
                            className="flex cursor-pointer items-center gap-2 rounded-lg border bg-background px-2.5 py-2 select-none"
                          >
                            <input
                              type="checkbox"
                              className="size-3.5 accent-primary"
                              checked={chk[item.key]}
                              onChange={(e) =>
                                setChecksByReq((prev) => ({
                                  ...prev,
                                  [req.id]: {
                                    ...getChecks(req.id),
                                    [item.key]: e.target.checked,
                                  },
                                }))
                              }
                            />
                            <span>{item.label}</span>
                          </label>
                        ))}
                      </div>
                      <Input
                        className="h-8 bg-background text-xs"
                        placeholder="填写文控签发或退回原因（退回将自动推钉钉通知发起人）..."
                        value={commentByReq[req.id] || ""}
                        onChange={(e) =>
                          setCommentByReq((prev) => ({
                            ...prev,
                            [req.id]: e.target.value,
                          }))
                        }
                      />
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="xs"
                          className="bg-emerald-600 font-semibold text-white hover:bg-emerald-700"
                          disabled={
                            isBusy ||
                            !(chk.naming_ok && chk.version_ok && chk.security_ok)
                          }
                          onClick={() => void handleControllerDecide(req, "approve")}
                        >
                          <ShieldCheck className="size-3.5" />
                          核验通过 · 触发 NAS 自动移交
                        </Button>
                        <Button
                          size="xs"
                          variant="destructive"
                          disabled={isBusy}
                          onClick={() => void handleControllerDecide(req, "reject")}
                        >
                          核验退回（通知发起人）
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-2 rounded-xl border border-amber-200 bg-amber-50/40 p-3 text-xs dark:border-amber-900 dark:bg-amber-950/20">
                      <div className="text-slate-700 dark:text-slate-300">
                        当前等待归口文控专员 <strong>{req.controller_name || "未指定"}</strong> 核验移交（按权责到人原则，仅被指派文控本人可直接点通过）。
                      </div>
                      {(isAdmin || isApplicant) && (
                        <div className="flex flex-wrap gap-2">
                          {isAdmin && (
                            <Button
                              size="xs"
                              className="bg-amber-600 font-semibold text-white hover:bg-amber-700"
                              onClick={() => openApprovalDrawerWithSelfDelegate(req)}
                            >
                              <ArrowRightLeft className="size-3" />
                              管理员明确转委派给我本人代审
                            </Button>
                          )}
                          <Button
                            size="xs"
                            variant="outline"
                            onClick={() => openApprovalDrawerWithReassign(req)}
                          >
                            <ArrowRightLeft className="size-3" />
                            转委派给其他文控专员
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
              </div>
            </div>
          </div>
        );
      })()}

      {/* 管理员专属：文控角色授权、审批流程开关与项目完备性标准弹窗 */}
      <DmsGovernanceModal
        open={governanceOpen}
        initialTab={governanceTab}
        zones={ov?.zones ?? []}
        onClose={() => setGovernanceOpen(false)}
        onSaved={(msg) => {
          setBanner({ tone: "success", text: msg });
          void refreshAll();
        }}
      />

      {/* 纯 NAS 内部移交 3 步向导 */}
      <SubmitRequestWizardDialog
        open={wizardOpen}
        initialAction={wizardAction}
        initialRootZone={wizardRootZone}
        initialProjectPreset={wizardProjectPreset}
        initialDocument={wizardDoc}
        initialCheckout={wizardCheckout}
        activeDocuments={allActiveDocs}
        myCheckouts={myCheckouts}
        controllers={ov?.controllers ?? []}
        managers={ov?.managers ?? []}
        governance={ov?.governance}
        directoryRoutes={ov?.directory_routes ?? []}
        isAdmin={Boolean(ov?.is_dms_admin)}
        onOpenGovernance={() => {
          setWizardOpen(false);
          setGovernanceTab("roles");
          setGovernanceOpen(true);
        }}
        onOpenCodingSettings={() => {
          setWizardOpen(false);
          setGovernanceTab("coding");
          setGovernanceOpen(true);
        }}
        departments={ov?.departments ?? []}
        zones={ov?.zones ?? []}
        codingRules={ov?.coding_rules ?? []}
        defaultDeptName={user?.dept_name}
        onClose={() => setWizardOpen(false)}
        onSubmitted={(msg) => {
          setBanner({ tone: "success", text: msg });
          setSearchParams({ tab: "approvals" }, { replace: true });
          void refreshAll();
        }}
      />

      {/* 文档详情、检出草稿、版本时间轴与受控外发抽屉 */}
      <DocumentDetailDrawer
        docId={detailDocId}
        canViewSmbSource={Boolean(ov?.can_view_smb_source)}
        controllers={ov?.controllers ?? []}
        managers={ov?.managers ?? []}
        governance={ov?.governance}
        onClose={() => setDetailDocId(null)}
        onCheckedOut={(co) => {
          setDetailDocId(null);
          openWizard("upgrade", null, co);
        }}
        onStartObsolete={(doc) => {
          setDetailDocId(null);
          openWizard("obsolete", doc);
        }}
        onStartToAi={(doc) => {
          setDetailDocId(null);
          openWizard("to_ai", doc);
        }}
        onStartPdfTransfer={(doc) => {
          setDetailDocId(null);
          openWizard("publish", null, null, "PROJ_项目交付主库", {
            business_line: doc.business_line || "储能_宁德项目",
            project_code: doc.project_code || "",
            project_name: doc.project_name || "",
            project_subdir: "正式发布图纸_PDF",
          });
        }}
      />
    </div>
  );
}
