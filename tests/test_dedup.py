"""
Unit tests for deduplication logic.
"""

import pytest
from datetime import datetime

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.dedup import (
    normalize_text,
    normalize_company,
    normalize_title,
    normalize_location,
    detect_remote,
    detect_employment_type,
    compute_fingerprint,
    are_duplicates,
    merge_jobs,
    Deduplicator,
)
from src.models import JobRecord


def create_job(
    source: str = "test",
    source_job_id: str = "123",
    company: str = "TestCo",
    title: str = "Software Engineer",
    location: str = "Remote",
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
        first_seen_at=datetime.utcnow(),
        url=f"https://example.com/{source}/{source_job_id}",
        description_snippet="",
    )


class TestNormalization:
    """Tests for text normalization functions."""
    
    def test_normalize_text_lowercase(self):
        assert normalize_text("Hello World") == "hello world"
    
    def test_normalize_text_collapses_whitespace(self):
        assert normalize_text("hello    world") == "hello world"
    
    def test_normalize_text_strips(self):
        assert normalize_text("  hello  ") == "hello"
    
    def test_normalize_company_removes_inc(self):
        assert normalize_company("TestCo, Inc.") == "testco"
        assert normalize_company("TestCo Inc") == "testco"
    
    def test_normalize_company_removes_llc(self):
        assert normalize_company("TestCo, LLC") == "testco"
    
    def test_normalize_company_removes_corp(self):
        assert normalize_company("TestCo Corporation") == "testco"
    
    def test_normalize_title_removes_remote_tag(self):
        assert "remote" not in normalize_title("Software Engineer - Remote")
    
    def test_normalize_title_removes_id_suffix(self):
        result = normalize_title("Software Engineer (REQ12345)")
        assert "12345" not in result
    
    def test_normalize_location_replaces_us(self):
        assert normalize_location("United States") == "us"


class TestRemoteDetection:
    """Tests for remote job detection."""
    
    def test_detect_remote_from_location(self):
        assert detect_remote("Remote - US", "Engineer", "") is True
    
    def test_detect_remote_from_title(self):
        assert detect_remote("New York", "Remote Engineer", "") is True
    
    def test_detect_remote_work_from_home(self):
        assert detect_remote("Work from home available", "Engineer", "") is True
    
    def test_detect_non_remote(self):
        assert detect_remote("New York, NY", "Engineer", "On-site only") is False


class TestEmploymentTypeDetection:
    """Tests for employment type detection."""
    
    def test_detect_intern(self):
        assert detect_employment_type("Software Intern", "") == "intern"
        assert detect_employment_type("Engineering Internship", "") == "intern"
    
    def test_detect_newgrad(self):
        assert detect_employment_type("Software Engineer, New Grad", "") == "newgrad"
        assert detect_employment_type("Entry Level Engineer", "") == "newgrad"
    
    def test_detect_senior(self):
        assert detect_employment_type("Senior Engineer", "") == "senior"
        assert detect_employment_type("Staff Engineer", "") == "senior"
    
    def test_detect_default(self):
        assert detect_employment_type("Software Engineer", "") == "ft"


class TestFingerprinting:
    """Tests for job fingerprinting."""
    
    def test_same_job_same_fingerprint(self):
        job1 = create_job(company="Test Co, Inc.", title="Software Engineer - Remote")
        job2 = create_job(company="Test Co", title="Software Engineer")
        
        fp1 = compute_fingerprint(job1)
        fp2 = compute_fingerprint(job2)
        
        assert fp1 == fp2
    
    def test_different_jobs_different_fingerprints(self):
        job1 = create_job(title="Software Engineer")
        job2 = create_job(title="Product Manager")
        
        fp1 = compute_fingerprint(job1)
        fp2 = compute_fingerprint(job2)
        
        assert fp1 != fp2


class TestDuplicateDetection:
    """Tests for duplicate detection."""
    
    def test_same_source_same_id_is_duplicate(self):
        job1 = create_job(source="greenhouse", source_job_id="123")
        job2 = create_job(source="greenhouse", source_job_id="123")
        
        assert are_duplicates(job1, job2) is True
    
    def test_different_source_same_id_not_duplicate_by_id(self):
        job1 = create_job(source="greenhouse", source_job_id="123")
        job2 = create_job(source="lever", source_job_id="123")
        
        # Not duplicate by ID, but might be by fingerprint if same details
        assert are_duplicates(job1, job2) is True  # Same fingerprint
    
    def test_same_fingerprint_is_duplicate(self):
        job1 = create_job(source="greenhouse", source_job_id="1")
        job2 = create_job(source="lever", source_job_id="2")
        
        assert are_duplicates(job1, job2) is True


class TestJobMerging:
    """Tests for merging duplicate jobs."""
    
    def test_merge_keeps_earliest_first_seen(self):
        old_time = datetime(2024, 1, 1)
        new_time = datetime(2024, 1, 15)
        
        job1 = create_job()
        job1.first_seen_at = old_time
        
        job2 = create_job()
        job2.first_seen_at = new_time
        
        merged = merge_jobs(job1, job2)
        
        assert merged.first_seen_at == old_time
    
    def test_merge_combines_all_sources(self):
        job1 = create_job(source="greenhouse")
        job1.all_sources = ["greenhouse"]
        
        job2 = create_job(source="lever")
        job2.all_sources = ["lever"]
        
        merged = merge_jobs(job1, job2)
        
        assert "greenhouse" in merged.all_sources
        assert "lever" in merged.all_sources
    
    def test_merge_prefers_ats_url(self):
        job1 = create_job(source="company_page")
        job1.url = "https://company.com/careers/job"
        
        job2 = create_job(source="greenhouse")
        job2.url = "https://boards.greenhouse.io/apply/123"
        
        merged = merge_jobs(job1, job2)
        
        assert "greenhouse" in merged.url


class TestDeduplicator:
    """Tests for the Deduplicator class."""
    
    def test_new_job_is_detected(self):
        dedup = Deduplicator()
        job = create_job(source_job_id="new-1")
        
        is_new, existing = dedup.check_and_add(job)
        
        assert is_new is True
        assert existing is None
    
    def test_duplicate_job_is_detected(self):
        dedup = Deduplicator()
        job1 = create_job(source_job_id="123")
        job2 = create_job(source_job_id="123")
        
        dedup.check_and_add(job1)
        is_new, existing = dedup.check_and_add(job2)
        
        assert is_new is False
        assert existing is not None
    
    def test_load_existing_jobs(self):
        existing = [
            create_job(source_job_id="1", title="Engineer A"),
            create_job(source_job_id="2", title="Engineer B"),
        ]
        
        dedup = Deduplicator()
        dedup.load_existing(existing)
        
        # These should be detected as duplicates
        is_new, _ = dedup.check_and_add(create_job(source_job_id="1", title="Engineer A"))
        assert is_new is False
        
        # New job should still be new (different title = different fingerprint)
        is_new, _ = dedup.check_and_add(create_job(source_job_id="999", title="Engineer C"))
        assert is_new is True
    
    def test_cross_source_dedup(self):
        dedup = Deduplicator()
        
        # Add job from greenhouse
        job1 = create_job(source="greenhouse", source_job_id="gh-1")
        dedup.check_and_add(job1)
        
        # Same job from lever (same company/title/location)
        job2 = create_job(source="lever", source_job_id="lv-1")
        is_new, existing = dedup.check_and_add(job2)
        
        assert is_new is False
        assert existing is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
