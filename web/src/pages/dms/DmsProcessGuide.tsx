import {
  Archive,
  ArrowRight,
  Ban,
  BellRing,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  CopyPlus,
  ExternalLink,
  FilePlus2,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  User,
  UserCheck,
} from "lucide-react";
import { useState } from "react";
import type { DmsActionType } from "../../api/dms";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import { Card, CardContent } from "#components/ui/card";

type RoleTabKey = "user" | "controller";
type UserScenarioKey = "publish" | "upgrade" | "recode" | "to_ai" | "obsolete";
type ControllerScenarioKey = "manager_approve" | "controller_execute" | "controller_obsolete";

interface FlowStepNode {
  readonly step: number;
  readonly who: string;
  readonly whoTone: string;
  readonly title: string;
  readonly desc: string;
}

interface FlowScenarioDef<K extends string> {
  readonly key: K;
  readonly label: string;
  readonly buttonHint: string;
  readonly accentBorder: string;
  readonly accentBg: string;
  readonly summary: string;
  readonly steps: readonly FlowStepNode[];
}

const USER_SCENARIOS: readonly FlowScenarioDef<UserScenarioKey>[] = [
  {
    key: "publish",
    label: "发新文件",
    buttonHint: "点「发起移交」",
    accentBorder: "border-blue-200 dark:border-blue-900",
    accentBg: "bg-blue-50/40 dark:bg-blue-950/20",
    summary: "新制度、部门文档或项目图纸首次上架正式区（您的 home 原文件永久保留不覆盖）",
    steps: [
      {
        step: 1,
        who: "你在群晖",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "文件先放进群晖 home",
        desc: "上传或通过 Drive 放进 /homes/你的全拼/；大文件直走内网 NAS，不经过平台上传。",
      },
      {
        step: 2,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "点「发起移交」选目录与文件",
        desc: "选定公共/部门/项目/摩世勒等目标受控区，勾选 home 里 1 个或多个待发文件。",
      },
      {
        step: 3,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "自动生成编码（可逐一微调）",
        desc: "按标准规范自动生成编码，可逐段修改；NAS 按新编码另拷副本入待审箱，原稿不动。",
      },
      {
        step: 4,
        who: "文控直审 → NAS",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "归口文控核验通过自动上架",
        desc: "默认免主管审、由归口文控直审直上（管理员可按需开启主管审）；选错文控可随时转委派。",
      },
    ],
  },
  {
    key: "upgrade",
    label: "修改正式文件",
    buttonHint: "先「检出」再「传递」",
    accentBorder: "border-emerald-200 dark:border-emerald-900",
    accentBg: "bg-emerald-50/40 dark:bg-emerald-950/20",
    summary: "修订已发布的正式文档（V1.0 → V1.1 / V2.0）：先检出草稿到 home 修改，再点传递送审",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "点「检出修订草稿」",
        desc: "搜到目标正式文档点开详情，选小修订(V1.1)或大改版(V2.0)点检出；正式区原版照常不断供。",
      },
      {
        step: 2,
        who: "你在群晖",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "打开 home 草稿完成修改",
        desc: "NAS 已自动拷贝一份带新版本号的草稿到 /homes/你的全拼/待修订草稿/，直接跳群晖修改保存。",
      },
      {
        step: 3,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "点「传递送审」移交待审箱",
        desc: "改完后回到页面顶部草稿条，点「改完了 · 传递送审」，填写修改说明后传递至待审区。",
      },
      {
        step: 4,
        who: "文控直审 → NAS",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "文控核验：旧版入冷库 + 新版上架",
        desc: "修订申请仅需归口文控核验通过即可，NAS 自动把旧版移入冷库（_已替代_日期）并上架新版。",
      },
    ],
  },
  {
    key: "recode",
    label: "改编码 / 另存新份",
    buttonHint: "点「改编码另存新份」",
    accentBorder: "border-violet-200 dark:border-violet-900",
    accentBg: "bg-violet-50/40 dark:bg-violet-950/20",
    summary: "修改未发布稿或已发布文档的编码：一律另存生成新的一份，100% 不覆盖原文件",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "选定原文件或正式文档",
        desc: "未发布稿在「发起移交」勾选；已发布文档点开详情后点击「改编码另存新份」。",
      },
      {
        step: 2,
        who: "系统自动配码",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "自动生成或逐段修改编码",
        desc: "按所在分区规范自动生成不冲突新编码，支持逐段微调前缀、部门/分类码、年份与流水号。",
      },
      {
        step: 3,
        who: "NAS 拷贝另存",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "另存新编码副本（不覆盖）",
        desc: "home 稿可点「另存编码副本到 home」；正式文档提交后由 NAS 内部拷贝进待审箱，原版不动。",
      },
      {
        step: 4,
        who: "审批上架",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "成为独立的新受控文档",
        desc: "审批通过后以新编码独立上架正式区，原文件与原正式文档均完整保留可追溯。",
      },
    ],
  },
  {
    key: "to_ai",
    label: "移交 AI 语料库",
    buttonHint: "点「转 AI」",
    accentBorder: "border-cyan-200 dark:border-cyan-900",
    accentBg: "bg-cyan-50/40 dark:bg-cyan-950/20",
    summary: "将脱敏后的国标、标书、SOP 或常见问题移交到 AI 知识语料库供 WeKnora 内网检索",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "确认脱敏后点「转 AI」",
        desc: "在正式文档卡片点「转 AI」（机密文档需先在 home 脱敏后再从 home 勾选提交）。",
      },
      {
        step: 2,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "选定 AI 分类与编码",
        desc: "选择「国家与行业标准 / 脱敏标书与方案 / 3D装配SOP / 常见问题库」，自动生成 TR-AI 编码。",
      },
      {
        step: 3,
        who: "主管+文控",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "核验无涉密内容后放行",
        desc: "部门主管与文控专员确认已脱敏、无客户价格与核心机密后点击通过。",
      },
      {
        step: 4,
        who: "NAS 自动拷贝",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "入 /AI_知识语料库（原版保留）",
        desc: "NAS 内部拷贝一份到对应 AI 目录供 WeKnora 只读摄取，原正式受控文档完全不受影响。",
      },
    ],
  },
  {
    key: "obsolete",
    label: "移动到废弃冷库",
    buttonHint: "点「申请作废」",
    accentBorder: "border-rose-200 dark:border-rose-900",
    accentBg: "bg-rose-50/40 dark:bg-rose-950/20",
    summary: "停产型号或过期制度需要废弃：走作废审批由 NAS 移入冷库封存，绝不物理删除",
    steps: [
      {
        step: 1,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "找目标文档点「申请作废」",
        desc: "在下方搜索找到需停用的正式文档，点开详情后点击红色「申请作废」按钮（或从向导选作废）。",
      },
      {
        step: 2,
        who: "你在平台",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "填写作废原因并提交",
        desc: "说明为何废弃（如型号停产、制度已被新文替代），选择审批主管与文控专员提交。",
      },
      {
        step: 3,
        who: "部门主管必审",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "部门主管必审 + 文控封存",
        desc: "历史作废强制经部门主管审批同意（即使文控发起也必审），再由文控点击封存入冷库。",
      },
      {
        step: 4,
        who: "NAS 只移不删",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "移入冷库加 _已作废_日期",
        desc: "NAS 自动移至 /ARC_历史归档冷库/已作废文件/ 并禁止再次外发，历史仍可随时查证。",
      },
    ],
  },
];

