"""AGENTS.md rule 1 ("runs the same on Windows, macOS and Linux"), checked by reading the
code instead of hoped for. Each test names one class of bug that works on the developer's
machine and breaks on another OS, and fails with file:line for every instance.

Pure AST/regex: no network, no subprocess, no real data.
"""
from __future__ import annotations

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "data", "applications", "queue",
             "cv", ".claude"}  # .claude/worktrees holds other checkouts: not this tree's code


def _py_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".venv")]
        for fn in filenames:
            if fn.endswith(".py"):
                yield os.path.join(dirpath, fn)


def _parse(path):
    with open(path, encoding="utf-8") as f:
        return ast.parse(f.read(), filename=path)


def _dotted(node) -> str:
    """'os.path.join' for an Attribute/Name chain, '' otherwise."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def _kw(call, name):
    return next((k.value for k in call.keywords if k.arg == name), None)


def _calls():
    """(relpath, tree, call) for every call in every Python file of the repo."""
    for path in _py_files():
        tree = _parse(path)
        rel = os.path.relpath(path, ROOT)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                yield rel, tree, node


def _where(rel, node):
    return f"{rel}:{node.lineno}"


def _is_text_mode(call, mode_pos):
    mode = call.args[mode_pos] if len(call.args) > mode_pos else _kw(call, "mode")
    return not (isinstance(mode, ast.Constant) and "b" in str(mode.value))


class TestTextIsAlwaysUtf8(unittest.TestCase):
    """The default encoding is the locale's (cp1252 on many Windows machines)."""

    def test_every_text_open_names_an_encoding(self):
        bad = []
        for rel, _, call in _calls():
            name = _dotted(call.func)
            if name in ("open", "io.open", "codecs.open", "os.fdopen"):
                text = _is_text_mode(call, 1)
            elif name.endswith((".read_text", ".write_text")):
                text = True
            elif name.split(".")[-1] in ("NamedTemporaryFile", "TemporaryFile", "SpooledTemporaryFile"):
                mode = _kw(call, "mode")  # tempfile defaults to binary
                text = isinstance(mode, ast.Constant) and "b" not in str(mode.value)
            else:
                continue
            if text and _kw(call, "encoding") is None:
                bad.append(_where(rel, call))
        self.assertEqual(bad, [], "text open without encoding=")

    def test_subprocess_text_output_names_an_encoding(self):
        """text=True decodes child output with the locale codec, so a UTF-8 git commit
        message raises UnicodeDecodeError on a cp1252 Windows machine."""
        bad = []
        for rel, _, call in _calls():
            if not _dotted(call.func).startswith("subprocess."):
                continue
            wants_text = any(_kw(call, k) is not None for k in ("text", "universal_newlines"))
            if wants_text and _kw(call, "encoding") is None:
                bad.append(_where(rel, call))
        self.assertEqual(bad, [])


class TestProcessesAndFilesystem(unittest.TestCase):
    def test_no_shell_and_no_command_strings(self):
        bad = []
        for rel, _, call in _calls():
            name = _dotted(call.func)
            if name in ("os.system", "os.popen", "os.spawnl", "os.spawnlp", "commands.getoutput"):
                bad.append(f"{_where(rel, call)} {name}")
            shell = _kw(call, "shell")
            if isinstance(shell, ast.Constant) and shell.value:
                bad.append(f"{_where(rel, call)} shell is on")
            if name.startswith("subprocess.") and call.args and isinstance(
                    call.args[0], (ast.Constant, ast.JoinedStr, ast.BinOp)):
                bad.append(f"{_where(rel, call)} {name} with a command string")
        self.assertEqual(bad, [])

    def test_no_symlinks_or_tzset(self):
        bad = [f"{_where(rel, c)} {_dotted(c.func)}" for rel, _, c in _calls()
               if _dotted(c.func) in ("os.symlink", "os.link", "time.tzset")
               or _dotted(c.func).endswith((".symlink_to", ".hardlink_to"))]
        self.assertEqual(bad, [])

    def test_rename_is_os_replace(self):
        """os.rename / Path.rename raise on Windows when the target exists; os.replace
        overwrites atomically everywhere."""
        bad = [_where(rel, c) for rel, _, c in _calls()
               if _dotted(c.func) == "os.rename"
               or (isinstance(c.func, ast.Attribute) and c.func.attr == "rename"
                   and _dotted(c.func) not in ("os.rename",) and len(c.args) == 1)]
        self.assertEqual(bad, [])

    def test_file_closed_before_rename_or_delete(self):
        """Windows locks open files: renaming or deleting the path inside its own `with`
        block works on Linux and fails on Windows."""
        movers = {"os.replace", "os.rename", "os.remove", "os.unlink", "shutil.move"}
        bad = []
        for path in _py_files():
            rel = os.path.relpath(path, ROOT)
            for node in ast.walk(_parse(path)):
                if not isinstance(node, ast.With):
                    continue
                opened = [ast.dump(i.context_expr.args[0]) for i in node.items
                          if isinstance(i.context_expr, ast.Call) and _dotted(i.context_expr.func) == "open"
                          and i.context_expr.args]
                if not opened:
                    continue
                for inner in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if (isinstance(inner, ast.Call) and _dotted(inner.func) in movers and inner.args
                            and ast.dump(inner.args[0]) in opened):
                        bad.append(_where(rel, inner))
        self.assertEqual(bad, [])

    def test_csv_writes_pass_newline(self):
        """Without newline="" the csv module's \\r\\n becomes \\r\\r\\n on Windows: blank rows."""
        bad = []
        for path in _py_files():
            rel = os.path.relpath(path, ROOT)
            for node in ast.walk(_parse(path)):
                if not isinstance(node, ast.With):
                    continue
                handles = {}
                for item in node.items:
                    call = item.context_expr
                    if (isinstance(call, ast.Call) and _dotted(call.func) == "open"
                            and isinstance(item.optional_vars, ast.Name)):
                        handles[item.optional_vars.id] = call
                for inner in ast.walk(ast.Module(body=node.body, type_ignores=[])):
                    if (isinstance(inner, ast.Call) and _dotted(inner.func) in ("csv.writer", "csv.DictWriter")
                            and inner.args and isinstance(inner.args[0], ast.Name)
                            and inner.args[0].id in handles):
                        nl = _kw(handles[inner.args[0].id], "newline")
                        if not (isinstance(nl, ast.Constant) and nl.value == ""):
                            bad.append(_where(rel, inner))
        self.assertEqual(bad, [])

    def test_paths_are_joined_not_concatenated(self):
        """"a" + "/" + "b" and os.path.join(ROOT, "data/jobs.db") hardcode one separator."""
        bad = []
        for path in _py_files():
            rel = os.path.relpath(path, ROOT)
            for node in ast.walk(_parse(path)):
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                    for side in (node.left, node.right):
                        if isinstance(side, ast.Constant) and side.value in ("/", "\\", "\\\\"):
                            bad.append(f"{_where(rel, node)} + {side.value!r}")
                if isinstance(node, ast.Call) and _dotted(node.func) == "os.path.join":
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and (
                                "/" in arg.value or "\\" in arg.value):
                            bad.append(f"{_where(rel, node)} os.path.join(..., {arg.value!r})")
        self.assertEqual(bad, [])


