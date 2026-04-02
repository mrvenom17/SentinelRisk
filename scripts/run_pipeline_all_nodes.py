"""
Run Pipeline for All Nodes - Operational Nodes Integration

Purpose: Run the standard pipeline for all watchlist nodes including
the newly added operational nodes.

Logs posture history per node without suppressing false positives.
"""

import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent.parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from main import SentinelGrid

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('pipeline_run.log')
    ]
)
logger = logging.getLogger(__name__)


def run_pipeline_for_all_nodes():
    """Run pipeline for all nodes and log posture history."""
    logger.info("=" * 80)
    logger.info("SENTINELGRID PIPELINE - ALL NODES")
    logger.info("=" * 80)
    
    # Initialize SentinelGrid
    logger.info("Initializing SentinelGrid...")
    sentinel = SentinelGrid()
    
    # Set execution window (last 7 days up to now for latest data)
    # This ensures we get the most recent data while maintaining context
    end_date = datetime.now()
    start_date = end_date - timedelta(days=7)  # Last 7 days for context + latest data
    
    logger.info(f"Execution window: {start_date.date()} to {end_date.date()}")
    logger.info(f"Processing all watchlist nodes...")
    
    # Run pipeline
    try:
        briefs = sentinel.run_pipeline(start_date, end_date)
        
        logger.info("=" * 80)
        logger.info("PIPELINE EXECUTION COMPLETE")
        logger.info("=" * 80)
        
        if not briefs:
            logger.info("No briefs generated (no significant risks detected)")
            return
        
        logger.info(f"Generated {len(briefs)} briefs")
        
        # Log posture history per node
        logger.info("\n" + "=" * 80)
        logger.info("POSTURE HISTORY BY NODE")
        logger.info("=" * 80)
        
        # Group briefs by node
        nodes_summary = {}
        for brief in briefs:
            node_id = brief.get('node_id', 'unknown')
            if node_id not in nodes_summary:
                nodes_summary[node_id] = {
                    'name': brief.get('node_name', node_id),
                    'postures': [],
                    'oci_values': [],
                    'timestamps': []
                }
            
            nodes_summary[node_id]['postures'].append(brief.get('posture', 'NORMAL'))
            nodes_summary[node_id]['oci_values'].append(brief.get('oci', 0.5))
            nodes_summary[node_id]['timestamps'].append(brief.get('timestamp', ''))
        
        # Log summary per node
        for node_id, summary in sorted(nodes_summary.items()):
            logger.info(f"\n{node_id} - {summary['name']}")
            logger.info(f"  Briefs: {len(summary['postures'])}")
            
            # Posture distribution
            posture_counts = {}
            for posture in summary['postures']:
                posture_counts[posture] = posture_counts.get(posture, 0) + 1
            
            logger.info(f"  Posture distribution:")
            for posture, count in sorted(posture_counts.items()):
                logger.info(f"    {posture}: {count}")
            
            # OCI range
            if summary['oci_values']:
                logger.info(f"  OCI range: {min(summary['oci_values']):.3f} to {max(summary['oci_values']):.3f}")
            
            # Latest posture
            if summary['postures']:
                logger.info(f"  Latest posture: {summary['postures'][-1]}")
        
        # Log all briefs (including false positives - not suppressed)
        logger.info("\n" + "=" * 80)
        logger.info("ALL BRIEFS (FALSE POSITIVES NOT SUPPRESSED)")
        logger.info("=" * 80)
        
        for i, brief in enumerate(briefs, 1):
            logger.info(f"\nBrief {i}:")
            logger.info(f"  Node: {brief.get('node_id')} - {brief.get('node_name')}")
            logger.info(f"  Posture: {brief.get('posture')}")
            logger.info(f"  OCI: {brief.get('oci', 0.5):.3f}")
            logger.info(f"  Confidence: {brief.get('confidence', 'UNKNOWN')}")
            logger.info(f"  Timestamp: {brief.get('timestamp', '')}")
            if brief.get('explanation'):
                logger.info(f"  Explanation: {brief.get('explanation')[:200]}...")
        
        logger.info("\n" + "=" * 80)
        logger.info("PIPELINE COMPLETE")
        logger.info("=" * 80)
        logger.info(f"Total briefs: {len(briefs)}")
        logger.info(f"Nodes with briefs: {len(nodes_summary)}")
        logger.info(f"Log file: pipeline_run.log")
        
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}")
        logger.exception("Pipeline error")
        raise


if __name__ == "__main__":
    run_pipeline_for_all_nodes()
