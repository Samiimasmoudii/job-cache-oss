"""SQLite persistence for jobs. Single-file DB, zero setup."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from models import JOB_COLUMNS, Job

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "data", "jobs.db")

# Statuses that mean the user has engaged — a re-harvest must not downgrade them.
ENGAGED = {"queued", "materials_ready", "applied", "interview", "offer", "rejected"}
# Statuses shown in the Applications tab (the tracker).
TRACKED = ["queued", "materials_ready", "applied", "interview", "offer", "rejected"]
# Statuses a re-harvest may auto-close (i.e. already out of the browse view).
HIDDEN = ("closed", "dismissed", "archived")
# Hidden from the Jobs browse view: anything you've acted on. The Jobs page is the
# discovery inbox of NEW matches (status 'interested'); once a job is queued, has
# materials, is applied, progressed, rejected, or dismissed, it lives in Queue /
# Applications and drops out of browse.
BROWSE_HIDDEN = ("queued", "materials_ready", "applied", "interview", "offer", "rejected", "closed",
                 "dismissed", "archived")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    company TEXT, ats_type TEXT, ats_job_id TEXT,
    title TEXT, location_raw TEXT, city TEXT,
    description TEXT, apply_url TEXT, role_family TEXT,
    is_startup INTEGER, sponsorship TEXT,
    seniority TEXT, req_years INTEGER,
    match_score REAL, match_reasons TEXT, status TEXT,
    first_seen TEXT, last_seen TEXT, posted_at TEXT,
    starred INTEGER DEFAULT 0, notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(match_score DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, job_id TEXT, action TEXT, features TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_action ON events(action);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    ts TEXT, job_id TEXT, company TEXT,
    question TEXT, answer TEXT, status TEXT
);
CREATE INDEX IF NOT EXISTS idx_questions_ts ON questions(ts);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # WAL: readers don't block behind a writer's commit, and commits are far
    # cheaper (append to the WAL file instead of rewriting the rollback
    # journal) — this dashboard does frequent small writes alongside reads.
    conn.execute("PRAGMA journal_mode=WAL")
    # Under WAL, NORMAL skips the fsync on each commit (only checkpoints sync):
    # still safe from corruption and from an app crash; a power cut can lose
    # the last few commits. Each click's commit drops from ~2.3 ms to ~0.2 ms.
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add newer columns to a pre-existing DB without dropping rows/statuses."""
    cols = {d[1] for d in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    if "seniority" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN seniority TEXT")
    if "req_years" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN req_years INTEGER")
    if "starred" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN starred INTEGER DEFAULT 0")
    if "notes" not in cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN notes TEXT DEFAULT ''")
    conn.commit()


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    _migrate(conn)
    normalize_posted_dates(conn)
    _run_versioned_migrations(conn)
    conn.commit()


# One-off data repairs, each run exactly once per database. PRAGMA user_version
# records how many have run; append new ones to the end, never reorder.
def _run_versioned_migrations(conn: sqlite3.Connection) -> None:
    # reclassify_jobs runs twice on purpose: v2 = engineering-only rules,
    # v3 = every field (design, writing, ...) and skills read from the CV.
    migrations = [repair_arbeitnow_apply_urls, reclassify_jobs, reclassify_jobs, add_company_index,
                  add_starred_index, drop_posted_at_index]
    done = conn.execute("PRAGMA user_version").fetchone()[0]
    for i, step in enumerate(migrations[done:], start=done + 1):
        step(conn)
        conn.execute(f"PRAGMA user_version = {int(i)}")
        conn.commit()


def add_company_index(conn: sqlite3.Connection) -> int:
    """mark_closed() runs once per company on every harvest; without this index
    each run scanned the whole table, descriptions included."""
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company)")
    return 0


def add_starred_index(conn: sqlite3.Connection) -> int:
    """The dashboard counts starred jobs every 15 s (/api/stats). starred sits
    after description in each row, so the count read every description's
    overflow pages. A full index, not a partial one (WHERE starred=1): SQLite
    planned a cached "starred=?" statement for the partial index when bound to
    1, then reused that plan for 0 and returned no rows."""
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_starred ON jobs(starred)")
    return 0


def drop_posted_at_index(conn: sqlite3.Connection) -> int:
    """No query used idx_jobs_posted_at (the feed is read in score order and
    re-sorted by date in Python), yet every harvest upsert maintained it:
    re-harvesting 20,000 jobs ran ~7% slower with it."""
    conn.execute("DROP INDEX IF EXISTS idx_jobs_posted_at")
    return 0


