"""FastAPI app: REST API + serves the static dashboard. Run: uvicorn app:app"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.request
import urllib.error
import uuid
from typing import Optional
from urllib.parse import urljoin, urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import access
import ai_engine
import cv_import
import companion
import db
import netsafe
import http_util
from normalize import is_arbeitnow_url, normalize_posted_at
import queue_io
import tracker
import harvester
import learn
from models import JOB_COLUMNS
import prefs as prefs_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(ROOT, "frontend")
CONFIG_PATH = os.path.join(ROOT, "data", "config.json")

VALID_STATUSES = {
    "interested", "queued", "materials_ready", "applied",
    "interview", "offer", "rejected", "closed", "dismissed", "archived",
}

# No /docs, /redoc or /openapi.json: they load CDN scripts onto this origin,
# which holds the CV, and nobody needs them to use the dashboard.
app = FastAPI(title="job cache", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def _no_store(request, call_next):
    """Local dev tool: never let a browser serve a stale/empty cached page.

    Also the access gate (access.py): only this computer's own browser, unless
    local-network access was switched on with JOB_CACHE_LAN=1, and never a
    request another website or a sandboxed frame fires at us."""
    lan = access.lan_enabled()
    token_ok = False
    from_query = False
    if lan:
        tok = access.access_token()
        given = access.given_token(request.headers.get(access.ACCESS_HEADER),
                                   request.cookies.get(access.ACCESS_COOKIE),
                                   request.query_params.get("access"))
        from_query = given == request.query_params.get("access") and given is not None
        token_ok = bool(given) and hmac.compare_digest(given.encode("utf-8"), tok.encode("utf-8"))
    verdict = access.decide(request.method, request.url.path, request.headers.get("host"),
                            request.headers.get("origin"), request.headers.get("sec-fetch-site"),
                            request.client.host if request.client else None,
                            lan=lan, has_access_token=token_ok) \
        or access.body_limit(request.method, request.url.path, request.headers.get("content-length"))
    if verdict:
        return JSONResponse({"detail": verdict[1]}, status_code=verdict[0])
    if lan and token_ok and from_query:
        # Pair once, then drop the token from the address bar, history and any
        # Referer: the cookie carries it from here on.
        rest = request.url.remove_query_params("access").query
        resp = RedirectResponse(access.pairing_location(request.url.path, rest), status_code=303)
        resp.set_cookie(access.ACCESS_COOKIE, request.query_params["access"],
                        httponly=True, samesite="strict")
        return resp
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store, must-revalidate"
    # Nobody may frame the dashboard (clickjacking), and browsers mustn't guess types.
    resp.headers["X-Frame-Options"] = "DENY"
    # JSON and assets run nothing; "/" sets its own nonce policy (_page_csp).
    resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Pragma"] = "no-cache"
    return resp


def _conn():
    return db.connect()


@app.on_event("startup")
def _on_startup() -> None:
    """Schema creation/migration runs once here, not on every request's _conn()."""
    conn = db.connect()
    try:
        db.init_db(conn)
    finally:
        conn.close()


def _reconcile(conn) -> None:
    """Promote queued jobs to materials_ready once Claude has written their
    per-job note. One bulk UPDATE instead of a SELECT + per-job UPDATE loop —
    this runs on most requests, so it needs to be cheap even when there's
    nothing to do."""
    ready = queue_io.done_ids()
    if ready and db.promote_ready(conn, list(ready)):
        learn.invalidate()


# --- re-score saved jobs after the CV or preferences change ------------------
# Scores used to change only at the next harvest, so a new user's feed was
# ranked against nobody in particular until then. Re-scoring every saved job
# takes a few seconds, so it runs on a background thread; a second request
# while one runs just asks for one more pass.
_RESCORE = {"running": False, "again": False}
_RESCORE_LOCK = threading.Lock()


def _rescore_async() -> None:
    with _RESCORE_LOCK:
        if _RESCORE["running"]:
            _RESCORE["again"] = True
            return
        _RESCORE["running"] = True

    def work():
        while True:
            conn = db.connect()
            try:
                db.reclassify_jobs(conn)
                conn.commit()
            except Exception:  # noqa: BLE001 - never crash the server over a re-score
                pass
            finally:
                conn.close()
            learn.invalidate()
            with _RESCORE_LOCK:
                if not _RESCORE["again"]:
                    _RESCORE["running"] = False
                    return
                _RESCORE["again"] = False

    threading.Thread(target=work, daemon=True).start()


def _refresh_csv(conn) -> None:
    try:
        tracker.export_csv(conn)
    except Exception:  # noqa: BLE001 - tracker is best-effort, never break a request
        pass


# Arbeitnow runs one site per country (arbeitnow.com, .fr, .ch, .co.uk, ...);
# normalize.is_arbeitnow_url matches all of them, including two-part TLDs.
_is_arbeitnow_url = is_arbeitnow_url


def _resolve_arbeitnow_apply_url(conn, job: dict) -> None:
    """Arbeitnow doesn't host an application form itself: its own "Apply Now"
    button is a same-site /apply route that either 302s to the real ATS, or
    (for jobs using Arbeitnow's own quick-apply form: name, CV, Apply button,
    nothing else) answers 200 right there. Resolve it once, lazily, the first
    time this job's detail is opened, and cache the result so it's a one-time
    cost per job rather than something every harvest has to pay for.
    """
    url = job.get("apply_url") or ""
    if job.get("ats_type") != "arbeitnow" or not _is_arbeitnow_url(url):
        return
    probe = url.rstrip("/") + "/apply"
    result = http_util.resolve_redirect(probe)
    if result is None:
        return  # network hiccup — leave apply_url as-is, retry on the next open
    status, location = result
    if status in (301, 302, 303, 307, 308) and location:
        dest = urljoin(probe, location)
        if urlparse(dest).netloc and not _is_arbeitnow_url(dest):
            job["apply_url"] = dest
            db.set_apply_url(conn, job["id"], dest)
    elif status == 200:
        # this IS the final page (Arbeitnow's own quick-apply form), not a
        # listing to redirect away from.
        job["apply_url"] = probe
        db.set_apply_url(conn, job["id"], probe)
    # else (404/5xx/...): leave apply_url unchanged.


def _snapshot(job: dict) -> dict:
    return {k: job.get(k) for k in
            ("company", "role_family", "city", "seniority", "is_startup", "sponsorship", "match_score")}


class StatusBody(BaseModel):
    status: str


class NotesBody(BaseModel):
    notes: str


class StarBody(BaseModel):
    starred: bool


class ProfileBody(BaseModel):
    cv: Optional[str] = None
    preferences: Optional[str] = None


class ConfigBody(BaseModel):
    owner_name: Optional[str] = None
    theme: Optional[str] = None


