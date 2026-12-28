import type { RolePerspectiveKey } from "./menuManifest";

export type HubPillarId = "orchestrator" | "hub" | "gatekeeper" | "brain";
export type CapStatus = "LIVE" | "PARTIAL" | "PLANNED";

export interface HubPillarSpec {
  readonly id: HubPillarId;
  readonly title: string;
  readonly en: string;
  readonly color: "blue" | "indigo" | "rose" | "emerald";
  readonly goal: string;
  readonly sources: string;
  readonly liveCount: number;
  readonly plannedCount: number;
}

export interface ExternalPlatformSpec {
  readonly id: string;
  readonly name: string;
  readonly role: string;
  readonly status: CapStatus;
  readonly statusLabel: string;
  readonly direction: string;
  readonly jumpCapability: string;
  readonly redline: string;
  readonly internalRoute: string;
  readonly internalRouteLabel: string;
}

export interface LifecycleStageSpec {
  readonly id: "S1" | "S2" | "S3" | "S4" | "S5" | "S6";
  readonly name: string;
  readonly short: string;
  readonly status: CapStatus;
  readonly statusLabel: string;
  readonly pain: string;
  readonly dataFlow: string;
  readonly hubRoles: {
    readonly orchestrator: string;
    readonly hub: string;
    readonly gatekeeper: string;
    readonly brain: string;
  };
  readonly solved: readonly { label: string; route?: string }[];
  readonly todo: readonly string[];
  readonly dependsOn: readonly string[];
}

export interface RoleGuideSpec {
  readonly id: string;
  readonly roleKeys: readonly RolePerspectiveKey[];
  readonly name: string;
  readonly dept: string;
  readonly mission: string;
  readonly upstream: string;
  readonly coreWork: string;
  readonly downstream: string;
  readonly tools: readonly { label: string; route?: string }[];
  readonly redlines: readonly string[];
  readonly sop: readonly string[];
  readonly onboarding: string;
}

export interface TeamDependencySpec {
  readonly id: string;
  readonly team: string;
  readonly input: string;
  readonly unlocks: string;
  readonly ifMissing: string;
  readonly defaultReady: boolean;
  readonly relatedRoutes: readonly string[];
}

export interface CapabilityRowSpec {
  readonly name: string;
  readonly pillar: HubPillarId;
  readonly stage: string;
  readonly goal: string;
  readonly source: string;
  readonly status: CapStatus;
  readonly team: string;
  readonly route?: string;
}

export const HUB_PILLARS: readonly HubPillarSpec[] = [
  {
    id: "orchestrator",
    title: "项目主线编排器",
    en: "Project Orchestrator",
    color: "blue",
    goal: "用全局唯一 Project_ID 串联 S1 投标预算到 S6 回款毛利，彻底告别按单据割裂、查不到项目全貌。",
    sources: "用友销售订单 + 项目立项 + 工程图纸 + 车间齐套 + 工地补料",
    liveCount: 3,
    plannedCount: 3,
  },
  {
    id: "hub",
    title: "跨系统流转枢纽",
    en: "Cross-System Hub",
    color: "indigo",
    goal: "零侵入连接用友、CAD/NAS、钉钉、kkFileView、ONLYOFFICE 与 WeKnora，一线不双份录单，一键跳转专业工具。",
    sources: "6 大外部/支撑系统（OpenAPI 只读镜像 + 受控文件监听 + 钉钉卡片）",
    liveCount: 3,
    plannedCount: 3,
  },
  {
    id: "gatekeeper",
    title: "规则校验守门员",
    en: "Rule Gatekeeper",
    color: "rose",
    goal: "把“无受控图不生产、无 ECN 不改图、无项目号不补料、缺 3C 不发运”固化为系统硬拦截，消灭口头扯皮。",
    sources: "用友物料主档 + 制造 BOM + 在途采购单 + 3C 资质库 + SOP 母版",
    liveCount: 1,
    plannedCount: 4,
  },
  {
    id: "brain",
    title: "经营数据汇总大脑",
    en: "Business Intelligence Brain",
    color: "emerald",
    goal: "只输出能直接点名派单的三张行动看板（齐套缺料、实时动态毛利、应收逾期），从竣工后算账变过程止损。",
    sources: "用友出入库/应收/采购价 + 工地补料/外协差旅 + 指标口径字典",
    liveCount: 2,
    plannedCount: 2,
  },
];

