"""Browser companion: the optional extension that notices when you actually
submit an application on an employer's site and marks the job applied.

The dashboard can't see that itself: apply pages load in an iframe or a
pop-out on the employer's own origin, and browsers stop one site reading
another's requests. The extension runs inside those pages, recognises each
system's confirmation page, and calls the endpoints in app.py with a pairing
token, so no other website can mark your jobs.

This module holds the parts that don't need HTTP: the token, matching a page
URL to a stored job, and recording / undoing an automatic "applied".
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from typing import Optional, Tuple
from urllib.parse import parse_qs, urlparse

from queue_io import read_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Its own file, not data/config.json: config is included in Export, and the
# token must never leave this machine. data/*.json is gitignored.
TOKEN_PATH = os.path.join(ROOT, "data", "companion.json")

# Statuses an automatic "applied" never overwrites: the job is already past it.
PAST_APPLIED = {"applied", "interview", "offer", "rejected"}
# When several stored jobs share one posting, prefer the one you're working on.
_STATUS_PRIORITY = ["materials_ready", "queued", "interested", "applied", "interview",
                    "offer", "rejected", "closed", "dismissed"]
# Trailing path parts that are steps of the same posting, not a different one.
_STEP_SUFFIXES = {"apply", "application", "thanks", "thank-you", "thankyou", "confirmation",
                  "success", "submitted", "complete", "done"}


# --- pairing token ---------------------------------------------------------------
def _read() -> dict:
    """The token file, or {} if it is missing, corrupt or holds a non-string token."""
    data = read_json(TOKEN_PATH)
    return data if isinstance(data.get("token"), str) else {}


def new_token() -> str:
    token = secrets.token_urlsafe(24)
    os.makedirs(os.path.dirname(TOKEN_PATH), exist_ok=True)
    with open(TOKEN_PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"token": token}, f)
    os.replace(TOKEN_PATH + ".tmp", TOKEN_PATH)  # never a half-written token
    return token


def get_token() -> str:
    """The current pairing token, created on first use."""
    return _read().get("token") or new_token()


def check_token(given: Optional[str]) -> bool:
    token = _read().get("token")
    if not (token and given):
        return False
    return hmac.compare_digest(token.encode("utf-8"), given.encode("utf-8"))  # bytes: non-ASCII can't crash


# --- matching a page to a job ---------------------------------------------------------
def posting_key(url: Optional[str]) -> Optional[Tuple[str, ...]]:
    """A stable identity for the posting a URL belongs to, so the apply page,
    its /thanks or /confirmation page, and the URL we stored at harvest time
    all compare equal. None for anything that isn't an http(s) URL."""
    if not url:
        return None
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        return None
    host = u.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    segs = [s for s in u.path.split("/") if s]
    low = [s.lower() for s in segs]
    query = parse_qs(u.query)

    gh = (query.get("gh_jid") or [None])[0]
    if gh and gh.isdigit():  # company careers pages that embed Greenhouse
        return ("greenhouse", gh)
    if host.endswith("greenhouse.io"):
        if "jobs" in low:
            i = low.index("jobs")
            if i + 1 < len(segs) and segs[i + 1].isdigit():
                return ("greenhouse", segs[i + 1])
        token = (query.get("token") or [None])[0]
        if token and token.isdigit():  # boards.greenhouse.io/embed/job_app?token=...
            return ("greenhouse", token)
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and len(segs) >= 2:
        return ("lever", low[0], low[1])
    if host == "jobs.ashbyhq.com" and len(segs) >= 2:
        return ("ashby", low[0], low[1])
    if host.endswith("workable.com") and "j" in low:
        i = low.index("j")
        if i + 1 < len(segs):
            return ("workable", segs[i + 1].upper())
    if host.endswith("recruitee.com") and "o" in low:
        i = low.index("o")
        if i + 1 < len(segs):
            return ("recruitee", host, low[i + 1])
    if host == "jobs.smartrecruiters.com" and len(segs) >= 2:
        digits = "".join(ch for ch in segs[1].split("-")[0] if ch.isdigit())
        if digits:
            return ("smartrecruiters", low[0], digits)
    while low and low[-1] in _STEP_SUFFIXES:
        low.pop()
    return (host, "/".join(low))


