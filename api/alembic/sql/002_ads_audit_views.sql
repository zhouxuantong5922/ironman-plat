-- ============================================================================
-- Phase 3: ads_audit 5 张 IPO 核心审计视图（非侵入衔接 public.sync_ys_records）
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS ads_audit;

-- 1. 项目全生命周期成本与毛利审计视图
CREATE OR REPLACE VIEW ads_audit.v_project_full_lifecycle_cost AS
WITH active_sync AS (
    SELECT
        unit_key,
        NULLIF(BTRIM(project_code), '') AS project_code,
        COALESCE(amount, 0)::numeric(18, 4) AS amount,
        COALESCE(qty, 0)::numeric(18, 6) AS qty
    FROM public.sync_ys_records
    WHERE is_mock = false
      AND COALESCE(status, '') <> 'DELETED'
      AND COALESCE(sync_status, 'active') = 'active'
      AND NULLIF(BTRIM(project_code), '') IS NOT NULL
),
biz_agg AS (
    SELECT
        project_code,
        SUM(CASE WHEN unit_key = 'sales_order'        THEN amount ELSE 0 END) AS sales_order_amount,
        SUM(CASE WHEN unit_key = 'sales_delivery'     THEN amount ELSE 0 END) AS sales_delivery_amount,
        SUM(CASE WHEN unit_key = 'sales_out'          THEN amount ELSE 0 END) AS sales_out_amount,
        SUM(CASE WHEN unit_key = 'sales_invoice'      THEN amount ELSE 0 END) AS sales_invoice_amount,
        SUM(CASE WHEN unit_key = 'scm_purchase_order' THEN amount ELSE 0 END) AS purchase_order_amount,
        SUM(CASE WHEN unit_key = 'scm_pur_in'         THEN amount ELSE 0 END) AS purchase_in_amount,
        SUM(CASE WHEN unit_key = 'scm_material_out'   THEN amount ELSE 0 END) AS material_out_amount,
        SUM(CASE WHEN unit_key = 'scm_product_in'     THEN amount ELSE 0 END) AS product_in_amount,
        SUM(CASE WHEN unit_key = 'fin_collection'     THEN amount ELSE 0 END) AS collection_amount,
        SUM(CASE WHEN unit_key = 'fin_payment'        THEN amount ELSE 0 END) AS payment_amount
    FROM active_sync
    GROUP BY project_code
),
ar_wo AS (
    SELECT
        NULLIF(BTRIM(project_code), '') AS project_code,
        SUM(COALESCE(writeoff_amount, 0))::numeric(18, 4) AS ar_writeoff_amount
    FROM ods_ys.ar_writeoff_event
    WHERE NULLIF(BTRIM(project_code), '') IS NOT NULL
    GROUP BY NULLIF(BTRIM(project_code), '')
),
all_projects AS (
    SELECT project_code FROM dwd_ys.v_prj_lifecycle_clean WHERE NULLIF(BTRIM(project_code), '') IS NOT NULL
    UNION
    SELECT project_code FROM biz_agg
    UNION
    SELECT project_code FROM ar_wo
)
SELECT
    ap.project_code,
    p.project_name,
    p.org_id,
    p.manager_name,
    p.status_name,
    p.start_date,
    p.accept_date,
    p.acceptance_doc_code,
    (p.project_code IS NOT NULL) AS in_prj_register,
    COALESCE(b.sales_order_amount, 0)     AS sales_order_amount,
    COALESCE(b.sales_delivery_amount, 0)  AS sales_delivery_amount,
    COALESCE(b.sales_out_amount, 0)       AS sales_out_amount,
    COALESCE(b.sales_invoice_amount, 0)   AS sales_invoice_amount,
    COALESCE(b.purchase_order_amount, 0)  AS purchase_order_amount,
    COALESCE(b.purchase_in_amount, 0)     AS purchase_in_amount,
    COALESCE(b.material_out_amount, 0)    AS material_out_amount,
    COALESCE(b.product_in_amount, 0)      AS product_in_amount,
    COALESCE(b.collection_amount, 0)      AS collection_amount,
    COALESCE(w.ar_writeoff_amount, 0)     AS ar_writeoff_amount,
    COALESCE(b.payment_amount, 0)         AS payment_amount,
    (
        GREATEST(COALESCE(b.sales_invoice_amount, 0), COALESCE(b.sales_out_amount, 0))
        - GREATEST(COALESCE(b.material_out_amount, 0), COALESCE(b.purchase_in_amount, 0))
    )::numeric(18, 4) AS gross_profit_est,
    CASE
        WHEN COALESCE(b.sales_invoice_amount, 0) > 0
        THEN ROUND(COALESCE(b.collection_amount, 0) / b.sales_invoice_amount, 4)
        ELSE NULL
    END AS collection_ratio,
    CASE
        WHEN COALESCE(b.sales_invoice_amount, 0) > 0 AND p.accept_date IS NULL THEN 'INVOICED_NO_ACCEPTANCE'
        WHEN p.accept_date IS NOT NULL AND COALESCE(b.sales_invoice_amount, 0) = 0 THEN 'ACCEPTED_NO_INVOICE'
        ELSE 'NORMAL'
    END AS cutoff_risk_flag
