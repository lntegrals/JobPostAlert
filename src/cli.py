"""
CLI interface for Job Radar.

Provides commands for manual operation and testing.
"""

import argparse
import json
import sys
import logging
from datetime import datetime
from pathlib import Path

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


def setup_logging(verbose: bool = False) -> None:
    """Configure logging for CLI."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


def cmd_poll(args):
    """Run a poll cycle."""
    from src.orchestrator import get_orchestrator
    
    print("Running poll cycle...")
    orchestrator = get_orchestrator()
    result = orchestrator.run_poll_cycle()
    
    print(f"\nPoll Results:")
    print(f"  Sources polled: {result['sources_polled']}")
    print(f"  Successful: {result['sources_succeeded']}")
    print(f"  Total jobs found: {result['total_jobs_found']}")
    print(f"  New jobs: {result['new_jobs']}")
    print(f"  Alerts sent: {result['alerts_sent']}")
    print(f"  Duration: {result['duration_seconds']:.1f}s")
    
    if result['errors']:
        print("\n  Errors:")
        for error in result['errors']:
            print(f"    - {error['source']}: {error['error']}")
    
    if args.json:
        print("\nJSON:")
        print(json.dumps(result, indent=2))


def cmd_digest(args):
    """Send a digest email."""
    from src.orchestrator import get_orchestrator
    
    digest_name = args.name or "manual"
    print(f"Sending '{digest_name}' digest...")
    
    orchestrator = get_orchestrator()
    success, error = orchestrator.send_digest(digest_name)
    
    if success:
        print(f"[OK] Digest sent successfully")
    else:
        print(f"[FAIL] Failed to send digest: {error}")
        sys.exit(1)


def cmd_reconcile(args):
    """Run reconciliation."""
    from src.reconciliation import run_reconciliation
    
    print("Running reconciliation...")
    result = run_reconciliation()
    
    print(f"\nReconciliation Results:")
    print(f"  Sources checked: {result['sources_checked']}")
    print(f"  Late-caught jobs: {result['late_caught_count']}")
    print(f"  Duration: {result['duration_seconds']:.1f}s")
    
    if result['late_caught']:
        print("\n  Late-caught jobs:")
        for job in result['late_caught']:
            print(f"    - {job['title']} @ {job['company']}")
    
    if args.json:
        print("\nJSON:")
        print(json.dumps(result, indent=2))


def cmd_run(args):
    """Start the scheduler daemon."""
    from src.scheduler import run_scheduler
    
    print("Starting Job Radar scheduler...")
    print("Press Ctrl+C to stop\n")
    run_scheduler()


def cmd_status(args):
    """Show system status."""
    from src.storage import get_storage
    from src.health import get_health_monitor
    from src.config import get_config
    
    config = get_config()
    storage = get_storage()
    health = get_health_monitor()
    
    print("Job Radar Status")
    print("=" * 50)
    
    # Database stats
    all_jobs = storage.get_all_jobs()
    new_jobs = storage.get_new_jobs()
    recent_runs = storage.get_recent_runs(limit=10)
    last_digest = storage.get_last_digest()
    
    print(f"\nDatabase: {config.sqlite_path}")
    print(f"  Total jobs: {len(all_jobs)}")
    print(f"  New jobs (awaiting digest): {len(new_jobs)}")
    
    if last_digest:
        print(f"  Last digest: {last_digest.get('digest_name')} at {last_digest.get('sent_at')}")
    
    # Health status
    print("\nSource Health:")
    statuses = health.get_all_health_statuses()
    if statuses:
        for status in statuses:
            emoji = "[OK]" if status.is_healthy else "[FAIL]"
            print(f"  {emoji} {status.source_name}: ", end="")
            if status.consecutive_failures > 0:
                print(f"{status.consecutive_failures} failures", end="")
                if status.last_error:
                    print(f" ({status.last_error[:50]}...)" if len(status.last_error) > 50 else f" ({status.last_error})")
                else:
                    print()
            else:
                print(f"healthy (last: {status.last_job_count} jobs)")
    else:
        print("  No sources configured or polled yet")
    
    # Recent runs
    if recent_runs:
        print("\nRecent Runs:")
        for run in recent_runs[:5]:
            status = "[OK]" if run['success'] else "[FAIL]"
            print(f"  {status} {run['source_name']}: {run['jobs_found']} jobs at {run['run_at']}")
    
    # Top jobs preview
    if new_jobs:
        print("\nTop 5 New Jobs:")
        sorted_jobs = sorted(new_jobs, key=lambda j: j.score, reverse=True)[:5]
        for i, job in enumerate(sorted_jobs, 1):
            print(f"  {i}. {job.title} @ {job.company} — {job.score:.0f}")


def cmd_jobs(args):
    """List jobs in database."""
    from src.storage import get_storage
    from src.scoring import score_and_rank
    
    storage = get_storage()
    
    if args.new:
        jobs = storage.get_new_jobs()
        title = "New Jobs"
    else:
        jobs = storage.get_jobs_for_digest(max_age_days=args.days)
        title = f"Jobs (last {args.days} days)"
    
    # Re-rank
    jobs = score_and_rank(jobs)
    
    # Limit
    if args.limit:
        jobs = jobs[:args.limit]
    
    print(f"\n{title}: {len(jobs)} total")
    print("-" * 80)
    
    for i, job in enumerate(jobs, 1):
        print(f"\n{i}. {job.title}")
        print(f"   Company: {job.company}")
        print(f"   Location: {job.location_raw} {'[REMOTE]' if job.remote_flag else ''}")
        print(f"   Score: {job.score:.0f} — {job.score_breakdown}")
        print(f"   URL: {job.url}")
        if args.verbose:
            print(f"   Tags: {', '.join(job.tags)}")
            print(f"   First seen: {job.first_seen_at}")


def cmd_test_email(args):
    """Send a test email."""
    from src.mailer import get_mailer
    
    mailer = get_mailer()
    
    subject = "Job Radar Test Email"
    html_body = """
    <html>
    <body>
    <h1>Job Radar Test</h1>
    <p>This is a test email from Job Radar.</p>
    <p>If you received this, your email configuration is working correctly!</p>
    </body>
    </html>
    """
    text_body = "Job Radar Test\n\nThis is a test email. If you received this, your email configuration is working!"
    
    print("Sending test email...")
    success, error = mailer.send_email(subject, html_body, text_body)
    
    if success:
        print(f"[OK] Test email sent successfully!")
    else:
        print(f"[FAIL] Failed to send test email: {error}")
        sys.exit(1)


def cmd_init(args):
    """Initialize database and directories."""
    from src.config import get_config
    from src.storage import get_storage
    
    config = get_config()
    
    # Create directories
    dirs = [config.data_dir, config.reports_dir, config.log_path.parent]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        print(f"[OK] Created directory: {d}")
    
    # Initialize database
    storage = get_storage()
    print(f"[OK] Database initialized: {config.sqlite_path}")
    
    print("\nJob Radar initialized successfully!")
    print("\nNext steps:")
    print("1. Copy config/config.yaml.example to config/config.yaml")
    print("2. Edit config.yaml with your email and source settings")
    print("3. Set environment variables for SMTP credentials")
    print("4. Run: python -m src.cli test-email")
    print("5. Run: python -m src.cli poll")


def main():
    parser = argparse.ArgumentParser(
        description="Job Radar - Job monitoring and alerting system",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # poll
    poll_parser = subparsers.add_parser("poll", help="Run a poll cycle")
    poll_parser.add_argument("--json", action="store_true", help="Output JSON")
    poll_parser.set_defaults(func=cmd_poll)
    
    # digest
    digest_parser = subparsers.add_parser("digest", help="Send a digest email")
    digest_parser.add_argument("-n", "--name", help="Digest name (default: manual)")
    digest_parser.set_defaults(func=cmd_digest)
    
    # reconcile
    reconcile_parser = subparsers.add_parser("reconcile", help="Run reconciliation")
    reconcile_parser.add_argument("--json", action="store_true", help="Output JSON")
    reconcile_parser.set_defaults(func=cmd_reconcile)
    
    # run
    run_parser = subparsers.add_parser("run", help="Start scheduler daemon")
    run_parser.set_defaults(func=cmd_run)
    
    # status
    status_parser = subparsers.add_parser("status", help="Show system status")
    status_parser.set_defaults(func=cmd_status)
    
    # jobs
    jobs_parser = subparsers.add_parser("jobs", help="List jobs")
    jobs_parser.add_argument("--new", action="store_true", help="Show only new jobs")
    jobs_parser.add_argument("-d", "--days", type=int, default=21, help="Max age in days")
    jobs_parser.add_argument("-l", "--limit", type=int, help="Limit number of jobs")
    jobs_parser.add_argument("-v", "--verbose", action="store_true", help="Show more details")
    jobs_parser.set_defaults(func=cmd_jobs)
    
    # test-email
    test_email_parser = subparsers.add_parser("test-email", help="Send test email")
    test_email_parser.set_defaults(func=cmd_test_email)
    
    # init
    init_parser = subparsers.add_parser("init", help="Initialize database and directories")
    init_parser.set_defaults(func=cmd_init)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    setup_logging(args.verbose)
    
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted")
        sys.exit(130)
    except Exception as e:
        logging.exception("Command failed")
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
