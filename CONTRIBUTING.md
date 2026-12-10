# Contributing to job cache

Thanks for helping. job cache is a small, local tool, and contributions of every size are
welcome: a new job source, a fix, better wording, support for a field or country it handles
badly.

## Before you start

- Read [AGENTS.md](AGENTS.md). It's the rulebook for people and AI coding agents alike. The
  two rules that override everything: it must run the same on **Windows, macOS and Linux**,
  and it must work with **any AI**, never one particular assistant.
- Never commit personal data: your CV, `preferences.md`, `data/`, `applications/`, `queue/`
  or an export file. They're gitignored; keep it that way. Put your own name, nationality or
  employer in `data/private-terms.txt` and the test suite will catch them if they slip into a
  shared file.
- Security problems: please report them privately (see [SECURITY.md](SECURITY.md)), not in
  an issue.

## Making a change

1. Fork, then branch: `feature/...`, `fix/...` or `perf/...`.
2. Write a test first when you fix a bug, then look for the same pattern elsewhere and fix
   it there too ("fix the class, not the instance").
3. Run the suite from the repo root, inside `.venv`:
   ```bash
   python -m unittest discover -s backend/tests -t backend
   ```
   Tests never touch the network or your real data.
4. Keep commits to one logical change, with a subject that says what changed for the user
   and a body that says why.
5. Open a pull request. CI runs the tests on Linux, Windows and macOS.

## Good first contributions

- A job board for a field or country that's thin today (healthcare, education, the
  creative industries, non-European countries). One module in `backend/adapters/` with a
  `parse()` that tests can call on a saved fixture; see AGENTS.md.
- Employers for `companies.yaml` outside tech.
- Translations of the prompts' defaults or UI copy.