FROM all_projects ap
LEFT JOIN dwd_ys.v_prj_lifecycle_clean p ON p.project_code = ap.project_code
LEFT JOIN biz_agg b ON b.project_code = ap.project_code
LEFT JOIN ar_wo w ON w.project_code = ap.project_code;

-- 2. 产品月度成本还原与单位成本视图（衔接手工成本单 + 存货入库分配 + 业务入出库）
CREATE OR REPLACE VIEW ads_audit.v_product_cost_breakdown AS
WITH prod_in AS (
    SELECT
        LEFT(COALESCE(doc_date::text, ''), 7) AS period,
        NULLIF(BTRIM(material_code), '') AS product_code,
        MAX(material_name) AS product_name,
        SUM(COALESCE(qty, 0))::numeric(18, 6) AS completed_qty,
        SUM(COALESCE(amount, 0))::numeric(18, 4) AS erp_product_in_amount
    FROM public.sync_ys_records
    WHERE unit_key = 'scm_product_in'
      AND is_mock = false
      AND COALESCE(status, '') <> 'DELETED'
      AND COALESCE(sync_status, 'active') = 'active'
      AND LENGTH(COALESCE(doc_date::text, '')) >= 7
      AND NULLIF(BTRIM(material_code), '') IS NOT NULL
    GROUP BY LEFT(COALESCE(doc_date::text, ''), 7), NULLIF(BTRIM(material_code), '')
),
alloc_agg AS (
    SELECT
        period,
        NULLIF(BTRIM(product_code), '') AS product_code,
        SUM(COALESCE(alloc_amount, 0))::numeric(18, 4) AS inv_alloc_amount
    FROM ods_ys.inv_product_in_alloc
    WHERE NULLIF(BTRIM(product_code), '') IS NOT NULL
    GROUP BY period, NULLIF(BTRIM(product_code), '')
),
keys AS (
    SELECT period, product_code FROM ods_ys.manual_monthly_cost_sheet
    UNION
    SELECT period, product_code FROM prod_in
    UNION
    SELECT period, product_code FROM alloc_agg
)
SELECT
    k.period,
    k.product_code,
    COALESCE(m.product_name, p.product_name) AS product_name,
    COALESCE(p.completed_qty, 0) AS completed_qty,
    COALESCE(p.erp_product_in_amount, 0) AS erp_product_in_amount,
    COALESCE(a.inv_alloc_amount, 0) AS inv_alloc_amount,
    COALESCE(m.opening_wip_amount, 0) AS opening_wip_amount,
    COALESCE(m.period_input_amount, 0) AS period_input_amount,
    COALESCE(m.ending_wip_amount, 0) AS ending_wip_amount,
    COALESCE(m.completed_amount, 0) AS manual_completed_amount,
    COALESCE(m.direct_material, 0) AS direct_material,
    COALESCE(m.direct_labor, 0) AS direct_labor,
    COALESCE(m.mfg_overhead, 0) AS mfg_overhead,
    COALESCE(m.subcontract_fee, 0) AS subcontract_fee,
    (
        COALESCE(m.opening_wip_amount, 0)
        + COALESCE(m.period_input_amount, 0)
        - COALESCE(m.ending_wip_amount, 0)
        - COALESCE(m.completed_amount, 0)
    )::numeric(18, 4) AS wip_balance_diff,
    CASE
        WHEN COALESCE(p.completed_qty, 0) > 0
        THEN ROUND(
            COALESCE(NULLIF(m.completed_amount, 0), NULLIF(a.inv_alloc_amount, 0), p.erp_product_in_amount, 0)
            / p.completed_qty,
            4
        )
        ELSE NULL
    END AS unit_cost,
    CASE
        WHEN COALESCE(m.completed_amount, 0) > 0
        THEN ROUND(m.direct_material / m.completed_amount, 4)
        ELSE NULL
    END AS material_ratio
