"""Read a board's JSON through here: it is strangers' data.

One odd posting is skipped and the rest kept. A payload we can't read at all
raises BadPayload instead of returning [], because to the harvester an empty
list means "the board lists nothing", and it closes every posting of a
single-company board that is missing from what we return.
"""
from __future__ import annotations

from typing import Any, Callable, List, Optional

from models import Job

# Job fields the harvester treats as text (enrich, ranking, the database).
_TEXT_FIELDS = ("company", "ats_job_id", "title", "location_raw", "description", "apply_url")


class BadPayload(ValueError):
    """The board answered, but not in a shape we understand."""


class Postings(list):
    """jobs_from's result. `skipped` counts postings the board lists that we
    couldn't read: the harvester then closes nothing, as one may be a saved job."""
    skipped = 0


def rows(payload: Any, key: Optional[str] = None) -> list:
    """The list of postings: payload[key], or the payload itself when key is None.
    A present key holding null counts as an empty list."""
    if key is not None:
        if not isinstance(payload, dict):
            raise BadPayload(f"expected an object with {key!r}, got {type(payload).__name__}")
        if key not in payload:
            raise BadPayload(f"expected an object with {key!r}, it has none")
        payload = [] if payload[key] is None else payload[key]
    if not isinstance(payload, list):
        raise BadPayload(f"expected a list of postings, got {type(payload).__name__}")
    return payload


def jobs_from(payload: Any, key: Optional[str], build: Callable[[dict], Job]) -> List[Job]:
    """build(item) for every posting in rows(payload, key), skipping any item that
    is not an object, that build() can't read, that has no id, or whose text
    fields are not text."""
    jobs = Postings()
    for item in rows(payload, key):
        jobs.skipped += 1  # until it is kept below
        if not isinstance(item, dict):
            continue
        try:
            job = build(item)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        texts = [getattr(job, f) for f in _TEXT_FIELDS]
        if not all(isinstance(t, str) for t in texts) or job.ats_job_id in ("", "None"):
            continue
        jobs.skipped -= 1
        for f, t in zip(_TEXT_FIELDS, texts):
            # A lone surrogate ("\ud800") is legal JSON, but SQLite refuses to store
            # it and would fail the whole batch: replace it.
            setattr(job, f, t.encode("utf-8", "replace").decode("utf-8"))
        jobs.append(job)
    return jobs
