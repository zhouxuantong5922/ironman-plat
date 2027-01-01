import type { LucideIcon } from "lucide-react";
import {
  AlertOctagon,
  BadgeCheck,
  BarChart2,
  BookMarked,
  BookOpenCheck,
  Bot,
  Box,
  Boxes,
  Calculator,
  ClipboardCheck,
  Factory,
  FileCheck2,
  FileDiff,
  FileSpreadsheet,
  FlaskConical,
  FolderLock,
  GanttChart,
  GitMerge,
  Headset,
  HelpCircle,
  Layers,
  LayoutDashboard,
  LineChart,
  MailCheck,
  MessageSquarePlus,
  Network,
  Percent,
  PieChart,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  TrendingUp,
  Users,
  Warehouse,
  Wrench,
} from "lucide-react";

export type RolePerspectiveKey =
  | "it_admin"
  | "exec"
  | "sales"
  | "cs"
  | "project"
  | "eng_tech"
  | "rd_center"
  | "purchase"
  | "warehouse"
  | "mfg"
  | "qa"
  | "finance"
  | "hr_admin";

export const ALL_ROLE_PERSPECTIVE_KEYS: readonly RolePerspectiveKey[] = [
  "it_admin",
  "exec",
  "sales",
  "cs",
  "project",
  "eng_tech",
  "rd_center",
  "purchase",
  "warehouse",
  "mfg",
  "qa",
  "finance",
  "hr_admin",
];

export type ModuleBuildStatus = "LIVE" | "SPLIT" | "PLANNED" | "SANDBOX";

export type ErpCapabilityTag =
  | "DASH"
  | "STAT"
  | "GOV"
  | "CHECK"
  | "OPT"
  | "UNSTR"
  | "SANDBOX";

export type ModulePriority = "P0" | "P1" | "P2";

export type PortalZone = "workspace" | "admin";

export type WorkspaceNavGroupKey =
  | "home"
  | "business"
  | "knowledge"
  | "ai"
  | "support";

export type AdminNavGroupKey =
  | "data_infra"
  | "identity_storage"
  | "ai_fde_gov";

export interface MenuItemSpec {
  readonly id: string;
  readonly title: string;
  readonly simpleTitle: string;
  readonly icon: LucideIcon;
  readonly route: string;
  readonly status: ModuleBuildStatus;
  readonly erpTag: ErpCapabilityTag;
  readonly priority: ModulePriority;
  readonly roles: readonly RolePerspectiveKey[];
  readonly imVisible: boolean;
  readonly desc: string;
  readonly steps: readonly [string, string, string];
  /** 可选覆盖所属区（如总览域中的规划蓝图收归后台，实验室中的数字员工开放至前台工作区） */
  readonly zoneOverride?: PortalZone;
  readonly workspaceGroup?: WorkspaceNavGroupKey;
  readonly adminGroup?: AdminNavGroupKey;
}

export interface MenuDomainSpec {
  readonly id: string;
  readonly zone: PortalZone;
  readonly ysBadge: string;
  readonly title: string;
  readonly items: readonly MenuItemSpec[];
}

export const WORKSPACE_NAV_GROUPS: readonly {
  readonly key: WorkspaceNavGroupKey;
  readonly title: string;
  readonly subtitle: string;
}[] = [
  { key: "home", title: "1. 个人工作台", subtitle: "待办 · 预警 · 晨报" },
  { key: "business", title: "2. 业务作战区", subtitle: "按部门自动裁剪高频业务" },
  { key: "knowledge", title: "3. 文控与知识区", subtitle: "NAS 受控图纸 · 齐套 · 规范库" },
  { key: "ai", title: "4. AI 副驾驶与数字员工", subtitle: "统一问答 · 数字员工中心" },
  { key: "support", title: "需求与帮助", subtitle: "全员提报 · 操作手册" },
];

export const ADMIN_NAV_GROUPS: readonly {
  readonly key: AdminNavGroupKey;
  readonly title: string;
  readonly subtitle: string;
}[] = [
  {
    key: "data_infra",
    title: "数据连接底座",
    subtitle: "用友 41 单元同步 · 自动对账 · 宽表校验",
  },
  {
    key: "identity_storage",
    title: "身份与存储底座",
    subtitle: "钉钉组织 · OIDC · NAS · 权限矩阵",
  },
  {
    key: "ai_fde_gov",
    title: "AI 治理与 FDE 底座",
    subtitle: "多模型路由 · FDE 单体纳管 · 架构演进",
  },
];

export interface OrgDeptSpec {
  readonly dept: string;
  readonly count: number;
  readonly subs: string;
  readonly roleKey: RolePerspectiveKey;
  readonly ysMap: string;
  readonly perms: string;
}

export const ORG_DEPTS: readonly OrgDeptSpec[] = [
  {
    dept: "工程技术中心",
    count: 48,
    subs: "储能技术部(宁德1组/非宁德2组/产品/结构/验证)、EPC工程技术部、工艺组、调试组、摩世勒工程(2)",
    roleKey: "eng_tech",
    ysMap: "工程技术域（立项 / BOM / 物料治理 / 规范）",
    perms: "技术立项、工程BOM审校、物料编码治理、标准规范（4项核心）",
  },
  {
    dept: "研发中心",
    count: 6,
    subs: "产品研发部（机械/电气/研发/文员）、系统研发部、研究院",
    roleKey: "rd_center",
    ysMap: "工程技术域（研发物料与标准）",
    perms: "物料编码治理、工程BOM审校、标准规范（3项核心）",
  },
  {
    dept: "营销部 / 外贸部",
    count: 13,
    subs: "营销中心-营销部(9)、外贸部(1)、摩世勒-外贸部(3)",
    roleKey: "sales",
    ysMap: "YS 供应链云 · 销售服务",
    perms: "销售订单与回款看板、应收催收与跟单草稿（2项核心，屏蔽底价）",
  },
  {
    dept: "营销中心-客服部",
    count: 3,
    subs: "客服主管、客服专员、营销助理",
    roleKey: "cs",
    ysMap: "YS 供应链云 · 客户服务",
    perms: "销售订单交付查询（1项核心，屏蔽底价与催收底账）",
  },
  {
    dept: "项目部 / 现场项目部",
    count: 16,
    subs: "营销中心-项目部(8)、现场项目部(8)",
    roleKey: "project",
    ysMap: "YS 项目云 · 项目交付",
    perms: "MRP项目缺料齐套进度（1项核心，屏蔽采购底价）",
  },
  {
    dept: "采购部",
    count: 10,
    subs: "高级采购经理、采购主管、成本控制经理、采购/供应链专员（不含仓储组）",
    roleKey: "purchase",
    ysMap: "YS 采购云 · 采购与控本",
    perms: "MRP算需齐套、采购毛利控本、BOM数据校验防呆（3项核心）",
  },
  {
    dept: "采购部-仓储组",
    count: 7,
    subs: "仓库主管、仓库文员、仓库理货员",
    roleKey: "warehouse",
    ysMap: "YS 供应链云 · 仓储库存",
    perms: "MRP缺料齐套、物料编码主数据（2项核心，严格屏蔽采购底价）",
  },
  {
    dept: "质量管理部",
    count: 12,
    subs: "QA组(5)、QC组(7)",
    roleKey: "qa",
    ysMap: "YS 制造云 · 质量管理",
    perms: "工程BOM审校、ERP数据质量校验（2项核心）",
  },
  {
    dept: "生产车间",
    count: 4,
    subs: "生产主管、生产文员、生产员",
    roleKey: "mfg",
    ysMap: "YS 制造云 · 生产车间",
    perms: "MRP工单物料齐套、BOM错单缺料防呆（2项核心）",
  },
  {
    dept: "财务部",
    count: 7,
    subs: "财务部(6)、摩世勒-财务部(1)",
    roleKey: "finance",
    ysMap: "YS 财务云 · 业财核算",
    perms: "综合经营分析、采购毛利、应收催收、ERP单据校验（4项核心）",
  },
  {
    dept: "行政人事部",
    count: 6,
    subs: "行政人事部本部(5)、新媒体部(1)（与数字化部独立）",
    roleKey: "hr_admin",
    ysMap: "门户公共基础工作台",
    perms: "工作台首页、AI工作台、提需求、帮助手册（极简零业务干扰）",
  },
  {
    dept: "董事办 / 总经办",
    count: 3,
    subs: "董事长(1)、总经理及总助(2)",
    roleKey: "exec",
    ysMap: "经营决策三张核心看板",
    perms: "销售订单回款、采购毛利控本、财务综合经营分析（3项核心）",
  },
  {
    dept: "数字化部",
    count: 2,
    subs: "行政人事部-数字化部（IT架构/运维）+ 本地超级管理员",
    roleKey: "it_admin",
    ysMap: "应用平台 + 全域治理",
    perms: "用友同步中心、部门与个人菜单赋权、全域业务与规划沙盒",
  },
];