def reclassify_jobs(conn: sqlite3.Connection) -> int:
    """Re-run role family, seniority and match score for every saved job with
    the current rules. Role families used to come from substring matches over
    the whole description ("rag" in "storage", any AI company's boilerplate),
    which tagged sales, recruiting and executive roles as engineering ones."""
    import prefs as prefs_mod
    from normalize import classify_role_family
    from ranker import score_job
    from seniority import classify_seniority, extract_required_years

    rank = prefs_mod.ranking_args(prefs_mod.load_structured())
    rows = conn.execute("SELECT id, title, description, posted_at FROM jobs").fetchall()
    updates = []
    for r in rows:
        title, desc = r["title"] or "", r["description"] or ""
        score, reasons = score_job(title, desc, r["posted_at"], **rank)
        updates.append((classify_role_family(title, desc), classify_seniority(title, desc),
                        extract_required_years(desc), score, json.dumps(reasons), r["id"]))
    conn.executemany("UPDATE jobs SET role_family=?, seniority=?, req_years=?, match_score=?, "
                     "match_reasons=? WHERE id=?", updates)
    return len(updates)


def queue_added_at(conn: sqlite3.Connection, ids: List[str]) -> dict:
    """When each job was last put in the queue (its latest "queue" event),
    falling back to when it was first harvested."""
    if not ids:
        return {}
    ph = ",".join("?" for _ in ids)
    out = {r["job_id"]: r["ts"] for r in conn.execute(
        f"SELECT job_id, MAX(ts) AS ts FROM events WHERE action='queue' AND job_id IN ({ph}) "
        f"GROUP BY job_id", ids)}
    for r in conn.execute(f"SELECT id, first_seen FROM jobs WHERE id IN ({ph})", ids):
        out.setdefault(r["id"], r["first_seen"])
    return out


def queued_before(conn: sqlite3.Connection, before: Optional[str], statuses) -> List[dict]:
    """Jobs in `statuses` that were added to the queue before `before` (an ISO
    date or timestamp; None means any time)."""
    statuses = list(statuses)
    if not statuses:
        return []
    jobs = [Job.row_to_dict(r) for r in conn.execute(
        f"SELECT * FROM jobs WHERE status IN ({','.join('?' for _ in statuses)})", statuses)]
    added = queue_added_at(conn, [j["id"] for j in jobs])
    for j in jobs:
        j["queued_at"] = added.get(j["id"])
    if before:
        jobs = [j for j in jobs if (j["queued_at"] or "") < before]
    return jobs


def archive_jobs(conn: sqlite3.Connection, jobs: List[dict]) -> int:
    """Archive jobs: out of the Queue and the Jobs feed, materials kept. Not a
    "not interested" signal (the learned model ignores this status). Commits."""
    for j in jobs:
        conn.execute("UPDATE jobs SET status='archived' WHERE id=?", (j["id"],))
        log_event(conn, j["id"], "archive",
                  {k: j.get(k) for k in ("company", "role_family", "city", "seniority",
                                         "is_startup", "sponsorship", "match_score")})
    conn.commit()
    return len(jobs)


def repair_arbeitnow_apply_urls(conn: sqlite3.Connection) -> int:
    """Point Arbeitnow jobs whose saved apply link is clearly not an application
    (Arbeitnow's own footer pages on its non-.com sites, privacy-notice PDFs,
    "how it works" pages, ...) back at the job's own Arbeitnow page, whose Apply
    button the app follows to the real form on open. Links that already look
    like a posting or form are left alone. Returns how many rows changed."""
    from urllib.parse import urlparse
    from adapters.arbeitnow import listing_url
    from normalize import is_arbeitnow_url, looks_like_application_url

    rows = conn.execute(
        "SELECT id, company, ats_job_id, apply_url FROM jobs WHERE ats_type='arbeitnow'").fetchall()
    fixes = []
    for r in rows:
        url = r["apply_url"] or ""
        if is_arbeitnow_url(url):
            if "/jobs/companies/" in urlparse(url).path:
                continue  # already the job's own page (or its /apply route)
            host = urlparse(url).netloc  # keep the job's country site
        elif looks_like_application_url(url):
            continue
        else:
            host = "www.arbeitnow.com"
        if not r["ats_job_id"]:
            continue
        fixes.append((listing_url(r["company"], r["ats_job_id"], host), r["id"]))
    if fixes:
        conn.executemany("UPDATE jobs SET apply_url=? WHERE id=?", fixes)
    return len(fixes)


