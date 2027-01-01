#!/usr/bin/env python3
"""Shared record of job applications, so no two bots apply to the same job.

A bot calls claim() before it starts an application. claim() is atomic: if any
bot already holds or finished that job, it returns that record and the caller
must not apply. Afterwards the bot calls finish() or release().

  applied      submitted
  unsure       may have been submitted (crash, timeout); check by hand
  in_progress  a bot is working on it, or stopped without cleaning up

Every state blocks other attempts, because a missed job is better than a double
application. The database is ~/.agenticbots/joblog.db (override: JOBLOG_PATH).

  joblog.py list              show every record
  joblog.py check URL         is this job already taken?
  joblog.py add URL --company C --title T    record one you applied to yourself
  joblog.py remove ID         forget a record so it can be tried again
  joblog.py connect           connect a Google Sheet tracker (see tracker/README.md)
  joblog.py sync              send and fetch tracker rows now

URL identity rules adapted from LuizFelipeBarbosa/job-application-skill (MIT).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

TRACKING_KEYS = {"ref", "source", "sourceid", "gh_src", "lever-source", "src", "trk", "trackingtag"}
COMPANY_SUFFIXES = {"inc", "llc", "ltd", "limited", "corp", "corporation", "co", "company", "plc", "gmbh"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, bot TEXT NOT NULL, ref TEXT NOT NULL,
    company TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('in_progress', 'applied', 'unsure')),
    updated TEXT NOT NULL, UNIQUE (bot, ref));
CREATE TABLE IF NOT EXISTS keys (
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    key TEXT NOT NULL, PRIMARY KEY (job_id, key));
CREATE INDEX IF NOT EXISTS keys_key ON keys(key);
CREATE TABLE IF NOT EXISTS outbox (
    job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
    payload TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0);
"""


# ---------------------------------------------------------------- identity

def norm_text(text: str | None) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").lower()).strip()


def norm_company(name: str | None) -> str:
    name = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", name or "")  # [Acme](https://...) -> Acme
    words = norm_text(re.sub(r"\([^)]*\)", " ", name) or name).split()
    while len(words) > 1 and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def split_url(url: str | None):
    parts = urlsplit((url or "").strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in TRACKING_KEYS and not k.lower().startswith("utm_")]
    return host, path, query


def provider(host: str) -> str:
    if host == "app.joinhandshake.com":
        return "handshake"
    if "greenhouse.io" in host:
        return "greenhouse"
    if host == "jobs.lever.co":
        return "lever"
    if host == "jobs.ashbyhq.com":
        return "ashby"
    if "myworkdayjobs.com" in host or "myworkdaysite.com" in host:
        return "workday"
    if "smartrecruiters.com" in host:
        return "smartrecruiters"
    if "icims.com" in host:
        return "icims"
    return host


def job_key(url: str | None) -> str:
    """Stable identity for a posting URL: 'provider:id' when a job id is recognizable,
    otherwise the canonical URL (host + path + non-tracking query)."""
    parts = split_url(url)
    if not parts:
        return ""
    host, path, query = parts
    prov = provider(host)
    segs = [s for s in path.split("/") if s]
    q = dict(query)
    if q.get("gh_jid"):  # Greenhouse job embedded in the employer's own site
        return f"greenhouse:{q['gh_jid'].lower()}"
    jid = ""
    if prov == "handshake":
        m = re.fullmatch(r"/(?:job-search|jobs|public/jobs)/(\d+)(?:/.*)?", path)
        jid = m.group(1) if m else ""
    elif prov == "greenhouse":
        m = re.search(r"/(?:jobs|job_app)/(\d+)(?:/|$)", path)
        jid = m.group(1) if m else q.get("token", "")
    elif prov in ("lever", "ashby") and len(segs) >= 2:
        jid = segs[1]
    elif prov == "workday":
        for seg in reversed(segs):
            if seg.lower() not in ("job", "apply", "login") and "_" in seg:
                jid = seg.rsplit("_", 1)[-1]
                break
    elif prov == "smartrecruiters" and len(segs) >= 2:
        m = re.match(r"(\d+)", segs[1])
        jid = m.group(1) if m else ""
    elif prov == "icims":
        m = re.search(r"/jobs/(\d+)/", path + "/")
        jid = m.group(1) if m else ""
    if jid:
        # Workday and iCIMS number jobs per employer, so the employer's host is
        # part of the identity. Elsewhere the id is unique across the provider.
        scope = f"{prov}:{host}" if prov in ("workday", "icims") else prov
        return f"{scope}:{jid.lower()}"
    # Some sites put the job id after '#'
    fragment = urlsplit(url.strip()).fragment
    if not re.search(r"\d", fragment):
        fragment = ""
    return urlunsplit(("https", host, path, urlencode(sorted(query)), fragment))