export const ROLE_META: Readonly<
  Record<
    RolePerspectiveKey,
    {
      readonly label: string;
      readonly selectLabel: string;
      readonly count: string;
      readonly focus: string;
    }
  >
> = {
  it_admin: {
    label: "数字化部",
    selectLabel: "数字化部（全域治理）",
    count: "2 人 + 管理员",
    focus: "用友数据同步、钉钉部门与个人菜单权限配置、数据校验与全平台演进治理",
  },
  exec: {
    label: "董事办 / 总经办",
    selectLabel: "董事办 / 总经办（3 人）",
    count: "3 人",
    focus: "聚焦销售签约回款、采购毛利控本与综合经营业财分析三张决策看板",
  },
  sales: {
    label: "营销部 / 外贸部",
    selectLabel: "营销部 / 外贸部（13 人）",
    count: "13 人",
    focus: "销售订单交付与回款看板、逾期应收催收跟进（自动屏蔽采购底价）",
  },
  cs: {
    label: "客服部",
    selectLabel: "营销中心-客服部（3 人）",
    count: "3 人",
    focus: "查询客户销售订单与交付进度（自动屏蔽采购底价与财务底账）",
  },
  project: {
    label: "项目部 / 现场项目部",
    selectLabel: "项目部 / 现场项目部（16 人）",
    count: "16 人",
    focus: "跟踪项目物料齐套与缺料进度（自动屏蔽采购敏感底价）",
  },
  eng_tech: {
    label: "工程技术中心",
    selectLabel: "工程技术中心（48 人）",
    count: "48 人",
    focus: "商机技术立项评审、工程 BOM 审校门禁、物料主数据编码治理与标准规范",
  },
  rd_center: {
    label: "研发中心",
    selectLabel: "研发中心（6 人）",
    count: "6 人",
    focus: "研发物料分类查重取号、工程 BOM 审校与技术标准规范库",
  },
  purchase: {
    label: "采购部",
    selectLabel: "采购部（10 人）",
    count: "10 人",
    focus: "MRP 算需齐套、采购毛利与成本控制、BOM 源头错单防呆（与仓储组独立）",
  },
  warehouse: {
    label: "仓储组",
    selectLabel: "采购部-仓储组（7 人）",
    count: "7 人",
    focus: "MRP 物料齐套缺口与物料主数据编码查询（独立控权，严格屏蔽采购底价）",
  },
  mfg: {
    label: "生产车间",
    selectLabel: "生产车间（4 人）",
    count: "4 人",
    focus: "生产工单物料齐套查询与 BOM 错单缺料防呆（与质量管理部独立）",
  },
  qa: {
    label: "质量管理部",
    selectLabel: "质量管理部 QA/QC（12 人）",
    count: "12 人",
    focus: "工程 BOM 审校核验与跨部门 ERP 单据质量异常闭环",
  },
  finance: {
    label: "财务部",
    selectLabel: "财务部（7 人）",
    count: "7 人",
    focus: "综合经营分析与业财对账、采购毛利核算、应收账龄催收与单据异常校验",
  },
  hr_admin: {
    label: "行政人事部",
    selectLabel: "行政人事部（6 人）",
    count: "6 人",
    focus: "个人工作台、AI 知识问答、全员需求提报与平台操作手册",
  },
};

export const STATUS_META: Readonly<
  Record<
    ModuleBuildStatus,
    {
      readonly label: string;
      readonly shortLabel: string;
      readonly badgeCls: string;
      readonly dotCls: string;
      readonly isPlannedGrey: boolean;
    }
  >
> = {
  LIVE: {
    label: "已投产 v1.0",
    shortLabel: "已投产",
    badgeCls:
      "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300",
    dotCls: "bg-emerald-500",
    isPlannedGrey: false,
  },
  SPLIT: {
    label: "已拆独立",
    shortLabel: "已拆独立",
    badgeCls:
      "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300",
    dotCls: "bg-blue-500",
    isPlannedGrey: false,
  },
  PLANNED: {
    label: "待建设",
    shortLabel: "待建设",
    badgeCls:
      "border-slate-200 bg-slate-100 text-slate-400 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-400",
    dotCls: "bg-slate-300 dark:bg-slate-600",
    isPlannedGrey: true,
  },
  SANDBOX: {
    label: "孵化沙盒",
    shortLabel: "沙盒",
    badgeCls:
      "border-purple-200 bg-purple-50 text-purple-700 dark:border-purple-800 dark:bg-purple-950/40 dark:text-purple-300",
    dotCls: "bg-purple-500",
    isPlannedGrey: false,
  },
};

export const ERP_TAG_META: Readonly<
  Record<ErpCapabilityTag, { readonly label: string; readonly cls: string }>
