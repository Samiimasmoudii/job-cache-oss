"""Structured search preferences: the countries, role families, job titles and
keywords that actually drive what gets harvested and how it's ranked.

This is separate from `preferences.md` (which is the *voice* Claude writes in).
This module is the *search* side: where you want to work, what you want to do.

Storage: data/preferences.json. When that file doesn't exist yet, the API seeds a
view from the onboarding form (data/onboarding.json) so a new user sees their
onboarding choices pre-filled and editable — no need to re-run onboarding to change
a country or add a keyword. The harvester itself treats a missing file (and any
empty field) as "no restriction", i.e. the broadest possible search.
"""
from __future__ import annotations

import json
import os
import re
from typing import List

from normalize import (LOCATION_LABELS, ROLE_FAMILIES, TARGET_CITIES,
                       classify_city)
from queue_io import read_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFS_JSON_PATH = os.path.join(ROOT, "data", "preferences.json")
ONBOARDING_PATH = os.path.join(ROOT, "data", "onboarding.json")

# Empty list means "no restriction" for that dimension (the broadest search).
DEFAULTS = {
    "locations": [],       # canonical location tokens (see normalize.LOCATION_LABELS)
    "role_families": [],   # subset of normalize.ROLE_FAMILIES keys
    "titles": [],          # free-text job titles to boost / target
    "keywords": [],        # free-text skills/keywords to boost in ranking
    "experience": "",      # e.g. "1-3"
    "language": "",        # cover-letter default language
    "min_score": 20,       # hide jobs whose match score (%) is below this; 0 = show all
    "max_age_days": 30,    # hide postings older than this many days; 0 = no limit
}

def _int_in(value, default: int, lo: int, hi: int) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))

# Every field the classifier can return (normalize.ALL_FAMILIES), in display order.
ROLE_FAMILY_LABELS = [
    ("swe", "Software engineering"),
    ("ai_ml", "AI / ML (ML, data science, CV, NLP)"),
    ("ai_agentic", "AI / Agentic (LLMs, RAG, agents)"),
    ("data_eng", "Data engineering"),
    ("data_analytics", "Data & business analysis"),
    ("design", "Design, photo & video"),
    ("marketing", "Marketing & communications"),
    ("writing", "Writing, editing & translation"),
    ("sales", "Sales & business development"),
    ("customer_support", "Customer support & success"),
    ("product_project", "Product & project management"),
    ("consulting", "Consulting & strategy"),
    ("it_security", "IT support, networks & security"),
    ("people_hr", "HR & recruiting"),
    ("finance", "Finance & accounting"),
    ("legal", "Legal & compliance"),
    ("education", "Education & training"),
    ("healthcare", "Healthcare"),
    ("operations", "Operations & admin"),
    ("other", "Other roles"),
]
_ROLE_FAMILY_KEYS = {k for k, _ in ROLE_FAMILY_LABELS}


def _clean_list(value) -> List[str]:
    if not isinstance(value, list):
        return []
    out, seen = [], set()
    for item in value:
        s = str(item).strip()
        key = s.lower()
        if s and key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _normalize(raw: dict) -> dict:
    prefs = dict(DEFAULTS)
    prefs["locations"] = [t for t in _clean_list(raw.get("locations")) if t in TARGET_CITIES]
    prefs["role_families"] = [t for t in _clean_list(raw.get("role_families")) if t in _ROLE_FAMILY_KEYS]
    prefs["titles"] = _clean_list(raw.get("titles"))
    prefs["keywords"] = _clean_list(raw.get("keywords"))
    prefs["experience"] = str(raw.get("experience") or "").strip()
    prefs["language"] = str(raw.get("language") or "").strip()
    prefs["min_score"] = _int_in(raw.get("min_score"), DEFAULTS["min_score"], 0, 100)
    prefs["max_age_days"] = _int_in(raw.get("max_age_days"), DEFAULTS["max_age_days"], 0, 3650)
    return prefs


def load_structured() -> dict:
    """The user's saved search preferences, or the all-inclusive DEFAULTS."""
    if os.path.exists(PREFS_JSON_PATH):
        return _normalize(read_json(PREFS_JSON_PATH))
    return dict(DEFAULTS)


