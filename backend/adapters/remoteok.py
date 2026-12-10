"""RemoteOK public API (keyless remote-jobs aggregator).

https://remoteok.com/api

The response is a JSON array whose first element is a legal/metadata notice, not a
job; it's skipped. Its terms ask apps to credit Remote OK and link back to the
posting, which the dashboard does via each job's source link.
"""
from __future__ import annotations

from typing import List

from adapters._payload import jobs_from
from http_util import get_json
from models import Job
from normalize import strip_html

BASE = "https://remoteok.com/api"


def parse(company: dict, payload: list) -> List[Job]:
    # The first element, the legal notice, has no id, so jobs_from skips it.
    def job(j: dict) -> Job:
        desc = j.get("description") or ""
        return Job(
            company=(j.get("company") or "").strip() or "Unknown",
            ats_type="remoteok",
            ats_job_id=str(j.get("id")),
            title=j.get("position") or j.get("title") or "",
            location_raw=j.get("location") or "Remote",
            description=strip_html(desc),
            apply_url=j.get("url") or j.get("apply_url") or "",
            posted_at=j.get("date"),
            is_startup=False,
        )
    return jobs_from(payload, None, job)


def fetch(company: dict) -> List[Job]:
    return parse(company, get_json(BASE))
