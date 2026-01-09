"""
SQLite storage layer for Job Radar.

Provides persistence for jobs, source records, alerts, and run logs.
"""

import sqlite3
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple
import json

from .models import JobRecord, PollResult, HealthStatus
from .config import get_config

logger = logging.getLogger(__name__)

# SQL for creating tables
CREATE_TABLES_SQL = """
-- Canonical job records
CREATE TABLE IF NOT EXISTS jobs (
    canonical_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_job_id TEXT NOT NULL,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location_raw TEXT,
    location_norm TEXT,
    remote_flag INTEGER DEFAULT 0,
    employment_type TEXT DEFAULT 'unknown',
    posted_at TEXT,
    first_seen_at TEXT NOT NULL,
    url TEXT NOT NULL,
    description_snippet TEXT,
    description_full TEXT,
    tags TEXT,  -- JSON array
    all_sources TEXT,  -- JSON array
    score REAL DEFAULT 0,
    score_breakdown TEXT,
    is_new INTEGER DEFAULT 1,
    alert_sent INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Index for source-based lookups
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source, source_job_id);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_jobs_first_seen ON jobs(first_seen_at);
CREATE INDEX IF NOT EXISTS idx_jobs_is_new ON jobs(is_new);

-- Source-specific job records (for tracking per-source info)
CREATE TABLE IF NOT EXISTS job_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id TEXT NOT NULL,
    source TEXT NOT NULL,
    source_job_id TEXT NOT NULL,
    source_url TEXT,
    raw_data TEXT,  -- JSON of original API response
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    FOREIGN KEY (canonical_id) REFERENCES jobs(canonical_id),
    UNIQUE(source, source_job_id)
);

CREATE INDEX IF NOT EXISTS idx_job_sources_canonical ON job_sources(canonical_id);

-- Track which alerts have been sent
CREATE TABLE IF NOT EXISTS alerts_sent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    email_type TEXT NOT NULL,  -- 'immediate' or 'digest'
    sent_at TEXT NOT NULL,
    recipient TEXT,
    FOREIGN KEY (job_id) REFERENCES jobs(canonical_id)
);

CREATE INDEX IF NOT EXISTS idx_alerts_job ON alerts_sent(job_id);

-- Poll run logs
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    run_at TEXT NOT NULL,
    success INTEGER NOT NULL,
    jobs_found INTEGER DEFAULT 0,
    new_jobs INTEGER DEFAULT 0,
    duration_seconds REAL DEFAULT 0,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_source ON runs(source_name);
CREATE INDEX IF NOT EXISTS idx_runs_time ON runs(run_at);

-- Error logs
CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name TEXT,
    error_type TEXT NOT NULL,
    message TEXT NOT NULL,
    stack_trace TEXT,
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_errors_time ON errors(timestamp);

-- Health status per source
CREATE TABLE IF NOT EXISTS health_status (
    source_name TEXT PRIMARY KEY,
    consecutive_failures INTEGER DEFAULT 0,
    last_success TEXT,
    last_failure TEXT,
    last_error TEXT,
    last_job_count INTEGER DEFAULT 0,
    warning_sent INTEGER DEFAULT 0,
    alert_sent INTEGER DEFAULT 0
);

-- Digest tracking
CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_name TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    job_count INTEGER DEFAULT 0,
    top_job_ids TEXT  -- JSON array of top N job IDs
);

CREATE INDEX IF NOT EXISTS idx_digests_time ON digests(sent_at);
"""


