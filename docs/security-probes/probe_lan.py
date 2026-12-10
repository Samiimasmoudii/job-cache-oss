"""Probe the JOB_CACHE_LAN=1 token gate and the ?access= pairing redirect.

Usage: python docs/security-probes/probe_lan.py LAN_IP PORT TOKEN
"""
from __future__ import annotations

import socket
import sys

IP, PORT, TOK = sys.argv[1], int(sys.argv[2]), sys.argv[3]


def req(path, headers=None):
    s = socket.create_connection((IP, PORT), timeout=5)
    lines = ["GET %s HTTP/1.1" % path, "Host: %s:%d" % (IP, PORT), "Connection: close"]
    lines += ["%s: %s" % kv for kv in (headers or {}).items()]
    s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
    out = b""
    while True:
        c = s.recv(65536)
        if not c:
            break
        out += c
    s.close()
    r = out.decode("latin-1")
    keep = [l for l in r.split("\r\n") if l.lower().startswith(("location:", "set-cookie:"))]
    return r.split("\r\n", 1)[0], keep, TOK in r.split("\r\n\r\n", 1)[-1]


for name, path, h in [
    ("no token", "/api/profile", None),
    ("wrong token query", "/api/profile?access=nope", None),
    ("right token header", "/api/profile", {"X-Job-Cache-Access": TOK}),
    ("right token cookie", "/api/profile", {"Cookie": "jc_access=" + TOK}),
    ("right token query (pairs)", "/?access=" + TOK, None),
    ("pair keeps other params", "/x?a=1&access=%s&b=2" % TOK, None),
    ("pair on //evil.com", "//evil.com?access=" + TOK, None),
    ("pair on /\\evil.com", "/\\evil.com?access=" + TOK, None),
    ("pair on ///evil.com", "///evil.com/?access=" + TOK, None),
    ("stale cookie + fresh query (re-pair)", "/?access=" + TOK, {"Cookie": "jc_access=old-token-from-before"}),
    ("token twice in query", "/?access=bad&access=" + TOK, None),
]:
    print("%-40s %s" % (name, req(path, h)))
