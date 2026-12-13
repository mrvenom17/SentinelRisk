#!/usr/bin/env python3
"""
HTML case study (print to PDF from a browser), built from backtest_results.json.

    python backtesting/generate_html_case_study.py --node HAM-001
"""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtesting.generate_case_study import load_case  # noqa: E402
from pipeline.config import resolve  # noqa: E402

COLORS = {"NORMAL": "#4CAF50", "WATCH": "#FFC107", "WARNING": "#FF9800", "CRITICAL": "#F44336"}


def render_html(data, event, info) -> str:
    m = data["metrics"]
    rows = "".join(
        f"<tr><td>{t['date']}</td><td style='background:{COLORS[t['posture']]};color:#fff'>{t['posture']}</td>"
        f"<td>{t['oci']:.3f}</td><td>{html.escape(', '.join(t['anomalous_signals']) or '—')}</td>"
        f"<td>{'yes' if t['disruption_confirmed'] else ''}</td><td>{t['data_status']}</td></tr>"
        for t in event["posture_timeline"])
    lead = "n/a" if event["lead_time_days"] is None else f"{event['lead_time_days']} days"
    title = f"{html.escape(str(info.get('name')))} ({event['node_id']}) — {event['event_type']}"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:900px;margin:2em auto;color:#222}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ddd;padding:4px 8px;font-size:13px}}</style></head>
<body><h1>Case study: {title}</h1>
<p>Source: <code>backtesting/reports/backtest_results.json</code> (configuration <code>{data['label']}</code>,
generated {data['generated_at']}). One event from the backtest, not a representative sample.</p>
<ul><li>Confirmation date: {event['confirmation_date']}</li><li>Outcome: <b>{event['outcome']}</b></li>
<li>First escalation: {event['first_escalation_date'] or 'none'} (lead time {lead})</li>
<li>Days escalated: {event['escalated_days']} / {event['window_days']}; complete-data days: {event['data_coverage_ok']:.0%}</li></ul>
<table><tr><th>Date</th><th>Posture</th><th>OCI</th><th>Anomalous signals</th><th>OSINT</th><th>Data</th></tr>{rows}</table>
<h2>Global metrics (same run)</h2>
<p>TP {m['true_positives']} / FN {m['false_negatives']} / TN {m['true_negatives']} / FP {m['false_positives']} —
precision {m['precision']:.3f}, recall {m['recall']:.3f}, F1 {m['f1_score']:.3f}, FPR {m['false_positive_rate']:.3f}</p>
<p><i>Descriptive historical replay only; not a forecast.</i></p></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--event-type")
    args = ap.parse_args(argv)
    data, event, info = load_case(args.node, args.event_type)
    out = resolve(f"reports/case_study_{event['node_id']}_{event['event_type']}.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data, event, info))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
