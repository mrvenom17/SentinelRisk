"""
Decision Posture Module - Level-3 Upgrade

Purpose: Standardize decision postures based on OCI magnitude,
multi-signal confirmation, and persistence.

Postures:
- NORMAL: No significant risk conditions detected
- WATCH: Elevated conditions, monitor closely
- WARNING: Significant risk conditions present
- CRITICAL: Severe risk conditions requiring immediate attention

Based strictly on:
- OCI magnitude
- Multi-signal confirmation
- Persistence over time

NO prediction claims - only current risk condition assessment.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
import logging

logger = logging.getLogger(__name__)


class PostureEngine:
    """
    Computes standardized decision postures for watchlist nodes.
    
    Postures are based on:
    1. OCI magnitude (operating favorability)
    2. Multi-signal confirmation (convergence)
    3. Persistence (duration of adverse conditions)
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with posture configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        posture_config = self.config.get('posture', {})
        
        # OCI thresholds (lower OCI = less favorable = higher risk)
        self.oci_normal = posture_config.get('oci_normal', 0.7)  # OCI >= 0.7 = NORMAL
        self.oci_watch = posture_config.get('oci_watch', 0.5)     # 0.5 <= OCI < 0.7 = WATCH
        self.oci_warning = posture_config.get('oci_warning', 0.3)  # 0.3 <= OCI < 0.5 = WARNING
        # OCI < 0.3 = CRITICAL
        
        # Signal confirmation thresholds
        self.min_signals_watch = posture_config.get('min_signals_watch', 2)
        self.min_signals_warning = posture_config.get('min_signals_warning', 3)
        self.min_signals_critical = posture_config.get('min_signals_critical', 4)
        
        # Persistence thresholds (days)
        self.persistence_watch = posture_config.get('persistence_watch', 3)  # 3+ days
        self.persistence_warning = posture_config.get('persistence_warning', 7)  # 7+ days
        self.persistence_critical = posture_config.get('persistence_critical', 14)  # 14+ days
    
    def compute_posture(self, oci_df: pd.DataFrame,
                       risk_flags_df: pd.DataFrame,
                       h3_col: str = 'h3_cell',
                       timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute decision posture for each watchlist node.
        
        Args:
            oci_df: DataFrame with OCI scores
            risk_flags_df: DataFrame with risk flags and signal counts
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            DataFrame with posture column added
        """
        # Merge OCI and risk flags
        merged = pd.merge(
            oci_df,
            risk_flags_df,
            on=[h3_col, timestamp_col],
            how='outer',
            suffixes=('_oci', '_risk')
        )
        
        postures = []
        
        for _, row in merged.iterrows():
            oci = row.get('oci', 0.5)  # Default to neutral if missing
            signal_count = row.get('anomalous_signal_count', 0)
            persistence = row.get('persistence_score', 0.0) * 14  # Convert to days (approximate)
            risk_flag = row.get('risk_flag', False)
            
            # Get operational load metrics
            load_index = row.get('load_index', 1.0)
            flow_index = row.get('flow_index', 1.0)
            wait_pressure = row.get('wait_pressure', 0.0)
            
            # Compute posture
            posture = self._determine_posture(
                oci, signal_count, persistence, risk_flag,
                load_index, flow_index, wait_pressure
            )
            postures.append(posture)
        
        merged['posture'] = postures
        
        return merged
    
    def _determine_posture(self, oci: float, signal_count: int,
                          persistence_days: float, risk_flag: bool,
                          load_index: float = 1.0, flow_index: float = 1.0,
                          wait_pressure: float = 0.0) -> str:
        """
        Determine posture based on OCI, signals, persistence, and operational metrics.
        
        Posture gates:
        - NORMAL: load normal OR (high-load + strong flow)
        - WATCH: high load + elevated wait + flow intact
        - WARNING: high load + elevated wait + flow degrading + persistence
        - CRITICAL: flow collapse OR official closure OR persistence + EO confirmation
        
        Returns: 'NORMAL', 'WATCH', 'WARNING', or 'CRITICAL'
        """
        if not risk_flag:
            # Check if high load but healthy flow (busy but functioning)
            if load_index > 1.5 and flow_index >= 0.8:
                return 'NORMAL'  # Busy but healthy
            return 'NORMAL'
        
        # Base posture on OCI
        if oci >= self.oci_normal:
            base_posture = 'NORMAL'
        elif oci >= self.oci_watch:
            base_posture = 'WATCH'
        elif oci >= self.oci_warning:
            base_posture = 'WARNING'
        else:
            base_posture = 'CRITICAL'
        
        # Apply operational load gates (check flow first, as it's most critical)
        
        # Gate 0: CRITICAL = flow collapse
        if flow_index < 0.3:  # Flow collapse
            return 'CRITICAL'
        
        # Gate 1: WARNING = flow degrading (0.3 <= flow_index < 0.7)
        if flow_index < 0.7 and flow_index >= 0.3:
            return 'WARNING'  # Flow degradation always triggers WARNING
        
        # Gate 2: High load + strong flow = NORMAL (busy but healthy)
        if load_index > 1.5 and flow_index >= 0.8:
            if base_posture == 'NORMAL':
                return 'NORMAL'  # Busy but functioning
            # If other signals suggest WATCH, allow it but don't escalate further
            if base_posture == 'WATCH' and wait_pressure < 1.5:
                return 'NORMAL'  # High load but flow intact = normal operations
        
        # Gate 3: WATCH = high load + elevated wait + flow intact
        if load_index > 1.5 and wait_pressure > 1.0 and flow_index >= 0.7:
            if base_posture in ['NORMAL', 'WATCH']:
                return 'WATCH'  # Stressed but functioning
        
        # Escalate based on signal confirmation (only if not overridden by operational gates)
        if signal_count >= self.min_signals_critical:
            signal_posture = 'CRITICAL'
        elif signal_count >= self.min_signals_warning:
            signal_posture = 'WARNING'
        elif signal_count >= self.min_signals_watch:
            signal_posture = 'WATCH'
        else:
            signal_posture = 'NORMAL'
        
        # Escalate based on persistence
        if persistence_days >= self.persistence_critical:
            persistence_posture = 'CRITICAL'
        elif persistence_days >= self.persistence_warning:
            persistence_posture = 'WARNING'
        elif persistence_days >= self.persistence_watch:
            persistence_posture = 'WATCH'
        else:
            persistence_posture = 'NORMAL'
        
        # Take most severe posture (but respect operational gates)
        posture_levels = {'NORMAL': 0, 'WATCH': 1, 'WARNING': 2, 'CRITICAL': 3}
        final_posture = max([base_posture, signal_posture, persistence_posture],
                           key=lambda p: posture_levels[p])
        
        return final_posture
    
    def get_posture_summary(self, posture_df: pd.DataFrame) -> pd.DataFrame:
        """Generate summary statistics by posture."""
        summary = posture_df.groupby('posture').agg({
            'h3_cell': 'nunique',
            'oci': ['mean', 'min', 'max'],
            'anomalous_signal_count': 'mean'
        }).reset_index()
        
        summary.columns = ['posture', 'unique_nodes', 'avg_oci', 'min_oci', 'max_oci', 'avg_signals']
        
        return summary.sort_values('unique_nodes', ascending=False)


if __name__ == "__main__":
    # Test posture engine
    engine = PostureEngine()
    
    # Sample data
    oci_df = pd.DataFrame({
        'h3_cell': ['a', 'b', 'c'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='D'),
        'oci': [0.8, 0.4, 0.2]  # Normal, Warning, Critical
    })
    
    risk_flags = pd.DataFrame({
        'h3_cell': ['a', 'b', 'c'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='D'),
        'risk_flag': [False, True, True],
        'anomalous_signal_count': [0, 3, 5],
        'persistence_score': [0.0, 0.3, 0.8]
    })
    
    posture_df = engine.compute_posture(oci_df, risk_flags)
    print("Postures:")
    print(posture_df[['h3_cell', 'oci', 'risk_flag', 'posture']])
    
    summary = engine.get_posture_summary(posture_df)
    print("\nPosture summary:")
    print(summary)
