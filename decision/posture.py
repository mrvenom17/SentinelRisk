"""
Rule-Based Decision Layer - Level-4 Upgrade

Purpose: Decouple anomaly detection from decisions.
Isolation Forest (or other anomaly detectors) flag anomalies only.
This layer maps {anomaly, OCI, persistence} to explicit postures.

Key Principle: Anomaly detection is a signal, not a decision.
Decisions are rule-based and explicit.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
import logging

logger = logging.getLogger(__name__)


class RuleBasedPostureDecision:
    """
    Rule-based decision layer that maps signals to postures.
    
    Decouples anomaly detection (signal) from decision (posture).
    All rules are explicit and auditable.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        decision_config = self.config.get('decision', {})
        
        # OCI thresholds
        self.oci_normal = decision_config.get('oci_normal', 0.7)
        self.oci_watch = decision_config.get('oci_watch', 0.5)
        self.oci_warning = decision_config.get('oci_warning', 0.3)
        
        # Anomaly thresholds
        self.anomaly_weak_threshold = decision_config.get('anomaly_weak_threshold', 1.5)  # Z-score
        self.anomaly_strong_threshold = decision_config.get('anomaly_strong_threshold', 2.5)  # Z-score
        
        # Persistence thresholds (days)
        self.persistence_watch = decision_config.get('persistence_watch', 3)
        self.persistence_warning = decision_config.get('persistence_warning', 7)
        self.persistence_critical = decision_config.get('persistence_critical', 14)
        
        # Signal count thresholds
        self.min_signals_watch = decision_config.get('min_signals_watch', 2)
        self.min_signals_warning = decision_config.get('min_signals_warning', 3)
        self.min_signals_critical = decision_config.get('min_signals_critical', 4)
    
    def compute_posture(self, oci: float, anomaly_flags: List[bool],
                       anomaly_scores: List[float], persistence_days: int,
                       load_index: float = 1.0, flow_index: float = 1.0,
                       wait_pressure: float = 0.0) -> Tuple[str, Dict]:
        """
        Compute posture using explicit rules.
        
        Args:
            oci: Operational Conditions Index [0, 1]
            anomaly_flags: List of boolean anomaly flags
            anomaly_scores: List of anomaly z-scores
            persistence_days: Days of sustained conditions
            load_index: Operational load index
            flow_index: Flow continuity index
            wait_pressure: Waiting pressure z-score
        
        Returns:
            (posture, reasoning_dict)
        """
        # Count anomalies
        anomaly_count = sum(anomaly_flags)
        strong_anomaly_count = sum(
            1 for score in anomaly_scores 
            if abs(score) >= self.anomaly_strong_threshold
        )
        
        # Rule 1: Flow collapse → CRITICAL
        if flow_index < 0.3:
            return ('CRITICAL', {
                'rule': 'flow_collapse',
                'reasoning': f'Flow continuity collapsed (flow_index: {flow_index:.2f})',
                'oci': oci,
                'anomaly_count': anomaly_count,
                'persistence_days': persistence_days
            })
        
        # Rule 1b: Flow degradation → WARNING (flow < 0.7 but >= 0.3)
        if flow_index < 0.7 and flow_index >= 0.3:
            return ('WARNING', {
                'rule': 'flow_degradation',
                'reasoning': f'Flow continuity degraded (flow_index: {flow_index:.2f})',
                'oci': oci,
                'load_index': load_index,
                'flow_index': flow_index,
                'anomaly_count': anomaly_count
            })
        
        # Rule 2: OCI-based base posture
        if oci >= self.oci_normal:
            base_posture = 'NORMAL'
        elif oci >= self.oci_watch:
            base_posture = 'WATCH'
        elif oci >= self.oci_warning:
            base_posture = 'WARNING'
        else:
            base_posture = 'CRITICAL'
        
        # Rule 3: High load + healthy flow → NORMAL (busy but functioning)
        if load_index > 1.5 and flow_index >= 0.8:
            if base_posture in ['NORMAL', 'WATCH']:
                return ('NORMAL', {
                    'rule': 'busy_but_healthy',
                    'reasoning': f'High load ({load_index:.2f}x) but healthy flow ({flow_index:.2f})',
                    'oci': oci,
                    'load_index': load_index,
                    'flow_index': flow_index
                })
        
        # Rule 4: Anomaly-based escalation
        # Note: AISStream (LOW confidence) alone cannot escalate posture
        # Requires multi-signal confirmation (already enforced by min_signals thresholds)
        anomaly_posture = 'NORMAL'
        if strong_anomaly_count >= self.min_signals_critical:
            anomaly_posture = 'CRITICAL'
        elif anomaly_count >= self.min_signals_warning:
            anomaly_posture = 'WARNING'
        elif anomaly_count >= self.min_signals_watch:
            anomaly_posture = 'WATCH'
        # Single LOW confidence signal (e.g., AISStream alone) → NORMAL
        
        # Rule 5: Persistence-based escalation
        persistence_posture = 'NORMAL'
        if persistence_days >= self.persistence_critical:
            persistence_posture = 'CRITICAL'
        elif persistence_days >= self.persistence_warning:
            persistence_posture = 'WARNING'
        elif persistence_days >= self.persistence_watch:
            persistence_posture = 'WATCH'
        
        # Rule 6: Wait pressure can raise to WATCH only
        wait_posture = 'NORMAL'
        if wait_pressure > 1.5 and load_index > 1.5 and flow_index >= 0.7:
            wait_posture = 'WATCH'
        
        # Rule 7: Take most severe posture
        posture_levels = {'NORMAL': 0, 'WATCH': 1, 'WARNING': 2, 'CRITICAL': 3}
        final_posture = max(
            [base_posture, anomaly_posture, persistence_posture, wait_posture],
            key=lambda p: posture_levels[p]
        )
        
        # Build reasoning
        reasoning = {
            'rule': 'multi_factor',
            'base_posture': base_posture,
            'anomaly_posture': anomaly_posture,
            'persistence_posture': persistence_posture,
            'wait_posture': wait_posture,
            'final_posture': final_posture,
            'oci': oci,
            'anomaly_count': anomaly_count,
            'strong_anomaly_count': strong_anomaly_count,
            'persistence_days': persistence_days,
            'load_index': load_index,
            'flow_index': flow_index,
            'wait_pressure': wait_pressure
        }
        
        return (final_posture, reasoning)
    
    def compute_postures_batch(self, records_df: pd.DataFrame) -> pd.DataFrame:
        """
        Compute postures for a batch of records.
        
        Args:
            records_df: DataFrame with columns:
                - port_id
                - timestamp
                - oci
                - anomaly_flags (list or string)
                - anomaly_scores (list or string)
                - persistence_days
                - load_index (optional)
                - flow_index (optional)
                - wait_pressure (optional)
        
        Returns:
            DataFrame with 'posture' and 'posture_reasoning' columns added
        """
        result = records_df.copy()
        postures = []
        reasonings = []
        
        for _, row in result.iterrows():
            # Parse inputs
            oci = float(row.get('oci', 0.5))
            
            # Parse anomaly flags and scores
            anomaly_flags = row.get('anomaly_flags', [])
            if isinstance(anomaly_flags, str):
                import json
                anomaly_flags = json.loads(anomaly_flags)
            if not isinstance(anomaly_flags, list):
                anomaly_flags = []
            
            anomaly_scores = row.get('anomaly_scores', [])
            if isinstance(anomaly_scores, str):
                import json
                anomaly_scores = json.loads(anomaly_scores)
            if not isinstance(anomaly_scores, list):
                anomaly_scores = []
            
            persistence_days = int(row.get('persistence_days', 0))
            load_index = float(row.get('load_index', 1.0))
            flow_index = float(row.get('flow_index', 1.0))
            wait_pressure = float(row.get('wait_pressure', 0.0))
            
            # Compute posture
            posture, reasoning = self.compute_posture(
                oci, anomaly_flags, anomaly_scores, persistence_days,
                load_index, flow_index, wait_pressure
            )
            
            postures.append(posture)
            reasonings.append(reasoning)
        
        result['posture'] = postures
        result['posture_reasoning'] = reasonings
        
        return result
