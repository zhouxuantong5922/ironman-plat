"""用友 YonSuite 244 只读接口分层目录（衔接现有 34 张表与新增 IPO 审计域）。

说明：
- already_in_ironman=True 表示已在 api/app/sync/ys_sync.py (UNIT_API_CONFIG_MAP) 中落库运行，
  不得重复建表破坏现有链路；
- already_in_ironman=False 表示本次新开通模块（总账余额/辅助全景、存货关账与分配、期初/核销、
  固定资产、管理会计产品成本、项目云全生命周期、条码与库内单据），Phase 1 需先用
  scripts/probe_endpoints.py 实测拉取真实 JSON 样本落盘至 samples/，确认路径与字段后再进 Phase 2 DDL。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

SyncLayer = Literal["L0_opening", "L1_daily", "L2_high_freq", "L3_monthly"]


@dataclass(frozen=True, slots=True)
class AuditEndpointSpec:
    key: str
    name: str
    module_group: str
    sync_layer: SyncLayer
    method: Literal["GET", "POST"]
    path: str
    already_in_ironman: bool = False
    default_payload: dict[str, Any] = field(default_factory=dict)
    notes: str = ""


# 总账科目余额与科目辅助全景字段顺序红线（严禁按字面时间顺序错配）
GL_LOCAL_BALANCE_MAPPING: dict[str, str] = {
    "localdebit1": "opening_debit_local",       # 1 = 期初
    "localcredebit1": "opening_credit_local",   # 1 = 期初
    "localdebit2": "period_debit_local",        # 2 = 本期
    "localcredebit2": "period_credit_local",    # 2 = 本期
    "localdebit3": "ending_debit_local",        # 3 = 期末
    "localcredebit3": "ending_credit_local",    # 3 = 期末
    "localdebit4": "ytd_debit_local",           # 4 = 本年累计
    "localcredebit4": "ytd_credit_local",       # 4 = 本年累计
}

GL_QUANTITY_BALANCE_MAPPING: dict[str, str] = {
    "quantitydebit1": "opening_debit_qty",
    "quantitydebit2": "opening_credit_qty",
    "quantitydebit3": "period_debit_qty",
    "quantitydebit4": "period_credit_qty",
    "quantitydebit5": "ytd_debit_qty",
    "quantitydebit6": "ytd_credit_qty",
    "quantitydebit7": "ending_debit_qty",
    "quantitydebit8": "ending_credit_qty",
}


AUDIT_ENDPOINT_CATALOG: tuple[AuditEndpointSpec, ...] = (
    # ==================== L3 总账与财务公共（核心修复 + 新增） ====================
    AuditEndpointSpec(
        key="gl_accbook_list",
        name="查询有权限的账簿列表",
        module_group="l3_gl",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/fi/fipub/basedoc/querybd",
        default_payload={"pageIndex": 1, "pageSize": 20},
        notes="获取 accbook_code / accbook_id 基准（需实测确认账簿查询参数）",
    ),
    AuditEndpointSpec(
        key="gl_subject_balance",
        name="科目余额查询 (querySubjectBalance)",
        module_group="l3_gl",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/fi/ficloud/api/querySubjectBalance",
        default_payload={
            "pageIndex": 1,
            "pageSize": 10,
            "accbook": "2354504628299628544",
            "period1": "2026-11",
            "period2": "2026-11",
            "tally": 0,
        },
        notes="修复现有 fin_subject_balance 误指科目字典的问题；必须先跑 probe_gl_tally.py 验证 tally=0/1",
    ),
    AuditEndpointSpec(
        key="gl_aux_balance_all",
        name="科目辅助全景查询 (allAuxiliaryBalanceQuery)",
        module_group="l3_gl",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/fi/api/report/allAuxiliaryBalanceQuery",
        default_payload={
            "pageIndex": 1,
            "pageSize": 10,
            "accbook": "2354504628299628544",
            "period1": "2026-11",
            "period2": "2026-11",
            "tally": 0,
        },
        notes="支撑项目成本/往来账龄/客商重分类财务侧勾稽；localdebit1~4 按 1期初/2本期/3期末/4本年累计映射",
    ),
    AuditEndpointSpec(
        key="gl_voucher_list",
        name="凭证列表查询",
        module_group="l3_gl",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/fi/ficloud/openapi/voucher/queryVouchers",
        already_in_ironman=True,
        default_payload={"pageIndex": 1, "pageSize": 5},
        notes="现有 fin_gl_voucher 已接入；需核补 2026-02/03/04/06/08 缺失月份",
    ),
    # ==================== L3 存货核算（月结门控 + 分配清单 + 过账检查） ====================
    AuditEndpointSpec(
        key="inv_close_status",
        name="存货关账状态查询",
        module_group="l3_inventory_cost",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/EFI/eia/closeStatus/checkStatus",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="存货月结门控前置接口：未关账写 PROVISIONAL，已关账锁定 FINAL",
    ),
    AuditEndpointSpec(
        key="inv_cost_balance",
        name="存货成本查询",
        module_group="l3_inventory_cost",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/EFI/fieia/queryBalance",
        already_in_ironman=True,
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="现有 fin_inventory_cost 已接入，Phase 2 需补充 period + data_status 历史月结留痕",
    ),
    AuditEndpointSpec(
        key="inv_prod_in_alloc",
        name="存货产品入库分配清单查询",
        module_group="l3_inventory_cost",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/fi/fieia/queryProductAllocList",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="产品成本还原核心闭环：完工入库分配总成本 == 总账生产成本贷方结转",
    ),
    AuditEndpointSpec(
        key="inv_event_posting_status",
        name="查询事项分录过账情况",
        module_group="l3_inventory_cost",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/FCC/yonbip-fi-eia/eia/skills/fi/event/queryPostStatus",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="存货与总账不等时自动定位未过账业务单据",
    ),
    # ==================== L0 期初表（人工复核 locked=true 后禁止覆盖） ====================
    AuditEndpointSpec(
        key="opening_inv_balance",
        name="存货期初查询",
        module_group="l0_opening",
        sync_layer="L0_opening",
        method="POST",
        path="/yonbip/EFI/fieia/queryOpeningBalance",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="L0 期初，支持 locked BOOLEAN 锁定",
    ),
    AuditEndpointSpec(
        key="opening_goods_issued",
        name="发出商品期初查询",
        module_group="l0_opening",
        sync_layer="L0_opening",
        method="POST",
        path="/yonbip/EFI/fieia/queryIssuedGoodsOpening",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="L0 期初，支持 locked BOOLEAN 锁定",
    ),
    AuditEndpointSpec(
        key="opening_ar_list",
        name="期初应收列表查询",
        module_group="l0_opening",
        sync_layer="L0_opening",
        method="POST",
        path="/yonbip/EFI/arOpening/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="L0 应收账龄期初基线",
    ),
    AuditEndpointSpec(
        key="opening_collection_list",
        name="期初收款列表查询",
        module_group="l0_opening",
        sync_layer="L0_opening",
        method="POST",
        path="/yonbip/EFI/collectionOpening/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="L0 收款期初基线",
    ),
    # ==================== L3 应收应付核销与附件 ====================
    AuditEndpointSpec(
        key="ar_writeoff_list",
        name="应收核销事务列表查询",
        module_group="l3_ar_ap",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/EFI/arverifyevent/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="逐笔核销法计算 6 档账龄与项目回款率核心表",
    ),
    AuditEndpointSpec(
        key="ar_collection_attachments",
        name="收款单批量获取附件地址",
        module_group="l3_ar_ap",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/EFI/collection/batchGetAttachment",
        default_payload={"ids": []},
        notes="审计底稿银行回单附件归档关联键",
    ),
    # ==================== L3 固定资产（原缺失模块） ====================
    AuditEndpointSpec(
        key="fa_card_list",
        name="固定资产卡片列表查询",
        module_group="l3_fixed_asset",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/EFI/famain/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="固定资产台账，与总账 1601/1602 自动勾稽",
    ),
    AuditEndpointSpec(
        key="fa_depreciation_list",
        name="折旧清单列表查询",
        module_group="l3_fixed_asset",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/EFI/depreciationRecord/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="部门月度折旧额与总账折旧费用科目借方自动勾稽",
    ),
    AuditEndpointSpec(
        key="fa_change_list",
        name="固定资产变动列表查询",
        module_group="l3_fixed_asset",
        sync_layer="L3_monthly",
        method="POST",
        path="/yonbip/fi/fa/change/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="固定资产原值/部门/折旧方法变动审计留痕",
    ),
    # ==================== L3 管理会计 / 产品成本（原缺失模块） ====================
    AuditEndpointSpec(
        key="cost_center_list",
        name="成本中心查询",
        module_group="l3_product_cost",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/digitalModel/costcenter/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="管理会计成本中心主数据",
    ),
    AuditEndpointSpec(
        key="mfg_workhour_report_list",
        name="工时汇报列表查询",
        module_group="l3_product_cost",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/mfg/workhourreport/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="产品成本人工与制造费用分摊动因",
    ),
    AuditEndpointSpec(
        key="mfg_complete_report_list",
        name="完工报告列表查询",
        module_group="l3_product_cost",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/mfg/completereport/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="完工入库与在产结转勾稽",
    ),
    AuditEndpointSpec(
        key="mfg_subcontract_verify_list",
        name="委外核销单列表查询",
        module_group="l3_product_cost",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/mfg/subcontractverify/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="委外加工材料核销与项目/产品成本归集",
    ),
    # ==================== L2 项目云 / 项目成本（原缺失模块） ====================
    AuditEndpointSpec(
        key="prj_register_list",
        name="根据条件分页查询项目登记单",
        module_group="l2_project",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/pm/api/projectregistry/queryProjectRegistryByCondition",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="项目全生命周期起点",
    ),
    AuditEndpointSpec(
        key="prj_material_list",
        name="项目物资清单查询",
        module_group="l2_project",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/pm/projectmaterial/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="与 BOM 及材料出库自动比对超领/无 BOM 领料",
    ),
    AuditEndpointSpec(
        key="prj_other_expense_list",
        name="项目其他费用列表查询",
        module_group="l2_project",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/pm/projectexpense/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="项目直接费用归集",
    ),
    AuditEndpointSpec(
        key="prj_acceptance_list",
        name="通过验收日期分页查询项目终验列表",
        module_group="l2_project",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/pm/projectAcceptance/findByAcceptDate",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="终验日期 vs 销售发货/开票收入截止性审计",
    ),
    # ==================== L2 供应链补充（现存量日快照 + 盘点/其他出入库） ====================
    AuditEndpointSpec(
        key="scm_current_stock_v2",
        name="现存量查询 V2（每日 23:55 快照）",
        module_group="l2_scm_mfg",
        sync_layer="L1_daily",
        method="POST",
        path="/yonbip/scm/stock/QueryCurrentStocksByCondition",
        already_in_ironman=True,
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="现有 scm_current_stock 已接入；Phase 2 新增带 snapshot_date 主键的历史日快照表",
    ),
    AuditEndpointSpec(
        key="scm_other_in_list",
        name="其他入库列表查询",
        module_group="l2_scm_mfg",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/scm/othinrecord/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="全口径存货收发存公式必填项",
    ),
    AuditEndpointSpec(
        key="scm_other_out_list",
        name="其他出库列表查询",
        module_group="l2_scm_mfg",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/scm/othoutrecord/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="全口径存货收发存公式必填项",
    ),
    AuditEndpointSpec(
        key="scm_stock_diff_list",
        name="盘点差异单列表查询",
        module_group="l2_scm_mfg",
        sync_layer="L2_high_freq",
        method="POST",
        path="/yonbip/scm/checkdiff/list",
        default_payload={"pageIndex": 1, "pageSize": 10},
        notes="存货收发存账实核对盘盈盘亏项",
    ),
)

CATALOG_BY_KEY: dict[str, AuditEndpointSpec] = {spec.key: spec for spec in AUDIT_ENDPOINT_CATALOG}
