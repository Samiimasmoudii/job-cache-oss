"""job cache launcher, identical on Windows, macOS and Linux.

    python launch.py            install if needed, harvest on first run, start the dashboard
    python launch.py install    only create .venv and install the dependencies

run.sh / install.sh (macOS, Linux, Git Bash) and run.bat / run.ps1 / install.bat
(Windows) only find a Python and call this file, so the behaviour is the same
everywhere. Standard library only: it runs before the dependencies exist.

Settings come from environment variables: PORT (default 8000), JOB_CACHE_LAN=1
to allow phones on your network (see backend/serve.py), JOB_CACHE_NO_BROWSER=1
to not open a browser tab.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import venv
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(ROOT, ".venv")
REQUIREMENTS = os.path.join(ROOT, "requirements.txt")
DB_PATH = os.path.join(ROOT, "data", "jobs.db")
MIN_PY = (3, 9)


def venv_python() -> str:
    if os.name == "nt":
        return os.path.join(VENV, "Scripts", "python.exe")
    return os.path.join(VENV, "bin", "python")


def _works(python: str) -> bool:
    try:
        return subprocess.run([python, "-c", "import sys"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_venv() -> str:
    """Create .venv if it's missing. A .venv made on another OS (copied from a
    Windows machine to a Mac, say) can't run here: it's set aside, not deleted,
    and a fresh one is made."""
    py = venv_python()
    if os.path.isdir(VENV) and not _works(py):
        aside = f"{VENV}.other-os-{int(time.time())}"
        print(f"The existing .venv can't run on this system (made on another OS?). Moving it to {aside}")
        os.replace(VENV, aside)  # portable; aside is a fresh name
    if not os.path.isdir(VENV):
        print("Creating the virtual environment (.venv)...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    return py


def install(py: str) -> None:
    marker = os.path.join(VENV, ".requirements-installed")
    try:
        with open(REQUIREMENTS, encoding="utf-8") as f:
            wanted = f.read()
    except OSError:
        wanted = ""
    try:
        with open(marker, encoding="utf-8") as f:
            if f.read() == wanted:
                return  # already installed for this requirements.txt
    except OSError:
        pass
    print("Installing dependencies (one time)...")
    subprocess.run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", REQUIREMENTS], check=True)
    with open(marker, "w", encoding="utf-8") as f:
        f.write(wanted)


def first_harvest(py: str) -> None:
    if os.path.exists(DB_PATH):
        return
    print("First run: harvesting jobs from free public job boards (a minute or two)...")
    res = subprocess.run([py, os.path.join("backend", "harvester.py")], cwd=ROOT)
    if res.returncode != 0:
        print("The harvest had problems; you can retry from the dashboard.")


def serve(py: str) -> int:
    port = os.environ.get("PORT", "8000")
    url = f"http://localhost:{port}"
    if not os.environ.get("JOB_CACHE_NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Dashboard: {url}  (Ctrl+C to stop)")
    try:
        return subprocess.run([py, "serve.py"], cwd=os.path.join(ROOT, "backend")).returncode
    except KeyboardInterrupt:
        return 0


def main(argv) -> int:
    if sys.version_info < MIN_PY:
        print(f"job cache needs Python {MIN_PY[0]}.{MIN_PY[1]} or newer; this is {sys.version.split()[0]}.")
        return 1
    os.chdir(ROOT)
    py = ensure_venv()
    install(py)
    if argv[:1] == ["install"]:
        print("Dependencies installed. Start the app with run.sh (macOS/Linux) or run.bat (Windows).")
        return 0
    first_harvest(py)
    return serve(py)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
