import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import app as app_module
import companion
import db


def _req(token=None):
    class R:  # the bit of starlette's Request the endpoints use
        headers = {app_module.COMPANION_HEADER: token} if token else {}
    return R()


class TestPostingKey(unittest.TestCase):
    def same(self, a, b):
        self.assertEqual(companion.posting_key(a), companion.posting_key(b), (a, b))
        self.assertIsNotNone(companion.posting_key(a))

    def test_lever_apply_and_thanks_are_one_posting(self):
        base = "https://jobs.lever.co/agicap/8f6a3de6-0956-4a7d-8f0a-ddf363b5b153"
        self.same(base, base + "/apply")
        self.same(base + "/apply?utm_source=arbeitnow.fr", base + "/thanks")

    def test_greenhouse_variants(self):
        self.same("https://job-boards.greenhouse.io/deliveroo/jobs/8269001",
                  "https://job-boards.greenhouse.io/deliveroo/jobs/8269001/confirmation")
        self.same("https://boards.greenhouse.io/deliveroo/jobs/8269001", "https://job-boards.greenhouse.io/deliveroo/jobs/8269001")
        self.same("https://databricks.com/company/careers/open-positions/job?gh_jid=8269001",
                  "https://job-boards.greenhouse.io/databricks/jobs/8269001")
        self.same("https://boards.greenhouse.io/embed/job_app?for=acme&token=8269001",
                  "https://boards.greenhouse.io/acme/jobs/8269001")

    def test_ashby_application_page_matches_posting(self):
        self.same("https://jobs.ashbyhq.com/stratos/54cd6ce1-4c11-47e8-9740-3f338546b9a4",
                  "https://jobs.ashbyhq.com/Stratos/54cd6ce1-4c11-47e8-9740-3f338546b9a4/application")

    def test_other_systems(self):
        self.same("https://apply.workable.com/j/A243C1965B", "https://apply.workable.com/destinus/j/a243c1965b/apply/")
        self.same("https://fastned.recruitee.com/o/backend-engineer-payments-team",
                  "https://fastned.recruitee.com/o/backend-engineer-payments-team/c/new")
        self.same("https://jobs.smartrecruiters.com/Northwind/744000160549671",
                  "https://jobs.smartrecruiters.com/northwind/744000160549671-software-engineer")
        self.same("https://acme.com/careers/42", "https://www.acme.com/careers/42/thank-you")

    def test_different_postings_differ(self):
        self.assertNotEqual(companion.posting_key("https://jobs.lever.co/a/1"), companion.posting_key("https://jobs.lever.co/a/2"))
        self.assertNotEqual(companion.posting_key("https://jobs.ashbyhq.com/a/1"), companion.posting_key("https://jobs.ashbyhq.com/b/1"))

    def test_non_http(self):
        for u in (None, "", "mailto:x@y.z", "javascript:alert(1)", "not a url"):
            self.assertIsNone(companion.posting_key(u), u)


class CompanionDBTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = os.path.join(self.tmp, "t.db")
        conn = db.connect(self.db_path)
        db.init_db(conn)
        rows = [
            ("lev", "Agicap", "AI Engineer", "materials_ready", "https://jobs.lever.co/agicap/abc"),
            ("lev_old", "Agicap", "AI Engineer (old copy)", "closed", "https://jobs.lever.co/agicap/abc/apply"),
            ("gh", "Deliveroo", "Go Engineer", "applied", "https://job-boards.greenhouse.io/deliveroo/jobs/1"),
            ("ash", "Stratos", "FDE", "queued", "https://jobs.ashbyhq.com/stratos/u-1"),
        ]
        conn.executemany("INSERT INTO jobs (id, company, title, status, apply_url, ats_type) "
                         "VALUES (?,?,?,?,?,'x')", rows)
        conn.commit()
        conn.close()
        self.token_path = os.path.join(self.tmp, "companion.json")
        self.patches = [
            patch.object(companion, "TOKEN_PATH", self.token_path),
            patch.object(app_module, "_conn", lambda: db.connect(self.db_path)),
            patch.object(app_module.tracker, "export_csv", lambda conn: None),
        ]
        for p in self.patches:
            p.start()
        self.token = companion.get_token()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def conn(self):
        return db.connect(self.db_path)

    def status(self, jid):
        c = self.conn()
        try:
            return db.get_job(c, jid)["status"]
        finally:
            c.close()

    def events(self, jid, action):
        c = self.conn()
        try:
            return c.execute("SELECT * FROM events WHERE job_id=? AND action=?", (jid, action)).fetchall()
        finally:
            c.close()


