"""
Email system for Job Radar.

Provides SMTP-based email sending with Gmail App Password support.
"""

import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from typing import List, Optional, Tuple

from .config import get_config, AppConfig

logger = logging.getLogger(__name__)


class Mailer:
    """SMTP-based email sender with attachment support."""
    
    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or get_config()
        self.smtp_config = self.config.email.smtp
    
    def send_email(
        self,
        subject: str,
        html_body: str,
        text_body: str,
        to_emails: Optional[List[str]] = None,
        attachments: Optional[List[Tuple[str, bytes]]] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Send an email with HTML and plaintext content.
        
        Args:
            subject: Email subject line
            html_body: HTML content
            text_body: Plaintext content
            to_emails: Override recipient list (defaults to config)
            attachments: List of (filename, content_bytes) tuples
        
        Returns:
            (success, error_message)
        """
        recipients = to_emails or self.smtp_config.to_emails
        if not recipients:
            return False, "No recipients configured"
        
        if not self.smtp_config.username or not self.smtp_config.password:
            return False, "SMTP credentials not configured. Check environment variables."
        
        try:
            # Create message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.smtp_config.from_name} <{self.smtp_config.from_email or self.smtp_config.username}>"
            msg["To"] = ", ".join(recipients)
            
            # Add text and HTML parts
            part1 = MIMEText(text_body, "plain", "utf-8")
            part2 = MIMEText(html_body, "html", "utf-8")
            msg.attach(part1)
            msg.attach(part2)
            
            # Add attachments
            if attachments:
                for filename, content in attachments:
                    part = MIMEBase("application", "octet-stream")
                    part.set_payload(content)
                    encoders.encode_base64(part)
                    part.add_header(
                        "Content-Disposition",
                        f"attachment; filename={filename}"
                    )
                    msg.attach(part)
            
            # Connect and send
            with smtplib.SMTP(self.smtp_config.host, self.smtp_config.port) as server:
                if self.smtp_config.starttls:
                    server.starttls()
                server.login(self.smtp_config.username, self.smtp_config.password)
                server.sendmail(
                    self.smtp_config.username,
                    recipients,
                    msg.as_string()
                )
            
            logger.info(f"Email sent to {recipients}: {subject}")
            return True, None
            
        except smtplib.SMTPAuthenticationError as e:
            error = f"SMTP authentication failed: {e}"
            logger.error(error)
            return False, error
        except smtplib.SMTPException as e:
            error = f"SMTP error: {e}"
            logger.error(error)
            return False, error
        except Exception as e:
            error = f"Email error: {e}"
            logger.exception(error)
            return False, error
    
    def send_digest(
        self,
        digest_name: str,
        html_body: str,
        text_body: str,
        top_n: int,
        attachments: Optional[List[Tuple[str, bytes]]] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Send a digest email."""
        from datetime import datetime
        
        date_str = datetime.now().strftime("%Y-%m-%d")
        subject = self.config.email.digest_subject_template.format(
            digest_name=digest_name,
            date=date_str,
            top_n=top_n,
        )
        
        return self.send_email(subject, html_body, text_body, attachments=attachments)
    
    def send_alert(
        self,
        title: str,
        company: str,
        score: float,
        html_body: str,
        text_body: str,
    ) -> Tuple[bool, Optional[str]]:
        """Send an immediate job alert email."""
        subject = self.config.email.alert_subject_template.format(
            title=title,
            company=company,
            score=int(score),
        )
        
        return self.send_email(subject, html_body, text_body)
    
    def send_health_warning(
        self,
        source_name: str,
        error_message: str,
        consecutive_failures: int,
    ) -> Tuple[bool, Optional[str]]:
        """Send a health warning email."""
        subject = f"⚠️ Job Radar: {source_name} - {consecutive_failures} consecutive failures"
        
        text_body = f"""
Job Radar Health Warning

Source: {source_name}
Consecutive Failures: {consecutive_failures}
Last Error: {error_message}

Please check the source configuration and connectivity.
        """.strip()
        
        html_body = f"""
<!DOCTYPE html>
<html>
<head><style>
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; }}
.warning {{ background: #fff3cd; border: 1px solid #ffc107; padding: 15px; border-radius: 4px; }}
</style></head>
<body>
<h2>⚠️ Job Radar Health Warning</h2>
<div class="warning">
<p><strong>Source:</strong> {source_name}</p>
<p><strong>Consecutive Failures:</strong> {consecutive_failures}</p>
<p><strong>Last Error:</strong> {error_message}</p>
</div>
<p>Please check the source configuration and connectivity.</p>
</body>
</html>
        """.strip()
        
        return self.send_email(subject, html_body, text_body)


# Global instance
_mailer: Optional[Mailer] = None


def get_mailer() -> Mailer:
    """Get the global mailer instance."""
    global _mailer
    if _mailer is None:
        _mailer = Mailer()
    return _mailer
