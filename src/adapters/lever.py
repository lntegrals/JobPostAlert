"""
Lever Postings API adapter.

Fetches jobs from Lever's public postings API.
API Docs: https://github.com/lever/postings-api
"""

import logging
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from .base import BaseAdapter
from ..models import JobRecord
from ..http_client import get_http_client
from ..dedup import detect_remote, detect_employment_type

logger = logging.getLogger(__name__)


class LeverAdapter(BaseAdapter):
    """Adapter for Lever Postings API."""
    
    @property
    def source_type(self) -> str:
        return "lever"
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.company_slug = config.get("lever_company_slug", "")
        self.company_name = config.get("name", "Unknown Company")
        
        # Build URL
        if config.get("postings_url"):
            self.postings_url = config["postings_url"]
        else:
            self.postings_url = f"https://api.lever.co/v0/postings/{self.company_slug}?mode=json"
    
    def fetch_jobs(self) -> Tuple[List[JobRecord], Optional[str]]:
        """Fetch all jobs from this Lever company."""
        client = get_http_client()
        
        response = client.get(self.postings_url)
        
        if response.error:
            return [], f"HTTP error: {response.error}"
        
        if response.status_code != 200:
            return [], f"HTTP {response.status_code}: {response.body[:200]}"
        
        if not response.json_data:
            return [], "Failed to parse JSON response"
        
        # Lever returns an array directly
        jobs_data = response.json_data
        if not isinstance(jobs_data, list):
            return [], "Expected array of jobs"
        
        if not jobs_data:
            logger.warning(f"No jobs found for Lever company {self.company_slug}")
        
        jobs = []
        for job_data in jobs_data:
            try:
                job = self._parse_job(job_data)
                if job:
                    jobs.append(job)
            except Exception as e:
                logger.error(f"Error parsing Lever job {job_data.get('id')}: {e}")
        
        logger.info(f"Fetched {len(jobs)} jobs from Lever company {self.company_slug}")
        return jobs, None
    
    def _parse_job(self, data: Dict[str, Any]) -> Optional[JobRecord]:
        """Parse a single job from Lever API response."""
        job_id = data.get("id", "")
        if not job_id:
            return None
        
        # Title is in "text" field
        title = data.get("text", "")
        
        # Location from categories
        categories = data.get("categories", {})
        location_raw = categories.get("location", "")
        
        # If no location in categories, check other fields
        if not location_raw:
            location_raw = categories.get("allLocations", [""])[0] if categories.get("allLocations") else ""
        
        # URL
        url = data.get("hostedUrl", "") or data.get("applyUrl", "")
        
        # Description
        description_plain = data.get("descriptionPlain", "")
        
        # Also check lists for additional description
        lists = data.get("lists", [])
        for list_item in lists:
            list_content = list_item.get("content", "")
            if list_content:
                description_plain += "\n" + list_content
        
        # Additional content
        additional = data.get("additional", "")
        if additional:
            description_plain += "\n" + additional
        
        # Posted date (createdAt is in milliseconds)
        posted_at = None
        created_at = data.get("createdAt")
        if created_at:
            try:
                posted_at = datetime.fromtimestamp(created_at / 1000)
            except (ValueError, TypeError, OSError):
                pass
        
        # Detect remote and employment type
        remote_flag = detect_remote(location_raw, title, description_plain)
        
        # Check commitment for employment type
        commitment = categories.get("commitment", "")
        if "intern" in commitment.lower():
            employment_type = "intern"
        else:
            employment_type = detect_employment_type(title, description_plain)
        
        return JobRecord.create_new(
            source=self.source_type,
            source_job_id=job_id,
            company=self.company_name,
            title=title,
            location_raw=location_raw,
            url=url,
            description_snippet=self._extract_description_snippet(description_plain),
            description_full=description_plain,
            posted_at=posted_at,
            remote_flag=remote_flag,
            employment_type=employment_type,
        )
