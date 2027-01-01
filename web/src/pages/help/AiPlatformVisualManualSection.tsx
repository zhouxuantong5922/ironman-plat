import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Cpu,
  FolderKanban,
  GitBranch,
  KeyRound,
  Layers,
  LayoutDashboard,
  PlayCircle,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Sparkles,
  Terminal,
  User,
  UserCheck,
  Wrench,
} from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";

type RoleFilter = "all" | "employee" | "manager" | "admin";

interface StepNode {
  readonly step: string;
  readonly actor: string;
  readonly actorTone: string;
  readonly title: string;
  readonly detail: string;
}

interface ActionTableRow {
  readonly step: string;
  readonly menu: string;
  readonly detail: string;
  readonly operation: string;
}

interface AiModuleManual {
  readonly id: string;
  readonly code: string;
  readonly roleGroup: "employee" | "manager" | "admin";
  readonly roleLabel: string;
  readonly title: string;
  readonly subtitle: string;
  readonly route: string;
  readonly routeLabel: string;
  readonly toneBorder: string;
  readonly toneBadge: string;
  readonly redline: string;
  readonly flowSteps: readonly StepNode[];
  readonly rows: readonly ActionTableRow[];
}

const PLATFORM_PILLARS = [
  {
    step: "01",
    title: "个人工作台与项目一页通",
    subtitle: "待办聚合 · 晨报 · 联邦快查",
    desc: "登录后直接看到名下 DMS 待审、异常工单、AI 草稿与每日晨报；输入项目号一键拉通毛利、应收、BOM 与 8 项受控资料齐套度。",
    badge: "全员日常入口",
    tone: "border-blue-200 bg-blue-50/70 text-blue-900",
    icon: LayoutDashboard,
  },
  {
    step: "02",
    title: "全局副驾驶 (Alt+K) & AI 工作台",
    subtitle: "11 个只读语义工具 · RBAC 脱敏",
    desc: "任意页面按 Alt+K 呼出副驾驶，自动感知当前项目号/料号；底层统一调用受控只读工具，严禁泄露 .DWG/.SLDPRT 源图与越权底价。",
    badge: "随手查数与问答",
    tone: "border-cyan-200 bg-cyan-50/70 text-cyan-900",
    icon: Sparkles,
  },
  {
    step: "03",
    title: "数字员工中心与三态审批",
    subtitle: "1 对 N 计划 · 人工确认再推钉钉",
    desc: "8 名数字员工按早间错峰自动巡检起草（营销/采购/工程/财务/质量）；主管批准或改稿批准后才推送钉钉卡片，改稿可一键沉淀为范例。",
    badge: "部门主管与业务员",
    tone: "border-emerald-200 bg-emerald-50/70 text-emerald-900",
    icon: Bot,
  },
  {
    step: "04",
    title: "模型治理、调优评测与白盒调试",
    subtitle: "页面切模型 · 算力监控 · 断点重放",
    desc: "零改 .env 页面切换 DeepSeek 与局域网 Ollama/Strata；支持版本回滚、影子 A/B 对比、黄金回归评测、5 类步骤编排与从第 N 步断点重放。",
    badge: "管理员 / 数字化部",
    tone: "border-violet-200 bg-violet-50/70 text-violet-900",
    icon: Cpu,
  },
] as const;

