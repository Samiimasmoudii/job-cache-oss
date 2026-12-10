#!/usr/bin/env sh
# macOS / Linux / Git Bash: install only (create .venv, install dependencies).
cd "$(dirname "$0")" || exit 1
exec ./run.sh install
