export type RolePerspectiveKey =
  'executive' | 'sales' | 'procurement' | 'engineering' | 'finance';

export interface RolePerspectiveConfig {
  readonly key: RolePerspectiveKey;
  readonly label: string;
  readonly focusSummary: string;
  readonly defaultStatus:
    'all' | 'quoting' | 'in_progress' | 'delivered' | 'obsolete' | 'unassigned';
  readonly defaultOnlyBelowRedline: boolean;
  readonly highlightColumns: readonly string[];
  readonly actionTips: readonly string[];
}

export const ROLE_PERSPECTIVES: readonly RolePerspectiveConfig[] = [
  {
    key: 'executive',
    label: '老板 / 经营视角',
    focusSummary:
      '全局盯盘：看按月/季/年毛利趋势、低于红线风险单、以及 MOQ 专用件呆滞对利润的隐性侵蚀。',
    defaultStatus: 'all',
    defaultOnlyBelowRedline: false,
    highlightColumns: ['stage1', 'stage2', 'stage3', 'warning'],
    actionTips: [
      '关注「风险调整后动态毛利」与「账面动态毛利」的剪刀差，识别因专用件 MOQ 超采吃掉的利润。',
      '通过按月/按季时间汇总表，对比各期接单预估毛利与最终完工实际毛利的漂移趋势。',
    ],
  },
  {
    key: 'sales',
    label: '销售 / 商务视角',
    focusSummary:
      '接单防亏：聚焦「报价/待排产」项目与阶段 1 预估毛利，低于红线（如 18%）提前走特批或调价。',
    defaultStatus: 'quoting',
    defaultOnlyBelowRedline: false,
    highlightColumns: ['stage1', 'warning'],
    actionTips: [
      '接单评审前先核查「1. 报价预估毛利」是否低于公司红线；若低于红线需商务复核或申请特批。',
      '尽量避免出现「未挂项目号」的成套销售订单，否则下游领料与成本无法穿透归集。',
    ],
  },
  {
    key: 'procurement',
    label: '采购 / 供应链视角',
    focusSummary:
      '精准控采：聚焦阶段 2 动态毛利、MOQ/MPQ 超采余量、专用件呆滞风险与 YonSuite 计划单防重下单。',
    defaultStatus: 'in_progress',
    defaultOnlyBelowRedline: false,
    highlightColumns: ['stage2', 'warning'],
    actionTips: [
      '点单行「跑 MRP」进入精准采购建议表，核对「他单软预留占用」与「YS 已有计划单」防止重复采购。',
      '在「物料 MRP 策略与专用件」页签维护高价专用件的 MOQ/MPQ，提前暴露呆滞风险成本。',
    ],
  },
  {
    key: 'engineering',
    label: '生产 / 工程视角',
    focusSummary:
      'BOM 与领料控差：聚焦「在制/履约中」项目，跟踪工程变更 BOM Diff 与实际领料超耗。',
    defaultStatus: 'in_progress',
    defaultOnlyBelowRedline: false,
    highlightColumns: ['stage1', 'stage3', 'warning'],
    actionTips: [
      '客户图纸变更时在「BOM 快照与变更 Diff」留存 V1.0/V1.1 版本，一眼量化变更带来的成本与毛利波动。',
      '对实际毛利较预估下滑超 5% 的在制项目，重点排查现场超领、返工与 BOM 损耗率偏差。',
    ],
  },
  {
    key: 'finance',
    label: '财务 / 成本视角',
    focusSummary:
      '完工复盘与对账：聚焦「已完工/已交付」项目，核验阶段 3 实际领料+委外成本与预估偏差，反哺标准价。',
    defaultStatus: 'delivered',
    defaultOnlyBelowRedline: false,
    highlightColumns: ['stage3', 'warning'],
    actionTips: [
      '阶段 3 成本取自「材料出库单 natMoney + 委外订单 netMoneyFC + 工费分摊」，月末与存货总账核对一致。',
      '对完工偏差较大的项目复盘「量差 vs 价差」，并反哺更新「物料 MRP 策略」中的基准不含税单价。',
    ],
  },
];

export interface FormulaAuditTarget {
  readonly targetKey: string;
  readonly projectCode: string | null;
  readonly salesOrderCodes: readonly string[];
  readonly customerName: string;
  readonly projectStatusLabel: string;
  readonly stage1Source: 'bom' | 'order_cost' | 'po_fallback';
  readonly formulaTrace: {
    readonly revenueWithTax: number;
    readonly revenueExTax: number;
    readonly stage1MaterialCost: number;
    readonly overheadCost: number;
    readonly stage2MaterialCost: number;
    readonly stage2ObsolescenceCost: number;
    readonly stage3ActualMaterialCost: number;
    readonly stage3SubcontractCost: number;
    readonly stage1Equation: string;
    readonly stage2BookEquation: string;
    readonly stage2RiskEquation: string;
    readonly stage3Equation: string;
  };
}
