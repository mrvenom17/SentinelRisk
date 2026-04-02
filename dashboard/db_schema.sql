-- SentinelGrid Level-4 Database Schema
-- Operational Intelligence Platform
-- 
-- This schema supports:
-- - Node posture tracking
-- - Alert management
-- - Human-in-loop acknowledgments
-- - Escalation states
-- - Immutable audit log

-- ============================================================================
-- CORE TABLES
-- ============================================================================

-- Watchlist nodes (read from config/watchlist.yaml, synced to DB)
CREATE TABLE IF NOT EXISTS nodes (
    node_id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    lat DECIMAL(10, 7) NOT NULL,
    lon DECIMAL(10, 7) NOT NULL,
    infra_type VARCHAR(50) NOT NULL,  -- 'harbour', 'industrial', 'logistics'
    h3_cell VARCHAR(20) NOT NULL,
    country VARCHAR(100),
    priority VARCHAR(20) DEFAULT 'medium',  -- 'low', 'medium', 'high'
    source VARCHAR(50) DEFAULT 'manual',
    metadata JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_nodes_h3_cell ON nodes(h3_cell);
CREATE INDEX idx_nodes_infra_type ON nodes(infra_type);

-- Node posture snapshots (immutable history)
CREATE TABLE IF NOT EXISTS node_postures (
    id SERIAL PRIMARY KEY,
    node_id VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    timestamp TIMESTAMP NOT NULL,
    posture VARCHAR(20) NOT NULL,  -- 'NORMAL', 'WATCH', 'WARNING', 'CRITICAL'
    oci DECIMAL(5, 3) NOT NULL,  -- 0.000 to 1.000
    confidence VARCHAR(20) NOT NULL,  -- 'LOW', 'MEDIUM', 'HIGH'
    contributing_signals JSONB,  -- Array of signal names
    explanation TEXT,
    baseline_comparison TEXT,
    signal_details JSONB,  -- Full signal array with z-scores
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(node_id, timestamp)
);

CREATE INDEX idx_postures_node_timestamp ON node_postures(node_id, timestamp DESC);
CREATE INDEX idx_postures_posture ON node_postures(posture);
CREATE INDEX idx_postures_timestamp ON node_postures(timestamp DESC);

-- ============================================================================
-- ALERT & NOTIFICATION TABLES
-- ============================================================================

-- Alert definitions (what triggers alerts)
CREATE TABLE IF NOT EXISTS alert_rules (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    trigger_condition VARCHAR(50) NOT NULL,  -- 'posture_change', 'posture_upgrade', 'posture_downgrade', 'new_disruption'
    min_severity VARCHAR(20),  -- 'WATCH', 'WARNING', 'CRITICAL' (NULL = all)
    enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Alerts (generated from rules)
CREATE TABLE IF NOT EXISTS alerts (
    id SERIAL PRIMARY KEY,
    alert_rule_id INTEGER REFERENCES alert_rules(id),
    node_id VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    alert_type VARCHAR(50) NOT NULL,  -- 'posture_change', 'posture_upgrade', 'posture_downgrade', 'new_disruption'
    severity VARCHAR(20) NOT NULL,  -- 'WATCH', 'WARNING', 'CRITICAL'
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    payload JSONB,  -- Full brief data at time of alert
    acknowledged BOOLEAN DEFAULT FALSE,
    acknowledged_by VARCHAR(100),
    acknowledged_at TIMESTAMP,
    acknowledgment_comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    alert_hour TIMESTAMP GENERATED ALWAYS AS (DATE_TRUNC('hour', created_at)) STORED
);

CREATE INDEX idx_alerts_node ON alerts(node_id, created_at DESC);
CREATE INDEX idx_alerts_acknowledged ON alerts(acknowledged, created_at DESC);
CREATE INDEX idx_alerts_severity ON alerts(severity, created_at DESC);
-- Unique constraint: one alert per node + type + hour
CREATE UNIQUE INDEX IF NOT EXISTS idx_alerts_unique_per_hour ON alerts(node_id, alert_type, alert_hour);

-- ============================================================================
-- HUMAN-IN-LOOP TABLES
-- ============================================================================

-- Escalation states (human workflow, does NOT change OCI)
CREATE TABLE IF NOT EXISTS node_escalations (
    id SERIAL PRIMARY KEY,
    node_id VARCHAR(50) NOT NULL REFERENCES nodes(node_id) ON DELETE CASCADE,
    escalation_state VARCHAR(50) NOT NULL,  -- 'under_review', 'escalated', 'resolved'
    escalated_by VARCHAR(100) NOT NULL,
    comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP
);

CREATE INDEX idx_escalations_node ON node_escalations(node_id, created_at DESC);
CREATE INDEX idx_escalations_state ON node_escalations(escalation_state, resolved_at);
-- Unique constraint: only one active escalation per node
CREATE UNIQUE INDEX IF NOT EXISTS idx_escalations_active_unique ON node_escalations(node_id) WHERE resolved_at IS NULL;

-- ============================================================================
-- AUDIT LOG (IMMUTABLE)
-- ============================================================================

-- Immutable audit log of all system actions
CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event_type VARCHAR(50) NOT NULL,  -- 'posture_change', 'alert_emitted', 'alert_acknowledged', 'escalation_created', 'escalation_resolved'
    node_id VARCHAR(50) REFERENCES nodes(node_id) ON DELETE SET NULL,
    user_id VARCHAR(100),  -- NULL for system events
    action VARCHAR(100) NOT NULL,
    details JSONB,
    ip_address INET,
    user_agent TEXT,
    
    -- Partitioning by month for performance (optional, requires pg_partman)
    -- For now, index on timestamp
    CONSTRAINT audit_log_timestamp_check CHECK (timestamp IS NOT NULL)
);

CREATE INDEX idx_audit_log_timestamp ON audit_log(timestamp DESC);
CREATE INDEX idx_audit_log_node ON audit_log(node_id, timestamp DESC);
CREATE INDEX idx_audit_log_event_type ON audit_log(event_type, timestamp DESC);

-- ============================================================================
-- VIEWS FOR OPERATIONAL QUERIES
-- ============================================================================

-- Current posture for each node (latest snapshot)
-- Falls back to default values if no posture data exists yet
CREATE OR REPLACE VIEW current_postures AS
SELECT 
    n.node_id,
    COALESCE(latest_posture.timestamp, n.created_at) AS timestamp,
    COALESCE(latest_posture.posture, 'NORMAL') AS posture,
    COALESCE(latest_posture.oci, 0.500) AS oci,
    COALESCE(latest_posture.confidence, 'LOW') AS confidence,
    COALESCE(latest_posture.contributing_signals, '[]'::jsonb) AS contributing_signals,
    COALESCE(latest_posture.explanation, 'No posture data available yet') AS explanation,
    COALESCE(latest_posture.baseline_comparison, '') AS baseline_comparison,
    COALESCE(latest_posture.signal_details, '[]'::jsonb) AS signal_details,
    COALESCE(latest_posture.created_at, n.created_at) AS created_at,
    n.name AS node_name,
    n.lat,
    n.lon,
    n.infra_type,
    n.country,
    n.priority
FROM nodes n
LEFT JOIN LATERAL (
    SELECT * FROM node_postures np
    WHERE np.node_id = n.node_id
    ORDER BY np.timestamp DESC
    LIMIT 1
) latest_posture ON TRUE;

-- Unacknowledged alerts summary
CREATE OR REPLACE VIEW unacknowledged_alerts AS
SELECT 
    a.*,
    n.name AS node_name,
    n.lat,
    n.lon,
    n.infra_type
FROM alerts a
JOIN nodes n ON a.node_id = n.node_id
WHERE a.acknowledged = FALSE
ORDER BY a.created_at DESC;

-- Node status with escalation state
CREATE OR REPLACE VIEW node_status AS
SELECT 
    cp.*,
    ne.escalation_state,
    ne.escalated_by,
    ne.comment AS escalation_comment,
    ne.created_at AS escalation_created_at,
    (SELECT COUNT(*) FROM alerts WHERE node_id = cp.node_id AND acknowledged = FALSE) AS unacknowledged_alert_count
FROM current_postures cp
LEFT JOIN node_escalations ne ON cp.node_id = ne.node_id AND ne.resolved_at IS NULL;

-- ============================================================================
-- FUNCTIONS FOR OPERATIONAL WORKFLOWS
-- ============================================================================

-- Function to record posture change and emit alert if needed
CREATE OR REPLACE FUNCTION record_posture_change(
    p_node_id VARCHAR(50),
    p_timestamp TIMESTAMP,
    p_posture VARCHAR(20),
    p_oci DECIMAL(5, 3),
    p_confidence VARCHAR(20),
    p_contributing_signals JSONB,
    p_explanation TEXT,
    p_baseline_comparison TEXT,
    p_signal_details JSONB
) RETURNS INTEGER AS $$
DECLARE
    v_previous_posture VARCHAR(20);
    v_alert_id INTEGER;
    v_posture_id INTEGER;
BEGIN
    -- Get previous posture
    SELECT posture INTO v_previous_posture
    FROM node_postures
    WHERE node_id = p_node_id
    ORDER BY timestamp DESC
    LIMIT 1;
    
    -- Insert new posture snapshot
    INSERT INTO node_postures (
        node_id, timestamp, posture, oci, confidence,
        contributing_signals, explanation, baseline_comparison, signal_details
    ) VALUES (
        p_node_id, p_timestamp, p_posture, p_oci, p_confidence,
        p_contributing_signals, p_explanation, p_baseline_comparison, p_signal_details
    )
    RETURNING id INTO v_posture_id;
    
    -- Audit log: posture change
    INSERT INTO audit_log (event_type, node_id, action, details)
    VALUES (
        'posture_change',
        p_node_id,
        'posture_recorded',
        jsonb_build_object(
            'posture', p_posture,
            'previous_posture', v_previous_posture,
            'oci', p_oci,
            'confidence', p_confidence
        )
    );
    
    -- Check if posture changed and emit alert
    IF v_previous_posture IS NOT NULL AND v_previous_posture != p_posture THEN
        -- Determine alert type
        DECLARE
            v_alert_type VARCHAR(50);
            v_severity VARCHAR(20);
        BEGIN
            -- Posture upgrade (worse): NORMAL -> WATCH -> WARNING -> CRITICAL
            IF (v_previous_posture = 'NORMAL' AND p_posture IN ('WATCH', 'WARNING', 'CRITICAL')) OR
               (v_previous_posture = 'WATCH' AND p_posture IN ('WARNING', 'CRITICAL')) OR
               (v_previous_posture = 'WARNING' AND p_posture = 'CRITICAL') THEN
                v_alert_type := 'posture_upgrade';
                v_severity := p_posture;
            -- Posture downgrade (better)
            ELSE
                v_alert_type := 'posture_downgrade';
                v_severity := p_posture;
            END IF;
            
            -- Check if alert rule exists and is enabled
            IF EXISTS (
                SELECT 1 FROM alert_rules
                WHERE trigger_condition = v_alert_type
                AND (min_severity IS NULL OR min_severity <= v_severity)
                AND enabled = TRUE
            ) THEN
                -- Emit alert
                INSERT INTO alerts (
                    node_id, alert_type, severity, title, message, payload
                ) VALUES (
                    p_node_id,
                    v_alert_type,
                    v_severity,
                    'Posture Change: ' || p_posture,
                    'Node ' || p_node_id || ' posture changed from ' || v_previous_posture || ' to ' || p_posture,
                    jsonb_build_object(
                        'node_id', p_node_id,
                        'previous_posture', v_previous_posture,
                        'current_posture', p_posture,
                        'oci', p_oci,
                        'confidence', p_confidence,
                        'explanation', p_explanation
                    )
                )
                RETURNING id INTO v_alert_id;
                
                -- Audit log: alert emitted
                INSERT INTO audit_log (event_type, node_id, action, details)
                VALUES (
                    'alert_emitted',
                    p_node_id,
                    'alert_created',
                    jsonb_build_object('alert_id', v_alert_id, 'alert_type', v_alert_type)
                );
            END IF;
        END;
    END IF;
    
    RETURN v_posture_id;
END;
$$ LANGUAGE plpgsql;

-- Function to acknowledge alert
CREATE OR REPLACE FUNCTION acknowledge_alert(
    p_alert_id INTEGER,
    p_user_id VARCHAR(100),
    p_comment TEXT DEFAULT NULL
) RETURNS BOOLEAN AS $$
DECLARE
    v_node_id VARCHAR(50);
BEGIN
    -- Update alert
    UPDATE alerts
    SET acknowledged = TRUE,
        acknowledged_by = p_user_id,
        acknowledged_at = CURRENT_TIMESTAMP,
        acknowledgment_comment = p_comment
    WHERE id = p_alert_id
    AND acknowledged = FALSE
    RETURNING node_id INTO v_node_id;
    
    IF v_node_id IS NULL THEN
        RETURN FALSE;
    END IF;
    
    -- Audit log
    INSERT INTO audit_log (event_type, node_id, user_id, action, details)
    VALUES (
        'alert_acknowledged',
        v_node_id,
        p_user_id,
        'alert_acknowledged',
        jsonb_build_object('alert_id', p_alert_id, 'comment', p_comment)
    );
    
    RETURN TRUE;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- INITIAL DATA
-- ============================================================================

-- Default alert rules
INSERT INTO alert_rules (name, description, trigger_condition, min_severity, enabled) VALUES
('Posture Upgrade Alert', 'Alert when node posture upgrades (worsens)', 'posture_upgrade', 'WATCH', TRUE),
('Posture Downgrade Alert', 'Alert when node posture downgrades (improves)', 'posture_downgrade', NULL, TRUE),
('New Disruption Alert', 'Alert when new disruption proxy detected', 'new_disruption', 'WARNING', TRUE)
ON CONFLICT DO NOTHING;
