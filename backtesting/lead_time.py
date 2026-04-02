"""
SentinelGrid Backtesting Engine - Lead Time Calculator

Purpose: Calculate lead time (days) from first escalation to confirmation date
for true positive detections.

Lead time = confirmation_date - first_escalation_date
"""

import logging
from typing import Dict, Optional
from datetime import date

logger = logging.getLogger(__name__)


class LeadTimeCalculator:
    """
    Calculates lead time for true positive detections.
    
    Lead time is the number of days between:
    - First escalation to WATCH/WARNING/CRITICAL
    - Confirmation date (when disruption was publicly acknowledged)
    """
    
    def calculate_lead_time(self, first_escalation_date: Optional[date],
                           confirmation_date: date) -> Optional[int]:
        """
        Calculate lead time in days.
        
        Args:
            first_escalation_date: Date of first escalation (WATCH/WARNING/CRITICAL)
            confirmation_date: Date when disruption was confirmed
        
        Returns:
            Lead time in days, or None if no escalation occurred
        """
        if first_escalation_date is None:
            return None
        
        if first_escalation_date > confirmation_date:
            # Escalation occurred after confirmation - not a valid lead time
            logger.warning(f"Escalation date {first_escalation_date} is after confirmation date {confirmation_date}")
            return None
        
        lead_time = (confirmation_date - first_escalation_date).days
        return lead_time
    
    def get_first_escalation_date(self, escalation_dates: Dict) -> Optional[date]:
        """
        Get the earliest escalation date from escalation dates dictionary.
        
        Args:
            escalation_dates: Dictionary with keys 'first_watch', 'first_warning', 'first_critical'
        
        Returns:
            Earliest escalation date, or None if no escalation occurred
        """
        dates = []
        
        for key in ['first_watch', 'first_warning', 'first_critical']:
            if key in escalation_dates and escalation_dates[key]:
                dates.append(escalation_dates[key])
        
        if not dates:
            return None
        
        return min(dates)
