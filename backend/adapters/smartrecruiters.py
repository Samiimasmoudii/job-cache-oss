"""SmartRecruiters public postings API.

List: https://api.smartrecruiters.com/v1/companies/{slug}/postings
Detail (for description): https://api.smartrecruiters.com/v1/companies/{slug}/postings/{id}
"""
from __future__ import annotations

from typing import List

from adapters._payload import jobs_from, rows
from http_util import get_json
from models import Job
from normalize import strip_html

LIST = "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit={limit}&offset={offset}"
# The list endpoint pages at most 100 postings. Walk every page: this is a
# single-company board, so the harvester closes any posting missing from what
# we return — stopping at page 1 would close everything past the first 100.
PAGE_SIZE = 100
MAX_PAGES = 20  # safety cap (2,000 postings)
DETAIL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings/{id}"
APPLY = "https://jobs.smartrecruiters.com/{slug}/{id}"


def _location(loc: dict) -> str:
    parts = [loc.get("city"), loc.get("region"), loc.get("country")]
    text = ", ".join(p for p in parts if p)
    if loc.get("remote"):
        text = (text + " (Remote)").strip()
    return text


def _description(slug: str, job_id: str) -> str:
    # An odd detail payload costs the description, not the posting.
    try:
        detail = get_json(DETAIL.format(slug=slug, id=job_id))
        sections = ((detail.get("jobAd") or {}).get("sections") or {})
        texts = [(sections.get(key) or {}).get("text")
                 for key in ("jobDescription", "qualifications", "additionalInformation")]
        return "\n\n".join(strip_html(t) for t in texts if t)
    except Exception:  # noqa: BLE001
        return ""


def parse(company: dict, payload: dict, with_detail: bool = True) -> List[Job]:
    slug = company["ats_slug"]
    def job(j: dict) -> Job:
        job_id = str(j.get("id"))
        desc = _description(slug, job_id) if with_detail else ""
        return Job(
            company=company["name"],
            ats_type="smartrecruiters",
            ats_job_id=job_id,
            title=j.get("name", "") or "",
            location_raw=_location(j.get("location") or {}),
            description=desc,
            apply_url=APPLY.format(slug=slug, id=job_id),
            posted_at=j.get("releasedDate"),
            is_startup=bool(company.get("is_startup")),
        )
    return jobs_from(payload, "content", job)


def fetch(company: dict) -> List[Job]:
    slug = company["ats_slug"]
    content: list = []
    for _ in range(MAX_PAGES):
        payload = get_json(LIST.format(slug=slug, limit=PAGE_SIZE, offset=len(content)))
        batch = rows(payload, "content")
        content.extend(batch)
        total = int(payload.get("totalFound") or 0)
        if not batch or len(content) >= total:
            break
    return parse(company, {"content": content})
