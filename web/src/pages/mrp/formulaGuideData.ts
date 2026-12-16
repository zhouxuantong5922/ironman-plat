export interface FormulaGuideSection {
  readonly id: string;
  readonly title: string;
  readonly badge: string;
  readonly formula: string;
  readonly description: string;
  readonly notes: readonly string[];
}

export const MRP_FORMULA_SECTIONS: readonly FormulaGuideSection[] = [
  {
    id: "stage1",
    title: "阶段 1 · 报价/接单预估毛利 (Stage 1)",
    badge: "T0 预估基准",
    formula:
      "阶段1毛利率 = (不含税收入 − (BOM标准材料成本 + 不含税收入 × 工费分摊率)) / 不含税收入 × 100%",
    description:
      "接单评审与商务报价阶段的核心防亏红线，基于最新单一 BOM 版本展开或订单兜底成本测算。",
    notes: [
      "不含税收入按合同含税额 ÷ 1.13（或按宽表原币即期汇率折算 CNY 不含税）统一口径。",
      "工费分摊率默认 8%，可在顶部参数栏实时调整并动态重算全表毛利率。",
    ],
  },
  {
    id: "stage2",
    title: "阶段 2 · 采购动态与 MOQ 呆滞风险毛利 (Stage 2)",
    badge: "T1 采购动态",
    formula:
      "账面动态毛利 = (收入 − (锁定库存成本 + 净采买成本 + 工费)) / 收入；风险动态毛利 = 账面动态毛利 − (专用件MOQ超采呆滞成本 / 收入)",
    description:
      "结合现存量、他单软预留、安全库存与 MOQ/MPQ 最小起订量规则计算精准净需求与潜在呆滞侵蚀。",
    notes: [
      "净需求 = max(0, 毛需求 + 安全库存 − max(0, 现存量 − 他单活跃软预留))。",
      "建议采购量 = ceil(max(净需求, MOQ) / MPQ) × MPQ；专用件超采余量按呆滞折损率计入风险成本。",
    ],
  },
  {
    id: "stage3",
    title: "阶段 3 · 完工与财务实际毛利 (Stage 3)",
    badge: "T2 财务实绩",
    formula:
      "阶段3实际毛利率 = (不含税收入 − (实际材料出库成本 + 实际委外加工费 + 工费)) / 不含税收入 × 100%",
    description:
      "项目领料与委外发生后的真实盈利水平，用于复盘「实绩 vs 阶段1预估」毛利偏差。",
    notes: [
      "偏差 = 阶段3实际毛利率 − 阶段1预估毛利率，下滑 ≥ 5% 自动打标预警。",
      "若项目尚未发生任何材料出库与委外，阶段3实际毛利率显示为「—」避免虚高。",
    ],
  },
];
