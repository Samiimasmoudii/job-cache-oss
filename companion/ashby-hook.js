/* job cache companion: runs in Ashby's own page context (manifest "world": "MAIN")
 * so it can see the page's fetch calls, which an isolated content script can't.
 *
 * It reports exactly one thing: a successful ApiSubmitSingleApplicationFormAction
 * (or ApiSubmitApplicationFormAction) response. Page-load queries, consent and
 * survey submits are ignored. It reads no form data and sends nothing anywhere;
 * it only posts a message to content.js in the same page.
 */
(function () {
  "use strict";
  const OP = /[?&]op=ApiSubmit(?:Single)?ApplicationFormAction(?:&|$)/;
  const realFetch = window.fetch;
  if (typeof realFetch !== "function" || realFetch.__jobCacheWrapped) return;

  function report() {
    window.postMessage({ source: "job-cache-companion", type: "ashby-application-submitted" }, window.location.origin);
  }

  const wrapped = function (input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const p = realFetch.apply(this, arguments);
    if (OP.test(url)) {
      p.then((res) => {
        if (!res || !res.ok) return;
        res.clone().json().then((body) => {
          // GraphQL reports failures in a 200 body; only a clean result counts.
          if (body && !(Array.isArray(body.errors) && body.errors.length)) report();
        }).catch(() => {});
      }).catch(() => {});
    }
    return p;
  };
  wrapped.__jobCacheWrapped = true;
  window.fetch = wrapped;
})();
