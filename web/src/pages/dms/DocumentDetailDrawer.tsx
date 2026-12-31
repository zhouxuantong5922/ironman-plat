import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Ban,
  Bot,
  Check,
  Clock,
  Copy,
  CopyPlus,
  ExternalLink,
  FileOutput,
  FileUp,
  FolderOpen,
  History,
  Link2,
  Loader2,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { useState } from "react";
import {
  checkoutDmsDraftApi,
  createDmsShareLinkApi,
  type DmsCodeSegment,
  type DmsDocumentItem,
  type DmsDraftCheckoutItem,
  type DmsGovernanceSettingsItem,
  type DmsReviewerOption,
  type DmsRootZone,
  fetchDmsDocumentDetail,
  generateDmsDocCodesApi,
  recodeDmsDocumentCopyApi,
  revokeDmsShareLinkApi,
  triggerDmsPdfRenderApi,
} from "../../api/dms";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";

interface DocumentDetailDrawerProps {
  readonly docId: string | null;
  readonly canViewSmbSource: boolean;
  readonly controllers?: readonly DmsReviewerOption[];
  readonly managers?: readonly DmsReviewerOption[];
  readonly governance?: DmsGovernanceSettingsItem;
  readonly onClose: () => void;
  readonly onCheckedOut: (checkout: DmsDraftCheckoutItem) => void;
  readonly onStartObsolete: (doc: DmsDocumentItem) => void;
  readonly onStartToAi: (doc: DmsDocumentItem) => void;
  readonly onStartPdfTransfer?: (doc: DmsDocumentItem) => void;
}

const CAD_SOURCE_EXTS = new Set([".dwg", ".dxf", ".sldprt", ".sldasm", ".slddrw"]);

