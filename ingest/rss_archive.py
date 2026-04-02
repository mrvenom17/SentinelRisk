"""
RSS Archive - Pre-ingested RSS feeds for backtesting

Purpose: Fetch and store RSS feed articles locally for deterministic backtesting.
Similar to GDELT archive, this replaces live RSS API calls during backtesting.

Usage:
    # One-time fetch (run once to build archive)
    fetcher = RSSArchiveFetcher()
    fetcher.fetch_and_save_years(years=15)
    
    # During backtesting
    reader = RSSArchiveReader()
    articles = reader.query(start_date, end_date)
"""

import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional
import logging
import yaml
from ingest.rss_ingest import RSSIngest

logger = logging.getLogger(__name__)


class RSSArchiveFetcher:
    """
    Fetches RSS feeds for historical periods and saves to local archive.
    """
    
    def __init__(self, output_dir: str = "data/rss_archive"):
        """Initialize RSS archive fetcher."""
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Load RSS feed configuration
        feeds_config_path = Path("config/rss_feeds.yaml")
        if feeds_config_path.exists():
            with open(feeds_config_path, 'r') as f:
                config = yaml.safe_load(f)
                self.feeds = config.get('feeds', {})
        else:
            logger.warning(f"RSS feeds config not found: {feeds_config_path}")
            self.feeds = {}
    
    def fetch_year(self, year: int) -> pd.DataFrame:
        """Fetch all RSS articles for a given year."""
        start_date = datetime(year, 1, 1)
        end_date = datetime(year, 12, 31, 23, 59, 59)
        return self.fetch_range(start_date, end_date)
    
    def fetch_range(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """
        Fetch RSS articles for a date range.
        
        Note: RSS feeds typically only have recent articles (last 30-90 days).
        This method fetches what's available, but historical data may be limited.
        """
        all_articles = []
        
        # Use RSSIngest to fetch articles
        rss_ingest = RSSIngest()
        
        # Fetch current articles (RSS feeds are typically recent-only)
        try:
            articles_df = rss_ingest.fetch()
            
            if not articles_df.empty:
                # Filter by date range
                articles_df['timestamp'] = pd.to_datetime(articles_df['timestamp'])
                filtered = articles_df[
                    (articles_df['timestamp'] >= start_date) &
                    (articles_df['timestamp'] <= end_date)
                ]
                
                if not filtered.empty:
                    all_articles.append(filtered)
                    logger.info(f"Fetched {len(filtered)} RSS articles for {start_date.date()} to {end_date.date()}")
        except Exception as e:
            logger.warning(f"Error fetching RSS articles: {e}")
        
        if all_articles:
            df = pd.concat(all_articles, ignore_index=True)
            # Deduplicate by title and source (RSS feeds don't always have URLs)
            df = df.drop_duplicates(subset=['title', 'source'])
            logger.info(f"Total fetched: {len(df)} unique RSS articles")
            return df
        else:
            logger.warning(f"No RSS articles found for {start_date.date()} to {end_date.date()}")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
    
    def save_year(self, year: int, df: pd.DataFrame):
        """Save articles for a year to parquet file."""
        if df.empty:
            logger.warning(f"No articles to save for year {year}")
            return
        
        year_file = self.output_dir / f"{year}.parquet"
        df.to_parquet(year_file, index=False)
        logger.info(f"Saved {len(df)} RSS articles to {year_file}")
    
    def fetch_and_save_years(self, years: int = 15):
        """
        Fetch and save RSS articles for the last N years.
        
        Note: RSS feeds typically only provide recent articles (last 30-90 days).
        This method will fetch what's available, but historical coverage will be limited.
        """
        current_year = datetime.now().year
        start_year = current_year - years + 1
        
        logger.info(f"Fetching RSS archive for years {start_year} to {current_year}")
        logger.warning("Note: RSS feeds typically only provide recent articles (last 30-90 days). Historical coverage will be limited.")
        
        for year in range(start_year, current_year + 1):
            logger.info(f"Fetching RSS articles for year {year}...")
            df = self.fetch_year(year)
            
            if not df.empty:
                self.save_year(year, df)
            else:
                logger.warning(f"No articles found for year {year}")
            
            # Small delay between years
            import time
            time.sleep(1)


class RSSArchiveReader:
    """
    Reads from pre-ingested RSS archive for backtesting.
    
    This replaces live RSS API calls with local file reads.
    """
    
    def __init__(self, archive_dir: str = "data/rss_archive"):
        """Initialize archive reader."""
        self.archive_dir = Path(archive_dir)
    
    def query(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """
        Query local RSS archive for articles in date range.
        
        Args:
            start_date: Start datetime
            end_date: End datetime
        
        Returns:
            DataFrame with articles
        """
        if not self.archive_dir.exists():
            logger.warning(f"RSS archive directory not found: {self.archive_dir}")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
        
        all_articles = []
        
        # Load relevant year files
        for year in range(start_date.year, end_date.year + 1):
            year_file = self.archive_dir / f"{year}.parquet"
            
            if not year_file.exists():
                logger.debug(f"RSS archive file not found for year {year}: {year_file}")
                continue
            
            try:
                df = pd.read_parquet(year_file)
                
                if df.empty:
                    continue
                
                # Filter by date range
                df['timestamp'] = pd.to_datetime(df['timestamp'])
                df_filtered = df[
                    (df['timestamp'] >= start_date) &
                    (df['timestamp'] <= end_date)
                ].copy()
                
                if not df_filtered.empty:
                    all_articles.append(df_filtered)
                    logger.debug(f"Loaded {len(df_filtered)} RSS articles from {year_file}")
            
            except Exception as e:
                logger.warning(f"Error reading RSS archive file {year_file}: {e}")
                continue
        
        if all_articles:
            result = pd.concat(all_articles, ignore_index=True)
            logger.info(f"Query returned {len(result)} RSS articles from archive")
            return result
        else:
            logger.debug("No RSS articles found in archive for date range")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Pre-fetch RSS archive for backtesting")
    parser.add_argument("--years", type=int, default=15, help="Number of years to fetch")
    parser.add_argument("--output", type=str, default="data/rss_archive", help="Output directory")
    
    args = parser.parse_args()
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    fetcher = RSSArchiveFetcher(output_dir=args.output)
    fetcher.fetch_and_save_years(years=args.years)
    
    print(f"\nRSS archive fetch complete!")
    print(f"Archive saved to: {args.output}")
    print(f"\nNote: RSS feeds typically only provide recent articles. Historical coverage will be limited.")
