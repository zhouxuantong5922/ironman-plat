-- ============================================================================
-- Phase 2: ods_ys 原始镜像层（PostgreSQL 16）
-- 所有表均保留 raw_payload JSONB、source_api、synced_at，采用业务主键幂等 UPSERT
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS ods_ys;

-- 1. 总账科目余额表（严格按实测 28 字段 + period + tally + data_status）
--    实测口径：tally=0 仅含已记账(FINAL)；tally=1 含未记账(PROVISIONAL)
CREATE TABLE IF NOT EXISTS ods_ys.gl_subject_balance (
    accbook_id            VARCHAR(64)    NOT NULL,
    accbook_code          VARCHAR(64)    NOT NULL DEFAULT '0001',
    period                VARCHAR(7)     NOT NULL,
    accsubject_code       VARCHAR(64)    NOT NULL,
    accsubject_name       VARCHAR(256),
    currency_id           VARCHAR(64)    NOT NULL DEFAULT '',
    currency_name         VARCHAR(64),
    tally                 SMALLINT       NOT NULL DEFAULT 0,
    data_status           VARCHAR(16)    NOT NULL DEFAULT 'PROVISIONAL',
    -- 本币：1=期初, 2=本期, 3=期末, 4=本年累计
    opening_debit_local   NUMERIC(18, 4),
    opening_credit_local  NUMERIC(18, 4),
    period_debit_local    NUMERIC(18, 4),
    period_credit_local   NUMERIC(18, 4),
    ending_debit_local    NUMERIC(18, 4),
    ending_credit_local   NUMERIC(18, 4),
    ytd_debit_local       NUMERIC(18, 4),
    ytd_credit_local      NUMERIC(18, 4),
    -- 原币：oridebit1~4 / orgcredit1~4
    opening_debit_ori     NUMERIC(18, 4),
    opening_credit_ori    NUMERIC(18, 4),
    period_debit_ori      NUMERIC(18, 4),
    period_credit_ori     NUMERIC(18, 4),
    ending_debit_ori      NUMERIC(18, 4),
    ending_credit_ori     NUMERIC(18, 4),
    ytd_debit_ori         NUMERIC(18, 4),
    ytd_credit_ori        NUMERIC(18, 4),
    -- 数量：quantitydebit1~8（期初/本期/本年累计/期末 借贷对）
    opening_debit_qty     NUMERIC(18, 6),
    opening_credit_qty    NUMERIC(18, 6),
    period_debit_qty      NUMERIC(18, 6),
    period_credit_qty     NUMERIC(18, 6),
    ytd_debit_qty         NUMERIC(18, 6),
    ytd_credit_qty        NUMERIC(18, 6),
    ending_debit_qty      NUMERIC(18, 6),
    ending_credit_qty     NUMERIC(18, 6),
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_gl_subject_balance
        PRIMARY KEY (accbook_id, period, accsubject_code, currency_id, tally),
    CONSTRAINT ck_ods_gl_subject_balance_status
        CHECK (data_status IN ('PROVISIONAL', 'FINAL'))
);
CREATE INDEX IF NOT EXISTS ix_ods_gl_sb_period_code
    ON ods_ys.gl_subject_balance (period, accsubject_code);

-- 2. 存货事项分录过账情况（用于存货与总账勾稽差异定位）
CREATE TABLE IF NOT EXISTS ods_ys.inv_event_posting_status (
    accentity_id          VARCHAR(64)    NOT NULL,
    accentity_code        VARCHAR(64),
    accentity_name        VARCHAR(256),
    accbook_id            VARCHAR(64)    NOT NULL,
    accbook_code          VARCHAR(64),
    accpurpose_id         VARCHAR(64)    NOT NULL,
    period                VARCHAR(7)     NOT NULL,
    total_count           INTEGER        NOT NULL DEFAULT 0,
    no_generated_count    INTEGER        NOT NULL DEFAULT 0,
    un_generated_count    INTEGER        NOT NULL DEFAULT 0,
    in_generation_count   INTEGER        NOT NULL DEFAULT 0,
    success_count         INTEGER        NOT NULL DEFAULT 0,
    fail_count            INTEGER        NOT NULL DEFAULT 0,
    part_success_count    INTEGER        NOT NULL DEFAULT 0,
    pass_status           VARCHAR(16),
    data_status           VARCHAR(16)    NOT NULL DEFAULT 'PROVISIONAL',
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_inv_event_posting
        PRIMARY KEY (accbook_id, accpurpose_id, period)
);

