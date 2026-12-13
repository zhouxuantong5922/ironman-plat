import {
  Background,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  AlertTriangleIcon,
  CheckCircle2Icon,
  DatabaseIcon,
  DownloadIcon,
  GitForkIcon,
  InfoIcon,
  SearchIcon,
  ShieldAlertIcon,
} from 'lucide-react';
import { type ReactElement, useMemo, useState } from 'react';
import { StatusBadge } from '#components/status-badge';
import { Button } from '#components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '#components/ui/card';
import { Input } from '#components/ui/input';

export interface TopologyUnitSummary {
  readonly unitKey: string;
  readonly title: string;
  readonly domainGroup: string;
  readonly erpModule: string;
  readonly ownerRoleTitle: string;
  readonly localRows: number;
  readonly remoteTotal: number | null;
  readonly status: string;
  readonly openSyncErrors: number;
  readonly openDataHealthIssues: number;
  readonly requireProjectCode: boolean;
}

type RelationKind = 'explicit' | 'ambiguous' | 'engineering';

interface TopologyRelation {
  readonly id: string;
  readonly source: string;
  readonly target: string;
  readonly kind: RelationKind;
  readonly label: string;
  readonly joinFields: string;
  readonly engineeringNote: string;
}

interface UnitEngineeringSpec {
  readonly primaryKeys: string;
  readonly entryRules: readonly string[];
  readonly weakLinks: readonly string[];
  readonly biRole: string;
}

const DOMAIN_LANES: readonly {
  readonly key: string;
  readonly label: string;
  readonly col: number;
}[] = [
  { key: 'org', label: 'L0 组织与权限底座', col: 0 },
  { key: 'master', label: 'L1 核心基础主档', col: 1 },
  { key: 'sales', label: 'L2 营销与销售交付', col: 2 },
  { key: 'scm', label: 'L3 采购与库存闭环', col: 3 },
  { key: 'mfg', label: 'L4 生产委外与质检', col: 4 },
  { key: 'fin', label: 'L5 业财往来与总账成本', col: 5 },
];

