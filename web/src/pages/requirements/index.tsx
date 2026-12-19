import {
  CheckCircle2,
  ClipboardCheck,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  ImagePlus,
  MessageSquarePlus,
  Share2,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  type RequirementImageAttachment,
  type RequirementItem,
  uploadRequirementImage,
  useCreateRequirementMutation,
  useMarkRequirementReadMutation,
  useRequirementMetaQuery,
  useRequirementsQuery,
  useTriageRequirementMutation,
} from "../../api/requirements";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "#components/ui/card";
import { Input } from "#components/ui/input";
import { Skeleton } from "#components/ui/skeleton";
import { Textarea } from "#components/ui/textarea";

const STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  submitted: { label: "待受理", cls: "border-slate-400 text-slate-600" },
  triaged: { label: "已加工评估", cls: "border-sky-400 text-sky-700" },
  in_progress: { label: "建设中", cls: "border-amber-400 text-amber-700" },
  completed: { label: "已完成", cls: "border-emerald-500 text-emerald-700" },
  rejected: { label: "暂不纳入", cls: "border-rose-400 text-rose-700" },
};

const FREQ_LABELS: Record<string, string> = {
  daily: "每天发生",
  weekly: "每周发生",
  monthly: "每月发生",
  project: "按项目发生",
};