FROM keys k
LEFT JOIN ods_ys.manual_monthly_cost_sheet m
    ON m.period = k.period AND m.product_code = k.product_code
LEFT JOIN prod_in p
    ON p.period = k.period AND p.product_code = k.product_code
LEFT JOIN alloc_agg a
    ON a.period = k.period AND a.product_code = k.product_code;

-- 3. 存货收发存与总账 14xx 科目勾稽视图
CREATE OR REPLACE VIEW ads_audit.v_inventory_reconciliation AS
WITH gl_inv AS (
    SELECT
        period,
        tally,
        MAX(data_status) AS gl_data_status,
        SUM(CASE WHEN accsubject_code LIKE '1403%' THEN ending_net_debit_local ELSE 0 END) AS gl_1403_raw_material,
        SUM(CASE WHEN accsubject_code LIKE '1405%' THEN ending_net_debit_local ELSE 0 END) AS gl_1405_finished_goods,
        SUM(CASE WHEN accsubject_code LIKE '1406%' THEN ending_net_debit_local ELSE 0 END) AS gl_1406_goods_shipped,
        SUM(ending_net_debit_local) AS gl_14xx_total_ending
    FROM dwd_ys.v_gl_subject_balance_clean
    WHERE is_leaf = true
      AND accsubject_code LIKE '14%'
    GROUP BY period, tally
),
biz_inv AS (
    SELECT
        LEFT(COALESCE(doc_date::text, ''), 7) AS period,
        SUM(CASE WHEN unit_key = 'scm_pur_in'       THEN COALESCE(amount, 0) ELSE 0 END)::numeric(18, 4) AS pur_in_amount,
        SUM(CASE WHEN unit_key = 'scm_material_out' THEN COALESCE(amount, 0) ELSE 0 END)::numeric(18, 4) AS material_out_amount,
        SUM(CASE WHEN unit_key = 'scm_product_in'   THEN COALESCE(amount, 0) ELSE 0 END)::numeric(18, 4) AS product_in_amount,
        SUM(CASE WHEN unit_key = 'sales_out'        THEN COALESCE(amount, 0) ELSE 0 END)::numeric(18, 4) AS sales_out_amount
    FROM public.sync_ys_records
    WHERE unit_key IN ('scm_pur_in', 'scm_material_out', 'scm_product_in', 'sales_out')
      AND is_mock = false
      AND COALESCE(status, '') <> 'DELETED'
      AND COALESCE(sync_status, 'active') = 'active'
      AND LENGTH(COALESCE(doc_date::text, '')) >= 7
    GROUP BY LEFT(COALESCE(doc_date::text, ''), 7)
),
snap_agg AS (
    SELECT
        TO_CHAR(snapshot_date, 'YYYY-MM') AS period,
        MAX(snapshot_date) AS latest_snapshot_date,
        COUNT(*) FILTER (WHERE snapshot_date = max_dt.max_snap_dt) AS latest_snapshot_sku_rows,
        SUM(current_qty) FILTER (WHERE snapshot_date = max_dt.max_snap_dt) AS latest_snapshot_total_qty
    FROM ods_ys.inv_current_stock_daily_snapshot s
    JOIN (
        SELECT TO_CHAR(snapshot_date, 'YYYY-MM') AS p, MAX(snapshot_date) AS max_snap_dt
        FROM ods_ys.inv_current_stock_daily_snapshot
        GROUP BY TO_CHAR(snapshot_date, 'YYYY-MM')
    ) max_dt ON max_dt.p = TO_CHAR(s.snapshot_date, 'YYYY-MM')
    GROUP BY TO_CHAR(s.snapshot_date, 'YYYY-MM')
)
SELECT
    g.period,
    g.tally,
    g.gl_data_status,
    g.gl_1403_raw_material,
    g.gl_1405_finished_goods,
    g.gl_1406_goods_shipped,
    g.gl_14xx_total_ending,
    COALESCE(b.pur_in_amount, 0)       AS biz_pur_in_amount,
    COALESCE(b.material_out_amount, 0) AS biz_material_out_amount,
    COALESCE(b.product_in_amount, 0)   AS biz_product_in_amount,
    COALESCE(b.sales_out_amount, 0)    AS biz_sales_out_amount,
    p.total_count                      AS inv_event_total_count,
    p.success_count                    AS inv_event_success_count,
    p.no_generated_count               AS inv_event_no_generated_count,
    p.un_generated_count               AS inv_event_un_generated_count,
    p.fail_count                       AS inv_event_fail_count,
    p.pass_status                      AS inv_event_pass_status,
    COALESCE(c.is_closed, false)       AS inv_is_closed,
    s.latest_snapshot_date,
    COALESCE(s.latest_snapshot_sku_rows, 0)  AS latest_snapshot_sku_rows,
    COALESCE(s.latest_snapshot_total_qty, 0) AS latest_snapshot_total_qty
