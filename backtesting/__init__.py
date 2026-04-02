"""
SentinelGrid Backtesting Engine

Purpose: Evaluate historical performance of the Level-4 system without
changing any live logic.

The backtester reuses the current pipeline:
ingestion → features → OCI → posture → decision → explanation
"""

from backtesting.runner import BacktestRunner
from backtesting.metrics import MetricsCalculator
from backtesting.lead_time import LeadTimeCalculator

__all__ = ['BacktestRunner', 'MetricsCalculator', 'LeadTimeCalculator']
