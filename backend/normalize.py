"""Shared normalization helpers: HTML stripping, dates, city + role-family classification."""
from __future__ import annotations

import functools
import html
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n{3,}")
_HREF_RE = re.compile(r'<a\b[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_SOCIAL_DOMAINS = {"linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com", "youtube.com"}

# --- Application links --------------------------------------------------------
# Arbeitnow runs one site per country (arbeitnow.com, .co.uk, .ch, .nl, .fr, ...).
_ARBEITNOW_HOST_RE = re.compile(r"^(www\.)?arbeitnow(\.[a-z]{2,})+$")
# Hosts that only ever serve application forms / job postings.
_ATS_HOSTS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com",
    "myworkdayjobs.com", "personio.de", "personio.com", "recruitee.com", "teamtailor.com",
    "join.com", "bamboohr.com", "breezy.hr", "jobvite.com", "icims.com", "softgarden.io",
    "successfactors.com", "successfactors.eu", "pinpointhq.com", "homerun.co", "rippling.com",
    "dvinci-easy.com", "onlyfy.jobs", "workforcenow.adp.com",
)
_JOB_HOST_PREFIXES = ("jobs.", "careers.", "career.", "karriere.", "apply.", "join.")
# Path words that mark a posting / application page, in the languages the boards use.
_JOB_PATH_WORDS = {
    "job", "jobs", "career", "careers", "karriere", "stellen", "stellenangebote", "stelle",
    "vacancy", "vacancies", "vacature", "vacatures", "position", "positions", "opening",
    "openings", "offre", "offres", "emploi", "emplois", "recrutement", "apply", "application",
    "bewerben", "bewerbung",
}
# Never an application: documents and legal pages linked from the posting's footer.
_DOC_EXTENSIONS = (".pdf", ".doc", ".docx", ".odt", ".rtf", ".png", ".jpg", ".jpeg")
_NOT_APPLY_WORDS = {"privacy", "datenschutz", "impressum", "imprint", "legal", "terms", "cookie",
                    "cookies", "agb", "gdpr", "dsgvo"}


def is_arbeitnow_url(url: Optional[str]) -> bool:
    """True for any of Arbeitnow's country sites, not just arbeitnow.com."""
    return bool(_ARBEITNOW_HOST_RE.match(urlparse(url or "").netloc.lower()))


def _host_and_words(url: str):
    u = urlparse(url)
    host = u.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    words = {w for w in re.split(r"[^a-z0-9]+", u.path.lower()) if w}
    return host, u.path.lower(), words


def looks_like_application_url(url: Optional[str]) -> bool:
    """Whether a link plausibly leads to a job posting or application form.

    Used to choose among the links buried in an aggregator's posting: footers
    there also link to the board's own other pages, the employer's homepage,
    privacy notices (often PDFs), and "how it works" pages, none of which is
    somewhere you can apply.
    """
    if not url or not url.lower().startswith("http"):
        return False
    host, path, words = _host_and_words(url)
    if path.endswith(_DOC_EXTENSIONS) or words & _NOT_APPLY_WORDS:
        return False
    if is_arbeitnow_url(url):
        return False  # the board's own pages; the caller keeps its listing URL instead
    if any(host == h or host.endswith("." + h) for h in _ATS_HOSTS):
        return True
    if host.startswith(_JOB_HOST_PREFIXES):
        return True
    return bool(words & _JOB_PATH_WORDS)