def _is_generic(key: str) -> bool:
    """A plain page such as acme.com/careers, which many jobs may share."""
    return key.startswith("https://") and not re.search(r"[\d?#]", key)


# ---------------------------------------------------------------- storage

def db_path() -> Path:
    env = os.environ.get("JOBLOG_PATH")
    return Path(env) if env else Path.home() / ".agenticbots" / "joblog.db"


@contextmanager
def _transaction():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'outbox'").fetchone():
            conn.executescript(SCHEMA)
        # Takes the write lock now, so check-then-insert cannot interleave
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Placeholders that many unrelated employers post under
UNNAMED = {"confidential", "confidential company", "stealth", "stealth startup", "see link"}


def _same(shared_keys, company, title, other_company, other_title) -> bool:
    """Is it the same job? `company` and `title` must already be normalized."""
    same_title = bool(title) and norm_text(other_title) == title
    by_url = any(not _is_generic(k) or same_title for k in shared_keys)
    same_company = bool(company) and norm_company(other_company) == company
    once = company not in UNNAMED and os.environ.get("JOBLOG_SAME_COMPANY") != "allow"
    return by_url or (same_company and (same_title or once))


def _find(conn, urls, company, title) -> list[dict]:
    keys = {k for k in map(job_key, urls) if k}
    company, title = norm_company(company), norm_text(title)
    found = []
    for row in conn.execute("SELECT * FROM jobs ORDER BY id"):
        shared = keys & {r["key"] for r in conn.execute("SELECT key FROM keys WHERE job_id = ?", (row["id"],))}
        if _same(shared, company, title, row["company"], row["title"]):
            found.append(dict(row))
    return found


def _save(conn, bot, ref, urls, company, title, status) -> None:
    urls = [u for u in urls if u]
    conn.execute(
        "INSERT INTO jobs (bot, ref, company, title, url, status, updated) VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT (bot, ref) DO UPDATE SET status = excluded.status, updated = excluded.updated",
        (bot, ref, company or "", title or "", urls[0] if urls else "", status, _now()),
    )
    job_id = conn.execute("SELECT id FROM jobs WHERE bot = ? AND ref = ?", (bot, ref)).fetchone()[0]
    conn.executemany("INSERT OR IGNORE INTO keys VALUES (?, ?)",
                     [(job_id, k) for k in map(job_key, urls) if k])


def find(urls, company="", title="") -> dict | None:
    """Return the record that already covers this job, if any."""
    with _transaction() as conn:
        return next(iter(_find(conn, urls, company, title)), None)


def claim(bot: str, ref: str, urls, company="", title="") -> dict | None:
    """Reserve a job. Returns None on success, or the record that blocks it.

    `ref` is the bot's own id for the job. A bot may re-claim a job it holds
    in progress, but not one that is applied or unsure.
    """
    with _transaction() as conn:
        for row in _find(conn, urls, company, title):
            if (row["bot"], row["ref"]) != (bot, ref) or row["status"] != "in_progress":
                return row
        _save(conn, bot, ref, urls, company, title, "in_progress")
        return None


def finish(bot: str, ref: str, urls, company="", title="", status="applied", details=None) -> None:
    """Record the outcome: 'applied', or 'unsure' if it may have been submitted.

    `details` (location, salary, resume, confirmation) is only used by the tracker.
    """
    if status not in ("applied", "unsure"):
        raise ValueError(f"invalid status: {status}")
    with _transaction() as conn:
        _save(conn, bot, ref, urls, company, title, status)
        if tracker_config():
            _queue(conn, bot, ref, urls, company, title, status, details or {})


def release(bot: str, ref: str) -> None:
    """Drop a claim after an attempt that definitely did not submit."""
    with _transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE bot = ? AND ref = ? AND status = 'in_progress'", (bot, ref))
    _unclaim(bot, ref)


