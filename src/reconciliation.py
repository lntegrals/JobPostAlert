"""
Daily reconciliation for Job Radar.

Re-fetches all jobs and identifies any that were missed.
"""

import logging
from datetime import datetime, timedelta
from typing import List, Tuple, Dict, Any

from .orchestrator import get_orchestrator
from .storage import get_storage
from .mailer import get_mailer
from .dedup import Deduplicator, compute_fingerprint

logger = logging.getLogger(__name__)


def run_reconciliation() -> Dict[str, Any]:
    """
    Run daily reconciliation to catch any missed jobs.
    
    Re-fetches all jobs from sources and compares against database.
    Sends summary email if discrepancies found.
    """
    orchestrator = get_orchestrator()
    storage = get_storage()
    
    start = datetime.utcnow()
    
    # Get all adapters
    adapters = orchestrator.get_adapters()
    
    # Load existing jobs
    existing_jobs = storage.get_all_jobs(max_age_days=7)  # Check last 7 days
    existing_fingerprints = {compute_fingerprint(job) for job in existing_jobs}
    existing_source_keys = {(job.source, job.source_job_id) for job in existing_jobs}
    
    # Fetch current jobs from all sources
    late_caught = []
    source_stats = []
    
    for adapter in adapters:
        try:
            jobs, error = adapter.fetch_jobs()
            
            if error:
                source_stats.append({
                    "source": adapter.source_name,
                    "success": False,
                    "error": error,
                    "current_count": 0,
                    "missing": 0,
                })
                continue
            
            missing = 0
            for job in jobs:
                source_key = (job.source, job.source_job_id)
                fingerprint = compute_fingerprint(job)
                
                # Check if this job exists in our database
                if source_key not in existing_source_keys and fingerprint not in existing_fingerprints:
                    # This job exists in the source but not in our database
                    late_caught.append({
                        "source": adapter.source_name,
                        "title": job.title,
                        "company": job.company,
                        "url": job.url,
                    })
                    missing += 1
                    
                    # Add to database now
                    storage.insert_job(job)
            
            source_stats.append({
                "source": adapter.source_name,
                "success": True,
                "current_count": len(jobs),
                "missing": missing,
            })
            
        except Exception as e:
            logger.exception(f"Reconciliation error for {adapter.source_name}")
            source_stats.append({
                "source": adapter.source_name,
                "success": False,
                "error": str(e),
                "current_count": 0,
                "missing": 0,
            })
    
    duration = (datetime.utcnow() - start).total_seconds()
    
    result = {
        "timestamp": start.isoformat(),
        "duration_seconds": duration,
        "sources_checked": len(source_stats),
        "late_caught_count": len(late_caught),
        "late_caught": late_caught,
        "source_stats": source_stats,
    }
    
    # Send summary email if discrepancies found
    if late_caught:
        _send_reconciliation_email(result)
    
    logger.info(f"Reconciliation complete: {len(late_caught)} late-caught jobs, {duration:.1f}s elapsed")
    
    return result


def _send_reconciliation_email(result: Dict[str, Any]) -> None:
    """Send reconciliation summary email."""
    mailer = get_mailer()
    
    late_caught = result["late_caught"]
    
    subject = f"Job Radar Reconciliation: {len(late_caught)} late-caught jobs"
    
    # Build job list
    job_list_text = "\n".join(
        f"  - {j['title']} @ {j['company']} ({j['source']})\n    {j['url']}"
        for j in late_caught
    )
    
    job_list_html = "".join(
        f'<li><strong>{j["title"]}</strong> @ {j["company"]} ({j["source"]})<br>'
        f'<a href="{j["url"]}">Apply</a></li>'
        for j in late_caught
    )
    
    text_body = f"""
Job Radar Daily Reconciliation

Found {len(late_caught)} jobs that were missed during regular polling:

{job_list_text}

These jobs have now been added to the database and will appear in the next digest.

Reconciliation ran at {result['timestamp']} in {result['duration_seconds']:.1f} seconds.
""".strip()
    
    html_body = f"""
<!DOCTYPE html>
<html>
<head><style>
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
.warning {{ background: #fef3c7; border: 1px solid #f59e0b; padding: 15px; border-radius: 4px; }}
ul {{ line-height: 1.8; }}
</style></head>
<body>
<h2>Job Radar Daily Reconciliation</h2>
<div class="warning">
<p>Found <strong>{len(late_caught)}</strong> jobs that were missed during regular polling:</p>
<ul>
{job_list_html}
</ul>
</div>
<p>These jobs have now been added to the database and will appear in the next digest.</p>
<p style="color: #6b7280; font-size: 0.9em;">
Reconciliation ran at {result['timestamp']} in {result['duration_seconds']:.1f} seconds.
</p>
</body>
</html>
""".strip()
    
    success, error = mailer.send_email(subject, html_body, text_body)
    
    if success:
        logger.info("Sent reconciliation email")
    else:
        logger.error(f"Failed to send reconciliation email: {error}")