def seed_from_onboarding() -> dict:
    """Best-effort structured prefs derived from the onboarding form, for first-time
    display. Location display strings ('Paris', 'Remote (EU)', custom) map to canonical
    tokens; role chips split into known families vs. free-text titles."""
    ob = read_json(ONBOARDING_PATH)
    locations, seen = [], set()
    for city in _clean_list(ob.get("cities")):
        # Onboarding sends catalog tokens ("north-america"); custom entries are
        # free text ("Lyon") and get classified.
        tok = city if city in TARGET_CITIES else classify_city(city)
        if tok != "other" and tok not in seen:
            seen.add(tok)
            locations.append(tok)
    role_families, titles = [], []
    for role in _clean_list(ob.get("roles")):
        if role in _ROLE_FAMILY_KEYS:
            role_families.append(role)
        else:
            titles.append(role)
    return _normalize({
        "locations": locations,
        "role_families": role_families,
        "titles": titles,
        "keywords": [],
        "experience": ob.get("experience") or "",
        "language": ob.get("language") or "",
    })


def load_or_seed() -> dict:
    """Saved prefs if present; otherwise a view seeded from onboarding (not persisted)."""
    if os.path.exists(PREFS_JSON_PATH):
        return load_structured()
    return seed_from_onboarding()


def save_structured(raw: dict) -> dict:
    prefs = _normalize(raw)
    os.makedirs(os.path.dirname(PREFS_JSON_PATH), exist_ok=True)
    with open(PREFS_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=2)
    return prefs


# --- what the harvester / ranker actually consume ---------------------------
def target_locations(prefs: dict) -> set:
    """The set of canonical location buckets to keep. Empty pref = every bucket."""
    picked = set(prefs.get("locations") or [])
    return picked or set(TARGET_CITIES)


def feed_filters(prefs: Optional[dict] = None) -> dict:
    """What the Jobs feed hides, from the search preferences: anything that
    isn't in a chosen field (none chosen = every field), below the minimum match
    score, or older than the maximum age. Passed to db.get_jobs/count_jobs."""
    prefs = prefs if prefs is not None else load_structured()
    return {"min_score": (prefs.get("min_score") or 0) / 100.0,
            "max_age_days": prefs.get("max_age_days") or 0,
            "families": sorted(target_role_families(prefs)),
            # Only the places the user picked (none picked = everywhere), and
            # their own job titles count even outside the chosen fields.
            "locations": sorted(prefs.get("locations") or []),
            "titles": list(prefs.get("titles") or []),
            **level_filter(prefs)}


# What "your level" means, from the Experience preference: which seniority
# labels fit, and the most years a posting may ask for (None = no limit).
# No preference = every level except internships.
_LEVELS = {
    "": (["junior", "mid", "senior_plus"], None),
    "0-1": (["intern", "junior", "mid"], 2),
    "1-3": (["junior", "mid"], 5),
    "3-5": (["junior", "mid", "senior_plus"], 8),
    "5-8": (["mid", "senior_plus"], None),
    "8+": (["mid", "senior_plus"], None),
}


def level_filter(prefs: Optional[dict] = None) -> dict:
    prefs = prefs if prefs is not None else load_structured()
    seniorities, max_years = _LEVELS.get(str(prefs.get("experience") or ""), _LEVELS[""])
    return {"seniorities": seniorities, "max_years": max_years}


def target_role_families(prefs: dict) -> set:
    """The fields to keep. Empty pref = every field, including "other"."""
    picked = set(prefs.get("role_families") or [])
    return picked or _ROLE_FAMILY_KEYS


def extra_keywords(prefs: dict) -> List[str]:
    """Extra skill/title terms to fold into the ranker's skills overlap."""
    terms = []
    for term in list(prefs.get("keywords") or []) + list(prefs.get("titles") or []):
        s = str(term).strip().lower()
        if s and s not in terms:
            terms.append(s)
    return terms


def matches_title(title: Optional[str], prefs: dict) -> bool:
    """Whether a job title contains one of the user's target titles (whole words)."""
    t = f" {re.sub(r'[^a-z0-9à-ÿ]+', ' ', (title or '').lower())} "
    for want in prefs.get("titles") or []:
        w = re.sub(r"[^a-z0-9à-ÿ]+", " ", str(want).lower()).strip()
        if w and f" {w} " in t:
            return True
    return False


def ranking_args(prefs: Optional[dict] = None) -> dict:
    """Keyword arguments for ranker.score_job from the search preferences:
    extra keywords, the fields picked, and the targeted job titles."""
    prefs = prefs if prefs is not None else load_structured()
    return {"extra_skills": extra_keywords(prefs),
            "families": list(prefs.get("role_families") or []),
            "titles": list(prefs.get("titles") or [])}


def catalog() -> dict:
    """Option lists for the dashboard preferences editor."""
    return {
        "locations": [[tok, label] for tok, label in LOCATION_LABELS],
        "role_families": [[tok, label] for tok, label in ROLE_FAMILY_LABELS],
    }
