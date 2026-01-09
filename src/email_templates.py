"""
Email templates for Job Radar.

Generates HTML and plaintext email content for digests and alerts.
"""

from datetime import datetime
from typing import List, Optional, Tuple
import html

from .models import JobRecord
from .config import get_config


def generate_action_advice(job: JobRecord) -> str:
    """Generate a 1-line action advice for a job."""
    advice_parts = []
    
    # Base action
    advice_parts.append("Apply now")
    
    # Check for keywords to highlight
    keywords_to_mention = []
    for tag in job.tags:
        if tag.startswith("role:"):
            keywords_to_mention.append(tag.split(":")[1])
        elif tag.startswith("seniority:") and "intern" in tag:
            keywords_to_mention.append("internship")
    
    if keywords_to_mention:
        advice_parts.append(f"highlight {', '.join(keywords_to_mention[:2])} experience")
    
    if "watchlist" in job.tags:
        advice_parts.append("mention specific interest in company")
    
    return "; ".join(advice_parts) + "."


def format_time_ago(dt: Optional[datetime]) -> str:
    """Format a datetime as 'X ago' string."""
    if not dt:
        return "Unknown"
    
    now = datetime.utcnow()
    delta = now - dt
    
    seconds = delta.total_seconds()
    if seconds < 60:
        return "Just now"
    elif seconds < 3600:
        minutes = int(seconds / 60)
        return f"{minutes}m ago"
    elif seconds < 86400:
        hours = int(seconds / 3600)
        return f"{hours}h ago"
    else:
        days = int(seconds / 86400)
        return f"{days}d ago"


