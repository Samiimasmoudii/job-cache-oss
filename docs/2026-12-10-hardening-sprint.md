# Hardening sprint

Status: done 2026-12-10 22:30 CET (started 21:25). Integration branch:
`fix/hardening-sprint`, 301 tests passing. Nothing is pushed. Decisions and evidence:
[2026-12-10-hardening-decisions.md](2026-12-10-hardening-decisions.md). Still open: light-theme
accent contrast (owner's call), Firefox/Safari checks, a `{"jobs": null}` board payload is
treated as an empty board.

Goal: close the open security items from the technical review, then make the backend,
database and UI do less work for the same result, with less code.

## Ground rules (from AGENTS.md, repeated because they decide merges)

- Same behaviour on Windows, macOS, Linux. Stdlib first, Python 3.9 syntax.
- Fix the class, not the instance: a failing test first, then search for every place with
  the same construct, then measure before and after.
- Every change ships with tests. Tests never touch the network or the real `data/jobs.db`.
- Less code is a feature. A change that adds more lines than it removes needs a sentence
  of justification in its commit body.
- One logical change per commit, imperative subject, body says why.
- Nobody pushes. Each agent works on its own branch in its own worktree.

## Issues

### Security (owners: `sec-backend`, `sec-frontend`, later `red-team`)

| ID | Issue | Evidence |
|---|---|---|
| SEC-1 | Frontend has no scheme guard: a non-http(s) `apply_url` reaches `href` and `window.open` (`app.js` ~310, 635, 1602). Harvest and import filter it, but a row already in the DB, or any future adapter, bypasses that. | technical review #1 |
| SEC-2 | `netsafe` resolves a host, then `urlopen` resolves it again. Connect to the address that was checked. | technical review #7 |
| SEC-3 | Path-from-id helpers do not all call `queue_io.is_safe_id` (`read_materials`, `_find_company_dir` callers). Sweep every helper that joins an id into a path. | technical review #9 |
| SEC-4 | Only `frame-ancestors 'none'` is sent. Add a strict CSP for `/` (the page inlines its JS, so this needs a nonce or hash) and sane headers on API responses. | technical review #8 |
| SEC-5 | 53 `innerHTML` sinks, with escaping enforced by habit only. Enforce it by a repo test (cheaper than a rewrite) or a tiny helper, whichever is less code. | technical review #11 |
| SEC-6 | Request and upload size limits (import, pasted AI replies, JSON bodies), access-token handling (cookie flags, comparison, file creation), failed-token behaviour. | new |
| SEC-7 | Dependency audit: `fastapi==0.115.0` pins an old Starlette. Check known advisories, bump only to versions that ship wheels for every OS and Python 3.9+. | new |
| SEC-8 | Red-team the merged result with a live server, hostile exports, hostile AI replies, hostile postings. Overtime: repeat until a full pass finds nothing. | new |

### Performance and database (owners: `perf-db`, `perf-ux`)

| ID | Issue |
|---|---|
| PERF-1 | Measure every read and write path against a synthetic 20,000-job DB. Decide, with numbers: connection reuse, PRAGMAs (`synchronous`, `busy_timeout`, `cache_size`), indexes (`EXPLAIN QUERY PLAN`), one transaction per batch instead of a commit per row, no `SELECT *` of large `description` columns in list queries. |
| PERF-2 | Harvest and re-score write paths: batch writes, skip unchanged rows, one transaction. |
| PERF-3 | Learned model (`learn.py`): how often is `model.json` read, trained, written? Cache and invalidate. |
| UX-1 | Polling: `refreshCounts` every 15 s, `pollCompanion`, 4 s queue poll, 10 min update check. Pause when the tab is hidden, back off when idle, make the server answer cheaply (ETag or a counts-only endpoint). |
| UX-2 | List payload and rendering: page size, debounced search, no full re-render for a count change. |
| UX-3 | UX audit with a real browser at 375, 1024 and 1440 px, both themes, 700 px tall: first run, empty states, errors, loading, keyboard. Decisions in a doc, then only the small fixes. |

### Optimisers (phase 2, after the branches merge, to avoid merge fights)

| ID | Issue |
|---|---|
| OPT-1 | Delete dead code and duplicated logic in `app.py`, `app.js`, `queue_io.py`, `db.py`. Report net lines removed. |
| OPT-2 | Move import logic out of `app.py` only if it removes code or a duplicate, not for tidiness. |

### QA (owner: `qa`)

| ID | Issue |
|---|---|
| QA-1 | Tests for every fix above, a repo-rule test per rule that matters, a cross-platform audit (paths, encodings, `shell=True`, symlinks, case-insensitivity). |

## Decision log

Agents append one line per decision to `docs/2026-12-10-hardening-decisions.md` on their own
branch: the decision, the numbers or evidence, the alternative rejected. The lead merges them.
