"""Every helper that turns an id or company name into a path refuses hostile input (SEC-3)."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

import queue_io
from normalize import slugify

HOSTILE = ["..", "..\\x", "../x", "C:/x", "C:x", "a/b", "a\\b", "a\x00b", "aux", "CON",
           "nul", "com1", "lpt9", "x" * 300, "é", "日本", "", " ", ".", "a.b"]


class HostileIds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.patches = [mock.patch.object(queue_io, name, os.path.join(root, name))
                        for name in ("APPLICATIONS_DIR", "PENDING_DIR", "Q_PENDING_DIR", "Q_ANSWERED_DIR")]
        for p in self.patches:
            p.start()
        # A file just outside every folder that a ".." id would reach.
        for name in ("x.md", "x.json", "..md"):
            with open(os.path.join(root, name), "w", encoding="utf-8") as f:
                f.write("secret")
        os.makedirs(queue_io.APPLICATIONS_DIR)
        with open(os.path.join(queue_io.APPLICATIONS_DIR, "x.md"), "w", encoding="utf-8") as f:
            f.write("secret")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_is_safe_id_rejects_all(self):
        for bad in HOSTILE:
            self.assertFalse(queue_io.is_safe_id(bad), repr(bad))

    def test_readers_and_writers_refuse(self):
        for bad in HOSTILE:
            self.assertIsNone(queue_io.read_materials(bad), repr(bad))
            self.assertIsNone(queue_io.read_materials_structured(bad), repr(bad))
            self.assertIsNone(queue_io.read_answered_question(bad), repr(bad))
            self.assertIsNone(queue_io.question_chat_prompt(bad), repr(bad))
            self.assertEqual(queue_io.remove_pending([bad]), 0, repr(bad))
            self.assertTrue(queue_io.write_answered_question(bad, "hello there"), repr(bad))
            queue_io.clear_question_files(bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                queue_io.write_question_pending(bad, "q", [])
            with self.assertRaises(ValueError, msg=repr(bad)):
                queue_io.write_pending({"id": bad, "company": "Acme"})
            with self.assertRaises(ValueError, msg=repr(bad)):
                queue_io.write_chat_result({"id": bad, "company": "Acme"}, {})
        for name in ("x.md", "x.json", "..md"):
            self.assertTrue(os.path.exists(os.path.join(self.tmp.name, name)))

    def test_slugify_is_always_a_safe_folder(self):
        for bad in HOSTILE + ["Aux", "Con Inc", "PRN", "nul."]:
            s = slugify(bad)
            self.assertTrue(queue_io._SAFE_SLUG_RE.match(s), repr((bad, s)))
            self.assertNotIn(s.split(".")[0], queue_io.WINDOWS_RESERVED, repr(bad))


if __name__ == "__main__":
    unittest.main()
