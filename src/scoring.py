"""
Scoring engine for Job Radar.

Implements a configurable scoring system with explainability.
Score components: seniority, role match, location, remote, recency, company priority.
"""

import math
import re
import logging
from datetime import datetime, timedelta
from typing import List, Tuple, Optional, Set

from .models import JobRecord
from .config import get_config, AppConfig

logger = logging.getLogger(__name__)


class ScoringEngine:
    """Configurable job scoring engine with explainability."""
    
    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or get_config()
        self.ranking = self.config.ranking
        self.companies = self.config.companies
        
        # Pre-compile patterns for efficiency
        self._compile_patterns()
    
    def _compile_patterns(self) -> None:
        """Compile regex patterns for matching."""
        # Seniority patterns
        self.seniority_include = [
            re.compile(r'\b' + re.escape(token) + r'\b', re.IGNORECASE)
            for token in self.ranking.seniority_include_tokens
        ]
        self.seniority_exclude = [
            re.compile(r'\b' + re.escape(token) + r'\b', re.IGNORECASE)
            for token in self.ranking.seniority_exclude_tokens
        ]
        
        # Role keywords
        self.role_strong = [
            re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in self.ranking.role_keywords_strong
        ]
        self.role_medium = [
            re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in self.ranking.role_keywords_medium
        ]
        self.role_weak = [
            re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in self.ranking.role_keywords_weak
        ]
        
        # Remote patterns
        self.remote_patterns = [
            re.compile(r'\b' + re.escape(token) + r'\b', re.IGNORECASE)
            for token in self.ranking.location_remote_tokens
        ]
        
        # Skills patterns
        self.skills_patterns = [
            re.compile(r'\b' + re.escape(skill) + r'\b', re.IGNORECASE)
            for skill in self.ranking.skills_tokens
        ]
        
        # Hard exclude patterns
        self.hard_exclude_patterns = [
            re.compile(r'\b' + re.escape(token) + r'\b', re.IGNORECASE)
            for token in self.ranking.hard_exclude_tokens
        ]
        
        # Watchlist/blocklist (normalized for case-insensitive matching)
        self.watchlist_names = set(
            name.lower() for name in self.companies.watchlist_names
        )
        self.blocklist_names = set(
            name.lower() for name in self.companies.blocklist_names
        )
        self.blocklist_keywords = [
            re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in self.companies.blocklist_keywords
        ]
    
    def score_job(self, job: JobRecord) -> Tuple[float, str, List[str]]:
        """
        Score a job and return (score, breakdown_string, matched_tags).
        
        Returns:
            - score: 0-100 score
            - breakdown: Human-readable explanation
            - tags: List of matched tags
        """
        weights = self.ranking.weights
        total_weight = sum(weights.values())
        
        components = {}
        explanations = []
        tags = []
        
        title_lower = job.title.lower()
        desc_lower = (job.description_snippet + " " + job.description_full).lower()
        combined = f"{title_lower} {desc_lower} {job.location_raw.lower()}"
        company_lower = job.company.lower()
        
        # Check hard excludes first
        for pattern in self.hard_exclude_patterns:
            if pattern.search(combined):
                return 0.0, "Score 0: EXCLUDED (hard filter)", ["excluded"]
        
        # Check blocklist
        if company_lower in self.blocklist_names:
            return 0.0, "Score 0: BLOCKED (company blocklist)", ["blocked"]
        
        for pattern in self.blocklist_keywords:
            if pattern.search(combined):
                return 0.0, "Score 0: BLOCKED (keyword blocklist)", ["blocked"]
        
        # 1. Seniority Match (0-1)
        seniority_score = 0.0
        has_intern_marker = False
        has_senior_marker = False
        
        for pattern in self.seniority_include:
            if pattern.search(title_lower):
                has_intern_marker = True
                match_text = pattern.pattern.replace(r'\b', '').replace('\\', '')
                explanations.append(f"+Intern({match_text})")
                tags.append(f"seniority:{match_text}")
                break
        
        for pattern in self.seniority_exclude:
            if pattern.search(title_lower):
                has_senior_marker = True
                break
        
        if has_intern_marker:
            seniority_score = 1.0
        elif has_senior_marker:
            seniority_score = 0.0
            explanations.append("-Senior")
            tags.append("seniority:senior")
        else:
            seniority_score = 0.5  # Unknown/neutral
        
        components["seniority_match"] = seniority_score
        
        # 2. Role Match (0-1)
        role_score = 0.0
        role_matched = None
        
        for pattern in self.role_strong:
            if pattern.search(title_lower) or pattern.search(desc_lower):
                role_score = 1.0
                role_matched = pattern.pattern.replace(r'\b', '').replace('\\', '')
                explanations.append(f"+Role({role_matched})")
                tags.append(f"role:{role_matched}")
                break
        
        if not role_matched:
            for pattern in self.role_medium:
                if pattern.search(title_lower) or pattern.search(desc_lower):
                    role_score = 0.7
                    role_matched = pattern.pattern.replace(r'\b', '').replace('\\', '')
                    explanations.append(f"+Role({role_matched})")
                    tags.append(f"role:{role_matched}")
                    break
        
        if not role_matched:
            for pattern in self.role_weak:
                if pattern.search(title_lower) or pattern.search(desc_lower):
                    role_score = 0.4
                    role_matched = pattern.pattern.replace(r'\b', '').replace('\\', '')
                    explanations.append(f"~Role({role_matched})")
                    tags.append(f"role:{role_matched}")
                    break
        
        components["role_match"] = role_score
        
        # 3. Location Match (0-1)
        location_score = 0.0
        location_lower = job.location_raw.lower()
        
        for pref in self.ranking.location_preferred:
            for token in pref.get("tokens", []):
                if token.lower() in location_lower:
                    loc_weight = pref.get("weight", 1.0)
                    if loc_weight > location_score:
                        location_score = loc_weight
                        explanations.append(f"+Loc({pref.get('name', token)})")
                        tags.append(f"location:{pref.get('name', token)}")
                    break
        
        components["location_match"] = location_score
        
        # 4. Remote Match (0-1)
        remote_score = 0.0
        if self.ranking.location_remote_enabled:
            if job.remote_flag:
                remote_score = self.ranking.location_remote_weight
                explanations.append("+Remote")
                tags.append("remote")
            else:
                for pattern in self.remote_patterns:
                    if pattern.search(combined):
                        remote_score = self.ranking.location_remote_weight
                        explanations.append("+Remote")
                        tags.append("remote")
                        break
        
        components["remote_match"] = remote_score
        
        # 5. Recency (0-1)
        recency_score = self._calculate_recency_score(job)
        if recency_score >= 0.8:
            age = self._get_job_age_str(job)
            explanations.append(f"+New({age})")
            tags.append(f"new:{age}")
        components["recency"] = recency_score
        
        # 6. Company Priority (0-1)
        company_score = 0.0
        if company_lower in self.watchlist_names:
            company_score = 1.0
            explanations.append("+Watchlist")
            tags.append("watchlist")
        
        components["company_priority"] = company_score
        
        # Calculate weighted score
        raw_score = 0.0
        for component, value in components.items():
            weight = weights.get(component, 0)
            raw_score += value * weight
        
        # Normalize to 0-100
        score = (raw_score / total_weight) * 100 if total_weight > 0 else 0
        
        # Add skills bonus (additive, capped)
        skills_bonus = self._calculate_skills_bonus(combined)
        if skills_bonus > 0:
            score = min(100, score + skills_bonus)
            explanations.append(f"+Skills({skills_bonus:.0f})")
        
        # Round score
        score = round(score, 1)
        
        # Build breakdown string
        breakdown = f"Score {score}: " + " ".join(explanations) if explanations else f"Score {score}"
        
        return score, breakdown, tags
    
    def _calculate_recency_score(self, job: JobRecord) -> float:
        """Calculate recency score using exponential decay."""
        # Use posted_at if available, otherwise first_seen_at
        reference_time = job.posted_at or job.first_seen_at
        if not reference_time:
            return 0.5  # Unknown age
        
        now = datetime.utcnow()
        age_hours = (now - reference_time).total_seconds() / 3600
        
        # Check max age
        max_age_hours = self.ranking.recency_max_age_days * 24
        if age_hours > max_age_hours:
            return 0.0
        
        # Exponential decay
        half_life = self.ranking.recency_half_life_hours
        decay = math.exp(-math.log(2) * age_hours / half_life)
        
        return max(0.0, min(1.0, decay))
    
    def _get_job_age_str(self, job: JobRecord) -> str:
        """Get human-readable job age string."""
        reference_time = job.posted_at or job.first_seen_at
        if not reference_time:
            return "?"
        
        now = datetime.utcnow()
        age = now - reference_time
        
        if age.total_seconds() < 3600:
            minutes = int(age.total_seconds() / 60)
            return f"{minutes}m"
        elif age.total_seconds() < 86400:
            hours = int(age.total_seconds() / 3600)
            return f"{hours}h"
        else:
            days = int(age.total_seconds() / 86400)
            return f"{days}d"
    
    def _calculate_skills_bonus(self, text: str) -> float:
        """Calculate bonus points for matched skills."""
        matches = 0
        for pattern in self.skills_patterns:
            if pattern.search(text):
                matches += 1
        
        bonus = matches * self.ranking.skills_boost_each
        return min(bonus, 10.0)  # Cap at 10 bonus points
    
    def rank_jobs(self, jobs: List[JobRecord]) -> List[JobRecord]:
        """Score and rank jobs, updating each job's score and breakdown."""
        for job in jobs:
            score, breakdown, tags = self.score_job(job)
            job.score = score
            job.score_breakdown = breakdown
            job.tags = tags
        
        # Sort by score descending, then by first_seen_at descending
        return sorted(
            jobs,
            key=lambda j: (j.score, j.first_seen_at.timestamp() if j.first_seen_at else 0),
            reverse=True
        )
    
    def should_send_immediate_alert(self, job: JobRecord) -> bool:
        """Check if a job should trigger an immediate alert."""
        if not self.ranking.immediate_alerts_enabled:
            return False
        
        # Watchlist override
        if self.ranking.immediate_alerts_watchlist_override:
            if job.company.lower() in self.watchlist_names:
                return True
        
        # Score threshold
        return job.score >= self.ranking.immediate_alerts_min_score


# Global instance
_engine: Optional[ScoringEngine] = None


def get_scoring_engine() -> ScoringEngine:
    """Get the global scoring engine instance."""
    global _engine
    if _engine is None:
        _engine = ScoringEngine()
    return _engine


def score_and_rank(jobs: List[JobRecord]) -> List[JobRecord]:
    """Convenience function to score and rank jobs."""
    return get_scoring_engine().rank_jobs(jobs)
