"""
Risk Flagging Module

Purpose: Identify H3 cells with risk flags based on anomaly convergence.
Logic: If >= min_signals show anomalies within lookback_days → flag risk.
No weighting, no ML - pure rule-based.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime, timedelta


class RiskFlagger:
    """
    Flags regions at risk based on anomaly signal convergence.
    Uses explicit thresholds and lookback windows - no learned parameters.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with risk logic configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        risk_config = self.config['risk_logic']
        self.min_signals = risk_config['min_signals']
        self.lookback_days = risk_config['lookback_days']
        self.require_regime_shift = risk_config.get('require_regime_shift', False)
        
        self.thresholds = self.config['anomaly_thresholds']['zscore']
    
    def flag_risks(self, anomaly_scores_df: pd.DataFrame,
                   drift_df: Optional[pd.DataFrame] = None,
                   h3_col: str = 'h3_cell',
                   timestamp_col: str = 'timestamp',
                   metric_cols: Optional[List[str]] = None) -> pd.DataFrame:
        """
        Flag regions at risk based on anomaly convergence.
        
        Args:
            anomaly_scores_df: DataFrame with anomaly scores from anomaly_scores.py
            drift_df: Optional DataFrame with drift/regime shift flags
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
            metric_cols: List of metric columns to consider
        
        Returns:
            DataFrame with risk flags and contributing signals
        """
        if metric_cols is None:
            # Auto-detect metric columns from zscore columns
            metric_cols = [col.replace('_zscore', '') for col in anomaly_scores_df.columns 
                          if col.endswith('_zscore')]
        
        risk_rows = []
        
        # Group by H3 cell
        for h3_cell in anomaly_scores_df[h3_col].unique():
            cell_data = anomaly_scores_df[anomaly_scores_df[h3_col] == h3_cell].copy()
            cell_data = cell_data.sort_values(timestamp_col)
            
            # Check each timestamp
            for idx, row in cell_data.iterrows():
                timestamp = row[timestamp_col]
                lookback_start = timestamp - timedelta(days=self.lookback_days)
                
                # Get data within lookback window
                window_data = cell_data[
                    (cell_data[timestamp_col] >= lookback_start) &
                    (cell_data[timestamp_col] <= timestamp)
                ]
                
                # Count anomalous signals
                anomalous_signals = []
                signal_details = []
                
                for metric in metric_cols:
                    zscore_col = f'{metric}_zscore'
                    anomaly_col = f'{metric}_anomaly'
                    
                    if zscore_col not in window_data.columns:
                        continue
                    
                    # Check if any point in window has anomaly
                    window_zscores = window_data[zscore_col].dropna()
                    if len(window_zscores) > 0:
                        max_abs_z = window_zscores.abs().max()
                        
                        if max_abs_z >= self.thresholds['weak']:
                            anomalous_signals.append(metric)
                            
                            # Get details of strongest anomaly in window
                            strongest_idx = window_zscores.abs().idxmax()
                            strongest_row = window_data.loc[strongest_idx]
                            
                            signal_details.append({
                                'signal': metric,
                                'zscore': strongest_row[zscore_col],
                                'anomaly_level': strongest_row.get(anomaly_col, 'unknown'),
                                'timestamp': strongest_row[timestamp_col]
                            })
                
                # Check if minimum signals threshold met
                has_risk = len(anomalous_signals) >= self.min_signals
                
                # Check regime shift requirement if enabled
                if has_risk and self.require_regime_shift and drift_df is not None:
                    cell_drift = drift_df[
                        (drift_df[h3_col] == h3_cell) &
                        (drift_df[timestamp_col] == timestamp)
                    ]
                    if len(cell_drift) > 0:
                        has_regime_shift = cell_drift['regime_shift'].iloc[0]
                        has_risk = has_risk and has_regime_shift
                
                risk_row = {
                    h3_col: h3_cell,
                    timestamp_col: timestamp,
                    'risk_flag': has_risk,
                    'anomalous_signal_count': len(anomalous_signals),
                    'anomalous_signals': anomalous_signals,
                    'signal_details': signal_details
                }
                
                risk_rows.append(risk_row)
        
        return pd.DataFrame(risk_rows)
    
    def get_flagged_regions(self, risk_flags_df: pd.DataFrame,
                           h3_col: str = 'h3_cell',
                           timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Get only regions that are currently flagged.
        
        Returns DataFrame filtered to risk_flag == True.
        """
        flagged = risk_flags_df[risk_flags_df['risk_flag'] == True].copy()
        return flagged.sort_values([timestamp_col, h3_col])


if __name__ == "__main__":
    # Example usage
    flagger = RiskFlagger()
    
    # Create sample anomaly scores
    dates = pd.date_range('2024-01-01', periods=20, freq='6H')
    anomaly_scores = pd.DataFrame({
        'h3_cell': ['a'] * 20,
        'timestamp': dates,
        'temp_anomaly_zscore': np.concatenate([np.random.normal(0, 1, 15), np.random.normal(3, 1, 5)]),
        'rain_anomaly_zscore': np.concatenate([np.random.normal(0, 1, 15), np.random.normal(2.5, 1, 5)]),
        'temp_anomaly_anomaly': ['normal'] * 15 + ['strong'] * 5,
        'rain_anomaly_anomaly': ['normal'] * 15 + ['strong'] * 5
    })
    
    risk_flags = flagger.flag_risks(anomaly_scores, metric_cols=['temp_anomaly', 'rain_anomaly'])
    print("Risk flags:")
    print(risk_flags[risk_flags['risk_flag'] == True])
    
    flagged = flagger.get_flagged_regions(risk_flags)
    print(f"\nFlagged regions: {len(flagged)}")

