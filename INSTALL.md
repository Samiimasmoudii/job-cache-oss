# Install job cache

One command, no API keys, no paid services. Requires **Python 3.9+**
([python.org](https://www.python.org/downloads/); on Debian/Ubuntu also `python3-venv`).

## For a person

| System | Command |
|---|---|
| macOS / Linux | `./run.sh` |
| Windows (cmd or double-click) | `run.bat` |
| Windows PowerShell | `.\run.ps1` (if scripts are blocked: `powershell -ExecutionPolicy Bypass -File run.ps1`, or just use `run.bat`) |

The first run creates `.venv`, installs the dependencies, harvests jobs and opens
<http://localhost:8000>. To only install: `./install.sh` or `install.bat`.

Port busy? `PORT=8080 ./run.sh` · PowerShell `$env:PORT=8080; .\run.ps1` ·
cmd `set PORT=8080 && run.bat`.

## For an AI agent

Follow [`.claude/commands/setup.md`](.claude/commands/setup.md) (Claude Code: `/setup`).
It's plain steps any agent can run.

## What gets installed

A local virtual environment (`.venv/`) with the exact versions pinned in
`requirements.txt`: `fastapi`, `uvicorn`, `PyYAML` (and their dependencies). Nothing
global, nothing in the cloud, no credentials. A `.venv` copied from another operating
system is detected, moved aside and rebuilt.

## Daily use

1. Start it (table above).
2. **Queue for AI** on jobs you like.
3. Have your AI write the materials: **Settings → Your AI** with an API key or a local model
   (then **Write with AI**), an agent in this folder ("follow prompts/apply.md", or `/apply`
   in Claude Code), or **Copy prompt / Paste reply** with any chat AI.
4. Review, apply, **Mark as applied**.
