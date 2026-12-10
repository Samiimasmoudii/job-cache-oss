/* job cache companion: background worker (Chrome service worker / Firefox event page).
 *
 * Keeps the dashboard address + pairing token (chrome.storage.local), remembers
 * recent submits per tab+frame (chrome.storage.session, which survives the
 * worker being suspended between a form POST and its confirmation page), and
 * talks to the local job cache API. It only ever contacts the dashboard
 * address you set (localhost by default). */
"use strict";

const DEFAULTS = { baseUrl: "http://localhost:8000", token: "" };
const HEADER = "X-Job-Cache-Token";
const TTL_MS = 10 * 60 * 1000;

async function settings() {
  const s = await chrome.storage.local.get(DEFAULTS);
  return { baseUrl: String(s.baseUrl || DEFAULTS.baseUrl).replace(/\/+$/, ""), token: s.token || "" };
}

async function api(path, { method = "GET", body } = {}) {
  const { baseUrl, token } = await settings();
  if (!token) return { ok: false, status: 0, error: "not paired" };
  try {
    const res = await fetch(baseUrl + path, {
      method,
      headers: { [HEADER]: token, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    return { ok: res.ok, status: res.status, data };
  } catch (e) {
    return { ok: false, status: 0, error: "job cache isn't running" };
  }
}

const frameKey = (sender) => `submit:${sender.tab ? sender.tab.id : "x"}:${sender.frameId || 0}`;

async function getSubmit(sender) {
  const key = frameKey(sender);
  const v = (await chrome.storage.session.get(key))[key];
  if (!v) return null;
  const fresh = (t) => t && Date.now() - t <= TTL_MS;
  return { submitAt: fresh(v.submitAt) ? v.submitAt : null, networkAt: fresh(v.networkAt) ? v.networkAt : null };
}

async function noteSubmit(sender, kind) {
  const key = frameKey(sender);
  const v = (await chrome.storage.session.get(key))[key] || {};
  v[kind === "network" ? "networkAt" : "submitAt"] = Date.now();
  await chrome.storage.session.set({ [key]: v });
}

// One decision per posting per browser session, so reloading a confirmation
// page doesn't prompt again.
async function alreadyHandled(jobId) {
  const key = `handled:${jobId}`;
  if ((await chrome.storage.session.get(key))[key]) return true;
  await chrome.storage.session.set({ [key]: Date.now() });
  return false;
}

async function onDetected(msg) {
  const m = await api(`/api/companion/match?url=${encodeURIComponent(msg.url)}`);
  const job = m.ok && m.data && m.data.job;
  if (!job) return { job: null };
  if (await alreadyHandled(job.id)) return { job: null };
  if (["applied", "interview", "offer", "rejected"].includes(job.status)) return { job: null };
  if (msg.mode === "auto") {
    const r = await api("/api/companion/applied", {
      method: "POST", body: { url: msg.url, job_id: job.id, signal: msg.signal, auto: true },
    });
    return r.ok && r.data.changed ? { job: r.data.job, marked: true } : { job: null };
  }
  return { job, ask: true };
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    switch (msg && msg.type) {
      case "getSubmit": return getSubmit(sender);
      case "noteSubmit": await noteSubmit(sender, msg.kind); return { ok: true };
      case "detected": return onDetected(msg);
      case "confirm": {
        const r = await api("/api/companion/applied", {
          method: "POST", body: { url: msg.url, job_id: msg.job_id, signal: msg.signal, auto: false },
        });
        return { marked: !!(r.ok && r.data.changed) };
      }
      case "undo": {
        const r = await api("/api/companion/undo", { method: "POST", body: { job_id: msg.job_id } });
        return { ok: r.ok };
      }
      case "testConnection": {
        const r = await api("/api/companion/ping");
        return r.ok ? { ok: true } : { ok: false, error: r.status === 401 ? "wrong token" : (r.error || `HTTP ${r.status}`) };
      }
      default: return null;
    }
  })().then(sendResponse, () => sendResponse(null));
  return true; // async response
});

// Clicking the toolbar icon opens the settings page.
chrome.action.onClicked.addListener(() => chrome.runtime.openOptionsPage());
