-- ============================================================================
-- Phase 2 -> Phase 3 衔接：ads_audit 勾稽异常告警基表
-- ============================================================================
CREATE SCHEMA IF NOT EXISTS ads_audit;

CREATE TABLE IF NOT EXISTS ads_audit.reconciliation_alerts (
    alert_id              VARCHAR(64)    NOT NULL,
    period                VARCHAR(7)     NOT NULL,
    rule_code             VARCHAR(64)    NOT NULL,
    rule_name             VARCHAR(256)   NOT NULL,
    severity              VARCHAR(16)    NOT NULL DEFAULT 'WARN',
    expected_amount       NUMERIC(18, 4),
    actual_amount         NUMERIC(18, 4),
    diff_amount           NUMERIC(18, 4),
    detail_payload        JSONB          NOT NULL DEFAULT '{}'::jsonb,
    status                VARCHAR(16)    NOT NULL DEFAULT 'OPEN',
    detected_at           TIMESTAMP      NOT NULL DEFAULT (now() AT TIME ZONE 'UTC'),
    CONSTRAINT pk_ads_reconciliation_alerts PRIMARY KEY (alert_id),
    CONSTRAINT ck_ads_alerts_severity CHECK (severity IN ('INFO', 'WARN', 'ERROR')),
    CONSTRAINT ck_ads_alerts_status CHECK (status IN ('OPEN', 'ACK', 'RESOLVED'))
);
CREATE INDEX IF NOT EXISTS ix_ads_alerts_period_rule
    ON ads_audit.reconciliation_alerts (period, rule_code);
