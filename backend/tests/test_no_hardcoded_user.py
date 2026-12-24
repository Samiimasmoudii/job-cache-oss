import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch

import queue_io

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestTaskFilesCarryTheUser(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patches = [patch.object(queue_io, n, os.path.join(self.tmp, *parts)) for n, parts in (
            ("CONFIG_PATH", ("config.json",)), ("PENDING_DIR", ("pending",)), ("Q_PENDING_DIR", ("qpending",)),
            ("CV_PATH", ("cv.md",)), ("PREFS_PATH", ("preferences.md",)), ("APPLICATIONS_DIR", ("apps",)))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_owner_name_comes_from_settings(self):
        self.assertEqual(queue_io.owner_name(), "")  # no config yet
        with open(queue_io.CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"owner_name": "  Alex Doe "}, f)
        self.assertEqual(queue_io.owner_name(), "Alex Doe")
        path = queue_io.write_pending({"id": "abc123", "company": "Acme"})
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["owner_name"], "Alex Doe")
        qpath = queue_io.write_question_pending("q1", "Why us?", [])
        with open(qpath, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["owner_name"], "Alex Doe")

    def test_broken_config_is_not_fatal(self):
        with open(queue_io.CONFIG_PATH, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(queue_io.owner_name(), "")


def _full_name(text: str):
    """A name as a phrase ("Alex Rivera"), or None for a single word: one word
    on its own ("Alex", "Sam") matches fictional names in fixtures and
    placeholder companies, so single words come only from private-terms.txt."""
    words = [w for w in re.split(r"\s+", (text or "").strip()) if w]
    return " ".join(words) if len(words) >= 2 and len(" ".join(words)) >= 5 else None


def _private_terms():
    """What must never appear in shared files: the full name in this machine's
    Settings and in the CV's first heading, plus anything listed in the
    gitignored data/private-terms.txt (one term per line: a surname, a
    nationality, an employer...). Nothing personal is written in this test."""
    terms = set()
    if _full_name(queue_io.owner_name()):
        terms.add(_full_name(queue_io.owner_name()))
    try:
        with open(os.path.join(ROOT, "cv", "cv.md"), encoding="utf-8") as f:
            first = f.readline().lstrip("# ").strip()
        if _full_name(first) and first.lower() != "your name":
            terms.add(_full_name(first))
    except OSError:
        pass
    try:
        with open(os.path.join(ROOT, "data", "private-terms.txt"), encoding="utf-8") as f:
            terms.update(line.strip() for line in f if len(line.strip()) >= 3)
    except OSError:
        pass
    return sorted(terms)


class TestSharedTextHasNoPersonalDetails(unittest.TestCase):
    """Shared files go to everyone who clones the repo; personal details
    belong in the user's gitignored files (preferences.md, CV, config)."""

    # Phrases that only appear when someone's own situation is typed into a prompt.
    HARDCODED = re.compile(r"\b(is|am) (a |an )?[A-Z][a-z]+ (citizen|national)\b|needs? (visa )?sponsorship, applies anyway")

    def _shared_files(self):
        """Files git tracks: what actually reaches everyone who clones. Ignored
        folders (agent worktrees under .claude/worktrees, data/, a venv) aren't
        shared, so they're not checked. Without git, walk the shared folders."""
        import subprocess
        try:
            out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, timeout=20)
            tracked = [f for f in out.stdout.decode("utf-8", "replace").split("\0") if f] if out.returncode == 0 else []
        except (OSError, subprocess.SubprocessError):
            tracked = []
        if tracked:
            for rel in tracked:
                if rel.endswith((".md", ".py", ".js", ".html", ".css", ".json", ".yaml", ".txt", ".toml")):
                    path = os.path.join(ROOT, *rel.split("/"))
                    if os.path.isfile(path):
                        yield path
            return
        for top in (".claude", "prompts", "backend", "frontend", "docs", "companion"):
            for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, top)):
                dirnames[:] = [d for d in dirnames if d != "__pycache__"]
                for fn in filenames:
                    if fn.endswith((".md", ".py", ".js", ".html", ".css", ".json")):
                        yield os.path.join(dirpath, fn)
        for fn in ("README.md", "AGENTS.md", "INSTALL.md", "preferences.example.md", "companies.yaml"):
            yield os.path.join(ROOT, fn)

    def test_the_check_catches_a_full_name_but_not_a_first_name_alone(self):
        self.assertEqual(_full_name("  Alex   Rivera "), "Alex Rivera")
        self.assertIsNone(_full_name("Alex"))
        with patch.object(queue_io, "owner_name", return_value="Alex Rivera"), \
                patch("builtins.open", side_effect=OSError):
            terms = _private_terms()
        self.assertEqual(terms, ["Alex Rivera"])
        rx = re.compile(r"\b(" + "|".join(re.escape(x).replace(r"\ ", r"\s+") for x in terms) + r")\b", re.I)
        self.assertTrue(rx.search("Cover letter by alex\nrivera"))        # caught, even across a line break
        self.assertIsNone(rx.search("# Alex Lee, photographer"))          # a fictional fixture name isn't
        self.assertIsNone(rx.search("company='Rivera Logistics'"))

    def test_no_hardcoded_situation_in_prompts(self):
        for name in ("INSTRUCTIONS", "QUESTION_INSTRUCTIONS"):
            self.assertIsNone(self.HARDCODED.search(getattr(queue_io, name)), name)

    def test_shared_files_never_name_this_machines_user(self):
        terms = _private_terms()
        if not terms:
            self.skipTest("no local name, CV or data/private-terms.txt to check against")
        rx = re.compile(r"\b(" + "|".join(re.escape(t).replace(r"\ ", r"\s+") for t in terms) + r")\b", re.I)
        for path in self._shared_files():
            if path.endswith(os.path.join("tests", "fixtures", "cv_engineer.md")):
                continue
            with open(path, encoding="utf-8") as f:
                hit = rx.search(f.read())
            self.assertIsNone(hit, f"{os.path.relpath(path, ROOT)} contains a private term")


if __name__ == "__main__":
    unittest.main()
