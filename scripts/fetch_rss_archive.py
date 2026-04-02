#!/usr/bin/env python3
"""
One-time script to pre-fetch RSS archive for backtesting.

Usage:
    python scripts/fetch_rss_archive.py

This will:
1. Fetch RSS articles from configured feeds (config/rss_feeds.yaml)
2. Save to data/rss_archive/ as parquet files (one per year)
3. Enable deterministic backtesting without live RSS API calls

Note: RSS feeds typically only provide recent articles (last 30-90 days).
Historical coverage will be limited, but this ensures deterministic backtesting.

Run this once before running backtests.
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ingest.rss_archive import RSSArchiveFetcher
import logging

if __name__ == "__main__":
    import argparse
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    parser = argparse.ArgumentParser(description="Pre-fetch RSS archive for backtesting")
    parser.add_argument("--years", type=int, default=15,
                       help="Number of years to attempt fetching (default: 15)")
    parser.add_argument("--output", type=str, default="data/rss_archive",
                       help="Output directory (default: data/rss_archive)")
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("RSS Archive Pre-Ingestion")
    print("=" * 80)
    print()
    print(f"This will fetch RSS articles for the last {args.years} years.")
    print(f"Archive will be saved to: {args.output}")
    print()
    print("NOTE: RSS feeds typically only provide recent articles (last 30-90 days).")
    print("Historical coverage will be limited, but this ensures deterministic backtesting.")
    print()
    print("This is a one-time job that may take a few minutes.")
    print()
    
    response = input("Continue? (y/n): ")
    if response.lower() != 'y':
        print("Aborted.")
        sys.exit(0)
    
    fetcher = RSSArchiveFetcher(output_dir=args.output)
    fetcher.fetch_and_save_years(years=args.years)
    
    print()
    print("=" * 80)
    print("RSS Archive Fetch Complete!")
    print("=" * 80)
    print(f"Archive saved to: {args.output}")
    print()
    print("You can now run backtests with deterministic RSS data.")
    print("The backtesting engine will automatically use the archive.")
