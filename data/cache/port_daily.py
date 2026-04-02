"""
Port-Day Aggregation Cache - Level-4 Upgrade

Purpose: Normalize all inputs (AIS, satellite, weather, OSINT) into a single
{port, date} record with aggregated metrics only.

Key Principle: Collectors write aggregated metrics (counts, deltas, persistence),
NEVER raw tracks, images, or individual records.

Schema:
- port_id: Watchlist node identifier
- date: Date (YYYY-MM-DD)
- ais_arrivals: Count of vessel arrivals
- ais_departures: Count of vessel departures
- ais_vessels_in_port: Count of vessels in port
- ais_vessels_at_anchor: Count of vessels at anchor
- satellite_surface_activity: Proxy metric (0-1) for port surface activity
- weather_wind_max: Maximum wind speed (m/s)
- weather_precip_total: Total precipitation (mm)
- weather_temp_avg: Average temperature (C)
- osint_disruption_signals: Count of disruption-related OSINT signals
- osint_closure_notices: Count of official closure notices
- persistence_days: Days of sustained conditions
- last_updated: Timestamp of last update
- data_sources: List of sources contributing to this record
"""

import pandas as pd
import numpy as np
from datetime import datetime, date
from typing import Dict, List, Optional
from pathlib import Path
import logging
import json

logger = logging.getLogger(__name__)


