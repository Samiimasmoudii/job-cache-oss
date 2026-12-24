# job cache

**Your job hunt, on your machine, with your AI.**

Looking for a job means checking dozens of career pages, reading hundreds of postings that
don't fit you, and writing nearly the same cover letter again and again. job cache does
the repetitive part for you. It runs on your own computer, free, and it is meant for **any
profession**: software, design, marketing, writing, sales, healthcare, teaching and more.

> **You stay in charge.** job cache finds, ranks and drafts. You read everything and press
> "submit" yourself. It never applies on your behalf, and it doesn't scrape LinkedIn or Indeed.

<p>
  <img src="docs/img/jobs-dark.png" width="49%" alt="The Jobs page in the dark theme: filters on the left, and a list of job cards on the right, each with a match score, tags, and Save, Not for me and Queue for AI buttons">
  <img src="docs/img/jobs-light.png" width="49%" alt="The same Jobs page in the light theme">
</p>

<sub>Screenshots use invented sample data: a made-up applicant, companies and postings.</sub>

## What it does, in plain words

1. **It collects jobs.** When you press *Harvest*, it reads free, public job boards (the
   listings anyone can see in a browser) and keeps a copy on your computer.
2. **It ranks them for you.** You upload your CV (PDF or text) and say where and what kind of work you
   want. Every posting gets a match score from 0 to 100 based on your skills and wishes.
3. **It learns your taste.** When you *Save* a job, *Queue* it, or say *Not for me*, the
   "For you" order slowly adapts to what you actually pick.
4. **It helps you write.** For the jobs you queue, your AI writes a short fit summary and a
   cover letter in your own voice. It can also answer the questions on an application
   form. You review and edit everything.
5. **It keeps track.** A simple tracker follows each application from *Applied* to
   *Interviewing* to *Offer*, and exports to a spreadsheet.

<img src="docs/img/queue-dark.png" width="100%" alt="The Queue page in the dark theme: queued jobs on the left, and an open job showing its AI-written fit summary and cover letter with a Copy letter button">

## What makes it different

- **Everything stays on your computer.** No account, no cloud, nothing to sign up for.
  Your CV, letters and job history never leave your machine unless you export them.
- **No AI subscription or key needed.** Ranking and learning run without any AI. For the
  writing you can use a chat app you already use (ChatGPT, Gemini, Claude, a local model).
  An API key is optional.
- **Works with any AI.** One set of instructions in [`prompts/`](prompts/) works with
  an AI coding agent, a chat window on your phone, or a model running on your laptop.
- **Works on Windows, macOS and Linux.**

## Start it

