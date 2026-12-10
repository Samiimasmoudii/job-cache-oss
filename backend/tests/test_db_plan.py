"""Query plans for the hot paths: each query a harvest or the dashboard runs
often must search an index, not scan every row (descriptions included)."""
import os
import tempfile
import unittest

import db


def _plan(conn, sql, params=()):
    return " ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params))


class TestQueryPlans(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
        db.init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_connection_pragmas(self):
        self.assertEqual(self.conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(self.conn.execute("PRAGMA synchronous").fetchone()[0], 1)  # NORMAL

    def test_mark_closed_searches_by_company(self):
        plan = _plan(self.conn, "UPDATE jobs SET status='closed' WHERE company=? AND id NOT IN (?) "
                     "AND status NOT IN (?)", ("Acme", "x", "queued"))
        self.assertIn("idx_jobs_company", plan)

    def test_starred_count_uses_the_index(self):
        plan = _plan(self.conn, "SELECT count(*) c FROM jobs WHERE starred=1")
        self.assertIn("COVERING INDEX idx_jobs_starred", plan)

    def test_starred_count_is_unchanged(self):
        self.conn.executemany("INSERT INTO jobs (id, company, starred, status) VALUES (?,?,?,?)",
                              [("a", "A", 1, "interested"), ("b", "A", 0, "interested"),
                               ("c", "B", 1, "interested"), ("d", "B", None, "interested")])
        self.assertEqual(self.conn.execute(
            "SELECT count(*) c FROM jobs WHERE starred=1").fetchone()["c"], 2)
        # Same statement text, bound 1 then 0: the cached plan must not
        # narrow to starred rows (a partial index did).
        self.assertEqual(len(db.get_jobs(self.conn, starred=True)), 2)
        self.assertEqual(len(db.get_jobs(self.conn, starred=False)), 1)
        db.set_starred(self.conn, "c", False)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) c FROM jobs WHERE starred=1").fetchone()["c"], 1)

    def test_date_sort_is_unchanged_without_its_index(self):
        self.conn.executemany("INSERT INTO jobs (id, company, status, posted_at, match_score) VALUES (?,?,?,?,?)",
                              [("a", "A", "interested", "2026-01-02T00:00:00+00:00", 0.1),
                               ("b", "A", "interested", "2026-03-02T00:00:00+00:00", 0.9),
                               ("c", "A", "interested", None, 0.5),
                               ("d", "A", "interested", "2026-02-02T00:00:00+00:00", 0.3)])
        self.assertEqual([j["id"] for j in db.get_jobs(self.conn, sort="date")], ["b", "d", "a", "c"])

    def test_old_database_gets_the_index_once(self):
        # A database migrated before the index existed (user_version 3).
        self.conn.execute("DROP INDEX idx_jobs_company")
        self.conn.execute("DROP INDEX idx_jobs_starred")
        self.conn.execute("CREATE INDEX idx_jobs_posted_at ON jobs(posted_at DESC)")
        self.conn.execute("PRAGMA user_version = 3")
        self.conn.commit()
        db.init_db(self.conn)
        names = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertTrue({"idx_jobs_company", "idx_jobs_starred"} <= names)
        self.assertNotIn("idx_jobs_posted_at", names)
        db.init_db(self.conn)  # a later start does not recreate it
        names = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        self.assertNotIn("idx_jobs_posted_at", names)
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 6)


class TestHarvestTransaction(unittest.TestCase):
    """harvest() writes every company in one transaction and commits once."""

    def test_harvest_commits_once_and_closes_vanished_postings(self):
        from unittest.mock import patch
        import harvester
        from models import Job
        path = os.path.join(tempfile.mkdtemp(), "t.db")
        conn = db.connect(path)
        db.init_db(conn)
        conn.execute("INSERT INTO jobs (id, company, status) VALUES ('gone', 'Acme', 'interested')")
        conn.commit()
        board = {"Acme": [Job(company="Acme", ats_type="greenhouse", ats_job_id="1", title="Dev")],
                 "Beta": [Job(company="Beta", ats_type="lever", ats_job_id="2", title="Ops")]}
        commits = []

        class Counting:
            def __getattr__(self, k):
                return getattr(conn, k)

            def commit(self):
                commits.append(1)
                conn.commit()

        with patch.object(harvester, "fetch_company", lambda c: board[c["name"]]), \
                patch.object(harvester, "keep", lambda job, prefs=None: True), \
                patch.object(db, "init_db", lambda c: None):
            harvester.harvest(Counting(), [{"name": "Acme", "ats_type": "greenhouse"},
                                           {"name": "Beta", "ats_type": "lever"}], verbose=False)
        conn.close()
        other = db.connect(path)  # a second connection sees the committed run
        rows = {r["id"]: r["status"] for r in other.execute("SELECT id, status FROM jobs")}
        other.close()
        self.assertEqual(rows["gone"], "closed")
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(commits), 1)  # not two per company


if __name__ == "__main__":
    unittest.main()
