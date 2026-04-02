"""
SentinelGrid Backtesting Engine - Metrics Calculator

Purpose: Compute precision, recall, F1-score, false positive rate, and miss rate
from backtest event results.

Metrics are computed on decisions/postures, not raw anomalies or OCI.
"""

import logging
from typing import Dict, List
import numpy as np

logger = logging.getLogger(__name__)


class MetricsCalculator:
    """
    Calculates backtesting metrics from event results.
    
    Metrics computed:
    - Precision: TP / (TP + FP)
    - Recall: TP / (TP + FN)
    - F1-Score: 2 * (precision * recall) / (precision + recall)
    - False Positive Rate: FP / (FP + TN)
    - Miss Rate: FN / (TP + FN)
    """
    
    def compute_metrics(self, event_results: List[Dict]) -> Dict:
        """
        Compute aggregate metrics from event results.
        
        Args:
            event_results: List of event result dictionaries with 'outcome' field
        
        Returns:
            Dictionary with computed metrics
        """
        if not event_results:
            return self._empty_metrics()
        
        # Count outcomes
        true_positives = sum(1 for r in event_results if r.get('outcome') == 'TRUE_POSITIVE')
        false_negatives = sum(1 for r in event_results if r.get('outcome') == 'FALSE_NEGATIVE')
        false_positives = 0  # Will be computed separately from escalation events without ground truth
        
        total_events = len(event_results)
        
        # Compute basic metrics
        precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) > 0 else 0.0
        recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 0.0
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        
        # False positive rate: FP / (FP + TN)
        # For backtesting, we consider events without ground truth as potential false positives
        # This is a simplified calculation - in practice, you'd need to track all escalations
        # and compare against ground truth to identify false positives
        false_positive_rate = false_positives / (false_positives + (total_events - true_positives - false_negatives)) if (false_positives + (total_events - true_positives - false_negatives)) > 0 else 0.0
        
        # Miss rate: FN / (TP + FN)
        miss_rate = false_negatives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 0.0
        
        # Compute lead time statistics from true positives
        lead_times = [r.get('lead_time_days') for r in event_results 
                     if r.get('outcome') == 'TRUE_POSITIVE' and r.get('lead_time_days') is not None]
        
        lead_time_stats = {}
        if lead_times:
            lead_time_stats = {
                'mean': float(np.mean(lead_times)),
                'median': float(np.median(lead_times)),
                'min': int(min(lead_times)),
                'max': int(max(lead_times)),
                'count': len(lead_times)
            }
        else:
            lead_time_stats = {
                'mean': None,
                'median': None,
                'min': None,
                'max': None,
                'count': 0
            }
        
        return {
            'total_events': total_events,
            'true_positives': true_positives,
            'false_positives': false_positives,
            'false_negatives': false_negatives,
            'precision': precision,
            'recall': recall,
            'f1_score': f1_score,
            'false_positive_rate': false_positive_rate,
            'miss_rate': miss_rate,
            'lead_time_stats': lead_time_stats
        }
    
    def _empty_metrics(self) -> Dict:
        """Return empty metrics structure."""
        return {
            'total_events': 0,
            'true_positives': 0,
            'false_positives': 0,
            'false_negatives': 0,
            'precision': 0.0,
            'recall': 0.0,
            'f1_score': 0.0,
            'false_positive_rate': 0.0,
            'miss_rate': 0.0,
            'lead_time_stats': {
                'mean': None,
                'median': None,
                'min': None,
                'max': None,
                'count': 0
            }
        }