class TestToken(CompanionDBTest):
    def test_token_is_stable_and_checked(self):
        self.assertEqual(companion.get_token(), self.token)
        self.assertTrue(companion.check_token(self.token))
        for bad in (None, "", "nope", self.token + "x"):
            self.assertFalse(companion.check_token(bad), bad)

    def test_new_token_replaces_old(self):
        new = companion.new_token()
        self.assertNotEqual(new, self.token)
        self.assertFalse(companion.check_token(self.token))
        self.assertTrue(companion.check_token(new))

    def test_endpoints_reject_missing_or_wrong_token(self):
        body = app_module.CompanionAppliedBody(url="https://jobs.lever.co/agicap/abc/thanks", signal="lever-thanks")
        for req in (_req(), _req("wrong")):
            with self.assertRaises(HTTPException) as cm:
                app_module.companion_applied(body, req)
            self.assertEqual(cm.exception.status_code, 401)
            with self.assertRaises(HTTPException):
                app_module.companion_match("https://jobs.lever.co/agicap/abc", req)
        self.assertEqual(self.status("lev"), "materials_ready")

    def test_token_not_in_export(self):
        with patch.object(app_module.queue_io, "read_json", lambda path: {"owner_name": "x"}):
            exported = app_module.export_all().body.decode()
        self.assertNotIn(self.token, exported)


class TestApplied(CompanionDBTest):
    def test_match_prefers_the_job_you_are_working_on(self):
        res = app_module.companion_match("https://jobs.lever.co/agicap/abc/thanks", _req(self.token))
        self.assertEqual(res["job"]["id"], "lev")
        self.assertIsNone(app_module.companion_match("https://jobs.lever.co/agicap/zzz", _req(self.token))["job"])

    def test_marks_applied_with_the_same_event_as_a_manual_click(self):
        body = app_module.CompanionAppliedBody(url="https://jobs.lever.co/agicap/abc/thanks", signal="lever-thanks")
        res = app_module.companion_applied(body, _req(self.token))
        self.assertTrue(res["changed"])
        self.assertEqual(res["previous_status"], "materials_ready")
        self.assertEqual(self.status("lev"), "applied")
        self.assertEqual(len(self.events("lev", "status:applied")), 1)
        ev = self.events("lev", "companion_applied")
        self.assertEqual(json.loads(ev[0]["features"])["signal"], "lever-thanks")
        self.assertEqual(self.status("lev_old"), "closed")  # the other copy is untouched

    def test_never_moves_a_job_backwards(self):
        body = app_module.CompanionAppliedBody(url="https://job-boards.greenhouse.io/deliveroo/jobs/1/confirmation",
                                               signal="greenhouse-confirmation")
        res = app_module.companion_applied(body, _req(self.token))
        self.assertFalse(res["changed"])
        self.assertEqual(self.events("gh", "status:applied"), [])

    def test_job_id_must_match_the_page(self):
        body = app_module.CompanionAppliedBody(url="https://jobs.ashbyhq.com/stratos/u-1/application",
                                               signal="ashby-success", job_id="lev")
        res = app_module.companion_applied(body, _req(self.token))
        self.assertEqual(res["job"]["id"], "ash")  # not the mismatched Agicap job
        self.assertEqual(self.status("lev"), "materials_ready")

    def test_unknown_page_is_404(self):
        body = app_module.CompanionAppliedBody(url="https://example.com/careers/1/thank-you", signal="generic")
        with self.assertRaises(HTTPException) as cm:
            app_module.companion_applied(body, _req(self.token))
        self.assertEqual(cm.exception.status_code, 404)


class TestUndoAndRecent(CompanionDBTest):
    def _apply(self):
        body = app_module.CompanionAppliedBody(url="https://jobs.ashbyhq.com/stratos/u-1/application", signal="ashby-success")
        app_module.companion_applied(body, _req(self.token))

    def test_recent_feeds_the_dashboard(self):
        start = app_module.companion_recent(since=None)
        self.assertEqual(start["events"], [])  # a fresh dashboard gets a cursor, not history
        self._apply()
        res = app_module.companion_recent(since=start["cursor"])
        self.assertEqual([(e["job_id"], e["company"], e["signal"]) for e in res["events"]], [("ash", "Stratos", "ashby-success")])
        self.assertEqual(app_module.companion_recent(since=res["cursor"])["events"], [])
        reopened = app_module.companion_recent(since=None)  # reopening doesn't replay it
        self.assertEqual((reopened["events"], reopened["cursor"]), ([], res["cursor"]))

    def test_undo_restores_status_and_removes_the_applied_event(self):
        self._apply()
        res = app_module.companion_undo_dashboard(app_module.CompanionUndoBody(job_id="ash"))
        self.assertEqual(res["job"]["status"], "queued")
        self.assertEqual(self.status("ash"), "queued")
        self.assertEqual(self.events("ash", "status:applied"), [])  # no longer counts this week
        self.assertEqual(app_module.companion_recent(since="2000-01-01")["events"], [])
        with self.assertRaises(HTTPException) as cm:  # nothing left to undo
            app_module.companion_undo_dashboard(app_module.CompanionUndoBody(job_id="ash"))
        self.assertEqual(cm.exception.status_code, 409)

    def test_undo_leaves_a_job_you_moved_on(self):
        self._apply()
        c = self.conn(); c.execute("UPDATE jobs SET status='interview' WHERE id='ash'"); c.commit(); c.close()
        with self.assertRaises(HTTPException):
            app_module.companion_undo_ext(app_module.CompanionUndoBody(job_id="ash"), _req(self.token))
        self.assertEqual(self.status("ash"), "interview")


if __name__ == "__main__":
    unittest.main()
