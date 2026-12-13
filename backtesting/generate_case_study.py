#!/usr/bin/env python3
"""
Markdown case study for one backtest event, built ONLY from
backtesting/reports/backtest_results.json (no hard-coded numbers).

    python backtesting/generate_case_study.py --node HAM-001
    python backtesting/generate_case_study.py            # first event in file order

Writes reports/case_study_<NODE>_<EVENT_TYPE>.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import load_watchlist, resolve  # noqa: E402

RESULTS = "backtesting/reports/backtest_results.json"


def load_case(node: Optional[str] = None, event_type: Optional[str] = None,
              results_path: str = RESULTS) -> Tuple[Dict, Dict, Dict]:
    data = json.loads(resolve(results_path).read_text())
    events = data["event_results"]
    pick = [e for e in events if (node is None or e["node_id"] == node)
            and (event_type is None or e["event_type"] == event_type)]
    if not pick:
        raise SystemExit(f"no event for node={node} event_type={event_type} in {results_path}")
    event = pick[0]
    info = next((n for n in load_watchlist() if n["node_id"] == event["node_id"]), {"name": event["node_id"]})
    return data, event, info


def render_markdown(data: Dict, event: Dict, info: Dict) -> str:
    m = data["metrics"]
    tl = event["posture_timeline"]
    rows = "\n".join(f"| {t['date']} | {t['posture']} | {t['oci']:.3f} | {', '.join(t['anomalous_signals']) or '—'} | "
                     f"{'yes' if t['disruption_confirmed'] else ''} | {t['data_status']} |" for t in tl)
    lead = "n/a" if event["lead_time_days"] is None else f"{event['lead_time_days']} days"
    return f"""# Case study: {info.get('name')} ({event['node_id']}) — {event['event_type']}

Source: `{RESULTS}` (configuration `{data['label']}`, generated {data['generated_at']}).
This is one event from the backtest, not a representative sample; see the global metrics below.

## Event
- Confirmation date: {event['confirmation_date']}{' (negative control window)' if event['negative_control'] else ''}
- Outcome: **{event['outcome']}**
- First escalation: {event['first_escalation_date'] or 'none'} (lead time {lead})
- Days escalated in window: {event['escalated_days']} / {event['window_days']}
- Days with complete data (weather + telemetry): {event['data_coverage_ok']:.0%}
- Days with gate-confirmed OSINT: {event['osint_confirmed_days']}

## Daily timeline

| Date | Posture | OCI | Anomalous signals | OSINT confirmed | Data |
|---|---|---|---|---|---|
{rows}

## Global backtest metrics (same run)
- Disruption events: {m['disruption_events']}, negative controls: {m['negative_controls']}
- TP {m['true_positives']} / FN {m['false_negatives']} / TN {m['true_negatives']} / FP {m['false_positives']}
- Precision {m['precision']:.3f}, Recall {m['recall']:.3f}, F1 {m['f1_score']:.3f}, FPR {m['false_positive_rate']:.3f}

Lead times are descriptive of this historical replay only; SentinelRisk does not forecast events.
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--event-type")
    args = ap.parse_args(argv)
    data, event, info = load_case(args.node, args.event_type)
    out = resolve(f"reports/case_study_{event['node_id']}_{event['event_type']}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_markdown(data, event, info))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