const MODULE_MANUALS: readonly AiModuleManual[] = [
  {
    id: "mod-workspace",
    code: "M01",
    roleGroup: "employee",
    roleLabel: "全体员工",
    title: "个人工作台首页与项目联邦一页通",
    subtitle: "一屏看清今日待办、高管/部门晨报与单项目全貌",
    route: "/",
    routeLabel: "前往个人工作台",
    toneBorder: "border-blue-200",
    toneBadge: "bg-blue-100 text-blue-800",
    redline: "项目联邦视图严格按 sensitive_price_access 脱敏底价与毛利，且永不返回 .DWG/.SLDPRT 源图下载链接。",
    flowSteps: [
      {
        step: "1",
        actor: "全体员工",
        actorTone: "bg-blue-100 text-blue-800",
        title: "进入工作台",
        detail: "登录后默认进入前台工作区首页",
      },
      {
        step: "2",
        actor: "全体员工",
        actorTone: "bg-blue-100 text-blue-800",
        title: "处理待办与晨报",
        detail: "切换 DMS / 异常 / AI 草稿 3 类待办",
      },
      {
        step: "3",
        actor: "全体员工",
        actorTone: "bg-sky-100 text-sky-800",
        title: "快查项目一页通",
        detail: "输入项目号打开右侧联邦抽屉",
      },
      {
        step: "4",
        actor: "管理员",
        actorTone: "bg-slate-200 text-slate-800",
        title: "切换支撑后台",
        detail: "顶栏/侧栏底部一键进入运维底座",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "1. 个人工作台 (/)",
        detail: "聚合展示 DMS 待审单、业财/BOM 异常工单、数字员工待确认草稿及 24 小时晨报",
        operation: "登录后直接查看首页「我的待办」标签页，点击具体条目即可直达审批或详情页。",
      },
      {
        step: "步骤 2",
        menu: "首页顶部「项目号一页通」搜索框",
        detail: "跨模块聚合单个项目的毛利、应收回款、BOM 门禁红灯与 DMS 8 项齐套状态",
        operation: "输入项目编号点击查询，在右侧抽屉逐块核对缺项；无底价权限账号自动隐藏成本明细。",
      },
      {
        step: "步骤 3",
        menu: "顶栏 / 侧栏底部「切换后台」",
        detail: "前台极简 4 大工作区与后台 3 大运维底座（数据同步 / 身份存储 / AI 治理）分离",
        operation: "普通员工无需切换；管理员或运维点击切换按钮进入后台管理，随时可切回前台。",
      },
    ],
  },
  {
    id: "mod-copilot",
    code: "M02",
    roleGroup: "employee",
    roleLabel: "全体员工",
    title: "全局侧滑 AI 副驾驶 (Alt+K) 与统一查数",
    subtitle: "不用找菜单、不用学写复杂提示词，随时按快捷键查项目、料号与规范",
    route: "/ai-hub",
    routeLabel: "进入铁人 AI 统一工作台",
    toneBorder: "border-cyan-200",
    toneBadge: "bg-cyan-100 text-cyan-800",
    redline: "所有查数工具强制只读（LIMIT <= 500、5 秒超时），用友 ERP 严禁写回，问答全量记录审计日志。",
    flowSteps: [
      {
        step: "1",
        actor: "全体员工",
        actorTone: "bg-cyan-100 text-cyan-800",
        title: "按 Alt+K 呼出",
        detail: "在任意业务页打开右侧副驾驶抽屉",
      },
      {
        step: "2",
        actor: "系统自动",
        actorTone: "bg-slate-100 text-slate-700",
        title: "感知当前上下文",
        detail: "自动提取当前路由的项目号或料号",
      },
      {
        step: "3",
        actor: "全体员工",
        actorTone: "bg-cyan-100 text-cyan-800",
        title: "点快捷场景卡",
        detail: "一键触发齐套/查重/毛利/BOM 检查",
      },
      {
        step: "4",
        actor: "全体员工",
        actorTone: "bg-blue-100 text-blue-800",
        title: "深度分析进工作台",
        detail: "长会话与知识库检索进入 /ai-hub",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "顶栏「AI 副驾驶」或快捷键 Alt+K",
        detail: "随时呼出侧滑问答窗，不打断当前表格浏览",
        operation: "在任意页面按下 Alt+K（或点顶栏按钮）展开抽屉，再次按下即可收起。",
      },
      {
        step: "步骤 2",
        menu: "副驾驶抽屉 → 快捷场景按钮",
        detail: "内置项目文数一页通、DMS 8 项齐套、BOM 门禁红灯、物料查重等高频入口",
        operation: "直接点击快捷按钮或输入口语化问题（如“查一下这个项目缺什么受控资料”）回车发送。",
      },
      {
        step: "步骤 3",
        menu: "4. AI 副驾驶与数字员工 → 铁人 AI 统一工作台 (/ai-hub)",
        detail: "支持多轮对话、知识库检索、11 个只读语义查数工具及 9 列调用遥测审计",
        operation: "需要深度分析或查看历史会话时进入 `/ai-hub`，按左侧会话历史继续追问。",
      },
    ],
  },
  {
    id: "mod-de-approval",
    code: "M03",
    roleGroup: "manager",
    roleLabel: "部门主管",
    title: "数字员工每日审批、三态纠偏与范例沉淀",
    subtitle: "AI 负责早间巡检起草，主管点 3 下完成审批、纠偏与钉钉触达闭环",
    route: "/digital-employees",
    routeLabel: "进入数字员工中心",
    toneBorder: "border-emerald-200",
    toneBadge: "bg-emerald-100 text-emerald-800",
    redline: "严禁 AI 跳过主管自动外发通知；并发双击审批由数据库原子锁拦截，确保同一草稿绝不重复推送钉钉。",
    flowSteps: [
      {
        step: "1",
        actor: "数字员工",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "错峰自动起草",
        detail: "08:00–09:00 依次产出待审草稿",
      },
      {
        step: "2",
        actor: "部门主管",
        actorTone: "bg-amber-100 text-amber-800",
        title: "三态审阅草稿",
        detail: "直接批准 / 改稿批准 / 标签驳回",
      },
      {
        step: "3",
        actor: "平台派发器",
        actorTone: "bg-sky-100 text-sky-800",
        title: "钉钉精准触达",
        detail: "批准后推送工作通知卡并存回执",
      },
      {
        step: "4",
        actor: "主管 / 管理员",
        actorTone: "bg-violet-100 text-violet-800",
        title: "沉淀范例/用例",
        detail: "改稿转 Few-Shot，错题转黄金用例",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "4. AI 副驾驶与数字员工 → 数字员工中心 (/digital-employees)",
        detail: "查看 8 名数字员工卡片、版本号（vN）、7 天采纳/修改/驳回率与待审草稿列表",
        operation: "每天早上 09:00 进入下方「运行记录与待审草稿」面板，筛选「待人工审核」草稿。",
      },
      {
        step: "步骤 2",
        menu: "待审草稿操作列 → 三态审批按钮",
        detail: "支持「直接批准」「编辑终稿后批准」「驳回（选 6 类原因标签）」三种决策",
        operation: "内容满意点「直接批准」；措辞微调点「编辑终稿后批准」修改后确认；误报或口径偏差点「驳回」并选原因标签。",
      },
      {
        step: "步骤 3",
        menu: "已审批记录行 →「沉淀为范例」/「转为黄金用例」",
        detail: "把人工改好的终稿固化为本员工 Few-Shot（最多 10 条），把驳回错题固化为防退化回归用例",
        operation: "对改稿满意的记录点「沉淀为范例」（以后 AI 自动模仿该口径）；对典型误报点「转为黄金用例」永久防回归。",
      },
    ],
  },
  {
    id: "mod-plans-pipeline",
    code: "M04",
    roleGroup: "manager",
    roleLabel: "主管 / 管理员",
    title: "数字员工 1 对 N 独立计划与 5 类步骤编排",
    subtitle: "不同岗位按需配置多套排班、业务阈值与可视化步骤流水线",
    route: "/digital-employees",
    routeLabel: "配置员工计划与步骤",
    toneBorder: "border-amber-200",
    toneBadge: "bg-amber-100 text-amber-800",
    redline: "单计划连续失败 3 次自动熔断暂停，防止打爆算力机；步骤为空时 100% 回退默认确定性工作流。",
    flowSteps: [
      {
        step: "1",
        actor: "管理员",
        actorTone: "bg-amber-100 text-amber-800",
        title: "核对全局总开关",
        detail: "生产首发默认关闭，验通后再开启",
      },
      {
        step: "2",
        actor: "主管 / 管理员",
        actorTone: "bg-amber-100 text-amber-800",
        title: "配置 1 对 N 计划",
        detail: "设置 Cron/按需触发与业务阈值",
      },
      {
        step: "3",
        actor: "管理员",
        actorTone: "bg-violet-100 text-violet-800",
        title: "编排 5 类步骤",
        detail: "查数 → 规则过滤 → 知识 → 模型 → 门禁",
      },
      {
        step: "4",
        actor: "主管 / 管理员",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "按计划即时试跑",
        detail: "验证阈值效果并查看熔断状态",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "数字员工中心顶部「运行总开关条」",
        detail: "集中控制「定时自动巡检总开关」与「审批后钉钉推送总开关」，附早间错峰排班时间轴",
        operation: "仅管理员可切换；生产新发版先保持关闭，待模型连通性验证后再按需打开。",
      },
      {
        step: "步骤 2",
        menu: "员工卡片「管理计划」→ 抽屉 Tab 2「独立计划与阈值」",
        detail: "为同一员工挂多条计划（日巡检 / 周复盘 / 月结账 / 手动），可视化编辑逾期天数、毛利红线等参数",
        operation: "点击「新增计划」或编辑现有计划的业务阈值，点击「按此计划试跑」即时看产出；若触发连续失败熔断，排障后点「解除熔断」。",
      },
      {
        step: "步骤 3",
        menu: "计划卡片 →「步骤编排」折叠区",
        detail: "基于 Pydantic v2 判别联合定义 tool_call / rule_filter / kb_retrieve / llm_synthesize / guardrail_check 五类步骤",
        operation: "点「载入默认蓝图」后可增删、上下调序或单步启停，保存后自动生成新版本快照（可随时在 Tab 1 回滚）。",
      },
    ],
  },
  {
    id: "mod-tuning-debug",
    code: "M05",
    roleGroup: "admin",
    roleLabel: "管理员 / 数字化部",
    title: "调优评测台（Shadow A/B）与白盒断点调试器",
    subtitle: "零污染业务表、零推钉钉，支持 Mock 注入、从第 N 步断点重放与一键矫正",
    route: "/digital-employees",
    routeLabel: "进入调优与调试台",
    toneBorder: "border-violet-200",
    toneBadge: "bg-violet-100 text-violet-800",
    redline: "影子 A/B 与白盒调试严禁写入 ai_agent_runs 或推钉钉；local_only 岗位在 strict_block 下严禁借调试调用外网云模型。",
    flowSteps: [
      {
        step: "1",
        actor: "管理员",
        actorTone: "bg-violet-100 text-violet-800",
        title: "看 30 天诊断卡",
        detail: "定位驳回高频标签与调优建议",
      },
      {
        step: "2",
        actor: "管理员",
        actorTone: "bg-violet-100 text-violet-800",
        title: "白盒调试/断点重放",
        detail: "查每步 Prompt/脱敏输出，支持 Mock",
      },
      {
        step: "3",
        actor: "管理员",
        actorTone: "bg-indigo-100 text-indigo-800",
        title: "影子 A/B + 黄金回归",
        detail: "对比 DeepSeek vs 本地 Strata 与轨迹断言",
      },
      {
        step: "4",
        actor: "管理员",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "一键矫正与版本回滚",
        detail: "追加 SKILL 规则并留不可篡改版本",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "员工抽屉 Tab 1「基础档案与 SKILL.md」",
        detail: "展示当前版本号（vN）、完整版本历史列表、Few-Shot 范例列表管理",
        operation: "修改 SKILL.md 填写变更备注保存自动递增版本；若改坏效果，在历史列表点击「一键回滚」即时还原。",
      },
      {
        step: "步骤 2",
        menu: "员工抽屉 Tab 3「调优与评测台」",
        detail: "包含 30 天质量诊断、影子 A/B 左右分屏对比与岗位黄金用例一键回归（含工具轨迹断言）",
        operation: "选择候选模型通道或临时草稿提示词运行 Shadow A/B；切模型或发布改版前点「运行黄金回归评测」确认通过率。",
      },
      {
        step: "步骤 3",
        menu: "员工抽屉 Tab 4「内部调试与矫正」（仅管理员可见）",
        detail: "左侧步骤时间轴 + 右侧入参/Prompt/自纠错透视 + 离线 Mock JSON 注入 + 从第 N 步断点重放",
        operation: "外网无宽表时勾选单步 Mock 注入跑全链路；改 Prompt 后点「从当前步断点重放」免重查库；底部一键「追加纠偏规则到 SKILL.md」或「转为黄金用例」。",
      },
    ],
  },
  {
    id: "mod-providers-mcp",
    code: "M06",
    roleGroup: "admin",
    roleLabel: "管理员 / 数字化部",
    title: "统一模型服务配置、远端算力观测与 MCP 网关",
    subtitle: "全面页面化切换云端与局域网算力，定量监控 GPU 水位并受控开放给外部 AI IDE",
    route: "/lab/sandbox",
    routeLabel: "进入 AI 治理与工具沙盒",
    toneBorder: "border-slate-300",
    toneBadge: "bg-slate-200 text-slate-800",
    redline: "生产环境严禁通过修改 .env 切换模型；员工离职同步钉钉通讯录时自动吊销名下全部活跃 PAT 令牌。",
    flowSteps: [
      {
        step: "1",
        actor: "运维管理员",
        actorTone: "bg-slate-200 text-slate-800",
        title: "配置 5 类 AI 服务",
        detail: "对话/向量/重排/知识库/搜索统一纳管",
      },
      {
        step: "2",
        actor: "运维管理员",
        actorTone: "bg-sky-100 text-sky-800",
        title: "设定红区策略与并发",
        detail: "配置 strict_block 与通道并发闸门",
      },
      {
        step: "3",
        actor: "局域网算力机",
        actorTone: "bg-emerald-100 text-emerald-800",
        title: "上报 GPU 心跳遥测",
        detail: "监控显存、TTFT、TPS 与 4 项扩容灯",
      },
      {
        step: "4",
        actor: "研发 / FDE",
        actorTone: "bg-violet-100 text-violet-800",
        title: "签发 PAT 接 MCP",
        detail: "一键导出 Claude Code / Cursor 配置",
      },
    ],
    rows: [
      {
        step: "步骤 1",
        menu: "后台「AI 治理与 FDE 底座」→ /ai-hub 模型配置 Tab 或 /lab/sandbox",
        detail: "统一管理 5 类服务 × 8 种协议（内置 14 个预设含 Ollama / Strata / DeepSeek / 通义千问 / WeKnora）",
        operation: "在卡片上点击「设为默认」「一键测试」验证连通性、延迟与 Tool Calls 能力；按硬件显存设置 `max_concurrency` 并发闸门。",
      },
      {
        step: "步骤 2",
        menu: "配置页顶部「全局路由策略条」&「远端算力观测面板」",
        detail: "控制红区离线兜底策略，展示远端算力机 GPU/内存/`ollama ps` 及 4 项定量扩容告警灯",
        operation: "生产常态保持 `strict_block`；在局域网算力机运行 `scripts/ai_node_telemetry_agent.py` 即可在面板查看 7 天性能趋势。",
      },
      {
        step: "步骤 3",
        menu: "/lab/sandbox →「PAT 个人令牌」与「CLI 接入片段」",
        detail: "为研发/FDE 签发受控 PAT，通过 `/api/mcp` 只读网关与 `/api/ai-hub/v1` 双协议代理接入外部 IDE",
        operation: "签发 PAT（仅显示一次明文），点击对应 CLI 工具卡片复制 `mcp.json` 与 `.env` 片段；不用或换机时一键吊销。",
      },
    ],
  },
];

