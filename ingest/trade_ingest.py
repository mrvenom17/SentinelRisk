"""
Trade Data Ingestion Module - Level-3 Upgrade

Purpose: Fetch disruption proxy data (port notices, GDELT events).
LEVEL-3: NO trade volume or throughput data - use OCI instead.

What it does NOT do: No scoring, no aggregation, no interpretation.
NO economic volume claims allowed.

Output: timestamp | lat | lon | disruption_proxy | source
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import yaml
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class TradeIngest:
    """
    Ingests disruption proxy data from public sources.
    LEVEL-3: Does NOT fetch trade volume or throughput.
    Only disruption indicators (port notices, GDELT events).
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.data_schema = {
            'timestamp': 'datetime64[ns]',
            'lat': 'float64',
            'lon': 'float64',
            'disruption_proxy': 'float64'  # Binary or count of disruption events
        }
    
    def fetch_trade_data(self, start_time: datetime, end_time: datetime,
                        region_bounds: Optional[Dict] = None,
                        watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch disruption proxy data (port notices, GDELT events).
        
        LEVEL-3: NO synthetic trade volume data.
        Returns disruption indicators only.
        """
        # LEVEL-3: Use watchlist nodes if provided
        if watchlist_nodes:
            locations = watchlist_nodes
        elif region_bounds:
            # Fallback: create locations from region bounds (not ideal)
            logger.warning("Using region_bounds instead of watchlist - not Level-3 compliant")
            locations = [
                {'lat': region_bounds['south'] + (region_bounds['north'] - region_bounds['south']) / 2,
                 'lon': region_bounds['west'] + (region_bounds['east'] - region_bounds['west']) / 2}
            ]
        else:
            logger.warning("No watchlist_nodes or region_bounds provided")
            return pd.DataFrame()
        
        # For now, return empty DataFrame - disruption data comes from GDELT adapter
        # This module is kept for backward compatibility but should be replaced
        # with GDELT adapter in production
        
        logger.info("TradeIngest: Disruption data should come from GDELT adapter")
        return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'disruption_proxy', 'source'])
    
    def _normalize_and_validate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Normalize units and validate schema.
        
        Ensures:
        - All required columns present
        - Timestamps are datetime objects
        - Coordinates are valid
        - Metrics are non-negative
        """
        # Ensure timestamp is datetime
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
            try:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            except Exception:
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
        output_path = Path(output_dir) / f"trade_raw_{timestamp}.parquet"
        
        df.to_parquet(output_path, index=False)
        return output_path


if __name__ == "__main__":
    # Example usage
    ingest = TradeIngest()
    start = datetime.now() - timedelta(days=7)
    end = datetime.now()
    
    df = ingest.fetch_trade_data(start, end)
    print(f"Ingested {len(df)} trade records")
    print(df.head())
    
    ingest.save_raw_data(df)