def find_job(conn, url: str) -> Optional[dict]:
    """The stored job whose apply URL is the same posting as `url`, if any."""
    key = posting_key(url)
    if key is None:
        return None
    matches = []
    for r in conn.execute(
            "SELECT id, company, title, status, apply_url FROM jobs WHERE apply_url IS NOT NULL"):
        if posting_key(r["apply_url"]) == key:
            matches.append(dict(r))
    if not matches:
        return None
    rank = {s: i for i, s in enumerate(_STATUS_PRIORITY)}
    matches.sort(key=lambda j: rank.get(j["status"], len(rank)))
    return matches[0]


# --- recording -----------------------------------------------------------------------
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_applied(conn, job: dict, signal: str, auto: bool, snapshot: dict) -> dict:
    """Mark `job` applied because the extension saw a submit. Never moves a job
    backwards (one already applied / interviewing / ... is left alone). Logs the
    same `status:applied` event a manual click does, so the week strip and the
    learned model count it, plus a `companion_applied` event the dashboard turns
    into an "Undo" toast. Commits."""
    previous = job.get("status")
    if previous in PAST_APPLIED:
        return {"ok": True, "changed": False, "job": job, "previous_status": previous}
    ts = _now()
    conn.execute("UPDATE jobs SET status='applied' WHERE id=?", (job["id"],))
    conn.execute("INSERT INTO events (ts, job_id, action, features) VALUES (?,?,?,?)",
                 (ts, job["id"], "status:applied", json.dumps(snapshot, ensure_ascii=False)))
    conn.execute("INSERT INTO events (ts, job_id, action, features) VALUES (?,?,?,?)",
                 (ts, job["id"], "companion_applied",
                  json.dumps({"signal": signal, "auto": bool(auto), "previous_status": previous,
                              "company": job.get("company"), "title": job.get("title")},
                             ensure_ascii=False)))
    conn.commit()
    return {"ok": True, "changed": True, "job": {**job, "status": "applied"},
            "previous_status": previous}


def undo_applied(conn, job_id: str) -> Optional[dict]:
    """Reverse the latest companion "applied" for this job: restore the status
    it had and delete the `status:applied` event that mark logged, so it no
    longer counts as applied anywhere. Only applies while the job is still
    'applied' (if you've since moved it on, that's your decision, not ours).
    Returns the job, or None when there is nothing to undo. Commits."""
    job = conn.execute("SELECT id, company, title, status FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job or job["status"] != "applied":
        return None
    ev = conn.execute(
        "SELECT id, ts, features FROM events WHERE job_id=? AND action='companion_applied' "
        "ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
    if not ev:
        return None
    previous = (json.loads(ev["features"] or "{}").get("previous_status") or "interested")
    conn.execute("UPDATE jobs SET status=? WHERE id=?", (previous, job_id))
    conn.execute("DELETE FROM events WHERE job_id=? AND action='status:applied' AND ts=?",
                 (job_id, ev["ts"]))
    conn.execute("UPDATE events SET action='companion_undone' WHERE id=?", (ev["id"],))
    conn.commit()
    return {**dict(job), "status": previous}


def recent(conn, since: Optional[str], limit: int = 20) -> dict:
    """Companion marks newer than the `since` cursor, oldest first, for the
    dashboard's Undo toasts. Without a cursor it returns no events, just a
    cursor at the latest mark, so a freshly opened dashboard doesn't replay
    old ones. Pass the returned cursor back on the next poll."""
    if not since:
        row = conn.execute("SELECT MAX(ts) AS ts FROM events WHERE action='companion_applied'").fetchone()
        return {"events": [], "cursor": (row["ts"] if row and row["ts"] else _now())}
    rows = conn.execute(
        "SELECT ts, job_id, features FROM events WHERE action='companion_applied' AND ts > ? "
        "ORDER BY ts ASC, id ASC LIMIT ?", (since, limit)).fetchall()
    out = []
    for r in rows:
        f = json.loads(r["features"] or "{}")
        out.append({"ts": r["ts"], "job_id": r["job_id"], "company": f.get("company"),
                    "title": f.get("title"), "signal": f.get("signal"), "auto": f.get("auto")})
    return {"events": out, "cursor": out[-1]["ts"] if out else since}
