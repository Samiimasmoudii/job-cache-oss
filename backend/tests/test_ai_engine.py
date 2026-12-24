import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import ai_engine
import app as app_module
import db
import queue_io

GOOD_REPLY = """## Cover letter
""" + ("I build reliable backend systems and I'd like to do that for your team. " * 4) + """

## Fit summary
Strong fit: the role asks for Python APIs and data pipelines, which is most of my recent work.

## "What brings you to apply?" (short form)
I like owning a system end to end, from the first design conversation to running it in production, and this role is exactly that.

## Match analysis
- Strengths: Python, APIs, pipelines.
- Gaps: none major.
- Sponsorship note: the posting doesn't say; preferences don't either.
"""


class FakeResponse(io.BytesIO):
    def __init__(self, data, headers=None):
        super().__init__(data)
        from email.message import Message
        self.headers = Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def reply(obj, headers=None):
    return FakeResponse(json.dumps(obj).encode("utf-8"), headers)


def openai_reply(text, headers=None):
    return reply({"choices": [{"message": {"content": text}}]}, headers)


def http_429(message, headers=None):
    from email.message import Message
    h = Message()
    for k, v in (headers or {}).items():
        h[k] = v
    return urllib.error.HTTPError("u", 429, "Too Many Requests", h,
                                  io.BytesIO(json.dumps({"error": {"message": message}}).encode()))


class AiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patches = [patch.object(ai_engine, "AI_SETTINGS_PATH", os.path.join(self.tmp, "ai.json"))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()


class TestSettings(AiTestCase):
    def test_key_is_kept_masked_and_clearable(self):
        ai_engine.save("openai", "", "gpt-test", "sk-secret-123456")
        view = ai_engine.public_view()
        self.assertTrue(view["configured"])
        self.assertEqual(view["base_url"], "https://api.openai.com/v1")  # preset default
        self.assertNotIn("sk-secret-123456", json.dumps(view))
        self.assertEqual(view["key_hint"], "…3456")
        ai_engine.save("openai", "", "gpt-test", None)  # browser never resends the key
        self.assertEqual(ai_engine.load()["api_key"], "sk-secret-123456")
        ai_engine.save("openai", "", "gpt-test", None, clear_key=True)
        self.assertFalse(ai_engine.public_view()["configured"])

    def test_local_model_needs_no_key(self):
        ai_engine.save("ollama", "", "llama3", None)
        self.assertTrue(ai_engine.is_configured())

    def test_addresses(self):
        ok = ["https://api.openai.com/v1", "http://localhost:11434/v1", "http://127.0.0.1:1234/v1",
              "http://192.168.1.20:11434/v1"]
        bad = ["http://api.openai.com/v1", "ftp://x", "https://user:pw@api.x.com", "http://169.254.169.254/",
               "not a url", "https://"]
        for u in ok:
            ai_engine.check_base_url(u)
        for u in bad:
            with self.assertRaises(ai_engine.AIError, msg=u):
                ai_engine.check_base_url(u)

    def test_bad_input_is_refused(self):
        with self.assertRaises(ai_engine.AIError):
            ai_engine.save("nope", "", "m", None)
        with self.assertRaises(ai_engine.AIError):
            ai_engine.save("openai", "", "has space", None)

    def test_key_is_never_exported(self):
        ai_engine.save("openai", "", "gpt-test", "sk-secret-123456")
        with patch.object(app_module, "_conn", lambda: db.connect(os.path.join(self.tmp, "t.db"))):
            conn = db.connect(os.path.join(self.tmp, "t.db")); db.init_db(conn); conn.close()
            body = app_module.export_all().body.decode()
        self.assertNotIn("sk-secret-123456", body)

    def test_settings_endpoint_never_returns_the_key(self):
        app_module.ai_settings_save(app_module.AiSettingsBody(preset="anthropic", model="m1", api_key="sk-ant-abcdefgh"))
        self.assertNotIn("sk-ant-abcdefgh", json.dumps(app_module.ai_settings()))


class TestComplete(AiTestCase):
    def test_openai_compatible_request(self):
        ai_engine.save("openrouter", "", "some/model", "sk-or-12345678")
        with patch.object(ai_engine._OPENER, "open", return_value=openai_reply(" hello ")) as m:
            self.assertEqual(ai_engine.complete("Hi"), "hello")
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-or-12345678")
        body = json.loads(req.data)
        self.assertEqual((body["model"], body["messages"][0]["content"]), ("some/model", "Hi"))

    def test_groq_request(self):
        # Groq's chat endpoint: POST https://api.groq.com/openai/v1/chat/completions, Bearer key.
        ai_engine.save("groq", "", "a-groq-model", "gsk_12345678")
        with patch.object(ai_engine._OPENER, "open", return_value=openai_reply("hi")) as m:
            self.assertEqual(ai_engine.complete("Hi"), "hi")
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer gsk_12345678")

    def test_anthropic_request(self):
        ai_engine.save("anthropic", "", "a-model", "sk-ant-12345678")
        resp = reply({"content": [{"type": "text", "text": "Hello"}, {"type": "text", "text": " there"}]})
        with patch.object(ai_engine._OPENER, "open", return_value=resp) as m:
            self.assertEqual(ai_engine.complete("Hi"), "Hello there")
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(req.get_header("X-api-key"), "sk-ant-12345678")
        self.assertIsNone(req.get_header("Authorization"))

    def test_local_model_sends_no_auth(self):
        ai_engine.save("ollama", "", "llama3", None)
        with patch.object(ai_engine._OPENER, "open", return_value=openai_reply("ok")) as m:
            ai_engine.complete("Hi")
        self.assertIsNone(m.call_args[0][0].get_header("Authorization"))

    def test_errors_are_explained_without_the_key(self):
        ai_engine.save("openai", "", "gpt-test", "sk-secret-123456")
        err = urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b'{"error":{"message":"bad key"}}'))
        with patch.object(ai_engine._OPENER, "open", side_effect=err):
            with self.assertRaises(ai_engine.AIError) as cm:
                ai_engine.complete("Hi")
        self.assertIn("refused the API key", str(cm.exception))
        self.assertNotIn("sk-secret", str(cm.exception))
        ai_engine.save("ollama", "", "llama3", None)
        with patch.object(ai_engine._OPENER, "open", side_effect=urllib.error.URLError(ConnectionRefusedError())):
            with self.assertRaises(ai_engine.AIError) as cm:
                ai_engine.complete("Hi")
        self.assertIn("Is Ollama running", str(cm.exception))

    def test_not_configured(self):
        with self.assertRaises(ai_engine.AIError):
            ai_engine.complete("Hi")

    def test_redirects_are_not_followed(self):
        handler = ai_engine._NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/"))

    def test_list_models(self):
        ai_engine.save("gemini", "", "x", "key-12345678")
        with patch.object(ai_engine._OPENER, "open", return_value=reply({"data": [{"id": "models/b"}, {"id": "a"}]})):
            self.assertEqual(ai_engine.list_models(), ["a", "b"])


