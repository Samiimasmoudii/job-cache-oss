/* job cache companion: watches an application page (also inside the dashboard's
 * Apply workspace iframe) for "you just submitted" and tells background.js.
 * The decision rules live in detect.js. */
(function () {
  "use strict";
  const D = globalThis.JobCacheDetect;
  if (!D || window.__jobCacheCompanion) return;
  window.__jobCacheCompanion = true;

  const send = (msg) => new Promise((resolve) => {
    try { chrome.runtime.sendMessage(msg, (res) => { void chrome.runtime.lastError; resolve(res); }); }
    catch (e) { resolve(null); } // extension reloaded or removed
  });

  const seen = { submitAt: null, networkAt: null };
  let decided = false;
  let lastHref = location.href;

  // A submit can happen on one page and be confirmed on the next (Lever posts
  // the form, then loads /thanks), so background.js keeps it per tab + frame.
  async function loadSeen() {
    const res = await send({ type: "getSubmit" });
    if (res) { seen.submitAt = res.submitAt || null; seen.networkAt = res.networkAt || null; }
  }
  function noteSubmit(kind) {
    const now = Date.now();
    const prev = kind === "network" ? seen.networkAt : seen.submitAt;
    if (prev && now - prev < 1500) return; // one click fires both "click" and "submit"
    if (kind === "network") seen.networkAt = now; else seen.submitAt = now;
    send({ type: "noteSubmit", kind });
    schedule();
  }

  document.addEventListener("submit", (e) => {
    if (D.isSubmitControl(e.submitter || (e.target && e.target.querySelector && e.target.querySelector('[type="submit"]')))) noteSubmit("click");
  }, true);
  document.addEventListener("click", (e) => { if (D.isSubmitControl(e.target)) noteSubmit("click"); }, true);
  window.addEventListener("message", (e) => {
    if (e.source === window && e.data && e.data.source === "job-cache-companion" &&
        e.data.type === "ashby-application-submitted") noteSubmit("network");
  });

  // Re-check (debounced) whenever the page changes: confirmations are often
  // rendered client-side, with or without a URL change.
  let timer = null;
  function schedule() {
    if (decided) return;
    clearTimeout(timer);
    timer = setTimeout(check, 400);
  }
  async function check() {
    if (decided) return;
    if (location.href !== lastHref) { lastHref = location.href; }
    const verdict = D.decide(location, document, { ...seen, now: Date.now() });
    if (!verdict) return;
    decided = true;
    observer.disconnect();
    const res = await send({ type: "detected", url: location.href, mode: verdict.mode, signal: verdict.signal });
    if (!res || !res.job) return; // not a job you saved, companion not paired, or already handled
    if (res.marked) {
      banner(`Marked as applied in job cache: <b>${esc(res.job.company)}</b>, ${esc(res.job.title)}`,
        [{ label: "Undo", run: async () => {
          const u = await send({ type: "undo", job_id: res.job.id });
          return u && u.ok ? "Undone. Status set back." : "Couldn't undo. Change it in the dashboard.";
        } }]);
    } else if (res.ask) {
      banner(`Did you just apply to <b>${esc(res.job.company)}</b>, ${esc(res.job.title)}?`, [
        { label: "Mark as applied", primary: true, run: async () => {
          const r = await send({ type: "confirm", url: location.href, job_id: res.job.id, signal: verdict.signal });
          return r && r.marked ? "Marked as applied in job cache." : "Couldn't reach job cache. Mark it in the dashboard.";
        } },
        { label: "Not now", run: async () => null },
      ]);
    }
  }

  const observer = new MutationObserver(schedule);
  loadSeen().then(() => {
    observer.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    schedule();
  });
  // Stop watching after 30 minutes on one page: nothing left to confirm.
  setTimeout(() => { decided = true; observer.disconnect(); }, 30 * 60 * 1000);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // Small banner in a shadow root, so the page's CSS can't touch it (or vice versa).
  function banner(html, actions) {
    const host = document.createElement("div");
    host.setAttribute("data-job-cache-companion", "");
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `
      <style>
        .b { position: fixed; z-index: 2147483647; right: 16px; bottom: 16px; max-width: min(420px, calc(100vw - 32px));
             font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; color: #2b2118; background: #fffaf3;
             border: 1px solid #e3d5c3; border-radius: 12px; box-shadow: 0 10px 30px rgba(0,0,0,.18); padding: 12px 14px; }
        .t { margin: 0 0 10px; } .row { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
        button { font: inherit; border-radius: 8px; padding: 6px 12px; border: 1px solid #d9c8b4; background: #fff; color: #2b2118; cursor: pointer; }
        button.p { background: #e07a2f; border-color: #e07a2f; color: #fff; }
        @media (prefers-color-scheme: dark) { .b { background: #2a231d; color: #f3e9dc; border-color: #4a3d31; }
          button { background: #3a3027; color: #f3e9dc; border-color: #5a4a3b; } }
      </style>
      <div class="b" role="status"><p class="t">${html}</p><div class="row"></div></div>`;
    const row = root.querySelector(".row");
    const close = () => host.remove();
    actions.forEach((a) => {
      const btn = document.createElement("button");
      btn.textContent = a.label;
      if (a.primary) btn.className = "p";
      btn.onclick = async () => {
        row.querySelectorAll("button").forEach((b) => (b.disabled = true));
        const msg = await a.run();
        if (msg) { root.querySelector(".t").textContent = msg; row.remove(); setTimeout(close, 4000); } else close();
      };
      row.appendChild(btn);
    });
    document.documentElement.appendChild(host);
    if (!actions.some((a) => a.primary)) setTimeout(close, 15000); // info banners fade
  }
})();