class Storage:
    """SQLite storage manager for Job Radar."""
    
    def __init__(self, db_path: Optional[Path] = None):
        if db_path is None:
            config = get_config()
            db_path = config.sqlite_path
        
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        self._conn: Optional[sqlite3.Connection] = None
        self._init_db()
    
    def _get_conn(self) -> sqlite3.Connection:
        """Get database connection, creating if needed."""
        if self._conn is None:
            self._conn = sqlite3.connect(
                str(self.db_path),
                detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES
            )
            self._conn.row_factory = sqlite3.Row
        return self._conn
    
    def _init_db(self) -> None:
        """Initialize database tables."""
        conn = self._get_conn()
        conn.executescript(CREATE_TABLES_SQL)
        conn.commit()
        logger.info(f"Database initialized at {self.db_path}")
    
    def close(self) -> None:
        """Close database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
    
    # -------------------------------------------------------------------------
    # Job operations
    # -------------------------------------------------------------------------
    
    def insert_job(self, job: JobRecord) -> bool:
        """
        Insert a new job or update if exists.
        
        Returns True if this was a new insert, False if updated.
        """
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Check if exists
        cursor.execute(
            "SELECT canonical_id FROM jobs WHERE source = ? AND source_job_id = ?",
            (job.source, job.source_job_id)
        )
        existing = cursor.fetchone()
        
        now = datetime.utcnow().isoformat()
        data = job.to_dict()
        
        if existing:
            # Update
            cursor.execute("""
                UPDATE jobs SET
                    company = ?, title = ?, location_raw = ?, location_norm = ?,
                    remote_flag = ?, employment_type = ?, posted_at = ?,
                    url = ?, description_snippet = ?, description_full = ?,
                    tags = ?, all_sources = ?, score = ?, score_breakdown = ?,
                    updated_at = ?
                WHERE canonical_id = ?
            """, (
                data["company"], data["title"], data["location_raw"], data["location_norm"],
                data["remote_flag"], data["employment_type"], data["posted_at"],
                data["url"], data["description_snippet"], data["description_full"],
                data["tags"], data["all_sources"], data["score"], data["score_breakdown"],
                now, existing["canonical_id"]
            ))
            conn.commit()
            return False
        else:
            # Insert
            cursor.execute("""
                INSERT INTO jobs (
                    canonical_id, source, source_job_id, company, title,
                    location_raw, location_norm, remote_flag, employment_type,
                    posted_at, first_seen_at, url, description_snippet, description_full,
                    tags, all_sources, score, score_breakdown, is_new, alert_sent,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data["canonical_id"], data["source"], data["source_job_id"],
                data["company"], data["title"], data["location_raw"], data["location_norm"],
                1 if data["remote_flag"] else 0, data["employment_type"],
                data["posted_at"], data["first_seen_at"], data["url"],
                data["description_snippet"], data["description_full"],
                data["tags"], data["all_sources"], data["score"], data["score_breakdown"],
                1 if data["is_new"] else 0, 1 if data["alert_sent"] else 0,
                now, now
            ))
            conn.commit()
            return True
    
    def get_job_by_source(self, source: str, source_job_id: str) -> Optional[JobRecord]:
        """Get a job by its source and source_job_id."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM jobs WHERE source = ? AND source_job_id = ?",
            (source, source_job_id)
        )
        row = cursor.fetchone()
        if row:
            return JobRecord.from_dict(dict(row))
        return None
    
    def get_job_by_id(self, canonical_id: str) -> Optional[JobRecord]:
        """Get a job by its canonical ID."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM jobs WHERE canonical_id = ?", (canonical_id,))
        row = cursor.fetchone()
        if row:
            return JobRecord.from_dict(dict(row))
        return None
    
    def get_all_jobs(self, max_age_days: Optional[int] = None) -> List[JobRecord]:
        """Get all jobs, optionally filtered by age."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        if max_age_days:
            cutoff = (datetime.utcnow() - timedelta(days=max_age_days)).isoformat()
            cursor.execute(
                "SELECT * FROM jobs WHERE first_seen_at >= ? ORDER BY first_seen_at DESC",
                (cutoff,)
            )
        else:
            cursor.execute("SELECT * FROM jobs ORDER BY first_seen_at DESC")
        
        return [JobRecord.from_dict(dict(row)) for row in cursor.fetchall()]
    
    def get_new_jobs(self) -> List[JobRecord]:
        """Get all jobs marked as new (not yet included in a digest)."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM jobs WHERE is_new = 1 ORDER BY score DESC, first_seen_at DESC"
        )
        return [JobRecord.from_dict(dict(row)) for row in cursor.fetchall()]
    
    def get_jobs_for_digest(self, max_age_days: int = 21) -> List[JobRecord]:
        """Get jobs for digest email, sorted by score."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cutoff = (datetime.utcnow() - timedelta(days=max_age_days)).isoformat()
        cursor.execute("""
            SELECT * FROM jobs 
            WHERE first_seen_at >= ?
            ORDER BY score DESC, first_seen_at DESC
        """, (cutoff,))
        return [JobRecord.from_dict(dict(row)) for row in cursor.fetchall()]
    
    def mark_jobs_digested(self, job_ids: List[str]) -> None:
        """Mark jobs as no longer new after sending digest."""
        conn = self._get_conn()
        cursor = conn.cursor()
        placeholders = ",".join("?" * len(job_ids))
        cursor.execute(
            f"UPDATE jobs SET is_new = 0 WHERE canonical_id IN ({placeholders})",
            job_ids
        )
        conn.commit()
    
    def mark_alert_sent(self, job_id: str, email_type: str, recipient: str = "") -> None:
        """Record that an alert was sent for a job."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Update job
        cursor.execute(
            "UPDATE jobs SET alert_sent = 1 WHERE canonical_id = ?",
            (job_id,)
        )
        
        # Log alert
        cursor.execute(
            "INSERT INTO alerts_sent (job_id, email_type, sent_at, recipient) VALUES (?, ?, ?, ?)",
            (job_id, email_type, datetime.utcnow().isoformat(), recipient)
        )
        conn.commit()
    
    def update_job_score(self, job_id: str, score: float, breakdown: str) -> None:
        """Update a job's score and breakdown."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE jobs SET score = ?, score_breakdown = ?, updated_at = ? WHERE canonical_id = ?",
            (score, breakdown, datetime.utcnow().isoformat(), job_id)
        )
        conn.commit()
    
    # -------------------------------------------------------------------------
    # Run logging
    # -------------------------------------------------------------------------
    
    def log_run(self, result: PollResult) -> None:
        """Log a poll run result."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO runs (source_name, source_type, run_at, success, jobs_found, new_jobs, duration_seconds, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            result.source_name, result.source_type, result.timestamp.isoformat(),
            1 if result.success else 0, result.jobs_found, result.new_jobs,
            result.duration_seconds, result.error_message
        ))
        conn.commit()
    
    def get_recent_runs(self, source_name: Optional[str] = None, limit: int = 100) -> List[dict]:
        """Get recent poll runs."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        if source_name:
            cursor.execute(
                "SELECT * FROM runs WHERE source_name = ? ORDER BY run_at DESC LIMIT ?",
                (source_name, limit)
            )
        else:
            cursor.execute(
                "SELECT * FROM runs ORDER BY run_at DESC LIMIT ?",
                (limit,)
            )
        
        return [dict(row) for row in cursor.fetchall()]
    
    # -------------------------------------------------------------------------
    # Error logging
    # -------------------------------------------------------------------------
    
    def log_error(self, source_name: Optional[str], error_type: str, message: str, stack_trace: str = "") -> None:
        """Log an error."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO errors (source_name, error_type, message, stack_trace, timestamp)
            VALUES (?, ?, ?, ?, ?)
        """, (source_name, error_type, message, stack_trace, datetime.utcnow().isoformat()))
        conn.commit()
    
    # -------------------------------------------------------------------------
    # Health status
    # -------------------------------------------------------------------------
    
    def get_health_status(self, source_name: str) -> HealthStatus:
        """Get health status for a source."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM health_status WHERE source_name = ?", (source_name,))
        row = cursor.fetchone()
        
        if row:
            data = dict(row)
            return HealthStatus(
                source_name=source_name,
                consecutive_failures=data.get("consecutive_failures", 0),
                last_success=datetime.fromisoformat(data["last_success"]) if data.get("last_success") else None,
                last_failure=datetime.fromisoformat(data["last_failure"]) if data.get("last_failure") else None,
                last_error=data.get("last_error"),
                last_job_count=data.get("last_job_count", 0),
                warning_sent=bool(data.get("warning_sent", 0)),
                alert_sent=bool(data.get("alert_sent", 0)),
            )
        return HealthStatus(source_name=source_name)
    
    def update_health_status(self, status: HealthStatus) -> None:
        """Update health status for a source."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO health_status 
            (source_name, consecutive_failures, last_success, last_failure, last_error, 
             last_job_count, warning_sent, alert_sent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            status.source_name,
            status.consecutive_failures,
            status.last_success.isoformat() if status.last_success else None,
            status.last_failure.isoformat() if status.last_failure else None,
            status.last_error,
            status.last_job_count,
            1 if status.warning_sent else 0,
            1 if status.alert_sent else 0,
        ))
        conn.commit()
    
    # -------------------------------------------------------------------------
    # Digest tracking
    # -------------------------------------------------------------------------
    
    def log_digest(self, digest_name: str, job_count: int, top_job_ids: List[str]) -> None:
        """Log that a digest was sent."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO digests (digest_name, sent_at, job_count, top_job_ids)
            VALUES (?, ?, ?, ?)
        """, (digest_name, datetime.utcnow().isoformat(), job_count, json.dumps(top_job_ids)))
        conn.commit()
    
    def get_last_digest(self, digest_name: Optional[str] = None) -> Optional[dict]:
        """Get the most recent digest record."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        if digest_name:
            cursor.execute(
                "SELECT * FROM digests WHERE digest_name = ? ORDER BY sent_at DESC LIMIT 1",
                (digest_name,)
            )
        else:
            cursor.execute("SELECT * FROM digests ORDER BY sent_at DESC LIMIT 1")
        
        row = cursor.fetchone()
        return dict(row) if row else None
    
    # -------------------------------------------------------------------------
    # Cleanup
    # -------------------------------------------------------------------------
    
    def cleanup_old_data(self, keep_jobs_days: int = 60, keep_logs_days: int = 30) -> Tuple[int, int, int]:
        """Clean up old data based on retention policy."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        jobs_cutoff = (datetime.utcnow() - timedelta(days=keep_jobs_days)).isoformat()
        logs_cutoff = (datetime.utcnow() - timedelta(days=keep_logs_days)).isoformat()
        
        # Delete old jobs
        cursor.execute("DELETE FROM jobs WHERE first_seen_at < ?", (jobs_cutoff,))
        deleted_jobs = cursor.rowcount
        
        # Delete old runs
        cursor.execute("DELETE FROM runs WHERE run_at < ?", (logs_cutoff,))
        deleted_runs = cursor.rowcount
        
        # Delete old errors
        cursor.execute("DELETE FROM errors WHERE timestamp < ?", (logs_cutoff,))
        deleted_errors = cursor.rowcount
        
        conn.commit()
        logger.info(f"Cleanup: deleted {deleted_jobs} jobs, {deleted_runs} runs, {deleted_errors} errors")
        return deleted_jobs, deleted_runs, deleted_errors


# Global storage instance (lazy-loaded)
_storage: Optional[Storage] = None


def get_storage() -> Storage:
    """Get the global storage instance."""
    global _storage
    if _storage is None:
        _storage = Storage()
    return _storage