def describe(row: dict) -> str:
    return f"{row['status']} by {row['bot']} (shared log #{row['id']}: {row['company'] or '?'} - {row['title'] or '?'})"


# ---------------------------------------------------------------- Google Sheet tracker

TRACKER = "tracker"  # the bot name used for rows imported from the sheet
REAPPLY_AFTER = timedelta(days=730)
CLAIM_EXPIRES = timedelta(hours=2)  # a bot that crashed should not hold a job forever


class TrackerError(RuntimeError):
    pass


def _config_path() -> Path:
    return db_path().parent / "tracker.json"


def tracker_config() -> dict | None:
    path = _config_path()
    return json.loads(path.read_text()) if path.exists() else None


def _call(config: dict, action: str, **data) -> dict:
    body = json.dumps({"token": config["token"], "action": action, **data}).encode()
    try:
        with urlopen(Request(config["url"], body, {"Content-Type": "application/json"}), timeout=60) as reply:
            result = json.loads(reply.read())
    except (OSError, ValueError) as e:
        raise TrackerError(f"cannot reach the Google Sheet tracker: {e}") from e
    if not result.get("ok"):
        raise TrackerError(f"the Google Sheet tracker refused: {result.get('error')}")
    return result


def _remote_id(bot: str, ref: str) -> str:
    return hashlib.sha256(f"{bot}\n{ref}".encode()).hexdigest()[:12]


def _unclaim(bot: str, ref: str) -> None:
    config = tracker_config()
    if config:
        try:
            _call(config, "unclaim", job={"id": _remote_id(bot, ref)})
        except TrackerError:
            pass  # the claim expires by itself


def _active(claim: dict) -> bool:
    if claim["status"].strip().lower() != "applying":
        return True  # unsure, or anything unexpected: stays until a person clears it
    try:
        at = datetime.fromisoformat(claim["at"].strip().replace("Z", "+00:00"))
    except ValueError:
        return True
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - at < CLAIM_EXPIRES


def reserve(bot: str, ref: str, urls, company="", title="") -> dict | None:
    """Like claim(), and also reserves the job in the tracker's Bot Claims tab,
    where bots on other computers can see it. If two bots claim the same job at
    once, the one whose row is higher keeps it."""
    row = claim(bot, ref, urls, company, title)
    config = tracker_config()
    if row or not config:
        return row
    urls = [u for u in urls if u]
    me = _remote_id(bot, ref)
    try:
        claims = _call(config, "claim", job={
            "id": me, "bot": bot, "company": company, "title": title, "url": " ".join(dict.fromkeys(urls))})["claims"]
    except TrackerError:
        release(bot, ref)
        raise
    keys = {k for k in map(job_key, urls) if k}
    for other in claims:
        if other["id"] == me:
            break
        shared = keys & {job_key(u) for u in other["url"].split()}
        if _active(other) and _same(shared, norm_company(company), norm_text(title), other["company"], other["title"]):
            release(bot, ref)
            return {"id": "-", "bot": other["bot"] or "another bot", "ref": other["id"], "company": other["company"],
                    "title": other["title"], "status": "in_progress" if other["status"] == "applying" else "unsure"}
    return None


def _queue(conn, bot, ref, urls, company, title, status, details) -> None:
    job_id = conn.execute("SELECT id FROM jobs WHERE bot = ? AND ref = ?", (bot, ref)).fetchone()[0]
    links = " ".join(dict.fromkeys(u for u in urls if u))
    payload = {
        "action": "add" if status == "applied" else "unsure",
        "id": _remote_id(bot, ref), "bot": bot, "url": links,
        "applied_at": _now(), "company": company or "(see link)", "title": title or "(see link)",
        "location": details.get("location") or "", "salary": details.get("salary") or "",
        "resume": details.get("resume") or "",
        "notes": f"Confirmation: {(details.get('confirmation') or 'seen by bot, text not recorded')[:300]}. {links}, by {bot}.",
    }
    old = conn.execute("SELECT payload FROM outbox WHERE job_id = ?", (job_id,)).fetchone()
    if not old or json.loads(old["payload"])["action"] != payload["action"]:
        conn.execute("INSERT OR REPLACE INTO outbox (job_id, payload) VALUES (?, ?)", (job_id, json.dumps(payload)))


