from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Optional, List
import pandas as pd
import numpy as np
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class DataSourceAdapter(ABC):
    """Abstract adapter. Implementations must fetch raw facts only.

    fetch must return a DataFrame with at least these columns:
      - timestamp
      - lat
      - lon
      - source  (string identifier of the adapter)
      - any signal value columns (one or more)

    Adapters MUST NOT perform aggregation, interpretation, smoothing beyond
    what the source provides. They should return facts as-is.
    
    LEVEL-3: Adapters must use real, public, legally accessible data only.
    No synthetic data generators allowed.
    """

    @abstractmethod
    def fetch(self, start_time: datetime, end_time: datetime, 
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch raw data from the source.
        
        Args:
            start_time: Start of time range
            end_time: End of time range
            region_bounds: Optional geographic bounds
            watchlist_nodes: Optional list of watchlist nodes to fetch data for
        
        Returns:
            DataFrame with timestamp, lat, lon, signal columns, source
        """
        raise NotImplementedError()


class NASAWeatherAdapter(DataSourceAdapter):
    """
    NASA POWER (Prediction of Worldwide Energy Resources) weather adapter.
    
    Fetches real weather data from NASA POWER API:
    - Wind speed (m/s)
    - Precipitation (mm/day)
    - Temperature (Celsius)
    
    API: https://power.larc.nasa.gov/api/pages/
    Free, public, no authentication required.
    """
    
    def __init__(self, base_url: str = "https://power.larc.nasa.gov/api/temporal/daily/point"):
        self.base_url = base_url
    
    def fetch(self, start_time: datetime, end_time: datetime,
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch weather data from NASA POWER API.
        
        If watchlist_nodes provided, only fetch for those locations.
        Otherwise, use region_bounds to determine locations.
        """
        import requests
        
        if watchlist_nodes:
            # LEVEL-3: Only fetch for watchlist nodes
            locations = [(node['lat'], node['lon']) for node in watchlist_nodes]
        elif region_bounds:
            # Fallback: sample points in region (not ideal, but for backward compat)
            logger.warning("Using region_bounds instead of watchlist - not Level-3 compliant")
            lat_step = (region_bounds['north'] - region_bounds['south']) / 5
            lon_step = (region_bounds['east'] - region_bounds['west']) / 5
            locations = [
                (lat, lon)
                for lat in np.arange(region_bounds['south'], region_bounds['north'], lat_step)
                for lon in np.arange(region_bounds['west'], region_bounds['east'], lon_step)
            ]
        else:
            logger.error("No watchlist_nodes or region_bounds provided")
            return pd.DataFrame()
        
        all_data = []
        
        for lat, lon in locations:
            try:
                # NASA POWER API parameters
                params = {
                    'parameters': 'T2M,PRECTOTCORR,WS2M',  # Temp, Precip, Wind
                    'community': 'RE',
                    'longitude': lon,
                    'latitude': lat,
                    'start': start_time.strftime('%Y%m%d'),
                    'end': end_time.strftime('%Y%m%d'),
                    'format': 'JSON'
                }
                
                response = requests.get(self.base_url, params=params, timeout=30)
                response.raise_for_status()
                data = response.json()
                
                # Parse NASA POWER response
                if 'properties' in data and 'parameter' in data['properties']:
                    params_data = data['properties']['parameter']
                    
                    # Extract time series
                    dates = pd.to_datetime(list(params_data['T2M'].keys()), format='%Y%m%d')
                    
                    for date in dates:
                        date_str = date.strftime('%Y%m%d')
                        all_data.append({
                            'timestamp': date,
                            'lat': lat,
                            'lon': lon,
                            'temp_celsius': params_data['T2M'].get(date_str, np.nan),
                            'precipitation_mm': params_data['PRECTOTCORR'].get(date_str, np.nan),
                            'wind_speed_ms': params_data['WS2M'].get(date_str, np.nan)
                        })
            
            except Exception as e:
                logger.warning(f"Failed to fetch NASA POWER data for ({lat}, {lon}): {e}")
                continue
        
        if not all_data:
            logger.warning("No weather data fetched from NASA POWER")
            return pd.DataFrame()
        
        df = pd.DataFrame(all_data)
        df['source'] = 'nasa_power'
        
        return df


class ERA5WeatherAdapter(DataSourceAdapter):
    """
    ERA5 Reanalysis weather adapter (alternative to NASA POWER).
    
    Uses CDS API (requires registration but free):
    https://cds.climate.copernicus.eu/
    
    This is a placeholder - actual implementation requires CDS API key.
    """
    
    def fetch(self, start_time: datetime, end_time: datetime,
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch weather data from ERA5.
        
        NOTE: This requires CDS API registration and key.
        Placeholder implementation - connect to real CDS API in production.
        """
        logger.warning("ERA5 adapter not fully implemented - requires CDS API key")
        return pd.DataFrame()