FROM gl_inv g
LEFT JOIN biz_inv b ON b.period = g.period
LEFT JOIN ods_ys.inv_event_posting_status p ON p.period = g.period
LEFT JOIN ods_ys.inv_close_status c ON c.period = g.period
LEFT JOIN snap_agg s ON s.period = g.period;

-- 4. 应收/应付 6 档账龄与核销回款视图
CREATE OR REPLACE VIEW ads_audit.v_ar_ap_aging_collection AS
WITH ar_ap_raw AS (
    SELECT
        COALESCE(NULLIF(BTRIM(partner_name), ''), 'UNKNOWN') AS partner_name,
        unit_key,
        CASE
            WHEN doc_date::text ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}'
            THEN SUBSTRING(doc_date::text FROM 1 FOR 10)::date
            ELSE NULL
        END AS biz_date,
        COALESCE(amount, 0)::numeric(18, 4) AS amount
    FROM public.sync_ys_records
    WHERE unit_key IN ('fin_ar_event', 'fin_collection', 'fin_ap_event', 'fin_payment')
      AND is_mock = false
      AND COALESCE(status, '') <> 'DELETED'
      AND COALESCE(sync_status, 'active') = 'active'
),
wo_agg AS (
    SELECT
        COALESCE(NULLIF(BTRIM(customer_name), ''), 'UNKNOWN') AS partner_name,
        SUM(COALESCE(writeoff_amount, 0))::numeric(18, 4) AS ar_writeoff_total,
        COUNT(*) AS ar_writeoff_count
    FROM ods_ys.ar_writeoff_event
    GROUP BY COALESCE(NULLIF(BTRIM(customer_name), ''), 'UNKNOWN')
),
agg AS (
    SELECT
        partner_name,
        SUM(CASE WHEN unit_key = 'fin_ar_event'   THEN amount ELSE 0 END) AS ar_total,
        SUM(CASE WHEN unit_key = 'fin_collection' THEN amount ELSE 0 END) AS collection_total,
        SUM(CASE WHEN unit_key = 'fin_ap_event'   THEN amount ELSE 0 END) AS ap_total,
        SUM(CASE WHEN unit_key = 'fin_payment'    THEN amount ELSE 0 END) AS payment_total,
        -- 应收 6 档账龄（按单据日期距今自然日）
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) <= 30 THEN amount ELSE 0 END) AS ar_age_0_30d,
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) BETWEEN 31 AND 90 THEN amount ELSE 0 END) AS ar_age_31_90d,
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) BETWEEN 91 AND 180 THEN amount ELSE 0 END) AS ar_age_91_180d,
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) BETWEEN 181 AND 365 THEN amount ELSE 0 END) AS ar_age_181_365d,
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) BETWEEN 366 AND 730 THEN amount ELSE 0 END) AS ar_age_1_2y,
        SUM(CASE WHEN unit_key = 'fin_ar_event' AND biz_date IS NOT NULL AND (CURRENT_DATE - biz_date) > 730 THEN amount ELSE 0 END) AS ar_age_over_2y
    FROM ar_ap_raw
    GROUP BY partner_name
)
SELECT
    COALESCE(a.partner_name, w.partner_name) AS partner_name,
    COALESCE(a.ar_total, 0)                  AS ar_total,
    COALESCE(a.collection_total, 0)          AS collection_total,
    COALESCE(w.ar_writeoff_total, 0)         AS ar_writeoff_total,
    COALESCE(w.ar_writeoff_count, 0)         AS ar_writeoff_count,
    (COALESCE(a.ar_total, 0) - COALESCE(a.collection_total, 0))::numeric(18, 4) AS ar_open_est,
    CASE
        WHEN COALESCE(a.ar_total, 0) > 0
        THEN ROUND(COALESCE(a.collection_total, 0) / a.ar_total, 4)
        ELSE NULL
    END AS ar_collection_rate,
    COALESCE(a.ar_age_0_30d, 0)     AS ar_age_0_30d,
    COALESCE(a.ar_age_31_90d, 0)    AS ar_age_31_90d,
    COALESCE(a.ar_age_91_180d, 0)   AS ar_age_91_180d,
    COALESCE(a.ar_age_181_365d, 0)  AS ar_age_181_365d,
    COALESCE(a.ar_age_1_2y, 0)      AS ar_age_1_2y,
    COALESCE(a.ar_age_over_2y, 0)   AS ar_age_over_2y,
    COALESCE(a.ap_total, 0)         AS ap_total,
    COALESCE(a.payment_total, 0)    AS payment_total,
    (COALESCE(a.ap_total, 0) - COALESCE(a.payment_total, 0))::numeric(18, 4) AS ap_open_est
