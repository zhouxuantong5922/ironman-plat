import { Check, Copy, Sparkles } from "lucide-react";
import { useState } from "react";
import { PLATFORM_UI_DESIGN_PROMPT } from "../../config/menuManifest";
import { usePortalView } from "../../contexts/PortalViewContext";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "#components/ui/dialog";

export function UiDesignPromptDialog() {
  const { designPromptOpen, setDesignPromptOpen } = usePortalView();
  const [text, setText] = useState(PLATFORM_UI_DESIGN_PROMPT);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // fallback
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <Dialog open={designPromptOpen} onOpenChange={setDesignPromptOpen}>
      <DialogContent className="flex max-h-[86vh] w-[94vw] flex-col gap-3 overflow-hidden p-5 sm:max-w-[780px]">
        <DialogHeader className="shrink-0">
          <div className="flex flex-wrap items-center justify-between gap-2 pr-6">
            <div className="flex items-center gap-2">
              <Badge className="bg-blue-600 text-white">界面设计规范提示词</Badge>
              <DialogTitle className="text-base">
                平台界面与 YS 业务域菜单分域总体设计提示词
              </DialogTitle>
            </div>
            <Button size="sm" onClick={() => void handleCopy()}>
              {copied ? (
                <Check className="size-3.5" />
              ) : (
                <Copy className="size-3.5" />
              )}
              {copied ? "已复制" : "一键复制"}
            </Button>
          </div>
          <DialogDescription className="text-xs">
            已忽略各单步过程提示词，仅保留全平台统一的界面结构、8 大 YS 业务域划分、135 人角色赋权与「待建设明确置灰」设计准则，防止后续开发分散。
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-hidden rounded-xl border border-slate-800 bg-slate-950 p-4">
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            aria-label="界面设计提示词内容"
            className="h-[52vh] w-full resize-none bg-transparent font-mono text-xs leading-relaxed text-slate-100 focus:outline-none"
          />
        </div>

        <DialogFooter className="shrink-0 items-center justify-between sm:justify-between">
          <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <Sparkles className="size-3.5 text-blue-600" />
            React 19 + FastAPI + PostgreSQL 16 + Casdoor OIDC RBAC
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setText(PLATFORM_UI_DESIGN_PROMPT)}
            >
              恢复默认
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setDesignPromptOpen(false)}
            >
              关闭
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
