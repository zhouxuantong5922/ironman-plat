import {
  Archive,
  ArrowRight,
  Ban,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  CopyPlus,
  ExternalLink,
  FilePlus2,
  FileUp,
  FolderOpen,
  Hash,
  Search,
  Sparkles,
} from "lucide-react";
import { useState } from "react";
import type { DmsActionType } from "../../api/dms";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent } from "#components/ui/card";

type FlowScenarioKey = "publish" | "upgrade" | "recode" | "ai_obsolete";

interface FlowStepNode {
  readonly step: number;
  readonly who: string;
  readonly whoTone: string;
  readonly title: string;
  readonly desc: string;
}

interface FlowScenarioDef {
  readonly key: FlowScenarioKey;
  readonly label: string;
  readonly badge: string;
  readonly accentBorder: string;
  readonly accentBg: string;
  readonly summary: string;
  readonly steps: readonly FlowStepNode[];
}

const FLOW_SCENARIOS: readonly FlowScenarioDef[] = [
  {
    key: "publish",
    label: "我要发新文件",
    badge: "首次发布",
    accentBorder: "border-blue-200 dark:border-blue-900",
    accentBg: "bg-blue-50/40 dark:bg-blue-950/20",
    summary: "把你写好的新制度、部门文件或项目图纸正式发给大家用（原文件在你的 home 永久保留）",
    steps: [
      {
        step: 1,
        who: "你在群晖",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "文件先放进你的群晖 home",
        desc: "通过群晖网页或本机 Drive 放进 /homes/你的全拼/；大文件直走内网 NAS，不经过平台上传。",
      },
      {
        step: 2,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "选目标目录 + 勾选文件",
        desc: "点下方「立即发起发布」，选好公司公共/部门/项目等目标区，并勾选 home 里 1 个或多个文件。",
      },
      {
        step: 3,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "自动生成编码（可逐一微调）",
        desc: "系统按规范自动分配编码，可逐个/分段修改；移交时由 NAS 另存新编码副本，绝不覆盖原文件。",
      },
      {
        step: 4,
        who: "审批 → NAS 自动上架",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "主管审批 + 文控核验上架",
        desc: "主管收到钉钉待办卡片一键同意，文控三项核验后由 NAS 自动移入正式受控区对外生效。",
      },
    ],
  },
  {
    key: "upgrade",
    label: "我要修改已发布文件",
    badge: "升版修订",
    accentBorder: "border-emerald-200 dark:border-emerald-900",
    accentBg: "bg-emerald-50/40 dark:bg-emerald-950/20",
    summary: "修改正式区已有文件（V1.0 → V1.1 / V2.0）：先检出草稿改，正式区原版照常不断供",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "找到原文档点「检出修订草稿」",
        desc: "在下方搜索找到目标文档，点开详情后选「小修订 V1.1」或「大改版 V2.0」点击检出。",
      },
      {
        step: 2,
        who: "NAS 自动拷贝",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "新版草稿拷入你的 home",
        desc: "正式区旧版继续保留供车间/同事正常使用；NAS 自动拷贝一份带新版本号的草稿到你 home/待修订草稿/。",
      },
      {
        step: 3,
        who: "群晖修改 → 平台提交",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "改完这份草稿点提交移交",
        desc: "在群晖或本机 Drive 改完这份指定草稿后，回平台顶部草稿条点「改完了 · 提交移交审核」。",
      },
      {
        step: 4,
        who: "审批 → NAS 原子替换",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "旧版入冷库 + 新版上架",
        desc: "主管与文控通过后，NAS 自动把旧版移入冷库（加 _已替代_日期）并把新版上架正式区。",
      },
    ],
  },
  {
    key: "recode",
    label: "我要改编码 / 另存新份",
    badge: "不覆盖原稿",
    accentBorder: "border-violet-200 dark:border-violet-900",
    accentBg: "bg-violet-50/40 dark:bg-violet-950/20",
    summary: "不管是给 home 文件重新编排编码，还是给已发布文档改编码，一律生成另外一份绝不覆盖原文件",
    steps: [
      {
        step: 1,
        who: "两种入口",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "选 home 文件或点开正式文档",
        desc: "未发布稿在「发起移交」勾选；已发布文档在下方点开详情后点击「改编码另存新份」。",
      },
      {
        step: 2,
        who: "系统辅助",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "查看编码规则并自动生成",
        desc: "按所在分区（TR-PUB / TR-DEPT / 项目号 / MSL）自动避重生成下一流水号编码。",
      },
      {
        step: 3,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "逐一或分段微调新编码",
        desc: "可逐段修改前缀、分类/部门码、年份与流水号，并支持点击「另存编码副本到 home」。",
      },
      {
        step: 4,
        who: "NAS 另存新份",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "保留原文件，独立上架新份",
        desc: "NAS 内部拷贝生成全新编码副本送审上架，你的原稿或原正式文档 100% 完整保留不动。",
      },
    ],
  },
  {
    key: "ai_obsolete",
    label: "转 AI 语料 / 历史作废",
    badge: "AI 与冷库",
    accentBorder: "border-slate-300 dark:border-slate-700",
    accentBg: "bg-slate-50/70 dark:bg-slate-900/30",
    summary: "脱敏资料入库喂给内网 AI（WeKnora），或把停产/过期文件安全移入历史归档冷库（只移不删）",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "选择目标文档（或脱敏稿）",
        desc: "转 AI 可选现有非机密正式文档或 home 脱敏稿；作废直接选中要停用的现行正式文档。",
      },
      {
        step: 2,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "明确 AI 分类或作废原因",
        desc: "转 AI 需指定语料分类（国标/脱敏标书/装配SOP/常见问题）；作废需填写停用说明。",
      },
      {
        step: 3,
        who: "主管 + 文控",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "脱敏/合规双级审批",
        desc: "主管确认无客户机密或确认停用无影响，文控专员勾选三项合规核验后一键放行。",
      },
      {
        step: 4,
        who: "NAS 自动搬运",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "入 AI 语料库 / 冷库封存",
        desc: "转 AI 由 NAS 拷贝至 /AI_知识语料库（原版不动）；作废由 NAS 移入冷库加 _已作废_日期，永不物理删除。",
      },
    ],
  },
];

