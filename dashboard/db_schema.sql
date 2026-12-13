-- SentinelRisk v1.0 PostgreSQL schema
-- Idempotent: safe to run repeatedly on a fresh or an existing (pre-v1.0) database.
--   psql "$DATABASE_URL" -f dashboard/db_schema.sql

-- ============================================================================
-- CORE TABLES
-- ============================================================================

CREATE TABLE IF NOT EXISTS nodes (
    node_id      VARCHAR(50) PRIMARY KEY,
    name         VARCHAR(255) NOT NULL,
    lat          DECIMAL(10, 7) NOT NULL,
    lon          DECIMAL(10, 7) NOT NULL,
    infra_type   VARCHAR(50) NOT NULL,
    h3_cell      VARCHAR(20) NOT NULL,
    country      VARCHAR(100),
    region       VARCHAR(100),
    portwatch_id VARCHAR(50),
    aliases      JSONB DEFAULT '[]'::jsonb,
    priority     VARCHAR(20) DEFAULT 'medium',
    source       VARCHAR(50) DEFAULT 'manual',
    metadata     JSONB,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE nodes ADD COLUMN IF NOT EXISTS region VARCHAR(100);
ALTER TABLE nodes ADD COLUMN IF NOT EXISTS portwatch_id VARCHAR(50);
ALTER TABLE nodes ADD COLUMN IF NOT EXISTS aliases JSONB DEFAULT '[]'::jsonb;
CREATE INDEX IF NOT EXISTS idx_nodes_h3_cell ON nodes(h3_cell);
CREATE INDEX IF NOT EXISTS idx_nodes_infra_type ON nodes(infra_type);

-- Posture snapshots: one row per (node_id, node-day timestamp); re-runs upsert.
CREATE TABLE IF NOT EXISTS node_postures (
    id                   SERIAL PRIMARY KEY,
    node_id              VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    timestamp            TIMESTAMP NOT NULL,
    posture              VARCHAR(20) NOT NULL CHECK (posture IN ('NORMAL', 'WATCH', 'WARNING', 'CRITICAL')),
    oci                  DECIMAL(5, 3) NOT NULL CHECK (oci >= 0 AND oci <= 1),
    confidence           VARCHAR(20) NOT NULL,
    contributing_signals JSONB,
    explanation          TEXT,
    baseline_comparison  TEXT,
    signal_details       JSONB,
    load_index           DOUBLE PRECISION,
    flow_index           DOUBLE PRECISION,
    wait_pressure        DOUBLE PRECISION,
    posture_reasoning    JSONB,
    data_latency_seconds INTEGER,
    risk_type            VARCHAR(50),
    data_status          VARCHAR(20),
    decision_hint        TEXT,
    created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (node_id, timestamp)
);
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS load_index DOUBLE PRECISION;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS flow_index DOUBLE PRECISION;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS wait_pressure DOUBLE PRECISION;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS posture_reasoning JSONB;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS data_latency_seconds INTEGER;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS risk_type VARCHAR(50);
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS data_status VARCHAR(20);
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS decision_hint TEXT;
ALTER TABLE node_postures ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
CREATE INDEX IF NOT EXISTS idx_postures_node_timestamp ON node_postures(node_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_postures_posture ON node_postures(posture);
CREATE INDEX IF NOT EXISTS idx_postures_timestamp ON node_postures(timestamp DESC);

-- ============================================================================
-- ALERTS
-- ============================================================================

CREATE TABLE IF NOT EXISTS alert_rules (
    id                SERIAL PRIMARY KEY,
    name              VARCHAR(255) NOT NULL,
    description       TEXT,
    trigger_condition VARCHAR(50) NOT NULL UNIQUE,  -- posture_upgrade | posture_downgrade | new_disruption
    min_severity      VARCHAR(20),                  -- NULL = all severities
    enabled           BOOLEAN DEFAULT TRUE,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- pre-v1.0 databases: dedupe rules and add the unique constraint
DELETE FROM alert_rules a USING alert_rules b WHERE a.trigger_condition = b.trigger_condition AND a.id > b.id;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'alert_rules_trigger_condition_key') THEN
        ALTER TABLE alert_rules ADD CONSTRAINT alert_rules_trigger_condition_key UNIQUE (trigger_condition);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS alerts (
    id                     SERIAL PRIMARY KEY,
    alert_rule_id          INTEGER REFERENCES alert_rules(id),
    node_id                VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    alert_type             VARCHAR(50) NOT NULL,
    severity               VARCHAR(20) NOT NULL,
    title                  VARCHAR(255) NOT NULL,
    message                TEXT NOT NULL,
    payload                JSONB,
    acknowledged           BOOLEAN DEFAULT FALSE,
    acknowledged_by        VARCHAR(100),
    acknowledged_at        TIMESTAMP,
    acknowledgment_comment TEXT,
    created_at             TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    alert_hour             TIMESTAMP GENERATED ALWAYS AS (DATE_TRUNC('hour', created_at)) STORED
);
CREATE INDEX IF NOT EXISTS idx_alerts_node ON alerts(node_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_acknowledged ON alerts(acknowledged, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts(severity, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_unique_per_hour ON alerts(node_id, alert_type, alert_hour);

-- ============================================================================
-- HUMAN-IN-THE-LOOP
-- ============================================================================

CREATE TABLE IF NOT EXISTS node_escalations (
    id               SERIAL PRIMARY KEY,
    node_id          VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    escalation_state VARCHAR(50) NOT NULL CHECK (escalation_state IN ('under_review', 'escalated', 'resolved')),
    escalated_by     VARCHAR(100) NOT NULL,
    comment          TEXT,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at      TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_escalations_node ON node_escalations(node_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_escalations_active_unique ON node_escalations(node_id) WHERE resolved_at IS NULL;

-- ============================================================================
-- AUDIT LOG (append-only, enforced by trigger)
-- ============================================================================

CREATE TABLE IF NOT EXISTS audit_log (
    id         SERIAL PRIMARY KEY,
    timestamp  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event_type VARCHAR(50) NOT NULL,
    node_id    VARCHAR(50),               -- no FK: deleting a node must not rewrite history
    user_id    VARCHAR(100),
    action     VARCHAR(100) NOT NULL,
    details    JSONB,
    ip_address INET,
    user_agent TEXT
);
ALTER TABLE audit_log DROP CONSTRAINT IF EXISTS audit_log_node_id_fkey;
CREATE INDEX IF NOT EXISTS idx_audit_log_timestamp ON audit_log(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_node ON audit_log(node_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_log_event_type ON audit_log(event_type, timestamp DESC);

CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only (% blocked)', TG_OP;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_audit_log_immutable ON audit_log;
CREATE TRIGGER trg_audit_log_immutable BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

-- ============================================================================
-- SEVERITY RANKING (never compare severity strings lexicographically)
-- ============================================================================

CREATE OR REPLACE FUNCTION severity_rank(p_severity TEXT) RETURNS INTEGER AS $$
    SELECT CASE UPPER(COALESCE(p_severity, ''))
        WHEN 'NORMAL'   THEN 0
        WHEN 'WATCH'    THEN 1
        WHEN 'WARNING'  THEN 2
        WHEN 'CRITICAL' THEN 3
        ELSE NULL
    END;
$$ LANGUAGE sql IMMUTABLE;

-- ============================================================================
-- VIEWS
-- ============================================================================

DROP VIEW IF EXISTS node_status CASCADE;
DROP VIEW IF EXISTS unacknowledged_alerts CASCADE;
DROP VIEW IF EXISTS current_postures CASCADE;

CREATE VIEW current_postures AS
SELECT
    n.node_id,
    COALESCE(lp.timestamp, n.created_at)                       AS timestamp,
    COALESCE(lp.posture, 'NORMAL')                             AS posture,
    COALESCE(lp.oci, 0.500)                                    AS oci,
    COALESCE(lp.confidence, 'LOW')                             AS confidence,
    COALESCE(lp.contributing_signals, '[]'::jsonb)             AS contributing_signals,
    COALESCE(lp.explanation, 'No posture data available yet')  AS explanation,
    COALESCE(lp.baseline_comparison, '')                       AS baseline_comparison,
    COALESCE(lp.signal_details, '[]'::jsonb)                   AS signal_details,
    lp.load_index,
    lp.flow_index,
    lp.wait_pressure,
    COALESCE(lp.posture_reasoning, '{}'::jsonb)                AS posture_reasoning,
    lp.data_latency_seconds,
    lp.risk_type,
    lp.data_status,
    lp.decision_hint,
    COALESCE(lp.created_at, n.created_at)                      AS created_at,
    n.name AS node_name, n.lat, n.lon, n.infra_type, n.country, n.region, n.priority
FROM nodes n
LEFT JOIN LATERAL (
    SELECT * FROM node_postures np
    WHERE np.node_id = n.node_id
    ORDER BY np.timestamp DESC, np.id DESC
    LIMIT 1
) lp ON TRUE;

CREATE VIEW unacknowledged_alerts AS
SELECT a.*, n.name AS node_name, n.lat, n.lon, n.infra_type
FROM alerts a JOIN nodes n ON a.node_id = n.node_id
WHERE a.acknowledged = FALSE
ORDER BY a.created_at DESC;

CREATE VIEW node_status AS
SELECT
    cp.*,
    ne.escalation_state,
    ne.escalated_by,
    ne.comment    AS escalation_comment,
    ne.created_at AS escalation_created_at,
    (SELECT COUNT(*) FROM alerts WHERE node_id = cp.node_id AND acknowledged = FALSE)::INTEGER AS unacknowledged_alert_count
FROM current_postures cp
LEFT JOIN node_escalations ne ON cp.node_id = ne.node_id AND ne.resolved_at IS NULL;

-- ============================================================================
-- FUNCTIONS
-- ============================================================================

DROP FUNCTION IF EXISTS record_posture_change(VARCHAR, TIMESTAMP, VARCHAR, DECIMAL, VARCHAR, JSONB, TEXT, TEXT, JSONB);

-- Upsert a posture snapshot; emit an alert only when this snapshot is the node's
-- newest and its posture differs (by rank) from the previous snapshot.
CREATE OR REPLACE FUNCTION record_posture_change(
    p_node_id              VARCHAR(50),
    p_timestamp            TIMESTAMP,
    p_posture              VARCHAR(20),
    p_oci                  DECIMAL(5, 3),
    p_confidence           VARCHAR(20),
    p_contributing_signals JSONB,
    p_explanation          TEXT,
    p_baseline_comparison  TEXT,
    p_signal_details       JSONB,
    p_load_index           DOUBLE PRECISION DEFAULT NULL,
    p_flow_index           DOUBLE PRECISION DEFAULT NULL,
    p_wait_pressure        DOUBLE PRECISION DEFAULT NULL,
    p_posture_reasoning    JSONB DEFAULT NULL,
    p_data_latency_seconds INTEGER DEFAULT NULL,
    p_risk_type            VARCHAR(50) DEFAULT NULL,
    p_data_status          VARCHAR(20) DEFAULT NULL,
    p_decision_hint        TEXT DEFAULT NULL
) RETURNS INTEGER AS $$
DECLARE
    v_previous_posture VARCHAR(20);
    v_newest_ts        TIMESTAMP;
    v_posture_id       INTEGER;
    v_alert_id         INTEGER;
    v_alert_type       VARCHAR(50);
    v_rule_id          INTEGER;
BEGIN
    IF severity_rank(p_posture) IS NULL THEN
        RAISE EXCEPTION 'invalid posture %', p_posture;
    END IF;

    SELECT posture INTO v_previous_posture FROM node_postures
    WHERE node_id = p_node_id AND timestamp < p_timestamp
    ORDER BY timestamp DESC, id DESC LIMIT 1;

    SELECT MAX(timestamp) INTO v_newest_ts FROM node_postures
    WHERE node_id = p_node_id AND timestamp <> p_timestamp;

    INSERT INTO node_postures (
        node_id, timestamp, posture, oci, confidence, contributing_signals, explanation,
        baseline_comparison, signal_details, load_index, flow_index, wait_pressure,
        posture_reasoning, data_latency_seconds, risk_type, data_status, decision_hint
    ) VALUES (
        p_node_id, p_timestamp, p_posture, p_oci, p_confidence, p_contributing_signals, p_explanation,
        p_baseline_comparison, p_signal_details, p_load_index, p_flow_index, p_wait_pressure,
        p_posture_reasoning, p_data_latency_seconds, p_risk_type, p_data_status, p_decision_hint
    )
    ON CONFLICT (node_id, timestamp) DO UPDATE SET
        posture = EXCLUDED.posture, oci = EXCLUDED.oci, confidence = EXCLUDED.confidence,
        contributing_signals = EXCLUDED.contributing_signals, explanation = EXCLUDED.explanation,
        baseline_comparison = EXCLUDED.baseline_comparison, signal_details = EXCLUDED.signal_details,
        load_index = EXCLUDED.load_index, flow_index = EXCLUDED.flow_index,
        wait_pressure = EXCLUDED.wait_pressure, posture_reasoning = EXCLUDED.posture_reasoning,
        data_latency_seconds = EXCLUDED.data_latency_seconds, risk_type = EXCLUDED.risk_type,
        data_status = EXCLUDED.data_status, decision_hint = EXCLUDED.decision_hint,
        updated_at = CURRENT_TIMESTAMP
    RETURNING id INTO v_posture_id;

    INSERT INTO audit_log (event_type, node_id, action, details)
    VALUES ('posture_change', p_node_id, 'posture_recorded',
            jsonb_build_object('posture', p_posture, 'previous_posture', v_previous_posture,
                               'oci', p_oci, 'confidence', p_confidence, 'timestamp', p_timestamp));

    -- Backfilled (older) snapshots never alert.
    IF v_previous_posture IS NOT NULL
       AND (v_newest_ts IS NULL OR p_timestamp > v_newest_ts)
       AND severity_rank(v_previous_posture) <> severity_rank(p_posture) THEN

        v_alert_type := CASE WHEN severity_rank(p_posture) > severity_rank(v_previous_posture)
                             THEN 'posture_upgrade' ELSE 'posture_downgrade' END;

        SELECT id INTO v_rule_id FROM alert_rules
        WHERE trigger_condition = v_alert_type AND enabled = TRUE
          AND (min_severity IS NULL OR severity_rank(min_severity) <= severity_rank(p_posture))
        LIMIT 1;

        IF v_rule_id IS NOT NULL THEN
            INSERT INTO alerts (alert_rule_id, node_id, alert_type, severity, title, message, payload)
            VALUES (v_rule_id, p_node_id, v_alert_type, p_posture,
                    'Posture Change: ' || p_posture,
                    'Node ' || p_node_id || ' posture changed from ' || v_previous_posture || ' to ' || p_posture,
                    jsonb_build_object('node_id', p_node_id, 'previous_posture', v_previous_posture,
                                       'current_posture', p_posture, 'oci', p_oci,
                                       'confidence', p_confidence, 'explanation', p_explanation,
                                       'snapshot_timestamp', p_timestamp))
            ON CONFLICT DO NOTHING
            RETURNING id INTO v_alert_id;

            IF v_alert_id IS NOT NULL THEN
                INSERT INTO audit_log (event_type, node_id, action, details)
                VALUES ('alert_emitted', p_node_id, 'alert_created',
                        jsonb_build_object('alert_id', v_alert_id, 'alert_type', v_alert_type));
            END IF;
        END IF;
    END IF;

    RETURN v_posture_id;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION acknowledge_alert(
    p_alert_id INTEGER,
    p_user_id  VARCHAR(100),
    p_comment  TEXT DEFAULT NULL
) RETURNS BOOLEAN AS $$
DECLARE
    v_node_id VARCHAR(50);
BEGIN
    UPDATE alerts
    SET acknowledged = TRUE, acknowledged_by = p_user_id,
        acknowledged_at = CURRENT_TIMESTAMP, acknowledgment_comment = p_comment
    WHERE id = p_alert_id AND acknowledged = FALSE
    RETURNING node_id INTO v_node_id;

    IF v_node_id IS NULL THEN
        RETURN FALSE;
    END IF;

    INSERT INTO audit_log (event_type, node_id, user_id, action, details)
    VALUES ('alert_acknowledged', v_node_id, p_user_id, 'alert_acknowledged',
            jsonb_build_object('alert_id', p_alert_id, 'comment', p_comment));
    RETURN TRUE;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- SEED DATA
-- ============================================================================

INSERT INTO alert_rules (name, description, trigger_condition, min_severity, enabled) VALUES
    ('Posture Upgrade Alert', 'Alert when node posture worsens to WATCH or above', 'posture_upgrade', 'WATCH', TRUE),
    ('Posture Downgrade Alert', 'Alert when node posture improves', 'posture_downgrade', NULL, TRUE),
    ('New Disruption Alert', 'Alert when a gated disruption is detected', 'new_disruption', 'WARNING', TRUE)
ON CONFLICT (trigger_condition) DO NOTHING;