> = {
  DASH: {
    label: "看板",
    cls: "border-indigo-200 bg-indigo-50 text-indigo-700 dark:border-indigo-800 dark:bg-indigo-950/40 dark:text-indigo-300",
  },
  STAT: {
    label: "统计",
    cls: "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-300",
  },
  GOV: {
    label: "治理",
    cls: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300",
  },
  CHECK: {
    label: "校验防呆",
    cls: "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300",
  },
  OPT: {
    label: "使用/优化",
    cls: "border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-800 dark:bg-orange-950/40 dark:text-orange-300",
  },
  UNSTR: {
    label: "文控知识",
    cls: "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-800 dark:bg-violet-950/40 dark:text-violet-300",
  },
  SANDBOX: {
    label: "FDE沙盒",
    cls: "border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700 dark:border-fuchsia-800 dark:bg-fuchsia-950/40 dark:text-fuchsia-300",
  },
};

export const PRIORITY_META: Readonly<
  Record<ModulePriority, { readonly label: string; readonly cls: string }>
> = {
  P0: {
    label: "🔥 第一批紧迫",
    cls: "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300",
  },
  P1: {
    label: "第二批深化",
    cls: "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300",
  },
  P2: {
    label: "远景扩展",
    cls: "border-slate-200 bg-slate-100 text-slate-500 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-400",
  },
};

/**
 * 全局唯一的【平台界面设计与菜单分域规范提示词】（忽略各子步骤过程提示词，统一收敛至此，防止后续开发分散）
 */
export const PLATFORM_UI_DESIGN_PROMPT = `【铁人统一数智平台 · 界面设计与菜单分域总体规范提示词】

1. 总体分域架构（严格对标用友 YonSuite 业务云 + 真实 135 人 / 13 一级部门职责）：
   - 门户入口（总览与权限蓝图）：重构总图·部门角色赋权（/blueprint）、角色工作台首页（/）
   - 1. 销售域（对标 YS 供应链云·销售服务）：销售订单与回款看板（/sales/orders）、应收催收与跟单草稿（/sales/receivables）、销售业绩与客户统计（/sales/stats）、售后工单与 DMZ 客服（/sales/cs-tickets）
   - 2. 工程技术域（方案/设计/BOM）：商机技术评审与立项单（/engineering/intake）、技术方案与智能选型计算（/engineering/selection-poc）、工程图纸协同与自动出图（/engineering/cad）、工程 BOM 审校与 ECN（/engineering/bom-ecn）、工艺交底(SOP)与调试(ITP)（/engineering/sop-itp）、标准规范与图块宏库（/engineering/standards）
   - 3. 采购域（对标 YS 采购云·采购供应）：强制遵循「同目标聚合、不同角色拆开」——将「MRP 算需与齐套看板（/purchase/mrp）」与「采购毛利与成本控制（/purchase/gross-margin）」彻底拆分为两个独立菜单并双双归入采购域（对普通采购跟单/仓储/车间屏蔽敏感底价，仅对采购控本/主管/财务/高管开放毛利底价），配合「MRP / BOM 数据校验防呆（/purchase/bom-gate）」、「采购比价与下单草稿」、「仓储库存与在途监控」
   - 4. 项目域（对标 YS 项目云）：项目过程与里程碑看板、项目预算与结算分析、3D 装配 SOP 过关考
   - 5. 生产制造与质量域（对标 YS 制造云）：生产排程与工单监控、车间报工与制造防呆、QA/QC 质量检验台账、设备后服务与调试记录
   - 6. 财务与合规风控域（对标 YS 财务云）：综合经营分析与业财对账（/finance/analytics）、千万级大单 90 天现金流推演、核心指标唯一口径字典
   - 7. 文控与密级知识域（内网非结构化资产）：全员 NAS 受控文控与 30s 动态水印、小而专密级知识库 (WeKnora)
   - 8. 应用平台与数据治理（对标 YS 应用平台）：用友数据同步中心（/platform/ys-sync）、ERP 数据校验与用户防呆中心、部门×角色权限赋权矩阵（/platform/rbac）、Web 服务 DNAT 与运维审计
   - 9. FDE 实验室与孵化沙盒：数字员工与 FDE 任务台（/lab/fde-tasks）、个人散兵 AI 纳管与脱敏、新 Demo 孵化沙盒画廊（/lab/sandbox）

2. 界面视觉与交互刚性约定：
   - 状态诚实透明（待建设明确置灰）：已投产（LIVE）与已拆独立（SPLIT）保持清晰高对比度与翠绿/蓝色状态标识；所有待建设（PLANNED）模块在左侧菜单、首页卡片与蓝图中必须明确标记为灰色「待建设」（浅灰文字、灰点、灰色虚线卡片），严禁伪造业务假数据混淆投产边界。
   - 双模式适配全员：支持顶部一键切换「极简员工模式」（一线员工大白话菜单名 + 顶部 3 步傻瓜式操作指引）与「专业管理模式」（完整 YS 业务域术语与治理视图），并支持「Web 门户 (15%) / 钉钉高频卡片 (85%)」及 8 类部门角色视角切换。
   - 防乱排红线：任何未经双轨验收（≥80 分）的新想法或新原型一律先挂载至「9. FDE 实验室 → 新 Demo 孵化沙盒画廊」，严禁直接插入左侧 8 大正式业务域破坏导航整洁。`;