You need **Python 3.9 or newer** ([python.org](https://www.python.org/downloads/)).
Get the project (**Code → Download ZIP** on GitHub, or `git clone`), open the folder,
then:

| System | Command |
|---|---|
| macOS / Linux | `./run.sh` |
| Windows (cmd, or double-click) | `run.bat` |
| Windows PowerShell | `.\run.ps1` (if scripts are blocked: `powershell -ExecutionPolicy Bypass -File run.ps1`, or just use `run.bat`) |

The first run sets everything up, collects jobs, and opens <http://localhost:8000>. If the
port is busy, set `PORT` first: `PORT=8080 ./run.sh`, PowerShell `$env:PORT=8080; .\run.ps1`,
cmd `set PORT=8080 && run.bat`.

Then:

1. **Fill in the welcome form.** Upload your CV (a PDF works) or paste it, choose where and what kind of work you
   want, and describe how your letters should sound.
2. **Create your writing preferences** (`preferences.md`) with your AI. See
   [Use your own AI](#use-your-own-ai).
3. **Browse Jobs**, sorted "For you". Save, dismiss, or **Queue for AI**.
4. **Write the materials** for queued jobs with your AI, review them, open the application,
   submit it yourself, and click **Mark as applied**.

## Use your own AI

The AI writes three things: your `preferences.md` (once), cover letters with fit notes, and
answers to application-form questions. Any of these works:

- **An API key or a local model, built in:** in **Settings → Your AI**, pick a provider
  (OpenAI, Anthropic, Google Gemini, Mistral, OpenRouter, Groq), paste your key, click
  **Load models** and **Test**. Then **Write with AI** appears on every job, **Write all with
  AI** in the Queue, **Answer with AI** in Q&A, and onboarding can write your
  `preferences.md` too. A local model works the same way with no key: choose **Ollama** or
  **LM Studio** and everything stays on your computer. The key is kept in `data/ai.json` on
  this computer and is never exported.
- **An AI agent that can read files** (Claude Code, Codex, Gemini CLI, Cursor, Aider...):
  open it in this folder and say *"follow prompts/apply.md"* (or `answer.md`, `onboard.md`).
  In Claude Code these are also the `/apply`, `/answer` and `/onboard` commands.
- **Any chat AI**, on a laptop or a phone: on a job, click **Copy prompt**, paste it into
  the chat, then click **Paste reply** to bring the answer back. The reply is checked before
  anything is saved.

Each of these sends your CV and preferences to the AI you chose, so only use one you trust
with them (or a local model).

## Make it fit your field

**Profile → Search preferences** decides what is collected and how it's ranked:

- **Where:** European cities and countries, North America, Latin America, Asia-Pacific,
  Middle East and Africa, remote, or anywhere.
- **Fields:** software, AI and data, design, photo and video, marketing, writing and
  translation, sales, support, product and project, HR, finance, legal, education,
  healthcare, operations, other.
- **Job titles and keywords** to boost, a minimum score, and a maximum posting age.

The match uses the skills listed in your CV (a "Skills", "Tools", "Languages" or "Software"
section), so a translator's "SDL Trados, memoQ" counts just like an engineer's "Python".

### Where the jobs come from

All sources are free and need no key, and each job shows where it came from:

- **Company job boards** on Greenhouse, Lever, Ashby, SmartRecruiters, Workable and Workday,
  listed in [`companies.yaml`](companies.yaml). The starter list is mostly European tech
  companies. Replace it with employers you care about, one line each.
- **Job aggregators:** Remotive, Arbeitnow, Jobicy, Himalayas and RemoteOK.

**Be aware:** free job boards lean towards tech and remote work. If you are a nurse or a
photographer you will see fewer postings at first. Adding employers from your own field to
`companies.yaml` is the best way to get depth. Each board has its own terms of use. job
cache only reads their public data, identifies itself honestly, and links back to the
original posting.

## Everything it can do

- **Jobs:** filter, search, sort by "For you", save, take notes, dismiss.
- **Queue:** jobs waiting for your AI, materials ready for review, and an **Application Q&A**
  where you paste a form question and refer to jobs with `@`.
- **Apply workspace:** your materials with copy buttons beside the application page.
- **Applications:** the tracker, a CSV export, and a few insights.
- **Visa hint:** reads postings for sponsorship statements, including "we can't sponsor".
  It's a hint, not a filter.
- **Browser companion** (optional, [`companion/`](companion/README.md)): marks a job as
  applied when you submit on Lever, Greenhouse or Ashby, with an Undo.
- **Keyboard shortcuts** (`Ctrl+K` or `⌘K` for the command palette, `?` for the list) and
  light and dark themes.

## Your data and privacy

- Your CV, preferences, letters and job history live in `cv/`, `preferences.md`,
  `applications/`, `queue/` and `data/`. These are kept out of git, so they are never
  committed. To move to another computer, use **Settings → Export / Import**.
- The dashboard only answers **your own computer**, and it refuses requests from other
  websites, so a page you visit can't read or change your data.
- To open it on your phone over your home Wi-Fi, opt in with `JOB_CACHE_LAN=1` (PowerShell
  `$env:JOB_CACHE_LAN=1`, cmd `set JOB_CACHE_LAN=1`). It then prints a private link with a
  secret token, and requests without the token are refused.

  <img src="docs/img/jobs-phone.png" width="240" alt="The Jobs page at phone width in the dark theme: a compact icon sidebar, a Filters button and one job card">
- It loads nothing from third-party sites: no web fonts, no logo services, no tracking.
- Imports are checked field by field, so a malformed or hostile file can't half-write your
  data. Still, treat an export from someone else like any file from a stranger.

These protections cover other websites and other devices, not software that is already
running as you on your computer. [SECURITY.md](SECURITY.md) says exactly what is and isn't
covered, and how to report a problem.

## Good to know

- **Early release (0.1.0).** See [CHANGELOG.md](CHANGELOG.md). Only Chrome-family browsers
  have been tested by hand so far; reports from Firefox and Safari are welcome.
- **You're responsible for what you send.** Read every letter and answer before it goes
  anywhere. If an employer asks whether you used AI, answer honestly.
- **Run it for yourself.** It's a personal, local tool. Hosting a public copy would
  redistribute job boards' postings, which several boards' terms forbid.
- **Not affiliated** with any job board, employer or AI provider named here. Their names
  only say what works with what.

## For contributors

```bash
python -m unittest discover -s backend/tests -t backend    # from the repo root, inside .venv
```

The tests run offline against saved fixtures. Please read [AGENTS.md](AGENTS.md) before
changing anything: it is the rulebook for people and AI coding agents alike (runs on
Windows, macOS and Linux; works with any AI; no personal data in the repo). See also
[CONTRIBUTING.md](CONTRIBUTING.md). CI runs the tests on all three systems.

```
backend/        FastAPI app, harvester, ranker, learned model (Python, stdlib-first)
frontend/       plain HTML/CSS/JS dashboard, no build step
prompts/        the AI instructions, one source for every AI
companion/      optional browser extension
companies.yaml  job sources
launch.py       the launcher behind run.sh / run.bat / run.ps1
docs/           design notes
```

## License

[MIT](LICENSE). Third-party material: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
