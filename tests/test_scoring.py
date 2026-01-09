"""
Unit tests for scoring logic.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import JobRecord
from src.scoring import ScoringEngine


class MockConfig:
    """Mock configuration for testing."""
    
    class MockRanking:
        immediate_alerts_enabled = True
        immediate_alerts_min_score = 88
        immediate_alerts_watchlist_override = True
        recency_half_life_hours = 36
        recency_max_age_days = 21
        weights = {
            "seniority_match": 24,
            "role_match": 26,
            "location_match": 18,
            "remote_match": 12,
            "recency": 12,
            "company_priority": 8,
        }
        seniority_include_tokens = ["intern", "internship", "new grad"]
        seniority_exclude_tokens = ["senior", "staff", "principal"]
        role_keywords_strong = ["software engineer", "backend", "platform"]
        role_keywords_medium = ["data engineer", "devops"]
        role_keywords_weak = ["frontend", "mobile"]
        location_remote_enabled = True
        location_remote_weight = 1.0
        location_remote_tokens = ["remote", "work from home"]
        location_preferred = [
            {"name": "Kansas City", "weight": 1.0, "tokens": ["Kansas City", "Overland Park"]},
        ]
        skills_boost_each = 1.5
        skills_tokens = ["python", "docker", "kubernetes"]
        hard_exclude_tokens = ["phd required", "10+ years"]
    
    class MockCompanies:
        watchlist_boost = 12
        watchlist_names = ["Garmin", "WellSky"]
        blocklist_names = ["SpamCo"]
        blocklist_keywords = ["commission only"]
    
    ranking = MockRanking()
    companies = MockCompanies()


def create_test_job(
    title: str = "Software Engineer",
    company: str = "TestCo",
    location: str = "Remote",
    description: str = "",
    first_seen_at: datetime = None,
    remote_flag: bool = False,
) -> JobRecord:
    """Create a test job record."""
    return JobRecord(
        canonical_id="test-123",
        source="test",
        source_job_id="123",
        company=company,
        title=title,
        location_raw=location,
        location_norm=location.lower(),
        remote_flag=remote_flag,
        employment_type="unknown",
        posted_at=None,
        first_seen_at=first_seen_at or datetime.utcnow(),
        url="https://example.com/job/123",
        description_snippet=description,
        description_full=description,
    )


class TestSeniorityScoring:
    """Tests for seniority matching."""
    
    def test_intern_title_gets_full_seniority_score(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Software Engineer Intern")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Intern" in breakdown
        assert any("seniority:" in t for t in tags)
    
    def test_internship_title_gets_full_seniority_score(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Platform Engineering Internship")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Intern" in breakdown
    
    def test_new_grad_title_gets_seniority_score(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Software Engineer, New Grad")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Intern" in breakdown or "new grad" in breakdown.lower()
    
    def test_senior_title_gets_penalty(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Senior Software Engineer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "-Senior" in breakdown
        assert any("senior" in t for t in tags)
    
    def test_staff_title_gets_penalty(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Staff Software Engineer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "-Senior" in breakdown


class TestRoleMatching:
    """Tests for role keyword matching."""
    
    def test_strong_role_match_in_title(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Backend Software Engineer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Role" in breakdown
        assert any("role:" in t for t in tags)
    
    def test_platform_role_match(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Platform Engineer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Role" in breakdown
        assert any("platform" in t.lower() for t in tags)
    
    def test_medium_role_match(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="DevOps Engineer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Role" in breakdown
    
    def test_weak_role_match(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Frontend Developer")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "~Role" in breakdown or "+Role" in breakdown


class TestLocationScoring:
    """Tests for location matching."""
    
    def test_preferred_location_match(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", location="Overland Park, KS")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Loc" in breakdown
        assert any("location:" in t for t in tags)
    
    def test_remote_job_gets_bonus(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", location="Remote - US", remote_flag=True)
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Remote" in breakdown
        assert "remote" in tags


class TestWatchlistAndBlocklist:
    """Tests for company filtering."""
    
    def test_watchlist_company_gets_boost(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", company="Garmin")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+Watchlist" in breakdown
        assert "watchlist" in tags
    
    def test_blocklist_company_excluded(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", company="SpamCo")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert score == 0
        assert "BLOCKED" in breakdown
    
    def test_blocklist_keyword_excluded(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", description="This is a commission only role")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert score == 0
        assert "BLOCKED" in breakdown


class TestHardExcludes:
    """Tests for hard exclude patterns."""
    
    def test_phd_required_excluded(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", description="PhD required for this position")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert score == 0
        assert "EXCLUDED" in breakdown
    
    def test_ten_plus_years_excluded(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(title="Engineer", description="Must have 10+ years experience")
        
        score, breakdown, tags = engine.score_job(job)
        
        assert score == 0
        assert "EXCLUDED" in breakdown


class TestRecencyScoring:
    """Tests for recency decay."""
    
    def test_new_job_gets_full_recency(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(first_seen_at=datetime.utcnow())
        
        score, breakdown, tags = engine.score_job(job)
        
        assert "+New" in breakdown
    
    def test_old_job_lower_recency(self):
        engine = ScoringEngine(MockConfig())
        old_time = datetime.utcnow() - timedelta(days=10)
        job = create_test_job(first_seen_at=old_time)
        
        score, breakdown, tags = engine.score_job(job)
        
        # Old job shouldn't have +New in breakdown
        assert "+New" not in breakdown or "10d" in breakdown


class TestImmediateAlerts:
    """Tests for immediate alert triggering."""
    
    def test_high_score_triggers_alert(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job()
        job.score = 92
        
        should_alert = engine.should_send_immediate_alert(job)
        
        assert should_alert is True
    
    def test_low_score_no_alert(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job()
        job.score = 50
        
        should_alert = engine.should_send_immediate_alert(job)
        
        assert should_alert is False
    
    def test_watchlist_triggers_alert_regardless_of_score(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(company="Garmin")
        job.score = 50  # Low score
        
        should_alert = engine.should_send_immediate_alert(job)
        
        assert should_alert is True


class TestScoreBreakdown:
    """Tests for score breakdown formatting."""
    
    def test_breakdown_includes_score(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job()
        
        score, breakdown, tags = engine.score_job(job)
        
        assert f"Score {score}" in breakdown
    
    def test_breakdown_is_readable(self):
        engine = ScoringEngine(MockConfig())
        job = create_test_job(
            title="Backend Engineer Intern",
            company="Garmin",
            location="Remote - Overland Park, KS",
            remote_flag=True,
        )
        
        score, breakdown, tags = engine.score_job(job)
        
        # Should contain multiple readable components
        assert "+" in breakdown
        assert len(breakdown) > 20


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
