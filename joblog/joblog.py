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

URL identity rules adapted from LuizFelipeBarbosa/job-application-skill (MIT).
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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
"""


# ---------------------------------------------------------------- identity

def norm_text(text: str | None) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").lower()).strip()


def norm_company(name: str | None) -> str:
    words = norm_text(name).split()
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
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'keys_key'").fetchone():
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


def _find(conn, urls, company, title) -> list[dict]:
    keys = {k for k in map(job_key, urls) if k}
    company, title = norm_company(company), norm_text(title)
    found = []
    for row in conn.execute("SELECT * FROM jobs ORDER BY id"):
        shared = keys & {r["key"] for r in conn.execute("SELECT key FROM keys WHERE job_id = ?", (row["id"],))}
        same_title = bool(title) and norm_text(row["title"]) == title
        by_url = any(not _is_generic(k) or same_title for k in shared)
        by_name = same_title and bool(company) and norm_company(row["company"]) == company
        if by_url or by_name:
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


def finish(bot: str, ref: str, urls, company="", title="", status="applied") -> None:
    """Record the outcome: 'applied', or 'unsure' if it may have been submitted."""
    if status not in ("applied", "unsure"):
        raise ValueError(f"invalid status: {status}")
    with _transaction() as conn:
        _save(conn, bot, ref, urls, company, title, status)


def release(bot: str, ref: str) -> None:
    """Drop a claim after an attempt that definitely did not submit."""
    with _transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE bot = ? AND ref = ? AND status = 'in_progress'", (bot, ref))


def describe(row: dict) -> str:
    return f"{row['status']} by {row['bot']} (shared log #{row['id']}: {row['company'] or '?'} - {row['title'] or '?'})"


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
    sub.add_parser("remove").add_argument("id", type=int)
    args = p.parse_args(argv)

    if args.cmd == "list":
        with _transaction() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id")]
        for r in rows:
            print(f"#{r['id']:<4} {r['status']:<12} {r['updated'][:10]}  {r['bot']:<22} {r['company'] or '?'} - {r['title'] or '?'}  {r['url']}")
        print(f"({len(rows)} jobs)")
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
    else:
        with _transaction() as conn:
            gone = conn.execute("DELETE FROM jobs WHERE id = ?", (args.id,)).rowcount
        print("removed" if gone else f"no record #{args.id}")
        return 0 if gone else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