# --- Target locations -------------------------------------------------------
# Canonical location buckets. Ordered: specific cities first, then country-level
# catch-alls, so "Paris" wins over the generic "france" bucket. Every token here
# is a location the harvester can keep; the user's preferences (prefs.py) pick a
# subset, and an empty preference means "all of these".
_CITY_PATTERNS = [
    # --- specific cities ---
    ("paris", ["paris", "ile-de-france", "île-de-france", "ile de france", "boulogne", "montrouge"]),
    ("london", ["london"]),
    ("brussels", ["brussels", "bruxelles", "brussel"]),
    ("geneva", ["geneva", "genève", "geneve", "zurich", "zürich", "lausanne", "basel", "bern", "zug"]),
    ("amsterdam", ["amsterdam"]),
    ("berlin", ["berlin"]),
    ("munich", ["munich", "münchen", "muenchen"]),
    ("dublin", ["dublin"]),
    ("madrid", ["madrid"]),
    ("barcelona", ["barcelona", "barcelone"]),
    ("lisbon", ["lisbon", "lisboa", "lisbonne"]),
    ("milan", ["milan", "milano"]),
    ("stockholm", ["stockholm"]),
    ("copenhagen", ["copenhagen", "københavn", "kobenhavn"]),
    # --- country-level catch-alls (only reached if no specific city matched) ---
    ("france", ["france", "lyon", "toulouse", "nantes", "bordeaux", "lille", "marseille",
                "nice", "sophia antipolis", "rennes", "grenoble", "montpellier", "strasbourg"]),
    ("uk", ["united kingdom", "england", "scotland", "wales", ", uk", "(uk)", "uk)"]),
    ("belgium", ["belgium", "belgique", "belgië", "antwerp", "antwerpen", "ghent", "gent", "leuven"]),
    ("switzerland", ["switzerland", "suisse", "schweiz"]),
    ("netherlands", ["netherlands", "nederland", "holland", "rotterdam", "utrecht", "eindhoven", "the hague"]),
    ("germany", ["germany", "deutschland", "hamburg", "frankfurt", "cologne", "köln", "koeln",
                 "stuttgart", "düsseldorf", "dusseldorf", "leipzig"]),
    ("spain", ["spain", "españa", "espana", "valencia", "seville", "sevilla", "málaga", "malaga", "bilbao"]),
    ("italy", ["italy", "italia", "rome", "roma", "turin", "torino", "bologna"]),
    ("portugal", ["portugal", "porto"]),
    ("ireland", ["ireland", "irlande"]),
    ("sweden", ["sweden", "sverige", "gothenburg", "göteborg", "malmö", "malmo"]),
    ("denmark", ["denmark", "danmark"]),
    ("poland", ["poland", "polska", "warsaw", "warszawa", "kraków", "krakow", "wrocław", "wroclaw"]),
    ("eu-other", ["vienna", "austria", "wien", "helsinki", "finland", "oslo", "norway", "prague",
                  "praha", "czech", "budapest", "hungary", "athens", "greece", "luxembourg",
                  "tallinn", "estonia", "vilnius", "lithuania", "bucharest", "romania",
                  "sofia", "bulgaria"]),
    # --- the rest of the world (so the app isn't Europe-only) ---
    ("north-america", ["united states", "usa", "u.s.", "new york", "san francisco", "los angeles",
                       "seattle", "boston", "chicago", "austin", "denver", "atlanta", "miami",
                       "washington, dc", "canada", "toronto", "vancouver", "montreal", "montréal",
                       ", ca", ", ny", ", tx", ", wa", ", ma", ", il", "(us)", "us only", "us-based"]),
    ("latam", ["mexico", "méxico", "brazil", "brasil", "são paulo", "sao paulo", "argentina",
               "buenos aires", "colombia", "bogotá", "bogota", "chile", "santiago", "peru", "latam",
               "latin america"]),
    ("asia-pacific", ["india", "bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "pune",
                      "singapore", "japan", "tokyo", "china", "shanghai", "beijing", "hong kong",
                      "korea", "seoul", "australia", "sydney", "melbourne", "new zealand",
                      "auckland", "philippines", "manila", "indonesia", "jakarta", "vietnam",
                      "malaysia", "thailand", "bangkok", "apac"]),
    ("mea", ["united arab emirates", "uae", "dubai", "abu dhabi", "saudi", "riyadh", "qatar",
             "doha", "israel", "tel aviv", "egypt", "cairo", "morocco", "casablanca", "tunisia",
             "tunis", "nigeria", "lagos", "kenya", "nairobi", "south africa", "cape town",
             "johannesburg", "turkey", "istanbul", "middle east", "africa"]),
]

