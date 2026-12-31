"""Access to the application log shared with the other bots in this repository."""

import importlib.util
from functools import lru_cache
from pathlib import Path

BOT = "applypilot"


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


def blocked_by(job: dict, reserve: bool = True) -> str | None:
    """Reserve a job. Returns why it is unavailable, or None if it is ours."""
    log = _joblog()
    if reserve:
        row = log.claim(BOT, job["url"], **_details(job))
    else:
        row = log.find(**_details(job))
    return log.describe(row) if row else None


def finish(job: dict, status: str = "applied") -> None:
    _joblog().finish(BOT, job["url"], status=status, **_details(job))


def release(job: dict) -> None:
    _joblog().release(BOT, job["url"])
