#!/usr/bin/env python3
"""
Read-only diagnostic audit of the negative-control windows.

Reads backtesting/reports/backtest_results.json (latest full_v1 run) plus
backtesting/ground_truth_events.json and config/watchlist.yaml, and writes
backtesting/reports/control_audit.md. It changes nothing else: control windows are
listed for HUMAN verification against external port logs, never edited or tuned.

For every control that escalated at k = 1: window dates, verification status,
escalated dates, peak posture, longest consecutive escalated streak, whether it would
still alert at k = 2 / 3, feature values on escalated days (flow/load index, weather
and arrivals z-scores, matched OSINT headlines), and calendar flags (Lunar New Year,
winter storm season, typhoon/hurricane/monsoon season, year-end holidays, ...) to
help a reviewer decide whether the escalation is a real-world anomaly.

    python scripts/audit_controls.py [--results PATH] [--output PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtesting.metrics import is_negative_control  # noqa: E402
from backtesting.runner import alert_days, load_events, max_streak  # noqa: E402
from pipeline.config import load_watchlist, resolve  # noqa: E402

LUNAR_NEW_YEAR = [date(2019, 2, 5), date(2020, 1, 25), date(2021, 2, 12), date(2022, 2, 1),
                  date(2023, 1, 22), date(2024, 2, 10), date(2025, 1, 29)]
EAST_ASIA = {"SHA-001", "NGB-001", "YAN-001", "SHE-001", "GZ-001", "HKG-001", "TPE-001", "SIN-001", "KL-001",
             "BKK-001", "JKT-001", "MNL-001"}
CHINA = {"SHA-001", "NGB-001", "YAN-001", "SHE-001", "GZ-001", "HKG-001"}
NORTH_SEA = {"RTM-001", "HAM-001", "FEL-001", "LIV-001"}
GULF_COAST = {"HOU-001", "MSY-001"}
SOUTH_AMERICA_GRAIN = {"STS-001", "PRG-001"}


def calendar_flags(node_id: str, d: date) -> List[str]:
    flags = []
    if node_id in EAST_ASIA and any(abs((d - lny).days) <= 14 for lny in LUNAR_NEW_YEAR):
        flags.append("Lunar New Year ±14d")
    if node_id in CHINA and date(d.year, 10, 1) <= d <= date(d.year, 10, 14):
        flags.append("China Golden Week (Oct 1-7 +7d)")
    if node_id in EAST_ASIA and 7 <= d.month <= 10:
        flags.append("West Pacific typhoon season (Jul-Oct)")
    if node_id in NORTH_SEA and (d.month >= 10 or d.month <= 3):
        flags.append("NW Europe winter storm season (Oct-Mar)")
    if node_id in GULF_COAST and 6 <= d.month <= 11:
        flags.append("Atlantic hurricane season (Jun-Nov)")
    if node_id == "BOM-001" and 6 <= d.month <= 9:
        flags.append("South Asian monsoon (Jun-Sep)")
    if node_id == "BNE-001" and (d.month == 12 or d.month <= 3):
        flags.append("Queensland wet season (Dec-Mar)")
    if node_id in SOUTH_AMERICA_GRAIN and 3 <= d.month <= 7:
        flags.append("Brazil soy/grain export peak (Mar-Jul)")
    if (d.month == 12 and d.day >= 20) or (d.month == 1 and d.day <= 5):
        flags.append("Year-end holidays (Dec 20-Jan 5)")
    return flags


def _num(x, fmt="{:.2f}"):
    return "—" if x is None else fmt.format(x)


def build_report(results_path: str, ground_truth_path: str) -> str:
    data = json.loads(Path(resolve(results_path)).read_text())
    events = {(e["node_id"], str(e["confirmation_date"]), e["event_type"]): e for e in load_events(ground_truth_path)}
    names = {n["node_id"]: n["name"] for n in load_watchlist()}
    controls = [r for r in data["event_results"] if r.get("negative_control")]
    escalated = [r for r in controls if any(t["posture"] != "NORMAL" for t in r["posture_timeline"])]

    lines = ["# Control-window audit (read-only)", "",
             f"Source run: `{results_path}` (configuration `{data.get('label')}`, generated {data.get('generated_at')}).  ",
             f"Controls: {len(controls)}; escalated at k = 1: {len(escalated)}; "
             f"still alerting at k = 2: {sum(bool(alert_days(r['posture_timeline'], 2)) for r in controls)}; "
             f"at k = 3: {sum(bool(alert_days(r['posture_timeline'], 3)) for r in controls)}.", "",
             "This report does not change any window. Each escalated control should be checked by a human "
             "against port-authority notices / operating logs before the window is kept, relabelled or dropped.", "",
             "## Summary", "",
             "| Node | Port | Replay window | Type | Escalated days | Peak | Max streak | k=2 | k=3 | Main drivers | Signals | Calendar flags |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    detail = []
    cause_counter = Counter()
    for r in escalated:
        ev = events.get((r["node_id"], r["confirmation_date"], r["event_type"]), {})
        tl = r["posture_timeline"]
        esc = [t for t in tl if t["posture"] != "NORMAL"]
        replay = f"{tl[0]['date']} … {tl[-1]['date']}" if tl else "—"
        peak = max((t["posture"] for t in esc), key=lambda p: ["NORMAL", "WATCH", "WARNING", "CRITICAL"].index(p))
        drivers = Counter(d for t in esc for d in (t.get("drivers") or []))
        signals = Counter(s for t in esc for s in t.get("anomalous_signals", []))
        flags = sorted({f for t in esc for f in calendar_flags(r["node_id"], _d(t["date"]))})
        main = ", ".join(f"{k.replace('_posture', '')}×{v}" for k, v in drivers.most_common(3)) or "—"
        sig = ", ".join(f"{k}×{v}" for k, v in signals.most_common(3)) or "—"
        cause_counter[_cause(esc)] += 1
        lines.append(f"| {r['node_id']} | {names.get(r['node_id'], '')} | {replay} | "
                     f"{r['event_type']} | {len(esc)} | {peak} | {max_streak(tl)} | "
                     f"{'yes' if alert_days(tl, 2) else 'no'} | {'yes' if alert_days(tl, 3) else 'no'} | {main} | {sig} | "
                     f"{'; '.join(flags) or '—'} |")
        detail += [f"### {r['node_id']} — {names.get(r['node_id'], '')} ({r['event_type']})", "",
                   f"- Replay window scored: {replay} (anchor {r['confirmation_date']}); "
                   f"ground-truth dates: {r['start_date']} … {r['end_date']}",
                   f"- Rationale: {ev.get('description', '—')}",
                   f"- Verification: {ev.get('verification', '— (original v1.0 control)')}",
                   f"- Escalated dates: {', '.join(str(t['date']) for t in esc)}",
                   f"- Peak posture: {peak}; max consecutive escalated streak: {max_streak(tl)} day(s); "
                   f"data coverage OK: {r.get('data_coverage_ok', 0):.0%}", "",
                   "| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |",
                   "|---|---|---|---|---|---|---|---|---|---|---|"]
        for t in esc:
            z = t.get("zscores") or {}
            heads = "; ".join(f"[{h['source']}] {h['title'][:80]}" for h in (t.get("osint_headlines") or [])[:3]) or "—"
            detail.append(f"| {t['date']} | {t['posture']} | {t.get('rule')}: {', '.join(t.get('drivers') or []) or '—'} | "
                          f"{_num(t.get('flow_index'))} ({t.get('flow_basis') or '—'}) | {_num(t.get('load_index'))} | "
                          f"{_num(z.get('wind_speed_ms'), '{:+.1f}')} | {_num(z.get('precipitation_mm'), '{:+.1f}')} | "
                          f"{_num(z.get('vessel_arrivals'), '{:+.1f}')} | {', '.join(t.get('anomalous_signals', [])) or '—'} | "
                          f"{'; '.join(calendar_flags(r['node_id'], _d(t['date']))) or '—'} | {heads.replace('|', '/')} |")
        detail.append("")
    lines += ["", "## Escalation causes (dominant pattern per escalated control)", "",
              "| Cause | Controls |", "|---|---|"] + [f"| {k} | {v} |" for k, v in cause_counter.most_common()]
    lines += ["", "Causes: `throughput_drop` = throughput proxy below 0.65 (port calls/volume under their seasonal "
              "median); `port_activity_anomaly` = arrivals z-score anomalies; `weather_anomaly` = weather-only signals "
              "(not suppressed because throughput telemetry was missing or below 0.85); `osint` = gate-confirmed "
              "OSINT; `persistence` = consecutive risk-flag days.", "", "## Details", ""] + detail
    return "\n".join(lines) + "\n"


def _d(x) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x)[:10])


def _cause(esc: List[Dict]) -> str:
    drivers = Counter(d for t in esc for d in (t.get("drivers") or []))
    if drivers.get("osint_posture"):
        return "osint"
    if drivers.get("throughput_posture", 0) >= max(drivers.values()):
        return "throughput_drop"
    sig = Counter(s for t in esc for s in t.get("anomalous_signals", []))
    if sig.get("vessel_arrivals"):
        return "port_activity_anomaly"
    if sig:
        return "weather_anomaly"
    if drivers.get("persistence_posture"):
        return "persistence"
    return "other: " + ", ".join(drivers) if drivers else "other"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--results", default="backtesting/reports/backtest_results.json")
    ap.add_argument("--ground-truth", default="backtesting/ground_truth_events.json")
    ap.add_argument("--output", default="backtesting/reports/control_audit.md")
    args = ap.parse_args(argv)
    report = build_report(args.results, args.ground_truth)
    out = resolve(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report)
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
