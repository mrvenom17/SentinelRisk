#!/usr/bin/env python3
"""
Script to run SentinelGrid backtesting engine.

Usage:
    python run_backtest.py

This will:
1. Load ground truth events from backtesting/ground_truth_events.json
2. Replay SentinelGrid pipeline for each event (T-30 to T+10 days)
3. Compute metrics (precision, recall, F1, lead time)
4. Generate reports in backtesting/reports/
"""

import sys
import logging
from pathlib import Path

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('backtest.log'),
        logging.StreamHandler(sys.stdout)
    ]
)

from backtesting.runner import BacktestRunner

def main():
    """Run backtesting engine."""
    print("=" * 80)
    print("SentinelGrid Backtesting Engine")
    print("=" * 80)
    print()
    print("This engine evaluates historical performance without changing live logic.")
    print("All metrics are computed on decisions/postures, not raw anomalies.")
    print()
    print("Data Sources Tested:")
    print("  - Weather: NASA POWER (historical)")
    print("  - GDELT: Historical disruption events")
    print("  - RSS Feeds: Port authority feeds (config/rss_feeds.yaml)")
    print("  - MarineSIa AIS: Primary AIS source (historical aggregated)")
    print("  - AISStream: Fallback AIS source")
    print("  - Port Closures: Validated incidents")
    print()
    
    # Initialize runner
    try:
        runner = BacktestRunner(
            config_path="config/settings.yaml",
            ground_truth_path="backtesting/ground_truth_events.json"
        )
    except Exception as e:
        print(f"ERROR: Failed to initialize backtest runner: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    # Run backtest
    try:
        results = runner.run_backtest(output_dir="backtesting/reports")
        
        # Print summary
        print()
        print("=" * 80)
        print("Backtest Complete")
        print("=" * 80)
        print()
        
        metrics = results['metrics']
        print(f"Total Events Tested: {metrics.get('total_events', 0)}")
        print(f"True Positives: {metrics.get('true_positives', 0)}")
        print(f"False Positives: {metrics.get('false_positives', 0)}")
        print(f"False Negatives: {metrics.get('false_negatives', 0)}")
        print()
        print(f"Precision: {metrics.get('precision', 0.0):.3f}")
        print(f"Recall: {metrics.get('recall', 0.0):.3f}")
        print(f"F1-Score: {metrics.get('f1_score', 0.0):.3f}")
        print(f"False Positive Rate: {metrics.get('false_positive_rate', 0.0):.3f}")
        print(f"Miss Rate: {metrics.get('miss_rate', 0.0):.3f}")
        print()
        
        if metrics.get('lead_time_stats') and metrics['lead_time_stats'].get('count', 0) > 0:
            lt = metrics['lead_time_stats']
            print("Lead Time Statistics:")
            mean_lt = lt.get('mean')
            median_lt = lt.get('median')
            min_lt = lt.get('min')
            max_lt = lt.get('max')
            
            if mean_lt is not None:
                print(f"  Mean: {mean_lt:.1f} days")
            else:
                print(f"  Mean: N/A")
            
            if median_lt is not None:
                print(f"  Median: {median_lt:.1f} days")
            else:
                print(f"  Median: N/A")
            
            if min_lt is not None:
                print(f"  Min: {min_lt} days")
            else:
                print(f"  Min: N/A")
            
            if max_lt is not None:
                print(f"  Max: {max_lt} days")
            else:
                print(f"  Max: N/A")
            print()
        
        print("Reports generated:")
        print("  - backtesting/reports/backtest_results.json")
        print("  - backtesting/reports/backtest_summary.md")
        print("  - backtesting/reports/backtest_per_event.csv")
        print()
        
        return 0
        
    except Exception as e:
        print(f"ERROR: Backtest failed: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())
