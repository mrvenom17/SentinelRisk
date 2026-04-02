"""
Baseline Computation Module

Purpose: Compute historical baselines per H3 cell.
Baseline is local (per cell) and seasonal (same season, same window).
Critical for anomaly detection.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime, timedelta
from pathlib import Path


class BaselineComputer:
    """
    Computes historical baselines for each H3 cell.
    Baselines are seasonal and local - not global.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with baseline configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        baseline_config = self.config.get('baseline', {})
        self.lookback_years = baseline_config.get('lookback_years', 3)
        self.seasonal_adjustment = baseline_config.get('seasonal_adjustment', True)
        self.min_samples = baseline_config.get('min_samples', 30)
    
    def compute_baselines(self, df: pd.DataFrame, h3_col: str = 'h3_cell',
                         timestamp_col: str = 'timestamp',
                         metric_cols: Optional[List[str]] = None) -> pd.DataFrame:
        """
        Compute historical baselines for each H3 cell and metric.
        
        Args:
            df: Historical data with h3_cell, timestamp, and metrics
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
            metric_cols: List of metric columns to compute baselines for
        
        Returns:
            DataFrame with baseline statistics per H3 cell and metric
        """
        df = df.copy()
        df[timestamp_col] = pd.to_datetime(df[timestamp_col])
        
        if metric_cols is None:
            exclude_cols = {h3_col, timestamp_col}
            metric_cols = [col for col in df.columns 
                          if col not in exclude_cols and pd.api.types.is_numeric_dtype(df[col])]
        
        baseline_rows = []
        
        for h3_cell in df[h3_col].unique():
            cell_data = df[df[h3_col] == h3_cell].copy()
            
            for metric in metric_cols:
                if metric not in cell_data.columns:
                    continue
                
                baseline = self._compute_cell_metric_baseline(
                    cell_data, timestamp_col, metric
                )
                
                if baseline:
                    baseline['h3_cell'] = h3_cell
                    baseline['metric'] = metric
                    baseline_rows.append(baseline)
        
        return pd.DataFrame(baseline_rows)
    
    def _compute_cell_metric_baseline(self, cell_data: pd.DataFrame,
                                      timestamp_col: str, metric: str) -> Optional[Dict]:
        """
        Compute baseline for a single H3 cell and metric.
        
        If seasonal adjustment is enabled, computes separate baselines
        for each month/season.
        """
        values = cell_data[metric].dropna()
        
        if len(values) < self.min_samples:
            return None
        
        baseline = {
            'mean': values.mean(),
            'std': values.std(),
            'median': values.median(),
            'q25': values.quantile(0.25),
            'q75': values.quantile(0.75),
            'min': values.min(),
            'max': values.max(),
            'sample_count': len(values)
        }
        
        # Seasonal baselines if enabled
        if self.seasonal_adjustment:
            cell_data['month'] = pd.to_datetime(cell_data[timestamp_col]).dt.month
            seasonal_stats = {}
            
            for month in range(1, 13):
                month_data = cell_data[cell_data['month'] == month][metric].dropna()
                if len(month_data) >= 5:  # Minimum samples for seasonal baseline
                    seasonal_stats[f'mean_month_{month}'] = month_data.mean()
                    seasonal_stats[f'std_month_{month}'] = month_data.std()
            
            baseline.update(seasonal_stats)
        
        return baseline
    
    def get_baseline_for_timestamp(self, baselines_df: pd.DataFrame,
                                   h3_cell: str, metric: str,
                                   timestamp: datetime) -> Optional[Dict]:
        """
        Get baseline statistics for a specific H3 cell, metric, and timestamp.
        
        If seasonal adjustment is enabled, returns seasonal baseline if available,
        otherwise returns overall baseline.
        """
        cell_baseline = baselines_df[
            (baselines_df['h3_cell'] == h3_cell) &
            (baselines_df['metric'] == metric)
        ]
        
        if len(cell_baseline) == 0:
            return None
        
        baseline = cell_baseline.iloc[0].to_dict()
        
        # Use seasonal baseline if available
        if self.seasonal_adjustment:
            month = timestamp.month
            month_mean_col = f'mean_month_{month}'
            month_std_col = f'std_month_{month}'
            
            if month_mean_col in baseline and not pd.isna(baseline[month_mean_col]):
                return {
                    'mean': baseline[month_mean_col],
                    'std': baseline.get(month_std_col, baseline['std']),
                    'median': baseline['median'],
                    'q25': baseline['q25'],
                    'q75': baseline['q75']
                }
        
        # Return overall baseline
        return {
            'mean': baseline['mean'],
            'std': baseline['std'],
            'median': baseline['median'],
            'q25': baseline['q25'],
            'q75': baseline['q75']
        }
    
    def save_baselines(self, baselines_df: pd.DataFrame, output_path: str):
        """Save baselines to disk."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        baselines_df.to_parquet(output_path, index=False)
    
    def load_baselines(self, input_path: str) -> pd.DataFrame:
        """Load baselines from disk."""
        return pd.read_parquet(input_path)


if __name__ == "__main__":
    # Example usage
    computer = BaselineComputer()
    
    # Create sample historical data
    dates = pd.date_range('2021-01-01', '2024-01-01', freq='6H')
    df = pd.DataFrame({
        'h3_cell': ['a'] * len(dates),
        'timestamp': dates,
        'temp_anomaly': np.random.normal(0, 2, len(dates))
    })
    
    baselines = computer.compute_baselines(df, metric_cols=['temp_anomaly'])
    print(baselines)
    
    # Get baseline for specific timestamp
    test_timestamp = datetime(2024, 6, 15)
    baseline = computer.get_baseline_for_timestamp(baselines, 'a', 'temp_anomaly', test_timestamp)
    print(f"\nBaseline for June 15: {baseline}")

