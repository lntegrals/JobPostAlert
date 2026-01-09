"""
Data models for Job Radar.

Defines the canonical JobRecord and related data structures.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
import uuid
import json


@dataclass
class JobRecord:
    """Canonical job posting record."""
    
    # Identity
    canonical_id: str  # UUID, stable internal ID
    source: str  # "greenhouse", "lever", "smartrecruiters", "company_page"
    source_job_id: str  # ID from source API
    
    # Core fields
    company: str
    title: str
    location_raw: str  # Original location string from source
    location_norm: str  # Normalized for deduplication
    remote_flag: bool
    employment_type: str  # "intern", "newgrad", "ft", "unknown"
    
    # Timestamps
    posted_at: Optional[datetime]  # If provided by source
    first_seen_at: datetime  # Always set by us
    
    # Content
    url: str  # Apply link
    description_snippet: str  # First ~500 chars of description
    description_full: str = ""  # Full description (not in email)
    
    # Metadata
    tags: List[str] = field(default_factory=list)  # Matched keywords
    all_sources: List[str] = field(default_factory=list)  # If merged across sources
    
    # Scoring
    score: float = 0.0
    score_breakdown: str = ""  # Human-readable explanation
    
    # Tracking
    is_new: bool = True  # True until first digest sent
    alert_sent: bool = False  # True if immediate alert was sent
    
    @classmethod
    def create_new(
        cls,
        source: str,
        source_job_id: str,
        company: str,
        title: str,
        location_raw: str,
        url: str,
        description_snippet: str = "",
        description_full: str = "",
        posted_at: Optional[datetime] = None,
        remote_flag: bool = False,
        employment_type: str = "unknown",
    ) -> "JobRecord":
        """Factory method to create a new JobRecord with generated canonical_id."""
        from .dedup import normalize_location
        
        return cls(
            canonical_id=str(uuid.uuid4()),
            source=source,
            source_job_id=source_job_id,
            company=company,
            title=title,
            location_raw=location_raw,
            location_norm=normalize_location(location_raw),
            remote_flag=remote_flag,
            employment_type=employment_type,
            posted_at=posted_at,
            first_seen_at=datetime.utcnow(),
            url=url,
            description_snippet=description_snippet[:500] if description_snippet else "",
            description_full=description_full,
            tags=[],
            all_sources=[source],
        )
    
    def to_dict(self) -> dict:
        """Convert to dictionary for storage/serialization."""
        return {
            "canonical_id": self.canonical_id,
            "source": self.source,
            "source_job_id": self.source_job_id,
            "company": self.company,
            "title": self.title,
            "location_raw": self.location_raw,
            "location_norm": self.location_norm,
            "remote_flag": self.remote_flag,
            "employment_type": self.employment_type,
            "posted_at": self.posted_at.isoformat() if self.posted_at else None,
            "first_seen_at": self.first_seen_at.isoformat(),
            "url": self.url,
            "description_snippet": self.description_snippet,
            "description_full": self.description_full,
            "tags": json.dumps(self.tags),
            "all_sources": json.dumps(self.all_sources),
            "score": self.score,
            "score_breakdown": self.score_breakdown,
            "is_new": self.is_new,
            "alert_sent": self.alert_sent,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "JobRecord":
        """Create from dictionary (e.g., from database row)."""
        posted_at = None
        if data.get("posted_at"):
            if isinstance(data["posted_at"], str):
                posted_at = datetime.fromisoformat(data["posted_at"])
            else:
                posted_at = data["posted_at"]
        
        first_seen_at = data.get("first_seen_at")
        if isinstance(first_seen_at, str):
            first_seen_at = datetime.fromisoformat(first_seen_at)
        elif first_seen_at is None:
            first_seen_at = datetime.utcnow()
        
        tags = data.get("tags", [])
        if isinstance(tags, str):
            tags = json.loads(tags) if tags else []
        
        all_sources = data.get("all_sources", [])
        if isinstance(all_sources, str):
            all_sources = json.loads(all_sources) if all_sources else []
        
        return cls(
            canonical_id=data["canonical_id"],
            source=data["source"],
            source_job_id=data["source_job_id"],
            company=data["company"],
            title=data["title"],
            location_raw=data.get("location_raw", ""),
            location_norm=data.get("location_norm", ""),
            remote_flag=bool(data.get("remote_flag", False)),
            employment_type=data.get("employment_type", "unknown"),
            posted_at=posted_at,
            first_seen_at=first_seen_at,
            url=data["url"],
            description_snippet=data.get("description_snippet", ""),
            description_full=data.get("description_full", ""),
            tags=tags,
            all_sources=all_sources,
            score=float(data.get("score", 0)),
            score_breakdown=data.get("score_breakdown", ""),
            is_new=bool(data.get("is_new", True)),
            alert_sent=bool(data.get("alert_sent", False)),
        )
    
    def get_source_key(self) -> tuple:
        """Get the unique key for this job based on source + source_job_id."""
        return (self.source, self.source_job_id)
    
    def get_fingerprint(self) -> str:
        """Get a fingerprint for cross-source deduplication."""
        from .dedup import normalize_company, normalize_title
        return f"{normalize_company(self.company)}|{normalize_title(self.title)}|{self.location_norm}"


@dataclass
class PollResult:
    """Result from polling a single source."""
    
    source_name: str
    source_type: str
    success: bool
    jobs_found: int
    new_jobs: int
    error_message: Optional[str] = None
    duration_seconds: float = 0.0
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class HealthStatus:
    """Health status for a source."""
    
    source_name: str
    consecutive_failures: int = 0
    last_success: Optional[datetime] = None
    last_failure: Optional[datetime] = None
    last_error: Optional[str] = None
    last_job_count: int = 0
    is_healthy: bool = True
    warning_sent: bool = False
    alert_sent: bool = False