export const EXTERNAL_PLATFORMS: readonly ExternalPlatformSpec[] = [
  {
    id: "ext_ys",
    name: "用友 YonSuite",
    role: "账务与供应链内核",
    status: "LIVE",
    statusLabel: "已打通 (68万+镜像行)",
    direction: "只读 OpenAPI 镜像 → PG16",
    jumpCapability:
      "A/B/C/D 四级同步通道与安全暂停已投产，支撑 MRP 齐套、采购毛利、应收回款与每日 0 差异对账。",
    redline: "零内核二次开发，严禁直写用友生产表。",
    internalRoute: "/platform/ys-sync",
    internalRouteLabel: "进入用友数据同步中心",
  },
  {
    id: "ext_dingtalk",
    name: "钉钉工作台",
    role: "统一身份与轻移动入口",
    status: "LIVE",
    statusLabel: "SSO 与通讯录已打通",
    direction: "双向（免登/审批回流 ↔ 异常卡片推送）",
    jumpCapability:
      "免密登录门户、13 部门 135 人通讯录同步；后续承接 ECN 预警卡、逾期催收卡与工地拍照补料。",
    redline: "不在钉钉堆积复杂台账，只做轻入口与精准异常推送。",
    internalRoute: "/platform/rbac",
    internalRouteLabel: "查看部门×角色赋权矩阵",
  },
  {
    id: "ext_cad_nas",
    name: "中望 CAD + 群晖 NAS",
    role: "工程图纸与四级受控文控",
    status: "PARTIAL",
    statusLabel: "NAS 底座就绪 · 抽 BOM 待配图框",
    direction: "NAS 03_现行受控区监听 → ezdxf 解析入库",
    jumpCapability:
      "设计师照常画 CAD、按 01草稿→02评审→03受控→04作废归档，中台自动抽明细并预检编码。",
    redline: "严禁强推 Markdown；不替代 CAD 绘图，沿用现有终端加密。",
    internalRoute: "/purchase/bom-gate",
    internalRouteLabel: "打开 MRP / BOM 防呆门禁",
  },
  {
    id: "ext_preview",
    name: "kkFileView + ONLYOFFICE",
    role: "水印在线审图与 Office 协同",
    status: "PLANNED",
    statusLabel: "容器方案已定 · 待部署联调",
    direction: "独立 Docker 容器 iframe 嵌入中台跳转",
    jumpCapability:
      "车间/外协在线看带“项目号+姓名+日期”水印的最新 DWG/PDF；业务在线编原汁原味 Word/Excel。",
    redline: "车间账号禁止下载 DWG 源文件，杜绝按旧图加工与泄密。",
    internalRoute: "/assets/ecn-change",
    internalRouteLabel: "查看 ECN 与文控规划",
  },
  {
    id: "ext_ai",
    name: "WeKnora 知识库 + 数字员工",
    role: "部门语料与 L1–L4 智能辅助",
    status: "PARTIAL",
    statusLabel: "数字员工花名册已投产 · 语料待喂入",
    direction: "SOP Linter 清洗切片 + 部门镜像数据 → AI 问答",
    jumpCapability:
      "按 6 大部门数字员工归属提供选型问答、防呆自查、标书偏离初筛与痛点自动归类。",
    redline: "严格按部门密级隔离，L1–L4 逐级放权，关键写操作必经人工复核。",
    internalRoute: "/digital-employees",
    internalRouteLabel: "进入数字员工花名册",
  },
  {
    id: "ext_self",
    name: "ironman-platform 统一门户",
    role: "全员需求池、权限矩阵与帮助中心",
    status: "LIVE",
    statusLabel: "已投产运行",
    direction: "CentOS 9 Docker 单端口统一入口",
    jumpCapability:
      "已内置全员需求与痛点收集（贴图/钉钉分享）、右侧常驻反馈抽屉与全平台界面使用帮助手册。",
    redline: "严禁双份录入；所有新建模块先落统一门户路由，杜绝孤岛。",
    internalRoute: "/requirements",
    internalRouteLabel: "进入全员需求与痛点收集",
  },
];

