/**
 * SentinelRisk v1.0 operational dashboard.
 *
 * Map of watchlist nodes coloured by decision posture, node drill-down,
 * change feed, alerts with human acknowledgement, escalation workflow.
 * Descriptive assessments only; no forecasts, no autonomous actions.
 */

import React, { useState, useEffect, useCallback } from 'react';
import NodeMap from './components/NodeMap';
import NodeDetail from './components/NodeDetail';
import ChangeFeed from './components/ChangeFeed';
import AlertsPanel from './components/AlertsPanel';
import Settings from './components/Settings';
import { getNodes, createEscalation } from './api';
import './App.css';

const REFRESH_MS = 5 * 60 * 1000;
const POSTURE_LEGEND = [
  ['#4CAF50', 'NORMAL', 'Normal conditions'],
  ['#FFC107', 'WATCH', 'Elevated conditions'],
  ['#FF9800', 'WARNING', 'Significant risk conditions'],
  ['#F44336', 'CRITICAL', 'Severe risk conditions'],
];

export default function App() {
  const [nodes, setNodes] = useState([]);
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [feedHours, setFeedHours] = useState(24);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [lastLoaded, setLastLoaded] = useState(null);
  const [userId] = useState('operator'); // replace with your SSO identity in production
  const [showSettings, setShowSettings] = useState(false);
  const [detailVersion, setDetailVersion] = useState(0);

  const loadNodes = useCallback(async () => {
    try {
      const data = await getNodes();
      setNodes(data || []);
      setLoadError(null);
      setLastLoaded(new Date());
    } catch (error) {
      setLoadError(error.message);
      setNodes([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadNodes();
    const interval = setInterval(loadNodes, REFRESH_MS);
    return () => clearInterval(interval);
  }, [loadNodes]);

  // Accepts a node object (map) or a node_id string (alerts / change feed).
  const handleNodeClick = (nodeOrId) => {
    const id = typeof nodeOrId === 'string' ? nodeOrId : nodeOrId?.node_id;
    if (id) setSelectedNodeId(id);
  };

  const handleEscalate = async (node) => {
    const state = window.prompt('Escalation state (under_review, escalated, resolved):');
    if (!state) return;
    if (!['under_review', 'escalated', 'resolved'].includes(state)) {
      window.alert('Invalid state. Use under_review, escalated or resolved.');
      return;
    }
    const comment = window.prompt('Optional comment:');
    try {
      await createEscalation(node.node_id, state, userId, comment || null);
      window.alert('Escalation updated');
      await loadNodes();
      setDetailVersion((v) => v + 1);
    } catch (error) {
      window.alert(`Failed to update escalation: ${error.message}`);
    }
  };

  if (loading) {
    return (
      <div className="app-loading">
        <div className="loading-spinner">Loading dashboard...</div>
      </div>
    );
  }

  const postureCounts = nodes.reduce((acc, n) => ({ ...acc, [n.posture]: (acc[n.posture] || 0) + 1 }), {});

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-top">
          <h1>SentinelRisk v1.0</h1>
          <button className="settings-button" onClick={() => setShowSettings(true)}>⚙️ Settings</button>
        </div>
        <div className="header-info">
          <span className="monitoring-info">
            Monitoring {nodes.length} watchlist nodes
            {' — '}
            {POSTURE_LEGEND.map(([, p]) => `${p}: ${postureCounts[p] || 0}`).join(' · ')}
            <span className="posture-tooltip-trigger">ℹ️</span>
            <div className="posture-tooltip">
              <h4>Decision Posture</h4>
              {POSTURE_LEGEND.map(([color, p, label]) => (
                <div className="posture-item" key={p}>
                  <span className="posture-color" style={{ backgroundColor: color }}></span>
                  <span>{p}: {label}</span>
                </div>
              ))}
            </div>
          </span>
          <span className="last-update">
            Data loaded: {lastLoaded ? lastLoaded.toLocaleTimeString() : '—'}
          </span>
        </div>
        {loadError && (
          <div className="header-warning">
            ⚠ Could not load nodes from the API ({loadError}). Check that the backend is running.
          </div>
        )}
        {!loadError && nodes.length === 0 && (
          <div className="header-warning">⚠ The API returned no nodes. Check config/watchlist.yaml.</div>
        )}
      </header>

      <div className="data-disclaimer">
        <strong>Data disclaimer:</strong> Inputs are delayed, aggregated open data (NASA POWER weather,
        IMF PortWatch port calls/transits, GDELT and RSS news). Days with no telemetry are shown as
        missing, never estimated. Postures describe current conditions and are not forecasts.
      </div>

      <div className="app-main">
        <div className="app-panel map-panel">
          <div className="panel-header">
            <h2>Node Map</h2>
            <div className="time-selector">
              {[[24, 'Changes: 24h'], [168, 'Changes: 7d']].map(([h, label]) => (
                <button key={h} className={feedHours === h ? 'active' : ''} onClick={() => setFeedHours(h)}>
                  {label}
                </button>
              ))}
            </div>
          </div>
          <NodeMap nodes={nodes} onNodeClick={handleNodeClick} selectedNodeId={selectedNodeId} />
        </div>

        <div className="app-panel details-panel">
          {selectedNodeId ? (
            <NodeDetail
              key={`${selectedNodeId}-${detailVersion}`}
              nodeId={selectedNodeId}
              onClose={() => setSelectedNodeId(null)}
              onEscalate={handleEscalate}
            />
          ) : (
            <div className="no-selection"><p>Select a node on the map to view details</p></div>
          )}
        </div>
      </div>

      <div className="app-bottom">
        <div className="app-panel change-feed-panel">
          <ChangeFeed onNodeClick={handleNodeClick} hours={feedHours} />
        </div>
        <div className="app-panel alerts-panel-container">
          <AlertsPanel userId={userId} onNodeClick={handleNodeClick} />
        </div>
      </div>

      <Settings isOpen={showSettings} onClose={() => setShowSettings(false)} />
    </div>
  );
}
