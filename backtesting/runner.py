"""
Backtest runner: replays ground-truth windows through the SAME pipeline used live
(pipeline/core.py, mode="backtest"); no forked pipeline code lives here.

For each event in backtesting/ground_truth_events.json:
  window   = [confirmation_date - pipeline.backtest_pre_days, confirmation_date + backtest_post_days]
  nodes    = only the event's node_id (weather/telemetry fetched for that node only)
  outcome  = see backtesting/metrics.py (TP/FN for disruptions, TN/FP for negative controls)
  lead     = LeadTimeCalculator: confirmation_date - min(first_watch, first_warning, first_critical)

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
from backtesting.metrics import MetricsCalculator, is_negative_control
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
                 events: Optional[List[Dict]] = None):
        cfg = load_config(config_path)
        p = cfg.get("pipeline", {})
        self.pre_days = int(p.get("backtest_pre_days", 30))
        self.post_days = int(p.get("backtest_post_days", 10))
        self.pipeline = pipeline or SentinelPipeline(config_path, mode="backtest", options=options)
        if pipeline is not None and options is not None:
            self.pipeline = pipeline.with_options(options)
        self.ground_truth_events = events if events is not None else load_events(ground_truth_path)
        self.event_type_aware_gate = event_type_aware_gate
        self.metrics_calculator = MetricsCalculator()
        self.lead = LeadTimeCalculator()

    # ------------------------------------------------------------------ per event
    def replay_event(self, event: Dict) -> Dict:
        conf = pd.Timestamp(event["confirmation_date"]).date()
        start = conf - pd.Timedelta(days=self.pre_days)
        end = conf + pd.Timedelta(days=self.post_days)
        et = gate_event_class(event.get("event_type")) if self.event_type_aware_gate else None
        frame = self.pipeline.run(pd.Timestamp(start), pd.Timestamp(end), node_ids=[event["node_id"]], event_type=et)
        timeline = [{"date": r["timestamp"].date(), "posture": r["posture"], "oci": round(float(r["oci"]), 4),
                     "risk_flag": bool(r["risk_flag"]), "disruption_confirmed": bool(r["disruption_confirmed"]),
                     "anomalous_signals": list(r["anomalous_signals"]), "data_status": r["data_status"],
                     "rule": (r["posture_reasoning"] or {}).get("rule"),
                     "drivers": (r["posture_reasoning"] or {}).get("drivers", [])}
                    for r in frame.to_dict("records")]
        return self.score_timeline(event, timeline)

    def score_timeline(self, event: Dict, timeline: List[Dict]) -> Dict:
        conf = pd.Timestamp(event["confirmation_date"]).date()
        esc = {}
        for k, lvl in (("first_watch", "WATCH"), ("first_warning", "WARNING"), ("first_critical", "CRITICAL")):
            esc[k] = next((t["date"] for t in timeline if t["posture"] == lvl), None)
        first = self.lead.get_first_escalation_date(esc)
        control = is_negative_control(event)
        if control:
            outcome = "FALSE_POSITIVE" if first is not None else "TRUE_NEGATIVE"
            lead = None
        else:
            pre = [t["date"] for t in timeline if LEVEL[t["posture"]] > 0 and t["date"] <= conf]
            outcome = "TRUE_POSITIVE" if pre else "FALSE_NEGATIVE"
            lead = self.lead.calculate_lead_time(min(pre), conf) if pre else None
        n = max(len(timeline), 1)
        return {
            "node_id": event["node_id"],
            "event_type": event.get("event_type"),
            "negative_control": control,
            "start_date": str(event.get("start_date") or ""),
            "confirmation_date": str(conf),
            "end_date": str(event.get("end_date") or ""),
            **{f"{k}_date": (str(v) if v else None) for k, v in esc.items()},
            "first_escalation_date": str(first) if first else None,
            "lead_time_days": lead,
            "outcome": outcome,
            "escalated_days": sum(1 for t in timeline if t["posture"] != "NORMAL"),
            "window_days": len(timeline),
            "data_coverage_ok": round(sum(t["data_status"] == "OK" for t in timeline) / n, 3),
            "osint_confirmed_days": sum(t["disruption_confirmed"] for t in timeline),
            "posture_timeline": timeline,
        }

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
               "oci_weights": self.pipeline.oci.weights,
               "metrics": metrics, "event_results": results}
        if output_dir:
            self.write_reports(out, Path(resolve(output_dir)))
        return out

    @staticmethod
    def write_reports(out: Dict, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        (path / "backtest_results.json").write_text(json.dumps(out, indent=2, default=str))
        m = out["metrics"]
        lines = ["# SentinelRisk v1.0 Backtest Summary", "",
                 f"Generated: {out['generated_at']}  ", f"Configuration: `{out['label']}`  ",
                 f"Replay window: confirmation_date -{out['window']['pre_days']}d / +{out['window']['post_days']}d  ",
                 f"Event-type-aware gate: {out['event_type_aware_gate']}", "",
                 "## Metrics (computed from real outcome counts)", "",
                 "| Metric | Value |", "|---|---|",
                 f"| Disruption events | {m['disruption_events']} |", f"| Negative controls | {m['negative_controls']} |",
                 f"| TP / FN | {m['true_positives']} / {m['false_negatives']} |",
                 f"| TN / FP | {m['true_negatives']} / {m['false_positives']} |",
                 f"| Precision | {m['precision']:.3f} |", f"| Recall | {m['recall']:.3f} |",
                 f"| F1 | {m['f1_score']:.3f} |",
                 f"| False positive rate | {m['false_positive_rate']:.3f} (n={m['negative_controls']} controls) |",
                 f"| Miss rate | {m['miss_rate']:.3f} |",
                 f"| Escalated-day rate: events / controls | {_pct(m['escalated_day_rate_events'])} / "
                 f"{_pct(m['escalated_day_rate_controls'])} |"]
        lt = m["lead_time_stats"]
        if lt["count"]:
            lines.append(f"| Lead time (TP) mean / median / min / max | {lt['mean']:.1f} / {lt['median']:.1f} / "
                         f"{lt['min']} / {lt['max']} days |")
        lines += ["", "## Per-event results", "",
                  "| Node | Event type | Control | Confirmation | First escalation | Lead (d) | Escalated days | Data OK | OSINT days | Outcome |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in out["event_results"]:
            lines.append(f"| {r['node_id']} | {r['event_type']} | {'yes' if r['negative_control'] else ''} | "
                         f"{r['confirmation_date']} | {r['first_escalation_date'] or '—'} | "
                         f"{'' if r['lead_time_days'] is None else r['lead_time_days']} | "
                         f"{r['escalated_days']}/{r['window_days']} | {r['data_coverage_ok']:.0%} | "
                         f"{r['osint_confirmed_days']} | {r['outcome']} |")
        lines += ["", "Notes: a disruption counts as TP if the node escalated to WATCH or higher on any day from "
                  f"T-{out['window']['pre_days']} up to the confirmation date; a negative control counts as FP if "
                  "it escalated on any day of its window. With few controls, the false positive rate is a coarse "
                  "estimate; `escalated_days` shows how often each node is non-NORMAL.", ""]
        (path / "backtest_summary.md").write_text("\n".join(lines))
        cols = ["node_id", "event_type", "negative_control", "confirmation_date", "first_watch_date",
                "first_warning_date", "first_critical_date", "first_escalation_date", "lead_time_days",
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
            {k: {"metrics": v["metrics"], "outcomes": {r["node_id"] + ":" + str(r["event_type"]): r["outcome"]
                                                     for r in v["event_results"]}}
             for k, v in results.items()}, indent=2, default=str))
        hdr = ["| Configuration | TP | FN | TN | FP | Precision | Recall | F1 | FPR | Miss rate | Mean lead (d) | Escalated-day rate (events / controls) |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        rows = []
        for name, v in results.items():
            m, lt = v["metrics"], v["metrics"]["lead_time_stats"]
            mean_lead = "—" if lt["mean"] is None else f"{lt['mean']:.1f}"
            rows.append(f"| `{name}` | {m['true_positives']} | {m['false_negatives']} | {m['true_negatives']} | "
                        f"{m['false_positives']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1_score']:.3f} | "
                        f"{m['false_positive_rate']:.3f} | {m['miss_rate']:.3f} | "
                        f"{mean_lead} | {_pct(m['escalated_day_rate_events'])} / {_pct(m['escalated_day_rate_controls'])} |")
        desc = {"weather_only": "NASA POWER weather only (no port telemetry, no OSINT)",
                "osint_only": "GDELT/RSS/validated-incident OSINT only (no weather, no telemetry)",
                "oci_no_flow_suppression": "Full pipeline with the healthy-flow OCI suppression disabled",
                "full_v1": "Full v1.0 pipeline (weather + PortWatch telemetry + OSINT)"}
        md = ["# SentinelRisk v1.0 Ablation Study", "",
              f"Generated: {datetime.utcnow().isoformat()}Z  ",
              f"Events: {len(self.ground_truth_events)} ({sum(is_negative_control(e) for e in self.ground_truth_events)} negative controls)  ",
              "Same ground truth, replay windows, thresholds and default OCI weights for every configuration.", "",
              *hdr, *rows, "", "## Configurations", ""] + [f"- `{k}`: {v}" for k, v in desc.items()] + [
              "", "Note: open data (IMF PortWatch) provides arrivals/transits but not departures, so `flow_index` "
              "is unavailable for every node and the flow-suppression term cannot fire; `oci_no_flow_suppression` "
              "is therefore expected to match `full_v1` until a departures source is configured.", ""]
        (path / "ablation_summary.md").write_text("\n".join(md))
        return results
