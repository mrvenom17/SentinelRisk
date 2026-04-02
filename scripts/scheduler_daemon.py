"""
SentinelGrid Scheduler Daemon

Purpose: Automatically run the pipeline every 6 hours to update all nodes
with the latest operational intelligence data.

Runs continuously in the background, handling errors gracefully and logging
all execution attempts.
"""

import sys
import time
import logging
import signal
from pathlib import Path
from datetime import datetime, timedelta
from threading import Event

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    env_paths = [
        Path.cwd() / '.env',
        Path(__file__).parent.parent / '.env',
        Path.home() / '.env',
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    pass

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.run_pipeline_all_nodes import run_pipeline_for_all_nodes

# Configure logging
log_dir = Path(__file__).parent.parent / 'logs'
log_dir.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_dir / 'scheduler_daemon.log')
    ]
)
logger = logging.getLogger(__name__)

# Global flag for graceful shutdown
shutdown_event = Event()


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    logger.info(f"Received signal {signum}, shutting down gracefully...")
    shutdown_event.set()


def run_scheduled_update():
    """Run a single pipeline update cycle."""
    cycle_start = datetime.now()
    logger.info("=" * 80)
    logger.info(f"SCHEDULED UPDATE CYCLE - {cycle_start.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 80)
    
    try:
        # Run the pipeline for all nodes
        # This will fetch the latest data (last 7 days for context, up to now)
        run_pipeline_for_all_nodes()
        
        cycle_end = datetime.now()
        duration = (cycle_end - cycle_start).total_seconds()
        
        logger.info("=" * 80)
        logger.info(f"UPDATE CYCLE COMPLETE - Duration: {duration:.1f} seconds")
        logger.info(f"Next update scheduled in 6 hours")
        logger.info("=" * 80)
        
        return True
        
    except Exception as e:
        cycle_end = datetime.now()
        duration = (cycle_end - cycle_start).total_seconds()
        
        logger.error("=" * 80)
        logger.error(f"UPDATE CYCLE FAILED - Duration: {duration:.1f} seconds")
        logger.error(f"Error: {e}")
        logger.exception("Update cycle error details")
        logger.error("Will retry in 6 hours")
        logger.error("=" * 80)
        
        return False


def scheduler_loop(interval_hours=6):
    """
    Main scheduler loop that runs updates every N hours.
    
    Args:
        interval_hours: Hours between updates (default: 6)
    """
    # Register signal handlers for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    interval_seconds = interval_hours * 3600
    
    logger.info("=" * 80)
    logger.info("SENTINELGRID SCHEDULER DAEMON STARTING")
    logger.info("=" * 80)
    logger.info(f"Update interval: {interval_hours} hours ({interval_seconds} seconds)")
    logger.info(f"Log file: {log_dir / 'scheduler_daemon.log'}")
    logger.info("Press Ctrl+C to stop")
    logger.info("=" * 80)
    
    # Run initial update immediately
    logger.info("Running initial update...")
    run_scheduled_update()
    
    # Main loop
    cycle_count = 0
    while not shutdown_event.is_set():
        try:
            # Wait for the interval (with periodic checks for shutdown signal)
            logger.info(f"Waiting {interval_hours} hours until next update...")
            
            # Wait in smaller chunks to allow graceful shutdown
            wait_interval = min(300, interval_seconds)  # Check every 5 minutes max
            elapsed = 0
            while elapsed < interval_seconds and not shutdown_event.is_set():
                time.sleep(wait_interval)
                elapsed += wait_interval
                
                # Log progress every hour
                if elapsed % 3600 == 0:
                    hours_remaining = (interval_seconds - elapsed) / 3600
                    logger.info(f"Next update in {hours_remaining:.1f} hours...")
            
            # Check if we should shutdown
            if shutdown_event.is_set():
                logger.info("Shutdown signal received, exiting scheduler loop")
                break
            
            # Run scheduled update
            cycle_count += 1
            logger.info(f"\n{'=' * 80}")
            logger.info(f"SCHEDULED UPDATE #{cycle_count}")
            logger.info(f"{'=' * 80}\n")
            
            run_scheduled_update()
            
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received, shutting down...")
            break
        except Exception as e:
            logger.error(f"Unexpected error in scheduler loop: {e}")
            logger.exception("Scheduler loop error")
            # Continue running despite errors
            logger.info("Continuing scheduler loop...")
            time.sleep(60)  # Wait 1 minute before continuing
    
    logger.info("=" * 80)
    logger.info("SENTINELGRID SCHEDULER DAEMON STOPPED")
    logger.info("=" * 80)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='SentinelGrid Scheduler Daemon')
    parser.add_argument(
        '--interval',
        type=float,
        default=6.0,
        help='Update interval in hours (default: 6.0)'
    )
    parser.add_argument(
        '--no-initial',
        action='store_true',
        help='Skip initial update (wait for first scheduled interval)'
    )
    
    args = parser.parse_args()
    
    if args.no_initial:
        # Don't run initial update, just start the loop
        logger.info("Skipping initial update, waiting for first scheduled interval...")
        shutdown_event = Event()
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        interval_seconds = args.interval * 3600
        cycle_count = 0
        
        while not shutdown_event.is_set():
            try:
                logger.info(f"Waiting {args.interval} hours until first update...")
                wait_interval = min(300, interval_seconds)
                elapsed = 0
                while elapsed < interval_seconds and not shutdown_event.is_set():
                    time.sleep(wait_interval)
                    elapsed += wait_interval
                    if elapsed % 3600 == 0:
                        hours_remaining = (interval_seconds - elapsed) / 3600
                        logger.info(f"First update in {hours_remaining:.1f} hours...")
                
                if shutdown_event.is_set():
                    break
                
                cycle_count += 1
                logger.info(f"\n{'=' * 80}")
                logger.info(f"SCHEDULED UPDATE #{cycle_count}")
                logger.info(f"{'=' * 80}\n")
                
                run_scheduled_update()
                
            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Error in scheduler: {e}")
                logger.exception("Scheduler error")
                time.sleep(60)
    else:
        # Run with initial update
        scheduler_loop(interval_hours=args.interval)
