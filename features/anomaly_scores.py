"""
Anomaly Scoring Module

Purpose: Compute z-scores for each signal against baseline.
Each signal stands alone - no normalization tricks, no cross-signal scaling.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime


class AnomalyScorer:
    """
    Computes anomaly scores (z-scores) for each signal.
    Formula: z = (current - baseline_mean) / baseline_std
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with anomaly thresholds from config."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.thresholds = self.config['anomaly_thresholds']['zscore']
    
    def compute_anomaly_scores(self, current_df: pd.DataFrame,
                           baselines_df: pd.DataFrame,
                           h3_col: str = 'h3_cell',
                           timestamp_col: str = 'timestamp',
                           metric_cols: Optional[List[str]] = None) -> pd.DataFrame:
        """
        OPTIMIZED: Compute anomaly scores using vectorized joins.
        """
        current_df = current_df.copy()
        current_df[timestamp_col] = pd.to_datetime(current_df[timestamp_col])
        current_df['month'] = current_df[timestamp_col].dt.month

        # 1. Melt current_df so metrics are in a single column (Long Format)
        # This allows us to join with baselines_df in ONE step
        id_vars = [h3_col, timestamp_col, 'month']
        melted_df = current_df.melt(id_vars=id_vars, var_name='metric', value_name='current_value')

        # 2. Vectorized Join
        # Instead of 96k lookups, we do 1 single Join operation
        merged_df = melted_df.merge(baselines_df, on=[h3_col, 'metric'], how='left')

        # 3. Vectorized Baseline Selection (Handling Seasonal)
        # Use NumPy 'where' for conditional logic instead of if/else
        merged_df['b_mean'] = merged_df['mean'] # Default
        merged_df['b_std'] = merged_df['std']   # Default

        # Efficiently apply seasonal logic if columns exist
        for m in range(1, 13):
            mask = (merged_df['month'] == m)
            mean_col = f'mean_month_{m}'
            if mean_col in merged_df.columns:
                merged_df.loc[mask, 'b_mean'] = merged_df.loc[mask, mean_col].fillna(merged_df['mean'])

        # 4. Vectorized Z-Score Calculation
        # Avoid division by zero
        merged_df['b_std'] = merged_df['b_std'].replace(0, np.nan)
        merged_df['zscore'] = (merged_df['current_value'] - merged_df['b_mean']) / merged_df['b_std']

        # 5. Vectorized Anomaly Flagging
        merged_df['anomaly'] = 'normal'
        abs_z = merged_df['zscore'].abs()
        merged_df.loc[abs_z >= self.thresholds['weak'], 'anomaly'] = 'weak'
        merged_df.loc[abs_z >= self.thresholds['strong'], 'anomaly'] = 'strong'
        merged_df.loc[merged_df['zscore'].isna(), 'anomaly'] = 'insufficient_baseline'

        return merged_df
    
    def _get_baseline(self, baselines_df: pd.DataFrame, h3_cell: str,
                     metric: str, timestamp: datetime) -> Optional[Dict]:
        """
        Get baseline statistics for a specific cell, metric, and timestamp.
        Handles seasonal baselines if available.
        """
        cell_baseline = baselines_df[
            (baselines_df['h3_cell'] == h3_cell) &
            (baselines_df['metric'] == metric)
        ]
        
        if len(cell_baseline) == 0:
            return None
        
        baseline = cell_baseline.iloc[0].to_dict()
        
        # Check for seasonal baseline
        month = timestamp.month
        month_mean_col = f'mean_month_{month}'
        month_std_col = f'std_month_{month}'
        
        if month_mean_col in baseline and not pd.isna(baseline.get(month_mean_col)):
            return {
                'mean': baseline[month_mean_col],
                'std': baseline.get(month_std_col, baseline.get('std', 1.0))
            }
        
        # Use overall baseline
        return {
            'mean': baseline.get('mean', 0.0),
            'std': baseline.get('std', 1.0)
        }
    
    def get_anomaly_flags(self, scores_df: pd.DataFrame,
                         metric_cols: Optional[List[str]] = None) -> pd.DataFrame:
        """
        Extract anomaly flags from scores dataframe.
        
        Returns DataFrame with boolean flags for each metric anomaly.
        """
        flags_df = scores_df.copy()
        
        if metric_cols is None:
            # Auto-detect metric columns from zscore columns
            metric_cols = [col.replace('_zscore', '') for col in flags_df.columns 
                          if col.endswith('_zscore')]
        
        for metric in metric_cols:
            zscore_col = f'{metric}_zscore'
            anomaly_col = f'{metric}_anomaly'
            
            if zscore_col in flags_df.columns:
                flags_df[f'{metric}_is_anomaly'] = flags_df[anomaly_col].isin(['weak', 'strong'])
                flags_df[f'{metric}_is_strong_anomaly'] = flags_df[anomaly_col] == 'strong'
        
        return flags_df


if __name__ == "__main__":
    # Example usage
    scorer = AnomalyScorer()
    
    # Create sample data
    current_df = pd.DataFrame({
        'h3_cell': ['a', 'a', 'b'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='6H'),
        'temp_anomaly': [3.0, 1.0, 2.5]
    })
    
    baselines_df = pd.DataFrame({
        'h3_cell': ['a', 'b'],
        'metric': ['temp_anomaly', 'temp_anomaly'],
        'mean': [0.0, 0.0],
        'std': [2.0, 2.0]
    })
    
    scores = scorer.compute_anomaly_scores(current_df, baselines_df, metric_cols=['temp_anomaly'])
    print(scores)
    
    flags = scorer.get_anomaly_flags(scores, metric_cols=['temp_anomaly'])
    print("\nAnomaly flags:")
    print(flags[['h3_cell', 'timestamp', 'temp_anomaly_is_anomaly', 'temp_anomaly_is_strong_anomaly']])

