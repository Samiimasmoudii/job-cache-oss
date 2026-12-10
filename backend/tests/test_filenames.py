"""Every name that becomes a file or folder must be legal on Windows, macOS and Linux.

Windows refuses device names (CON, aux, NUL, COM1, LPT9 ... with or without an
extension, in any case) and names ending in a dot or space; NTFS and APFS are
case-insensitive; every filesystem caps a name at 255 bytes; classic Windows caps a
path at 260 characters. Names come from untrusted input (company names from job
boards, ids from imported exports), so these are checked here, not hoped for.
"""
from __future__ import annotations

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import models  # noqa: E402
import queue_io  # noqa: E402
from normalize import slugify  # noqa: E402

RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}
# Slugs must stay inside what the import path accepts back (queue_io._SAFE_SLUG_RE).
SLUG_MAX = 81


def _legal_on_windows(name: str) -> bool:
    stem = name.split(".")[0].lower()
    return (bool(name) and stem not in RESERVED and not name.endswith((".", " "))
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            and len(name.encode("utf-8")) <= 255)


HOSTILE_NAMES = [
    "CON", "con", "Con", "aux", "AUX", "NUL", "nul", "PRN", "COM1", "com9", "LPT1", "lpt9",
    "con.", "CON ", " aux ", "nul...", "Acme.", "Acme ", "Acme. . .",
    "..", ".", "../../etc/passwd", "a/b\\c", 'x<>:"|?*y', "\x00evil", "tab\there",
    "日本株式会社", "Ελλάδα", "Société Générale", "e\u0301cole", "🚀 Rocket", "",
    "A" * 300, "é" * 300, "日" * 300, "-" * 50, "a" + "-" * 200 + "b",
]


class TestSlugifyNames(unittest.TestCase):
    def test_every_slug_is_a_legal_folder_name_everywhere(self):
        for raw in HOSTILE_NAMES:
            s = slugify(raw)
            self.assertTrue(_legal_on_windows(s), f"{raw[:30]!r} -> {s!r}")
            self.assertLessEqual(len(s), SLUG_MAX, raw[:30])
            self.assertTrue(queue_io._SAFE_SLUG_RE.match(s), f"{raw[:30]!r} -> {s!r} not re-importable")

    def test_device_names_are_not_used_as_is(self):
        for raw in ("CON", "aux", "Nul", "com1", "LPT9", "prn"):
            self.assertNotIn(slugify(raw), RESERVED, raw)

    def test_long_names_stay_distinct_after_truncation(self):
        a, b = "Acme " * 60 + "North", "Acme " * 60 + "South"
        self.assertNotEqual(slugify(a), slugify(b))
        self.assertEqual(slugify(a), slugify(a))  # stable across runs

    def test_non_latin_names_fall_back_to_a_stable_distinct_hash(self):
        self.assertRegex(slugify("日本株式会社"), r"^company-[0-9a-f]{10}$")
        self.assertNotEqual(slugify("日本株式会社"), slugify("中国公司"))
        self.assertEqual(slugify("日本株式会社"), slugify("日本株式会社"))

    def test_slugs_never_differ_only_by_case(self):
        """Folders on NTFS/APFS are case-insensitive: "Acme" and "ACME" must be one slug."""
        self.assertEqual(slugify("Acme"), slugify("ACME"))
        for raw in HOSTILE_NAMES:
            s = slugify(raw)
            self.assertEqual(s, s.lower())

    def test_ordinary_names_are_unchanged(self):
        self.assertEqual(slugify("Acme Corp"), "acme-corp")
        self.assertEqual(slugify("Société Générale"), "societe-generale")
        self.assertEqual(slugify("Console"), "console")  # only exact device names change
        self.assertEqual(slugify("Auxilium"), "auxilium")

    def test_worst_case_path_fits_in_260_chars_under_a_short_root(self):
        """applications/<slug>/cover-letter-previous-NN.md under a typical Windows
        checkout (C:\\Users\\<20 chars>\\Documents\\job-cache) stays under MAX_PATH."""
        root = "C:\\Users\\" + "u" * 20 + "\\Documents\\job-cache"
        longest = "\\".join([root, "applications", slugify("x" * 1000), "cover-letter-previous-99.md"])
        self.assertLess(len(longest), 260, len(longest))


class TestSafeIds(unittest.TestCase):
    def test_device_names_are_not_safe_ids(self):
        """An id becomes <id>.json / <id>.md; CON.json is still the console on Windows."""
        for bad in ("CON", "con", "Aux", "NUL", "com1", "LPT9", "prn"):
            self.assertFalse(queue_io.is_safe_id(bad), bad)

    def test_hostile_ids_are_rejected(self):
        for bad in ("", ".", "..", "../x", "a/b", "a\\b", "a.", "a ", "x" * 65, "日本", "a\x00",
                    "a:b", None, 5, ["a"], {"a": 1}, b"abc"):
            self.assertFalse(queue_io.is_safe_id(bad), repr(bad))

    def test_ordinary_ids_are_safe(self):
        for ok in ("0123456789abcdef", "a", "job_1-2", "x" * 64, "console", "auxiliary"):
            self.assertTrue(queue_io.is_safe_id(ok), ok)

    def test_generated_ids_are_lowercase_so_they_never_collide_by_case(self):
        """is_safe_id accepts mixed case (imports may carry it), so the ids the app makes
        itself must be lowercase or two jobs could share one file on Windows/macOS."""
        job = models.Job(company="ACME Corp", ats_type="Greenhouse", ats_job_id="AbC123", title="Engineer")
        self.assertEqual(job.id, job.id.lower())


if __name__ == "__main__":
    unittest.main()