FROM agg a
FULL OUTER JOIN wo_agg w ON w.partner_name = a.partner_name;

-- 5. 固定资产(1601/1602) 与 无形资产(1701/1702) 卡片台账双口径总账勾稽视图
CREATE OR REPLACE VIEW ads_audit.v_fixed_asset_depreciation AS
WITH card_tot AS (
    SELECT
        COUNT(*) FILTER (WHERE COALESCE(category_name, '') NOT LIKE '无形资产%') AS card_count,
        COALESCE(SUM(original_value) FILTER (WHERE COALESCE(category_name, '') NOT LIKE '无形资产%'), 0)::numeric(18, 4)     AS card_original_total,
        COALESCE(SUM(accum_depreciation) FILTER (WHERE COALESCE(category_name, '') NOT LIKE '无形资产%'), 0)::numeric(18, 4) AS card_accum_dep_total,
        COALESCE(SUM(net_value) FILTER (WHERE COALESCE(category_name, '') NOT LIKE '无形资产%'), 0)::numeric(18, 4)          AS card_net_value_total,
        COUNT(*) FILTER (WHERE COALESCE(category_name, '') LIKE '无形资产%') AS intangible_card_count,
        COALESCE(SUM(original_value) FILTER (WHERE COALESCE(category_name, '') LIKE '无形资产%'), 0)::numeric(18, 4)         AS intangible_original_total,
        COALESCE(SUM(accum_depreciation) FILTER (WHERE COALESCE(category_name, '') LIKE '无形资产%'), 0)::numeric(18, 4)     AS intangible_accum_amort_total
    FROM ods_ys.fa_card
),
dep_by_period AS (
    SELECT
        period,
        COUNT(*) FILTER (WHERE COALESCE(raw_payload ->> 'becategorycode_name', '') NOT LIKE '无形资产%') AS dep_record_count,
        COALESCE(SUM(depreciation_amount) FILTER (WHERE COALESCE(raw_payload ->> 'becategorycode_name', '') NOT LIKE '无形资产%'), 0)::numeric(18, 4) AS period_depreciation_total,
        COALESCE(SUM(depreciation_amount) FILTER (WHERE COALESCE(raw_payload ->> 'becategorycode_name', '') LIKE '无形资产%'), 0)::numeric(18, 4)     AS period_intangible_amort_total
    FROM ods_ys.fa_depreciation
    WHERE NULLIF(BTRIM(period), '') IS NOT NULL
    GROUP BY period
),
gl_fa AS (
    SELECT
        period,
        tally,
        MAX(data_status) AS gl_data_status,
        SUM(CASE WHEN accsubject_code LIKE '1601%' THEN ending_net_debit_local ELSE 0 END)       AS gl_1601_original,
        SUM(CASE WHEN accsubject_code LIKE '1602%' THEN (-1 * ending_net_debit_local) ELSE 0 END) AS gl_1602_accum_dep,
        SUM(CASE WHEN accsubject_code LIKE '1602%' THEN period_credit_local ELSE 0 END)           AS gl_1602_period_dep,
        SUM(CASE WHEN accsubject_code LIKE '1701%' THEN ending_net_debit_local ELSE 0 END)       AS gl_1701_intangible,
        SUM(CASE WHEN accsubject_code LIKE '1702%' THEN (-1 * ending_net_debit_local) ELSE 0 END) AS gl_1702_accum_amort,
        SUM(CASE WHEN accsubject_code LIKE '1702%' THEN period_credit_local ELSE 0 END)           AS gl_1702_period_amort
    FROM dwd_ys.v_gl_subject_balance_clean
    WHERE is_leaf = true
      AND (
          accsubject_code LIKE '1601%' OR accsubject_code LIKE '1602%'
          OR accsubject_code LIKE '1701%' OR accsubject_code LIKE '1702%'
      )
    GROUP BY period, tally
)
SELECT
    g.period,
    g.tally,
    g.gl_data_status,
    c.card_count,
    c.card_original_total,
    g.gl_1601_original,
    (c.card_original_total - g.gl_1601_original)::numeric(18, 4) AS original_value_diff,
    c.card_accum_dep_total,
    g.gl_1602_accum_dep,
    (c.card_accum_dep_total - g.gl_1602_accum_dep)::numeric(18, 4) AS accum_dep_diff,
    c.card_net_value_total,
    COALESCE(d.dep_record_count, 0) AS dep_record_count,
    COALESCE(d.period_depreciation_total, 0) AS fa_period_depreciation,
    g.gl_1602_period_dep,
    (COALESCE(d.period_depreciation_total, 0) - g.gl_1602_period_dep)::numeric(18, 4) AS period_dep_diff,
    c.intangible_card_count,
    c.intangible_original_total,
    g.gl_1701_intangible,
    (c.intangible_original_total - g.gl_1701_intangible)::numeric(18, 4) AS intangible_orig_diff,
    c.intangible_accum_amort_total,
    g.gl_1702_accum_amort,
    (c.intangible_accum_amort_total - g.gl_1702_accum_amort)::numeric(18, 4) AS intangible_amort_diff,
    COALESCE(d.period_intangible_amort_total, 0) AS fa_period_intangible_amort,
    g.gl_1702_period_amort
FROM gl_fa g
CROSS JOIN card_tot c
LEFT JOIN dep_by_period d ON d.period = g.period;
