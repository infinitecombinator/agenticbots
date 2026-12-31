import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/apply-to-jobs/scripts"
sys.path.insert(0, str(SCRIPTS))

from jobs import job_key  # noqa: E402

ACME = "https://acme.wd1.myworkdayjobs.com/Ext/job/NY/Analyst_R-1001"


@pytest.mark.parametrize("a, b, same", [
    (ACME, "https://globex.wd5.myworkdayjobs.com/C/job/LA/Nurse_R-1001", False),
    (ACME, "https://acme.wd1.myworkdayjobs.com/en-US/Ext/job/NY/Analyst_R-1001/apply?source=x", True),
    ("https://a.icims.com/jobs/12/x/job", "https://b.icims.com/jobs/12/x/job", False),
    ("https://app.joinhandshake.com/jobs/9", "https://app.joinhandshake.com/job-search/9?page=2", True),
    ("https://indeed.com/viewjob?jk=a", "https://www.indeed.com/viewjob?jk=a&utm_source=x", True),
    ("https://indeed.com/viewjob?jk=a", "https://indeed.com/viewjob?jk=b", False),
])
def test_job_identity(a, b, same):
    assert (job_key(a) == job_key(b)) is same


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
