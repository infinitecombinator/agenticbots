"""Unattended mode: search, prepare documents, apply, sleep, repeat."""

import logging
import time
from datetime import datetime, timezone

from rich.console import Console

from applypilot.apply import launcher
from applypilot.database import get_connection
from applypilot.pipeline import run_pipeline

log = logging.getLogger(__name__)
console = Console()


def applied_today(now: datetime | None = None) -> int:
    """Applications recorded since local midnight."""
    now = now or datetime.now().astimezone()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    return get_connection().execute(
        "SELECT COUNT(*) FROM jobs WHERE applied_at >= ?", (midnight.isoformat(),)
    ).fetchone()[0]


def _cycle(daily_limit: int, **apply_options) -> bool:
    """One round. Returns False if the user asked to stop."""
    if applied_today() >= daily_limit:
        console.print(f"Daily limit of {daily_limit} reached.")
        return True
    try:
        errors = run_pipeline(min_score=apply_options["min_score"]).get("errors")
        if errors:
            console.print(f"[yellow]Some steps failed, continuing: {errors}[/yellow]")
    except Exception:
        # A job board being down should not end an unattended run
        log.exception("Search failed; applying to what is already prepared")
    return launcher.main(limit=daily_limit - applied_today(), **apply_options)


def run(daily_limit: int, hours: float, **apply_options) -> None:
    """Repeat until Ctrl+C."""
    try:
        while _cycle(daily_limit, **apply_options):
            console.print(f"Applied today: {applied_today()}/{daily_limit}. Next round in {hours:g}h. Ctrl+C to stop.")
            time.sleep(hours * 3600)
    except KeyboardInterrupt:
        pass
    console.print("Autopilot stopped.")
