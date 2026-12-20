#!/usr/bin/env python3
"""Ironman Platform V3.0 协同中枢蓝图落地升级脚本：
1. 新增 web/src/config/hubBlueprintData.ts：集中定义四大中枢定位、6大外部对接/跳转平台、
   S1–S6 全生命周期环节数据流、7大核心岗位上下游与新人 SOP、跨团队前置依赖与解锁条件、全量能力总账；
2. 全面升级 /blueprint (web/src/pages/portal/BlueprintPage.tsx) 为 V3.0 交互式双视角蓝图：
   - 领导全局总览（四大中枢 + 可点击全景数据流 SVG + 6大外部平台对接与跳转）
   - S1–S6 环节与数据流穿透（痛点 / 数据流 / 四大中枢分工 / 已解决 vs 待补齐 / 依赖团队）
   - 部门岗位与新人上手导航（7大岗位上下游图 + 新人首周指引 + 防呆红线 + 可勾选演练 SOP）
   - 团队支持与解锁矩阵（取代 16 周排期，开会实时模拟前置条件到位后解锁的能力进度）
   - 能力总账盘点（按中枢/状态/关键词检索，支持一键跳转已投产页面与打印导出）
3. 增强角色工作台首页 (web/src/pages/HomePage.tsx)：增加当前角色的上下游协作速览与新人提示，直达中枢蓝图与帮助手册；
4. 增强待建设模块页 (web/src/pages/portal/PlannedModulePage.tsx)：直接展示该模块继续推进需要哪个团队提供什么前置输入，并联动需求池与解锁矩阵。

用法（在 ~/ironman-platform 仓库根目录执行）：
    python3 apply_v3_hub_blueprint_upgrade.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path.cwd()
WEB_DIR = ROOT / "web"


def write_file(rel_path: str, content: str) -> None:
    target = ROOT / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    print(f"  [WRITE] {rel_path}")


# ---------------------------------------------------------------------------
# 1. Shared V3.0 Hub Blueprint Data Module
# ---------------------------------------------------------------------------

HUB_BLUEPRINT_DATA_TS = '''import type { RolePerspectiveKey } from "./menuManifest";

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
      "用友物料主档/实时库存 → 中台优选件检索与预采申请 → 钉钉审批 → 回推用友专料锁库采购单",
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
    roleKeys: ["sales"],
    name: "销售 / 项目经理",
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
    roleKeys: ["rd_eng"],
    name: "技术 / 设计工程师",
    dept: "工程技术中心",
    mission: "负责非标消防成套深化设计、标准出图、BOM 准确性把关与 ECN 变更受控发布。",
    upstream: "销售立项技术协议 + 用友物料主档/实时库存 + 3C 规范库",
    coreWork: "优选库查存量选型 → 提长周期预采 → 标准图框出图自动抽 BOM → 改图必走 ECN",
    downstream: "向计划/采购输出 100% 编码合规的 BOM；向车间发布带水印的受控最新图纸",
    tools: [
      { label: "MRP / BOM 防呆门禁", route: "/purchase/bom-gate" },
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
    roleKeys: ["purchase"],
    name: "计划员 (PMC) & 采购员",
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
    roleKeys: ["mfg_qa"],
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
    roleKeys: ["finance", "exec", "it_admin"],
    name: "财务 / 公司管理层 / IT",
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
'''


# ---------------------------------------------------------------------------
# 2. Upgraded /blueprint Page (V3.0 Interactive Dual-Perspective Hub Blueprint)
# ---------------------------------------------------------------------------

BLUEPRINT_PAGE_TSX = '''import {
  AlertTriangle,
  ArrowRight,
  Compass,
  GitBranch,
  GraduationCap,
  Layers,
  Network,
  Printer,
  Search,
  ShieldAlert,
  Sparkles,
  Table2,
  Unlock,
  Users,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  CAPABILITY_INVENTORY,
  type CapStatus,
  EXTERNAL_PLATFORMS,
  HUB_PILLARS,
  type HubPillarId,
  LIFECYCLE_STAGES,
  ROLE_GUIDES,
  TEAM_DEPENDENCIES,
} from "../../config/hubBlueprintData";

type BlueprintTab = "overview" | "lifecycle" | "roles" | "dependencies" | "inventory";

function StatusPill({ status, label }: { status: CapStatus; label?: string }) {
  if (status === "LIVE") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
        <span className="size-1.5 rounded-full bg-emerald-500" />
        {label || "已投产 / 已解决"}
      </span>
    );
  }
  if (status === "PARTIAL") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <span className="size-1.5 rounded-full bg-amber-500" />
        {label || "已拆分 / 推进中"}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
      <span className="size-1.5 rounded-full bg-slate-400" />
      {label || "待补齐"}
    </span>
  );
}

const PILLAR_LABELS: Record<HubPillarId, string> = {
  orchestrator: "项目主线编排器",
  hub: "跨系统流转枢纽",
  gatekeeper: "规则校验守门员",
  brain: "经营数据汇总大脑",
};

export default function BlueprintPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get("tab") as BlueprintTab) || "overview";

  const [activeTab, setActiveTab] = useState<BlueprintTab>(
    ["overview", "lifecycle", "roles", "dependencies", "inventory"].includes(initialTab)
      ? initialTab
      : "overview",
  );
  const [selectedPillar, setSelectedPillar] = useState<HubPillarId | "ALL">("ALL");
  const [selectedNode, setSelectedNode] = useState<string>("S1");
  const [selectedStageId, setSelectedStageId] = useState<string>("S1");
  const [selectedRoleId, setSelectedRoleId] = useState<string>("sales");
  const [invSearch, setInvSearch] = useState("");
  const [invStatus, setInvStatus] = useState<CapStatus | "ALL">("ALL");

  const [depReady, setDepReady] = useState<Record<string, boolean>>(() => {
    const base = Object.fromEntries(TEAM_DEPENDENCIES.map((d) => [d.id, d.defaultReady]));
    try {
      const saved = localStorage.getItem("ironman_v3_deps");
      if (saved) return { ...base, ...(JSON.parse(saved) as Record<string, boolean>) };
    } catch {
      // ignore
    }
    return base;
  });

  const [checkedSops, setCheckedSops] = useState<Record<string, boolean>>(() => {
    try {
      const saved = localStorage.getItem("ironman_v3_sops");
      if (saved) return JSON.parse(saved) as Record<string, boolean>;
    } catch {
      // ignore
    }
    return {};
  });

  useEffect(() => {
    const tabParam = searchParams.get("tab") as BlueprintTab | null;
    if (
      tabParam &&
      ["overview", "lifecycle", "roles", "dependencies", "inventory"].includes(tabParam)
    ) {
      setActiveTab(tabParam);
    }
  }, [searchParams]);

  const changeTab = (tab: BlueprintTab) => {
    setActiveTab(tab);
    setSearchParams(tab === "overview" ? {} : { tab }, { replace: true });
  };

  const toggleDep = (id: string) => {
    setDepReady((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try {
        localStorage.setItem("ironman_v3_deps", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const toggleSop = (key: string) => {
    setCheckedSops((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      try {
        localStorage.setItem("ironman_v3_sops", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const liveCount = useMemo(
    () => CAPABILITY_INVENTORY.filter((c) => c.status === "LIVE").length,
    [],
  );
  const readyDepCount = useMemo(
    () => TEAM_DEPENDENCIES.filter((d) => depReady[d.id]).length,
    [depReady],
  );
  const unlockPct = Math.round((readyDepCount / TEAM_DEPENDENCIES.length) * 100);

  const selectedStage =
    LIFECYCLE_STAGES.find((s) => s.id === selectedStageId) ?? LIFECYCLE_STAGES[0];
  const selectedRole =
    ROLE_GUIDES.find((r) => r.id === selectedRoleId) ?? ROLE_GUIDES[0];

  const groupedDeps = useMemo(() => {
    const map = new Map<string, typeof TEAM_DEPENDENCIES[number][]>();
    for (const d of TEAM_DEPENDENCIES) {
      const list = map.get(d.team) ?? [];
      list.push(d);
      map.set(d.team, list);
    }
    return Array.from(map.entries());
  }, []);

  const filteredInventory = useMemo(() => {
    const kw = invSearch.trim().toLowerCase();
    return CAPABILITY_INVENTORY.filter((c) => {
      if (selectedPillar !== "ALL" && c.pillar !== selectedPillar) return false;
      if (invStatus !== "ALL" && c.status !== invStatus) return false;
      if (kw) {
        const hay = `${c.name} ${c.goal} ${c.source} ${c.team} ${c.stage}`.toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
  }, [invSearch, selectedPillar, invStatus]);

  const nodeStage = LIFECYCLE_STAGES.find((s) => s.id === selectedNode);
  const nodePlatform = EXTERNAL_PLATFORMS.find((p) => p.id === selectedNode);

  return (
    <div className="flex flex-col gap-4">
      {/* 顶部标题与五大视角切换 */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-3.5 shadow-2xs dark:border-border dark:bg-card">
        <div className="flex items-center gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-slate-900 text-white">
            <Layers className="size-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-base font-bold text-slate-900 dark:text-foreground">
                消防成套项目制统一协同中枢蓝图
              </h1>
              <span className="rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                V3.0 中枢重构版
              </span>
            </div>
            <p className="text-xs text-slate-500">
              领导看全局与对接平台 · 员工看部门定位与上下游 · 团队看前置输入与能力解锁
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "overview" as const, label: "领导全局总览", icon: Compass },
            { id: "lifecycle" as const, label: "S1–S6 环节与数据流", icon: GitBranch },
            { id: "roles" as const, label: "部门岗位与新人上手", icon: Users },
            { id: "dependencies" as const, label: "团队支持与解锁矩阵", icon: Unlock },
            { id: "inventory" as const, label: "能力总账盘点", icon: Table2 },
          ].map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => changeTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "border-blue-600 bg-blue-600 text-white"
                    : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-border dark:bg-background dark:text-foreground"
                }`}
              >
                <Icon className="size-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* ==================== TAB 1: 领导全局总览 ==================== */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-gradient-to-br from-slate-900 via-slate-800 to-blue-950 p-5 text-white">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="max-w-3xl">
                <div className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-[11px] font-medium text-blue-200">
                  <Sparkles className="size-3.5" />
                  <span>严守四层边界 · 零增量软件采购 · 团队依赖驱动解锁</span>
                </div>
                <h2 className="mt-2 text-lg font-bold">
                  统一平台不做重型替代，只做全公司的“四大中枢”
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
                  用友管账、CAD/NAS 管图档、钉钉管触达、中台管主线/校验/汇总/AI。不强迫一线改用 Markdown 或双份录单；取消脱离协作实际的机械排期，明确每个团队给出什么前置输入，就能立即解锁哪项能力。
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-2">
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">可跳转/对接平台</div>
                  <div className="mt-0.5 text-lg font-bold">6 大系统</div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">已跑通核心底座</div>
                  <div className="mt-0.5 text-lg font-bold text-emerald-300">
                    {liveCount} 项已投产
                  </div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">覆盖全周期环节</div>
                  <div className="mt-0.5 text-lg font-bold text-blue-200">S1–S6 闭环</div>
                </div>
                <div className="rounded-xl bg-white/10 px-3.5 py-2.5">
                  <div className="text-[11px] text-slate-300">当前团队解锁度</div>
                  <div className="mt-0.5 text-lg font-bold text-amber-300">{unlockPct}%</div>
                </div>
              </div>
            </div>
          </div>

          {/* 四大中枢定位 */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
            {HUB_PILLARS.map((p) => {
              const isSel = selectedPillar === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => {
                    setSelectedPillar(isSel ? "ALL" : p.id);
                    if (p.id === "gatekeeper") setSelectedNode("hub_gate");
                    else if (p.id === "brain") setSelectedNode("hub_brain");
                    else if (p.id === "hub") setSelectedNode("ext_ys");
                    else setSelectedNode("S1");
                  }}
                  className={`flex flex-col rounded-2xl border p-4 text-left transition ${
                    isSel
                      ? "border-blue-600 bg-blue-50/40 ring-2 ring-blue-500/20"
                      : "border-slate-200 bg-white hover:border-blue-300 dark:border-border dark:bg-card"
                  }`}
                >
                  <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500">
                    <span>{p.en}</span>
                    <span>
                      已就绪 {p.liveCount} · 待补 {p.plannedCount}
                    </span>
                  </div>
                  <div className="mt-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                    {p.title}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
                    {p.goal}
                  </p>
                  <div className="mt-auto pt-3 text-[11px] text-slate-500">
                    <span className="font-semibold text-slate-700 dark:text-foreground">
                      汇总来源：
                    </span>
                    {p.sources}
                  </div>
                </button>
              );
            })}
          </div>

          {/* 可点击全景数据流 SVG + 右侧穿透面板 */}
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-slate-900 dark:text-foreground">
                  端到端全景数据流与中枢流转可视化
                </h3>
                <p className="text-xs text-slate-500">
                  点击图中任意 S1–S6 阶段或外部对接平台，右侧实时穿透数据来源、防呆规则与现状进度
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3 text-[11px]">
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-emerald-500" />
                  已投产/已打通
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-amber-500" />
                  部分就绪/待补齐
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2.5 rounded-full bg-rose-500" />
                  硬性防呆拦截线
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="overflow-x-auto rounded-xl border border-slate-100 bg-slate-50/70 p-2 lg:col-span-8">
                <svg
                  viewBox="0 0 860 465"
                  className="h-auto w-full min-w-[640px] select-none"
                  aria-label="端到端全景数据流架构图"
                >
                  <defs>
                    <marker id="bpArrowBlue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#3b82f6" />
                    </marker>
                    <marker id="bpArrowGreen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                      <path d="M 0 1 L 10 5 L 0 9 z" fill="#10b981" />
                    </marker>
                  </defs>

                  <rect x="16" y="10" width="828" height="72" rx="12" fill="#eff6ff" stroke="#bfdbfe" />
                  <text x="30" y="30" fontSize="11" fontWeight="700" fill="#1e40af">
                    统一身份与交互触达层（领导看三张行动看板 · 一线看岗位导航 · 钉钉精准推卡片）
                  </text>

                  {[
                    { id: "ext_dingtalk", x: 30, w: 245, dot: "#10b981", text: "钉钉工作台 (SSO免登 / 异常卡片 / 补料)" },
                    { id: "hub_brain", x: 295, w: 265, dot: "#10b981", text: "领导经营大脑 (齐套 / 实时毛利 / 应收催收)" },
                    { id: "ext_ai", x: 580, w: 250, dot: "#f59e0b", text: "WeKnora 知识库 + 部门数字员工花名册" },
                  ].map((n) => (
                    <g
                      key={n.id}
                      onClick={() => setSelectedNode(n.id)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={n.x}
                        y={40}
                        width={n.w}
                        height={32}
                        rx={7}
                        fill="#ffffff"
                        stroke={selectedNode === n.id ? "#1d4ed8" : "#3b82f6"}
                        strokeWidth={selectedNode === n.id ? 2.5 : 1.2}
                      />
                      <circle cx={n.x + 14} cy={56} r={4} fill={n.dot} />
                      <text x={n.x + 24} y={60} fontSize="11" fontWeight="600" fill="#0f172a">
                        {n.text}
                      </text>
                    </g>
                  ))}

                  <line x1="150" y1="82" x2="150" y2="120" stroke="#3b82f6" strokeWidth="1.6" markerEnd="url(#bpArrowBlue)" markerStart="url(#bpArrowBlue)" />
                  <line x1="430" y1="82" x2="430" y2="120" stroke="#10b981" strokeWidth="1.6" markerStart="url(#bpArrowGreen)" />
                  <line x1="705" y1="82" x2="705" y2="120" stroke="#3b82f6" strokeWidth="1.6" markerEnd="url(#bpArrowBlue)" markerStart="url(#bpArrowBlue)" />

                  <rect x="16" y="120" width="828" height="196" rx="14" fill="#0f172a" />
                  <text x="32" y="144" fontSize="12" fontWeight="700" fill="#ffffff">
                    统一协同与汇总中枢：ironman-platform (React + FastAPI + PostgreSQL 16)
                  </text>
                  <text x="515" y="144" fontSize="11" fill="#93c5fd">
                    全局唯一主键：Project_ID 串联 S1–S6 全生命周期
                  </text>

                  {LIFECYCLE_STAGES.map((st, idx) => {
                    const x = 30 + idx * 136;
                    const active = selectedNode === st.id;
                    const dot =
                      st.status === "LIVE"
                        ? "#10b981"
                        : st.status === "PARTIAL"
                          ? "#f59e0b"
                          : "#94a3b8";
                    return (
                      <g key={st.id}>
                        <g
                          onClick={() => setSelectedNode(st.id)}
                          className="cursor-pointer"
                        >
                          <rect
                            x={x}
                            y={160}
                            width={122}
                            height={72}
                            rx={9}
                            fill="#1e293b"
                            stroke={active ? "#38bdf8" : "#60a5fa"}
                            strokeWidth={active ? 2.6 : 1.2}
                          />
                          <circle cx={x + 108} cy={173} r={4.5} fill={dot} />
                          <text x={x + 10} y={178} fontSize="11" fontWeight="700" fill="#93c5fd">
                            {st.id} {st.short}
                          </text>
                          <text x={x + 10} y={197} fontSize="9.8" fill="#e2e8f0">
                            {st.solved[0]?.label.slice(0, 10) || "待补齐能力"}
                          </text>
                          <text x={x + 10} y={214} fontSize="9.5" fill="#cbd5e1">
                            {st.todo[0]?.slice(0, 11) || ""}
                          </text>
                        </g>
                        {idx < 5 && (
                          <line
                            x1={x + 122}
                            y1={196}
                            x2={x + 135}
                            y2={196}
                            stroke="#60a5fa"
                            strokeWidth="1.6"
                            markerEnd="url(#bpArrowBlue)"
                          />
                        )}
                      </g>
                    );
                  })}

                  <g
                    onClick={() => setSelectedNode("hub_gate")}
                    className="cursor-pointer"
                  >
                    <rect
                      x="30"
                      y="248"
                      width="800"
                      height="52"
                      rx="9"
                      fill="#4c0519"
                      stroke="#f43f5e"
                      strokeWidth={selectedNode === "hub_gate" ? 2.5 : 1.4}
                      strokeDasharray="5 3"
                    />
                    <text x="44" y="269" fontSize="11" fontWeight="700" fill="#fecdd3">
                      规则校验守门员（四条硬拦截防呆红线）：
                    </text>
                    <text x="44" y="288" fontSize="10.5" fill="#ffe4e6">
                      ① 缺码/停用料禁止导出 BOM   ② ECN 改图 5 分钟穿透在途采购与车间工单   ③ 3C/型检缺项禁发运   ④ 无 Project_ID 禁工地补料
                    </text>
                  </g>

                  <line x1="150" y1="316" x2="150" y2="354" stroke="#10b981" strokeWidth="1.6" markerStart="url(#bpArrowGreen)" />
                  <line x1="430" y1="316" x2="430" y2="354" stroke="#3b82f6" strokeWidth="1.6" markerStart="url(#bpArrowBlue)" markerEnd="url(#bpArrowBlue)" />
                  <line x1="705" y1="316" x2="705" y2="354" stroke="#3b82f6" strokeWidth="1.6" markerStart="url(#bpArrowBlue)" markerEnd="url(#bpArrowBlue)" />

                  <rect x="16" y="354" width="828" height="100" rx="12" fill="#f1f5f9" stroke="#cbd5e1" />
                  <text x="30" y="374" fontSize="11" fontWeight="700" fill="#334155">
                    底层专业系统底座（各司其职 · 零侵入 · 可一键跳转对接）
                  </text>

                  {[
                    { id: "ext_ys", x: 30, w: 252, dot: "#10b981", title: "用友 YonSuite (账务与供应链)", sub: "只读 OpenAPI 镜像 (68万+行)", red: "红线：零内核二开 · 严禁直写" },
                    { id: "ext_cad_nas", x: 302, w: 256, dot: "#f59e0b", title: "中望 CAD + 群晖 NAS 文控", sub: "ezdxf 抽明细 + 受控发布区", red: "红线：保留原生 Office，不推 MD" },
                    { id: "ext_preview", x: 578, w: 252, dot: "#3b82f6", title: "kkFileView + ONLYOFFICE 容器", sub: "动态水印审图 · Word/Excel 协同", red: "红线：车间禁下 DWG 源文件" },
                  ].map((b) => (
                    <g
                      key={b.id}
                      onClick={() => setSelectedNode(b.id)}
                      className="cursor-pointer"
                    >
                      <rect
                        x={b.x}
                        y={386}
                        width={b.w}
                        height={58}
                        rx={8}
                        fill="#ffffff"
                        stroke={selectedNode === b.id ? "#1d4ed8" : "#94a3b8"}
                        strokeWidth={selectedNode === b.id ? 2.4 : 1.2}
                      />
                      <circle cx={b.x + 14} cy={402} r={4} fill={b.dot} />
                      <text x={b.x + 24} y={406} fontSize="11" fontWeight="700" fill="#0f172a">
                        {b.title}
                      </text>
                      <text x={b.x + 10} y={423} fontSize="10" fill="#475569">
                        {b.sub}
                      </text>
                      <text x={b.x + 10} y={437} fontSize="9.5" fill="#1d4ed8">
                        {b.red}
                      </text>
                    </g>
                  ))}
                </svg>
              </div>

              {/* 右侧节点穿透面板 */}
              <div className="flex flex-col rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-xs lg:col-span-4 dark:border-border dark:bg-muted/20">
                {nodeStage ? (
                  <>
                    <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
                      <span className="text-sm font-bold text-slate-900 dark:text-foreground">
                        {nodeStage.name}
                      </span>
                      <StatusPill status={nodeStage.status} label={nodeStage.statusLabel} />
                    </div>
                    <div className="mt-3 space-y-3">
                      <div>
                        <div className="font-semibold text-rose-700">当前要解决的核心痛点</div>
                        <p className="mt-1 leading-relaxed text-slate-600">{nodeStage.pain}</p>
                      </div>
                      <div>
                        <div className="font-semibold text-blue-700">端到端数据流向</div>
                        <p className="mt-1 rounded-lg bg-blue-50/70 p-2 leading-relaxed text-slate-700">
                          {nodeStage.dataFlow}
                        </p>
                      </div>
                      <div>
                        <div className="font-semibold text-emerald-700">已解决好的能力（点击直达）</div>
                        <ul className="mt-1 space-y-1">
                          {nodeStage.solved.map((x) => (
                            <li key={x.label} className="flex items-center gap-1.5">
                              <span className="size-1.5 shrink-0 rounded-full bg-emerald-500" />
                              {x.route ? (
                                <Link to={x.route} className="font-medium text-blue-700 hover:underline">
                                  {x.label} →
                                </Link>
                              ) : (
                                <span className="text-slate-600">{x.label}</span>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <div className="font-semibold text-amber-700">待补齐能力</div>
                        <ul className="mt-1 space-y-1 text-slate-600">
                          {nodeStage.todo.map((x) => (
                            <li key={x} className="flex items-start gap-1.5">
                              <span className="mt-1 size-1.5 shrink-0 rounded-full bg-amber-500" />
                              <span>{x}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedStageId(nodeStage.id);
                        changeTab("lifecycle");
                      }}
                      className="mt-auto inline-flex items-center gap-1 pt-3 font-semibold text-blue-600 hover:underline"
                    >
                      <span>查看该环节四大中枢详细分工</span>
                      <ArrowRight className="size-3.5" />
                    </button>
                  </>
                ) : nodePlatform ? (
                  <>
                    <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
                      <span className="text-sm font-bold text-slate-900">{nodePlatform.name}</span>
                      <StatusPill status={nodePlatform.status} label={nodePlatform.statusLabel} />
                    </div>
                    <div className="mt-3 space-y-2.5">
                      <div>
                        <span className="font-semibold text-slate-700">系统定位：</span>
                        <span className="text-slate-600">{nodePlatform.role}</span>
                      </div>
                      <div className="rounded-lg bg-blue-50/70 p-2 text-blue-900">
                        <strong>数据流向：</strong>
                        {nodePlatform.direction}
                      </div>
                      <p className="leading-relaxed text-slate-600">{nodePlatform.jumpCapability}</p>
                      <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-2.5 text-rose-800">
                        <strong>架构红线：</strong>
                        {nodePlatform.redline}
                      </div>
                    </div>
                    <Link
                      to={nodePlatform.internalRoute}
                      className="mt-auto inline-flex items-center gap-1 pt-3 font-semibold text-blue-600 hover:underline"
                    >
                      <span>{nodePlatform.internalRouteLabel}</span>
                      <ArrowRight className="size-3.5" />
                    </Link>
                  </>
                ) : selectedNode === "hub_gate" ? (
                  <>
                    <div className="border-b border-slate-200 pb-2.5 text-sm font-bold text-rose-700">
                      规则校验守门员（四条硬拦截红线）
                    </div>
                    <ul className="mt-3 space-y-2 text-slate-700">
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>1. BOM 编码预检拦截：</strong>缺码/停用料自动标红拦截导出用友（已投产）。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>2. ECN 改图 5 分钟雷达：</strong>自动 Diff 新旧 BOM，5 分钟穿透在途采购与车间工单。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>3. 3C/型检 0 漏带放行：</strong>出厂前未勾全关键证书，禁止生成发运放行单。
                      </li>
                      <li className="rounded-lg bg-rose-50 p-2.5">
                        <strong>4. 工地补料强挂项目号：</strong>无 Project_ID 或未填补料根因，钉钉审批无法提交。
                      </li>
                    </ul>
                  </>
                ) : (
                  <>
                    <div className="border-b border-slate-200 pb-2.5 text-sm font-bold text-emerald-700">
                      经营数据汇总大脑（三张行动看板）
                    </div>
                    <ul className="mt-3 space-y-2 text-slate-700">
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 1 · 分层齐套预警：</strong>按主泵/控制柜/管阀/辅材拆解，齐套 ≥95% 锁定尾料。
                      </li>
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 2 · 单项目实时毛利：</strong>汇总合同+采购+补料+差旅，跌破阈值红灯止损。
                      </li>
                      <li className="rounded-lg bg-emerald-50 p-2.5">
                        <strong>看板 3 · 应收逾期催收：</strong>按逾期天数阶梯自动推送钉钉催收草稿。
                      </li>
                    </ul>
                  </>
                )}
              </div>
            </div>
          </div>

          {/* 6 大对接与跳转平台全景 */}
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {EXTERNAL_PLATFORMS.map((p) => (
              <div
                key={p.id}
                className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5 text-sm font-bold text-slate-900 dark:text-foreground">
                      <Network className="size-3.5 text-blue-600" />
                      <span>{p.name}</span>
                    </div>
                    <div className="text-[11px] text-slate-500">{p.role}</div>
                  </div>
                  <StatusPill status={p.status} label={p.statusLabel} />
                </div>
                <div className="mt-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[11px] font-medium text-blue-700 dark:bg-muted/40">
                  数据流向：{p.direction}
                </div>
                <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">
                  {p.jumpCapability}
                </p>
                <div className="mt-2 text-[11px] text-rose-700">
                  <strong>严守红线：</strong>
                  {p.redline}
                </div>
                <Link
                  to={p.internalRoute}
                  className="mt-auto inline-flex items-center gap-1 pt-3 text-xs font-semibold text-blue-600 hover:underline"
                >
                  <span>{p.internalRouteLabel}</span>
                  <ArrowRight className="size-3.5" />
                </Link>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ==================== TAB 2: S1-S6 环节与数据流 ==================== */}
      {activeTab === "lifecycle" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-border dark:bg-card">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                S1–S6 全生命周期环节穿透
              </h2>
              <p className="text-xs text-slate-500">
                逐环节看清：当前痛点 · 数据流向 · 四大中枢分工 · 已解决底座 · 待补齐与依赖团队
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {LIFECYCLE_STAGES.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedStageId(s.id)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    selectedStageId === s.id
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {s.id} {s.short}
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-900 dark:text-foreground">
                  {selectedStage.name}
                </h3>
                <p className="mt-1 text-xs text-rose-700">
                  <strong>当前要解决的痛点：</strong>
                  {selectedStage.pain}
                </p>
              </div>
              <StatusPill status={selectedStage.status} label={selectedStage.statusLabel} />
            </div>

            <div className="mt-4 rounded-xl border border-blue-200 bg-blue-50/60 p-3.5 text-xs">
              <div className="font-bold text-blue-900">该环节端到端数据流</div>
              <p className="mt-1 leading-relaxed text-slate-800">{selectedStage.dataFlow}</p>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
              {[
                { t: "① 项目主线编排器", v: selectedStage.hubRoles.orchestrator, cls: "border-slate-200 bg-slate-50/70 text-blue-700" },
                { t: "② 跨系统流转枢纽", v: selectedStage.hubRoles.hub, cls: "border-slate-200 bg-slate-50/70 text-indigo-700" },
                { t: "③ 规则校验守门员", v: selectedStage.hubRoles.gatekeeper, cls: "border-rose-200 bg-rose-50/40 text-rose-700" },
                { t: "④ 经营数据汇总大脑", v: selectedStage.hubRoles.brain, cls: "border-emerald-200 bg-emerald-50/40 text-emerald-700" },
              ].map((b) => (
                <div key={b.t} className={`rounded-xl border p-3 text-xs ${b.cls}`}>
                  <div className="font-bold">{b.t}</div>
                  <p className="mt-1.5 leading-relaxed text-slate-700">{b.v}</p>
                </div>
              ))}
            </div>

            <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3 text-xs">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/30 p-3.5">
                <div className="font-bold text-emerald-800">当前已解决好的底座</div>
                <ul className="mt-2 space-y-1.5">
                  {selectedStage.solved.map((it) => (
                    <li key={it.label} className="flex items-center gap-1.5">
                      <span className="size-1.5 shrink-0 rounded-full bg-emerald-500" />
                      {it.route ? (
                        <Link to={it.route} className="font-medium text-blue-700 hover:underline">
                          {it.label} →
                        </Link>
                      ) : (
                        <span>{it.label}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50/30 p-3.5">
                <div className="font-bold text-amber-800">待补齐能力清单</div>
                <ul className="mt-2 space-y-1.5 text-slate-700">
                  {selectedStage.todo.map((it) => (
                    <li key={it} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-amber-500" />
                      <span>{it}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-blue-200 bg-blue-50/30 p-3.5">
                <div className="font-bold text-blue-800">继续推进依赖的团队支持</div>
                <ul className="mt-2 space-y-1.5 text-slate-700">
                  {selectedStage.dependsOn.map((it) => (
                    <li key={it} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-blue-600" />
                      <span>{it}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 3: 部门岗位与新人上手 ==================== */}
      {activeTab === "roles" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white p-4 dark:border-border dark:bg-card">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-foreground">
                部门岗位定位、上下游交接与新人快速上手指南
              </h2>
              <p className="text-xs text-slate-500">
                点击切换岗位，1 分钟看懂“我是做什么的、上游给我什么、我交付给谁、每日必做清单与红线”
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {ROLE_GUIDES.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSelectedRoleId(r.id)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                    selectedRoleId === r.id
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {r.name}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                      所属部门：{selectedRole.dept}
                    </span>
                    <h3 className="mt-1.5 text-base font-bold text-slate-900 dark:text-foreground">
                      {selectedRole.name} · 岗位定位
                    </h3>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {selectedRole.tools.map((t) =>
                      t.route ? (
                        <Link
                          key={t.label}
                          to={t.route}
                          className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                        >
                          {t.label} →
                        </Link>
                      ) : (
                        <span
                          key={t.label}
                          className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                        >
                          {t.label}
                        </span>
                      ),
                    )}
                  </div>
                </div>
                <p className="mt-2.5 text-xs leading-relaxed text-slate-600">
                  {selectedRole.mission}
                </p>

                <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3 text-xs">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                    <div className="text-[11px] font-bold text-slate-500">← 上游给我什么</div>
                    <p className="mt-1 leading-relaxed text-slate-700">{selectedRole.upstream}</p>
                  </div>
                  <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-3">
                    <div className="text-[11px] font-bold text-blue-700">★ 本岗核心动作</div>
                    <p className="mt-1 leading-relaxed font-medium text-slate-900">
                      {selectedRole.coreWork}
                    </p>
                  </div>
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
                    <div className="text-[11px] font-bold text-emerald-700">我交付给下游谁 →</div>
                    <p className="mt-1 leading-relaxed text-slate-700">{selectedRole.downstream}</p>
                  </div>
                </div>
              </div>

              <div className="rounded-2xl border border-indigo-200 bg-indigo-50/50 p-4 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-indigo-900">
                  <GraduationCap className="size-4" />
                  <span>新增员工快速上手指南</span>
                </div>
                <p className="mt-1.5 leading-relaxed text-indigo-950/90">
                  {selectedRole.onboarding}
                </p>
              </div>

              <div className="rounded-2xl border border-rose-200 bg-rose-50/50 p-4 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-rose-800">
                  <ShieldAlert className="size-4" />
                  <span>本岗绝不能踩的系统防呆红线</span>
                </div>
                <ul className="mt-2 space-y-1.5 text-rose-900">
                  {selectedRole.redlines.map((rl) => (
                    <li key={rl} className="flex items-start gap-1.5">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-rose-600" />
                      <span>{rl}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs lg:col-span-5 dark:border-border dark:bg-card">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <div>
                  <h4 className="text-sm font-bold text-slate-900 dark:text-foreground">
                    日常标准工作清单 (SOP)
                  </h4>
                  <p className="text-[11px] text-slate-500">新人可逐条勾选演练，熟悉本岗每日节奏</p>
                </div>
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-bold text-blue-700">
                  {selectedRole.sop.filter((_, i) => checkedSops[`${selectedRole.id}_${i}`]).length}{" "}
                  / {selectedRole.sop.length}
                </span>
              </div>
              <div className="mt-3 space-y-2.5">
                {selectedRole.sop.map((step, idx) => {
                  const key = `${selectedRole.id}_${idx}`;
                  const checked = !!checkedSops[key];
                  return (
                    <label
                      key={key}
                      className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-3 text-xs transition ${
                        checked
                          ? "border-emerald-200 bg-emerald-50/50 text-slate-500 line-through"
                          : "border-slate-200 bg-slate-50/50 text-slate-800 hover:border-blue-300"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSop(key)}
                        className="mt-0.5 size-4 rounded border-slate-300 text-blue-600"
                      />
                      <span className="leading-relaxed">
                        <strong>步骤 {idx + 1}：</strong>
                        {step}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== TAB 4: 团队支持与解锁矩阵 ==================== */}
      {activeTab === "dependencies" && (
        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="max-w-2xl">
                <div className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                  <AlertTriangle className="size-3.5" />
                  <span>取代“16 周机械排期”：以团队前置输入决定功能解锁进度</span>
                </div>
                <h2 className="mt-2 text-base font-bold text-slate-900 dark:text-foreground">
                  跨团队支持与能力解锁矩阵（开会对齐沙盘）
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  点击任意一项「已到位 / 待提供」按钮，实时模拟对应团队提供标准、样本或制度后可立即解锁的功能进度。
                </p>
              </div>
              <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div>
                  <div className="text-[11px] text-slate-500">已到位前置条件</div>
                  <div className="text-lg font-bold text-slate-900">
                    {readyDepCount} / {TEAM_DEPENDENCIES.length}
                  </div>
                </div>
                <div className="h-9 w-px bg-slate-200" />
                <div>
                  <div className="text-[11px] text-slate-500">可解锁能力进度</div>
                  <div className="text-lg font-bold text-blue-700">{unlockPct}%</div>
                </div>
              </div>
            </div>
            <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-gradient-to-r from-blue-600 to-emerald-500 transition-all duration-300"
                style={{ width: `${unlockPct}%` }}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {groupedDeps.map(([team, items]) => {
              const readyCnt = items.filter((i) => depReady[i.id]).length;
              return (
                <div
                  key={team}
                  className="flex flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-border dark:bg-card"
                >
                  <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
                    <div className="text-sm font-bold text-slate-900 dark:text-foreground">
                      {team}
                    </div>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                      已到位 {readyCnt} / {items.length}
                    </span>
                  </div>
                  <div className="mt-3 space-y-3">
                    {items.map((it) => {
                      const isReady = !!depReady[it.id];
                      return (
                        <div
                          key={it.id}
                          className={`rounded-xl border p-3 text-xs transition ${
                            isReady
                              ? "border-emerald-200 bg-emerald-50/40"
                              : "border-slate-200 bg-slate-50/60"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="font-semibold text-slate-900">
                              需要提供：{it.input}
                            </div>
                            <button
                              type="button"
                              onClick={() => toggleDep(it.id)}
                              className={`shrink-0 rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                                isReady
                                  ? "bg-emerald-600 text-white hover:bg-emerald-700"
                                  : "border border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100"
                              }`}
                            >
                              {isReady ? "✓ 已到位" : "待提供 (点击模拟)"}
                            </button>
                          </div>
                          <div className="mt-2 text-[11px] text-blue-700">
                            <strong>→ 立即解锁能力：</strong>
                            {it.unlocks}
                          </div>
                          <div className="mt-1 text-[11px] text-rose-700">
                            <strong>× 若缺失则阻塞：</strong>
                            {it.ifMissing}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ==================== TAB 5: 能力总账盘点 ==================== */}
      {activeTab === "inventory" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs dark:border-border dark:bg-card">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-foreground">
                平台全量能力总账（已解决 vs 待补齐）
              </h2>
              <p className="text-xs text-slate-500">
                清晰标注每项能力的业务目标、数据来源、当前状态与推进依赖团队，已投产项支持直接点击进入
              </p>
            </div>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Printer className="size-3.5" />
              <span>打印 / 导出 PDF</span>
            </button>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <div className="relative min-w-[220px] flex-1">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" />
              <input
                value={invSearch}
                onChange={(e) => setInvSearch(e.target.value)}
                placeholder="搜索能力名称、痛点、数据来源或依赖部门..."
                className="w-full rounded-lg border border-slate-200 py-1.5 pr-3 pl-9 text-xs focus:border-blue-500 focus:outline-none"
              />
            </div>
            <select
              value={selectedPillar}
              onChange={(e) => setSelectedPillar(e.target.value as HubPillarId | "ALL")}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">全部四大中枢</option>
              <option value="orchestrator">项目主线编排器</option>
              <option value="hub">跨系统流转枢纽</option>
              <option value="gatekeeper">规则校验守门员</option>
              <option value="brain">经营数据汇总大脑</option>
            </select>
            <select
              value={invStatus}
              onChange={(e) => setInvStatus(e.target.value as CapStatus | "ALL")}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="ALL">全部状态</option>
              <option value="LIVE">已投产 / 已解决</option>
              <option value="PARTIAL">已拆分 / 推进中</option>
              <option value="PLANNED">待补齐（依赖团队输入）</option>
            </select>
          </div>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-y border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2.5 font-semibold">能力名称与所属中枢</th>
                  <th className="px-3 py-2.5 font-semibold">核心目标与解决痛点</th>
                  <th className="px-3 py-2.5 font-semibold">汇总数据来源 / 对接平台</th>
                  <th className="px-3 py-2.5 font-semibold">当前状态</th>
                  <th className="px-3 py-2.5 font-semibold">推进依赖团队</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredInventory.map((c) => (
                  <tr key={c.name} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2.5">
                      {c.route ? (
                        <Link
                          to={c.route}
                          className="font-semibold text-blue-700 hover:underline"
                        >
                          {c.name} →
                        </Link>
                      ) : (
                        <div className="font-semibold text-slate-900">{c.name}</div>
                      )}
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        {PILLAR_LABELS[c.pillar]} · {c.stage}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-slate-700">{c.goal}</td>
                    <td className="px-3 py-2.5 font-medium text-blue-700">{c.source}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <StatusPill status={c.status} />
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">{c.team}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
'''


# ---------------------------------------------------------------------------
# 3. Patch HomePage.tsx (Role Upstream/Downstream strip + Blueprint/Help links)
# ---------------------------------------------------------------------------

def patch_home_page() -> None:
    rel = "web/src/pages/HomePage.tsx"
    p = ROOT / rel
    txt = p.read_text(encoding="utf-8")
    if "findRoleGuide" in txt:
        print(f"  [SKIP ] {rel} (已集成岗位上下游速览与中枢蓝图入口)")
        return

    txt = txt.replace(
        'import { usePortalView } from "../contexts/PortalViewContext";',
        'import { findRoleGuide } from "../config/hubBlueprintData";\n'
        'import { usePortalView } from "../contexts/PortalViewContext";',
        1,
    )

    old_meta = "  const roleMeta = ROLE_META[role];"
    new_meta = "  const roleMeta = ROLE_META[role];\n  const roleGuide = findRoleGuide(role);"
    if old_meta in txt:
        txt = txt.replace(old_meta, new_meta, 1)

    old_btn = '''        <Button size="sm" variant="outline" render={<Link to="/blueprint" />}>
          <GitMerge className="size-3.5" />
          查看 8 大分域与 135 人赋权总图
        </Button>
      </div>'''
    new_btn = '''        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" render={<Link to="/help" />}>
            界面使用帮助
          </Button>
          <Button size="sm" variant="outline" render={<Link to="/blueprint" />}>
            <GitMerge className="size-3.5" />
            协同中枢全景蓝图
          </Button>
        </div>

        {/* 本岗位上下游协作与新人快速定位条 */}
        <div className="mt-2 grid w-full grid-cols-1 gap-2 border-t border-slate-100 pt-3 text-xs md:grid-cols-3 dark:border-border">
          <div className="rounded-xl bg-slate-50/90 px-3 py-2 dark:bg-muted/30">
            <span className="font-semibold text-slate-500">← 上游输入：</span>
            <span className="text-slate-700 dark:text-foreground">{roleGuide.upstream}</span>
          </div>
          <div className="rounded-xl bg-blue-50/70 px-3 py-2 dark:bg-blue-950/30">
            <span className="font-semibold text-blue-700">★ 本岗核心：</span>
            <span className="text-slate-800 dark:text-foreground">{roleGuide.coreWork}</span>
          </div>
          <div className="rounded-xl bg-emerald-50/70 px-3 py-2 dark:bg-emerald-950/30">
            <span className="font-semibold text-emerald-700">交付下游 →：</span>
            <span className="text-slate-700 dark:text-foreground">{roleGuide.downstream}</span>
          </div>
        </div>
      </div>'''
    if old_btn not in txt:
        raise RuntimeError(f"未在 {rel} 中找到顶部按钮锚点")
    txt = txt.replace(old_btn, new_btn, 1)

    p.write_text(txt, encoding="utf-8")
    print(f"  [PATCH] {rel}")


# ---------------------------------------------------------------------------
# 4. Patch PlannedModulePage.tsx (Show team unlock prerequisites per module)
# ---------------------------------------------------------------------------

def patch_planned_module_page() -> None:
    rel = "web/src/pages/portal/PlannedModulePage.tsx"
    p = ROOT / rel
    txt = p.read_text(encoding="utf-8")
    if "findDependenciesForRoute" in txt:
        print(f"  [SKIP ] {rel} (已集成跨团队推进解锁条件卡片)")
        return

    txt = txt.replace(
        'import { usePortalView } from "../../contexts/PortalViewContext";',
        'import { findDependenciesForRoute } from "../../config/hubBlueprintData";\n'
        'import { usePortalView } from "../../contexts/PortalViewContext";',
        1,
    )

    old_item = "  const Icon = item.icon;"
    new_item = "  const Icon = item.icon;\n  const unlockDeps = findDependenciesForRoute(item.route);"
    if old_item in txt:
        txt = txt.replace(old_item, new_item, 1)

    old_role_box = '          <div className="rounded-lg border border-slate-200 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-950/40">'
    dep_box = '''          <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3.5 text-xs dark:border-amber-900/50 dark:bg-amber-950/20">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-bold text-amber-900 dark:text-amber-300">
                🔓 推进本功能落地需要以下团队前置支持：
              </span>
              <div className="flex items-center gap-2">
                <Link
                  to="/blueprint?tab=dependencies"
                  className="font-semibold text-blue-700 hover:underline"
                >
                  查看全公司解锁矩阵 →
                </Link>
                <Link
                  to="/requirements?mode=submit"
                  className="rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-blue-700"
                >
                  补充本模块需求
                </Link>
              </div>
            </div>
            <div className="mt-2 space-y-2">
              {unlockDeps.map((dep) => (
                <div
                  key={dep.id}
                  className="rounded-lg border border-amber-200/80 bg-white/90 p-2.5 text-slate-700 dark:border-border dark:bg-card"
                >
                  <div className="font-semibold text-slate-900 dark:text-foreground">
                    【{dep.team}】需提供：{dep.input}
                  </div>
                  <div className="mt-1 text-[11px] text-blue-700">
                    到位后即可解锁：{dep.unlocks}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white/80 p-3 dark:border-slate-800 dark:bg-slate-950/40">'''
    if old_role_box not in txt:
        raise RuntimeError(f"未在 {rel} 中找到角色范围卡片锚点")
    txt = txt.replace(old_role_box, dep_box, 1)

    p.write_text(txt, encoding="utf-8")
    print(f"  [PATCH] {rel}")


# ---------------------------------------------------------------------------
# 5. Patch menuManifest.ts (Align blueprint menu title with V3.0 Hub Blueprint)
# ---------------------------------------------------------------------------

def patch_menu_manifest() -> None:
    rel = "web/src/config/menuManifest.ts"
    p = ROOT / rel
    txt = p.read_text(encoding="utf-8")
    old_title = 'title: "重构总图 · 部门角色赋权",'
    new_title = 'title: "协同中枢全景蓝图 · 部门与解锁矩阵",'
    if old_title in txt:
        txt = txt.replace(old_title, new_title, 1)
        p.write_text(txt, encoding="utf-8")
        print(f"  [PATCH] {rel}")
    else:
        print(f"  [SKIP ] {rel} (已更新协同中枢全景蓝图标题)")


def main() -> None:
    if not WEB_DIR.is_dir():
        print("错误：请在 ~/ironman-platform 仓库根目录执行本脚本。")
        sys.exit(1)

    print("开始落地 Ironman Platform V3.0 协同中枢全景蓝图与岗位导航升级...")
    write_file("web/src/config/hubBlueprintData.ts", HUB_BLUEPRINT_DATA_TS)
    write_file("web/src/pages/portal/BlueprintPage.tsx", BLUEPRINT_PAGE_TSX)
    patch_home_page()
    patch_planned_module_page()
    patch_menu_manifest()

    print("\n✅ V3.0 协同中枢蓝图已集成至平台！请执行前端构建验证：")
    print("  cd web && pnpm build")


if __name__ == "__main__":
    main()