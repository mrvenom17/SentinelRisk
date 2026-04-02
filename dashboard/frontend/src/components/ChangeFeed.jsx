/**
 * ChangeFeed Component - Level-4 Operational Dashboard
 * 
 * Chronological list of:
 * - Posture upgrades (worsening)
 * - Posture downgrades (improving)
 * - New disruption proxy detections
 * 
 * This is NOT a news feed - it's operational change tracking.
 * Each entry links to the affected node.
 */

import React, { useEffect, useState } from 'react';
import { getChangeFeed } from '../api';

const CHANGE_TYPE_LABELS = {
  posture_upgrade: 'Posture Upgrade (Conditions Worsened)',
  posture_downgrade: 'Posture Downgrade (Conditions Improved)',
  new_disruption: 'New Disruption Detected'
};

const SEVERITY_COLORS = {
  WATCH: '#FFC107',
  WARNING: '#FF9800',
  CRITICAL: '#F44336'
};

export default function ChangeFeed({ onNodeClick, hours = 24 }) {
  const [changes, setChanges] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const loadChanges = async () => {
      setLoading(true);
      try {
        const data = await getChangeFeed(hours);
        setChanges(data);
      } catch (error) {
        console.error('Failed to load change feed:', error);
      } finally {
        setLoading(false);
      }
    };

    loadChanges();
    const interval = setInterval(loadChanges, 5 * 60 * 1000); // Refresh every 5 minutes
    return () => clearInterval(interval);
  }, [hours]);

  if (loading) {
    return <div className="change-feed loading">Loading changes...</div>;
  }

  if (changes.length === 0) {
    return (
      <div className="change-feed empty">
        <div className="empty-message">
          No changes in the last {hours} hours
        </div>
      </div>
    );
  }

  return (
    <div className="change-feed">
      <div className="feed-header">
        <h3>Operational Changes</h3>
        <span className="feed-time-range">Last {hours} hours</span>
      </div>
      
      <div className="feed-list">
        {changes.map(change => (
          <div 
            key={change.id} 
            className="feed-item"
            onClick={() => onNodeClick(change.node_id)}
          >
            <div className="feed-item-header">
              <span 
                className="change-type"
                style={{ 
                  color: SEVERITY_COLORS[change.severity] || '#666'
                }}
              >
                {CHANGE_TYPE_LABELS[change.change_type] || change.change_type}
              </span>
              <span className="feed-time">
                {new Date(change.created_at).toLocaleString()}
              </span>
            </div>
            
            <div className="feed-item-content">
              <div className="feed-node-name">
                {change.node_name}
                {change.posture && (
                  <span 
                    className="feed-posture-badge"
                    style={{ 
                      backgroundColor: SEVERITY_COLORS[change.posture] || '#666',
                      marginLeft: '10px',
                      padding: '2px 8px',
                      borderRadius: '3px',
                      color: 'white',
                      fontSize: '11px'
                    }}
                  >
                    {change.posture}
                  </span>
                )}
              </div>
              <div className="feed-message">{change.message}</div>
              {change.oci !== undefined && (
                <div className="feed-oci">OCI: {change.oci.toFixed(3)}</div>
              )}
            </div>
            
            {!change.acknowledged && (
              <div className="feed-unacknowledged">Unacknowledged</div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
