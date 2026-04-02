"""
Regime Shift Detection Module

Purpose: Distinguish temporary spikes from systemic changes.
Logic: If drift detected in >=1 critical signal AND anomaly present → regime shift.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime


class RegimeShiftDetector:
    """
    Detects regime shifts by combining drift detection with anomaly presence.
    This distinguishes "temporary spike" from "systemic change".
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.signal_categories = self.config.get('signal_categories', {})
        self.critical_signals = self._identify_critical_signals()
        
        # Load anomaly thresholds from config (no hardcoding)
        self.thresholds = self.config.get('anomaly_thresholds', {}).get('zscore', {})
        self.weak_threshold = self.thresholds.get('weak', 1.5)
    
    def _identify_critical_signals(self) -> List[str]:
        """
        Identify critical signals that indicate regime shifts when they drift.
        
        Returns list of signal names considered critical.
        """
        critical = []
        
        # All signals in categories are considered
        for category, signals in self.signal_categories.items():
            critical.extend(signals)
        
        return list(set(critical))
    
    def detect_regime_shifts(self, drift_df: pd.DataFrame,
                            anomaly_scores_df: pd.DataFrame,
                            h3_col: str = 'h3_cell',
                            timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Detect regime shifts by combining drift and anomaly data.
        
        A regime shift requires:
        1. Drift detected in at least one critical signal
        2. Anomaly present in that signal
        
        Args:
            drift_df: DataFrame from drift_metrics.py
            anomaly_scores_df: DataFrame from anomaly_scores.py
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            DataFrame with regime_shift flags
        """
        # Merge drift and anomaly data
        merged = pd.merge(
            drift_df,
            anomaly_scores_df,
            on=[h3_col, timestamp_col],
            how='inner',
            suffixes=('_drift', '_anomaly')
        )
        
        regime_rows = []
        
        for _, row in merged.iterrows():
            h3_cell = row[h3_col]
            timestamp = row[timestamp_col]
            
            # Check each critical signal
            has_regime_shift = False
            shifted_signals = []
            
            for signal in self.critical_signals:
                drift_col = f'{signal}_drift'
                zscore_col = f'{signal}_zscore'
                
                if drift_col not in row.index or zscore_col not in row.index:
                    continue
                
                # Check if signal has drift
                has_drift = row.get(drift_col, False)
                
                # Check if signal has anomaly (using config threshold)
                zscore = row.get(zscore_col, 0.0)
                has_anomaly = not pd.isna(zscore) and abs(zscore) >= self.weak_threshold
                
                # Regime shift if both drift and anomaly present
                if has_drift and has_anomaly:
                    has_regime_shift = True
                    shifted_signals.append({
                        'signal': signal,
                        'drift_ratio': row.get(f'{signal}_drift_ratio', 0.0),
                        'zscore': zscore
                    })
            
            regime_row = {
                h3_col: h3_cell,
                timestamp_col: timestamp,
                'regime_shift': has_regime_shift,
                'shifted_signals': shifted_signals,
                'shifted_signal_count': len(shifted_signals)
            }
            
            regime_rows.append(regime_row)
        
        return pd.DataFrame(regime_rows)
    
    def classify_regime_type(self, regime_df: pd.DataFrame,
                            risk_flags_df: pd.DataFrame,
                            h3_col: str = 'h3_cell',
                            timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        OPTIMIZED: Classifies regime types using vectorized boolean masks.
        Eliminates Join Explosions and loops.
        """
        if regime_df.empty:
            return regime_df

        # 1. Initialize with 'none'
        regime_df = regime_df.copy()
        regime_df['regime_type'] = 'none'
        
        # Only process rows where a shift actually occurred
        mask_shift = regime_df['regime_shift'] == True
        if not mask_shift.any():
            return regime_df

        # 2. Extract signal names into a format we can query
        # Since 'shifted_signals' is a list of dicts, we check presence via a temp string
        # This is much faster than iterating through the list objects
        regime_df['signal_str'] = regime_df['shifted_signals'].astype(str)

        # 3. Apply Classification Logic via Vectorized Masks
        s_str = regime_df['signal_str']
        
        is_weather = s_str.str.contains('temp|rain|wind', case=False)
        is_trade = s_str.str.contains('shipping|port|trade', case=False)
        is_social = s_str.str.contains('activity|sentiment', case=False)
        is_finance = s_str.str.contains('volatility|liquidity', case=False)

        # 4. Assign categories based on priority (Deterministic Rules)
        # Using loc with specific masks ensures 1:1 length matches
        regime_df.loc[mask_shift, 'regime_type'] = 'unknown'
        regime_df.loc[mask_shift & is_finance, 'regime_type'] = 'financial'
        regime_df.loc[mask_shift & is_social, 'regime_type'] = 'social'
        regime_df.loc[mask_shift & is_trade, 'regime_type'] = 'logistics'
        regime_df.loc[mask_shift & is_weather, 'regime_type'] = 'environmental'
        
        # Cross-category overlaps (Higher priority)
        regime_df.loc[mask_shift & is_trade & is_finance, 'regime_type'] = 'economic'
        regime_df.loc[mask_shift & is_social & is_finance, 'regime_type'] = 'unrest'
        regime_df.loc[mask_shift & is_weather & is_trade, 'regime_type'] = 'infrastructure'

        # Clean up temporary column
        return regime_df.drop(columns=['signal_str'])


if __name__ == "__main__":
    # Example usage
    detector = RegimeShiftDetector()
    
    # Create sample data
    dates = pd.date_range('2024-01-01', periods=10, freq='6H')
    
    drift_df = pd.DataFrame({
        'h3_cell': ['a'] * 10,
        'timestamp': dates,
        'temp_anomaly_drift': [False] * 7 + [True] * 3,
        'temp_anomaly_drift_ratio': [0.0] * 7 + [0.3] * 3
    })
    
    anomaly_scores = pd.DataFrame({
        'h3_cell': ['a'] * 10,
        'timestamp': dates,
        'temp_anomaly_zscore': np.concatenate([np.random.normal(0, 1, 7), np.random.normal(2.5, 1, 3)])
    })
    
    regime_shifts = detector.detect_regime_shifts(drift_df, anomaly_scores)
    print("Regime shifts:")
    print(regime_shifts[regime_shifts['regime_shift'] == True])

