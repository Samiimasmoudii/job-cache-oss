# job cache companion

An optional browser extension that marks a job as **applied** in your job cache
dashboard when you actually submit the application on the employer's site, so
you don't have to click **Mark as applied** yourself.

The dashboard can't see this on its own. Apply pages load in the Apply
workspace iframe or a pop-out window on the employer's own site, and browsers
stop one site from reading another's requests. The extension runs inside those
pages (including inside the workspace iframe) and tells your local dashboard.

## What it marks, and when

A job is only marked when the extension sees **both** a real submit and the
application system's own confirmation:

| Site | Submit | Confirmation | Result |
|---|---|---|---|
| Lever | click on the form's submit button | `…/thanks` page with "Application submitted!" | marked automatically, with Undo |
| Greenhouse | click on the form's submit button | `…/jobs/<id>/confirmation` with "Thank you for applying." | marked automatically, with Undo |
| Ashby | the `ApiSubmitSingleApplicationFormAction` request succeeds | "…application was successfully submitted…" | marked automatically, with Undo |
| Workable, Recruitee, SmartRecruiters, Workday, Personio, Teamtailor, JOIN, Factorial, BambooHR | click on a submit button in an application form | a "thank you for applying" message (English, French, German, Dutch) | **asks first** |

Things that never count: just opening a page, the requests a page makes while
loading, "Next"/"Continue" steps, search forms, consent or survey submits, or a
confirmation page opened without a submit (that one asks instead). A job that's
already applied, interviewing, offered or rejected is never changed, and a
posting is only handled once per browser session.

After an automatic mark you get **Undo** both on the employer's page and as a
toast in the dashboard. Undo restores the previous status and removes the
"applied" entry from your history.

It reads no form contents. It sends only the page address and which signal it
saw, and only to the dashboard address you configure (localhost).

## Install

You need the dashboard running (`./run.sh`) and its pairing token.

1. Dashboard: open **Settings**, then **Browser companion**, and copy the token.
2. Load the extension from this folder:
   - **Chrome, Edge, Brave** (Windows, macOS, Linux): open `chrome://extensions`
     (`edge://extensions` in Edge), turn on **Developer mode**, click **Load
     unpacked**, and pick this `companion` folder.
   - **Firefox 128+**: open `about:debugging#/runtime/this-firefox`, click **Load
     Temporary Add-on**, and pick `companion/manifest.json`. Temporary add-ons
     are removed when Firefox restarts.
3. Click the extension's toolbar icon to open its settings, paste the token,
   keep the address `http://localhost:8000` (or your `PORT`), and click **Test
   connection**.

Click **New token** in the dashboard to revoke the extension's access; paste
the new token to reconnect.

Not supported: Safari (needs a separate Xcode-built app) and phone browsers
(no extensions).

## How a page is matched to a job

The dashboard compares the posting, not the exact address: Lever company +
posting ID, Greenhouse job ID (including company pages using `?gh_jid=`),
Ashby company + posting ID, Workable code, and so on. So the apply page, its
`/thanks` or `/confirmation` page and the link saved at harvest time all match
the same job. Pages that don't match a saved job are ignored.

For jobs found on Arbeitnow, open the job in the dashboard once before applying:
that's when the dashboard swaps Arbeitnow's page for the employer's real form,
which is what the extension matches against.

## Files

- `manifest.json`: Manifest V3, shared by Chrome and Firefox.
- `detect.js`: the decision rules (pure, no extension APIs).
- `content.js`: watches the page, shows the banner, talks to `background.js`.
- `ashby-hook.js`: runs in Ashby's page context to see its submit request.
- `background.js`: settings, per-tab submit memory, calls to the dashboard.
- `options.html` / `options.js`: the settings page.
- `test/harness.html`: tests for `detect.js`, `content.js` and `ashby-hook.js`.
  Serve the folder (`python -m http.server 8766` inside `companion/`) and open
  `http://127.0.0.1:8766/test/harness.html`. It should say "All 29 passed".
