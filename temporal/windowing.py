"""
Temporal Windowing Module

Purpose: Create rolling time windows for each H3 cell.
This enables detection of buildup patterns, not just snapshots.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime, timedelta


class TemporalWindowing:
    """
    Creates rolling time windows for temporal analysis.
    Windows are separate - no mixing between window sizes.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with window sizes from config."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.windows = self.config['time_windows']
    
    def create_windows(self, df: pd.DataFrame, h3_col: str = 'h3_cell',
                      timestamp_col: str = 'timestamp',
                      metric_cols: Optional[List[str]] = None) -> Dict[str, pd.DataFrame]:
        """
        Create rolling windows for each H3 cell.
        
        Args:
            df: DataFrame with h3_cell, timestamp, and metrics
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
            metric_cols: List of metric columns to window
        
        Returns:
            Dict mapping window name to DataFrame with windowed metrics
        """
        df = df.copy()
        df[timestamp_col] = pd.to_datetime(df[timestamp_col])
        
        if metric_cols is None:
            exclude_cols = {h3_col, timestamp_col}
            metric_cols = [col for col in df.columns 
                          if col not in exclude_cols and pd.api.types.is_numeric_dtype(df[col])]
        
        windowed_data = {}
        
        for window_name, window_days in self.windows.items():
            windowed_df = self._create_single_window(
                df, h3_col, timestamp_col, metric_cols, window_days
            )
            windowed_data[window_name] = windowed_df
        
        return windowed_data
    
    def _create_single_window(self, df: pd.DataFrame, h3_col: str,
                             timestamp_col: str, metric_cols: List[str],
                             window_days: int) -> pd.DataFrame:
        """
        Create rolling window for a single window size.
        
        For each H3 cell and timestamp, computes rolling statistics
        over the preceding window_days.
        """
        # Sort by H3 cell and timestamp
        df_sorted = df.sort_values([h3_col, timestamp_col])
        
        windowed_rows = []
        
        for h3_cell in df_sorted[h3_col].unique():
            cell_data = df_sorted[df_sorted[h3_col] == h3_cell].copy()
            
            for idx, row in cell_data.iterrows():
                window_start = row[timestamp_col] - timedelta(days=window_days)
                window_data = cell_data[
                    (cell_data[timestamp_col] >= window_start) &
                    (cell_data[timestamp_col] <= row[timestamp_col])
                ]
                
                if len(window_data) > 0:
                    window_row = {
                        h3_col: h3_cell,
                        timestamp_col: row[timestamp_col]
                    }
                    
                    # Compute window statistics for each metric
                    for metric in metric_cols:
                        if metric in window_data.columns:
                            values = window_data[metric].dropna()
                            if len(values) > 0:
                                window_row[f'{metric}_mean'] = values.mean()
                                window_row[f'{metric}_std'] = values.std() if len(values) > 1 else 0.0
                                window_row[f'{metric}_min'] = values.min()
                                window_row[f'{metric}_max'] = values.max()
                                window_row[f'{metric}_count'] = len(values)
                            else:
                                window_row[f'{metric}_mean'] = np.nan
                                window_row[f'{metric}_std'] = np.nan
                                window_row[f'{metric}_min'] = np.nan
                                window_row[f'{metric}_max'] = np.nan
                                window_row[f'{metric}_count'] = 0
                    
                    windowed_rows.append(window_row)
        
        return pd.DataFrame(windowed_rows)
    
    def get_window_stats(self, df: pd.DataFrame, h3_col: str = 'h3_cell',
                        timestamp_col: str = 'timestamp',
                        metric: str = None, window_days: int = 7) -> pd.DataFrame:
        """
        Get rolling window statistics for a specific metric.
        
        Returns mean, std, min, max, count for each window.
        """
        if metric is None:
            raise ValueError("Must specify metric column")
        
        windowed = self._create_single_window(
            df, h3_col, timestamp_col, [metric], window_days
        )
        
        return windowed


if __name__ == "__main__":
    # Example usage
    windowing = TemporalWindowing()
    
    # Create sample data
    df = pd.DataFrame({
        'h3_cell': ['a'] * 20 + ['b'] * 20,
        'timestamp': pd.date_range('2024-01-01', periods=40, freq='6H'),
        'temp_anomaly': np.random.normal(0, 2, 40)
    })
    
    windows = windowing.create_windows(df, metric_cols=['temp_anomaly'])
    
    print("Short window (7 days):")
    print(windows['short'].head())
    print("\nMedium window (30 days):")
    print(windows['medium'].head())

