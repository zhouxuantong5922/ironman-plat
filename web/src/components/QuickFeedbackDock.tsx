import {
  Check,
  Copy,
  ExternalLink,
  ImagePlus,
  MessageSquarePlus,
  Share2,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import {
  type RequirementImageAttachment,
  uploadRequirementImage,
  useCreateRequirementMutation,
  useRequirementMetaQuery,
} from "../api/requirements";

export function QuickFeedbackDock() {
  const location = useLocation();
  const navigate = useNavigate();
  const { data: meta } = useRequirementMetaQuery();
  const createMut = useCreateRequirementMutation();

  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("bom_design");
  const [departmentName, setDepartmentName] = useState("");
  const [priority, setPriority] = useState("P2");
  const [businessScenario, setBusinessScenario] = useState("");
  const [expectedOutcome, setExpectedOutcome] = useState("");
  const [attachments, setAttachments] = useState<RequirementImageAttachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [copiedType, setCopiedType] = useState<"link" | "dingtalk" | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (meta?.current_user_department && !departmentName) {
      setDepartmentName(meta.current_user_department);
    }
  }, [meta?.current_user_department, departmentName]);

  const handleFiles = async (files: FileList | File[]) => {
    const list = Array.from(files).filter((f) => f.type.startsWith("image/"));
    if (list.length === 0) return;
    if (attachments.length + list.length > 5) {
      setErrMsg("单条需求最多附带 5 张截图/照片");
      return;
    }
    setErrMsg(null);
    setUploading(true);
    try {
      const uploaded: RequirementImageAttachment[] = [];
      for (const f of list) {
        uploaded.push(await uploadRequirementImage(f));
      }
      setAttachments((prev) => [...prev, ...uploaded].slice(0, 5));
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "图片上传失败");
    } finally {
      setUploading(false);
    }
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const files: File[] = [];
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length > 0) {
      e.preventDefault();
      void handleFiles(files);
    }
  };

  const buildShareUrl = () => {
    const origin = window.location.origin;
    const qs = new URLSearchParams({ mode: "submit" });
    if (departmentName) qs.set("dept", departmentName);
    return `${origin}/requirements?${qs.toString()}`;
  };

  const copyText = async (text: string, kind: "link" | "dingtalk") => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedType(kind);
      setTimeout(() => setCopiedType(null), 2000);
    } catch {
      setErrMsg("浏览器未授予剪贴板权限，请手动复制地址栏链接");
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg(null);
    setOkMsg(null);
    if (title.trim().length < 2 || businessScenario.trim().length < 4) {
      setErrMsg("请填写简短标题（≥2字）与痛点描述（≥4字）");
      return;
    }
    try {
      await createMut.mutateAsync({
        title: title.trim(),
        category,
        department_name: departmentName || meta?.current_user_department,
        priority,
        frequency: "weekly",
        business_scenario: businessScenario.trim(),
        expected_outcome: expectedOutcome.trim() || undefined,
        source_route: location.pathname,
        attachments,
      });
      setOkMsg("已提交至全员需求池，数字化部将尽快阅办！");
      setTitle("");
      setBusinessScenario("");
      setExpectedOutcome("");
      setAttachments([]);
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "提交失败");
    }
  };

  return (
    <>
      <div className="fixed top-1/2 right-0 z-40 -translate-y-1/2">
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="group flex flex-col items-center gap-1.5 rounded-l-xl border border-r-0 border-blue-200 bg-blue-600 px-2 py-3 text-xs font-semibold text-white shadow-lg transition hover:bg-blue-700"
          title="快速提报业务痛点或分享需求入口"
        >
          <MessageSquarePlus className="size-4" />
          <span className="[writing-mode:vertical-rl] tracking-widest">
            需求与反馈
          </span>
        </button>
      </div>

      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/35 backdrop-blur-[1px]">
          <div
            className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl dark:bg-card"
            onPaste={handlePaste}
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-border">
              <div>
                <div className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                  <MessageSquarePlus className="size-4 text-blue-600" />
                  <span>需求与痛点快速反馈</span>
                </div>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  当前页面：{location.pathname}（支持 Ctrl+V 直接粘贴截图）
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-muted"
                aria-label="关闭反馈抽屉"
              >
                <X className="size-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/90 px-4 py-2 text-xs dark:border-border dark:bg-muted/30">
              <span className="inline-flex items-center gap-1 text-slate-600 dark:text-muted-foreground">
                <Share2 className="size-3.5 text-blue-600" />
                转发给同事提需求：
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void copyText(buildShareUrl(), "link")}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                >
                  {copiedType === "link" ? (
                    <Check className="size-3 text-emerald-600" />
                  ) : (
                    <Copy className="size-3" />
                  )}
                  {copiedType === "link" ? "已复制链接" : "复制链接"}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void copyText(
                      `【铁人数智平台 · 全员痛点收集】
欢迎大家提交日常工作中的卡点、重复录单或用友/现场问题（支持直接贴截图）：
${buildShareUrl()}`,
                      "dingtalk",
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                >
                  {copiedType === "dingtalk" ? (
                    <Check className="size-3 text-emerald-600" />
                  ) : (
                    <Share2 className="size-3" />
                  )}
                  {copiedType === "dingtalk" ? "已复制话术" : "钉钉群话术"}
                </button>
              </div>
            </div>

            <form
              onSubmit={(e) => void handleSubmit(e)}
              className="flex flex-1 flex-col gap-3 overflow-y-auto p-4 text-xs"
            >
              {errMsg && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-red-700">
                  {errMsg}
                </div>
              )}
              {okMsg && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-700">
                  {okMsg}
                </div>
              )}

              <div>
                <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                  需求/痛点标题 *
                </label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="例如：3C证书临期无提醒导致现场验收卡住"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none dark:border-border dark:bg-background"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                    归属部门
                  </label>
                  <select
                    value={departmentName}
                    onChange={(e) => setDepartmentName(e.target.value)}
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-2 text-xs dark:border-border dark:bg-background"
                  >
                    {(meta?.departments ?? ["工程技术中心", "营销中心", "采购部", "质量管理部", "现场项目部"]).map(
                      (d) => (
                        <option key={d} value={d}>
                          {d}
                        </option>
                      ),
                    )}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                    需求类型
                  </label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-2 text-xs dark:border-border dark:bg-background"
                  >
                    {(meta?.categories ?? []).map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                  紧急程度
                </label>
                <div className="grid grid-cols-4 gap-1.5">
                  {[
                    { v: "P0", l: "P0 紧急" },
                    { v: "P1", l: "P1 高优" },
                    { v: "P2", l: "P2 常规" },
                    { v: "P3", l: "P3 建议" },
                  ].map((opt) => (
                    <button
                      key={opt.v}
                      type="button"
                      onClick={() => setPriority(opt.v)}
                      className={`rounded-lg border py-1.5 font-medium transition ${
                        priority === opt.v
                          ? "border-blue-600 bg-blue-50 text-blue-700"
                          : "border-slate-200 text-slate-600 hover:bg-slate-50"
                      }`}
                    >
                      {opt.l}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                  业务痛点与现状描述 *
                </label>
                <textarea
                  rows={3}
                  value={businessScenario}
                  onChange={(e) => setBusinessScenario(e.target.value)}
                  placeholder="描述发生在哪个环节、造成什么返工/延误或手工成本..."
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none dark:border-border dark:bg-background"
                />
              </div>

              <div>
                <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                  期望效果（可选）
                </label>
                <input
                  value={expectedOutcome}
                  onChange={(e) => setExpectedOutcome(e.target.value)}
                  placeholder="例如：提前60天钉钉提醒 / 看板一键导出"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none dark:border-border dark:bg-background"
                />
              </div>

              <div>
                <label className="mb-1 block font-semibold text-slate-700 dark:text-foreground">
                  现场照片 / 报错截图（最多 5 张）
                </label>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    if (e.dataTransfer.files?.length) {
                      void handleFiles(e.dataTransfer.files);
                    }
                  }}
                  onClick={() => fileInputRef.current?.click()}
                  className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-3 py-4 text-center transition ${
                    dragOver
                      ? "border-blue-500 bg-blue-50"
                      : "border-slate-200 bg-slate-50/70 hover:border-blue-400"
                  }`}
                >
                  <ImagePlus className="mb-1 size-5 text-blue-600" />
                  <p className="font-medium text-slate-700">
                    {uploading
                      ? "正在上传图片..."
                      : "点击选图、拖拽到此处，或直接 Ctrl+V 粘贴截图"}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    支持 PNG / JPG / WEBP，单张 ≤ 5MB
                  </p>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/*"
                    multiple
                    className="hidden"
                    onChange={(e) => {
                      if (e.target.files?.length) {
                        void handleFiles(e.target.files);
                        e.target.value = "";
                      }
                    }}
                  />
                </div>

                {attachments.length > 0 && (
                  <div className="mt-2 grid grid-cols-3 gap-2">
                    {attachments.map((img, idx) => (
                      <div
                        key={img.url}
                        className="group relative overflow-hidden rounded-lg border border-slate-200 bg-slate-100"
                      >
                        <img
                          src={img.url}
                          alt={img.name}
                          className="h-16 w-full object-cover"
                        />
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setAttachments((prev) =>
                              prev.filter((_, i) => i !== idx),
                            );
                          }}
                          className="absolute top-1 right-1 rounded bg-slate-900/70 p-0.5 text-white opacity-90 hover:bg-red-600"
                          title="移除图片"
                        >
                          <Trash2 className="size-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-auto flex items-center justify-between gap-2 border-t border-slate-200 pt-3 dark:border-border">
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    navigate("/requirements");
                  }}
                  className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline"
                >
                  <span>查看全部需求台账</span>
                  <ExternalLink className="size-3.5" />
                </button>
                <button
                  type="submit"
                  disabled={createMut.isPending || uploading}
                  className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700 disabled:opacity-50"
                >
                  {createMut.isPending ? "提交中..." : "立即提交"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
