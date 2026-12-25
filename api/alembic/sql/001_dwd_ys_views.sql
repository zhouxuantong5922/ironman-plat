-- ============================================================================
-- Phase 2: dwd_ys 清洗关联宽表层（统一公共外键 + 自动识别总账末级科目）
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS dwd_ys;

-- 1. 清洗后的总账科目余额视图：自动按编码前缀判定 is_leaf，杜绝父子科目重复加总
CREATE OR REPLACE VIEW dwd_ys.v_gl_subject_balance_clean AS
SELECT
    b.accbook_id,
    b.accbook_code,
    b.period,
    b.accsubject_code,
    b.accsubject_name,
    b.currency_id,
    b.tally,
    b.data_status,
    NOT EXISTS (
        SELECT 1
        FROM ods_ys.gl_subject_balance c
        WHERE c.accbook_id = b.accbook_id
          AND c.period = b.period
          AND c.tally = b.tally
          AND c.currency_id = b.currency_id
          AND c.accsubject_code <> b.accsubject_code
          AND c.accsubject_code LIKE (b.accsubject_code || '%')
    ) AS is_leaf,
    COALESCE(b.opening_debit_local, 0)  AS opening_debit_local,
    COALESCE(b.opening_credit_local, 0) AS opening_credit_local,
    COALESCE(b.period_debit_local, 0)   AS period_debit_local,
    COALESCE(b.period_credit_local, 0)  AS period_credit_local,
    COALESCE(b.ending_debit_local, 0)   AS ending_debit_local,
    COALESCE(b.ending_credit_local, 0)  AS ending_credit_local,
    COALESCE(b.ytd_debit_local, 0)      AS ytd_debit_local,
    COALESCE(b.ytd_credit_local, 0)     AS ytd_credit_local,
    (COALESCE(b.ending_debit_local, 0) - COALESCE(b.ending_credit_local, 0)) AS ending_net_debit_local,
    b.synced_at
FROM ods_ys.gl_subject_balance b;

-- 2. 项目全生命周期清洗视图（关联登记单与终验单）
CREATE OR REPLACE VIEW dwd_ys.v_prj_lifecycle_clean AS
SELECT
    r.row_uid AS doc_id,
    r.org_id,
    r.project_code,
    r.project_name,
    r.manager_name,
    r.status_name,
    r.start_date,
    a.accept_date,
    a.doc_code AS acceptance_doc_code,
    r.synced_at
FROM ods_ys.prj_register r
LEFT JOIN LATERAL (
    SELECT accept_date, doc_code
    FROM ods_ys.prj_acceptance pa
    WHERE pa.project_code = r.project_code
    ORDER BY pa.accept_date DESC NULLS LAST
    LIMIT 1
) a ON true;
