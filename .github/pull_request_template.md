## What changes for the user

## Why

## Before every push (from AGENTS.md)

- [ ] Tests pass: `python -m unittest discover -s backend/tests -t backend`.
- [ ] New behaviour has tests, and they never touch the network or the real `data/jobs.db`.
- [ ] No new path built with `/` or `\`, no `open()` without `encoding=`, no `shell=True`.
- [ ] No new bash-only behaviour, or it has a Windows twin.
- [ ] `git diff --ignore-cr-at-eol --stat` matches `git diff --stat` (no line-ending noise).
- [ ] No personal data staged: no CV, preferences, `data/`, `applications/`, `queue/`,
      real names, emails or home-folder paths.
- [ ] Works with any AI: no assistant-specific wording in shared text or UI.
- [ ] UI changes checked at 375, 1024 and 1440 px, both themes, and a 700 px tall window.
