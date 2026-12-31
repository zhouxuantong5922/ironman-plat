import {
  ArrowRight,
  BookOpen,
  Bot,
  Database,
  FolderLock,
  HelpCircle,
  LayoutDashboard,
  MessageSquarePlus,
  Search,
  ShieldCheck,
  ShoppingCart,
  TrendingUp,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { DmsVisualManualSection } from "./DmsVisualManualSection";

interface HelpArticle {
  readonly id: string;
  readonly category:
    | "dms"
    | "quickstart"
    | "feedback"
    | "purchase"
    | "sales_fin"
    | "ops"
    | "digital_org"
    | "faq";
  readonly categoryLabel: string;
  readonly title: string;
  readonly summary: string;
  readonly audience: string;
  readonly steps: readonly string[];
  readonly tips?: string;
  readonly route?: string;
  readonly routeLabel?: string;
}

const CATEGORY_TABS = [
  { id: "ALL", label: "全部文档" },
  { id: "dms", label: "文控与群晖 NAS（图文手册）" },
  { id: "quickstart", label: "快速上手与界面" },
  { id: "feedback", label: "需求与痛点反馈" },
  { id: "purchase", label: "采购 / MRP / BOM" },
  { id: "sales_fin", label: "销售与业财分析" },
  { id: "ops", label: "用友同步与运维" },
  { id: "digital_org", label: "数字员工与权限" },
  { id: "faq", label: "常见问题 FAQ" },
] as const;

const HELP_ARTICLES: readonly HelpArticle[] = [
  {
    id: "guide-dms-overview",
    category: "dms",
    categoryLabel: "文控与群晖 NAS",
    title: "群晖 NAS 受控文控中心：6 大受控区规划与目录联动自动编码",
    summary:
      "上传、看图、下载全部直走内网群晖零卡顿；平台负责绿盾加密拦截、自动编码、审批流转与 NAS 内部原子移交上架，覆盖公司制度、部门文档、项目主库、标准件、摩世勒独立区与 AI 语料库。",
    audience: "全体员工 / 文控 / 主管",
    steps: [
      "员工通过 Synology Drive 或浏览器先将明文文件放入自己的 home/Backup/<个人目录>。",
      "在平台「7. 文控与密级知识域 → 群晖 NAS 受控文控中心」点击任意流程框格启动向导，选定目标受控区及子目录。",
      "系统按目标文件夹自动联动生成标准编码（例如项目 PDF 图用 {项目号}-PDF-001，CAD 原图用 {项目号}-CAD-001），支持逐份微调且永不覆盖 home 原稿。",
      "核验通过后由 NAS 内部毫秒级移交上架至正式区，历史旧版与作废文件全部自动转入 ARC_历史归档冷库，绝不物理删除。",
    ],
    tips: "点击上方「文控与群晖 NAS（图文手册）」标签页，可查看完整的架构流转图、全部 8 大流程图解与 4 大管理角色权责矩阵。",
    route: "/assets/nas",
    routeLabel: "进入群晖 NAS 受控文控中心",
  },
  {
    id: "guide-dms-8-workflows",
    category: "dms",
    categoryLabel: "文控与群晖 NAS",
    title: "文控 8 大核心流程速查（发新 / 升版 / 改码 / 转 AI / 作废 / 审批 / 转委派 / 外发）",
    summary:
      "文控页面顶部「操作流程指引」切换不同流程标签后，下方对应的 4 个步骤框格全部统一支持点击直接启动该流程的弹窗或进入对应审批台。",
    audience: "全体员工 / 文控 / 主管",
    steps: [
      "普通员工 5 大流程：① 发新文件（含工程 CAD 原图评审归档与 PDF 发布）；② 修改正式文件（检出草稿到 home → 改完传递送审 → 旧版自动入冷库）；③ 改编码/另存新份（零覆盖）；④ 移交 AI 语料库（脱敏后供 WeKnora 摄取）；⑤ 移动到废弃冷库（主管必审、追加 _已作废_日期 封存）。",
      "审批与治理 3 大流程：⑥ 主管审批与文控三项核验（默认日常免主管审、归口文控直审）；⑦ 选错转委派、管理员显式代审与发起人撤回；⑧ CAD 原图保护（严禁外发）与 PDF 受控外发链接。",
      "批量提交多个文件时，系统自动合并为 1 条钉钉个人工作通知卡片直达审批人，退回也会自动钉钉通知发起人。",
    ],
    route: "/assets/nas",
    routeLabel: "去体验流程指引卡片",
  },
  {
    id: "guide-dms-roles-safeguards",
    category: "dms",
    categoryLabel: "文控与群晖 NAS",
    title: "文控 4 大角色分工、绿盾 512B 加密拦截与项目文档 8 项完备性检查",
    summary:
      "通过可叠加角色（dms_controller / dms_manager）、512B 加密头自动检测拦截、项目 8 项齐套巡检与钉钉全局限流（并发 5 / QPS 5），保障小企业高效流转又不失合规红线。",
    audience: "文控专员 / 部门主管 / 管理员",
    steps: [
      "权限边界：仅被指派的文控或主管可审批名下工单；管理员不可暗中越权通过，紧急代审必须先走「明确转委派给自己」写入审计留痕。",
      "绿盾防呆：移交与另存编码前自动读取文件前 512 字节特征头，检出加密密文立即红牌拦截，要求先解密再提交。",
      "项目完备性：在「按项目找图」查看合同、CAD、PDF、BOM、原理图、FAT、说明书、SAT 8 项齐套度，缺项可点「去补交 →」一键预填向导，管理员可在治理弹窗自定义规则。",
      "钉钉治理：通讯录默认每月自动同步 1 次（可手动同步）；管理员可在治理弹窗一键发送个人工作通知测试卡片自检连通性。",
    ],
    route: "/assets/nas?tab=approvals",
    routeLabel: "打开审核与文控移交台",
  },
  {
    id: "guide-layout-nav",
    category: "quickstart",
    categoryLabel: "快速上手与界面",
    title: "左侧业务域菜单、默认收缩与角色工作台说明",
    summary:
      "平台按用友 YS 业务域划分为 9 大分组，登录后默认停留在「角色工作台首页」，左侧业务域子菜单默认收缩，点击任意域标题即可展开。",
    audience: "全体员工",
    steps: [
      "登录后默认展示左侧一级业务域列表，点击任意域（如「3. 采购域」「10. 需求与帮助」）展开或收起子菜单。",
      "如需临时全屏查看宽表，可点击顶部面包屑左侧的「收起/展开侧边栏」按钮手动切换。",
      "左侧顶部支持按「全部 / 第一批紧迫 / 已投产 / 待建设」快速过滤菜单；灰色项为锁定路由的待建模块。",
    ],
    tips: "主视图卡片中带绿色「已投产」或蓝色「已拆分」标签的模块均可直接点击进入。",
    route: "/",
    routeLabel: "返回角色工作台首页",
  },
  {
    id: "guide-ui-modes",
    category: "quickstart",
    categoryLabel: "快速上手与界面",
    title: "极简员工模式 vs 专业管理模式，以及账号改密",
    summary:
      "顶部导航栏提供一键模式切换，兼顾一线员工极简操作与管理层/IT 的全量治理视图。",
    audience: "全体员工 / 管理员",
    steps: [
      "「极简员工模式」：页面顶部自动显示绿底「本页怎么用」三步操作指引，菜单名称切换为通俗白话。",
      "「专业管理模式」：展示完整业务域术语、用友口径标签、指标明细与高级筛选条件。",
      "管理员可通过顶部「角色视角预览」下拉框临时切换 8 类岗位视角，核对各部门可见范围。",
      "本地账号首次登录会弹出强制改密窗口；日常改密可点击左侧底部账号区完成。",
    ],
  },
  {
    id: "guide-requirements",
    category: "feedback",
    categoryLabel: "需求与痛点反馈",
    title: "如何提报业务痛点、粘贴截图与钉钉群分享",
    summary:
      "支持从「10. 需求与帮助 → 全员需求与痛点收集」或任意页面右侧悬浮「需求与反馈」按钮快速提报。",
    audience: "全体员工",
    steps: [
      "在任意页面遇到卡点，直接点击右侧边缘蓝色「需求与反馈」悬浮条，系统自动记录当前所在页面路径。",
      "图片导入支持三种方式：直接 Ctrl+V 粘贴截图、鼠标拖拽图片到虚线框、或点击选择本地图片/手机拍照（单张 ≤ 5MB，最多 5 张）。",
      "点击「分享链接」或「钉钉转发话术」，可一键复制带部门预填参数的填报入口发到部门钉钉群。",
      "提交后可在台账中实时查看数字化部是否已读、加工方案、完成状态及上线后的「直达能力入口」。",
    ],
    tips: "管理员与数字化部可在详情弹窗中标记已读、拆解落地模块（如 BOM 门禁、MRP 看板、数字员工等）并闭环完成。",
    route: "/requirements",
    routeLabel: "进入全员需求与痛点收集",
  },
  {
    id: "guide-mrp-bom",
    category: "purchase",
    categoryLabel: "采购 / MRP / BOM",
    title: "MRP 算需齐套、BOM 数据校验防呆与采购毛利",
    summary:
      "MRP 与采购毛利已独立归并至「2. 采购域」，解决消防成套项目缺料、BOM 错漏与采购成本偏差问题。",
    audience: "采购部 / 工程技术中心 / 计划物控",
    steps: [
      "「MRP / BOM 数据校验防呆」：在算需或下单前自动扫描物料编码缺失、BOM 层次异常与规格冲突，拦截脏数据。",
      "「MRP 算需与齐套看板」：按项目维度查看缺料明细、在途采购与齐套率风险。",
      "「采购毛利与成本控制」：对比合同预算与实际采购价差，高亮异常涨价物料。",
    ],
    route: "/purchase/bom-gate",
    routeLabel: "打开 BOM 校验防呆",
  },
  {
    id: "guide-sales-fin",
    category: "sales_fin",
    categoryLabel: "销售与业财分析",
    title: "销售回款、应收催收草稿与综合经营业财对账",
    summary:
      "打通用友 YS 销售订单、应收账龄与财务经营分析口径，辅助营销与财务协同催收。",
    audience: "营销中心 / 财务部 / 管理层",
    steps: [
      "「销售订单与回款看板」：查看各项目合同额、已开票、已回款与逾期账龄分布。",
      "「应收催收与跟单草稿」：自动生成临期/逾期催收话术草稿，供业务员核对后发送客户。",
      "「综合经营分析与业财对账」：汇总收入、成本、毛利与回款核心指标，避免跨部门口径打架。",
    ],
    route: "/sales/orders",
    routeLabel: "打开销售订单与回款看板",
  },
  {
    id: "guide-ys-sync",
    category: "ops",
    categoryLabel: "用友同步与运维",
    title: "用友数据同步中心（A/B/C/D 通道与安全暂停）",
    summary:
      "实时监控 68 万+ 用友 YS 镜像表同步状态，支持单表触发、快通道拉取、僵尸进程清理与关机前安全暂停。",
    audience: "数字化部 / 运维管理员",
    steps: [
      "A/B/C/D 通道分级：核心单据走快通道高频增量同步，低频档案走全量/慢通道，降低用友 API 限流风险。",
      "如遇到异常卡死任务，点击「一键清理僵尸任务」释放锁并恢复调度。",
      "开发机或服务器关机/发版前，先点击「安全暂停同步」等待运行中任务优雅落盘，避免中断脏写。",
      "所有定时策略持久化保存在 PostgreSQL `sync_ys_settings` 表中，Worker 与前端统一受控。",
    ],
    route: "/platform/ys-sync",
    routeLabel: "进入用友数据同步中心",
  },
  {
    id: "guide-digital-employees",
    category: "digital_org",
    categoryLabel: "数字员工与权限",
    title: "数字员工花名册定位与部门角色权限矩阵",
    summary:
      "数字员工定位为各一级部门的正式组织成员，基于本部门数据材料切入明确业务环节，沿 L1–L4 能力逐级演进。",
    audience: "各部门负责人 / 数字化部",
    steps: [
      "在「数字员工花名册与岗位能力矩阵」中按部门查看归属数字员工的数据材料、工作切入点与待开发 Backlog。",
      "点击卡片右下角「补充该岗位待开发能力」可直接带部门参数跳转需求池提交新能力诉求。",
      "在「部门×角色权限赋权矩阵」中统一维护 13 个一级部门、135 人与 8 类角色视角的数据及菜单权限。",
    ],
    route: "/digital-employees",
    routeLabel: "查看数字员工花名册",
  },
  {
    id: "faq-db-lights",
    category: "faq",
    categoryLabel: "常见问题 FAQ",
    title: "顶部「主库 / 镜像库」红绿灯含义与常见故障自查",
    summary:
      "右上角双库探针实时反映后端 PostgreSQL 连接健康度，方便运维与用户快速判断系统状态。",
    audience: "全体员工 / 运维",
    steps: [
      "主库绿灯：核心业务、登录鉴权、需求收集与用友同步数据均正常工作。",
      "镜像库红灯但主库绿灯：若独立只读镜像库暂未启用（如开发环境），不影响主业务与 68 万条主库同步表使用。",
      "点击提示「仅管理员或数字化部可操作」：属于正常角色权限隔离，如需开通请通过右侧「需求与反馈」申请。",
      "图片上传失败：请检查单张图片是否超过 5MB，以及格式是否为 PNG / JPG / WEBP / GIF。",
    ],
  },
];

function getCategoryIcon(cat: HelpArticle["category"]) {
  switch (cat) {
    case "dms":
      return FolderLock;
    case "quickstart":
      return LayoutDashboard;
    case "feedback":
      return MessageSquarePlus;
    case "purchase":
      return ShoppingCart;
    case "sales_fin":
      return TrendingUp;
    case "ops":
      return Database;
    case "digital_org":
      return Bot;
    case "faq":
      return ShieldCheck;
  }
}

export default function HelpDocsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const catParam = searchParams.get("cat");
  const validCatIds = useMemo(() => new Set<string>(CATEGORY_TABS.map((t) => t.id)), []);
  const [activeCat, setActiveCat] = useState<string>(() =>
    catParam && validCatIds.has(catParam) ? catParam : "ALL",
  );
  const [keyword, setKeyword] = useState("");

  useEffect(() => {
    if (catParam && validCatIds.has(catParam)) {
      setActiveCat(catParam);
    } else if (!catParam) {
      setActiveCat("ALL");
    }
  }, [catParam, validCatIds]);

  const handleSelectCat = (nextCat: string) => {
    setActiveCat(nextCat);
    if (nextCat === "ALL") {
      setSearchParams({}, { replace: true });
    } else {
      setSearchParams({ cat: nextCat }, { replace: true });
    }
  };

  const filtered = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return HELP_ARTICLES.filter((item) => {
      if (activeCat !== "ALL" && item.category !== activeCat) return false;
      if (!kw) return true;
      const haystack = [
        item.title,
        item.summary,
        item.categoryLabel,
        item.audience,
        item.tips ?? "",
        ...item.steps,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(kw);
    });
  }, [activeCat, keyword]);

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-2xl border border-blue-200/80 bg-gradient-to-r from-blue-50 via-white to-sky-50/70 p-5 dark:border-blue-900/50 dark:from-blue-950/30 dark:via-card dark:to-sky-950/20">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-white px-2.5 py-0.5 text-xs font-semibold text-blue-700">
              <BookOpen className="size-3.5" />
              <span>铁人数智平台 · 界面使用与操作手册</span>
            </div>
            <h1 className="mt-2 text-lg font-bold text-slate-900 dark:text-foreground">
              平台使用帮助文档中心
            </h1>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
              汇总当前已上线全部模块的操作路径、用友同步治理说明、需求痛点提报方式与常见问题排查；支持按关键词检索并一键直达对应业务界面。
            </p>
          </div>
          <button
            type="button"
            onClick={() => navigate("/requirements?mode=submit")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700"
          >
            <MessageSquarePlus className="size-4" />
            <span>没找到答案？提需求 / 反馈</span>
          </button>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[260px] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
            <input
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              placeholder="搜索功能说明，例如：文控、群晖、绿盾、编码、转委派、完备性、截图、MRP、用友同步..."
              className="w-full rounded-xl border border-slate-200 bg-white py-2 pr-3 pl-9 text-xs focus:border-blue-500 focus:outline-none dark:border-border dark:bg-background"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {CATEGORY_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => handleSelectCat(tab.id)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                  activeCat === tab.id
                    ? "bg-blue-600 text-white"
                    : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* 群晖 NAS 文控中心图文总体使用手册：切到「文控与群晖 NAS」全量展示；在「全部文档」且未输入关键词时提供醒目图文入口卡片 */}
      {activeCat === "dms" && !keyword.trim() && <DmsVisualManualSection />}

      {activeCat === "ALL" && !keyword.trim() && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-gradient-to-r from-emerald-50/90 via-white to-sky-50/70 px-5 py-4 shadow-2xs dark:border-emerald-900/50 dark:from-emerald-950/30 dark:via-card dark:to-sky-950/20">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white shadow-xs">
              <FolderLock className="size-5" />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                  重点推荐 · 图文全景手册
                </span>
                <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                  群晖 NAS 受控文控中心：总体规划、8 大流程、4 大角色与 5 大智能防呆图解
                </h2>
              </div>
              <p className="mt-1 text-xs text-slate-600 dark:text-muted-foreground">
                包含 6 大受控区编码公式、发新/升版/改码/转AI/作废/审批/转委派/CAD与PDF外发全部 8 大流程图、文控/主管/管理员权责矩阵与绿盾 512B 加密拦截说明。
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => handleSelectCat("dms")}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700"
          >
            <BookOpen className="size-3.5" />
            <span>展开完整图文使用手册</span>
            <ArrowRight className="size-3.5" />
          </button>
        </div>
      )}

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-xs text-slate-500 dark:border-border dark:bg-card">
          <HelpCircle className="mx-auto mb-2 size-8 text-slate-300" />
          <p>未检索到与「{keyword}」相关的帮助文档。</p>
          <button
            type="button"
            onClick={() => navigate("/requirements?mode=submit")}
            className="mt-3 inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 font-semibold text-white hover:bg-blue-700"
          >
            <MessageSquarePlus className="size-3.5" />
            <span>直接提交此问题到需求池</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {filtered.map((art) => {
            const Icon = getCategoryIcon(art.category);
            return (
              <div
                key={art.id}
                className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs transition hover:border-blue-300 dark:border-border dark:bg-card"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                      <Icon className="size-4" />
                    </span>
                    <div>
                      <span className="inline-block rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                        {art.categoryLabel}
                      </span>
                      <h2 className="mt-0.5 text-sm font-bold text-slate-900 dark:text-foreground">
                        {art.title}
                      </h2>
                    </div>
                  </div>
                  <span className="shrink-0 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] text-slate-500">
                    适用：{art.audience}
                  </span>
                </div>

                <p className="mt-2.5 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
                  {art.summary}
                </p>

                <ol className="mt-3 space-y-1.5 rounded-xl bg-slate-50/80 p-3 text-xs text-slate-700 dark:bg-muted/30 dark:text-foreground">
                  {art.steps.map((step, idx) => (
                    <li key={step} className="flex items-start gap-2">
                      <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[10px] font-bold text-white">
                        {idx + 1}
                      </span>
                      <span className="leading-relaxed">{step}</span>
                    </li>
                  ))}
                </ol>

                {art.tips && (
                  <p className="mt-2.5 rounded-lg border border-amber-200/80 bg-amber-50/60 px-3 py-1.5 text-[11px] text-amber-900">
                    提示：{art.tips}
                  </p>
                )}

                {art.route && (
                  <div className="mt-auto flex justify-end pt-3">
                    <button
                      type="button"
                      onClick={() => navigate(art.route!)}
                      className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 transition hover:bg-blue-100"
                    >
                      <span>{art.routeLabel || "直达该功能"}</span>
                      <ArrowRight className="size-3.5" />
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
