import json
import unittest
from email.message import Message
from unittest.mock import patch, MagicMock

import app as app_module


def _headers(**kv):
    m = Message()
    for k, v in kv.items():
        m[k] = v
    return m


class TestFrameBlocked(unittest.TestCase):
    def test_no_headers_is_not_blocked(self):
        self.assertFalse(app_module._frame_blocked(_headers()))

    def test_x_frame_options_deny_is_blocked(self):
        self.assertTrue(app_module._frame_blocked(_headers(**{"X-Frame-Options": "DENY"})))

    def test_x_frame_options_sameorigin_is_blocked(self):
        self.assertTrue(app_module._frame_blocked(_headers(**{"X-Frame-Options": "SAMEORIGIN"})))

    def test_csp_frame_ancestors_wildcard_overrides_deny(self):
        # Ashby: X-Frame-Options: DENY but CSP frame-ancestors *  ->  embeddable.
        self.assertFalse(app_module._frame_blocked(_headers(**{
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors *;",
        })))

    def test_csp_frame_ancestors_restrictive_is_blocked(self):
        self.assertTrue(app_module._frame_blocked(_headers(**{
            "Content-Security-Policy": "frame-ancestors 'self';",
        })))

    def test_csp_host_wildcard_is_still_blocked(self):
        # A wildcard *host* doesn't include our localhost origin.
        self.assertTrue(app_module._frame_blocked(_headers(**{
            "Content-Security-Policy": "frame-ancestors https://*.ashbyhq.com",
        })))

    def test_every_enforcing_policy_must_allow(self):
        m = _headers()
        m["Content-Security-Policy"] = "frame-ancestors *"
        m["Content-Security-Policy"] = "frame-ancestors 'self'"
        self.assertTrue(app_module._frame_blocked(m))
        self.assertTrue(app_module._frame_blocked(_headers(**{
            "Content-Security-Policy": "frame-ancestors *, frame-ancestors 'none'",
        })))

    def test_frame_ancestors_must_be_a_directive_name(self):
        # "frame-ancestors" inside another directive's value isn't the directive.
        self.assertTrue(app_module._frame_blocked(_headers(**{
            "Content-Security-Policy": "report-uri /frame-ancestors *",
            "X-Frame-Options": "DENY",
        })))

    def test_report_only_csp_is_ignored(self):
        # Workday: only a Report-Only CSP (no frame-ancestors enforced) + XFO DENY -> blocked via XFO.
        self.assertTrue(app_module._frame_blocked(_headers(**{
            "X-Frame-Options": "DENY",
            "Content-Security-Policy-Report-Only": "frame-ancestors *;",
        })))


class TestProxyEndpoint(unittest.TestCase):
    """/api/proxy takes a saved job's id, never a URL, and only fetches public
    addresses (netsafe.open_public)."""

    def setUp(self):
        self.jobs = {}
        self.patches = [
            patch.object(app_module.db, "get_job", side_effect=lambda conn, jid: self.jobs.get(jid)),
            patch.object(app_module, "_conn", return_value=MagicMock()),
            patch.object(app_module.netsafe, "is_public_url", side_effect=lambda u: u.startswith("https://")),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _mock_response(self, headers, body=b"<html><head></head><body>hi</body></html>"):
        resp = MagicMock()
        resp.headers = headers
        resp.read.return_value = body
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        return resp

    def _proxy(self, url, headers):
        self.jobs["j1"] = {"id": "j1", "apply_url": url}
        with patch.object(app_module.netsafe, "open_public", return_value=self._mock_response(headers)):
            return app_module.proxy("j1")

    def test_unknown_job_or_private_url_is_refused(self):
        self.assertEqual(app_module.proxy("nope").status_code, 502)
        self.assertEqual(app_module.proxy("../etc").status_code, 502)
        self.jobs["lan"] = {"id": "lan", "apply_url": "http://192.168.1.1/admin"}
        self.assertEqual(app_module.proxy("lan").status_code, 502)

    def test_unblocked_site_returns_direct_mode(self):
        resp = self._proxy("https://jobs.lever.co/acme/1", _headers(**{"Content-Type": "text/html"}))
        body = json.loads(bytes(resp.body))
        self.assertTrue(body["ok"])
        self.assertEqual(body["mode"], "direct")
        self.assertNotIn("html", body)

    def test_blocked_site_is_respected(self):
        resp = self._proxy("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1",
                           _headers(**{"Content-Type": "text/html", "X-Frame-Options": "DENY"}))
        body = json.loads(bytes(resp.body))
        self.assertTrue(body["ok"])
        self.assertEqual(body["mode"], "blocked")
        self.assertNotIn("html", body)

    def test_non_html_response_is_an_error(self):
        resp = self._proxy("https://example.com/not-html", _headers(**{"Content-Type": "application/json"}))
        self.assertEqual(resp.status_code, 502)
        self.assertFalse(json.loads(bytes(resp.body))["ok"])


if __name__ == "__main__":
    unittest.main()
