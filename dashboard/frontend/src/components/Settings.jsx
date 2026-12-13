/**
 * Settings Component - Configuration Management
 * 
 * Allows users to view and edit all system settings and thresholds.
 */

import React, { useState, useEffect } from 'react';
import { getSettings, updateSettings } from '../api';
import './Settings.css';

export default function Settings({ isOpen, onClose }) {
  const [settings, setSettings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [activeSection, setActiveSection] = useState('decision');
  const [errors, setErrors] = useState({});
  const [adminKey, setAdminKey] = useState(() => sessionStorage.getItem('sentinelrisk_admin_key') || '');

  useEffect(() => {
    if (isOpen) {
      loadSettings();
    }
  }, [isOpen]);

  const loadSettings = async () => {
    setLoading(true);
    try {
      const data = await getSettings();
      setSettings(data);
    } catch (error) {
      alert(`Failed to load settings: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleChange = (path, value) => {
    const keys = path.split('.');
    const newSettings = JSON.parse(JSON.stringify(settings)); // deep copy: never mutate state
    let current = newSettings;
    
    for (let i = 0; i < keys.length - 1; i++) {
      if (!current[keys[i]]) {
        current[keys[i]] = {};
      }
      current = current[keys[i]];
    }
    
    // Convert numeric strings to numbers
    const finalKey = keys[keys.length - 1];
    if (typeof value === 'string' && !isNaN(value) && value !== '') {
      value = parseFloat(value);
    }
    
    current[finalKey] = value;
    setSettings(newSettings);
    
    // Clear error for this field
    if (errors[path]) {
      setErrors({ ...errors, [path]: null });
    }
  };

  const validateAndSave = async () => {
    const newErrors = {};
    
    // Validate OCI thresholds (should be in descending order)
    if (settings.decision) {
      const { oci_normal, oci_watch, oci_warning } = settings.decision;
      if (oci_normal <= oci_watch) {
        newErrors['decision.oci_normal'] = 'OCI Normal must be > OCI Watch';
      }
      if (oci_watch <= oci_warning) {
        newErrors['decision.oci_watch'] = 'OCI Watch must be > OCI Warning';
      }
    }
    
    // OCI weights must sum to 1.0 (server enforces the same rule)
    const w = settings.oci?.default_weights || {};
    const total = Object.values(w).reduce((a, b) => a + Number(b || 0), 0);
    if (Math.abs(total - 1) > 1e-6) {
      newErrors['oci.default_weights.weather_weight'] = `OCI weights must sum to 1.0 (currently ${total.toFixed(3)})`;
    }

    // Validate anomaly thresholds
    if (settings.anomaly_thresholds?.zscore) {
      const { weak, strong } = settings.anomaly_thresholds.zscore;
      if (weak >= strong) {
        newErrors['anomaly_thresholds.zscore.weak'] = 'Weak threshold must be < Strong threshold';
      }
    }
    
    if (Object.keys(newErrors).length > 0) {
      setErrors(newErrors);
      alert('Please fix validation errors before saving');
      return;
    }
    
    setSaving(true);
    try {
      sessionStorage.setItem('sentinelrisk_admin_key', adminKey);
      await updateSettings(settings, adminKey);
      alert('Settings saved successfully');
      onClose();
    } catch (error) {
      alert(`Failed to save settings: ${error.message}`);
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  if (loading) {
    return (
      <div className="settings-overlay">
        <div className="settings-modal">
          <div className="loading">Loading settings...</div>
        </div>
      </div>
    );
  }

  if (!settings) {
    return (
      <div className="settings-overlay">
        <div className="settings-modal">
          <div className="error">Failed to load settings</div>
        </div>
      </div>
    );
  }

  const renderNumberInput = (path, label, min = null, max = null, step = null) => {
    const keys = path.split('.');
    let value = settings;
    for (const key of keys) {
      value = value?.[key];
    }
    
    return (
      <div className="setting-field">
        <label>{label}</label>
        <input
          type="number"
          value={value ?? ''}
          onChange={(e) => handleChange(path, e.target.value)}
          min={min}
          max={max}
          step={step}
          className={errors[path] ? 'error' : ''}
        />
        {errors[path] && <span className="error-message">{errors[path]}</span>}
      </div>
    );
  };

  const renderBooleanInput = (path, label) => {
    const keys = path.split('.');
    let value = settings;
    for (const key of keys) {
      value = value?.[key];
    }
    
    return (
      <div className="setting-field">
        <label>
          <input
            type="checkbox"
            checked={value ?? false}
            onChange={(e) => handleChange(path, e.target.checked)}
          />
          {label}
        </label>
      </div>
    );
  };

  return (
    <div className="settings-overlay" onClick={onClose}>
      <div className="settings-modal" onClick={(e) => e.stopPropagation()}>
        <div className="settings-header">
          <h2>System Settings & Thresholds</h2>
          <button className="close-button" onClick={onClose}>×</button>
        </div>

        <div className="settings-content">
          <div className="settings-sidebar">
            <button 
              className={activeSection === 'decision' ? 'active' : ''}
              onClick={() => setActiveSection('decision')}
            >
              Decision Posture
            </button>
            <button 
              className={activeSection === 'oci' ? 'active' : ''}
              onClick={() => setActiveSection('oci')}
            >
              OCI Configuration
            </button>
            <button 
              className={activeSection === 'anomaly' ? 'active' : ''}
              onClick={() => setActiveSection('anomaly')}
            >
              Anomaly Detection
            </button>
            <button 
              className={activeSection === 'osint' ? 'active' : ''}
              onClick={() => setActiveSection('osint')}
            >
              OSINT Gating
            </button>
            <button 
              className={activeSection === 'operational' ? 'active' : ''}
              onClick={() => setActiveSection('operational')}
            >
              Operational Load
            </button>
            <button 
              className={activeSection === 'temporal' ? 'active' : ''}
              onClick={() => setActiveSection('temporal')}
            >
              Temporal Windows
            </button>
            <button 
              className={activeSection === 'baseline' ? 'active' : ''}
              onClick={() => setActiveSection('baseline')}
            >
              Baseline Config
            </button>
            <button 
              className={activeSection === 'spatial' ? 'active' : ''}
              onClick={() => setActiveSection('spatial')}
            >
              Spatial Config
            </button>
          </div>

          <div className="settings-main">
            {activeSection === 'decision' && (
              <div className="settings-section">
                <h3>Decision Posture Thresholds</h3>
                {renderNumberInput('decision.oci_normal', 'OCI Normal Threshold', 0, 1, 0.01)}
                {renderNumberInput('decision.oci_watch', 'OCI Watch Threshold', 0, 1, 0.01)}
                {renderNumberInput('decision.oci_warning', 'OCI Warning Threshold', 0, 1, 0.01)}
                {renderNumberInput('decision.anomaly_strong_threshold', 'Strong Anomaly Z-Score', 0, 10, 0.1)}
                {renderNumberInput('decision.min_signals_watch', 'Min Signals for WATCH', 0, 20, 1)}
                {renderNumberInput('decision.min_signals_warning', 'Min Signals for WARNING', 0, 20, 1)}
                {renderNumberInput('decision.min_signals_critical', 'Min Signals for CRITICAL', 0, 20, 1)}
                {renderNumberInput('decision.persistence_watch', 'Persistence Days for WATCH', 0, 30, 1)}
                {renderNumberInput('decision.persistence_warning', 'Persistence Days for WARNING', 0, 30, 1)}
                {renderNumberInput('decision.persistence_critical', 'Persistence Days for CRITICAL', 0, 30, 1)}
              </div>
            )}

            {activeSection === 'oci' && (
              <div className="settings-section">
                <h3>OCI (Operational Conditions Index) Configuration</h3>
                <h4>Default Weights</h4>
                {renderNumberInput('oci.default_weights.weather_weight', 'Weather Weight', 0, 1, 0.01)}
                {renderNumberInput('oci.default_weights.disruption_weight', 'Disruption Weight', 0, 1, 0.01)}
                {renderNumberInput('oci.default_weights.operational_load_weight', 'Operational Load Weight', 0, 1, 0.01)}
                {renderNumberInput('oci.default_weights.flow_continuity_weight', 'Flow Continuity Weight', 0, 1, 0.01)}
                {renderNumberInput('oci.default_weights.waiting_pressure_weight', 'Waiting Pressure Weight', 0, 1, 0.01)}
                {renderNumberInput('oci.default_weights.persistence_weight', 'Persistence Weight', 0, 1, 0.01)}
                <h4>Calibration</h4>
                {renderBooleanInput('oci.calibration.enabled', 'Enable Calibration')}
                <select 
                  value={settings.oci?.calibration?.optimization_target || 'f1_score'}
                  onChange={(e) => handleChange('oci.calibration.optimization_target', e.target.value)}
                >
                  <option value="f1_score">F1 Score</option>
                  <option value="recall">Recall</option>
                  <option value="precision">Precision</option>
                </select>
                {renderNumberInput('oci.calibration.n_iterations', 'Random-search candidates', 1, 5000, 1)}
                {renderNumberInput('oci.calibration.validation_every_nth', 'Hold out every Nth event', 2, 20, 1)}
                {renderNumberInput('oci.flow_suppression', 'Healthy-flow suppression', 0, 0.5, 0.01)}
              </div>
            )}

            {activeSection === 'anomaly' && (
              <div className="settings-section">
                <h3>Anomaly Detection Thresholds</h3>
                {renderNumberInput('anomaly_thresholds.zscore.weak', 'Weak Anomaly Z-Score', 0, 10, 0.1)}
                {renderNumberInput('anomaly_thresholds.zscore.strong', 'Strong Anomaly Z-Score', 0, 10, 0.1)}
                {renderNumberInput('anomaly_thresholds.drift.min_shift_ratio', 'Drift Min Shift Ratio', 0, 1, 0.01)}
              </div>
            )}

            {activeSection === 'osint' && (
              <div className="settings-section">
                <h3>OSINT Gating Configuration</h3>
                <h4>Live Mode</h4>
                {renderNumberInput('osint_gate.min_sources', 'Min Sources (Live)', 0, 10, 1)}
                {renderNumberInput('osint_gate.min_persistence_days', 'Min Persistence Days (Live)', 0, 30, 1)}
                {renderBooleanInput('osint_gate.require_cross_signal', 'Require Cross-Signal (Live)')}
                {renderNumberInput('osint_gate.confidence_threshold', 'Confidence Threshold', 0, 1, 0.01)}
                <h4>Backtest Mode</h4>
                {renderNumberInput('osint_gate.min_sources_backtest', 'Min Sources (Backtest)', 0, 10, 1)}
                {renderNumberInput('osint_gate.min_persistence_days_backtest', 'Min Persistence Days (Backtest)', 0, 30, 1)}
                {renderBooleanInput('osint_gate.require_cross_signal_backtest', 'Require Cross-Signal (Backtest)')}
              </div>
            )}

            {activeSection === 'operational' && (
              <div className="settings-section">
                <h3>Operational Load Configuration</h3>
                {renderNumberInput('operational_load.flow_window_days', 'Flow Window Days', 0, 30, 1)}
                {renderNumberInput('operational_load.load_threshold_high', 'Load Threshold High', 0, 5, 0.1)}
                {renderNumberInput('operational_load.flow_threshold_low', 'Flow Threshold Low', 0, 1, 0.01)}
                {renderNumberInput('operational_load.wait_threshold_elevated', 'Wait Threshold Elevated', 0, 10, 0.1)}
              </div>
            )}

            {activeSection === 'temporal' && (
              <div className="settings-section">
                <h3>Temporal Windows (days)</h3>
                {renderNumberInput('time_windows.short', 'Short Window', 1, 30, 1)}
                {renderNumberInput('time_windows.long', 'Long Window', 1, 365, 1)}
              </div>
            )}

            {activeSection === 'baseline' && (
              <div className="settings-section">
                <h3>Baseline Configuration</h3>
                {renderNumberInput('pipeline.history_days', 'Baseline history (days, before window)', 60, 2000, 1)}
                {renderNumberInput('baseline.seasonal_min_samples', 'Min Samples per Month', 1, 100, 1)}
                {renderBooleanInput('baseline.seasonal_adjustment', 'Seasonal Adjustment')}
                {renderNumberInput('baseline.min_samples', 'Min Samples', 1, 1000, 1)}
              </div>
            )}

            {activeSection === 'spatial' && (
              <div className="settings-section">
                <h3>Spatial Configuration</h3>
                {renderNumberInput('h3_resolution', 'H3 Resolution (0-15)', 0, 15, 1)}
              </div>
            )}
          </div>
        </div>

        <div className="settings-footer">
          <input
            type="password"
            placeholder="Admin API key (X-Admin-API-Key)"
            value={adminKey}
            onChange={(e) => setAdminKey(e.target.value)}
            aria-label="Admin API key"
          />
          <button className="cancel-button" onClick={onClose}>Cancel</button>
          <button className="save-button" onClick={validateAndSave} disabled={saving}>
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>
      </div>
    </div>
  );
}
