"""
RSS Feed Ingestion - High-Signal, Low-Noise OSINT

Purpose: Fetch port authority RSS feeds for operational updates.

RSS is more valuable than social media for ports:
- Port authority RSS
- Shipping authority bulletins
- Maritime advisories

Examples:
- Port of Rotterdam
- Port of Singapore
- Port of LA
- Panama Canal Authority

Feed registry: config/rss_feeds.yaml
"""

import pandas as pd
from typing import Dict, List, Optional
from datetime import datetime
import feedparser
import logging
from pathlib import Path
import yaml
import requests
import warnings
import ssl
import socket
import urllib.error

logger = logging.getLogger(__name__)

# Suppress feedparser's XML parser warnings (common for malformed RSS feeds)
# These warnings come from the underlying XML parser (expat) via feedparser
# We suppress them because feedparser handles malformed XML gracefully
feedparser_logger = logging.getLogger('feedparser')
feedparser_logger.setLevel(logging.ERROR)  # Only show errors, not warnings

# Also suppress warnings from xml.sax (used by feedparser)
xml_logger = logging.getLogger('xml.sax')
xml_logger.setLevel(logging.ERROR)


class RSSIngest:
    """
    Fetches RSS feeds from port authorities and maritime sources.
    
    Returns articles with confidence 0.6 (higher than GDELT).
    """
    
    def __init__(self, feeds_config_path: str = "config/rss_feeds.yaml"):
        """
        Initialize RSS ingest with feed registry.
        
        Args:
            feeds_config_path: Path to RSS feeds configuration file
        """
        self.feeds_config_path = feeds_config_path
        self.feeds = self._load_feeds()
    
    def _load_feeds(self) -> Dict[str, str]:
        """
        Load RSS feed registry from config file.
        
        Returns:
            Dictionary mapping feed names to URLs
        """
        feeds_path = Path(self.feeds_config_path)
        
        if not feeds_path.exists():
            logger.warning(f"RSS feeds config not found: {feeds_path}")
            return {}
        
        try:
            with open(feeds_path, 'r') as f:
                config = yaml.safe_load(f)
                feeds = config.get('feeds', {})
                logger.info(f"Loaded {len(feeds)} RSS feeds")
                return feeds
        except Exception as e:
            logger.error(f"Failed to load RSS feeds config: {e}")
            return {}
    
    def fetch(self, feeds: Optional[Dict[str, str]] = None) -> pd.DataFrame:
        """
        Fetch articles from RSS feeds.
        
        Args:
            feeds: Optional dictionary of feed_name -> feed_url.
                   If None, uses feeds from config file.
        
        Returns:
            DataFrame with articles (timestamp, title, source, confidence)
        """
        if feeds is None:
            feeds = self.feeds
        
        if not feeds:
            logger.warning("No RSS feeds configured")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
        
        rows = []
        
        for name, url in feeds.items():
            try:
                # Suppress warnings during parsing (RSS feeds often have XML issues)
                # feedparser handles these gracefully and still extracts usable entries
                # The XML parser warnings are common and don't prevent extraction
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    # Temporarily suppress logging from feedparser's XML parser
                    old_level = logging.getLogger('feedparser').level
                    logging.getLogger('feedparser').setLevel(logging.ERROR)
                    try:
                        feed = feedparser.parse(url)
                    finally:
                        logging.getLogger('feedparser').setLevel(old_level)
                
                # RSS is dirty - be forgiving
                # Don't drop entire feed on parse errors, skip broken entries instead
                if feed.bozo:
                    # Only log if it's a serious error, not just XML well-formedness issues
                    bozo_exception = feed.bozo_exception
                    if bozo_exception:
                        # Common XML issues that we can ignore:
                        # - "not well-formed (invalid token)" - usually just malformed XML entities
                        # - "not well-formed" - general XML issues
                        # - "mismatched tag" - common XML structure issues
                        error_msg = str(bozo_exception)
                        ignorable_errors = [
                            "not well-formed",
                            "invalid token",
                            "mismatched tag"
                        ]
                        if any(ignorable in error_msg.lower() for ignorable in ignorable_errors):
                            # This is common and feedparser usually handles it - suppress warning
                            # feedparser still extracts usable entries despite XML issues
                            logger.debug(f"RSS feed {name} has XML parsing issues (common, continuing anyway)")
                        else:
                            # More serious errors - log as warning
                            logger.warning(f"RSS feed parse issue for {name}: {error_msg[:200]}")
                    # Continue anyway - feedparser may still have usable entries
                
                entry_count = 0
                skipped_count = 0
                
                # Check if feed has entries (even if bozo)
                if not hasattr(feed, 'entries') or not feed.entries:
                    logger.debug(f"RSS feed {name} has no entries (may be empty or fully broken)")
                    continue
                
                for entry in feed.entries:
                    try:
                        # Normalize timestamp aggressively
                        timestamp = self._normalize_timestamp(entry)
                        
                        # Skip entries without title (likely broken)
                        title = entry.get("title", "").strip()
                        if not title:
                            skipped_count += 1
                            continue
                        
                        # Skip entries with obviously broken titles (just whitespace, control chars, etc)
                        if len(title) < 3 or title.isspace():
                            skipped_count += 1
                            continue
                        
                        rows.append({
                            "timestamp": timestamp,
                            "title": title,
                            "source": f"rss:{name}",
                            "confidence": 0.6  # Higher than GDELT (port authority sources)
                        })
                        entry_count += 1
                    
                    except Exception as e:
                        # Skip broken entries, don't fail entire feed
                        skipped_count += 1
                        logger.debug(f"Skipped broken RSS entry from {name}: {e}")
                        continue
                
                if entry_count > 0:
                    logger.debug(f"Fetched {entry_count} articles from {name} (skipped {skipped_count} broken entries)")
                elif skipped_count > 0:
                    logger.debug(f"All entries from {name} were broken (skipped {skipped_count}) - feed may be empty or malformed")
                # Don't log warning if feed is just empty (common for some feeds)
                
            except (ssl.SSLError, urllib.error.HTTPError) as e:
                # SSL certificate errors - common for some feeds, log as debug
                # Check this BEFORE general URLError to catch SSL issues specifically
                error_msg = str(e)
                if "CERTIFICATE_VERIFY_FAILED" in error_msg or "certificate verify failed" in error_msg.lower() or "SSL" in error_msg or "certificate" in error_msg.lower():
                    logger.debug(f"RSS feed {name} SSL certificate issue (common, skipping): {error_msg[:100]}")
                else:
                    logger.debug(f"RSS feed {name} SSL/HTTP error (skipping): {error_msg[:100]}")
                continue
            except (requests.exceptions.RequestException, 
                    requests.exceptions.ConnectionError,
                    requests.exceptions.Timeout,
                    socket.error,
                    OSError) as e:
                # Network errors are common - log as debug, not warning
                error_msg = str(e)
                if "Connection reset" in error_msg or "Connection refused" in error_msg or "[Errno 54]" in error_msg:
                    logger.debug(f"RSS feed {name} connection issue (network problem, skipping): {error_msg[:100]}")
                elif "timeout" in error_msg.lower():
                    logger.debug(f"RSS feed {name} timeout (network slow, skipping): {error_msg[:100]}")
                else:
                    logger.debug(f"RSS feed {name} network error (skipping): {error_msg[:100]}")
                continue
            except urllib.error.URLError as e:
                # URLError can be network OR SSL - check the reason
                error_msg = str(e)
                if "SSL" in error_msg or "certificate" in error_msg.lower() or "CERTIFICATE_VERIFY_FAILED" in error_msg:
                    logger.debug(f"RSS feed {name} SSL certificate issue (common, skipping): {error_msg[:100]}")
                elif "Connection reset" in error_msg or "Connection refused" in error_msg or "[Errno 54]" in error_msg:
                    logger.debug(f"RSS feed {name} connection issue (network problem, skipping): {error_msg[:100]}")
                else:
                    logger.debug(f"RSS feed {name} URL error (skipping): {error_msg[:100]}")
                continue
            except Exception as e:
                # Catch-all for other errors (XML parsing, etc.)
                error_msg = str(e)
                # Don't log XML parsing errors as warnings - they're common
                if "xml" in error_msg.lower() or "parse" in error_msg.lower() or "mismatched" in error_msg.lower():
                    logger.debug(f"RSS feed {name} parsing error (skipping): {error_msg[:100]}")
                else:
                    logger.warning(f"Error processing RSS feed {name} ({url}): {error_msg[:200]}")
                continue
        
        # Return results after processing all feeds
        if rows:
            logger.info(f"Fetched {len(rows)} RSS articles from {len(feeds)} feeds")
            return pd.DataFrame(rows)
        else:
            logger.debug("No RSS articles found")
            return pd.DataFrame(columns=["timestamp", "title", "source", "confidence"])
    
    def _normalize_timestamp(self, entry) -> datetime:
        """
        Aggressively normalize RSS entry timestamp.
        
        Tries multiple methods to extract timestamp from entry.
        Returns current time as fallback if all methods fail.
        """
        # Method 1: published_parsed (most reliable)
        if hasattr(entry, 'published_parsed') and entry.published_parsed:
            try:
                # published_parsed is a time.struct_time tuple
                if isinstance(entry.published_parsed, tuple) and len(entry.published_parsed) >= 6:
                    return datetime(*entry.published_parsed[:6])
            except (ValueError, TypeError, IndexError):
                pass
        
        # Method 2: updated_parsed
        if hasattr(entry, 'updated_parsed') and entry.updated_parsed:
            try:
                if isinstance(entry.updated_parsed, tuple) and len(entry.updated_parsed) >= 6:
                    return datetime(*entry.updated_parsed[:6])
            except (ValueError, TypeError, IndexError):
                pass
        
        # Method 3: Parse published string
        if hasattr(entry, 'published') and entry.published:
            try:
                from dateutil.parser import parse as date_parse
                date_str = str(entry.published).strip()
                if date_str:
                    return date_parse(date_str, ignoretz=True)
            except (ValueError, TypeError, AttributeError):
                pass
        
        # Method 4: Parse updated string
        if hasattr(entry, 'updated') and entry.updated:
            try:
                from dateutil.parser import parse as date_parse
                date_str = str(entry.updated).strip()
                if date_str:
                    return date_parse(date_str, ignoretz=True)
            except (ValueError, TypeError, AttributeError):
                pass
        
        # Method 5: Try to parse any date-like field
        for field in ['date', 'pubDate', 'dc:date']:
            if hasattr(entry, field):
                try:
                    from dateutil.parser import parse as date_parse
                    date_str = str(getattr(entry, field)).strip()
                    if date_str:
                        return date_parse(date_str, ignoretz=True)
                except (ValueError, TypeError, AttributeError):
                    pass
        
        # Fallback: current time (don't log - this is common for broken feeds)
        return datetime.now()


if __name__ == "__main__":
    # Test RSS ingest
    ingest = RSSIngest()
    df = ingest.fetch()
    print(f"Fetched {len(df)} RSS articles")
    if not df.empty:
        print(df.head())