# --- jobs -------------------------------------------------------------------
def _blurb(description: Optional[str]) -> str:
    """Card blurb: the first 300 characters with whitespace collapsed. Only a
    bounded head is split: splitting every full description (~10 KB each) was
    ~70% of the time of a 3,340-job list."""
    return " ".join((description or "")[:1200].split())[:300]


@app.get("/api/jobs")
def list_jobs(city: Optional[str] = None, role_family: Optional[str] = None,
              sponsorship: Optional[str] = None, startup: Optional[bool] = None,
              status: Optional[str] = None, level: str = "suitable", sort: str = "score",
              starred: Optional[bool] = None, q: Optional[str] = None):
    conn = _conn()
    try:
        _reconcile(conn)
        # Browsing (no explicit status) applies the feed's quality bar from
        # the search preferences: chosen fields, minimum score, max age.
        feed = prefs_mod.feed_filters() if not status else None
        jobs = db.get_jobs(conn, city=city, role_family=role_family,
                           sponsorship=sponsorship, startup=startup, status=status,
                           level=level, sort="score", starred=(starred or None), q=q, feed=feed)
        model = learn.load(conn)
        for j in jobs:
            j["learned_score"] = learn.score(j, model)
            j["for_you"] = learn.blended_score(j, model)
            # The full description was ~88% of the payload; the list only needs
            # a card blurb (search covers title/company/location/reasons/blurb).
            # The detail view fetches the whole job from /api/jobs/{id}.
            j["blurb"] = _blurb(j.pop("description", None))
        if sort == "for_you":
            jobs.sort(key=lambda j: j["for_you"], reverse=True)
        elif sort == "date":
            jobs.sort(key=lambda j: j.get("posted_at") or "", reverse=True)
        elif sort == "company":
            jobs.sort(key=lambda j: (j.get("company") or "").lower())
        return {"count": len(jobs), "jobs": jobs, "model_ready": model.get("ready")}
    finally:
        conn.close()


@app.get("/api/rescore")
def rescore_status():
    return {"running": _RESCORE["running"]}


@app.get("/api/stats")
def stats():
    # No _reconcile() here: it's a write, and stats/insights are read-heavy
    # (polled a lot) — reconciling belongs on the endpoints that actually
    # need fresh materials_ready status (/api/jobs, /api/applications).
    conn = _conn()
    try:
        by_status = {r["status"]: r["c"] for r in
                     conn.execute("SELECT status, count(*) c FROM jobs GROUP BY status")}
        browsable = db.count_jobs(conn, level="suitable", feed=prefs_mod.feed_filters())
        starred = conn.execute("SELECT count(*) c FROM jobs WHERE starred=1").fetchone()["c"]
        model = learn.load(conn)
        return {"browsable": browsable, "by_status": by_status,
                "starred": starred, "model_ready": model.get("ready")}
    finally:
        conn.close()


@app.get("/api/insights")
def insights():
    conn = _conn()
    try:
        return learn.insights(conn)
    finally:
        conn.close()


# --- update check -------------------------------------------------------
_VERSION_CACHE = {"checked_at": 0.0, "data": None}
_VERSION_CACHE_TTL = 600  # seconds; a git fetch hits the network, don't do it on every poll


def _git(*args, timeout=6) -> Optional[str]:
    try:
        res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout)
        return res.stdout.strip() if res.returncode == 0 else None
    except Exception:  # noqa: BLE001 - best-effort, git/network may be unavailable
        return None


def _check_update() -> dict:
    """Compare local HEAD to origin/main. Silent (available: False) on any git/network failure."""
    local_sha = _git("rev-parse", "HEAD")
    if not local_sha:
        return {"available": False}
    if _git("fetch", "origin", "main", "--quiet") is None:
        return {"available": False}
    remote_sha = _git("rev-parse", "origin/main")
    if not remote_sha:
        return {"available": False}
    if remote_sha == local_sha:
        return {"available": True, "up_to_date": True}
    behind = _git("rev-list", "--count", f"{local_sha}..origin/main")
    behind_n = int(behind) if behind and behind.isdigit() else None
    if not behind_n:
        # sha differs but origin/main has nothing local doesn't already have
        # (e.g. a local feature branch ahead of main) — nothing to pull.
        return {"available": True, "up_to_date": True}
    return {
        "available": True,
        "up_to_date": False,
        "behind": behind_n,
        "current": local_sha[:7],
        "latest": remote_sha[:7],
    }


@app.get("/api/version")
def version_check():
    now = time.time()
    if _VERSION_CACHE["data"] is None or now - _VERSION_CACHE["checked_at"] > _VERSION_CACHE_TTL:
        _VERSION_CACHE["data"] = _check_update()
        _VERSION_CACHE["checked_at"] = now
    return _VERSION_CACHE["data"]


def _reconcile_questions(conn) -> None:
    """Pull in answers Claude wrote to queue/questions/answered/<id>.md."""
    for qid in queue_io.answered_question_ids():
        q = db.get_question(conn, qid)
        if q and q["status"] == "pending":
            ans = queue_io.read_answered_question(qid)
            if ans:
                db.set_answer(conn, qid, ans)


@app.get("/api/questions/{qid}/ai-prompt")
def question_prompt(qid: str):
    text = queue_io.question_chat_prompt(qid)
    if text is None:
        raise HTTPException(404, "question not waiting")
    return {"prompt": text}


class AnswerBody(BaseModel):
    text: str


@app.post("/api/questions/{qid}/answer")
def question_answer(qid: str, body: AnswerBody):
    problems = queue_io.write_answered_question(qid, body.text)
    if problems:
        return JSONResponse({"ok": False, "problems": problems}, status_code=422)
    conn = _conn()
    try:
        _reconcile_questions(conn)
    finally:
        conn.close()
    return {"ok": True}


@app.post("/api/questions/{qid}/ai-write")
def question_ai_write(qid: str):
    prompt = queue_io.question_chat_prompt(qid)
    if prompt is None:
        raise HTTPException(404, "question not waiting")
    try:
        problems = queue_io.write_answered_question(qid, ai_engine.complete(prompt))
        if problems:
            problems = queue_io.write_answered_question(qid, ai_engine.complete(_retry_prompt(prompt, problems)))
    except ai_engine.AIError as e:
        return _ai_error(e)
    if problems:
        return JSONResponse({"ok": False, "problems": problems}, status_code=422)
    conn = _conn()
    try:
        _reconcile_questions(conn)
    finally:
        conn.close()
    return {"ok": True}


class QuestionBody(BaseModel):
    question: str
    job_id: Optional[str] = None
    job_ids: Optional[list] = None


@app.get("/api/questions")
def list_questions():
    conn = _conn()
    try:
        _reconcile_questions(conn)
        rows = db.get_questions(conn)
        pending = sum(1 for r in rows if r["status"] == "pending")
        return {"questions": rows, "pending": pending, "count": len(rows)}
    finally:
        conn.close()


