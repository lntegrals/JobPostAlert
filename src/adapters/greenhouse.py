"""
Greenhouse Job Board API adapter.

Fetches jobs from Greenhouse's public job board API.
API Docs: https://developers.greenhouse.io/job-board.html
"""

import logging
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from .base import BaseAdapter
from ..models import JobRecord
from ..http_client import get_http_client
from ..dedup import detect_remote, detect_employment_type

logger = logging.getLogger(__name__)


class GreenhouseAdapter(BaseAdapter):
    """Adapter for Greenhouse Job Board API."""
    
    @property
    def source_type(self) -> str:
        return "greenhouse"
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.board_token = config.get("board_token", "")
        self.company_name = config.get("name", "Unknown Company")
        
        # Build URLs
        if config.get("list_jobs_url"):
            self.list_url = config["list_jobs_url"]
        else:
            self.list_url = f"https://boards-api.greenhouse.io/v1/boards/{self.board_token}/jobs"
        
        # Content URL template
        self.content_url_template = f"https://boards-api.greenhouse.io/v1/boards/{self.board_token}/jobs/{{job_id}}"
    
    def fetch_jobs(self) -> Tuple[List[JobRecord], Optional[str]]:
        """Fetch all jobs from this Greenhouse board."""
        client = get_http_client()
        
        # Fetch job list
        response = client.get(self.list_url, params={"content": "true"})
        
        if response.error:
            return [], f"HTTP error: {response.error}"
        
        if response.status_code != 200:
            return [], f"HTTP {response.status_code}: {response.body[:200]}"
        
        if not response.json_data:
            return [], "Failed to parse JSON response"
        
        jobs_data = response.json_data.get("jobs", [])
        if not jobs_data:
            logger.warning(f"No jobs found for Greenhouse board {self.board_token}")
        
        jobs = []
        for job_data in jobs_data:
            try:
                job = self._parse_job(job_data)
                if job:
                    jobs.append(job)
            except Exception as e:
                logger.error(f"Error parsing Greenhouse job {job_data.get('id')}: {e}")
        
        logger.info(f"Fetched {len(jobs)} jobs from Greenhouse board {self.board_token}")
        return jobs, None
    
    def _parse_job(self, data: Dict[str, Any]) -> Optional[JobRecord]:
        """Parse a single job from Greenhouse API response."""
        job_id = str(data.get("id", ""))
        if not job_id:
            return None
        
        title = data.get("title", "")
        
        # Location
        location_data = data.get("location", {})
        if isinstance(location_data, dict):
            location_raw = location_data.get("name", "")
        else:
            location_raw = str(location_data) if location_data else ""
        
        # URL
        url = data.get("absolute_url", "")
        
        # Description
        content = data.get("content", "")  # HTML content
        description_full = content
        
        # Posted date
        posted_at = None
        updated_at = data.get("updated_at")
        if updated_at:
            try:
                posted_at = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass
        
        # Detect remote and employment type
        remote_flag = detect_remote(location_raw, title, content)
        employment_type = detect_employment_type(title, content)
        
        return JobRecord.create_new(
            source=self.source_type,
            source_job_id=job_id,
            company=self.company_name,
            title=title,
            location_raw=location_raw,
            url=url,
            description_snippet=self._extract_description_snippet(content),
            description_full=description_full,
            posted_at=posted_at,
            remote_flag=remote_flag,
            employment_type=employment_type,
        )
    
    def fetch_job_content(self, job_id: str) -> Optional[str]:
        """Fetch detailed content for a specific job."""
        url = self.content_url_template.format(job_id=job_id)
        client = get_http_client()
        response = client.get(url)
        
        if response.error or response.status_code != 200:
            return None
        
        if response.json_data:
            return response.json_data.get("content", "")
        return None
