"""Free deterministic ranker: scores a job against the user's own CV. No LLM, no network.

Score = 0.55 * skills_overlap + 0.30 * role_match + 0.15 * recency, clamped to [0, 1].
Your AI does the *deep* tailoring later; this only gives the dashboard a good default sort.

Nothing here is specific to one person or profession: the skills come from the
"Skills"-style sections of cv/cv.md plus the keywords and titles in the search
preferences, and the role match follows the fields the user picked.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import os

from normalize import classify_role_family, parse_date, title_family

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CV_PATH = os.path.join(ROOT, "cv", "cv.md")

# Headings whose lines list skills, in the languages users write CVs in.
_SKILL_HEADING = re.compile(
    r"skill|tool|technolog|software|stack|competenc|expertise|proficienc|language|"
    r"certif|registration|qualification|licen[cs]e|specialis|specializ|"
    r"compétence|competence|outils|logiciel|kenntnisse|fähigkeit|habilidad|herramienta",
    re.I)
_HEADING = re.compile(r"^\s*(#{1,6}\s+|\*\*[^*]{2,40}\*\*\s*:?\s*$|[A-Z][A-Za-z &/]{2,40}:\s*$)")
_INLINE = re.compile(r"^[-*+]?\s*\**([A-Za-z][^:*]{1,40})\**\s*:\s*(.+)$")
_SPLIT = re.compile(r"[,;|•·/\n]| and | et | und ")
_CV_CACHE: dict = {"key": None, "skills": []}


def skills_from_cv_text(text: str) -> List[str]:
    """Pull skill terms out of a markdown CV: every item listed under a heading
    that looks like "Skills", "Tools", "Languages", "Software", "Compétences"...
    Items are split on commas, bullets and slashes; a "Label:" prefix is
    dropped. Returns lower-case terms of 2-40 characters, at most 5 words."""
    out: List[str] = []
    in_skills = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("<!--"):
            continue
        inline = _INLINE.match(line)
        if inline and not line.startswith("#") and _SKILL_HEADING.search(inline.group(1)):
            _add_terms(inline.group(2), out)  # "Skills: Lightroom, Photoshop"
            continue
        if _HEADING.match(line) or line.startswith("#"):
            in_skills = bool(_SKILL_HEADING.search(line))
            label_rest = line.split(":", 1)[1] if ":" in line and not line.startswith("#") else ""
            if not (in_skills and label_rest.strip()):
                continue
            line = label_rest
        if not in_skills:
            continue
        line = re.sub(r"^[-*+]\s*", "", line)
        line = re.sub(r"^\*\*[^*]+\*\*\s*:?", "", line)   # "**Programming:** python, ..."
        if ":" in line:
            line = line.split(":", 1)[1]
        _add_terms(line, out)
    return out


def _add_terms(line: str, out: List[str]) -> None:
    line = re.sub(r"\([^)]*\)", "", line).replace("*", "").replace("`", "")
    line = re.sub(r"\b([a-z])/([a-z])\b", lambda m: m.group(1) + "\u2215" + m.group(2), line, flags=re.I)  # keep "A/B testing" whole
    for item in _SPLIT.split(line):
        term = item.strip(" .-\t").lower().replace("\u2215", "/")
        if (2 <= len(term) <= 40 and len(term.split()) <= 5
                and not any(c in term for c in "<>@") and "http" not in term
                and term not in out):
            out.append(term)


def cv_skills(path: Optional[str] = None) -> List[str]:
    """Skills from the user's CV, re-read only when the file changes."""
    path = path or CV_PATH
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return []
    if _CV_CACHE["key"] != key:
        try:
            with open(path, encoding="utf-8") as f:
                _CV_CACHE["skills"] = skills_from_cv_text(f.read())
        except OSError:
            _CV_CACHE["skills"] = []
        _CV_CACHE["key"] = key
    return list(_CV_CACHE["skills"])

# Number of matched skills that counts as a "full" overlap score.
_SKILLS_SATURATION = 8
# Postings older than this (days) get zero recency credit.
_RECENCY_WINDOW_DAYS = 60.0