def generate_digest_html(
    jobs: List[JobRecord],
    digest_name: str,
    top_n: int = 5,
    next_n: int = 20,
    include_next: bool = True,
    new_jobs_count: int = 0,
    failures: Optional[List[Tuple[str, str]]] = None,
) -> str:
    """Generate HTML content for digest email."""
    
    top_jobs = jobs[:top_n]
    next_jobs = jobs[top_n:top_n + next_n] if include_next else []
    
    date_str = datetime.now().strftime("%B %d, %Y")
    time_str = datetime.now().strftime("%I:%M %p")
    
    html_parts = [f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
    line-height: 1.5;
    color: #333;
    max-width: 800px;
    margin: 0 auto;
    padding: 20px;
    background: #f5f5f5;
}}
.container {{ background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
h1 {{ color: #2563eb; margin-top: 0; }}
h2 {{ color: #1e40af; border-bottom: 2px solid #3b82f6; padding-bottom: 8px; margin-top: 30px; }}
.job-card {{
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 16px;
    margin: 12px 0;
    background: #fafafa;
}}
.job-card.top {{ border-left: 4px solid #2563eb; }}
.job-title {{ font-size: 1.1em; font-weight: bold; color: #1f2937; margin: 0; }}
.job-company {{ color: #4b5563; }}
.job-location {{ color: #6b7280; font-size: 0.9em; }}
.job-score {{ 
    display: inline-block;
    background: #dbeafe;
    color: #1e40af;
    padding: 4px 8px;
    border-radius: 4px;
    font-weight: bold;
    font-size: 0.9em;
    margin: 8px 0;
}}
.job-score.high {{ background: #dcfce7; color: #166534; }}
.job-breakdown {{ font-family: monospace; font-size: 0.85em; color: #475569; }}
.job-action {{ 
    background: #f0fdf4;
    border-left: 3px solid #22c55e;
    padding: 8px 12px;
    margin-top: 8px;
    font-size: 0.9em;
}}
.job-meta {{ color: #9ca3af; font-size: 0.85em; margin-top: 8px; }}
.apply-btn {{
    display: inline-block;
    background: #2563eb;
    color: white !important;
    padding: 8px 16px;
    border-radius: 4px;
    text-decoration: none;
    font-weight: bold;
    margin-top: 8px;
}}
.apply-btn:hover {{ background: #1d4ed8; }}
.next-table {{ width: 100%; border-collapse: collapse; font-size: 0.9em; }}
.next-table th {{ background: #f3f4f6; padding: 8px; text-align: left; border-bottom: 2px solid #e5e7eb; }}
.next-table td {{ padding: 8px; border-bottom: 1px solid #e5e7eb; }}
.health-section {{ background: #f0fdf4; border: 1px solid #bbf7d0; padding: 15px; border-radius: 4px; margin-top: 20px; }}
.health-section.warning {{ background: #fef3c7; border-color: #fcd34d; }}
.health-stat {{ display: inline-block; margin-right: 20px; }}
.footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e5e7eb; color: #9ca3af; font-size: 0.85em; }}
</style>
</head>
<body>
<div class="container">
<h1>🎯 Job Radar — {digest_name.title()} Digest</h1>
<p style="color: #6b7280;">{date_str} at {time_str}</p>
"""]
    
    # Section A: Top 5 Action Queue
    html_parts.append(f"<h2>🔥 Top {len(top_jobs)} Action Queue</h2>")
    
    for i, job in enumerate(top_jobs, 1):
        score_class = "high" if job.score >= 85 else ""
        watchlist_badge = " ⭐" if "watchlist" in job.tags else ""
        remote_badge = " 🌐" if job.remote_flag else ""
        
        html_parts.append(f"""
<div class="job-card top">
    <p class="job-title">{i}. {html.escape(job.title)}{watchlist_badge}{remote_badge}</p>
    <p class="job-company">{html.escape(job.company)} — <span class="job-location">{html.escape(job.location_raw or 'Location not specified')}</span></p>
    <span class="job-score {score_class}">{job.score}/100</span>
    <p class="job-breakdown">{html.escape(job.score_breakdown)}</p>
    <p class="job-meta">First seen: {format_time_ago(job.first_seen_at)}</p>
    <div class="job-action">→ {html.escape(generate_action_advice(job))}</div>
    <a href="{html.escape(job.url)}" class="apply-btn">Apply Now →</a>
</div>
""")
    
    # Section B: Next 20
    if next_jobs:
        html_parts.append(f"<h2>📋 Next {len(next_jobs)} Opportunities</h2>")
        html_parts.append("""
<table class="next-table">
<thead>
<tr><th>Title</th><th>Company</th><th>Location</th><th>Score</th><th>Link</th></tr>
</thead>
<tbody>
""")
        for job in next_jobs:
            html_parts.append(f"""
<tr>
    <td>{html.escape(job.title[:50])}</td>
    <td>{html.escape(job.company)}</td>
    <td>{html.escape(job.location_raw[:30] if job.location_raw else 'N/A')}</td>
    <td>{job.score:.0f}</td>
    <td><a href="{html.escape(job.url)}">Apply</a></td>
</tr>
""")
        html_parts.append("</tbody></table>")
    
    # Section C: Full list info
    html_parts.append("""
<h2>📎 Full List</h2>
<p>Complete job listings attached as CSV and HTML files. Also saved to <code>reports/latest/</code>.</p>
""")
    
    # Section D: System Health
    has_failures = failures and any(f[1] for f in failures)
    health_class = "warning" if has_failures else ""
    
    html_parts.append(f"""
<div class="health-section {health_class}">
<h3 style="margin-top: 0;">📊 System Health</h3>
<div class="health-stat"><strong>New jobs since last digest:</strong> {new_jobs_count}</div>
<div class="health-stat"><strong>Total in digest:</strong> {len(jobs)}</div>
""")
    
    if has_failures:
        html_parts.append("<p><strong>⚠️ Source Failures:</strong></p><ul>")
        for source, error in failures:
            if error:
                html_parts.append(f"<li>{html.escape(source)}: {html.escape(error)}</li>")
        html_parts.append("</ul>")
    else:
        html_parts.append("<p>✅ All sources healthy</p>")
    
    html_parts.append("</div>")
    
    # Footer
    html_parts.append(f"""
<div class="footer">
<p>Job Radar — Automated job discovery and ranking</p>
<p>Generated at {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>
</div>
</div>
</body>
</html>
""")
    
    return "".join(html_parts)


def generate_digest_text(
    jobs: List[JobRecord],
    digest_name: str,
    top_n: int = 5,
    next_n: int = 20,
    include_next: bool = True,
    new_jobs_count: int = 0,
    failures: Optional[List[Tuple[str, str]]] = None,
) -> str:
    """Generate plaintext content for digest email."""
    
    top_jobs = jobs[:top_n]
    next_jobs = jobs[top_n:top_n + next_n] if include_next else []
    
    lines = []
    lines.append(f"JOB RADAR — {digest_name.upper()} DIGEST")
    lines.append(f"{datetime.now().strftime('%B %d, %Y at %I:%M %p')}")
    lines.append("=" * 60)
    lines.append("")
    
    # Top jobs
    lines.append(f"TOP {len(top_jobs)} ACTION QUEUE")
    lines.append("-" * 40)
    
    for i, job in enumerate(top_jobs, 1):
        watchlist = " [WATCHLIST]" if "watchlist" in job.tags else ""
        remote = " [REMOTE]" if job.remote_flag else ""
        
        lines.append(f"\n{i}. {job.title}{watchlist}{remote}")
        lines.append(f"   {job.company} — {job.location_raw or 'Location not specified'}")
        lines.append(f"   {job.score_breakdown}")
        lines.append(f"   First seen: {format_time_ago(job.first_seen_at)}")
        lines.append(f"   → {generate_action_advice(job)}")
        lines.append(f"   Apply: {job.url}")
    
    # Next jobs
    if next_jobs:
        lines.append("")
        lines.append(f"NEXT {len(next_jobs)} OPPORTUNITIES")
        lines.append("-" * 40)
        
        for job in next_jobs:
            lines.append(f"• {job.title} @ {job.company} — Score: {job.score:.0f}")
            lines.append(f"  {job.url}")
    
    # Health
    lines.append("")
    lines.append("SYSTEM HEALTH")
    lines.append("-" * 40)
    lines.append(f"New jobs since last digest: {new_jobs_count}")
    lines.append(f"Total in digest: {len(jobs)}")
    
    if failures and any(f[1] for f in failures):
        lines.append("\nSource Failures:")
        for source, error in failures:
            if error:
                lines.append(f"  - {source}: {error}")
    else:
        lines.append("All sources healthy ✓")
    
    lines.append("")
    lines.append("=" * 60)
    lines.append(f"Generated at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    return "\n".join(lines)


def generate_alert_html(job: JobRecord) -> str:
    """Generate HTML content for immediate alert email."""
    
    watchlist_badge = " ⭐ Watchlist" if "watchlist" in job.tags else ""
    remote_badge = " 🌐 Remote" if job.remote_flag else ""
    
    return f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    max-width: 600px;
    margin: 0 auto;
    padding: 20px;
    background: #f5f5f5;
}}
.container {{ background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
.alert-header {{ background: #2563eb; color: white; padding: 15px; margin: -30px -30px 20px -30px; border-radius: 8px 8px 0 0; }}
.score {{ font-size: 2em; font-weight: bold; }}
.breakdown {{ font-family: monospace; font-size: 0.9em; background: #f3f4f6; padding: 10px; border-radius: 4px; }}
.apply-btn {{
    display: inline-block;
    background: #22c55e;
    color: white !important;
    padding: 12px 24px;
    border-radius: 4px;
    text-decoration: none;
    font-weight: bold;
    font-size: 1.1em;
    margin-top: 20px;
}}
</style>
</head>
<body>
<div class="container">
<div class="alert-header">
    <span class="score">{job.score:.0f}/100</span>
    <span style="float: right; font-size: 0.9em;">{watchlist_badge}{remote_badge}</span>
</div>
<h2 style="margin-top: 0;">{html.escape(job.title)}</h2>
<p style="font-size: 1.1em; color: #4b5563;">{html.escape(job.company)}</p>
<p><strong>Location:</strong> {html.escape(job.location_raw or 'Not specified')}</p>
<div class="breakdown">{html.escape(job.score_breakdown)}</div>
<p><strong>First seen:</strong> {format_time_ago(job.first_seen_at)}</p>
<p><strong>Action:</strong> {html.escape(generate_action_advice(job))}</p>
<a href="{html.escape(job.url)}" class="apply-btn">Apply Now →</a>
</div>
</body>
</html>
"""


def generate_alert_text(job: JobRecord) -> str:
    """Generate plaintext content for immediate alert email."""
    
    watchlist = " [WATCHLIST]" if "watchlist" in job.tags else ""
    remote = " [REMOTE]" if job.remote_flag else ""
    
    return f"""
NEW JOB ALERT — Score: {job.score:.0f}/100{watchlist}{remote}

Title: {job.title}
Company: {job.company}
Location: {job.location_raw or 'Not specified'}

{job.score_breakdown}

First seen: {format_time_ago(job.first_seen_at)}
Action: {generate_action_advice(job)}

Apply: {job.url}
""".strip()
