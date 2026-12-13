"""
AISStream.io Adapter - Secondary AIS Source

Purpose: Gap-fill / fallback / confidence booster for AIS data.

Design Rules (v1.0):
- IMF PortWatch is the primary port-activity source; MarineSIa and AISStream are
  optional gap-fill sources used only when their API keys are configured.
- AISStream is real-time: snapshots are only ever attributed to today's UTC date
  (fetch_snapshot refuses historical target dates).
- Everything stays aggregated to port-day; no raw AIS persisted.

Implementation:
- Connect to WebSocket
- Listen briefly (2-5 minutes per port)
- Count vessel messages inside AOI
- Discard raw messages immediately
"""

from __future__ import annotations

import json
import time
import os
import logging
from collections import Counter
from typing import Dict, Optional
from datetime import date, datetime, timezone

logger = logging.getLogger(__name__)


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def is_live_date(target_date) -> bool:
    """AISStream is a real-time stream: a snapshot may only describe today's (UTC) date."""
    if target_date is None:
        return True
    d = target_date.date() if isinstance(target_date, datetime) else target_date
    return d == utc_today()


class AISStreamAdapter:
    """
    AISStream.io adapter for gap-filling AIS data.
    
    This is a SECONDARY source that:
    - Fills gaps when PortWatch data is missing for the current day
    - Provides short-window snapshots
    - Never overrides PortWatch data
    - Only contributes to confidence when combined with other signals
    """
    
    WS_URL = "wss://stream.aisstream.io/v0/stream"
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize AISStream adapter.
        
        Args:
            api_key: Optional AISStream API key (from environment if not provided)
        """
        self.api_key = api_key or os.getenv("AISSTREAM_API_KEY")
        if not self.api_key:
            logger.warning("AISSTREAM_API_KEY not set - aisstream adapter will not be used")
    
    def fetch_snapshot(self, lat: float, lon: float, radius_km: float = 15.0,
                      duration_sec: int = 180, target_date=None) -> Optional[Dict]:
        """
        Fetch short-window AIS snapshot from aisstream.io.
        
        Args:
            lat: Latitude
            lon: Longitude
            radius_km: Search radius in kilometers
            duration_sec: Listening duration in seconds (default 180 = 3 minutes)
        
        Returns:
            Aggregated snapshot dict with:
            - ship_count: Number of unique vessels
            - message_volume: Total message count
            - source: "aisstream_snapshot"
            Or None if API key not set or connection fails
        """
        if not is_live_date(target_date):
            # Never stamp a real-time snapshot onto a historical (backtest) date.
            logger.debug(f"AISStream refused snapshot for historical date {target_date}")
            return None
        if not self.api_key:
            return None
        
        try:
            import websocket
            
            vessels = Counter()
            message_count = 0
            start_time = time.time()
            ws_connected = False
            
            def on_message(ws, message):
                nonlocal message_count
                try:
                    msg = json.loads(message)
                    if "PositionReport" in msg.get("MessageType", ""):
                        mmsi = msg.get("MetaData", {}).get("MMSI")
                        if mmsi:
                            vessels[mmsi] += 1
                            message_count += 1
                except Exception as e:
                    logger.debug(f"Error parsing AISStream message: {e}")
            
            def on_open(ws):
                nonlocal ws_connected
                # Subscribe to bounding box
                # Convert radius_km to degrees (approximate: 1 degree ≈ 111 km)
                radius_deg = radius_km / 111.0
                
                subscribe = {
                    "APIKey": self.api_key,
                    "BoundingBoxes": [[
                        [lat - radius_deg, lon - radius_deg],
                        [lat + radius_deg, lon + radius_deg]
                    ]]
                }
                ws.send(json.dumps(subscribe))
                ws_connected = True
                logger.debug(f"Connected to AISStream, listening for {duration_sec}s")
            
            def on_error(ws, error):
                logger.warning(f"AISStream WebSocket error: {error}")
                nonlocal ws_connected
                ws_connected = False
            
            def on_close(ws, close_status_code, close_msg):
                logger.debug(f"AISStream WebSocket closed (code: {close_status_code}, msg: {close_msg})")
                nonlocal ws_connected
                ws_connected = False
            
            # Create WebSocket connection
            ws = websocket.WebSocketApp(
                self.WS_URL,
                on_open=on_open,
                on_message=on_message,
                on_error=on_error,
                on_close=on_close
            )
            
            # Run for specified duration
            # Note: run_forever() blocks, so we use threading or timeout
            import threading
            
            def run_ws():
                try:
                    ws.run_forever()
                except Exception as e:
                    logger.debug(f"AISStream WebSocket run error: {e}")
            
            ws_thread = threading.Thread(target=run_ws, daemon=True)
            ws_thread.start()
            
            # Wait for connection with timeout
            connection_timeout = 15  # Increased timeout
            elapsed = 0
            while not ws_connected and elapsed < connection_timeout:
                time.sleep(0.1)
                elapsed += 0.1
            
            if not ws_connected:
                logger.warning(f"AISStream WebSocket connection timeout after {connection_timeout}s")
                try:
                    ws.close()
                except:
                    pass
                return None
            
            # Listen for specified duration, but monitor connection
            listen_start = time.time()
            while (time.time() - listen_start) < duration_sec:
                if not ws_connected:
                    # Connection lost during listening - try to reconnect briefly
                    logger.debug("AISStream connection lost during listening, attempting reconnection...")
                    time.sleep(1)
                    if not ws_connected:
                        logger.warning("AISStream connection lost and reconnection failed")
                        break
                time.sleep(min(1.0, duration_sec - (time.time() - listen_start)))
            
            # Close connection gracefully
            try:
                ws.close()
            except:
                pass
            ws_thread.join(timeout=5)
            
            elapsed_time = time.time() - start_time
            
            if len(vessels) > 0:
                logger.info(f"AISStream snapshot: {len(vessels)} vessels, {message_count} messages in {elapsed_time:.1f}s")
                return {
                    "ship_count": len(vessels),
                    "message_volume": message_count,
                    "source": "aisstream_snapshot",
                    "duration_sec": elapsed_time,
                    "timestamp": datetime.now()
                }
            else:
                logger.debug(f"AISStream snapshot: No vessels detected in {elapsed_time:.1f}s")
                return None
                
        except ImportError:
            logger.warning("websocket-client not installed - install with: pip install websocket-client")
            return None
        except Exception as e:
            logger.warning(f"AISStream fetch failed: {e}")
            return None
    
    def aggregate_snapshot(self, snapshot: Dict) -> Dict:
        """
        Aggregate AISStream snapshot to port-day metrics.
        
        Note: AISStream provides limited data:
        - Only ship count estimate
        - No anchored ratio (unknown)
        - No flow delta (unknown)
        - Lower confidence
        
        Args:
            snapshot: Snapshot dict from fetch_snapshot()
        
        Returns:
            Aggregated metrics dict compatible with PortAISCache schema
        """
        if not snapshot:
            return {
                "ship_count": 0,
                "anchored_ratio": None,  # unknown
                "inbound_outbound_delta": 0,  # unknown
                "confidence": "LOW",
                "source": "aisstream"
            }
        
        return {
            "ship_count": snapshot.get("ship_count", 0),
            "anchored_ratio": None,  # unknown from snapshot
            "inbound_outbound_delta": 0,  # unknown from snapshot
            "confidence": "LOW",  # aisstream is secondary source
            "source": "aisstream",
            "message_volume": snapshot.get("message_volume", 0),
            "duration_sec": snapshot.get("duration_sec", 0)
        }
