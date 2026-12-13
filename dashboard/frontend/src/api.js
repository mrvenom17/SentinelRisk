/**
 * API Client for SentinelGrid Dashboard
 * 
 * REST API client for the SentinelRisk v1.0 API.
 */

// API base URL - process.env is only available at build time in React
// For runtime configuration, you can set window.API_BASE before the app loads
const API_BASE = (typeof window !== 'undefined' && window.API_BASE) 
  ? window.API_BASE 
  : (process.env.REACT_APP_API_BASE || 'http://localhost:8000/api/v1');

async function apiCall(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  const response = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options.headers
    }
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: `HTTP ${response.status}` }));
    const detail = typeof error.detail === 'string' ? error.detail : JSON.stringify(error.detail);
    throw new Error(detail || `HTTP ${response.status}`);
  }

  return response.json();
}

export async function getNodes(filters = {}) {
  const params = new URLSearchParams();
  if (filters.posture) params.append('posture', filters.posture);
  if (filters.infra_type) params.append('infra_type', filters.infra_type);
  if (filters.country) params.append('country', filters.country);
  
  const query = params.toString();
  return apiCall(`/nodes${query ? '?' + query : ''}`);
}

export async function getNode(nodeId) {
  return apiCall(`/nodes/${nodeId}`);
}

export async function getPostureHistory(nodeId, days = 90) {
  return apiCall(`/nodes/${nodeId}/posture-history?days=${days}`);
}

export async function getAlerts(acknowledged = null, severity = null, nodeId = null, limit = 100) {
  const params = new URLSearchParams();
  if (acknowledged !== null) params.append('acknowledged', acknowledged);
  if (severity) params.append('severity', severity);
  if (nodeId) params.append('node_id', nodeId);
  params.append('limit', limit);
  
  return apiCall(`/alerts?${params.toString()}`);
}

export async function acknowledgeAlert(alertId, userId, comment = null) {
  return apiCall(`/alerts/${alertId}/acknowledge`, {
    method: 'POST',
    body: JSON.stringify({ user_id: userId, comment })
  });
}

export async function getChangeFeed(hours = 24, changeType = null) {
  const params = new URLSearchParams();
  params.append('hours', hours);
  if (changeType) params.append('change_type', changeType);
  
  return apiCall(`/feed/changes?${params.toString()}`);
}

export async function getEscalation(nodeId) {
  return apiCall(`/nodes/${nodeId}/escalation`);
}

export async function createEscalation(nodeId, escalationState, escalatedBy, comment = null) {
  return apiCall(`/nodes/${nodeId}/escalation`, {
    method: 'POST',
    body: JSON.stringify({
      escalation_state: escalationState,
      escalated_by: escalatedBy,
      comment
    })
  });
}

export async function getAuditLog(filters = {}) {
  const params = new URLSearchParams();
  if (filters.node_id) params.append('node_id', filters.node_id);
  if (filters.event_type) params.append('event_type', filters.event_type);
  if (filters.start_date) params.append('start_date', filters.start_date);
  if (filters.end_date) params.append('end_date', filters.end_date);
  params.append('limit', filters.limit || 1000);
  
  return apiCall(`/audit?${params.toString()}`);
}

export async function getSettings() {
  return apiCall('/settings');
}

export async function updateSettings(settings, adminKey) {
  return apiCall('/settings', {
    method: 'PUT',
    headers: adminKey ? { 'X-Admin-API-Key': adminKey } : {},
    body: JSON.stringify(settings)
  });
}
