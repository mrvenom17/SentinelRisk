"""
OSINT Event Gating - Level-4 Requirement

Purpose: Filters noisy OSINT into operationally relevant events.

MANDATORY: Single-source OSINT signals are NOT sufficient.
Requires multi-source confirmation or persistence.
"""

from datetime import timedelta, datetime
from typing import List, Dict
import logging

logger = logging.getLogger(__name__)


class OSINTGate:
    """
    Filters noisy OSINT into operationally relevant events.
    
    Only passes events that meet confirmation criteria:
    - Multi-source confirmation (≥2 independent sources)
    - Persistence (≥48 hours of sustained signals)
    """
    
    def __init__(self, min_sources: int = 2, persistence_hours: int = 48):
        """
        Initialize OSINT gate.
        
        Args:
            min_sources: Minimum number of independent sources required
            persistence_hours: Minimum persistence duration in hours
        """
        self.min_sources = min_sources
        self.persistence_hours = persistence_hours
    
    def is_valid_event(self, events: List[Dict]) -> bool:
        """
        Check if OSINT events meet gating criteria.
        
        Args:
            events: List of OSINT event dicts with 'timestamp' and 'source' keys
        
        Returns:
            True if events pass gate, False otherwise
        """
        if not events:
            return False
        
        # Check multi-source confirmation
        if len(events) >= self.min_sources:
            # Count unique sources
            sources = set(e.get('source', 'unknown') for e in events)
            if len(sources) >= self.min_sources:
                logger.debug(f"Event passed gate: {len(sources)} independent sources")
                return True
        
        # Check persistence
        if self._persistent(events, hours=self.persistence_hours):
            logger.debug(f"Event passed gate: persistent for {self.persistence_hours} hours")
            return True
        
        logger.debug(f"Event failed gate: insufficient sources or persistence")
        return False
    
    def _persistent(self, events: List[Dict], hours: int) -> bool:
        """
        Check if events show persistence over time.
        
        Args:
            events: List of OSINT event dicts
            hours: Minimum persistence duration in hours
        
        Returns:
            True if events span at least 'hours' duration
        """
        if len(events) < 2:
            return False
        
        # Extract and sort timestamps
        timestamps = []
        for event in events:
            ts = event.get('timestamp')
            if isinstance(ts, str):
                try:
                    ts = datetime.fromisoformat(ts.replace('Z', '+00:00'))
                except:
                    continue
            elif isinstance(ts, datetime):
                pass
            else:
                continue
            timestamps.append(ts)
        
        if len(timestamps) < 2:
            return False
        
        timestamps.sort()
        duration = timestamps[-1] - timestamps[0]
        
        return duration >= timedelta(hours=hours)
    
    def filter_events(self, events: List[Dict]) -> List[Dict]:
        """
        Filter events to only those that pass the gate.
        
        Args:
            events: List of OSINT event dicts
        
        Returns:
            Filtered list of events that pass gate
        """
        if not events:
            return []
        
        # Group events by port/location for gating
        # For now, gate all events together
        if self.is_valid_event(events):
            return events
        
        return []
