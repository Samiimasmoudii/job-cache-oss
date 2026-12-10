"""The dashboard runs under a strict CSP, and API answers can't be cached or sniffed."""
import asyncio
import re
import unittest

import app as app_module


def _get(path):
    """Drive the real ASGI app (middleware included) without a network or httpx."""
    sent = []
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"127.0.0.1:8000")], "client": ("127.0.0.1", 5000),
             "server": ("127.0.0.1", 8000), "scheme": "http", "http_version": "1.1", "root_path": ""}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        sent.append(msg)

    asyncio.run(app_module.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return {k.decode().lower(): v.decode() for k, v in start["headers"]}, body.decode("utf-8")


class TestDashboardCsp(unittest.TestCase):
    def test_page_scripts_carry_the_per_response_nonce(self):
        h, body = _get("/")
        csp = h["content-security-policy"]
        nonce = re.search(r"script-src 'nonce-([^']+)'", csp).group(1)
        self.assertIn(f'<script nonce="{nonce}">', body)
        self.assertEqual(body.count("<script"), 1)
        self.assertEqual(body.lower().count("</script"), 1)  # app.js must never close its own inline tag
        self.assertNotEqual(nonce, re.search(r"'nonce-([^']+)'", _get("/")[0]["content-security-policy"]).group(1))
        for d in ("default-src 'self'", "object-src 'none'", "base-uri 'none'", "form-action 'self'",
                  "frame-ancestors 'none'", "connect-src 'self'", "img-src 'self' data:", "frame-src http: https:"):
            self.assertIn(d, csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertNotRegex(csp, r"script-src[^;]*unsafe-inline")

    def test_no_inline_event_handlers_the_csp_would_block(self):
        _, body = _get("/")
        self.assertIsNone(re.search(r"""\son[a-z]+=["']""", body))


class TestApiHeaders(unittest.TestCase):
    def test_api_answers_are_not_cached_sniffed_or_scriptable(self):
        # The middleware sets these on every response; a 404 exercises it without touching data/.
        h, _ = _get("/api/nope")
        self.assertIn("no-store", h["cache-control"])
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertEqual(h["content-security-policy"], "default-src 'none'; frame-ancestors 'none'")
        self.assertEqual(h["referrer-policy"], "no-referrer")


if __name__ == "__main__":
    unittest.main()