_PATTERN_CACHE: dict = {}


def _skill_pattern(skill: str) -> "re.Pattern":
    """Whole-word match for a skill, so "java" doesn't hit "javascript", "rag"
    doesn't hit "storage", and "api" doesn't hit "rapid". Boundaries are
    "not a letter/digit" rather than \\b, so skills with symbols ("c++",
    "node.js", "ci/cd") still match. A plural "s" is allowed ("pipelines", "apis"); a trailing
    "+" or "#" counts as part of the word, so "c" doesn't hit "c++" or "c#"."""
    pat = _PATTERN_CACHE.get(skill)
    if pat is None:
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(skill) + r"s?(?![a-z0-9+#])")
        _PATTERN_CACHE[skill] = pat
    return pat


def _recency(posted_at: Optional[str], now: Optional[datetime] = None) -> float:
    dt = parse_date(posted_at)
    if dt is None:
        return 0.5  # unknown date → neutral
    now = now or datetime.now(timezone.utc)
    days = max(0.0, (now - dt).total_seconds() / 86400.0)
    return max(0.0, 1.0 - days / _RECENCY_WINDOW_DAYS)


def _skills_overlap(text: str, extra_skills: Optional[List[str]] = None,
                    skills: Optional[List[str]] = None) -> Tuple[float, List[str]]:
    hay = f" {text.lower()} "
    # The CV's skills plus any keywords/titles the user set in their search
    # preferences, so ranking follows what they actually want, not just the CV.
    vocab = list(cv_skills() if skills is None else skills)
    for s in (extra_skills or []):
        s = (s or "").strip().lower()
        if s and s not in vocab:
            vocab.append(s)
    # Cheap substring test first: most skills aren't in a given posting, and
    # the whole-word regex is what made re-scoring thousands of jobs slow.
    matched = [s for s in vocab if s in hay and _skill_pattern(s).search(hay)]
    score = min(1.0, len(matched) / _SKILLS_SATURATION)
    return score, matched


def score_job(title: str, description: str, posted_at: Optional[str] = None,
              now: Optional[datetime] = None,
              extra_skills: Optional[List[str]] = None,
              skills: Optional[List[str]] = None,
              families: Optional[List[str]] = None,
              titles: Optional[List[str]] = None) -> Tuple[float, List[str]]:
    """Return (match_score in [0,1], human-readable reasons).

    `skills` defaults to the CV's skills, `families` to the fields picked in the
    search preferences (none picked = no preference), `titles` to the job titles
    the user is targeting."""
    combined = f"{title}\n{description}"
    skills_score, matched = _skills_overlap(combined, extra_skills, skills)

    t_low = f" {(title or '').lower()} "
    wanted_title = any(tt and f" {tt.lower().strip()} " in t_low or
                       (tt and tt.lower().strip() in t_low and len(tt.strip()) > 3)
                       for tt in (titles or []))
    fam_title = title_family(title)
    fam = classify_role_family(title, description)
    if wanted_title:
        role_score = 1.0
    elif families:
        if fam_title in families:
            role_score = 1.0
        elif fam in families:
            role_score = 0.5
        else:
            role_score = 0.0
    else:
        role_score = 1.0 if fam_title else 0.5  # no field picked: any named field counts

    rec = _recency(posted_at, now)
    total = 0.55 * skills_score + 0.30 * role_score + 0.15 * rec
    total = round(max(0.0, min(1.0, total)), 3)

    reasons: List[str] = []
    if matched:
        top = ", ".join(matched[:6])
        reasons.append(f"Matches your skills: {top}")
    if wanted_title:
        reasons.append("Title matches a job title you're targeting")
    elif families and role_score >= 1.0:
        reasons.append("Title is in a field you picked")
    elif families and role_score > 0:
        reasons.append("Field you picked, from the description")
    if rec >= 0.7:
        reasons.append("Recently posted")
    if not reasons:
        reasons.append("Low relevance to your CV")
    return total, reasons
