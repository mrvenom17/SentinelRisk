"""
GDELT DOC Adapter - Real OSINT Backbone

Purpose: Fetch infrastructure disruption articles from GDELT DOC API.
GDELT DOC provides article-level data (cleaner than EVENTS API).

What GDELT is good for:
- First media signal
- Event persistence
- Cross-region confirmation

What it is NOT:
- Ground truth
- Severity
- Operations timing

CRITICAL RULE: Do NOT inject GDELT directly into decisions.
Pipe it through: GDELT → osint_gating.py → persistence + multisource check

API: https://api.gdeltproject.org/api/v2/doc/doc
Free, public, no authentication required.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import requests
import logging

logger = logging.getLogger(__name__)


class GDELTAdapter:
    """
    Fetches infrastructure disruption articles from GDELT.
    
    Priority:
    1. Local archive (if available) - for backtesting
    2. DOC API (fallback) - for live operations
    
    Uses DOC API (not EVENTS) for cleaner article-level data.
    Returns articles with confidence 0.4 (first media signal).
    """
    
    BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
    
    def __init__(self, use_archive: bool = True, archive_dir: str = "data/gdelt_archive"):
        """
        Initialize GDELT adapter.
        
        Args:
            use_archive: If True, use local archive (for backtesting). If False, use API.
            archive_dir: Directory containing pre-ingested GDELT archive
        """
        self.use_archive = use_archive
        self.archive_dir = archive_dir
        
        if use_archive:
            try:
                from ingest.gdelt_archive import GDELTArchiveReader
                self.archive_reader = GDELTArchiveReader(archive_dir=archive_dir)
                logger.info(f"GDELT adapter using local archive: {archive_dir}")
            except ImportError:
                logger.warning("GDELT archive module not available, falling back to API")
                self.use_archive = False
                self.archive_reader = None
        else:
            self.archive_reader = None
    
    def fetch_events(self, query: str, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        """
        Fetch articles from GDELT DOC API.
        
        Args:
            query: Search query (e.g., port disruption terms)
            start_date: Start datetime
            end_date: End datetime
        
        Returns:
            DataFrame with articles (timestamp, title, source, confidence)
        """
        params = {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "startdatetime": start_date.strftime("%Y%m%d%H%M%S"),
            "enddatetime": end_date.strftime("%Y%m%d%H%M%S"),
            "maxrecords": 250
        }
        
        try:
            r = requests.get(self.BASE_URL, params=params, timeout=30)
            
            # Check response status
            if r.status_code != 200:
                logger.warning(f"GDELT API returned status {r.status_code}")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            # Check if response is empty
            if not r.text or len(r.text.strip()) == 0:
                logger.debug("GDELT API returned empty response")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            # Check content type
            content_type = r.headers.get('content-type', '').lower()
            if 'application/json' not in content_type and 'text/json' not in content_type:
                # Check if it's HTML (error page)
                if r.text.strip().startswith('<'):
                    logger.warning(f"GDELT API returned HTML (likely error page)")
                    return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            # Try to parse JSON
            try:
                data = r.json()
            except ValueError as json_error:
                logger.warning(f"GDELT API response is not valid JSON: {json_error}")
                logger.debug(f"Response preview: {r.text[:200]}")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            # Validate response structure
            if not isinstance(data, dict):
                logger.warning(f"GDELT API response is not a dict")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            articles_list = data.get("articles", [])
            if not isinstance(articles_list, list):
                logger.warning(f"GDELT API articles field is not a list")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
            
            articles = []
            for article in articles_list:
                if not isinstance(article, dict):
                    continue
                
                # Parse timestamp from seendate
                # GDELT seendate format: "20200121T173000Z" (ISO format) or "20200121173000" (compact)
                timestamp = start_date  # Default
                if "seendate" in article:
                    try:
                        seendate_str = str(article["seendate"]).strip()
                        if not seendate_str:
                            continue
                        
                        # Try ISO format first: "20200121T173000Z"
                        if 'T' in seendate_str:
                            # Remove Z and parse ISO format
                            seendate_clean = seendate_str.replace('Z', '').replace('T', '')
                            if len(seendate_clean) >= 14:
                                timestamp = datetime.strptime(seendate_clean[:14], "%Y%m%d%H%M%S")
                        # Try compact format: "20200121173000"
                        elif len(seendate_str) >= 14:
                            timestamp = datetime.strptime(seendate_str[:14], "%Y%m%d%H%M%S")
                        # Try date only: "20200121"
                        elif len(seendate_str) >= 8:
                            timestamp = datetime.strptime(seendate_str[:8], "%Y%m%d")
                    except (ValueError, TypeError) as e:
                        logger.debug(f"Could not parse seendate '{article.get('seendate')}': {e}")
                        pass
                
                articles.append({
                    "timestamp": timestamp,
                    "title": article.get("title", ""),
                    "source": "gdelt",
                    "confidence": 0.4  # First media signal
                })
            
            if articles:
                logger.info(f"Fetched {len(articles)} GDELT articles")
                return pd.DataFrame(articles)
            else:
                logger.debug("No GDELT articles found")
                return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
                
        except requests.exceptions.RequestException as e:
            logger.warning(f"GDELT API request failed: {e}")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
        except Exception as e:
            logger.error(f"Error parsing GDELT response: {e}")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
    
    def fetch_disruption_events(self, start_time: datetime, end_time: datetime,
                                watchlist_nodes: Optional[List[Dict]] = None,
                                max_distance_km: float = 50.0) -> pd.DataFrame:
        """
        Fetch disruption events from GDELT for watchlist nodes.
        
        Uses local archive if available (for backtesting), otherwise API.
        
        Args:
            start_time: Start of time range
            end_time: End of time range
            watchlist_nodes: List of watchlist nodes
            max_distance_km: Maximum distance from watchlist node (km)
        
        Returns:
            DataFrame with disruption events (timestamp, lat, lon, title, source, confidence)
        """
        if not watchlist_nodes:
            logger.warning("No watchlist nodes provided - cannot fetch GDELT events")
            return pd.DataFrame()
        
        # Try archive first (for backtesting)
        if self.use_archive and self.archive_reader:
            try:
                articles_df = self.archive_reader.query(start_time, end_time)
                
                if not articles_df.empty:
                    logger.debug(f"Loaded {len(articles_df)} articles from GDELT archive")
                else:
                    logger.debug("No articles in GDELT archive for date range, trying API")
                    # Fall back to API if archive is empty
                    articles_df = self.fetch_events_via_api(start_time, end_time)
            except Exception as e:
                logger.warning(f"Error reading GDELT archive: {e}, falling back to API")
                articles_df = self.fetch_events_via_api(start_time, end_time)
        else:
            # Use API directly
            articles_df = self.fetch_events_via_api(start_time, end_time)
        
        if articles_df.empty:
            logger.debug("No GDELT disruption articles found")
            return pd.DataFrame()
        
        # Map articles to watchlist nodes
        all_articles = []
        for _, article in articles_df.iterrows():
            for node in watchlist_nodes:
                all_articles.append({
                    'timestamp': article['timestamp'],
                    'lat': node['lat'],
                    'lon': node['lon'],
                    'node_id': node.get('node_id'),
                    'title': article.get('title', ''),
                    'source': 'gdelt',
                    'confidence': 0.4
                })
        
        if not all_articles:
            return pd.DataFrame()
        
        df = pd.DataFrame(all_articles)
        return df
    
    def fetch_events_via_api(self, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        Fetch events via GDELT API (fallback method).
        
        Args:
            start_time: Start datetime
            end_time: End datetime
        
        Returns:
            DataFrame with articles
        """
        # Port disruption query terms
        disruption_terms = [
            "port closure",
            "port shutdown",
            "port disruption",
            "harbor closure",
            "maritime strike",
            "port congestion",
            "shipping delay",
            "port backlog"
        ]
        
        # GDELT requires OR queries to be wrapped in parentheses
        query_terms = [f'"{term}"' for term in disruption_terms]
        query = f"({' OR '.join(query_terms)})"
        return self.fetch_events(query, start_time, end_time)


if __name__ == "__main__":
    # Test GDELT adapter
    adapter = GDELTAdapter()
    
    watchlist = [
        {'node_id': 'SIN-001', 'lat': 1.2897, 'lon': 103.8501, 'name': 'Singapore Port'}
    ]
    
    start = datetime(2024, 1, 1)
    end = datetime(2024, 1, 7)
    
    events = adapter.fetch_disruption_events(start, end, watchlist)
    print(f"Fetched {len(events)} disruption events")
