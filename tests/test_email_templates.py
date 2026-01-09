"""
Unit tests for email template generation.
"""

import pytest
from datetime import datetime, timedelta

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import JobRecord
from src.email_templates import (
    generate_action_advice,
    format_time_ago,
    generate_digest_html,
    generate_digest_text,
    generate_alert_html,
    generate_alert_text,
)


def create_job(
    title: str = "Software Engineer",
    company: str = "TestCo",
    location: str = "Remote",
    score: float = 75.0,
    score_breakdown: str = "Score 75: +Role(backend)",
    tags: list = None,
    remote_flag: bool = False,
    first_seen_at: datetime = None,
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
        description_snippet="A great job opportunity",
        score=score,
        score_breakdown=score_breakdown,
        tags=tags or [],
    )


class TestFormatTimeAgo:
    """Tests for time formatting."""
    
    def test_just_now(self):
        result = format_time_ago(datetime.utcnow())
        assert result == "Just now"
    
    def test_minutes_ago(self):
        time = datetime.utcnow() - timedelta(minutes=30)
        result = format_time_ago(time)
        assert "30m ago" in result
    
    def test_hours_ago(self):
        time = datetime.utcnow() - timedelta(hours=5)
        result = format_time_ago(time)
        assert "5h ago" in result
    
    def test_days_ago(self):
        time = datetime.utcnow() - timedelta(days=3)
        result = format_time_ago(time)
        assert "3d ago" in result
    
    def test_none_returns_unknown(self):
        result = format_time_ago(None)
        assert result == "Unknown"


class TestActionAdvice:
    """Tests for action advice generation."""
    
    def test_basic_advice(self):
        job = create_job()
        advice = generate_action_advice(job)
        
        assert "Apply now" in advice
    
    def test_watchlist_advice(self):
        job = create_job(tags=["watchlist"])
        advice = generate_action_advice(job)
        
        assert "company" in advice.lower() or "interest" in advice.lower()
    
    def test_role_keyword_advice(self):
        job = create_job(tags=["role:backend"])
        advice = generate_action_advice(job)
        
        assert "backend" in advice.lower()


class TestDigestHtml:
    """Tests for digest HTML generation."""
    
    def test_contains_top_jobs_header(self):
        jobs = [create_job() for _ in range(3)]
        html = generate_digest_html(jobs, "morning", top_n=3)
        
        assert "Top 3" in html or "Action Queue" in html
    
    def test_contains_job_titles(self):
        jobs = [
            create_job(title="Backend Engineer"),
            create_job(title="Platform Engineer"),
        ]
        html = generate_digest_html(jobs, "morning", top_n=2)
        
        assert "Backend Engineer" in html
        assert "Platform Engineer" in html
    
    def test_contains_company_names(self):
        jobs = [create_job(company="Garmin")]
        html = generate_digest_html(jobs, "morning", top_n=1)
        
        assert "Garmin" in html
    
    def test_contains_scores(self):
        jobs = [create_job(score=85.5)]
        html = generate_digest_html(jobs, "morning", top_n=1)
        
        assert "85" in html or "86" in html  # Rounded
    
    def test_contains_apply_links(self):
        jobs = [create_job()]
        html = generate_digest_html(jobs, "morning", top_n=1)
        
        assert "Apply" in html
        assert "https://example.com" in html
    
    def test_includes_next_section_when_enabled(self):
        jobs = [create_job() for _ in range(10)]
        html = generate_digest_html(jobs, "morning", top_n=3, next_n=5, include_next=True)
        
        assert "Next" in html or "table" in html.lower()
    
    def test_excludes_next_section_when_disabled(self):
        jobs = [create_job(title=f"Job {i}") for i in range(10)]
        html = generate_digest_html(jobs, "morning", top_n=3, next_n=5, include_next=False)
        
        # Should only have 3 detailed job cards in TOP section, not next 5
        # Check that we don't have a "Next" section header
        assert "Next 5" not in html and "Next 7" not in html
    
    def test_shows_health_section(self):
        jobs = [create_job()]
        html = generate_digest_html(jobs, "morning", top_n=1, new_jobs_count=5)
        
        assert "Health" in html or "health" in html
        assert "5" in html  # new jobs count
    
    def test_shows_failures_in_health(self):
        jobs = [create_job()]
        failures = [("Greenhouse", "Connection timeout")]
        html = generate_digest_html(jobs, "morning", top_n=1, failures=failures)
        
        assert "Greenhouse" in html
        assert "timeout" in html.lower() or "failure" in html.lower()
    
    def test_shows_remote_badge(self):
        jobs = [create_job(remote_flag=True)]
        html = generate_digest_html(jobs, "morning", top_n=1)
        
        assert "🌐" in html or "Remote" in html
    
    def test_shows_watchlist_badge(self):
        jobs = [create_job(tags=["watchlist"])]
        html = generate_digest_html(jobs, "morning", top_n=1)
        
        assert "⭐" in html or "Watchlist" in html


class TestDigestText:
    """Tests for digest plaintext generation."""
    
    def test_contains_job_titles(self):
        jobs = [create_job(title="Backend Engineer")]
        text = generate_digest_text(jobs, "morning", top_n=1)
        
        assert "Backend Engineer" in text
    
    def test_contains_scores(self):
        jobs = [create_job(score_breakdown="Score 85: +Role")]
        text = generate_digest_text(jobs, "morning", top_n=1)
        
        assert "Score 85" in text or "85" in text
    
    def test_contains_urls(self):
        jobs = [create_job()]
        text = generate_digest_text(jobs, "morning", top_n=1)
        
        assert "https://example.com" in text


class TestAlertHtml:
    """Tests for immediate alert HTML generation."""
    
    def test_contains_job_title(self):
        job = create_job(title="Platform Engineer Intern")
        html = generate_alert_html(job)
        
        assert "Platform Engineer Intern" in html
    
    def test_contains_company(self):
        job = create_job(company="WellSky")
        html = generate_alert_html(job)
        
        assert "WellSky" in html
    
    def test_contains_score(self):
        job = create_job(score=92)
        html = generate_alert_html(job)
        
        assert "92" in html
    
    def test_contains_apply_button(self):
        job = create_job()
        html = generate_alert_html(job)
        
        assert "Apply" in html
        assert "href=" in html


class TestAlertText:
    """Tests for immediate alert plaintext generation."""
    
    def test_contains_job_details(self):
        job = create_job(title="Intern", company="Garmin", score=95)
        text = generate_alert_text(job)
        
        assert "Intern" in text
        assert "Garmin" in text
        assert "95" in text
    
    def test_shows_watchlist_tag(self):
        job = create_job(tags=["watchlist"])
        text = generate_alert_text(job)
        
        assert "WATCHLIST" in text
    
    def test_shows_remote_tag(self):
        job = create_job(remote_flag=True)
        text = generate_alert_text(job)
        
        assert "REMOTE" in text


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
