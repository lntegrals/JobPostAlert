"""
Configuration loader for Job Radar.

Loads config.yaml and resolves environment variable references.
"""

import os
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field

import yaml

logger = logging.getLogger(__name__)


def _resolve_env_value(config: Dict[str, Any], key: str) -> Optional[str]:
    """Resolve a config key that may be an env var reference."""
    if key.endswith("_env"):
        env_var = config.get(key)
        if env_var:
            return os.getenv(env_var)
    return config.get(key)


@dataclass
class SmtpConfig:
    host: str
    port: int
    starttls: bool
    username: Optional[str]
    password: Optional[str]
    from_name: str
    from_email: Optional[str]
    to_emails: List[str]


@dataclass
class EmailConfig:
    provider: str
    smtp: SmtpConfig
    digest_subject_template: str
    alert_subject_template: str


@dataclass
class ScheduleConfig:
    polling_default_minutes: int
    digests: List[Dict[str, str]]
    reconciliation_time: str


@dataclass
class OutputConfig:
    include_next_section: bool
    include_csv: bool
    include_html: bool
    save_reports: bool
    make_latest_copy: bool
    top_n: int
    next_n: int
    include_full_list_in_body: bool


@dataclass
class RankingConfig:
    immediate_alerts_enabled: bool
    immediate_alerts_min_score: int
    immediate_alerts_watchlist_override: bool
    recency_half_life_hours: int
    recency_max_age_days: int
    weights: Dict[str, int]
    seniority_include_tokens: List[str]
    seniority_exclude_tokens: List[str]
    role_keywords_strong: List[str]
    role_keywords_medium: List[str]
    role_keywords_weak: List[str]
    location_remote_enabled: bool
    location_remote_weight: float
    location_remote_tokens: List[str]
    location_preferred: List[Dict[str, Any]]
    skills_boost_each: float
    skills_tokens: List[str]
    hard_exclude_tokens: List[str]


@dataclass
class CompaniesConfig:
    watchlist_boost: int
    watchlist_names: List[str]
    blocklist_names: List[str]
    blocklist_keywords: List[str]


@dataclass
class SourceConfig:
    type: str
    enabled: bool
    poll_minutes: int
    config: Dict[str, Any]  # Type-specific configuration


@dataclass
class ReliabilityConfig:
    http_timeout_seconds: int
    http_retries: int
    http_backoff_seconds: int
    http_user_agent: str
    health_alerts_enabled: bool
    warn_after_consecutive_failures: int
    alert_after_consecutive_failures: int
    zero_results_is_suspicious: bool
    dedup_strategy: str
    dedup_fingerprint_fields: List[str]
    retention_keep_jobs_days: int
    retention_keep_logs_days: int


@dataclass
class AppConfig:
    name: str
    timezone: str
    reports_dir: Path
    data_dir: Path
    sqlite_path: Path
    log_path: Path
    
    email: EmailConfig
    schedule: ScheduleConfig
    output: OutputConfig
    ranking: RankingConfig
    companies: CompaniesConfig
    sources: List[SourceConfig]
    reliability: ReliabilityConfig