const TOPOLOGY_RELATIONS: readonly TopologyRelation[] = [
  // L0 -> L1 组织与主档底座
  {
    id: 'e-org-prj',
    source: 'org_unit',
    target: 'master_project',
    kind: 'explicit',
    label: '组织隔离 (org_id)',
    joinFields: 'org_unit.id ↔ master_project.org / orgId',
    engineeringNote:
      '所有主档与业务单据均归属业务单元（当前主组织 ID=2346337077946220610）。',
  },
  {
    id: 'e-org-mat',
    source: 'org_unit',
    target: 'master_material',
    kind: 'explicit',
    label: '创建组织 (createOrgId)',
    joinFields: 'org_unit.id ↔ master_material.createOrgId',
    engineeringNote:
      '物料 64 位雪花 ID 与编码 `code` 双键唯一，已做无损字符串解析。',
  },
  {
    id: 'e-staff-role',
    source: 'org_staff',
    target: 'org_role',
    kind: 'ambiguous',
    label: '岗位映射（弱关联）',
    joinFields: 'org_staff.dept_name / roleName ≈ org_role.roleName',
    engineeringNote:
      '用友员工列表与 BIP 角色接口无直接外键，需在「组织角色与责任人映射」绑定本地 NocoBase 账号以驱动异常站内通知。',
  },

  // L1 -> L2 销售链路
  {
    id: 'e-prj-so',
    source: 'master_project',
    target: 'sales_order',
    kind: 'ambiguous',
    label: '项目号（易漏填）',
    joinFields: 'master_project.code ↔ sales_order.project_code / wbsCode',
    engineeringNote:
      '【高风险断链点】用友未强校验销售订单必挂项目号；若为空或项目未先立项，单项目收入/毛利穿透会漏计。',
  },
  {
    id: 'e-cust-so',
    source: 'master_customer',
    target: 'sales_order',
    kind: 'explicit',
    label: '客户主档 (agentId)',
    joinFields: 'master_customer.id ↔ sales_order.agentId / agentId_name',
    engineeringNote: '客户编码与信用/应收账龄分析基准。',
  },
  {
    id: 'e-so-del',
    source: 'sales_order',
    target: 'sales_delivery',
    kind: 'explicit',
    label: '推单发货 (sourceid)',
    joinFields:
      'sales_order.id / orderDetailIdKey ↔ sales_delivery.sourceid / upcode',
    engineeringNote: '标准上游推单链，支撑 3:3:3:1 发货节点回款触发。',
  },
  {
    id: 'e-del-out',
    source: 'sales_delivery',
    target: 'sales_out',
    kind: 'explicit',
    label: '发货出库 (upcode)',
    joinFields: 'sales_delivery.code ↔ sales_out.upcode / sourceid',
    engineeringNote: '仓库实发扣减现存量并结转销售成本。',
  },
  {
    id: 'e-out-sinv',
    source: 'sales_out',
    target: 'sales_invoice',
    kind: 'explicit',
    label: '出库开票 (upcode)',
    joinFields:
      'sales_out.code / sales_order.code ↔ sales_invoice.upcode / orderNo',
    engineeringNote: '收入确认与开票节点，驱动下游应收事务立账。',
  },

  {
    id: 'e-mat-bom',
    source: 'master_material',
    target: 'mfg_bom',
    kind: 'explicit',
    label: '母子件主档 (productId)',
    joinFields:
      'master_material.id ↔ mfg_bom.bomProductId（母件） & mfg_bom.productId（子件）',
    engineeringNote:
      '已接入 /yonbip/mfg/bom/queryBom，支持多级展开、单耗（分子/分母）、损耗率、虚拟件与替代料。',
  },
  {
    id: 'e-so-bom',
    source: 'sales_order',
    target: 'mfg_bom',
    kind: 'explicit',
    label: '按单 BOM 展开 (productId)',
    joinFields: 'sales_order.productId ↔ mfg_bom.bomProductId',
    engineeringNote:
      'Phase 2 MRP 核心入口：由销售订单成品展开多级子件毛需求并测算预估/动态毛利。',
  },
  {
    id: 'e-bom-plan',
    source: 'mfg_bom',
    target: 'mfg_plan_order',
    kind: 'explicit',
    label: 'MRP 展开生成计划订单',
    joinFields:
      'mfg_bom.productId / wbsCode ↔ mfg_plan_order.sourceMaterialId / projectIdCode',
    engineeringNote:
      '全量标准/项目 BOM（17.4 万+ 行）参与 MRP 运算，自动产出建议自制/采购/委外计划订单。',
  },
  {
    id: 'e-forecast-plan',
    source: 'mfg_sales_forecast',
    target: 'mfg_plan_order',
    kind: 'explicit',
    label: '备货独立需求驱动 MRP',
    joinFields:
      'mfg_sales_forecast.code / salesForecastDetailProductId ↔ mfg_plan_order.firstupcode / sourceMaterialId',
    engineeringNote:
      '无销售订单提前备货（MTS）核心链路：预测单进入 MRP 与销售订单共同冲减可用库存。',
  },
  {
    id: 'e-so-plan',
    source: 'sales_order',
    target: 'mfg_plan_order',
    kind: 'explicit',
    label: '销售订单驱动 MRP (firstupcode)',
    joinFields: 'sales_order.code ↔ mfg_plan_order.firstupcode / upcode',
    engineeringNote:
      '按单需求（ETO/ATO）经需求计划运算生成计划订单并保留源单追溯。',
  },
  {
    id: 'e-plan-mfg',
    source: 'mfg_plan_order',
    target: 'mfg_production_order',
    kind: 'explicit',
    label: '计划下达生产/请购',
    joinFields:
      'mfg_plan_order.projectIdCode + productCode ↔ mfg_production_order / scm_apply',
    engineeringNote:
      '已下达量 issuedQuantity 与未下达建议量 suggestPlanQuantity 区分在制与待下达。',
  },
  {
    id: 'e-bom-mfg',
    source: 'mfg_bom',
    target: 'mfg_production_order',
    kind: 'explicit',
    label: '工单用料基准 (OrderProduct_bomId)',
    joinFields: 'mfg_bom.bomId ↔ mfg_production_order.OrderProduct_bomId',
    engineeringNote:
      '生产工单直接携带 BOM ID，支撑标准用量与实际领料量差复盘。',
  },
  {
    id: 'e-bom-sub',
    source: 'mfg_bom',
    target: 'mfg_subcontract_order',
    kind: 'explicit',
    label: '委外用料基准 (OrderProduct_bomId)',
    joinFields: 'mfg_bom.bomId ↔ mfg_subcontract_order.OrderProduct_bomId',
    engineeringNote: '委外加工发料核销与外协成本归集基准。',
  },
  // L1/L2 -> L3/L4 工程 BOM 与采购/生产联动
  {
    id: 'e-so-mfg',
    source: 'sales_order',
    target: 'mfg_production_order',
    kind: 'ambiguous',
    label: '母子件/BOM 隐式关联',
    joinFields: '无强制外键，依赖共享 project_code / OrderProduct_projectCode',
    engineeringNote:
      '【工程核心痛点】深化设计 BOM 在外部图纸阶段拆分，若生产订单未继承销售订单同一项目号，母件(成套柜)与子件(元器件)无法在 BI 透视成树。',
  },
  {
    id: 'e-prj-apply',
    source: 'master_project',
    target: 'scm_apply',
    kind: 'ambiguous',
    label: '专料请购挂项目',
    joinFields: 'master_project.code ↔ scm_apply.project_code',
    engineeringNote:
      '请购单是专料防挪用的第一道关口，必须在请购行就带入标准项目号。',
  },
  {
    id: 'e-apply-po',
    source: 'scm_apply',
    target: 'scm_purchase_order',
    kind: 'explicit',
    label: '请购转采购 (upcode)',
    joinFields: 'scm_apply.code ↔ scm_purchase_order.purchaseOrders_upcode',
    engineeringNote: '行主键采用 `purchaseOrders_id`（64位雪花ID无损字符串）。',
  },
  {
    id: 'e-vendor-po',
    source: 'master_vendor',
    target: 'scm_purchase_order',
    kind: 'explicit',
    label: '供应商 (vendor_code)',
    joinFields: 'master_vendor.code ↔ scm_purchase_order.vendor_code',
    engineeringNote: '支撑供应商历史均价对比、交期准时率与应付核销。',
  },
  {
    id: 'e-po-arr',
    source: 'scm_purchase_order',
    target: 'scm_arrival',
    kind: 'explicit',
    label: '采购到货 (upcode)',
    joinFields: 'scm_purchase_order.code ↔ scm_arrival.upcode / sourceid',
    engineeringNote: '到货报检前序节点，串联来料质检。',
  },
  {
    id: 'e-arr-qit',
    source: 'scm_arrival',
    target: 'mfg_inspect_order',
    kind: 'explicit',
    label: '到货报检 (sourceid)',
    joinFields: 'scm_arrival.id ↔ mfg_inspect_order.sourceid / upcode',
    engineeringNote: '来料检验合格后才允许办理采购入库。',
  },
  {
    id: 'e-po-purin',
    source: 'scm_purchase_order',
    target: 'scm_pur_in',
    kind: 'explicit',
    label: '采购入库 (podetailid)',
    joinFields:
      'scm_purchase_order.purchaseOrders_id ↔ scm_pur_in.podetailid / pocode',
    engineeringNote: '采购入库单决定批次号 `batchno` 与暂估入库成本。',
  },
  {
    id: 'e-purin-pinv',
    source: 'scm_pur_in',
    target: 'scm_pur_invoice',
    kind: 'explicit',
    label: '入库结算开票',
    joinFields:
      'scm_pur_in.code / scm_purchase_order.code ↔ scm_pur_invoice.upcode',
    engineeringNote: '采购发票确认最终不含税采购成本并推送应付事务。',
  },
  {
    id: 'e-mfg-sub',
    source: 'mfg_production_order',
    target: 'mfg_subcontract_order',
    kind: 'ambiguous',
    label: '委外协同（按项目/物料）',
    joinFields:
      'OrderProduct_projectCode + product_cCode（非强推单时无 sourceid）',
    engineeringNote: '外协加工费需与项目号绑定，否则单项目加工成本缺失。',
  },
  {
    id: 'e-mfg-matout',
    source: 'mfg_production_order',
    target: 'scm_material_out',
    kind: 'ambiguous',
    label: '工单领料（零星领料易断链）',
    joinFields:
      'mfg_production_order.code ↔ scm_material_out.topupcode / upcode + project_code',
    engineeringNote:
      '【高风险断链点】现场手工零星领料不走生产工单推单时 `upcode` 为空，若同时漏填 `project_code` 会沦为无主游离成本。',
  },
  {
    id: 'e-mfg-prodin',
    source: 'mfg_production_order',
    target: 'scm_product_in',
    kind: 'explicit',
    label: '完工入库 (upcode)',
    joinFields: 'mfg_production_order.code ↔ scm_product_in.upcode / sourceid',
    engineeringNote: '产成品完工入库形成成品批次库存，衔接销售出库。',
  },
  {
    id: 'e-wh-stock',
    source: 'master_warehouse',
    target: 'scm_current_stock',
    kind: 'explicit',
    label: '仓库现存量 (warehouse)',
    joinFields:
      'master_warehouse.id + master_material.id ↔ scm_current_stock.(warehouse, product, batchno)',
    engineeringNote:
      '现存量承载全厂 9,969 个在库物料批次，是存货成本查询的直接上游清单。',
  },

  // L2/L3 -> L5 业财往来与成本总账
  {
    id: 'e-sinv-ar',
    source: 'sales_invoice',
    target: 'fin_ar_event',
    kind: 'ambiguous',
    label: '应收立账（项目号需二跳反查）',
    joinFields: 'sales_invoice.code ↔ fin_ar_event.srcBillCode / bizBillCode',
    engineeringNote:
      '应收事务默认按客户核算，不直接带项目编码；BI 算单项目回款需通过 `srcBillCode` 反查销售发票/销售订单的 `project_code`。',
  },
  {
    id: 'e-ar-col',
    source: 'fin_ar_event',
    target: 'fin_collection',
    kind: 'explicit',
    label: '收款核销 (accBook)',
    joinFields:
      'fin_ar_event.code / customer ↔ fin_collection.(srcBillCode, customer)',
    engineeringNote: '记录实收资金与回款时间，支撑项目现金流与逾期账龄。',
  },
  {
    id: 'e-pinv-ap',
    source: 'scm_pur_invoice',
    target: 'fin_ap_event',
    kind: 'ambiguous',
    label: '应付立账（项目号需二跳反查）',
    joinFields:
      'scm_pur_invoice.code / scm_purchase_order.code ↔ fin_ap_event.srcBillCode / bizBillCode',
    engineeringNote:
      '应付事务行主键为 `bodyItem_grandsonItem_id`；单项目应付/垫资分析需经 `srcBillCode` 追溯采购订单 `project_code`。',
  },
  {
    id: 'e-ap-pay',
    source: 'fin_ap_event',
    target: 'fin_payment',
    kind: 'explicit',
    label: '付款核销 (accBook)',
    joinFields:
      'fin_ap_event.code / vendor ↔ fin_payment.(srcBillCode, vendor)',
    engineeringNote: '供应商实付资金台账，联合采购订单触发超预算红线预警。',
  },
  {
    id: 'e-stock-invcost',
    source: 'scm_current_stock',
    target: 'fin_inventory_cost',
    kind: 'explicit',
    label: '批次成本联动（6键联合）',
    joinFields:
      'scm_current_stock.(org, warehouse, product, batchno) + fin_ar_event.(accBook, accPurpose) → queryBalance.params[]',
    engineeringNote:
      '铁人成本域 (`000001`) 启用批次计价 (`pricingMethod=2`)；未结账月份需用 `dataType=0` 拉实时成本，已结账月份可用 `dataType=1`。',
  },
  {
    id: 'e-ar-gl',
    source: 'fin_ar_event',
    target: 'fin_gl_voucher',
    kind: 'ambiguous',
    label: '总账凭证（摘要弱文本关联）',
    joinFields:
      'fin_ar_event.accBook ↔ fin_gl_voucher.header.accbook.id；分录通过 description 文本含单号/项目号',
    engineeringNote:
      '总账凭证与业务明细间无统一明细外键，月底总分对账需按 `period + 科目编码 + 往来辅助项` 汇总核对。',
  },
  {
    id: 'e-invcost-gl',
    source: 'fin_inventory_cost',
    target: 'fin_gl_voucher',
    kind: 'ambiguous',
    label: '月末成本结转凭证',
    joinFields:
      'fin_inventory_cost.(accBook, docDate) ≈ fin_gl_voucher.(accbook.id, period)',
    engineeringNote:
      '月末须先完成存货成本计算与结转，再生成总账凭证，否则暂估差异挂账。',
  },
  {
    id: 'e-gl-subj',
    source: 'fin_gl_voucher',
    target: 'fin_subject_balance',
    kind: 'explicit',
    label: '科目汇总 (accsubject)',
    joinFields:
      'fin_gl_voucher.body.accsubject ↔ fin_subject_balance.code / id',
    engineeringNote: '会计科目体系与总账口径最终校验底座。',
  },

  // 工程视角 BI / 经营分析汇聚链
  {
    id: 'e-bi-margin-rev',
    source: 'sales_order',
    target: 'fin_gl_voucher',
    kind: 'engineering',
    label: '【工程毛利】收入口径基准',
    joinFields: '按 project_code 汇总：销售订单合同额 / 销售发票不含税收入',
    engineeringNote:
      '经营驾驶舱 / DataEase 语义视图 `vw_bi_project_margin` 的收入分子。',
  },
  {
    id: 'e-bi-margin-cost',
    source: 'scm_material_out',
    target: 'fin_inventory_cost',
    kind: 'engineering',
    label: '【工程毛利】领料实际成本校准',
    joinFields:
      'scm_material_out.(product, warehouse, batchno) × fin_inventory_cost.price',
    engineeringNote:
      '当材料出库单尚未回写月末实际单价时，可用存货核算批次单价 `price` 实时估算单项目动态毛利。',
  },
];