class TestRateLimits(AiTestCase):
    """From Groq's docs: x-ratelimit-remaining-tokens / x-ratelimit-reset-tokens
    (tokens per minute) on every reply, retry-after (seconds) on a 429."""

    def setUp(self):
        super().setUp()
        ai_engine._RATE.clear()
        ai_engine.save("groq", "", "openai/gpt-oss-120b", "gsk_12345678")
        self.slept = []
        p = patch.object(ai_engine.time, "sleep", side_effect=self.slept.append); p.start(); self.patches.append(p)

    def test_durations(self):
        for raw, secs in (("7.66s", 7.66), ("2m59.56s", 179.56), ("1h2m3s", 3723), ("500ms", 0.5), ("12", 12),
                          ("17.932s", 17.932)):
            self.assertAlmostEqual(ai_engine._duration(raw), secs, places=3)
        self.assertIsNone(ai_engine._duration("soon"))

    def test_groq_request_body(self):
        with patch.object(ai_engine._OPENER, "open", return_value=openai_reply("hi")) as m:
            ai_engine.complete("Hi")
        body = json.loads(m.call_args[0][0].data)
        self.assertEqual(body["max_completion_tokens"], ai_engine.REPLY_TOKENS)  # max_tokens is deprecated on Groq
        self.assertNotIn("max_tokens", body)
        self.assertEqual(body["reasoning_effort"], "low")  # gpt-oss: low/medium/high

    def test_other_servers_get_max_tokens_and_no_reasoning_flag(self):
        ai_engine.save("ollama", "", "llama3", None)
        with patch.object(ai_engine._OPENER, "open", return_value=openai_reply("hi")) as m:
            ai_engine.complete("Hi")
        body = json.loads(m.call_args[0][0].data)
        self.assertIn("max_tokens", body)
        self.assertNotIn("reasoning_effort", body)

    def test_paces_from_headers_before_the_next_request(self):
        # The reported case: 8K TPM, the first job left ~3.4K, the next needs ~5.8K.
        first = openai_reply("one", {"x-ratelimit-remaining-tokens": "3410", "x-ratelimit-reset-tokens": "18.5s"})
        second = openai_reply("two", {"x-ratelimit-remaining-tokens": "7999", "x-ratelimit-reset-tokens": "0.01s"})
        waits = []
        with patch.object(ai_engine._OPENER, "open", side_effect=[first, second]):
            ai_engine.complete("x" * 7000)
            self.assertEqual(self.slept, [])
            self.assertEqual(ai_engine.complete("x" * 7000, on_wait=waits.append), "two")
        self.assertEqual(len(self.slept), 1)
        self.assertTrue(17 < self.slept[0] <= 19.5, self.slept)
        self.assertEqual(waits, self.slept)  # the progress display was told

    def test_no_wait_when_the_budget_fits(self):
        ok = openai_reply("one", {"x-ratelimit-remaining-tokens": "7000", "x-ratelimit-reset-tokens": "30s"})
        with patch.object(ai_engine._OPENER, "open", side_effect=[ok, openai_reply("two")]):
            ai_engine.complete("short"); ai_engine.complete("short")
        self.assertEqual(self.slept, [])

    def test_429_waits_retry_after_then_succeeds(self):
        err = http_429("Rate limit reached for model on tokens per minute (TPM): Limit 8000, Used 4590, "
                       "Requested 5801. Please try again in 17.932s.", {"retry-after": "18"})
        with patch.object(ai_engine._OPENER, "open", side_effect=[err, openai_reply("done")]):
            self.assertEqual(ai_engine.complete("Hi"), "done")
        self.assertEqual(self.slept, [18.5])

    def test_429_without_header_uses_the_message(self):
        err = http_429("Please try again in 17.932s.")
        with patch.object(ai_engine._OPENER, "open", side_effect=[err, openai_reply("done")]):
            ai_engine.complete("Hi")
        self.assertAlmostEqual(self.slept[0], 18.432, places=2)

    def test_gives_up_after_repeated_429s(self):
        errs = [http_429("Please try again in 2s.") for _ in range(ai_engine.MAX_RATE_RETRIES + 1)]
        with patch.object(ai_engine._OPENER, "open", side_effect=errs):
            with self.assertRaises(ai_engine.AIError) as cm:
                ai_engine.complete("Hi")
        self.assertEqual(cm.exception.kind, "rate")
        self.assertEqual(len(self.slept), ai_engine.MAX_RATE_RETRIES)

    def test_daily_limit_or_no_credit_is_not_retried(self):
        for msg in ("Rate limit reached on tokens per day (TPD): Limit 200000. Please try again in 1h12m3s.",
                    "You exceeded your current quota, please check your plan and billing details."):
            self.slept.clear()
            with patch.object(ai_engine._OPENER, "open", side_effect=[http_429(msg)]):
                with self.assertRaises(ai_engine.AIError) as cm:
                    ai_engine.complete("Hi")
            self.assertEqual(cm.exception.kind, "quota", msg)
            self.assertEqual(self.slept, [])
        self.assertIn("about 72 min", str(ai_engine._status_error(429, "Please try again in 1h12m3s.", {})))

    def test_anthropic_reset_header(self):
        from datetime import datetime, timedelta, timezone
        soon = (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()
        info = ai_engine._rate_from_headers({"anthropic-ratelimit-tokens-remaining": "100",
                                             "anthropic-ratelimit-tokens-reset": soon})
        self.assertEqual(info["remaining"], 100)
        self.assertTrue(28 < info["reset"] <= 30)


class TestWriteEndpoints(AiTestCase):
    def setUp(self):
        super().setUp()
        self.db_path = os.path.join(self.tmp, "t.db")
        conn = db.connect(self.db_path); db.init_db(conn)
        conn.execute("INSERT INTO jobs (id, company, title, status, description, apply_url) VALUES "
                     "('j1','Acme','Backend Engineer','queued','Python APIs','https://jobs.lever.co/acme/1')")
        conn.commit(); conn.close()
        for name, rel in (("APPLICATIONS_DIR", "apps"), ("PENDING_DIR", "pending"), ("Q_PENDING_DIR", "qp"),
                          ("Q_ANSWERED_DIR", "qa"), ("CV_PATH", "cv.md"), ("PREFS_PATH", "preferences.md"),
                          ("ONBOARDING_PATH", "onboarding.json"), ("CONFIG_PATH", "config.json")):
            p = patch.object(queue_io, name, os.path.join(self.tmp, rel)); p.start(); self.patches.append(p)
        p = patch.object(app_module, "_conn", lambda: db.connect(self.db_path)); p.start(); self.patches.append(p)
        p = patch.object(app_module.tracker, "export_csv", lambda conn: None); p.start(); self.patches.append(p)
        ai_engine.save("openai", "", "gpt-test", "sk-secret-123456")

    def status(self):
        conn = db.connect(self.db_path)
        try:
            return db.get_job(conn, "j1")["status"]
        finally:
            conn.close()

    def test_write_job_saves_materials(self):
        with patch.object(ai_engine, "complete", return_value=GOOD_REPLY) as m:
            res = app_module.ai_write_job("j1")
        self.assertEqual(res, {"ok": True})
        self.assertEqual(m.call_count, 1)
        self.assertIn("<<<POSTING", m.call_args[0][0])  # same prompt as Copy prompt
        self.assertEqual(self.status(), "materials_ready")
        self.assertTrue(queue_io.read_materials_structured("j1")["cover_letter"])

    def test_bad_reply_is_retried_once_then_reported(self):
        with patch.object(ai_engine, "complete", side_effect=["no headings here", GOOD_REPLY]) as m:
            self.assertEqual(app_module.ai_write_job("j1"), {"ok": True})
        self.assertIn("couldn't be used", m.call_args_list[1][0][0])
        conn = db.connect(self.db_path); conn.execute("UPDATE jobs SET status='queued' WHERE id='j1'"); conn.commit(); conn.close()
        with patch.object(ai_engine, "complete", return_value="still nothing"):
            res = app_module.ai_write_job("j1")
        self.assertEqual(res.status_code, 422)
        self.assertEqual(self.status(), "queued")

    def test_provider_error_is_reported(self):
        with patch.object(ai_engine, "complete", side_effect=ai_engine.AIError("The provider refused the API key.")):
            res = app_module.ai_write_job("j1")
        self.assertEqual(res.status_code, 502)
        self.assertIn("refused", json.loads(res.body)["problems"][0])

    def test_write_queue_in_background(self):
        with patch.object(ai_engine, "complete", return_value=GOOD_REPLY):
            res = app_module.ai_write_queue()
            self.assertEqual(res["total"], 1)
            for _ in range(100):
                if not app_module.ai_write_queue_progress()["running"]:
                    break
                import time; time.sleep(0.05)
        p = app_module.ai_write_queue_progress()
        self.assertEqual((p["running"], p["done"], p["failed"]), (False, 1, []))
        self.assertEqual(self.status(), "materials_ready")

    def _run_queue(self, side_effect):
        with patch.object(ai_engine, "complete", side_effect=side_effect):
            app_module.ai_write_queue()
            for _ in range(100):
                if not app_module.ai_write_queue_progress()["running"]:
                    break
                import time; time.sleep(0.05)
        return app_module.ai_write_queue_progress()

    def test_write_queue_keeps_going_after_a_per_minute_limit_but_stops_on_quota(self):
        conn = db.connect(self.db_path)
        conn.execute("INSERT INTO jobs (id, company, title, status) VALUES ('j2','Beta','Dev','queued')")
        conn.execute("INSERT INTO jobs (id, company, title, status) VALUES ('j3','Gamma','Dev','queued')")
        conn.commit(); conn.close()
        p = self._run_queue([ai_engine.AIError("The provider's per-minute limit was reached.", "rate"),
                             GOOD_REPLY, GOOD_REPLY])
        self.assertEqual((p["done"], len(p["failed"]), p["stopped"]), (3, 1, ""))
        conn = db.connect(self.db_path); conn.execute("UPDATE jobs SET status='queued'"); conn.commit(); conn.close()
        p = self._run_queue([ai_engine.AIError("You've reached your provider's daily limit.", "quota")] * 3)
        self.assertEqual(p["done"], 1)
        self.assertIn("daily limit", p["stopped"])

    def test_write_queue_reports_waiting(self):
        app_module._ai_queue_wait(18)
        self.assertTrue(17 <= app_module.ai_write_queue_progress()["waiting"] <= 18)
        app_module._AI_QUEUE["waiting_until"] = 0.0

    def test_write_queue_stops_on_a_provider_wide_error(self):
        conn = db.connect(self.db_path)
        conn.execute("INSERT INTO jobs (id, company, title, status) VALUES ('j2','Beta','Dev','queued')")
        conn.commit(); conn.close()
        with patch.object(ai_engine, "complete", side_effect=ai_engine.AIError("The provider refused the API key.", "auth")):
            app_module.ai_write_queue()
            for _ in range(100):
                if not app_module.ai_write_queue_progress()["running"]:
                    break
                import time; time.sleep(0.05)
        p = app_module.ai_write_queue_progress()
        self.assertEqual(p["done"], 1)  # stopped after the first, didn't hammer the provider
        self.assertEqual(len(p["failed"]), 1)

    def test_answer_question(self):
        queue_io.write_question_pending("q1", "Why us?", [])
        with patch.object(ai_engine, "complete", return_value="Because I like building reliable systems."):
            self.assertEqual(app_module.question_ai_write("q1"), {"ok": True})
        self.assertEqual(queue_io.read_answered_question("q1"), "Because I like building reliable systems.")

    def test_onboarding_writes_preferences(self):
        prefs = "# Application preferences\n\n" + "- Write plainly and concretely.\n" * 10
        with patch.object(ai_engine, "complete", return_value="```markdown\n" + prefs + "\n```"):
            self.assertEqual(app_module.onboarding_ai_write(), {"ok": True})
        with open(queue_io.PREFS_PATH, encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), prefs.strip())


if __name__ == "__main__":
    unittest.main()
