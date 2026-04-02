/**
 * SentinelGrid Level-4 Operational Dashboard
 * 
 * Main dashboard application.
 * 
 * Features:
 * - Global map view (watchlist nodes only)
 * - Time awareness
 * - Node drill-down
 * - Change feed
 * - Alerts & notifications
 * - Human-in-loop acknowledgment
 * - Escalation management
 * 
 * NO predictions. NO autonomous actions.
 */

import React, { useState, useEffect } from 'react';
import NodeMap from './components/NodeMap';
import NodeDetail from './components/NodeDetail';
import ChangeFeed from './components/ChangeFeed';
import AlertsPanel from './components/AlertsPanel';
import Settings from './components/Settings';
import { getNodes } from './api';
import './App.css';

export default function App() {
  const [nodes, setNodes] = useState([]);
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [timeRange, setTimeRange] = useState('current'); // 'current', '24h', '7d'
  const [loading, setLoading] = useState(true);
  const [userId] = useState('operator'); // In production, get from auth
  const [showSettings, setShowSettings] = useState(false);

  useEffect(() => {
    loadNodes();
    const interval = setInterval(loadNodes, 5 * 60 * 1000); // Refresh every 5 minutes
    return () => clearInterval(interval);
  }, []);

  const loadNodes = async () => {
    try {
      console.log('[DEBUG] Fetching nodes from API...');
      const data = await getNodes();
      console.log(`[DEBUG] API returned ${data?.length || 0} nodes`);
      if (data && data.length > 0) {
        console.log(`[DEBUG] First 3 nodes:`, data.slice(0, 3).map(n => ({ id: n.node_id, name: n.node_name, lat: n.lat, lon: n.lon })));
        console.log(`[DEBUG] All node IDs:`, data.map(n => n.node_id));
      }
      setNodes(data || []);
      
      if (!data || data.length === 0) {
        console.error('❌ No nodes returned from API!');
        console.error('Possible causes:');
        console.error('1. API server not running (start with: cd dashboard && uvicorn api:app --reload --port 8000)');
        console.error('2. API endpoint unreachable (check API_BASE URL in api.js)');
        console.error('3. CORS issue (check API server logs)');
        console.error('4. Watchlist file not found (API should fallback to config/watchlist.yaml)');
        console.error('5. Network error (check browser Network tab for failed request)');
        console.error('');
        console.error('To diagnose:');
        console.error('- Check browser Network tab for /api/v1/nodes request');
        console.error('- Check API server logs for errors');
        console.error('- Run: python3 dashboard/check_api.py');
      } else if (data.length < 20) {
        console.warn(`⚠️ Expected at least 20 nodes but got ${data.length}. Check API response.`);
      } else {
        console.log(`✅ Successfully loaded all ${data.length} nodes!`);
      }
    } catch (error) {
      console.error('❌ Failed to load nodes:', error);
      console.error('Error details:', error.message);
      if (error.message.includes('Failed to fetch') || error.message.includes('NetworkError')) {
        console.error('This looks like a network/connection error.');
        console.error('Make sure the API server is running on http://localhost:8000');
      }
      setNodes([]); // Set empty array on error
    } finally {
      setLoading(false);
    }
  };

  const handleNodeClick = (node) => {
    setSelectedNodeId(node.node_id);
  };

  const handleCloseDetail = () => {
    setSelectedNodeId(null);
  };

  const handleEscalate = (node) => {
    // Open escalation dialog
    const state = prompt('Escalation state (under_review, escalated, resolved):');
    if (state && ['under_review', 'escalated', 'resolved'].includes(state)) {
      const comment = prompt('Optional comment:');
      // Call escalation API
      fetch(`/api/v1/nodes/${node.node_id}/escalation`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          escalation_state: state,
          escalated_by: userId,
          comment: comment || null
        })
      })
      .then(res => res.json())
      .then(data => {
        alert('Escalation updated');
        loadNodes(); // Reload
      })
      .catch(err => {
        console.error('Failed to update escalation:', err);
        alert('Failed to update escalation');
      });
    }
  };

  if (loading) {
    return (
      <div className="app-loading">
        <div className="loading-spinner">Loading dashboard...</div>
      </div>
    );
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-top">
          <h1>SentinelGrid Operational Dashboard</h1>
          <button className="settings-button" onClick={() => setShowSettings(true)}>
            ⚙️ Settings
          </button>
        </div>
        <div className="header-info">
          <span className="monitoring-info">
            Monitoring {nodes.length} critical infrastructure nodes 
            {nodes.length >= 20 ? ' ✅' : nodes.length > 0 ? ` ⚠️ (Expected 20+)` : ' ❌'}
            {' '}(Global: Americas, Europe, Middle East, Asia-Pacific)
            <span className="posture-tooltip-trigger">ℹ️</span>
            <div className="posture-tooltip">
              <h4>Decision Posture</h4>
              <div className="posture-item">
                <span className="posture-color" style={{backgroundColor: '#4CAF50'}}></span>
                <span>Normal Conditions</span>
              </div>
              <div className="posture-item">
                <span className="posture-color" style={{backgroundColor: '#FFC107'}}></span>
                <span>Elevated Conditions</span>
              </div>
              <div className="posture-item">
                <span className="posture-color" style={{backgroundColor: '#FF9800'}}></span>
                <span>Significant Risk Conditions</span>
              </div>
              <div className="posture-item">
                <span className="posture-color" style={{backgroundColor: '#F44336'}}></span>
                <span>Severe Risk Conditions</span>
              </div>
            </div>
          </span>
          <span className="last-update">
            Last update: {new Date().toLocaleTimeString()}
          </span>
        </div>
        {nodes.length === 0 && (
          <div className="header-warning">
            ⚠ No nodes found. Check database setup and ensure nodes are synced from watchlist.
            <br />
            API should fallback to watchlist.yaml if database unavailable.
          </div>
        )}
        {nodes.length > 0 && nodes.length < 20 && (
          <div className="header-warning" style={{ backgroundColor: '#fff3cd' }}>
            ⚠ Only {nodes.length} nodes loaded (expected at least 20). Check API response and browser console.
          </div>
        )}
      </header>

      {/* Level-4: Data Disclaimer (MANDATORY) */}
      <div className="data-disclaimer" style={{
        backgroundColor: '#fff3cd',
        border: '1px solid #ffc107',
        padding: '10px',
        margin: '10px',
        borderRadius: '4px',
        fontSize: '12px',
        color: '#856404'
      }}>
        <strong>Data Disclaimer:</strong> All data is delayed, aggregated, and derived from open sources.
        No vessel-level tracking or real-time monitoring is performed.
      </div>

      <div className="app-main">
        {/* Left Panel: Map */}
        <div className="app-panel map-panel">
          <div className="panel-header">
            <h2>Node Map</h2>
            <div className="time-selector">
              <button 
                className={timeRange === 'current' ? 'active' : ''}
                onClick={() => setTimeRange('current')}
              >
                Current
              </button>
              <button 
                className={timeRange === '24h' ? 'active' : ''}
                onClick={() => setTimeRange('24h')}
              >
                24h Trend
              </button>
              <button 
                className={timeRange === '7d' ? 'active' : ''}
                onClick={() => setTimeRange('7d')}
              >
                7d Trend
              </button>
            </div>
          </div>
          <NodeMap 
            nodes={nodes}
            onNodeClick={handleNodeClick}
            selectedNodeId={selectedNodeId}
          />
        </div>

        {/* Right Panel: Details */}
        <div className="app-panel details-panel">
          {selectedNodeId ? (
            <NodeDetail 
              nodeId={selectedNodeId}
              onClose={handleCloseDetail}
              onEscalate={handleEscalate}
            />
          ) : (
            <div className="no-selection">
              <p>Select a node on the map to view details</p>
            </div>
          )}
        </div>
      </div>

      {/* Bottom Panels */}
      <div className="app-bottom">
        <div className="app-panel change-feed-panel">
          <ChangeFeed 
            onNodeClick={handleNodeClick}
            hours={timeRange === '24h' ? 24 : timeRange === '7d' ? 168 : 24}
          />
        </div>
        
        <div className="app-panel alerts-panel-container">
          <AlertsPanel 
            userId={userId}
            onNodeClick={handleNodeClick}
          />
        </div>
      </div>

      <Settings isOpen={showSettings} onClose={() => setShowSettings(false)} />
    </div>
  );
}
