import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
import db
import queue_io
from models import Job


class TestListPayload(unittest.TestCase):
    """The job list ships a short blurb, not the full description (which was
    ~88% of the payload); the per-job endpoint still returns everything."""

    def setUp(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "t.db")
        conn = db.connect(path)
        db.init_db(conn)
        self.job = Job(company="Acme", ats_type="greenhouse", ats_job_id="1", title="Engineer",
                       description="Build  things.\n" + "word " * 400)
        db.upsert_jobs(conn, [self.job])
        conn.commit()
        conn.close()
        self.patches = [
            patch.object(app_module, "_conn", lambda: db.connect(path)),
            patch.object(queue_io, "PENDING_DIR", os.path.join(tmp, "queue", "pending")),
            patch.object(queue_io, "APPLICATIONS_DIR", os.path.join(tmp, "applications")),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def test_list_sends_blurb_not_description(self):
        row = app_module.list_jobs(status="interested")["jobs"][0]
        self.assertNotIn("description", row)
        self.assertTrue(row["blurb"].startswith("Build things. word"))
        self.assertLessEqual(len(row["blurb"]), 300)

    def test_blurb_collapses_whitespace_and_ignores_the_tail(self):
        self.assertEqual(app_module._blurb("  a \n\t b  c"), "a b c")
        self.assertEqual(app_module._blurb(None), "")
        self.assertEqual(app_module._blurb("word " * 2_000_000), "word " * 60)

    def test_detail_keeps_full_description(self):
        self.assertEqual(app_module.get_job(self.job.id)["description"], self.job.description)


if __name__ == "__main__":
    unittest.main()
