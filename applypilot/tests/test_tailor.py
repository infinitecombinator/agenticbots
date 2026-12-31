import json

import pytest

from applypilot import database
from applypilot.scoring import tailor

RESUME_JSON = json.dumps({"title": "Analyst", "summary": "S", "skills": {"Tools": "SQL"},
                          "experience": [], "projects": [], "education": "U"})


class FakeLLM:
    def __init__(self, verdict):
        self.verdict = verdict

    def chat(self, messages, **kwargs):
        if "resume quality judge" in messages[0]["content"]:
            return f"VERDICT: {self.verdict}\nISSUES: none"
        return RESUME_JSON


@pytest.fixture
def run(app, monkeypatch):
    conn = database.init_db(app / "tailor.db")
    for n in (1, 2):
        conn.execute(
            "INSERT INTO jobs (url, title, site, company, fit_score, full_description) VALUES (?,?,?,?,?,?)",
            (f"https://x.com/{n}", "Analyst", "indeed", f"Co{n}", 9, "desc"),
        )
    conn.commit()
    (app / "resume.txt").write_text("resume")
    monkeypatch.setattr(tailor, "get_connection", lambda: conn)
    monkeypatch.setattr(tailor, "RESUME_PATH", app / "resume.txt")
    monkeypatch.setattr(tailor, "TAILORED_DIR", app / "tailored")
    monkeypatch.setattr(tailor, "load_profile", lambda: {})
    monkeypatch.setattr(tailor, "validate_json_fields", lambda *a, **k: {"passed": True, "errors": []})

    def _run(verdict):
        monkeypatch.setattr(tailor, "get_client", lambda: FakeLLM(verdict))
        tailor.run_tailoring()
        return [r[0] for r in conn.execute("SELECT tailored_resume_path FROM jobs")]
    yield _run
    database.close_connection(app / "tailor.db")


def test_same_title_jobs_get_separate_resumes(run):
    paths = run("PASS")
    assert None not in paths and len(set(paths)) == 2


def test_resume_rejected_by_judge_is_never_used(run):
    assert run("FAIL") == [None, None]
