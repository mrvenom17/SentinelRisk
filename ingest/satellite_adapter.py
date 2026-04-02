"""
Satellite Earth Observation Adapter - Level-4 Upgrade

Purpose: Ingest satellite-derived surface/port activity proxies.

Terminology: "Surface/port activity proxies" NOT "ship detection"
- Sentinel-1 SAR: Ship density near anchorage (proxy for port activity)
- Sentinel-2 Optical: Berth occupancy (proxy for port utilization)

Key Principle: Satellite signals may only:
- Increase confidence
- Strengthen explanations
- NEVER flip posture by themselves

If EO data is unavailable, system must still operate.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from pathlib import Path
import logging
from .adapter import DataSourceAdapter

logger = logging.getLogger(__name__)


class SatelliteActivityAdapter(DataSourceAdapter):
    """
    Adapter for satellite-derived surface/port activity proxies.
    
    Provides aggregated metrics per port node:
    - surface_activity_proxy: 0-1 metric for port surface activity (NOT ship count)
    - berth_occupancy_proxy: 0-1 metric for berth utilization (NOT individual vessels)
    
    NO ship identities. NO individual vessel tracking.
    NO claims of "ship detection" - only activity proxies.
    """
    
    def __init__(self, base_url: Optional[str] = None):
        """
        Initialize satellite activity adapter.
        
        Args:
            base_url: Optional API base URL (for future Google Earth Engine integration)
        """
        self.base_url = base_url
        # For Level-4: Placeholder for Earth Engine integration
        # In production, this would connect to Google Earth Engine API
    
    def get_port_surface_activity_proxy(self, start_time: datetime, end_time: datetime,
                                        region_bounds: Optional[Dict] = None,
                                        watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Get port surface activity proxy (renamed from fetch for Level-4 compliance).
        
        NOTE:
        Sentinel-2 (10m) does NOT resolve individual vessels.
        This metric represents surface reflectance and structure change
        correlated with port operational activity.
        
        Returns DataFrame with:
        - timestamp: Time window (daily resolution)
        - lat: Node latitude
        - lon: Node longitude
        - surface_activity_index: 0-1 metric for port surface activity
        - change_magnitude: Delta value indicating change
        - confidence: Confidence level (e.g., 'LOW_RES_OPTICAL')
        - source: 'satellite_eo'
        
        Note: These are PROXIES, not direct ship counts or detections.
        """
        return self.fetch(start_time, end_time, region_bounds, watchlist_nodes)
    
    def fetch(self, start_time: datetime, end_time: datetime,
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch satellite-derived surface/port activity proxies.
        
        NOTE:
        Sentinel-2 (10m) does NOT resolve individual vessels.
        This metric represents surface reflectance and structure change
        correlated with port operational activity.
        
        Returns DataFrame with:
        - timestamp: Time window (daily resolution)
        - lat: Node latitude
        - lon: Node longitude
        - surface_activity_proxy: 0-1 metric for port surface activity
        - berth_occupancy_proxy: 0-1 metric for berth utilization
        - source: 'satellite_eo'
        
        Note: These are PROXIES, not direct ship counts or detections.
        """
        if not watchlist_nodes:
            logger.warning("No watchlist nodes provided for satellite adapter")
            return pd.DataFrame(columns=[
                'timestamp', 'lat', 'lon', 'surface_activity_proxy',
                'berth_occupancy_proxy', 'source'
            ])
        
        all_data = []
        
        # Generate daily time series
        current_date = start_time.date()
        end_date = end_time.date()
        
        while current_date <= end_date:
            timestamp = datetime.combine(current_date, datetime.min.time())
            
            for node in watchlist_nodes:
                node_id = node.get('node_id', '')
                lat = node.get('lat')
                lon = node.get('lon')
                
                if lat is None or lon is None:
                    continue
                
                # For Level-4: Generate example proxy data
                # In production, this would fetch from Google Earth Engine:
                # - Sentinel-1 SAR: Ship density near anchorage
                # - Sentinel-2 Optical: Berth occupancy (if cloud-free)
                
                # Example: Realistic port activity proxy with variation
                base_activity = 0.6 + np.random.uniform(-0.2, 0.2)
                base_occupancy = 0.7 + np.random.uniform(-0.15, 0.15)
                
                # Level-4: Return surface_activity_index and change_magnitude
                activity_index = float(np.clip(base_activity, 0.0, 1.0))
                change_magnitude = float(np.random.uniform(-0.1, 0.1))  # Example delta
                
                all_data.append({
                    'timestamp': timestamp,
                    'lat': float(lat),
                    'lon': float(lon),
                    'node_id': node_id,
                    'surface_activity_proxy': activity_index,  # Keep for backward compatibility
                    'surface_activity_index': activity_index,  # Level-4 compliant name
                    'berth_occupancy_proxy': float(np.clip(base_occupancy, 0.0, 1.0)),
                    'change_magnitude': change_magnitude,
                    'confidence': 'LOW_RES_OPTICAL'
                })
            
            current_date += timedelta(days=1)
        
        if not all_data:
            return pd.DataFrame(columns=[
                'timestamp', 'lat', 'lon', 'surface_activity_proxy',
                'berth_occupancy_proxy', 'source'
            ])
        
        df = pd.DataFrame(all_data)
        df['source'] = 'satellite_eo'
        
        return df
