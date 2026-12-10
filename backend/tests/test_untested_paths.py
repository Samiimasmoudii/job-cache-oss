"""Tests for functions the suite never called before QA-1 (found with a stdlib
sys.setprofile pass: 74 of 257 backend functions), chosen because they read untrusted
text or write files. Synthetic data, temp dirs only, no network.
"""
from __future__ import annotations

import csv
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import harvester  # noqa: E402
import queue_io  # noqa: E402
import tracker  # noqa: E402

ROWS = [
    {"company": "Acme, Inc.", "title": 'Engineer "Platform"\nRemote', "city": "İstanbul",
     "match_score": 0.5, "status": "applied", "apply_url": "https://example.com/a", "id": "a1"},
    {"company": "日本株式会社", "title": "🚀 é", "status": "interviewing", "id": "b2"},
    {"company": "Evil", "title": "=HYPERLINK(\"https://example.com\",\"x\")", "status": "applied", "id": "c3"},
]


class TestExportCsv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "sub", "applications.csv")
        patcher = mock.patch.object(tracker.db, "get_tracked", return_value=ROWS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_round_trips_commas_quotes_newlines_and_unicode(self):
        tracker.export_csv(None, self.path)
        with open(self.path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["id"] for r in rows], ["a1", "b2", "c3"])
        self.assertEqual(rows[0]["title"], 'Engineer "Platform"\nRemote')
        self.assertEqual(rows[1]["company"], "日本株式会社")
        self.assertEqual(rows[1]["title"], "🚀 é")

    def test_no_blank_rows_on_windows(self):
        """newline="" is what keeps csv's \\r\\n from becoming \\r\\r\\n on Windows."""
        tracker.export_csv(None, self.path)
        with open(self.path, "rb") as f:
            data = f.read()
        self.assertNotIn(b"\r\r\n", data)
        self.assertEqual(data.count(b"\r\n"), 1 + len(ROWS))

    def test_titles_from_job_boards_cannot_run_as_spreadsheet_formulas(self):
        """A posting titled "=HYPERLINK(...)" (or starting with + - @) would run as a
        formula when applications.csv is opened in Excel or LibreOffice (CSV injection,
        OWASP); export_csv prefixes such cells with an apostrophe."""
        tracker.export_csv(None, self.path)
        with open(self.path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                for value in row.values():
                    self.assertFalse(value[:1] in ("=", "+", "-", "@"), value)


class TestQuestionFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pending = os.path.join(self.tmp, "pending")
        self.answered = os.path.join(self.tmp, "answered")
        os.makedirs(self.pending)
        os.makedirs(self.answered)
        for p in (mock.patch.object(queue_io, "Q_PENDING_DIR", self.pending),
                  mock.patch.object(queue_io, "Q_ANSWERED_DIR", self.answered)):
            p.start()
            self.addCleanup(p.stop)

    def _touch(self, *parts):
        with open(os.path.join(self.tmp, *parts), "w", encoding="utf-8") as f:
            f.write("x")

    def test_clear_removes_only_that_question(self):
        self._touch("pending", "q1.json")
        self._touch("answered", "q1.md")
        self._touch("answered", "q2.md")
        queue_io.clear_question_files("q1")
        self.assertEqual(sorted(os.listdir(self.answered)), ["q2.md"])
        self.assertEqual(os.listdir(self.pending), [])
        queue_io.clear_question_files("q1")  # already gone: no error

    def test_clear_never_follows_an_unsafe_id(self):
        self._touch("victim.md")
        for bad in ("../victim", "..", "", None, "a/b", "CON", 5):
            queue_io.clear_question_files(bad)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "victim.md")))

    def test_answered_ids_lists_md_only(self):
        self._touch("answered", "q1.md")
        self._touch("answered", "notes.txt")
        self.assertEqual(queue_io.answered_question_ids(), {"q1"})
        shutil.rmtree(self.answered)
        self.assertEqual(queue_io.answered_question_ids(), set())


class TestLoadCompanies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _load(self, text):
        path = os.path.join(self.tmp, "companies.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return harvester.load_companies(path)

    def test_empty_and_null_sections(self):
        self.assertEqual(self._load(""), [])
        self.assertEqual(self._load("companies:\nsources:\n"), [])

    def test_merges_companies_and_sources_with_unicode(self):
        out = self._load("companies:\n  - name: Société\n    ats: lever\nsources:\n  - name: 日本\n")
        self.assertEqual([c["name"] for c in out], ["Société", "日本"])

    def test_safe_load_refuses_python_tags(self):
        import yaml
        with self.assertRaises(yaml.YAMLError):
            self._load("companies: !!python/object/apply:os.system ['echo hi']\n")


if __name__ == "__main__":
    unittest.main()
