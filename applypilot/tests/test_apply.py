import stat
import sys
import time
from pathlib import Path

import pytest

from applypilot import config
from applypilot.apply import chrome, launcher, prompt


def status(conn, url):
    return conn.execute("SELECT apply_status FROM jobs WHERE url = ?", (url,)).fetchone()[0]


def test_url_mode_finds_a_fresh_job(add_job):
    add_job("https://x.com/jobs/1")
    assert launcher.acquire_job(target_url="https://x.com/jobs/1/")["url"] == "https://x.com/jobs/1"


def test_url_mode_never_matches_a_different_query_string(add_job):
    add_job("https://indeed.com/viewjob?jk=aaa")
    assert launcher.acquire_job(target_url="https://indeed.com/viewjob?jk=bbb") is None


def test_url_mode_refuses_jobs_already_applied_to(add_job):
    add_job("https://x.com/1", apply_status="applied")
    assert launcher.acquire_job(target_url="https://x.com/1") is None


def test_manual_site_does_not_end_the_queue(add_job, conn):
    add_job("https://ibegin.tcsapps.com/1", score=10)
    add_job("https://x.com/1", score=8)
    assert launcher.acquire_job()["url"] == "https://x.com/1"
    assert status(conn, "https://ibegin.tcsapps.com/1") == "manual"


@pytest.fixture
def no_chrome(monkeypatch):
    monkeypatch.setattr(launcher, "launch_chrome", lambda *a, **k: None)
    launcher._stop_event.clear()
    launcher.init_worker(0)


def test_dry_run_is_not_an_application_and_visits_each_job_once(add_job, conn, no_chrome, monkeypatch):
    add_job("https://x.com/1")
    add_job("https://x.com/2")
    seen = []

    def fake_run(job, **kwargs):
        seen.append(job["url"])
        return "dry_run", 1

    monkeypatch.setattr(launcher, "run_job", fake_run)
    assert launcher.worker_loop(limit=5, dry_run=True) == (0, 0)
    assert seen == ["https://x.com/1", "https://x.com/2"]
    assert status(conn, "https://x.com/1") == "dry_run"
    # Still available for the real run
    assert launcher.acquire_job()["url"] == "https://x.com/1"


def fake_claude(tmp_path, monkeypatch, body):
    """Put a stand-in `claude` executable on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(f"#!{sys.executable}\nimport sys, os, json, time\nprompt = sys.stdin.read()\n{body}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(bin_dir))


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shebang script")
def test_resume_is_in_the_agents_working_directory(add_job, app, profile, no_chrome, monkeypatch):
    fake_claude(app, monkeypatch, "print('RESULT:APPLIED' if os.path.exists('Test_Person_Resume.pdf') else 'RESULT:FAILED:no_resume')")
    result, _ = launcher.run_job(add_job("https://x.com/1"), port=1)
    assert result == "applied"


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shebang script")
def test_hung_agent_times_out_without_killing_us(add_job, app, profile, no_chrome, monkeypatch):
    fake_claude(app, monkeypatch, "time.sleep(60)")
    monkeypatch.setitem(config.DEFAULTS, "apply_timeout", 1)
    start = time.time()
    result, _ = launcher.run_job(add_job("https://x.com/1"), port=1)
    assert result == "failed:timeout"
    assert time.time() - start < 20


def test_agent_only_gets_browser_tools(app, monkeypatch):
    cmd = launcher._build_claude_cmd("haiku", Path("mcp.json"))
    assert "bypassPermissions" not in cmd
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd
    allowed = cmd[cmd.index("--allowedTools") + 1]
    assert "run_code" not in allowed and "evaluate" not in allowed and "gmail" not in allowed
    assert "gmail" not in launcher._make_mcp_config(1)["mcpServers"]

    monkeypatch.setenv("APPLYPILOT_GMAIL", "1")
    assert "send_email" not in launcher._allowed_tools()
    assert "mcp__gmail__read_email" in launcher._allowed_tools()


def test_real_chrome_profile_is_not_copied(app, monkeypatch):
    real = app / ".config" / "google-chrome" / "Default"
    real.mkdir(parents=True)
    (real / "Cookies").write_text("secret")
    monkeypatch.setenv("HOME", str(app))
    assert list(chrome.setup_worker_profile(0).iterdir()) == []


def test_prompt_makes_no_claims_the_profile_does_not(add_job, app, profile):
    job = add_job("https://x.com/1")
    text = prompt.build_prompt(job, "RESUME TEXT")
    assert "Company: Acme" in text
    assert "Felony" not in text and "answer YES only if" in text and "Excel, SQL" in text
    assert "Work Auth: Yes" in text and "Sponsorship Needed: No" in text
    assert "capsolver" not in text.lower()

    profile["screening_answers"] = {"Felony conviction": "No", "Age 18+": ""}
    text = prompt.build_prompt(job, "RESUME TEXT")
    assert "Felony conviction: No" in text and "Age 18+" not in text


def test_dry_run_prompt_forbids_submitting(add_job, app, profile):
    text = prompt.build_prompt(add_job("https://x.com/1"), "R", dry_run=True)
    assert "Do NOT click the final Submit" in text and "RESULT:DRY_RUN" in text
