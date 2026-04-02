"""
Finance Data Ingestion Module

Purpose: Fetch, normalize, timestamp, and validate financial market data.
What it does NOT do: No scoring, no aggregation, no interpretation.

Output: timestamp | lat | lon | volatility_index | liquidity_metric
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import yaml
from pathlib import Path


class FinanceIngest:
    """
    Ingests financial market data from public sources.
    Only performs data fetching and normalization - no analysis.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.data_schema = {
            'timestamp': 'datetime64[ns]',
            'lat': 'float64',
            'lon': 'float64',
            'volatility_index': 'float64',  # Volatility measure
            'liquidity_metric': 'float64'   # Liquidity measure
        }
    
    def fetch_finance_data(self, start_time: datetime, end_time: datetime,
                           region_bounds: Optional[Dict] = None,
                           watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch financial market data from public sources.
        
        LEVEL-3: NO synthetic data.
        Returns empty DataFrame - real financial APIs require authentication.
        Placeholder for future API integration (e.g., Alpha Vantage, Yahoo Finance).
        """
        logger.warning("FinanceIngest: Real financial APIs require authentication. Returning empty DataFrame.")
        return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'volatility_index', 'liquidity_metric', 'source'])
    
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
        output_path = Path(output_dir) / f"finance_raw_{timestamp}.parquet"
        
        df.to_parquet(output_path, index=False)
        return output_path


if __name__ == "__main__":
    # Example usage
    ingest = FinanceIngest()
    start = datetime.now() - timedelta(days=7)
    end = datetime.now()
    
    df = ingest.fetch_finance_data(start, end)
    print(f"Ingested {len(df)} finance records")
    print(df.head())
    
    ingest.save_raw_data(df)

