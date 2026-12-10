---
description: Install and launch job cache on this machine (any AI agent can follow this)
---

Install and run job cache on this computer, end to end:

1. Check Python 3.9+ is installed (`python3 --version`, or `py -3 --version` on Windows).
   If it's missing, tell the user to install it from https://www.python.org/downloads/ and stop.
2. From the repo root, start it:
   - macOS / Linux: `./run.sh`
   - Windows: `run.bat` (cmd or double-click) or `.\run.ps1` (PowerShell)
   This creates `.venv`, installs the pinned dependencies, harvests jobs on the first run and
   opens the dashboard at http://localhost:8000.
3. If port 8000 is busy, set `PORT` first: `PORT=8080 ./run.sh`, PowerShell
   `$env:PORT=8080; .\run.ps1`, cmd `set PORT=8080 && run.bat`.
4. Tell the user: fill in the welcome form, pick fields and locations in Profile → Search
   preferences, queue jobs, then generate materials with their AI (prompts/apply.md, or Copy
   prompt / Paste reply on a job). No API key is needed.

If it fails, run the install step alone (`./install.sh` or `install.bat`) to see the error.