# A posted_at already in normalize.ISO_UTC_FORMAT. Anything else (epoch
# seconds/millis, other offsets, bare dates) predates normalization at harvest
# time and sorts wrong as text, so it gets rewritten once.
_CANONICAL_DATE_GLOB = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]+00:00"


def normalize_posted_dates(conn: sqlite3.Connection) -> int:
    """Rewrite non-canonical posted_at values in place. Cheap no-op once done."""
    from normalize import normalize_posted_at
    rows = conn.execute(
        "SELECT id, posted_at FROM jobs WHERE posted_at IS NOT NULL AND posted_at NOT GLOB ?",
        (_CANONICAL_DATE_GLOB,)).fetchall()
    if rows:
        conn.executemany("UPDATE jobs SET posted_at=? WHERE id=?",
                         [(normalize_posted_at(r["posted_at"]), r["id"]) for r in rows])
    return len(rows)


def backfill_seniority(conn: sqlite3.Connection) -> int:
    """Populate seniority/req_years for rows that predate those columns. No network."""
    from seniority import classify_seniority, extract_required_years
    rows = conn.execute(
        "SELECT id, title, description FROM jobs WHERE seniority IS NULL").fetchall()
    for r in rows:
        conn.execute(
            "UPDATE jobs SET seniority=?, req_years=? WHERE id=?",
            (classify_seniority(r["title"], r["description"] or ""),
             extract_required_years(r["description"] or ""), r["id"]),
        )
    conn.commit()
    return len(rows)


def upsert_jobs(conn: sqlite3.Connection, jobs: List[Job]) -> int:
    """Does not commit: harvest() writes every company in one transaction."""
    now = _now()
    placeholders = ", ".join("?" for _ in JOB_COLUMNS)
    updates = ", ".join(f"{c}=excluded.{c}" for c in JOB_COLUMNS
                        if c not in ("id", "first_seen", "status"))
    sql = (
        f"INSERT INTO jobs ({', '.join(JOB_COLUMNS)}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {updates}, last_seen=excluded.last_seen, "
        # A posting the board lists again is open again.
        f"status=CASE WHEN jobs.status='closed' THEN 'interested' ELSE jobs.status END"
    )
    rows = []
    for job in jobs:
        row = job.to_row()
        row["first_seen"] = now
        row["last_seen"] = now
        rows.append([row[c] for c in JOB_COLUMNS])
    conn.executemany(sql, rows)
    return len(jobs)


def mark_closed(conn: sqlite3.Connection, company: str, active_ids: List[str]) -> None:
    """A posting that vanished from this company's ATS listing is closed —
    unless it's already engaged (queued/applied/...) or already hidden
    (closed/dismissed), in which case leave it alone. One UPDATE instead of
    a SELECT-then-loop-of-UPDATEs. Does not commit, like upsert_jobs()."""
    exclude = ENGAGED | set(HIDDEN)
    id_ph = ",".join("?" for _ in active_ids)
    status_ph = ",".join("?" for _ in exclude)
    conn.execute(
        f"UPDATE jobs SET status='closed' WHERE company=? AND id NOT IN ({id_ph}) "
        f"AND status NOT IN ({status_ph})",
        [company, *active_ids, *exclude])


