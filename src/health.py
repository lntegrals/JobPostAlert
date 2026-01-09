"""
Health monitoring for Job Radar.

Tracks source health, consecutive failures, and sends warning emails.
"""

import logging
from datetime import datetime
from typing import Optional, List, Tuple

from .models import PollResult, HealthStatus
from .storage import get_storage
from .mailer import get_mailer
from .config import get_config

logger = logging.getLogger(__name__)


class HealthMonitor:
    """Monitors source health and sends alerts on failures."""
    
    def __init__(self):
        self.config = get_config()
        self.reliability = self.config.reliability
    
    def record_result(self, result: PollResult) -> Optional[str]:
        """
        Record a poll result and check for health issues.
        
        Returns warning message if health alert was triggered.
        """
        storage = get_storage()
        
        # Log the run
        storage.log_run(result)
        
        # Get current health status
        status = storage.get_health_status(result.source_name)
        
        if result.success:
            # Reset failure counter
            status.consecutive_failures = 0
            status.last_success = result.timestamp
            status.last_job_count = result.jobs_found
            status.is_healthy = True
            status.warning_sent = False
            status.alert_sent = False
            
            # Check for suspicious zero results
            if (result.jobs_found == 0 and 
                self.reliability.zero_results_is_suspicious and
                status.last_job_count > 0):
                logger.warning(f"Suspicious: {result.source_name} returned 0 jobs (previously had {status.last_job_count})")
                # Don't increment failures but log it
            
            storage.update_health_status(status)
            return None
        
        else:
            # Increment failure counter
            status.consecutive_failures += 1
            status.last_failure = result.timestamp
            status.last_error = result.error_message
            
            logger.warning(
                f"{result.source_name}: failure #{status.consecutive_failures} - {result.error_message}"
            )
            
            warning_message = None
            
            # Check if we should send warning
            if (status.consecutive_failures >= self.reliability.warn_after_consecutive_failures and
                not status.warning_sent):
                warning_message = self._send_warning(status)
                status.warning_sent = True
                status.is_healthy = False
            
            # Check if we should send alert (escalation)
            elif (status.consecutive_failures >= self.reliability.alert_after_consecutive_failures and
                  not status.alert_sent):
                warning_message = self._send_alert(status)
                status.alert_sent = True
            
            storage.update_health_status(status)
            return warning_message
    
    def _send_warning(self, status: HealthStatus) -> str:
        """Send a health warning email."""
        if not self.reliability.health_alerts_enabled:
            return f"Warning (not sent): {status.source_name}"
        
        mailer = get_mailer()
        success, error = mailer.send_health_warning(
            source_name=status.source_name,
            error_message=status.last_error or "Unknown error",
            consecutive_failures=status.consecutive_failures,
        )
        
        if success:
            logger.info(f"Sent health warning for {status.source_name}")
            return f"Warning sent for {status.source_name}"
        else:
            logger.error(f"Failed to send health warning: {error}")
            return f"Warning (failed to send): {status.source_name}"
    
    def _send_alert(self, status: HealthStatus) -> str:
        """Send an escalated health alert email."""
        if not self.reliability.health_alerts_enabled:
            return f"Alert (not sent): {status.source_name}"
        
        mailer = get_mailer()
        
        subject = f"🚨 Job Radar ALERT: {status.source_name} - {status.consecutive_failures} consecutive failures"
        
        text_body = f"""
CRITICAL: Job Radar Source Alert

Source: {status.source_name}
Consecutive Failures: {status.consecutive_failures}
Last Error: {status.last_error}
Last Success: {status.last_success.isoformat() if status.last_success else 'Never'}

Immediate action required!
        """.strip()
        
        html_body = f"""
<!DOCTYPE html>
<html>
<head><style>
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
.alert {{ background: #fecaca; border: 2px solid #dc2626; padding: 15px; border-radius: 4px; }}
</style></head>
<body>
<h2>🚨 Job Radar Source Alert</h2>
<div class="alert">
<p><strong>Source:</strong> {status.source_name}</p>
<p><strong>Consecutive Failures:</strong> {status.consecutive_failures}</p>
<p><strong>Last Error:</strong> {status.last_error}</p>
<p><strong>Last Success:</strong> {status.last_success.isoformat() if status.last_success else 'Never'}</p>
</div>
<p><strong>Immediate action required!</strong></p>
</body>
</html>
        """.strip()
        
        success, error = mailer.send_email(subject, html_body, text_body)
        
        if success:
            logger.info(f"Sent health alert for {status.source_name}")
            return f"Alert sent for {status.source_name}"
        else:
            logger.error(f"Failed to send health alert: {error}")
            return f"Alert (failed to send): {status.source_name}"
    
    def get_all_health_statuses(self) -> List[HealthStatus]:
        """Get health status for all known sources."""
        storage = get_storage()
        config = get_config()
        
        statuses = []
        for source in config.sources:
            if source.enabled:
                # Get source names from config
                if source.type == "greenhouse":
                    for board in source.config.get("boards", []):
                        status = storage.get_health_status(board.get("name", "Unknown"))
                        statuses.append(status)
                elif source.type == "lever":
                    for company in source.config.get("companies", []):
                        status = storage.get_health_status(company.get("name", "Unknown"))
                        statuses.append(status)
                elif source.type == "smartrecruiters":
                    for company in source.config.get("companies", []):
                        status = storage.get_health_status(company.get("name", "Unknown"))
                        statuses.append(status)
                elif source.type == "company_page":
                    for page in source.config.get("pages", []):
                        status = storage.get_health_status(page.get("company", "Unknown"))
                        statuses.append(status)
        
        return statuses
    
    def get_failure_summary(self) -> List[Tuple[str, str]]:
        """Get summary of current failures for digest email."""
        statuses = self.get_all_health_statuses()
        failures = []
        
        for status in statuses:
            if status.consecutive_failures > 0:
                failures.append((status.source_name, status.last_error or "Unknown error"))
        
        return failures


# Global instance
_monitor: Optional[HealthMonitor] = None


def get_health_monitor() -> HealthMonitor:
    """Get the global health monitor instance."""
    global _monitor
    if _monitor is None:
        _monitor = HealthMonitor()
    return _monitor
