"""
Backtest runner: replays ground-truth windows through the SAME pipeline used live
(pipeline/core.py, mode="backtest"); no forked pipeline code lives here.

For each event in backtesting/ground_truth_events.json:
  window   = [confirmation_date - pipeline.backtest_pre_days, confirmation_date + backtest_post_days]
  nodes    = only the event's node_id (weather/telemetry fetched for that node only)
  outcome  = see backtesting/metrics.py: two-regime onset scoring for disruptions
             (gradual: escalation in [T-30, T]; acute: escalation in [T-3, T+3]) and
             TN/FP for negative controls (any escalation in the whole window = FP)
  detection_offset_days = first escalation inside the scoring window - T (negative = early)
  lead     = LeadTimeCalculator on that escalation (None when it is after T)

Event-type-aware gating is OFF by default: a live system does not know the event
type in advance, so passing it would leak label information into the replay.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from backtesting.lead_time import LeadTimeCalculator
from backtesting.metrics import SCORING_WINDOWS, MetricsCalculator, is_negative_control, onset_type
from pipeline.config import load_config, resolve
from pipeline.core import ABLATIONS, PipelineOptions, SentinelPipeline

logger = logging.getLogger(__name__)

LEVEL = {"NORMAL": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def gate_event_class(event_type: str) -> Optional[str]:
    """Map a ground-truth event_type to the gate's WEATHER/STRIKE/CONGESTION classes."""
    t = (event_type or "").upper()
    if any(k in t for k in ("HURRICANE", "TYPHOON", "FLOOD", "MONSOON", "STORM", "DROUGHT", "WEATHER")):
        return "WEATHER"
    if any(k in t for k in ("STRIKE", "LABOR", "LABOUR")):
        return "STRIKE"
    if any(k in t for k in ("CONGESTION", "BACKLOG", "BOTTLENECK")):
        return "CONGESTION"
    return None


def _as_date(x) -> date:
    if isinstance(x, datetime):
        return x.date()
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def alert_days(timeline: List[Dict], k: int = 1) -> List[date]:
    """
    Days on which an operator would hold an active alert under a k-consecutive-day rule.

    A streak = consecutive calendar days with posture != NORMAL. The alert triggers on
    the k-th day of the streak (the first day the streak is known to have length k) and
    stays active for the rest of that streak. Only days <= d are used to decide day d,
    so there is no look-ahead; k = 1 reproduces plain "escalated" days.
    """
    out, streak, prev = [], 0, None
    for t in sorted(timeline, key=lambda x: _as_date(x["date"])):
        d = _as_date(t["date"])
        contiguous = prev is not None and (d - prev).days == 1
        streak = (streak + 1 if contiguous else 1) if t["posture"] != "NORMAL" else 0
        if streak >= k:
            out.append(d)
        prev = d
    return out


def max_streak(timeline: List[Dict]) -> int:
    best, cur, prev = 0, 0, None
    for t in sorted(timeline, key=lambda x: _as_date(x["date"])):
        d = _as_date(t["date"])
        contiguous = prev is not None and (d - prev).days == 1
        cur = (cur + 1 if contiguous else 1) if t["posture"] != "NORMAL" else 0
        best, prev = max(best, cur), d
    return best


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if v != v else round(v, 4)


def load_events(path: str) -> List[Dict]:
    events = json.loads(Path(resolve(path)).read_text())
    for e in events:
        for k in ("start_date", "confirmation_date", "end_date"):
            if e.get(k):
                e[k] = pd.Timestamp(e[k]).date()
    return events