def _jobs_where(city: Optional[str] = None, role_family: Optional[str] = None,
                 sponsorship: Optional[str] = None, startup: Optional[bool] = None,
                 status: Optional[str] = None, level: str = "all",
                 starred: Optional[bool] = None, q: Optional[str] = None,
                 feed: Optional[dict] = None):
    clauses, params = [], []
    if feed:
        # The Jobs feed's quality bar (prefs.feed_filters): roles in the
        # chosen fields, a minimum match score, a maximum age.
        fams = feed.get("families") or []
        titles = [t for t in (feed.get("titles") or []) if str(t).strip()]
        if fams:
            fam_sql = f"role_family IN ({','.join('?' for _ in fams)})"
            title_sql = " OR ".join("(' ' || lower(title) || ' ') LIKE ?" for _ in titles)
            clauses.append(f"({fam_sql}{' OR ' + title_sql if titles else ''})")
            params.extend(fams)
            params.extend(f"% {str(t).lower().strip()} %" for t in titles)
        locs = feed.get("locations") or []
        if locs:
            clauses.append(f"city IN ({','.join('?' for _ in locs)})"); params.extend(locs)
        else:
            clauses.append("role_family IS NOT NULL")
        if feed.get("min_score"):
            clauses.append("match_score >= ?"); params.append(float(feed["min_score"]))
        if feed.get("max_age_days"):
            cutoff = (datetime.now(timezone.utc) - timedelta(days=int(feed["max_age_days"]))
                      ).strftime("%Y-%m-%dT%H:%M:%S+00:00")
            # Undated postings count by when a harvest last saw them.
            clauses.append("(posted_at >= ? OR (posted_at IS NULL AND last_seen >= ?))")
            params.extend([cutoff, cutoff])
    if city:
        clauses.append("city=?"); params.append(city)
    if role_family:
        clauses.append("role_family=?"); params.append(role_family)
    if sponsorship:
        clauses.append("sponsorship=?"); params.append(sponsorship)
    if startup is not None:
        clauses.append("is_startup=?"); params.append(1 if startup else 0)
    if status:
        clauses.append("status=?"); params.append(status)
    else:
        clauses.append(f"status NOT IN ({','.join('?' for _ in BROWSE_HIDDEN)})")
        params.extend(BROWSE_HIDDEN)
    # Experience fit ("your level"): from the Experience preference when the
    # feed filters are given (prefs.level_filter), else early-to-mid career.
    if level == "suitable":
        sens = (feed or {}).get("seniorities") or ["junior", "mid"]
        max_years = (feed or {}).get("max_years", 5) if feed else 5
        clauses.append(f"(seniority IS NULL OR seniority IN ({','.join('?' for _ in sens)}))")
        params.extend(sens)
        if max_years is not None:
            clauses.append("(req_years IS NULL OR req_years<=?)"); params.append(int(max_years))
    elif level == "junior":
        clauses.append("seniority='junior'")
    if starred is not None:
        clauses.append("starred=?"); params.append(1 if starred else 0)
    if q:
        # SQLite's LIKE is case-insensitive for ASCII (matches the old
        # Python .lower() behaviour); non-ASCII case-folding differs, an
        # accepted trade-off for pushing the filter into SQL.
        clauses.append("(title LIKE ? OR company LIKE ?)")
        like = f"%{q}%"
        params.extend([like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def get_jobs(conn: sqlite3.Connection, city: Optional[str] = None,
             role_family: Optional[str] = None, sponsorship: Optional[str] = None,
             startup: Optional[bool] = None, status: Optional[str] = None,
             level: str = "all", sort: str = "score",
             starred: Optional[bool] = None, q: Optional[str] = None,
             feed: Optional[dict] = None) -> List[dict]:
    where, params = _jobs_where(city, role_family, sponsorship, startup, status, level, starred, q, feed)
    order = {"score": "match_score DESC", "date": "posted_at DESC",
             "company": "company ASC"}.get(sort, "match_score DESC")
    cur = conn.execute(f"SELECT * FROM jobs {where} ORDER BY {order}", params)
    return [Job.row_to_dict(r) for r in cur.fetchall()]


def count_jobs(conn: sqlite3.Connection, city: Optional[str] = None,
               role_family: Optional[str] = None, sponsorship: Optional[str] = None,
               startup: Optional[bool] = None, status: Optional[str] = None,
               level: str = "all", starred: Optional[bool] = None, q: Optional[str] = None,
               feed: Optional[dict] = None) -> int:
    where, params = _jobs_where(city, role_family, sponsorship, startup, status, level, starred, q, feed)
    row = conn.execute(f"SELECT count(*) c FROM jobs {where}", params).fetchone()
    return row["c"]


def get_tracked(conn: sqlite3.Connection) -> List[dict]:
    cur = conn.execute(
        f"SELECT * FROM jobs WHERE status IN ({','.join('?' for _ in TRACKED)}) "
        f"ORDER BY company ASC, match_score DESC", TRACKED)
    return [Job.row_to_dict(r) for r in cur.fetchall()]


def get_job(conn: sqlite3.Connection, job_id: str) -> Optional[dict]:
    cur = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,))
    row = cur.fetchone()
    return Job.row_to_dict(row) if row else None


def set_status(conn: sqlite3.Connection, job_id: str, status: str) -> bool:
    """Does not commit — callers that pair this with log_event() commit once
    for both, instead of two round trips to disk for one user action."""
    cur = conn.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
    return cur.rowcount > 0


def promote_ready(conn: sqlite3.Connection, ids: List[str]) -> int:
    """Bulk-promote queued/interested jobs to materials_ready in one UPDATE
    instead of a SELECT-then-loop-of-UPDATEs (used by app._reconcile, which
    runs on most requests, so it needs to be cheap)."""
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    cur = conn.execute(
        f"UPDATE jobs SET status='materials_ready' WHERE id IN ({placeholders}) "
        f"AND status IN ('queued','interested')", list(ids))
    conn.commit()
    return cur.rowcount


