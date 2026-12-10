import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
import db
import queue_io


class TestImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db_path = os.path.join(self.tmp, "t.db")
        conn = db.connect(db_path)
        db.init_db(conn)
        conn.close()
        self.db_path = db_path
        self.patches = [
            patch.object(app_module, "_conn", lambda: db.connect(db_path)),
            patch.object(app_module, "CONFIG_PATH", os.path.join(self.tmp, "config.json")),
            patch.object(queue_io, "PENDING_DIR", os.path.join(self.tmp, "queue", "pending")),
            patch.object(queue_io, "APPLICATIONS_DIR", os.path.join(self.tmp, "applications")),
            patch.object(queue_io, "CV_PATH", os.path.join(self.tmp, "cv.md")),
            patch.object(queue_io, "PREFS_PATH", os.path.join(self.tmp, "preferences.md")),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _export(self):
        return app_module.ImportBody(
            jobs=[{"id": "abc123", "company": "Acme", "title": "ML Engineer", "status": "queued",
                   "posted_at": "1790769328"}],
            events=[{"ts": "2026-09-01T00:00:00+00:00", "job_id": "abc123", "action": "queue",
                     "features": {"company": "Acme"}}],
            questions=[{"id": "q1", "question": "Why?", "answer": "Because", "status": "answered"}],
        )

    def _count(self, table):
        conn = db.connect(self.db_path)
        try:
            return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        finally:
            conn.close()

    def test_reimporting_the_same_export_does_not_duplicate_events(self):
        first = app_module.import_all(self._export())
        second = app_module.import_all(self._export())
        self.assertEqual((first["events"], second["events"]), (1, 0))
        self.assertEqual(self._count("events"), 1)
        self.assertEqual(self._count("jobs"), 1)
        self.assertEqual(self._count("questions"), 1)

    def test_added_and_updated_counts_with_and_without_merge(self):
        def body(merge, status):
            return app_module.ImportBody(merge=merge, jobs=[
                {"id": "j1", "company": "Acme", "title": "Dev", "status": status},
                {"id": "j2", "company": "Acme", "title": "Ops", "status": status},
                {"id": "j2", "company": "Acme", "title": "Ops", "status": status}])  # duplicate id
        first = app_module.import_all(body(True, "applied"))
        self.assertEqual((first["added"], first["updated"]), (2, 1))
        skip = app_module.import_all(body(False, "dismissed"))
        self.assertEqual((skip["added"], skip["updated"]), (0, 0))
        merged = app_module.import_all(body(True, "rejected"))
        self.assertEqual((merged["added"], merged["updated"]), (0, 3))
        conn = db.connect(self.db_path)
        self.assertEqual(db.get_job(conn, "j1")["status"], "rejected")
        conn.close()

    def test_wrong_types_are_dropped_not_a_crash(self):
        # Against a running server these answered 500 (sqlite can't bind a
        # list or dict), after a queued job's pending file was already written.
        body = app_module.ImportBody(
            jobs=[{"id": "abc123", "company": "Acme", "title": "ML", "status": "queued",
                   "first_seen": {"a": 1}, "last_seen": [1], "req_years": float("inf"),
                   "match_score": "NaN"}],
            events=[{"ts": ["x"], "job_id": {"a": 1}, "action": "queue"}],
            questions=[{"id": "q2", "job_id": {"a": 1}, "question": ["x"], "answer": 5}])
        res = app_module.import_all(body)
        self.assertTrue(res["ok"])
        self.assertEqual(self._count("jobs"), 1)

    def test_imported_dates_are_normalized(self):
        app_module.import_all(self._export())
        conn = db.connect(self.db_path)
        self.assertEqual(db.get_job(conn, "abc123")["posted_at"], "2026-09-30T11:55:28+00:00")
        conn.close()

    def test_unsafe_or_missing_ids_are_skipped(self):
        body = app_module.ImportBody(
            jobs=[{"id": "../../evil", "company": "X", "title": "t", "status": "queued"},
                  {"company": "X", "title": "no id"}],
            questions=[{"id": "../q", "question": "?"}, {"question": "no id"}],
        )
        res = app_module.import_all(body)
        self.assertEqual((res["added"], res["skipped"], res["questions"]), (0, 2, 0))
        self.assertEqual(self._count("jobs"), 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.json")))

    def test_queued_job_gets_its_pending_file(self):
        res = app_module.import_all(self._export())
        self.assertEqual(res["requeued"], 1)
        self.assertTrue(os.path.isfile(os.path.join(queue_io.PENDING_DIR, "abc123.json")))


class TestSafeId(unittest.TestCase):
    def test_write_pending_rejects_path_ids(self):
        with self.assertRaises(ValueError):
            queue_io.write_pending({"id": "../x", "company": "Acme"})

    def test_is_safe_id(self):
        self.assertTrue(queue_io.is_safe_id("0004f5b09e910089"))
        for bad in ("", "../x", "a/b", "a\\b", None, 5, "x" * 65):
            self.assertFalse(queue_io.is_safe_id(bad), bad)


if __name__ == "__main__":
    unittest.main()


class TestImportHardening(unittest.TestCase):
    def test_materials_stay_inside_applications(self):
        import queue_io
        tmp = tempfile.mkdtemp()
        with patch.object(queue_io, "APPLICATIONS_DIR", tmp):
            n = queue_io.write_materials({
                "acme/cover-letter.md": "ok",
                "acme/job123.md": "ok",
                "../evil.md": "x", "acme/../../evil.md": "x", "C:/Windows/evil.md": "x",
                "C:evil/x.md": "x", "acme/run.bat": "x", "/abs/x.md": "x", "acme/sub/x.md": "x",
                "acme/nonstring.md": 5,
            })
        self.assertEqual(n, 2)
        self.assertEqual(sorted(os.listdir(os.path.join(tmp, "acme"))), ["cover-letter.md", "job123.md"])


class TestImportedFieldsAreCleaned(unittest.TestCase):
    def test_odd_values_are_rederived(self):
        row = {"title": "Translator", "description": "We do not offer visa sponsorship.",
               "location_raw": "Berlin", "role_family": "<img src=x onerror=alert(1)>",
               "city": "<b>x</b>", "sponsorship": "likely_sponsors\" onclick=\"x", "seniority": "god",
               "status": "hacked", "req_years": "<i>3</i>", "match_score": "9",
               "apply_url": "javascript:alert(1)"}
        app_module._clean_imported_row(row)
        self.assertEqual(row["role_family"], "writing")
        self.assertEqual(row["city"], "berlin")
        self.assertEqual(row["sponsorship"], "no_sponsorship")
        self.assertEqual(row["status"], "interested")
        self.assertIsNone(row["req_years"])
        self.assertEqual(row["match_score"], 1.0)
        self.assertEqual(row["apply_url"], "")