-- 3. 存货关账月结状态门控表
CREATE TABLE IF NOT EXISTS ods_ys.inv_close_status (
    accentity_id          VARCHAR(64)    NOT NULL,
    accbook_id            VARCHAR(64)    NOT NULL,
    accpurpose_id         VARCHAR(64)    NOT NULL,
    period                VARCHAR(7)     NOT NULL,
    is_closed             BOOLEAN        NOT NULL DEFAULT false,
    data_status           VARCHAR(16)    NOT NULL DEFAULT 'PROVISIONAL',
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_inv_close_status
        PRIMARY KEY (accbook_id, accpurpose_id, period)
);

-- 4. 现存量 V2 每日 23:55 历史快照表（无历史期间游标，按 snapshot_date 落盘）
CREATE TABLE IF NOT EXISTS ods_ys.inv_current_stock_daily_snapshot (
    snapshot_date         DATE           NOT NULL,
    row_uid               VARCHAR(128)   NOT NULL,
    org_name              VARCHAR(256),
    warehouse_code        VARCHAR(128),
    warehouse_name        VARCHAR(256),
    material_code         VARCHAR(128),
    material_name         VARCHAR(256),
    project_code          VARCHAR(128),
    current_qty           NUMERIC(18, 6) NOT NULL DEFAULT 0,
    available_qty         NUMERIC(18, 6) NOT NULL DEFAULT 0,
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_inv_stock_daily_snap
        PRIMARY KEY (snapshot_date, row_uid)
);
CREATE INDEX IF NOT EXISTS ix_ods_inv_stock_snap_mat
    ON ods_ys.inv_current_stock_daily_snapshot (snapshot_date, material_code);

-- 5. 存货产品入库成本分配清单（月结锁 FINAL）
CREATE TABLE IF NOT EXISTS ods_ys.inv_product_in_alloc (
    row_uid               VARCHAR(128)   NOT NULL,
    accbook_id            VARCHAR(64)    NOT NULL,
    period                VARCHAR(7)     NOT NULL,
    product_code          VARCHAR(128),
    doc_code              VARCHAR(128),
    alloc_amount          NUMERIC(18, 4),
    data_status           VARCHAR(16)    NOT NULL DEFAULT 'PROVISIONAL',
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_inv_prod_in_alloc PRIMARY KEY (row_uid)
);

-- 6. 应收核销事务表（逐笔核销法计算 6 档账龄与回款率）
CREATE TABLE IF NOT EXISTS ods_ys.ar_writeoff_event (
    row_uid               VARCHAR(128)   NOT NULL,
    doc_code              VARCHAR(128),
    doc_date              DATE,
    period                VARCHAR(7),
    org_id                VARCHAR(64),
    customer_code         VARCHAR(128),
    customer_name         VARCHAR(256),
    project_code          VARCHAR(128),
    writeoff_amount       NUMERIC(18, 4),
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_ar_writeoff PRIMARY KEY (row_uid)
);
CREATE INDEX IF NOT EXISTS ix_ods_ar_writeoff_date
    ON ods_ys.ar_writeoff_event (doc_date, customer_code);

-- 7. 固定资产卡片台账（与总账 1601/1602 自动勾稽）
CREATE TABLE IF NOT EXISTS ods_ys.fa_card (
    row_uid               VARCHAR(128)   NOT NULL,
    asset_code            VARCHAR(128),
    asset_name            VARCHAR(256),
    org_id                VARCHAR(64),
    dept_name             VARCHAR(256),
    category_name         VARCHAR(256),
    original_value        NUMERIC(18, 4),
    accum_depreciation    NUMERIC(18, 4),
    net_value             NUMERIC(18, 4),
    start_use_date        DATE,
    status_name           VARCHAR(64),
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_fa_card PRIMARY KEY (row_uid)
);

