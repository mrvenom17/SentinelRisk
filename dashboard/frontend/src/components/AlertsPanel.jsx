/**
 * AlertsPanel - SentinelRisk v1.0
 * 
 * Alerts & Notifications panel.
 * Shows unacknowledged alerts with ability to acknowledge.
 * 
 * Alerts are generated for:
 * - Posture changes
 * - New disruption detections
 * 
 * NO prediction alerts. NO autonomous actions.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { getAlerts, acknowledgeAlert } from '../api';

const SEVERITY_COLORS = {
  WATCH: '#FFC107',
  WARNING: '#FF9800',
  CRITICAL: '#F44336'
};

export default function AlertsPanel({ userId, onNodeClick }) {
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('unacknowledged'); // 'all', 'unacknowledged', 'acknowledged'

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getAlerts(
        filter === 'unacknowledged' ? false : filter === 'acknowledged' ? true : null
      );
      setAlerts(data);
    } catch (error) {
      setAlerts([]);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    loadAlerts();
    const interval = setInterval(loadAlerts, 5 * 60 * 1000); // Refresh every 5 minutes
    return () => clearInterval(interval);
  }, [loadAlerts]);

  const handleAcknowledge = async (alertId, comment) => {
    try {
      await acknowledgeAlert(alertId, userId, comment);
      await loadAlerts(); // Reload
    } catch (error) {
      window.alert(`Failed to acknowledge alert: ${error.message}`);
    }
  };

  if (loading) {
    return <div className="alerts-panel loading">Loading alerts...</div>;
  }

  const unacknowledgedCount = alerts.filter(a => !a.acknowledged).length;

  return (
    <div className="alerts-panel">
      <div className="alerts-header">
        <h3>Alerts & Notifications</h3>
        <div className="alerts-filters">
          <button 
            className={filter === 'unacknowledged' ? 'active' : ''}
            onClick={() => setFilter('unacknowledged')}
          >
            Unacknowledged ({unacknowledgedCount})
          </button>
          <button 
            className={filter === 'all' ? 'active' : ''}
            onClick={() => setFilter('all')}
          >
            All
          </button>
          <button 
            className={filter === 'acknowledged' ? 'active' : ''}
            onClick={() => setFilter('acknowledged')}
          >
            Acknowledged
          </button>
        </div>
      </div>

      {alerts.length === 0 ? (
        <div className="alerts-empty">
          No alerts {filter === 'unacknowledged' ? 'to acknowledge' : ''}
        </div>
      ) : (
        <div className="alerts-list">
          {alerts.map(alert => (
            <div 
              key={alert.id} 
              className={`alert-item ${alert.acknowledged ? 'acknowledged' : ''}`}
              style={{ borderLeft: `4px solid ${SEVERITY_COLORS[alert.severity] || '#666'}` }}
            >
              <div className="alert-header">
                <span 
                  className="alert-severity"
                  style={{ color: SEVERITY_COLORS[alert.severity] || '#666' }}
                >
                  {alert.severity}
                </span>
                <span className="alert-time">
                  {new Date(alert.created_at).toLocaleString()}
                </span>
              </div>
              
              <div className="alert-content">
                <div className="alert-title">{alert.title}</div>
                <div className="alert-node" onClick={() => onNodeClick(alert.node_id)}>
                  {alert.node_name || alert.node_id}
                  {alert.payload?.current_posture && (
                    <span 
                      className="alert-posture-badge"
                      style={{ 
                        backgroundColor: SEVERITY_COLORS[alert.payload.current_posture] || '#666',
                        marginLeft: '10px',
                        padding: '2px 8px',
                        borderRadius: '3px',
                        color: 'white',
                        fontSize: '11px'
                      }}
                    >
                      {alert.payload.current_posture}
                    </span>
                  )}
                </div>
                <div className="alert-message">{alert.message}</div>
                {alert.payload?.oci != null && (
                  <div className="alert-oci">OCI: {Number(alert.payload.oci).toFixed(3)}</div>
                )}
              </div>

              {!alert.acknowledged && (
                <div className="alert-actions">
                  <button 
                    className="acknowledge-button"
                    onClick={() => {
                      const comment = prompt('Optional comment:');
                      if (comment !== null) {
                        handleAcknowledge(alert.id, comment);
                      }
                    }}
                  >
                    Acknowledge
                  </button>
                </div>
              )}

              {alert.acknowledged && (
                <div className="alert-acknowledged">
                  Acknowledged by {alert.acknowledged_by} at {new Date(alert.acknowledged_at).toLocaleString()}
                  {alert.acknowledgment_comment && (
                    <div className="acknowledgment-comment">{alert.acknowledgment_comment}</div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