def _too_old(date: str) -> bool:
    try:
        return datetime.now() - datetime.strptime(date, "%m/%d/%Y") > REAPPLY_AFTER
    except ValueError:
        return False


def push() -> int:
    """Send finished applications to the sheet. Unsent rows stay queued."""
    config = tracker_config()
    if not config:
        return 0
    with _transaction() as conn:
        rows = conn.execute("SELECT job_id, payload FROM outbox WHERE sent = 0 ORDER BY job_id").fetchall()
    for row in rows:
        job = json.loads(row["payload"])
        _call(config, job.pop("action"), job=job)
        with _transaction() as conn:
            conn.execute("UPDATE outbox SET sent = 1 WHERE job_id = ?", (row["job_id"],))
    return len(rows)


def pull() -> int:
    """Replace the imported history with what the sheet says now."""
    config = tracker_config()
    if not config:
        return 0
    reply = _call(config, "list")
    rows = [r for r in reply["rows"] if not _too_old(r["date"])]
    with _transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE bot = ?", (TRACKER,))
        for n, r in enumerate(rows):
            urls = [u.rstrip(".,;)'\"") for u in re.findall(r"https?://[^\s<>]+", " ".join((r["company"], r["title"], r["notes"])))]
            _save(conn, TRACKER, str(n), urls, r["company"], r["title"], "applied")
        ours = {_remote_id(r["bot"], r["ref"]) for r in conn.execute("SELECT bot, ref FROM jobs WHERE bot != ?", (TRACKER,))}
        for c in reply["claims"]:
            if c["id"] not in ours and _active(c):
                _save(conn, TRACKER, f"claim {c['row']}", c["url"].split(), c["company"], c["title"],
                      "in_progress" if c["status"] == "applying" else "unsure")
    return len(rows)


def sync() -> None:
    """Send, then fetch. Raises TrackerError if a connected sheet is unreachable."""
    push()
    pull()


def connect(url: str, token: str) -> int:
    if not url.startswith("https://script.google.com/"):
        raise TrackerError("the URL should start with https://script.google.com/")
    config = {"url": url, "token": token}
    _call(config, "list")
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.write_text(json.dumps(config))
    return pull()


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("check")
    a = sub.add_parser("add")
    for s in (c, a):
        s.add_argument("url")
        s.add_argument("--company", default="")
        s.add_argument("--title", default="")
    sub.add_parser("connect")
    sub.add_parser("sync")
    sub.add_parser("remove").add_argument("id", type=int)
    args = p.parse_args(argv)

    if args.cmd == "list":
        with _transaction() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM jobs WHERE bot != ? ORDER BY id", (TRACKER,))]
            imported = conn.execute("SELECT COUNT(*) FROM jobs WHERE bot = ?", (TRACKER,)).fetchone()[0]
        for r in rows:
            print(f"#{r['id']:<4} {r['status']:<12} {r['updated'][:10]}  {r['bot']:<22} {r['company'] or '?'} - {r['title'] or '?'}  {r['url']}")
        print(f"({len(rows)} jobs, plus {imported} from the tracker)")
    elif args.cmd == "check":
        row = find([args.url], args.company, args.title)
        print(describe(row) if row else "new")
    elif args.cmd == "add":
        row = claim("you", args.url, [args.url], args.company, args.title)
        if row:
            print(f"already logged: {describe(row)}")
            return 1
        finish("you", args.url, [args.url], args.company, args.title)
        print("recorded as applied")
        push()
    elif args.cmd == "connect":
        import getpass
        url = input("Web app URL: ").strip()
        print(f"Connected. {connect(url, getpass.getpass('Token (hidden): ').strip())} past applications imported.")
    elif args.cmd == "sync":
        if not tracker_config():
            print("no tracker connected")
            return 1
        sync()
        print("synced")
    else:
        with _transaction() as conn:
            row = conn.execute("SELECT bot, ref FROM jobs WHERE id = ?", (args.id,)).fetchone()
            gone = conn.execute("DELETE FROM jobs WHERE id = ?", (args.id,)).rowcount
        if row:
            _unclaim(row["bot"], row["ref"])
        print("removed" if gone else f"no record #{args.id}")
        return 0 if gone else 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except TrackerError as error:
        sys.exit(f"error: {error}")
