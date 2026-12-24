# Changelog

All notable changes to job cache are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased] / 0.1.0

The first public release.

### What it does
- Harvests postings from free, keyless job boards (single-company Greenhouse, Lever,
  Ashby, SmartRecruiters, Workable and Workday boards, plus Remotive, Arbeitnow, Jobicy,
  Himalayas and RemoteOK) for any profession and region you choose.
- Ranks them against the skills in your own CV and learns your taste from what you star,
  queue and dismiss.
- Helps you apply with whichever AI you use: your own API key or a local model built in
  (Write with AI: OpenAI, Anthropic, Gemini, Mistral, OpenRouter, Groq, Ollama, LM Studio),
  an agent that reads files, or any chat app through Copy prompt / Paste reply. No
  subscription required.
- Tracks applications (Applied, Interviewing, Offers, Closed) with CSV export, and an
  optional browser companion that marks a job applied when you submit.
- Runs on Windows, macOS and Linux with one launcher per system.

### Security
- The dashboard page only runs its own scripts (per-load nonce Content Security Policy);
  every other response forbids loading anything.
- Request bodies have size limits, and the automatic API documentation pages are off.
- Fetching a job's link connects to the exact public address that was checked, and every
  redirect is checked again.
- Imports are validated field by field; a hostile or malformed export is refused instead
  of being half-saved.
- The CSV export neutralises cells a spreadsheet would treat as formulas.
- The phone (LAN) access token is no longer left in the address bar, and a damaged token
  file is replaced.
- Dependencies updated to versions without known issues that affect the app.

### Performance
- Faster harvests and quicker clicks on large job databases (fewer disk syncs, one write
  per harvest, leaner indexes, faster imports).

### Reliability
- A board that lists a posting job cache can't read no longer closes still-open jobs.
- Damaged data files fall back to safe defaults instead of breaking the dashboard.
- The dashboard says when it can't reach job cache, and again when it's back.
- Better phone layout for the apply workspace, and keyboard focus stays inside dialogs.