const UNIT_ENGINEERING_SPECS: Readonly<Record<string, UnitEngineeringSpec>> = {
  org_unit: {
    primaryKeys: 'id (2346337077946220610) / code (001)',
    entryRules: [
      '新建法人/核算主体后须第一时间同步本表，下游存货成本与往来核算自动读取此 ID。',
    ],
    weakLinks: [
      '单组织架构下全部单据默认归属 001，未来扩增子公司需核对各表 org_id 过滤。',
    ],
    biRole: '全局组织与会计主体 (`accentity`) 根节点。',
  },
  master_project: {
    primaryKeys: 'code（标准项目号如 IMX2610ZJTW-418Kwh）',
    entryRules: [
      '所有工程项目必须在下销售订单/请购单之前先在 YonSuite 完成项目立项！',
      '严禁业务员在单据手工拼写非标准项目号（会导致「项目未在主档命中」健康度告警）。',
    ],
    weakLinks: [
      '用友部分历史单据存在立项滞后于下单，已检出多条未注册项目号，需 PMO 补录主档。',
    ],
    biRole:
      '全平台单项目毛利、母子件透视、专料防挪用的第一主键（贯穿 6 大领域）。',
  },
  master_material: {
    primaryKeys: 'id（64位雪花ID）/ code（物料编码如 0604907）',
    entryRules: [
      '启用批次管理的成套元器件与成品必须勾选批次属性，避免出库时成本域匹配失败。',
      '一物一码，禁止重复建档导致历史采购均价失真。',
    ],
    weakLinks: [
      '母件（消防成套柜）与子件（阀门/PLC/探测器）的 BOM 关系目前依赖图纸与工单协同。',
    ],
    biRole: '物料主档、采购比价基准、库存与成本核算统一字典。',
  },
  sales_order: {
    primaryKeys: 'orderDetailIdKey（行唯一键）/ code（订单号）',
    entryRules: [
      '工程类销售订单行必须 100% 绑定 `project_code`；非项目零星配件请在备注写明以便排除质检。',
      '3:3:3:1 收款条款与合同金额变更须及时维护变更单，避免毛利预警误报。',
    ],
    weakLinks: [
      '与下游生产订单/请购单之间并非全部强推单，跨表母子件穿透强依赖共用同一 `project_code`。',
    ],
    biRole: '合同收入、项目交付起点与母件需求源头。',
  },
  scm_purchase_order: {
    primaryKeys: 'purchaseOrders_id（64位雪花行ID）/ code',
    entryRules: [
      '专料采购必须从请购单推单或明确填写 `purchaseOrders_project_code`，严禁无项目号大额采购。',
      '单价与含税口径须与供应商合同一致，确保历史均价与超预算红线（90%）准确。',
    ],
    weakLinks: [
      '通用备库采购无项目号，领用至具体项目时必须在「材料出库单」补挂项目号。',
    ],
    biRole: '采购成本承诺额、供应商比价与项目预算拦截基准。',
  },
  scm_material_out: {
    primaryKeys: 'materialOutsDefineCharacter__id / (id + lineno)',
    entryRules: [
      '车间领料优先从生产订单推单，确保 `upcode`、`project_code` 与 `batchno` 三键齐全！',
      '现场应急零星领料必须在行上补填项目号，否则形成无主成本无法归集到项目毛利。',
    ],
    weakLinks: [
      '目前业务健康度检出缺失项目编码较多集中在材料出库，是成本穿透治理首要抓手。',
    ],
    biRole: '单项目直接材料消耗核心表（连接批次成本后得出真实材料成本）。',
  },
  scm_current_stock: {
    primaryKeys: 'id（64位雪花ID）/ (org + warehouse + product + batchno)',
    entryRules: [
      '出入库单须及时审核记账，避免负库存或批次串批导致存货核算成本异常。',
    ],
    weakLinks: [
      '裸数组分页接口无总条数返回，已通过尾页判定逻辑实现全量 9,969 批无损拉取。',
    ],
    biRole: '实时库存快照 + 存货核算期间结存 (`queryBalance`) 的上游批次索引。',
  },
  mfg_production_order: {
    primaryKeys: 'productDefineDts__id / orderProduct_id',
    entryRules: [
      '生产订单表体行务必填写 `OrderProduct_projectCode` 与标准 BOM，保证领料与完工入库自动继承项目号。',
    ],
    weakLinks: [
      '与销售订单之间存在按项目手工建单场景，需靠 `project_code` 做工程母子件关联。',
    ],
    biRole: '成套制造母件工单枢纽，串联领料子件与产成品入库。',
  },
  fin_ar_event: {
    primaryKeys: 'bodyItem_grandsonItem_id / bodyItem_id',
    entryRules: [
      '销售发票推应收须保留 `srcBillCode` / `bizBillCode`，以便回溯项目号计算项目回款率。',
    ],
    weakLinks: [
      '大数据量接口已启用按月 `pubts` 切片拉取（避免 30s 超时）；项目维度需二跳反查销售单据。',
    ],
    biRole:
      '客户应收立账与账龄敞口事实表（同时为存货核算提供 `accBook` 与 `accPurpose`）。',
  },
  fin_ap_event: {
    primaryKeys: 'bodyItem_grandsonItem_id / bodyItem_id',
    entryRules: [
      '采购发票推应付须保留 `srcBillCode` / 供应商编码，禁止手工孤立录应付导致与采购订单脱节。',
    ],
    weakLinks: ['已启用按月 `pubts` 切片拉取；项目维度需二跳反查采购订单。'],
    biRole: '供应商应付账款与资金排程事实表。',
  },
  fin_inventory_cost: {
    primaryKeys: 'queryDate + materialId + warehouse + batchCode',
    entryRules: [
      '月末须先在用友完成「存货核算 › 成本计算与期间结算」，`dataType=1` 才会输出结账期末成本；未结账月份系统自动使用 `dataType=0` 拉取实时批次成本。',
      '严禁绕过批次管理直接调账，否则无法与现存量批次 1:1 匹配单价。',
    ],
    weakLinks: [
      '接口要求 6 键联合入参（主体+账簿+核算目的+仓库+物料+批次），已实现 100% 从上游表自动推导。',
    ],
    biRole:
      '真实存货结存单价 (`price`) 与金额 (`money`) 权威基准，用于校准工程材料毛利。',
  },
  mfg_bom: {
    primaryKeys:
      'bomId + bomComponent_id（母件 productCode → 子件 bomComponent_productCode，含 wbsCode）',
    entryRules: [
      'BOM 变更请走新版本与生效日期控制，切勿直接覆盖历史版本，确保订单历史毛利可复盘。',
      '半成品/虚拟件需准确维护 isVirtual 与损耗率 scrap，防止 MRP 多级展开重复计算或漏算损耗。',
    ],
    weakLinks: [
      'ETO 报价评审阶段若 YonSuite 尚未建立正式 BOM，需在平台导入工程草稿 BOM 兜底测算。',
    ],
    biRole:
      'MRP 多级净需求展开与三阶段毛利率卷算的核心结构骨架（已覆盖 17.4 万+ 标准与项目 BOM 行）。',
  },
  mfg_sales_forecast: {
    primaryKeys: 'code（YCD 预测单号）+ salesForecastDetailId',
    entryRules: [
      '提前备货需求务必准确填写需求日期 salesForecastDetailRequirementDate 与数量，避免过早锁库占用常规库存。',
    ],
    weakLinks: [
      '正式销售订单下达后，若未在 YonSuite 中核销/冲减对应预测单，可能造成 MRP 重复计算毛需求。',
    ],
    biRole:
      'MTS 提前备货与常规备品安全库存的独立需求来源，与销售订单合流参与 MRP。',
  },
  mfg_plan_order: {
    primaryKeys: 'code（GEN 计划订单号）+ id',
    entryRules: [
      '定期清理已关闭或过期未下达的计划订单，避免在途/在制供给虚高。',
    ],
    weakLinks: [
      '不同 MRP 计划方案（planParamName）重复跑批会产生多版本计划单，比对采购建议时需按最新运行方案与未关闭状态过滤。',
    ],
    biRole:
      'YonSuite 原生 MRP 运算结果基准（1.47 万+ 行），用于与本平台模拟采购建议交叉比对防重下单。',
  },
  fin_gl_voucher: {
    primaryKeys: 'header.id + body.id（主账簿 accbookCode=0001）',
    entryRules: [
      '业务系统自动生成的凭证请保留标准摘要（含单据号/项目号），避免手工合并凭证导致总分对账困难。',
    ],
    weakLinks: [
      '凭证分录与业务明细无强外键，属于弱文本关联，对账需按会计期间+科目+往来汇总。',
    ],
    biRole: '月底财务总分对账与利润表口径核验基准。',
  },
};

