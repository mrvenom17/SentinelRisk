"""
MarineSIa AIS Adapter - Primary AIS Source

Purpose: Fetch aggregated AIS data from MarineSIa API.

Design Rules:
- MarineSIa = primary (daily, delayed, authoritative)
- aisstream.io = secondary (gap-fill / fallback / confidence booster)
- Everything stays aggregated to port-day
- No raw AIS persisted
- Do NOT store raw vessel tracks
- Do NOT compute per-vessel behavior features
- Do NOT trigger alerts directly from AIS spikes
- Do NOT claim "real-time port monitoring"
"""

import os
import requests
import logging
import time
from typing import Dict, List, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class MarineSIaAdapter:
    """
    MarineSIa AIS adapter for fetching vessel position data.
    
    This is the PRIMARY AIS source that:
    - Fetches aggregated position data
    - Returns port-day summaries only
    - Never stores raw vessel tracks
    """
    
    BASE_URL = "https://api.marinesia.com/api/v1"
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize MarineSIa adapter.
        
        Args:
            api_key: Optional MarineSIa API key (from environment if not provided)
        """
        self.api_key = api_key or os.getenv("MARINESIA_API_KEY")
        if not self.api_key:
            logger.warning("MARINESIA_API_KEY not set - MarineSIa adapter will not be used")
    
    def fetch_positions(self, lat: float, lon: float, radius_km: float = 15.0,
                       start: Optional[datetime] = None, end: Optional[datetime] = None) -> Optional[List[Dict]]:
        """
        Fetch vessel positions from MarineSIa API.
        
        Uses the correct API endpoints:
        - /api/v1/vessel/nearby for current/recent data (bounding box)
        - /api/v1/vessel/location for historical data with date filters
        
        Args:
            lat: Latitude
            lon: Longitude
            radius_km: Search radius in kilometers
            start: Start datetime (defaults to 24h ago)
            end: End datetime (defaults to now)
        
        Returns:
            List of position records, or None if API key not set or request fails
        """
        if not self.api_key:
            return None
        
        if start is None:
            start = datetime.utcnow() - timedelta(days=1)
        if end is None:
            end = datetime.utcnow()
        
        headers = {"Authorization": f"Bearer {self.api_key}"}
        
        # Convert radius_km to degrees (approximate: 1 degree ≈ 111 km)
        radius_deg = radius_km / 111.0
        
        # Calculate bounding box and round to reasonable precision (avoid floating point issues)
        min_lat = round(lat - radius_deg, 6)
        max_lat = round(lat + radius_deg, 6)
        min_lon = round(lon - radius_deg, 6)
        max_lon = round(lon + radius_deg, 6)
        
        # Determine if we need historical data (more than 1 day ago) or current data
        days_ago = (datetime.utcnow() - start).days
        
        try:
            # Validate bounding box
            if min_lat >= max_lat or min_lon >= max_lon:
                logger.warning(f"Invalid bounding box: min_lat={min_lat}, max_lat={max_lat}, min_lon={min_lon}, max_lon={max_lon}")
                return None
            
            # Try multiple endpoint/parameter combinations
            # Strategy: Try /vessel/location first (most flexible), then fallback to /vessel/nearby with different params
            
            # Attempt 1: Use /vessel/location with bounding box (most reliable for historical data)
            url = f"{self.BASE_URL}/vessel/location"
            params = {
                "min_lat": min_lat,
                "max_lat": max_lat,
                "min_lon": min_lon,
                "max_lon": max_lon,
            }
            
            # Add date filters if provided
            if start and end:
                params["start"] = start.isoformat()
                params["end"] = end.isoformat()
            
            # Add pagination
            params["limit"] = 1000
            params["offset"] = 0
            
            logger.debug(f"MarineSIa API request (attempt 1): {url} with params: {params}")
            r = requests.get(url, headers=headers, params=params, timeout=30)
            
            # Handle rate limiting (429) with exponential backoff
            if r.status_code == 429:
                error_detail = r.text[:500] if r.text else "No error message"
                logger.warning(f"MarineSIa API rate limited (429): {error_detail}")
                
                # Check for Retry-After header
                retry_after = r.headers.get('Retry-After')
                if retry_after:
                    try:
                        wait_time = int(retry_after)
                    except ValueError:
                        wait_time = 60  # Default to 60 seconds
                else:
                    # Exponential backoff: 2^attempt seconds, max 60 seconds
                    wait_time = min(60, 2 ** 1)  # Start with 2 seconds
                
                logger.info(f"Rate limited - waiting {wait_time} seconds before retry")
                time.sleep(wait_time)
                
                # Retry once after waiting
                r = requests.get(url, headers=headers, params=params, timeout=30)
                if r.status_code == 429:
                    logger.warning(f"Still rate limited after retry - will try AISStream fallback")
                    return None
            
            # If 422, try alternative parameter formats
            if r.status_code == 422:
                error_detail = r.text[:500] if r.text else "No error message"
                logger.debug(f"MarineSIa API returned 422, trying alternatives. Error: {error_detail}")
                
                # Attempt 2: Try /vessel/nearby with bounding box (for current data)
                if days_ago <= 1:
                    url2 = f"{self.BASE_URL}/vessel/nearby"
                    params2 = {
                        "min_lat": min_lat,
                        "max_lat": max_lat,
                        "min_lon": min_lon,
                        "max_lon": max_lon,
                    }
                    logger.debug(f"MarineSIa API request (attempt 2): {url2} with params: {params2}")
                    r2 = requests.get(url2, headers=headers, params=params2, timeout=30)
                    if r2.status_code == 200:
                        r = r2
                        logger.debug("Attempt 2 succeeded: using /vessel/nearby")
                    else:
                        r = r2
                
                # Attempt 3: Try lat/lon/radius format if still failing
                if r.status_code == 422:
                    url3 = f"{self.BASE_URL}/vessel/location"
                    params3 = {
                        "lat": lat,
                        "lon": lon,
                        "radius": radius_km,  # API might expect km directly
                    }
                    if start and end:
                        params3["start"] = start.isoformat()
                        params3["end"] = end.isoformat()
                    logger.debug(f"MarineSIa API request (attempt 3): {url3} with params: {params3}")
                    r3 = requests.get(url3, headers=headers, params=params3, timeout=30)
                    if r3.status_code == 200:
                        r = r3
                        logger.debug("Attempt 3 succeeded: using lat/lon/radius format")
                    else:
                        r = r3
            
            # Final check - raise if still failing
            if r.status_code != 200:
                error_detail = r.text[:500] if r.text else "No error message"
                logger.warning(f"MarineSIa API returned {r.status_code}: {error_detail}")
                r.raise_for_status()
            
            data = r.json()
            
            # Parse MarineSIa response format
            # Expected format varies by endpoint:
            # - /vessel/nearby: {"vessels": [...]} or {"data": [...]}
            # - /vessel/location: {"locations": [...]} or {"data": [...]}
            positions = []
            if isinstance(data, dict):
                # Try common response formats
                positions = (
                    data.get("vessels", []) or
                    data.get("locations", []) or
                    data.get("data", []) or
                    data.get("positions", []) or
                    []
                )
            elif isinstance(data, list):
                positions = data
            
            if len(positions) > 0:
                logger.info(f"Fetched {len(positions)} AIS positions from MarineSIa (primary)")
            else:
                logger.debug(f"MarineSIa returned 0 positions")
            
            return positions
            
        except requests.exceptions.HTTPError as e:
            # Handle rate limiting separately
            if hasattr(e.response, 'status_code') and e.response.status_code == 429:
                error_detail = e.response.text[:500] if hasattr(e.response, 'text') else "Rate limited"
                logger.warning(f"MarineSIa API rate limited (429): {error_detail}")
                logger.warning("Will try AISStream fallback")
                return None
            
            # Log detailed error information for other HTTP errors
            if hasattr(e.response, 'text'):
                error_detail = e.response.text[:500]
                logger.warning(f"MarineSIa API HTTP error {e.response.status_code}: {error_detail}")
            else:
                logger.warning(f"MarineSIa API HTTP error: {e}")
            logger.warning("Will try AISStream fallback")
            return None
        except requests.exceptions.RequestException as e:
            logger.warning(f"MarineSIa API request failed: {e} - will try AISStream fallback")
            return None
        except Exception as e:
            logger.error(f"Error parsing MarineSIa response: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return None
    
    def fetch_for_port_day(self, lat: float, lon: float, date: datetime, radius_km: float = 15.0) -> Optional[List[Dict]]:
        """
        Fetch positions for a specific port and date.
        
        Args:
            lat: Latitude
            lon: Longitude
            date: Target date
            radius_km: Search radius in kilometers
        
        Returns:
            List of position records for that date, or None if unavailable
        """
        start = datetime.combine(date.date(), datetime.min.time())
        end = datetime.combine(date.date(), datetime.max.time())
        
        return self.fetch_positions(lat, lon, radius_km, start, end)
