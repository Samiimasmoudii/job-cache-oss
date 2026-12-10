import os
import unittest
from unittest.mock import patch

import access
import netsafe


class TestDecide(unittest.TestCase):
    def d(self, method="GET", path="/api/jobs", host="localhost:8000", origin=None,
          site=None, ip="127.0.0.1", lan=False, tok=False):
        return access.decide(method, path, host, origin, site, ip, lan=lan, has_access_token=tok)

    def test_own_browser_is_allowed(self):
        self.assertIsNone(self.d())
        self.assertIsNone(self.d("POST", origin="http://localhost:8000"))
        self.assertIsNone(self.d(host="[::1]:8000", ip="::1"))
        self.assertIsNone(self.d(host="127.0.0.1:8000", ip="::ffff:127.0.0.1"))

    def test_lan_devices_are_refused_unless_opted_in_with_token(self):
        self.assertEqual(self.d(host="192.168.1.5:8000", ip="192.168.1.9")[0], 403)
        self.assertEqual(self.d(host="192.168.1.5:8000", ip="192.168.1.9", lan=True)[0], 401)
        self.assertIsNone(self.d(host="192.168.1.5:8000", ip="192.168.1.9", lan=True, tok=True))

    def test_dns_rebinding_host_is_refused(self):
        self.assertEqual(self.d(host="evil.example:8000")[0], 403)

    def test_other_websites_cannot_change_anything(self):
        self.assertEqual(self.d("POST", origin="https://evil.example")[0], 403)
        self.assertEqual(self.d("POST", origin="http://localhost:3000")[0], 403)  # another local app
        self.assertEqual(self.d("POST", origin="null")[0], 403)                   # sandboxed frame
        self.assertEqual(self.d("POST", site="cross-site")[0], 403)
        self.assertEqual(self.d("GET", path="/api/proxy", site="cross-site")[0], 403)

    def test_extension_only_on_companion_routes(self):
        ext = "moz-extension://abc"
        self.assertIsNone(self.d("POST", path="/api/companion/applied", origin=ext, site="cross-site"))
        self.assertEqual(self.d("POST", path="/api/import", origin=ext)[0], 403)

    def test_pairing_redirect_stays_on_this_server(self):
        # Found against a running server: GET //evil.com?access=TOKEN answered
        # "Location: //evil.com", a scheme-relative link to another site.
        self.assertEqual(access.pairing_location("//evil.com", ""), "/evil.com")
        self.assertEqual(access.pairing_location("///evil.com/", "a=1"), "/evil.com/?a=1")
        self.assertEqual(access.pairing_location("/x", "a=1&b=2"), "/x?a=1&b=2")
        self.assertEqual(access.pairing_location("/", ""), "/")

    def test_fresh_link_re_pairs_over_a_stale_cookie(self):
        # A phone paired before the token was rotated keeps the old cookie;
        # opening the new link must still work, so the link's token wins.
        self.assertEqual(access.given_token("hdr", "old-cookie", "fresh"), "fresh")
        self.assertEqual(access.given_token(None, "cookie", None), "cookie")
        self.assertEqual(access.given_token("hdr", "cookie", None), "hdr")
        self.assertIsNone(access.given_token(None, None, None))

    def test_no_api_docs_pages(self):
        # /docs and /redoc pull Swagger/ReDoc scripts from a CDN and run them on
        # the dashboard's own origin, where they could read the CV; /openapi.json
        # maps every route. A local app needs none of them.
        import app as app_module
        paths = {getattr(r, "path", None) for r in app_module.app.routes}
        self.assertFalse(paths & {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}, paths)

    def test_access_token_is_stable(self):
        with patch.object(access, "ACCESS_TOKEN_PATH", os.path.join(self._tmp(), "access.json")):
            self.assertEqual(access.access_token(), access.access_token())

    def _tmp(self):
        import tempfile
        return tempfile.mkdtemp()


class TestNetsafe(unittest.TestCase):
    def test_private_and_odd_addresses_are_not_public(self):
        for url in ("http://127.0.0.1/", "http://localhost:8000/", "http://192.168.1.1/",
                    "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data", "http://[::1]/",
                    "file:///etc/passwd", "ftp://example.com/", "not a url", ""):
            self.assertFalse(netsafe.is_public_url(url), url)

    def test_public_address(self):
        with patch.object(netsafe, "_addresses", return_value=["93.184.216.34"]):
            self.assertTrue(netsafe.is_public_url("https://example.com/job"))
        with patch.object(netsafe, "_addresses", return_value=["93.184.216.34", "10.0.0.1"]):
            self.assertFalse(netsafe.is_public_url("https://mixed.example/job"))


if __name__ == "__main__":
    unittest.main()


class TestDashboardOnlyCompanionRoutes(unittest.TestCase):
    def test_extension_cannot_use_the_dashboards_tokenless_routes(self):
        # These two carry no companion token (the dashboard calls them), so an
        # extension origin must not reach them: recent leaks applied jobs and
        # undo-dashboard reverts them.
        ext = "chrome-extension://abcdef"
        for method, path in (("GET", "/api/companion/recent"), ("POST", "/api/companion/undo-dashboard")):
            self.assertEqual(access.decide(method, path, "localhost:8000", ext, "cross-site", "127.0.0.1")[0], 403)
            self.assertEqual(access.decide(method, path, "localhost:8000", None, "cross-site", "127.0.0.1")[0], 403)
            self.assertIsNone(access.decide(method, path, "localhost:8000", None, "same-origin", "127.0.0.1"))
        self.assertIsNone(access.decide("GET", "/api/companion/match", "localhost:8000", ext, "cross-site", "127.0.0.1"))


class TestCorruptTokenFiles(unittest.TestCase):
    def test_deeply_nested_access_file_issues_a_new_token(self):
        # json raises RecursionError (not ValueError) on deep nesting: every LAN
        # request was a 500 and the token was never replaced.
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "access.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("[" * 100000 + "]" * 100000)
            with patch.object(access, "ACCESS_TOKEN_PATH", path):
                tok = access.access_token()
                self.assertGreaterEqual(len(tok), 32)
                self.assertEqual(access.access_token(), tok)


class TestReviewFixes(unittest.TestCase):
    def test_extension_cannot_touch_the_token(self):
        ext = "chrome-extension://abc"
        self.assertEqual(access.decide("GET", "/api/companion/token", "localhost:8000", ext, "cross-site", "127.0.0.1")[0], 403)
        self.assertEqual(access.decide("POST", "/api/companion/token", "localhost:8000", ext, "cross-site", "127.0.0.1")[0], 403)

    def test_a_link_from_another_site_opens_the_page_but_not_the_api(self):
        self.assertIsNone(access.decide("GET", "/", "localhost:8000", None, "cross-site", "127.0.0.1"))
        self.assertEqual(access.decide("GET", "/api/export", "localhost:8000", None, "cross-site", "127.0.0.1")[0], 403)

    def test_non_ascii_companion_token_is_just_wrong(self):
        import companion
        with patch.object(companion, "_read", return_value={"token": "abc"}):
            self.assertFalse(companion.check_token("é☃"))

    def test_company_folders_never_collide(self):
        from normalize import slugify
        self.assertEqual(slugify("Société Générale"), "societe-generale")
        self.assertNotEqual(slugify("日本電気"), slugify("Ελληνική"))
        self.assertTrue(slugify("日本電気").startswith("company-"))
