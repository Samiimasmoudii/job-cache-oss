"""Minimal HTTP JSON helper built on the stdlib (no third-party deps)."""
from __future__ import annotations

import http.client
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional, Tuple

# An honest User-Agent: this is a personal tool reading public job APIs, not a
# browser, and it says so. No personal handle or e-mail in it.
USER_AGENT = "job-cache/1.0 (open-source personal job-search tool)"
_UA = USER_AGENT


# Big boards (several MB of JSON) sometimes drop the connection mid-download;
# one retry with a longer timeout fixes nearly all of those. HTTP errors (404,
# 403...) are real answers and are never retried.
_TRANSIENT = (http.client.IncompleteRead, http.client.RemoteDisconnected, ConnectionResetError,
              TimeoutError, socket.timeout)


# Be a polite client: at least MIN_INTERVAL seconds between requests to the
# same host (Jobicy's terms ask for no more than one per second), while
# different hosts are still fetched in parallel.
MIN_INTERVAL = 1.0
_HOST_LOCKS: dict = {}
_HOST_LAST: dict = {}
_LOCKS_GUARD = threading.Lock()


def _wait_turn(url: str) -> None:
    host = urllib.parse.urlparse(url).netloc.lower()
    with _LOCKS_GUARD:
        lock = _HOST_LOCKS.setdefault(host, threading.Lock())
    with lock:
        wait = _HOST_LAST.get(host, 0.0) + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _HOST_LAST[host] = time.monotonic()


def get_json(url: str, timeout: int = 20, headers: Optional[dict] = None, retries: int = 2) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json", **(headers or {})})
    for attempt in range(retries + 1):
        _wait_turn(url)
        try:
            with urllib.request.urlopen(req, timeout=timeout * (attempt + 1)) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except _TRANSIENT:
            if attempt == retries:
                raise
        except urllib.error.URLError as e:
            if attempt == retries or not isinstance(getattr(e, "reason", None), _TRANSIENT):
                raise


def post_json(url: str, payload: dict, timeout: int = 20, headers: Optional[dict] = None) -> Any:
    _wait_turn(url)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"User-Agent": _UA, "Accept": "application/json",
                 "Content-Type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # decline to follow — surfaces the 3xx as an HTTPError instead


def close_error(e: urllib.error.HTTPError) -> None:
    """Close the response an HTTPError holds open. Not `with e:` or a bare e.close():
    on Python 3.9 an error with no body (fp is None) never sets up its response
    wrapper, so closing it raises AttributeError or KeyError."""
    if getattr(e, "fp", None) is None:
        return
    try:
        e.close()
    except (AttributeError, KeyError, OSError):
        pass


def resolve_redirect(url: str, timeout: int = 8) -> Optional[Tuple[int, Optional[str]]]:
    """Probe a URL WITHOUT following any redirect, and without downloading a real
    destination page's body. Returns (status_code, Location_header_or_None) for
    any response the server actually sends back, or None if the request itself
    couldn't be made at all (DNS failure, timeout, connection refused, ...).

    Some job boards (Arbeitnow) don't put the employer's real application link
    in the posting anywhere — their own "Apply" button is a same-site tracking
    URL that 302s to the real ATS. This resolves that one hop cheaply so we can
    store the real destination instead of the board's own redirect link.
    """
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Location")
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.headers.get("Location")
        finally:
            close_error(e)
    except (urllib.error.URLError, TimeoutError, OSError):
        return None
