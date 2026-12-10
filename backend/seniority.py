"""Free heuristic seniority + required-years detection.

Used by the "your level" filter, which follows the user's Experience preference
(prefs.level_filter). These are hints for filtering, not hard truth.
"""
from __future__ import annotations

import re
from typing import Optional

def _words(*terms):
    """Whole-word, case-insensitive match for any of `terms` (so "intern" no
    longer matches "internal" or "international", nor "stage" "backstage")."""
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(x) for x in terms) + r")(?![a-z0-9])", re.I)


# Internships, working-student and apprenticeship posts: usually only open to
# people still studying, so they get their own level.
_INTERN = _words(
    "intern", "interns", "internship", "internships", "stage", "stagiaire", "werkstudent",
    "werkstudentin", "working student", "praktikum", "praktikant", "praktikantin",
    "alternance", "alternant", "alternante", "apprentice", "apprenticeship", "apprenti",
    "apprentie", "thesis", "master thesis", "masterarbeit", "summer analyst", "co-op",
)
_JUNIOR = _words(
    "junior", "jr", "graduate", "grad", "new grad", "entry level", "entry-level", "trainee",
    "early career", "débutant", "debutant",
)
# "Manager" and "expert" alone aren't seniority: an account manager or
# customer-success manager is often a 1-3 year role. Their years requirement
# (below) still marks the senior ones.
_SENIOR = _words(
    "senior", "sr", "staff", "principal", "lead", "head of", "director", "vp",
    "vice president", "distinguished", "architect", "fellow", "senior manager",
    "general manager", "chief",
)

# "5+ years", "5 years", "3-5 years", "at least 4 years", "minimum 3 ans", "5 ans d'expérience"
_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|-\s*\d{1,2})?\s*(?:years|year|yrs|ans|année|annees|années)",
    re.IGNORECASE,
)


def classify_seniority(title: str, description: str = "") -> str:
    """intern / junior / mid / senior_plus, from the title first."""
    t = title or ""
    if _INTERN.search(t):
        return "intern"
    if _JUNIOR.search(t):
        return "junior"
    if _SENIOR.search(t):
        return "senior_plus"
    # Title is neutral: a description demanding many years still implies senior.
    yrs = extract_required_years(description)
    if yrs is not None and yrs >= 6:
        return "senior_plus"
    return "mid"


def extract_required_years(description: str) -> Optional[int]:
    """Smallest 'N years' figure mentioned in an experience context (the entry bar)."""
    if not description:
        return None
    nums = []
    for m in _YEARS_RE.finditer(description):
        try:
            n = int(m.group(1))
        except ValueError:
            continue
        if 0 < n <= 20:  # ignore noise like "2024 years"
            nums.append(n)
    return min(nums) if nums else None