const RELATION_STYLE: Readonly<
  Record<
    RelationKind,
    {
      readonly label: string;
      readonly stroke: string;
      readonly dashArray?: string;
      readonly badgeTone: 'success' | 'warning' | 'info';
    }
  >
> = {
  explicit: {
    label: '明确强关联字段',
    stroke: 'var(--primary)',
    badgeTone: 'success',
  },
  ambiguous: {
    label: '未明确 / 弱依赖（易断链）',
    stroke: 'var(--destructive)',
    dashArray: '6 4',
    badgeTone: 'warning',
  },
  engineering: {
    label: '工程视角 BI / 毛利汇总链',
    stroke: 'var(--muted-foreground)',
    dashArray: '2 4',
    badgeTone: 'info',
  },
};

type TopologyNodeData = {
  readonly unit: TopologyUnitSummary;
  readonly selected: boolean;
  readonly onSelect: (unitKey: string) => void;
};

type TopologyFlowNode = Node<TopologyNodeData, 'ysUnit'>;

function YsUnitNode({ data }: NodeProps<TopologyFlowNode>): ReactElement {
  const { unit, selected, onSelect } = data;
  const hasSyncErr = unit.openSyncErrors > 0 || unit.status === 'failed';
  const hasHealthWarn = unit.openDataHealthIssues > 0;

  return (
    <button
      type='button'
      onClick={() => onSelect(unit.unitKey)}
      className={`w-[210px] rounded-lg border bg-card px-2.5 py-2 text-left shadow-xs transition-all cursor-pointer ${
        selected
          ? 'border-primary ring-2 ring-primary/40 bg-primary/5'
          : hasSyncErr
            ? 'border-destructive/70'
            : hasHealthWarn
              ? 'border-amber-500/60'
              : 'border-border hover:border-primary/60'
      }`}
    >
      <Handle
        type='target'
        position={Position.Left}
        className='!size-2 !bg-primary/70'
      />
      <div className='flex items-center justify-between gap-1'>
        <span className='text-xs font-semibold text-foreground truncate'>
          {unit.title}
        </span>
        {hasSyncErr ? (
          <ShieldAlertIcon
            className='size-3.5 text-destructive shrink-0'
            aria-hidden
          />
        ) : hasHealthWarn ? (
          <AlertTriangleIcon
            className='size-3.5 text-amber-600 shrink-0'
            aria-hidden
          />
        ) : (
          <CheckCircle2Icon
            className='size-3.5 text-primary shrink-0'
            aria-hidden
          />
        )}
      </div>
      <div className='mt-1 flex items-center justify-between text-[11px] text-muted-foreground'>
        <span className='truncate'>{unit.ownerRoleTitle}</span>
        <span className='font-mono font-medium text-foreground tabular-nums'>
          {unit.localRows.toLocaleString('zh-CN')}
        </span>
      </div>
      <div className='mt-1 flex flex-wrap items-center gap-1 text-[10px]'>
        {unit.requireProjectCode ? (
          <span className='rounded bg-primary/10 px-1 py-0.5 text-primary'>
            必挂项目号
          </span>
        ) : null}
        {hasHealthWarn ? (
          <span className='rounded bg-amber-500/15 px-1 py-0.5 text-amber-700 dark:text-amber-400'>
            {unit.openDataHealthIssues} 健康度
          </span>
        ) : null}
      </div>
      <Handle
        type='source'
        position={Position.Right}
        className='!size-2 !bg-primary/70'
      />
    </button>
  );
}

