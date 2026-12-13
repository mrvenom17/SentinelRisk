"""Lead time = confirmation_date - earliest escalation (WATCH/WARNING/CRITICAL), in days."""

from __future__ import annotations

import logging
from datetime import date
from typing import Dict, Optional

logger = logging.getLogger(__name__)

ESCALATION_KEYS = ("first_watch", "first_warning", "first_critical")


class LeadTimeCalculator:
    @staticmethod
    def get_first_escalation_date(escalation_dates: Dict) -> Optional[date]:
        """Earliest of first_watch / first_warning / first_critical (not precedence order)."""
        dates = [escalation_dates[k] for k in ESCALATION_KEYS if escalation_dates.get(k)]
        return min(dates) if dates else None

    @staticmethod
    def calculate_lead_time(first_escalation_date: Optional[date], confirmation_date: date) -> Optional[int]:
        if first_escalation_date is None or first_escalation_date > confirmation_date:
            return None
        return (confirmation_date - first_escalation_date).days
