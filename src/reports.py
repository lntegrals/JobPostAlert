"""
Report generation for Job Radar.

Generates CSV and HTML reports, saves to disk with dated directories.
"""

import csv
import io
import shutil
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Optional

from .models import JobRecord
from .config import get_config

logger = logging.getLogger(__name__)


def generate_csv(jobs: List[JobRecord]) -> str:
    """Generate CSV content from job list."""
    output = io.StringIO()
    
    fieldnames = [
        "score", "title", "company", "location", "remote", "type",
        "posted_at", "first_seen", "url", "tags", "score_breakdown"
    ]
    
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    
    for job in jobs:
        writer.writerow({
            "score": f"{job.score:.1f}",
            "title": job.title,
            "company": job.company,
            "location": job.location_raw,
            "remote": "Yes" if job.remote_flag else "No",
            "type": job.employment_type,
            "posted_at": job.posted_at.isoformat() if job.posted_at else "",
            "first_seen": job.first_seen_at.isoformat() if job.first_seen_at else "",
            "url": job.url,
            "tags": ", ".join(job.tags),
            "score_breakdown": job.score_breakdown,
        })
    
    return output.getvalue()


def generate_html_table(jobs: List[JobRecord]) -> str:
    """Generate a sortable HTML table of jobs."""
    import html
    
    rows = []
    for job in jobs:
        remote_badge = "🌐" if job.remote_flag else ""
        watchlist_badge = "⭐" if "watchlist" in job.tags else ""
        
        rows.append(f"""
<tr>
    <td>{job.score:.0f}</td>
    <td><a href="{html.escape(job.url)}" target="_blank">{html.escape(job.title)}</a> {watchlist_badge}</td>
    <td>{html.escape(job.company)}</td>
    <td>{html.escape(job.location_raw or '')} {remote_badge}</td>
    <td>{job.employment_type}</td>
    <td>{job.first_seen_at.strftime('%Y-%m-%d %H:%M') if job.first_seen_at else ''}</td>
    <td style="font-size: 0.8em;">{html.escape(job.score_breakdown)}</td>
</tr>
""")
    
    return f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Job Radar — Full List</title>
<style>
body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    margin: 20px;
    background: #f5f5f5;
}}
.container {{
    background: white;
    padding: 20px;
    border-radius: 8px;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    overflow-x: auto;
}}
h1 {{ color: #2563eb; }}
table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9em;
}}
th {{
    background: #2563eb;
    color: white;
    padding: 12px 8px;
    text-align: left;
    cursor: pointer;
    position: sticky;
    top: 0;
}}
th:hover {{ background: #1d4ed8; }}
td {{
    padding: 10px 8px;
    border-bottom: 1px solid #e5e7eb;
}}
tr:hover {{ background: #f8fafc; }}
a {{ color: #2563eb; text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
.filters {{
    margin-bottom: 15px;
}}
.filters input {{
    padding: 8px 12px;
    border: 1px solid #d1d5db;
    border-radius: 4px;
    width: 300px;
}}
.stats {{
    color: #6b7280;
    margin-bottom: 15px;
}}
</style>
</head>
<body>
<div class="container">
<h1>🎯 Job Radar — Complete Job List</h1>
<p class="stats">Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Total jobs: {len(jobs)}</p>

<div class="filters">
    <input type="text" id="filterInput" placeholder="Filter jobs..." onkeyup="filterTable()">
</div>

<table id="jobsTable">
<thead>
<tr>
    <th onclick="sortTable(0, 'num')">Score ▼</th>
    <th onclick="sortTable(1, 'str')">Title</th>
    <th onclick="sortTable(2, 'str')">Company</th>
    <th onclick="sortTable(3, 'str')">Location</th>
    <th onclick="sortTable(4, 'str')">Type</th>
    <th onclick="sortTable(5, 'str')">First Seen</th>
    <th>Score Breakdown</th>
</tr>
</thead>
<tbody>
{"".join(rows)}
</tbody>
</table>
</div>

<script>
function sortTable(col, type) {{
    const table = document.getElementById("jobsTable");
    const tbody = table.querySelector("tbody");
    const rows = Array.from(tbody.querySelectorAll("tr"));
    
    const sorted = rows.sort((a, b) => {{
        let aVal = a.cells[col].textContent.trim();
        let bVal = b.cells[col].textContent.trim();
        
        if (type === 'num') {{
            aVal = parseFloat(aVal) || 0;
            bVal = parseFloat(bVal) || 0;
            return bVal - aVal;
        }}
        return aVal.localeCompare(bVal);
    }});
    
    sorted.forEach(row => tbody.appendChild(row));
}}

function filterTable() {{
    const filter = document.getElementById("filterInput").value.toLowerCase();
    const rows = document.querySelectorAll("#jobsTable tbody tr");
    
    rows.forEach(row => {{
        const text = row.textContent.toLowerCase();
        row.style.display = text.includes(filter) ? "" : "none";
    }});
}}
</script>
</body>
</html>
"""


def save_reports(
    jobs: List[JobRecord],
    date_str: Optional[str] = None,
    make_latest: bool = True,
) -> Tuple[Path, Path]:
    """
    Save CSV and HTML reports to disk.
    
    Returns (csv_path, html_path)
    """
    config = get_config()
    reports_dir = config.reports_dir
    
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    
    # Create dated directory
    dated_dir = reports_dir / date_str
    dated_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate and save CSV
    csv_content = generate_csv(jobs)
    csv_path = dated_dir / "jobs_full.csv"
    csv_path.write_text(csv_content, encoding="utf-8")
    logger.info(f"Saved CSV report to {csv_path}")
    
    # Generate and save HTML
    html_content = generate_html_table(jobs)
    html_path = dated_dir / "jobs_full.html"
    html_path.write_text(html_content, encoding="utf-8")
    logger.info(f"Saved HTML report to {html_path}")
    
    # Create/update latest
    if make_latest:
        latest_dir = reports_dir / "latest"
        if latest_dir.exists():
            shutil.rmtree(latest_dir)
        shutil.copytree(dated_dir, latest_dir)
        logger.info(f"Updated latest reports in {latest_dir}")
    
    return csv_path, html_path


def get_report_attachments(jobs: List[JobRecord]) -> List[Tuple[str, bytes]]:
    """Generate report attachments for email."""
    attachments = []
    
    config = get_config()
    
    if config.output.include_csv:
        csv_content = generate_csv(jobs)
        attachments.append(("jobs_full.csv", csv_content.encode("utf-8")))
    
    if config.output.include_html:
        html_content = generate_html_table(jobs)
        attachments.append(("jobs_full.html", html_content.encode("utf-8")))
    
    return attachments
