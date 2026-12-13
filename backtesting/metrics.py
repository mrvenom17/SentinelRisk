"""
Backtest metrics from real outcome counts.

Outcomes (per event window):
  disruption events  -> TRUE_POSITIVE (escalated >= WATCH on/before confirmation_date)
                        or FALSE_NEGATIVE
  negative controls  -> TRUE_NEGATIVE (stayed NORMAL for the whole window)
                        or FALSE_POSITIVE (escalated anywhere in the window)

  precision = TP / (TP + FP)          recall    = TP / (TP + FN)
  f1        = 2PR / (P + R)           FPR       = FP / (FP + TN)
  miss_rate = FN / (TP + FN)          (0.0 when a denominator is 0; `*_defined` flags say so)

Base-rate context: escalated_day_rate_events / _controls = share of window days at
WATCH or above. If they are similar, window-level recall mostly reflects how often
the system escalates at all, not event-specific skill.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np

NEGATIVE_CONTROL_TYPES = {"NO_DISRUPTION", "NO_FAILURE"}
OUTCOMES = ("TRUE_POSITIVE", "FALSE_NEGATIVE", "TRUE_NEGATIVE", "FALSE_POSITIVE")


def is_negative_control(event: Dict) -> bool:
    return str(event.get("event_type", "")).upper() in NEGATIVE_CONTROL_TYPES


def _ratio(a: float, b: float):
    return (a / b, True) if b > 0 else (0.0, False)


class MetricsCalculator:
    def compute_metrics(self, event_results: List[Dict]) -> Dict:
        counts = {o: sum(1 for r in event_results if r.get("outcome") == o) for o in OUTCOMES}
        tp, fn, tn, fp = (counts[o] for o in OUTCOMES)
        precision, p_def = _ratio(tp, tp + fp)
        recall, r_def = _ratio(tp, tp + fn)
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        fpr, fpr_def = _ratio(fp, fp + tn)
        miss, _ = _ratio(fn, tp + fn)
        leads = [r["lead_time_days"] for r in event_results
                 if r.get("outcome") == "TRUE_POSITIVE" and r.get("lead_time_days") is not None]
        lead_stats = ({"mean": float(np.mean(leads)), "median": float(np.median(leads)),
                       "min": int(min(leads)), "max": int(max(leads)), "count": len(leads)}
                      if leads else {"mean": None, "median": None, "min": None, "max": None, "count": 0})
        def day_rate(rows):
            days = sum(r.get("window_days", 0) for r in rows)
            return sum(r.get("escalated_days", 0) for r in rows) / days if days else None
        ev = [r for r in event_results if r.get("outcome") in ("TRUE_POSITIVE", "FALSE_NEGATIVE")]
        ct = [r for r in event_results if r.get("outcome") in ("TRUE_NEGATIVE", "FALSE_POSITIVE")]
        return {
            "total_events": len(event_results),
            "escalated_day_rate_events": day_rate(ev),
            "escalated_day_rate_controls": day_rate(ct),
            "disruption_events": tp + fn,
            "negative_controls": tn + fp,
            "true_positives": tp, "false_negatives": fn,
            "true_negatives": tn, "false_positives": fp,
            "precision": precision, "precision_defined": p_def,
            "recall": recall, "recall_defined": r_def,
            "f1_score": f1,
            "false_positive_rate": fpr, "false_positive_rate_defined": fpr_def,
            "miss_rate": miss,
            "lead_time_stats": lead_stats,
        }
