"""
Base adapter interface for job sources.

All source adapters (Greenhouse, Lever, etc.) must implement this interface.
"""

from abc import ABC, abstractmethod
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from ..models import JobRecord, PollResult


class BaseAdapter(ABC):
    """Abstract base class for job source adapters."""
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize adapter with configuration.
        
        Args:
            config: Source-specific configuration from config.yaml
        """
        self.config = config
        self._name = config.get("name", self.source_type)
    
    @property
    @abstractmethod
    def source_type(self) -> str:
        """
        Return the source type identifier.
        
        Examples: "greenhouse", "lever", "smartrecruiters", "company_page"
        """
        pass
    
    @property
    def source_name(self) -> str:
        """Return a human-readable name for this source."""
        return self._name
    
    @abstractmethod
    def fetch_jobs(self) -> Tuple[List[JobRecord], Optional[str]]:
        """
        Fetch all jobs from this source.
        
        Returns:
            Tuple of (jobs, error_message)
            - jobs: List of JobRecord objects
            - error_message: None if successful, error string if failed
        """
        pass
    
    def poll(self) -> PollResult:
        """
        Execute a poll cycle and return results.
        
        This wraps fetch_jobs with timing and error handling.
        """
        start_time = datetime.utcnow()
        
        try:
            jobs, error = self.fetch_jobs()
            duration = (datetime.utcnow() - start_time).total_seconds()
            
            if error:
                return PollResult(
                    source_name=self.source_name,
                    source_type=self.source_type,
                    success=False,
                    jobs_found=0,
                    new_jobs=0,
                    error_message=error,
                    duration_seconds=duration,
                )
            
            return PollResult(
                source_name=self.source_name,
                source_type=self.source_type,
                success=True,
                jobs_found=len(jobs),
                new_jobs=0,  # Will be calculated by orchestrator
                duration_seconds=duration,
            )
            
        except Exception as e:
            duration = (datetime.utcnow() - start_time).total_seconds()
            return PollResult(
                source_name=self.source_name,
                source_type=self.source_type,
                success=False,
                jobs_found=0,
                new_jobs=0,
                error_message=str(e),
                duration_seconds=duration,
            )
    
    def _extract_description_snippet(self, full_description: str, max_length: int = 500) -> str:
        """Extract a snippet from full description."""
        if not full_description:
            return ""
        
        # Remove HTML tags if present
        import re
        text = re.sub(r'<[^>]+>', ' ', full_description)
        # Collapse whitespace
        text = re.sub(r'\s+', ' ', text).strip()
        
        if len(text) <= max_length:
            return text
        
        # Try to cut at a sentence boundary
        truncated = text[:max_length]
        last_period = truncated.rfind('.')
        last_newline = truncated.rfind('\n')
        cut_point = max(last_period, last_newline)
        
        if cut_point > max_length // 2:
            return truncated[:cut_point + 1].strip()
        
        # Fall back to word boundary
        last_space = truncated.rfind(' ')
        if last_space > max_length // 2:
            return truncated[:last_space].strip() + "..."
        
        return truncated.strip() + "..."
