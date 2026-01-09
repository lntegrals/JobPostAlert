"""
Poll orchestrator for Job Radar.

Coordinates job fetching, deduplication, scoring, and alerting.
"""

import logging
from datetime import datetime
from typing import List, Tuple, Optional, Dict, Any

from .models import JobRecord, PollResult
from .config import get_config, SourceConfig
from .storage import get_storage
from .scoring import get_scoring_engine
from .dedup import Deduplicator
from .health import get_health_monitor
from .mailer import get_mailer
from .email_templates import generate_alert_html, generate_alert_text, generate_digest_html, generate_digest_text
from .reports import save_reports, get_report_attachments
from .adapters.greenhouse import GreenhouseAdapter
from .adapters.lever import LeverAdapter
from .adapters.smartrecruiters import SmartRecruitersAdapter
from .adapters.company_page import CompanyPageAdapter

logger = logging.getLogger(__name__)


class Orchestrator:
    """Coordinates polling, processing, and alerting."""
    
    def __init__(self):
        self.config = get_config()
        self.storage = get_storage()
        self.scoring = get_scoring_engine()
        self.health = get_health_monitor()
        self.mailer = get_mailer()
    
    def get_adapters(self) -> List[Any]:
        """Create adapter instances from config."""
        adapters = []
        
        for source in self.config.sources:
            if not source.enabled:
                continue
            
            if source.type == "greenhouse":
                for board in source.config.get("boards", []):
                    adapters.append(GreenhouseAdapter(board))
            
            elif source.type == "lever":
                for company in source.config.get("companies", []):
                    adapters.append(LeverAdapter(company))
            
            elif source.type == "smartrecruiters":
                for company in source.config.get("companies", []):
                    adapters.append(SmartRecruitersAdapter(company))
            
            elif source.type == "company_page":
                for page in source.config.get("pages", []):
                    adapters.append(CompanyPageAdapter(page))
        
        return adapters
    
    def poll_all_sources(self) -> Tuple[List[JobRecord], List[PollResult]]:
        """
        Poll all enabled sources and return new jobs.
        
        Returns:
            (new_jobs, poll_results)
        """
        adapters = self.get_adapters()
        
        if not adapters:
            logger.warning("No adapters configured. Check sources in config.yaml")
            return [], []
        
        # Load existing jobs for deduplication
        existing_jobs = self.storage.get_all_jobs(
            max_age_days=self.config.reliability.retention_keep_jobs_days
        )
        dedup = Deduplicator()
        dedup.load_existing(existing_jobs)
        
        all_new_jobs = []
        all_results = []
        
        for adapter in adapters:
            logger.info(f"Polling {adapter.source_name}...")
            
            try:
                jobs, error = adapter.fetch_jobs()
                
                if error:
                    result = PollResult(
                        source_name=adapter.source_name,
                        source_type=adapter.source_type,
                        success=False,
                        jobs_found=0,
                        new_jobs=0,
                        error_message=error,
                    )
                else:
                    # Check for new jobs
                    new_count = 0
                    for job in jobs:
                        is_new, existing = dedup.check_and_add(job)
                        if is_new:
                            # Score the job
                            score, breakdown, tags = self.scoring.score_job(job)
                            job.score = score
                            job.score_breakdown = breakdown
                            job.tags = tags
                            
                            # Save to database
                            self.storage.insert_job(job)
                            all_new_jobs.append(job)
                            new_count += 1
                    
                    result = PollResult(
                        source_name=adapter.source_name,
                        source_type=adapter.source_type,
                        success=True,
                        jobs_found=len(jobs),
                        new_jobs=new_count,
                    )
                    
                    logger.info(f"{adapter.source_name}: {len(jobs)} jobs, {new_count} new")
                
            except Exception as e:
                logger.exception(f"Error polling {adapter.source_name}")
                result = PollResult(
                    source_name=adapter.source_name,
                    source_type=adapter.source_type,
                    success=False,
                    jobs_found=0,
                    new_jobs=0,
                    error_message=str(e),
                )
            
            # Record health
            self.health.record_result(result)
            all_results.append(result)
        
        return all_new_jobs, all_results
    
    def send_immediate_alerts(self, jobs: List[JobRecord]) -> int:
        """Send immediate alert emails for qualifying jobs."""
        alerts_sent = 0
        
        for job in jobs:
            if job.alert_sent:
                continue
            
            if self.scoring.should_send_immediate_alert(job):
                html_body = generate_alert_html(job)
                text_body = generate_alert_text(job)
                
                success, error = self.mailer.send_alert(
                    title=job.title,
                    company=job.company,
                    score=job.score,
                    html_body=html_body,
                    text_body=text_body,
                )
                
                if success:
                    self.storage.mark_alert_sent(job.canonical_id, "immediate")
                    job.alert_sent = True
                    alerts_sent += 1
                    logger.info(f"Sent immediate alert for: {job.title} @ {job.company}")
                else:
                    logger.error(f"Failed to send alert for {job.title}: {error}")
        
        return alerts_sent
    
    def send_digest(self, digest_name: str = "digest") -> Tuple[bool, Optional[str]]:
        """Generate and send digest email."""
        # Get jobs for digest
        jobs = self.storage.get_jobs_for_digest(
            max_age_days=self.config.ranking.recency_max_age_days
        )
        
        if not jobs:
            logger.info("No jobs for digest")
            return True, "No jobs for digest"
        
        # Re-score all jobs (scores may have changed due to recency)
        jobs = self.scoring.rank_jobs(jobs)
        
        # Update scores in database
        for job in jobs:
            self.storage.update_job_score(job.canonical_id, job.score, job.score_breakdown)
        
        # Get new jobs count
        new_jobs = self.storage.get_new_jobs()
        new_count = len(new_jobs)
        
        # Get failures
        failures = self.health.get_failure_summary()
        
        # Generate email content
        top_n = self.config.output.top_n
        next_n = self.config.output.next_n
        
        html_body = generate_digest_html(
            jobs=jobs,
            digest_name=digest_name,
            top_n=top_n,
            next_n=next_n,
            include_next=self.config.output.include_next_section,
            new_jobs_count=new_count,
            failures=failures,
        )
        
        text_body = generate_digest_text(
            jobs=jobs,
            digest_name=digest_name,
            top_n=top_n,
            next_n=next_n,
            include_next=self.config.output.include_next_section,
            new_jobs_count=new_count,
            failures=failures,
        )
        
        # Generate attachments
        attachments = get_report_attachments(jobs)
        
        # Save reports to disk
        if self.config.output.save_reports:
            save_reports(jobs, make_latest=self.config.output.make_latest_copy)
        
        # Send email
        success, error = self.mailer.send_digest(
            digest_name=digest_name,
            html_body=html_body,
            text_body=text_body,
            top_n=top_n,
            attachments=attachments,
        )
        
        if success:
            # Mark jobs as no longer new
            job_ids = [j.canonical_id for j in new_jobs]
            if job_ids:
                self.storage.mark_jobs_digested(job_ids)
            
            # Log digest
            top_ids = [j.canonical_id for j in jobs[:top_n]]
            self.storage.log_digest(digest_name, len(jobs), top_ids)
            
            logger.info(f"Sent {digest_name} digest with {len(jobs)} jobs")
        else:
            logger.error(f"Failed to send digest: {error}")
        
        return success, error
    
    def run_poll_cycle(self) -> Dict[str, Any]:
        """Run a complete poll cycle: fetch, dedupe, score, alert."""
        start = datetime.utcnow()
        
        # Poll all sources
        new_jobs, results = self.poll_all_sources()
        
        # Send immediate alerts for qualifying jobs
        alerts_sent = self.send_immediate_alerts(new_jobs)
        
        duration = (datetime.utcnow() - start).total_seconds()
        
        summary = {
            "timestamp": start.isoformat(),
            "duration_seconds": duration,
            "sources_polled": len(results),
            "sources_succeeded": sum(1 for r in results if r.success),
            "total_jobs_found": sum(r.jobs_found for r in results),
            "new_jobs": len(new_jobs),
            "alerts_sent": alerts_sent,
            "errors": [
                {"source": r.source_name, "error": r.error_message}
                for r in results if not r.success
            ]
        }
        
        logger.info(
            f"Poll cycle complete: {len(new_jobs)} new jobs, {alerts_sent} alerts sent, "
            f"{duration:.1f}s elapsed"
        )
        
        return summary


# Global instance
_orchestrator: Optional[Orchestrator] = None


def get_orchestrator() -> Orchestrator:
    """Get the global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
