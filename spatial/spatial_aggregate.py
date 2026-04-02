"""
Spatial Aggregation Module

Purpose: Aggregate raw data points to per-H3-cell metrics.
Simple mean/median only - no complex spatial operations.
Preserves timestamp for temporal analysis.
"""

import pandas as pd
import numpy as np
from typing import List, Optional, Dict
from datetime import datetime


class SpatialAggregator:
    """
    Aggregates point data to H3 cell level.
    Uses simple statistical aggregation - mean or median.
    """
    
    def __init__(self, aggregation_method: str = 'mean'):
        """
        Initialize aggregator.
        
        Args:
            aggregation_method: 'mean' or 'median'
        """
        if aggregation_method not in ['mean', 'median']:
            raise ValueError("aggregation_method must be 'mean' or 'median'")
        
        self.aggregation_method = aggregation_method
    
    def aggregate(self, df: pd.DataFrame, h3_col: str = 'h3_cell',
                  timestamp_col: str = 'timestamp',
                  metric_cols: Optional[List[str]] = None) -> pd.DataFrame:
        """
        Aggregate data by H3 cell and timestamp.
        
        Args:
            df: DataFrame with h3_cell, timestamp, and metric columns
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
            metric_cols: List of metric columns to aggregate. If None, aggregates all numeric columns.
        
        Returns:
            DataFrame aggregated by h3_cell and timestamp
        """
        if h3_col not in df.columns:
            raise ValueError(f"DataFrame must contain '{h3_col}' column")
        if timestamp_col not in df.columns:
            raise ValueError(f"DataFrame must contain '{timestamp_col}' column")
        
        # Identify metric columns
        if metric_cols is None:
            # Auto-detect numeric columns (excluding h3_cell and timestamp)
            exclude_cols = {h3_col, timestamp_col}
            metric_cols = [col for col in df.columns 
                          if col not in exclude_cols and pd.api.types.is_numeric_dtype(df[col])]
        
        if not metric_cols:
            raise ValueError("No metric columns found to aggregate")
        
        # Ensure timestamp is datetime
        df = df.copy()
        df[timestamp_col] = pd.to_datetime(df[timestamp_col])
        
        # Group by H3 cell and timestamp
        group_cols = [h3_col, timestamp_col]
        
        if self.aggregation_method == 'mean':
            aggregated = df.groupby(group_cols)[metric_cols].mean().reset_index()
        else:  # median
            aggregated = df.groupby(group_cols)[metric_cols].median().reset_index()
        
        # Sort by timestamp
        aggregated = aggregated.sort_values([h3_col, timestamp_col])
        
        return aggregated
    
    def aggregate_by_time_window(self, df: pd.DataFrame, h3_col: str = 'h3_cell',
                                 timestamp_col: str = 'timestamp',
                                 metric_cols: Optional[List[str]] = None,
                                 window_hours: int = 24) -> pd.DataFrame:
        """
        Aggregate data by H3 cell and time window.
        
        This rounds timestamps to the nearest window boundary before aggregating.
        Useful for creating consistent time bins.
        
        Args:
            df: DataFrame with h3_cell, timestamp, and metric columns
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
            metric_cols: List of metric columns to aggregate
            window_hours: Time window size in hours
        
        Returns:
            DataFrame aggregated by h3_cell and time window
        """
        df = df.copy()
        df[timestamp_col] = pd.to_datetime(df[timestamp_col])
        
        # Round timestamps to nearest window
        df['time_window'] = df[timestamp_col].dt.floor(f'{window_hours}H')
        
        # Aggregate
        if metric_cols is None:
            exclude_cols = {h3_col, timestamp_col, 'time_window'}
            metric_cols = [col for col in df.columns 
                          if col not in exclude_cols and pd.api.types.is_numeric_dtype(df[col])]
        
        group_cols = [h3_col, 'time_window']
        
        if self.aggregation_method == 'mean':
            aggregated = df.groupby(group_cols)[metric_cols].mean().reset_index()
        else:
            aggregated = df.groupby(group_cols)[metric_cols].median().reset_index()
        
        # Rename time_window back to timestamp
        aggregated = aggregated.rename(columns={'time_window': timestamp_col})
        
        return aggregated.sort_values([h3_col, timestamp_col])


if __name__ == "__main__":
    # Example usage
    aggregator = SpatialAggregator(aggregation_method='mean')
    
    # Create sample data
    df = pd.DataFrame({
        'h3_cell': ['a', 'a', 'a', 'b', 'b'],
        'timestamp': pd.date_range('2024-01-01', periods=5, freq='6H'),
        'temp_anomaly': [1.0, 1.5, 2.0, 0.5, 1.0],
        'rain_anomaly': [5.0, 6.0, 7.0, 3.0, 4.0]
    })
    
    aggregated = aggregator.aggregate(df, metric_cols=['temp_anomaly', 'rain_anomaly'])
    print(aggregated)