const CONTROLLER_SCENARIOS: readonly FlowScenarioDef<ControllerScenarioKey>[] = [
  {
    key: "manager_approve",
    label: "主管审批把关",
    buttonHint: "点「主管同意 / 退回」",
    accentBorder: "border-amber-300 dark:border-amber-800",
    accentBg: "bg-amber-50/50 dark:bg-amber-950/25",
    summary: "部门主管收到钉钉待办卡片后，核对业务/技术内容，决定流转给文控或退回员工修订",
    steps: [
      {
        step: 1,
        who: "钉钉提醒",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "进「审核与文控移交台」",
        desc: "点击钉钉工作通知直达卡片，或切换下方「审核与文控移交台」筛选「待主管审批」。",
      },
      {
        step: 2,
        who: "群晖直看",
        whoTone: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-200",
        title: "点「去群晖看待审稿」",
        desc: "一键跳群晖待审箱（INBOX）核对图纸参数、制度条款或脱敏情况，不占平台带宽。",
      },
      {
        step: 3,
        who: "主管决策",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "点「同意」或「退回修改」",
        desc: "内容无误点「主管同意」自动钉钉通知文控专员；需修改点「退回」（升版自动恢复员工草稿检出态）。",
      },
      {
        step: 4,
        who: "自动流转",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "转入文控专员核验队列",
        desc: "工单状态变为「待文控 NAS 移交」，全程留痕不可抵赖。",
      },
    ],
  },
  {
    key: "controller_execute",
    label: "文控核验上架 / 升版 / 转 AI",
    buttonHint: "勾三项 → 点「审批通过」",
    accentBorder: "border-blue-300 dark:border-blue-800",
    accentBg: "bg-blue-50/50 dark:bg-blue-950/25",
    summary: "14 名部门文控专员只需三项打勾 + 点一次审批按钮，由群晖 NAS 自动完成上架与归档，告别手工拖文件夹",
    steps: [
      {
        step: 1,
        who: "文控专员",
        whoTone: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
        title: "打开「待文控 NAS 移交」队列",
        desc: "主管审批通过的工单会自动汇总至「审核与文控移交台」，带红点提示优先处理。",
      },
      {
        step: 2,
        who: "文控核验",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "勾选三项合规核验",
        desc: "依次核对并勾选：① 编码与文件名规范、② 版本号递增准确、③ 密级与目标目录归属正确。",
      },
      {
        step: 3,
        who: "仅被指派文控可审",
        whoTone: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
        title: "点「审批通过」或「转委派」",
        desc: "文控只能审转给自己的单；选错归口人可点「转委派」交给对应文控，管理员代审也需先转委派留痕。",
      },
      {
        step: 4,
        who: "NAS 原子执行",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "自动上架 / 旧版退冷库 / 入 AI",
        desc: "群晖内部秒级完成文件移交（升版失败自动回滚保不断供），并钉钉通知发起人已生效。",
      },
    ],
  },
  {
    key: "controller_obsolete",
    label: "文控审批废弃封存",
    buttonHint: "核验 → 点「通过移入冷库」",
    accentBorder: "border-rose-300 dark:border-rose-800",
    accentBg: "bg-rose-50/50 dark:bg-rose-950/25",
    summary: "文控专员审批作废单：严守「只移不删」铁律，一键封存至历史归档冷库并自动封禁外发",
    steps: [
      {
        step: 1,
        who: "文控专员",
        whoTone: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200",
        title: "定位「作废封存」待审工单",
        desc: "在「审核与文控移交台」查看带红色「作废封存」徽章且主管已同意的工单。",
      },
      {
        step: 2,
        who: "文控核验",
        whoTone: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200",
        title: "核对作废路径与停用说明",
        desc: "确认母公司落入 /ARC_历史归档冷库/已作废文件/（摩世勒自动隔离入子公司历史归档），勾选三项核验。",
      },
      {
        step: 3,
        who: "文控点击审批",
        whoTone: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
        title: "点「审批通过并封存」",
        desc: "点击确认后，后端调用群晖 Move+Rename（代码级禁用 Delete），绝不会误删原文件。",
      },
      {
        step: 4,
        who: "自动封禁外发",
        whoTone: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
        title: "正式区下架 + 历史冷库可查",
        desc: "文件自动追加 _已作废_日期 后缀移入冷库，系统同步锁定禁止再次创建外发链接。",
      },
    ],
  },
];

