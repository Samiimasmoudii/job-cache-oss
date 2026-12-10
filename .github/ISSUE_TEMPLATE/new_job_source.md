---
name: New job source
about: Propose (or contribute) an adapter for a job board or applicant tracking system
labels: job source
---

**Board or ATS**
Name and link to its public, keyless API or feed documentation:

**Terms of use**
Link to the terms. job cache only reads public APIs, identifies itself honestly and links
back to the original posting. Sources that need scraping, a login or a paid key are out
of scope.

**Who it helps**
Which professions or regions get more postings from it?

**Checklist for the adapter** (see "Code conventions" in AGENTS.md)
- [ ] One module in `backend/adapters/` exposing `fetch(company) -> List[Job]`.
- [ ] A pure `parse(...)` that builds jobs through `adapters._payload.jobs_from`, so
      unreadable postings are counted, not silently dropped.
- [ ] `fetch` pages through the board until it has **every** posting: single-company
      boards get their missing postings marked closed.
- [ ] Network calls go through `http_util.get_json` / `post_json`.
- [ ] A small synthetic fixture in `backend/tests/fixtures/` (invented companies and
      people, never a real export) and a test that calls `parse` with it. No network in
      tests.
- [ ] Dates stored through `normalize.normalize_posted_at`; ids safe as file names.
- [ ] An example entry for `companies.yaml`.
