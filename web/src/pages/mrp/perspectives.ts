import type { RolePerspectiveKey } from "../../api/mrp";

export interface RolePerspectiveConfig {
  readonly key: RolePerspectiveKey;
  readonly label: string;
  readonly focusSummary: string;
  readonly defaultStatus:
    | "all"
    | "quoting"
    | "in_progress"
    | "delivered"
    | "obsolete"
    | "unassigned";
  readonly actionTips: readonly string[];
}

export const ROLE_PERSPECTIVES: readonly RolePerspectiveConfig[] = [
  {
    key: "executive",
    label: "老板 / 经营视角",
    focusSummary:
      "全局盯盘：看按月/季/年毛利趋势、低于红线风险单、以及 MOQ 专用件呆滞对利润的隐性侵蚀。",
    defaultStatus: "all",
    actionTips: [
      "关注「风险调整后动态毛利」与「账面动态毛利」的剪刀差，识别因专用件 MOQ 超采吃掉的利润。",
      "通过按月/按季时间汇总，对比接单预估毛利与最终完工实际毛利的漂移趋势。",
    ],
  },
  {
    key: "sales",
    label: "销售 / 商务视角",
    focusSummary:
      "接单防亏：聚焦「报价/待排产」项目与阶段 1 预估毛利，低于红线提前走特批或调价。",
    defaultStatus: "quoting",
    actionTips: [
      "接单评审前先核查「阶段 1 报价预估毛利」是否低于公司红线。",
      "尽量避免出现「未挂项目号」的成套销售订单，保障下游领料与成本可穿透归集。",
    ],
  },
  {
    key: "procurement",
    label: "采购 / 供应链视角",
    focusSummary:
      "精准控采：聚焦阶段 2 动态毛利、MOQ/MPQ 超采余量、专用件呆滞风险与 YS 计划单防重下单。",
    defaultStatus: "in_progress",
    actionTips: [
      "点单行「跑 MRP」进入精准采购建议表，核对「他单软预留占用」与「YS 已有计划单」防重下单。",
      "在「物料策略管理」维护高价专用件的 MOQ/MPQ，提前暴露呆滞风险成本。",
    ],
  },
  {
    key: "engineering",
    label: "生产 / 工程视角",
    focusSummary:
      "BOM 与领料控差：聚焦「在制/履约中」项目，跟踪工程变更 BOM Diff 与实际领料超耗。",
    defaultStatus: "in_progress",
    actionTips: [
      "客户图纸变更时在「BOM 关系与快照 Diff」留存版本快照，一眼量化变更带来的成本波动。",
      "对实际毛利较预估下滑超 5% 的在制项目，重点排查现场超领、返工与损耗率偏差。",
    ],
  },
  {
    key: "finance",
    label: "财务 / 成本视角",
    focusSummary:
      "完工复盘与对账：聚焦「已完工/已交付」项目，核验阶段 3 实际领料+委外成本与预估偏差。",
    defaultStatus: "delivered",
    actionTips: [
      "阶段 3 成本取自材料出库单与委外订单实发成本加工费分摊，月末与存货总账核对一致。",
      "对完工偏差较大的项目复盘量差与价差，并反哺更新物料策略中的基准单价。",
    ],
  },
];