interface DmsProcessGuideProps {
  readonly myNasUsername: string;
  readonly synologyHomeUrl?: string;
  readonly myCheckoutCount: number;
  readonly pendingManagerCount: number;
  readonly pendingControllerCount: number;
  readonly isControllerOrAdmin: boolean;
  readonly onStartAction: (action: DmsActionType) => void;
  readonly onToggleCodingRules: () => void;
  readonly onJumpTab: (tab: "formal" | "approvals" | "archive") => void;
}

export function DmsProcessGuide({
  myNasUsername,
  synologyHomeUrl,
  myCheckoutCount,
  pendingManagerCount,
  pendingControllerCount,
  isControllerOrAdmin,
  onStartAction,
  onToggleCodingRules,
  onJumpTab,
}: DmsProcessGuideProps) {
  // 默认展示「普通用户」操作流程 Tab
  const [roleTab, setRoleTab] = useState<RoleTabKey>("user");
  const [userScenario, setUserScenario] = useState<UserScenarioKey>("publish");
  const [controllerScenario, setControllerScenario] =
    useState<ControllerScenarioKey>("controller_execute");

  const pendingTotal = pendingManagerCount + pendingControllerCount;

  const activeUserDef =
    USER_SCENARIOS.find((s) => s.key === userScenario) ?? USER_SCENARIOS[0];
  const activeCtrlDef =
    CONTROLLER_SCENARIOS.find((s) => s.key === controllerScenario) ??
    CONTROLLER_SCENARIOS[0];
  const activeDef = roleTab === "user" ? activeUserDef : activeCtrlDef;

  const userScenarioIcon = (k: UserScenarioKey) => {
    switch (k) {
      case "publish":
        return <FilePlus2 className="size-3.5" />;
      case "upgrade":
        return <Send className="size-3.5" />;
      case "recode":
        return <CopyPlus className="size-3.5" />;
      case "to_ai":
        return <Bot className="size-3.5" />;
      case "obsolete":
        return <Ban className="size-3.5" />;
    }
  };

  const ctrlScenarioIcon = (k: ControllerScenarioKey) => {
    switch (k) {
      case "manager_approve":
        return <UserCheck className="size-3.5" />;
      case "controller_execute":
        return <ShieldCheck className="size-3.5" />;
      case "controller_obsolete":
        return <Archive className="size-3.5" />;
    }
  };

  const getStepAction = (
    stepNum: number,
  ): {
    readonly hint: string;
    readonly externalHref?: string;
    readonly onClick?: () => void;
  } => {
    if (roleTab === "controller") {
      if (controllerScenario === "controller_obsolete" && stepNum === 4) {
        return {
          hint: "点击查看历史归档冷库 →",
          onClick: () => onJumpTab("archive"),
        };
      }
      return {
        hint: "点击进入审核与文控移交台 →",
        onClick: () => onJumpTab("approvals"),
      };
    }

    switch (userScenario) {
      case "publish":
        if (stepNum === 1) {
          return synologyHomeUrl
            ? { hint: "点击直接打开群晖 home ↗", externalHref: synologyHomeUrl }
            : { hint: "点击发起移交选稿 →", onClick: () => onStartAction("publish") };
        }
        if (stepNum === 2) {
          return {
            hint: "点击打开发布移交向导 →",
            onClick: () => onStartAction("publish"),
          };
        }
        if (stepNum === 3) {
          return {
            hint: "点击展开/收起编码规范 →",
            onClick: onToggleCodingRules,
          };
        }
        return {
          hint: "点击查看审批进度 →",
          onClick: () => onJumpTab("approvals"),
        };

      case "upgrade":
        if (stepNum === 1) {
          return {
            hint: "点击去下方找正式文件检出 →",
            onClick: () => onJumpTab("formal"),
          };
        }
        if (stepNum === 2) {
          return synologyHomeUrl
            ? { hint: "点击打开群晖 home 改稿 ↗", externalHref: synologyHomeUrl }
            : { hint: "点击打开升版送审 →", onClick: () => onStartAction("upgrade") };
        }
        if (stepNum === 3) {
          return {
            hint: "点击传递修订草稿送审 →",
            onClick: () => onStartAction("upgrade"),
          };
        }
        return {
          hint: "点击查看审批与冷库进度 →",
          onClick: () => onJumpTab("approvals"),
        };

      case "recode":
        if (stepNum === 1) {
          return {
            hint: "点击去正式文件列表 →",
            onClick: () => onJumpTab("formal"),
          };
        }
        if (stepNum === 2) {
          return {
            hint: "点击查看 6 大区编码规范 →",
            onClick: onToggleCodingRules,
          };
        }
        if (stepNum === 3) {
          return {
            hint: "点击从 home 选稿改码另存 →",
            onClick: () => onStartAction("publish"),
          };
        }
        return {
          hint: "点击查看审批与上架进度 →",
          onClick: () => onJumpTab("approvals"),
        };

      case "to_ai":
        if (stepNum <= 2) {
          return {
            hint: "点击发起移交 AI 语料库 →",
            onClick: () => onStartAction("to_ai"),
          };
        }
        return {
          hint: "点击查看审批进度 →",
          onClick: () => onJumpTab("approvals"),
        };

      case "obsolete":
        if (stepNum <= 2) {
          return {
            hint: "点击发起作废封存申请 →",
            onClick: () => onStartAction("obsolete"),
          };
        }
        if (stepNum === 3) {
          return {
            hint: "点击查看审批台 →",
            onClick: () => onJumpTab("approvals"),
          };
        }
        return {
          hint: "点击查看历史归档与废弃冷库 →",
          onClick: () => onJumpTab("archive"),
        };
    }
  };

  return (
    <Card size="sm" className={`${activeDef.accentBorder} ${activeDef.accentBg}`}>
      <CardContent className="space-y-3 p-3.5 text-xs">
        {/* 第一层：普通用户 vs 文控/审批专员 角色 Tab（默认普通用户；文控/待审增加醒目标记） */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1.5 font-semibold text-foreground">
              <Sparkles className="size-4 text-amber-500" />
              操作流程指引：
            </span>
            <div className="inline-flex rounded-lg border bg-background p-0.5">
              <button
                type="button"
                onClick={() => setRoleTab("user")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition ${
                  roleTab === "user"
                    ? "bg-primary text-primary-foreground shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <User className="size-3.5" />
                普通员工操作流程
                <Badge
                  variant={roleTab === "user" ? "secondary" : "outline"}
                  className="px-1 py-0 text-[10px]"
                >
                  默认
                </Badge>
              </button>
              <button
                type="button"
                onClick={() => setRoleTab("controller")}
                className={`relative inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition ${
                  roleTab === "controller"
                    ? "bg-amber-600 text-white shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <ShieldCheck className="size-3.5" />
                文控 / 主管审批流程
                <Badge
                  variant={roleTab === "controller" ? "secondary" : "outline"}
                  className={
                    roleTab === "controller"
                      ? "bg-white/20 px-1 py-0 text-[10px] text-white"
                      : "border-amber-400 px-1 py-0 text-[10px] text-amber-700 dark:text-amber-300"
                  }
                >
                  文控标记
                </Badge>
                {pendingTotal > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                    <span className="size-1.5 animate-pulse rounded-full bg-white" />
                    待审 {pendingTotal}
                  </span>
                )}
              </button>
            </div>
          </div>

          {/* 若为文控/管理员或存在待审工单，显示醒目文控提示标记条 */}
          {(isControllerOrAdmin || pendingTotal > 0) && (
            <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-100/80 px-2.5 py-1 text-[11px] font-medium text-amber-950 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-200">
              <BellRing className="size-3.5 shrink-0 text-amber-700 dark:text-amber-300" />
              <span>
                <strong>【文控/审批标记】</strong>
                {pendingTotal > 0
                  ? `当前待主管审 ${pendingManagerCount} 笔 · 待文控核验 ${pendingControllerCount} 笔`
                  : "您具备文控/管理权限，可切至「文控审批流程」查看核验要点"}
              </span>
              {pendingTotal > 0 && (
                <button
                  type="button"
                  onClick={() => onJumpTab("approvals")}
                  className="ml-1 rounded bg-amber-700 px-1.5 py-0.5 text-[10px] font-semibold text-white hover:bg-amber-800"
                >
                  立即审批 →
                </button>
              )}
            </div>
          )}
        </div>

        {/* 第二层：当前角色下的具体动作场景按钮 */}
        <div className="flex flex-wrap items-center gap-1.5">
          {roleTab === "user"
            ? USER_SCENARIOS.map((sc) => {
                const selected = sc.key === userScenario;
                return (
                  <button
                    key={sc.key}
                    type="button"
                    onClick={() => setUserScenario(sc.key)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                      selected
                        ? "border-primary bg-primary text-primary-foreground shadow-xs"
                        : "bg-background text-foreground hover:border-primary/50 hover:bg-muted/40"
                    }`}
                  >
                    {userScenarioIcon(sc.key)}
                    <span>{sc.label}</span>
                    <span
                      className={`rounded px-1 py-0.5 text-[10px] ${
                        selected
                          ? "bg-white/20 text-primary-foreground"
                          : "bg-muted text-muted-foreground"
                      }`}
                    >
                      {sc.buttonHint}
                    </span>
                  </button>
                );
              })
            : CONTROLLER_SCENARIOS.map((sc) => {
                const selected = sc.key === controllerScenario;
                return (
                  <button
                    key={sc.key}
                    type="button"
                    onClick={() => setControllerScenario(sc.key)}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                      selected
                        ? "border-amber-600 bg-amber-600 text-white shadow-xs"
                        : "bg-background text-foreground hover:border-amber-400 hover:bg-muted/40"
                    }`}
                  >
                    {ctrlScenarioIcon(sc.key)}
                    <span>{sc.label}</span>
                    <span
                      className={`rounded px-1 py-0.5 text-[10px] ${
                        selected
                          ? "bg-white/20 text-white"
                          : "bg-muted text-muted-foreground"
                      }`}
                    >
                      {sc.buttonHint}
                    </span>
                  </button>
                );
              })}
        </div>

        {/* 场景一句话摘要 */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-background/85 px-3 py-1.5 text-[11px] text-muted-foreground">
          <span>
            <strong className="text-foreground">
              {roleTab === "controller" ? "【文控/审批】" : ""}
              {activeDef.label}：
            </strong>
            {activeDef.summary}
          </span>
          <span className="font-mono text-[10px]">
            你的个人目录：/homes/{myNasUsername || "你的全拼"}/
          </span>
        </div>

        {/* 第三层：4 步可视化横排流程图（每张步骤卡片均可直接点击响应对应操作） */}
        <div className="grid gap-2 md:grid-cols-4">
          {activeDef.steps.map((st, idx) => {
            const act = getStepAction(st.step);
            const cardInner = (
              <>
                <div>
                  <div className="flex items-center justify-between gap-1.5">
                    <span
                      className={`flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white ${
                        roleTab === "controller" ? "bg-amber-600" : "bg-primary"
                      }`}
                    >
                      {st.step}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${st.whoTone}`}
                    >
                      {st.who}
                    </span>
                  </div>
                  <div className="mt-2 text-xs font-semibold text-foreground group-hover:text-primary">
                    {st.title}
                  </div>
                  <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                    {st.desc}
                  </p>
                </div>
                <div className="mt-2.5 flex items-center justify-end gap-1 border-t border-dashed pt-1.5 text-[10px] font-medium text-primary/85 group-hover:text-primary">
                  {act.externalHref && <ExternalLink className="size-3" />}
                  <span>{act.hint}</span>
                </div>
              </>
            );
            const cardClass =
              "group flex flex-1 cursor-pointer flex-col justify-between rounded-xl border bg-background p-3 text-left shadow-2xs transition hover:border-primary/60 hover:bg-primary/[0.03] hover:shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40";
            return (
              <div key={st.step} className="relative flex items-stretch gap-1.5">
                {act.externalHref ? (
                  <a
                    href={act.externalHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className={cardClass}
                  >
                    {cardInner}
                  </a>
                ) : (
                  <button
                    type="button"
                    onClick={act.onClick}
                    className={cardClass}
                  >
                    {cardInner}
                  </button>
                )}
                {idx < activeDef.steps.length - 1 && (
                  <div className="hidden items-center justify-center text-muted-foreground/70 md:flex">
                    <ArrowRight className="size-4 shrink-0" />
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* 第四层：底部合规保障标签 + 仅保留与顶栏不重复的场景直达入口 */}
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
            <Badge variant="outline" className="gap-1 font-normal">
              <ShieldCheck className="size-3 text-sky-600" />
              提交前 512B 绿盾加密自动检测拦截
            </Badge>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {roleTab === "user" && userScenario === "publish" && (
              <span className="text-[11px] text-muted-foreground">
                请使用页面右上角「打开我的群晖 home」放文件，再点「发起 NAS 移交 / 审批」提交
              </span>
            )}

            {roleTab === "user" && userScenario === "upgrade" && (
              <>
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => onJumpTab("formal")}
                >
                  <Search className="size-3" />
                  找正式文档检出草稿
                </Button>
                {myCheckoutCount > 0 && (
                  <Button
                    size="xs"
                    onClick={() => onStartAction("upgrade")}
                  >
                    <Send className="size-3.5" />
                    传递草稿送审 ({myCheckoutCount})
                  </Button>
                )}
              </>
            )}

            {roleTab === "user" && userScenario === "recode" && (
              <Button
                size="xs"
                variant="outline"
                onClick={() => onJumpTab("formal")}
              >
                <CopyPlus className="size-3" />
                去正式文档列表点「改编码另存新份」
              </Button>
            )}

            {roleTab === "user" && userScenario === "to_ai" && (
              <Button size="xs" onClick={() => onStartAction("to_ai")}>
                <Bot className="size-3.5" />
                发起转 AI 语料库移交
              </Button>
            )}

            {roleTab === "user" && userScenario === "obsolete" && (
              <Button
                size="xs"
                variant="destructive"
                onClick={() => onStartAction("obsolete")}
              >
                <Ban className="size-3.5" />
                发起作废移入冷库
              </Button>
            )}

            {roleTab === "controller" && (
              <Button
                size="xs"
                className="bg-amber-600 text-white hover:bg-amber-700"
                onClick={() => onJumpTab("approvals")}
              >
                <ClipboardCheck className="size-3.5" />
                进入审核与文控移交台
                {pendingTotal > 0 ? ` (待处理 ${pendingTotal})` : ""}
              </Button>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
