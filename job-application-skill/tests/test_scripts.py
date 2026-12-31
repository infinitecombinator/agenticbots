import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/apply-to-jobs/scripts"
sys.path.insert(0, str(SCRIPTS))

import jobs  # noqa: E402

ACME = "https://acme.wd1.myworkdayjobs.com/Ext/job/NY/Analyst_R-1001"



@pytest.fixture(autouse=True)
def shared_log(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBLOG_PATH", str(tmp_path / "joblog.db"))
    return jobs.joblog


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True)


def test_log_refuses_duplicates(tmp_path):
    add = ("--root", tmp_path, "add", "--company", "Acme", "--title", "Analyst", "--url", ACME)
    assert run("jobs.py", *add).returncode == 0
    second = run("jobs.py", *add)
    assert second.returncode != 0 and "already logged" in second.stderr


def test_resume_template_renders_to_one_page(tmp_path):
    out = tmp_path / "r.pdf"
    result = run("render_resume.py", "--in", ROOT / "skills/apply-to-jobs/assets/resume.template.md", "--out", out)
    assert result.returncode == 0, result.stderr
    assert out.read_bytes().startswith(b"%PDF")


def test_overlong_letter_is_rejected(tmp_path):
    src = tmp_path / "l.md"
    src.write_text("Name\nCity\n\nDate\n\nDear Team,\n\n" + ("A long sentence here. " * 60 + "\n\n") * 8)
    assert run("render_cover_letter.py", "--in", src, "--out", tmp_path / "l.pdf").returncode != 0


def add(tmp_path, *extra, url=ACME):
    return run("jobs.py", "--root", tmp_path, "add", "--company", "Acme", "--title", "Analyst", "--url", url, *extra)


def update(tmp_path, *extra):
    app_id = json.loads((tmp_path / "private/applications.json").read_text())["applications"][0]["id"]
    return run("jobs.py", "--root", tmp_path, "update", "--id", app_id, *extra)


def test_job_taken_by_another_bot(tmp_path, shared_log):
    shared_log.finish("applypilot", "x", [ACME], "Acme", "Analyst")
    check = run("jobs.py", "--root", tmp_path, "check", "--url", ACME)
    assert json.loads(check.stdout)["status"] == "taken_applied"
    result = add(tmp_path)
    assert result.returncode != 0 and "do not apply" in result.stderr
    assert not (tmp_path / "private/applications.json").exists()


@pytest.mark.parametrize("status, shared", [
    ("applied", "applied"), ("unconfirmed", "unsure"), ("blocked", None), ("needs_input", None),
])
def test_outcome_reaches_the_shared_log(tmp_path, shared_log, status, shared):
    assert add(tmp_path).returncode == 0
    assert shared_log.find([ACME])["status"] == "in_progress"
    assert update(tmp_path, "--status", status).returncode == 0
    row = shared_log.find([ACME])
    assert (row and row["status"]) == shared


def test_duplicate_found_after_following_the_apply_link(tmp_path, shared_log):
    ats = "https://boards.greenhouse.io/acme/jobs/55"
    shared_log.finish("applypilot", "x", [ats], "", "Analyst II")
    assert add(tmp_path, url="https://app.joinhandshake.com/jobs/9").returncode == 0
    result = update(tmp_path, "--add-url", ats)
    assert result.returncode != 0 and "do not apply" in result.stderr