export const LIFECYCLE_STAGES: readonly LifecycleStageSpec[] = [
  {
    id: "S1",
    name: "S1 投标与预算基准",
    short: "投标预算",
    status: "PARTIAL",
    statusLabel: "订单已同步 · 预算红线待配",
    pain: "销售反复找技术要历史报价、找财务查回款；签约后预算不拆解，采购超支无人预警。",
    dataFlow:
      "用友销售订单/历史均价 + 历史方案库 → 中台生成唯一 Project_ID 并拆解 4 项分项预算红线 → 推送财务/采购基准",
    hubRoles: {
      orchestrator: "立项自动生成全局唯一 Project_ID，后续所有图纸/采购/补料强绑定。",
      hub: "同步用友立项、销售订单与历史供应商采购均价。",
      gatekeeper: "销售订单审核超 48 小时未挂 BOM 自动预警；超预算采购触发审批拦截。",
      brain: "沉淀历史同类工况方案与结算 BOM，支持一键复用测算。",
    },
    solved: [
      { label: "用友销售订单与回款看板已上线", route: "/sales/orders" },
      { label: "销售订单只读镜像 0 差异同步就绪", route: "/platform/ys-sync" },
    ],
    todo: [
      "《项目编号》与四项分项预算红线冻结",
      "标书技术偏离与成套快速报价模块 (/sales/bidding-quote)",
    ],
    dependsOn: [
      "营销与财务部（提供分项预算口径与历史标书模板）",
      "公司管理层（拍板 Project_ID 唯一主线规范）",
    ],
  },
  {
    id: "S2",
    name: "S2 深化设计与长周期预采",
    short: "深化预采",
    status: "PARTIAL",
    statusLabel: "库存镜像就绪 · 预采冲抵待建",
    pain: "长周期大件（主泵/控制柜/阀门）不提前锁库就延期，提前预采又容易与后续正式 BOM 重复下单。",
    dataFlow:
      "销售域商机 → 工程技术域(技术评审立项 → 确定性计算与五维智能选型 → 锁定快照) → 采购域/项目域/生产制造与质量域",
    hubRoles: {
      orchestrator: "把长周期预采清单挂在 Project_ID 名下，与后续 S3 正式 BOM 形成冲抵关系。",
      hub: "展示用友实时现存量、在途量与参考价，防一物多码。",
      gatekeeper: "专料锁库强绑定项目号，禁止跨项目随意挪用。",
      brain: "跟踪预采与正式 BOM 差额，提前暴露重复下单风险。",
    },
    solved: [
      { label: "用友物料主档与现存量镜像已就绪", route: "/platform/ys-sync" },
      { label: "MRP 算需与齐套看板底座已上线", route: "/purchase/mrp" },
    ],
    todo: ["优选件/标准件库建设", "长周期预采审批流与正式 BOM 自动冲抵核验"],
    dependsOn: [
      "工程技术中心（梳理优选件清单与长周期大件范围）",
      "计划与采购部（确认预采冲抵规则与锁库流程）",
    ],
  },
  {
    id: "S3",
    name: "S3 出图、BOM 校验与 ECN 变更",
    short: "出图与ECN",
    status: "PARTIAL",
    statusLabel: "BOM 门禁已投产 · CAD/ECN 待联调",
    pain: "工程师手抄 CAD 明细到 Excel 耗时数小时；改图靠微信口头通知，导致车间按旧图返工与呆滞料。",
    dataFlow:
      "中望 CAD 标准图框 → ezdxf 自动抽明细 → 核对 PG16 用友主档 → 导出用友 BOM + kkFileView 水印发布 + ECN 5分钟雷达推钉钉",
    hubRoles: {
      orchestrator: "管理图纸/BOM 版本演进（Master→View→Iteration→Diff），保留完整变更轨迹。",
      hub: "对接中望 CAD、群晖 NAS 受控区、kkFileView 水印审图与钉钉变更通知。",
      gatekeeper: "缺码/停用料自动标红拦截导出；ECN 改图 5 分钟内穿透在途采购与车间工单。",
      brain: "将改图原因自动沉淀入“项目错题本”，统计返工损失。",
    },
    solved: [
      { label: "MRP / BOM 数据校验防呆门禁已投产", route: "/purchase/bom-gate" },
      { label: "用友制造 BOM 与在途采购镜像已同步", route: "/platform/ys-sync" },
    ],
    todo: [
      "CAD 标准属性块图框 + ezdxf 自动抽 BOM",
      "kkFileView 动态水印在线审图",
      "ECN 工程变更 5 分钟穿透雷达 (/assets/ecn-change)",
    ],
    dependsOn: [
      "工程技术中心（统一主力产品线 CAD 标准图框与 ECN 必填原因）",
      "成套车间与质量部（配合切换只看水印受控版图纸）",
    ],
  },
  {
    id: "S4",
    name: "S4 分层齐套组装与 3C 放行",
    short: "齐套与3C",
    status: "PARTIAL",
    statusLabel: "MRP/毛利已投产 · 3C放行待建",
    pain: "靠手工导 5 张 Excel 透视表算齐套；临门一脚缺尾料没人催；漏带 3C 证书/型检报告导致工地退货。",
    dataFlow:
      "用友采购入库/委外/现存量 + 3C 证书台账 → 中台按主泵/控制柜/管阀/辅材分层算齐套 → 尾料推钉钉催货 + 3C 100%核验放行",
    hubRoles: {
      orchestrator: "单项目装配进度与齐套率一页透视，串联车间报工与出厂放行。",
      hub: "汇总用友入库/领料进度，联动 kkFileView 审图与钉钉尾料催货卡。",
      gatekeeper: "出厂强制核验 3C 证书、型检报告与铭牌序列号，缺项禁止生成发运放行单。",
      brain: "齐套率 ≥95% 时自动聚焦最后少数缺口尾料，直接点名采购责任人。",
    },
    solved: [
      { label: "MRP 算需与齐套看板已投产", route: "/purchase/mrp" },
      { label: "采购毛利与成本控制看板已投产", route: "/purchase/gross-margin" },
    ],
    todo: [
      "按主泵/控制柜/管阀/辅材分层齐套视图",
      "3C 认证/型检报告效期预警与出厂 0 漏带放行 (/mfg/cert-dossier)",
    ],
    dependsOn: [
      "计划与采购部（明确四大类物料分层口径与齐套催货阈值）",
      "成套车间与质量部（提供 3C/型检报告台账与出厂放行清单）",
    ],
  },
  {
    id: "S5",
    name: "S5 工地施工、补料与验收归档",
    short: "工地与验收",
    status: "PLANNED",
    statusLabel: "待补齐（依赖现场与制度）",
    pain: "工地临时补料、现场辅材走部门通用领料，项目成本成黑账；竣工消防验收资料反复催后方扫描。",
    dataFlow:
      "钉钉移动端拍照验收 / 补料申请（强挂 Project_ID + 根因） → 审批后仓库按项目发料 → 自动归集原项目成本 + 一键打包竣工资料",
    hubRoles: {
      orchestrator: "把工地到货签收、安装调试、整改销项与补料全部挂回同一 Project_ID。",
      hub: "通过钉钉移动端轻入口实现 1 分钟拍照提报与补料审批。",
      gatekeeper: "无 Project_ID 禁止提交工地补料；补料必须勾选根因（设计/制造/现场）回流错题本。",
      brain: "一键打包《消防竣工验收资料包》，并汇总项目外协施工与补料黑账。",
    },
    solved: [
      { label: "全员需求池已支持手机/PC 拍照上传与现场痛点提报", route: "/requirements" },
    ],
    todo: [
      "钉钉工地补料强挂项目号审批流",
      "现场签证与消防验收整改销项闭环 (/project/acceptance-rectify)",
      "竣工资料包一键打包导出",
    ],
    dependsOn: [
      "现场项目部（提供标准验收检查表、签证单与补料根因分类）",
      "公司管理层（发布“无项目号不发工地补料”刚性纪律）",
    ],
  },
  {
    id: "S6",
    name: "S6 里程碑回款与实时动态毛利",
    short: "回款与毛利",
    status: "LIVE",
    statusLabel: "应收与经营分析已上线 · 持续精化",
    pain: "单项目赚没赚钱要等竣工 2 个月后财务关账才知道，过程无法止损；应收账款逾期缺少阶梯自动催收。",
    dataFlow:
      "用友应收/开票/结算价 + 中台工地补料与差旅外协 → 单项目实时动态损益表 + 逾期阶梯钉钉催收 + 质保维保台账",
    hubRoles: {
      orchestrator: "项目收口闭环，自动转入质保期定期巡检与售后维保。",
      hub: "拉通用友法定账务结算与中台全过程成本归集，杜绝口径打架。",
      gatekeeper: "单项目实时毛利跌破阈值自动红灯预警；用友与中台每日自动对账。",
      brain: "为管理层提供每日 5 分钟可看懂的三张行动看板（齐套、毛利、逾期）。",
    },
    solved: [
      { label: "应收催收与跟单草稿已拆分上线", route: "/sales/receivables" },
      { label: "综合经营分析与业财对账已投产", route: "/finance/analytics" },
      { label: "采购毛利看板已投产", route: "/purchase/gross-margin" },
    ],
    todo: [
      "单项目实时动态毛利纳入工地补料与差旅外协",
      "应收逾期按天数阶梯自动推钉钉催收卡",
    ],
    dependsOn: [
      "营销与财务部（确认实时毛利与财务决算偏差 <2% 的统一口径字典）",
    ],
  },
];

