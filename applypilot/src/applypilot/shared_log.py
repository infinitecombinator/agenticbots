"""Access to the application log shared with the other bots in this repository."""

import importlib.util
import logging
from functools import lru_cache
from pathlib import Path

BOT = "applypilot"
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _joblog():
    path = Path(__file__).resolve().parents[3] / "joblog" / "joblog.py"
    if not path.exists():
        # Never carry on without it: that would allow double applications
        raise RuntimeError(
            f"Shared application log not found at {path}. Install ApplyPilot with "
            "'pip install -e .' from inside a full copy of the agenticbots repository."
        )
    spec = importlib.util.spec_from_file_location("agenticbots_joblog", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TrackerUnavailable(Exception):
    """The tracker went away, so duplicates cannot be ruled out."""


def _details(job: dict) -> dict:
    return {
        "urls": [job["url"], job.get("application_url")],
        # Not "site": that is usually the job board, not the employer
        "company": job.get("company") or "",
        "title": job.get("title") or "",
    }


def check_available() -> None:
    """Raise if the shared log cannot be used."""
    _joblog().find([])


def sync() -> str | None:
    """Exchange rows with the Google Sheet tracker, if connected. Returns an error or None."""
    try:
        _joblog().sync()
    except _joblog().TrackerError as e:
        return str(e)
    return None


def blocked_by(job: dict, reserve: bool = True) -> str | None:
    """Reserve a job. Returns why it is unavailable, or None if it is ours."""
    log = _joblog()
    if reserve:
        try:
            row = log.reserve(BOT, job["url"], **_details(job))
        except log.TrackerError as e:
            raise TrackerUnavailable(str(e)) from e
    else:
        row = log.find(**_details(job))
    return log.describe(row) if row else None


def finish(job: dict, status: str = "applied") -> None:
    resume = job.get("tailored_resume_path")
    _joblog().finish(BOT, job["url"], status=status, **_details(job), details={
        "location": job.get("location"),
        "salary": job.get("salary"),
        "resume": Path(resume).with_suffix(".pdf").name if resume else "",
        "confirmation": job.get("confirmation"),
    })
    try:
        _joblog().push()
    except _joblog().TrackerError as e:
        logger.warning("Tracker not updated yet, will retry: %s", e)


def release(job: dict) -> None:
    _joblog().release(BOT, job["url"])