const QUICK_CARDS = [
  {
    role: "一线员工（只需 1 招）",
    tone: "border-blue-200 bg-blue-50/50 text-blue-900",
    icon: User,
    points: [
      "任意页面按 Alt+K 呼出「AI 副驾驶」，直接点快捷场景按钮查项目齐套、物料查重或规范，不用学写提示词。",
      "首页输入项目号即可打开「项目一页通」看全局状态。",
    ],
  },
  {
    role: "部门主管（只需 2 招）",
    tone: "border-emerald-200 bg-emerald-50/50 text-emerald-900",
    icon: UserCheck,
    points: [
      "每天 09:00 在「数字员工中心」对 AI 草稿点「直接批准 / 改稿批准 / 标签驳回」，批准后自动推钉钉卡片。",
      "把改满意的终稿点一下「沉淀为范例」，数字员工下次就会自动按你的口径写。",
    ],
  },
  {
    role: "管理员 / 数字化部（稳态运维）",
    tone: "border-violet-200 bg-violet-50/50 text-violet-900",
    icon: Wrench,
    points: [
      "新发版保持全局调度与钉钉总开关关闭，先验 Ollama/Strata 连通性与 5 岗位黄金回归，再分批灰度放开。",
      "调优一律走抽屉 Tab 3/Tab 4（影子 A/B + 断点重放），严禁在业务表直接盲试。",
    ],
  },
] as const;