-- 8. 固定资产折旧清单（部门月度折旧与总账折旧费用科目勾稽）
CREATE TABLE IF NOT EXISTS ods_ys.fa_depreciation (
    row_uid               VARCHAR(128)   NOT NULL,
    period                VARCHAR(7),
    asset_code            VARCHAR(128),
    asset_name            VARCHAR(256),
    org_id                VARCHAR(64),
    dept_name             VARCHAR(256),
    depreciation_amount   NUMERIC(18, 4),
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_fa_depreciation PRIMARY KEY (row_uid)
);
CREATE INDEX IF NOT EXISTS ix_ods_fa_dep_period
    ON ods_ys.fa_depreciation (period, dept_name);

-- 9. 项目登记单（项目全生命周期起点）
CREATE TABLE IF NOT EXISTS ods_ys.prj_register (
    row_uid               VARCHAR(128)   NOT NULL,
    project_code          VARCHAR(128),
    project_name          VARCHAR(256),
    org_id                VARCHAR(64),
    manager_name          VARCHAR(128),
    status_name           VARCHAR(64),
    start_date            DATE,
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_prj_register PRIMARY KEY (row_uid)
);
CREATE INDEX IF NOT EXISTS ix_ods_prj_reg_code
    ON ods_ys.prj_register (project_code);

-- 10. 项目终验单（收入截止性审计基线）
CREATE TABLE IF NOT EXISTS ods_ys.prj_acceptance (
    row_uid               VARCHAR(128)   NOT NULL,
    project_code          VARCHAR(128),
    doc_code              VARCHAR(128),
    accept_date           DATE,
    status_name           VARCHAR(64),
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_prj_acceptance PRIMARY KEY (row_uid)
);

-- 11. L0 期初锁定表（人工复核 locked=true 后禁止任何同步覆盖）
CREATE TABLE IF NOT EXISTS ods_ys.opening_balance_locked (
    opening_type          VARCHAR(32)    NOT NULL,
    row_uid               VARCHAR(128)   NOT NULL,
    org_id                VARCHAR(64),
    accbook_code          VARCHAR(64),
    period                VARCHAR(7),
    entity_code           VARCHAR(128),
    qty                   NUMERIC(18, 6),
    amount                NUMERIC(18, 4),
    locked                BOOLEAN        NOT NULL DEFAULT false,
    locked_by             VARCHAR(64),
    locked_at             TIMESTAMP,
    raw_payload           JSONB          NOT NULL DEFAULT '{}'::jsonb,
    source_api            VARCHAR(256)   NOT NULL,
    synced_at             TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_opening_balance PRIMARY KEY (opening_type, row_uid)
);

-- 12. 手工月结成本计算单归档表（坚持 YS 零二开，支撑产品成本还原闭环）
CREATE TABLE IF NOT EXISTS ods_ys.manual_monthly_cost_sheet (
    id                    VARCHAR(64)    NOT NULL,
    accbook_code          VARCHAR(64)    NOT NULL DEFAULT '0001',
    period                VARCHAR(7)     NOT NULL,
    product_code          VARCHAR(128)   NOT NULL,
    product_name          VARCHAR(256),
    opening_wip_amount    NUMERIC(18, 4) NOT NULL DEFAULT 0,
    period_input_amount   NUMERIC(18, 4) NOT NULL DEFAULT 0,
    ending_wip_amount     NUMERIC(18, 4) NOT NULL DEFAULT 0,
    completed_amount      NUMERIC(18, 4) NOT NULL DEFAULT 0,
    direct_material       NUMERIC(18, 4) NOT NULL DEFAULT 0,
    direct_labor          NUMERIC(18, 4) NOT NULL DEFAULT 0,
    mfg_overhead          NUMERIC(18, 4) NOT NULL DEFAULT 0,
    subcontract_fee       NUMERIC(18, 4) NOT NULL DEFAULT 0,
    data_status           VARCHAR(16)    NOT NULL DEFAULT 'FINAL',
    uploaded_by           VARCHAR(64),
    uploaded_at           TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ods_manual_cost_sheet PRIMARY KEY (id),
    CONSTRAINT uq_ods_manual_cost_period_prod UNIQUE (accbook_code, period, product_code)
);
