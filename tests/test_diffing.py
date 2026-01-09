"""
Unit tests for job diffing (new job detection).
"""

import pytest
from datetime import datetime, timedelta
from typing import List

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import JobRecord
from src.dedup import Deduplicator, normalize_location


def create_job(
    source: str = "test",
    source_job_id: str = "123",
    company: str = "TestCo",
    title: str = "Software Engineer",
    location: str = "Remote",
    first_seen_at: datetime = None,
) -> JobRecord:
    """Create a test job record."""
    return JobRecord(
        canonical_id=f"{source}-{source_job_id}",
        source=source,
        source_job_id=source_job_id,
        company=company,
        title=title,
        location_raw=location,
        location_norm=normalize_location(location),
        remote_flag=False,
        employment_type="unknown",
        posted_at=None,
        first_seen_at=first_seen_at or datetime.utcnow(),
        url=f"https://example.com/{source}/{source_job_id}",
        description_snippet="",
    )


def diff_jobs(existing: List[JobRecord], fetched: List[JobRecord]) -> List[JobRecord]:
    """Find new jobs by diffing fetched against existing."""
    dedup = Deduplicator()
    dedup.load_existing(existing)
    
    new_jobs = []
    for job in fetched:
        is_new, _ = dedup.check_and_add(job)
        if is_new:
            new_jobs.append(job)
    
    return new_jobs


class TestJobDiffing:
    """Tests for detecting new jobs."""
    
    def test_empty_existing_all_new(self):
        existing = []
        fetched = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 2
    
    def test_all_existing_none_new(self):
        existing = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        fetched = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 0
    
    def test_some_new_some_existing(self):
        existing = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        fetched = [
            create_job(source_job_id="1", title="Engineer A"),  # existing
            create_job(source_job_id="3", title="Engineer C"),  # new
            create_job(source_job_id="4", title="Engineer D"),  # new
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 2
        job_ids = {j.source_job_id for j in new_jobs}
        assert job_ids == {"3", "4"}
    
    def test_removed_jobs_not_returned(self):
        """Jobs that existed but are no longer in fetch should not appear as new."""
        existing = [
            create_job(source_job_id="1"),
            create_job(source_job_id="2"),
            create_job(source_job_id="3"),
        ]
        # Job 3 was removed from source
        fetched = [
            create_job(source_job_id="1"),
            create_job(source_job_id="2"),
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 0
    
    def test_cross_source_duplicate_not_new(self):
        """Same job from different source should not be counted as new."""
        existing = [
            create_job(source="greenhouse", source_job_id="gh-1", company="TestCo", title="Engineer"),
        ]
        fetched = [
            # Same company/title/location from Lever
            create_job(source="lever", source_job_id="lv-1", company="TestCo", title="Engineer"),
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 0
    
    def test_same_company_different_job_is_new(self):
        """Different jobs at same company should be counted as new."""
        existing = [
            create_job(source_job_id="1", title="Software Engineer"),
        ]
        fetched = [
            create_job(source_job_id="1", title="Software Engineer"),  # existing
            create_job(source_job_id="2", title="Product Manager"),    # new
        ]
        
        new_jobs = diff_jobs(existing, fetched)
        
        assert len(new_jobs) == 1
        assert new_jobs[0].title == "Product Manager"


class TestDiffWithRecentJobs:
    """Tests for time-based diffing scenarios."""
    
    def test_diff_respects_first_seen(self):
        """First seen time should be preserved for existing jobs."""
        old_time = datetime.utcnow() - timedelta(days=5)
        
        existing = [
            create_job(source_job_id="1", first_seen_at=old_time),
        ]
        
        dedup = Deduplicator()
        dedup.load_existing(existing)
        
        # Same job fetched again
        fetched_job = create_job(source_job_id="1")
        is_new, found_existing = dedup.check_and_add(fetched_job)
        
        assert is_new is False
        assert found_existing.first_seen_at == old_time


class TestSnapshot:
    """Tests for snapshot-style diffing."""
    
    def test_snapshot_detects_additions(self):
        """New jobs added to source should be detected."""
        # Previous snapshot
        previous = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        
        # Current snapshot has one new job
        current = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
            create_job(source_job_id="3", title="Engineer C"),
        ]
        
        new_jobs = diff_jobs(previous, current)
        
        assert len(new_jobs) == 1
        assert new_jobs[0].source_job_id == "3"
    
    def test_empty_current_no_new(self):
        """If current fetch is empty, no new jobs should be detected."""
        previous = [
            create_job(source_job_id="1"),
        ]
        current = []
        
        new_jobs = diff_jobs(previous, current)
        
        assert len(new_jobs) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
