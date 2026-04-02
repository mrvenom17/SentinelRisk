"""
GDELT Archive Pre-Ingestion - One-Time Historical Data Fetch

Purpose: Pre-fetch GDELT articles for last 10-15 years and save locally.
This enables deterministic backtesting without API rate limits.

Usage:
    python -m ingest.gdelt_archive --years 15 --output data/gdelt_archive/

This is a one-time job that should be run before backtesting.
"""

import pandas as pd
import requests
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional
import time
import argparse
import json

logger = logging.getLogger(__name__)


class GDELTArchiveFetcher:
    """
    Fetches GDELT articles for historical periods and saves to local archive.
    """
    
    BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
    
    # Header is crucial for GDELT to avoid 403 Forbidden
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }

    # Maritime/port disruption keywords
    MARITIME_KEYWORDS = [
        "port closure",
        "port shutdown",
        "port disruption",
        "harbor closure",
        "maritime strike",
        "port congestion",
        "shipping delay",
        "port backlog",
        "port closure",
        "terminal shutdown",
        "dockworker strike",
        "port authority",
        "maritime disruption",
        "vessel congestion",
        "port terminal"
    ]
    
    def __init__(self, output_dir: str = "data/gdelt_archive"):
        """Initialize archive fetcher."""
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def fetch_year(self, year: int) -> pd.DataFrame:
        """Fetch all GDELT articles for a given year."""
        start_date = datetime(year, 1, 1)
        end_date = datetime(year, 12, 31, 23, 59, 59)
        return self.fetch_range(start_date, end_date)
    
    def fetch_range(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """
        Fetch GDELT articles for a date range, splitting keywords to avoid query length limits.
        """
        # Split keywords into smaller chunks (GDELT API fails if query is too long)
        chunk_size = 5
        keyword_chunks = [
            self.MARITIME_KEYWORDS[i:i + chunk_size] 
            for i in range(0, len(self.MARITIME_KEYWORDS), chunk_size)
        ]
        
        all_articles = []
        current_start = start_date
        
        while current_start <= end_date:
            current_end = min(current_start + timedelta(days=30), end_date)
            
            # Loop through keyword chunks for THIS time period
            for kw_chunk in keyword_chunks:
                # Construct smaller query
                query_terms = [f'"{term}"' for term in kw_chunk]
                query = f"({' OR '.join(query_terms)})"
                
                chunk_success = False
                
                # Retry mechanism
                for attempt in range(3):
                    try:
                        logger.info(f"Fetching GDELT ({current_start.date()}): Querying {len(kw_chunk)} keywords (Attempt {attempt+1})")
                        
                        params = {
                            "query": query,
                            "mode": "artlist",
                            "format": "json",
                            "startdatetime": current_start.strftime("%Y%m%d%H%M%S"),
                            "enddatetime": current_end.strftime("%Y%m%d%H%M%S"),
                            "maxrecords": 250
                        }
                        
                        response = requests.get(
                            self.BASE_URL, 
                            params=params, 
                            headers=self.HEADERS, 
                            timeout=60
                        )
                        
                        if response.status_code != 200:
                            logger.warning(f"Status {response.status_code} for {current_start.date()}. Body: {response.text[:100]}")
                            time.sleep(2 * (attempt + 1))
                            continue
                            
                        if "Your query was too short or too long" in response.text:
                            logger.error("Query still too long even after splitting! Reduce chunk_size.")
                            break # Don't retry same query
                            
                        if not response.text.strip():
                            time.sleep(1)
                            continue

                        try:
                            data = response.json()
                        except json.JSONDecodeError:
                            logger.warning(f"Invalid JSON for {current_start.date()}. Raw text: {response.text[:100]}")
                            time.sleep(2)
                            continue

                        articles_list = data.get("articles", [])
                        if not isinstance(articles_list, list):
                            chunk_success = True 
                            break

                        for article in articles_list:
                            if not isinstance(article, dict): continue
                            
                            timestamp = current_start
                            if "seendate" in article:
                                try:
                                    s = str(article["seendate"]).strip()
                                    if 'T' in s: s = s.replace('Z', '').replace('T', '')
                                    if len(s) >= 14: timestamp = datetime.strptime(s[:14], "%Y%m%d%H%M%S")
                                    elif len(s) >= 8: timestamp = datetime.strptime(s[:8], "%Y%m%d")
                                except Exception: pass
                            
                            all_articles.append({
                                "timestamp": timestamp,
                                "title": article.get("title", ""),
                                "url": article.get("url", ""),
                                "source": article.get("source", ""),
                                "domain": article.get("domain", ""),
                                "seendate": article.get("seendate", ""),
                            })
                        
                        chunk_success = True
                        break # Success for this keyword chunk

                    except Exception as e:
                        logger.error(f"Error fetching chunk: {e}")
                        time.sleep(2)

                # Small sleep between keyword chunks to be polite
                time.sleep(1)

            # Move to next time period
            current_start = current_end + timedelta(days=1)
            
        if all_articles:
            df = pd.DataFrame(all_articles)
            # CRITICAL: Deduplicate because an article might match keywords in different chunks
            df = df.drop_duplicates(subset=['url'])
            logger.info(f"Total fetched: {len(df)} unique articles for {start_date.date()} to {end_date.date()}")
            return df
        else:
            return pd.DataFrame(columns=["timestamp", "title", "url", "source", "domain", "seendate"])
            
    def save_year(self, year: int, df: pd.DataFrame):
        """Save articles for a year to parquet file."""
        if df.empty:
            logger.warning(f"No data to save for year {year}")
            return
        
        output_path = self.output_dir / f"{year}.parquet"
        df.to_parquet(output_path, index=False)
        logger.info(f"Saved {len(df)} articles to {output_path}")
    
    def fetch_and_save_years(self, years: int = 15):
        """Fetch and save GDELT articles for the last N years."""
        current_year = datetime.now().year
        # Start from 2017 specifically as per your logs, or calculate based on years
        start_year = current_year - years + 1
        
        logger.info(f"Fetching GDELT archive for years {start_year} to {current_year}")
        
        for year in range(start_year, current_year + 1):
            logger.info(f"Processing year {year}...")
            df = self.fetch_year(year)
            if not df.empty:
                self.save_year(year, df)
            else:
                logger.warning(f"No articles found for year {year}")


# Reader class remains unchanged
class GDELTArchiveReader:
    def __init__(self, archive_dir: str = "data/gdelt_archive"):
        self.archive_dir = Path(archive_dir)
    
    def query(self, start_date: datetime, end_date: datetime, port_keywords: Optional[list] = None) -> pd.DataFrame:
        if not self.archive_dir.exists():
            return pd.DataFrame(columns=["timestamp", "title", "url", "source", "domain", "seendate"])
        
        all_articles = []
        for year in range(start_date.year, end_date.year + 1):
            year_file = self.archive_dir / f"{year}.parquet"
            if year_file.exists():
                try:
                    df = pd.read_parquet(year_file)
                    df['timestamp'] = pd.to_datetime(df['timestamp'])
                    mask = (df['timestamp'] >= start_date) & (df['timestamp'] <= end_date)
                    if not df[mask].empty:
                        all_articles.append(df[mask])
                except Exception: continue
        
        if all_articles:
            return pd.concat(all_articles, ignore_index=True)
        return pd.DataFrame(columns=["timestamp", "title", "url", "source", "domain", "seendate"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pre-fetch GDELT archive for backtesting")
    parser.add_argument("--years", type=int, default=15, help="Number of years to fetch")
    parser.add_argument("--output", type=str, default="data/gdelt_archive", help="Output directory")
    
    args = parser.parse_args()
    
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    fetcher = GDELTArchiveFetcher(output_dir=args.output)
    fetcher.fetch_and_save_years(years=args.years)