@app.post("/api/questions")
def create_question(body: QuestionBody):
    q = (body.question or "").strip()
    if not 0 < len(q) <= 5000:
        raise HTTPException(400, "A question should be 1 to 5,000 characters.")
    conn = _conn()
    try:
        qid = uuid.uuid4().hex[:16]
        ids = body.job_ids if body.job_ids else ([body.job_id] if body.job_id else [])
        seen: set = set()
        ids = [i for i in ids if i and not (i in seen or seen.add(i))]  # dedupe, keep order
        jobs = [j for j in (db.get_job(conn, i) for i in ids) if j]
        company = ", ".join(dict.fromkeys(j["company"] for j in jobs)) or None
        primary = jobs[0]["id"] if jobs else None
        row = db.add_question(conn, qid, q, primary, company)
        queue_io.write_question_pending(qid, q, jobs)
        db.log_event(conn, primary or "", "ask_question", {"company": company, "refs": len(jobs)})
        conn.commit()
        return row
    finally:
        conn.close()


@app.delete("/api/questions/{qid}")
def remove_question(qid: str):
    conn = _conn()
    try:
        db.delete_question(conn, qid)
        queue_io.clear_question_files(qid)
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/applications")
def applications():
    conn = _conn()
    try:
        _reconcile(conn)
        rows = db.get_tracked(conn)
        groups = {s: [] for s in db.TRACKED}
        for r in rows:
            groups.setdefault(r["status"], []).append(r)
        return {"count": len(rows), "groups": groups}
    finally:
        conn.close()


@app.get("/api/applications/week")
def applications_week():
    """Timestamps of when jobs were first marked applied — the dashboard's
    'This week' strip buckets these into local calendar days client-side."""
    conn = _conn()
    try:
        events = db.applied_events(conn)
        return {"applied": [e["ts"] for e in events if e["ts"]]}
    finally:
        conn.close()


@app.get("/api/applications.csv")
def applications_csv():
    conn = _conn()
    try:
        path = tracker.export_csv(conn)
        return PlainTextResponse(open(path, encoding="utf-8").read(), media_type="text/csv")
    finally:
        conn.close()


# --- profile + config -------------------------------------------------------
@app.get("/api/profile")
def profile():
    return {"cv": queue_io._read(queue_io.CV_PATH),
            "preferences": queue_io._read(queue_io.PREFS_PATH),
            "preferences_effective": queue_io.read_preferences()}


@app.post("/api/profile")
def save_profile(body: ProfileBody):
    if body.cv is not None:
        with open(queue_io.CV_PATH, "w", encoding="utf-8") as f:
            f.write(body.cv)
    if body.preferences is not None:
        with open(queue_io.PREFS_PATH, "w", encoding="utf-8") as f:
            f.write(body.preferences)
    if body.cv is not None:
        _rescore_async()  # skills come from the CV
    return {"ok": True, "rescoring": body.cv is not None}


# --- CV from a file ------------------------------------------------------------
@app.post("/api/cv/extract")
async def cv_extract(request: Request):
    """The text of an uploaded CV PDF (sent as the raw request body). Saves
    nothing: the page shows the text for the user to check, then saves it."""
    data = await request.body()
    try:
        text, notes = cv_import.pdf_to_text(data)
    except cv_import.CVImportError as e:
        return JSONResponse({"ok": False, "problems": [str(e)]}, status_code=422)
    return {"ok": True, "text": text, "notes": notes}


class CvTidyBody(BaseModel):
    text: str


@app.post("/api/cv/tidy")
def cv_tidy(body: CvTidyBody):
    """Ask the user's AI to lay extracted CV text out as clean Markdown
    (prompts/tidy-cv.md). Returns the text for review; saves nothing."""
    src = (body.text or "").strip()
    if not (40 <= len(src) <= cv_import.MAX_TEXT):
        return JSONResponse({"ok": False, "problems": ["Add the CV text first."]}, status_code=422)
    prompt = (queue_io.read_prompt("tidy-cv").rstrip()
              + "\n\n---\n\n<<<CV\n" + src.replace("CV>>>", "CV") + "\nCV>>>\n")
    try:
        out = ai_engine.complete(prompt)
    except ai_engine.AIError as e:
        return _ai_error(e)
    m = re.match(r"^```[a-zA-Z]*\n(.*)\n```$", out.strip(), re.S)
    out = (m.group(1) if m else out).strip()
    # A tidy-up keeps the content: refuse a reply that dropped or added a lot.
    if not (0.4 * len(src) <= len(out) <= 1.8 * len(src) + 200):
        return JSONResponse({"ok": False, "problems": ["The AI's version changed the length too much to be a "
                                                      "tidy-up, so it wasn't used. Keep the original text."]},
                            status_code=422)
    if re.search(r"<\s*(script|iframe|img|object|embed|svg)\b", out, re.I):
        return JSONResponse({"ok": False, "problems": ["The AI's version contained HTML, so it wasn't used."]},
                            status_code=422)
    return {"ok": True, "text": out}


# --- structured search preferences (countries, roles, titles, keywords) ------
class SearchPrefsBody(BaseModel):
    locations: Optional[list] = None
    role_families: Optional[list] = None
    titles: Optional[list] = None
    keywords: Optional[list] = None
    experience: Optional[str] = None
    language: Optional[str] = None
    min_score: Optional[int] = None
    max_age_days: Optional[int] = None


@app.get("/api/preferences")
def get_preferences():
    """The structured search preferences (what/where to search), plus the option
    catalog for the editor. Seeded from onboarding on first view so nothing is
    hidden behind a from-scratch re-onboarding."""
    return {"preferences": prefs_mod.load_or_seed(),
            "saved": os.path.exists(prefs_mod.PREFS_JSON_PATH),
            "catalog": prefs_mod.catalog()}


@app.post("/api/preferences")
def set_preferences(body: SearchPrefsBody):
    # Fields left out of the request keep their saved values.
    current = prefs_mod.load_or_seed()
    current.update({k: v for k, v in body.model_dump().items() if v is not None})
    saved = prefs_mod.save_structured(current)
    _rescore_async()
    return {"ok": True, "preferences": saved, "rescoring": True}


@app.get("/api/config")
def get_config():
    cfg = queue_io.read_json(CONFIG_PATH)
    cfg.setdefault("owner_name", "")
    cfg.setdefault("theme", "dark")
    return cfg


@app.post("/api/config")
def set_config(body: ConfigBody):
    cfg = queue_io.read_json(CONFIG_PATH)
    if body.owner_name is not None:
        cfg["owner_name"] = body.owner_name.strip()
    if body.theme is not None:
        cfg["theme"] = body.theme
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return {"ok": True, **cfg}


# --- onboarding -------------------------------------------------------------
class OnboardingBody(BaseModel):
    owner_name: Optional[str] = None
    cv: Optional[str] = None
    cities: Optional[list] = None
    experience: Optional[str] = None
    roles: Optional[list] = None
    language: Optional[str] = None
    tone: Optional[str] = None