# Human labels + a stable display order for every canonical bucket. Single source
# of truth reused by the harvester filter, the API catalog, and the dashboard.
LOCATION_LABELS = [
    ("paris", "Paris"),
    ("london", "London"),
    ("brussels", "Brussels"),
    ("geneva", "Switzerland (Geneva / Zürich)"),
    ("amsterdam", "Amsterdam"),
    ("berlin", "Berlin"),
    ("munich", "Munich"),
    ("dublin", "Dublin"),
    ("madrid", "Madrid"),
    ("barcelona", "Barcelona"),
    ("lisbon", "Lisbon"),
    ("milan", "Milan"),
    ("stockholm", "Stockholm"),
    ("copenhagen", "Copenhagen"),
    ("france", "France (other cities)"),
    ("uk", "UK (other cities)"),
    ("belgium", "Belgium (other)"),
    ("switzerland", "Switzerland (other)"),
    ("netherlands", "Netherlands"),
    ("germany", "Germany (other)"),
    ("spain", "Spain (other)"),
    ("italy", "Italy (other)"),
    ("portugal", "Portugal (other)"),
    ("ireland", "Ireland (other)"),
    ("sweden", "Sweden"),
    ("denmark", "Denmark"),
    ("poland", "Poland"),
    ("eu-other", "Rest of Europe"),
    ("north-america", "North America"),
    ("latam", "Latin America"),
    ("asia-pacific", "Asia-Pacific"),
    ("mea", "Middle East & Africa"),
    ("remote-eu", "Remote (EU eligible)"),
    ("remote-global", "Remote (Worldwide)"),
    ("other", "Anywhere else"),
]

# The full set of locations the harvester can keep (used as the "all" default).
TARGET_CITIES = {tok for tok, _ in LOCATION_LABELS}

_REMOTE_HINTS = ["remote", "télétravail", "teletravail", "anywhere", "worldwide",
                 "work from home", "distributed", "wfh"]
_EU_HINTS = ["europe", " eu ", "eu)", "(eu", "emea", "france", "eea", "cet", "cest",
             "united kingdom", "germany", "spain", "ireland", "netherlands", "belgium"]
_GLOBAL_HINTS = ["anywhere", "worldwide", "global", "world wide", "work from anywhere"]
# Region-level EU eligibility stated without a city or the word "remote"
# (aggregators often list just "Europe", "EMEA", "EU", "United Kingdom").
_EU_REGION = ["europe", "emea", "eea", "european union", " eu ", "(eu", "eu)",
              "united kingdom", " uk "]
# Remote roles that explicitly restrict to a non-EU region: dropped as "other".
_NON_EU_HINTS = ["united states", " usa", "(usa", "u.s.", ", us", "(us)", "us only",
                 "us-based", "us based", "canada", "brazil", "latam", "apac", "india",
                 "australia", "singapore", "philippines", "nigeria", "mexico", "argentina",
                 "united arab", "uae", "americas only", "north america"]

# --- Role families ----------------------------------------------------------
# Ordered by priority: first family whose keywords hit wins the label.
ROLE_FAMILIES = [
    ("ai_agentic", ["llm", "large language model", "agentic", "ai agent", "generative ai",
                     "gen ai", "genai", "rag", "prompt", "foundation model"]),
    ("ai_ml", ["machine learning", " ml ", "ml engineer", "mlops", "deep learning", "nlp",
               "computer vision", "data scientist", "research scientist", "ai engineer",
               "artificial intelligence", "recommendation", "ranking"]),
    ("data_eng", ["data engineer", "data engineering", "etl", "elt", "spark", "kafka",
                  "airflow", "data platform", "analytics engineer", "data pipeline",
                  "data infrastructure", "warehouse", "databricks"]),
    ("swe", ["software engineer", "software developer", "backend", "back-end", "back end",
             "frontend", "front-end", "front end", "full stack", "full-stack", "fullstack",
             "developer", "sde", "platform engineer", "web engineer", "python engineer"]),
]


