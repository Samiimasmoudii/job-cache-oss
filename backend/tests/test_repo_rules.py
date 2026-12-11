"""AGENTS.md's rules, checked on every run instead of hoped for."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "data", "applications", "queue", "cv"}


def _files(exts, top=ROOT):
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".venv")]
        for fn in filenames:
            if fn.endswith(exts):
                yield os.path.join(dirpath, fn)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestRule1CrossPlatform(unittest.TestCase):
    def test_every_open_names_an_encoding(self):
        import ast
        for path in _files((".py",)):
            for node in ast.walk(ast.parse(_read(path))):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open"):
                    continue
                mode = node.args[1] if len(node.args) > 1 else next(
                    (k.value for k in node.keywords if k.arg == "mode"), None)
                if isinstance(mode, ast.Constant) and "b" in str(mode.value):
                    continue
                self.assertIn("encoding", [k.arg for k in node.keywords],
                              f"{os.path.relpath(path, ROOT)}:{node.lineno}")

    def test_http_errors_are_closed_without_with(self):
        """`with e:` on an HTTPError raises AttributeError on Python 3.9 when the
        error has no body; http_util.close_error is the safe way."""
        bad = [p for p in _files(".py", os.path.join(ROOT, "backend"))
               if "tests" not in p.split(os.sep)
               and re.search(r"^\s*with (e|err|exc|error):", _read(p), re.M)]
        self.assertEqual(bad, [])

    def test_no_shell_true(self):
        for path in _files((".py",)):
            if path.endswith("test_repo_rules.py"):
                continue
            self.assertNotIn("shell=True", _read(path), os.path.relpath(path, ROOT))

    def test_every_launcher_has_a_windows_twin(self):
        for sh, twin in (("run.sh", "run.bat"), ("install.sh", "install.bat")):
            self.assertTrue(os.path.exists(os.path.join(ROOT, twin)), twin)

    def test_python_39_syntax(self):
        import ast
        for path in _files((".py",)):
            ast.parse(_read(path), filename=path, feature_version=(3, 9))


class TestRule2AnyAI(unittest.TestCase):
    def test_ui_never_requires_claude(self):
        js = _read(os.path.join(ROOT, "frontend", "app.js"))
        self.assertNotIn("Queue for Claude", js)
        self.assertNotIn("Claude writes", js)
        for line in js.splitlines():
            if "Claude" in line:  # named only as one example among others
                self.assertTrue(re.search(r"Codex|Gemini|ChatGPT|any AI", line), line.strip()[:120])

    def test_commands_point_at_the_shared_prompts(self):
        cmd_dir = os.path.join(ROOT, ".claude", "commands")
        for name in ("apply", "answer", "onboard"):
            self.assertIn(f"prompts/{name}.md", _read(os.path.join(cmd_dir, f"{name}.md")))
            self.assertTrue(os.path.exists(os.path.join(ROOT, "prompts", f"{name}.md")))


class TestNoThirdPartyRequests(unittest.TestCase):
    def test_frontend_loads_nothing_from_other_sites(self):
        for name in ("index.html", "app.js", "styles.css"):
            text = _read(os.path.join(ROOT, "frontend", name))
            for url in re.findall(r"""(?:src|href)=["'](https?://[^"']+)""", text) + re.findall(r"url\((https?://[^)]+)\)", text):
                self.fail(f"{name} loads {url}")
            self.assertNotIn("fonts.googleapis", text)
            self.assertNotIn("google.com/s2/favicons", text)


class TestUntrustedUrls(unittest.TestCase):
    """A stored or imported apply_url can be javascript:, data: or //host: every
    data-derived link must pass safeUrl() (absolute http/https only) first."""

    def test_every_url_sink_goes_through_safeurl(self):
        js = _read(os.path.join(ROOT, "frontend", "app.js"))
        for n, line in enumerate(js.splitlines(), 1):
            for m in re.finditer(r'(?:href|src)="\$\{', line):
                self.assertTrue(line[m.end():].startswith("esc(safeUrl("), f"app.js:{n}: {line.strip()[:120]}")
            for m in re.finditer(r"window\.open\(|location(?:\.href)?\s*=[^=]|location\.(?:assign|replace)\(", line):
                rest = line[m.end():].lstrip()
                self.assertTrue(rest.startswith(("safeUrl(", "safe,", "safe)", '"/')), f"app.js:{n}: {line.strip()[:120]}")

    def test_untrusted_text_fields_are_escaped_in_html(self):
        """SEC-5: 549 interpolations, so a whole-file whitelist would be bigger than the fix.
        Instead: any text field that can come from a posting, an AI or an import, read
        inside an HTML template line, must be the argument of an escaping helper.
        Ids are not listed: harvest makes them sha1 hex and import checks is_safe_id."""
        fields = re.compile(r"\.(?:title|company|location|description|notes|question|answer|apply_url|owner_name"
                            r"|text|message|prompt|reason|city|summary|cover_letter|analysis|url|detail|error)\b(?!\s*\()")
        safe = re.compile(r"^(?:esc|safeUrl|label|mdLite|renderAnalysis|toast|companyAvatarHtml)\(")
        js, bad = _read(os.path.join(ROOT, "frontend", "app.js")), []
        for n, line in enumerate(js.splitlines(), 1):
            if "<" not in line:
                continue
            i = 0
            while (i := line.find("${", i)) >= 0:
                d, j = 1, i + 2
                while j < len(line) and d:
                    d += {"{": 1, "}": -1}.get(line[j], 0)
                    j += 1
                expr, i = line[i + 2:j - 1].strip(), i + 2   # nested ${} are scanned too
                if safe.match(expr) or "=>" in expr:   # escaped whole, or a callback scanned on its own
                    continue
                # each branch of a ternary / concatenation must itself be escaped
                for part in re.split(r"\s[?:+]\s|\|\|", expr):
                    part = part.strip().strip("()")
                    if fields.search(part) and not safe.match(part) and "${" not in part:
                        bad.append(f"app.js:{n}: `{part[:80]}`")
        self.assertEqual(bad, [])

    @unittest.skipUnless(__import__("shutil").which("node"), "node not installed")
    def test_safeurl_refuses_every_non_http_scheme(self):
        import json, subprocess
        js = _read(os.path.join(ROOT, "frontend", "app.js"))
        helper = next(l for l in js.splitlines() if l.startswith("const safeUrl"))
        bad = ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "java\tscript:alert(1)", " \x01javascript:alert(1)",
               "java\nscript:x", "&#106;avascript:x", "javascript&colon;x", "data:text/html,<b>", "vbscript:x",
               "//evil.example/x", "/api/export", "file:///etc/passwd", "", None, "https:", "ftp://x.example"]
        good = ["https://jobs.example/a?b=1", "HTTP://Jobs.Example/x", "  https://x.example/  "]
        out = subprocess.run(["node", "-e", helper + "; process.stdout.write(JSON.stringify("
                              + json.dumps(bad + good) + ".map(safeUrl)))"],
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
        res = json.loads(out)
        self.assertEqual(res[:len(bad)], [""] * len(bad))
        for u in res[len(bad):]:
            self.assertRegex(u, r"^https?://")


if __name__ == "__main__":
    unittest.main()


class TestPollingRespectsHiddenTabs(unittest.TestCase):
    def test_every_interval_skips_a_hidden_tab(self):
        """A dashboard left open in a background tab must not keep hitting the
        server: every setInterval callback checks document.hidden first."""
        js = _read(os.path.join(ROOT, "frontend", "app.js"))
        lines = [ln for ln in js.splitlines() if "setInterval(" in ln]
        self.assertTrue(lines)
        for ln in lines:
            self.assertIn("document.hidden", ln, ln.strip())


class TestSearchKeepsCaret(unittest.TestCase):
    def test_rebuilt_search_box_keeps_the_caret(self):
        """Typing in the middle of a Jobs search word rebuilds the sidebar (the
        city counts change), and the caret must stay where the user typed, not
        jump to the end of the box."""
        js = _read(os.path.join(ROOT, "frontend", "app.js"))
        self.assertNotIn("selectionStart = q.value.length", js)
        self.assertNotIn('selectionStart = $("#jfQ").value.length', js)
        self.assertIn("q.setSelectionRange(start, end)", js)


class TestNoPersonalPaths(unittest.TestCase):
    # Built from pieces so this file never matches its own patterns.
    HOME = re.compile(
        r"/ho" + r"me/[A-Za-z_][\w.-]*/"
        r"|/Us" + r"ers/[A-Za-z_][\w.-]*/"
        r"|[A-Za-z]:\\+" + r"Users\\+[A-Za-z_][\w.-]*"
        r"|claude" + r"-\d{3,}",
        re.IGNORECASE)

    def test_no_home_or_sandbox_path_in_tracked_files(self):
        """A home directory or sandbox path names a real user and machine; docs say
        <repo> or use relative paths instead."""
        import subprocess
        try:
            out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True,
                                 check=True).stdout.decode("utf-8")
            paths = [os.path.join(ROOT, p) for p in out.split("\0") if p]
        except (OSError, subprocess.CalledProcessError):
            paths = list(_files((".py", ".md", ".js", ".html", ".css", ".yml", ".yaml",
                                 ".json", ".txt", ".sh", ".bat", ".ps1", ".toml")))
        hits = []
        for path in paths:
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError):
                continue  # binary or removed in the working tree
            for m in self.HOME.finditer(text):
                hits.append(f"{os.path.relpath(path, ROOT)}: {m.group(0)}")
        self.assertEqual(hits, [])