export const MENU_DOMAINS: readonly MenuDomainSpec[] = [
  {
    id: "domain_overview",
    zone: "workspace",
    ysBadge: "门户入口",
    title: "工作台与公共入口",
    items: [
      {
        id: "role_home",
        workspaceGroup: "home",
        title: "角色工作台首页",
        simpleTitle: "今天我要干什么（待办）",
        icon: LayoutDashboard,
        route: "/",
        status: "LIVE",
        erpTag: "DASH",
        priority: "P0",
        roles: ALL_ROLE_PERSPECTIVE_KEYS,
        imVisible: true,
        desc: "按当前钉钉部门与角色动态聚合本岗位核心已投产工作台入口与双库健康状态。",
        steps: [
          "直接点击本部门已上线核心工作台卡片进入业务",
          "需要跨部门菜单可联系管理员在权限中心单独勾选扩展",
          "遇到业务痛点可随时通过需求反馈提交",
        ],
      },
      {
        id: "ai_hub",
        workspaceGroup: "ai",
        title: "铁人 AI 统一工作台（知识库 / 查数 / 分析）",
        simpleTitle: "问 AI（国标 / 查数据 / 写文案）",
        icon: Sparkles,
        route: "/ai-hub",
        status: "LIVE",
        erpTag: "UNSTR",
        priority: "P0",
        roles: ALL_ROLE_PERSPECTIVE_KEYS,
        imVisible: true,
        desc: "全员免门槛统一 AI 入口：集成消防国标/WeKnora 知识库、各部门只读业务查数、数据分析沙盒与多模型密级路由。",
        steps: [
          "左侧选择问答场景（查消防国标 / 问平台数据 / 深度分析）",
          "红区内部数据自动锁定本地内网模型不出内网",
          "管理员可在右上角一键切换通道并查看审计日志",
        ],
      },
      {
        id: "blueprint",
        zoneOverride: "admin",
        adminGroup: "ai_fde_gov",
        title: "协同中枢全景蓝图 · 部门与解锁矩阵",
        simpleTitle: "平台总图与分域说明",
        icon: GitMerge,
        route: "/blueprint",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: false,
        desc: "数字化部架构总图：对照用友 YS 正式菜单与钉钉组织架构，明确分域边界与演进路线。",
        steps: [
          "右上角选择所属部门视角预览精简菜单",
          "查看第一批紧迫（P0）与已建设模块",
          "灰色「待建设」模块仅在数字化部治理视角可见",
        ],
      },
      {
        id: "roadmap_eval",
        zoneOverride: "admin",
        adminGroup: "ai_fde_gov",
        title: "平台规划评估与演进控制台 (可编辑)",
        simpleTitle: "建设进展与规划评估",
        icon: Layers,
        route: "/roadmap",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: false,
        desc: "落库可编辑的能力评估台账：清晰区分自研开发 / 外部基建 / 对接体现，动态评估成熟度、先后依赖、可并行项与领导资源拍板清单。",
        steps: [
          "按自研/外部/对接筛选并随时修改进度与成熟度",
          "切到「串行硬依赖 vs 可并行」看清哪些能立刻并行",
          "切到「领导资源拍板清单」直接打印汇报",
        ],
      },
    ],
  },
  {
    id: "domain_sales",
    zone: "workspace",
    ysBadge: "YS 供应链云 · 销售服务",
    title: "1. 销售域（营销/外贸/客服）",
    items: [
      {
        id: "sales_orders",
        title: "销售订单与回款看板",
        simpleTitle: "查合同进度与回款",
        icon: TrendingUp,
        route: "/sales/orders",
        status: "SPLIT",
        erpTag: "DASH",
        priority: "P0",
        roles: ["it_admin", "exec", "sales", "cs"],
        imVisible: true,
        desc: "对标 YS 销售服务：聚焦合同签约额、交付进度与千万级订单回款节奏（与应收催收执行拆开，不含采购底价细节）。",
        steps: [
          "查看集团与部门签约/开票/回款达成",
          "核对回款率与逾期风险敞口",
          "发现逾期客户一键切入催收跟单台账",
        ],
      },
      {
        id: "sales_receivables",
        title: "应收催收与跟单草稿",
        simpleTitle: "到期回款提醒（点确认发）",
        icon: MailCheck,
        route: "/sales/receivables",
        status: "SPLIT",
        erpTag: "OPT",
        priority: "P0",
        roles: ["it_admin", "sales", "finance"],
        imVisible: true,
        desc: "销售与财务协同执行：按账龄分档透视逾期应收、标记质保/争议款，自动生成多渠道催款话术草稿并留存跟进记录。",
        steps: [
          "按逾期账龄或风险池筛选待催收台账",
          "点击单笔台账预览标准化催款话术",
          "人工核对确认后提交跟进留痕",
        ],
      },
      {
        id: "sales_stats",
        title: "销售业绩与客户统计",
        simpleTitle: "看部门/个人业绩汇总",
        icon: BarChart2,
        route: "/sales/stats",
        status: "PLANNED",
        erpTag: "STAT",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划自动汇总部门/个人/区域/产品线（储能 vs 非储能）月度与季度签约回款报表，替代手工拼表。",
        steps: [
          "选择统计月份与储能/非储能产品线",
          "系统按唯一口径自动汇总签约回款",
          "一键导出标准月度业绩报表",
        ],
      },
      {
        id: "sales_bidding_quote",
        title: "标书技术偏离与成套快速报价",
        simpleTitle: "标书核对与报价",
        icon: FileSpreadsheet,
        route: "/sales/bidding-quote",
        status: "PLANNED",
        erpTag: "UNSTR",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "针对消防成套招投标痛点：支持招标文件技术偏离表初筛、气灭/水系/储能成套配置清单与阶梯报价核算。",
        steps: [
          "上传招标技术规格书，自动提取关键参数与偏离项",
          "按历史成套模板生成设备配置清单与报价测算",
          "导出标准偏离表与内部评审报价单",
        ],
      },
      {
        id: "sales_cs",
        title: "售后工单与 DMZ 客服",
        simpleTitle: "客户报修与售后接单",
        icon: Headset,
        route: "/sales/cs-tickets",
        status: "PLANNED",
        erpTag: "CHECK",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划对接营销中心-客服部（3 人）与公网 DMZ 物理隔离客服系统：单向回流客户咨询与报修工单，联动 QA 客诉台账。",
        steps: [
          "查看公网单向脱敏回流的客户报修单",
          "认领工单并分派现场售后或调试工程师",
          "处置闭环后自动同步质量部客诉统计",
        ],
      },
    ],
  },
  {
    id: "domain_engineering",
    zone: "workspace",
    ysBadge: "方案 / 设计 / BOM",
    title: "2. 工程技术域（方案/设计/BOM）",
    items: [
      {
        id: "eng_intake",
        title: "商机技术评审与立项单",
        simpleTitle: "技术立项与缺项防呆",
        icon: ClipboardCheck,
        route: "/engineering/intake",
        status: "LIVE",
        erpTag: "CHECK",
        priority: "P0",
        roles: ["it_admin", "eng_tech"],
        imVisible: true,
        desc: "结构化收口五大类工程技术输入（几何环境/合规认证/业主短名单/物料约束/质量交付），缺项自动拦截置为 BLOCKED_MISSING。",
        steps: [
          "按钉钉所属分组自动匹配业务赛道（EPC/储能-宁德/储能-非宁德）",
          "录入五大类必填参数并执行前置缺项校验",
          "审批通过后一键流转至技术方案与智能选型计算",
        ],
      },
      {
        id: "eng_selection_poc",
        title: "技术方案与智能选型计算",
        simpleTitle: "灭火剂计算与五维选型",
        icon: Calculator,
        route: "/engineering/selection-poc",
        status: "SANDBOX",
        erpTag: "OPT",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: true,
        desc: "纯 Python 确定性工程计算 + 第一层 0/1 合规一票否决 + 第二层 100 分五维打分（只读联动 PG16 用友库存），支持工程师 HITL 锁定快照。",
        steps: [
          "选择已通过技术评审的立项单执行确定性计算书与双层选型",
          "对比 Top1 / Top2 五维打分与实时库存徽标并人工锁定",
          "一键预览带库存状态 BOM 与积木式 SOP/ITP",
        ],
      },
      {
        id: "eng_cad",
        title: "工程图纸协同与自动出图",
        simpleTitle: "CAD 宏与 NAS 受控文控",
        icon: Layers,
        route: "/engineering/cad",
        status: "PLANNED",
        erpTag: "UNSTR",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "承接锁定选型快照，对接中望 CAD 属性块图块宏参数化出图与群晖 NAS 七级受控文控。",
        steps: [
          "读取锁定选型快照驱动参数化图块宏",
          "自动归档至群晖 NAS 受控区并叠加动态水印",
          "出图后自动提取明细进入工程 BOM 审校硬闸口",
        ],
      },
      {
        id: "eng_bom_ecn",
        title: "工程 BOM 审校与 ECN",
        simpleTitle: "BOM 缺项/差异门禁",
        icon: FileDiff,
        route: "/engineering/bom-ecn",
        status: "LIVE",
        erpTag: "CHECK",
        priority: "P0",
        roles: ["it_admin", "eng_tech", "rd_center", "qa"],
        imVisible: true,
        desc: "复用 MRP/BOM 差异、缺项与编码防呆能力，作为工程下发到采购域的前置硬闸口（不耦合采购比价/下单）。",
        steps: [
          "核查工程 BOM 缺码、停用料与结构差异",
          "验证组在线签审冻结并留存整改轨迹",
          "放行无异常 BOM 至下游采购域与制造域",
        ],
      },
      {
        id: "eng_sop_itp",
        title: "工艺交底(SOP)与调试(ITP)",
        simpleTitle: "积木式 SOP / ITP 清单",
        icon: FileCheck2,
        route: "/engineering/sop-itp",
        status: "SANDBOX",
        erpTag: "OPT",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "基于锁定选型快照自动组装成套装配 SOP 与积木式调试 ITP（霍尼韦尔 12 项/西门子 11 项/探测器 2 项/手报 2 项），自动标注 W/H 点。",
        steps: [
          "选择锁定选型快照查看配套 SOP 工艺步骤",
          "核验自动拼装的 ITP 检查项及 W/H 见证停工点",
          "一键导出 UTF-8 BOM CSV 交付车间与现场调试",
        ],
      },
      {
        id: "eng-materials-mdm",
        title: "物料主数据与编码治理",
        simpleTitle: "物料分类、查重与取号",
        icon: Boxes,
        route: "/engineering/materials",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin", "eng_tech", "rd_center", "warehouse"],
        imVisible: true,
        desc: "工程技术域物料主数据治理中台：以 YonSuite manageClass 为两级骨架，在线补齐平台 L3 细类与停用替代码生死簿，新建前强制 4 级跨列查重与 MAX+1 自动取号。",
        steps: [
          "按 L1/L2/平台L3 分类树查看全库物料家底与 MAX+1 建议编码",
          "新建或复启前执行 4 级跨列查重，拦截一料多号与废弃旧码",
          "定期清洗疑似重复组、分类错挂、66 临时码与零库存僵尸码",
        ],
      },
      {
        id: "eng_standards",
        title: "标准规范与图块宏库",
        simpleTitle: "L2 规范与打分权重中枢",
        icon: BookMarked,
        route: "/engineering/standards",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin", "eng_tech", "rd_center"],
        imVisible: true,
        desc: "承接钉钉“规范组 0 人”的虚拟规范中枢：统一维护 GB 50370/NFPA 2001 合规门禁、五维打分权重与 ITP/SOP 积木资产。",
        steps: [
          "浏览当前生效的 L2 合规门禁与五维打分权重",
          "规范组/产品组/管理员在线调整规则并自动升版",
          "即时生效于下游智能选型与 ITP 积木引擎",
        ],
      },
    ],
  },
  {
    id: "domain_purchase",
    zone: "workspace",
    ysBadge: "YS 采购云 · 采购供应",
    title: "3. 采购与仓储域",
    items: [
      {
        id: "pur_mrp",
        title: "MRP 算需与齐套看板",
        simpleTitle: "今天缺什么料 / 查齐套",
        icon: Boxes,
        route: "/purchase/mrp",
        status: "SPLIT",
        erpTag: "DASH",
        priority: "P0",
        roles: ["it_admin", "purchase", "warehouse", "project", "mfg"],
        imVisible: true,
        desc: "【独立自原混合菜单】专为采购部、仓储组、项目与车间规划：聚焦净需求算需、BOM 快照、物料策略与软预留齐套，与毛利底价解耦。",
        steps: [
          "查看物料净需求缺口与项目齐套进度",
          "维护 MOQ/安全库存策略与物料软预留",
          "执行 MRP 模拟并导出采购建议清单",
        ],
      },
      {
        id: "pur_margin",
        title: "采购毛利与成本控制",
        simpleTitle: "采购比价与控本红灯",
        icon: Percent,
        route: "/purchase/gross-margin",
        status: "SPLIT",
        erpTag: "STAT",
        priority: "P0",
        roles: ["it_admin", "exec", "purchase", "finance"],
        imVisible: true,
        desc: "【独立自原混合菜单】面向采购部（不含仓储组）、财务部与管理层：穿透 T0/T1/T2 三阶段成本、采购价差与材料量差归因。",
        steps: [
          "核查四步交叉验证质量红绿灯与毛利红线",
          "按客户/项目/产品线筛选毛利偏差订单",
          "点开单笔订单下钻采购价差与材料量差",
        ],
      },
      {
        id: "pur_bom_gate",
        title: "MRP / BOM 数据校验防呆",
        simpleTitle: "待我修改的错单 / 缺料单",
        icon: ShieldAlert,
        route: "/purchase/bom-gate",
        status: "LIVE",
        erpTag: "CHECK",
        priority: "P0",
        roles: ["it_admin", "purchase", "mfg"],
        imVisible: true,
        desc: "只读巡检三大源头问题：无 BOM 订单、订单号与成品料号错位、BOM 版本变更差异；拦截脏数据进入 MRP 算需并推送责任人整改。",
        steps: [
          "查看红灯拦截的缺 BOM 与编码错位单据",
          "按指引在用友 YS 补齐 BOM 或修正编码",
          "触发增量同步后复检自动核销告警",
        ],
      },
      {
        id: "pur_po_draft",
        title: "采购比价与下单草稿",
        simpleTitle: "采购下单草稿审核",
        icon: ShoppingCart,
        route: "/purchase/po-drafts",
        status: "PLANNED",
        erpTag: "OPT",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划对通过 BOM 门禁校验的洁净需求自动匹配历史均价与供应商交期生成采购草稿，经人工审核后写入 YS 草稿态。",
        steps: [
          "仅接收通过 BOM 门禁校验的洁净净需求",
          "对比推荐供应商历史中标价与交期",
          "人工审核确认后推送用友 YS 采购草稿",
        ],
      },
      {
        id: "pur_inventory",
        title: "仓储库存与在途监控",
        simpleTitle: "查库存与呆滞预警",
        icon: Warehouse,
        route: "/purchase/inventory",
        status: "PLANNED",
        erpTag: "STAT",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划面向采购部-仓储组（7 人）：提供现存量库龄分布、安全库存红灯预警、超期呆滞物料清单与在途到货排期。",
        steps: [
          "优先查看低于安全库存下限的红灯物料",
          "核对在途采购单预计到货时间",
          "定期盘点清理超期呆滞库存",
        ],
      },
    ],
  },
  {
    id: "domain_project",
    zone: "workspace",
    ysBadge: "YS 项目云 · 过程/分析",
    title: "4. 项目域（交付/现场）",
    items: [
      {
        id: "prj_process",
        title: "项目过程与里程碑看板",
        simpleTitle: "查项目进度与卡点",
        icon: GanttChart,
        route: "/project/process",
        status: "PLANNED",
        erpTag: "DASH",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "对标 YS 项目云-项目过程：覆盖营销中心-项目部（8 人）与现场项目部（8 人）的里程碑节点进度与提前 72h 交付卡点预警。",
        steps: [
          "按项目号查看签约、齐套、发货、安装全节点",
          "重点盯防提前 72 小时标红的交付卡点",
          "一键推送钉钉提醒协同责任部门处理",
        ],
      },
      {
        id: "prj_analysis",
        title: "项目预算与结算分析",
        simpleTitle: "看项目花超了没有",
        icon: Calculator,
        route: "/project/analysis",
        status: "PLANNED",
        erpTag: "STAT",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "对标 YS 项目云-项目分析：独立于采购 MRP，聚焦项目级预算执行偏差、现场施工费、外协差旅与最终项目结算毛利复盘。",
        steps: [
          "对比单项目目标预算与实际料工费支出",
          "关注超预算 90% 黄灯与 100% 红灯预警",
          "穿透定位超支费用明细完成项目复盘",
        ],
      },
      {
        id: "prj_acceptance_rectify",
        title: "现场签证与消防验收整改闭环",
        simpleTitle: "验收整改与签证",
        icon: ClipboardCheck,
        route: "/project/acceptance-rectify",
        status: "PLANNED",
        erpTag: "GOV",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "面向消防工程现场交付痛点：集中管理现场签证增补留痕、消防验收问题拍照派单与复验销项闭环。",
        steps: [
          "现场拍照上传验收整改项或签证增补单",
          "自动指派责任部门限期整改并留存复验记录",
          "验收通过后同步结算依据至项目分析看板",
        ],
      },
      {
        id: "prj_sop3d",
        title: "3D 装配 SOP 过关考",
        simpleTitle: "装配防错 3D 随堂考",
        icon: Box,
        route: "/project/sop-3d",
        status: "PLANNED",
        erpTag: "UNSTR",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划结合 3D 渲染装配防错图解与随堂自动出题，现场安装施工员扫码考核过关（≥80 分合格上岗），降低现场安装返工。",
        steps: [
          "浏览关键成套设备工序 3D 防错图解",
          "手机端完成 3~5 道必考防错题",
          "达 80 分自动记录合格并将错题沉淀知识库",
        ],
      },
    ],
  },
  {
    id: "domain_mfg",
    zone: "workspace",
    ysBadge: "YS 制造云 · 生产/质量/后服务",
    title: "5. 生产制造与质量域",
    items: [
      {
        id: "mfg_orders",
        title: "生产排程与工单监控",
        simpleTitle: "车间今天排什么工单",
        icon: Factory,
        route: "/mfg/work-orders",
        status: "PLANNED",
        erpTag: "DASH",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划面向生产车间（4 人）：关联销售/项目交期与采购齐套状态，实时呈现生产工单开工、完工进度与瓶颈工序。",
        steps: [
          "查看已齐套可开工的生产工单列表",
          "核对计划完工日期与交期偏差",
          "缺料工单联动采购域高亮跟踪",
        ],
      },
      {
        id: "mfg_check",
        title: "车间报工与制造防呆",
        simpleTitle: "报工防错自检提醒",
        icon: AlertOctagon,
        route: "/mfg/pokayoke",
        status: "PLANNED",
        erpTag: "CHECK",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划识别超额领料、完工未报工、跨工单混料与旧版 BOM 误用等高频操作问题，实时推送车间文员与主管核销。",
        steps: [
          "查看超额领料或完工未报工防呆提示",
          "按指引在车间终端核实补正单据",
          "日清日结消除红灯确保月底成本准确",
        ],
      },
      {
        id: "mfg_qaqc",
        title: "QA / QC 质量检验台账",
        simpleTitle: "来料与现场质检登记",
        icon: BadgeCheck,
        route: "/mfg/quality",
        status: "PLANNED",
        erpTag: "STAT",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划对应质量管理部 QA 组（5 人）+ QC 组（7 人）：汇总来料检验、过程抽检、现场施工 QC 与客诉 8D 闭环不良率统计。",
        steps: [
          "查询来料/过程/出厂质检单与不良记录",
          "跟踪不合格项 8D 整改闭环进度",
          "按月输出供应商与物料不良率排行",
        ],
      },
      {
        id: "mfg_cert_dossier",
        title: "3C 认证 / 型检报告与出厂资料包",
        simpleTitle: "3C 证书与出厂资料",
        icon: FileCheck2,
        route: "/mfg/cert-dossier",
        status: "PLANNED",
        erpTag: "CHECK",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "解决消防成套出厂验收卡点：集中监控 3C 证书、型式检验报告、压力容器资质效期，并按项目一键核对随行资料包。",
        steps: [
          "维护 3C 证书与型检报告效期，临期前 60 天自动预警",
          "按发货清单自动校验出厂「一机一档」资料完整性",
          "一键打包项目全套出厂资质与检验报告",
        ],
      },
      {
        id: "mfg_service",
        title: "设备后服务与调试记录",
        simpleTitle: "现场调试与排障记录",
        icon: Wrench,
        route: "/mfg/after-sales",
        status: "PLANNED",
        erpTag: "OPT",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: false,
        desc: "对标 YS 制造云-设备后服务：对接工程技术中心-调试组，记录设备序列号、现场调试参数与排障步骤并反哺知识库。",
        steps: [
          "录入设备出厂序列号与现场调试运行参数",
          "记录常见故障原因与标准处置方法",
          "审核通过后一键归档至内网调试知识库",
        ],
      },
    ],
  },
  {
    id: "domain_finance",
    zone: "workspace",
    ysBadge: "YS 财务云 · 会计/风控",
    title: "6. 财务与合规风控域",
    items: [
      {
        id: "fin_analytics",
        title: "综合经营分析与业财对账",
        simpleTitle: "月底经营报表（零拼表）",
        icon: PieChart,
        route: "/finance/analytics",
        status: "LIVE",
        erpTag: "STAT",
        priority: "P0",
        roles: ["it_admin", "exec", "finance"],
        imVisible: false,
        desc: "跨订单毛利、采购比价、应收回款与 MRP 镜像实时聚合：唯一财务口径自动汇总经营报表与供应商历史价格波动钻取。",
        steps: [
          "按时间区间与组织维度查看核心经营 KPI",
          "切换供应商比价视图下钻异常高波动采购",
          "一键流式导出标准 UTF-8 BOM 对账报表",
        ],
      },
      {
        id: "fin_cashflow",
        title: "千万级大单 90 天现金流推演",
        simpleTitle: "未来 90 天现金流推演",
        icon: LineChart,
        route: "/finance/cashflow-90d",
        status: "PLANNED",
        erpTag: "DASH",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划结合销售回款里程碑、客户历史延迟天数与采购付款排期，滚动推演未来 30/60/90 天资金净额与缺口红灯预警。",
        steps: [
          "调节回款周期偏移与大单备料付款比例滑块",
          "查看未来 30/60/90 天滚动资金净额曲线",
          "低于安全资金红线时提前生成管理层预警",
        ],
      },
      {
        id: "fin_dict",
        title: "核心指标唯一口径字典",
        simpleTitle: "查指标怎么算（唯一口径）",
        icon: BookMarked,
        route: "/finance/dictionary",
        status: "PLANNED",
        erpTag: "GOV",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划锁定「销售订单毛利」「采购控本毛利」「项目全口径净毛利」三类计算公式与底层镜像表血缘，杜绝各部门口径不一。",
        steps: [
          "检索毛利、回款率、齐套率等核心经营指标",
          "查看财务部锁定的唯一计算公式与税率约定",
          "核对底层 PostgreSQL 视图与同步表血缘",
        ],
      },
    ],
  },
  {
    id: "domain_assets",
    zone: "workspace",
    ysBadge: "非结构化资产 · 内网",
    title: "7. 文控与密级知识域",
    items: [
      {
        id: "asset_nas",
        title: "群晖 NAS 受控文控中心",
        simpleTitle: "受控文档与图纸（文控中心）",
        icon: FolderLock,
        route: "/assets/nas",
        status: "LIVE",
        erpTag: "UNSTR",
        priority: "P0",
        roles: [...ALL_ROLE_PERSPECTIVE_KEYS],
        imVisible: true,
        desc: "全员 137 人受控文档与图纸治理控制面：上传/编辑/查看/下载直跳群晖零流量穿行平台，内置个人 home 选稿校验移交（保留个人备份）、升版强制检出草稿、旧版自动退冷库、历史作废封存与 AI 语料移交。",
        steps: [
          "按项目 5 大标准分区或关键词检索唯一有效版，一键直跳群晖查看或下载",
          "点「发起 NAS 移交」浏览个人 home 选稿、校验目标目录与命名标准后提交主管与文控审批",
          "升版先点「检出修订草稿」拷贝至个人 home 修订再移交，审批通过后 NAS 内部自动归档旧版并上架新版",
        ],
      },
      {
        id: "asset_ecn_change",
        title: "ECN 工程变更与 BOM 影响评估",
        simpleTitle: "ECN 变更联动",
        icon: FileDiff,
        route: "/assets/ecn-change",
        status: "PLANNED",
        erpTag: "CHECK",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: true,
        desc: "打通设计变更到采购/车间的断层：提交 ECN 时自动识别受影响 BOM、在途采购单与车间在制料，防止呆滞料与错装。",
        steps: [
          "工程技术中心登记 ECN 变更与替代料关系",
          "系统自动比对受影响在途采购订单与生产工单",
          "定向推送钉钉变更通知给采购与计划负责人",
        ],
      },
      {
        id: "asset_kb",
        title: "小而专密级知识库 (WeKnora)",
        simpleTitle: "问国标 / 查历史标书",
        icon: BookOpenCheck,
        route: "/assets/kb",
        status: "PLANNED",
        erpTag: "UNSTR",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划按部门角色隔离储能消防国标、历史技术标书与现场调试案例，本地内网算力推理问答，100% 数据不出内网并附原文页码溯源。",
        steps: [
          "输入国标条款、技术方案或故障排查问题",
          "内网本地大模型秒级生成专业解答",
          "点击底部溯源卡片核对受控原文档页码",
        ],
      },
    ],
  },
  {
    id: "domain_platform",
    zone: "admin",
    ysBadge: "YS 应用平台 · 治理/校验",
    title: "8. 应用平台与数据治理",
    items: [
      {
        id: "plat_sync",
        adminGroup: "data_infra",
        title: "用友数据同步中心",
        simpleTitle: "用友数据同步状态检查",
        icon: RefreshCw,
        route: "/platform/ys-sync",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: false,
        desc: "管理 11 张 sync_ys_* 核心治理表、41 个水位线域、97 万+ 行标准化单据镜像、6 泳道业财拓扑与批量对账清理。",
        steps: [
          "核查顶部环境熔断状态与各表远端待同步差额",
          "夜间 18:00–08:00 自动逐表同步并 API 对账物理清理",
          "白天差异可通过「一键批量对账」快速排查清理",
        ],
      },
      {
        id: "plat_validate",
        adminGroup: "data_infra",
        title: "ERP 数据校验与用户防呆中心",
        simpleTitle: "各部门错单整改与外发派单",
        icon: ShieldCheck,
        route: "/platform/data-quality",
        status: "LIVE",
        erpTag: "CHECK",
        priority: "P1",
        roles: ["it_admin", "finance", "qa"],
        imVisible: true,
        desc: "集中汇总跨财务/销售/采购/仓储/工程的 8 类业财单据异常与 BOM 门禁问题，明确展示各部门及个人修复闭环率，支持一键导出待修原始单据 CSV 与催办通知单发给经办人尽快修复。",
        steps: [
          "点击「一键扫描复核修复进展」自动核销用友已改好单据",
          "按部门或责任人查看待办排行并生成钉钉/企微催办单",
          "点击「导出底层待修单据 CSV」发给业务/财务逐单修复",
        ],
      },
      {
        id: "plat_rbac",
        adminGroup: "identity_storage",
        title: "部门×角色权限赋权矩阵",
        simpleTitle: "管各部门与个人谁能看什么",
        icon: Users,
        route: "/platform/rbac",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: false,
        desc: "严格对齐钉钉实际部门树与 12+1 独立职能部门角色：支持按部门配置极简默认菜单，也支持针对跨部门扩展需求按个人单独勾选菜单或叠加角色。",
        steps: [
          "在「钉钉通讯录与人员赋权」按实际部门对齐角色或给个人配特批菜单",
          "在「部门默认菜单配置矩阵」随时勾选/精简各部门可见菜单",
          "切换顶部部门视角实时验收各部门极简菜单效果",
        ],
      },
      {
        id: "plat_net",
        adminGroup: "identity_storage",
        title: "Web 服务 DNAT 与运维审计",
        simpleTitle: "外网发布与备份监控",
        icon: Network,
        route: "/platform/ops",
        status: "PLANNED",
        erpTag: "GOV",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: false,
        desc: "规划集中管理 Web 服务 DNAT 发布映射、Nginx 反代健康度（18000/18080）、pgBackRest 异机备份校验与全量操作安全审计。",
        steps: [
          "巡检 API、Web 与独立 Sync Worker 容器健康度",
          "核查每日 pgBackRest 数据库基线与增量备份",
          "审计关键配置变更与大批量数据导出日志",
        ],
      },
    ],
  },
  {
    id: "domain_lab",
    zone: "admin",
    ysBadge: "FDE 闭环 · 防乱排机制",
    title: "9. FDE 实验室与孵化沙盒",
    items: [
      {
        id: "org_digital_employees",
        zoneOverride: "workspace",
        workspaceGroup: "ai",
        title: "数字员工花名册与岗位能力矩阵",
        simpleTitle: "数字员工花名册",
        icon: Bot,
        route: "/digital-employees",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ["it_admin"],
        imVisible: true,
        desc: "将数字员工纳入企业正式组织架构：清晰定义各部门数字员工的数据材料、切入工作环节、L1-L4 能力演进方向与待开发 Backlog。",
        steps: [
          "按部门查看归属数字员工的数据材料与工作切入点",
          "核对当前 L1-L4 能力成熟度与已投产底座",
          "点击「补充该岗位待开发能力」直接联动全员需求池",
        ],
      },
      {
        id: "lab_fde",
        adminGroup: "ai_fde_gov",
        title: "数字员工与 FDE 任务台",
        simpleTitle: "提提效需求（FDE 申报）",
        icon: Bot,
        route: "/lab/fde-tasks",
        status: "LIVE",
        erpTag: "SANDBOX",
        priority: "P1",
        roles: ["it_admin"],
        imVisible: false,
        desc: "管理数字员工协同、FDE 研发任务立项（≥5 人高频且单次省时 >10 分钟）、幂等派发执行（mutation_receipts）与按日研发日志。",
        steps: [
          "创建或筛选符合提效准入门槛的 FDE 研发任务",
          "携带幂等键安全派发并跟踪执行报告摘要",
          "查阅按日归档的平台研发演进日志",
        ],
      },
      {
        id: "lab_personal_ai",
        adminGroup: "ai_fde_gov",
        title: "个人散兵 AI 纳管与脱敏",
        simpleTitle: "个人 AI 防泄密自检",
        icon: Sparkles,
        route: "/lab/personal-ai",
        status: "PLANNED",
        erpTag: "CHECK",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: true,
        desc: "规划严划企业内网 AI 与外部个人 AI 安全边界：提供外发文本敏感词（底价、毛利明细、报价单、CAD 源图）前置脱敏自检。",
        steps: [
          "发往外部 AI 前粘贴文本进行敏感红线自检",
          "严禁上传采购底价、未公开报价单与 CAD 源图",
          "涉及内部业务数据一律改用内网受控知识库",
        ],
      },
      {
        id: "lab_sandbox",
        adminGroup: "ai_fde_gov",
        title: "新 Demo 孵化沙盒画廊",
        simpleTitle: "新工具试用区（沙盒）",
        icon: FlaskConical,
        route: "/lab/sandbox",
        status: "SANDBOX",
        erpTag: "SANDBOX",
        priority: "P2",
        roles: ["it_admin"],
        imVisible: false,
        desc: "根治菜单乱排机制：任何未验收通过的新想法与新原型一律先挂载到此沙盒画廊试用评分，达 ≥80 分后再正式晋升入对应业务域。",
        steps: [
          "将新业务原型登记挂载至沙盒画廊集中试用",
          "业务部门关键用户试用并评估真实省时得分",
          "验收满 80 分后由数字化部正式编入左侧业务域",
        ],
      },
    ],
  },
  {
    id: "domain_support",
    zone: "workspace",
    title: "10. 需求与帮助",
    ysBadge: "全员反馈 · 使用手册",
    items: [
      {
        id: "requirement_intake",
        title: "全员需求与痛点收集",
        simpleTitle: "提需求 / 看进展",
        icon: MessageSquarePlus,
        route: "/requirements",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ALL_ROLE_PERSPECTIVE_KEYS,
        imVisible: true,
        desc: "面向消防成套工程全员的需求与痛点收集台账：支持图片粘贴/上传、钉钉分享转发，按人员、部门、类型、已读与完成状态闭环跟踪。",
        steps: [
          "点击「我要提需求」或右侧悬浮「需求与反馈」提交痛点与截图",
          "数字化部阅办加工、评估优先级并指定能力落地模块",
          "完成后标注交付说明并提供能力入口一键直达",
        ],
      },
      {
        id: "help_docs",
        title: "平台使用帮助文档",
        simpleTitle: "界面帮助手册",
        icon: HelpCircle,
        route: "/help",
        status: "LIVE",
        erpTag: "GOV",
        priority: "P0",
        roles: ALL_ROLE_PERSPECTIVE_KEYS,
        imVisible: true,
        desc: "内置全平台界面使用指南、各业务域操作路径、双模式切换说明、用友同步治理规范与常见问题自助排查手册。",
        steps: [
          "按模块分类或输入关键词快速检索功能操作说明",
          "点击文档内「直达该功能」按钮直接跳转对应业务页面",
          "如遇文档未覆盖问题，一键发起需求与痛点反馈",
        ],
      },
    ],
  },
];