def parse_date(value) -> Optional[datetime]:
    """Parse any posted_at shape the adapters hand us into an aware UTC datetime:
    epoch seconds or millis (Arbeitnow, Himalayas, Lever), ISO 8601 with or
    without an offset / trailing Z, or a bare YYYY-MM-DD. None if unparseable."""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    if v.isdigit():
        num = int(v)
        if num > 10_000_000_000:  # millis
            num //= 1000
        try:
            return datetime.fromtimestamp(num, tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(v[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


ISO_UTC_FORMAT = "%Y-%m-%dT%H:%M:%S+00:00"


def normalize_posted_at(value) -> Optional[str]:
    """One canonical posted_at string ("2026-09-30T12:06:20+00:00", always UTC)
    so it sorts correctly as text in SQL and parses with JS `new Date()`.
    Unparseable values become None (shown as "Unknown date")."""
    dt = parse_date(value)
    return dt.strftime(ISO_UTC_FORMAT) if dt else None


# Names Windows treats as devices, with or without an extension: a folder or
# file called "aux" or "con.md" can't be created or opens the device instead.
WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}


def slugify(name: str) -> str:
    """A safe folder name for a company. Accents are folded ("Société" ->
    "societe"); a name with no Latin letters at all (日本, Ελλάδα) gets a short
    stable hash, so two such companies never share one folder.

    Windows can't create a folder named after a device (CON, aux, NUL, COM1...),
    so those get a suffix. Long names are cut to 80 chars plus a hash of the
    full name: under the 255-byte name limit, under Windows' 260-char path
    limit, still accepted back by Import, and still distinct."""
    import hashlib
    import unicodedata
    raw = (name or "").strip()
    folded = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    if len(s) > 80:
        s = s[:69].rstrip("-") + "-" + hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()[:10]
    if s:
        return s + "-co" if s in WINDOWS_RESERVED else s
    if not raw:
        return "company"
    return "company-" + hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()[:10]


def strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    # Unescape first: some ATSs (e.g. Greenhouse) return entity-encoded HTML ("&lt;p&gt;"),
    # so real tags only appear after unescaping. Then strip tags, then unescape any leftovers.
    text = html.unescape(text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _WS_RE.sub(" ", text)
    text = _NL_RE.sub("\n\n", text)
    return text.strip()


def extract_apply_link(raw_html: Optional[str], exclude_domain: str = "") -> Optional[str]:
    """Best-effort pull of the real application-form link out of an aggregator's
    raw HTML job description.

    Boards like Arbeitnow don't host a form themselves: their API's own "url"
    field points back to their own listing page, and the link to the
    employer's ATS is often an <a href> somewhere in the description ("Apply
    here: ..."). Call this BEFORE strip_html() throws the tags away.

    A link whose text or href says "apply" wins. Otherwise the last link that
    looks_like_application_url() (an ATS host, a jobs./careers. host, or a
    jobs/careers/stellen-style path; apply links are usually near the end).
    Documents, legal pages and the board's own pages never qualify. Returns
    None when nothing qualifies, so callers keep the board's listing URL,
    which is better than a guess: for Arbeitnow, the app follows that page's
    own Apply redirect to the real form when the job is opened.

    `exclude_domain` drops any host containing it, e.g. a board's own domain.
    """
    if not raw_html:
        return None
    candidates = []
    for href, text in _HREF_RE.findall(html.unescape(raw_html)):
        href = href.strip()
        if not href.lower().startswith("http"):
            continue
        host, path, words = _host_and_words(href)
        if exclude_domain and exclude_domain in host:
            continue
        if any(d in host for d in _SOCIAL_DOMAINS) or is_arbeitnow_url(href):
            continue
        if path.endswith(_DOC_EXTENSIONS) or words & _NOT_APPLY_WORDS:
            continue
        candidates.append((href, _TAG_RE.sub(" ", text).strip().lower()))
    for href, text in candidates:
        if "apply" in text or "apply" in href.lower():
            return href
    for href, _text in reversed(candidates):
        if looks_like_application_url(href):
            return href
    return None


def _region_of(padded: str) -> str:
    for token, needles in _CITY_PATTERNS[-4:]:  # the four rest-of-world buckets
        if any(n in padded for n in needles):
            return token
    return "other"


def classify_city(location_raw: Optional[str]) -> str:
    loc = (location_raw or "").lower()
    if not loc:
        return "other"
    for city, needles in _CITY_PATTERNS:
        if any(n in loc for n in needles):
            return city
    padded = f" {loc} "
    # A bare EU region ("Europe", "EMEA", "EU") with no city is EU-eligible.
    if any(h in padded for h in _EU_REGION):
        return "remote-eu"
    is_remote = any(h in loc for h in _REMOTE_HINTS)
    if is_remote:
        # A remote role pinned to a non-EU region: bucket it by that region, so
        # users outside Europe can keep it and European users can leave it out.
        if any(h in padded for h in _NON_EU_HINTS):
            return _region_of(padded)
        if any(h in padded for h in _EU_HINTS):
            return "remote-eu"
        if loc.strip() in ("remote", "fully remote", "100% remote", "remote work"):
            # Bare "remote" — assume EU-eligible; the sponsorship flag is the real filter.
            return "remote-eu"
        if any(h in padded for h in _GLOBAL_HINTS):
            return "remote-global"
        # Generic remote with no geo at all: keep as worldwide-eligible.
        return "remote-global"
    return "other"


# A role family is only ever given to an engineering job, decided by its TITLE.
# The description is company boilerplate as often as it's about the role: an AI
# company's "we build agentic GenAI" paragraph used to make its account
# executives, recruiters and CFO "ai_agentic" too.
_ENG_TITLE = re.compile(
    r"(?<![a-z0-9])(engineer|engineering|developer|programmer|scientist|architect|researcher|"
    r"sre|devops|devsecops|mlops|dataops|swe|sde|backend|back-end|frontend|front-end|"
    r"full[- ]?stack|software|coder|technologist|cto|"
    r"ingénieur|ingenieur|développeur|developpeur|entwickler|informaticien|architecte|"
    r"data science|machine learning|computer vision)(?![a-z0-9])", re.I)
# Never an engineering role, whatever else the title says ("Sales Engineer",
# "Pre-Sales Consultant", "Founder's Associate", "AI Product Manager", ...).
_NON_ENG_TITLE = re.compile(
    r"(?<![a-z0-9])(sales|pre-?sales|presales|account executive|account manager|account director|"
    r"business development|bdr|sdr|customer success|partnerships? manager|"
    r"marketing manager|marketing lead|head of marketing|growth marketer|content marketer|"
    r"recruiter|recruiting|recruitment|talent|sourcer|human resources|hr|people partner|"
    r"people operations|ceo|cfo|coo|cmo|chief of staff|chief executive|chief financial|"
    r"chief operating|founder'?s associate|founders associate|office manager|"
    r"executive assistant|copywriter|paralegal|lawyer|legal counsel|accountant|bookkeeper|"
    r"vertrieb|chargée? de recrutement|"
    r"product manager|product owner|project manager|program manager|programme manager|"
    r"designer|analyst|trainer|tutor|annotator|rater|writer)(?![a-z0-9])", re.I)


def is_engineering_title(title: Optional[str]) -> bool:
    """Whether a job title is an engineering / technical role at all."""
    t = title or ""
    return bool(_ENG_TITLE.search(t)) and not _NON_ENG_TITLE.search(t)


def _needle_re(needles):
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(n.strip()) for n in needles) + r")(?![a-z0-9])", re.I)


_FAMILY_RES = [(fam, _needle_re(needles)) for fam, needles in ROLE_FAMILIES]


# Non-engineering fields, decided by the title alone (whole words). Order is
# priority: "Product Designer" is design, "Content Marketing Manager" is
# marketing, "Customer Success Manager" is support and "GTM Recruiter" is HR,
# not sales.
NON_TECH_FAMILIES = [
    ("healthcare", ["nurse consultant", "nurse educator", "sister", "matron", "hca", "healthcare assistant", "health care assistant", "midwife", "paramedic", "care worker", "support worker", "carer", "phlebotomist", "physiotherapist", "occupational therapist", "pharmacy", "dental", "facharzt", "fachärztin", "arzt", "ärztin", "medizin", "pflege", "infirmier", "infirmière", "kosmetikerin", "care assistant", "veterinary", "radiographer", "midwife", "nurse", "nursing", "doctor", "physician", "therapist", "pharmacist",
                    "medical", "clinical", "dentist", "caregiver", "psychologist"]),
    ("design", ["designer (m/w/d)", "art", "creative", "grafik", "designerin", "designer", "design", "ux", "ui", "graphic", "illustrator", "illustration",
                "art director", "creative director", "animator", "motion", "3d artist",
                "photographer", "photography", "photo editor", "retoucher", "videographer",
                "video editor", "video producer", "cinematographer", "visual"]),
    ("marketing", ["user acquisition", "crm", "affiliate", "community engagement", "community", "events", "event manager", "sponsorship manager", "marketing", "marketer", "growth", "seo", "sem", "ppc", "brand",
                   "social media", "community manager", "communications", "comms", "pr",
                   "public relations", "campaign", "demand generation", "influencer"]),
    ("customer_support", ["client relations", "customer operations", "service desk", "kundenservice", "service client", "support", "customer success", "customer service", "customer care",
                          "help desk", "helpdesk", "customer experience", "client services"]),
    ("people_hr", ["workplace", "onboarding", "people experience", "personalreferent", "personalwesen", "ressources humaines", "recruiter", "recruiting", "recruitment", "talent", "sourcer", "hr",
                   "human resources", "people partner", "people operations", "people ops"]),
    ("sales", ["accounts", "account director", "key account", "client partner", "commercial", "go-to-market", "gtm", "representative", "value consultant", "solutions consultant", "pre-sales", "presales", "revenue", "verkauf", "commercial manager", "business developer", "ventes", "sales", "account executive", "account manager", "business development",
               "bdr", "sdr", "partnerships", "partner manager", "inside sales", "vertrieb"]),
    ("product_project", ["projektleitung", "projektleiter", "project management", "delivery lead", "produktmanager", "projects", "agile coach", "programme", "program", "chef de projet", "chef de produit", "product manager", "product owner", "project manager",
                         "program manager", "programme manager", "scrum master",
                         "delivery manager", "producer"]),
    ("writing", ["linguist", "language specialist", "tradutor", "tradutora", "traductor", "traductora", "subtitulador", "subtituladora", "lqa", "transcreator", "transcreation", "localizer", "localiser", "writer", "copywriter", "editor", "editorial", "content", "journalist",
                 "translator", "translation", "localization", "localisation", "interpreter",
                 "proofreader", "transcriber", "transcription", "subtitler", "traducteur",
                 "traductrice", "übersetzer", "redacteur", "rédacteur"]),
    ("consulting", ["consultant", "consulting", "advisory", "advisor", "strategy", "strategist",
                    "transformation", "berater", "beraterin", "conseil"]),
    ("it_security", ["technicien", "it technician", "it support", "sysadmin", "system administrator",
                     "network", "networks", "réseaux", "cybersecurity", "cyber", "security analyst",
                     "soc analyst", "information security", "it specialist", "informatik"]),
    ("data_analytics", ["analyst", "analytics", "business intelligence", "bi", "insights"]),
    ("finance", ["accounts payable", "accounts receivable", "investor", "regulatory reporting", "risk", "internal control", "cfo", "pricing", "credit", "banking", "comptable", "buchhaltung", "controlling", "finance", "financial", "accountant", "accounting", "bookkeeper",
                 "controller", "payroll", "tax", "audit", "auditor", "treasury", "fp&a"]),
    ("legal", ["regulatory affairs", "policy", "privacy", "contracts", "rechtsanwalt", "lawyer", "legal", "paralegal", "counsel", "attorney", "compliance",
               "solicitor", "juriste", "avocat"]),
    ("education", ["teacher", "tutor", "instructor", "lecturer", "trainer", "curriculum",
                   "educator", "professor", "teaching"]),
    ("operations", ["general manager", "office", "facility", "facilities", "warehouse", "fleet", "dispatcher", "purchasing", "einkauf", "logistik", "workforce", "operations", "office manager", "executive assistant", "assistant",
                    "administrative", "administrator", "logistics", "supply chain",
                    "procurement", "coordinator", "chief of staff"]),
]
# German and Dutch glue words together (Pflegefachkraft, Intensivpfleger,
# Gesundheits- und Krankenpflegerin), so whole-word matching never sees them.
# These stems are matched anywhere in the title, before the word lists.
STEM_FAMILIES = [
    ("healthcare", ["pflege", "pfleger", "krankenschwester", "hebamme", "ärztin", "arzt ", "facharzt",
                    "therapeut", "verpleegkundige", "zorg", "medizinische"]),
    ("education", ["lehrer", "lehrkraft", "pädagog", "erzieher", "dozent", "leraar"]),
    ("writing", ["übersetz", "dolmetsch", "redakteur", "vertaler", "lektor"]),
    ("finance", ["buchhalt", "steuerfach", "lohnbuch"]),
    ("operations", ["sachbearbeit", "kaufmann", "kauffrau", "lagerist", "disponent"]),
]
TECH_FAMILIES = [fam for fam, _ in ROLE_FAMILIES]
ALL_FAMILIES = TECH_FAMILIES + [fam for fam, _ in NON_TECH_FAMILIES] + ["other"]
_NON_TECH_RES = [(fam, _needle_re(needles)) for fam, needles in NON_TECH_FAMILIES]


# Re-scoring asks for the same job's field about three times (directly, via
# title_family and inside score_job): memoising keeps one regex pass per job.
@functools.lru_cache(maxsize=1024)
def classify_role_family(title: str, description: str = "") -> str:
    """The job's field, from its title. Always returns one of ALL_FAMILIES.

    Engineering titles get a tech family: a family keyword in the title (as a
    whole word, so "rag" no longer matches "storage") wins, and a generic
    engineering title ("Software Engineer") can be refined by the description,
    but only with two different keywords of one family, so a passing mention
    in company boilerplate isn't enough; otherwise it's "swe". Any other title
    is matched against the non-engineering fields (design, marketing, writing
    and translation, ...); anything unrecognised is "other". The description
    never decides a non-engineering field: an AI company's "agentic GenAI"
    boilerplate used to tag its recruiters as AI engineers.
    """
    t = title or ""
    if is_engineering_title(t):
        specialised = _FAMILY_RES[:3]  # ai_agentic, ai_ml, data_eng; swe is the default
        for family, rx in specialised:
            if rx.search(t):
                return family
        desc = description or ""
        for family, rx in specialised:
            if len({m.group(1).lower() for m in rx.finditer(desc)}) >= 2:
                return family
        return "swe"
    low = f" {t.lower()} "
    for family, stems in STEM_FAMILIES:
        if any(stem in low for stem in stems):
            return family
    for family, rx in _NON_TECH_RES:
        if rx.search(t):
            return family
    return "other"


def title_family(title: str) -> Optional[str]:
    """The field the title alone names, or None if it names none. For
    engineering titles that's a family keyword in the title; "Software
    Engineer" names "swe"."""
    fam = classify_role_family(title, "")
    return None if fam == "other" else fam