def _prefs_ready() -> bool:
    return bool(queue_io._read(queue_io.PREFS_PATH).strip())


@app.get("/api/onboarding")
def get_onboarding():
    """Whether the user still needs to onboard, and their saved form (if any)."""
    cv = queue_io._read(queue_io.CV_PATH).strip()
    return {"has_cv": bool(cv), "cv": cv, "preferences_ready": _prefs_ready(),
            "onboarding": queue_io.read_onboarding(),
            # Once the welcome form is saved it never reopens on its own:
            # preferences.md is optional (the shipped example is the fallback).
            "needs_onboarding": not (cv and (_prefs_ready() or queue_io.read_onboarding()))}


@app.post("/api/onboarding")
def save_onboarding(body: OnboardingBody):
    """Save the new-user form: CV -> cv/cv.md, the rest -> data/onboarding.json for
    the /onboard Claude Code command, which turns it into a personal preferences.md."""
    if body.cv:
        os.makedirs(os.path.dirname(queue_io.CV_PATH), exist_ok=True)
        with open(queue_io.CV_PATH, "w", encoding="utf-8") as f:
            f.write(body.cv)
    form = {"owner_name": body.owner_name or "", "cities": body.cities or [],
            "experience": body.experience or "", "roles": body.roles or [],
            "language": body.language or "", "tone": body.tone or ""}
    queue_io.write_onboarding(form)
    if body.owner_name is not None:
        cfg = queue_io.read_json(CONFIG_PATH); cfg["owner_name"] = body.owner_name.strip()
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    # The form's places, fields and experience become the search preferences
    # right away (until the user edits them in Profile), and the feed is
    # re-scored against the new CV.
    if not os.path.exists(prefs_mod.PREFS_JSON_PATH):
        prefs_mod.save_structured(prefs_mod.seed_from_onboarding())
    _rescore_async()
    return {"ok": True, "preferences_ready": _prefs_ready(), "rescoring": True}


def _onboarding_prompt_text() -> str:
    form = queue_io.read_onboarding() or {}
    return (queue_io.read_prompt("onboard").rstrip()
            + "\n\n---\n\nYou are a chat AI without file access: reply with ONLY the complete "
            "contents of preferences.md (Markdown), nothing before or after it.\n\n"
            "# data/onboarding.json\n\n" + json.dumps(form, ensure_ascii=False, indent=2)
            + "\n\n# cv/cv.md\n\n" + (queue_io._read(queue_io.CV_PATH).strip() or "(no CV saved)")
            + "\n\n# preferences.example.md (the template)\n\n"
            + queue_io._read(queue_io.PREFS_EXAMPLE_PATH).strip() + "\n")


@app.get("/api/onboarding/ai-prompt")
def onboarding_prompt():
    """prompts/onboard.md for any chat AI: the instructions plus the form, the
    CV and the template, asking for the finished preferences.md as the reply."""
    return {"prompt": _onboarding_prompt_text()}


def _clean_preferences(text: str) -> tuple:
    """(preferences.md text, problems) from an AI reply: unwrap a ``` fence,
    then check it's plausibly a preferences file and plain text."""
    t = (text or "").strip()
    m = re.match(r"^```[a-zA-Z]*\n(.*)\n```$", t, re.S)
    if m:
        t = m.group(1).strip()
    if not (80 <= len(t) <= 30000):
        return t, ["The reply should be a whole preferences.md (80 to 30,000 characters)."]
    if re.search(r"<\s*(script|iframe|img|object|embed|svg)\b", t, re.I):
        return t, ["The reply contains HTML tags."]
    return t, []