class PortDailyCache:
    """
    Port-day aggregation cache.
    
    Normalizes all data sources into a single {port, date} record.
    All metrics are aggregated (counts, deltas, persistence) - no raw data.
    """
    
    def __init__(self, cache_path: str = "data/cache/port_daily.parquet"):
        """Initialize cache."""
        self.cache_path = Path(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Define schema
        self.schema = {
            'port_id': 'string',
            'date': 'datetime64[ns]',
            'ais_arrivals': 'int64',
            'ais_departures': 'int64',
            'ais_vessels_in_port': 'int64',
            'ais_vessels_at_anchor': 'int64',
            'satellite_surface_activity': 'float64',
            'weather_wind_max': 'float64',
            'weather_precip_total': 'float64',
            'weather_temp_avg': 'float64',
            'osint_disruption_signals': 'int64',
            'osint_closure_notices': 'int64',
            'persistence_days': 'int64',
            'last_updated': 'datetime64[ns]',
            'data_sources': 'string'  # JSON array of source names
        }
    
    def load_cache(self) -> pd.DataFrame:
        """Load existing cache."""
        if self.cache_path.exists():
            try:
                df = pd.read_parquet(self.cache_path)
                # Ensure date is datetime
                df['date'] = pd.to_datetime(df['date']).dt.date
                return df
            except Exception as e:
                logger.warning(f"Failed to load cache: {e}")
                return self._empty_cache()
        return self._empty_cache()
    
    def _empty_cache(self) -> pd.DataFrame:
        """Create empty cache with schema."""
        return pd.DataFrame(columns=list(self.schema.keys()))
    
    def save_cache(self, df: pd.DataFrame):
        """Save cache to disk."""
        if df.empty:
            return
        
        # Ensure date is datetime for parquet
        df_save = df.copy()
        df_save['date'] = pd.to_datetime(df_save['date'])
        
        # Ensure data_sources is string (JSON)
        if 'data_sources' in df_save.columns:
            df_save['data_sources'] = df_save['data_sources'].apply(
                lambda x: json.dumps(x) if isinstance(x, list) else x
            )
        
        df_save.to_parquet(self.cache_path, index=False)
        logger.info(f"Saved {len(df_save)} port-day records to cache")
    
    def aggregate_ais_data(self, ais_df: pd.DataFrame, 
                           port_id_col: str = 'node_id',
                           timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Aggregate AIS data to port-day level.
        
        Returns DataFrame with aggregated metrics per port per day.
        """
        if ais_df.empty:
            return pd.DataFrame()
        
        ais_df = ais_df.copy()
        ais_df[timestamp_col] = pd.to_datetime(ais_df[timestamp_col])
        ais_df['date'] = ais_df[timestamp_col].dt.date
        
        # Group by port and date
        grouped = ais_df.groupby([port_id_col, 'date'])
        
        aggregated = []
        for (port_id, date_val), group in grouped:
            # Get AIS metrics (check if columns exist)
            arrivals = group['vessel_arrivals'].sum() if 'vessel_arrivals' in group.columns else 0
            departures = group['vessel_departures'].sum() if 'vessel_departures' in group.columns else 0
            vessels_in_port = group['vessels_in_port'].max() if 'vessels_in_port' in group.columns and len(group) > 0 else 0
            vessels_at_anchor = group['vessels_at_anchor'].max() if 'vessels_at_anchor' in group.columns and len(group) > 0 else 0
            
            record = {
                'port_id': port_id,
                'date': date_val,
                'ais_arrivals': int(arrivals),
                'ais_departures': int(departures),
                'ais_vessels_in_port': int(vessels_in_port),
                'ais_vessels_at_anchor': int(vessels_at_anchor),
                'last_updated': datetime.now(),
                'data_sources': ['ais']
            }
            aggregated.append(record)
        
        return pd.DataFrame(aggregated)
    
    def aggregate_weather_data(self, weather_df: pd.DataFrame,
                               port_id_col: str = 'node_id',
                               timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Aggregate weather data to port-day level.
        
        Returns DataFrame with aggregated metrics per port per day.
        """
        if weather_df.empty:
            return pd.DataFrame()
        
        weather_df = weather_df.copy()
        weather_df[timestamp_col] = pd.to_datetime(weather_df[timestamp_col])
        weather_df['date'] = weather_df[timestamp_col].dt.date
        
        # Group by port and date
        grouped = weather_df.groupby([port_id_col, 'date'])
        
        aggregated = []
        for (port_id, date_val), group in grouped:
            # Get weather metrics (check if columns exist)
            wind_max = group['wind_speed_ms'].max() if 'wind_speed_ms' in group.columns and len(group) > 0 else 0.0
            precip_total = group['precipitation_mm'].sum() if 'precipitation_mm' in group.columns else 0.0
            temp_avg = group['temp_celsius'].mean() if 'temp_celsius' in group.columns and len(group) > 0 else 25.0
            
            record = {
                'port_id': port_id,
                'date': date_val,
                'weather_wind_max': float(wind_max),
                'weather_precip_total': float(precip_total),
                'weather_temp_avg': float(temp_avg),
                'last_updated': datetime.now(),
                'data_sources': ['weather']
            }
            aggregated.append(record)
        
        return pd.DataFrame(aggregated)
    
    def aggregate_osint_data(self, osint_df: pd.DataFrame,
                             port_id_col: str = 'node_id',
                             timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Aggregate OSINT data to port-day level.
        
        Returns DataFrame with aggregated metrics per port per day.
        """
        if osint_df.empty:
            return pd.DataFrame()
        
        osint_df = osint_df.copy()
        osint_df[timestamp_col] = pd.to_datetime(osint_df[timestamp_col])
        osint_df['date'] = osint_df[timestamp_col].dt.date
        
        # Group by port and date
        grouped = osint_df.groupby([port_id_col, 'date'])
        
        aggregated = []
        for (port_id, date_val), group in grouped:
            # Count disruption signals and closure notices
            # Check if columns exist and create boolean masks with correct index
            if 'event_type' in group.columns:
                disruption_mask = group['event_type'].str.contains('disruption|closure', case=False, na=False)
            else:
                disruption_mask = pd.Series([False] * len(group), index=group.index)
            
            if 'closure_status' in group.columns:
                closure_mask = group['closure_status'].str.contains('closed', case=False, na=False)
            else:
                closure_mask = pd.Series([False] * len(group), index=group.index)
            
            disruption_count = disruption_mask.sum()
            closure_count = closure_mask.sum()
            
            record = {
                'port_id': port_id,
                'date': date_val,
                'osint_disruption_signals': int(disruption_count),
                'osint_closure_notices': int(closure_count),
                'last_updated': datetime.now(),
                'data_sources': ['osint']
            }
            aggregated.append(record)
        
        return pd.DataFrame(aggregated)
    
    def merge_aggregations(self, *aggregated_dfs: pd.DataFrame) -> pd.DataFrame:
        """
        Merge multiple aggregated DataFrames into single port-day records.
        
        Combines AIS, weather, OSINT, satellite data into unified records.
        """
        if not aggregated_dfs:
            return pd.DataFrame()
        
        # Filter out empty DataFrames
        non_empty = [df for df in aggregated_dfs if not df.empty]
        if not non_empty:
            return pd.DataFrame()
        
        # Start with first non-empty DataFrame
        merged = non_empty[0].copy()
        
        # Merge remaining DataFrames
        for df in non_empty[1:]:
            # Merge on port_id and date
            merged = pd.merge(
                merged,
                df,
                on=['port_id', 'date'],
                how='outer',
                suffixes=('', '_new')
            )
            
            # Combine data_sources
            if 'data_sources' in merged.columns and 'data_sources_new' in merged.columns:
                def combine_data_sources(row):
                    """Combine data_sources from multiple DataFrames."""
                    sources1 = row['data_sources']
                    sources2 = row['data_sources_new']
                    
                    # Handle None, NaN, or empty values
                    if sources1 is None or (isinstance(sources1, float) and pd.isna(sources1)):
                        sources1 = []
                    elif not isinstance(sources1, list):
                        sources1 = [sources1] if sources1 else []
                    
                    if sources2 is None or (isinstance(sources2, float) and pd.isna(sources2)):
                        sources2 = []
                    elif not isinstance(sources2, list):
                        sources2 = [sources2] if sources2 else []
                    
                    # Combine and deduplicate
                    return list(set(sources1 + sources2))
                
                merged['data_sources'] = merged.apply(combine_data_sources, axis=1)
                merged = merged.drop(columns=['data_sources_new'])
            
            # Fill missing values
            for col in df.columns:
                if col not in ['port_id', 'date', 'data_sources']:
                    if col in merged.columns and f'{col}_new' in merged.columns:
                        merged[col] = merged[col].fillna(merged[f'{col}_new'])
                        merged = merged.drop(columns=[f'{col}_new'])
                    elif col not in merged.columns:
                        merged[col] = df[col]
        
        # Fill NaN values with defaults
        defaults = {
            'ais_arrivals': 0,
            'ais_departures': 0,
            'ais_vessels_in_port': 0,
            'ais_vessels_at_anchor': 0,
            'satellite_surface_activity': 0.0,
            'weather_wind_max': 0.0,
            'weather_precip_total': 0.0,
            'weather_temp_avg': 25.0,
            'osint_disruption_signals': 0,
            'osint_closure_notices': 0,
            'persistence_days': 0
        }
        
        for col, default_val in defaults.items():
            if col in merged.columns:
                merged[col] = merged[col].fillna(default_val)
        
        # Ensure data_sources is always a list
        if 'data_sources' in merged.columns:
            merged['data_sources'] = merged['data_sources'].apply(
                lambda x: x if isinstance(x, list) else (json.loads(x) if isinstance(x, str) else [])
            )
        else:
            merged['data_sources'] = merged.apply(lambda _: [], axis=1)
        
        # Set last_updated
        merged['last_updated'] = datetime.now()
        
        return merged
    
    def compute_persistence(self, df: pd.DataFrame, 
                          condition_col: str,
                          threshold: float = 0.5) -> pd.DataFrame:
        """
        Compute persistence days for a condition.
        
        Args:
            df: Port-day aggregated DataFrame
            condition_col: Column name to check for condition
            threshold: Threshold value for condition
        
        Returns:
            DataFrame with persistence_days column added
        """
        df = df.copy()
        df = df.sort_values(['port_id', 'date'])
        
        persistence = []
        for port_id in df['port_id'].unique():
            port_data = df[df['port_id'] == port_id].copy()
            
            port_persistence = []
            current_streak = 0
            
            for _, row in port_data.iterrows():
                # Check if condition column exists and value meets threshold
                if condition_col in row.index:
                    value = row[condition_col]
                    if pd.notna(value) and value >= threshold:
                        current_streak += 1
                    else:
                        current_streak = 0
                else:
                    current_streak = 0
                
                port_persistence.append(current_streak)
            
            persistence.extend(port_persistence)
        
        df['persistence_days'] = persistence
        return df
    
    def update_cache(self, new_records: pd.DataFrame):
        """
        Update cache with new records, merging with existing data.
        
        Args:
            new_records: DataFrame with new port-day records
        """
        existing = self.load_cache()
        
        if existing.empty:
            self.save_cache(new_records)
            return
        
        # Merge new records with existing
        # For same port+date, new records take precedence
        combined = pd.concat([existing, new_records], ignore_index=True)
        combined = combined.sort_values(['port_id', 'date', 'last_updated'])
        
        # Keep most recent record for each port+date
        combined = combined.drop_duplicates(subset=['port_id', 'date'], keep='last')
        
        self.save_cache(combined)
    
    def get_port_day_record(self, port_id: str, date: date) -> Optional[Dict]:
        """Get a single port-day record."""
        cache = self.load_cache()
        
        if cache.empty:
            return None
        
        record = cache[
            (cache['port_id'] == port_id) &
            (cache['date'] == date)
        ]
        
        if len(record) == 0:
            return None
        
        return record.iloc[0].to_dict()
    
    def get_port_history(self, port_id: str, days: int = 30) -> pd.DataFrame:
        """Get historical records for a port."""
        cache = self.load_cache()
        
        if cache.empty:
            return pd.DataFrame()
        
        end_date = date.today()
        start_date = end_date - pd.Timedelta(days=days)
        
        port_data = cache[
            (cache['port_id'] == port_id) &
            (cache['date'] >= start_date) &
            (cache['date'] <= end_date)
        ]
        
        return port_data.sort_values('date')