export const ROLE_GUIDES: readonly RoleGuideSpec[] = [
  {
    id: "sales",
    roleKeys: ["sales", "cs"],
    name: "销售 / 外贸 / 客服",
    dept: "营销中心",
    mission: "管好商机报价、合同立项、交付节点与里程碑回款，是项目唯一编号（Project_ID）的发起人。",
    upstream: "客户招标需求 + 财务回款/历史均价 + 历史中标方案库",
    coreWork: "立项挂接 Project_ID → 跟踪交付与验收节点 → 按账龄跟进开票与回款",
    downstream: "向工程技术中心下发立项技术要求；向财务同步开票与回款节点",
    tools: [
      { label: "销售订单与回款看板", route: "/sales/orders" },
      { label: "应收催收与跟单草稿", route: "/sales/receivables" },
      { label: "用友销售订单" },
    ],
    redlines: [
      "销售订单审核超 48 小时未挂 BOM 自动预警",
      "不得脱离 Project_ID 私下口头变更合同交付范围",
    ],
    sop: [
      "投标前在中台按工况检索历史同类项目方案与采购均价",
      "签约后在用友建销售订单，核对中台自动生成的唯一 Project_ID 与分项预算红线",
      "交付验收阶段一键导出《消防竣工验收资料包》供客户签收",
      "根据中台/钉钉推送的应收账龄催收草稿，按节点跟进开票与回款",
    ],
    onboarding:
      "新人首周只需熟悉「销售订单与回款看板」和「应收催收草稿」两个页面，投标询价先查历史均价库，再找技术核对偏离项。",
  },
  {
    id: "eng",
    roleKeys: ["eng_tech", "rd_center"],
    name: "工程技术 / 研发工程师",
    dept: "工程技术中心",
    mission: "负责非标消防成套深化设计、标准出图、BOM 准确性把关与 ECN 变更受控发布。",
    upstream: "销售立项技术协议 + 用友物料主档/实时库存 + 3C 规范库",
    coreWork: "优选库查存量选型 → 提长周期预采 → 标准图框出图自动抽 BOM → 改图必走 ECN",
    downstream: "向计划/采购输出 100% 编码合规的 BOM；向车间发布带水印的受控最新图纸",
    tools: [
      { label: "商机技术评审与立项单", route: "/engineering/intake" },
      { label: "技术方案与智能选型计算", route: "/engineering/selection-poc" },
      { label: "工程 BOM 审校与 ECN", route: "/engineering/bom-ecn" },
      { label: "工艺 SOP 与调试 ITP", route: "/engineering/sop-itp" },
      { label: "标准规范与图块宏库", route: "/engineering/standards" },
      { label: "中望 CAD / 群晖 NAS" },
      { label: "数字员工花名册", route: "/digital-employees" },
    ],
    redlines: [
      "缺码/停用料系统自动标红拦截，禁止导出用友 BOM",
      "严禁微信口头通知改图，中途改图必须发起 ECN 变更单",
    ],
    sop: [
      "深化设计优先在中台优选库查现存量选型，长周期大件提前提报预采单",
      "使用标准属性块图框画完图上传受控区，由后台 ezdxf 自动抽明细并做编码预检",
      "提交 BOM 前核验编码门禁，校验 100% 通过后一键导出用友导入表",
      "若发生中途改图，发起 ECN 变更单并填写根因，系统 5 分钟内穿透通知采购与车间",
    ],
    onboarding:
      "新人入职先下载《CAD 标准图框模板》与《SOP 母版》，遇到选型或国标疑问先查平台知识库，出图前跑一遍 BOM 校验门禁即可避开 90% 编码坑。",
  },
  {
    id: "pmc_purchase",
    roleKeys: ["purchase", "warehouse"],
    name: "采购与仓储管理",
    dept: "计划物控 / 采购部",
    mission: "统筹预采冲抵、分层齐套监控、专料锁库采购与毛利红线管控，及时响应 ECN 变更止损。",
    upstream: "工程受控 BOM / ECN + 用友实时库存与历史成交价",
    coreWork: "晨检缺 BOM 异常 → 核对预采冲抵 → 按 Project_ID 锁库采购 → 催交缺口尾料",
    downstream: "向车间保障按期齐套发料；向财务提供合规采购结算单",
    tools: [
      { label: "MRP 算需与齐套看板", route: "/purchase/mrp" },
      { label: "采购毛利与成本控制", route: "/purchase/gross-margin" },
      { label: "BOM 数据校验防呆", route: "/purchase/bom-gate" },
    ],
    redlines: [
      "超项目分项预算红线采购自动触发审批预警",
      "收到 ECN 变更预警 5 分钟内必须暂停受影响在途采购与车间在制工单",
    ],
    sop: [
      "每日晨检中台「缺 BOM / 编码错误」异常清单并督促设计闭环",
      "核对正式 BOM 与前期长周期预采冲抵差额，确认无重复计划后在用友跑 MRP",
      "下单前在「采购毛利与成本控制」核对历史成交价，按 Project_ID 建专料锁库采购单",
      "针对齐套率 ≥95% 项目的少数缺口尾料，按钉钉催货卡定向追回交期",
    ],
    onboarding:
      "新人不用再每天手工导 5 张 Excel 透视表算齐套，每天早上打开「MRP 算需与齐套看板」和「采购毛利看板」按红黄灯逐项销项，记住两条铁律：单单挂项目号、见 ECN 先停单。",
  },
  {
    id: "mfg_qa",
    roleKeys: ["mfg", "qa"],
    name: "成套车间 / 质检员",
    dept: "生产制造与质量管理部",
    mission: "严格按最新受控水印图纸组装、执行水压/双电源调试，守住 3C 证书与型检报告出厂 0 漏带底线。",
    upstream: "NAS 03_现行受控水印图纸 + 仓库齐套发料 + 3C 证书与型检报告库",
    coreWork: "在线看水印最新图 → 扫码领料装配调试 → 逐项核验 3C/型检/铭牌 → 签发运放行单",
    downstream: "向现场项目部交付 100% 合格设备与完整「一机一档」出厂资料包",
    tools: [
      { label: "3C 证书与出厂资料包", route: "/mfg/cert-dossier" },
      { label: "kkFileView 在线水印审图" },
      { label: "用友领料" },
    ],
    redlines: [
      "车间账号禁止下载 DWG 源文件，杜绝旧图留存",
      "3C 证书、型检报告或试压记录未勾全，系统强制禁止发运放行",
    ],
    sop: [
      "装配前仅通过 kkFileView 在线查看带动态水印的「已发布最新版」图纸",
      "按齐套看板扫码领料装配，完成水压测试与双电源联调并录入记录",
      "出厂前在中台逐项勾选 3C 证书、型检报告与铭牌序列号，核验 100% 通过后放行发运",
      "提前 60 天关注 3C/特种设备资质效期预警，及时安排续证",
    ],
    onboarding:
      "新人上岗只需记住：不存本地旧图、一律在线看水印版；发货前必须跑完「3C 与出厂资料包」核验清单拿到放行单。",
  },
  {
    id: "site",
    roleKeys: ["project"],
    name: "工地现场项目经理",
    dept: "现场项目部",
    mission: "负责工地到货清点签收、安装调试留痕、规范挂项目号补料以及消防验收整改闭环。",
    upstream: "工厂发运清单与出厂资料包 + 3D 装配 SOP + 设计交底",
    coreWork: "钉钉清点签收 → 拍照上传进度与调试记录 → 补料强挂项目号与根因 → 验收整改销项",
    downstream: "向财务/管理层回传真实项目补料成本；向销售提供验收合格单触发回款",
    tools: [
      { label: "现场签证与验收闭环", route: "/project/acceptance-rectify" },
      { label: "全员需求与拍照反馈", route: "/requirements" },
      { label: "钉钉移动端" },
    ],
    redlines: [
      "无 Project_ID 禁止提交工地补料申请",
      "补料必须勾选根因（设计/制造/现场），否则审批不通过",
    ],
    sop: [
      "设备到场后在钉钉核对发货清单与出厂合格证，完成签收",
      "按施工节点拍照上传安装进度、隐蔽工程与现场调试记录",
      "现场缺件走钉钉补料流，强制选定原 Project_ID 与补料根因，审批后仓库按项目号发货",
      "消防验收整改项拍照派单并跟踪复验销项，验收合格后转入质保巡检",
    ],
    onboarding:
      "新人下工地只需装好钉钉，手机端 1 分钟即可完成拍照归档与补料申请，遇到现场卡点直接用右侧「需求与反馈」拍照上报。",
  },
  {
    id: "fin_exec",
    roleKeys: ["finance", "exec", "it_admin", "hr_admin"],
    name: "财务 / 公司管理层 / 综合职能",
    dept: "财务部 & 经营班子 & 数字化部",
    mission: "财务确保法定账务与中台项目毛利口径一致；管理层通过三张行动看板每日 5 分钟拍板纠偏；IT 保障底座稳定。",
    upstream: "用友法定账务 + 中台实时汇总的采购/补料/差旅/回款全量数据",
    coreWork: "财务核对业财口径差异 → 管理层每日 5 分钟检视齐套/毛利/逾期三张行动看板直接点名",
    downstream: "发布刚性业务红线（无受控图不生产、无 ECN 不改图、无项目号不补料），推动跨部门协同",
    tools: [
      { label: "综合经营分析与业财对账", route: "/finance/analytics" },
      { label: "用友数据同步中心", route: "/platform/ys-sync" },
      { label: "权限赋权矩阵", route: "/platform/rbac" },
    ],
    redlines: [
      "单项目实时毛利跌破阈值自动红灯预警",
      "用友与 PG16 镜像每日自动对账，差异超 0 立即告警 IT",
    ],
    sop: [
      "财务：月底依托用友法定账务结账，并与中台汇总的采购结算、工地补料、差旅单据核对单项目动态毛利",
      "管理层：每日 5 分钟检视三张行动看板（缺料齐套预警、单项目毛利预警、逾期回款催收）",
      "管理层：对跨部门依赖卡点（如标准图框冻结、补料纪律）拍板授权，保障流程顺畅推进",
    ],
    onboarding:
      "管理层无需学习复杂菜单，登录后在「协同中枢全景蓝图」与三张行动看板即可看透全公司项目健康度并直接点名督办。",
  },
];