class TestTimeIsUtc(unittest.TestCase):
    def test_no_naive_now(self):
        """datetime.now() and utcnow() are naive: stored, they compare wrongly across
        machines in different zones (AGENTS.md: UTC in storage)."""
        bad = []
        for rel, _, call in _calls():
            name = _dotted(call.func)
            if name.endswith("datetime.utcnow") or name.endswith("datetime.utcfromtimestamp"):
                bad.append(f"{_where(rel, call)} {name}")
            if name.endswith(("datetime.now", "datetime.fromtimestamp")) and not (
                    _kw(call, "tz") or len(call.args) >= (1 if name.endswith("now") else 2)):
                bad.append(f"{_where(rel, call)} {name} without tz")
        self.assertEqual(bad, [])


class TestPython39(unittest.TestCase):
    """ast.parse(feature_version=(3, 9)) is best effort: it misses runtime features that
    parse fine but crash on 3.9."""

    NEWER_IMPORTS = {"tomllib", "zoneinfo._tzpath"}
    NEWER_NAMES = {("datetime", "UTC"), ("typing", "Self"), ("typing", "TypeAlias"),
                   ("typing", "ParamSpec"), ("typing", "Concatenate"), ("typing", "TypeGuard"),
                   ("typing", "Never"), ("typing", "LiteralString"), ("typing", "override"),
                   ("itertools", "pairwise"), ("itertools", "batched")}

    def test_the_syntax_check_covers_the_code_that_runs(self):
        files = {os.path.relpath(p, ROOT) for p in _py_files()}
        self.assertIn("launch.py", files)
        self.assertIn(os.path.join("backend", "app.py"), files)
        self.assertTrue(any(f.startswith(os.path.join("backend", "adapters")) for f in files))
        for p in _py_files():
            with open(p, encoding="utf-8") as f:
                ast.parse(f.read(), filename=p, feature_version=(3, 9))

    def test_no_runtime_310_features(self):
        bad = []
        for path in _py_files():
            rel = os.path.relpath(path, ROOT)
            tree = _parse(path)
            future = any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                         and any(a.name == "annotations" for a in n.names) for n in tree.body)
            uses_fastapi = any(isinstance(n, (ast.Import, ast.ImportFrom)) and any(
                (getattr(n, "module", "") or "").startswith(m) or any(a.name.startswith(m) for a in n.names)
                for m in ("fastapi", "pydantic")) for n in ast.walk(tree))
            for node in ast.walk(tree):
                if hasattr(ast, "Match") and isinstance(node, ast.Match):
                    bad.append(f"{_where(rel, node)} match")
                if hasattr(ast, "TryStar") and isinstance(node, ast.TryStar):
                    bad.append(f"{_where(rel, node)} except*")
                if isinstance(node, ast.Call) and _dotted(node.func) == "zip" and _kw(node, "strict"):
                    bad.append(f"{_where(rel, node)} zip(strict=)")
                if isinstance(node, ast.Import):
                    bad += [f"{_where(rel, node)} import {a.name}" for a in node.names if a.name in self.NEWER_IMPORTS]
                if isinstance(node, ast.ImportFrom):
                    bad += [f"{_where(rel, node)} from {node.module} import {a.name}" for a in node.names
                            if (node.module, a.name) in self.NEWER_NAMES]
                if isinstance(node, ast.Attribute) and _dotted(node) == "datetime.UTC":
                    bad.append(f"{_where(rel, node)} datetime.UTC")
                annotations = []
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    annotations += [a.annotation for a in node.args.args + node.args.kwonlyargs
                                    + node.args.posonlyargs if a.annotation] + [node.returns]
                if isinstance(node, ast.AnnAssign):
                    annotations.append(node.annotation)
                for ann in filter(None, annotations):
                    if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(ann)):
                        # FastAPI/pydantic evaluate annotations even under the future import
                        if uses_fastapi or not future:
                            bad.append(f"{_where(rel, ann)} X | Y annotation")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
