import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import joblog  # noqa: E402

ACME = "https://acme.wd1.myworkdayjobs.com/Ext/job/NY/Analyst_R-1001"


@pytest.fixture(autouse=True)
def path(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBLOG_PATH", str(tmp_path / "log.db"))


@pytest.mark.parametrize("a, b, same", [
    (ACME, "https://globex.wd5.myworkdayjobs.com/C/job/LA/Nurse_R-1001", False),
    (ACME, "https://acme.wd1.myworkdayjobs.com/en-US/Ext/job/NY/Analyst_R-1001/apply?source=x", True),
    ("https://a.icims.com/jobs/12/x/job", "https://b.icims.com/jobs/12/x/job", False),
    ("https://app.joinhandshake.com/jobs/9", "https://app.joinhandshake.com/job-search/9?page=2", True),
    ("https://indeed.com/viewjob?jk=a", "https://www.indeed.com/viewjob?jk=a&utm_source=x", True),
    ("https://indeed.com/viewjob?jk=a", "https://indeed.com/viewjob?jk=b", False),
    ("https://acme.com/careers?gh_jid=55", "https://boards.greenhouse.io/acme/jobs/55", True),
    ("https://acme.com/careers#job-1", "https://acme.com/careers#job-2", False),
])
def test_job_identity(a, b, same):
    assert (joblog.job_key(a) == joblog.job_key(b)) is same


def test_second_bot_is_blocked_at_every_stage():
    assert joblog.claim("a", "1", [ACME], "Acme", "Analyst") is None
    assert joblog.claim("b", "9", [ACME])["bot"] == "a"
    joblog.finish("a", "1", [ACME], status="unsure")
    assert joblog.claim("b", "9", [ACME])["status"] == "unsure"
    joblog.finish("a", "1", [ACME])
    assert joblog.claim("b", "9", [ACME])["status"] == "applied"


def test_owner_can_resume_but_not_reapply():
    joblog.claim("a", "1", [ACME])
    assert joblog.claim("a", "1", [ACME]) is None
    joblog.finish("a", "1", [ACME])
    assert joblog.claim("a", "1", [ACME])["status"] == "applied"


def test_release_frees_only_unfinished_jobs():
    joblog.claim("a", "1", [ACME])
    joblog.release("b", "1")
    assert joblog.find([ACME])
    joblog.release("a", "1")
    assert joblog.find([ACME]) is None
    joblog.finish("a", "1", [ACME])
    joblog.release("a", "1")
    assert joblog.find([ACME])


def test_one_application_per_company():
    joblog.finish("a", "1", ["https://x.com/1"], "[Acme](https://acme.com) (YC26)", "Analyst")
    joblog.finish("a", "2", ["https://x.com/2"], "Confidential", "Analyst")
    assert joblog.find(["https://x.com/3"], "Acme Inc", "Chief of Staff")
    assert joblog.find(["https://x.com/3"], "Confidential", "Chief of Staff") is None


def test_matches_company_and_title_across_sites(monkeypatch):
    monkeypatch.setenv("JOBLOG_SAME_COMPANY", "allow")
    joblog.finish("a", "1", ["https://indeed.com/viewjob?jk=1"], "Acme, Inc.", "Senior Analyst")
    assert joblog.find(["https://linkedin.com/jobs/view/2"], "ACME", "Senior  Analyst")
    assert joblog.find(["https://linkedin.com/jobs/view/2"], "Acme", "Analyst") is None
    assert joblog.find(["https://linkedin.com/jobs/view/2"], "", "Senior Analyst") is None


def test_shared_careers_page_is_not_a_match_by_itself():
    joblog.finish("a", "1", ["https://acme.com/careers"], "", "Analyst")
    assert joblog.find(["https://acme.com/careers"], "", "Nurse") is None
    assert joblog.find(["https://acme.com/careers"], "", "Analyst")


def _claim(n):
    return joblog.claim(f"bot{n}", "x", [ACME]) is None


def test_simultaneous_claims_have_one_winner():
    with ProcessPoolExecutor(8) as pool:
        assert sum(pool.map(_claim, range(24))) == 1


def test_command_line(capsys):
    assert joblog.main(["add", ACME, "--company", "Acme", "--title", "Analyst"]) == 0
    assert joblog.main(["add", ACME]) == 1
    joblog.main(["check", ACME])
    assert "applied by you" in capsys.readouterr().out
    assert joblog.main(["remove", "1"]) == 0
    joblog.main(["check", ACME])
    assert capsys.readouterr().out.endswith("new\n")
