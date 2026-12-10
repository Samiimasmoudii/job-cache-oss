"""Red-team probes against a RUNNING job cache server (stdlib only).

Usage: python docs/security-probes/probe_live.py PORT [job ids from a seeded DB...]
Starts a canary listener on PORT+1 (any connection to it = SSRF) and a
redirector on PORT+2 that 302s to the canary. Prints one line per probe.
"""
from __future__ import annotations

import http.server
import socket
import sys
import threading

PORT = int(sys.argv[1])
JOB_IDS = sys.argv[2:]
HITS = []


class Canary(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        HITS.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html>canary</html>")

    def log_message(self, *a):
        pass


class Redir(Canary):
    def do_GET(self):
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:%d/" % (PORT + 1))
        self.end_headers()


for port, h in ((PORT + 1, Canary), (PORT + 2, Redir)):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def raw(data: bytes, timeout: float = 5.0) -> str:
    s = socket.create_connection(("127.0.0.1", PORT), timeout=timeout)
    try:
        s.sendall(data)
        out = b""
        while True:
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            out += chunk
            if b"\r\n\r\n" in out and len(out) > 4096:
                break
        return out.decode("latin-1")
    finally:
        s.close()


def req(method, path, headers=None, body=None, host="127.0.0.1:%d" % PORT):
    lines = ["%s %s HTTP/1.1" % (method, path), "Host: " + host, "Connection: close"]
    for k, v in (headers or {}).items():
        lines.append("%s: %s" % (k, v))
    data = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + (body or b"")
    r = raw(data)
    status = r.split("\r\n", 1)[0]
    return status, r


def show(name, method, path, **kw):
    status, r = req(method, path, **kw)
    body = r.split("\r\n\r\n", 1)[-1][:120].replace("\r\n", " ")
    loc = [l for l in r.split("\r\n") if l.lower().startswith(("location:", "set-cookie:"))]
    print("%-48s %-28s %s %s" % (name, status, loc, body))
    return status, r


if __name__ == "__main__":
    print("== SSRF via /api/proxy (canary hits must stay 0)")
    for jid in JOB_IDS:
        show("proxy " + jid, "GET", "/api/proxy?job_id=" + jid)
    print("canary hits:", HITS)

    print("== body limits")
    show("POST harvest CL:0", "POST", "/api/harvest", headers={"Content-Length": "0"})
    show("POST dismiss no CL", "POST", "/api/jobs/x/dismiss")
    show("POST chunked", "POST", "/api/jobs/x/notes",
         headers={"Transfer-Encoding": "chunked", "Content-Type": "application/json"},
         body=b"2\r\n{}\r\n0\r\n\r\n")
    show("POST 2MB declared", "POST", "/api/profile", headers={"Content-Length": "2000000"})
    show("POST CL lies (says 5, sends 50)", "POST", "/api/jobs/x/notes",
         headers={"Content-Length": "5", "Content-Type": "application/json"}, body=b'{"notes":"' + b"A" * 40 + b'"}')
    show("POST CL +5", "POST", "/api/profile", headers={"Content-Length": "+5"}, body=b"{}")
    show("POST CL dup", "POST", "/api/profile", headers={"Content-Length": "2\r\nContent-Length: 2000000"}, body=b"{}")
    show("POST CL unicode digit", "POST", "/api/profile", headers={"Content-Length": "١".encode("utf-8").decode("latin-1")}, body=b"{}")

    print("== host / origin")
    show("foreign Host", "GET", "/api/profile", host="evil.com")
    show("localhost. Host", "GET", "/api/profile", host="localhost.:%d" % PORT)
    show("LOCALHOST Host", "GET", "/api/profile", host="LOCALHOST:%d" % PORT)
    show("dup Host evil first", "GET", "/api/profile", host="evil.com\r\nHost: localhost")
    show("dup Host local first", "GET", "/api/profile", host="localhost\r\nHost: evil.com")
    show("absolute-form", "GET", "http://evil.com/api/profile", host="localhost")
    show("no Host (HTTP/1.1)", "GET", "/api/profile", host="")
    show("XFF", "GET", "/api/profile", headers={"X-Forwarded-For": "8.8.8.8", "X-Forwarded-Host": "evil.com"})
    show("Origin null POST", "POST", "/api/jobs/x/dismiss", headers={"Origin": "null", "Content-Length": "0"})
    show("Origin evil POST text/plain", "POST", "/api/config", headers={"Origin": "http://evil.com", "Content-Type": "text/plain", "Content-Length": "2"}, body=b"{}")
    show("No Origin, cross-site POST", "POST", "/api/harvest", headers={"Sec-Fetch-Site": "cross-site", "Content-Length": "0"})
    show("ext origin on profile GET", "GET", "/api/profile", headers={"Origin": "chrome-extension://x"})
    show("ext origin companion/token", "GET", "/api/companion/token", headers={"Origin": "chrome-extension://x"})
    show("ext origin companion/recent", "GET", "/api/companion/recent", headers={"Origin": "chrome-extension://x"})
    show("same-site (other port) POST", "POST", "/api/harvest", headers={"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:9999", "Content-Length": "0"})
    show("ext origin path traversal", "GET", "/api/companion/../profile", headers={"Origin": "chrome-extension://x"})
    show("ext origin %2e%2e", "GET", "/api/companion/%2e%2e/profile", headers={"Origin": "chrome-extension://x"})
    show("TRACE", "TRACE", "/api/profile")
    show("OPTIONS", "OPTIONS", "/api/profile", headers={"Origin": "http://evil.com", "Access-Control-Request-Method": "POST"})

    print("== leaks")
    for p in ("/docs", "/openapi.json", "/redoc", "/static/../data/jobs.db", "/..%2fdata%2fjobs.db",
              "/%2e%2e/data/jobs.db", "/..\\data\\jobs.db", "/data/jobs.db", "/.git/HEAD", "/.env",
              "/app.js", "/../backend/app.py", "/%2e%2e%2fbackend%2fapp.py", "/nope", "/api/jobs/%00"):
        show("GET " + p, "GET", p)
    show("bad json", "POST", "/api/config", headers={"Content-Type": "application/json", "Content-Length": "5"}, body=b"{bad}")
    show("invalid utf8", "POST", "/api/config", headers={"Content-Type": "application/json", "Content-Length": "4"}, body=b'"\xff"}')
    show("huge int", "GET", "/api/jobs?limit=" + "9" * 400)