def set_starred(conn: sqlite3.Connection, job_id: str, starred: bool) -> bool:
    cur = conn.execute("UPDATE jobs SET starred=? WHERE id=?", (1 if starred else 0, job_id))
    conn.commit()
    return cur.rowcount > 0


def set_notes(conn: sqlite3.Connection, job_id: str, notes: str) -> bool:
    cur = conn.execute("UPDATE jobs SET notes=? WHERE id=?", (notes, job_id))
    conn.commit()
    return cur.rowcount > 0


def set_apply_url(conn: sqlite3.Connection, job_id: str, apply_url: str) -> bool:
    cur = conn.execute("UPDATE jobs SET apply_url=? WHERE id=?", (apply_url, job_id))
    conn.commit()
    return cur.rowcount > 0


def log_event(conn: sqlite3.Connection, job_id: str, action: str, features: Optional[dict] = None) -> None:
    """Append a decision/interaction to the events log (fuel for the learning
    model). Does not commit — see set_status()."""
    import json as _json
    conn.execute(
        "INSERT INTO events (ts, job_id, action, features) VALUES (?,?,?,?)",
        (_now(), job_id, action, _json.dumps(features or {}, ensure_ascii=False)),
    )


def all_jobs(conn: sqlite3.Connection) -> List[dict]:
    """Every job regardless of status, full columns — used for the /api/export
    backup and for computing the Insights funnel over every status."""
    cur = conn.execute("SELECT * FROM jobs")
    return [Job.row_to_dict(r) for r in cur.fetchall()]


_TRAINING_COLUMNS = "role_family, city, seniority, is_startup, sponsorship, company, title, description, status, starred"


def training_jobs(conn: sqlite3.Connection, statuses) -> List[dict]:
    """Rows the preference model can actually learn from — labeled by status,
    or starred (which counts as positive regardless of status, see
    learn._label) — and only the columns features()/_label() need, not every
    column on the table. Training re-tokenizes title+description for every
    row, so trimming both the row count and the column count matters."""
    statuses = list(statuses)
    status_ph = ",".join("?" for _ in statuses)
    cur = conn.execute(
        f"SELECT {_TRAINING_COLUMNS} FROM jobs WHERE starred=1 OR status IN ({status_ph})",
        statuses)
    return [dict(r) for r in cur.fetchall()]


def recent_events(conn: sqlite3.Connection, limit: int = 500) -> List[dict]:
    cur = conn.execute(
        "SELECT ts, job_id, action, features FROM events ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in cur.fetchall()]


def applied_events(conn: sqlite3.Connection) -> List[dict]:
    """First 'marked applied' timestamp per job. A job's status can move on to
    interview/offer/rejected afterwards without losing the day it was actually
    applied to, so this reads the event log (the source of truth for when a
    status change happened) rather than the jobs table's current status."""
    cur = conn.execute(
        "SELECT job_id, MIN(ts) AS ts FROM events WHERE action='status:applied' GROUP BY job_id")
    return [dict(r) for r in cur.fetchall()]


# --- application Q&A --------------------------------------------------------
def add_question(conn: sqlite3.Connection, qid: str, question: str,
                 job_id: Optional[str], company: Optional[str]) -> dict:
    conn.execute(
        "INSERT INTO questions (id, ts, job_id, company, question, answer, status) "
        "VALUES (?,?,?,?,?,NULL,'pending')",
        (qid, _now(), job_id, company, question))
    conn.commit()
    return get_question(conn, qid)


def get_question(conn: sqlite3.Connection, qid: str) -> Optional[dict]:
    r = conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    return dict(r) if r else None


def get_questions(conn: sqlite3.Connection) -> List[dict]:
    cur = conn.execute("SELECT * FROM questions ORDER BY ts ASC")
    return [dict(r) for r in cur.fetchall()]


def set_answer(conn: sqlite3.Connection, qid: str, answer: str) -> bool:
    cur = conn.execute(
        "UPDATE questions SET answer=?, status='answered' WHERE id=?", (answer, qid))
    conn.commit()
    return cur.rowcount > 0


def delete_question(conn: sqlite3.Connection, qid: str) -> bool:
    cur = conn.execute("DELETE FROM questions WHERE id=?", (qid,))
    conn.commit()
    return cur.rowcount > 0

