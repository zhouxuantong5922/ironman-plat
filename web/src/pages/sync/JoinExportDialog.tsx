import {
  AlertCircle,
  Download,
  FileSpreadsheet,
  Search,
} from "lucide-react";
import { useMemo, useState } from "react";
import {
  buildJoinExportDownloadUrl,
  type JoinExportPresetKey,
  type JoinExportPreviewData,
  previewJoinExportApi,
  useJoinExportPresetsQuery,
} from "../../api/sync";
import { Alert, AlertDescription, AlertTitle } from "#components/ui/alert";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";
import { Input } from "#components/ui/input";
import { StatusToneBadge } from "../gross-margin/StatusToneBadge";

export function JoinExportDialog({
  open,
  onClose,
}: {
  readonly open: boolean;
  readonly onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      {open && <JoinExportDialogBody onClose={onClose} />}
    </Dialog>
  );
}

function JoinExportDialogBody({
  onClose,
}: {
  readonly onClose: () => void;
}) {
  const currentYear = useMemo(() => new Date().getFullYear(), []);
  const presetsQuery = useJoinExportPresetsQuery(true);
  const presets = presetsQuery.data ?? [];

  const [preset, setPreset] = useState<JoinExportPresetKey>("sales_order_bom");
  const [dateFrom, setDateFrom] = useState(`${currentYear}-01-01`);
  const [dateTo, setDateTo] = useState(`${currentYear}-12-31`);
  const [projectCode, setProjectCode] = useState("");
  const [search, setSearch] = useState("");
  const [joinMode, setJoinMode] = useState<"left" | "inner">("left");
  const [partSize, setPartSize] = useState(45000);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [preview, setPreview] = useState<JoinExportPreviewData | null>(null);

  const handlePreview = async () => {
    setPreviewing(true);
    setPreviewError(null);
    try {
      const data = await previewJoinExportApi({
        preset,
        dateFrom: dateFrom || undefined,
        dateTo: dateTo || undefined,
        projectCode: projectCode.trim() || undefined,
        search: search.trim() || undefined,
        joinMode,
        partSize,
      });
      setPreview(data);
    } catch (err) {
      setPreviewError(
        err instanceof Error ? err.message : "预估联表导出范围失败",
      );
    } finally {
      setPreviewing(false);
    }
  };

  const triggerDownload = (partNum: number) => {
    const href = buildJoinExportDownloadUrl({
      preset,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      projectCode: projectCode.trim() || undefined,
      search: search.trim() || undefined,
      joinMode,
      part: partNum,
      partSize,
    });
    const link = document.createElement("a");
    link.href = href;
    link.download = "";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <DialogContent
      showCloseButton={false}
      className="flex h-[86vh] w-[94vw] flex-col gap-4 overflow-hidden p-5 sm:max-w-[min(94vw,1080px)]"
    >
      <DialogHeader className="shrink-0">
        <DialogTitle className="flex items-center gap-2">
          <FileSpreadsheet className="size-5 text-primary" />
          组合关联流式导出向导（UTF-8 BOM CSV · 自动分卷 &lt;5 万行）
        </DialogTitle>
        <DialogDescription>
          后端采用流式分批读取（StreamingResponse）防止大导出 OOM；先预估命中行数与分卷，再按卷下载。
        </DialogDescription>
      </DialogHeader>

      <div className="min-h-0 flex-1 space-y-4 overflow-auto pr-1 text-xs">
        {/* 1. 组合预设 */}
        <div className="space-y-2">
          <div className="font-semibold text-foreground">
            第一步：选择联表组合预设
          </div>
          <div className="grid gap-2 md:grid-cols-2">
            {presets.map((p) => {
              const selected = preset === p.key;
              return (
                <button
                  key={p.key}
                  type="button"
                  onClick={() => {
                    setPreset(p.key);
                    setPartSize(p.default_part_size);
                    setPreview(null);
                  }}
                  className={`rounded-xl border p-3 text-left transition-colors ${
                    selected
                      ? "border-primary bg-primary/5"
                      : "bg-card hover:bg-muted/30"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      {p.title}
                    </span>
                    <StatusToneBadge tone={selected ? "info" : "neutral"}>
                      {p.column_count} 列中文表头
                    </StatusToneBadge>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                    {p.join_rule}
                  </div>
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {p.description}
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* 2. 筛选条件 */}
        <div className="space-y-2.5 rounded-xl border bg-muted/20 p-3">
          <div className="font-semibold text-foreground">
            第二步：设定导出筛选范围与分卷上限
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            <label className="space-y-1">
              <span className="text-muted-foreground">起始单据日期</span>
              <Input
                type="date"
                className="h-8 text-xs"
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">截止单据日期</span>
              <Input
                type="date"
                className="h-8 text-xs"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">项目编码（可选）</span>
              <Input
                className="h-8 text-xs font-mono"
                placeholder="如 IMX2511..."
                value={projectCode}
                onChange={(e) => {
                  setProjectCode(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">关键词（单号/客户/物料）</span>
              <Input
                className="h-8 text-xs"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPreview(null);
                }}
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">连接方式</span>
              <select
                className="h-8 w-full rounded-lg border border-input bg-background px-2 text-xs"
                value={joinMode}
                onChange={(e) => {
                  setJoinMode(e.target.value === "inner" ? "inner" : "left");
                  setPreview(null);
                }}
              >
                <option value="left">LEFT JOIN（保留主表未匹配行）</option>
                <option value="inner">INNER JOIN（仅导出双表匹配行）</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">单卷行数上限 (100~50000)</span>
              <Input
                type="number"
                min={100}
                max={50000}
                className="h-8 text-xs"
                value={partSize}
                onChange={(e) => {
                  setPartSize(
                    Math.min(50000, Math.max(100, Number(e.target.value) || 45000)),
                  );
                  setPreview(null);
                }}
              />
            </label>
          </div>

          <div className="pt-1">
            <Button
              size="sm"
              disabled={previewing}
              onClick={() => void handlePreview()}
            >
              <Search className="size-3.5" />
              {previewing ? "正在预估行数…" : "预估导出范围与分卷"}
            </Button>
          </div>
        </div>

        {previewError && (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertTitle>预估失败</AlertTitle>
            <AlertDescription>{previewError}</AlertDescription>
          </Alert>
        )}

        {/* 3. 分卷下载 */}
        {preview && (
          <div className="space-y-2.5 rounded-xl border border-primary/30 bg-primary/5 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-foreground">
                第三步：预估结果与流式分卷下载
              </span>
              <span className="text-muted-foreground">
                主表命中 <strong>{preview.left_count.toLocaleString("zh-CN")}</strong>{" "}
                行（已匹配 {preview.matched_left_count.toLocaleString("zh-CN")} / 未匹配{" "}
                {preview.unmatched_left_count.toLocaleString("zh-CN")}）· 展开总计{" "}
                <strong className="text-primary">
                  {preview.total_rows.toLocaleString("zh-CN")}
                </strong>{" "}
                行 · 共 <strong>{preview.total_parts}</strong> 卷
              </span>
            </div>

            {preview.parts.length === 0 ? (
              <div className="rounded-lg border border-dashed bg-background px-3 py-4 text-center text-muted-foreground">
                当前条件下展开行数为 0，无需下载。
              </div>
            ) : (
              <div className="flex flex-wrap gap-2">
                {preview.parts.map((pt) => (
                  <Button
                    key={pt.part}
                    size="sm"
                    variant="outline"
                    onClick={() => triggerDownload(pt.part)}
                  >
                    <Download className="size-3.5" />
                    下载第 {pt.part} 卷（第 {pt.from_row.toLocaleString("zh-CN")}~
                    {pt.to_row.toLocaleString("zh-CN")} 行，共{" "}
                    {pt.row_count.toLocaleString("zh-CN")} 行）
                  </Button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <DialogFooter className="shrink-0">
        <Button variant="outline" onClick={onClose}>
          关闭
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
