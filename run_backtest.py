#!/usr/bin/env python3
"""
SentinelRisk backtest CLI.

    python run_backtest.py                 # full_v1 -> backtesting/reports/backtest_*.{json,md,csv}
    python run_backtest.py --ablation      # 4 configurations -> backtesting/reports/ablation_summary.md
    python run_backtest.py --event-type-aware-gate   # (leaks event type into gating; off by default)
    python run_backtest.py --min-consecutive-days 2  # alert after 2 consecutive non-NORMAL days
"""

from __future__ import annotations

import argparse
import logging
import sys

from config.load_env import load_environment

load_environment()

from backtesting.runner import BacktestRunner  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="SentinelRisk backtest")
    ap.add_argument("--ground-truth", default="backtesting/ground_truth_events.json")
    ap.add_argument("--output", default="backtesting/reports")
    ap.add_argument("--ablation", action="store_true", help="run weather_only / osint_only / oci_no_flow_suppression / full_v1")
    ap.add_argument("--event-type-aware-gate", action="store_true")
    ap.add_argument("--min-consecutive-days", type=int, default=1,
                    help="alert only after k consecutive non-NORMAL days (trigger = k-th day; default 1)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", stream=sys.stdout)

    runner = BacktestRunner(ground_truth_path=args.ground_truth, event_type_aware_gate=args.event_type_aware_gate,
                            min_consecutive_days=args.min_consecutive_days)
    if args.ablation:
        results = runner.run_ablation(output_dir=args.output)
        print(f"{'configuration':<26}{'TP':>4}{'FN':>4}{'TN':>4}{'FP':>4}{'prec':>8}{'recall':>8}{'F1':>8}{'FPR':>8}")
        for name, r in results.items():
            m = r["metrics"]
            print(f"{name:<26}{m['true_positives']:>4}{m['false_negatives']:>4}{m['true_negatives']:>4}"
                  f"{m['false_positives']:>4}{m['precision']:>8.3f}{m['recall']:>8.3f}{m['f1_score']:>8.3f}"
                  f"{m['false_positive_rate']:>8.3f}")
        print("\npersistence sensitivity (k consecutive days):")
        for name in ("full_v1", "oci_no_flow_suppression"):
            for k, m in results[name]["persistence_sensitivity"].items():
                print(f"  {name:<24} k={k} TP={m['true_positives']} FN={m['false_negatives']} TN={m['true_negatives']} "
                      f"FP={m['false_positives']} P={m['precision']:.3f} R={m['recall']:.3f} "
                      f"spec={m['specificity']:.3f} F1={m['f1_score']:.3f}")
        print(f"Wrote {args.output}/ablation_summary.md")
    # always (re)write the full_v1 per-event reports
    out = runner.run_backtest(output_dir=args.output)
    m = out["metrics"]
    print(f"full_v1: TP={m['true_positives']} FN={m['false_negatives']} TN={m['true_negatives']} "
          f"FP={m['false_positives']} precision={m['precision']:.3f} recall={m['recall']:.3f} "
          f"F1={m['f1_score']:.3f} FPR={m['false_positive_rate']:.3f}")
    print(f"Wrote {args.output}/backtest_results.json, backtest_summary.md, backtest_per_event.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