interface DmsProcessGuideProps {
  readonly myNasUsername: string;
  readonly synologyHomeUrl?: string;
  readonly myCheckoutCount: number;
  readonly pendingApprovalCount: number;
  readonly onStartAction: (action: DmsActionType) => void;
  readonly onOpenCodingRules: () => void;
  readonly onJumpTab: (tab: "formal" | "approvals" | "archive") => void;
}

export function DmsProcessGuide({
  myNasUsername,
  synologyHomeUrl,
  myCheckoutCount,
  pendingApprovalCount,
  onStartAction,
  onOpenCodingRules,
  onJumpTab,
}: DmsProcessGuideProps) {
  const [scenarioKey, setScenarioKey] = useState<FlowScenarioKey>("publish");
  const active =
    FLOW_SCENARIOS.find((s) => s.key === scenarioKey) ?? FLOW_SCENARIOS[0];

  const scenarioIcon = (k: FlowScenarioKey) => {
    switch (k) {
      case "publish":
        return <FilePlus2 className="size-3.5" />;
      case "upgrade":
        return <FileUp className="size-3.5" />;
      case "recode":
        return <CopyPlus className="size-3.5" />;
      case "ai_obsolete":
        return <Bot className="size-3.5" />;
    }
  };

  return (
    <Card size="sm" className={`${active.accentBorder} ${active.accentBg}`}>
      <CardContent className="space-y-3 p-3.5 text-xs">
        {/* 顶部场景选择条 */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-semibold text-foreground">
            <Sparkles className="size-4 text-amber-500" />
            <span>操作流程图 · 请点选你现在要办的事：</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {FLOW_SCENARIOS.map((sc) => {
              const selected = sc.key === active.key;
              return (
                <button
                  key={sc.key}
                  type="button"
                  onClick={() => setScenarioKey(sc.key)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                    selected
                      ? "border-primary bg-primary text-primary-foreground shadow-xs"
                      : "bg-background text-foreground hover:border-primary/50 hover:bg-muted/40"
                  }`}
                >
                  {scenarioIcon(sc.key)}
                  <span>{sc.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* 场景一句话解释 */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-background/80 px-3 py-1.5 text-[11px] text-muted-foreground">
          <span>
            <strong className="text-foreground">{active.label}：</strong>
            {active.summary}
          </span>
          <span className="font-mono text-[10px]">
            你的个人目录：/homes/{myNasUsername || "你的全拼"}/
          </span>
        </div>

        {/* 4 步可视化横排流程图 */}
        <div className="grid gap-2 md:grid-cols-4">
          {active.steps.map((st, idx) => (
            <div key={st.step} className="relative flex items-stretch gap-1.5">
              <div className="flex flex-1 flex-col justify-between rounded-xl border bg-background p-3 shadow-2xs">
                <div>
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[11px] font-bold text-primary-foreground">
                      {st.step}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${st.whoTone}`}
                    >
                      {st.who}
                    </span>
                  </div>
                  <div className="mt-2 text-xs font-semibold text-foreground">
                    {st.title}
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                    {st.desc}
                  </p>
                </div>
              </div>
              {idx < active.steps.length - 1 && (
                <div className="hidden items-center justify-center text-muted-foreground/70 md:flex">
                  <ArrowRight className="size-4 shrink-0" />
                </div>
              )}
            </div>
          ))}
        </div>

        {/* 底部直达行动按钮（看完流程直接点着做） */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2.5">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
            <Badge variant="outline" className="gap-1 font-normal">
              <CheckCircle2 className="size-3 text-emerald-600" />
              上传/看图/下载直走群晖零卡顿
            </Badge>
            <Badge variant="outline" className="gap-1 font-normal">
              <Archive className="size-3 text-amber-600" />
              全程只移不删 · 原文件永不覆盖
            </Badge>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {active.key === "publish" && (
              <>
                {synologyHomeUrl && (
                  <a
                    href={synologyHomeUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex h-7 items-center gap-1 rounded-md border bg-background px-2.5 text-[11px] font-medium hover:bg-muted"
                  >
                    <ExternalLink className="size-3 text-sky-600" />
                    第 1 步：去群晖 home 放文件
                  </a>
                )}
                <Button size="xs" variant="outline" onClick={onOpenCodingRules}>
                  <Hash className="size-3" />
                  看编码规范
                </Button>
                <Button size="xs" onClick={() => onStartAction("publish")}>
                  <FilePlus2 className="size-3.5" />
                  第 2 步：立即发起首次发布
                </Button>
              </>
            )}

            {active.key === "upgrade" && (
              <>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => onJumpTab("formal")}
                >
                  <Search className="size-3" />
                  去下方找文件 → 点「检出修订草稿」
                </Button>
                {myCheckoutCount > 0 && (
                  <Button size="xs" onClick={() => onStartAction("upgrade")}>
                    <FileUp className="size-3.5" />
                    提交我已检出的草稿 ({myCheckoutCount})
                  </Button>
                )}
              </>
            )}

            {active.key === "recode" && (
              <>
                <Button size="xs" variant="outline" onClick={onOpenCodingRules}>
                  <Hash className="size-3" />
                  查看 6 大区编码公式
                </Button>
                <Button size="xs" onClick={() => onStartAction("publish")}>
                  <FolderOpen className="size-3.5" />
                  去 home 选文件自动编码并另存副本
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => onJumpTab("formal")}
                >
                  <CopyPlus className="size-3" />
                  找已发布文档 → 改编码另存新份
                </Button>
              </>
            )}

            {active.key === "ai_obsolete" && (
              <>
                <Button size="xs" onClick={() => onStartAction("to_ai")}>
                  <Bot className="size-3.5" />
                  移交脱敏文件至 AI 语料库
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  className="text-rose-600 hover:text-rose-700"
                  onClick={() => onStartAction("obsolete")}
                >
                  <Ban className="size-3.5" />
                  申请文件历史作废
                </Button>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => onJumpTab("approvals")}
                >
                  <ClipboardCheck className="size-3.5" />
                  审核与文控移交台
                  {pendingApprovalCount > 0 ? ` (${pendingApprovalCount})` : ""}
                </Button>
              </>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