const NODE_TYPES = { ysUnit: YsUnitNode };

export function YsEngineeringTopologyView(props: {
  readonly units: readonly TopologyUnitSummary[];
  readonly selectedGroup: string;
  readonly onOpenUnitRecords: (unitKey: string) => void;
  readonly onOpenUnitAnomalies: (unitKey: string) => void;
}): ReactElement {
  const { units, selectedGroup, onOpenUnitRecords, onOpenUnitAnomalies } =
    props;
  const [selectedUnitKey, setSelectedUnitKey] =
    useState<string>('fin_inventory_cost');
  const [kindFilter, setKindFilter] = useState<'all' | RelationKind>('all');
  const [relSearch, setRelSearch] = useState('');

  const unitMap = useMemo(
    () => new Map(units.map((u) => [u.unitKey, u])),
    [units],
  );

  const selectedUnit = unitMap.get(selectedUnitKey) ?? units[0] ?? null;

  const { nodes, edges } = useMemo(() => {
    const colWidth = 265;
    const rowHeight = 104;
    const outNodes: TopologyFlowNode[] = [];

    for (const lane of DOMAIN_LANES) {
      const laneUnits = units.filter((u) => u.domainGroup === lane.key);
      laneUnits.forEach((u, idx) => {
        outNodes.push({
          id: u.unitKey,
          type: 'ysUnit',
          position: { x: lane.col * colWidth + 20, y: idx * rowHeight + 24 },
          data: {
            unit: u,
            selected: u.unitKey === selectedUnit?.unitKey,
            onSelect: setSelectedUnitKey,
          },
          style:
            selectedGroup !== 'all' && u.domainGroup !== selectedGroup
              ? { opacity: 0.35 }
              : undefined,
        });
      });
    }

    const activeNodeIds = new Set(outNodes.map((n) => n.id));
    const outEdges: Edge[] = TOPOLOGY_RELATIONS.filter((r) => {
      if (!activeNodeIds.has(r.source) || !activeNodeIds.has(r.target)) {
        return false;
      }
      if (kindFilter !== 'all' && r.kind !== kindFilter) return false;
      return true;
    }).map((r) => {
      const styleMeta = RELATION_STYLE[r.kind];
      const touchesSelected =
        selectedUnit !== null &&
        (r.source === selectedUnit.unitKey ||
          r.target === selectedUnit.unitKey);
      return {
        id: r.id,
        source: r.source,
        target: r.target,
        label: touchesSelected ? r.label : undefined,
        animated: r.kind === 'ambiguous' && touchesSelected,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: styleMeta.stroke,
          width: 16,
          height: 16,
        },
        style: {
          stroke: styleMeta.stroke,
          strokeWidth: touchesSelected ? 2.4 : 1.3,
          strokeDasharray: styleMeta.dashArray,
          opacity: selectedUnit && !touchesSelected ? 0.25 : 0.9,
        },
        labelStyle: { fontSize: 10, fontWeight: 600 },
      };
    });

    return { nodes: outNodes, edges: outEdges };
  }, [units, selectedGroup, selectedUnit, kindFilter]);

  const selectedSpec: UnitEngineeringSpec = useMemo(() => {
    if (!selectedUnit) {
      return {
        primaryKeys: '—',
        entryRules: [],
        weakLinks: [],
        biRole: '—',
      };
    }
    return (
      UNIT_ENGINEERING_SPECS[selectedUnit.unitKey] ?? {
        primaryKeys: 'id（64位雪花ID）/ code',
        entryRules: [
          selectedUnit.requireProjectCode
            ? '本单据属工程核心成本/收入节点，制单时必须绑定标准项目编码（project_code）。'
            : '请按标准上游推单流程制单，保留原始来源单号（upcode / sourceid）以便全链路追踪。',
        ],
        weakLinks: [
          '若手工直接建单跳过上游推单，将导致上下游追溯断裂，仅能按项目号/物料/往来单位二次聚合。',
        ],
        biRole: `${selectedUnit.erpModule} 标准化只读台账，支撑跨表钻取与经营驾驶舱分析。`,
      }
    );
  }, [selectedUnit]);

  const selectedUpstreamRels = useMemo(
    () =>
      selectedUnit
        ? TOPOLOGY_RELATIONS.filter((r) => r.target === selectedUnit.unitKey)
        : [],
    [selectedUnit],
  );
  const selectedDownstreamRels = useMemo(
    () =>
      selectedUnit
        ? TOPOLOGY_RELATIONS.filter((r) => r.source === selectedUnit.unitKey)
        : [],
    [selectedUnit],
  );

  const filteredRelations = useMemo(() => {
    const kw = relSearch.trim().toLowerCase();
    return TOPOLOGY_RELATIONS.filter((r) => {
      if (kindFilter !== 'all' && r.kind !== kindFilter) return false;
      if (!kw) return true;
      const srcTitle = unitMap.get(r.source)?.title ?? r.source;
      const tgtTitle = unitMap.get(r.target)?.title ?? r.target;
      return (
        srcTitle.toLowerCase().includes(kw) ||
        tgtTitle.toLowerCase().includes(kw) ||
        r.label.toLowerCase().includes(kw) ||
        r.joinFields.toLowerCase().includes(kw) ||
        r.engineeringNote.toLowerCase().includes(kw)
      );
    });
  }, [kindFilter, relSearch, unitMap]);

  const handleExportTopologyCsv = (): void => {
    const esc = (v: string): string => {
      const safe = /^[=@\t\r]/u.test(v) ? `'${v}` : v;
      return /[",\r\n]/u.test(safe) ? `"${safe.replace(/"/gu, '""')}"` : safe;
    };
    const headers = [
      '上游节点',
      '下游节点',
      '依赖类型',
      '关联标签',
      '明确关联字段/匹配路径',
      '工程视角说明与录入注意事项',
    ];
    const lines = [
      headers.map(esc).join(','),
      ...filteredRelations.map((r) =>
        [
          unitMap.get(r.source)?.title ?? r.source,
          unitMap.get(r.target)?.title ?? r.target,
          RELATION_STYLE[r.kind].label,
          r.label,
          r.joinFields,
          r.engineeringNote,
        ]
          .map(esc)
          .join(','),
      ),
    ];
    const blob = new Blob([`\uFEFF${lines.join('\r\n')}`], {
      type: 'text/csv;charset=utf-8;',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `ys-engineering-topology-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className='space-y-4'>
      {/* 顶部图例与筛选条 */}
      <Card>
        <CardContent className='flex flex-wrap items-center justify-between gap-3 py-3 text-xs'>
          <div className='flex flex-wrap items-center gap-2'>
            <GitForkIcon className='size-4 text-primary' aria-hidden />
            <span className='font-semibold text-foreground'>
              业财工程全链路拓扑（6 大泳道 × {units.length} 个业务节点）
            </span>
            <span className='text-muted-foreground'>
              点击任意节点高亮其上下游关联字段、弱依赖风险与录入红线
            </span>
          </div>
          <div className='flex flex-wrap items-center gap-1.5'>
            {(
              [
                ['all', `全部连线 (${TOPOLOGY_RELATIONS.length})`],
                [
                  'explicit',
                  `明确强关联 (${TOPOLOGY_RELATIONS.filter((r) => r.kind === 'explicit').length})`,
                ],
                [
                  'ambiguous',
                  `未明确/易断链 (${TOPOLOGY_RELATIONS.filter((r) => r.kind === 'ambiguous').length})`,
                ],
                [
                  'engineering',
                  `工程BI毛利链 (${TOPOLOGY_RELATIONS.filter((r) => r.kind === 'engineering').length})`,
                ],
              ] as const
            ).map(([k, label]) => (
              <Button
                key={k}
                size='sm'
                variant={kindFilter === k ? 'default' : 'outline'}
                onClick={() => setKindFilter(k)}
              >
                {label}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* 交互式拓扑画布 + 右侧工程详情面板 */}
      <div className='grid gap-4 lg:grid-cols-12'>
        <Card className='lg:col-span-8 overflow-hidden'>
          <div className='flex items-center justify-between border-b bg-muted/30 px-3 py-2 text-[11px] text-muted-foreground'>
            <div className='flex flex-wrap items-center gap-3'>
              {DOMAIN_LANES.map((l) => (
                <span key={l.key} className='font-medium text-foreground'>
                  {l.label}
                </span>
              ))}
            </div>
            <span>滚轮缩放 · 拖拽平移</span>
          </div>
          <div className='h-[560px] w-full bg-background'>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={NODE_TYPES}
              fitView
              fitViewOptions={{ padding: 0.12 }}
              minZoom={0.35}
              maxZoom={1.5}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={18} size={1} />
              <Controls showInteractive={false} />
              <MiniMap pannable zoomable />
            </ReactFlow>
          </div>
        </Card>

        {/* 右侧工程详情与录入规范面板 */}
        <Card className='lg:col-span-4 flex flex-col'>
          <CardHeader className='pb-2'>
            <CardTitle className='flex items-center justify-between gap-2 text-sm'>
              <span>{selectedUnit?.title ?? '请选择拓扑节点'}</span>
              {selectedUnit ? (
                <StatusBadge
                  tone={
                    selectedUnit.openSyncErrors > 0
                      ? 'warning'
                      : selectedUnit.openDataHealthIssues > 0
                        ? 'info'
                        : 'success'
                  }
                >
                  {selectedUnit.localRows.toLocaleString('zh-CN')} 条
                </StatusBadge>
              ) : null}
            </CardTitle>
            {selectedUnit ? (
              <div className='text-xs text-muted-foreground'>
                {selectedUnit.erpModule} · 责任岗位：
                {selectedUnit.ownerRoleTitle}
              </div>
            ) : null}
          </CardHeader>
          <CardContent className='space-y-3 text-xs flex-1 overflow-y-auto max-h-[500px]'>
            {selectedUnit ? (
              <>
                <div className='flex flex-wrap gap-2'>
                  <Button
                    size='sm'
                    variant='secondary'
                    onClick={() => onOpenUnitRecords(selectedUnit.unitKey)}
                  >
                    <DatabaseIcon className='size-3.5' aria-hidden />
                    查看该表数据
                  </Button>
                  {selectedUnit.openSyncErrors +
                    selectedUnit.openDataHealthIssues >
                  0 ? (
                    <Button
                      size='sm'
                      variant='outline'
                      onClick={() => onOpenUnitAnomalies(selectedUnit.unitKey)}
                    >
                      <AlertTriangleIcon className='size-3.5' aria-hidden />
                      查看异常 (
                      {selectedUnit.openSyncErrors +
                        selectedUnit.openDataHealthIssues}
                      )
                    </Button>
                  ) : null}
                </div>

                <div className='rounded-md border bg-muted/30 p-2.5 space-y-1'>
                  <div className='font-medium text-foreground'>
                    主键与唯一标识
                  </div>
                  <div className='font-mono text-[11px] text-muted-foreground break-all'>
                    {selectedSpec.primaryKeys}
                  </div>
                </div>

                <div className='space-y-1.5'>
                  <div className='font-medium text-foreground'>
                    上游来源与关联字段 ({selectedUpstreamRels.length})
                  </div>
                  {selectedUpstreamRels.length === 0 ? (
                    <div className='text-muted-foreground'>
                      源头录入节点（无强制上游单据）
                    </div>
                  ) : (
                    selectedUpstreamRels.map((r) => (
                      <div
                        key={r.id}
                        className='rounded-md border p-2 space-y-1'
                      >
                        <div className='flex items-center justify-between gap-1'>
                          <button
                            type='button'
                            className='font-medium text-primary hover:underline cursor-pointer'
                            onClick={() => setSelectedUnitKey(r.source)}
                          >
                            ← {unitMap.get(r.source)?.title ?? r.source}
                          </button>
                          <StatusBadge tone={RELATION_STYLE[r.kind].badgeTone}>
                            {RELATION_STYLE[r.kind].label}
                          </StatusBadge>
                        </div>
                        <div className='font-mono text-[11px] text-foreground break-all'>
                          {r.joinFields}
                        </div>
                        <div className='text-muted-foreground'>
                          {r.engineeringNote}
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <div className='space-y-1.5'>
                  <div className='font-medium text-foreground'>
                    下游去向与关联字段 ({selectedDownstreamRels.length})
                  </div>
                  {selectedDownstreamRels.length === 0 ? (
                    <div className='text-muted-foreground'>
                      期末汇总 / 财务终点表
                    </div>
                  ) : (
                    selectedDownstreamRels.map((r) => (
                      <div
                        key={r.id}
                        className='rounded-md border p-2 space-y-1'
                      >
                        <div className='flex items-center justify-between gap-1'>
                          <button
                            type='button'
                            className='font-medium text-primary hover:underline cursor-pointer'
                            onClick={() => setSelectedUnitKey(r.target)}
                          >
                            → {unitMap.get(r.target)?.title ?? r.target}
                          </button>
                          <StatusBadge tone={RELATION_STYLE[r.kind].badgeTone}>
                            {RELATION_STYLE[r.kind].label}
                          </StatusBadge>
                        </div>
                        <div className='font-mono text-[11px] text-foreground break-all'>
                          {r.joinFields}
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <div className='rounded-md border border-amber-500/40 bg-amber-500/5 p-2.5 space-y-1'>
                  <div className='font-medium text-foreground flex items-center gap-1'>
                    <AlertTriangleIcon
                      className='size-3.5 text-amber-600'
                      aria-hidden
                    />
                    YonSuite 录入过程注意事项（操作红线）
                  </div>
                  <ul className='list-disc pl-4 space-y-1 text-muted-foreground'>
                    {selectedSpec.entryRules.map((rule) => (
                      <li key={rule}>{rule}</li>
                    ))}
                  </ul>
                </div>

                <div className='rounded-md border border-destructive/30 bg-destructive/5 p-2.5 space-y-1'>
                  <div className='font-medium text-foreground'>
                    未明确依赖 / 易断链风险
                  </div>
                  <ul className='list-disc pl-4 space-y-1 text-muted-foreground'>
                    {selectedSpec.weakLinks.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>

                <div className='rounded-md border bg-muted/30 p-2.5 space-y-1'>
                  <div className='font-medium text-foreground flex items-center gap-1'>
                    <InfoIcon className='size-3.5 text-primary' aria-hidden />
                    工程视角定位（毛利 / 母子件 / DataEase）
                  </div>
                  <div className='text-muted-foreground'>
                    {selectedSpec.biRole}
                  </div>
                </div>
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>

      {/* 全链路关联字段、未明确依赖与录入注意事项工程速查表 */}
      <Card>
        <CardHeader className='pb-2'>
          <div className='flex flex-wrap items-center justify-between gap-2'>
            <CardTitle className='text-sm'>
              全链路关联字段、未明确依赖与工程治理速查表 (
              {filteredRelations.length})
            </CardTitle>
            <div className='flex flex-wrap items-center gap-2'>
              <div className='relative w-72'>
                <SearchIcon
                  className='pointer-events-none absolute left-2.5 top-2 size-3.5 text-muted-foreground'
                  aria-hidden
                />
                <Input
                  value={relSearch}
                  onChange={(e) => setRelSearch(e.target.value)}
                  placeholder='搜表名、字段名（如 project_code、batchNo）…'
                  className='h-8 pl-8 text-xs'
                />
              </div>
              <Button
                size='sm'
                variant='outline'
                onClick={handleExportTopologyCsv}
              >
                <DownloadIcon className='size-3.5' aria-hidden />
                导出拓扑规范表 (Excel/CSV)
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <div className='overflow-x-auto'>
            <table className='w-full text-left text-xs border-collapse'>
              <thead>
                <tr className='border-b bg-muted/40 text-muted-foreground'>
                  <th className='p-2 font-medium'>上游节点 → 下游节点</th>
                  <th className='p-2 font-medium'>依赖类型</th>
                  <th className='p-2 font-medium'>明确关联字段 / 匹配路径</th>
                  <th className='p-2 font-medium'>
                    工程视角说明（断链治理 / 录入注意事项）
                  </th>
                </tr>
              </thead>
              <tbody>
                {filteredRelations.map((r) => (
                  <tr
                    key={r.id}
                    className='border-b last:border-b-0 hover:bg-muted/30 cursor-pointer'
                    onClick={() => setSelectedUnitKey(r.target)}
                  >
                    <td className='p-2 font-medium whitespace-nowrap'>
                      {unitMap.get(r.source)?.title ?? r.source} →{' '}
                      {unitMap.get(r.target)?.title ?? r.target}
                    </td>
                    <td className='p-2 whitespace-nowrap'>
                      <StatusBadge tone={RELATION_STYLE[r.kind].badgeTone}>
                        {RELATION_STYLE[r.kind].label}
                      </StatusBadge>
                    </td>
                    <td className='p-2 font-mono text-[11px] break-all max-w-xs'>
                      {r.joinFields}
                    </td>
                    <td className='p-2 text-muted-foreground whitespace-normal break-words max-w-md'>
                      {r.engineeringNote}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