export function AiPlatformVisualManualSection() {
  const navigate = useNavigate();
  const [roleFilter, setRoleFilter] = useState<RoleFilter>("all");

  const visibleModules = MODULE_MANUALS.filter((m) => {
    if (roleFilter === "all") return true;
    return m.roleGroup === roleFilter;
  });

  return (
    <div className="flex flex-col gap-5">
      {/* 顶部总览横幅 */}
      <div className="rounded-2xl border border-orange-200/80 bg-gradient-to-r from-orange-50/90 via-white to-amber-50/70 p-5 shadow-2xs dark:border-orange-900/50 dark:from-orange-950/30 dark:via-card dark:to-amber-950/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-orange-200 bg-white px-2.5 py-0.5 text-[11px] font-bold text-[#D45220]">
              <Sparkles className="size-3.5" />
              <span>铁人统一数智平台 · AI 能力与数字员工图文操作手册</span>
            </div>
            <h2 className="mt-2 text-base font-bold text-slate-900 dark:text-foreground">
              从工作台到数字员工：全员一看即懂的流程图解与分步骤操作表
            </h2>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              覆盖个人工作台、全局副驾驶（Alt+K）、数字员工三态审批与范例沉淀、1 对 N 计划与步骤编排、影子 A/B 与白盒断点调试、统一模型路由与 MCP 网关全部 6 大核心模块。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "all", label: "全部角色 (6 模块)" },
                { id: "employee", label: "一线员工" },
                { id: "manager", label: "部门主管" },
                { id: "admin", label: "管理员 / IT" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setRoleFilter(tab.id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                  roleFilter === tab.id
                    ? "bg-[#D45220] text-white shadow-xs"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {/* 4 步平台全景架构图 */}
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          {PLATFORM_PILLARS.map((node) => {
            const Icon = node.icon;
            return (
              <div
                key={node.step}
                className={`flex flex-col rounded-xl border p-3.5 ${node.tone}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold">
                    <Icon className="size-4" />
                    <span>{node.step}</span>
                  </span>
                  <span className="rounded-full bg-white/80 px-2 py-0.5 text-[10px] font-semibold">
                    {node.badge}
                  </span>
                </div>
                <div className="mt-2 text-xs font-bold">{node.title}</div>
                <div className="text-[11px] opacity-80">{node.subtitle}</div>
                <p className="mt-1.5 text-[11px] leading-relaxed opacity-90">{node.desc}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* 3 分钟分角色极速上手卡 */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {QUICK_CARDS.map((card) => {
          const Icon = card.icon;
          return (
            <div key={card.role} className={`rounded-2xl border p-4 ${card.tone}`}>
              <div className="flex items-center gap-2 text-xs font-bold">
                <Icon className="size-4" />
                <span>{card.role}</span>
              </div>
              <ul className="mt-2 space-y-1.5 text-xs leading-relaxed">
                {card.points.map((pt) => (
                  <li key={pt} className="flex items-start gap-1.5">
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 opacity-80" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>

      {/* 6 大核心模块：每模块先画步骤流程图，再用清晰表格表达操作步骤 */}
      <div className="flex flex-col gap-5">
        {visibleModules.map((mod) => (
          <section
            key={mod.id}
            className={`rounded-2xl border ${mod.toneBorder} bg-white p-5 shadow-2xs dark:border-border dark:bg-card`}
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`rounded-md px-2 py-0.5 text-[11px] font-bold ${mod.toneBadge}`}>
                    {mod.code} · {mod.roleLabel}
                  </span>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    {mod.title}
                  </h3>
                </div>
                <p className="mt-1 text-xs text-slate-600 dark:text-muted-foreground">
                  {mod.subtitle}
                </p>
              </div>
              <button
                type="button"
                onClick={() => navigate(mod.route)}
                className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-[#D45220] hover:bg-orange-50 hover:text-[#D45220]"
              >
                <PlayCircle className="size-3.5" />
                <span>{mod.routeLabel}</span>
                <ArrowRight className="size-3.5" />
              </button>
            </div>

            {/* 图文步骤流程图 */}
            <div className="mt-4 rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 dark:border-border dark:bg-muted/20">
              <div className="mb-2.5 flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
                <GitBranch className="size-3.5" />
                <span>操作步骤流程图</span>
              </div>
              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-4">
                {mod.flowSteps.map((st, idx) => (
                  <div key={st.step} className="relative flex items-stretch gap-2">
                    <div className="flex flex-1 flex-col rounded-xl border border-slate-200 bg-white p-3 shadow-2xs dark:border-border dark:bg-card">
                      <div className="flex items-center justify-between gap-1">
                        <span className="flex size-5 items-center justify-center rounded-full bg-slate-900 text-[10px] font-bold text-white">
                          {st.step}
                        </span>
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${st.actorTone}`}>
                          {st.actor}
                        </span>
                      </div>
                      <div className="mt-2 text-xs font-bold text-slate-900 dark:text-foreground">
                        {st.title}
                      </div>
                      <div className="mt-0.5 text-[11px] leading-relaxed text-slate-600 dark:text-muted-foreground">
                        {st.detail}
                      </div>
                    </div>
                    {idx < mod.flowSteps.length - 1 && (
                      <div className="hidden items-center text-slate-400 md:flex">
                        <ArrowRight className="size-4" />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* 结构化操作明细表 */}
            <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 dark:border-border">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-semibold text-slate-600 dark:border-border dark:bg-muted/40">
                    <th className="w-20 px-3 py-2.5">步骤</th>
                    <th className="w-56 px-3 py-2.5">功能菜单 / 入口</th>
                    <th className="w-72 px-3 py-2.5">功能详情</th>
                    <th className="px-3 py-2.5">具体操作方式</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-border">
                  {mod.rows.map((row) => (
                    <tr key={row.step} className="align-top hover:bg-slate-50/60 dark:hover:bg-muted/20">
                      <td className="px-3 py-2.5 font-semibold whitespace-nowrap text-slate-900 dark:text-foreground">
                        {row.step}
                      </td>
                      <td className="px-3 py-2.5 font-medium text-blue-700 dark:text-blue-400">
                        {row.menu}
                      </td>
                      <td className="px-3 py-2.5 leading-relaxed text-slate-600 dark:text-muted-foreground">
                        {row.detail}
                      </td>
                      <td className="px-3 py-2.5 leading-relaxed text-slate-800 dark:text-foreground">
                        {row.operation}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* 安全红线提醒 */}
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-200/80 bg-amber-50/60 px-3 py-2 text-[11px] text-amber-900">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-amber-600" />
              <span>
                <strong>安全与合规红线：</strong>
                {mod.redline}
              </span>
            </div>
          </section>
        ))}
      </div>

      {/* 底部全站红线汇总 */}
      <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 text-xs text-slate-700 dark:border-border dark:bg-muted/20 dark:text-muted-foreground">
        <div className="flex items-center gap-1.5 font-bold text-slate-900 dark:text-foreground">
          <ShieldCheck className="size-4 text-emerald-600" />
          <span>全员必须遵守的 4 条平台 AI 安全底线</span>
        </div>
        <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
          <div className="flex items-start gap-1.5">
            <Layers className="mt-0.5 size-3.5 shrink-0 text-slate-500" />
            <span>用友 YonSuite 全程严格只读，AI 仅辅助分析与起草，绝不自动改单或审核。</span>
          </div>
          <div className="flex items-start gap-1.5">
            <FolderKanban className="mt-0.5 size-3.5 shrink-0 text-slate-500" />
            <span>严禁在任何 AI 对话或草稿中暴露 `.DWG` / `.SLDPRT` 源图下载链接，外发一律仅限受控 PDF。</span>
          </div>
          <div className="flex items-start gap-1.5">
            <Sliders className="mt-0.5 size-3.5 shrink-0 text-slate-500" />
            <span>涉及采购底价、项目毛利与财务数据的红区岗位强制走局域网本地模型，严禁外流公网。</span>
          </div>
          <div className="flex items-start gap-1.5">
            <KeyRound className="mt-0.5 size-3.5 shrink-0 text-slate-500" />
            <span>PAT 个人令牌仅限本人 IDE 使用，严禁多人共享或写入代码仓库；员工离职系统自动吊销。</span>
          </div>
        </div>
        <div className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-500">
          <Terminal className="size-3.5" />
          <span>人工全项验证 SOP 文档路径：docs/MANUAL_TEST_SOP_M1_20270104.md</span>
        </div>
      </div>
    </div>
  );
}
