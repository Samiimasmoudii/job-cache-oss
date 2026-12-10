# Hardening sprint decisions (2026-12-10)

One line per decision: the decision, the evidence, the alternative rejected. Agents append
on their own branch; the lead merges.

## perf-ux (UX-1, UX-2, UX-3)

Test setup: a synthetic DB of 3,000 jobs (3.6 KB description each; 385 pass the feed bar,
749 at every level), the app served from the worktree, headless Chromium. Request counts come
from a counting middleware over 5 virtual minutes with the Jobs page open.

### UX-1 polling

- **Every interval skips a hidden tab; the counts poll catches up when the tab is shown.**
  Before: 8 req/min forever (`/api/stats` + `/api/companion/recent` every 15 s), plus
  15 req/min on `/api/questions` while an answer is pending, hidden or not. Measured over 5
  min with the tab visible: 40 poll requests before, 20 after. Hidden: 0. Without the Page
  Visibility API, `document.hidden` is undefined and polling carries on as before.
  A repo-rule test checks that every `setInterval` callback tests `document.hidden`.
- **Back off to once a minute after a minute with no change** in counts or companion marks.
  A visible but idle tab settles at 2 req/min. Any change goes back to 15 s.
- **The 4 s queue poll already stopped at pending == 0**, so it needed no change there. It did
  re-render the Q&A thread and jump it to the bottom every 4 s. It now re-renders only when
  the answer list changed.
- **No ETag and no counts-only endpoint.** `/api/stats` is already counts only: 81 bytes and
  8 ms on the 3,000-job DB. Either option would add code and save nothing.
- The 10 min update check is unchanged apart from the hidden-tab skip. The server caches
  `/api/version` anyway.

### UX-2 list payload and rendering

- `/api/jobs?level=suitable`: 2.1 MB in 45 ms for 385 jobs; `level=all`: 3.2 MB for 749
  jobs. The full `description` is 88% of each row (3,610 of about 4,100 bytes).
- **Search: cache the lowercased haystack per job instead of debouncing.** Each keystroke
  filtered the list three times: for the feed, the total count and the city counts. Each
  pass rebuilt title + company + description in lower case for every job. With 749 jobs that
  took 3.9 ms per keystroke before and 0.3 ms after (2.3 ms on the first keystroke), measured
  in node. A debounce would add code to save under a millisecond.
- **Page size is fine as it is.** The feed renders 5 cards first, then 24 more per scroll
  through an IntersectionObserver. The Jobs page has about 1,400 elements with 5 cards
  showing.
- **Not changed, owner decision:** the list ships full descriptions because client-side
  search and the card blurb both use them. Sending a 200-character `blurb` and searching
  with the existing server-side `q=` parameter would cut the payload about 8x. That changes
  the API, and it is perf-db's area.
- **Not changed, owner decision:** gzip (`GZipMiddleware`, 2 lines) shrinks the 3.2 MB
  synthetic list to 428 KB. That synthetic text compresses unusually well; real postings
  would come out about 4 to 5x smaller. It matters only for the phone-over-LAN opt-in. It
  touches response headers, so sec-backend should decide.
- **Not changed:** the infinite scroll re-renders every visible card plus the sidebar and
  tabs on each page it adds (`renderJobsFeed`). Each search keystroke also rebuilds the
  sidebar `innerHTML`, including the search box itself, which is why `oninput` refocuses the
  box afterwards. Appending only the new cards, and updating only the counts in the sidebar,
  would remove that work. It is a medium-sized refactor of code sec-frontend is editing, so
  it is left for OPT-1.
- `refreshCounts` no longer re-renders the nav when `/api/stats` returns the same numbers.

### UX-3 audit (screenshots in the perf-ux scratchpad, `shots/<page>-<theme>-<w>x<h>.png`)

Fixed (small, less or equal code):
- The sidebar "Search or jump to…" trigger had an empty icon slot (no `data-ico`). On phones
  and in the compact sidebar the label is hidden, so it showed as a blank pill. A compact-mode
  rule also hid the icon. Both fixed.
