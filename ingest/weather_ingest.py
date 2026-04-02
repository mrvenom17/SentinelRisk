"""
Weather Data Ingestion Module

Purpose: Fetch, normalize, timestamp, and validate weather data.
What it does NOT do: No scoring, no aggregation, no interpretation.

Output: timestamp | lat | lon | temp_anomaly | rain_anomaly | wind_anomaly
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import yaml
from pathlib import Path
import logging
from .adapter import DataSourceAdapter, NASAWeatherAdapter

logger = logging.getLogger(__name__)


class WeatherIngest:
    """Weather ingest that follows the locked ingestion contract.

    LEVEL-3: Uses real weather data sources only (NASA POWER, ERA5).
    No synthetic data generators allowed.

    Input: (start_time, end_time, region_bounds, watchlist_nodes)
    Output: DataFrame with columns: timestamp, lat, lon, <signal columns...>, source

    The ingest delegates fetching to a DataSourceAdapter instance which is
    responsible for pulling facts from a real provider (NASA POWER/ERA5).
    This class normalizes and validates the raw facts and persists them.
    It MUST NOT aggregate or interpret data.
    """

    def __init__(self, config_path: str = "config/settings.yaml", adapter: Optional[DataSourceAdapter] = None):
        """Initialize with configuration and real weather adapter.

        LEVEL-3: Default adapter is NASA POWER (real data).
        No synthetic adapters allowed.
        """
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)

        # LEVEL-3: Use real adapter only
        self.adapter: DataSourceAdapter = adapter if adapter is not None else NASAWeatherAdapter()
        
        if adapter is None:
            logger.info("Using NASA POWER weather adapter (real data)")

        # core schema enforced in normalization
        self.data_schema = {
            'timestamp': 'datetime64[ns]',
            'lat': 'float64',
            'lon': 'float64',
            # signal columns (e.g., temp_anomaly) are flexible
        }
    
    def fetch_weather_data(self, start_time: datetime, end_time: datetime,
                           region_bounds: Optional[Dict] = None,
                           watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """Fetch raw weather facts via the configured adapter and normalize.

        LEVEL-3: Prefer watchlist_nodes over region_bounds.
        Adapter.fetch must return raw facts (no aggregation). This method will
        attach/ensure required columns and perform lightweight normalization
        (types / coordinate validation) only.
        """
        raw = self.adapter.fetch(start_time, end_time, region_bounds, watchlist_nodes)
        
        # Convert NASA POWER columns to anomaly format if needed
        # (Normalize temp, precip, wind to anomaly signals)
        if 'temp_celsius' in raw.columns:
            # For now, use raw values - anomaly computation happens later
            raw['temp_anomaly'] = raw['temp_celsius']
        if 'precipitation_mm' in raw.columns:
            raw['rain_anomaly'] = raw['precipitation_mm']
        if 'wind_speed_ms' in raw.columns:
            raw['wind_anomaly'] = raw['wind_speed_ms']

        # Ensure the adapter returned the mandatory 'source' column
        if 'source' not in raw.columns:
            raw['source'] = getattr(self.adapter, '__class__', type(self.adapter)).__name__

        return self._normalize_and_validate(raw)
    
    def _normalize_and_validate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize units and validate schema.
        
        Ensures:
        - All required columns present
        - Timestamps are datetime objects
        - Coordinates are valid (-90 to 90 for lat, -180 to 180 for lon)
        - No null values in critical fields
        """
        # Handle empty DataFrame
        if df.empty:
            logger.warning("Empty DataFrame received - returning empty DataFrame with required columns")
            return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'source'])
        
        # Ensure timestamp is datetime
        if 'timestamp' not in df.columns:
            logger.error("DataFrame missing required 'timestamp' column")
            return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'source'])
        
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        
        # Validate coordinates
        df = df[
            (df['lat'] >= -90) & (df['lat'] <= 90) &
            (df['lon'] >= -180) & (df['lon'] <= 180)
        ]
        
        # Ensure required core columns exist
        for col in ['timestamp', 'lat', 'lon', 'source']:
            if col not in df.columns:
                raise ValueError(f"Missing required column: {col}")
        
        # Remove rows with null critical fields
        df = df.dropna(subset=['timestamp', 'lat', 'lon'])
        
        # Do not invent values. Normalize numeric signal columns if present.
        for col in df.columns:
            if col in ['timestamp', 'lat', 'lon', 'source']:
                continue
            # If numeric-like, coerce to float where possible, but preserve NaNs
            try:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            except Exception:
                # keep original type for non-numeric signals
                pass

        # Ensure correct dtypes for core columns
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df['lat'] = df['lat'].astype('float64')
        df['lon'] = df['lon'].astype('float64')
        df['source'] = df['source'].astype('string')
        
        return df
    
    def save_raw_data(self, df: pd.DataFrame, output_dir: str = "data/raw"):
        """Save raw ingested data to disk."""
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = Path(output_dir) / f"weather_raw_{timestamp}.parquet"
        
        df.to_parquet(output_path, index=False)
        return output_path


if __name__ == "__main__":
    # Example usage
    ingest = WeatherIngest()
    start = datetime.now() - timedelta(days=7)
    end = datetime.now()
    
    df = ingest.fetch_weather_data(start, end)
    print(f"Ingested {len(df)} weather records")
    print(df.head())
    
    ingest.save_raw_data(df)

