"""
OSINT Gating Function - Level-4 Upgrade

Purpose: Only emit disruption signals when multi-source confirmation,
persistence, or cross-signal concurrence is met.

Key Principle: Single-source OSINT signals are NOT sufficient.
Requires:
- Multi-source confirmation (≥2 independent sources)
- Persistence (≥N days of sustained signals)
- Cross-signal concurrence (OSINT + weather + AIS alignment)

This prevents false alarms from single-source noise.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import yaml
import logging

logger = logging.getLogger(__name__)


class OSINTGate:
    """
    OSINT gating function.
    
    Only emits disruption signals when confirmation criteria are met.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml", mode: str = "live"):
        """
        Initialize with configuration.
        
        Args:
            config_path: Path to configuration file
            mode: "live" or "backtest" - determines gating rules
        """
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.mode = mode.lower()
        gate_config = self.config.get('osint_gate', {})
        
        # Mode-specific gating rules
        if self.mode == "backtest":
            # Backtest mode: More lenient (≥1 source OR validated incident)
            self.min_sources = gate_config.get('min_sources_backtest', 1)  # Backtest: ≥1 source
            self.min_persistence_days = gate_config.get('min_persistence_days_backtest', 1)  # Backtest: ≥1 day
            self.require_cross_signal = gate_config.get('require_cross_signal_backtest', False)  # Backtest: cross-signal optional
            self.allow_validated_incidents = True  # Backtest: validated incidents bypass source requirement
        else:
            # Live mode: Strict (≥2 sources, persistence, cross-signal)
            self.min_sources = gate_config.get('min_sources', 2)  # Live: ≥2 sources
            self.min_persistence_days = gate_config.get('min_persistence_days', 2)  # Live: ≥2 days
            self.require_cross_signal = gate_config.get('require_cross_signal', True)  # Live: require cross-signal
            self.allow_validated_incidents = False  # Live: validated incidents still need multi-source
        
        self.confidence_threshold = gate_config.get('confidence_threshold', 0.6)  # Minimum confidence
    
    def gate_osint_signals(self, osint_df: pd.DataFrame,
                          weather_df: Optional[pd.DataFrame] = None,
                          ais_df: Optional[pd.DataFrame] = None,
                          port_id_col: str = 'port_id',
                          timestamp_col: str = 'timestamp',
                          event_type: Optional[str] = None) -> pd.DataFrame:
        """
        Gate OSINT signals based on confirmation criteria.
        
        Args:
            osint_df: DataFrame with OSINT disruption signals
            weather_df: Optional weather data for cross-signal confirmation
            ais_df: Optional AIS data for cross-signal confirmation
            port_id_col: Port identifier column name
            timestamp_col: Timestamp column name
        
        Returns:
            DataFrame with gated signals (only confirmed disruptions)
        """
        if osint_df.empty:
            return pd.DataFrame()
        
        osint_df = osint_df.copy()
        osint_df[timestamp_col] = pd.to_datetime(osint_df[timestamp_col])
        
        gated_signals = []
        
        # Group by port and date
        osint_df['date'] = osint_df[timestamp_col].dt.date
        grouped = osint_df.groupby([port_id_col, 'date'])
        
        for (port_id, date_val), group in grouped:
            # Check for validated incidents (port closures) - these bypass source requirement in backtest mode
            has_validated_incident = False
            if self.allow_validated_incidents and 'source' in group.columns:
                # Check if any source indicates a validated incident
                validated_sources = ['port_closure', 'validated_incident', 'closure']
                group_sources = group['source'].astype(str).str.lower()
                has_validated_incident = any(vs in group_sources.values for vs in validated_sources)
            
            # Check multi-source confirmation
            if 'source' in group.columns:
                sources = group['source'].unique()
            else:
                sources = []
            source_count = len(sources)
            
            # In backtest mode: allow if ≥1 source OR validated incident
            # In live mode: require ≥2 sources (validated incidents still need multi-source)
            if has_validated_incident and self.mode == "backtest":
                logger.debug(f"Port {port_id} on {date_val}: Validated incident - bypassing source requirement (backtest mode)")
                # Continue to persistence check
            elif source_count < self.min_sources:
                logger.debug(f"Port {port_id} on {date_val}: Insufficient sources ({source_count} < {self.min_sources})")
                continue
            
            # Check persistence
            port_history = osint_df[
                (osint_df[port_id_col] == port_id) &
                (osint_df['date'] >= date_val - timedelta(days=self.min_persistence_days)) &
                (osint_df['date'] <= date_val)
            ]
            
            persistence_days = len(port_history['date'].unique())
            
            if persistence_days < self.min_persistence_days:
                logger.debug(f"Port {port_id} on {date_val}: Insufficient persistence ({persistence_days} < {self.min_persistence_days})")
                continue
            
            # Step 3 (OPTIONAL): Event-type-aware gating
            # WEATHER → OSINT optional, STRIKE → OSINT required, CONGESTION → AIS + persistence sufficient
            if event_type:
                event_type_upper = event_type.upper()
                if event_type_upper == "WEATHER":
                    # Weather events: OSINT optional, rely on weather data
                    logger.debug(f"Port {port_id} on {date_val}: WEATHER event - OSINT optional")
                    # Skip cross-signal requirement for weather events
                    require_cross_signal_for_this = False
                elif event_type_upper == "STRIKE":
                    # Strike events: OSINT required (labor disputes need media confirmation)
                    logger.debug(f"Port {port_id} on {date_val}: STRIKE event - OSINT required")
                    require_cross_signal_for_this = True
                    # Ensure we have OSINT source
                    if source_count < 1:
                        logger.debug(f"Port {port_id} on {date_val}: STRIKE event requires OSINT source")
                        continue
                elif event_type_upper == "CONGESTION":
                    # Congestion events: AIS + persistence sufficient (operational data is primary)
                    logger.debug(f"Port {port_id} on {date_val}: CONGESTION event - AIS + persistence sufficient")
                    require_cross_signal_for_this = False
                    # AIS confirmation will be checked below
                else:
                    # Default: use configured cross-signal requirement
                    require_cross_signal_for_this = self.require_cross_signal
            else:
                # No event type specified: use configured requirement
                require_cross_signal_for_this = self.require_cross_signal
            
            # Check cross-signal concurrence if required
            if require_cross_signal_for_this:
                has_weather_confirmation = False
                has_ais_confirmation = False
                
                if weather_df is not None and not weather_df.empty:
                    # Find the port identifier column in weather_df
                    weather_port_col = None
                    if port_id_col in weather_df.columns:
                        weather_port_col = port_id_col
                    elif 'node_id' in weather_df.columns:
                        weather_port_col = 'node_id'
                    elif 'h3_cell' in weather_df.columns:
                        # For h3_cell, we need to map port_id to h3_cell (not directly comparable)
                        # Skip weather confirmation if only h3_cell available
                        weather_port_col = None
                    
                    weather_match = None
                    if weather_port_col:
                        weather_match = weather_df[
                            (weather_df[weather_port_col] == port_id) &
                            (pd.to_datetime(weather_df[timestamp_col]).dt.date == date_val)
                        ]
                    
                    if weather_match is not None and not weather_match.empty:
                        # Check for adverse weather conditions
                        wind_max = 0.0
                        if 'wind_speed_ms' in weather_match.columns:
                            wind_values = weather_match['wind_speed_ms'].dropna()
                            if len(wind_values) > 0:
                                wind_max = float(wind_values.max())
                        
                        precip_total = 0.0
                        if 'precipitation_mm' in weather_match.columns:
                            precip_values = weather_match['precipitation_mm'].dropna()
                            if len(precip_values) > 0:
                                precip_total = float(precip_values.sum())
                        
                        if wind_max > 20.0 or precip_total > 50.0:
                            has_weather_confirmation = True
                
                if ais_df is not None and not ais_df.empty:
                    # Find the port identifier column in ais_df
                    ais_port_col = None
                    if port_id_col in ais_df.columns:
                        ais_port_col = port_id_col
                    elif 'node_id' in ais_df.columns:
                        ais_port_col = 'node_id'
                    elif 'h3_cell' in ais_df.columns:
                        # For h3_cell, we need to map port_id to h3_cell (not directly comparable)
                        # Skip AIS confirmation if only h3_cell available
                        ais_port_col = None
                    
                    ais_match = None
                    if ais_port_col:
                        ais_match = ais_df[
                            (ais_df[ais_port_col] == port_id) &
                            (pd.to_datetime(ais_df[timestamp_col]).dt.date == date_val)
                        ]
                    
                    if ais_match is not None and not ais_match.empty:
                        # Check for flow degradation
                        if 'vessel_arrivals' in ais_match.columns and 'vessel_departures' in ais_match.columns:
                            arrivals_values = ais_match['vessel_arrivals'].dropna()
                            departures_values = ais_match['vessel_departures'].dropna()
                            
                            arrivals = float(arrivals_values.sum()) if len(arrivals_values) > 0 else 0.0
                            departures = float(departures_values.sum()) if len(departures_values) > 0 else 0.0
                            
                            if arrivals > 0 and departures / arrivals < 0.7:
                                has_ais_confirmation = True
                
                if not (has_weather_confirmation or has_ais_confirmation):
                    logger.debug(f"Port {port_id} on {date_val}: No cross-signal confirmation")
                    continue
            
            # Compute confidence score
            confidence = self._compute_confidence(
                source_count, persistence_days,
                has_weather_confirmation if self.require_cross_signal else True,
                has_ais_confirmation if self.require_cross_signal else True
            )
            
            if confidence < self.confidence_threshold:
                logger.debug(f"Port {port_id} on {date_val}: Confidence too low ({confidence:.2f} < {self.confidence_threshold})")
                continue
            
            # Signal passes gate - create gated record
            gated_record = {
                port_id_col: port_id,
                timestamp_col: group[timestamp_col].iloc[0],
                'date': date_val,
                'disruption_confirmed': True,
                'confidence': confidence,
                'source_count': source_count,
                'persistence_days': persistence_days,
                'has_weather_confirmation': has_weather_confirmation if self.require_cross_signal else None,
                'has_ais_confirmation': has_ais_confirmation if self.require_cross_signal else None,
                'gated_at': datetime.now()
            }
            
            gated_signals.append(gated_record)
            logger.info(f"Port {port_id} on {date_val}: OSINT signal gated (confidence: {confidence:.2f})")
        
        if not gated_signals:
            return pd.DataFrame()
        
        return pd.DataFrame(gated_signals)
    
    def _compute_confidence(self, source_count: int, persistence_days: int,
                           has_weather: bool, has_ais: bool) -> float:
        """
        Compute confidence score for gated signal.
        
        Returns:
            Confidence score [0, 1]
        """
        # Base confidence from source count
        source_score = min(source_count / 3.0, 1.0)  # Max at 3 sources
        
        # Persistence bonus
        persistence_score = min(persistence_days / 5.0, 1.0)  # Max at 5 days
        
        # Cross-signal bonus
        cross_signal_score = 0.0
        if has_weather:
            cross_signal_score += 0.2
        if has_ais:
            cross_signal_score += 0.2
        
        # Weighted combination
        confidence = (
            0.4 * source_score +
            0.3 * persistence_score +
            0.3 * cross_signal_score
        )
        
        return min(confidence, 1.0)
