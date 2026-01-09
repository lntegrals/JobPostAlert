"""
Deduplication logic for Job Radar.

Provides normalization functions and duplicate detection strategies.
"""

import re
import unicodedata
from typing import List, Dict, Optional, Tuple
from .models import JobRecord


def normalize_text(text: str) -> str:
    """Basic text normalization: lowercase, strip, collapse whitespace."""
    if not text:
        return ""
    # Normalize unicode
    text = unicodedata.normalize("NFKC", text)
    # Lowercase
    text = text.lower()
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text)
    # Strip
    text = text.strip()
    return text


def normalize_company(company: str) -> str:
    """Normalize company name for comparison."""
    text = normalize_text(company)
    # Remove common suffixes
    suffixes = [
        ", inc.", ", inc", " inc.", " inc",
        ", llc", " llc",
        ", ltd.", ", ltd", " ltd.", " ltd",
        ", corp.", ", corp", " corp.", " corp",
        " corporation", " incorporated",
        ", co.", " co.",
    ]
    for suffix in suffixes:
        if text.endswith(suffix):
            text = text[:-len(suffix)]
    # Remove non-alphanumeric (keep spaces)
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_title(title: str) -> str:
    """Normalize job title for comparison."""
    text = normalize_text(title)
    # Remove common prefixes/suffixes that don't affect meaning
    # e.g., "Remote - ", "- Remote", specific IDs like "(12345)"
    text = re.sub(r"\s*-\s*(remote|hybrid|on-site|onsite)\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\(remote\)\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\([^)]*\d{4,}[^)]*\)\s*", " ", text)  # Remove IDs like (REQ12345)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_location(location: str) -> str:
    """Normalize location for comparison."""
    text = normalize_text(location)
    # Common substitutions
    text = text.replace("united states", "us")
    text = text.replace("united kingdom", "uk")
    # Remove "remote" variations (handled separately)
    text = re.sub(r"\s*-?\s*remote\s*-?\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\(remote\)\s*", " ", text, flags=re.IGNORECASE)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def detect_remote(location: str, title: str, description: str = "") -> bool:
    """Detect if a job is remote based on location, title, and description."""
    combined = f"{location} {title} {description}".lower()
    remote_indicators = [
        "remote",
        "work from home",
        "wfh",
        "distributed",
        "anywhere",
        "virtual",
        "telecommute",
        "telework",
    ]
    return any(indicator in combined for indicator in remote_indicators)


def detect_employment_type(title: str, description: str = "") -> str:
    """Detect employment type from title and description."""
    combined = f"{title} {description}".lower()
    
    # Check for intern/internship
    intern_patterns = [
        r"\bintern\b",
        r"\binternship\b",
        r"\bco-op\b",
        r"\bcoop\b",
    ]
    for pattern in intern_patterns:
        if re.search(pattern, combined):
            return "intern"
    
    # Check for new grad / entry level
    newgrad_patterns = [
        r"\bnew grad\b",
        r"\bnew graduate\b",
        r"\bentry level\b",
        r"\bentry-level\b",
        r"\buniversity\b",
        r"\bearly career\b",
        r"\bjunior\b",
    ]
    for pattern in newgrad_patterns:
        if re.search(pattern, combined):
            return "newgrad"
    
    # Check for senior/staff (these are what we want to filter out)
    senior_patterns = [
        r"\bsenior\b",
        r"\bsr\.\b",
        r"\bsr\b",
        r"\bstaff\b",
        r"\bprincipal\b",
        r"\bdirector\b",
        r"\blead\b",
        r"\bmanager\b",
        r"\barchitect\b",
    ]
    for pattern in senior_patterns:
        if re.search(pattern, combined):
            return "senior"
    
    # Default to full-time if no specific markers
    return "ft"


def compute_fingerprint(job: JobRecord) -> str:
    """Compute a fingerprint for cross-source deduplication."""
    company = normalize_company(job.company)
    title = normalize_title(job.title)
    location = job.location_norm or normalize_location(job.location_raw)
    return f"{company}|{title}|{location}"


