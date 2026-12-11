"""The launchers stay thin twins and the repo stores LF: checks that need no install.

AGENTS.md: real logic lives in launch.py; run.sh / install.sh and run.bat / run.ps1 /
install.bat only find a Python and call it. If logic creeps into one shell, the
platforms stop behaving the same, so this file fails on it.
"""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "data", "applications", "queue",
             "cv", ".claude"}
TEXT_EXTS = (".py", ".js", ".html", ".css", ".md", ".json", ".yml", ".yaml", ".txt", ".sh",
             ".ps1", ".toml", ".cfg", ".ini", ".gitattributes", ".gitignore")

LAUNCHERS = {
    "run.sh": "launch.py", "run.bat": "launch.py", "run.ps1": "launch.py",
    "install.sh": "run.sh", "install.bat": "run.bat",
}
# Words that mean a launcher is doing work that belongs in launch.py.
LOGIC_WORDS = re.compile(r"\b(pip|venv|virtualenv|requirements|harvester|serve\.py|uvicorn|curl|wget|"
                         r"git|xdg-open|open -a|start http|Invoke-WebRequest|mkdir|rm|del|copy|"
                         r"export PORT)\b|\bsetx?\s+\w+=", re.I)


def _read_bytes(name):
    with open(os.path.join(ROOT, name), "rb") as f:
        return f.read()


class TestLaunchers(unittest.TestCase):
    def test_launch_py_compiles(self):
        compile(_read_bytes("launch.py").decode("utf-8"), "launch.py", "exec")

    def test_launch_py_is_stdlib_only(self):
        """It runs before the dependencies exist."""
        import ast
        import sys
        tree = ast.parse(_read_bytes("launch.py").decode("utf-8"))
        stdlib = getattr(sys, "stdlib_module_names", None)
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for name in names:
                top = name.split(".")[0]
                if stdlib is not None:  # 3.10+; on 3.9 the CI's 3.x leg checks it
                    self.assertIn(top, stdlib | {"__future__"}, name)

    def test_every_launcher_has_its_twin(self):
        for name in LAUNCHERS:
            self.assertTrue(os.path.exists(os.path.join(ROOT, name)), name)

    def test_launchers_only_find_python_and_hand_over(self):
        for name, target in LAUNCHERS.items():
            text = _read_bytes(name).decode("utf-8")
            self.assertIn(target, text, f"{name} must call {target}")
            code = [ln for ln in text.splitlines()
                    if ln.strip() and not ln.lstrip().startswith(("#", "rem ", "REM ", "@echo"))]
            self.assertLessEqual(len(code), 10, f"{name} grew past a thin wrapper")
            for ln in code:
                self.assertIsNone(LOGIC_WORDS.search(ln), f"{name}: {ln.strip()}")

    def test_launchers_ask_for_python_39_or_say_so(self):
        for name in ("run.sh", "run.bat", "run.ps1"):
            self.assertIn("3.9", _read_bytes(name).decode("utf-8"), name)


class TestLineEndings(unittest.TestCase):
    def test_gitattributes_forces_lf_and_crlf_for_batch(self):
        attrs = _read_bytes(".gitattributes").decode("utf-8").splitlines()
        rules = {ln.split()[0]: ln.split()[1:] for ln in attrs if ln.strip() and not ln.startswith("#")}
        self.assertIn("eol=lf", rules.get("*", []))
        self.assertIn("eol=crlf", rules.get("*.bat", []))
        self.assertIn("eol=crlf", rules.get("*.cmd", []))

    def test_no_crlf_in_text_files_except_batch(self):
        """The working tree follows .gitattributes on every OS, so a CRLF here means one
        was committed (or an editor added one that would be)."""
        bad = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".venv")]
            for fn in filenames:
                if fn.endswith((".bat", ".cmd")) or not fn.endswith(TEXT_EXTS):
                    continue
                path = os.path.join(dirpath, fn)
                with open(path, "rb") as f:
                    if b"\r\n" in f.read():
                        bad.append(os.path.relpath(path, ROOT))
        self.assertEqual(bad, [])


class TestCiMatrix(unittest.TestCase):
    def test_ci_runs_every_os_on_the_oldest_and_a_new_python(self):
        ci = _read_bytes(os.path.join(".github", "workflows", "ci.yml")).decode("utf-8")
        for os_name in ("ubuntu-", "windows-latest", "macos-latest"):  # Linux is pinned: -latest lost Python 3.9
            self.assertIn(os_name, ci)
        versions = re.findall(r'"(3\.\d+)"', re.search(r"python:\s*\[([^\]]*)\]", ci).group(1))
        self.assertIn("3.9", versions)
        self.assertGreaterEqual(max(int(v.split(".")[1]) for v in versions), 13)
        self.assertIn("error::ResourceWarning", ci)


if __name__ == "__main__":
    unittest.main()
