"""Harvest orchestrator: companies.yaml -> adapters -> enrich -> filter -> SQLite."""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import yaml

from adapters import AGGREGATORS, fetch_company
from flagger import classify_sponsorship
from models import Job
from normalize import classify_city, classify_role_family, normalize_posted_at, parse_date
from ranker import score_job
from seniority import classify_seniority, extract_required_years
import db
import prefs as prefs_mod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANIES_PATH = os.path.join(ROOT, "companies.yaml")


def load_companies(path: Optional[str] = None) -> List[dict]:
    """Every source to harvest: the curated per-company ATS list plus the keyless
    aggregator boards (each aggregator entry fans out to many employers)."""
    with open(path or COMPANIES_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return (data.get("companies", []) or []) + (data.get("sources", []) or [])


def _is_aggregator(company: dict) -> bool:
    return bool(company.get("aggregator")) or (company.get("ats_type") or "").lower() in AGGREGATORS


def enrich(job: Job, extra_keywords: Optional[List[str]] = None) -> Job:
    # Only web links: a board could hand us "javascript:..." as an apply link.
    if not (job.apply_url or "").lower().startswith(("http://", "https://")):
        job.apply_url = ""
    job.posted_at = normalize_posted_at(job.posted_at)
    job.city = classify_city(job.location_raw)
    job.role_family = classify_role_family(job.title, job.description)
    job.sponsorship = classify_sponsorship(job.description)
    job.seniority = classify_seniority(job.title, job.description)
    job.req_years = extract_required_years(job.description)
    rank = extra_keywords if isinstance(extra_keywords, dict) else {"extra_skills": extra_keywords}
    job.match_score, job.match_reasons = score_job(
        job.title, job.description, job.posted_at, **rank)
    return job


def keep(job: Job, prefs: Optional[dict] = None, now: Optional[datetime] = None) -> bool:
    """A job is kept when its location and role family are both in the user's
    search preferences (every job has a field; "other" for unrecognised titles),
    and it isn't older than the "hide postings older than" preference.
    `prefs=None` means the broadest search (every location and family, no
    age limit)."""
    broadest = prefs is None
    prefs = prefs if prefs is not None else prefs_mod.DEFAULTS
    if job.city not in prefs_mod.target_locations(prefs):
        return False
    # In a chosen field, or matching a job title the user typed ("Content
    # Creator" is filed under writing, but a photographer who asked for it
    # should still get it).
    if not (job.role_family in prefs_mod.target_role_families(prefs)
            or prefs_mod.matches_title(job.title, prefs)):
        return False
    max_age = 0 if broadest else (prefs.get("max_age_days") or 0)
    posted = parse_date(job.posted_at)
    if max_age and posted:
        now = now or datetime.now(timezone.utc)
        if now - posted > timedelta(days=max_age):
            return False
    return True


FETCH_WORKERS = 6


def _fetch(company: dict):
    """(jobs, None) or (None, error) — one bad source must not abort the run."""
    try:
        return fetch_company(company), None
    except Exception as e:  # noqa: BLE001
        return None, e


def harvest(conn, companies: Optional[List[dict]] = None, verbose: bool = True) -> dict:
    companies = companies if companies is not None else load_companies()
    prefs = prefs_mod.load_structured()
    extra_kw = prefs_mod.ranking_args(prefs)
    db.init_db(conn)
    summary = {"companies": 0, "fetched": 0, "kept": 0, "errors": []}

    # Network fetches run in parallel (they're nearly all waiting); parsing,
    # filtering and every database write stay on this thread, in the order of
    # companies.yaml.
    with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        futures = [pool.submit(_fetch, c) for c in companies]
        results = [(c, f.result()) for c, f in zip(companies, futures)]
    for company, (raw, err) in results:
        name = company.get("name", "?")
        summary["companies"] += 1
        if err is not None:
            summary["errors"].append(f"{name} ({company.get('ats_type')}): {err}")
            if verbose:
                print(f"  ! {name}: {err}", file=sys.stderr)
            continue

        summary["fetched"] += len(raw)
        kept: List[Job] = []
        for job in raw:
            enrich(job, extra_kw)
            if keep(job, prefs):
                kept.append(job)

        db.upsert_jobs(conn, kept)
        # Only single-company ATS boards own their full job set, so only they can
        # safely close roles that disappeared. Aggregators return an employer per
        # posting, not one company, so we never auto-close from them.
        if not _is_aggregator(company) and not getattr(raw, "skipped", 0):
            # Every posting the board still lists counts as open, kept or not:
            # a job your filters skip today hasn't closed.
            db.mark_closed(conn, name, [j.id for j in raw])
        summary["kept"] += len(kept)
        if verbose:
            print(f"  + {name}: {len(kept)} kept / {len(raw)} fetched")

    # One commit for the whole run instead of two per company: 20,000 jobs
    # over 400 companies write in about half the time.
    conn.commit()
    return summary


def main() -> None:
    conn = db.connect()
    print("Harvesting jobs...")
    summary = harvest(conn)
    print(f"\nDone. {summary['kept']} relevant jobs from {summary['companies']} companies "
          f"({summary['fetched']} fetched, {len(summary['errors'])} errors).")
    conn.close()


if __name__ == "__main__":
    main()