def are_duplicates(job1: JobRecord, job2: JobRecord) -> bool:
    """Check if two jobs are duplicates."""
    # Same source + source_job_id is always a duplicate
    if job1.source == job2.source and job1.source_job_id == job2.source_job_id:
        return True
    
    # Check fingerprint match for cross-source dedup
    return compute_fingerprint(job1) == compute_fingerprint(job2)


def merge_jobs(existing: JobRecord, new: JobRecord) -> JobRecord:
    """Merge a new job into an existing one (for cross-source dedup)."""
    # Keep the existing canonical_id and first_seen_at
    # Merge all_sources
    all_sources = list(set(existing.all_sources + new.all_sources + [new.source]))
    
    # Prefer ATS apply URL over generic page
    url = existing.url
    ats_sources = ["greenhouse", "lever", "smartrecruiters"]
    if new.source in ats_sources and existing.source not in ats_sources:
        url = new.url
    
    # Keep earliest posted_at
    posted_at = existing.posted_at
    if new.posted_at:
        if not posted_at or new.posted_at < posted_at:
            posted_at = new.posted_at
    
    # Keep longest description
    description_snippet = existing.description_snippet
    if len(new.description_snippet) > len(description_snippet):
        description_snippet = new.description_snippet
    
    description_full = existing.description_full
    if len(new.description_full) > len(description_full):
        description_full = new.description_full
    
    # Merge tags
    tags = list(set(existing.tags + new.tags))
    
    return JobRecord(
        canonical_id=existing.canonical_id,
        source=existing.source,  # Keep original source
        source_job_id=existing.source_job_id,
        company=existing.company,
        title=existing.title,
        location_raw=existing.location_raw,
        location_norm=existing.location_norm,
        remote_flag=existing.remote_flag or new.remote_flag,
        employment_type=existing.employment_type if existing.employment_type != "unknown" else new.employment_type,
        posted_at=posted_at,
        first_seen_at=existing.first_seen_at,
        url=url,
        description_snippet=description_snippet,
        description_full=description_full,
        tags=tags,
        all_sources=all_sources,
        score=existing.score,
        score_breakdown=existing.score_breakdown,
        is_new=existing.is_new,
        alert_sent=existing.alert_sent,
    )


class Deduplicator:
    """Manages job deduplication across sources."""
    
    def __init__(self):
        # Index by (source, source_job_id) for fast ID-based lookup
        self._by_source_id: Dict[Tuple[str, str], JobRecord] = {}
        # Index by fingerprint for cross-source lookup
        self._by_fingerprint: Dict[str, JobRecord] = {}
    
    def load_existing(self, jobs: List[JobRecord]) -> None:
        """Load existing jobs into the deduplicator."""
        for job in jobs:
            key = (job.source, job.source_job_id)
            self._by_source_id[key] = job
            fingerprint = compute_fingerprint(job)
            # Only add to fingerprint index if not already there
            # (prefer earlier jobs in case of existing duplicates)
            if fingerprint not in self._by_fingerprint:
                self._by_fingerprint[fingerprint] = job
    
    def check_and_add(self, job: JobRecord) -> Tuple[bool, Optional[JobRecord]]:
        """
        Check if job is new and add it if so.
        
        Returns:
            (is_new, existing_job) where is_new is True if this is a new job,
            and existing_job is the matching job if a duplicate was found.
        """
        # Check ID-based first (same source)
        key = (job.source, job.source_job_id)
        if key in self._by_source_id:
            return (False, self._by_source_id[key])
        
        # Check fingerprint for cross-source
        fingerprint = compute_fingerprint(job)
        if fingerprint in self._by_fingerprint:
            existing = self._by_fingerprint[fingerprint]
            return (False, existing)
        
        # It's new - add to both indexes
        self._by_source_id[key] = job
        self._by_fingerprint[fingerprint] = job
        return (True, None)
    
    def get_all_jobs(self) -> List[JobRecord]:
        """Get all unique jobs."""
        # Use fingerprint index to avoid duplicates
        return list(self._by_fingerprint.values())
