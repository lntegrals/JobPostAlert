"""
Scheduler for Job Radar.

Provides APScheduler-based continuous operation with configurable schedules.
"""

import logging
import signal
import sys
from datetime import datetime
from typing import Optional

from .config import get_config
from .orchestrator import get_orchestrator
from .reconciliation import run_reconciliation
from .storage import get_storage

logger = logging.getLogger(__name__)

# Optional APScheduler import
try:
    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    from apscheduler.triggers.cron import CronTrigger
    HAS_APSCHEDULER = True
except ImportError:
    HAS_APSCHEDULER = False
    logger.warning("APScheduler not installed. Install with: pip install apscheduler")


def setup_logging() -> None:
    """Configure logging for the application."""
    config = get_config()
    
    # Create logs directory if needed
    config.log_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Configure root logger
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(config.log_path),
            logging.StreamHandler(sys.stdout),
        ]
    )
    
    # Reduce noise from some libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


def poll_job():
    """Job function for polling."""
    try:
        orchestrator = get_orchestrator()
        result = orchestrator.run_poll_cycle()
        logger.info(f"Poll complete: {result['new_jobs']} new jobs")
    except Exception as e:
        logger.exception("Poll job failed")


def digest_job(digest_name: str):
    """Job function for sending digest."""
    try:
        orchestrator = get_orchestrator()
        success, error = orchestrator.send_digest(digest_name)
        if success:
            logger.info(f"Digest '{digest_name}' sent successfully")
        else:
            logger.error(f"Digest '{digest_name}' failed: {error}")
    except Exception as e:
        logger.exception(f"Digest job '{digest_name}' failed")


def reconciliation_job():
    """Job function for daily reconciliation."""
    try:
        result = run_reconciliation()
        logger.info(f"Reconciliation complete: {result['late_caught_count']} late-caught jobs")
    except Exception as e:
        logger.exception("Reconciliation job failed")


def cleanup_job():
    """Job function for data cleanup."""
    try:
        storage = get_storage()
        config = get_config()
        jobs, runs, errors = storage.cleanup_old_data(
            keep_jobs_days=config.reliability.retention_keep_jobs_days,
            keep_logs_days=config.reliability.retention_keep_logs_days,
        )
        logger.info(f"Cleanup: removed {jobs} jobs, {runs} runs, {errors} errors")
    except Exception as e:
        logger.exception("Cleanup job failed")


class Scheduler:
    """APScheduler-based job scheduler."""
    
    def __init__(self):
        if not HAS_APSCHEDULER:
            raise RuntimeError("APScheduler not installed. Install with: pip install apscheduler")
        
        self.config = get_config()
        self.scheduler = BlockingScheduler(timezone=self.config.timezone)
        self._setup_jobs()
        self._setup_signal_handlers()
    
    def _setup_jobs(self) -> None:
        """Configure scheduled jobs."""
        schedule_config = self.config.schedule
        
        # Polling job
        poll_minutes = schedule_config.polling_default_minutes
        self.scheduler.add_job(
            poll_job,
            trigger=IntervalTrigger(minutes=poll_minutes),
            id="poll",
            name="Poll all sources",
            replace_existing=True,
        )
        logger.info(f"Scheduled polling every {poll_minutes} minutes")
        
        # Digest jobs
        for digest in schedule_config.digests:
            name = digest.get("name", "digest")
            time_str = digest.get("time_local", "08:00")
            hour, minute = map(int, time_str.split(":"))
            
            self.scheduler.add_job(
                digest_job,
                args=[name],
                trigger=CronTrigger(hour=hour, minute=minute),
                id=f"digest_{name}",
                name=f"Send {name} digest",
                replace_existing=True,
            )
            logger.info(f"Scheduled '{name}' digest at {time_str}")
        
        # Reconciliation job
        recon_time = schedule_config.reconciliation_time
        hour, minute = map(int, recon_time.split(":"))
        self.scheduler.add_job(
            reconciliation_job,
            trigger=CronTrigger(hour=hour, minute=minute),
            id="reconciliation",
            name="Daily reconciliation",
            replace_existing=True,
        )
        logger.info(f"Scheduled reconciliation at {recon_time}")
        
        # Daily cleanup job (run at 03:00)
        self.scheduler.add_job(
            cleanup_job,
            trigger=CronTrigger(hour=3, minute=0),
            id="cleanup",
            name="Daily cleanup",
            replace_existing=True,
        )
        logger.info("Scheduled daily cleanup at 03:00")
    
    def _setup_signal_handlers(self) -> None:
        """Setup graceful shutdown handlers."""
        def shutdown(signum, frame):
            logger.info("Received shutdown signal, stopping scheduler...")
            self.scheduler.shutdown(wait=False)
            sys.exit(0)
        
        signal.signal(signal.SIGINT, shutdown)
        signal.signal(signal.SIGTERM, shutdown)
    
    def start(self) -> None:
        """Start the scheduler."""
        logger.info("Starting Job Radar scheduler...")
        
        # Run initial poll
        logger.info("Running initial poll...")
        poll_job()
        
        # Start scheduler
        try:
            self.scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("Scheduler stopped")
    
    def list_jobs(self) -> None:
        """Print scheduled jobs."""
        print("\nScheduled Jobs:")
        print("-" * 60)
        for job in self.scheduler.get_jobs():
            next_run = job.next_run_time
            print(f"  {job.name}: next run at {next_run}")
        print()


def run_scheduler() -> None:
    """Entry point for running the scheduler."""
    setup_logging()
    scheduler = Scheduler()
    scheduler.start()
