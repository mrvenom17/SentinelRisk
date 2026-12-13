/**
 * NodeDetail - SentinelRisk v1.0
 * 
 * Node drill-down panel showing:
 * - Node metadata
 * - Current posture + OCI
 * - Contributing signals
 * - Baseline comparison
 * - Confidence (calibrated)
 * - Historical posture timeline
 * 
 * NO prediction language. NO future dates.
 */

import React, { useEffect, useState } from 'react';
import { getNode, getPostureHistory } from '../api';

const fmt = (v, digits = 2, suffix = '') => (v === null || v === undefined || Number.isNaN(Number(v)) ? 'n/a' : `${Number(v).toFixed(digits)}${suffix}`);
const has = (v) => v !== null && v !== undefined;

const POSTURE_COLORS = {
  NORMAL: '#4CAF50',
  WATCH: '#FFC107',
  WARNING: '#FF9800',
  CRITICAL: '#F44336'
};

export default function NodeDetail({ nodeId, onClose, onEscalate }) {
  const [node, setNode] = useState(null);
  const [postureHistory, setPostureHistory] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!nodeId) return;

    const loadData = async () => {
      setLoading(true);
      try {
        const [nodeData, historyData] = await Promise.all([
          getNode(nodeId),
          getPostureHistory(nodeId, 90) // Last 90 days
        ]);
        
        setNode(nodeData);
        setPostureHistory(historyData);
      } catch (error) {
        setNode(null);
      } finally {
        setLoading(false);
      }
    };

    loadData();
  }, [nodeId]);

  if (loading) {
    return (
      <div className="node-detail">
        <div className="loading">Loading node details...</div>
      </div>
    );
  }

  if (!node) {
    return (
      <div className="node-detail">
        <div className="error">Node not found</div>
      </div>
    );
  }

  const postureColor = POSTURE_COLORS[node.posture] || '#9E9E9E';

  return (
    <div className="node-detail">
      <div className="node-detail-header">
        <h2>{node.node_name}</h2>
        <button className="close-button" onClick={onClose}>×</button>
      </div>

      <div className="node-detail-content">
        {/* Node Metadata */}
        <section className="node-section">
          <h3>Node Information</h3>
          <div className="info-grid">
            <div className="info-item">
              <label>Node ID:</label>
              <span>{node.node_id}</span>
            </div>
            <div className="info-item">
              <label>Type:</label>
              <span>{node.infra_type}</span>
            </div>
            <div className="info-item">
              <label>Location:</label>
              <span>{fmt(node.lat, 4)}, {fmt(node.lon, 4)}</span>
            </div>
            {node.country && (
              <div className="info-item">
                <label>Country:</label>
                <span>{node.country}</span>
              </div>
            )}
            <div className="info-item">
              <label>Priority:</label>
              <span>{node.priority}</span>
            </div>
          </div>
        </section>

        {/* Current Status */}
        <section className="node-section">
          <h3>Current Status</h3>
          <div className="status-card" style={{ borderLeft: `4px solid ${postureColor}` }}>
            <div className="status-row">
              <label>Decision Posture:</label>
              <span className="posture-badge" style={{ backgroundColor: postureColor }}>
                {node.posture}
              </span>
            </div>
            <div className="status-row">
              <label>Operational Conditions Index (OCI):</label>
              <span className="oci-value">{fmt(node.oci, 3)}</span>
              <span className="oci-note">
                (Higher = more favorable operating conditions)
              </span>
            </div>
            <div className="status-row">
              <label>Confidence:</label>
              <span>{node.confidence}</span>
            </div>
            {node.posture_reasoning && (
              <div className="status-row">
                <label>Posture Reasoning:</label>
                <span className="reasoning-text">
                  {typeof node.posture_reasoning === 'object' 
                    ? node.posture_reasoning.reasoning || node.posture_reasoning.rule || JSON.stringify(node.posture_reasoning)
                    : node.posture_reasoning}
                </span>
              </div>
            )}
            {node.risk_type && node.risk_type !== 'none' && (
              <div className="status-row">
                <label>Risk Type:</label>
                <span>{node.risk_type}</span>
              </div>
            )}
            <div className="status-row">
              <label>Data Status:</label>
              <span>{node.data_status || 'n/a'}</span>
            </div>
            <div className="status-row">
              <label>Assessment Date:</label>
              <span>{node.timestamp ? new Date(node.timestamp).toLocaleDateString() : 'n/a'}</span>
            </div>
            {node.decision_hint && (
              <div className="status-row">
                <label>Decision Hint:</label>
                <span>{node.decision_hint}</span>
              </div>
            )}
          </div>
        </section>

        {/* Operational load metrics (null when telemetry is missing) */}
        {(has(node.load_index) || has(node.flow_index) || has(node.wait_pressure)) && (
          <section className="node-section">
            <h3>Operational Load Metrics</h3>
            <div className="metrics-grid">
              {has(node.load_index) && (
                <div className="metric-item">
                  <label>Load Index:</label>
                  <span className={node.load_index > 1.5 ? 'metric-high' : 'metric-normal'}>
                    {fmt(node.load_index, 2, 'x')}
                  </span>
                  <span className="metric-note">
                    ({node.load_index > 1.5 ? 'High load' : 'Normal load'})
                  </span>
                </div>
              )}
              {has(node.flow_index) && (
                <div className="metric-item">
                  <label>Flow Index:</label>
                  <span className={node.flow_index < 0.7 ? 'metric-warning' : 'metric-normal'}>
                    {fmt(node.flow_index, 2)}
                  </span>
                  <span className="metric-note">
                    ({node.flow_index < 0.3 ? 'Collapsed' : node.flow_index < 0.7 ? 'Degraded' : 'Healthy'})
                  </span>
                </div>
              )}
              {has(node.wait_pressure) && (
                <div className="metric-item">
                  <label>Wait Pressure:</label>
                  <span className={node.wait_pressure > 1.0 ? 'metric-elevated' : 'metric-normal'}>
                    {fmt(node.wait_pressure, 2, 'σ')}
                  </span>
                  <span className="metric-note">
                    ({node.wait_pressure > 1.0 ? 'Elevated' : 'Normal'})
                  </span>
                </div>
              )}
            </div>
            <div className="operational-note">
              <strong>Note:</strong> Load = activity vs. seasonal median (IMF PortWatch port calls/transits when
              in-port counts are unavailable). Flow requires departures data and is shown only when reported.
            </div>
          </section>
        )}

        {/* Contributing Signals */}
        {node.contributing_signals && node.contributing_signals.length > 0 && (
          <section className="node-section">
            <h3>Contributing Signals</h3>
            <div className="signals-list">
              {node.contributing_signals.map((signal, idx) => (
                <div key={idx} className="signal-item">
                  {signal}
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Baseline Comparison */}
        {node.baseline_comparison && (
          <section className="node-section">
            <h3>Baseline Comparison</h3>
            <div className="baseline-text">
              {node.baseline_comparison}
            </div>
          </section>
        )}

        {/* Explanation */}
        {node.explanation && (
          <section className="node-section">
            <h3>Current Conditions Assessment</h3>
            <div className="explanation-text">
              {node.explanation}
            </div>
            <div className="explanation-note">
              Note: This assessment describes current risk conditions only. 
              It does not predict future events.
            </div>
          </section>
        )}

        {/* Escalation State */}
        {node.escalation_state && (
          <section className="node-section">
            <h3>Escalation State</h3>
            <div className="escalation-info">
              <span className="escalation-badge">{node.escalation_state}</span>
              {node.escalated_by && (
                <span className="escalation-by">by {node.escalated_by}</span>
              )}
            </div>
            {node.escalation_comment && (
              <div className="escalation-comment">{node.escalation_comment}</div>
            )}
          </section>
        )}

        {/* Historical Posture Timeline */}
        {postureHistory.length > 0 && (
          <section className="node-section">
            <h3>Posture History (Last 90 Days)</h3>
            <div className="posture-timeline">
              {postureHistory.map((entry, idx) => (
                <div key={idx} className="timeline-entry">
                  <div className="timeline-date">
                    {new Date(entry.timestamp).toLocaleDateString()}
                  </div>
                  <div 
                    className="timeline-posture"
                    style={{ backgroundColor: POSTURE_COLORS[entry.posture] }}
                  >
                    {entry.posture}
                  </div>
                  <div className="timeline-oci">OCI: {fmt(entry.oci, 3)}</div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Actions */}
        <section className="node-section">
          <div className="node-actions">
            <button 
              className="escalate-button"
              onClick={() => onEscalate(node)}
            >
              Manage Escalation
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
