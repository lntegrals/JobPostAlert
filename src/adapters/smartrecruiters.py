"""
SmartRecruiters Posting API adapter.

Fetches jobs from SmartRecruiters' public posting API.
API Docs: https://developers.smartrecruiters.com/docs/endpoints
"""

import os
import logging
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from .base import BaseAdapter
from ..models import JobRecord
from ..http_client import get_http_client
from ..dedup import detect_remote, detect_employment_type

logger = logging.getLogger(__name__)


class SmartRecruitersAdapter(BaseAdapter):
    """Adapter for SmartRecruiters Posting API."""
    
    @property
    def source_type(self) -> str:
        return "smartrecruiters"
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.company_id = config.get("company_identifier", "")
        self.company_name = config.get("name", "Unknown Company")
        
        # API key from environment (optional for public postings)
        api_key_env = config.get("api_key_env", "")
        self.api_key = os.getenv(api_key_env) if api_key_env else None
        
        # Build base URL
        self.base_url = f"https://api.smartrecruiters.com/v1/companies/{self.company_id}/postings"
    
    def fetch_jobs(self) -> Tuple[List[JobRecord], Optional[str]]:
        """Fetch all jobs from this SmartRecruiters company."""
        client = get_http_client()
        
        headers = {}
        if self.api_key:
            headers["X-SmartToken"] = self.api_key
        
        all_jobs = []
        offset = 0
        limit = 100  # Max per request
        
        while True:
            params = {"offset": str(offset), "limit": str(limit)}
            response = client.get(self.base_url, headers=headers, params=params)
            
            if response.error:
                return [], f"HTTP error: {response.error}"
            
            if response.status_code != 200:
                return [], f"HTTP {response.status_code}: {response.body[:200]}"
            
            if not response.json_data:
                return [], "Failed to parse JSON response"
            
            # SmartRecruiters returns {content: [...], totalFound: N}
            content = response.json_data.get("content", [])
            total_found = response.json_data.get("totalFound", 0)
            
            for job_data in content:
                try:
                    job = self._parse_job(job_data)
                    if job:
                        all_jobs.append(job)
                except Exception as e:
                    logger.error(f"Error parsing SmartRecruiters job {job_data.get('id')}: {e}")
            
            # Check if more pages
            offset += len(content)
            if offset >= total_found or len(content) == 0:
                break
        
        if not all_jobs:
            logger.warning(f"No jobs found for SmartRecruiters company {self.company_id}")
        
        logger.info(f"Fetched {len(all_jobs)} jobs from SmartRecruiters company {self.company_id}")
        return all_jobs, None
    
    def _parse_job(self, data: Dict[str, Any]) -> Optional[JobRecord]:
        """Parse a single job from SmartRecruiters API response."""
        job_id = data.get("id", "") or data.get("uuid", "")
        if not job_id:
            return None
        
        title = data.get("name", "")
        
        # Location
        location_data = data.get("location", {})
        if isinstance(location_data, dict):
            city = location_data.get("city", "")
            region = location_data.get("region", "")
            country = location_data.get("country", "")
            parts = [p for p in [city, region, country] if p]
            location_raw = ", ".join(parts)
            
            # Check remote flag
            remote_flag = location_data.get("remote", False)
        else:
            location_raw = str(location_data) if location_data else ""
            remote_flag = False
        
        # URL (ref contains apply URL)
        url = data.get("ref", "") or data.get("applyUrl", "")
        
        # Description - may need separate API call for full content
        job_ad = data.get("jobAd", {})
        description = ""
        if isinstance(job_ad, dict):
            sections = job_ad.get("sections", {})
            if isinstance(sections, dict):
                description = sections.get("jobDescription", {}).get("text", "")
                qualifications = sections.get("qualifications", {}).get("text", "")
                if qualifications:
                    description += "\n\n" + qualifications
        
        # Posted date
        posted_at = None
        released_date = data.get("releasedDate")
        if released_date:
            try:
                posted_at = datetime.fromisoformat(released_date.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass
        
        # Detect remote if not already set
        if not remote_flag:
            remote_flag = detect_remote(location_raw, title, description)
        
        # Employment type
        type_of_employment = data.get("typeOfEmployment", {})
        if isinstance(type_of_employment, dict):
            emp_label = type_of_employment.get("label", "").lower()
            if "intern" in emp_label:
                employment_type = "intern"
            elif "contract" in emp_label:
                employment_type = "contract"
            else:
                employment_type = detect_employment_type(title, description)
        else:
            employment_type = detect_employment_type(title, description)
        
        return JobRecord.create_new(
            source=self.source_type,
            source_job_id=str(job_id),
            company=self.company_name,
            title=title,
            location_raw=location_raw,
            url=url,
            description_snippet=self._extract_description_snippet(description),
            description_full=description,
            posted_at=posted_at,
            remote_flag=remote_flag,
            employment_type=employment_type,
        )