- At 375 px the Applications page kept its 7fr/3fr split, so the insights column was about
  70 px wide with one word per line. At 1024 px its tiles were clipped at the right edge.
  Below 1180 px the insights now stack under the companies.
- Removed dead CSS: `.btn-lg`, `.nav-sec`, `.jf-avatar-img` (−5 lines).

Found, not fixed (design decisions):
- **Light-theme contrast fails WCAG AA.** White on `--accent` `#e0801f` (primary buttons such
  as "Queue for AI") is 2.89:1. Accent text on the page background (links, score numbers) is
  2.54:1, and `--faint` on the surface is 3.3:1. The dark theme passes: ink on accent 9.4:1,
  faint on bg 4.3:1. The smallest fix is to darken the light accent to about `#b8620f`
  (4.38:1 with white). That changes the brand colour, so the owner decides.
- **Queue at 375×700 and 1024×700:** the Q&A panel takes about 60% of the height, so only
  one queued job is visible and the "No questions yet" text is cut off. Option: collapse
  Q&A behind its existing header button on short screens.
- **Applications on phones:** with the panels stacked, the insights now sit below every
  company card. That is readable, but far down the page.
- **The ⌘K hint shows on Windows and Linux.** The shortcut also accepts Ctrl, but the
  label always says ⌘.
- **Errors:** a failed page load shows "Something failed to load" and the bare HTTP status
  ("500"), with a Reload button. Background polls fail silently, so a stopped server or an
  offline phone is not shown until the next click. A small "offline" badge driven by the
  counts poll would cover both cases.
- **The Q&A empty state names "Claude Code: /answer"** next to the generic instruction. It
  passes `test_ui_never_requires_claude`, but Rule 2 prefers "your AI".
- Already fine: first run opens the welcome form at every size; `prefers-reduced-motion` is
  honoured globally; `:focus-visible` outlines use the accent colour; and the Jobs, Overview
  and Profile pages fit at 375 px with no horizontal scroll.
- Not covered (no time): keyboard tab order inside modals, the command palette, Settings.

