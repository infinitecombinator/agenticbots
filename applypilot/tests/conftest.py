import pytest

from applypilot import config, database


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Point every path the apply code uses at a temporary directory."""
    monkeypatch.setattr(config, "APP_DIR", tmp_path)
    monkeypatch.setattr(config, "APPLY_WORKER_DIR", tmp_path / "apply-workers")
    monkeypatch.setattr(config, "CHROME_WORKER_DIR", tmp_path / "chrome-workers")
    monkeypatch.setattr(config, "TAILORED_DIR", tmp_path / "tailored_resumes")
    monkeypatch.setattr(config, "COVER_LETTER_DIR", tmp_path / "cover_letters")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "load_search_config", lambda: {})
    monkeypatch.setenv("JOBLOG_PATH", str(tmp_path / "joblog.db"))
    monkeypatch.delenv("APPLYPILOT_GMAIL", raising=False)
    config.ensure_dirs()
    return tmp_path


@pytest.fixture
def conn(app, monkeypatch):
    from applypilot.apply import launcher

    connection = database.init_db(app / "test.db")
    monkeypatch.setattr(launcher, "get_connection", lambda: connection)
    yield connection
    database.close_connection(app / "test.db")


@pytest.fixture
def add_job(conn, app):
    def _add(url, title="Analyst", score=8, **extra):
        resume = app / f"resume{abs(hash(url))}.txt"
        resume.write_text("RESUME TEXT")
        resume.with_suffix(".pdf").write_bytes(b"%PDF " + url.encode())
        row = {"url": url, "title": title, "site": "indeed", "company": "Acme",
               "fit_score": score, "tailored_resume_path": str(resume), **extra}
        conn.execute(
            f"INSERT INTO jobs ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
            list(row.values()),
        )
        conn.commit()
        return row
    return _add


@pytest.fixture
def profile(monkeypatch):
    data = {
        "personal": {"full_name": "Test Person", "preferred_name": "", "email": "t@example.com",
                     "phone": "555-0100", "city": "Springfield"},
        "work_authorization": {"legally_authorized_to_work": True, "require_sponsorship": False},
        "compensation": {"salary_expectation": "150000"},
        "experience": {"years_of_experience_total": "6"},
        "skills_boundary": {"tools": ["Excel", "SQL"]},
    }
    monkeypatch.setattr(config, "load_profile", lambda: data)
    return data
