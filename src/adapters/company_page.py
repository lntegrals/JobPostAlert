"""
Generic company career page adapter.

Parses HTML career pages with configurable CSS selectors.
Best-effort fallback when ATS API is not available.
"""

import logging
import re
from typing import List, Tuple, Optional, Dict, Any
from urllib.parse import urljoin

from .base import BaseAdapter
from ..models import JobRecord
from ..http_client import get_http_client
from ..dedup import detect_remote, detect_employment_type

logger = logging.getLogger(__name__)

# Optional BeautifulSoup import
try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False
    logger.warning("BeautifulSoup not installed. Install with: pip install beautifulsoup4")


class CompanyPageAdapter(BaseAdapter):
    """Adapter for generic HTML career pages."""
    
    @property
    def source_type(self) -> str:
        return "company_page"
    
    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        self.company_name = config.get("company", "Unknown Company")
        self.page_url = config.get("url", "")
        
        # CSS selectors
        selectors = config.get("selectors", {})
        self.job_link_css = selectors.get("job_link_css", "a.job-link")
        self.title_css = selectors.get("title_css", ".job-title")
        self.location_css = selectors.get("location_css", ".job-location")
        self.description_css = selectors.get("description_css", ".job-description")
        
        # Update name to include company
        self._name = f"{self.company_name} Career Page"
    
    def fetch_jobs(self) -> Tuple[List[JobRecord], Optional[str]]:
        """Fetch all jobs from this career page."""
        if not HAS_BS4:
            return [], "BeautifulSoup not installed. Install with: pip install beautifulsoup4"
        
        if not self.page_url:
            return [], "No URL configured for career page"
        
        client = get_http_client()
        
        # Request HTML (not JSON)
        headers = {"Accept": "text/html,application/xhtml+xml"}
        response = client.get(self.page_url, headers=headers)
        
        if response.error:
            return [], f"HTTP error: {response.error}"
        
        if response.status_code != 200:
            return [], f"HTTP {response.status_code}"
        
        try:
            soup = BeautifulSoup(response.body, "html.parser")
        except Exception as e:
            return [], f"Failed to parse HTML: {e}"
        
        jobs = []
        
        # Find job listings
        job_links = soup.select(self.job_link_css)
        
        if not job_links:
            logger.warning(f"No job links found on {self.page_url} with selector '{self.job_link_css}'")
        
        seen_urls = set()
        for idx, link in enumerate(job_links):
            try:
                job = self._parse_job_from_link(link, idx, soup)
                if job and job.url not in seen_urls:
                    jobs.append(job)
                    seen_urls.add(job.url)
            except Exception as e:
                logger.error(f"Error parsing job link {idx}: {e}")
        
        logger.info(f"Fetched {len(jobs)} jobs from {self.company_name} career page")
        return jobs, None
    
    def _parse_job_from_link(self, link_element: Any, idx: int, soup: Any) -> Optional[JobRecord]:
        """Parse a job from an <a> element."""
        # Get URL
        href = link_element.get("href", "")
        if not href:
            return None
        
        # Make absolute URL
        url = urljoin(self.page_url, href)
        
        # Generate a stable ID from URL
        source_job_id = self._url_to_id(url)
        
        # Get title - try element text first, then look for title element
        title = link_element.get_text(strip=True)
        
        # If the link is just wrapping content, look for title element
        if not title or len(title) > 200:
            title_el = link_element.select_one(self.title_css)
            if title_el:
                title = title_el.get_text(strip=True)
        
        # Look in parent elements if still no title
        if not title:
            parent = link_element.parent
            for _ in range(3):  # Go up 3 levels max
                if parent:
                    title_el = parent.select_one(self.title_css)
                    if title_el:
                        title = title_el.get_text(strip=True)
                        break
                    parent = parent.parent
        
        if not title:
            title = f"Job #{idx + 1}"
        
        # Get location
        location_raw = ""
        location_el = link_element.select_one(self.location_css)
        if not location_el and link_element.parent:
            location_el = link_element.parent.select_one(self.location_css)
        if location_el:
            location_raw = location_el.get_text(strip=True)
        
        # Get description snippet
        description = ""
        desc_el = link_element.select_one(self.description_css)
        if not desc_el and link_element.parent:
            desc_el = link_element.parent.select_one(self.description_css)
        if desc_el:
            description = desc_el.get_text(strip=True)
        
        # Detect remote and employment type
        combined_text = f"{title} {location_raw} {description}"
        remote_flag = detect_remote(location_raw, title, description)
        employment_type = detect_employment_type(title, description)
        
        return JobRecord.create_new(
            source=self.source_type,
            source_job_id=source_job_id,
            company=self.company_name,
            title=title,
            location_raw=location_raw,
            url=url,
            description_snippet=self._extract_description_snippet(description),
            description_full=description,
            remote_flag=remote_flag,
            employment_type=employment_type,
        )
    
    def _url_to_id(self, url: str) -> str:
        """Convert URL to a stable ID."""
        import hashlib
        # Remove common query params that might change
        url_clean = re.sub(r'[?&](utm_\w+|ref|source)=[^&]*', '', url)
        return hashlib.md5(url_clean.encode()).hexdigest()[:16]
