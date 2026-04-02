"""
AIS Port-Level Aggregation Cache - Level-4 Requirement

Purpose: Daily aggregated AIS cache per port.
Prevents API abuse and stabilizes free-tier usage.

MANDATORY: No raw AIS points stored. Only aggregated metrics.
"""

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Optional
import logging
import pandas as pd

logger = logging.getLogger(__name__)


class PortAISCache:
    """
    Daily aggregated AIS cache per port.
    Prevents API abuse and stabilizes free-tier usage.
    
    Stores only aggregated metrics, never raw AIS points.
    """
    
    CACHE_DIR = "data/ais_cache"
    
    def __init__(self, cache_dir: str = None):
        """
        Initialize AIS cache.
        
        Args:
            cache_dir: Optional custom cache directory
        """
        self.CACHE_DIR = cache_dir or self.CACHE_DIR
        os.makedirs(self.CACHE_DIR, exist_ok=True)
        logger.info(f"AIS cache initialized at {self.CACHE_DIR}")
    
    def _cache_key(self, port_id: str, date: str) -> str:
        """
        Generate cache key for port and date.
        
        Args:
            port_id: Port identifier
            date: Date string (YYYY-MM-DD)
        
        Returns:
            MD5 hash of cache key
        """
        key = f"{port_id}_{date}"
        return hashlib.md5(key.encode()).hexdigest()
    
    def get(self, port_id: str, date: str) -> Optional[Dict]:
        """
        Get cached AIS summary for port and date.
        
        Args:
            port_id: Port identifier
            date: Date string (YYYY-MM-DD)
        
        Returns:
            Cached summary dict or None if not found
        """
        key = self._cache_key(port_id, date)
        path = Path(self.CACHE_DIR) / f"{key}.json"
        
        if path.exists():
            try:
                with open(path, 'r') as f:
                    data = json.load(f)
                    logger.debug(f"Cache hit: {port_id} on {date}")
                    return data
            except Exception as e:
                logger.warning(f"Failed to read cache for {port_id} on {date}: {e}")
                return None
        
        return None
    
    def set(self, port_id: str, date: str, summary: Dict):
        """
        Cache AIS summary for port and date.
        
        Args:
            port_id: Port identifier
            date: Date string (YYYY-MM-DD)
            summary: Aggregated AIS summary dict
        """
        key = self._cache_key(port_id, date)
        path = Path(self.CACHE_DIR) / f"{key}.json"
        
        try:
            with open(path, 'w') as f:
                json.dump(summary, f, indent=2)
            logger.debug(f"Cached AIS summary: {port_id} on {date}")
        except Exception as e:
            logger.error(f"Failed to write cache for {port_id} on {date}: {e}")
    
    def fetch_raw_ais(self, lat: float, lon: float, radius_deg: float = 0.15, 
                     target_date: Optional[datetime] = None) -> List[Dict]:
        """
        Fetch raw AIS data from MarineSIa API (PRIMARY source).
        
        CRITICAL: This is the PRIMARY AIS source.
        AISStream is only used as fallback if MarineSIa fails or returns sparse data.
        
        Priority order:
        1. MarineSIa (primary)
        2. AISStream (secondary fallback)
        
        Args:
            lat: Latitude
            lon: Longitude
            radius_deg: Search radius in degrees (~15km)
            target_date: Optional target date (defaults to yesterday)
        
        Returns:
            List of raw AIS record dicts, or empty list if unavailable
        """
        from datetime import datetime, timedelta
        
        if target_date is None:
            target_date = datetime.utcnow() - timedelta(days=1)
        
        # Convert radius_deg to km (approximate: 1 degree ≈ 111 km)
        radius_km = radius_deg * 111.0
        
        # Try MarineSIa first (primary)
        try:
            from ingest.marinesia_adapter import MarineSIaAdapter
            
            marinesia = MarineSIaAdapter()
            positions = marinesia.fetch_for_port_day(lat, lon, target_date, radius_km)
            
            if positions and len(positions) > 0:
                logger.info(f"Fetched {len(positions)} AIS positions from MarineSIa (primary)")
                return positions
            else:
                logger.debug(f"MarineSIa returned 0 positions - may use AISStream fallback")
                return []
                
        except ImportError:
            logger.debug("MarineSIa adapter not available")
            return []
        except Exception as e:
            logger.warning(f"MarineSIa fetch failed: {e} - will try AISStream fallback")
            return []
    
    def fetch_aisstream_snapshot(self, lat: float, lon: float, radius_km: float = 15.0) -> Optional[Dict]:
        """
        Fetch AIS snapshot from AISStream.io (SECONDARY source).
        
        This is ONLY used when:
        - MarineSIa data is missing/sparse
        - As gap-fill or confidence booster
        
        Args:
            lat: Latitude
            lon: Longitude
            radius_km: Search radius in kilometers
        
        Returns:
            Aggregated snapshot dict or None if unavailable
        """
        try:
            from ingest.aisstream_adapter import AISStreamAdapter
            
            adapter = AISStreamAdapter()
            snapshot = adapter.fetch_snapshot(lat, lon, radius_km, duration_sec=180)
            
            if snapshot:
                # Aggregate snapshot to port-day metrics
                aggregated = adapter.aggregate_snapshot(snapshot)
                logger.info(f"AISStream snapshot: {aggregated.get('ship_count', 0)} vessels (secondary source)")
                return aggregated
            else:
                return None
                
        except ImportError:
            logger.debug("AISStream adapter not available (websocket-client not installed)")
            return None
        except Exception as e:
            logger.warning(f"AISStream fetch failed: {e}")
            return None
    
    def summarize(self, raw_ais_records: List[Dict]) -> Dict:
        """
        Convert raw AIS records into operational metrics.
        
        DO NOT CHANGE THIS LOGIC - it's the aggregation contract.
        
        CRITICAL: Do NOT store raw vessel tracks.
        Do NOT compute per-vessel behavior features.
        Do NOT trigger alerts directly from AIS spikes.
        
        Args:
            raw_ais_records: List of raw AIS record dicts
        
        Returns:
            Aggregated summary dict with:
            - ship_count: Total number of vessels
            - anchored_ratio: Ratio of anchored vessels
            - inbound_outbound_delta: Flow delta (inbound - outbound)
            - confidence: "HIGH" for MarineSIa, "LOW" for AISStream
        """
        if not raw_ais_records:
            return {
                "ship_count": 0,
                "anchored_ratio": 0.0,
                "inbound_outbound_delta": 0,
                "confidence": "LOW"
            }
        
        # Convert to DataFrame for easier processing
        df = pd.DataFrame(raw_ais_records)
        
        # Determine source confidence
        # If records have full data (speed, course), it's from MarineSIa (HIGH confidence)
        # If records are sparse (only ship_count), it's from AISStream (LOW confidence)
        has_full_data = "speed" in df.columns and "course" in df.columns
        confidence = "HIGH" if has_full_data else "LOW"
        
        # Calculate anchored ratio (speed < 0.5 knots)
        if "speed" in df.columns:
            anchored = df["speed"].astype(float) < 0.5
            anchored_ratio = anchored.mean() if len(df) > 0 else 0.0
        else:
            anchored_ratio = None  # Unknown from AISStream snapshot
        
        # Calculate flow delta (inbound - outbound)
        if "course" in df.columns:
            inbound = (df["course"].astype(float) < 180).sum()
            outbound = (df["course"].astype(float) >= 180).sum()
            flow_delta = inbound - outbound
        else:
            flow_delta = 0  # Unknown from AISStream snapshot
        
        summary = {
            "ship_count": len(df),
            "anchored_ratio": float(anchored_ratio) if anchored_ratio is not None else None,
            "inbound_outbound_delta": int(flow_delta),
            "confidence": confidence
        }
        
        return summary
    
    def _anchored_ratio(self, records: List[Dict]) -> float:
        """
        Calculate ratio of anchored vessels.
        
        Anchored = speed < 0.5 knots (stationary or near-stationary)
        
        Args:
            records: List of AIS record dicts
        
        Returns:
            Ratio of anchored vessels [0, 1]
        """
        if not records:
            return 0.0
        
        anchored = [r for r in records if r.get("speed", 1.0) < 0.5]
        return len(anchored) / len(records)
    
    def _flow_delta(self, records: List[Dict]) -> int:
        """
        Calculate flow delta (inbound - outbound).
        
        Uses course angle to determine direction:
        - Course < 180° = inbound (approaching port)
        - Course >= 180° = outbound (leaving port)
        
        Args:
            records: List of AIS record dicts
        
        Returns:
            Flow delta (positive = more inbound, negative = more outbound)
        """
        inbound = sum(1 for r in records if r.get("course", 0) < 180)
        outbound = sum(1 for r in records if r.get("course", 0) >= 180)
        return inbound - outbound
    
    def clear_cache(self, port_id: Optional[str] = None, days_old: Optional[int] = None):
        """
        Clear cache entries.
        
        Args:
            port_id: Optional port ID to clear (if None, clears all)
            days_old: Optional age threshold in days (if None, clears all matching)
        """
        cache_path = Path(self.CACHE_DIR)
        if not cache_path.exists():
            return
        
        cleared = 0
        for cache_file in cache_path.glob("*.json"):
            try:
                with open(cache_file, 'r') as f:
                    data = json.load(f)
                    cache_port_id = data.get('port_id')
                    cache_date = data.get('date')
                    
                    # Check if should clear
                    should_clear = True
                    if port_id and cache_port_id != port_id:
                        should_clear = False
                    if days_old and cache_date:
                        cache_dt = datetime.fromisoformat(cache_date)
                        age_days = (datetime.now() - cache_dt).days
                        if age_days < days_old:
                            should_clear = False
                    
                    if should_clear:
                        cache_file.unlink()
                        cleared += 1
            except Exception as e:
                logger.warning(f"Failed to process cache file {cache_file}: {e}")
        
        logger.info(f"Cleared {cleared} cache entries")
