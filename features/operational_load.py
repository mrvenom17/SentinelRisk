"""
Operational Load Metrics - Distinguishing Busy vs Failing

Purpose: Compute operational load and flow continuity metrics to distinguish:
- Busy but healthy operations
- Stressed but functioning operations
- Genuinely failing operations

Key Metrics:
1. load_index: current_vessels_in_port / seasonal_median_vessels
2. flow_index: rolling_departures / rolling_arrivals
3. wait_pressure: (current_wait_time - baseline_wait_time) / std

All metrics are self-referenced (node vs itself), seasonally normalized,
and bounded/explainable.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
import logging
from datetime import timedelta

logger = logging.getLogger(__name__)


class OperationalLoadCalculator:
    """
    Computes operational load metrics from AIS port activity data.
    
    Metrics:
    - load_index: Vessel count relative to seasonal baseline
    - flow_index: Departure/arrival ratio (flow continuity)
    - wait_pressure: Anchorage pressure relative to baseline
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        op_config = self.config.get('operational_load', {})
        self.flow_window_days = op_config.get('flow_window_days', 7)  # Rolling window for flow
        self.load_threshold_high = op_config.get('load_threshold_high', 1.5)  # 150% of baseline
        self.flow_threshold_low = op_config.get('flow_threshold_low', 0.7)  # Flow degradation threshold
    
    def compute_load_index(self, ais_data: pd.DataFrame,
                          baselines: Optional[pd.DataFrame] = None,
                          h3_col: str = 'h3_cell',
                          timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute load_index = current_vessels_in_port / seasonal_median_vessels.
        
        Handles confidence levels:
        - HIGH confidence (AISHub): Full weight
        - LOW confidence (AISStream): Down-weighted (0.5x multiplier)
        
        Args:
            ais_data: DataFrame with vessels_in_port column (may have 'confidence' column)
            baselines: Optional baseline DataFrame with seasonal medians
            h3_col: H3 cell column name
            timestamp_col: Timestamp column name
        
        Returns:
            DataFrame with load_index column
        """
        if 'vessels_in_port' not in ais_data.columns:
            logger.warning("No vessels_in_port column in AIS data")
            ais_data['load_index'] = 1.0  # Default to normal
            return ais_data
        
        result = ais_data.copy()
        
        # Group by H3 cell and timestamp
        grouped = result.groupby([h3_col, timestamp_col])
        
        load_indices = []
        
        for (h3_cell, timestamp), group in grouped:
            current_vessels = group['vessels_in_port'].iloc[0] if len(group) > 0 else 0
            
            # Check confidence level (if available)
            if 'confidence' in group.columns:
                confidence = group['confidence'].iloc[0] if len(group) > 0 else 'HIGH'
            else:
                confidence = 'HIGH'
            confidence_multiplier = 0.5 if confidence == 'LOW' else 1.0  # Down-weight AISStream data
            
            # Compute seasonal median if baselines available
            if baselines is not None:
                month = timestamp.month
                baseline_key = f'median_vessels_month_{month}'
                
                cell_baseline = baselines[
                    (baselines[h3_col] == h3_cell) &
                    (baselines.get('metric', '') == 'vessels_in_port')
                ]
                
                if len(cell_baseline) > 0:
                    baseline_median = cell_baseline.iloc[0].get(baseline_key, cell_baseline.iloc[0].get('median', current_vessels))
                else:
                    # Fallback: use current value as baseline (first time)
                    baseline_median = current_vessels
            else:
                # No baselines: compute from historical data in group
                baseline_median = group['vessels_in_port'].median() if len(group) > 1 else current_vessels
            
            # Compute load index
            if baseline_median > 0:
                load_index = current_vessels / baseline_median
            else:
                load_index = 1.0  # Default to normal if no baseline
            
            # Apply confidence multiplier (down-weight LOW confidence data)
            load_index = load_index * confidence_multiplier
            
            # Bound load index (0.1 to 5.0)
            load_index = np.clip(load_index, 0.1, 5.0)
            
            load_indices.append(load_index)
        
        result['load_index'] = load_indices if len(load_indices) == len(result) else [1.0] * len(result)
        
        return result
    
    def compute_flow_index(self, ais_data: pd.DataFrame,
                          h3_col: str = 'h3_cell',
                          timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute flow_index = rolling_departures / rolling_arrivals.
        
        Flow continuity metric that suppresses false alarms from congestion.
        
        Note: AISStream data (LOW confidence) may not have reliable flow data.
        In such cases, flow_index defaults to 1.0 (healthy flow).
        
        Args:
            ais_data: DataFrame with vessel_arrivals and vessel_departures columns
            h3_col: H3 cell column name
            timestamp_col: Timestamp column name
        
        Returns:
            DataFrame with flow_index column
        """
        if 'vessel_arrivals' not in ais_data.columns or 'vessel_departures' not in ais_data.columns:
            logger.warning("Missing arrival/departure columns in AIS data")
            ais_data['flow_index'] = 1.0  # Default to healthy flow
            return ais_data
        
        # Check if data has LOW confidence (AISStream) - flow data may be unreliable
        # For LOW confidence, we default to healthy flow (1.0) to avoid false alarms
        if 'confidence' in ais_data.columns:
            low_confidence_mask = ais_data['confidence'] == 'LOW'
            if low_confidence_mask.any():
                logger.debug(f"LOW confidence AIS data detected - using default flow_index for {low_confidence_mask.sum()} records")
        
        result = ais_data.copy()
        result = result.sort_values([h3_col, timestamp_col])
        
        # Initialize flow_index with default (healthy flow)
        result['flow_index'] = 1.0
        
        # For LOW confidence data (AISStream), flow_index is unknown - keep default 1.0
        # This prevents false alarms from incomplete AISStream data
        if 'confidence' in result.columns:
            high_confidence_mask = result['confidence'] != 'LOW'
        else:
            high_confidence_mask = pd.Series([True] * len(result), index=result.index)
        
        if high_confidence_mask.any():
            # Only compute flow_index for HIGH confidence data (AISStream doesn't have reliable flow data)
            high_conf_data = result[high_confidence_mask].copy()
            
            flow_indices = []
            
            # Compute rolling window for each H3 cell
            for h3_cell in high_conf_data[h3_col].unique():
                cell_data = high_conf_data[high_conf_data[h3_col] == h3_cell].copy()
                
                # Rolling sum over flow_window_days
                cell_data['rolling_arrivals'] = cell_data['vessel_arrivals'].rolling(
                    window=self.flow_window_days, min_periods=1
                ).sum()
                
                cell_data['rolling_departures'] = cell_data['vessel_departures'].rolling(
                    window=self.flow_window_days, min_periods=1
                ).sum()
                
                # Compute flow index
                cell_data['flow_index'] = np.where(
                    cell_data['rolling_arrivals'] > 0,
                    cell_data['rolling_departures'] / cell_data['rolling_arrivals'],
                    1.0  # Default to healthy if no arrivals
                )
                
                # Cap extreme ratios (0.1 to 2.0)
                cell_data['flow_index'] = np.clip(cell_data['flow_index'], 0.1, 2.0)
                
                flow_indices.extend(cell_data['flow_index'].tolist())
            
            # Update flow_index for HIGH confidence records only
            if len(flow_indices) == len(high_conf_data):
                result.loc[high_confidence_mask, 'flow_index'] = flow_indices
        
        # LOW confidence data keeps default flow_index = 1.0 (healthy flow)
        # This prevents false alarms from incomplete AISStream data
        
        return result
    
    def compute_wait_pressure(self, ais_data: pd.DataFrame,
                             baselines: Optional[pd.DataFrame] = None,
                             h3_col: str = 'h3_cell',
                             timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute wait_pressure = (current_wait_time - baseline_wait_time) / std.
        
        Uses vessels_at_anchor as proxy for wait time.
        
        Note: AISStream data (LOW confidence) may not have reliable anchored data.
        In such cases, wait_pressure defaults to 0.0 (no pressure).
        
        Args:
            ais_data: DataFrame with vessels_at_anchor column (may have 'confidence' column)
            baselines: Optional baseline DataFrame
            h3_col: H3 cell column name
            timestamp_col: Timestamp column name
        
        Returns:
            DataFrame with wait_pressure column
        """
        if 'vessels_at_anchor' not in ais_data.columns:
            logger.warning("No vessels_at_anchor column in AIS data")
            ais_data['wait_pressure'] = 0.0  # Default to no pressure
            return ais_data
        
        result = ais_data.copy()
        
        # Initialize wait_pressure with default (no pressure)
        result['wait_pressure'] = 0.0
        
        # Check confidence - LOW confidence data may not have reliable anchored data
        # For LOW confidence, we default to 0.0 (no pressure) to avoid false alarms
        if 'confidence' in result.columns:
            high_confidence_mask = result['confidence'] != 'LOW'
        else:
            high_confidence_mask = pd.Series([True] * len(result), index=result.index)
        
        if high_confidence_mask.any():
            # Only compute wait_pressure for HIGH confidence data
            high_conf_data = result[high_confidence_mask].copy()
            
            wait_pressures = []
            
            for (h3_cell, timestamp), group in high_conf_data.groupby([h3_col, timestamp_col]):
                current_wait = group['vessels_at_anchor'].iloc[0] if len(group) > 0 else 0
                
                # Compute baseline if available
                if baselines is not None:
                    month = timestamp.month
                    baseline_key = f'mean_wait_month_{month}'
                    
                    cell_baseline = baselines[
                        (baselines[h3_col] == h3_cell) &
                        (baselines.get('metric', '') == 'vessels_at_anchor')
                    ]
                    
                    if len(cell_baseline) > 0:
                        baseline_mean = cell_baseline.iloc[0].get(baseline_key, cell_baseline.iloc[0].get('mean', current_wait))
                        baseline_std = cell_baseline.iloc[0].get('std', 1.0)
                    else:
                        baseline_mean = current_wait
                        baseline_std = 1.0
                else:
                    # Use historical data in group
                    baseline_mean = group['vessels_at_anchor'].mean() if len(group) > 1 else current_wait
                    baseline_std = group['vessels_at_anchor'].std() if len(group) > 1 else 1.0
                
                # Compute wait pressure (z-score)
                if baseline_std > 0:
                    wait_pressure = (current_wait - baseline_mean) / baseline_std
                else:
                    wait_pressure = 0.0
                
                # Bound wait pressure (-3 to +3)
                wait_pressure = np.clip(wait_pressure, -3.0, 3.0)
                
                wait_pressures.append(wait_pressure)
            
            # Update wait_pressure for HIGH confidence records only
            if len(wait_pressures) == len(high_conf_data):
                result.loc[high_confidence_mask, 'wait_pressure'] = wait_pressures
        
        # LOW confidence data keeps default wait_pressure = 0.0 (no pressure)
        # This prevents false alarms from incomplete AISStream data
        
        return result
    
    def compute_all_metrics(self, ais_data: pd.DataFrame,
                           baselines: Optional[pd.DataFrame] = None,
                           h3_col: str = 'h3_cell',
                           timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute all operational load metrics.
        
        Returns DataFrame with load_index, flow_index, wait_pressure columns.
        """
        result = self.compute_load_index(ais_data, baselines, h3_col, timestamp_col)
        result = self.compute_flow_index(result, h3_col, timestamp_col)
        result = self.compute_wait_pressure(result, baselines, h3_col, timestamp_col)
        
        return result