export const TEAM_DEPENDENCIES: readonly TeamDependencySpec[] = [
  {
    id: "dep_mgmt_pid",
    team: "公司管理层与决策组",
    input: "确立唯一 Project_ID 主线规范，圈定 2 个实弹验证试点项目（1 已完工高变更 + 1 在制）",
    unlocks: "全链路 S1–S6 数据关联基准与跨部门验收标尺",
    ifMissing: "各部门继续按各自单号/项目简称运转，中台无法自动汇总单项目真实成本与进度",
    defaultReady: true,
    relatedRoutes: ["/blueprint"],
  },
  {
    id: "dep_mgmt_rules",
    team: "公司管理层与决策组",
    input: "在试点验证好用后，正式发文授权三条刚性纪律（无受控图不生产、无 ECN 不改图、无项目号不补料）",
    unlocks: "规则校验守门员从“软提示”升级为“硬拦截”，彻底消灭返工与成本黑账",
    ifMissing: "一线遇急单绕过系统继续微信口头改图与通用领料，系统沦为空壳",
    defaultReady: false,
    relatedRoutes: ["/project/acceptance-rectify", "/assets/ecn-change"],
  },
  {
    id: "dep_eng_cad",
    team: "工程技术中心",
    input: "统一主力产品线中望 CAD 标准属性块图框，并明确常用优选件清单与长周期大件范围",
    unlocks: "CAD 自动抽 BOM（出图转 ERP 从数小时压至 15 分钟）+ S2 优选库与预采防呆",
    ifMissing: "ezdxf 无法稳定提取明细表字段，设计师仍需手工抄录 Excel",
    defaultReady: false,
    relatedRoutes: ["/assets/ecn-change", "/purchase/bom-gate"],
  },
  {
    id: "dep_eng_ecn",
    team: "工程技术中心",
    input: "配合 NAS 四级受控目录归档（01草稿→03现行受控），并提供 ECN 变更必填根因分类与 SOP Word 母版内容",
    unlocks: "ECN 改图 5 分钟穿透在途采购/车间工单 + WeKnora 工程知识库与新人 AI 问答",
    ifMissing: "改图无法自动比对新旧 BOM Diff，采购与车间仍面临错买、错装呆滞料风险",
    defaultReady: false,
    relatedRoutes: ["/assets/ecn-change", "/assets/kb"],
  },
  {
    id: "dep_pmc_split",
    team: "计划与采购部",
    input: "确认单项目“主泵/控制柜/管阀/辅材”四大类分层齐套口径、预采冲抵核验规则及尾料催货阈值",
    unlocks: "S2 长周期预采冲抵 + S4 单项目分层齐套预警看板 + 齐套 ≥95% 尾料自动催货",
    ifMissing: "齐套看板只能平铺数百行物料，计划员无法一眼锁定临门一脚的关键缺料",
    defaultReady: false,
    relatedRoutes: ["/purchase/mrp", "/purchase/po-draft"],
  },
  {
    id: "dep_pmc_price",
    team: "计划与采购部",
    input: "核对用友历史采购价与毛利异常波动阈值，确认供应商交期催办钉钉卡片文案",
    unlocks: "采购异常涨价自动拦截预警 + 供应商交期自动催办",
    ifMissing: "采购比价仍依赖个人经验，成本超支只能事后在财务报表发现",
    defaultReady: true,
    relatedRoutes: ["/purchase/gross-margin"],
  },
  {
    id: "dep_mfg_3c",
    team: "成套车间与质量管理部",
    input: "提供现行 3C 证书、型式检验报告、特种设备资质效期台账，以及出厂「一机一档」必检清单",
    unlocks: "3C 证书临期 60 天预警 + 出厂发运 0 漏带硬核验放行单",
    ifMissing: "无法在发运前自动拦截缺证设备，仍有工地退货或消防验收卡死风险",
    defaultReady: false,
    relatedRoutes: ["/mfg/cert-dossier", "/mfg/qaqc"],
  },
  {
    id: "dep_mfg_view",
    team: "成套车间与质量管理部",
    input: "配合车间终端切换为 kkFileView 在线查看动态水印最新版图纸，逐步停用本地散落 DWG 源文件",
    unlocks: "彻底杜绝按旧图焊错底座/返工与核心图纸外泄",
    ifMissing: "即便设计发布了新版图纸，车间仍可能误用电脑里缓存的旧图施工",
    defaultReady: false,
    relatedRoutes: ["/mfg/check", "/assets/nas"],
  },
  {
    id: "dep_site_std",
    team: "现场项目部",
    input: "提供消防验收标准检查表、现场签证增补单模板与工地补料根因分类（设计/制造/现场）",
    unlocks: "钉钉 1 分钟工地补料强挂项目号 + 验收整改拍照销项闭环 + 竣工资料一键打包",
    ifMissing: "工地补料继续走部门通用领料，单项目真实毛利永远存在成本漏洞",
    defaultReady: false,
    relatedRoutes: ["/project/acceptance-rectify", "/project/analysis"],
  },
  {
    id: "dep_fin_dict",
    team: "营销与财务部",
    input: "确认《核心指标唯一口径字典》（动态毛利构成、外协/差旅分摊口径）及应收逾期阶梯催收天数与话术",
    unlocks: "单项目实时动态毛利（与财务决算偏差 <2%）+ 应收逾期阶梯自动推钉钉催收卡",
    ifMissing: "营销、采购与财务三方毛利口径打架，管理层看板无法直接用于经营拍板",
    defaultReady: true,
    relatedRoutes: ["/sales/bidding-quote", "/finance/dict", "/finance/cashflow"],
  },
];

