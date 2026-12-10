"""Outbound fetches that can't be pointed at your own machine or network.

The Apply Workspace fetches employer pages on the server's side. Anything the
server fetches must be a public internet address: never localhost, the LAN
(192.168.x.x, 10.x.x.x, ...), link-local cloud metadata (169.254.169.254) or
any other non-global address, including after a redirect. Otherwise a job
posting whose "apply link" points at your router would let it be read back.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.request
from typing import List, Optional
from urllib.parse import urlparse


def _addresses(host: str, port: Optional[int] = None) -> List[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError):
        return []
    return [info[4][0] for info in infos]


def _global_addresses(host: str, port: Optional[int] = None) -> List[str]:
    """Every address `host` resolves to, or [] if any of them isn't global."""
    addrs = _addresses(host, port)
    for a in addrs:
        try:
            ip = ipaddress.ip_address(a.split("%", 1)[0])
        except ValueError:
            return []
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not ip.is_global:
            return []
    return addrs


def is_public_url(url: Optional[str]) -> bool:
    """True if `url` is http(s) and every address its host resolves to is global."""
    try:
        u = urlparse(url or "")
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.hostname) and bool(_global_addresses(u.hostname))


def _connect_public(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Resolve once, check every address, then connect to a checked IP. A second
    lookup (DNS rebinding) never happens, so the socket can't land somewhere private.
    TLS still verifies the certificate against the original host name (SNI)."""
    host, port = address
    addrs = _global_addresses(host, port)
    if not addrs:
        raise OSError("not a public address")
    err: Optional[OSError] = None
    for ip in addrs:
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as e:
            err = e
    raise err  # type: ignore[misc]


def _pinned(cls):
    def make(host, **kw):
        conn = cls(host, **kw)
        conn._create_connection = _connect_public
        return conn
    return make


class _PinnedHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_pinned(http.client.HTTPConnection), req)


class _PinnedHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_pinned(http.client.HTTPSConnection), req,
                            context=ssl.create_default_context())


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_url(newurl):
            raise urllib.error.URLError("redirect to a non-public address refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_public(url: str, headers: Optional[dict] = None, timeout: int = 12):
    """urlopen() for public addresses only: every hop connects to an address it
    checked, at most 5 redirects, no environment proxies (they'd resolve the
    host themselves). Raises urllib.error.URLError for a refused address."""
    if not is_public_url(url):
        raise urllib.error.URLError("not a public http(s) address")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _PinnedHTTP,
                                         _PinnedHTTPS, _CheckedRedirect)
    return opener.open(urllib.request.Request(url, headers=headers or {}), timeout=timeout)
