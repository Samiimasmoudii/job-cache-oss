"""Request-size limits, token file handling and odd Host forms (SEC-6)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

import access
import app as app_module


class BodyLimits(unittest.TestCase):
    def test_caps(self):
        self.assertIsNone(access.body_limit("POST", "/api/jobs/x/notes", "200"))
        self.assertIsNone(access.body_limit("GET", "/api/jobs", None))
        self.assertIsNone(access.body_limit("DELETE", "/api/questions/x", None))
        self.assertEqual(access.body_limit("POST", "/api/jobs/x/notes", str(access.MAX_BODY + 1))[0], 413)
        self.assertIsNone(access.body_limit("POST", "/api/import", str(access.MAX_BODY + 1)))
        self.assertEqual(access.body_limit("POST", "/api/import", str(access.MAX_IMPORT_BODY + 1))[0], 413)
        for bad in (None, "", "-1", "1e9", "abc", "1, 2"):  # chunked / smuggled lengths
            self.assertEqual(access.body_limit("POST", "/api/import", bad)[0], 411, repr(bad))

    def test_question_text_is_capped(self):
        with self.assertRaises(app_module.HTTPException) as cm:
            app_module.create_question(app_module.QuestionBody(question="x" * 5001))
        self.assertEqual(cm.exception.status_code, 400)

    def test_imported_profile_must_be_short_text(self):
        self.assertFalse(app_module._safe_text({"x": 1}, 10))
        self.assertFalse(app_module._safe_text("x" * 11, 10))
        self.assertTrue(app_module._safe_text("hello", 10))


class TokenFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "data", "access.json")
        self.p = mock.patch.object(access, "ACCESS_TOKEN_PATH", self.path)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_created_once_and_stable(self):
        tok = access.access_token()
        self.assertGreaterEqual(len(tok), 32)
        self.assertEqual(access.access_token(), tok)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["access.json"])  # no temp left

    def test_corrupt_or_wrong_type_file_gets_a_fresh_token(self):
        access.access_token()
        for junk in ("{not json", "[]", '{"token": 5}', '{"token": ""}', '"x"'):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(junk)
            tok = access.access_token()
            self.assertIsInstance(tok, str)
            self.assertGreaterEqual(len(tok), 32)
            with open(self.path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["token"], tok)


class CompanionTokenFile(unittest.TestCase):
    def test_corrupt_file_never_crashes(self):
        import companion
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "companion.json")
            with mock.patch.object(companion, "TOKEN_PATH", path):
                for junk in ("[]", '{"token": 5}', '"x"', "{bad"):
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(junk)
                    self.assertFalse(companion.check_token("5"))
                    tok = companion.get_token()
                    self.assertIsInstance(tok, str)
                    self.assertTrue(companion.check_token(tok))


class OddHosts(unittest.TestCase):
    def d(self, host, ip="127.0.0.1", **kw):
        return access.decide("GET", "/api/jobs", host, None, None, ip, **kw)

    def test_odd_host_forms(self):
        for host in ("localhost.", "localhost.:8000", "127.0.0.1.evil.com", "evil.com#@localhost",
                     "user@localhost", "localhost@evil.com", "localhost:8000:80", "[::1].evil.com",
                     "localhost evil.com", "localhost,evil.com", "", None, "0.0.0.0:8000",
                     "127.0.0.2:8000", "2130706433:8000", "[::ffff:7f00:1]:8000"):
            self.assertIsNotNone(self.d(host), repr(host))
        for host in ("LOCALHOST:8000", "[::1]:8000", "127.0.0.1", "localhost"):
            self.assertIsNone(self.d(host), repr(host))

    def test_loopback_host_from_remote_ip_still_needs_token(self):
        self.assertEqual(self.d("localhost:8000", ip="192.168.1.9")[0], 403)
        self.assertEqual(self.d("localhost:8000", ip="192.168.1.9", lan=True)[0], 401)
        self.assertEqual(self.d("localhost:8000", ip=None)[0], 403)


if __name__ == "__main__":
    unittest.main()
