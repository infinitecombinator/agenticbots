import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import joblog  # noqa: E402

URL = "https://jobs.ashbyhq.com/acme/abc-1"


@pytest.fixture
def sheet(tmp_path, monkeypatch):
    """A stand-in for the web app, answering like Google (redirect, then JSON)."""
    monkeypatch.setenv("JOBLOG_PATH", str(tmp_path / "log.db"))
    state = {"rows": [], "claims": [], "added": [], "calls": [], "reply": ""}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if body["token"] != "good":
                result = {"ok": False, "error": "wrong token"}
            elif body["action"] == "list":
                result = {"ok": True, "rows": state["rows"], "claims": state["claims"]}
            elif body["action"] == "claim":
                state["calls"].append("claim")
                result = {"ok": True, "claims": state["claims"] + [claim(**body["job"])] + state.get("late", [])}
            elif body["action"] in ("unclaim", "unsure"):
                state["calls"].append(body["action"])
                result = {"ok": True}
            else:
                state["added"].append(body["job"])
                result = {"ok": True}
            state["reply"] = json.dumps(result)
            self.send_response(302)
            self.send_header("Location", "/result")
            self.end_headers()

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(state["reply"].encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["stop"] = lambda: (server.shutdown(), server.server_close())
    (tmp_path / "tracker.json").write_text(json.dumps(
        {"url": f"http://127.0.0.1:{server.server_port}/", "token": "good"}))
    yield state
    state["stop"]()


def claim(bot, company="", title="", url="", id="", status="applying", minutes_ago=1):
    at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return {"row": 2, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "company": company, "title": title,
            "url": url, "bot": bot, "status": status, "id": id}


def row(company, title, notes="", days_ago=1):
    date = datetime.now() - timedelta(days=days_ago)
    return {"date": date.strftime("%m/%d/%Y"), "company": company, "title": title, "notes": notes}


def test_history_blocks_by_link_and_by_name(sheet):
    sheet["rows"] = [row("Acme", "Ops Lead", f"Confirmed. {URL}, by other-bot."), row("Globex", "Analyst"),
                     row("https://jobs.lever.co/initech/77-a/apply", "")]
    joblog.sync()
    assert joblog.claim("a", "1", [URL])["bot"] == "tracker"
    assert joblog.claim("a", "2", ["https://x.com/9"], "Globex", "Analyst")
    assert joblog.claim("a", "4", ["https://jobs.lever.co/initech/77-a"])
    assert joblog.claim("a", "3", ["https://x.com/9"], "Globex", "Chief of Staff")
    assert joblog.claim("a", "5", ["https://x.com/9"], "Umbrella", "Chief of Staff") is None


def test_applications_over_two_years_old_do_not_block(sheet):
    sheet["rows"] = [row("Acme", "Analyst", days_ago=800)]
    joblog.sync()
    assert joblog.find([], "Acme", "Analyst") is None


def test_only_confirmed_applications_are_sent_and_only_once(sheet):
    joblog.finish("a", "1", [URL], "Acme", "Analyst", details={"salary": "$1", "confirmation": "Thank you"})
    joblog.finish("a", "2", ["https://x.com/2"], "B", "C", status="unsure")
    joblog.sync()
    assert sheet["calls"] == ["unsure"]
    joblog.finish("a", "1", [URL], "Acme", "Analyst")
    joblog.sync()
    assert len(sheet["added"]) == 1
    sent = sheet["added"][0]
    assert sent["salary"] == "$1" and "Thank you" in sent["notes"] and URL in sent["notes"]


def test_unreachable_sheet_raises_and_keeps_the_row_queued(sheet):
    joblog.finish("a", "1", [URL], "Acme", "Analyst")
    sheet["stop"]()
    with pytest.raises(joblog.TrackerError):
        joblog.sync()
    with joblog._transaction() as conn:
        assert conn.execute("SELECT sent FROM outbox").fetchone()[0] == 0


def test_wrong_token_is_an_error(sheet, tmp_path):
    config = json.loads((tmp_path / "tracker.json").read_text())
    with pytest.raises(joblog.TrackerError, match="wrong token"):
        joblog._call({**config, "token": "bad"}, "list")


def test_no_tracker_is_fine(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBLOG_PATH", str(tmp_path / "other" / "log.db"))
    joblog.sync()


def test_job_claimed_on_another_computer_is_blocked(sheet):
    sheet["claims"] = [claim("grok", "Acme", "Analyst", URL)]
    joblog.sync()
    assert joblog.reserve("a", "1", [URL])["status"] == "in_progress"


def test_simultaneous_claim_the_higher_row_wins(sheet):
    joblog.sync()
    sheet["claims"] = [claim("grok", "Acme", "Analyst", URL)]  # arrives after our last look
    blocked = joblog.reserve("a", "1", [URL], "Acme", "Analyst")
    assert "grok" in joblog.describe(blocked)
    assert sheet["calls"] == ["claim", "unclaim"] and joblog.find([URL]) is None
    sheet["claims"], sheet["late"] = [], [claim("grok", "Acme", "Analyst", URL)]
    assert joblog.reserve("a", "1", [URL], "Acme", "Analyst") is None


def test_abandoned_claims_expire_but_unsure_ones_do_not(sheet):
    sheet["claims"] = [claim("grok", "Acme", "Analyst", URL, minutes_ago=180)]
    joblog.sync()
    assert joblog.find([URL]) is None
    sheet["claims"][0]["status"] = "unsure"
    joblog.sync()
    assert joblog.find([URL])["status"] == "unsure"


def test_own_claim_in_the_sheet_does_not_block_resuming(sheet):
    joblog.reserve("a", "1", [URL])
    sheet["claims"] = [claim("a", url=URL, id=joblog._remote_id("a", "1"))]
    joblog.sync()
    assert joblog.reserve("a", "1", [URL]) is None


def test_reserve_fails_closed_when_the_sheet_goes_away(sheet):
    sheet["stop"]()
    with pytest.raises(joblog.TrackerError):
        joblog.reserve("a", "1", [URL])
    assert joblog.find([URL]) is None


def test_unsure_later_marked_applied_is_sent(sheet):
    joblog.finish("a", "1", [URL], "Acme", "Analyst", status="unsure")
    joblog.push()
    joblog.finish("a", "1", [URL], "Acme", "Analyst")
    joblog.push()
    assert len(sheet["added"]) == 1