export interface FlattenedMenuItem extends MenuItemSpec {
  readonly domainId: string;
  readonly domainTitle: string;
  readonly ysBadge: string;
  readonly zone: PortalZone;
  readonly resolvedWorkspaceGroup: WorkspaceNavGroupKey;
  readonly resolvedAdminGroup: AdminNavGroupKey;
}

function resolveDefaultWorkspaceGroup(
  domainId: string,
  item: MenuItemSpec,
): WorkspaceNavGroupKey {
  if (item.workspaceGroup) return item.workspaceGroup;
  if (domainId === "domain_assets") return "knowledge";
  if (domainId === "domain_support") return "support";
  if (item.id === "role_home") return "home";
  if (item.id === "ai_hub" || item.id === "org_digital_employees") return "ai";
  return "business";
}

function resolveDefaultAdminGroup(
  domainId: string,
  item: MenuItemSpec,
): AdminNavGroupKey {
  if (item.adminGroup) return item.adminGroup;
  if (domainId === "domain_platform") return "data_infra";
  return "ai_fde_gov";
}

export const ALL_MENU_ITEMS: readonly FlattenedMenuItem[] = MENU_DOMAINS.flatMap(
  (d) =>
    d.items.map((it) => ({
      ...it,
      domainId: d.id,
      domainTitle: d.title,
      ysBadge: d.ysBadge,
      zone: it.zoneOverride ?? d.zone,
      resolvedWorkspaceGroup: resolveDefaultWorkspaceGroup(d.id, it),
      resolvedAdminGroup: resolveDefaultAdminGroup(d.id, it),
    })),
);

export function findMenuItemByPathname(
  pathname: string,
): FlattenedMenuItem | undefined {
  if (pathname === "/") {
    return ALL_MENU_ITEMS.find((i) => i.route === "/");
  }
  // 优先精确匹配，其次前缀匹配（如 /platform/ys-sync/topology 归属 /platform/ys-sync）
  const exact = ALL_MENU_ITEMS.find((i) => i.route === pathname);
  if (exact) return exact;
  return ALL_MENU_ITEMS.filter((i) => i.route !== "/")
    .sort((a, b) => b.route.length - a.route.length)
    .find((i) => pathname.startsWith(`${i.route}/`));
}
