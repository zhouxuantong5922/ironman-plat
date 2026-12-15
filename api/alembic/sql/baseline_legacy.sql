--
-- PostgreSQL database dump
--


-- Dumped from database version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
-- Dumped by pg_dump version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: cockpit_ar_actions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cockpit_ar_actions (
    id character varying(160) NOT NULL,
    ledger_id character varying(160) NOT NULL,
    ar_doc_code character varying(64) NOT NULL,
    action_type character varying(32) NOT NULL,
    promised_date character varying(16),
    note text,
    operator_id character varying(64),
    operator_name character varying(64),
    created_at timestamp(3) without time zone NOT NULL
);


--
-- Name: cockpit_ar_ledgers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cockpit_ar_ledgers (
    id character varying(160) NOT NULL,
    ar_doc_code character varying(64) NOT NULL,
    order_no character varying(64),
    invoice_no character varying(64),
    project_code character varying(64),
    project_name character varying(255),
    customer_code character varying(64),
    customer_name character varying(255) NOT NULL,
    customer_contact character varying(64),
    customer_phone character varying(32),
    customer_email character varying(128),
    sales_dept character varying(128),
    sales_person character varying(64),
    assignee_user_id character varying(64),
    stage_label character varying(64),
    due_date character varying(16) NOT NULL,
    overdue_days integer DEFAULT 0 NOT NULL,
    contract_amt real DEFAULT '0'::real NOT NULL,
    invoiced_amt real DEFAULT '0'::real NOT NULL,
    received_amt real DEFAULT '0'::real NOT NULL,
    unpaid_amt real DEFAULT '0'::real NOT NULL,
    risk_pool character varying(32) NOT NULL,
    is_warranty boolean DEFAULT false NOT NULL,
    is_disputed boolean DEFAULT false NOT NULL,
    promised_date character varying(16),
    remind_count integer DEFAULT 0 NOT NULL,
    last_reminded_at timestamp(3) without time zone,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: cockpit_order_gross_margins; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cockpit_order_gross_margins (
    id character varying(160) NOT NULL,
    order_no character varying(64) NOT NULL,
    order_line_id character varying(96) NOT NULL,
    project_code character varying(64),
    project_name character varying(255),
    sales_type character varying(64) NOT NULL,
    sales_dept character varying(128),
    sales_person character varying(64),
    customer_code character varying(64),
    customer_name character varying(255),
    material_code character varying(64) NOT NULL,
    material_name character varying(255),
    order_date character varying(16) NOT NULL,
    acct_period character varying(16),
    order_status character varying(32) NOT NULL,
    is_closed_period boolean DEFAULT false NOT NULL,
    has_bom boolean DEFAULT false NOT NULL,
    cost_basis character varying(32) NOT NULL,
    order_qty real DEFAULT '0'::real NOT NULL,
    delivered_qty real DEFAULT '0'::real NOT NULL,
    orig_currency character varying(16) DEFAULT 'CNY'::character varying NOT NULL,
    exchange_rate real DEFAULT '1'::real NOT NULL,
    order_excl_tax_amt real DEFAULT '0'::real NOT NULL,
    realized_excl_tax_amt real DEFAULT '0'::real NOT NULL,
    est_bom_mat_cost real DEFAULT '0'::real NOT NULL,
    dyn_mrp_mat_cost real DEFAULT '0'::real NOT NULL,
    moq_idle_risk_cost real DEFAULT '0'::real NOT NULL,
    act_mat_cost real DEFAULT '0'::real NOT NULL,
    act_labor_mfg_cost real DEFAULT '0'::real NOT NULL,
    act_outsource_fee real DEFAULT '0'::real NOT NULL,
    act_project_direct_fee real DEFAULT '0'::real NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: fde_dev_tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fde_dev_tasks (
    id character varying(64) NOT NULL,
    code character varying(64) NOT NULL,
    title character varying(200) NOT NULL,
    target_domain character varying(64) NOT NULL,
    spec_summary text NOT NULL,
    repo_url character varying(512),
    base_branch character varying(128) NOT NULL,
    branch_name character varying(128) NOT NULL,
    status character varying(32) NOT NULL,
    latest_run_id character varying(64),
    assigned_agent_id character varying(128),
    report_summary text,
    owner_id character varying(64),
    created_by_id character varying(64) NOT NULL,
    created_at timestamp(3) without time zone NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mrp_bom_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mrp_bom_snapshots (
    id character varying(64) NOT NULL,
    snapshot_code character varying(128) NOT NULL,
    project_code character varying(128),
    sales_order_code character varying(128),
    parent_material_code character varying(128) NOT NULL,
    parent_material_name character varying(255),
    version_label character varying(64) NOT NULL,
    source_type character varying(32) NOT NULL,
    lines_json text NOT NULL,
    line_count integer DEFAULT 0 NOT NULL,
    total_estimated_cost real DEFAULT '0'::real NOT NULL,
    notes text,
    created_by character varying(128),
    created_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mrp_material_policies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mrp_material_policies (
    id character varying(64) NOT NULL,
    material_code character varying(128) NOT NULL,
    material_name character varying(255),
    is_dedicated boolean DEFAULT false NOT NULL,
    moq real DEFAULT '1'::real NOT NULL,
    mpq real DEFAULT '1'::real NOT NULL,
    safety_stock real DEFAULT '0'::real NOT NULL,
    lead_time_days integer DEFAULT 7 NOT NULL,
    default_unit_price real DEFAULT '0'::real NOT NULL,
    obsolescence_rate real DEFAULT '1'::real NOT NULL,
    notes text,
    updated_by character varying(128),
    created_at timestamp(3) without time zone NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mrp_project_margins; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mrp_project_margins (
    id character varying(160) NOT NULL,
    target_key character varying(160) NOT NULL,
    project_code character varying(128),
    project_name character varying(255),
    in_master_project boolean DEFAULT false NOT NULL,
    has_sales_order boolean DEFAULT false NOT NULL,
    has_bom boolean DEFAULT false NOT NULL,
    has_material_out boolean DEFAULT false NOT NULL,
    is_obsolete boolean DEFAULT false NOT NULL,
    is_archived boolean DEFAULT false NOT NULL,
    archived_at timestamp(3) without time zone,
    archive_note character varying(255),
    project_status character varying(32) NOT NULL,
    customer_name character varying(255),
    sales_order_codes_json text NOT NULL,
    earliest_order_date character varying(32),
    latest_order_date character varying(32),
    delivery_progress_pct real DEFAULT '0'::real NOT NULL,
    order_line_count integer DEFAULT 0 NOT NULL,
    bom_line_count integer DEFAULT 0 NOT NULL,
    revenue_with_tax real DEFAULT '0'::real NOT NULL,
    revenue_ex_tax real DEFAULT '0'::real NOT NULL,
    stage1_mat_cost real DEFAULT '0'::real NOT NULL,
    stage1_source character varying(24) NOT NULL,
    stage2_book_mat_cost real DEFAULT '0'::real NOT NULL,
    stage2_obs_cost real DEFAULT '0'::real NOT NULL,
    stage3_actual_mat_cost real DEFAULT '0'::real NOT NULL,
    stage3_subcontract_cost real DEFAULT '0'::real NOT NULL,
    computed_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mrp_simulation_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mrp_simulation_runs (
    id character varying(64) NOT NULL,
    run_code character varying(128) NOT NULL,
    title character varying(255) NOT NULL,
    demand_scope character varying(32) NOT NULL,
    target_code character varying(128),
    margin_redline_pct real DEFAULT '18'::real NOT NULL,
    labor_overhead_pct real DEFAULT '8'::real NOT NULL,
    freight_amount real DEFAULT '0'::real NOT NULL,
    total_demand_lines integer DEFAULT 0 NOT NULL,
    shortage_items_count integer DEFAULT 0 NOT NULL,
    total_purchase_amount real DEFAULT '0'::real NOT NULL,
    total_obsolescence_cost real DEFAULT '0'::real NOT NULL,
    stage1_margin_pct real,
    stage2_book_margin_pct real,
    stage2_risk_margin_pct real,
    stage3_actual_margin_pct real,
    summary_json text NOT NULL,
    purchase_suggestions_json text NOT NULL,
    margin_breakdown_json text NOT NULL,
    created_by character varying(128),
    created_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mrp_soft_reservations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mrp_soft_reservations (
    id character varying(64) NOT NULL,
    reservation_code character varying(128) NOT NULL,
    project_code character varying(128),
    sales_order_code character varying(128),
    material_code character varying(128) NOT NULL,
    material_name character varying(255),
    reserved_qty real DEFAULT '0'::real NOT NULL,
    priority integer DEFAULT 100 NOT NULL,
    status character varying(24) DEFAULT 'active'::character varying NOT NULL,
    notes text,
    created_by character varying(128),
    created_at timestamp(3) without time zone NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: mutation_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mutation_receipts (
    id character varying(64) NOT NULL,
    digest character varying(64) NOT NULL,
    result json,
    expires_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_anomalies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_anomalies (
    id character varying(64) NOT NULL,
    fingerprint character varying(190) NOT NULL,
    rule_code character varying(64) NOT NULL,
    severity character varying(16) NOT NULL,
    domain_group character varying(32) NOT NULL,
    unit_key character varying(64) NOT NULL,
    unit_title character varying(128) NOT NULL,
    doc_code character varying(128),
    project_code character varying(128),
    title character varying(255) NOT NULL,
    detail text NOT NULL,
    upstream_impact text NOT NULL,
    downstream_impact text NOT NULL,
    owner_role character varying(32) NOT NULL,
    owner_name character varying(100),
    assignee_user_id character varying(64),
    assignee_user_name character varying(128),
    notification_status character varying(32) NOT NULL,
    notified_at timestamp(3) without time zone,
    status character varying(32) NOT NULL,
    detected_at timestamp(3) without time zone NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_backfill_jobs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_backfill_jobs (
    id character varying(64) NOT NULL,
    status character varying(32) NOT NULL,
    mode character varying(32) NOT NULL,
    scope character varying(32) NOT NULL,
    round integer DEFAULT 0 NOT NULL,
    pages_per_cycle integer DEFAULT 5 NOT NULL,
    current_unit_key character varying(64),
    current_unit_title character varying(128),
    total_fetched integer DEFAULT 0 NOT NULL,
    total_inserted integer DEFAULT 0 NOT NULL,
    total_updated integer DEFAULT 0 NOT NULL,
    total_skipped_rows integer DEFAULT 0 NOT NULL,
    message text NOT NULL,
    snapshot_json text NOT NULL,
    heartbeat_at timestamp(3) without time zone NOT NULL,
    started_at timestamp(3) without time zone NOT NULL,
    finished_at timestamp(3) without time zone,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_cost_ledgers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_cost_ledgers (
    id character varying(64) NOT NULL,
    ledger_no character varying(64) NOT NULL,
    project_code character varying(64) NOT NULL,
    contract_no character varying(64),
    cost_type character varying(32) NOT NULL,
    period character varying(32) NOT NULL,
    amount numeric(18,2) NOT NULL,
    hours numeric(10,2),
    description character varying(255),
    synced_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_logs (
    id character varying(64) NOT NULL,
    batch_no character varying(64) NOT NULL,
    domain character varying(64) NOT NULL,
    mode character varying(32) NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    record_count integer NOT NULL,
    duration_ms integer NOT NULL,
    status character varying(32) NOT NULL,
    message text,
    operator_id character varying(64),
    created_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_org_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_org_members (
    id character varying(64) NOT NULL,
    ys_member_key character varying(128) NOT NULL,
    staff_code character varying(64),
    name character varying(100) NOT NULL,
    dept_name character varying(160),
    org_name character varying(200),
    email character varying(160),
    mobile character varying(64),
    ys_role_names text,
    business_role character varying(32) NOT NULL,
    nocobase_user_id character varying(64),
    nocobase_user_name character varying(128),
    notify_enabled boolean NOT NULL,
    is_mock boolean NOT NULL,
    synced_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_purchase_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_purchase_orders (
    id character varying(64) NOT NULL,
    order_no character varying(64) NOT NULL,
    project_code character varying(64) NOT NULL,
    supplier_name character varying(200) NOT NULL,
    material_summary character varying(255) NOT NULL,
    order_amount numeric(18,2) NOT NULL,
    historical_avg_amount numeric(18,2),
    budget_limit numeric(18,2),
    paid_amount numeric(18,2) NOT NULL,
    expected_delivery_date timestamp(3) without time zone,
    over_budget_flag boolean NOT NULL,
    synced_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_records (
    id character varying(64) NOT NULL,
    domain_group character varying(32) NOT NULL,
    unit_key character varying(64) NOT NULL,
    row_uid character varying(160) NOT NULL,
    doc_id character varying(128),
    line_id character varying(128),
    doc_code character varying(128) NOT NULL,
    doc_date character varying(32),
    pubts character varying(32),
    status character varying(64),
    org_name character varying(200),
    partner_name character varying(200),
    project_code character varying(128),
    owner_name character varying(100),
    material_code character varying(128),
    material_name character varying(255),
    qty numeric(18,4) NOT NULL,
    amount numeric(18,2) NOT NULL,
    is_mock boolean NOT NULL,
    raw_payload text,
    synced_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_sales_contracts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_sales_contracts (
    id character varying(64) NOT NULL,
    contract_no character varying(64) NOT NULL,
    project_code character varying(64) NOT NULL,
    customer_name character varying(200) NOT NULL,
    title character varying(255) NOT NULL,
    total_amount numeric(18,2) NOT NULL,
    invoiced_amount numeric(18,2) NOT NULL,
    received_amount numeric(18,2) NOT NULL,
    next_receivable_date timestamp(3) without time zone,
    owner_name character varying(100),
    risk_level character varying(32) NOT NULL,
    synced_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_settings (
    id character varying(64) NOT NULL,
    dev_open_api_enabled boolean NOT NULL,
    sync_source character varying(32) NOT NULL,
    qps_limit integer NOT NULL,
    max_pages_per_run integer NOT NULL,
    page_size integer NOT NULL,
    auto_notify_on_anomaly boolean NOT NULL,
    updated_by character varying(64),
    updated_at timestamp(3) without time zone NOT NULL,
    auto_sync_enabled boolean DEFAULT false NOT NULL,
    default_interval_minutes integer DEFAULT 60 NOT NULL
);


--
-- Name: sync_ys_unit_configs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_unit_configs (
    id character varying(64) NOT NULL,
    auto_sync_enabled boolean NOT NULL,
    interval_minutes integer NOT NULL,
    backfill_next_page integer NOT NULL,
    backfill_done boolean NOT NULL,
    backfill_started_at character varying(32),
    remote_total integer,
    visible_columns text,
    extra_params text,
    last_run_message text,
    last_run_at timestamp(3) without time zone,
    next_run_at timestamp(3) without time zone,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: sync_ys_watermarks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sync_ys_watermarks (
    id character varying(64) NOT NULL,
    domain character varying(64) NOT NULL,
    domain_title character varying(128) NOT NULL,
    sync_mode character varying(32) NOT NULL,
    cursor character varying(128),
    last_synced_at timestamp(3) without time zone,
    status character varying(32) NOT NULL,
    record_count integer NOT NULL,
    last_error text,
    created_at timestamp(3) without time zone NOT NULL,
    updated_at timestamp(3) without time zone NOT NULL
);


--
-- Name: cockpit_ar_actions pk_cockpit_ar_actions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cockpit_ar_actions
    ADD CONSTRAINT pk_cockpit_ar_actions PRIMARY KEY (id);


--
-- Name: cockpit_ar_ledgers pk_cockpit_ar_ledgers; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cockpit_ar_ledgers
    ADD CONSTRAINT pk_cockpit_ar_ledgers PRIMARY KEY (id);


--
-- Name: cockpit_order_gross_margins pk_cockpit_order_gross_margins; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cockpit_order_gross_margins
    ADD CONSTRAINT pk_cockpit_order_gross_margins PRIMARY KEY (id);


--
-- Name: fde_dev_tasks pk_fde_dev_tasks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fde_dev_tasks
    ADD CONSTRAINT pk_fde_dev_tasks PRIMARY KEY (id);


--
-- Name: mrp_bom_snapshots pk_mrp_bom_snapshots; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_bom_snapshots
    ADD CONSTRAINT pk_mrp_bom_snapshots PRIMARY KEY (id);


--
-- Name: mrp_material_policies pk_mrp_material_policies; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_material_policies
    ADD CONSTRAINT pk_mrp_material_policies PRIMARY KEY (id);


--
-- Name: mrp_project_margins pk_mrp_project_margins; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_project_margins
    ADD CONSTRAINT pk_mrp_project_margins PRIMARY KEY (id);


--
-- Name: mrp_simulation_runs pk_mrp_simulation_runs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_simulation_runs
    ADD CONSTRAINT pk_mrp_simulation_runs PRIMARY KEY (id);


--
-- Name: mrp_soft_reservations pk_mrp_soft_reservations; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_soft_reservations
    ADD CONSTRAINT pk_mrp_soft_reservations PRIMARY KEY (id);


--
-- Name: mutation_receipts pk_mutation_receipts; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mutation_receipts
    ADD CONSTRAINT pk_mutation_receipts PRIMARY KEY (id);


--
-- Name: sync_ys_anomalies pk_sync_ys_anomalies; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_anomalies
    ADD CONSTRAINT pk_sync_ys_anomalies PRIMARY KEY (id);


--
-- Name: sync_ys_backfill_jobs pk_sync_ys_backfill_jobs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_backfill_jobs
    ADD CONSTRAINT pk_sync_ys_backfill_jobs PRIMARY KEY (id);


--
-- Name: sync_ys_cost_ledgers pk_sync_ys_cost_ledgers; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_cost_ledgers
    ADD CONSTRAINT pk_sync_ys_cost_ledgers PRIMARY KEY (id);


--
-- Name: sync_ys_logs pk_sync_ys_logs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_logs
    ADD CONSTRAINT pk_sync_ys_logs PRIMARY KEY (id);


--
-- Name: sync_ys_org_members pk_sync_ys_org_members; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_org_members
    ADD CONSTRAINT pk_sync_ys_org_members PRIMARY KEY (id);


--
-- Name: sync_ys_purchase_orders pk_sync_ys_purchase_orders; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_purchase_orders
    ADD CONSTRAINT pk_sync_ys_purchase_orders PRIMARY KEY (id);


--
-- Name: sync_ys_records pk_sync_ys_records; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_records
    ADD CONSTRAINT pk_sync_ys_records PRIMARY KEY (id);


--
-- Name: sync_ys_sales_contracts pk_sync_ys_sales_contracts; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_sales_contracts
    ADD CONSTRAINT pk_sync_ys_sales_contracts PRIMARY KEY (id);


--
-- Name: sync_ys_settings pk_sync_ys_settings; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_settings
    ADD CONSTRAINT pk_sync_ys_settings PRIMARY KEY (id);


--
-- Name: sync_ys_unit_configs pk_sync_ys_unit_configs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_unit_configs
    ADD CONSTRAINT pk_sync_ys_unit_configs PRIMARY KEY (id);


--
-- Name: sync_ys_watermarks pk_sync_ys_watermarks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_watermarks
    ADD CONSTRAINT pk_sync_ys_watermarks PRIMARY KEY (id);


--
-- Name: cockpit_ar_ledgers uq_cockpit_ar_doc_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cockpit_ar_ledgers
    ADD CONSTRAINT uq_cockpit_ar_doc_code UNIQUE (ar_doc_code);


--
-- Name: cockpit_order_gross_margins uq_cockpit_gm_order_line; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cockpit_order_gross_margins
    ADD CONSTRAINT uq_cockpit_gm_order_line UNIQUE (order_no, order_line_id);


--
-- Name: fde_dev_tasks uq_fde_dev_tasks_branch; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fde_dev_tasks
    ADD CONSTRAINT uq_fde_dev_tasks_branch UNIQUE (branch_name);


--
-- Name: fde_dev_tasks uq_fde_dev_tasks_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fde_dev_tasks
    ADD CONSTRAINT uq_fde_dev_tasks_code UNIQUE (code);


--
-- Name: mrp_bom_snapshots uq_mrp_bom_snapshots_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_bom_snapshots
    ADD CONSTRAINT uq_mrp_bom_snapshots_code UNIQUE (snapshot_code);


--
-- Name: mrp_material_policies uq_mrp_material_policies_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_material_policies
    ADD CONSTRAINT uq_mrp_material_policies_code UNIQUE (material_code);


--
-- Name: mrp_project_margins uq_mrp_project_margins_target; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_project_margins
    ADD CONSTRAINT uq_mrp_project_margins_target UNIQUE (target_key);


--
-- Name: mrp_simulation_runs uq_mrp_simulation_runs_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_simulation_runs
    ADD CONSTRAINT uq_mrp_simulation_runs_code UNIQUE (run_code);


--
-- Name: mrp_soft_reservations uq_mrp_soft_reservations_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mrp_soft_reservations
    ADD CONSTRAINT uq_mrp_soft_reservations_code UNIQUE (reservation_code);


--
-- Name: sync_ys_anomalies uq_sync_ys_anomalies_fp; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_anomalies
    ADD CONSTRAINT uq_sync_ys_anomalies_fp UNIQUE (fingerprint);


--
-- Name: sync_ys_cost_ledgers uq_sync_ys_cost_ledger_no; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_cost_ledgers
    ADD CONSTRAINT uq_sync_ys_cost_ledger_no UNIQUE (ledger_no);


--
-- Name: sync_ys_logs uq_sync_ys_logs_batch_no; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_logs
    ADD CONSTRAINT uq_sync_ys_logs_batch_no UNIQUE (batch_no);


--
-- Name: sync_ys_logs uq_sync_ys_logs_idem; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_logs
    ADD CONSTRAINT uq_sync_ys_logs_idem UNIQUE (idempotency_key);


--
-- Name: sync_ys_org_members uq_sync_ys_org_member_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_org_members
    ADD CONSTRAINT uq_sync_ys_org_member_key UNIQUE (ys_member_key);


--
-- Name: sync_ys_purchase_orders uq_sync_ys_po_order_no; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_purchase_orders
    ADD CONSTRAINT uq_sync_ys_po_order_no UNIQUE (order_no);


--
-- Name: sync_ys_records uq_sync_ys_records_unit_uid; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_records
    ADD CONSTRAINT uq_sync_ys_records_unit_uid UNIQUE (unit_key, row_uid);


--
-- Name: sync_ys_sales_contracts uq_sync_ys_sales_contract_no; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_sales_contracts
    ADD CONSTRAINT uq_sync_ys_sales_contract_no UNIQUE (contract_no);


--
-- Name: sync_ys_watermarks uq_sync_ys_watermarks_domain; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sync_ys_watermarks
    ADD CONSTRAINT uq_sync_ys_watermarks_domain UNIQUE (domain);


--
-- Name: idx_cockpit_ar_actions_doc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_ar_actions_doc ON public.cockpit_ar_actions USING btree (ar_doc_code);


--
-- Name: idx_cockpit_ar_actions_ledger; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_ar_actions_ledger ON public.cockpit_ar_actions USING btree (ledger_id);


--
-- Name: idx_cockpit_ar_due_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_ar_due_date ON public.cockpit_ar_ledgers USING btree (due_date);


--
-- Name: idx_cockpit_ar_risk_pool; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_ar_risk_pool ON public.cockpit_ar_ledgers USING btree (risk_pool);


--
-- Name: idx_cockpit_ar_sales_person; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_ar_sales_person ON public.cockpit_ar_ledgers USING btree (sales_person);


--
-- Name: idx_cockpit_gm_acct_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_gm_acct_period ON public.cockpit_order_gross_margins USING btree (acct_period);


--
-- Name: idx_cockpit_gm_order_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_gm_order_date ON public.cockpit_order_gross_margins USING btree (order_date);


--
-- Name: idx_cockpit_gm_project_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_gm_project_code ON public.cockpit_order_gross_margins USING btree (project_code);


--
-- Name: idx_cockpit_gm_sales_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_cockpit_gm_sales_type ON public.cockpit_order_gross_margins USING btree (sales_type);


--
-- Name: idx_mrp_bom_snapshots_parent; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_bom_snapshots_parent ON public.mrp_bom_snapshots USING btree (parent_material_code);


--
-- Name: idx_mrp_bom_snapshots_project; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_bom_snapshots_project ON public.mrp_bom_snapshots USING btree (project_code);


--
-- Name: idx_mrp_prj_margins_bom; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_prj_margins_bom ON public.mrp_project_margins USING btree (has_bom);


--
-- Name: idx_mrp_prj_margins_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_prj_margins_date ON public.mrp_project_margins USING btree (latest_order_date);


--
-- Name: idx_mrp_prj_margins_status_arch; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_prj_margins_status_arch ON public.mrp_project_margins USING btree (project_status, is_archived);


--
-- Name: idx_mrp_simulation_runs_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_simulation_runs_created ON public.mrp_simulation_runs USING btree (created_at);


--
-- Name: idx_mrp_soft_res_mat_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mrp_soft_res_mat_status ON public.mrp_soft_reservations USING btree (material_code, status);


--
-- Name: idx_sync_ys_backfill_jobs_status_updated; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sync_ys_backfill_jobs_status_updated ON public.sync_ys_backfill_jobs USING btree (status, updated_at);


--
-- Name: ix_fde_dev_tasks_creator; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fde_dev_tasks_creator ON public.fde_dev_tasks USING btree (created_by_id);


--
-- Name: ix_fde_dev_tasks_domain; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fde_dev_tasks_domain ON public.fde_dev_tasks USING btree (target_domain);


--
-- Name: ix_fde_dev_tasks_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fde_dev_tasks_status ON public.fde_dev_tasks USING btree (status);


--
-- Name: ix_mutation_receipts_expiry; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_mutation_receipts_expiry ON public.mutation_receipts USING btree (expires_at);


--
-- Name: ix_sync_ys_anomalies_prj; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_anomalies_prj ON public.sync_ys_anomalies USING btree (project_code);


--
-- Name: ix_sync_ys_anomalies_status_sev; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_anomalies_status_sev ON public.sync_ys_anomalies USING btree (status, severity);


--
-- Name: ix_sync_ys_anomalies_unit; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_anomalies_unit ON public.sync_ys_anomalies USING btree (unit_key);


--
-- Name: ix_sync_ys_cost_project_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_cost_project_code ON public.sync_ys_cost_ledgers USING btree (project_code);


--
-- Name: ix_sync_ys_cost_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_cost_type ON public.sync_ys_cost_ledgers USING btree (cost_type);


--
-- Name: ix_sync_ys_logs_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_logs_created_at ON public.sync_ys_logs USING btree (created_at);


--
-- Name: ix_sync_ys_logs_domain; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_logs_domain ON public.sync_ys_logs USING btree (domain);


--
-- Name: ix_sync_ys_org_business_role; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_org_business_role ON public.sync_ys_org_members USING btree (business_role);


--
-- Name: ix_sync_ys_org_member_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_org_member_name ON public.sync_ys_org_members USING btree (name);


--
-- Name: ix_sync_ys_po_project_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_po_project_code ON public.sync_ys_purchase_orders USING btree (project_code);


--
-- Name: ix_sync_ys_records_grp_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_records_grp_code ON public.sync_ys_records USING btree (domain_group, doc_code);


--
-- Name: ix_sync_ys_records_unit_prj; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_records_unit_prj ON public.sync_ys_records USING btree (unit_key, project_code);


--
-- Name: ix_sync_ys_records_unit_pubts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_records_unit_pubts ON public.sync_ys_records USING btree (unit_key, pubts);


--
-- Name: ix_sync_ys_sales_project_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sync_ys_sales_project_code ON public.sync_ys_sales_contracts USING btree (project_code);


--
-- PostgreSQL database dump complete
--



-- 恢复默认 search_path，确保 Alembic 写入 alembic_version 正常
SELECT pg_catalog.set_config('search_path', 'public', false);
