"""Free heuristic sponsorship flagging. Hints only — never used to filter jobs out.

Works sentence by sentence. A sentence that talks about visas, sponsorship,
work permits or relocation is read for negation ("unable to offer visa
sponsorship", "visa sponsorship is not available", "we don't sponsor"), so the
mere words "visa sponsorship" no longer count as an offer. Any negative
sentence wins over a positive one, because a wrong "likely sponsors" costs the
user an application they can't take, while a wrong "silent" costs nothing.
"""
from __future__ import annotations

import re

_SENTENCE = re.compile(r"(?<=[.!?;\n])\s+|\n+")

# A sentence is about sponsorship if it mentions one of these.
_TOPIC = re.compile(
    r"visa|sponsor|work permit|work authori[sz]ation|right to work|relocat|immigration|"
    r"eligible to work|authori[sz]ed to work|permis de travail|parrainage|"
    r"arbeitserlaubnis|aufenthaltstitel|visum|arbeitsvisum|blaue karte|blue card|"
    r"certificate of sponsorship|skilled worker", re.I)

# Statements that rule sponsorship out (checked on topic sentences only).
_NEGATIVE = re.compile(
    r"\b(no|not|unable|cannot|can't|can not|won't|will not|don't|do not|doesn't|does not|"
    r"isn't|is not|aren't|are not|without|neither|nor|unfortunately|never)\b|n't\b|"
    r"must (already )?(have|hold|possess|be (legally )?(eligible|authori[sz]ed|able to work))|"
    r"(already|currently) (have|hold|possess)|required to have|existing (right|work)|"
    r"pas de|ne .{0,30} pas|aucun|kein(e|en)?\b|nicht", re.I)

# Statements that offer it. Relocation help alone isn't a visa offer (it's in
# plenty of benefits lists for people who already have the right to work), so
# it only counts in a sentence that is also about visas or immigration.
_POSITIVE = re.compile(
    r"visa sponsorship|we (can |will |do )?sponsor|sponsorship (is )?(available|provided|offered)|"
    r"sponsor (your |a )?visas?|visa (support|assistance)|immigration support|"
    r"work permits? (support|assistance|provided|sponsored)|certificate of sponsorship|"
    r"skilled worker (visa|route) (sponsorship|available)|unterstützung (beim|bei der) (visum|visa|arbeitserlaubnis)|"
    r"(visum|visa|arbeitserlaubnis)\w* (wird|werden) (übernommen|unterstützt)", re.I)
_VISA_WORDS = re.compile(r"visa|immigration|work permit|sponsor", re.I)

# Export-control and security-clearance boilerplate ("may need an export
# licence", "eligible to access export-controlled technology") is about the
# law on technology transfer, not about sponsoring a visa.
_NOT_ABOUT_VISAS = re.compile(r"export|itar|\bear\b|security clearance|deemed export", re.I)


def classify_sponsorship(description: str) -> str:
    """'no_sponsorship', 'likely_sponsors' or 'silent'."""
    text = (description or "").replace("\u2019", "'").replace("\u2018", "'").strip()
    if not text:
        return "silent"
    positive = False
    for sentence in _SENTENCE.split(text):
        if not _TOPIC.search(sentence) or _NOT_ABOUT_VISAS.search(sentence):
            continue
        if _NEGATIVE.search(sentence):
            return "no_sponsorship"
        if _POSITIVE.search(sentence) or ("relocat" in sentence.lower() and _VISA_WORDS.search(sentence)):
            positive = True
    return "likely_sponsors" if positive else "silent"
