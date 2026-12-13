"""
Backtest metrics from real outcome counts.

Outcomes (per event window), two-regime onset scoring:
  gradual disruption -> TRUE_POSITIVE if escalated >= WATCH within [T-30d, T]   else FALSE_NEGATIVE
  acute disruption   -> TRUE_POSITIVE if escalated >= WATCH within [T-3d, T+3d] else FALSE_NEGATIVE
                        (T = confirmation_date; detection_offset_days = first escalation - T)
  negative controls  -> TRUE_NEGATIVE (stayed NORMAL for the whole window)
                        or FALSE_POSITIVE (escalated anywhere in the window)

  precision = TP / (TP + FP)          recall    = TP / (TP + FN)
  f1        = 2PR / (P + R)           FPR       = FP / (FP + TN)
  miss_rate = FN / (TP + FN)          specificity = TN / (TN + FP)
  (0.0 when a denominator is 0; `*_defined` flags say so)
  by_onset: TP/FN, recall and mean/median detection_offset_days for gradual vs acute.

Base-rate context: escalated_day_rate_events / _controls = share of window days at
WATCH or above. If they are similar, window-level recall mostly reflects how often
the system escalates at all, not event-specific skill.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np

NEGATIVE_CONTROL_TYPES = {"NO_DISRUPTION", "NO_FAILURE", "CONTROL_NORMAL", "CONTROL_WEATHER_STRESS"}
GRADUAL_TYPES = {"CONGESTION", "EXPORT_CONGESTION", "DROUGHT_RESTRICTIONS", "VESSEL_BACKLOG", "LABOR_SLOWDOWN",
                 "DOCKWORKER_STRIKE", "STRIKE_DISRUPTION", "COAL_BOTTLENECKS", "AGRICULTURAL_BACKLOG",
                 "COVID_CONGESTION"}
SCORING_WINDOWS = {"gradual": (-30, 0), "acute": (-3, 3)}  # days relative to confirmation_date
OUTCOMES = ("TRUE_POSITIVE", "FALSE_NEGATIVE", "TRUE_NEGATIVE", "FALSE_POSITIVE")


def is_negative_control(event: Dict) -> bool:
    return str(event.get("event_type", "")).upper() in NEGATIVE_CONTROL_TYPES


def onset_type(event: Dict) -> str:
    """'control' | 'gradual' | 'acute' (explicit field wins; otherwise derived from event_type)."""
    if is_negative_control(event):
        return "control"
    t = event.get("onset_type")
    if t in SCORING_WINDOWS:
        return t
    return "gradual" if str(event.get("event_type", "")).upper() in GRADUAL_TYPES else "acute"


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
        spec, _ = _ratio(tn, fp + tn)
        miss, _ = _ratio(fn, tp + fn)
        leads = [r["lead_time_days"] for r in event_results
                 if r.get("outcome") == "TRUE_POSITIVE" and r.get("lead_time_days") is not None]
        lead_stats = ({"mean": float(np.mean(leads)), "median": float(np.median(leads)),
                       "min": int(min(leads)), "max": int(max(leads)), "count": len(leads)}
                      if leads else {"mean": None, "median": None, "min": None, "max": None, "count": 0})
        def day_rate(rows):  # noqa: E306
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
            "specificity": spec,
            "by_onset": self.by_onset(event_results),
            "miss_rate": miss,
            "lead_time_stats": lead_stats,
        }

    @staticmethod
    def by_onset(event_results: List[Dict]) -> Dict:
        out = {}
        for kind in ("gradual", "acute"):
            rows = [r for r in event_results if r.get("onset_type") == kind]
            tp = sum(r.get("outcome") == "TRUE_POSITIVE" for r in rows)
            fn = sum(r.get("outcome") == "FALSE_NEGATIVE" for r in rows)
            offs = [r["detection_offset_days"] for r in rows if r.get("detection_offset_days") is not None]
            out[kind] = {"events": len(rows), "true_positives": tp, "false_negatives": fn,
                         "recall": tp / (tp + fn) if (tp + fn) else 0.0,
                         "scoring_window_days": list(SCORING_WINDOWS[kind]),
                         "mean_offset_days": float(np.mean(offs)) if offs else None,
                         "median_offset_days": float(np.median(offs)) if offs else None,
                         "escalated_day_rate": (sum(r.get("escalated_days", 0) for r in rows)
                                                / max(sum(r.get("window_days", 0) for r in rows), 1)) if rows else None}
        return out
