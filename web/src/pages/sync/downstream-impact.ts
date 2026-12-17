export interface DownstreamModule {
  readonly key: string;
  readonly label: string;
  readonly path: string;
  readonly description: string;
  readonly units: readonly string[];
}

/** 下游看板/统计模块与 sync_ys_records.unit_key 的消费依赖映射 */
export const DOWNSTREAM_MODULES: readonly DownstreamModule[] = [
  {
    key: "cockpit",
    label: "经营驾驶舱与应收催收",
    path: "/sales/orders",
    description: "营收/利润快照、采购与领料底座、应收账款风险池",
    units: [
      "sales_order",
      "sales_delivery",
      "sales_out",
      "sales_invoice",
      "scm_purchase_order",
      "scm_arrival",
      "scm_pur_in",
      "scm_material_out",
      "scm_product_in",
      "scm_pur_invoice",
      "fin_ar_event",
      "fin_collection",
      "fin_ap_event",
      "fin_payment",
      "fin_inventory_cost",
      "master_customer",
      "master_project",
      "master_material",
      "master_vendor",
      "scm_current_stock",
    ],
  },
  {
    key: "gross-margin",
    label: "订单毛利分析",
    path: "/purchase/gross-margin",
    description: "订单收入、BOM 成本穿透、实际领料与总账勾稽",
    units: [
      "sales_order",
      "sales_invoice",
      "sales_out",
      "scm_material_out",
      "scm_purchase_order",
      "scm_pur_invoice",
      "mfg_bom",
      "mfg_subcontract_order",
      "fin_subject_balance",
      "fin_inventory_cost",
      "fin_gl_voucher",
      "master_material",
      "master_project",
    ],
  },
  {
    key: "mrp",
    label: "MRP 与项目毛利",
    path: "/purchase/mrp",
    description: "供需计算、BOM 展开、备料齐套与项目三阶段毛利",
    units: [
      "sales_order",
      "mfg_sales_forecast",
      "mfg_plan_order",
      "mfg_production_order",
      "mfg_subcontract_order",
      "mfg_bom",
      "mfg_inspect_order",
      "scm_apply",
      "scm_purchase_order",
      "scm_arrival",
      "scm_pur_in",
      "scm_material_out",
      "scm_product_in",
      "scm_current_stock",
      "fin_inventory_cost",
      "master_material",
      "master_project",
      "master_warehouse",
      "master_vendor",
    ],
  },
  {
    key: "mrp-audit",
    label: "MRP 数据门禁巡检",
    path: "/purchase/bom-gate",
    description: "无 BOM 订单、编码错位、BOM 变更 Diff 与下游单据门禁",
    units: [
      "sales_order",
      "mfg_sales_forecast",
      "mfg_bom",
      "mfg_inspect_order",
      "mfg_production_order",
      "mfg_subcontract_order",
      "scm_apply",
      "scm_purchase_order",
      "scm_arrival",
      "scm_pur_in",
      "scm_current_stock",
      "master_material",
    ],
  },
  {
    key: "analytics",
    label: "综合经营分析",
    path: "/finance/analytics",
    description: "跨毛利/采购/应收/MRP 聚合与供应商采购比价钻取",
    units: [
      "sales_order",
      "scm_purchase_order",
      "scm_pur_in",
      "scm_material_out",
      "scm_pur_invoice",
      "mfg_subcontract_order",
      "fin_ar_event",
      "fin_collection",
      "fin_ap_event",
      "fin_payment",
      "fin_inventory_cost",
      "master_material",
      "master_vendor",
      "master_project",
    ],
  },
] as const;

/** 视为待同步或口径差异、需要向下游提示的差异状态 */
export const IMPACT_DIFF_STATES: ReadonlySet<string> = new Set([
  "backfill_pending",
  "backfill_queued",
  "backfilling",
  "missing",
  "extra",
  "count_mismatch",
]);

/** 可由「仅同步差异」触发断点追平的状态（运行中/排队中/已对账口径差异不重复触发） */
export const ACTIONABLE_DIFF_STATES: ReadonlySet<string> = new Set([
  "backfill_pending",
  "missing",
  "extra",
]);

export function findAffectedModules(
  impactedUnitKeys: ReadonlySet<string>,
): { readonly module: DownstreamModule; readonly matchedUnits: readonly string[] }[] {
  return DOWNSTREAM_MODULES.map((module) => ({
    module,
    matchedUnits: module.units.filter((unit) => impactedUnitKeys.has(unit)),
  })).filter((entry) => entry.matchedUnits.length > 0);
}