- SEC-3 (sec-backend): `queue_io.is_safe_id` is the single gate for every id-to-path helper and now also rejects Windows device names (aux, con, nul, com1-9, lpt1-9); `slugify` caps at 80 chars and suffixes device names. Evidence: 6 unguarded sites before (`_find_company_dir` -> `read_materials`/`read_materials_structured`, `read_answered_question`, `write_question_pending`, `remove_pending` (basename-only check), `slugify` reserved/unbounded), 0 after; test_hostile_ids covers 20 hostile ids. Rejected: per-call `os.path.realpath` containment checks (more code, misses device names).
- SEC-2 (sec-backend): `netsafe.open_public` pins each connection by replacing `HTTPConnection._create_connection` with a resolve-once-check-all-connect-to-checked-IP function; TLS keeps `server_hostname=host` so SNI and hostname verification are unchanged (live check: example.com 200, wrong.host.badssl.com refused); redirects capped at 5; env proxies disabled. Evidence: rebinding test (public then private answer) connected to the private IP before, never after. Rejected: rewriting the URL to the IP and setting Host by hand (breaks SNI/cert checks) and a third-party adapter (not stdlib).
- SEC-6 (sec-backend): body caps enforced from Content-Length in the access middleware (1 MB, 50 MB for /api/import, 411 without a numeric length) via pure `access.body_limit`; question text 1-5,000 chars; imported cv/preferences/materials must be strings of at most 200,000 chars. Rejected: streaming byte counting in an ASGI wrapper (more code; browsers always send Content-Length).
- SEC-6 (sec-backend): Host parsing is a strict regex (`name[:port]` or `[v6][:port]`); `[::1].evil.com` was parsed as `::1` and allowed (low: browsers can't send that Host). Evidence: 16 odd Host forms tested. Rejected: a list of special cases.
- SEC-6 (sec-backend): access token: 32-byte urlsafe, written to a temp file then `os.replace`; a corrupt or non-string token (previously `{"token": 5}` made every LAN request a 500) is replaced; `?access=` pairing now answers 303 to the same URL without the token and sets the HttpOnly SameSite=Strict cookie; uvicorn `proxy_headers=False`. The compare was already `hmac.compare_digest` on bytes. Rejected: keeping the token in the URL (leaks via history/screenshots).
- SEC-7 (sec-backend): fastapi 0.115.0 -> 0.120.4 with explicit starlette 0.49.3 (was 0.38.6), PyYAML 6.0.2 -> 6.0.3, uvicorn 0.30.6 kept. Evidence: starlette 0.38.6 is in range of CVE-2024-47874 (multipart DoS, fixed 0.40.0; no form endpoints here) and CVE-2025-62727 (Range-header DoS in FileResponse, fixed 0.49.1; reachable, the page is served by StaticFiles); PyYAML 6.0.2 has no Python 3.14 wheel (the dev venv runs 3.14) so it needs a compiler there, 6.0.3 has cp39-cp314 wheels for win/mac x86_64+arm64/linux; full suite passes in a fresh venv with these pins; the one YAML load is `yaml.safe_load`. Rejected: starlette 1.3.1 for CVE-2026-54283 (urlencoded form limits; single source, starlette 1.x drops Python 3.9, the app parses no forms).
- SEC-6 (sec-backend): companion pairing token gets the same treatment as the access token: a corrupt file (`[]`, `{"token": 5}`) crashed every companion call with AttributeError; now it reads as no token and a new one is written atomically. Rejected: leaving it for the companion owner (same class of bug as access.json).

- sec-frontend, SEC-1: one `safeUrl()` (WHATWG `URL()` parse, http/https only, else "") at every data-derived URL sink; evidence: grep found 6 sinks (app.js 310, 635, 1602, 1603, 1629, plus the iframe's "direct" branch), 0 guarded before, 6 after, 16 hostile inputs refused in a Node check; rejected: a scheme regex (misses `java\tscript:` and leading control chars that browsers strip).
- sec-frontend, SEC-4: per-response nonce CSP on "/" (script-src nonce only, no unsafe-inline/eval; frame-src http: https: because the apply workspace frames arbitrary employer sites; style-src keeps 'unsafe-inline' for ~36 style="" attributes) and `default-src 'none'` on every other response; evidence: headless Chromium renders the dashboard with zero CSP violations, 1 inline onclick removed; rejected: script hashes (change on every app.js edit and the inlined JS is ~2,100 lines), COOP same-origin (severs the pop-out window handle and would double-open via the fallback).
- sec-frontend, SEC-5: a repo lint (not a tagged-template helper) that fails when a posting/AI/import text field (title, company, description, notes, question, answer, apply_url, owner_name, ...) is interpolated into an HTML template line outside esc()/safeUrl()/label()/mdLite()/renderAnalysis(), checking every ternary branch and nested ${}; evidence: 549 interpolations / 54 innerHTML sinks, 0 real unescaped fields found, the lint catches a planted `${j.title}` and `${c ? j.company : ""}`, 0 app.js lines changed; rejected: an html`` helper (touches ~470 interpolations, a merge fight with perf-ux) and a full-file whitelist (bigger than the code it guards).
- sec-frontend, task 4 (DOM XSS review): no code change needed; evidence: toast/toastAction, palRow, Q&A bubble, mdLite, renderAnalysis and the companion banner all escape before markup, and a synthetic hostile job (`"><img onerror>`, `</script><svg onload>`, U+2028/2029, `java	script:` link) rendered in headless Chromium on the Applications page as text with 0 live elements; added only a guard that app.js never contains `</script` (it is inlined into the page); rejected: shipping a hostile fixture DB (a seed script in a scratch dir was enough).

synthetic 20,000-job DB (128 MB, 2-8 KB descriptions, 4,000 events, 200 questions).

- perf-db: add `idx_jobs_company` as versioned migration v4 | `mark_closed` did `SCAN jobs` once per company per harvest; 400 companies 4,211 ms -> 24 ms, index build 16 ms once | leaving it, or a composite (company, status) index (company alone already narrows to ~50 rows).
- perf-db: add a plain `idx_jobs_starred` as migration v5 | `/api/stats` (polled every 15 s) counts starred rows; `starred` sits after `description`, so the count read every overflow page: 12.4 ms -> 0.01 ms; training_jobs 40 -> 22 ms; build 15 ms | a partial index `WHERE starred=1`: Python's statement cache reused a plan made for `starred=?`=1 when rebound to 0 and `get_jobs(starred=False)` returned 0 rows (caught by test_store; pinned in test_db_plan).
- perf-db: `PRAGMA synchronous=NORMAL` in db.connect (WAL already on) | real disk (btrfs, NVMe): commit per user action 2.29 -> 0.19 ms; harvest of 100 companies (200 commits) 545 -> 313 ms; corruption-safe under WAL, an app crash loses nothing, a power cut may lose the last commits; same on every OS | keeping FULL (fsync per click buys only power-cut durability for a re-harvestable cache).
- perf-db: no explicit `busy_timeout` | Python's sqlite3 already installs a 5 s busy handler (`timeout=5.0` default) on every connection, on every OS | adding a PRAGMA that duplicates it.
- perf-db: keep one connection per request (current `_conn()` + `finally: close()`), no FastAPI dependency or pool | connect+close with the WAL/synchronous PRAGMAs costs 0.04 ms; schema/migrations run once at startup, not per request | a `Depends` generator or shared connection: more code, and a shared connection across FastAPI's thread pool needs `check_same_thread=False` plus locking.
- perf-db: learned model is already cached in-process with `learn.invalidate()` on every decision path; no change | model.json written only on retrain | caching again.
- perf-db: default `cache_size` and `temp_store` | list/count costs are overflow-page decoding of `description` (data in the OS page cache already), and the only temp B-tree is get_tracked's ORDER BY over a few hundred rows | raising them adds memory with no measured gain.
- perf-db: harvest writes in one transaction (upsert_jobs/mark_closed no longer commit; harvest() commits once) | real disk, NORMAL sync, 20,000 jobs / 400 companies: first harvest 993 -> 500 ms, re-harvest 699 -> 582 ms; fetches already finish before any write, so the write lock is held ~0.5 s and clicks wait on the 5 s busy handler | keeping two commits per company; adding a `commit=` flag (more code for one caller).
- perf-db: not skipping unchanged rows in the harvest upsert | every seen row must update `last_seen` (the feed ages undated postings by it) and SQLite rewrites the whole record on any UPDATE, so a `WHERE` on changed content saves no I/O without moving `last_seen` to its own table | that table split: a schema change too big for this sprint.
- perf-db: drop `idx_jobs_posted_at` (migration v6, removed from `_SCHEMA` so startup does not recreate it) | EXPLAIN: every feed/list/count query uses `idx_jobs_score`; date order is a Python re-sort; re-harvest of 20,000 jobs 627/608 -> 568/566 ms (~7%) | keeping it for `get_jobs(sort="date")`, which no endpoint calls and which returns the same order without it (pinned by a test).
- perf-db: keep `idx_events_ts`, `idx_events_action`, `idx_questions_ts` | events/questions are small (thousands of rows) and inserts are one per click; not measurable | dropping them for no measured gain.
- perf-db: import checks existing ids against one `SELECT id FROM jobs` set instead of a full-row `get_job()` per imported job | 20,000-job export into a 20,000-job DB: existence checks 322-396 ms -> 7-8 ms; added/updated counts, merge and duplicate-id behaviour pinned by a test that passes before and after | `INSERT ... RETURNING`/`changes()` tricks (needs SQLite 3.35, more code).

- RT-1 (red-team-1): pairing redirect kept to one leading slash (`access.pairing_location`): a running LAN server answered `GET //evil.com?access=TOKEN` with `Location: //evil.com`. Low: needs the real token. Rejected: refusing odd paths (a redirect to `/evil.com` on our own server is harmless).
- RT-1 (red-team-1): `?access=` now wins over the cookie and header (`access.given_token`): a phone with a stale cookie got 401 on the fresh link after the token was rotated, so rotating a leaked token locked out phones. Side effect accepted: a junk `?access=` with a good cookie is 401 for that one URL.
- RT-1 (red-team-1): FastAPI `docs_url`/`redoc_url`/`openapi_url` set to None: /docs and /redoc ran jsDelivr scripts on the dashboard's origin (the one holding the CV), /openapi.json mapped every route; nothing in the app uses them. Rejected: self-hosting Swagger assets (more code for no user).
- RT-1 (red-team-1): pasted-reply visa check strips Unicode Cf characters and applies NFKC first (zero-width, word joiner, soft hyphen, full-width all bypassed it). Cross-script homoglyphs (Cyrillic "і" in "vіsa") still pass: this guards against an AI slip, not an adversary, and a confusables table is out of proportion.
- RT-1 (red-team-1): chat prompts defang `<<<POSTING`/`POSTING>>>` inside posting text and collapse title/company/location/apply_url to one line, so a posting can't close its own data fence. The agent path (queue/pending JSON) was already fenced by JSON encoding.
- RT-1 (red-team-1): import keeps first_seen/last_seen and event/question fields only as strings, and catches OverflowError on req_years: lists/dicts and 1e400 caused a 500 after queue/pending files were already written (DB rolled back, disk did not). Rejected: wrapping the whole import in a filesystem transaction (much more code).
- RT-1 (red-team-1): bodyless POSTs keep the 411 rule: the Fetch spec makes every browser send `Content-Length: 0` for a POST with no body, and the dashboard's queue/dismiss/harvest/companion-token calls passed live with that header; only `curl -X POST` without `-d` gets 411, and no doc tells users to do that.
- adapters-fix: board payload tolerance lives once in `adapters/_payload.py` (`jobs_from(payload, key, build)` + `rows()`), which every adapter's `parse` uses: a bad posting (not an object, unreadable, no id, non-text fields) is skipped and lone surrogates replaced so SQLite stores the rest, while a payload of the wrong shape (or missing its postings key) raises `BadPayload` instead of returning `[]`, because `[]` reads as "board lists nothing" and `mark_closed` would close every posting of a single-company board; evidence: 12/12 adapters raised on a wrong-shaped payload or one non-dict item before, 0 after, and a missing-key/`{"error": ...}` payload silently closed every Greenhouse/Lever/Ashby/SmartRecruiters/Workday/Workable job before, now reported with 0 closed; rejected: a try/except wrapper in `fetch_company` (cannot keep the good postings of a board with one bad item) and a tolerant `parse` returning `[]` for a bad top-level payload (indistinguishable from an empty board, so it closes real jobs).
## opt-backend

- opt-backend: memoise `classify_role_family` with `functools.lru_cache(maxsize=1024)` | re-score called it 3x per job (title_family, score_job, reclassify/enrich); now 1 regex pass per job; 20,000 synthetic jobs `reclassify_jobs` 2.82 s -> 2.26 s, DB digest of role_family/seniority/req_years/score/reasons identical before and after; pinned by TestRoleFamilyMemo on 300 jobs | passing `fam` through score_job (changes its signature and 3 call sites, more lines); a larger cache (holds up to 1,024 descriptions, about 4 MB, already enough for the immediate repeats).
- opt-backend: delete `db.pending_question_ids`, `prefs.MIN_SCORE_OPTIONS`/`MAX_AGE_OPTIONS`, `normalize.title_matches_family` (-14 lines) | `git grep` over backend, frontend, companion, prompts, tests and docs finds only the definitions; a script listing every top-level name with no other reference found nothing else outside adapters/ | keeping them "for later" (dead code drifts from the rules it copies).
- opt-backend: one `queue_io.read_json(path) -> dict` replaces six copies of open/json.load/except (app._read_config, prefs._read_json, queue_io.owner_name/read_onboarding, companion._read, access.access_token) (-17 net) | every copy returned {}/None/"" on a missing or corrupt file; the merged one also catches UnicodeDecodeError (some copies did not) and returns {} for a non-object file (app._read_config returned a list, which crashed `cfg["owner_name"] = ...`); read_onboarding still returns None when empty | a shared `utils.py` module (new file, no fewer lines); leaving the harvest stamp and queue task reads (they need their own numeric or field checks).
- opt-backend: remove `GET /api/jobs/{id}/materials` (-7 lines) | no caller in frontend/, companion/, prompts/, .claude/, tests or docs; `GET /api/jobs/{id}` already returns `materials` and `materials_struct`; every other route has a caller (grep of `/api/...` in frontend and companion) | keeping it as a public API (nothing documents it).
- opt-backend, OPT-2: import_all stays in app.py; only its hand-copied 19-name column tuple is replaced by `models.JOB_COLUMNS` + starred/notes (-4 net with two unused imports, FileResponse and defaultdict) | moving the 110-line function to another module moves lines without removing any (it needs _conn, CONFIG_PATH, _clean_imported_row, _safe_text, learn and queue_io, so +imports, net >= 0), and the import/export pair would then live in two files | a new `importer.py` module.
- opt-frontend: `/api/jobs` rows drop `description` and carry `blurb` (whitespace-collapsed first 300 chars); search haystack = title + company + location_raw + blurb + match_reasons; detail/expand still use `/api/jobs/{id}` | 3,000-job synthetic DB: 14.1 MB -> 2.84 MB raw, 1.84 MB -> 292 KB gzip; per-keystroke search stays client-side and instant; sponsorship/score/filters read row fields that are unchanged | server-side search via `q=` (a request per keystroke, debounce + loading state = more code, slower search) and a separate search blob field (the blurb already covers it).
- opt-frontend: shortcut labels read `MOD` = "⌘" when `/Mac|iPhone|iPad|iPod/` matches `navigator.platform || ""`, else "Ctrl " (palette button, shortcuts help, `?` toast, error banner); Q&A empty state, hint and toast say "your AI" without naming one tool | the label showed ⌘ on Windows/Linux; `navigator.platform` exists in every target browser and the `|| ""` guard means a missing value falls back to Ctrl without throwing | `navigator.userAgentData` (Chromium only, needs a fallback anyway) and UA-string parsing.
- opt-frontend: infinite scroll appends each page of cards before the sentinel (re-observing it) instead of redrawing all cards + sidebar; the sidebar is rebuilt only when its HTML (minus the search box tag) changed, and the search box is refocused only if it was replaced | headless Chromium, 3,000-job DB (2,412 in feed), 4 scroll pages 29 -> 125 cards: 21,292 -> 5,664 DOM nodes inserted; 6 search keystrokes: 469 -> 67 sidebar nodes inserted, 44.4 -> 32.7 ms | updating only the count spans in place (more code, every filter group needs its own updater).

## red-team-2 (merged branch)

- RT2: `queue_io.read_json` also catches RecursionError | a data file of `[`*100000 + `]`*100000 made `json.load` raise RecursionError, which the merged reader did not catch: in LAN mode `access.access_token()` raised on every request (dashboard 500, no new token; auth stayed closed), and config/prefs/onboarding/companion reads crashed the same way; now `{}`, and access.json gets a fresh 32-byte token (checked live) | `sys.setrecursionlimit` or a size cap (does not bound nesting depth).
- RT2: `/api/companion/recent` and `/api/companion/undo-dashboard` are same-origin only, like `/token` | both have no companion token (the dashboard calls them) but `access.decide` let any extension origin, and cross-site fetches, reach every `/api/companion/` path: live, `Origin: chrome-extension://abc` read applied companies/titles and reached the undo handler; now 403, the dashboard (same-origin) still 200 | adding the companion token to the dashboard's calls (frontend change, and the page would hold the token in JS).
- RT2: a board that lists a posting we can't read closes nothing that run | `jobs_from` skipped it, so its id was missing from the list `mark_closed` keeps: end to end with a temp DB, a still-listed job with `"location": "London"`, a list title or no id was closed (only non-engaged jobs, so it vanished from the feed); `jobs_from` now returns a `Postings` list with a `skipped` count and the harvester skips `mark_closed` when it is non-zero | raising BadPayload for one bad posting (loses the board's good postings) or keeping the skipped id (unknown when build fails).
- RT2, not changed: `{"jobs": null}` reads as an empty board and closes every non-engaged job | the adapters-fix decision treats a present null like `[]`; a board that is really empty must close them too, so the two can't be told apart | treating null as BadPayload (would never close jobs on boards that answer null when empty).
- RT2, not changed: Cyrillic/Greek look-alikes still pass the pasted-reply visa check | a fix needs a confusables map (hundreds of entries) or a mixed-script word rule that also flags real names; this guards against an AI slip, not an adversary | folding a hand-picked dozen letters (false sense of coverage).
- RT2, not changed: bidi controls (U+202A-202E, U+2066-2069) are kept in saved letters | they are Cf and already stripped for the visa check; in the dashboard they are escaped text and can only reorder what is shown; stripping them on save is one line but changes AI output the user may have meant (Arabic/Hebrew letters) | stripping all Cf on save (removes ZWJ in emoji and scripts that need it).
- RT2, not changed: `style-src 'unsafe-inline'` | a nonce or hash covers `<style>` elements, not `style=""` attributes; the ~36 attributes (many built per render with computed widths) would need `'unsafe-hashes'` plus one hash per distinct value, or a move to classes and CSSOM; scripts are nonce-only, so inline style can't run code | per-attribute hashes (break on every value change).
- RT2, not changed: `GET /api/rescore` is read-only (it returns `{"running": ...}`; re-scoring starts from the POST routes that save the CV/preferences), so there is no state-changing GET to convert; `/api/jobs` runs `_reconcile`, an idempotent status sync, and is same-origin only.
- RT2, not changed: slowloris | 400 half-open header connections held for 6 s+ on a live server, which kept answering in 0.03 s (asyncio, no thread per connection); loopback-only unless `JOB_CACHE_LAN=1` | a header-read timeout (uvicorn has none; would need a custom protocol class).
- ui-fix B1: below the existing 900 px breakpoint, `.split:has(.ws-host)` drops to one column and hides the queue list; the stacked `.ws-body` column is `minmax(0, 1fr)` | 375x700 both themes: list 220 px beside a 95 px workspace -> workspace 60..375, widest child right edge 375, scrollWidth 375; 1440x900 unchanged (list 60..280, ws 280..1440) | stacking the list above the workspace (a 42vh list leaves the workspace ~250 px tall at 700 px; closing the workspace already returns to the list). Browsers without `:has()` never got the 220 px rule either, so they keep the plain stacked `.split`.
- ui-fix B2: `.sp-actions` gets `flex-wrap: wrap` | 375 px: "Save & re-harvest" right edge 443 -> 273 (row ends at 326) | stacking the buttons full width (a redesign).
- ui-fix B3: `.qa-pending` gets `flex-wrap: wrap`; no max-height or collapsed default for the Q&A panel | 375 px: right edge 598 -> 343, scrollWidth 506 -> 251; screenshots show the queue list keeps its own scroll area with 4 cards in view at 375x700 before and after | a max-height or collapsed panel (more code, hides the hint people need on first use).
- ui-fix B4: one `trapFocus(root)` / `releaseFocus()` pair used by `openModal`/`closeModal` and `openPalette`/`closePalette`; Overview picks get `tabindex="0" role="link"` and Enter/Space | Settings: 17/40 Tabs escaped -> 0/40, 0/10 Shift+Tabs; Escape: focus on <body> -> back on #settingsBtn; palette 8/8 Tabs escaped -> 0/8, focus returns to opener; a pick is reached in 14 Tabs and Enter opens it in Jobs | the `inert` attribute on the rest of the page (missing in older Safari/Firefox, needs a fallback anyway) and native <dialog> (would restructure every modal).
- ui-fix B5: a failed counts poll shows a sticky error toast ("Can't reach job cache. Is it still running? Retrying...") until a poll succeeds, then a short "Reconnected" toast; `toast()` gains an optional duration (0 = stays) and returns its element; while offline the poll reports "moved" so it retries every 15 s | server stopped 20 s: toast shown; restarted: gone within 25 s | a new banner element in index.html (new markup + CSS) and pinging a dedicated health endpoint.
- ui-fix B6: the Q&A hint, the pending line and the Overview step give only "follow prompts/answer.md" / "prompts/apply.md"; `test_ui_never_requires_claude` no longer accepts "Claude Code: " as a reason for a line to name Claude | visible "Claude Code" strings on Queue 2 -> 0; the How to use page still lists engines side by side | deleting the How to use engine lists (they show the choice, which Rule 2 wants).
