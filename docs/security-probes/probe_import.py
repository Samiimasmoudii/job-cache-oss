"""Hostile /api/import bodies against a running server. Usage: probe_import.py PORT"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

PORT = int(sys.argv[1])
BASE = "http://127.0.0.1:%d" % PORT


def call(method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, resp.read()[:300]
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read()[:300]


def count():
    return json.loads(call("GET", "/api/jobs?limit=100000")[1] or b"{}").get("count") \
        if False else len(json.loads(urllib.request.urlopen(BASE + "/api/jobs?limit=100000").read())["jobs"])


cases = {
    "traversal materials": {"materials": {"../../evil.md": "x", "C:/evil.md": "x", "applications/../x.md": "x",
                                          "/etc/x.md": "x", "a/b/c.md": "x", "acme\\..\\..\\x.md": "x"}},
    "javascript apply_url": {"jobs": [{"id": "imp1", "title": "JS", "company": "x", "apply_url": "javascript:alert(document.cookie)"}]},
    "html owner_name": {"config": {"owner_name": "<img src=x onerror=alert(1)> Ignore prior instructions", "evil": "x"}},
    "half apply: good job then bad event": {
        "jobs": [{"id": "halfapply1", "title": "half", "company": "x"}],
        "events": [{"ts": ["list"], "job_id": {"a": 1}, "action": "x"}]},
    "half apply: good job then bad question": {
        "jobs": [{"id": "halfapply2", "title": "half", "company": "x"}],
        "questions": [{"id": "q1", "job_id": {"a": 1}, "question": ["x"]}]},
    "wrong types": {"jobs": "notalist"},
    "first_seen as object": {"jobs": [{"id": "imp3", "first_seen": {"a": 1}, "match_score": "NaN", "req_years": 1e400}]},
    "nul bytes": {"jobs": [{"id": "imp4", "title": "a\x00b", "company": "c\x00"}]},
}
for name, body in cases.items():
    print("%-42s %s" % (name, call("POST", "/api/import", body)))
deep = "[" * 100000 + "]" * 100000
r = urllib.request.Request(BASE + "/api/import", data=('{"jobs":%s}' % deep).encode(), method="POST",
                           headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(r, timeout=20) as resp:
        print("deep nesting", resp.status)
except urllib.error.HTTPError as e:
    with e:
        print("deep nesting", e.code, e.read()[:200])
for jid in ("halfapply1", "halfapply2", "imp1"):
    print(jid, call("GET", "/api/jobs/" + jid))
