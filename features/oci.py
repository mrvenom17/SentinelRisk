"""
Operational Conditions Index (OCI) Module - Level-3 Upgrade

Purpose: Compute OCI per watchlist node.
OCI reflects operating favorability, NOT trade flow or economic volume.

Inputs:
- Weather stress (wind, precipitation extremes)
- Disruption proxy presence (GDELT events, port notices)
- Persistence (duration of adverse conditions)

OCI ∈ [0,1] or normalized Z-score
Higher OCI = more favorable operating conditions
Lower OCI = less favorable (higher risk)

NO CLAIMS about trade volume or economic impact.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
import logging

logger = logging.getLogger(__name__)


class OCICalculator:
    """
    Computes Operational Conditions Index (OCI) for watchlist nodes.
    
    OCI is a proxy metric for operating favorability based on:
    1. Weather stress (normalized)
    2. Disruption event presence (binary or count)
    3. Persistence (temporal aggregation)
    
    OCI does NOT measure trade volume or economic activity.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with OCI configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        oci_config = self.config.get('oci', {})
        
        # Try to load calibrated weights first
        from calibration.oci_weights import OCIWeightsCalibrator
        calibrator = OCIWeightsCalibrator(config_path)
        calibrated_weights = calibrator.load_calibrated_weights("data/calibration/oci_weights.json")
        
        if calibrated_weights:
            logger.info("Using calibrated OCI weights")
            self.weather_weight = calibrated_weights.get('weather_weight', 0.25)
            self.disruption_weight = calibrated_weights.get('disruption_weight', 0.25)
            self.operational_load_weight = calibrated_weights.get('operational_load_weight', 0.15)
            self.flow_continuity_weight = calibrated_weights.get('flow_continuity_weight', 0.15)
            self.waiting_pressure_weight = calibrated_weights.get('waiting_pressure_weight', 0.10)
            self.persistence_weight = calibrated_weights.get('persistence_weight', 0.10)
        else:
            # Use default weights from config
            default_weights = oci_config.get('default_weights', {})
            self.weather_weight = default_weights.get('weather_weight', 0.25)
            self.disruption_weight = default_weights.get('disruption_weight', 0.25)
            self.operational_load_weight = default_weights.get('operational_load_weight', 0.15)
            self.flow_continuity_weight = default_weights.get('flow_continuity_weight', 0.15)
            self.waiting_pressure_weight = default_weights.get('waiting_pressure_weight', 0.10)
            self.persistence_weight = default_weights.get('persistence_weight', 0.10)
            logger.info("Using default OCI weights (calibration not run)")
        
        self.normalization_method = oci_config.get('normalization_method', 'zscore')  # 'zscore' or 'minmax'
    
    def compute_oci(self, weather_data: pd.DataFrame,
                   disruption_data: Optional[pd.DataFrame] = None,
                   operational_load_data: Optional[pd.DataFrame] = None,
                   h3_col: str = 'h3_cell',
                   timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute OCI for each watchlist node.
        
        OCI = f(weather_stress, disruption_presence, operational_load,
                flow_continuity, waiting_pressure, persistence)
        
        Args:
            weather_data: DataFrame with weather metrics (wind, precip, temp)
            disruption_data: Optional DataFrame with disruption events
            operational_load_data: Optional DataFrame with load_index, flow_index, wait_pressure
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            DataFrame with OCI scores per node/timestamp
        """
        # Group by H3 cell and timestamp
        grouped = weather_data.groupby([h3_col, timestamp_col])
        
        oci_rows = []
        
        for (h3_cell, timestamp), group in grouped:
            # 1. Weather stress component (0-1, higher = more stress = lower favorability)
            weather_stress = self._compute_weather_stress(group)
            
            # 2. Disruption component (0-1, higher = more disruption = lower favorability)
            if disruption_data is not None:
                disruption_score = self._compute_disruption_score(
                    h3_cell, timestamp, disruption_data, h3_col, timestamp_col
                )
            else:
                disruption_score = 0.0
            
            # 3. Operational load component (context modifier)
            if operational_load_data is not None:
                load_score, flow_score, wait_score = self._compute_operational_components(
                    h3_cell, timestamp, operational_load_data, h3_col, timestamp_col
                )
            else:
                load_score = 0.0
                flow_score = 0.0  # Default to no flow suppression
                wait_score = 0.0
            
            # 4. Persistence component (temporal aggregation)
            persistence_score = self._compute_persistence(
                h3_cell, timestamp, weather_data, disruption_data,
                h3_col, timestamp_col
            )
            
            # Combine components (invert so higher = more favorable)
            # Flow continuity acts as alarm suppressor (reduces stress if flow is healthy)
            # OCI = 1 - weighted_stress
            weighted_stress = (
                self.weather_weight * weather_stress +
                self.disruption_weight * disruption_score +
                self.operational_load_weight * load_score +
                self.waiting_pressure_weight * wait_score +
                self.persistence_weight * persistence_score
            )
            
            # Apply flow continuity as suppressor (healthy flow reduces effective stress)
            # flow_score: 1.0 = healthy flow (no suppression), <1.0 = flow degradation (no suppression)
            # We want: if flow is healthy (flow_index ≈ 1), reduce stress
            if flow_score < 0.5:  # flow_index is healthy (low score means good flow in our inverted logic)
                flow_suppression = 0.1  # Slight stress reduction for healthy flow
            else:
                flow_suppression = 0.0  # No suppression if flow is degraded
            
            weighted_stress = max(0.0, weighted_stress - flow_suppression)
            
            oci = 1.0 - np.clip(weighted_stress, 0.0, 1.0)
            
            oci_rows.append({
                h3_col: h3_cell,
                timestamp_col: timestamp,
                'oci': oci,
                'weather_stress': weather_stress,
                'disruption_score': disruption_score,
                'operational_load_score': load_score,
                'flow_continuity_score': flow_score,
                'waiting_pressure_score': wait_score,
                'persistence_score': persistence_score
            })
        
        oci_df = pd.DataFrame(oci_rows)
        
        # Normalize OCI if requested
        if self.normalization_method == 'zscore':
            oci_df['oci_zscore'] = self._normalize_zscore(oci_df['oci'])
        elif self.normalization_method == 'minmax':
            oci_df['oci_normalized'] = self._normalize_minmax(oci_df['oci'])
        
        return oci_df
    
    def _compute_weather_stress(self, weather_group: pd.DataFrame) -> float:
        """
        Compute weather stress component (0-1).
        
        Higher values = more adverse weather = lower operating favorability.
        """
        stress_components = []
        
        # Wind stress (extreme winds reduce favorability)
        if 'wind_anomaly' in weather_group.columns or 'wind_speed_ms' in weather_group.columns:
            wind_col = 'wind_speed_ms' if 'wind_speed_ms' in weather_group.columns else 'wind_anomaly'
            wind_values = weather_group[wind_col].dropna()
            if len(wind_values) > 0:
                # Normalize wind speed (assume >20 m/s is extreme)
                max_wind = wind_values.max()
                wind_stress = min(max_wind / 20.0, 1.0)
                stress_components.append(wind_stress)
        
        # Precipitation stress (extreme rain reduces favorability)
        if 'rain_anomaly' in weather_group.columns or 'precipitation_mm' in weather_group.columns:
            precip_col = 'precipitation_mm' if 'precipitation_mm' in weather_group.columns else 'rain_anomaly'
            precip_values = weather_group[precip_col].dropna()
            if len(precip_values) > 0:
                # Normalize precipitation (assume >50mm/day is extreme)
                max_precip = precip_values.max()
                precip_stress = min(max_precip / 50.0, 1.0)
                stress_components.append(precip_stress)
        
        # Temperature stress (extreme temps reduce favorability)
        if 'temp_anomaly' in weather_group.columns or 'temp_celsius' in weather_group.columns:
            temp_col = 'temp_celsius' if 'temp_celsius' in weather_group.columns else 'temp_anomaly'
            temp_values = weather_group[temp_col].dropna()
            if len(temp_values) > 0:
                # Normalize temperature deviation (assume >10C from 25C baseline is extreme)
                temp_mean = temp_values.mean()
                temp_stress = min(abs(temp_mean - 25.0) / 10.0, 1.0)
                stress_components.append(temp_stress)
        
        # Average stress components
        if stress_components:
            return np.mean(stress_components)
        else:
            return 0.0
    
    def _compute_disruption_score(self, h3_cell: str, timestamp: pd.Timestamp,
                                 disruption_data: pd.DataFrame,
                                 h3_col: str, timestamp_col: str) -> float:
        """
        Compute disruption score (0-1).
        
        Higher values = more disruption events = lower operating favorability.
        """
        # Check for disruption events in this cell/time window
        window_start = timestamp - pd.Timedelta(days=1)
        window_end = timestamp + pd.Timedelta(days=1)
        
        disruptions = disruption_data[
            (disruption_data[h3_col] == h3_cell) &
            (disruption_data[timestamp_col] >= window_start) &
            (disruption_data[timestamp_col] <= window_end)
        ]
        
        # Score based on event count (normalized)
        event_count = len(disruptions)
        # Assume >5 events in 2-day window is maximum disruption
        return min(event_count / 5.0, 1.0)
    
    def _compute_persistence(self, h3_cell: str, timestamp: pd.Timestamp,
                            weather_data: pd.DataFrame,
                            disruption_data: Optional[pd.DataFrame],
                            h3_col: str, timestamp_col: str) -> float:
        """
        Compute persistence score (0-1).
        
        Higher values = longer duration of adverse conditions = lower favorability.
        """
        # Look back 7 days for persistent conditions
        lookback_start = timestamp - pd.Timedelta(days=7)
        
        # Check weather persistence
        weather_window = weather_data[
            (weather_data[h3_col] == h3_cell) &
            (weather_data[timestamp_col] >= lookback_start) &
            (weather_data[timestamp_col] <= timestamp)
        ]
        
        # Count days with adverse weather (simplified: any extreme values)
        adverse_days = 0
        if len(weather_window) > 0:
            # Check for extreme values in any weather metric
            for col in ['wind_speed_ms', 'precipitation_mm', 'temp_celsius',
                       'wind_anomaly', 'rain_anomaly', 'temp_anomaly']:
                if col in weather_window.columns:
                    values = weather_window[col].dropna()
                    if len(values) > 0:
                        # Simple threshold: values > 2 std from mean
                        mean_val = values.mean()
                        std_val = values.std()
                        if std_val > 0:
                            extreme_count = ((values - mean_val).abs() > 2 * std_val).sum()
                            adverse_days += extreme_count
        
        # Normalize persistence (7 days = maximum)
        return min(adverse_days / 7.0, 1.0)
    
    def _normalize_zscore(self, values: pd.Series) -> pd.Series:
        """Normalize values to Z-scores."""
        mean_val = values.mean()
        std_val = values.std()
        if std_val > 0:
            return (values - mean_val) / std_val
        else:
            return pd.Series([0.0] * len(values), index=values.index)
    
    def _normalize_minmax(self, values: pd.Series) -> pd.Series:
        """Normalize values to [0,1] range."""
        min_val = values.min()
        max_val = values.max()
        if max_val > min_val:
            return (values - min_val) / (max_val - min_val)
        else:
            return pd.Series([0.5] * len(values), index=values.index)
    
    def _compute_operational_components(self, h3_cell: str, timestamp: pd.Timestamp,
                                       operational_load_data: pd.DataFrame,
                                       h3_col: str, timestamp_col: str) -> tuple:
        """
        Compute operational load components.
        
        Returns:
            (load_score, flow_score, wait_score) where:
            - load_score: 0-1 stress from high operational load (context modifier)
            - flow_score: 0-1 stress from flow degradation (alarm suppressor when low)
            - wait_score: 0-1 stress from waiting pressure (WATCH-level amplifier)
        """
        # Find matching operational load data
        window_start = timestamp - pd.Timedelta(days=1)
        window_end = timestamp + pd.Timedelta(days=1)
        
        op_data = operational_load_data[
            (operational_load_data[h3_col] == h3_cell) &
            (operational_load_data[timestamp_col] >= window_start) &
            (operational_load_data[timestamp_col] <= window_end)
        ]
        
        if len(op_data) == 0:
            return (0.0, 0.0, 0.0)
        
        # Get latest values
        latest = op_data.sort_values(timestamp_col).iloc[-1]
        
        # Check confidence level (if available)
        # LOW confidence (AISStream) data contributes less to OCI
        confidence = latest.get('confidence', 'HIGH')
        confidence_multiplier = 0.5 if confidence == 'LOW' else 1.0
        
        # 1. Load score: High load is context, not failure
        # load_index > 1.5 = high load, but this is just context
        load_index = latest.get('load_index', 1.0)
        if load_index > 1.5:
            load_score = min(0.3, (load_index - 1.5) / 2.0)  # Cap at 0.3 (context modifier)
        else:
            load_score = 0.0
        
        # Apply confidence multiplier (down-weight LOW confidence data)
        load_score = load_score * confidence_multiplier
        
        # 2. Flow score: Flow degradation is a stress indicator
        # flow_index < 0.7 = flow degradation
        # Note: AISStream data may have flow_index = 1.0 (default) - this is correct
        flow_index = latest.get('flow_index', 1.0)
        if flow_index < 0.7:
            flow_score = (0.7 - flow_index) / 0.7  # 0.0 to 1.0 stress
        else:
            flow_score = 0.0  # Healthy flow = no stress
        
        # Apply confidence multiplier (down-weight LOW confidence data)
        flow_score = flow_score * confidence_multiplier
        
        # 3. Wait score: Waiting pressure can raise to WATCH but not WARNING/CRITICAL alone
        # wait_pressure > 1.0 = elevated wait
        # Note: AISStream data may have wait_pressure = 0.0 (default) - this is correct
        wait_pressure = latest.get('wait_pressure', 0.0)
        if wait_pressure > 1.0:
            wait_score = min(0.2, wait_pressure / 3.0)  # Cap at 0.2 (WATCH-level only)
        else:
            wait_score = 0.0
        
        # Apply confidence multiplier (down-weight LOW confidence data)
        wait_score = wait_score * confidence_multiplier
        
        return (load_score, flow_score, wait_score)


if __name__ == "__main__":
    # Test OCI calculator
    calc = OCICalculator()
    
    # Sample weather data
    weather = pd.DataFrame({
        'h3_cell': ['a', 'a', 'b'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='D'),
        'wind_speed_ms': [5.0, 25.0, 10.0],  # Extreme wind on day 2
        'precipitation_mm': [10.0, 5.0, 60.0],  # Extreme rain on day 3
        'temp_celsius': [25.0, 30.0, 20.0]
    })
    
    oci_df = calc.compute_oci(weather)
    print("OCI scores:")
    print(oci_df)