export default function RequirementsPage() {
  const metaQuery = useRequirementMetaQuery();
  const meta = metaQuery.data;

  // 筛选条件（按人员、部门、需求类型、是否读过、是否完成、能力提供位置）
  const [search, setSearch] = useState("");
  const [submitter, setSubmitter] = useState("");
  const [department, setDepartment] = useState("all");
  const [category, setCategory] = useState("all");
  const [isReadFilter, setIsReadFilter] = useState<"all" | "true" | "false">("all");
  const [isCompletedFilter, setIsCompletedFilter] = useState<"all" | "true" | "false">("all");
  const [deliveryFilter, setDeliveryFilter] = useState("all");
  const [page, setPage] = useState(1);

  const listQuery = useRequirementsQuery({
    page,
    page_size: 20,
    department_name: department,
    category,
    submitter: submitter.trim() || undefined,
    is_read: isReadFilter,
    is_completed: isCompletedFilter,
    delivery_channel: deliveryFilter,
    search: search.trim() || undefined,
  });

  const createMut = useCreateRequirementMutation();
  const readMut = useMarkRequirementReadMutation();
  const triageMut = useTriageRequirementMutation();

  const [banner, setBanner] = useState<string | null>(null);

  // 新建需求弹窗状态
  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("bom_design");
  const [newDept, setNewDept] = useState("");
  const [newFreq, setNewFreq] = useState("weekly");
  const [newPriority, setNewPriority] = useState("P2");
  const [newScenario, setNewScenario] = useState("");
  const [newExpected, setNewExpected] = useState("");
  const [searchParams, setSearchParams] = useSearchParams();
  const [newAttachments, setNewAttachments] = useState<RequirementImageAttachment[]>([]);
  const [imgUploading, setImgUploading] = useState(false);
  const [imgPreviewUrl, setImgPreviewUrl] = useState<string | null>(null);
  const [shareTip, setShareTip] = useState<string | null>(null);

  useEffect(() => {
    const mode = searchParams.get("mode");
    const deptParam = searchParams.get("dept");
    if (mode === "submit") {
      if (deptParam) setNewDept(deptParam);
      setCreateOpen(true);
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const handleUploadFiles = async (files: FileList | File[]) => {
    const imgs = Array.from(files).filter((f) => f.type.startsWith("image/"));
    if (imgs.length === 0) return;
    if (newAttachments.length + imgs.length > 5) {
      setBanner("单条需求最多附带 5 张图片");
      return;
    }
    setImgUploading(true);
    try {
      const uploaded: RequirementImageAttachment[] = [];
      for (const f of imgs) {
        uploaded.push(await uploadRequirementImage(f));
      }
      setNewAttachments((prev) => [...prev, ...uploaded].slice(0, 5));
    } catch (e) {
      setBanner(e instanceof Error ? e.message : "图片上传失败");
    } finally {
      setImgUploading(false);
    }
  };

  const handleCopyShare = async (asDingTalk: boolean) => {
    const qs = new URLSearchParams({ mode: "submit" });
    if (department && department !== "all") qs.set("dept", department);
    const url = `${window.location.origin}/requirements?${qs.toString()}`;
    const textToCopy = asDingTalk
      ? `【铁人数智平台 · 全员痛点收集】\n请大家提交日常工作卡点、重复录单或用友/现场问题（支持直接 Ctrl+V 贴截图）：\n${url}`
      : url;
    try {
      await navigator.clipboard.writeText(textToCopy);
      setShareTip(asDingTalk ? "已复制钉钉群话术" : "已复制填报链接");
      setTimeout(() => setShareTip(null), 2200);
    } catch {
      setBanner("剪贴板复制失败，请手动复制浏览器地址栏");
    }
  };

  useEffect(() => {
    if (meta && !newDept) {
      setNewDept(meta.current_user_department);
    }
  }, [meta, newDept]);

  // 详情 / 加工弹窗状态
  const [activeItem, setActiveItem] = useState<RequirementItem | null>(null);
  const [tStatus, setTStatus] = useState("triaged");
  const [tRefinedTitle, setTRefinedTitle] = useState("");
  const [tRefinedPlan, setTRefinedPlan] = useState("");
  const [tOwner, setTOwner] = useState("");
  const [tChannel, setTChannel] = useState("");
  const [tRoute, setTRoute] = useState("");
  const [tRelease, setTRelease] = useState("");
  const [tCompletionNote, setTCompletionNote] = useState("");

  const openDetail = (item: RequirementItem) => {
    setActiveItem(item);
    setTStatus(item.status === "submitted" ? "triaged" : item.status);
    setTRefinedTitle(item.refined_title ?? item.title);
    setTRefinedPlan(item.refined_plan ?? "");
    setTOwner(item.owner_name ?? meta?.current_user_name ?? "");
    setTChannel(item.delivery_channel ?? "");
    setTRoute(item.delivery_route ?? "");
    setTRelease(item.target_release ?? "");
    setTCompletionNote(item.completion_note ?? "");

    if (meta?.can_triage && !item.is_read) {
      void readMut.mutateAsync({ id: item.id, isRead: true });
    }
  };

  const handleCreate = async () => {
    if (!newTitle.trim() || !newScenario.trim()) {
      setBanner("请填写需求标题和当前业务痛点/场景。");
      return;
    }
    try {
      const res = await createMut.mutateAsync({
        title: newTitle.trim(),
        category: newCategory,
        department_name: newDept || undefined,
        frequency: newFreq,
        priority: newPriority,
        business_scenario: newScenario.trim(),
        expected_outcome: newExpected.trim() || undefined,
        source_route: "/requirements",
        attachments: newAttachments,
      });
      setNewAttachments([]);
      setCreateOpen(false);
      setNewTitle("");
      setNewScenario("");
      setNewExpected("");
      setBanner(`已提交需求 ${res.data.req_code}，数字化部将尽快阅办与反馈。`);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : "提交失败");
    }
  };

  const handleSaveTriage = async () => {
    if (!activeItem) return;
    try {
      await triageMut.mutateAsync({
        id: activeItem.id,
        payload: {
          is_read: true,
          status: tStatus,
          is_completed: tStatus === "completed",
          refined_title: tRefinedTitle,
          refined_plan: tRefinedPlan,
          owner_name: tOwner,
          delivery_channel: tChannel || undefined,
          delivery_route: tRoute || undefined,
          target_release: tRelease || undefined,
          completion_note: tCompletionNote || undefined,
        },
      });
      setActiveItem(null);
      setBanner(`需求 ${activeItem.req_code} 加工信息已保存。`);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : "保存加工信息失败");
    }
  };

  const summary = listQuery.data?.summary;
  const rows = listQuery.data?.data ?? [];

  return (
    <div className="flex flex-col gap-4">
      {/* 标题栏 */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="text-xs font-medium text-muted-foreground">
            门户入口 › 消防成套工程数智化共创
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">
            全员需求与业务痛点收集中心
          </h1>
          <p className="text-[13px] text-muted-foreground">
            面向研发/EPC、营销、采购、质量、现场项目与财务全员开放：提报一线痛点，由数字化部阅办加工、明确落地能力模块并跟踪交付闭环。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleCopyShare(false)}
          >
            <Copy className="size-3.5" />
            {shareTip || "分享链接"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleCopyShare(true)}
          >
            <Share2 className="size-3.5" />
            钉钉转发话术
          </Button>
          <Button size="sm" onClick={() => setCreateOpen(true)}>
            <MessageSquarePlus className="size-4" />
            我要提需求
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void listQuery.refetch()}
            disabled={listQuery.isFetching}
          >
            <RefreshCw
              className={`size-3.5 ${listQuery.isFetching ? "animate-spin" : ""}`}
            />
            刷新
          </Button>
        </div>
      </div>

      {banner && (
        <Alert>
          <Sparkles className="size-4" />
          <AlertTitle>操作提示</AlertTitle>
          <AlertDescription>{banner}</AlertDescription>
        </Alert>
      )}

      {/* 4 项汇总 KPI */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-muted-foreground">累计收集需求</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold">
            {summary?.total ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-amber-600">未读待阅办</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-amber-600">
            {summary?.unread_count ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-sky-600">已加工 / 建设中</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-sky-600">
            {summary?.in_progress_count ?? 0}
          </CardContent>
        </Card>
        <Card size="sm">
          <CardHeader className="pb-1">
            <CardTitle className="text-xs text-emerald-600">已完成落地</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-bold text-emerald-600">
            {summary?.completed_count ?? 0}
          </CardContent>
        </Card>
      </div>

      {/* 多维度筛选栏 */}
      <Card size="sm">
        <CardContent className="grid gap-2.5 pt-3 text-xs sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
            <Input
              className="h-8 pl-8 text-xs"
              placeholder="搜标题 / 痛点 / 编号..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <Input
            className="h-8 text-xs"
            placeholder="按提交人筛选..."
            value={submitter}
            onChange={(e) => {
              setSubmitter(e.target.value);
              setPage(1);
            }}
          />

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={department}
            onChange={(e) => {
              setDepartment(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部部门</option>
            {(meta?.departments ?? []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部需求类型</option>
            {(meta?.categories ?? []).map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={isReadFilter}
            onChange={(e) => {
              const v = e.target.value;
              setIsReadFilter(v === "true" || v === "false" ? v : "all");
              setPage(1);
            }}
          >
            <option value="all">阅办状态：全部</option>
            <option value="false">仅看未读</option>
            <option value="true">仅看已读</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            value={isCompletedFilter}
            onChange={(e) => {
              const v = e.target.value;
              setIsCompletedFilter(v === "true" || v === "false" ? v : "all");
              setPage(1);
            }}
          >
            <option value="all">完成状态：全部</option>
            <option value="false">未完成</option>
            <option value="true">已完成</option>
          </select>

          <select
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs sm:col-span-2 lg:col-span-3"
            value={deliveryFilter}
            onChange={(e) => {
              setDeliveryFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">能力提供位置（落地模块）：全部</option>
            {(meta?.delivery_channels ?? []).map((ch) => (
              <option key={ch.value} value={ch.value}>
                {ch.label}
              </option>
            ))}
          </select>
        </CardContent>
      </Card>

      {/* 需求台账列表 */}
      <Card size="sm">
        <CardContent className="p-0">
          {listQuery.isLoading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : rows.length === 0 ? (
            <div className="py-12 text-center text-sm text-muted-foreground">
              暂无匹配的需求记录，点击右上角「我要提需求」提交第一条一线痛点吧。
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b bg-muted/40 text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5">阅办</th>
                    <th className="px-3 py-2.5">需求内容与加工结果</th>
                    <th className="px-3 py-2.5">提交人 / 部门</th>
                    <th className="px-3 py-2.5">需求类型</th>
                    <th className="px-3 py-2.5">完成状态</th>
                    <th className="px-3 py-2.5">能力提供位置</th>
                    <th className="px-3 py-2.5 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {rows.map((item) => {
                    const st = STATUS_LABELS[item.status] ?? {
                      label: item.status,
                      cls: "border-slate-300",
                    };
                    return (
                      <tr key={item.id} className="hover:bg-muted/20">
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          {item.is_read ? (
                            <Badge variant="outline" className="text-[10px] text-muted-foreground">
                              <Eye className="mr-1 size-3" />
                              已读
                            </Badge>
                          ) : (
                            <Badge className="bg-amber-500 text-[10px] text-white">
                              <EyeOff className="mr-1 size-3" />
                              未读
                            </Badge>
                          )}
                        </td>
                        <td className="max-w-md px-3 py-2.5">
                          <div className="flex items-center gap-1.5 font-medium text-foreground">
                            <span className="font-mono text-[11px] text-muted-foreground">
                              {item.req_code}
                            </span>
                            <Badge variant="outline" className="text-[10px]">
                              {item.priority}
                            </Badge>
                            <span className="truncate">
                              {item.refined_title || item.title}
                            </span>
                          </div>
                          <div className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground">
                            {item.refined_plan || item.business_scenario}
                          {item.attachments && item.attachments.length > 0 && (
                            <div className="mt-1.5 flex flex-wrap gap-1.5">
                              {item.attachments.map((img) => (
                                <button
                                  key={img.url}
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setImgPreviewUrl(img.url);
                                  }}
                                  className="overflow-hidden rounded border border-slate-200 hover:ring-2 hover:ring-blue-400"
                                  title={`点击查看大图：${img.name}`}
                                >
                                  <img
                                    src={img.url}
                                    alt={img.name}
                                    className="h-9 w-14 object-cover"
                                  />
                                </button>
                              ))}
                            </div>
                          )}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <div className="font-medium">{item.submitter_name}</div>
                          <div className="text-[11px] text-muted-foreground">
                            {item.department_name}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <Badge variant="secondary" className="text-[10px]">
                            {item.category_label}
                          </Badge>
                          <div className="mt-0.5 text-[10px] text-muted-foreground">
                            {FREQ_LABELS[item.frequency] ?? item.frequency}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 whitespace-nowrap">
                          <Badge variant="outline" className={`text-[10px] ${st.cls}`}>
                            {item.is_completed && (
                              <CheckCircle2 className="mr-1 size-3" />
                            )}
                            {st.label}
                          </Badge>
                          {item.target_release && (
                            <div className="mt-0.5 text-[10px] text-muted-foreground">
                              排期: {item.target_release}
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          {item.delivery_channel_label ? (
                            <div className="space-y-1">
                              <div className="font-medium text-sky-700 dark:text-sky-400">
                                {item.delivery_channel_label}
                              </div>
                              {item.delivery_route && (
                                <Link
                                  to={item.delivery_route}
                                  className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
                                >
                                  直达能力入口
                                  <ExternalLink className="size-3" />
                                </Link>
                              )}
                            </div>
                          ) : (
                            <span className="text-muted-foreground">待评估归属</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap">
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={() => openDetail(item)}
                          >
                            <ClipboardCheck className="size-3.5" />
                            {meta?.can_triage ? "阅办与加工" : "查看详情"}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 新建需求弹窗 */}
      {createOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-xl rounded-xl border bg-background p-5 shadow-xl">
            <h2 className="text-base font-semibold">提交一线业务需求 / 痛点</h2>
            <p className="mt-1 text-xs text-muted-foreground">
              提交人：{meta?.current_user_name ?? "当前用户"}（自动关联账号）
            </p>
            <div className="mt-4 space-y-3 text-xs">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">所属部门</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newDept}
                    onChange={(e) => setNewDept(e.target.value)}
                  >
                    {(meta?.departments ?? []).map((d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">需求类型</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                  >
                    {(meta?.categories ?? []).map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">需求标题（一句话说清要解决什么）*</span>
                <Input
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="例：储能项目 BOM 变更后自动通知采购核对在途订单"
                />
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">痛点发生频率</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newFreq}
                    onChange={(e) => setNewFreq(e.target.value)}
                  >
                    <option value="daily">每天发生</option>
                    <option value="weekly">每周发生</option>
                    <option value="monthly">每月发生</option>
                    <option value="project">按项目发生</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">建议优先级</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={newPriority}
                    onChange={(e) => setNewPriority(e.target.value)}
                  >
                    <option value="P0">P0 紧急阻断业务</option>
                    <option value="P1">P1 高频高价值</option>
                    <option value="P2">P2 常规提效优化</option>
                    <option value="P3">P3 远期建议</option>
                  </select>
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">当前痛点与业务场景 *</span>
                <Textarea
                  rows={3}
                  value={newScenario}
                  onChange={(e) => setNewScenario(e.target.value)}
                  placeholder="请描述目前怎么做、卡在哪里、涉及哪类单据（如销售订单/BOM/发货单/现场调试）..."
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">期望效果 / 省时或防错目标（选填）</span>
                <Textarea
                  rows={2}
                  value={newExpected}
                  onChange={(e) => setNewExpected(e.target.value)}
                  placeholder="例：减少每周 2 小时人工核对，避免漏发配件..."
                />
              </label>
            </div>

            <div
              onPaste={(e) => {
                const items = e.clipboardData?.items;
                if (!items) return;
                const fs: File[] = [];
                for (const it of Array.from(items)) {
                  if (it.type.startsWith("image/")) {
                    const f = it.getAsFile();
                    if (f) fs.push(f);
                  }
                }
                if (fs.length > 0) {
                  e.preventDefault();
                  void handleUploadFiles(fs);
                }
              }}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (e.dataTransfer.files?.length) {
                  void handleUploadFiles(e.dataTransfer.files);
                }
              }}
              className="mt-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-3 text-xs dark:border-border dark:bg-muted/30"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-medium text-slate-700 dark:text-foreground">
                  <ImagePlus className="size-4 text-blue-600" />
                  图片导入（支持 Ctrl+V 粘贴截图 / 拖拽 / 选图，最多 5 张）
                </span>
                <label className="cursor-pointer rounded-md border border-blue-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-50">
                  {imgUploading ? "上传中..." : "选择图片"}
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    className="hidden"
                    onChange={(e) => {
                      if (e.target.files?.length) {
                        void handleUploadFiles(e.target.files);
                        e.target.value = "";
                      }
                    }}
                  />
                </label>
              </div>
              {newAttachments.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {newAttachments.map((img, i) => (
                    <div
                      key={img.url}
                      className="relative overflow-hidden rounded-lg border border-slate-200"
                    >
                      <img
                        src={img.url}
                        alt={img.name}
                        className="h-14 w-20 object-cover"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setNewAttachments((prev) =>
                            prev.filter((_, idx) => idx !== i),
                          )
                        }
                        className="absolute top-0.5 right-0.5 rounded bg-slate-900/75 px-1 text-[10px] text-white"
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setCreateOpen(false)}>
                取消
              </Button>
              <Button
                size="sm"
                onClick={() => void handleCreate()}
                disabled={createMut.isPending}
              >
                {createMut.isPending ? "提交中..." : "确认提交"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 阅办与加工弹窗 */}
      {activeItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border bg-background p-5 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold">
                {activeItem.req_code} · {activeItem.title}
              </h2>
              <Badge variant="secondary">{activeItem.department_name}</Badge>
            </div>

            <div className="mt-3 rounded-lg bg-muted/40 p-3 text-xs space-y-1.5">
              <div>
                <span className="text-muted-foreground">提交人：</span>
                {activeItem.submitter_name}（{activeItem.category_label}）
              </div>
              <div>
                <span className="text-muted-foreground">原始痛点：</span>
                {activeItem.business_scenario}
              </div>
              {activeItem.expected_outcome && (
                <div>
                  <span className="text-muted-foreground">期望效果：</span>
                  {activeItem.expected_outcome}
                </div>
              )}
            </div>

            <div className="mt-4 space-y-3 text-xs">
              <div className="font-semibold text-foreground">
                数字化部加工与能力归属信息
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-muted-foreground">处理/完成状态</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={tStatus}
                    disabled={!meta?.can_triage}
                    onChange={(e) => setTStatus(e.target.value)}
                  >
                    <option value="submitted">待受理</option>
                    <option value="triaged">已加工评估</option>
                    <option value="in_progress">建设中</option>
                    <option value="completed">已完成落地</option>
                    <option value="rejected">暂不纳入</option>
                  </select>
                </label>

                <label className="space-y-1">
                  <span className="text-muted-foreground">在哪里提供能力（归属模块）</span>
                  <select
                    className="h-8 w-full rounded-lg border border-input bg-background px-2"
                    value={tChannel}
                    disabled={!meta?.can_triage}
                    onChange={(e) => {
                      const val = e.target.value;
                      setTChannel(val);
                      const found = meta?.delivery_channels.find((c) => c.value === val);
                      if (found?.default_route) {
                        setTRoute(found.default_route);
                      }
                    }}
                  >
                    <option value="">待评估归属</option>
                    {(meta?.delivery_channels ?? []).map((ch) => (
                      <option key={ch.value} value={ch.value}>
                        {ch.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <label className="space-y-1">
                  <span className="text-muted-foreground">直达能力入口路径</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tRoute}
                    onChange={(e) => setTRoute(e.target.value)}
                    placeholder="如 /purchase/bom-gate"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">承接负责人</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tOwner}
                    onChange={(e) => setTOwner(e.target.value)}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-muted-foreground">计划版本 / 排期</span>
                  <Input
                    className="h-8 text-xs"
                    disabled={!meta?.can_triage}
                    value={tRelease}
                    onChange={(e) => setTRelease(e.target.value)}
                    placeholder="如 v1.2 / 2027-01"
                  />
                </label>
              </div>

              <label className="block space-y-1">
                <span className="text-muted-foreground">加工后的标准需求名</span>
                <Input
                  className="h-8 text-xs"
                  disabled={!meta?.can_triage}
                  value={tRefinedTitle}
                  onChange={(e) => setTRefinedTitle(e.target.value)}
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">加工分析与落地方案</span>
                <Textarea
                  rows={3}
                  disabled={!meta?.can_triage}
                  value={tRefinedPlan}
                  onChange={(e) => setTRefinedPlan(e.target.value)}
                  placeholder="记录拆解后的技术方案、数据来源或跨部门协同规则..."
                />
              </label>

              <label className="block space-y-1">
                <span className="text-muted-foreground">完成交付说明（全员可见）</span>
                <Textarea
                  rows={2}
                  disabled={!meta?.can_triage}
                  value={tCompletionNote}
                  onChange={(e) => setTCompletionNote(e.target.value)}
                  placeholder="完成后说明如何使用及所在菜单位置..."
                />
              </label>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setActiveItem(null)}>
                关闭
              </Button>
              {meta?.can_triage && (
                <Button
                  size="sm"
                  onClick={() => void handleSaveTriage()}
                  disabled={triageMut.isPending}
                >
                  {triageMut.isPending ? "保存中..." : "保存加工与状态"}
                </Button>
              )}
            </div>
          </div>
        </div>
      )}
      {imgPreviewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/80 p-6"
          onClick={() => setImgPreviewUrl(null)}
        >
          <img
            src={imgPreviewUrl}
            alt="附件大图预览"
            className="max-h-[85vh] max-w-[90vw] rounded-xl bg-white shadow-2xl"
          />
        </div>
      )}
    </div>
  );
}