class BacktestRunner:
    def __init__(self, config_path: Optional[str] = None,
                 ground_truth_path: str = "backtesting/ground_truth_events.json",
                 options: Optional[PipelineOptions] = None,
                 pipeline: Optional[SentinelPipeline] = None,
                 event_type_aware_gate: bool = False,
                 events: Optional[List[Dict]] = None,
                 min_consecutive_days: int = 1):
        cfg = load_config(config_path)
        p = cfg.get("pipeline", {})
        self.pre_days = int(p.get("backtest_pre_days", 30))
        self.post_days = int(p.get("backtest_post_days", 10))
        self.pipeline = pipeline or SentinelPipeline(config_path, mode="backtest", options=options)
        if pipeline is not None and options is not None:
            self.pipeline = pipeline.with_options(options)
        self.ground_truth_events = events if events is not None else load_events(ground_truth_path)
        self.event_type_aware_gate = event_type_aware_gate
        if min_consecutive_days < 1:
            raise ValueError("min_consecutive_days must be >= 1")
        self.min_consecutive_days = int(min_consecutive_days)
        self.metrics_calculator = MetricsCalculator()
        self.lead = LeadTimeCalculator()

    # ------------------------------------------------------------------ per event
    def replay_event(self, event: Dict) -> Dict:
        conf = pd.Timestamp(event["confirmation_date"]).date()
        start = conf - pd.Timedelta(days=self.pre_days)
        end = conf + pd.Timedelta(days=self.post_days)
        et = gate_event_class(event.get("event_type")) if self.event_type_aware_gate else None
        frame = self.pipeline.run(pd.Timestamp(start), pd.Timestamp(end), node_ids=[event["node_id"]], event_type=et)
        raw = self.pipeline.last_run.get("osint_raw")
        heads = {}
        if raw is not None and len(raw):
            for r in raw[raw["node_id"] == event["node_id"]].itertuples(index=False):
                heads.setdefault(pd.Timestamp(r.timestamp).date(), []).append({"source": r.source, "title": r.title})
        timeline = [{"date": r["timestamp"].date(), "posture": r["posture"], "oci": round(float(r["oci"]), 4),
                     "risk_flag": bool(r["risk_flag"]), "disruption_confirmed": bool(r["disruption_confirmed"]),
                     "anomalous_signals": list(r["anomalous_signals"]), "data_status": r["data_status"],
                     "rule": (r["posture_reasoning"] or {}).get("rule"),
                     "drivers": (r["posture_reasoning"] or {}).get("drivers", []),
                     "flow_index": _f(r.get("flow_index")), "flow_basis": r.get("flow_basis"),
                     "load_index": _f(r.get("load_index")),
                     "zscores": {m: _f(r.get(f"{m}_zscore")) for m in ("wind_speed_ms", "precipitation_mm",
                                                                         "vessel_arrivals")},
                     "osint_headlines": heads.get(r["timestamp"].date(), [])}
                    for r in frame.to_dict("records")]
        return self.score_timeline(event, timeline)

    def score_timeline(self, event: Dict, timeline: List[Dict], k: Optional[int] = None) -> Dict:
        """Score one window; k = min consecutive escalated days (default: runner setting)."""
        k = self.min_consecutive_days if k is None else int(k)
        conf = pd.Timestamp(event["confirmation_date"]).date()
        active = alert_days(timeline, k)
        esc = {}
        for k, lvl in (("first_watch", "WATCH"), ("first_warning", "WARNING"), ("first_critical", "CRITICAL")):
            esc[k] = next((t["date"] for t in timeline if t["posture"] == lvl), None)
        first = self.lead.get_first_escalation_date(esc)
        control = is_negative_control(event)
        onset = onset_type(event)
        offset = None
        if control:
            outcome = "FALSE_POSITIVE" if active else "TRUE_NEGATIVE"
            lead = None
        else:
            lo, hi = SCORING_WINDOWS[onset]
            hits = [d for d in active if conf + pd.Timedelta(days=lo) <= d <= conf + pd.Timedelta(days=hi)]
            outcome = "TRUE_POSITIVE" if hits else "FALSE_NEGATIVE"
            offset = (min(hits) - conf).days if hits else None
            lead = self.lead.calculate_lead_time(min(hits), conf) if hits else None
        n = max(len(timeline), 1)
        return {
            "node_id": event["node_id"],
            "event_type": event.get("event_type"),
            "negative_control": control,
            "onset_type": onset,
            "start_date": str(event.get("start_date") or ""),
            "confirmation_date": str(conf),
            "end_date": str(event.get("end_date") or ""),
            **{f"{k}_date": (str(v) if v else None) for k, v in esc.items()},
            "first_escalation_date": str(first) if first else None,
            "min_consecutive_days": k,
            "first_alert_date": str(active[0]) if active else None,
            "lead_time_days": lead,
            "detection_offset_days": offset,
            "outcome": outcome,
            "escalated_days": sum(1 for t in timeline if t["posture"] != "NORMAL"),
            "alert_days": len(active),
            "max_escalated_streak": max_streak(timeline),
            "window_days": len(timeline),
            "data_coverage_ok": round(sum(t["data_status"] == "OK" for t in timeline) / n, 3),
            "osint_confirmed_days": sum(t["disruption_confirmed"] for t in timeline),
            "posture_timeline": timeline,
        }

    def persistence_sensitivity(self, results: List[Dict], ks=(1, 2, 3)) -> Dict[str, Dict]:
        """Re-score the SAME replayed timelines under k-consecutive-day alert rules."""
        by_event = {(e["node_id"], str(pd.Timestamp(e["confirmation_date"]).date()), e.get("event_type")): e
                    for e in self.ground_truth_events}
        out = {}
        for k in ks:
            rescored = [self.score_timeline(by_event[(r["node_id"], r["confirmation_date"], r["event_type"])],
                                            r["posture_timeline"], k) for r in results]
            m = self.metrics_calculator.compute_metrics(rescored)
            out[str(k)] = {key: m[key] for key in ("true_positives", "false_negatives", "true_negatives",
                                                   "false_positives", "precision", "recall", "specificity",
                                                   "f1_score", "false_positive_rate", "by_onset")}
        return out

    @staticmethod
    def persistence_table(sens_by_config: Dict[str, Dict[str, Dict]]) -> List[str]:
        fmt = lambda x: "—" if x is None else f"{x:+.1f}"
        lines = ["| Configuration | k | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | "
                 "Gradual recall | Acute recall | Median offset (gradual / acute, d) |",
                 "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, sens in sens_by_config.items():
            for k, m in sens.items():
                g, a = m["by_onset"]["gradual"], m["by_onset"]["acute"]
                lines.append(f"| `{name}` | {k} | {m['true_positives']} | {m['false_negatives']} | "
                             f"{m['true_negatives']} | {m['false_positives']} | {m['precision']:.3f} | "
                             f"{m['recall']:.3f} | {m['specificity']:.3f} | {m['f1_score']:.3f} | "
                             f"{m['false_positive_rate']:.3f} | {g['true_positives']}/{g['events']} | "
                             f"{a['true_positives']}/{a['events']} | {fmt(g['median_offset_days'])} / "
                             f"{fmt(a['median_offset_days'])} |")
        return lines

    # ------------------------------------------------------------------ all events
    def run_backtest(self, output_dir: Optional[str] = "backtesting/reports", label: str = "full_v1") -> Dict:
        results = []
        for i, ev in enumerate(self.ground_truth_events, 1):
            logger.info(f"[{label}] event {i}/{len(self.ground_truth_events)}: {ev['node_id']} {ev.get('event_type')}")
            results.append(self.replay_event(ev))
        metrics = self.metrics_calculator.compute_metrics(results)
        out = {"label": label, "generated_at": datetime.utcnow().isoformat() + "Z",
               "window": {"pre_days": self.pre_days, "post_days": self.post_days},
               "event_type_aware_gate": self.event_type_aware_gate,
               "min_consecutive_days": self.min_consecutive_days,
               "oci_weights": self.pipeline.oci.weights,
               "metrics": metrics,
               "persistence_sensitivity": self.persistence_sensitivity(results),
               "event_results": results}
        if output_dir:
            self.write_reports(out, Path(resolve(output_dir)))
        return out

    @staticmethod
    def write_reports(out: Dict, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        (path / "backtest_results.json").write_text(json.dumps(out, indent=2, default=str))
        m = out["metrics"]
        lines = ["# SentinelRisk Backtest Summary", "",
                 f"Generated: {out['generated_at']}  ", f"Configuration: `{out['label']}`  ",
                 f"Replay window: confirmation_date -{out['window']['pre_days']}d / +{out['window']['post_days']}d  ",
                 f"Event-type-aware gate: {out['event_type_aware_gate']}", "",
                 "## Metrics (computed from real outcome counts)", "",
                 "| Metric | Value |", "|---|---|",
                 f"| Disruption events / negative controls | {m['disruption_events']} / {m['negative_controls']} |",
                 f"| TP / FN | {m['true_positives']} / {m['false_negatives']} |",
                 f"| TN / FP | {m['true_negatives']} / {m['false_positives']} |",
                 f"| Precision | {m['precision']:.3f} |", f"| Recall | {m['recall']:.3f} |",
                 f"| Specificity | {m['specificity']:.3f} |",
                 f"| F1 | {m['f1_score']:.3f} |",
                 f"| False positive rate | {m['false_positive_rate']:.3f} |",
                 f"| Escalated-day share: events / controls | {_pct(m['escalated_day_rate_events'])} / "
                 f"{_pct(m['escalated_day_rate_controls'])} |",
                 "", "## Onset regimes", "",
                 "| Onset | Scoring window | Events | TP | FN | Recall | Mean offset (d) | Median offset (d) | Escalated-day share |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for kind, b in m["by_onset"].items():
            fmt = lambda x: "—" if x is None else f"{x:+.1f}"
            lines.append(f"| {kind} | T{b['scoring_window_days'][0]:+d}d … T{b['scoring_window_days'][1]:+d}d | "
                         f"{b['events']} | {b['true_positives']} | {b['false_negatives']} | {b['recall']:.3f} | "
                         f"{fmt(b['mean_offset_days'])} | {fmt(b['median_offset_days'])} | {_pct(b['escalated_day_rate'])} |")
        if out.get("persistence_sensitivity"):
            lines += ["", "## Persistence sensitivity", "", *BacktestRunner.persistence_table({out["label"]: out["persistence_sensitivity"]})]
        lines += ["", "## Per-event results", "",
                  "| Node | Event type | Onset | Confirmation | First escalation (window) | Offset (d) | Escalated days | Data OK | OSINT days | Outcome |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in out["event_results"]:
            off = r.get("detection_offset_days")
            lines.append(f"| {r['node_id']} | {r['event_type']} | {r.get('onset_type')} | {r['confirmation_date']} | "
                         f"{r['first_escalation_date'] or '—'} | {'' if off is None else f'{off:+d}'} | "
                         f"{r['escalated_days']}/{r['window_days']} | {r['data_coverage_ok']:.0%} | "
                         f"{r['osint_confirmed_days']} | {r['outcome']} |")
        lines += ["", "Scoring: gradual disruptions are TP if escalated (WATCH+) within [T-30d, T]; acute disruptions "
                  "if within [T-3d, T+3d]; offset = first escalation in that window - T (negative = early). "
                  "Controls (NO_DISRUPTION, NO_FAILURE, CONTROL_NORMAL, CONTROL_WEATHER_STRESS) are FP if they "
                  "escalate on any day of their 41-day window. `First escalation (window)` is the first "
                  "non-NORMAL day of the whole replay window.", ""]
        (path / "backtest_summary.md").write_text("\n".join(lines))
        cols = ["node_id", "event_type", "onset_type", "negative_control", "confirmation_date", "first_watch_date",
                "first_warning_date", "first_critical_date", "first_escalation_date", "detection_offset_days",
                "lead_time_days",
                "escalated_days", "window_days", "data_coverage_ok", "osint_confirmed_days", "outcome"]
        with open(path / "backtest_per_event.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(out["event_results"])

    # ------------------------------------------------------------------ ablation
    def run_ablation(self, output_dir: str = "backtesting/reports") -> Dict:
        results = {}
        for name, opts in ABLATIONS.items():
            runner = BacktestRunner(pipeline=self.pipeline.with_options(opts), events=self.ground_truth_events,
                                    event_type_aware_gate=self.event_type_aware_gate)
            results[name] = runner.run_backtest(output_dir=None, label=name)
        path = Path(resolve(output_dir))
        path.mkdir(parents=True, exist_ok=True)
        (path / "ablation_results.json").write_text(json.dumps(
            {k: {"metrics": v["metrics"], "persistence_sensitivity": v["persistence_sensitivity"],
                 "outcomes": {r["node_id"] + ":" + str(r["event_type"]): r["outcome"] for r in v["event_results"]}}
             for k, v in results.items()}, indent=2, default=str))
        sens_rows = self.persistence_table({n: results[n]["persistence_sensitivity"]
                                            for n in ("full_v1", "oci_no_flow_suppression")})
        hdr = ["| Configuration | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Escalated-day share (events / controls) |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        rows = []
        for name, v in results.items():
            m = v["metrics"]
            g, a = m["by_onset"]["gradual"], m["by_onset"]["acute"]
            rows.append(f"| `{name}` | {m['true_positives']} | {m['false_negatives']} | {m['true_negatives']} | "
                        f"{m['false_positives']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['specificity']:.3f} | "
                        f"{m['f1_score']:.3f} | {m['false_positive_rate']:.3f} | "
                        f"{g['true_positives']}/{g['events']} | {a['true_positives']}/{a['events']} | "
                        f"{_pct(m['escalated_day_rate_events'])} / {_pct(m['escalated_day_rate_controls'])} |")
        desc = {"weather_only": "NASA POWER weather only (no port telemetry, no OSINT)",
                "osint_only": "GDELT/RSS/validated-incident OSINT only (no weather, no telemetry)",
                "oci_no_flow_suppression": "Full pipeline with throughput suppression disabled (OCI healthy-flow "
                                           "suppression AND the posture 'throughput_intact' rule)",
                "full_v1": "Full pipeline (weather + PortWatch telemetry/throughput proxy + OSINT)"}
        n_ctrl = sum(is_negative_control(e) for e in self.ground_truth_events)
        md = ["# SentinelRisk Ablation Study", "",
              f"Generated: {datetime.utcnow().isoformat()}Z  ",
              f"Windows: {len(self.ground_truth_events)} ({len(self.ground_truth_events) - n_ctrl} disruptions, "
              f"{n_ctrl} negative controls)  ",
              "Same ground truth, replay windows, thresholds and default OCI weights for every configuration; "
              "event types are never passed to the OSINT gate.", "",
              "## Ablation (k = 1)", "", *hdr, *rows, "",
              "## Persistence sensitivity (k consecutive escalated days)", "",
              "An alert triggers on the k-th consecutive non-NORMAL day (no look-ahead) and stays active "
              "for the rest of the streak; the same timelines are re-scored for each k.", "",
              *sens_rows, "", "## Configurations", ""] + [f"- `{k}`: {v}" for k, v in desc.items()] + [
              "", "Scoring: gradual events TP within [T-30d, T]; acute events TP within [T-3d, T+3d]; controls FP on "
              "any escalation in their 41-day window.", ""]
        (path / "ablation_summary.md").write_text("\n".join(md))
        return results
