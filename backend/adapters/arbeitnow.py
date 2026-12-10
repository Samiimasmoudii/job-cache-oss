"""Arbeitnow public job-board API (keyless aggregator, Europe-heavy).

https://www.arbeitnow.com/api/job-board-api?page=N

Arbeitnow is a German/EU job board, so its postings skew toward European cities and
EU-eligible remote roles — a strong broadener for this tool. Optional source params:
  pages: how many pages to walk (default 5, ~100 postings)
"""
from __future__ import annotations

import re
import unicodedata
from typing import List, Optional

from adapters._payload import jobs_from
from http_util import get_json
from models import Job
from normalize import extract_apply_link, strip_html

BASE = "https://www.arbeitnow.com/api/job-board-api"


def company_slug(name: Optional[str]) -> str:
    """The company segment of an Arbeitnow job URL. Arbeitnow transliterates
    accents and drops punctuation rather than hyphenating it ("DGNB e.V." ->
    "dgnb-ev", "incident.io" -> "incidentio", "Fußball" -> "fussball"), so this
    differs from normalize.slugify."""
    s = (name or "").replace("ß", "ss").replace("ẞ", "SS")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    return re.sub(r"[\s-]+", "-", s).strip("-")


def listing_url(company_name: Optional[str], job_slug: str, host: str = "www.arbeitnow.com") -> str:
    """Rebuild a job's own Arbeitnow page from what we store (company name +
    the job slug kept as ats_job_id). That page's Apply button redirects to
    the employer's real form, which app._resolve_arbeitnow_apply_url follows."""
    if job_slug.startswith("http"):
        return job_slug  # older rows stored the full listing URL as the id
    return f"https://{host}/jobs/companies/{company_slug(company_name)}/{job_slug}"


def _location(j: dict) -> str:
    loc = (j.get("location") or "").strip()
    if j.get("remote"):
        loc = (loc + " (Remote)").strip() if loc else "Remote"
    return loc


def parse(company: dict, payload: dict) -> List[Job]:
    def job(j: dict) -> Job:
        created = j.get("created_at")
        raw_desc = j.get("description", "") or ""
        listing = j.get("url", "") or ""
        # Arbeitnow's own "url" is its listing page, not the employer's form.
        # The real apply link is sometimes an <a href> inside the posting; if
        # none qualifies, keep the listing page (the app follows its Apply
        # redirect when the job is opened). extract_apply_link already skips
        # every Arbeitnow country site, so its footer links never win.
        apply_url = extract_apply_link(raw_desc) or listing
        return Job(
            company=(j.get("company_name") or "").strip() or "Unknown",
            ats_type="arbeitnow",
            ats_job_id=str(j.get("slug") or j.get("url")),
            title=j.get("title", "") or "",
            location_raw=_location(j),
            description=strip_html(raw_desc),
            apply_url=apply_url,
            posted_at=str(created) if created is not None else None,
            is_startup=False,
        )
    return jobs_from(payload, "data", job)


def fetch(company: dict) -> List[Job]:
    pages = int(company.get("pages", 5))
    jobs: List[Job] = []
    for page in range(1, pages + 1):
        try:
            batch = parse(company, get_json(f"{BASE}?page={page}"))
        except Exception:  # noqa: BLE001
            if not jobs:
                raise
            break  # keep the pages we have: an aggregator never closes jobs, so partial is safe
        if not batch:
            break
        jobs.extend(batch)
    return jobs
