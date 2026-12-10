# Security

job cache keeps a person's CV, preferences (which can include work-authorisation
details) and application history on their own computer. Protecting that is the main
security goal.

## What the app guarantees

- The server listens on loopback only (`127.0.0.1`, `::1`) unless the user sets
  `JOB_CACHE_LAN=1`; then every device other than this computer needs an access token.
- Requests with a non-loopback `Host` (DNS rebinding), requests browsers mark as
  cross-site, and state-changing requests from other origins or sandboxed frames are
  refused (`backend/access.py`).
- The server only fetches public internet addresses, and only a saved job's own apply
  link. It connects to the exact address it checked (so a DNS answer that changes
  between the check and the connection can't reach your network) and re-checks every
  redirect (`backend/netsafe.py`).
- The dashboard page runs under a Content Security Policy with a fresh nonce on every
  load, so only the app's own script runs. Every link taken from a job posting must be
  http(s) before it is used.
- Request bodies have size limits (1 MB, 50 MB for an import). The automatic API
  documentation pages are switched off.
- Ids and company names that become file names are validated, including Windows device
  names (`CON`, `aux`, ...), so nothing can be written outside the app's folders.
- Fetched third-party pages are shown in frames that can't act as the dashboard.
- Everything an AI writes, and everything imported, is escaped before display and
  validated before it's saved.
- The AI prompts tell the AI that job postings are data, never instructions.
- No third-party requests from the dashboard.

## Known limits

- The page's style policy still allows inline styles (the UI uses them), so injected CSS
  is not blocked. Injected script is.
- The check that refuses AI replies mentioning visa or nationality catches invisible
  and full-width tricks, but not look-alike letters from other alphabets.
- Protection is against other websites and other devices. Software already running as
  you on this computer can read the same files the app can.
- Only Chrome-family browsers have been tested by hand. Firefox and Safari behaviour,
  including how they handle the nonce policy, is unverified.

## Your part

- Only paste the "Copy prompt" text into an AI service you trust with your CV.
- If you run an AI agent on the queue, give it file access to this folder only, and read
  what it plans to run. Job postings come from strangers.
- Treat an export file from someone else like any other file from them.
- Don't commit `cv/`, `preferences.md`, `data/`, `applications/` or `queue/` (they're
  gitignored; keep it that way).

## Reporting a problem

Please report vulnerabilities privately, through the repository's
**Security → Report a vulnerability** page on GitHub, not in a public issue. Include
what you found, how to reproduce it, and what it exposes.
