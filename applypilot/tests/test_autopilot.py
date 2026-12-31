import signal
import sys
from datetime import datetime, timedelta, timezone

import pytest
from test_apply import fake_claude, status
from typer.testing import CliRunner

from applypilot import autopilot, config, shared_log
from applypilot.apply import launcher


@pytest.fixture
def pilot(conn, monkeypatch):
    calls = {"apply": [], "search": 0}

    def search(**kwargs):
        calls["search"] += 1
        return {"errors": {}}

    def apply(limit, **kwargs):
        calls["apply"].append(limit)
        return True
    monkeypatch.setattr(autopilot, "get_connection", lambda: conn)
    monkeypatch.setattr(autopilot, "run_pipeline", search)
    monkeypatch.setattr(launcher, "main", apply)
    return calls


def test_daily_limit_counts_only_today(add_job, pilot):
    now = datetime.now(timezone.utc)
    add_job("https://x.com/1", applied_at=now.isoformat())
    add_job("https://x.com/2", applied_at=(now - timedelta(days=2)).isoformat())
    autopilot._cycle(3, min_score=7)
    autopilot._cycle(1, min_score=7)
    assert pilot == {"apply": [2], "search": 1}


def test_keeps_going_when_search_fails(pilot, monkeypatch):
    def broken(**kwargs):
        raise RuntimeError("board is down")
    monkeypatch.setattr(autopilot, "run_pipeline", broken)
    assert autopilot._cycle(5, min_score=7) is True
    assert pilot["apply"] == [5]


def test_repeats_until_stopped(pilot, monkeypatch):
    naps = []

    def nap(seconds):
        naps.append(seconds)
        if len(naps) == 3:
            raise KeyboardInterrupt
    monkeypatch.setattr(autopilot.time, "sleep", nap)
    autopilot.run(5, 2, min_score=7)
    assert naps == [7200] * 3 and pilot["search"] == 3


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shebang script")
def test_usage_limit_keeps_the_queue(add_job, conn, app, profile, monkeypatch):
    monkeypatch.setattr(launcher, "launch_chrome", lambda *a, **k: None)
    fake_claude(app, monkeypatch, "print('Usage limit reached')")
    jobs = [add_job("https://x.com/1"), add_job("https://x.com/2", title="Other")]
    before = signal.getsignal(signal.SIGINT)
    assert launcher.main(limit=5) is True
    assert signal.getsignal(signal.SIGINT) is before
    for job in jobs:
        assert status(conn, job["url"]) is None
        assert shared_log.blocked_by(job, reserve=False) is None


def test_refuses_to_start_without_setup(app, monkeypatch):
    from applypilot import cli
    monkeypatch.setattr(cli, "_bootstrap", lambda: None)
    monkeypatch.setattr(config, "check_tier", lambda *a: None)
    for name in ("PROFILE_PATH", "RESUME_PATH", "SEARCH_CONFIG_PATH"):
        monkeypatch.setattr(config, name, app / name)
    result = CliRunner().invoke(cli.app, ["autopilot"])
    assert result.exit_code == 1 and "applypilot init" in result.output