def load_config(config_path: Optional[Path] = None) -> AppConfig:
    """Load and parse configuration from YAML file."""
    if config_path is None:
        # Look in standard locations
        candidates = [
            Path("config/config.yaml"),
            Path("config.yaml"),
            Path(__file__).parent.parent / "config" / "config.yaml",
        ]
        for candidate in candidates:
            if candidate.exists():
                config_path = candidate
                break
        else:
            raise FileNotFoundError(
                "No config.yaml found. Copy config/config.yaml.example to config/config.yaml"
            )
    
    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    
    # Parse app section
    app_raw = raw.get("app", {})
    base_dir = config_path.parent.parent
    
    # Parse email section
    email_raw = raw.get("email", {})
    smtp_raw = email_raw.get("smtp", {})
    smtp_config = SmtpConfig(
        host=smtp_raw.get("host", "smtp.gmail.com"),
        port=smtp_raw.get("port", 587),
        starttls=smtp_raw.get("starttls", True),
        username=_resolve_env_value(smtp_raw, "username_env"),
        password=_resolve_env_value(smtp_raw, "app_password_env"),
        from_name=smtp_raw.get("from_name", "Job Radar"),
        from_email=_resolve_env_value(smtp_raw, "from_email_env"),
        to_emails=smtp_raw.get("to_emails", []),
    )
    email_config = EmailConfig(
        provider=email_raw.get("provider", "smtp"),
        smtp=smtp_config,
        digest_subject_template=email_raw.get("subjects", {}).get(
            "digest", "Job Radar — {digest_name} — {date} — Top {top_n}"
        ),
        alert_subject_template=email_raw.get("subjects", {}).get(
            "alert", "NEW JOB: {title} @ {company} — {score}/100"
        ),
    )
    
    # Parse schedule section
    schedule_raw = raw.get("schedule", {})
    schedule_config = ScheduleConfig(
        polling_default_minutes=schedule_raw.get("polling", {}).get("default_minutes", 15),
        digests=schedule_raw.get("digests", []),
        reconciliation_time=schedule_raw.get("reconciliation", {}).get("time_local", "01:30"),
    )
    
    # Parse output section
    output_raw = raw.get("output", {})
    output_config = OutputConfig(
        include_next_section=output_raw.get("email_body", {}).get("include_next_section", True),
        include_csv=output_raw.get("attachments", {}).get("include_csv", True),
        include_html=output_raw.get("attachments", {}).get("include_html", True),
        save_reports=output_raw.get("save_reports", {}).get("enabled", True),
        make_latest_copy=output_raw.get("save_reports", {}).get("make_latest_copy", True),
        top_n=output_raw.get("email_limits", {}).get("top_n", 5),
        next_n=output_raw.get("email_limits", {}).get("next_n", 20),
        include_full_list_in_body=output_raw.get("email_limits", {}).get("include_full_list_in_body", False),
    )
    
    # Parse ranking section
    ranking_raw = raw.get("ranking", {})
    immediate_raw = ranking_raw.get("immediate_alerts", {})
    recency_raw = ranking_raw.get("recency", {})
    seniority_raw = ranking_raw.get("seniority", {})
    role_raw = ranking_raw.get("role_keywords", {})
    location_raw = ranking_raw.get("location_preferences", {})
    skills_raw = ranking_raw.get("skills_keywords", {})
    hard_excludes_raw = ranking_raw.get("hard_excludes", {})
    
    ranking_config = RankingConfig(
        immediate_alerts_enabled=immediate_raw.get("enabled", True),
        immediate_alerts_min_score=immediate_raw.get("min_score", 88),
        immediate_alerts_watchlist_override=immediate_raw.get("watchlist_override", True),
        recency_half_life_hours=recency_raw.get("half_life_hours", 36),
        recency_max_age_days=recency_raw.get("max_age_days", 21),
        weights=ranking_raw.get("weights", {}),
        seniority_include_tokens=seniority_raw.get("include_tokens", []),
        seniority_exclude_tokens=seniority_raw.get("exclude_title_tokens", []),
        role_keywords_strong=role_raw.get("strong", []),
        role_keywords_medium=role_raw.get("medium", []),
        role_keywords_weak=role_raw.get("weak", []),
        location_remote_enabled=location_raw.get("remote", {}).get("enabled", True),
        location_remote_weight=location_raw.get("remote", {}).get("weight", 1.0),
        location_remote_tokens=location_raw.get("remote", {}).get("tokens", []),
        location_preferred=location_raw.get("preferred", []),
        skills_boost_each=skills_raw.get("boost_each", 1.5),
        skills_tokens=skills_raw.get("tokens", []),
        hard_exclude_tokens=hard_excludes_raw.get("anywhere_tokens", []),
    )
    
    # Parse companies section
    companies_raw = raw.get("companies", {})
    watchlist_raw = companies_raw.get("watchlist", {})
    blocklist_raw = companies_raw.get("blocklist", {})
    companies_config = CompaniesConfig(
        watchlist_boost=watchlist_raw.get("boost", 12),
        watchlist_names=watchlist_raw.get("names", []),
        blocklist_names=blocklist_raw.get("names", []),
        blocklist_keywords=blocklist_raw.get("keywords", []),
    )
    
    # Parse sources section
    sources_raw = raw.get("sources", [])
    sources = []
    for source in sources_raw:
        source_type = source.get("type", "unknown")
        sources.append(SourceConfig(
            type=source_type,
            enabled=source.get("enabled", False),
            poll_minutes=source.get("poll_minutes", 15),
            config=source,  # Pass full config for type-specific parsing
        ))
    
    # Parse reliability section
    reliability_raw = raw.get("reliability", {})
    http_raw = reliability_raw.get("http", {})
    health_raw = reliability_raw.get("health_alerts", {})
    dedup_raw = reliability_raw.get("dedup", {})
    retention_raw = reliability_raw.get("retention", {})
    
    reliability_config = ReliabilityConfig(
        http_timeout_seconds=http_raw.get("timeout_seconds", 15),
        http_retries=http_raw.get("retries", 3),
        http_backoff_seconds=http_raw.get("backoff_seconds", 2),
        http_user_agent=http_raw.get("user_agent", "JobRadar/1.0 (personal use)"),
        health_alerts_enabled=health_raw.get("enabled", True),
        warn_after_consecutive_failures=health_raw.get("warn_after_consecutive_failures", 2),
        alert_after_consecutive_failures=health_raw.get("alert_after_consecutive_failures", 4),
        zero_results_is_suspicious=health_raw.get("zero_results_is_suspicious", True),
        dedup_strategy=dedup_raw.get("strategy", "id_then_fingerprint"),
        dedup_fingerprint_fields=dedup_raw.get("fingerprint_fields", ["company", "title", "location_norm"]),
        retention_keep_jobs_days=retention_raw.get("keep_jobs_days", 60),
        retention_keep_logs_days=retention_raw.get("keep_logs_days", 30),
    )
    
    return AppConfig(
        name=app_raw.get("name", "Job Radar"),
        timezone=app_raw.get("timezone", "America/Chicago"),
        reports_dir=base_dir / app_raw.get("reports_dir", "reports"),
        data_dir=base_dir / app_raw.get("data_dir", "data"),
        sqlite_path=base_dir / app_raw.get("sqlite_path", "data/job_radar.sqlite"),
        log_path=base_dir / app_raw.get("log_path", "logs/job_radar.log"),
        email=email_config,
        schedule=schedule_config,
        output=output_config,
        ranking=ranking_config,
        companies=companies_config,
        sources=sources,
        reliability=reliability_config,
    )


# Global config instance (lazy-loaded)
_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """Get the global config instance, loading it if necessary."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reload_config(config_path: Optional[Path] = None) -> AppConfig:
    """Reload configuration from disk."""
    global _config
    _config = load_config(config_path)
    return _config