export function DocumentDetailDrawer({
  docId,
  canViewSmbSource,
  controllers = [],
  managers = [],
  governance,
  onClose,
  onCheckedOut,
  onStartObsolete,
  onStartToAi,
  onStartPdfTransfer,
}: DocumentDetailDrawerProps) {
  const queryClient = useQueryClient();
  const [showCheckoutPanel, setShowCheckoutPanel] = useState(false);
  const [checkoutBump, setCheckoutBump] = useState<"minor" | "major">("minor");
  const [checkoutBusy, setCheckoutBusy] = useState(false);
  const [freshCheckout, setFreshCheckout] =
    useState<DmsDraftCheckoutItem | null>(null);

  const [showShareForm, setShowShareForm] = useState(false);
  const [recipientOrg, setRecipientOrg] = useState("");
  const [expiresDays, setExpiresDays] = useState("7");
  const [shareRemark, setShareRemark] = useState("");
  const [shareBusy, setShareBusy] = useState(false);

  // 改编码另存新份（不覆盖原正式文档）
  const [showRecodePanel, setShowRecodePanel] = useState(false);
  const [recodeCode, setRecodeCode] = useState("");
  const [recodeSegments, setRecodeSegments] = useState<readonly DmsCodeSegment[]>([]);
  const [recodeFormula, setRecodeFormula] = useState("");
  const [recodeTitle, setRecodeTitle] = useState("");
  const [recodeReason, setRecodeReason] = useState("");
  const [recodeControllerId, setRecodeControllerId] = useState("");
  const [recodeManagerId, setRecodeManagerId] = useState("");
  const [recodeBusy, setRecodeBusy] = useState(false);
  const [pdfRenderBusy, setPdfRenderBusy] = useState(false);

  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: ["dms", "document-detail", docId],
    queryFn: () => fetchDmsDocumentDetail(docId!),
    enabled: Boolean(docId),
  });

  if (!docId) return null;

  const detail = detailQuery.data;
  const doc = detail?.document;

  const copyVal = async (k: string, v: string) => {
    try {
      await navigator.clipboard.writeText(v);
      setCopiedId(k);
      window.setTimeout(() => setCopiedId((p) => (p === k ? null : p)), 1600);
    } catch {
      // ignore
    }
  };

  const handleCheckoutDraft = async () => {
    if (!doc) return;
    setCheckoutBusy(true);
    setMsg(null);
    try {
      const co = await checkoutDmsDraftApi(doc.id, checkoutBump);
      setFreshCheckout(co);
      setShowCheckoutPanel(false);
      setMsg(
        `正式区 ${co.base_version} 原版保持不变！NAS 已自动拷贝一份修订草稿至您的 home：${co.draft_nas_path}，请前往群晖修改后再提交移交。`,
      );
      await queryClient.invalidateQueries({ queryKey: ["dms"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "检出修订草稿失败");
    } finally {
      setCheckoutBusy(false);
    }
  };

  const handleCreateShare = async () => {
    if (!doc || !recipientOrg.trim()) return;
    setShareBusy(true);
    setMsg(null);
    try {
      await createDmsShareLinkApi(doc.id, {
        recipient_org: recipientOrg.trim(),
        expires_days: Math.min(30, Math.max(1, Number(expiresDays) || 7)),
        remark: shareRemark.trim() || undefined,
      });
      setRecipientOrg("");
      setShareRemark("");
      setShowShareForm(false);
      setMsg("已生成群晖受控外发链接与提取码（外部下载流量直走群晖）。");
      await queryClient.invalidateQueries({ queryKey: ["dms"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "创建外发链接失败");
    } finally {
      setShareBusy(false);
    }
  };

  const handleRevokeShare = async (linkId: string) => {
    setShareBusy(true);
    try {
      await revokeDmsShareLinkApi(linkId);
      setMsg("已提前吊销该外发链接。");
      await queryClient.invalidateQueries({ queryKey: ["dms"] });
    } finally {
      setShareBusy(false);
    }
  };

  const handleGenerateRecode = async () => {
    if (!doc) return;
    setRecodeBusy(true);
    setMsg(null);
    try {
      const res = await generateDmsDocCodesApi({
        root_zone: doc.root_zone as DmsRootZone,
        dept_name: doc.dept_name || undefined,
        project_code: doc.project_code || undefined,
        project_subdir: doc.project_subdir || undefined,
        category: doc.project_subdir || undefined,
        ai_category: doc.root_zone === "AI_知识语料库" ? doc.project_subdir || undefined : undefined,
        count: 1,
        exclude_codes: [doc.doc_code],
      });
      if (res.items[0]) {
        setRecodeCode(res.items[0].doc_code);
        setRecodeSegments(res.items[0].segments);
        setRecodeFormula(res.formula);
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "自动生成新编码失败");
    } finally {
      setRecodeBusy(false);
    }
  };

  const updateRecodeSegment = (idx: number, val: string) => {
    const next = recodeSegments.map((s, i) =>
      i === idx ? { ...s, value: val.toUpperCase().replace(/[^A-Z0-9-]/g, "") } : s,
    );
    setRecodeSegments(next);
    setRecodeCode(next.map((s) => s.value).filter(Boolean).join("-"));
  };

  const handleSubmitRecodeCopy = async () => {
    const needsMgr = Boolean(governance?.require_manager_for_publish);
    const effCtrlId = recodeControllerId || controllers[0]?.id || "";
    const effMgrId = recodeManagerId || managers[0]?.id || "";
    if (!doc || !recodeCode.trim() || !recodeReason.trim() || !effCtrlId) return;
    if (needsMgr && !effMgrId) return;
    setRecodeBusy(true);
    setMsg(null);
    try {
      const req = await recodeDmsDocumentCopyApi(doc.id, {
        new_doc_code: recodeCode.trim(),
        new_title: recodeTitle.trim() || undefined,
        change_reason: recodeReason.trim(),
        controller_id: effCtrlId,
        manager_id: needsMgr ? effMgrId : undefined,
      });
      setShowRecodePanel(false);
      setRecodeReason("");
      setMsg(
        `已按新编码 ${req.doc_code} 另存新份并提交审批单 ${req.req_no}！原正式文档（${doc.doc_code}）完整保留，未被覆盖。`,
      );
      await queryClient.invalidateQueries({ queryKey: ["dms"] });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "改编码另存新份失败");
    } finally {
      setRecodeBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/45">
      <div className="flex h-full w-full max-w-2xl flex-col border-l bg-background shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b px-5 py-3.5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="truncate text-base font-semibold">
                {doc?.title || "文档详情"}
              </h3>
              {doc && (
                <Badge
                  variant={doc.status === "active" ? "default" : "destructive"}
                  className="font-mono text-[11px]"
                >
                  {doc.status === "active"
                    ? `现行唯一有效版 ${doc.current_version}`
                    : `已作废封存 ${doc.current_version}`}
                </Badge>
              )}
            </div>
            {doc && (
              <div className="mt-1 truncate font-mono text-[11px] text-muted-foreground">
                {doc.doc_code} · {doc.nas_path}
              </div>
            )}
          </div>
          <Button size="icon" variant="ghost" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4 text-xs">
          {detailQuery.isLoading && (
            <div className="flex items-center justify-center gap-2 py-12 text-muted-foreground">
              <Loader2 className="size-5 animate-spin" />
              <span>正在加载文档版本时间轴与审计流水...</span>
            </div>
          )}

          {msg && (
            <div className="rounded-lg border border-sky-300 bg-sky-50 px-3 py-2 text-sky-800 dark:border-sky-800 dark:bg-sky-950/30 dark:text-sky-200">
              {msg}
            </div>
          )}

          {freshCheckout && (
            <div className="space-y-2 rounded-xl border border-emerald-300 bg-emerald-50/70 p-3 dark:border-emerald-800 dark:bg-emerald-950/30">
              <div className="font-semibold text-emerald-800 dark:text-emerald-200">
                修订草稿已拷贝到您的 home（{freshCheckout.base_version} → {freshCheckout.target_version}）
              </div>
              <code className="block truncate font-mono text-[11px]">
                {freshCheckout.draft_nas_path}
              </code>
              <div className="flex flex-wrap gap-2">
                <a
                  href={freshCheckout.synology_open_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                >
                  <ExternalLink className="size-3" />
                  跳群晖修改这份草稿
                </a>
                <Button
                  size="xs"
                  onClick={() => onCheckedOut(freshCheckout)}
                >
                  改完了 · 立即提交移交审核
                </Button>
              </div>
            </div>
          )}

          {doc && detail && (() => {
            const isCadSource =
              CAD_SOURCE_EXTS.has((doc.file_ext || "").toLowerCase()) ||
              doc.project_subdir === "工程源图_CAD与SW";
            return (
            <>
              {isCadSource && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                  <span>
                    <strong>工程原图受控保护：</strong>
                    本文件为原生工程源图（经评审入库），<strong>严禁直接对外转发</strong>；对外发图请使用对应的 PDF 正式发布版。
                  </span>
                  {onStartPdfTransfer && doc.status === "active" && (
                    <Button
                      size="xs"
                      variant="outline"
                      className="border-amber-400 bg-background"
                      onClick={() => onStartPdfTransfer(doc)}
                    >
                      <FileOutput className="size-3" />
                      去移交 PDF 发布版
                    </Button>
                  )}
                </div>
              )}

              {/* 快捷操作按钮条（全部直跳群晖或 NAS 内部移交，零流量过平台） */}
              <div className="flex flex-wrap items-center gap-2">
                <a
                  href={doc.synology_open_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground hover:bg-primary/90"
                >
                  <ExternalLink className="size-3.5" />
                  跳转群晖查看 / 下载
                </a>

                {doc.status === "active" && (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setShowCheckoutPanel((v) => !v)}
                    >
                      <FileUp className="size-3.5" />
                      检出修订草稿 (升版)
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        const opening = !showRecodePanel;
                        setShowRecodePanel(opening);
                        if (opening && !recodeCode) {
                          setRecodeTitle(doc.title);
                          void handleGenerateRecode();
                        }
                      }}
                    >
                      <CopyPlus className="size-3.5" />
                      改编码另存新份
                    </Button>
                    {isCadSource && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={pdfRenderBusy}
                        onClick={async () => {
                          setPdfRenderBusy(true);
                          setMsg(null);
                          try {
                            const res = await triggerDmsPdfRenderApi(doc.id);
                            setMsg(res.message);
                            if (res.mode === "manual_transfer_fallback" && onStartPdfTransfer) {
                              onStartPdfTransfer(doc);
                            }
                          } catch (err) {
                            setMsg(err instanceof Error ? err.message : "触发 PDF 生成失败");
                          } finally {
                            setPdfRenderBusy(false);
                          }
                        }}
                        title="已接入内网 CAD/SW 渲染节点时自动转 PDF，未接入时引导直接移交 PDF 发布版"
                      >
                        {pdfRenderBusy ? (
                          <Loader2 className="size-3.5 animate-spin" />
                        ) : (
                          <FileOutput className="size-3.5 text-sky-600" />
                        )}
                        生成 / 移交 PDF 版
                      </Button>
                    )}
                    {doc.root_zone !== "AI_知识语料库" && !isCadSource && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => onStartToAi(doc)}
                      >
                        <Bot className="size-3.5" />
                        移交 AI 语料库
                      </Button>
                    )}
                    {isCadSource ? (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled
                        title="工程原图严禁直接对外转发，请使用 PDF 发布版创建外发链接"
                      >
                        <Link2 className="size-3.5" />
                        受控外发（仅限 PDF）
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setShowShareForm((v) => !v)}
                      >
                        <Link2 className="size-3.5" />
                        群晖受控外发
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-rose-600 hover:text-rose-700"
                      onClick={() => onStartObsolete(doc)}
                    >
                      <Ban className="size-3.5" />
                      申请作废
                    </Button>
                  </>
                )}
              </div>

              {/* 检出修订草稿面板（正式区保留原版，NAS 内部拷贝一份到用户 home） */}
              {showCheckoutPanel && doc.status === "active" && (
                <div className="space-y-2.5 rounded-xl border border-primary/30 bg-primary/5 p-3.5">
                  <div className="font-semibold">
                    正式区拷贝草稿到您的 home（正式区 {doc.current_version} 保持不动，确保全员不断供）
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <button
                      type="button"
                      onClick={() => setCheckoutBump("minor")}
                      className={`rounded-lg border p-2.5 text-left ${
                        checkoutBump === "minor"
                          ? "border-primary bg-background ring-1 ring-primary"
                          : "bg-background/60"
                      }`}
                    >
                      <div className="font-semibold">小修订 / 纠错（升小版本）</div>
                      <div className="text-[11px] text-muted-foreground">
                        例：V1.0 → V1.1
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => setCheckoutBump("major")}
                      className={`rounded-lg border p-2.5 text-left ${
                        checkoutBump === "major"
                          ? "border-primary bg-background ring-1 ring-primary"
                          : "bg-background/60"
                      }`}
                    >
                      <div className="font-semibold">重大结构 / 方案变更（升大版本）</div>
                      <div className="text-[11px] text-muted-foreground">
                        例：V1.2 → V2.0
                      </div>
                    </button>
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => setShowCheckoutPanel(false)}
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      disabled={checkoutBusy}
                      onClick={() => void handleCheckoutDraft()}
                    >
                      {checkoutBusy && <Loader2 className="size-3 animate-spin" />}
                      立即拷贝新版草稿到我的 home
                    </Button>
                  </div>
                </div>
              )}

              {/* 改编码另存新份面板（不覆盖原正式文档） */}
              {showRecodePanel && doc.status === "active" && (
                <div className="space-y-2.5 rounded-xl border border-violet-300 bg-violet-50/50 p-3.5 dark:border-violet-800 dark:bg-violet-950/25">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-violet-900 dark:text-violet-200">
                      修改编码 · 另存一份全新受控文档（原文档 {doc.doc_code} 保留不动，绝不覆盖）
                    </div>
                    <Button
                      size="xs"
                      variant="outline"
                      disabled={recodeBusy}
                      onClick={() => void handleGenerateRecode()}
                    >
                      <Sparkles className="size-3 text-amber-500" />
                      自动生成新编码
                    </Button>
                  </div>
                  {recodeFormula && (
                    <div className="text-[11px] text-muted-foreground">
                      编码规则：<code>{recodeFormula}</code>
                    </div>
                  )}
                  {recodeSegments.length > 0 && (
                    <div className="flex flex-wrap items-end gap-1.5">
                      {recodeSegments.map((seg, idx) => (
                        <label key={seg.key} className="space-y-0.5">
                          <span className="block text-[10px] text-muted-foreground">
                            {seg.label}
                          </span>
                          <Input
                            className="h-7 w-24 font-mono text-xs"
                            value={seg.value}
                            onChange={(e) => updateRecodeSegment(idx, e.target.value)}
                          />
                        </label>
                      ))}
                    </div>
                  )}
                  <div className="grid gap-2 sm:grid-cols-2">
                    <label className="space-y-1">
                      <span className="text-muted-foreground">最终新文档编码 *</span>
                      <Input
                        className="h-8 font-mono text-xs font-semibold"
                        value={recodeCode}
                        onChange={(e) => setRecodeCode(e.target.value.toUpperCase())}
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="text-muted-foreground">新副本标题（可微调）</span>
                      <Input
                        className="h-8 text-xs"
                        value={recodeTitle}
                        onChange={(e) => setRecodeTitle(e.target.value)}
                      />
                    </label>
                  </div>
                  <Input
                    className="h-8 text-xs"
                    placeholder="改编码另存说明 *（如：归口分类调整，另存新编码副本）"
                    value={recodeReason}
                    onChange={(e) => setRecodeReason(e.target.value)}
                  />
                  <div className="grid gap-2 sm:grid-cols-2">
                    <label className="space-y-1">
                      <span className="text-muted-foreground">归口文控专员 *</span>
                      <select
                        className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                        value={recodeControllerId || controllers[0]?.id || ""}
                        onChange={(e) => setRecodeControllerId(e.target.value)}
                      >
                        {controllers.length === 0 ? (
                          <option value="">尚未配置文控专员角色</option>
                        ) : (
                          controllers.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                              {c.dept_name ? ` · ${c.dept_name}` : ""}
                            </option>
                          ))
                        )}
                      </select>
                    </label>
                    {governance?.require_manager_for_publish && (
                      <label className="space-y-1">
                        <span className="text-muted-foreground">审核部门主管 *</span>
                        <select
                          className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                          value={recodeManagerId || managers[0]?.id || ""}
                          onChange={(e) => setRecodeManagerId(e.target.value)}
                        >
                          {managers.length === 0 ? (
                            <option value="">尚未配置部门主管角色</option>
                          ) : (
                            managers.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.name}
                                {m.dept_name ? ` · ${m.dept_name}` : ""}
                              </option>
                            ))
                          )}
                        </select>
                      </label>
                    )}
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => setShowRecodePanel(false)}
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      disabled={
                        recodeBusy ||
                        !recodeCode.trim() ||
                        !recodeReason.trim() ||
                        !(recodeControllerId || controllers[0]?.id)
                      }
                      onClick={() => void handleSubmitRecodeCopy()}
                    >
                      {recodeBusy && <Loader2 className="size-3 animate-spin" />}
                      按新编码另存新份并送审
                    </Button>
                  </div>
                </div>
              )}

              {/* 工程人员专属万兆 SMB 源图路径 */}
              {canViewSmbSource && doc.smb_source_hint && (
                <div className="flex items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50/70 px-3.5 py-2.5 dark:border-amber-800 dark:bg-amber-950/25">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 font-semibold text-amber-900 dark:text-amber-200">
                      <FolderOpen className="size-3.5" />
                      工程源图万兆 SMB 协作目录（仅工程/研发可见）
                    </div>
                    <code className="mt-0.5 block truncate font-mono text-[11px]">
                      {doc.smb_source_hint}
                    </code>
                  </div>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => void copyVal("smb", doc.smb_source_hint!)}
                  >
                    {copiedId === "smb" ? (
                      <Check className="size-3 text-emerald-600" />
                    ) : (
                      <Copy className="size-3" />
                    )}
                    复制盘符路径
                  </Button>
                </div>
              )}

              {/* 群晖受控外发创建表单 */}
              {showShareForm && doc.status === "active" && (
                <div className="space-y-2.5 rounded-xl border bg-muted/25 p-3.5">
                  <div className="font-semibold">
                    生成群晖受控外发链接（强制密码 + 有效期，下载直走群晖）
                  </div>
                  <div className="grid gap-2.5 sm:grid-cols-3">
                    <label className="space-y-1 sm:col-span-2">
                      <span className="text-muted-foreground">外部接收单位（客户/供应商）*</span>
                      <Input
                        className="h-8 text-xs"
                        placeholder="如：宁德时代新能源 / XX 机加工供应商"
                        value={recipientOrg}
                        onChange={(e) => setRecipientOrg(e.target.value)}
                      />
                    </label>
                    <label className="space-y-1">
                      <span className="text-muted-foreground">有效期（天 1~30）</span>
                      <Input
                        type="number"
                        min={1}
                        max={30}
                        className="h-8 text-xs"
                        value={expiresDays}
                        onChange={(e) => setExpiresDays(e.target.value)}
                      />
                    </label>
                  </div>
                  <Input
                    className="h-8 text-xs"
                    placeholder="备注用途（可选）"
                    value={shareRemark}
                    onChange={(e) => setShareRemark(e.target.value)}
                  />
                  <div className="flex justify-end gap-2">
                    <Button
                      size="xs"
                      variant="ghost"
                      onClick={() => setShowShareForm(false)}
                    >
                      取消
                    </Button>
                    <Button
                      size="xs"
                      disabled={shareBusy || !recipientOrg.trim()}
                      onClick={() => void handleCreateShare()}
                    >
                      生成群晖受控链接
                    </Button>
                  </div>
                </div>
              )}

              {/* 纵向版本演变时间轴 */}
              <div className="space-y-2.5">
                <div className="flex items-center gap-1.5 text-sm font-semibold">
                  <History className="size-4 text-primary" />
                  文档全生命周期版本时间轴（共 {detail.versions.length} 版）
                </div>
                <div className="space-y-2 border-l-2 border-muted pl-4">
                  {detail.versions.map((v) => {
                    const isCurrent = v.status === "current";
                    return (
                      <div
                        key={v.id}
                        className={`rounded-xl border p-3 ${
                          isCurrent
                            ? "border-emerald-300 bg-emerald-50/50 dark:border-emerald-800 dark:bg-emerald-950/20"
                            : "bg-muted/20"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Badge
                              variant={
                                isCurrent
                                  ? "default"
                                  : v.status === "obsolete"
                                    ? "destructive"
                                    : "outline"
                              }
                              className="font-mono"
                            >
                              {v.version_no}
                            </Badge>
                            <span className="font-medium">
                              {isCurrent
                                ? "当前唯一生效版"
                                : v.status === "obsolete"
                                  ? "已作废封存"
                                  : "历史替代版（已退冷库）"}
                            </span>
                          </div>
                          <a
                            href={v.synology_open_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                          >
                            <ExternalLink className="size-3" />
                            去群晖查看
                          </a>
                        </div>
                        {v.change_summary && (
                          <p className="mt-1.5 text-foreground">
                            变更说明：{v.change_summary}
                          </p>
                        )}
                        <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
                          <span>编制：{v.author_name || "—"}</span>
                          <span>主管审：{v.manager_name || "—"}</span>
                          <span>文控签发：{v.controller_name || "—"}</span>
                          <span>
                            生效：{v.published_at.replace("T", " ").slice(0, 16)}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center gap-1 truncate font-mono text-[10px] text-muted-foreground">
                          <Archive className="size-3 shrink-0" />
                          <span className="truncate">{v.nas_path}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* 群晖受控外发链接台账 */}
              {detail.share_links.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center gap-1.5 text-sm font-semibold">
                    <ShieldCheck className="size-4 text-primary" />
                    群晖受控外发台账（{detail.share_links.length}）
                  </div>
                  <div className="space-y-2">
                    {detail.share_links.map((s) => (
                      <div
                        key={s.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/20 p-2.5 text-[11px]"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-1.5 font-medium">
                            <span>{s.recipient_org}</span>
                            <Badge variant={s.is_active ? "secondary" : "outline"}>
                              {s.is_active ? "有效" : "已失效/吊销"}
                            </Badge>
                          </div>
                          <div className="font-mono text-[10px] text-muted-foreground">
                            提取码：<strong>{s.share_password}</strong> · 有效至{" "}
                            {s.expires_at.slice(0, 10)} · {s.share_url}
                          </div>
                        </div>
                        <div className="flex items-center gap-1">
                          <Button
                            size="xs"
                            variant="outline"
                            onClick={() =>
                              void copyVal(
                                s.id,
                                `文档：${doc.title} (${s.version_no})\n链接：${s.share_url}\n提取码：${s.share_password}\n有效期至：${s.expires_at.slice(0, 10)}`,
                              )
                            }
                          >
                            {copiedId === s.id ? "已复制" : "复制分享信息"}
                          </Button>
                          {s.is_active && (
                            <Button
                              size="xs"
                              variant="ghost"
                              className="text-rose-600"
                              disabled={shareBusy}
                              onClick={() => void handleRevokeShare(s.id)}
                            >
                              吊销
                            </Button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 审计流水 */}
              {detail.audits.length > 0 && (
                <div className="space-y-1.5">
                  <div className="flex items-center gap-1.5 text-sm font-semibold">
                    <Clock className="size-4 text-muted-foreground" />
                    最近移交与审批审计流水
                  </div>
                  <div className="space-y-1">
                    {detail.audits.slice(0, 12).map((a) => (
                      <div
                        key={a.id}
                        className="flex items-center justify-between gap-2 rounded border bg-muted/10 px-2.5 py-1.5 text-[11px]"
                      >
                        <span className="truncate">
                          <strong>{a.actor_name}</strong> · {a.summary}
                        </span>
                        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                          {a.created_at.replace("T", " ").slice(5, 16)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
            );
          })()}
        </div>
      </div>
    </div>
  );
}
