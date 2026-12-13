#!/usr/bin/env python3
"""
Evaluation on validated_incidents.csv using the SAME pipeline and scoring as the
backtester (no separate posture engine, no hard-coded wind/precip pre-gate).

Each validated closure becomes a disruption event with confirmation_date =
start_date. Validated incidents are EXCLUDED from the pipeline's OSINT inputs
here (they are the labels), so the evaluation cannot read its own answers.

    python final_level_evaluation.py   -> reports/final_level_evaluation.md
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from backtesting.runner import BacktestRunner
from pipeline.config import resolve
from pipeline.core import PipelineOptions


def incidents_as_events(path: str = "validated_incidents.csv"):
    df = pd.read_csv(resolve(path))
    return [{"node_id": r.node_id, "event_type": "VALIDATED_CLOSURE", "start_date": pd.Timestamp(r.start_date).date(),
             "confirmation_date": pd.Timestamp(r.start_date).date(), "end_date": pd.Timestamp(r.end_date).date(),
             "description": r.event_name} for r in df.itertuples(index=False)]


def main() -> int:
    events = incidents_as_events()
    runner = BacktestRunner(events=events, options=PipelineOptions(use_validated_incidents=False))
    out = runner.run_backtest(output_dir=None, label="validated_incidents_eval")
    m = out["metrics"]
    lines = ["# Validated-incident evaluation (shared v1.0 pipeline)", "",
             f"Incidents: {len(events)} (all disruptions; no negative controls, so precision/FPR are undefined)", "",
             f"Recall: {m['recall']:.3f} (TP={m['true_positives']}, FN={m['false_negatives']})", "",
             "| Node | Incident | Date | First escalation | Lead (d) | Outcome |", "|---|---|---|---|---|---|"]
    for e, r in zip(events, out["event_results"]):
        lines.append(f"| {r['node_id']} | {e['description']} | {r['confirmation_date']} | "
                     f"{r['first_escalation_date'] or '—'} | {'' if r['lead_time_days'] is None else r['lead_time_days']} | {r['outcome']} |")
    path = Path(resolve("reports/final_level_evaluation.md"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
