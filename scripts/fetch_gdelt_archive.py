#!/usr/bin/env python3
"""
One-time script to pre-fetch GDELT archive for backtesting.

Usage:
    python scripts/fetch_gdelt_archive.py --years 15

This will:
1. Fetch GDELT articles for the last N years
2. Save to data/gdelt_archive/ as parquet files (one per year)
3. Enable deterministic backtesting without API rate limits

Run this once before running backtests.
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from ingest.gdelt_archive import GDELTArchiveFetcher
import logging

if __name__ == "__main__":
    import argparse
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    parser = argparse.ArgumentParser(description="Pre-fetch GDELT archive for backtesting")
    parser.add_argument("--years", type=int, default=15, 
                       help="Number of years to fetch (default: 15)")
    parser.add_argument("--output", type=str, default="data/gdelt_archive",
                       help="Output directory (default: data/gdelt_archive)")
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("GDELT Archive Pre-Ingestion")
    print("=" * 80)
    print()
    print(f"This will fetch GDELT articles for the last {args.years} years.")
    print(f"Archive will be saved to: {args.output}")
    print()
    print("This is a one-time job that may take several hours.")
    print("The archive enables deterministic backtesting without API rate limits.")
    print()
    
    response = input("Continue? (y/n): ")
    if response.lower() != 'y':
        print("Aborted.")
        sys.exit(0)
    
    fetcher = GDELTArchiveFetcher(output_dir=args.output)
    fetcher.fetch_and_save_years(years=args.years)
    
    print()
    print("=" * 80)
    print("GDELT Archive Fetch Complete!")
    print("=" * 80)
    print(f"Archive saved to: {args.output}")
    print()
    print("You can now run backtests with deterministic GDELT data.")
    print("The backtesting engine will automatically use the archive.")
