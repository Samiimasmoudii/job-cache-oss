/* job cache companion: deciding whether this page is a submitted application.
 *
 * Pure logic, no extension APIs, so it can be exercised from a plain test page
 * (companion/test/harness.html). content.js feeds it the page and what it has
 * seen; it answers "auto", "ask" or null.
 *
 * Signals verified on live postings (2026-11):
 *   Lever       form POST, then .../thanks with [data-qa="msg-submit-success"]
 *               "Application submitted!" (the /thanks URL also loads on its own,
 *               so the page alone is not proof).
 *   Greenhouse  .../jobs/<id>/confirmation with "Thank you for applying."
 *   Ashby       POST /api/non-user-graphql?op=ApiSubmitSingleApplicationFormAction,
 *               then "...application was successfully submitted...". Ashby also
 *               sends POSTs on page load and has many other "ApiSubmit*" calls
 *               (texting consent, surveys, availability), which never count.
 */
(function (root) {
  "use strict";

  const SUBMIT_TTL_MS = 10 * 60 * 1000; // a submit only counts for 10 minutes

  // Systems whose confirmation we have checked: auto-mark when both a submit
  // and the confirmation are seen.
  const KNOWN = [
    {
      id: "lever",
      host: /^jobs(\.eu)?\.lever\.co$/,
      confirmed: (loc, doc) => /\/thanks\/?$/.test(loc.pathname) &&
        !!doc.querySelector('[data-qa="msg-submit-success"]'),
    },
    {
      id: "greenhouse",
      host: /(^|\.)greenhouse\.io$/,
      confirmed: (loc, doc, text) => /\/jobs\/\d+\/confirmation\/?$/.test(loc.pathname) &&
        /thank you for applying/i.test(text()),
    },
    {
      id: "ashby",
      host: /^jobs\.ashbyhq\.com$/,
      confirmed: (loc, doc, text) => /application was successfully submitted/i.test(text()),
      network: true, // needs the ApiSubmit...ApplicationFormAction response, not just a click
    },
  ];

  // Other application systems: a generic confirmation after a submit only asks.
  const GENERIC_CONFIRM = new RegExp([
    "thank(?:s| you) for (?:applying|your application)",
    "application (?:has been|was) (?:successfully )?(?:received|submitted|sent)",
    "we(?:'ve| have) received your application",
    "your application (?:is|has been) (?:on its way|complete)",
    "merci (?:pour|de) votre candidature",
    "candidature (?:a (?:bien )?été |bien )?(?:envoyée|reçue|transmise)",
    "vielen dank für (?:ihre|deine) bewerbung",
    "bewerbung (?:ist |wurde )?(?:erfolgreich )?(?:eingegangen|versendet|übermittelt|abgeschickt)",
    "bedankt voor je sollicitatie",
  ].join("|"), "i");

  // Ashby operations that are an application being submitted. Anything else
  // named ApiSubmit* (consent, surveys, availability...) is ignored.
  const ASHBY_SUBMIT_OP = /[?&]op=ApiSubmit(?:Single)?ApplicationFormAction(?:&|$)/;

  const SUBMIT_WORDS = /\b(submit|apply|send(?: my)? application|postuler|envoyer(?: ma candidature)?|bewerben|absenden|bewerbung (?:senden|abschicken)|solliciteer|verstuur)\b/i;

  function knownSystem(hostname) {
    const h = (hostname || "").toLowerCase().replace(/^www\./, "");
    return KNOWN.find((s) => s.host.test(h)) || null;
  }

  // Is this click/submit an attempt to send an application form? A button in
  // a form that looks like an application (has a file upload or an email
  // field), whose role or label says submit/apply. Plain links, "Next" steps,
  // filters and search boxes don't count.
  function isSubmitControl(el) {
    if (!el || !el.closest) return false;
    const ctl = el.closest('button, input[type="submit"], [role="button"]');
    if (!ctl) return false;
    const type = (ctl.getAttribute("type") || "").toLowerCase();
    const label = `${ctl.textContent || ""} ${ctl.value || ""} ${ctl.getAttribute("aria-label") || ""}`;
    if (type !== "submit" && !SUBMIT_WORDS.test(label)) return false;
    if (/\b(next|continue|back|search|filter|weiter|suivant)\b/i.test(label) && !SUBMIT_WORDS.test(label)) return false;
    const scope = ctl.closest("form") || ctl.ownerDocument;
    return looksLikeApplicationForm(scope);
  }

  function looksLikeApplicationForm(scope) {
    if (!scope || !scope.querySelector) return false;
    return !!scope.querySelector('input[type="file"], input[type="email"], input[name*="email" i], input[autocomplete="email"]');
  }

  function isAshbySubmitUrl(url) {
    return ASHBY_SUBMIT_OP.test(String(url || ""));
  }

  /* Decide. `seen` = { submitAt: ms|null, networkAt: ms|null, now: ms }.
   * Returns { mode: "auto"|"ask", signal } or null. */
  function decide(loc, doc, seen) {
    const now = seen.now || Date.now();
    const fresh = (t) => !!t && now - t >= 0 && now - t <= SUBMIT_TTL_MS;
    let cached = null;
    const text = () => (cached !== null ? cached : (cached = (doc.body && doc.body.innerText) || ""));
    const sys = knownSystem(loc.hostname);
    if (sys) {
      if (!sys.confirmed(loc, doc, text)) return null;
      const proven = sys.network ? fresh(seen.networkAt) : (fresh(seen.submitAt) || fresh(seen.networkAt));
      if (proven) return { mode: "auto", signal: `${sys.id}-confirmed` };
      return { mode: "ask", signal: `${sys.id}-confirmation-only` };
    }
    if (fresh(seen.submitAt) && GENERIC_CONFIRM.test(text())) {
      return { mode: "ask", signal: "generic-thank-you" };
    }
    return null;
  }

  root.JobCacheDetect = { decide, isSubmitControl, isAshbySubmitUrl, knownSystem, SUBMIT_TTL_MS };
})(typeof globalThis !== "undefined" ? globalThis : window);