export const CAPABILITY_INVENTORY: readonly CapabilityRowSpec[] = [
  { name: "用友 YonSuite 只读镜像与四级同步中心", pillar: "hub", stage: "S1–S6", goal: "68万+ ERP 核心表实时镜像、A/B/C/D 通道与安全暂停", source: "用友 OpenAPI", status: "LIVE", team: "数字化部（已就绪）", route: "/platform/ys-sync" },
  { name: "钉钉 SSO 免登与 13 部门权限矩阵", pillar: "hub", stage: "全局", goal: "135 人 × 8 角色视角赋权与敏感毛利字段隔离", source: "钉钉通讯录 + RBAC", status: "LIVE", team: "数字化部（已就绪）", route: "/platform/rbac" },
  { name: "全员需求痛点池（贴图/分享）与帮助中心", pillar: "orchestrator", stage: "全局", goal: "右侧常驻反馈、Ctrl+V 贴图、钉钉分享与界面使用手册", source: "ironman-platform", status: "LIVE", team: "全体部门（已就绪）", route: "/requirements" },
  { name: "MRP / BOM 数据校验防呆门禁", pillar: "gatekeeper", stage: "S3", goal: "拦截编码缺失、停用料与 BOM 层次错误", source: "用友物料主档 + BOM", status: "LIVE", team: "工程技术中心（已就绪）", route: "/purchase/bom-gate" },
  { name: "MRP 算需与齐套看板", pillar: "brain", stage: "S4", goal: "按项目透视缺料明细与在途采购，告别手工透视表", source: "用友 MRP / 库存 / 采购", status: "LIVE", team: "计划与采购部（已就绪）", route: "/purchase/mrp" },
  { name: "采购毛利与成本控制看板", pillar: "brain", stage: "S4/S6", goal: "对比预算与实际采购价差，高亮异常涨价物料", source: "用友采购订单 + 历史均价", status: "LIVE", team: "计划与采购部（已就绪）", route: "/purchase/gross-margin" },
  { name: "销售订单回款与应收催收草稿", pillar: "orchestrator", stage: "S1/S6", goal: "按账龄透视逾期风险并生成业务员催收跟单草稿", source: "用友销售订单 + 应收账龄", status: "PARTIAL", team: "营销与财务部", route: "/sales/receivables" },
  { name: "综合经营分析与业财对账", pillar: "brain", stage: "S6", goal: "统一收入、成本、毛利与回款口径，每日 0 差异对账", source: "用友财务 + 中台镜像", status: "LIVE", team: "营销与财务部（已就绪）", route: "/finance/analytics" },
  { name: "数字员工花名册与岗位能力矩阵", pillar: "hub", stage: "全局", goal: "6 大部门数字员工归属、语料清单与 L1–L4 Backlog", source: "部门镜像 + WeKnora", status: "LIVE", team: "各部门负责人（已就绪）", route: "/digital-employees" },
  { name: "标书技术偏离与成套快速报价", pillar: "orchestrator", stage: "S1", goal: "招标技术参数偏离初筛与历史成套方案快速测算", source: "历史标书库 + 采购均价", status: "PLANNED", team: "营销与财务部 / 工程技术中心", route: "/sales/bidding-quote" },
  { name: "长周期预采审批与正式 BOM 冲抵", pillar: "gatekeeper", stage: "S2", goal: "大件提前锁库不延期、与正式 BOM 自动冲抵防重采", source: "用友库存 + 预采单 + BOM", status: "PLANNED", team: "工程技术中心 / 计划与采购部", route: "/purchase/mrp" },
  { name: "中望 CAD 自动抽 BOM 与动态水印审图", pillar: "hub", stage: "S3", goal: "ezdxf 自动抽明细 15 分钟导 ERP；kkFileView 水印防泄密", source: "中望 CAD + NAS + kkFileView", status: "PLANNED", team: "工程技术中心 / 成套车间", route: "/assets/ecn-change" },
  { name: "ECN 工程变更 5 分钟穿透雷达", pillar: "gatekeeper", stage: "S3", goal: "改图 5 分钟内定位受影响在途采购与在制工单并推钉钉", source: "BOM Diff + 用友在途/工单", status: "PLANNED", team: "工程技术中心 / 计划与采购部", route: "/assets/ecn-change" },
  { name: "3C 认证/型检报告与出厂 0 漏带放行", pillar: "gatekeeper", stage: "S4", goal: "证书临期 60 天预警、出厂随行资料核验通过方可发运", source: "3C 资质库 + 发货清单", status: "PLANNED", team: "成套车间与质量管理部", route: "/mfg/cert-dossier" },
  { name: "钉钉工地补料强挂项目号与验收闭环", pillar: "gatekeeper", stage: "S5", goal: "无 Project_ID 禁补料、现场签证整改销项、竣工包一键导出", source: "钉钉移动端 + 仓库出库", status: "PLANNED", team: "现场项目部 / 公司管理层", route: "/project/acceptance-rectify" },
  { name: "单项目实时动态毛利与逾期阶梯催收", pillar: "brain", stage: "S6", goal: "纳入工地补料与外协差旅，过程实时红灯止损", source: "用友账务 + 工地补料/差旅", status: "PARTIAL", team: "营销与财务部 / 现场项目部", route: "/finance/analytics" },
];

export function findRoleGuide(role: RolePerspectiveKey): RoleGuideSpec {
  return (
    ROLE_GUIDES.find((r) => r.roleKeys.includes(role)) ?? ROLE_GUIDES[0]
  );
}

export function findDependenciesForRoute(route: string): readonly TeamDependencySpec[] {
  const matched = TEAM_DEPENDENCIES.filter((d) =>
    d.relatedRoutes.includes(route),
  );
  return matched.length > 0 ? matched : TEAM_DEPENDENCIES.slice(0, 2);
}