@app.post("/api/onboarding/ai-write")
def onboarding_ai_write():
    prompt = _onboarding_prompt_text()
    try:
        text, problems = _clean_preferences(ai_engine.complete(prompt))
        if problems:
            text, problems = _clean_preferences(ai_engine.complete(_retry_prompt(prompt, problems)))
    except ai_engine.AIError as e:
        return _ai_error(e)
    if problems:
        return JSONResponse({"ok": False, "problems": problems}, status_code=422)
    with open(queue_io.PREFS_PATH, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return {"ok": True}


# --- single job -------------------------------------------------------------
@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        _resolve_arbeitnow_apply_url(conn, job)
        job["materials"] = queue_io.read_materials(job_id)
        job["materials_struct"] = queue_io.read_materials_structured(job_id)
        model = learn.load(conn)
        job["learned_score"] = learn.score(job, model)
        job["for_you"] = learn.blended_score(job, model)
        job["learned_reasons"] = learn.explain(job, model)
        job["model_ready"] = model.get("ready")
        return job
    finally:
        conn.close()


@app.post("/api/jobs/{job_id}/queue")
def queue_job(job_id: str):
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        path = queue_io.write_pending(job)
        db.set_status(conn, job_id, "queued")
        db.log_event(conn, job_id, "queue", _snapshot(job))
        conn.commit()
        _refresh_csv(conn)
        learn.invalidate()
        return {"ok": True, "queued": os.path.basename(path)}
    finally:
        conn.close()


# --- any chat AI: copy the prompt, paste the reply ----------------------------
@app.get("/api/jobs/{job_id}/ai-prompt")
def ai_prompt(job_id: str):
    """One self-contained prompt for this job, for any chat AI (ChatGPT, Gemini,
    Claude.ai, a local model). See prompts/apply-one-job.md."""
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        return {"prompt": queue_io.chat_prompt(job)}
    finally:
        conn.close()


class AiResultBody(BaseModel):
    text: str


def _save_chat_materials(conn, job: dict, sections: dict) -> None:
    """Save checked materials (pasted or written by the user's AI) the way /apply
    would, and move the job to Ready for review."""
    queue_io.write_chat_result(job, sections)
    queue_io.remove_pending([job["id"]])
    if job.get("status") in ("interested", "queued"):
        db.set_status(conn, job["id"], "materials_ready")
        db.log_event(conn, job["id"], "status:materials_ready", _snapshot(job))
    conn.commit()
    _refresh_csv(conn)
    learn.invalidate()


@app.post("/api/jobs/{job_id}/ai-result")
def ai_result(job_id: str, body: AiResultBody):
    """Save a pasted AI reply, after checking its format, as this job's materials."""
    sections, problems = queue_io.parse_chat_result(body.text)
    if problems:
        return JSONResponse({"ok": False, "problems": problems}, status_code=422)
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        _save_chat_materials(conn, job, sections)
        return {"ok": True}
    finally:
        conn.close()


# --- write with your own AI (an API key or a local model) ---------------------
# The same prompts and the same checks as Copy prompt / Paste reply: only the
# copying is gone. A reply that fails the checks gets one retry with the
# problems spelled out, then the problems are reported; nothing half-written
# is ever saved.
def _retry_prompt(prompt: str, problems: list) -> str:
    return (prompt + "\n\n---\n\nYour previous reply couldn't be used:\n- "
            + "\n- ".join(problems) + "\nReply again, following the required format exactly.")


def _ai_write_job(conn, job: dict, on_wait=None) -> list:
    """Write and save this job's materials with the user's AI. Returns problems ([] = saved)."""
    prompt = queue_io.chat_prompt(job)
    sections, problems = queue_io.parse_chat_result(ai_engine.complete(prompt, on_wait=on_wait))
    if problems:
        sections, problems = queue_io.parse_chat_result(
            ai_engine.complete(_retry_prompt(prompt, problems), on_wait=on_wait))
    if problems:
        return problems
    _save_chat_materials(conn, job, sections)
    return []


def _ai_error(e: Exception) -> JSONResponse:
    return JSONResponse({"ok": False, "problems": [str(e)]}, status_code=502)


class AiSettingsBody(BaseModel):
    preset: str
    base_url: Optional[str] = ""
    model: Optional[str] = ""
    api_key: Optional[str] = None
    clear_key: bool = False


@app.get("/api/ai/settings")
def ai_settings():
    return ai_engine.public_view()


@app.post("/api/ai/settings")
def ai_settings_save(body: AiSettingsBody):
    try:
        ai_engine.save(body.preset, body.base_url or "", body.model or "", body.api_key, body.clear_key)
    except ai_engine.AIError as e:
        return JSONResponse({"ok": False, "problems": [str(e)]}, status_code=422)
    return {"ok": True, **ai_engine.public_view()}


@app.get("/api/ai/models")
def ai_models():
    try:
        return {"models": ai_engine.list_models()}
    except ai_engine.AIError as e:
        return _ai_error(e)


@app.post("/api/ai/test")
def ai_test():
    try:
        reply = ai_engine.complete("Reply with the single word OK.")
    except ai_engine.AIError as e:
        return _ai_error(e)
    return {"ok": True, "reply": reply[:200]}


@app.post("/api/jobs/{job_id}/ai-write")
def ai_write_job(job_id: str):
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        try:
            problems = _ai_write_job(conn, job)
        except ai_engine.AIError as e:
            return _ai_error(e)
        if problems:
            return JSONResponse({"ok": False, "problems": ["The AI's reply didn't pass the checks twice:"] + problems},
                                status_code=422)
        return {"ok": True}
    finally:
        conn.close()


# "Write all queued": one job at a time in the background (a local model can't
# do several at once, and providers rate-limit), with progress the page polls.
_AI_QUEUE = {"running": False, "total": 0, "done": 0, "current": "", "failed": [], "waiting_until": 0.0}
# Errors waiting won't fix: stop the run instead of failing every job the same way.
_AI_STOP_KINDS = ("quota", "auth", "unreachable", "config")
_AI_QUEUE_LOCK = threading.Lock()


def _ai_queue_wait(seconds: float) -> None:
    with _AI_QUEUE_LOCK:
        _AI_QUEUE["waiting_until"] = time.time() + seconds


def _ai_queue_worker(jobs: list) -> None:
    conn = _conn()
    try:
        for job in jobs:
            with _AI_QUEUE_LOCK:
                _AI_QUEUE["current"] = f"{job.get('company') or ''}: {job.get('title') or ''}"[:120]
            fatal = False
            try:
                fresh = db.get_job(conn, job["id"])
                problems = (_ai_write_job(conn, fresh, on_wait=_ai_queue_wait)
                            if fresh and fresh.get("status") == "queued" else [])
            except ai_engine.AIError as e:
                problems = [str(e)]
                fatal = e.kind in _AI_STOP_KINDS
            except Exception as e:  # noqa: BLE001 - one bad job must not stop the rest
                problems = [f"Unexpected error: {type(e).__name__}"]
            with _AI_QUEUE_LOCK:
                _AI_QUEUE["done"] += 1
                _AI_QUEUE["waiting_until"] = 0.0
                if problems:
                    _AI_QUEUE["failed"].append({"id": job["id"], "company": job.get("company"),
                                                "title": job.get("title"), "problem": problems[-1][:400]})
                if fatal:
                    _AI_QUEUE["stopped"] = problems[-1][:400]
            if fatal:
                break
    finally:
        conn.close()
        with _AI_QUEUE_LOCK:
            _AI_QUEUE["running"] = False
            _AI_QUEUE["current"] = ""


@app.post("/api/queue/ai-write")
def ai_write_queue():
    if not ai_engine.is_configured():
        return JSONResponse({"ok": False, "problems": ["Set up your AI first: Settings → Your AI."]}, status_code=409)
    conn = _conn()
    try:
        _reconcile(conn)
        jobs = db.get_jobs(conn, status="queued", level="all")
    finally:
        conn.close()
    with _AI_QUEUE_LOCK:
        if _AI_QUEUE["running"]:
            return JSONResponse({"ok": False, "problems": ["Already writing the queue."]}, status_code=409)
        _AI_QUEUE.update(running=bool(jobs), total=len(jobs), done=0, current="", failed=[],
                         waiting_until=0.0, stopped="")
    if jobs:
        threading.Thread(target=_ai_queue_worker, args=(jobs,), daemon=True).start()
    return {"ok": True, "total": len(jobs)}


@app.get("/api/queue/ai-progress")
def ai_write_queue_progress():
    with _AI_QUEUE_LOCK:
        wait = max(0, int(round(_AI_QUEUE.get("waiting_until", 0.0) - time.time())))
        return dict(_AI_QUEUE, failed=list(_AI_QUEUE["failed"]), waiting=wait)


class QueueClearBody(BaseModel):
    before: Optional[str] = None      # ISO date: only jobs added to the queue before it
    waiting: bool = True              # include jobs still waiting for the AI
    ready: bool = False               # include jobs with materials ("Ready for your review")


def _queue_statuses(waiting: bool, ready: bool) -> list:
    return (["queued"] if waiting else []) + (["materials_ready"] if ready else [])


@app.get("/api/queue/clear-preview")
def clear_queue_preview(before: Optional[str] = None, waiting: bool = True, ready: bool = False):
    """How many jobs a Clear queue with these options would archive."""
    conn = _conn()
    try:
        _reconcile(conn)
        jobs = db.queued_before(conn, before, _queue_statuses(waiting, ready))
        return {"count": len(jobs),
                "waiting": sum(j["status"] == "queued" for j in jobs),
                "ready": sum(j["status"] == "materials_ready" for j in jobs)}
    finally:
        conn.close()


@app.post("/api/queue/clear")
def clear_queue(body: Optional[QueueClearBody] = None):
    """Archive queued jobs: those still waiting for the AI and/or those Ready
    for review, optionally only the ones added to the queue before a date.
    Archived jobs leave the Queue and the Jobs feed but keep their materials,
    and a waiting job's queue/pending task file is deleted so no AI picks it up."""
    body = body or QueueClearBody()
    conn = _conn()
    try:
        # Promote anything whose materials landed since the last request first,
        # so a job the AI just finished counts as Ready, not as waiting.
        _reconcile(conn)
        jobs = db.queued_before(conn, body.before, _queue_statuses(body.waiting, body.ready))
        db.archive_jobs(conn, jobs)
        queue_io.remove_pending([j["id"] for j in jobs if j["status"] == "queued"])
        if jobs:
            _refresh_csv(conn)
            learn.invalidate()
        return {"ok": True, "cleared": len(jobs)}
    finally:
        conn.close()


# --- browser companion (optional extension) ----------------------------------
# The extension notices a submitted application on an employer's site and
# reports it here. Its calls carry the pairing token from Settings in this
# header, so no other website can mark your jobs. The dashboard's own reads
# below need no token: without CORS headers, other origins can't read them.
COMPANION_HEADER = "X-Job-Cache-Token"


def _require_companion(request: Request) -> None:
    if not companion.check_token(request.headers.get(COMPANION_HEADER)):
        raise HTTPException(401, "missing or wrong companion token")


class CompanionAppliedBody(BaseModel):
    url: str
    signal: str
    auto: bool = True
    job_id: Optional[str] = None


class CompanionUndoBody(BaseModel):
    job_id: str


@app.get("/api/companion/ping")
def companion_ping(request: Request):
    _require_companion(request)
    return {"ok": True, "app": "job cache"}


@app.get("/api/companion/match")
def companion_match(url: str, request: Request):
    _require_companion(request)
    conn = _conn()
    try:
        return {"job": companion.find_job(conn, url)}
    finally:
        conn.close()


@app.post("/api/companion/applied")
def companion_applied(body: CompanionAppliedBody, request: Request):
    _require_companion(request)
    conn = _conn()
    try:
        job = db.get_job(conn, body.job_id) if body.job_id else None
        # A job id from the extension must still be the posting on that page.
        if job and companion.posting_key(job.get("apply_url")) != companion.posting_key(body.url):
            job = None
        if job is None:
            match = companion.find_job(conn, body.url)
            job = db.get_job(conn, match["id"]) if match else None
        if job is None:
            raise HTTPException(404, "no saved job matches this page")
        res = companion.record_applied(conn, job, body.signal[:60], body.auto, _snapshot(job))
        if res["changed"]:
            _refresh_csv(conn)
            learn.invalidate()
        j = res["job"]
        return {**res, "job": {k: j.get(k) for k in ("id", "company", "title", "status")}}
    finally:
        conn.close()


@app.post("/api/companion/undo")
def companion_undo_ext(body: CompanionUndoBody, request: Request):
    _require_companion(request)
    return _companion_undo(body.job_id)


@app.post("/api/companion/undo-dashboard")
def companion_undo_dashboard(body: CompanionUndoBody):
    """Undo from the dashboard's toast (same origin, no token needed)."""
    return _companion_undo(body.job_id)


def _companion_undo(job_id: str):
    conn = _conn()
    try:
        job = companion.undo_applied(conn, job_id)
        if job is None:
            raise HTTPException(409, "nothing to undo for this job")
        _refresh_csv(conn)
        learn.invalidate()
        return {"ok": True, "job": job}
    finally:
        conn.close()


@app.get("/api/companion/recent")
def companion_recent(since: Optional[str] = None):
    conn = _conn()
    try:
        return companion.recent(conn, since)
    finally:
        conn.close()


@app.get("/api/companion/token")
def companion_token():
    return {"token": companion.get_token(), "header": COMPANION_HEADER}


@app.post("/api/companion/token")
def companion_token_reset():
    return {"token": companion.new_token(), "header": COMPANION_HEADER}


@app.post("/api/jobs/{job_id}/dismiss")
def dismiss_job(job_id: str):
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        db.set_status(conn, job_id, "dismissed")
        db.log_event(conn, job_id, "dismiss", _snapshot(job))
        conn.commit()
        learn.invalidate()
        return {"ok": True, "status": "dismissed"}
    finally:
        conn.close()


@app.post("/api/jobs/{job_id}/star")
def star_job(job_id: str, body: StarBody):
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        db.set_starred(conn, job_id, body.starred)
        db.log_event(conn, job_id, "star" if body.starred else "unstar", _snapshot(job))
        conn.commit()
        learn.invalidate()
        return {"ok": True, "starred": body.starred}
    finally:
        conn.close()


@app.post("/api/jobs/{job_id}/notes")
def notes_job(job_id: str, body: NotesBody):
    conn = _conn()
    try:
        if not db.set_notes(conn, job_id, body.notes):
            raise HTTPException(404, "job not found")
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/jobs/{job_id}/status")
def set_status(job_id: str, body: StatusBody):
    if body.status not in VALID_STATUSES:
        raise HTTPException(400, f"invalid status: {body.status}")
    conn = _conn()
    try:
        job = db.get_job(conn, job_id)
        if not job:
            raise HTTPException(404, "job not found")
        db.set_status(conn, job_id, body.status)
        db.log_event(conn, job_id, f"status:{body.status}", _snapshot(job))
        conn.commit()
        _refresh_csv(conn)
        learn.invalidate()
        return {"ok": True, "status": body.status}
    finally:
        conn.close()


# Job boards ask clients not to hammer them (Jobicy: one harvest an hour), so
# the dashboard allows one harvest per cooldown. JOB_CACHE_HARVEST_COOLDOWN
# (seconds) changes it.
HARVEST_STAMP = os.path.join(ROOT, "data", "last_harvest.json")


def _harvest_cooldown() -> int:
    try:
        return max(0, int(os.environ.get("JOB_CACHE_HARVEST_COOLDOWN", "3600")))
    except ValueError:
        return 3600


@app.post("/api/harvest")
def run_harvest():
    try:
        with open(HARVEST_STAMP, encoding="utf-8") as f:
            last = float(json.load(f).get("at", 0))
    except (OSError, ValueError, AttributeError):
        last = 0.0
    wait = int(last + _harvest_cooldown() - time.time())
    if wait > 0:
        return JSONResponse({"ok": False, "retry_in": wait,
                             "detail": f"Job boards ask for at most one harvest an hour. Try again in {max(1, wait // 60)} min."},
                            status_code=429)
    conn = _conn()
    try:
        summary = harvester.harvest(conn, verbose=False)
        learn.invalidate()
        os.makedirs(os.path.dirname(HARVEST_STAMP), exist_ok=True)
        with open(HARVEST_STAMP, "w", encoding="utf-8") as f:
            json.dump({"at": time.time()}, f)
        return summary
    finally:
        conn.close()


# --- share: export / import -------------------------------------------------
@app.get("/api/export")
def export_all():
    """Your complete personal snapshot — CV, preferences, decisions, generated
    materials, Q&A, and settings. This is how your data lives outside the repo:
    back it up, move machines, or share it. The repo itself stays data-free."""
    conn = _conn()
    try:
        return JSONResponse({
            "version": 2,
            "profile": {"cv": queue_io._read(queue_io.CV_PATH),
                        "preferences": queue_io.read_preferences()},
            "config": queue_io.read_json(CONFIG_PATH),
            "onboarding": queue_io.read_onboarding(),
            "jobs": db.all_jobs(conn),
            "events": db.recent_events(conn, limit=100000),
            "questions": db.get_questions(conn),
            "materials": queue_io.export_materials(),
            "insights": learn.insights(conn),
        }, headers={"Content-Disposition": "attachment; filename=job-cache-export.json"})
    finally:
        conn.close()


def _clean_imported_row(row: dict) -> None:
    """An export can come from anyone. Classified fields must be values the app
    produces itself (anything else is re-derived from the posting), numbers
    must be numbers, and text is capped, so nothing odd reaches the dashboard."""
    from flagger import classify_sponsorship
    from normalize import ALL_FAMILIES, TARGET_CITIES, classify_city, classify_role_family
    from seniority import classify_seniority
    for k in ("company", "title", "location_raw", "apply_url", "notes", "ats_type", "ats_job_id"):
        row[k] = str(row.get(k) or "")[:2000]
    row["description"] = str(row.get("description") or "")[:100000]
    title, desc = row["title"], row["description"]
    if row.get("role_family") not in ALL_FAMILIES:
        row["role_family"] = classify_role_family(title, desc)
    if row.get("city") not in TARGET_CITIES:
        row["city"] = classify_city(row["location_raw"])
    if row.get("sponsorship") not in ("likely_sponsors", "no_sponsorship", "silent"):
        row["sponsorship"] = classify_sponsorship(desc)
    if row.get("seniority") not in (None, "intern", "junior", "mid", "senior_plus"):
        row["seniority"] = classify_seniority(title, desc)
    if row.get("status") not in VALID_STATUSES:
        row["status"] = "interested"
    try:
        row["req_years"] = int(row["req_years"]) if row.get("req_years") is not None else None
    except (TypeError, ValueError, OverflowError):  # OverflowError: 1e400 in JSON is infinity
        row["req_years"] = None
    try:
        row["match_score"] = max(0.0, min(1.0, float(row.get("match_score") or 0)))
    except (TypeError, ValueError):
        row["match_score"] = 0.0
    if not str(row.get("apply_url") or "").lower().startswith(("http://", "https://")):
        row["apply_url"] = ""
    for k in ("first_seen", "last_seen"):
        row[k] = _import_text(row.get(k))


def _import_text(v):
    """A text field from an export: a string or None (sqlite can't store a list
    or dict, and a crash there would leave the import half done)."""
    return v[:2000] if isinstance(v, str) else None


class ImportBody(BaseModel):
    jobs: Optional[list] = None
    events: Optional[list] = None
    questions: Optional[list] = None
    materials: Optional[dict] = None
    profile: Optional[dict] = None
    config: Optional[dict] = None
    merge: bool = True


def _safe_text(value, limit: int) -> bool:
    """Imported text worth writing: a non-empty string no longer than `limit`."""
    return isinstance(value, str) and 0 < len(value) <= limit


@app.post("/api/import")
def import_all(body: ImportBody):
    """Import a friend's export: adds their jobs + decision history (star/notes/status)."""
    conn = _conn()
    added = updated = 0
    requeued = skipped = 0
    try:
        done = queue_io.done_ids()
        pending_ids = {fn[:-5] for fn in os.listdir(queue_io.PENDING_DIR)} \
            if os.path.isdir(queue_io.PENDING_DIR) else set()
        # One id scan instead of a full-row get_job() per imported job.
        known = {r["id"] for r in conn.execute("SELECT id FROM jobs")}
        for j in (body.jobs or []):
            if not isinstance(j, dict) or not queue_io.is_safe_id(j.get("id")):
                skipped += 1  # no id, or one that isn't safe to use as a file name
                continue
            existing = j.get("id") in known
            row = {c: j.get(c) for c in (*JOB_COLUMNS, "starred", "notes")}
            row["is_startup"] = 1 if j.get("is_startup") else 0
            row["starred"] = 1 if j.get("starred") else 0
            mr = j.get("match_reasons")
            row["match_reasons"] = json.dumps(mr) if isinstance(mr, list) else (mr or "[]")
            row["posted_at"] = normalize_posted_at(row["posted_at"])
            _clean_imported_row(row)
            if existing and not body.merge:
                continue
            placeholders = ", ".join("?" for _ in row)
            names = ", ".join(row)
            conn.execute(
                f"INSERT INTO jobs ({names}) VALUES ({placeholders}) "
                f"ON CONFLICT(id) DO UPDATE SET status=excluded.status, "
                f"starred=excluded.starred, notes=excluded.notes",
                list(row.values()))
            known.add(row["id"])
            updated += 1 if existing else 0
            added += 0 if existing else 1
            # imported jobs already marked "queued" need their queue/pending/<id>.json
            # handshake file recreated too -- it doesn't travel with the DB export.
            if row["status"] == "queued" and row["id"] not in done and row["id"] not in pending_ids:
                queue_io.write_pending(row)
                requeued += 1
        # decisions history — skip events already present (same ts/job/action),
        # so importing the same export twice doesn't double-count decisions in
        # the learned model.
        seen_events = {(r["ts"], r["job_id"], r["action"]) for r in
                       conn.execute("SELECT ts, job_id, action FROM events")}
        events_added = 0
        for e in (body.events or []):
            if not isinstance(e, dict):
                continue
            key = tuple(_import_text(e.get(k)) for k in ("ts", "job_id", "action"))
            if key in seen_events:
                continue
            seen_events.add(key)
            feats = e.get("features")
            feats = json.dumps(feats) if isinstance(feats, dict) else (feats or "{}")
            conn.execute("INSERT INTO events (ts, job_id, action, features) VALUES (?,?,?,?)",
                         (*key, feats))
            events_added += 1
        # Q&A history
        questions_added = 0
        for q in (body.questions or []):
            if not isinstance(q, dict) or not queue_io.is_safe_id(q.get("id")):
                continue
            questions_added += 1
            conn.execute(
                "INSERT OR REPLACE INTO questions (id, ts, job_id, company, question, answer, status) "
                "VALUES (?,?,?,?,?,?,?)",
                (q.get("id"), *(_import_text(q.get(k)) for k in ("ts", "job_id", "company")),
                 *(q.get(k) if isinstance(q.get(k), str) else None for k in ("question", "answer")),
                 _import_text(q.get("status")) or "answered"))
        conn.commit()
        # profile + generated materials + config (files on disk)
        prof = body.profile if isinstance(body.profile, dict) else {}
        if _safe_text(prof.get("cv"), 200_000):
            with open(queue_io.CV_PATH, "w", encoding="utf-8") as f:
                f.write(prof["cv"])
        if _safe_text(prof.get("preferences"), 200_000):
            with open(queue_io.PREFS_PATH, "w", encoding="utf-8") as f:
                f.write(prof["preferences"])
        mats = queue_io.write_materials(body.materials or {})
        if body.config:
            # Only known settings, as short strings: an imported file can't add
            # arbitrary keys (owner_name goes into every prompt).
            allowed = {"owner_name": 120, "theme": 10}
            cfg = queue_io.read_json(CONFIG_PATH)
            cfg.update({k: v.strip()[:allowed[k]] for k, v in body.config.items()
                        if k in allowed and isinstance(v, str)})
            os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        learn.invalidate()
        return {"ok": True, "added": added, "updated": updated, "materials": mats,
                "requeued": requeued, "skipped": skipped,
                "questions": questions_added, "events": events_added}
    finally:
        conn.close()


# --- apply workspace: iframe proxy -----------------------------------------
# Whether a real <iframe src="..."> can show an apply page depends on whether
# the site actually blocks framing, not on which ATS it happens to be. A
# real iframe (mode "direct") keeps the page's true origin, so its own JS
# runs normally: client routing, same-origin fetches to its own API, cookies.
# Serving the page's HTML back through OUR origin (mode "proxy", via srcdoc)
# is the only way to beat an actual X-Frame-Options/CSP block, but it breaks
# any client app whose JS depends on the real origin (its own API calls become
# cross-origin and get rejected) — so it's a fallback for blocked sites only,
# never the default. Verified against live ATS pages: Lever/Workable/Ashby
# send no *enforcing* frame block (Ashby's X-Frame-Options: DENY is overridden
# by its own CSP frame-ancestors *) and render correctly as "direct"; Workday
# and SmartRecruiters do block framing and need "proxy".
_FRAME_ANCESTORS_RE = re.compile(r"(?:^|;)\s*frame-ancestors\b([^;]*)", re.I)


def _frame_blocked(headers) -> bool:
    """True if a real <iframe src> to this response would be refused by the browser.

    Per the Fetch/CSP spec, an enforcing Content-Security-Policy's
    frame-ancestors directive (not Content-Security-Policy-Report-Only, which
    only logs) takes precedence over X-Frame-Options when both are present;
    X-Frame-Options is only consulted as a fallback.

    Only a bare `*` source allows us (the dashboard's own origin is
    localhost); a host wildcard like `https://*.ashbyhq.com` still blocks.
    A response can carry several enforcing policies (repeated headers, or
    comma-joined in one) and the browser applies every one of them, so any
    policy whose frame-ancestors lacks `*` blocks the frame.
    """
    get_all = getattr(headers, "get_all", None)
    csp_headers = (get_all("Content-Security-Policy") if get_all
                   else [headers.get("Content-Security-Policy")]) or []
    source_lists = []
    for header in csp_headers:
        for policy in (header or "").split(","):
            m = _FRAME_ANCESTORS_RE.search(policy)
            if m:
                source_lists.append(m.group(1).split())
    if source_lists:
        return not all("*" in sources for sources in source_lists)
    xfo = (headers.get("X-Frame-Options") or "").lower()
    return "deny" in xfo or "sameorigin" in xfo


@app.get("/api/proxy")
def proxy(job_id: str):
    """Check whether a saved job's apply page can be shown in the Apply Workspace.

    `{"ok": true, "mode": "direct"}` when the site allows framing (the frontend
    points a real iframe at it), `{"ok": true, "mode": "blocked"}` when it
    refuses (the frontend offers a pop-out window). A dead link, a refusal to
    answer or a non-HTML page is a JSON error with a non-2xx status.
    """
    # Only a saved job's own apply link, and only on the public internet: the
    # server never fetches an address a request makes up (netsafe.py).
    conn = _conn()
    try:
        job = db.get_job(conn, job_id) if queue_io.is_safe_id(job_id) else None
    finally:
        conn.close()
    url = (job or {}).get("apply_url") or ""
    if not job or not netsafe.is_public_url(url):
        return JSONResponse({"ok": False, "status": None, "reason": "No public apply page for this job"},
                            status_code=502)
    headers = {"User-Agent": http_util.USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    try:
        with netsafe.open_public(url, headers=headers, timeout=12) as r:
            ctype = r.headers.get("Content-Type", "text/html")
            blocked = _frame_blocked(r.headers)
            r.read(65536)  # only the headers matter now
    except urllib.error.HTTPError as e:
        http_util.close_error(e)
        return JSONResponse({"ok": False, "status": e.code, "reason": str(e.reason)}, status_code=502)
    except (urllib.error.URLError, TimeoutError) as e:  # noqa
        reason = str(getattr(e, "reason", e)) or type(e).__name__
        return JSONResponse({"ok": False, "status": None, "reason": reason}, status_code=502)
    if "html" not in ctype:
        return JSONResponse({"ok": False, "status": 200, "reason": "Not an HTML page"}, status_code=502)
    # A site that refuses to be framed is respected: the dashboard offers a
    # pop-out window instead of re-serving its page from here.
    return JSONResponse({"ok": True, "mode": "blocked" if blocked else "direct"})


def _page_csp(nonce: str) -> str:
    """Only the script we inlined (by nonce) runs: an injected <script> or onerror= doesn't.
    Styles stay 'unsafe-inline' because the UI uses style="" attributes; frame-src must
    allow any web page because the apply workspace frames employers' own sites."""
    return (f"default-src 'self'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-src http: https:; frame-ancestors 'none'")


def _inlined_index(nonce: str = "") -> str:
    """Serve the whole dashboard as ONE self-contained document: CSS + JS inlined.

    Some environments (content blockers, corporate security proxies) let the HTML
    document through but block or blank separate /app.js and /styles.css requests.
    Inlining means there's exactly one request — if the page loads at all, the whole
    app loads. Source files stay separate on disk for maintainability.
    """
    html = queue_io._read(os.path.join(FRONTEND_DIR, "index.html"))
    css = queue_io._read(os.path.join(FRONTEND_DIR, "styles.css"))
    js = queue_io._read(os.path.join(FRONTEND_DIR, "app.js"))
    import re as _re
    # function replacements so backslashes in CSS/JS are NOT treated as regex group refs
    # match only our own stylesheet link (by href), not the Google Fonts <link
    # rel="stylesheet"> in <head> — inlining that one would drop the font import.
    html = _re.sub(r'<link rel="stylesheet" href="/styles\.css[^"]*"\s*/?>', lambda _m: f"<style>{css}</style>", html, count=1)
    html = _re.sub(r'<script src="/app\.js[^"]*"></script>', lambda _m: f'<script nonce="{nonce}">{js}</script>', html, count=1)
    return html


# --- static frontend (mounted last so /api/* wins) --------------------------
if os.path.isdir(FRONTEND_DIR):
    @app.get("/")
    def index():
        nonce = secrets.token_urlsafe(18)
        return HTMLResponse(_inlined_index(nonce), headers={"Content-Security-Policy": _page_csp(nonce)})

    # keep the separate assets available too (harmless), but the app loads from "/" alone
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")
