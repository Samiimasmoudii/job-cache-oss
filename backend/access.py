"""Who may talk to the dashboard's server.

The dashboard holds a CV, preferences, work-authorisation notes and every
letter, so by default only this machine's own browser may use it:

- The server listens on loopback only (see serve.py). Local-network access
  (for a phone) is an explicit opt-in, JOB_CACHE_LAN=1, and then every request
  that isn't from this machine needs the access token.
- The Host header must be a loopback name. A web page that rebinds its own
  domain to 127.0.0.1 ("DNS rebinding") sends its own domain as Host, so it's
  refused.
- Requests a browser marks as coming from another website (Sec-Fetch-Site:
  cross-site, or an Origin that isn't ours, including the "null" origin of
  sandboxed frames) are refused, so a page you visit can't queue, dismiss,
  import or harvest behind your back. The browser companion is the one
  exception: its own extension origin, on /api/companion/*, where every call
  also needs the pairing token.

These are pure functions so they can be tested without a server.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
from typing import Optional, Tuple

from queue_io import read_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACCESS_TOKEN_PATH = os.path.join(ROOT, "data", "access.json")
ACCESS_HEADER = "X-Job-Cache-Access"
ACCESS_COOKIE = "jc_access"

LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1"}
EXTENSION_SCHEMES = ("chrome-extension://", "moz-extension://", "safari-web-extension://")


def lan_enabled() -> bool:
    return os.environ.get("JOB_CACHE_LAN", "").strip().lower() in ("1", "true", "yes", "on")


def host_name(host_header: Optional[str]) -> str:
    """'localhost:8000' -> 'localhost', '[::1]:8000' -> '::1'."""
    m = _HOST_RE.match((host_header or "").strip().lower())
    return (m.group(1) or m.group(2)) if m else ""


# Exactly "name", "name:port", "[v6]" or "[v6]:port". Anything else ("[::1].evil",
# "localhost:x") is no name at all, so it can never match a loopback name.
_HOST_RE = re.compile(r"^(?:\[([0-9a-f:.]+)\]|([^\[\]:@\s,]+))(?::\d{1,5})?$")

MAX_BODY = 1_000_000          # every JSON body but an import
MAX_IMPORT_BODY = 50_000_000  # a full export: jobs, history, letters
MAX_PDF_BODY = 10_000_000     # a CV uploaded as a PDF


def body_limit(method: str, path: str, content_length: Optional[str]) -> Optional[Tuple[int, str]]:
    """None if a request body may be read, else (status, reason). Bodies need an
    honest Content-Length (browsers always send one), so a chunked body of
    unknown size can't stream gigabytes into memory."""
    if method not in ("POST", "PUT", "PATCH"):
        return None
    if not (content_length or "").isdigit():
        return (411, "A request body needs a Content-Length.")
    limit = {"/api/import": MAX_IMPORT_BODY, "/api/cv/extract": MAX_PDF_BODY}.get(path, MAX_BODY)
    if int(content_length) > limit:
        return (413, "That request is too large.")
    return None


def is_loopback_ip(ip: Optional[str]) -> bool:
    try:
        addr = ipaddress.ip_address((ip or "").split("%", 1)[0])
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return addr.is_loopback


def access_token() -> str:
    """The token phones on the local network use (created on first use)."""
    tok = read_json(ACCESS_TOKEN_PATH).get("token")
    if isinstance(tok, str) and len(tok) >= 32:
        return tok
    # missing or corrupt: issue a new one (paired phones re-pair)
    tok = secrets.token_urlsafe(32)
    os.makedirs(os.path.dirname(ACCESS_TOKEN_PATH), exist_ok=True)
    tmp = ACCESS_TOKEN_PATH + ".tmp"  # write then rename: never a half-written token
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"token": tok}, f)
    os.replace(tmp, ACCESS_TOKEN_PATH)
    return tok


def given_token(header: Optional[str], cookie: Optional[str], query: Optional[str]) -> Optional[str]:
    """The token a request offers. A link's ?access= wins over an old cookie, so
    a phone paired before the token changed can re-pair by opening the new link."""
    return query or header or cookie


def pairing_location(path: str, query: str) -> str:
    """Where to send the browser after pairing: this path on this server. One
    leading slash only, since "//evil.com" is a link to another site."""
    rest = path.lstrip("/\\")
    return f"/{rest}?{query}" if query else f"/{rest}"


def decide(method: str, path: str, host: Optional[str], origin: Optional[str],
           fetch_site: Optional[str], client_ip: Optional[str],
           lan: bool = False, has_access_token: bool = False) -> Optional[Tuple[int, str]]:
    """None if the request may proceed, else (status, reason)."""
    local = is_loopback_ip(client_ip) and host_name(host) in LOOPBACK_NAMES
    if not local:
        if not lan:
            return (403, "This dashboard only answers this computer (localhost).")
        if not has_access_token:
            return (401, "Open the link with the access token shown in the terminal.")
    # The extension may use its routes, but never read or reset the pairing
    # token itself, nor the tokenless routes: those are for the dashboard page
    # (same origin) only.
    companion = path.startswith("/api/companion/") and not path.startswith(
        ("/api/companion/token", "/api/companion/recent", "/api/companion/undo-dashboard"))
    origin = (origin or "").strip()
    if origin and origin.startswith(EXTENSION_SCHEMES):
        return None if companion else (403, "Extensions may only use /api/companion/.")
    if fetch_site == "cross-site" and not companion:
        # Following a link to the dashboard from elsewhere just opens it; only
        # the page itself, never the API, and never anything but a GET.
        if method == "GET" and not path.startswith("/api/") and not origin:
            return None
        return (403, "Requests from other websites are refused.")
    if origin and method not in ("GET", "HEAD", "OPTIONS"):
        if origin == "null":
            return (403, "Requests from sandboxed pages are refused.")
        if origin.split("://", 1)[-1].rstrip("/").lower() != (host or "").strip().lower():
            return (403, "Requests from other websites are refused.")
    return None
