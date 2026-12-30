import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  BellRing,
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
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import {
  cancelDmsCheckoutApi,
  controllerDecideDmsRequestApi,
  DMS_PROJECT_SUBDIRS,
  type DmsActionType,
  type DmsChangeRequestItem,
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsRootZone,
  fetchDmsCheckouts,
  fetchDmsDocuments,
  fetchDmsOverview,
  fetchDmsProjects,
  fetchDmsRequests,
  managerDecideDmsRequestApi,
} from "../../api/dms";
import { useAuth } from "../../contexts/AuthContext";
import { DmsProcessGuide } from "./DmsProcessGuide";
import { DocumentDetailDrawer } from "./DocumentDetailDrawer";
import { SubmitRequestWizardDialog } from "./SubmitRequestWizardDialog";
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
};

export default function DmsWorkspacePage() {
  const { user } = useAuth();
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
  const [selectedProjectCode, setSelectedProjectCode] = useState<string>("");
  const [selectedSubdir, setSelectedSubdir] = useState<string>("正式发布图纸_PDF");
  const [reqFilter, setReqFilter] = useState<string>("all");

  // 向导与抽屉状态
  const [wizardOpen, setWizardOpen] = useState(false);
  const [wizardAction, setWizardAction] = useState<DmsActionType>("publish");
  const [wizardRootZone, setWizardRootZone] = useState<DmsRootZone | undefined>(
    undefined,
  );
  const [wizardDoc, setWizardDoc] = useState<DmsDocumentItem | null>(null);
  const [wizardCheckout, setWizardCheckout] =
    useState<DmsDraftCheckoutItem | null>(null);
  const [detailDocId, setDetailDocId] = useState<string | null>(null);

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
      }),
  });
  const allActiveDocsQuery = useQuery({
    queryKey: ["dms", "documents", "active-all"],
    queryFn: () => fetchDmsDocuments({ status: "active" }),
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
    enabled: Boolean(selectedProjectCode) && selectedSubdir !== "工程源图_CAD与SW",
  });
  const requestsQuery = useQuery({
    queryKey: ["dms", "requests", reqFilter],
    queryFn: () => fetchDmsRequests({ status: reqFilter }),
  });

  const ov = overviewQuery.data;
  const myCheckouts = checkoutsQuery.data?.items ?? [];
  const activeDocs = activeDocsQuery.data?.items ?? [];
  const allActiveDocs = allActiveDocsQuery.data?.items ?? activeDocs;
  const obsoleteDocs = obsoleteDocsQuery.data?.items ?? [];
  const projects = projectsQuery.data?.items ?? [];
  const requests = requestsQuery.data?.items ?? [];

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

  const refreshAll = async () => {
    await queryClient.invalidateQueries({ queryKey: ["dms"] });
  };

  const openWizard = (
    action: DmsActionType,
    doc: DmsDocumentItem | null = null,
    checkout: DmsDraftCheckoutItem | null = null,
    rootZonePreset?: DmsRootZone,
  ) => {
    setWizardAction(action);
    setWizardRootZone(rootZonePreset);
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
    <div className="space-y-4">
      {/* 顶栏标题 + 群晖直达 & 发起移交按钮 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">
              群晖 NAS 文控移交与审核中心
            </h1>
            <Badge variant="secondary" className="text-[11px]">
              零流量过平台 · 纯 NAS 内部移交/归档
            </Badge>
            <Badge variant="outline" className="font-mono text-[11px]">
              NAS:{ov?.synology_mode || "mock"} · 我的目录:/homes/
              {ov?.my_nas_username || "..."}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            上传、编辑与下载直接跳转群晖完成；本平台专注「选稿校验 → 移交待审 → 检出改版 → 主管/文控审批 → NAS 内部自动上架/冷库封存/移交 AI」。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowCodingRules((v) => !v)}
          >
            <Hash className="size-3.5 text-sky-600" />
            {showCodingRules ? "收起编码规范" : "编码规范速查"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowGuide((v) => !v)}
          >
            <Sparkles className="size-3.5 text-amber-500" />
            {showGuide ? "收起操作流程图" : "展开操作流程图"}
            {showGuide ? (
              <ChevronUp className="size-3.5" />
            ) : (
              <ChevronDown className="size-3.5" />
            )}
          </Button>
          {ov?.synology_home_url && (
            <a
              href={ov.synology_home_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-background px-3 text-xs font-medium hover:bg-muted"
            >
              <ExternalLink className="size-3.5 text-sky-600" />
              打开我的群晖 home
            </a>
          )}
          <Button size="sm" onClick={() => openWizard("publish")}>
            <FilePlus2 className="size-4" />
            发起 NAS 移交 / 审批
          </Button>
        </div>
      </div>

      {/* 全域 6 大受控区标准编码规范速查表 */}
      {showCodingRules && (ov?.coding_rules ?? []).length > 0 && (
        <Card size="sm" className="border-sky-200 bg-sky-50/40 dark:border-sky-900 dark:bg-sky-950/20">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-1.5 text-sm text-sky-900 dark:text-sky-200">
              <Hash className="size-4" />
              全公司受控文档标准编码规范（支持一键自动生成 + 逐一微调 + 另存新份绝不覆盖原文件）
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-xs md:grid-cols-2 xl:grid-cols-3">
            {(ov?.coding_rules ?? []).map((r) => (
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
            ))}
          </CardContent>
        </Card>
      )}

      {/* 可视化交互式操作流程图（默认普通员工 Tab；文控/主管专属 Tab + 待审提醒标记） */}
      {showGuide && (
        <DmsProcessGuide
          myNasUsername={ov?.my_nas_username || ""}
          synologyHomeUrl={ov?.synology_home_url}
          myCheckoutCount={myCheckouts.length}
          pendingManagerCount={ov?.pending_manager_count ?? 0}
          pendingControllerCount={ov?.pending_controller_count ?? 0}
          isControllerOrAdmin={
            Boolean(user?.is_admin) ||
            (user?.effective_role_codes ?? user?.roles ?? []).some((r) =>
              ["admin", "it_admin", "exec", "qa", "dms_controller"].includes(
                String(r).toLowerCase(),
              ),
            )
          }
          onStartAction={(act) => openWizard(act)}
          onOpenCodingRules={() => setShowCodingRules(true)}
          onJumpTab={(t) =>
            setSearchParams(t === "formal" ? {} : { tab: t }, { replace: true })
          }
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
        <Alert variant={banner.tone === "error" ? "destructive" : "default"}>
          {banner.tone === "error" ? (
            <AlertTriangle className="size-4" />
          ) : (
            <CheckCircle2 className="size-4 text-emerald-600" />
          )}
          <AlertTitle>
            {banner.tone === "error" ? "操作提示" : "执行成功"}
          </AlertTitle>
          <AlertDescription className="text-xs">{banner.text}</AlertDescription>
        </Alert>
      )}

      {/* KPI 概览条 */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
        {[
          { label: "现行唯一有效文档", val: ov?.active_documents ?? 0, tone: "text-emerald-600" },
          { label: "待部门主管审批", val: ov?.pending_manager_count ?? 0, tone: "text-amber-600" },
          { label: "待文控 NAS 移交", val: ov?.pending_controller_count ?? 0, tone: "text-blue-600" },
          { label: "冷库归档历史版", val: ov?.archived_versions ?? 0, tone: "text-slate-600 dark:text-slate-300" },
          { label: "我的待修订草稿", val: ov?.my_checked_out_count ?? 0, tone: "text-primary" },
        ].map((k) => (
          <Card key={k.label} size="sm">
            <CardContent className="px-3.5 py-2.5">
              <div className="text-[11px] text-muted-foreground">{k.label}</div>
              <div className={`mt-0.5 font-mono text-lg font-bold ${k.tone}`}>
                {k.val}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* 4 大工作台视角 */}
      <Tabs
        value={currentTab}
        onValueChange={(v) => {
          setSearchParams(v === "formal" ? {} : { tab: v }, { replace: true });
        }}
        className="w-full gap-4"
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
            {pendingTotal > 0 && (
              <Badge variant="destructive" className="ml-0.5 px-1.5 text-[10px]">
                {pendingTotal}
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="archive" className="gap-1.5 px-3 py-1.5 text-xs sm:text-sm">
            <Archive className="size-3.5 text-slate-500" />
            历史归档与作废冷库
          </TabsTrigger>
        </TabsList>

        {/* Tab 1: 找正式文件（全域 6 大受控区导航：公司公共 / 部门受控 / 项目交付 / 标准件库 / 摩世勒 / AI） */}
        <TabsContent value="formal" className="space-y-3">
          {/* 6 大受控区全域导航卡片 */}
          {(ov?.zones ?? []).length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {(ov?.zones ?? []).map((z) => {
                const picked = selectedZone === z.key;
                return (
                  <div
                    key={z.key}
                    className={`flex flex-col justify-between gap-2 rounded-xl border p-3 text-xs transition ${
                      picked
                        ? "border-primary bg-primary/5 shadow-xs"
                        : "bg-background hover:border-primary/40"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedZone(picked ? "" : z.key);
                        setSelectedCategory("");
                      }}
                      className="text-left"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{z.label}</span>
                        <Badge
                          variant={picked ? "default" : "secondary"}
                          className="font-mono text-[10px]"
                        >
                          {z.doc_count} 份
                        </Badge>
                      </div>
                      <div className="mt-0.5 line-clamp-1 text-[11px] text-muted-foreground">
                        {z.description}
                      </div>
                      <div className="mt-1 truncate font-mono text-[10px] text-muted-foreground">
                        {z.nas_root}
                      </div>
                    </button>
                    <div className="flex items-center justify-between gap-1.5 border-t pt-2">
                      <a
                        href={z.synology_open_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-600 hover:underline dark:text-sky-400"
                      >
                        <ExternalLink className="size-3" />
                        去群晖打开目录
                      </a>
                      <Button
                        size="xs"
                        variant="ghost"
                        className="h-6 px-2 text-[11px]"
                        onClick={() =>
                          openWizard(
                            z.key === "AI_知识语料库" ? "to_ai" : "publish",
                            null,
                            null,
                            z.key,
                          )
                        }
                      >
                        <FilePlus2 className="size-3" />
                        向此区移交
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* 搜索框 + 当前分区的二级分类/部门快捷过滤条 */}
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="relative min-w-[260px] flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
              <Input
                className="h-9 pl-8 text-xs"
                placeholder="输入制度名 / 部门名 / 项目号 / 图号秒搜全域唯一最新版..."
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
              />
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
                onClick={() => setSelectedCategory("")}
              >
                全部
              </Button>
              {activeZoneMeta.categories.map((cat) => (
                <Button
                  key={cat}
                  size="xs"
                  variant={selectedCategory === cat ? "default" : "outline"}
                  onClick={() =>
                    setSelectedCategory(selectedCategory === cat ? "" : cat)
                  }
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
                        <History className="size-3" />
                        检出升版 / 版本历史
                      </Button>
                      {doc.root_zone !== "AI_知识语料库" && (
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => openWizard("to_ai", doc)}
                          title="移交脱敏副本至 AI 知识语料库"
                        >
                          <Bot className="size-3" />
                          转 AI
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        {/* Tab 2: 按项目找图（5 大标准分区） */}
        <TabsContent value="projects" className="space-y-4">
          {projects.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center text-xs text-muted-foreground">
                暂无已归档项目文档。移交项目图纸时明确项目编号（如 IMA202601），系统自动按 5 大标准子目录聚合呈现。
              </CardContent>
            </Card>
          ) : (
            <div className="grid gap-4 lg:grid-cols-4">
              <div className="space-y-2 lg:col-span-1">
                <div className="text-xs font-semibold text-muted-foreground">
                  项目交付主库 ({projects.length})
                </div>
                <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-1">
                  {projects.map((p) => {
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
                          <div className="truncate text-[11px] text-muted-foreground">
                            {p.project_name}
                          </div>
                        </div>
                        <Badge variant="secondary">{p.total_active_docs}</Badge>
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
                        <span>
                          {activeProject.project_code} · {activeProject.project_name}
                        </span>
                        <div className="flex items-center gap-2">
                          <Badge variant="outline">{activeProject.business_line}</Badge>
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
                      <div className="flex flex-wrap gap-1.5">
                        {DMS_PROJECT_SUBDIRS.map((sub) => {
                          if (sub === "工程源图_CAD与SW" && !ov?.can_view_smb_source) {
                            return null;
                          }
                          const cnt = activeProject.subdir_counts[sub] ?? 0;
                          return (
                            <Button
                              key={sub}
                              size="xs"
                              variant={selectedSubdir === sub ? "default" : "outline"}
                              onClick={() => setSelectedSubdir(sub)}
                            >
                              {sub} {sub !== "工程源图_CAD与SW" ? `(${cnt})` : "(万兆SMB)"}
                            </Button>
                          );
                        })}
                      </div>

                      {selectedSubdir === "工程源图_CAD与SW" ? (
                        <div className="space-y-2 rounded-xl border border-amber-300 bg-amber-50/70 p-4 dark:border-amber-800 dark:bg-amber-950/25">
                          <div className="flex items-center gap-2 text-sm font-semibold text-amber-900 dark:text-amber-200">
                            <FolderOpen className="size-4" />
                            工程源图专属万兆 SMB 路径（仅工程/研发可见）
                          </div>
                          <p className="text-slate-700 dark:text-slate-300">
                            SolidWorks / CAD 源图直接在万兆映射盘原地编辑，定稿后导出带水印 PDF/STEP 放入个人 home 再通过平台移交审批。
                          </p>
                          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-background px-3 py-2">
                            <code className="font-mono text-xs font-semibold">
                              {activeProject.smb_source_hint}
                            </code>
                            <Button
                              size="xs"
                              onClick={() =>
                                void copySmbPath(activeProject.smb_source_hint)
                              }
                            >
                              {copiedSmb === activeProject.smb_source_hint ? (
                                <Check className="size-3.5 text-emerald-500" />
                              ) : (
                                <Copy className="size-3.5" />
                              )}
                              一键复制 P:\ 盘路径
                            </Button>
                          </div>
                        </div>
                      ) : (projectDocsQuery.data?.items ?? []).length === 0 ? (
                        <div className="rounded-xl border border-dashed py-10 text-center text-muted-foreground">
                          该项目「{selectedSubdir}」分区下暂无现行受控文件。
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
                                  检出/版本
                                </Button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                )}
              </div>
            </div>
          )}
        </TabsContent>

        {/* Tab 3: 审核与文控移交台 */}
        <TabsContent value="approvals" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {[
                { key: "all", label: "全部工单" },
                {
                  key: "pending_manager",
                  label: `待主管审批 (${ov?.pending_manager_count ?? 0})`,
                },
                {
                  key: "pending_controller",
                  label: `待文控 NAS 移交 (${ov?.pending_controller_count ?? 0})`,
                },
                { key: "executed", label: "NAS 移交已完成" },
                { key: "rejected", label: "已退回" },
              ].map((f) => (
                <Button
                  key={f.key}
                  size="xs"
                  variant={reqFilter === f.key ? "default" : "outline"}
                  onClick={() => setReqFilter(f.key)}
                >
                  {f.label}
                </Button>
              ))}
            </div>
            <span className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <BellRing className="size-3.5 text-primary" />
              审批方案 A：平台内审批 + 自动推送钉钉卡片 · 审毕 NAS 自动执行移交
            </span>
          </div>

          {requests.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center text-xs text-muted-foreground">
                当前状态下暂无文控移交审核单。
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-3">
              {requests.map((req) => {
                const badgeMeta = ACTION_BADGE[req.action_type] ?? {
                  label: req.action_type,
                  tone: "bg-muted text-foreground",
                };
                const chk = getChecks(req.id);
                const isBusy = busyReqId === req.id;
                const openUrl = req.synology_inbox_url || req.synology_target_url;

                return (
                  <Card key={req.id} size="sm">
                    <CardContent className="space-y-3 p-4 text-xs">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${badgeMeta.tone}`}
                            >
                              {badgeMeta.label}
                            </span>
                            <span className="text-sm font-semibold">
                              {req.title}
                            </span>
                            <Badge variant="secondary" className="font-mono">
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
                          <div className="text-[11px] text-muted-foreground">
                            单号 <code>{req.req_no}</code> · 发起人：
                            <strong>{req.applicant_name}</strong> · 提交时间：
                            {req.created_at.replace("T", " ").slice(0, 16)}
                          </div>
                        </div>

                        {openUrl && (
                          <a
                            href={openUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                          >
                            <ExternalLink className="size-3" />
                            去群晖核对文件
                          </a>
                        )}
                      </div>

                      <div className="space-y-0.5 rounded-lg border bg-muted/20 p-2.5 text-[11px]">
                        <div>
                          <strong>说明：</strong>
                          {req.change_reason}
                        </div>
                        {req.source_nas_path && (
                          <div className="truncate text-muted-foreground">
                            NAS 源路径：<code>{req.source_nas_path}</code>
                          </div>
                        )}
                        <div className="truncate text-muted-foreground">
                          NAS 目标路径：<code>{req.target_nas_path}</code>
                        </div>
                        {req.execution_summary && (
                          <div className="font-medium text-emerald-700 dark:text-emerald-300">
                            NAS 执行回执：{req.execution_summary}
                          </div>
                        )}
                      </div>

                      {req.status === "pending_manager" && (
                        <div className="flex flex-wrap items-center gap-2 border-t pt-2.5">
                          <Input
                            className="h-8 max-w-sm flex-1 text-xs"
                            placeholder="填写主管业务审查意见（可选）..."
                            value={commentByReq[req.id] || ""}
                            onChange={(e) =>
                              setCommentByReq((prev) => ({
                                ...prev,
                                [req.id]: e.target.value,
                              }))
                            }
                          />
                          <Button
                            size="xs"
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
                            退回修改
                          </Button>
                        </div>
                      )}

                      {req.status === "pending_controller" && (
                        <div className="space-y-2.5 rounded-xl border border-primary/30 bg-primary/5 p-3">
                          <div className="font-semibold text-primary">
                            文控专员三项合规核验（确认后由群晖 NAS 内部自动执行原子移交）
                          </div>
                          <div className="grid gap-2 sm:grid-cols-3">
                            {[
                              { key: "naming_ok" as const, label: "① 命名规范与目标文件夹准确" },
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
                                className="flex cursor-pointer items-center gap-1.5 rounded-lg border bg-background px-2.5 py-2 select-none"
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
                          <div className="flex flex-wrap items-center gap-2">
                            <Input
                              className="h-8 max-w-sm flex-1 bg-background text-xs"
                              placeholder="填写文控签发备注（可选）..."
                              value={commentByReq[req.id] || ""}
                              onChange={(e) =>
                                setCommentByReq((prev) => ({
                                  ...prev,
                                  [req.id]: e.target.value,
                                }))
                              }
                            />
                            <Button
                              size="xs"
                              disabled={
                                isBusy ||
                                !(chk.naming_ok && chk.version_ok && chk.security_ok)
                              }
                              onClick={() =>
                                void handleControllerDecide(req, "approve")
                              }
                            >
                              <ShieldCheck className="size-3.5" />
                              核验通过 · 触发 NAS 自动移交
                            </Button>
                            <Button
                              size="xs"
                              variant="destructive"
                              disabled={isBusy}
                              onClick={() =>
                                void handleControllerDecide(req, "reject")
                              }
                            >
                              核验退回
                            </Button>
                          </div>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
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

      {/* 纯 NAS 内部移交 3 步向导 */}
      <SubmitRequestWizardDialog
        open={wizardOpen}
        initialAction={wizardAction}
        initialRootZone={wizardRootZone}
        initialDocument={wizardDoc}
        initialCheckout={wizardCheckout}
        activeDocuments={allActiveDocs}
        myCheckouts={myCheckouts}
        reviewers={ov?.reviewers ?? []}
        departments={ov?.departments ?? []}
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
      />
    </div>
  );
}
